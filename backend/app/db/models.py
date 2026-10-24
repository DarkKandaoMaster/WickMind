"""关系数据：会话、消息、学习事件、知识点掌握度。

角色与班级：users.role（student / teacher）、users.class_id → classes；老师布置的预习 / 作业在 assignments。
账号（users / auth_tokens）可选：未登录时各表 user_id 为 NULL，行为与单机单用户一致；
学习画像按 (user_id, pack_id, profile_id, topic_id) 记——换学段、换账号互不干扰。
向量索引不在这里（见 rag/），放 data/index/。
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


# 消息内容约定：这两种 user 消息是系统触发的（开场 / 上课小结），不进模型历史、不在接口里输出
KICKOFF_MARKER = "__kickoff__"
SUMMARY_MARKER = "__lesson_summary__"
HIDDEN_MARKERS = (KICKOFF_MARKER, SUMMARY_MARKER)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _uuid() -> str:
    return uuid.uuid4().hex


class Base(DeclarativeBase):
    pass


class ChatSession(Base):
    __tablename__ = "chat_sessions"
    __table_args__ = {"mysql_charset": "utf8mb4"}

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    # 所属账号；NULL = 本机未登录使用。注册时 NULL 的行并入新账号（auth/service.register）
    user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    pack_id: Mapped[str] = mapped_column(String(64))
    profile_id: Mapped[str] = mapped_column(String(64))
    # 空 = 自由提问；非空 = 按路线上课，绑定 syllabus 里的一个知识点。
    # 同一 (user_id, pack_id, profile_id, topic_id) 只有一个上课会话（由 learner/lesson.find_lesson_session 保证）
    topic_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    title: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)

    messages: Mapped[list["Message"]] = relationship(
        back_populates="session", cascade="all, delete-orphan", order_by="Message.seq"
    )


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (Index("ix_messages_session_seq", "session_id", "seq"), {"mysql_charset": "utf8mb4"})

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    session_id: Mapped[str] = mapped_column(ForeignKey("chat_sessions.id", ondelete="CASCADE"))
    seq: Mapped[int] = mapped_column(Integer)
    role: Mapped[str] = mapped_column(String(16))  # user / assistant
    content: Mapped[str] = mapped_column(Text)
    # 工作区产物（动画/练习/代码/绘本）与引用，结构由 agent 决定
    artifacts: Mapped[list | None] = mapped_column(JSON, nullable=True)
    citations: Mapped[list | None] = mapped_column(JSON, nullable=True)
    # 这条消息是不是语音输入（仅 user 消息有意义），可空，老数据一律当 False
    voice: Mapped[bool | None] = mapped_column(Boolean, default=False, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)

    session: Mapped[ChatSession] = relationship(back_populates="messages")


class LearnerEvent(Base):
    """学习过程事件：答题、完成动画、运行代码……learner/ 据此更新掌握度。"""

    __tablename__ = "learner_events"
    __table_args__ = {"mysql_charset": "utf8mb4"}

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)  # NULL = 未登录
    session_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    pack_id: Mapped[str] = mapped_column(String(64))
    profile_id: Mapped[str] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(32))  # quiz_result / artifact_opened / code_run ...
    topic_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    payload: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class Mastery(Base):
    """知识点掌握度，0~1，按学段隔离。"""

    __tablename__ = "mastery"
    __table_args__ = (
        # 注意：唯一索引里 NULL 互不相等，未登录（user_id NULL）的行靠 learner.service 先查后插保证唯一
        Index("ux_mastery_user_pack_profile_topic", "user_id", "pack_id", "profile_id", "topic_id", unique=True),
        {"mysql_charset": "utf8mb4"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)  # NULL = 未登录
    pack_id: Mapped[str] = mapped_column(String(64))
    profile_id: Mapped[str] = mapped_column(String(64), default="")
    topic_id: Mapped[str] = mapped_column(String(64))
    score: Mapped[float] = mapped_column(Float, default=0.0)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)


def _lower_username(ctx) -> str:
    return (ctx.get_current_parameters().get("username") or "").lower()


class User(Base):
    """账号：用户名 + 密码（密码只存 scrypt 哈希，见 auth/passwords.py）。

    username 存原样（显示用）；username_lower 是它的小写，带唯一索引——用户名不区分大小写，
    查找与唯一性都靠它（SQLite 比较区分大小写、MySQL 默认不区分，不能依赖 username 本身的唯一索引）。
    """

    __tablename__ = "users"
    __table_args__ = (
        Index("ux_users_username_lower", "username_lower", unique=True),
        {"mysql_charset": "utf8mb4"},
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    username: Mapped[str] = mapped_column(String(32), unique=True)
    username_lower: Mapped[str | None] = mapped_column(String(32), nullable=True, default=_lower_username)
    password_hash: Mapped[str] = mapped_column(String(255))
    profile_id: Mapped[str | None] = mapped_column(String(64), nullable=True)  # 学段偏好
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    # 角色：student（默认）/ teacher（命令行 scripts/invite.py set-role 设；阶段三由邀请码决定）
    role: Mapped[str] = mapped_column(String(16), default="student", server_default="student")
    # 姓名（班级视图显示用，2～20 字）；没填时界面显示 username
    display_name: Mapped[str | None] = mapped_column(String(40), nullable=True)
    # 学生所在班级（classes.id）；老师一般为空（老师名下的班级见 classes.teacher_id）
    class_id: Mapped[str | None] = mapped_column(String(32), nullable=True)


ROLES = ("student", "teacher")


class Class(Base):
    """班级：一个老师可以有多个班；学生经 users.class_id 归属一个班。"""

    __tablename__ = "classes"
    __table_args__ = (Index("ix_classes_teacher", "teacher_id"), {"mysql_charset": "utf8mb4"})

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(100))
    teacher_id: Mapped[str] = mapped_column(String(32))
    pack_id: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


ASSIGNMENT_KINDS = ("preview", "homework")


class Assignment(Base):
    """老师布置的课前预习 / 课后作业：一份绑一个知识点。完成情况不存表，现算（assignments/service.progress）。"""

    __tablename__ = "assignments"
    __table_args__ = (
        Index("ix_assignments_teacher", "teacher_id"),
        Index("ix_assignments_class", "class_id"),
        {"mysql_charset": "utf8mb4"},
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    pack_id: Mapped[str] = mapped_column(String(64))
    teacher_id: Mapped[str] = mapped_column(String(32))
    class_id: Mapped[str | None] = mapped_column(String(32), nullable=True)  # 空 = 该老师所有班级
    kind: Mapped[str] = mapped_column(String(16))  # preview / homework
    title: Mapped[str] = mapped_column(String(200))
    topic_id: Mapped[str] = mapped_column(String(64))
    required_steps: Mapped[list] = mapped_column(JSON)  # lesson_steps 的 id，是该节 steps 的子集
    require_code_pass: Mapped[bool] = mapped_column(Boolean, default=False)
    min_mastery: Mapped[float | None] = mapped_column(Float, nullable=True)
    note: Mapped[str] = mapped_column(Text, default="")
    opens_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)  # naive UTC；空 = 立即开放
    due_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)    # naive UTC；空 = 不设截止
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)


class AuthToken(Base):
    """登录令牌：Cookie 里是明文 token，库里只存它的 sha256。"""

    __tablename__ = "auth_tokens"
    __table_args__ = (Index("ix_auth_tokens_user", "user_id"), {"mysql_charset": "utf8mb4"})

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
