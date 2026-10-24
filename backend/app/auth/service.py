"""账号：注册 / 登录 / 登出 / 当前用户。

- token = secrets.token_urlsafe(32)，放 Cookie `wm_session`；库里只存 sha256（auth_tokens.token_hash），30 天过期。
- 过期令牌在每次登录 / 注册时顺手清掉；读取时过期的一律当未登录。
- 注册时把本机未登录（user_id IS NULL）的会话 / 学习事件 / 掌握度全部并入新账号（messages 经会话关联，不用改）。
- 用户名不区分大小写：users.username_lower（小写副本，唯一索引）负责查找与去重。
- 登录时用户不存在也空跑一次 scrypt（假哈希），失败耗时一致。
- 角色 users.role：注册一律 student，老师由命令行 scripts/invite.py set-role 设；
  依赖 require_user（未登录 401）/ require_teacher（非老师 403）给老师端与作业接口用。
"""

from __future__ import annotations

import hashlib
import re
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException, Request
from sqlalchemy import delete as sa_delete, or_, select, update as sa_update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..db.base import get_db
from ..db.models import AuthToken, ChatSession, LearnerEvent, Mastery, User
from .passwords import hash_password, verify_password

COOKIE_NAME = "wm_session"
TOKEN_TTL = timedelta(days=30)
USERNAME_RE = re.compile(r"^[一-鿿A-Za-z0-9_]{2,20}$")
PASSWORD_MIN, PASSWORD_MAX = 6, 128
DISPLAY_NAME_MIN, DISPLAY_NAME_MAX = 2, 20
# 用户不存在时拿来空跑一次 scrypt 的假哈希（格式合法，永远校验不过；盐与哈希值是多少不影响耗时）
_DUMMY_HASH = "scrypt$" + "00" * 16 + "$" + "00" * 32


class AuthError(Exception):
    """带 HTTP 状态码的账号错误（路由层转成 HTTPException）。"""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def _utcnow() -> datetime:
    """库里的时间一律 naive UTC。"""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _naive(dt: datetime) -> datetime:
    return dt.astimezone(timezone.utc).replace(tzinfo=None) if dt.tzinfo else dt


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------- 校验
def normalize_username(username: str) -> str:
    name = (username or "").strip()
    if not USERNAME_RE.match(name):
        raise AuthError(422, "用户名要 2～20 个字，只能用中文、字母、数字和下划线")
    return name


def check_password(password: str) -> str:
    password = password or ""
    if len(password) < PASSWORD_MIN:
        raise AuthError(422, f"密码至少 {PASSWORD_MIN} 位")
    if len(password) > PASSWORD_MAX:
        raise AuthError(422, f"密码最多 {PASSWORD_MAX} 位")
    return password


def find_user(db: Session, username: str) -> User | None:
    """按 username_lower 查（有唯一索引）；老库迁移时已回填。"""
    return db.scalar(select(User).where(User.username_lower == (username or "").lower()))


# ---------------------------------------------------------------- 注册 / 登录
def normalize_display_name(display_name: str | None) -> str | None:
    """姓名：去首尾空白后 2～20 个字；空 / None → None（界面退回显示用户名）。"""
    name = (display_name or "").strip()
    if not name:
        return None
    if not (DISPLAY_NAME_MIN <= len(name) <= DISPLAY_NAME_MAX) or any(c in name for c in "<>\r\n\t"):
        raise AuthError(422, f"姓名要 {DISPLAY_NAME_MIN}～{DISPLAY_NAME_MAX} 个字")
    return name


def register(db: Session, username: str, password: str, display_name: str | None = None) -> User:
    """新建账号（角色 student）并把本机未登录数据并入它。重名 → AuthError(409)。"""
    name = normalize_username(username)
    password = check_password(password)
    shown = normalize_display_name(display_name)
    if find_user(db, name) is not None:
        raise AuthError(409, "这个用户名已经有人用了")
    user = User(
        username=name, username_lower=name.lower(), password_hash=hash_password(password),
        display_name=shown, role="student",
    )
    db.add(user)
    try:
        db.flush()
        merge_anonymous_data(db, user.id)
        db.commit()
    except IntegrityError:  # 并发注册同名
        db.rollback()
        raise AuthError(409, "这个用户名已经有人用了")
    return user


