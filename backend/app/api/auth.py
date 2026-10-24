"""账号接口 /api/auth：注册 / 登录 / 登出 / 当前用户（Cookie `wm_session` 会话）。

未登录照常使用全部功能（数据 user_id 为 NULL）；注册时本机未登录数据并入新账号。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..auth import service as auth
from ..db.base import get_db
from ..db.models import User
from ..packs.loader import get_active_pack

router = APIRouter(prefix="/api/auth")


class Credentials(BaseModel):
    username: str
    password: str


class MePatch(BaseModel):
    profile_id: str | None = None


def _user_out(u: User | None) -> dict | None:
    return {"id": u.id, "username": u.username, "profile_id": u.profile_id} if u else None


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
    return {"user": _user_out(user)}


@router.post("/register")
def register(body: Credentials, request: Request, response: Response, db: Session = Depends(get_db)):
    """注册即登录；本机未登录时的会话 / 学习记录并入新账号。重名 409，格式不对 422。"""
    try:
        user = auth.register(db, body.username, body.password)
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
def me(user: User | None = Depends(auth.current_user)):
    return {"user": _user_out(user)}


@router.patch("/me")
def patch_me(body: MePatch, user: User | None = Depends(auth.current_user), db: Session = Depends(get_db)):
    """存 profile 偏好（旧字段，数据结构版只有一个 profile；null 表示清除）。未登录 401，profile 不存在 400。"""
    if user is None:
        raise HTTPException(401, "没有登录")
    if body.profile_id is not None:
        try:
            get_active_pack().profile(body.profile_id)
        except KeyError as e:
            raise HTTPException(400, str(e))
    user.profile_id = body.profile_id
    db.commit()
    return {"user": _user_out(user)}
