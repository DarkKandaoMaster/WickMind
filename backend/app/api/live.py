"""课堂接口 /api/live（课堂版方案 §B；业务在 live/service.py，输出形状在 live/schemas.py）。

老师（require_teacher：未登录 401，学生 403；别人的班 / 课堂 / 题 404）
- POST  /api/live {class_id, title?}                                   → LiveOut（该班已有 open 的课堂就返回它）
- GET   /api/live/{id}                                                 → LiveOut
- POST  /api/live/{id}/close                                           → LiveOut（还在作答的题一并结束）
- POST  /api/live/{id}/questions {kind, stem, options?, answer, explanation?, source?, book_page?}  → QuestionOut（draft）
- POST  /api/live/{id}/questions/generate {prompt?, context?, topic_id?}                          → QuestionOut（draft, source ai）
- PATCH /api/live/{id}/questions/{qid} {kind?, stem?, options?, answer?, explanation?, book_page?} → QuestionOut（只能改 draft）
- POST  /api/live/{id}/questions/{qid}/open {seconds}                  → QuestionOut（open；同一时刻只能一题 open，否则 409）
- POST  /api/live/{id}/questions/{qid}/close                           → QuestionOut（closed）
- GET   /api/live/{id}/questions/{qid}/results                         → ResultsOut（open 时也能取；closed 后第一次取时生成 analysis）
- POST  /api/live/{id}/quiz {question_ids[2～8], seconds 30～900}     → LiveOut（课前小测：这些 draft 同时 open，共用 batch；
                                                                         题目不存在 404，不是本课堂的 / 不是 draft / 已有题 open 409）
- POST  /api/live/{id}/quiz/{batch}/close                              → LiveOut（整组收卷，幂等）
- GET   /api/live/{id}/quiz/{batch}/results?summary=model|rule|0       → QuizResultsOut（open 时也能取；closed 后 summary：
                                                                         默认第一次取时生成模型句并缓存（失败退规则句），rule = 只要规则句、不调模型，0 = 不给）
- GET   /api/live/{id}/overview?summary=0|1|rule                       → OverviewOut（本课所有已 closed 的题 + 正确率；1 = 模型句（指纹缓存））
- POST  /api/live/{id}/demo {request, tree?, order?, session_id?}      → DemoOut {artifact, session_id, message_id, path: rule|model, seconds}
                                                                         （不经编排器直接调 create_stage_demo；规则命中 1 s 内，模型路径同步等 20～40 s；
                                                                         会话不是本人的 404、课堂已结束 409、生成失败 502）
学生（登录即可）
- GET   /api/live/current?heartbeat=1                                  → CurrentOut（默认顺便记在线心跳；每 2 s 轮询；
                                                                         heartbeat=0 不记，学生首页横幅 30 s 轮询用；
                                                                         最近发出的是小测时给 quiz，question / results 为 null）
- POST  /api/live/questions/{qid}/answer {answer}                      → {ok, answer}（closed 后 409；重复提交覆盖）
- GET   /api/live/questions/{qid}/results                              → ResultsOut（closed 后才有，否则 409）
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from ..auth.service import require_teacher, require_user
from ..db.base import get_db
from ..db.models import User
from ..live import schemas as ls
from ..live import service as live
from ..packs.loader import Pack, get_active_pack

router = APIRouter(prefix="/api/live")


def _pack() -> Pack:
    return get_active_pack()


def _call(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except live.LiveError as e:
        raise HTTPException(e.status, e.message)


# ---------------------------------------------------------------- 学生（放在 /{live_id} 之前）
@router.get("/current", response_model=ls.CurrentOut)
def current(
    heartbeat: bool = Query(True, description="false / 0 = 只看有没有课，不算在线"),
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    return live.current_for_student(db, user, heartbeat=heartbeat)


@router.post("/questions/{qid}/answer")
def answer(qid: str, body: ls.AnswerIn, db: Session = Depends(get_db), user: User = Depends(require_user)):
    q, lv = _call(live.question_for_viewer, db, user, qid)
    return _call(live.submit_answer, db, user, q, lv, body.answer)


@router.get("/questions/{qid}/results", response_model=ls.ResultsOut)
def student_results(qid: str, db: Session = Depends(get_db), user: User = Depends(require_user)):
    q, lv = _call(live.question_for_viewer, db, user, qid)
    res = live.results(db, q, lv, viewer=user)
    if res["status"] != "closed":
        raise HTTPException(409, "这道题还在作答中")
    return res


# ---------------------------------------------------------------- 老师
@router.post("", response_model=ls.LiveOut)
def create_live(body: ls.LiveCreate, db: Session = Depends(get_db), teacher: User = Depends(require_teacher)):
    lv = _call(live.open_live, db, teacher, body.class_id, body.title)
    return live.live_out(db, lv)


@router.get("/{live_id}", response_model=ls.LiveOut)
def get_live(live_id: str, db: Session = Depends(get_db), teacher: User = Depends(require_teacher)):
    lv = _call(live.live_for_teacher, db, teacher, live_id)
    return live.live_out(db, lv)


@router.post("/{live_id}/close", response_model=ls.LiveOut)
def close_live(live_id: str, db: Session = Depends(get_db), teacher: User = Depends(require_teacher)):
    lv = _call(live.live_for_teacher, db, teacher, live_id)
    return live.live_out(db, live.close_live(db, lv))


@router.post("/{live_id}/questions", response_model=ls.QuestionOut)
def add_question(
    live_id: str, body: ls.QuestionCreate, db: Session = Depends(get_db), teacher: User = Depends(require_teacher)
):
    lv = _call(live.live_for_teacher, db, teacher, live_id)
    q = _call(live.add_question, db, lv, body.model_dump(), source=body.source or "teacher")
    return live.question_out(q, 0)


@router.post("/{live_id}/questions/generate", response_model=ls.QuestionOut)
async def generate_question(
    live_id: str,
    body: ls.QuestionGenerate,
    db: Session = Depends(get_db),
    pack: Pack = Depends(_pack),
    teacher: User = Depends(require_teacher),
):
    lv = _call(live.live_for_teacher, db, teacher, live_id)
    try:
        q = await live.generate_question(db, pack, lv, body.prompt, body.context, body.topic_id)
    except live.LiveError as e:
        raise HTTPException(e.status, e.message)
    return live.question_out(q, 0)


@router.post("/{live_id}/demo", response_model=ls.DemoOut)
async def live_demo(
    live_id: str,
    body: ls.DemoCreate,
    db: Session = Depends(get_db),
    pack: Pack = Depends(_pack),
    teacher: User = Depends(require_teacher),
):
    lv = _call(live.live_for_teacher, db, teacher, live_id)
    try:
        return await live.make_demo(db, pack, teacher, lv, body.request, body.tree, body.order, body.session_id)
    except live.LiveError as e:
        raise HTTPException(e.status, e.message)


@router.patch("/{live_id}/questions/{qid}", response_model=ls.QuestionOut)
def patch_question(
    live_id: str, qid: str, body: ls.QuestionPatch, db: Session = Depends(get_db), teacher: User = Depends(require_teacher)
):
    lv = _call(live.live_for_teacher, db, teacher, live_id)
    q = _call(live.question_in_live, db, lv, qid)
    fields = {k: getattr(body, k) for k in body.model_fields_set}
    q = _call(live.update_question, db, q, fields)
    return live.question_out(q, 0)


@router.post("/{live_id}/questions/{qid}/open", response_model=ls.QuestionOut)
def open_question(
    live_id: str, qid: str, body: ls.QuestionOpen, db: Session = Depends(get_db), teacher: User = Depends(require_teacher)
):
    lv = _call(live.live_for_teacher, db, teacher, live_id)
    q = _call(live.question_in_live, db, lv, qid)
    q = _call(live.open_question, db, lv, q, body.seconds)
    return live.question_out(q, live.answered_count(db, q.id))


@router.post("/{live_id}/questions/{qid}/close", response_model=ls.QuestionOut)
def close_question(live_id: str, qid: str, db: Session = Depends(get_db), teacher: User = Depends(require_teacher)):
    lv = _call(live.live_for_teacher, db, teacher, live_id)
    q = _call(live.question_in_live, db, lv, qid)
    q = _call(live.close_question, db, q)
    return live.question_out(q, live.answered_count(db, q.id))


@router.get("/{live_id}/questions/{qid}/results", response_model=ls.ResultsOut)
async def teacher_results(live_id: str, qid: str, db: Session = Depends(get_db), teacher: User = Depends(require_teacher)):
    lv = _call(live.live_for_teacher, db, teacher, live_id)
    q = _call(live.question_in_live, db, lv, qid)
    if q.status == "draft":
        raise HTTPException(409, "这道题还没发出去")
    res = live.results(db, q, lv)
    return await live.ensure_analysis(db, q, res)


# ---------------------------------------------------------------- 课前小测 / 本课总览
@router.post("/{live_id}/quiz", response_model=ls.LiveOut)
def open_quiz(live_id: str, body: ls.QuizOpen, db: Session = Depends(get_db), teacher: User = Depends(require_teacher)):
    lv = _call(live.live_for_teacher, db, teacher, live_id)
    _call(live.open_quiz, db, lv, body.question_ids, body.seconds)
    return live.live_out(db, lv)


@router.post("/{live_id}/quiz/{batch}/close", response_model=ls.LiveOut)
def close_quiz(live_id: str, batch: str, db: Session = Depends(get_db), teacher: User = Depends(require_teacher)):
    lv = _call(live.live_for_teacher, db, teacher, live_id)
    _call(live.close_quiz, db, lv, batch)
    return live.live_out(db, lv)


@router.get("/{live_id}/quiz/{batch}/results", response_model=ls.QuizResultsOut)
async def quiz_results(
    live_id: str,
    batch: str,
    summary: Literal["model", "1", "rule", "0"] = "model",
    db: Session = Depends(get_db),
    teacher: User = Depends(require_teacher),
):
    lv = _call(live.live_for_teacher, db, teacher, live_id)
    res = _call(live.quiz_results, db, lv, batch)
    if summary == "0":
        return {**res, "summary": None, "summary_source": None}
    if summary == "rule":
        return res
    return await live.ensure_quiz_summary(res)


@router.get("/{live_id}/overview", response_model=ls.OverviewOut)
async def live_overview(
    live_id: str,
    summary: Literal["0", "1", "rule"] = "0",
    db: Session = Depends(get_db),
    teacher: User = Depends(require_teacher),
):
    lv = _call(live.live_for_teacher, db, teacher, live_id)
    return await live.ensure_overview_summary(live.overview(db, lv), summary)
