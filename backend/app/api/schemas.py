from __future__ import annotations

from datetime import datetime, timezone

from pydantic import BaseModel, field_serializer


class TimestampedOut(BaseModel):
    """数据库里的时间是 naive UTC，输出时标上时区，前端才能按本地时间显示。"""

    @field_serializer("created_at", "updated_at", check_fields=False)
    def _utc(self, dt: datetime) -> str:
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.isoformat().replace("+00:00", "Z")


class ProfileOut(BaseModel):
    id: str
    name: str
    audience: str
    modalities: list[str]
    theme: str


class TopicOut(BaseModel):
    id: str
    title: str
    summary: str


class ChapterOut(BaseModel):
    id: str
    title: str
    topics: list[TopicOut]


class PackOut(BaseModel):
    id: str
    name: str
    description: str
    default_profile: str
    profiles: list[ProfileOut]


class SessionCreate(BaseModel):
    profile_id: str


class MessageOut(TimestampedOut):
    id: str
    role: str
    content: str
    artifacts: list | None = None
    citations: list | None = None
    voice: bool | None = None
    created_at: datetime


class SessionOut(TimestampedOut):
    id: str
    pack_id: str
    profile_id: str
    title: str
    created_at: datetime
    updated_at: datetime


class SessionDetail(SessionOut):
    messages: list[MessageOut]


class SessionList(BaseModel):
    """游标分页：next_cursor 为 null 表示没有更多。"""

    items: list[SessionOut]
    next_cursor: str | None = None


class SessionPatch(BaseModel):
    title: str


class TtsIn(BaseModel):
    text: str
    profile_id: str | None = None


class ChatIn(BaseModel):
    session_id: str
    text: str | None = None  # None = 让智能体主动开场
    voice: bool = False  # 这条消息是不是语音输入（用户按麦克风说出来的）


class LearnerEventIn(BaseModel):
    session_id: str
    kind: str
    topic_id: str | None = None
    payload: dict | None = None


class MasteryOut(TimestampedOut):
    topic_id: str
    profile_id: str = ""
    title: str = ""
    score: float
    attempts: int
    updated_at: datetime


class LearnerEventOut(TimestampedOut):
    id: str
    profile_id: str = ""
    kind: str
    topic_id: str | None
    payload: dict | None
    created_at: datetime