def login(db: Session, username: str, password: str) -> User:
    """用户名或密码不对都回 401（不区分是哪一个）。

    用户不存在时也对一个固定的假哈希跑一次 scrypt，两种失败耗时一致，不能靠响应时间枚举用户名。
    """
    user = find_user(db, (username or "").strip())
    if user is None:
        verify_password(password or "", _DUMMY_HASH)
        raise AuthError(401, "用户名或密码不对")
    if not verify_password(password or "", user.password_hash):
        raise AuthError(401, "用户名或密码不对")
    return user


def merge_anonymous_data(db: Session, user_id: str) -> None:
    """user_id IS NULL 的会话 / 学习事件 / 掌握度改归 user_id（不提交，由调用方 commit）。

    掌握度同一 (pack, profile, topic) 有冲突（该账号已有行，或未登录行本身重复）时保留分数高的那条。
    """
    # chat_sessions / mastery 的 updated_at 带 onupdate：显式写回原值，并入不改变"最近活动"排序
    db.execute(
        sa_update(ChatSession)
        .where(ChatSession.user_id.is_(None))
        .values(user_id=user_id, updated_at=ChatSession.updated_at)
        .execution_options(synchronize_session=False)
    )
    db.execute(
        sa_update(LearnerEvent)
        .where(LearnerEvent.user_id.is_(None))
        .values(user_id=user_id)
        .execution_options(synchronize_session=False)
    )
    rows = list(db.scalars(select(Mastery).where(or_(Mastery.user_id.is_(None), Mastery.user_id == user_id))))
    best: dict[tuple[str, str, str], Mastery] = {}
    for m in rows:
        key = (m.pack_id, m.profile_id, m.topic_id)
        keep = best.get(key)
        if keep is None:
            best[key] = m
        elif (m.score or 0) > (keep.score or 0):
            db.delete(keep)
            best[key] = m
        else:
            db.delete(m)
    db.flush()  # 先删掉冲突行再改 user_id，免得撞唯一索引
    db.execute(
        sa_update(Mastery)
        .where(Mastery.user_id.is_(None))
        .values(user_id=user_id, updated_at=Mastery.updated_at)
        .execution_options(synchronize_session=False)
    )


# ---------------------------------------------------------------- 令牌
def issue_token(db: Session, user_id: str) -> str:
    """发一个新令牌（顺手清掉所有过期令牌），返回明文 token。"""
    now = _utcnow()
    db.execute(sa_delete(AuthToken).where(AuthToken.expires_at < now))
    token = secrets.token_urlsafe(32)
    db.add(AuthToken(token_hash=_hash_token(token), user_id=user_id, created_at=now, expires_at=now + TOKEN_TTL))
    db.commit()
    return token


def revoke_token(db: Session, token: str | None) -> None:
    if not token:
        return
    db.execute(sa_delete(AuthToken).where(AuthToken.token_hash == _hash_token(token)))
    db.commit()


def user_for_token(db: Session, token: str | None) -> User | None:
    if not token:
        return None
    row = db.get(AuthToken, _hash_token(token))
    if row is None or _naive(row.expires_at) <= _utcnow():
        return None
    return db.get(User, row.user_id)


# ---------------------------------------------------------------- FastAPI 依赖
def current_user(request: Request, db: Session = Depends(get_db)) -> User | None:
    return user_for_token(db, request.cookies.get(COOKIE_NAME))


def current_user_id(user: User | None = Depends(current_user)) -> str | None:
    """当前登录用户的 id；未登录 / 令牌无效或过期 → None（按未登录数据处理）。"""
    return user.id if user is not None else None


def require_user(user: User | None = Depends(current_user)) -> User:
    """必须登录（未登录 / 令牌无效 → 401）。阶段二只挂在老师 / 作业路由上，阶段三挂到全部业务接口。"""
    if user is None:
        raise HTTPException(401, "请先登录")
    return user


def require_teacher(user: User = Depends(require_user)) -> User:
    """必须是老师账号（未登录 401，学生 403）。"""
    if (user.role or "student") != "teacher":
        raise HTTPException(403, "只有老师账号可以使用这个功能")
    return user
