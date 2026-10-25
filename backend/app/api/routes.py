from __future__ import annotations

import base64
import json
import threading
from collections.abc import AsyncIterator
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy import and_, delete as sa_delete, exists, or_, select, update as sa_update
from sqlalchemy.orm import Session

from ..agent import orchestrator
from ..agent.generators.base import public_artifact
from ..auth.service import current_user_id, require_user
from ..config import get_settings
from ..db.base import get_db
from ..db.models import HIDDEN_MARKERS, ChatSession, Message, User
from ..learner import lesson as lessons
from ..learner import report as reports
from ..learner import service as learner
from ..live import service as live_service
from ..packs.loader import Pack, get_active_pack
from ..speech import asr, tts
from . import schemas

router = APIRouter(prefix="/api")

# 强制登录（main.py 的全局依赖 enforce_login）：除 /health、/pack 外都要登录，current_user_id 必有值。
# 数据隔离：会话与学习记录一律按 current_user_id 过滤，访问别人的会话一律 404（不暴露"存在但无权"）。


def _pack() -> Pack:
    return get_active_pack()


# 上课会话"先查后插"：同一 (账号, profile, 知识点) 并发创建（前端双击 / StrictMode 双发）会建出两个，
# 进程内串行化这一段（单机单进程部署足够）。
_LESSON_CREATE_LOCK = threading.Lock()


def _owned_session(db: Session, session_id: str, user_id: str) -> ChatSession:
    s = db.get(ChatSession, session_id)
    if s is None or s.user_id != user_id:
        raise HTTPException(404, "会话不存在")
    return s


@router.get("/health")
def health():
    return {"ok": True}


@router.get("/pack", response_model=schemas.PackOut)
def get_pack(pack: Pack = Depends(_pack)):
    return pack


@router.get("/pack/syllabus/{profile_id}", response_model=list[schemas.ChapterOut])
def get_syllabus(profile_id: str, pack: Pack = Depends(_pack), db: Session = Depends(get_db)):
    try:
        pack.profile(profile_id)
    except KeyError as e:
        raise HTTPException(404, str(e))
    nums = pack.topic_numbers(profile_id)
    opened = live_service.topic_open_map(db, pack.id)  # 节开放状态（课堂版 §B），没记录 = 开放
    out = []
    for ci, ch in enumerate(pack.chapters, start=1):
        topics = [t for t in ch.topics if t.id in nums]
        if topics:
            out.append(
                schemas.ChapterOut(
                    id=ch.id,
                    index=ci,
                    number=pack.chapter_number(ch),
                    title=ch.title,
                    book_pages=list(ch.book_pages),
                    topics=[
                        schemas.TopicOut(
                            id=t.id, title=t.title, summary=t.summary, number=nums[t.id][1], optional=t.optional,
                            prerequisites=pack.prerequisites_for(profile_id, t), open=opened.get(t.id, True),
                        )
                        for t in topics
                    ],
                )
            )
    return out


@router.get("/pack/topics/{topic_id}/notes")
def get_topic_notes(topic_id: str, pack: Pack = Depends(_pack)):
    """本节讲义要点：课程包 docs/<topic_id>.md 原文（免登录，GET /api/pack* 已放行）。
    只认 syllabus 里有的知识点（顺带挡住路径穿越）；没有这一节或没有讲义文件 → 404。"""
    topic = pack.topic(topic_id)
    if topic is None:
        raise HTTPException(404, "没有这个知识点")
    path = pack.dir / "docs" / f"{topic.id}.md"
    if not path.is_file():
        raise HTTPException(404, "这一节还没有讲义要点")
    return {"topic_id": topic.id, "title": topic.title, "markdown": path.read_text(encoding="utf-8")}


