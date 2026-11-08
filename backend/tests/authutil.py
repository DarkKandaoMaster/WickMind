"""测试用的账号小工具（强制登录后，几乎每个用例都要先有一个登录账号）。

比赛版（2026-11-06）开放注册，不要邀请码：
- register：POST /api/auth/register（姓名缺省"测试同学"，可带 stage_id / textbook_id）。
- register_ok：注册并断言 200，返回用户对象。
- login：POST /api/auth/login。
"""

from __future__ import annotations

from app.db import base as dbbase

PASSWORD = "secret123"
DEFAULT_NAME = "测试同学"


def db():
    return dbbase.get_session_factory()()


def register(
    c,
    username: str,
    password: str = PASSWORD,
    display_name: str | None = DEFAULT_NAME,
    *,
    stage_id: str | None = None,
    textbook_id: str | None = None,
):
    """POST /api/auth/register，返回响应。"""
    body: dict = {"username": username, "password": password}
    if display_name is not None:
        body["display_name"] = display_name
    if stage_id is not None:
        body["stage_id"] = stage_id
    if textbook_id is not None:
        body["textbook_id"] = textbook_id
    return c.post("/api/auth/register", json=body)


def register_ok(c, username: str, display_name: str | None = DEFAULT_NAME, **kw) -> dict:
    r = register(c, username, display_name=display_name, **kw)
    assert r.status_code == 200, r.text
    return r.json()["user"]


def login(c, username: str, password: str = PASSWORD):
    return c.post("/api/auth/login", json={"username": username, "password": password})
