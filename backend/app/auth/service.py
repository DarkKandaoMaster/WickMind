"""账号：注册 / 登录 / 登出 / 当前用户。

- token = secrets.token_urlsafe(32)，放 Cookie `wm_session`；库里只存 sha256（auth_tokens.token_hash），30 天过期。
- 过期令牌在每次登录 / 注册时顺手清掉；读取时过期的一律当未登录。
- 注册必须带邀请码（auth/invites.py）：码决定角色与班级，同一事务里消费一次；码无效 / 用完 / 过期 / 禁用 → 403。
- 用户名不区分大小写：users.username_lower（小写副本，唯一索引）负责查找与去重。
- 登录时用户不存在也空跑一次 scrypt（假哈希），失败耗时一致。
- 强制登录（阶段三）：main.py 给全部路由挂全局依赖 enforce_login，/api/* 除 is_public_path 列的例外一律要登录（401 "请先登录"）；
  current_user_id / require_user 必有用户，require_teacher 再要求老师角色（学生 403）。
"""

from __future__ import annotations

import hashlib
import re
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException, Request
from sqlalchemy import delete as sa_delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..db.base import get_db
from ..db.models import AuthToken, User
from . import invites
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


def register(db: Session, username: str, password: str, display_name: str | None, invite_code: str | None) -> User:
    """用邀请码新建账号：角色与班级取自邀请码，同一事务里 used_count + 1。

    格式不对 422（用户名 / 密码 / 姓名，姓名必填）→ 邀请码无效 403 → 重名 409（先验码再查重名，没码的人探不出用户名）。
    """
    name = normalize_username(username)
    password = check_password(password)
    shown = normalize_display_name(display_name)
    if shown is None:
        raise AuthError(422, "请填写姓名")
    try:
        inv = invites.peek_usable(db, invite_code)
    except invites.InviteError as e:
        raise AuthError(e.status, e.message)
    if find_user(db, name) is not None:
        raise AuthError(409, "这个用户名已经有人用了")
    user = User(
        username=name, username_lower=name.lower(), password_hash=hash_password(password),
        display_name=shown, role=inv.role, class_id=inv.class_id if inv.role == "student" else None,
    )
    db.add(user)
    try:
        db.flush()
        invites.consume(db, inv.code)
        db.commit()
    except invites.InviteError as e:  # 并发：最后一个名额被别人抢先用掉 / 刚被禁用
        db.rollback()
        raise AuthError(e.status, e.message)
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
    """Cookie 里的令牌对应的用户；没有 / 失效 → None。只给 enforce_login 与 /api/auth/* 判断用，业务路由用 require_user。"""
    return user_for_token(db, request.cookies.get(COOKIE_NAME))


def is_public_path(method: str, path: str) -> bool:
    """不用登录就能访问的接口（契约 §2）：/api 以外的路径、GET /api/health、/api/auth/*、GET /api/pack[/…]、GET /api/code/info。
    /api/media/* 是挂载的静态文件（不是路由，全局依赖本来就管不到），也开放（文件名是随机 id）。"""
    if not (path == "/api" or path.startswith("/api/")):
        return True
    if path.startswith("/api/auth/") or path.startswith("/api/media/"):
        return True
    if method in ("GET", "HEAD"):
        return path in ("/api/health", "/api/pack", "/api/code/info") or path.startswith("/api/pack/")
    return False


def enforce_login(request: Request, user: User | None = Depends(current_user)) -> None:
    """全局依赖（main.py 挂到 FastAPI(dependencies=…)）：/api/* 未登录 → 401 "请先登录"，例外见 is_public_path。"""
    if user is None and not is_public_path(request.method, request.url.path):
        raise HTTPException(401, "请先登录")


def require_user(user: User | None = Depends(current_user)) -> User:
    """必须登录（未登录 / 令牌无效 → 401）。"""
    if user is None:
        raise HTTPException(401, "请先登录")
    return user


def current_user_id(user: User = Depends(require_user)) -> str:
    """当前登录用户的 id（必有；未登录在这之前就 401 了）。"""
    return user.id


def require_teacher(user: User = Depends(require_user)) -> User:
    """必须是老师账号（未登录 401，学生 403）。"""
    if (user.role or "student") != "teacher":
        raise HTTPException(403, "只有老师账号可以使用这个功能")
    return user
