"""C / C++ / Python 编程沙盒接口（方案 §6.4、三语言契约 §3）。

POST /api/code/run     {code, lang: "c"|"cpp"|"py", stdin}       → RunResult
POST /api/code/submit  {session_id, artifact_id, code, lang?}     → {passed, total, cases, compile_output, status, message,
                                                                     error_lines, mastery, lesson}
GET  /api/code/info                                                → 编译器 / Python 解释器与限制（诊断用，不用登录）
run / submit 要登录（main.py 全局依赖 enforce_login）。

submit 的测试用例只在服务端：会话消息里 id = artifact_id 的产物，`artifact.data`：
  private.tests   [{name, stdin, expected, hidden}]（各语言共用）
  private.compare exact | trim | tokens（缺省 trim）
  private.time_limit_ms（可选；Python 运行器内部再乘 python_time_factor）
  lang            产物主语言 c | cpp | py（请求里的 lang 优先：学生切到哪种语言就按哪种判）
  lab_id          题目 id
编译 / 运行是阻塞的，放线程池跑（asyncio.to_thread），不卡事件循环。
"""

from __future__ import annotations

import asyncio
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..auth.service import current_user_id
from ..coderun import runner
from ..db.base import get_db
from ..db.models import ChatSession
from ..learner import lesson as lessons
from ..learner import service as learner
from ..packs.loader import Pack, get_pack
from .routes import _mastery_out, _owned_session

router = APIRouter(prefix="/api/code")


class CodeRunIn(BaseModel):
    code: str = Field(max_length=200_000)
    lang: Literal["c", "cpp", "py"] = "cpp"
    stdin: str = Field(default="", max_length=1_000_000)


class CodeSubmitIn(BaseModel):
    session_id: str
    artifact_id: str
    code: str = Field(max_length=200_000)
    lang: Literal["c", "cpp", "py"] | None = None


def _session_pack(session: ChatSession) -> Pack:
    """判题记学习事件用会话所属的课程包（比赛版多课程包）。"""
    try:
        return get_pack(session.pack_id)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, f"会话所属的课程包 {session.pack_id} 不可用：{e}")


def find_artifact(session: ChatSession, artifact_id: str) -> dict | None:
    """会话里 id = artifact_id 的产物（dict，含服务端私有 data）；找不到返回 None。"""
    for m in session.messages:
        for a in m.artifacts or []:
            if isinstance(a, dict) and a.get("id") == artifact_id:
                return a
    return None


def lab_spec(artifact: dict | None) -> dict | None:
    """从产物里取判题需要的东西：{tests, compare, lang, lab_id, time_limit_ms}；不是编程题返回 None。"""
    if not artifact:
        return None
    data = artifact.get("data")
    if not isinstance(data, dict):
        return None
    private = data.get("private")
    if not isinstance(private, dict):
        return None
    tests = private.get("tests")
    if not isinstance(tests, list) or not tests:
        return None
    clean = []
    for i, t in enumerate(tests):
        if not isinstance(t, dict):
            continue
        clean.append(
            {
                "name": str(t.get("name") or f"用例 {i + 1}"),
                "stdin": str(t.get("stdin") or ""),
                "expected": str(t.get("expected") or ""),
                "hidden": bool(t.get("hidden")),
            }
        )
    if not clean:
        return None
    compare = private.get("compare") or data.get("compare") or "trim"
    return {
        "tests": clean,
        "compare": compare if compare in runner.COMPARE_MODES else "trim",
        "lang": data.get("lang") or "cpp",
        "lab_id": data.get("lab_id") or (artifact.get("meta") or {}).get("lab_id"),
        "time_limit_ms": private.get("time_limit_ms") or data.get("time_limit_ms"),
    }


@router.get("/info")
def code_info():
    return runner.info()


@router.post("/run")
async def code_run(body: CodeRunIn):
    """编译并运行一次（自定义 stdin）。返回 RunResult：
    {status, exit_code, stdout, stderr, time_ms, truncated, message, compile_output, compile_ms, error_lines}。"""
    res = await asyncio.to_thread(runner.run, body.code, body.lang, body.stdin)
    return res.to_dict()


@router.post("/submit")
async def code_submit(
    body: CodeSubmitIn,
    db: Session = Depends(get_db),
    uid: str = Depends(current_user_id),
):
    """跑全部用例判题，记 code_result 学习事件（编译通过才记），回包带本节进度 lesson（同 /api/learner/events）。"""
    session = _owned_session(db, body.session_id, uid)
    pack = _session_pack(session)
    artifact = find_artifact(session, body.artifact_id)
    spec = lab_spec(artifact)
    if spec is None:
        raise HTTPException(404, "该产物不是编程题")
    lang = body.lang or spec["lang"]
    try:
        lang = runner.norm_lang(lang)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e

    jr = await asyncio.to_thread(
        runner.judge, body.code, lang, spec["tests"], spec["compare"], spec["time_limit_ms"]
    )
    out = jr.to_dict()

    m_out = None
    if jr.status == "ok":
        payload = {"artifact_id": body.artifact_id, "lab_id": spec["lab_id"], "passed": jr.passed, "total": jr.total}
        art_topic = ((artifact or {}).get("meta") or {}).get("topic_id")
        topic_id = lessons.event_topic(pack, session, art_topic, payload)
        ev, mastery = learner.record_event(
            db,
            pack_id=pack.id,
            profile_id=session.profile_id,
            kind="code_result",
            topic_id=topic_id,
            payload=payload,
            session_id=session.id,
            alpha=lessons.event_alpha(session, "code_result", topic_id),
            user_id=uid,
        )
        out["event_id"] = ev.id
        out["new_badges"] = getattr(ev, "new_badges", None) or []
        if mastery is not None:
            p = ev.payload or {}
            m_out = {
                **_mastery_out(mastery, pack).model_dump(mode="json"),
                "before": p.get("mastery_before", mastery.score),
                "after": p.get("mastery_after", mastery.score),
            }
    out["mastery"] = m_out
    out["lesson"] = (
        lessons.lesson_state(db, pack, session) if session.topic_id else None
    )
    return out
