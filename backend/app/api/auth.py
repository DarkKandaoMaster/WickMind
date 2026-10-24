"""账号接口 /api/auth：注册 / 登录 / 登出 / 当前用户（Cookie `wm_session` 会话）。

未登录照常使用全部功能（数据 user_id 为 NULL）；注册时本机未登录数据并入新账号。
用户输出 {id, username, display_name, role, class: {id, name} | null, profile_id}（见 _user_out）。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..auth import service as auth
from ..db.base import get_db
from ..db.models import Class, User
from ..packs.loader import get_active_pack

router = APIRouter(prefix="/api/auth")


class Credentials(BaseModel):
    username: str
    password: str


class RegisterBody(Credentials):
    display_name: str | None = None  # 姓名（可选，2～20 字）；阶段三再加 invite_code


class MePatch(BaseModel):
    profile_id: str | None = None
    display_name: str | None = None


def _user_out(u: User | None, db: Session | None = None) -> dict | None:
    """{id, username, display_name, role, class: {id, name} | null, profile_id}。"""
    if u is None:
        return None
    klass = None
    if u.class_id and db is not None:
        c = db.get(Class, u.class_id)
        if c is not None:
            klass = {"id": c.id, "name": c.name}
    return {
        "id": u.id,
        "username": u.username,
        "display_name": u.display_name,
        "role": u.role or "student",
        "class": klass,
        "profile_id": u.profile_id,
    }


def _set_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        auth.COOKIE_NAME,
        token,
        max_age=int(auth.TOKEN_TTL.total_seconds()),
        httponly=True,
        samesite="lax",
        secure=False,  # 本机 http 演示；上 https 时改 True
        path="/",
    )


def _start_session(request: Request, response: Response, db: Session, user: User) -> dict:
    # 同一浏览器重复登录 / 注册：旧令牌作废，只留新的
    auth.revoke_token(db, request.cookies.get(auth.COOKIE_NAME))
    _set_cookie(response, auth.issue_token(db, user.id))
    return {"user": _user_out(user, db)}


@router.post("/register")
def register(body: RegisterBody, request: Request, response: Response, db: Session = Depends(get_db)):
    """注册即登录（角色 student）；本机未登录时的会话 / 学习记录并入新账号。重名 409，格式不对 422。"""
    try:
        user = auth.register(db, body.username, body.password, body.display_name)
    except auth.AuthError as e:
        raise HTTPException(e.status, e.message)
    return _start_session(request, response, db, user)


@router.post("/login")
def login(body: Credentials, request: Request, response: Response, db: Session = Depends(get_db)):
    try:
        user = auth.login(db, body.username, body.password)
    except auth.AuthError as e:
        raise HTTPException(e.status, e.message)
    return _start_session(request, response, db, user)


@router.post("/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    auth.revoke_token(db, request.cookies.get(auth.COOKIE_NAME))
    response.delete_cookie(auth.COOKIE_NAME, path="/", httponly=True, samesite="lax")
    return {"ok": True}


@router.get("/me")
def me(user: User | None = Depends(auth.current_user), db: Session = Depends(get_db)):
    return {"user": _user_out(user, db)}


@router.patch("/me")
def patch_me(body: MePatch, user: User | None = Depends(auth.current_user), db: Session = Depends(get_db)):
    """改 profile 偏好（旧字段，数据结构版只有一个 profile；null 表示清除）/ 姓名（null 或空串表示清除）。
    只改请求体里出现的字段。未登录 401，profile 不存在 400，姓名格式不对 422。"""
    if user is None:
        raise HTTPException(401, "没有登录")
    fields = body.model_fields_set
    if "profile_id" in fields:
        if body.profile_id is not None:
            try:
                get_active_pack().profile(body.profile_id)
            except KeyError as e:
                raise HTTPException(400, str(e))
        user.profile_id = body.profile_id
    if "display_name" in fields:
        try:
            user.display_name = auth.normalize_display_name(body.display_name)
        except auth.AuthError as e:
            raise HTTPException(e.status, e.message)
    db.commit()
    return {"user": _user_out(user, db)}
