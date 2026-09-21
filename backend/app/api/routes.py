from __future__ import annotations

import json
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..agent import orchestrator
from ..config import get_settings
from ..agent.orchestrator import KICKOFF_MARKER
from ..db.base import get_db
from ..db.models import ChatSession
from ..learner import service as learner
from ..packs.loader import Pack, get_active_pack
from ..speech import asr, tts
from . import schemas

router = APIRouter(prefix="/api")


def _pack() -> Pack:
    return get_active_pack()


@router.get("/health")
def health():
    return {"ok": True}


@router.get("/pack", response_model=schemas.PackOut)
def get_pack(pack: Pack = Depends(_pack)):
    return pack


@router.get("/pack/syllabus/{profile_id}", response_model=list[schemas.ChapterOut])
def get_syllabus(profile_id: str, pack: Pack = Depends(_pack)):
    try:
        pack.profile(profile_id)
    except KeyError as e:
        raise HTTPException(404, str(e))
    out = []
    for ch in pack.chapters:
        topics = [t for t in ch.topics if not t.profiles or profile_id in t.profiles]
        if topics:
            out.append(schemas.ChapterOut(id=ch.id, title=ch.title, topics=[schemas.TopicOut(**t.model_dump()) for t in topics]))
    return out


@router.post("/sessions", response_model=schemas.SessionOut)
def create_session(body: schemas.SessionCreate, db: Session = Depends(get_db), pack: Pack = Depends(_pack)):
    try:
        pack.profile(body.profile_id)
    except KeyError as e:
        raise HTTPException(400, str(e))
    s = ChatSession(pack_id=pack.id, profile_id=body.profile_id)
    db.add(s)
    db.commit()
    return s


@router.get("/sessions", response_model=list[schemas.SessionOut])
def list_sessions(db: Session = Depends(get_db), pack: Pack = Depends(_pack)):
    stmt = select(ChatSession).where(ChatSession.pack_id == pack.id).order_by(ChatSession.updated_at.desc()).limit(50)
    return list(db.scalars(stmt))


@router.get("/sessions/{session_id}", response_model=schemas.SessionDetail)
def get_session(session_id: str, db: Session = Depends(get_db)):
    s = db.get(ChatSession, session_id)
    if not s:
        raise HTTPException(404, "会话不存在")
    data = schemas.SessionOut.model_validate(s, from_attributes=True).model_dump()
    data["messages"] = [
        schemas.MessageOut.model_validate(m, from_attributes=True) for m in s.messages if m.content != KICKOFF_MARKER
    ]
    return data


@router.delete("/sessions/{session_id}")
def delete_session(session_id: str, db: Session = Depends(get_db)):
    s = db.get(ChatSession, session_id)
    if not s:
        raise HTTPException(404, "会话不存在")
    db.delete(s)
    db.commit()
    return {"ok": True}


@router.post("/learner/events")
def post_learner_event(body: schemas.LearnerEventIn, db: Session = Depends(get_db), pack: Pack = Depends(_pack)):
    session = db.get(ChatSession, body.session_id)
    if not session:
        raise HTTPException(404, "会话不存在")
    topic_id = body.topic_id if body.topic_id and pack.topic(body.topic_id) else None
    ev, mastery = learner.record_event(
        db,
        pack_id=pack.id,
        profile_id=session.profile_id,
        kind=body.kind,
        topic_id=topic_id,
        payload=body.payload,
        session_id=session.id,
    )
    return {
        "ok": True,
        "event_id": ev.id,
        "mastery": _mastery_out(mastery, pack) if mastery else None,
    }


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
def get_mastery(profile_id: str | None = None, db: Session = Depends(get_db), pack: Pack = Depends(_pack)):
    """掌握度按学段隔离；不传 profile_id 返回全部学段（每条带 profile_id）。"""
    return [_mastery_out(m, pack) for m in learner.all_mastery(db, pack.id, profile_id)]


@router.delete("/learner/mastery")
def reset_mastery(profile_id: str | None = None, db: Session = Depends(get_db), pack: Pack = Depends(_pack)):
    """清空学习记录（掌握度 + 事件），可只清某个学段。"""
    n = learner.reset(db, pack.id, profile_id)
    return {"ok": True, "deleted": n}


@router.get("/learner/events", response_model=list[schemas.LearnerEventOut])
def get_learner_events(profile_id: str | None = None, db: Session = Depends(get_db), pack: Pack = Depends(_pack)):
    return learner.recent_events(db, pack.id, profile_id)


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
async def chat(body: schemas.ChatIn, db: Session = Depends(get_db), pack: Pack = Depends(_pack)):
    session = db.get(ChatSession, body.session_id)
    if not session:
        raise HTTPException(404, "会话不存在")
    if session.pack_id != pack.id:
        raise HTTPException(400, "会话属于另一个课程包")
    text = body.text.strip() if body.text else None
    if body.text is not None and not text:
        raise HTTPException(400, "消息不能为空")

    async def gen() -> AsyncIterator[str]:
        try:
            async for ev in orchestrator.respond(db, session, pack, text):
                yield _sse(ev)
        except Exception as e:  # noqa: BLE001 —— 流已经开始，只能把错误当事件发出去
            yield _sse({"type": "error", "message": f"{type(e).__name__}: {e}"})

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
