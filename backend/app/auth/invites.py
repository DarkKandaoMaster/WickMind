"""注册邀请码（阶段三，方案 §7）：建码 / 列码 / 禁用 / 注册时校验并消费。

- 码：8 位大写字母数字，去掉容易看错的 0/O/1/I；输入大小写不敏感、去首尾空格（normalize_code）。
- 老师码：class_id 为空，默认只能用 1 次；学生码：必须带班级，默认 300 次。
- 能用 = 未禁用、used_count < max_uses、未过期（expires_at 空 = 不过期，naive UTC）。
- 消费（consume）在注册的同一事务里：`UPDATE … SET used_count = used_count + 1 WHERE code = … AND used_count < max_uses
  AND 未禁用 AND 未过期`，影响 0 行 = 失效（并发抢最后一个名额只有一个人成功）。
"""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import or_, select, update as sa_update
from sqlalchemy.orm import Session

from ..db.models import INVITE_ROLES, Class, InviteCode

ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # 去掉 0 / O / 1 / I
CODE_LEN = 8
DEFAULT_MAX_USES = {"teacher": 1, "student": 300}
MAX_USES_LIMIT = 10000
EXPIRES_DAYS_LIMIT = 3650
NOTE_MAX = 200
INVALID_MESSAGE = "邀请码不对或已失效"


class InviteError(Exception):
    """带 HTTP 状态码的邀请码错误（路由层转 HTTPException，命令行打印 message）。"""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _naive(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.astimezone(timezone.utc).replace(tzinfo=None) if dt.tzinfo else dt


def _iso(dt: datetime | None) -> str | None:
    dt = _naive(dt)
    return dt.isoformat() + "Z" if dt else None


def normalize_code(code: str | None) -> str:
    return (code or "").strip().upper()


def new_code() -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(CODE_LEN))


def is_usable(inv: InviteCode, now: datetime | None = None) -> bool:
    now = now or _utcnow()
    if inv.disabled or (inv.used_count or 0) >= (inv.max_uses or 0):
        return False
    return inv.expires_at is None or _naive(inv.expires_at) > now


def invite_out(inv: InviteCode) -> dict:
    """InviteOut = {code, role, class_id, max_uses, used_count, expires_at, disabled, note, created_at, remaining}。"""
    used = int(inv.used_count or 0)
    return {
        "code": inv.code,
        "role": inv.role,
        "class_id": inv.class_id,
        "max_uses": int(inv.max_uses or 0),
        "used_count": used,
        "expires_at": _iso(inv.expires_at),
        "disabled": bool(inv.disabled),
        "note": inv.note or "",
        "created_at": _iso(inv.created_at),
        "remaining": max(0, int(inv.max_uses or 0) - used),
    }


# ---------------------------------------------------------------- 建 / 列 / 禁用
def create_invite(
    db: Session,
    role: str,
    *,
    class_id: str | None = None,
    created_by: str | None = None,
    max_uses: int | None = None,
    expires_in_days: int | None = None,
    note: str = "",
) -> InviteCode:
    """建一个码并提交。学生码必须带存在的班级；老师码不带班级。参数不对 → InviteError(422 / 404)。"""
    if role not in INVITE_ROLES:
        raise InviteError(422, f"角色只能是 {' / '.join(INVITE_ROLES)}")
    if role == "student":
        if not class_id:
            raise InviteError(422, "学生邀请码必须指定班级")
        if db.get(Class, class_id) is None:
            raise InviteError(404, "班级不存在")
    else:
        class_id = None
    if max_uses is None:
        max_uses = DEFAULT_MAX_USES[role]
    if not (1 <= int(max_uses) <= MAX_USES_LIMIT):
        raise InviteError(422, f"可用次数要在 1～{MAX_USES_LIMIT} 之间")
    expires_at = None
    if expires_in_days is not None:
        if not (1 <= int(expires_in_days) <= EXPIRES_DAYS_LIMIT):
            raise InviteError(422, f"有效天数要在 1～{EXPIRES_DAYS_LIMIT} 之间")
        expires_at = _utcnow() + timedelta(days=int(expires_in_days))
    note = (note or "").strip()
    if len(note) > NOTE_MAX:
        raise InviteError(422, f"备注最多 {NOTE_MAX} 个字")
    for _ in range(20):  # 32^8 ≈ 1.1e12，撞码几乎不可能，撞了重抽
        code = new_code()
        if db.get(InviteCode, code) is None:
            break
    else:  # pragma: no cover
        raise InviteError(500, "生成邀请码失败，请重试")
    inv = InviteCode(
        code=code, role=role, class_id=class_id, created_by=created_by, max_uses=int(max_uses), used_count=0,
        expires_at=expires_at, disabled=False, note=note, created_at=_utcnow(),
    )
    db.add(inv)
    db.commit()
    return inv


def list_invites(
    db: Session, *, class_id: str | None = None, include_inactive: bool = True, role: str | None = None
) -> list[InviteCode]:
    """按 created_at 倒序。include_inactive=False 时去掉已禁用 / 已用完 / 已过期的。"""
    stmt = select(InviteCode)
    if class_id:
        stmt = stmt.where(InviteCode.class_id == class_id)
    if role:
        stmt = stmt.where(InviteCode.role == role)
    rows = list(db.scalars(stmt.order_by(InviteCode.created_at.desc(), InviteCode.code)))
    if not include_inactive:
        now = _utcnow()
        rows = [r for r in rows if is_usable(r, now)]
    return rows


def get_invite(db: Session, code: str) -> InviteCode | None:
    code = normalize_code(code)
    return db.get(InviteCode, code) if code else None


def disable_invite(db: Session, inv: InviteCode) -> InviteCode:
    inv.disabled = True
    db.commit()
    return inv


# ---------------------------------------------------------------- 注册时用
def peek_usable(db: Session, code: str | None) -> InviteCode:
    """查码（不消费）：不存在 / 禁用 / 用完 / 过期 → InviteError(403)。"""
    inv = get_invite(db, code or "")
    if inv is None or not is_usable(inv):
        raise InviteError(403, INVALID_MESSAGE)
    return inv


def consume(db: Session, code: str) -> None:
    """在调用方的事务里把 used_count + 1（不提交）；条件不满足（并发被别人用完 / 刚禁用 / 刚过期）→ InviteError(403)。"""
    now = _utcnow()
    res = db.execute(
        sa_update(InviteCode)
        .where(
            InviteCode.code == normalize_code(code),
            InviteCode.used_count < InviteCode.max_uses,
            InviteCode.disabled == False,  # noqa: E712
            or_(InviteCode.expires_at.is_(None), InviteCode.expires_at > now),
        )
        .values(used_count=InviteCode.used_count + 1)
        .execution_options(synchronize_session=False)
    )
    if res.rowcount != 1:
        raise InviteError(403, INVALID_MESSAGE)
