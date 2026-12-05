"""实时语音通话接口。

GET  /api/realtime/status                 通话是否开放、时长上限（要登录）
WS   /api/realtime/ws?session_id=…        通话（协议见 realtime/bridge.py 顶部；settings.realtime.api = "live" 时上游换 GPT-Live，
                                          见 realtime/live.py，对浏览器的协议不变）

WebSocket 不走全局依赖 enforce_login（它按 HTTP 请求写的），这里自己按 Cookie wm_session 取账号：
未登录 / 会话不是本人的 / 学段 profile 不含 voice / 功能关闭 / 同时通话太多 → 先 accept 再发
{type: "error", fatal: true, code, message} 并用 4xxx 关闭码关掉（浏览器拿不到握手失败的原因，所以不在握手阶段拒）。
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass

from fastapi import APIRouter, Depends, Query, WebSocket
from starlette.concurrency import run_in_threadpool

from ..auth.service import COOKIE_NAME, require_user, user_for_token
from ..config import get_settings
from ..db import base as dbbase
from ..db.models import ChatSession, User
from ..packs.loader import get_pack
from ..realtime import bridge as rtbridge
from ..realtime import live as rtlive
from ..realtime import prompt as rtprompt
from ..realtime import upstream as rtupstream

log = logging.getLogger("wickmind.realtime")

router = APIRouter(prefix="/api/realtime", tags=["realtime"])

# 进程内通话登记：每个账号同时只能有一通，全站不超过 max_concurrent
_ACTIVE: dict[str, int] = {}
_ACTIVE_LOCK = asyncio.Lock()


def is_live(cfg) -> bool:
    """settings.realtime.api == "live"：上游用 GPT-Live（realtime/live.py），否则 OpenAI Realtime（realtime/bridge.py）。"""
    return (cfg.api or "").strip().lower() == "live"


@dataclass
class Refusal(Exception):
    code: str
    message: str
    close_code: int


@router.get("/status")
def status(user: User = Depends(require_user)):
    cfg = get_settings().realtime
    return {"enabled": cfg.enabled, "max_seconds": cfg.max_call_seconds, "idle_seconds": cfg.idle_timeout_seconds}


def _prepare(token: str | None, session_id: str) -> rtprompt.CallContext:
    """鉴权 + 读会话 + 拼指令（同步，跑在线程池里）。"""
    cfg = get_settings().realtime
    with dbbase.get_session_factory()() as db:
        user = user_for_token(db, token)
        if user is None:
            raise Refusal("unauthorized", "请先登录", 4401)
        s = db.get(ChatSession, session_id) if session_id else None
        if s is None or s.user_id != user.id:
            raise Refusal("not_found", "会话不存在", 4404)
        try:
            pack = get_pack(s.pack_id)
        except Exception as e:  # noqa: BLE001
            raise Refusal("not_found", f"课程包 {s.pack_id} 加载不了", 4404) from e
        profile = pack.profile(s.profile_id) if pack.has_profile(s.profile_id) else pack.profile(pack.default_profile)
        if "voice" not in profile.modalities:
            raise Refusal("voice_disabled", "这个学段没有开语音通话", 4403)
        ctx = rtprompt.CallContext(
            user_id=user.id, session_id=s.id, pack=pack, profile=profile, topic_id=s.topic_id,
            textbook_id=s.textbook_id, lesson_id=s.lesson_id,
        )
        if is_live(cfg):
            ctx.instructions, ctx.delegate_instructions = rtprompt.build_live_instructions(db, pack, profile, s)
        else:
            ctx.instructions = rtprompt.build_instructions(db, pack, profile, s)
        ctx.history = rtprompt.history_items(s, cfg.history_turns)
        return ctx


async def _register(user_id: str) -> None:
    cfg = get_settings().realtime
    async with _ACTIVE_LOCK:
        if _ACTIVE.get(user_id):
            raise Refusal("busy", "你已经在和小灯通话了（别的页面），先挂断那一通", 4409)
        if sum(_ACTIVE.values()) >= cfg.max_concurrent:
            raise Refusal("busy", "现在和小灯通话的人太多了，请稍后再试", 4409)
        _ACTIVE[user_id] = 1


async def _unregister(user_id: str) -> None:
    async with _ACTIVE_LOCK:
        _ACTIVE.pop(user_id, None)


async def _refuse(ws: WebSocket, code: str, message: str, close_code: int) -> None:
    try:
        await ws.send_json({"type": "error", "code": code, "message": message, "fatal": True})
        await ws.close(code=close_code)
    except Exception:  # noqa: BLE001
        pass


@router.websocket("/ws")
async def realtime_ws(ws: WebSocket, session_id: str = Query("")):
    await ws.accept()
    cfg = get_settings().realtime
    if not cfg.enabled:
        await _refuse(ws, "disabled", "实时通话没有开放", 4403)
        return
    try:
        ctx = await run_in_threadpool(_prepare, ws.cookies.get(COOKIE_NAME), session_id)
        await _register(ctx.user_id)
    except Refusal as r:
        await _refuse(ws, r.code, r.message, r.close_code)
        return
    except Exception:  # noqa: BLE001
        log.exception("准备通话失败")
        await _refuse(ws, "server_error", "服务器出错了", 1011)
        return

    up = None
    bridge = None
    reason = "server_error"
    try:
        try:
            if is_live(cfg):
                up = await rtupstream.connect_live(user_id=ctx.user_id)
                bridge = rtlive.LiveBridge(ws, up, ctx, cfg)
            else:
                up = await rtupstream.connect(model=cfg.model, user_id=ctx.user_id)
                bridge = rtbridge.CallBridge(ws, up, ctx, cfg)
            await bridge.configure()
        except rtupstream.UpstreamError as e:
            await _refuse(ws, e.code, str(e), 4502)
            bridge = None
            return
        log.info("通话开始：user=%s session=%s profile=%s 上游=%s", ctx.user_id, ctx.session_id, ctx.profile.id,
                 "live" if is_live(cfg) else "realtime")
        reason = await bridge.run()
    except Exception:  # noqa: BLE001
        log.exception("通话出错")
        reason = "server_error"
    finally:
        if bridge is not None:
            await bridge.finish(reason)
            log.info("通话结束：user=%s 原因=%s 落库 %d 条", ctx.user_id, reason, bridge.log.saved)
            if isinstance(bridge, rtlive.LiveBridge) and reason != "upstream_closed":
                await bridge.close_upstream()
        if up is not None:
            await up.close()
        await _unregister(ctx.user_id)
        try:
            await ws.close(code=1000)
        except Exception:  # noqa: BLE001
            pass
