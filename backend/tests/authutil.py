"""测试用的账号 / 邀请码小工具（阶段三强制登录后，几乎每个用例都要先有一个登录账号）。

- make_invite：直接往库里插邀请码（绕过"学生码必须带班级"的校验，方便造"没有班级的学生"）。
- register：用邀请码注册（不给码就现造一个：默认学生码、不绑班级）；姓名缺省"测试同学"。
- bootstrap_class：直接在库里建一个老师账号 + 他名下的班级（不走 HTTP），给 conftest 的 client / teacher_client 用。
"""

from __future__ import annotations

from datetime import datetime

from app.auth import invites
from app.auth.passwords import hash_password
from app.db import base as dbbase
from app.db.models import Class, InviteCode, User

PASSWORD = "secret123"
DEFAULT_NAME = "测试同学"


def db():
    return dbbase.get_session_factory()()


def make_invite(
    role: str = "student",
    class_id: str | None = None,
    *,
    max_uses: int | None = None,
    used_count: int = 0,
    expires_at: datetime | None = None,
    disabled: bool = False,
    created_by: str | None = None,
    note: str = "",
) -> str:
    code = invites.new_code()
    with db() as s:
        s.add(InviteCode(
            code=code, role=role, class_id=class_id, created_by=created_by,
            max_uses=max_uses if max_uses is not None else invites.DEFAULT_MAX_USES[role],
            used_count=used_count, expires_at=expires_at, disabled=disabled, note=note,
        ))
        s.commit()
    return code


def register(
    c,
    username: str,
    password: str = PASSWORD,
    display_name: str | None = DEFAULT_NAME,
    *,
    invite_code: str | None = None,
    role: str = "student",
    class_id: str | None = None,
):
    """POST /api/auth/register，返回响应。invite_code 为 None 时按 role / class_id 现造一个码。"""
    if invite_code is None:
        invite_code = make_invite(role, class_id)
    body = {"username": username, "password": password, "invite_code": invite_code}
    if display_name is not None:
        body["display_name"] = display_name
    return c.post("/api/auth/register", json=body)


def register_ok(c, username: str, display_name: str | None = DEFAULT_NAME, **kw) -> dict:
    r = register(c, username, display_name=display_name, **kw)
    assert r.status_code == 200, r.text
    return r.json()["user"]


def login(c, username: str, password: str = PASSWORD):
    return c.post("/api/auth/login", json={"username": username, "password": password})


def bootstrap_class(teacher_username: str = "test_teacher", class_name: str = "测试班", pack_id: str = "mini-ds") -> tuple[str, str]:
    """直接在库里建老师账号 + 班级，返回 (teacher_id, class_id)。"""
    with db() as s:
        t = User(
            username=teacher_username, username_lower=teacher_username.lower(), password_hash=hash_password(PASSWORD),
            display_name="测试老师", role="teacher",
        )
        s.add(t)
        s.flush()
        k = Class(name=class_name, teacher_id=t.id, pack_id=pack_id)
        s.add(k)
        s.commit()
        return t.id, k.id
