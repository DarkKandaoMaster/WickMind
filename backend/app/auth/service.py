"""账号：注册 / 登录 / 登出 / 当前用户。

- token = secrets.token_urlsafe(32)，放 Cookie `wm_session`；库里只存 sha256（auth_tokens.token_hash），30 天过期。
- 过期令牌在每次登录 / 注册时顺手清掉；读取时过期的一律当未登录。
- 比赛版（2026-11-06）开放注册，不要邀请码；注册时可带学段 stage_id / 教材 textbook_id，按 stage_target() 推出
  pack_id / profile_id 一起写进 users。演示账号 demo-<stage_id>（ensure_demo_user）一键进入。
- 隐藏学段（catalog.yaml `hidden: true`，如大学）：不能被新选——注册、演示账号、改学段拿它（或它的教材）一律 422；
  已经在这个学段的老账号照常登录、照常用（PATCH /me 原样提交自己当前的隐藏学段也放行）。
- 用户名不区分大小写：users.username_lower（小写副本，唯一索引）负责查找与去重。
- 登录时用户不存在也空跑一次 scrypt（假哈希），失败耗时一致。
- 强制登录（阶段三）：main.py 给全部路由挂全局依赖 enforce_login，/api/* 除 is_public_path 列的例外一律要登录（401 "请先登录"）；
  current_user_id / require_user 必有用户。
"""

from __future__ import annotations

import hashlib
import logging
import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException
from starlette.requests import HTTPConnection
from sqlalchemy import delete as sa_delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..db.base import get_db
from ..db.models import AuthToken, LearnerEvent, User
from .passwords import hash_password, verify_password

COOKIE_NAME = "wm_session"
TOKEN_TTL = timedelta(days=30)
USERNAME_RE = re.compile(r"^[一-鿿A-Za-z0-9_]{2,20}$")
PASSWORD_MIN, PASSWORD_MAX = 6, 128
DISPLAY_NAME_MIN, DISPLAY_NAME_MAX = 2, 20
# 用户不存在时拿来空跑一次 scrypt 的假哈希（格式合法，永远校验不过；盐与哈希值是多少不影响耗时）
_DUMMY_HASH = "scrypt$" + "00" * 16 + "$" + "00" * 32
# 演示账号：用户名 demo-<stage_id>（带连字符，注册接口的用户名规则不允许连字符，不会和真实账号撞名），密码固定
DEMO_PREFIX = "demo-"
DEMO_PASSWORD = "demo123456"

log = logging.getLogger("wickmind")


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


# ---------------------------------------------------------------- 学段 → 课程包 / profile / 教材
@dataclass(frozen=True)
class StageInfo:
    id: str
    name: str
    pack_id: str
    profile_id: str
    textbooks: tuple[str, ...]  # 这个学段可选的教材 id，第一本是默认
    hidden: bool = False        # catalog.yaml 里 hidden: true（不能被新选，老账号照常用）


def stage_table() -> dict[str, StageInfo]:
    """学段表 {stage_id: StageInfo}，来自 packs/catalog.yaml（packs.loader.load_catalog，已校验：
    课程包 / profile 不存在的学段、不属于该学段的教材都被丢掉）。catalog 读不到时为空表（学段一律"不认识"）。"""
    try:
        from ..packs.loader import load_catalog

        cat = load_catalog()
    except Exception as e:  # noqa: BLE001 —— catalog 写坏了也不能挡住登录
        log.warning("packs/catalog.yaml 读取失败：%s: %s", type(e).__name__, e)
        return {}
    return {st.id: StageInfo(st.id, st.name, st.pack, st.profile, tuple(st.textbooks), st.hidden) for st in cat.stages}


def stage_target(stage_id: str) -> StageInfo | None:
    """学段 → (课程包, profile, 可选教材)。未知学段返回 None。"""
    return stage_table().get((stage_id or "").strip())


def resolve_learning(
    stage_id: str | None, textbook_id: str | None, *, current_stage: str | None = None
) -> tuple[StageInfo, str | None] | None:
    """注册 / 改资料时把 (stage_id?, textbook_id?) 规整成 (学段, 教材)：

    - 都没给 → None（不动账号的学段）；
    - 只给教材 → 按教材反查学段；
    - 只给学段 → 教材取该学段第一本（没有就 None）；
    - 都给了 → 教材必须属于该学段。
    学段 / 教材不认识、两者对不上 → 422。隐藏学段当"不认识"（422），
    除非它就是账号当前的学段 current_stage（老账号原样提交自己的学段 / 教材不报错）。
    """
    stage_id = (stage_id or "").strip() or None
    textbook_id = (textbook_id or "").strip() or None
    if stage_id is None and textbook_id is None:
        return None
    table = {k: v for k, v in stage_table().items() if not v.hidden or (current_stage and k == current_stage)}
    if stage_id is None:
        st = next((x for x in table.values() if textbook_id in x.textbooks), None)
        if st is None:
            raise AuthError(422, f"没有这本教材：{textbook_id}")
        return st, textbook_id
    st = table.get(stage_id)
    if st is None:
        raise AuthError(422, f"没有这个学段：{stage_id}")
    if textbook_id is None:
        return st, (st.textbooks[0] if st.textbooks else None)
    if textbook_id not in st.textbooks:
        raise AuthError(422, f"教材 {textbook_id} 不属于学段 {st.name}")
    return st, textbook_id


