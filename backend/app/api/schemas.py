from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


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


class MessageOut(BaseModel):
    id: str
    role: str
    content: str
    artifacts: list | None = None
    citations: list | None = None
    created_at: datetime


class SessionOut(BaseModel):
    id: str
    pack_id: str
    profile_id: str
    title: str
    created_at: datetime
    updated_at: datetime


class SessionDetail(SessionOut):
    messages: list[MessageOut]


class ChatIn(BaseModel):
    session_id: str
    text: str | None = None  # None = 让智能体主动开场


class LearnerEventIn(BaseModel):
    session_id: str
    kind: str
    topic_id: str | None = None
    payload: dict | None = None


class MasteryOut(BaseModel):
    topic_id: str
    score: float
    attempts: int
    updated_at: datetime


class LearnerEventOut(BaseModel):
    id: str
    kind: str
    topic_id: str | None
    payload: dict | None
    created_at: datetime