def _session_out(s: ChatSession, pack: Pack) -> schemas.SessionOut:
    """会话摘要（列表 / 详情 / 改名共用）：上课会话带知识点引用（节号取 syllabus 的 number）。"""
    out = schemas.SessionOut.model_validate(s, from_attributes=True)
    ref = pack.topic_ref(s.profile_id, s.topic_id) if s.topic_id else None
    out.topic = schemas.TopicRef(**ref) if ref else None
    return out


@router.post("/sessions", response_model=schemas.SessionOut)
def create_session(
    body: schemas.SessionCreate,
    db: Session = Depends(get_db),
    pack: Pack = Depends(_pack),
    user: User = Depends(require_user),
):
    """新建会话。带 topic_id = 上课会话：同一 (账号, profile, 知识点) 已有就直接返回已有的，不新建。
    profile_id 可省略（= 课程包唯一的 profile）。学生访问老师没开放的节 403（老师不受限）。"""
    uid = user.id
    try:
        body.profile_id = pack.profile(body.profile_id).id
    except KeyError as e:
        raise HTTPException(400, str(e))
    topic_id = (body.topic_id or "").strip() or None
    if not topic_id:
        s = ChatSession(user_id=uid, pack_id=pack.id, profile_id=body.profile_id)
        db.add(s)
        db.commit()
        return _session_out(s, pack)
    if not pack.has_topic(body.profile_id, topic_id):
        raise HTTPException(400, f"课程包里没有知识点 {topic_id}")
    if (user.role or "student") != "teacher" and not live_service.is_topic_open(db, pack.id, topic_id):
        raise HTTPException(403, "老师还没开放这一节")
    existing = lessons.find_lesson_session(db, pack.id, body.profile_id, topic_id, uid)
    if existing is not None:
        return _session_out(existing, pack)
    with _LESSON_CREATE_LOCK:
        db.rollback()  # 结束之前的读事务，锁内的重查才看得到别的请求刚提交的会话（MySQL 可重复读）
        existing = lessons.find_lesson_session(db, pack.id, body.profile_id, topic_id, uid)
        if existing is not None:
            return _session_out(existing, pack)
        s = ChatSession(
            user_id=uid, pack_id=pack.id, profile_id=body.profile_id, topic_id=topic_id, title=pack.topic(topic_id).title
        )
        db.add(s)
        db.commit()
    return _session_out(s, pack)


def _naive_utc(dt: datetime) -> datetime:
    """库里的时间列是 naive UTC；游标两端统一成 naive 再比较。"""
    return dt.astimezone(timezone.utc).replace(tzinfo=None) if dt.tzinfo else dt


def _encode_cursor(s: ChatSession) -> str:
    raw = f"{_naive_utc(s.updated_at).isoformat()}|{s.id}"
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def _decode_cursor(cursor: str) -> tuple[datetime, str]:
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode()
        at_str, sep, sid = raw.rpartition("|")
        if not sep or not sid:
            raise ValueError("游标格式不对")
        return _naive_utc(datetime.fromisoformat(at_str)), sid
    except Exception:  # noqa: BLE001 —— 任何解析失败都当成坏游标
        raise HTTPException(400, "游标无效")


@router.get("/sessions", response_model=schemas.SessionList)
def list_sessions(
    limit: int = Query(30),
    cursor: str | None = Query(None),
    db: Session = Depends(get_db),
    pack: Pack = Depends(_pack),
    uid: str = Depends(current_user_id),
):
    """游标分页（updated_at DESC, id DESC）。

    自由提问：只有开场、没有真正用户消息的不进列表；上课会话：开过场（有任何消息）就进列表。
    """
    limit = max(1, min(limit, 100))
    has_user_msg = (
        exists()
        .where(Message.session_id == ChatSession.id)
        .where(Message.role == "user")
        .where(Message.content.not_in(HIDDEN_MARKERS))
    )
    has_any_msg = exists().where(Message.session_id == ChatSession.id)
    stmt = select(ChatSession).where(
        ChatSession.pack_id == pack.id,
        learner.owner(ChatSession.user_id, uid),
        or_(has_user_msg, and_(ChatSession.topic_id.is_not(None), has_any_msg)),
    )
    if cursor:
        c_at, c_id = _decode_cursor(cursor)
        stmt = stmt.where(
            or_(
                ChatSession.updated_at < c_at,
                and_(ChatSession.updated_at == c_at, ChatSession.id < c_id),
            )
        )
    stmt = stmt.order_by(ChatSession.updated_at.desc(), ChatSession.id.desc()).limit(limit + 1)
    rows = list(db.scalars(stmt))
    next_cursor = _encode_cursor(rows[limit - 1]) if len(rows) > limit else None
    return schemas.SessionList(
        items=[_session_out(s, pack) for s in rows[:limit]],
        next_cursor=next_cursor,
    )