def apply_learning(user: User, stage: StageInfo, textbook_id: str | None) -> None:
    """把学段 / 课程包 / profile / 教材写到账号上（不提交）。"""
    user.stage_id = stage.id
    user.pack_id = stage.pack_id
    user.profile_id = stage.profile_id
    user.textbook_id = textbook_id


def register(
    db: Session,
    username: str,
    password: str,
    display_name: str | None,
    stage_id: str | None = None,
    textbook_id: str | None = None,
) -> User:
    """开放注册（不要邀请码）：格式不对 422（用户名 / 密码 / 姓名，姓名必填；学段 / 教材不认识）→ 重名 409。"""
    name = normalize_username(username)
    password = check_password(password)
    shown = normalize_display_name(display_name)
    if shown is None:
        raise AuthError(422, "请填写姓名")
    learning = resolve_learning(stage_id, textbook_id)
    if find_user(db, name) is not None:
        raise AuthError(409, "这个用户名已经有人用了")
    user = User(
        username=name, username_lower=name.lower(), password_hash=hash_password(password), display_name=shown,
    )
    if learning is not None:
        apply_learning(user, *learning)
    db.add(user)
    try:
        db.commit()
    except IntegrityError:  # 并发注册同名
        db.rollback()
        raise AuthError(409, "这个用户名已经有人用了")
    return user


def demo_username(stage_id: str) -> str:
    return f"{DEMO_PREFIX}{stage_id}"


def ensure_demo_user(db: Session, stage_id: str, *, seed: bool = True) -> User:
    """建（或复用）学段 stage_id 的演示账号 demo-<stage_id>（密码 DEMO_PASSWORD，姓名"<学段名>演示"）。

    每次都把学段 / 课程包 / profile 写回该学段（教材不属于该学段时换成默认教材）；
    seed 为真且该账号还没有任何学习事件时，种一份确定性的学习记录（learner.seed.seed_demo_history）。
    学段不认识或是隐藏学段 → 422（已建好的隐藏学段演示账号仍能用密码登录）。
    """
    st = stage_target(stage_id)
    if st is None or st.hidden:
        raise AuthError(422, f"没有这个学段：{stage_id}")
    uname = demo_username(st.id)
    user = find_user(db, uname)
    if user is None:
        user = User(
            username=uname, username_lower=uname.lower(), password_hash=hash_password(DEMO_PASSWORD),
            display_name=f"{st.name}演示"[:DISPLAY_NAME_MAX],
        )
        db.add(user)
        try:
            db.flush()
        except IntegrityError:  # 并发：别的请求刚建好
            db.rollback()
            user = find_user(db, uname)
            if user is None:
                raise
    textbook = user.textbook_id if user.textbook_id in st.textbooks else (st.textbooks[0] if st.textbooks else None)
    apply_learning(user, st, textbook)
    db.commit()
    if seed and db.scalar(select(LearnerEvent.id).where(LearnerEvent.user_id == user.id).limit(1)) is None:
        from ..learner.seed import seed_demo_history

        try:
            seed_demo_history(db, user, st.pack_id, st.profile_id)
        except Exception as e:  # noqa: BLE001 —— 种不出学习记录也照样能登录
            db.rollback()
            log.warning("演示账号 %s 种学习记录失败：%s: %s", uname, type(e).__name__, e)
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
def current_user(request: HTTPConnection, db: Session = Depends(get_db)) -> User | None:
    """Cookie 里的令牌对应的用户；没有 / 失效 → None。只给 enforce_login 与 /api/auth/* 判断用，业务路由用 require_user。"""
    return user_for_token(db, request.cookies.get(COOKIE_NAME))


def is_public_path(method: str, path: str) -> bool:
    """不用登录就能访问的接口（比赛版施工说明 §5）：/api 以外的路径、GET /api/health、/api/auth/*、GET /api/catalog、
    GET /api/pack[/…]、GET /api/code/info。
    /api/media/* 是挂载的静态文件（不是路由，全局依赖本来就管不到），也开放（文件名是随机 id）。"""
    if not (path == "/api" or path.startswith("/api/")):
        return True
    if path.startswith("/api/auth/") or path.startswith("/api/media/"):
        return True
    if method in ("GET", "HEAD"):
        return path in ("/api/health", "/api/pack", "/api/catalog", "/api/code/info") or path.startswith("/api/pack/")
    return False


def enforce_login(request: HTTPConnection, user: User | None = Depends(current_user)) -> None:
    """全局依赖（main.py 挂到 FastAPI(dependencies=…)）：/api/* 未登录 → 401 "请先登录"，例外见 is_public_path。
    WebSocket（/api/realtime/ws）不在这里拦：握手阶段抛 HTTPException 浏览器拿不到原因，由接口自己按 Cookie 鉴权后
    发错误事件再关（api/realtime.py）。参数类型用 HTTPConnection 是为了 WebSocket 路由也能解析这个全局依赖。"""
    if request.scope.get("type") == "websocket":
        return
    if user is None and not is_public_path(request.scope.get("method", "GET"), request.url.path):
        raise HTTPException(401, "请先登录")


def require_user(user: User | None = Depends(current_user)) -> User:
    """必须登录（未登录 / 令牌无效 → 401）。"""
    if user is None:
        raise HTTPException(401, "请先登录")
    return user


def current_user_id(user: User = Depends(require_user)) -> str:
    """当前登录用户的 id（必有；未登录在这之前就 401 了）。"""
    return user.id
