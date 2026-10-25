from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, field_serializer


class TimestampedOut(BaseModel):
    """数据库里的时间是 naive UTC，输出时标上时区，前端才能按本地时间显示。"""

    @field_serializer("created_at", "updated_at", check_fields=False)
    def _utc(self, dt: datetime) -> str:
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.isoformat().replace("+00:00", "Z")


class LessonStepOut(BaseModel):
    id: str
    label: str
    kind: str


class ProfileOut(BaseModel):
    id: str
    name: str
    audience: str
    modalities: list[str]
    theme: str
    composer_hint: str = ""               # 首页输入框提示文字（课程包 profile 配置）
    lesson_steps: list[LessonStepOut] = []


class TopicOut(BaseModel):
    id: str
    title: str
    summary: str
    number: str = ""                      # 节号，如 "5.5"（syllabus 写死的 number）
    optional: bool = False                # 选学节
    prerequisites: list[str] = []
    open: bool = True                     # 老师是否开放了这一节（topic_visibility；没有记录 = 开放）


class ChapterOut(BaseModel):
    id: str
    index: int = 0                        # 章序（课程包里的位置，从 1 起）
    number: int | None = None             # 显示用的章号（syllabus 的 number；数据结构版与 index 相同）
    title: str
    book_pages: list[int] = []            # 本章教材印刷页码 [起, 止]；没有为空
    topics: list[TopicOut]


class TopicRef(BaseModel):
    """会话 / 地图 / 事件里引用知识点的统一形状。"""

    id: str
    title: str
    number: str
    optional: bool = False                # 选学节
    chapter_index: int                    # 章在课程包里的位置（从 1 起）
    chapter_number: int | None = None     # 显示用的章号
    chapter_title: str


class PackOut(BaseModel):
    id: str
    name: str
    description: str
    default_profile: str
    profiles: list[ProfileOut]


class SessionCreate(BaseModel):
    profile_id: str | None = None  # 缺省 = 课程包唯一的 profile（pack.default_profile）
    topic_id: str | None = None  # 非空 = 按路线上课；同一知识点已有上课会话时直接返回它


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
    topic_id: str | None = None
    topic: TopicRef | None = None
    created_at: datetime
    updated_at: datetime


class SessionDetail(SessionOut):
    messages: list[MessageOut]
    lesson: dict | None = None  # learner.lesson.lesson_state()；自由提问为 null


class SessionList(BaseModel):
    """游标分页：next_cursor 为 null 表示没有更多。"""

    items: list[SessionOut]
    next_cursor: str | None = None


class SessionPatch(BaseModel):
    title: str


class TtsIn(BaseModel):
    text: str
    profile_id: str | None = None


class WorkspaceIn(BaseModel):
    """学生发消息时右侧工作区正显示的产物与它的实时状态（iframe 的 WIDGET_STATE）。"""

    artifact_id: str
    summary: str | None = None             # 一句话状态，如"第 3 题 / 6，本题已答：选了 B，答错"
    detail: dict[str, str] | None = None   # 中文标签 → 值（可多行），如 {"本题作答": "选了 B（错，正确答案 C）"}


class ChatIn(BaseModel):
    session_id: str
    text: str | None = None  # None = 让智能体主动开场
    voice: bool = False  # 这条消息是不是语音输入（用户按麦克风说出来的）
    intent: Literal["chat", "summary"] = "chat"  # summary = 上课会话练习结算后请求小结（text 为 null）
    workspace: WorkspaceIn | None = None  # 右侧工作区正在看的产物；找不到对应产物时后端忽略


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