def _message_out(m) -> schemas.MessageOut:
    """消息输出：产物一律走公开版本（编程题的隐藏用例 / 参考答案只留在库里，服务端判题读库）。"""
    out = schemas.MessageOut.model_validate(m, from_attributes=True)
    if out.artifacts:
        out.artifacts = [public_artifact(a) for a in out.artifacts]
    return out


@router.get("/sessions/{session_id}", response_model=schemas.SessionDetail)
def get_session(
    session_id: str, db: Session = Depends(get_db), pack: Pack = Depends(_pack), uid: str = Depends(current_user_id)
):
    s = _owned_session(db, session_id, uid)
    data = _session_out(s, pack).model_dump()
    data["messages"] = [_message_out(m) for m in s.messages if m.content not in HIDDEN_MARKERS]
    data["lesson"] = lessons.lesson_state(db, pack, s) if s.pack_id == pack.id else None
    return data


@router.patch("/sessions/{session_id}", response_model=schemas.SessionOut)
def rename_session(
    session_id: str,
    body: schemas.SessionPatch,
    db: Session = Depends(get_db),
    pack: Pack = Depends(_pack),
    uid: str = Depends(current_user_id),
):
    """改标题。刻意不动 updated_at——改名不该把会话顶到列表最前。

    updated_at 有 onupdate，Core update 会自动给它塞新值，所以显式把原值写回去。
    """
    s = _owned_session(db, session_id, uid)
    title = (body.title or "").strip()[:200]
    if not title:
        raise HTTPException(400, "标题不能为空")
    db.execute(
        sa_update(ChatSession)
        .where(ChatSession.id == session_id)
        .values(title=title, updated_at=s.updated_at)
        .execution_options(synchronize_session=False)
    )
    db.commit()
    db.refresh(s)
    return _session_out(s, pack)


@router.delete("/sessions/{session_id}")
def delete_session(session_id: str, db: Session = Depends(get_db), uid: str = Depends(current_user_id)):
    """删会话 + 该会话的消息。

    SQLite 默认不开外键约束，MySQL 的 ON DELETE CASCADE 也只在有外键时生效，
    所以显式先删 messages，不依赖数据库级联。
    learner_events.session_id 保留不动（只是指向一个已删除的会话），
    学习记录按 (user, pack, profile, topic) 统计，不靠 session_id 关联。
    """
    _owned_session(db, session_id, uid)
    db.execute(sa_delete(Message).where(Message.session_id == session_id))
    db.execute(sa_delete(ChatSession).where(ChatSession.id == session_id))
    db.commit()
    return {"ok": True}


