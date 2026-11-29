"""账号接口 /api/auth：注册 / 演示账号 / 登录 / 登出 / 当前用户（Cookie `wm_session` 会话）。

比赛版（2026-11-06，施工说明 §5）：开放注册，不要邀请码；`POST /api/auth/demo {stage_id}` 一键进入该学段的演示账号。
本组接口本身不要求登录，但 GET / PATCH /me 未登录 401。
用户输出 {"user": UserOut}，UserOut = {id, username, display_name, stage_id, pack_id, profile_id, textbook_id}。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..auth import service as auth
from ..db.base import get_db
from ..db.models import User
from .schemas import UserOut

router = APIRouter(prefix="/api/auth")


class Credentials(BaseModel):
    username: str
    password: str


class RegisterBody(Credentials):
    display_name: str               # 姓名（必填，2～20 字）
    stage_id: str | None = None     # 学段（catalog 的 stage id）；缺省 = 不设
    textbook_id: str | None = None  # 教材；只给教材时按教材反查学段，只给学段时取该学段第一本


class DemoBody(BaseModel):
    stage_id: str


class MePatch(BaseModel):
    display_name: str | None = None
    stage_id: str | None = None
    textbook_id: str | None = None


def _user_out(u: User | None) -> dict | None:
    if u is None:
        return None
    return UserOut(
        id=u.id, username=u.username, display_name=u.display_name, stage_id=u.stage_id or None,
        pack_id=u.pack_id or None, profile_id=u.profile_id or None, textbook_id=u.textbook_id or None,
    ).model_dump()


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
def register(body: RegisterBody, request: Request, response: Response, db: Session = Depends(get_db)):
    """注册即登录。格式不对 / 学段或教材不认识 422，重名 409。"""
    try:
        user = auth.register(db, body.username, body.password, body.display_name, body.stage_id, body.textbook_id)
    except auth.AuthError as e:
        raise HTTPException(e.status, e.message)
    return _start_session(request, response, db, user)


@router.post("/demo")
def demo(body: DemoBody, request: Request, response: Response, db: Session = Depends(get_db)):
    """演示账号一键进入：建（或复用）demo-<stage_id>，写好学段 / 课程包 / profile / 教材，
    还没有学习记录就种一份（learner.seed），然后登录。学段不认识 422。"""
    try:
        user = auth.ensure_demo_user(db, body.stage_id)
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
def me(user: User = Depends(auth.require_user)):
    """当前用户；未登录 401。"""
    return {"user": _user_out(user)}


@router.patch("/me")
def patch_me(body: MePatch, user: User = Depends(auth.require_user), db: Session = Depends(get_db)):
    """改姓名（null 或空串表示清除）/ 学段 / 教材（按学段推出课程包与 profile 一起写）。只改请求体里出现的字段。

    只给学段：教材换成该学段默认教材（原教材属于新学段就保留）；只给教材：按教材反查学段；都给要对得上。
    未登录 401，姓名格式不对 / 学段或教材不认识 422。
    """
    fields = body.model_fields_set
    try:
        if "display_name" in fields:
            user.display_name = auth.normalize_display_name(body.display_name)
        stage_id = body.stage_id if "stage_id" in fields else None
        textbook_id = body.textbook_id if "textbook_id" in fields else None
        if stage_id and not textbook_id:
            st = auth.stage_target(stage_id)
            if st is not None and user.textbook_id in st.textbooks:
                textbook_id = user.textbook_id
        # 隐藏学段（如大学）不能被新选；账号本来就在这个学段时原样提交不报错
        learning = auth.resolve_learning(stage_id, textbook_id, current_stage=user.stage_id)
    except auth.AuthError as e:
        db.rollback()
        raise HTTPException(e.status, e.message)
    if learning is not None:
        auth.apply_learning(user, *learning)
    db.commit()
    return {"user": _user_out(user)}
