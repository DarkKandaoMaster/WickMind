"""课堂业务（课堂版方案 §B）。

状态机
- 课堂 live_sessions：open → closed。同一个班同一时刻最多一个 open（open_live 进程内加锁"先查后插"，重复调用返回已有的）。
- 随堂题 live_questions：draft →（open_question，设 opened_at / closes_at）open →（close_question / 到点）closed。
  同一课堂同一时刻最多一道 open；只有 draft 能 open（closed 的题不能重开，要再考就新建一道）。
  "到点"不靠定时器：closes_at + GRACE_SECONDS 过了就算 closed，任何读写到这道题时 settle() 落库。
- 作答 live_answers：(question, user) 唯一，open 期间重复提交覆盖；closed 后 409。提交时判对错。
- 分析 analysis：closed 后老师第一次取 results 时生成一次（模型一句话），存回题目；生成中的并发请求拿到 null。

在线人数：进程内记"最近 ONLINE_WINDOW 秒拉过 current（或交过答案）的学生"，不落库（单进程部署足够，重启清零）。

节开放 topic_visibility：没有记录 = 开放；学生访问未开放的节（上课会话创建）403，老师不受限。

模型调用只有两处（generate_question 出题、ensure_analysis 分析），都经 _model() → agent/llm.generate_text；
测试与 tools/mock_server.py 替换 _model 即可不联网。
另有课堂快速演示 make_demo：不经编排器，直接调生成器 create_stage_demo（规则命中 1 s 内、不调模型；
否则生成器自己调 gpt-6-sol 写剧本，测试替换 stage_demo.llm.generate_text）。
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import threading
import time
import unicodedata
from collections import Counter
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..agent import llm, prompts
from ..config import get_settings
from ..db.models import ChatSession, Class, LiveAnswer, LiveQuestion, LiveSession, Message, TopicVisibility, User
from ..learner.lesson import iso
from ..packs.loader import Pack

log = logging.getLogger("wickmind")

ONLINE_WINDOW = 60          # 秒：最近这么久拉过 current 的学生算在线
GRACE_SECONDS = 1.0         # 到点后再宽限 1 s（网络延迟），之后按 closed 算
LETTERS = "ABCDEF"
TITLE_MAX, STEM_MAX, OPTION_MAX, ANSWER_MAX, EXPLANATION_MAX = 200, 1000, 200, 200, 2000
FILL_TOP = 8                # fill 题分布只给出现最多的前 8 个答案
GENERATE_TIMEOUT, ANALYSIS_TIMEOUT = 60.0, 30.0
ANALYSIS_MAX = 80


class LiveError(Exception):
    """带 HTTP 状态码的业务错误（路由层转 HTTPException）。"""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _naive(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.astimezone(timezone.utc).replace(tzinfo=None) if dt.tzinfo else dt


# ---------------------------------------------------------------- 模型（唯一出口，测试 / mock 替换它）
async def _model(kind: str, *, instructions: str, input) -> str:
    """kind = "question"（出题）/ "analysis"（分析）。用 [models] chat（gpt-6-luna）。"""
    m = get_settings().models
    return await llm.generate_text(model=m.chat, instructions=instructions, input=input, reasoning_effort=m.reasoning_effort)


# ---------------------------------------------------------------- 节开放
def topic_open_map(db: Session, pack_id: str) -> dict[str, bool]:
    """有记录的节 → 是否开放（没记录的节 = 开放，不在结果里）。"""
    rows = db.execute(select(TopicVisibility.topic_id, TopicVisibility.open).where(TopicVisibility.pack_id == pack_id))
    return {tid: bool(o) for tid, o in rows}


def is_topic_open(db: Session, pack_id: str, topic_id: str) -> bool:
    row = db.get(TopicVisibility, (pack_id, topic_id))
    return True if row is None else bool(row.open)


def set_topic_open(db: Session, pack: Pack, topic_id: str, open_: bool, user_id: str | None) -> dict:
    t = pack.topic(topic_id)
    if t is None:
        raise LiveError(404, f"课程包里没有知识点 {topic_id}")
    row = db.get(TopicVisibility, (pack.id, topic_id))
    if row is None:
        row = TopicVisibility(pack_id=pack.id, topic_id=topic_id, open=open_, updated_by=user_id, updated_at=utcnow())
        db.add(row)
    else:
        row.open, row.updated_by, row.updated_at = open_, user_id, utcnow()
    try:
        db.commit()
    except IntegrityError:  # 并发第一次开关同一节
        db.rollback()
        row = db.get(TopicVisibility, (pack.id, topic_id))
        row.open, row.updated_by, row.updated_at = open_, user_id, utcnow()
        db.commit()
    return topic_out(pack, topic_id, open_)


def topic_out(pack: Pack, topic_id: str, open_: bool) -> dict:
    nums = pack.topic_numbers()
    t = pack.topic(topic_id)
    found = pack.chapter_of(topic_id)
    return {
        "topic_id": topic_id, "open": open_, "number": nums.get(topic_id, (0, ""))[1],
        "title": t.title if t else topic_id, "chapter_id": found[1].id if found else "",
    }


def topics_out(db: Session, pack: Pack) -> list[dict]:
    m = topic_open_map(db, pack.id)
    return [topic_out(pack, t.id, m.get(t.id, True)) for _ch, t in pack.topics_for()]


# ---------------------------------------------------------------- 在线心跳（进程内）
_SEEN: dict[str, dict[str, float]] = {}
_SEEN_LOCK = threading.Lock()


def touch(live_id: str, user_id: str) -> None:
    with _SEEN_LOCK:
        _SEEN.setdefault(live_id, {})[user_id] = time.monotonic()


def online_count(live_id: str) -> int:
    cutoff = time.monotonic() - ONLINE_WINDOW
    with _SEEN_LOCK:
        seen = _SEEN.get(live_id) or {}
        for uid in [u for u, t in seen.items() if t < cutoff]:
            del seen[uid]
        return len(seen)


def _forget(live_id: str) -> None:
    with _SEEN_LOCK:
        _SEEN.pop(live_id, None)


# ---------------------------------------------------------------- 课堂
_OPEN_LOCK = threading.Lock()


def _class_for_teacher(db: Session, teacher: User, class_id: str) -> Class:
    c = db.get(Class, class_id) if class_id else None
    if c is None or c.teacher_id != teacher.id:
        raise LiveError(404, "班级不存在")
    return c


def _open_live_of_class(db: Session, class_id: str) -> LiveSession | None:
    return db.scalar(
        select(LiveSession)
        .where(LiveSession.class_id == class_id, LiveSession.status == "open")
        .order_by(LiveSession.created_at.desc(), LiveSession.id.desc())
        .limit(1)
    )


def open_live(db: Session, teacher: User, class_id: str, title: str | None) -> LiveSession:
    """开课：该班已有 open 的课堂就直接返回它（不改标题）。"""
    c = _class_for_teacher(db, teacher, class_id)
    title = (title or "").strip()[:TITLE_MAX]
    with _OPEN_LOCK:
        db.rollback()  # 结束之前的读事务，锁内重查才看得到别的请求刚提交的课堂
        existing = _open_live_of_class(db, c.id)
        if existing is not None:
            return existing
        now = utcnow()
        live = LiveSession(
            class_id=c.id, teacher_id=teacher.id, status="open", created_at=now,
            title=title or f"{c.name} · {_local_date(now)}课堂",
        )
        db.add(live)
        db.commit()
        return live


def _local_date(now: datetime) -> str:
    local = now.replace(tzinfo=timezone.utc).astimezone()
    return f"{local.month} 月 {local.day} 日"


def live_for_teacher(db: Session, teacher: User, live_id: str) -> LiveSession:
    live = db.get(LiveSession, live_id)
    if live is None or live.teacher_id != teacher.id:
        raise LiveError(404, "课堂不存在")
    c = db.get(Class, live.class_id)
    if c is None or c.teacher_id != teacher.id:
        raise LiveError(404, "课堂不存在")
    return live


def close_live(db: Session, live: LiveSession) -> LiveSession:
    """下课：还在作答的题一并结束。幂等。"""
    now = utcnow()
    for q in db.scalars(select(LiveQuestion).where(LiveQuestion.live_id == live.id, LiveQuestion.status == "open")):
        q.status = "closed"
        if q.closes_at is None or _naive(q.closes_at) > now:
            q.closes_at = now
    if live.status != "closed":
        live.status, live.closed_at = "closed", now
    db.commit()
    _forget(live.id)
    return live


def _questions(db: Session, live_id: str) -> list[LiveQuestion]:
    return list(db.scalars(select(LiveQuestion).where(LiveQuestion.live_id == live_id).order_by(LiveQuestion.ord, LiveQuestion.created_at)))


def _answered_counts(db: Session, qids: list[str]) -> dict[str, int]:
    if not qids:
        return {}
    rows = db.execute(
        select(LiveAnswer.question_id, func.count()).where(LiveAnswer.question_id.in_(qids)).group_by(LiveAnswer.question_id)
    )
    return {qid: int(n) for qid, n in rows}


def live_out(db: Session, live: LiveSession) -> dict:
    qs = _questions(db, live.id)
    now = utcnow()
    for q in qs:
        settle(db, q, now)
    counts = _answered_counts(db, [q.id for q in qs])
    outs = {q.id: question_out(q, counts.get(q.id, 0)) for q in qs}
    current = next((q for q in qs if q.status == "open"), None)
    if current is None:
        opened = [q for q in qs if q.opened_at is not None]
        current = max(opened, key=lambda q: _naive(q.opened_at)) if opened else None
    c = db.get(Class, live.class_id)
    return {
        "id": live.id, "class_id": live.class_id, "class_name": c.name if c else "",
        "title": live.title, "status": live.status, "online": online_count(live.id),
        "question": outs[current.id] if current is not None else None,
        "questions": [outs[q.id] for q in qs],
        "created_at": iso(live.created_at), "closed_at": iso(live.closed_at), "server_time": iso(now),
    }


# ---------------------------------------------------------------- 题目：规范化与校验
_OPT_PREFIX = re.compile(r"^\s*[（(]?[A-Fa-f][)）]?\s*[.．、:：)）]\s*")
_TRUE = {"对", "正确", "true", "t", "√", "✓", "是", "yes", "y"}
_FALSE = {"错", "错误", "false", "f", "×", "✗", "否", "no", "n"}


def _norm_text(s: str) -> str:
    """fill 判分 / 分组用：全角转半角、去空白、小写。"""
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", s or "")).lower()


def _tf(raw) -> str | None:
    if isinstance(raw, bool):
        return "对" if raw else "错"
    s = _norm_text(str(raw or ""))
    if s in _TRUE:
        return "对"
    if s in _FALSE:
        return "错"
    return None


def _choice_letter(raw, options: list[str]) -> str | None:
    """choice 答案 → 字母：字母（"b" / "B." / "选B"）、int 序号（0 起）、或与某个选项原文相同。"""
    n = len(options)
    if isinstance(raw, int) and not isinstance(raw, bool):
        return LETTERS[raw] if 0 <= raw < n else None
    s = str(raw or "").strip()
    m = re.fullmatch(r"(?:选项?)?\s*([A-Fa-f])\s*[.．、:：)）]?", s)
    if m:
        i = LETTERS.index(m.group(1).upper())
        return LETTERS[i] if i < n else None
    key = _norm_text(_OPT_PREFIX.sub("", s))
    for i, o in enumerate(options):
        if key and _norm_text(o) == key:
            return LETTERS[i]
    return None


def normalize_question(kind: str | None, stem, options, answer, explanation=None, book_page=None) -> dict:
    """校验并规范化一道题，返回 {kind, stem, options, answer, explanation, book_page}；不合法抛 LiveError(422)。"""
    kind = (kind or "choice").strip().lower() if isinstance(kind, str) else "choice"
    if kind not in ("choice", "truefalse", "fill"):
        raise LiveError(422, "题型只能是 choice / truefalse / fill")
    stem = str(stem or "").strip()
    if not stem:
        raise LiveError(422, "题干不能为空")
    if len(stem) > STEM_MAX:
        raise LiveError(422, f"题干最多 {STEM_MAX} 字")
    explanation = str(explanation or "").strip()[:EXPLANATION_MAX]
    page = book_page if isinstance(book_page, int) and not isinstance(book_page, bool) and 0 < book_page < 10000 else None
    if kind == "choice":
        opts = [_OPT_PREFIX.sub("", str(o)).strip() for o in (options or []) if str(o).strip()]
        if not (2 <= len(opts) <= len(LETTERS)):
            raise LiveError(422, f"选择题要 2～{len(LETTERS)} 个选项")
        if any(len(o) > OPTION_MAX for o in opts):
            raise LiveError(422, f"每个选项最多 {OPTION_MAX} 字")
        if len({_norm_text(o) for o in opts}) != len(opts):
            raise LiveError(422, "选项有重复")
        letter = _choice_letter(answer, opts)
        if letter is None:
            raise LiveError(422, "正确答案必须是某个选项（写选项字母，如 B）")
        return {"kind": kind, "stem": stem, "options": opts, "answer": letter, "explanation": explanation, "book_page": page}
    if kind == "truefalse":
        tf = _tf(answer)
        if tf is None:
            raise LiveError(422, "判断题的答案写「对」或「错」")
        return {"kind": kind, "stem": stem, "options": None, "answer": tf, "explanation": explanation, "book_page": page}
    alts = [a.strip() for a in re.split(r"[|｜]", str(answer if answer is not None else "")) if a.strip()]
    if not alts:
        raise LiveError(422, "填空题要写标准答案")
    ans = "|".join(alts)
    if len(ans) > ANSWER_MAX:
        raise LiveError(422, f"答案最多 {ANSWER_MAX} 字")
    return {"kind": kind, "stem": stem, "options": None, "answer": ans, "explanation": explanation, "book_page": page}


def normalize_student_answer(q: LiveQuestion, raw: str) -> str:
    """学生答案 → 存库形式：choice 字母、truefalse 对/错、fill 原文去首尾空白。不合法 422。"""
    if q.kind == "choice":
        letter = _choice_letter(raw, q.options or [])
        if letter is None:
            raise LiveError(422, "请选一个选项")
        return letter
    if q.kind == "truefalse":
        tf = _tf(raw)
        if tf is None:
            raise LiveError(422, "请选「对」或「错」")
        return tf
    s = unicodedata.normalize("NFKC", str(raw or "")).strip()
    if not s:
        raise LiveError(422, "答案不能为空")
    if len(s) > ANSWER_MAX:
        raise LiveError(422, f"答案最多 {ANSWER_MAX} 字")
    return s


def judge(q: LiveQuestion, answer: str) -> bool | None:
    if q.kind == "fill":
        alts = {_norm_text(a) for a in re.split(r"[|｜]", q.answer or "") if a.strip()}
        return _norm_text(answer) in alts if alts else None
    return answer == q.answer


# ---------------------------------------------------------------- 题目：增改 / 状态机
def _ensure_live_open(live: LiveSession) -> None:
    if live.status != "open":
        raise LiveError(409, "这堂课已经结束了")


def add_question(db: Session, live: LiveSession, fields: dict, source: str = "teacher") -> LiveQuestion:
    _ensure_live_open(live)
    norm = normalize_question(
        fields.get("kind"), fields.get("stem"), fields.get("options"), fields.get("answer"),
        fields.get("explanation"), fields.get("book_page"),
    )
    last = db.scalar(select(func.max(LiveQuestion.ord)).where(LiveQuestion.live_id == live.id)) or 0
    q = LiveQuestion(live_id=live.id, ord=int(last) + 1, source=source if source in ("teacher", "ai") else "teacher",
                     status="draft", created_at=utcnow(), **norm)
    db.add(q)
    db.commit()
    return q


def question_in_live(db: Session, live: LiveSession, qid: str) -> LiveQuestion:
    q = db.get(LiveQuestion, qid)
    if q is None or q.live_id != live.id:
        raise LiveError(404, "题目不存在")
    return q


def update_question(db: Session, q: LiveQuestion, fields: dict) -> LiveQuestion:
    if q.status != "draft":
        raise LiveError(409, "已经发出去的题不能再改")
    merged = {
        "kind": q.kind, "stem": q.stem, "options": q.options, "answer": q.answer,
        "explanation": q.explanation, "book_page": q.book_page,
    }
    if "kind" in fields and fields["kind"] and fields["kind"] != q.kind and "answer" not in fields:
        raise LiveError(422, "换题型时要同时给出新答案")
    merged.update({k: v for k, v in fields.items() if k in merged})
    norm = normalize_question(**merged)
    for k, v in norm.items():
        setattr(q, k, v)
    db.commit()
    return q


def settle(db: Session, q: LiveQuestion, now: datetime | None = None) -> bool:
    """open 且已过 closes_at + 宽限 → 落库为 closed。返回是否改了。"""
    now = now or utcnow()
    if q.status == "open" and q.closes_at is not None and now >= _naive(q.closes_at) + timedelta(seconds=GRACE_SECONDS):
        q.status = "closed"
        try:
            db.commit()
        except Exception:  # noqa: BLE001 —— 并发 settle 同一题，失败无所谓（下次读再落）
            db.rollback()
        return True
    return False


def open_question(db: Session, live: LiveSession, q: LiveQuestion, seconds: int) -> LiveQuestion:
    _ensure_live_open(live)
    now = utcnow()
    settle(db, q, now)
    if q.status != "draft":
        raise LiveError(409, "这道题已经发过了；要再考一次请新建一道")
    for other in db.scalars(select(LiveQuestion).where(LiveQuestion.live_id == live.id, LiveQuestion.status == "open")):
        if other.id != q.id and not settle(db, other, now):
            raise LiveError(409, "还有一道题在作答中，先结束它")
    q.status, q.opened_at, q.closes_at = "open", now, now + timedelta(seconds=int(seconds))
    db.commit()
    return q


def close_question(db: Session, q: LiveQuestion) -> LiveQuestion:
    """结束作答：open → closed（closes_at 提前到现在）；已 closed 幂等；draft 409。"""
    settle(db, q)
    if q.status == "draft":
        raise LiveError(409, "这道题还没发出去")
    if q.status == "open":
        now = utcnow()
        q.status = "closed"
        if q.closes_at is None or _naive(q.closes_at) > now:
            q.closes_at = now
        db.commit()
    return q


def question_out(q: LiveQuestion, answered: int = 0) -> dict:
    return {
        "id": q.id, "live_id": q.live_id, "ord": q.ord, "kind": q.kind, "stem": q.stem, "options": q.options,
        "answer": q.answer, "explanation": q.explanation or "", "source": q.source or "teacher", "status": q.status,
        "opened_at": iso(q.opened_at), "closes_at": iso(q.closes_at), "created_at": iso(q.created_at),
        "book_page": q.book_page, "answered": answered, "analysis": q.analysis,
    }


def answered_count(db: Session, qid: str) -> int:
    return int(db.scalar(select(func.count()).select_from(LiveAnswer).where(LiveAnswer.question_id == qid)) or 0)


# ---------------------------------------------------------------- 学生：当前课堂 / 作答
def _student_live(db: Session, user: User, live_id: str) -> LiveSession:
    live = db.get(LiveSession, live_id)
    if live is None or not user.class_id or live.class_id != user.class_id:
        raise LiveError(404, "题目不存在")
    return live


def question_for_viewer(db: Session, user: User, qid: str) -> tuple[LiveQuestion, LiveSession]:
    """学生：题目所在课堂必须是自己班的；老师：必须是自己的课堂。否则 404。"""
    q = db.get(LiveQuestion, qid)
    if q is None:
        raise LiveError(404, "题目不存在")
    if (user.role or "student") == "teacher":
        live = db.get(LiveSession, q.live_id)
        if live is None or live.teacher_id != user.id:
            raise LiveError(404, "题目不存在")
        return q, live
    return q, _student_live(db, user, q.live_id)


def _my_answer(db: Session, qid: str, user_id: str) -> LiveAnswer | None:
    return db.scalar(select(LiveAnswer).where(LiveAnswer.question_id == qid, LiveAnswer.user_id == user_id))


def submit_answer(db: Session, user: User, q: LiveQuestion, live: LiveSession, raw: str) -> dict:
    if (user.role or "student") == "teacher":
        raise LiveError(403, "老师账号不能作答")
    settle(db, q)
    if q.status == "draft":
        raise LiveError(409, "这道题还没开始")
    if q.status != "open" or live.status != "open":
        raise LiveError(409, "这道题已经结束了")
    answer = normalize_student_answer(q, raw)
    correct = judge(q, answer)
    now = utcnow()
    touch(live.id, user.id)
    row = _my_answer(db, q.id, user.id)
    if row is None:
        db.add(LiveAnswer(question_id=q.id, user_id=user.id, answer=answer, correct=correct, created_at=now))
    else:
        row.answer, row.correct, row.created_at = answer, correct, now
    try:
        db.commit()
    except IntegrityError:  # 同一学生并发连点两次：第二次撞唯一索引 → 改成覆盖
        db.rollback()
        row = _my_answer(db, q.id, user.id)
        row.answer, row.correct, row.created_at = answer, correct, now
        db.commit()
    return {"ok": True, "answer": answer}


def current_for_student(db: Session, user: User, heartbeat: bool = True) -> dict:
    """学生端轮询：本班正在上的课 + 当前题 / 上一题结果。heartbeat=False 不记在线（首页横幅只是看看有没有课）。"""
    now = utcnow()
    out = {"live": None, "question": None, "results": None, "server_time": iso(now)}
    if not user.class_id:
        return out
    live = _open_live_of_class(db, user.class_id)
    if live is None:
        return out
    if heartbeat:
        touch(live.id, user.id)
    out["live"] = {"id": live.id, "title": live.title}
    last = db.scalar(
        select(LiveQuestion)
        .where(LiveQuestion.live_id == live.id, LiveQuestion.opened_at.is_not(None))
        .order_by(LiveQuestion.opened_at.desc(), LiveQuestion.ord.desc())
        .limit(1)
    )
    if last is None:
        return out
    settle(db, last, now)
    if last.status == "open":
        mine = _my_answer(db, last.id, user.id)
        out["question"] = {
            "id": last.id, "kind": last.kind, "stem": last.stem, "options": last.options,
            "closes_at": iso(last.closes_at), "my_answer": mine.answer if mine else None,
        }
    else:
        out["results"] = results(db, last, live, viewer=user)
    return out


# ---------------------------------------------------------------- 统计
def results(db: Session, q: LiveQuestion, live: LiveSession, viewer: User | None = None) -> dict:
    """作答分布。open 时也能取（老师投影实时柱状图）；analysis 只读缓存，生成见 ensure_analysis。"""
    settle(db, q)
    rows = db.execute(select(LiveAnswer.user_id, LiveAnswer.answer, LiveAnswer.correct).where(LiveAnswer.question_id == q.id)).all()
    answered = len(rows)
    if q.kind == "choice":
        counts = {LETTERS[i]: 0 for i in range(len(q.options or []))}
        for _u, a, _c in rows:
            counts[a] = counts.get(a, 0) + 1
    elif q.kind == "truefalse":
        counts = {"对": 0, "错": 0}
        for _u, a, _c in rows:
            counts[a] = counts.get(a, 0) + 1
    else:
        groups: Counter[str] = Counter()
        shown: dict[str, str] = {}
        for _u, a, _c in rows:
            k = _norm_text(a)
            groups[k] += 1
            shown.setdefault(k, a)
        counts = {shown[k]: n for k, n in groups.most_common(FILL_TOP)}
    n_correct = sum(1 for _u, _a, c in rows if c)
    mine = next(((a, c) for u, a, c in rows if viewer is not None and u == viewer.id), None)
    status = "closed" if q.status == "closed" else "open"
    return {
        "question_id": q.id, "kind": q.kind, "stem": q.stem, "options": q.options, "status": status,
        "total_online": max(online_count(live.id), answered), "answered": answered, "counts": counts,
        "correct_rate": round(n_correct / answered, 4) if answered else None,
        "answer": q.answer, "explanation": q.explanation or "",
        "analysis": q.analysis if status == "closed" else None,
        "my_answer": mine[0] if mine else None, "my_correct": (bool(mine[1]) if mine[1] is not None else None) if mine else None,
    }


# ---------------------------------------------------------------- 模型：分析
_ANALYZING: set[str] = set()
_ANALYZING_LOCK = threading.Lock()


def _fallback_analysis(q: LiveQuestion, res: dict) -> str:
    """模型失败时的规则句子。"""
    rate = res.get("correct_rate")
    if rate is None:
        return "这道题没有人作答。"
    pct = round(rate * 100)
    if pct >= 85:
        return f"正确率 {pct}%，基本掌握，可以继续往下讲。"
    wrong = [(k, n) for k, n in res["counts"].items() if n and k != q.answer]
    if q.kind == "fill":
        alts = {_norm_text(a) for a in q.answer.split("|")}
        wrong = [(k, n) for k, n in res["counts"].items() if n and _norm_text(k) not in alts]
    if wrong:
        k, n = max(wrong, key=lambda x: x[1])
        what = f"选 {k} " if q.kind == "choice" else (f"判「{k}」" if q.kind == "truefalse" else f"填「{k}」")
        return f"正确率 {pct}%，{what}的最多（{n} 人），建议把这个概念再对照定义讲一遍。"
    return f"正确率 {pct}%，建议把这个概念再对照定义讲一遍。"


def _analysis_prompt(q: LiveQuestion, res: dict) -> str:
    opts = "\n".join(f"{LETTERS[i]}. {o}" for i, o in enumerate(q.options or [])) if q.kind == "choice" else ""
    counts = "\n".join(f"- {k}：{n} 人" for k, n in res["counts"].items())
    rate = res.get("correct_rate")
    return prompts.build("live_analysis", {
        "kind": {"choice": "单选", "truefalse": "判断", "fill": "填空"}[q.kind], "stem": q.stem, "options": opts,
        "answer": q.answer, "explanation": q.explanation, "answered": res["answered"], "online": res["total_online"],
        "rate": f"{round(rate * 100)}%" if rate is not None else "—", "counts": counts or "（无）",
    })


def _clean_sentence(text: str) -> str:
    s = re.sub(r"^```\w*|```$", "", (text or "").strip()).strip()
    s = next((ln.strip() for ln in s.splitlines() if ln.strip()), "")
    s = re.sub(r"^[\"“「]|[\"”」]$", "", s).strip()
    return s[:ANALYSIS_MAX]


async def ensure_analysis(db: Session, q: LiveQuestion, res: dict) -> dict:
    """closed 且还没有 analysis → 生成一次并缓存；返回更新过 analysis 的 res。并发的第二个请求直接返回（analysis 为 null）。"""
    if res.get("status") != "closed" or q.analysis:
        return res
    with _ANALYZING_LOCK:
        if q.id in _ANALYZING:
            return res
        _ANALYZING.add(q.id)
    try:
        db.refresh(q)
        if q.analysis:
            return {**res, "analysis": q.analysis}
        if not res["answered"]:
            text = "这道题没有人作答。"
        else:
            try:
                raw = await asyncio.wait_for(
                    _model("analysis", instructions=_analysis_prompt(q, res), input="请给老师一句话分析。"),
                    timeout=ANALYSIS_TIMEOUT,
                )
                text = _clean_sentence(raw) or _fallback_analysis(q, res)
            except Exception as e:  # noqa: BLE001 —— 模型失败退回规则句子
                log.warning("课堂分析生成失败，用规则句子：%s: %s", type(e).__name__, e)
                text = _fallback_analysis(q, res)
        q.analysis = text
        db.commit()
        return {**res, "analysis": text}
    finally:
        with _ANALYZING_LOCK:
            _ANALYZING.discard(q.id)


# ---------------------------------------------------------------- 模型：出题
def _parse_json(text: str) -> dict:
    s = (text or "").strip()
    s = re.sub(r"^```(?:json)?\s*|\s*```$", "", s)
    i, j = s.find("{"), s.rfind("}")
    if i < 0 or j <= i:
        raise ValueError("没有 JSON 对象")
    obj = json.loads(s[i : j + 1])
    if not isinstance(obj, dict):
        raise ValueError("不是 JSON 对象")
    return obj


def _generate_context(pack: Pack, context: str | None, topic_id: str | None) -> str:
    parts = []
    if topic_id:
        t = pack.topic(topic_id)
        if t is not None:
            num = pack.topic_numbers().get(t.id, (0, ""))[1]
            parts.append(f"本节：{num} {t.title}" + (f"\n要点：{t.summary}" if t.summary else ""))
    if context and context.strip():
        parts.append(context.strip()[:6000])
    return "\n\n".join(parts)


DEFAULT_QUESTION_PROMPT = "就当前讲的内容出一道单选题。"


async def draft_question(pack: Pack, prompt: str | None, context: str | None, topic_id: str | None = None) -> dict:
    """按一句出题要求 + 上下文让模型出一道题，返回 normalize_question 规范化后的题目字段，不落库。
    generate_question（课堂里 AI 出题）与 scripts.live_drafts（课件批量出草稿）共用这一份出题循环：
    同一套提示词（live_question）/ 模型出口（_model）/ 校验；输出不合法重试一次，再失败抛 LiveError(502)，
    异常的 reason 属性是最后一次失败原因（脚本打印用）。"""
    ask = (prompt or "").strip() or DEFAULT_QUESTION_PROMPT
    book = pack.book.title if getattr(pack, "book", None) else ""
    instructions = prompts.build("live_question", {"prompt": ask, "context": _generate_context(pack, context, topic_id), "book": book})
    err = ""
    for attempt in range(2):
        user_msg = ask if not err else f"{ask}\n\n上一次的输出不合格（{err}），请严格按要求只输出一个 JSON 对象。"
        try:
            raw = await asyncio.wait_for(_model("question", instructions=instructions, input=user_msg), timeout=GENERATE_TIMEOUT)
        except Exception as e:  # noqa: BLE001
            log.warning("课堂出题调用失败（第 %d 次）：%s: %s", attempt + 1, type(e).__name__, e)
            err = f"{type(e).__name__}"
            continue
        try:
            obj = _parse_json(raw)
            return normalize_question(obj.get("kind"), obj.get("stem"), obj.get("options"), obj.get("answer"),
                                      obj.get("explanation"), obj.get("book_page"))
        except (ValueError, LiveError) as e:
            err = e.message if isinstance(e, LiveError) else str(e)
            log.warning("课堂出题输出不合格（第 %d 次）：%s", attempt + 1, err)
    exc = LiveError(502, "小灯这次没出好题，再试一次或者手写一道")
    exc.reason = err
    raise exc


async def generate_question(db: Session, pack: Pack, live: LiveSession, prompt: str | None, context: str | None,
                            topic_id: str | None = None) -> LiveQuestion:
    """让小灯按老师的一句话 + 上下文出一道题，存为 draft（source ai），不自动发送。模型输出不合法重试一次，再失败 502。"""
    _ensure_live_open(live)
    fields = await draft_question(pack, (prompt or "").strip()[:500], context, topic_id)
    db.refresh(live)
    return add_question(db, live, fields, source="ai")


# ---------------------------------------------------------------- 课堂快速演示（不经编排器）
DEMO_GENERATOR = "create_stage_demo"
DEMO_TIMEOUT = 150.0        # 模型路径写剧本 20～40 s，校验不过还会重试一次


def _demo_session(db: Session, pack: Pack, teacher: User, session_id: str | None) -> ChatSession:
    """老师课堂右栏的会话：带了 id 就用它（必须是本人的，否则 404）；没带就新建一个普通会话（topic_id 空）。"""
    if session_id:
        s = db.get(ChatSession, session_id)
        if s is None or s.user_id != teacher.id or s.pack_id != pack.id:
            raise LiveError(404, "会话不存在")
        return s
    s = ChatSession(user_id=teacher.id, pack_id=pack.id, profile_id=pack.profile().id)
    db.add(s)
    db.commit()
    return s


async def make_demo(db: Session, pack: Pack, teacher: User, live: LiveSession, request: str,
                    tree: str | None = None, order: str | None = None, session_id: str | None = None) -> dict:
    """直接调 create_stage_demo 出一段舞台演示，写进老师的课堂会话（一条 user = 原话 + 一条 assistant = "已放到大屏：标题" 带产物），
    返回 {artifact: public_artifact, session_id, message_id, path: rule|model, seconds}。
    会话里的产物与 /api/chat 出的同形，之后老师接着问（带 workspace.artifact_id）编排器照样找得到它。"""
    from ..agent import generators   # 晚导入：生成器注册表会拉起 codelab / coderun 等模块
    from ..agent.generators.base import public_artifact

    _ensure_live_open(live)
    text = (request or "").strip()[:500]
    if not text:
        raise LiveError(422, "要演示什么？说一句就行")
    gen = generators.get(DEMO_GENERATOR)
    if gen is None:  # pragma: no cover —— 注册表里一定有
        raise LiveError(503, "舞台演示不可用")
    sess = _demo_session(db, pack, teacher, session_id)
    sid = sess.id
    args: dict = {"request": text}
    if tree and tree.strip():
        args["tree"] = tree.strip()
    if order and order.strip():
        args["order"] = order.strip()
    ctx = generators.GenContext(pack=pack, profile=pack.profile(), topic=None, references="", session_id=sid)
    t0 = time.perf_counter()
    try:
        art = await asyncio.wait_for(gen.run(args, ctx), timeout=DEMO_TIMEOUT)
    except Exception as e:  # noqa: BLE001
        log.warning("课堂快速演示失败（%s）：%s: %s", text[:60], type(e).__name__, e)
        raise LiveError(502, "小灯这次没做出演示，换个说法再试一次") from e
    seconds = round(time.perf_counter() - t0, 3)
    art.meta.setdefault("modality", gen.modality)
    art.meta["live_demo"] = True        # 课堂快速通道出的（不是编排器的模型回合）
    full = art.to_dict()
    path = "rule" if art.meta.get("source") == "rule" else "model"

    try:
        sess = db.get(ChatSession, sid)
        if sess is None:
            raise LiveError(409, "这个对话已经被删除，演示没有保存")
        last = db.scalar(select(func.max(Message.seq)).where(Message.session_id == sid))
        seq = 0 if last is None else last + 1
        user_msg = Message(session_id=sid, seq=seq, role="user", content=text, voice=False)
        bot_msg = Message(session_id=sid, seq=seq + 1, role="assistant", content=f"已放到大屏：{art.title}", artifacts=[full])
        db.add_all([user_msg, bot_msg])
        if not sess.title:
            sess.title = text[:40]
        sess.updated_at = utcnow()
        db.commit()
    except IntegrityError as e:
        db.rollback()
        raise LiveError(409, "这个对话已经被删除，演示没有保存") from e
    log.info("课堂快速演示 %s：%s 《%s》 %.2f s", path, text[:40], art.title, seconds)
    return {"artifact": public_artifact(full), "session_id": sid, "message_id": bot_msg.id, "path": path, "seconds": seconds}