@router.post("/learner/events")
def post_learner_event(
    body: schemas.LearnerEventIn,
    db: Session = Depends(get_db),
    pack: Pack = Depends(_pack),
    uid: str = Depends(current_user_id),
):
    """记学习事件。返回 {ok, event_id, mastery: {…MasteryOut, before, after} | null, lesson: LessonState | null}。

    知识点取值见 lesson.event_topic：只接受课程包里的知识点；上课会话里缺省 / 越界 / 与产物不符的记到本节知识点上。
    本节的闯关练习用更大的平滑系数（lesson.event_alpha）。
    """
    session = _owned_session(db, body.session_id, uid)
    topic_id = lessons.event_topic(pack, session, body.topic_id, body.payload)
    ev, mastery = learner.record_event(
        db,
        pack_id=pack.id,
        profile_id=session.profile_id,
        kind=body.kind,
        topic_id=topic_id,
        payload=body.payload,
        session_id=session.id,
        alpha=lessons.event_alpha(session, body.kind, topic_id),
        user_id=uid,
    )
    m_out = None
    if mastery is not None:
        p = ev.payload or {}
        m_out = {
            **_mastery_out(mastery, pack).model_dump(mode="json"),
            "before": p.get("mastery_before", mastery.score),
            "after": p.get("mastery_after", mastery.score),
        }
    lesson = lessons.lesson_state(db, pack, session) if session.topic_id and session.pack_id == pack.id else None
    return {"ok": True, "event_id": ev.id, "mastery": m_out, "lesson": lesson}


def _mastery_out(m, pack: Pack) -> schemas.MasteryOut:
    t = pack.topic(m.topic_id)
    return schemas.MasteryOut(
        topic_id=m.topic_id,
        profile_id=m.profile_id,
        title=t.title if t else m.topic_id,
        score=m.score,
        attempts=m.attempts,
        updated_at=m.updated_at,
    )


@router.get("/learner/mastery", response_model=list[schemas.MasteryOut])
def get_mastery(
    profile_id: str | None = None,
    db: Session = Depends(get_db),
    pack: Pack = Depends(_pack),
    uid: str = Depends(current_user_id),
):
    """掌握度（每条带 profile_id；数据结构版只有一个 profile，不传就是全部）。"""
    return [_mastery_out(m, pack) for m in learner.all_mastery(db, pack.id, profile_id, user_id=uid)]


@router.delete("/learner/mastery")
def reset_mastery(
    profile_id: str | None = None,
    db: Session = Depends(get_db),
    pack: Pack = Depends(_pack),
    uid: str = Depends(current_user_id),
):
    """清空当前账号的学习记录（掌握度 + 事件）。"""
    n = learner.reset(db, pack.id, profile_id, user_id=uid)
    return {"ok": True, "deleted": n}


def _check_profile(pack: Pack, profile_id: str | None) -> str:
    """profile_id 缺省 = 课程包唯一的 profile（pack.default_profile）；不存在 404。返回实际的 profile id。"""
    try:
        return pack.profile(profile_id).id
    except KeyError as e:
        raise HTTPException(404, str(e))


@router.get("/learner/map")
def get_learner_map(
    profile_id: str | None = None,
    db: Session = Depends(get_db),
    pack: Pack = Depends(_pack),
    uid: str = Depends(current_user_id),
):
    """学习地图：章（章号 / 教材页码）/ 节（节号 / 选学）/ 掌握度 / 状态（mastered > current > next > learning > ready，不锁节）
    + 建议 + 最近的学习。"""
    profile_id = _check_profile(pack, profile_id)
    return lessons.learner_map(db, pack, profile_id, uid)


@router.get("/learner/overview")
def get_learner_overview(
    profile_id: str | None = None,
    db: Session = Depends(get_db),
    pack: Pack = Depends(_pack),
    uid: str = Depends(current_user_id),
):
    """首页三卡（继续上课 / 下一节 / 该复习了）+ 已掌握 / 总节数。"""
    profile_id = _check_profile(pack, profile_id)
    return lessons.overview(db, pack, profile_id, uid)


@router.get("/learner/report")
def get_learner_report(
    profile_id: str | None = None,
    days: int = Query(7, ge=1, le=90),
    db: Session = Depends(get_db),
    pack: Pack = Depends(_pack),
    user: User = Depends(require_user),
):
    """一页学习报告：最近 days 天（按本机本地日期，含今天）的练习、编程通过率、掌握度变化、每日活动、小灯的话。纯规则生成。"""
    profile_id = _check_profile(pack, profile_id)
    return reports.build_report(
        db, pack, profile_id, days=days, user_id=user.id, username=user.username
    )


@router.get("/learner/events", response_model=list[schemas.LearnerEventOut])
def get_learner_events(
    profile_id: str | None = None,
    db: Session = Depends(get_db),
    pack: Pack = Depends(_pack),
    uid: str = Depends(current_user_id),
):
    return learner.recent_events(db, pack.id, profile_id, user_id=uid)


# ---------------------------------------------------------------- 语音
@router.get("/speech/status")
def speech_status():
    """ASR 模型是否已加载（前端据此把麦克风按钮标成"准备中"）+ 朗读引擎配置。"""
    sp = get_settings().speech
    return {**asr.status(), "tts_engine": sp.tts_engine, "tts_fallback_seconds": sp.tts_fallback_seconds}


@router.post("/speech/asr")
async def speech_asr(file: UploadFile = File(...)):
    """浏览器录音（webm/ogg/mp4/wav）→ 文字。"""
    audio = await file.read()
    if len(audio) < 200:
        raise HTTPException(400, "录音太短")
    suffix = ""
    if file.filename and "." in file.filename:
        suffix = "." + file.filename.rsplit(".", 1)[-1].lower()[:5]
    elif file.content_type:
        suffix = {"audio/webm": ".webm", "audio/ogg": ".ogg", "audio/mp4": ".m4a", "audio/wav": ".wav"}.get(
            file.content_type.split(";")[0], ".webm"
        )
    try:
        return await asr.transcribe(audio, suffix)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(500, f"识别失败：{type(e).__name__}: {e}")


@router.post("/speech/tts")
async def speech_tts(body: schemas.TtsIn, pack: Pack = Depends(_pack)):
    """开始朗读一段回答：缓存命中给静态 mp3 URL，否则起后台合成任务、给流式 URL。"""
    profile = None
    if body.profile_id:
        try:
            profile = pack.profile(body.profile_id)
        except KeyError:
            profile = None
    try:
        return tts.start(body.text, profile)
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.get("/speech/tts/{job_id}.mp3")
async def speech_tts_stream(job_id: str):
    """边合成边发的 mp3（chunked）。前端走 app/api/speech/tts 的透传 route，rewrites 会整段缓冲。"""
    job = tts.get_job(job_id)
    if job is None:
        raise HTTPException(404, "朗读任务不存在或已过期")
    return StreamingResponse(
        tts.stream(job),
        media_type="audio/mpeg",
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no", "Accept-Ranges": "none"},
    )


def _sse(event: dict) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"


@router.post("/chat")
async def chat(
    body: schemas.ChatIn,
    db: Session = Depends(get_db),
    pack: Pack = Depends(_pack),
    user: User = Depends(require_user),
):
    uid = user.id
    role = user.role or "student"  # 讲义 / 习题工具与老师提示词按角色给
    session = _owned_session(db, body.session_id, uid)
    if session.pack_id != pack.id:
        raise HTTPException(400, "会话属于另一个课程包")
    if body.intent == "summary":
        if not session.topic_id:
            raise HTTPException(400, "只有上课会话可以做小结")
        text = None
    else:
        text = body.text.strip() if body.text else None
        if body.text is not None and not text:
            raise HTTPException(400, "消息不能为空")

    async def gen() -> AsyncIterator[str]:
        try:
            async for ev in orchestrator.respond(
                db, session, pack, text, voice=body.voice, intent=body.intent,
                workspace=body.workspace.model_dump() if body.workspace else None, role=role,
            ):
                if ev.get("type") == "artifact":  # 存库的是完整产物，发给前端的去掉私有字段
                    ev = {**ev, "artifact": public_artifact(ev.get("artifact"))}
                yield _sse(ev)
        except Exception as e:  # noqa: BLE001 —— 流已经开始，只能把错误当事件发出去
            yield _sse({"type": "error", "message": f"{type(e).__name__}: {e}"})

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
