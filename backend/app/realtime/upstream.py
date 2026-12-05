"""上游连接：后端 ↔ OpenAI Realtime（wss）。

协议依据（2026-11-28 官方文档）：
- WebSocket 地址 wss://api.openai.com/v1/realtime?model=<model>，服务端用 `Authorization: Bearer <OPENAI_API_KEY>`；
  GA 接口不要再带 `OpenAI-Beta: realtime=v1`；可选 `OpenAI-Safety-Identifier`（≤128 字符的稳定匿名用户标识）。
  https://developers.openai.com/api/docs/guides/realtime-websocket
- 所有消息都是 JSON 文本帧（音频放在 base64 字段里）。
- GPT-Live（settings.realtime.api = "live"）：wss://api.openai.com/v1/live/sessions（无查询参数，模型在 session.start 里给），
  同样 `Authorization: Bearer`；见 connect_live() 与 live.py。

出网代理：服务器上后端进程环境里有 HTTPS_PROXY（http://127.0.0.1:7890）与 NO_PROXY；本机 Mac 靠 Clash TUN 直连即可。
websockets（≥15）原生支持 HTTP CONNECT 代理（`connect(proxy=…)`）。这里不用它的 proxy=True 自动模式：
macOS 上它会读系统代理设置，Clash 同时登记了 SOCKS 时会选 socks5h（要另装 python-socks）。
改成只认环境变量（与 httpx / openai SDK 的 trust_env 一致）或配置里显式写的地址，见 resolve_proxy()。

测试与离线 mock 替换 `connect`（模块属性）即可：任何有 `send(dict)` / `recv() -> dict` / `close()` 的对象都行。
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import urllib.request
from typing import Any, Protocol
from urllib.parse import urlsplit

log = logging.getLogger("wickmind.realtime")

DEFAULT_HTTP_BASE = "https://api.openai.com/v1"


class UpstreamError(Exception):
    """连不上上游（网络 / 代理 / 鉴权 / 模型不可用）。message 可以给前端看（不含密钥）。"""

    def __init__(self, message: str, code: str = "upstream_unavailable"):
        super().__init__(message)
        self.code = code


class UpstreamClosed(Exception):
    """上游连接已关闭。reason = 关闭帧里的原因（如 "insufficient_quota.credit_balance_exhausted"）。"""

    def __init__(self, message: str = "", reason: str = "", code: int | None = None):
        super().__init__(message or reason)
        self.reason = reason
        self.code = code


def closed_error(e: UpstreamClosed) -> UpstreamError:
    """上游关连接 → 给前端看的错误（按关闭原因分几类，不含密钥）。"""
    reason = (e.reason or str(e) or "").lower()
    if "insufficient_quota" in reason or "credit" in reason or "billing" in reason:
        return UpstreamError("实时语音服务的额度用完了，暂时打不了电话", code="upstream_quota")
    if "rate_limit" in reason or e.code == 1013:
        return UpstreamError("实时语音服务太忙了，请稍后再试", code="upstream_busy")
    if "model" in reason and ("not" in reason or "access" in reason):
        return UpstreamError("这个账号用不了实时语音模型", code="upstream_auth")
    return UpstreamError("实时语音服务断开了")


def _closed(e) -> UpstreamClosed:
    """websockets 的 ConnectionClosed → UpstreamClosed（带上对方的关闭码与原因）。"""
    rcvd = getattr(e, "rcvd", None)
    return UpstreamClosed(str(e), reason=getattr(rcvd, "reason", "") or "", code=getattr(rcvd, "code", None))


class Upstream(Protocol):
    async def send(self, event: dict) -> None: ...

    async def recv(self) -> dict: ...

    async def close(self) -> None: ...


def realtime_url(model: str, url: str = "", base_url: str | None = None) -> str:
    """配置的 url 优先；否则由 OpenAI HTTP base（OPENAI_BASE_URL）推出 wss://…/realtime。"""
    base = (url or "").strip()
    if not base:
        http = (base_url or DEFAULT_HTTP_BASE).rstrip("/")
        if http.startswith("https://"):
            base = "wss://" + http[len("https://") :] + "/realtime"
        elif http.startswith("http://"):
            base = "ws://" + http[len("http://") :] + "/realtime"
        else:
            base = http + "/realtime"
    sep = "&" if "?" in base else "?"
    return f"{base}{sep}model={model}" if "model=" not in base else base


def _env(*names: str) -> str:
    for n in names:
        v = os.environ.get(n)
        if v:
            return v.strip()
    return ""


def resolve_proxy(target_url: str, configured: str = "") -> str | None:
    """连 target_url 要走的代理（None = 直连）。

    configured："none" / "direct" → 直连；"http://…" / "https://…" / "socks5://…" → 用它；
    空 → 读环境变量 HTTPS_PROXY / https_proxy（wss）、HTTP_PROXY（ws）、ALL_PROXY，主机命中 NO_PROXY 时直连。
    """
    conf = (configured or "").strip()
    if conf.lower() in ("none", "direct", "off", "false"):
        return None
    if conf:
        return conf
    parts = urlsplit(target_url)
    host = parts.hostname or ""
    no_proxy = _env("NO_PROXY", "no_proxy")
    if no_proxy and host:
        # proxy_bypass_environment 读环境变量 no_proxy；显式传 proxies 让它用我们读到的值（大小写都认）
        if urllib.request.proxy_bypass_environment(host, {"no": no_proxy}):
            return None
    secure = parts.scheme in ("wss", "https")
    if secure:
        proxy = _env("HTTPS_PROXY", "https_proxy") or _env("ALL_PROXY", "all_proxy")
    else:
        proxy = _env("HTTP_PROXY", "http_proxy") or _env("ALL_PROXY", "all_proxy")
    return proxy or None


def safety_identifier(user_id: str) -> str:
    """OpenAI-Safety-Identifier：账号 id 的 sha256（稳定、不暴露账号）。"""
    return hashlib.sha256(f"wickmind:{user_id}".encode()).hexdigest()


def _redact(url: str | None) -> str:
    """日志里的代理地址去掉可能的账号密码。"""
    if not url:
        return "直连"
    p = urlsplit(url)
    host = p.hostname or ""
    return f"{p.scheme}://{host}{':' + str(p.port) if p.port else ''}"


class WebsocketsUpstream:
    """websockets 库的客户端连接，收发都是 JSON。"""

    def __init__(self, conn: Any):
        self._conn = conn

    async def send(self, event: dict) -> None:
        from websockets.exceptions import ConnectionClosed

        try:
            await self._conn.send(json.dumps(event, ensure_ascii=False))
        except ConnectionClosed as e:
            raise _closed(e) from e

    async def recv(self) -> dict:
        from websockets.exceptions import ConnectionClosed

        while True:
            try:
                raw = await self._conn.recv()
            except ConnectionClosed as e:
                raise _closed(e) from e
            if isinstance(raw, bytes):
                raw = raw.decode("utf-8", "replace")
            try:
                ev = json.loads(raw)
            except json.JSONDecodeError:
                log.warning("上游发来非 JSON 消息（忽略）：%.80s", raw)
                continue
            if isinstance(ev, dict):
                return ev

    async def close(self) -> None:
        try:
            await self._conn.close()
        except Exception:  # noqa: BLE001
            pass


async def connect(*, model: str, user_id: str) -> Upstream:
    """按 settings.realtime 连 OpenAI Realtime。失败抛 UpstreamError（文案可给前端）。"""
    from ..config import get_settings

    settings = get_settings()
    cfg = settings.realtime
    if not settings.openai_api_key:
        raise UpstreamError("服务器没有配置 OpenAI 密钥", code="not_configured")
    url = realtime_url(model, cfg.url, settings.openai_base_url)
    headers = {
        "Authorization": f"Bearer {settings.openai_api_key}",
        "OpenAI-Safety-Identifier": safety_identifier(user_id),
    }
    return await _open(url, headers, "Realtime", cfg.proxy, cfg.connect_timeout_s)


def live_url(url: str = "", base_url: str | None = None) -> str:
    """GPT-Live 的 WebSocket 地址：配置的 live_url 优先；否则由 OpenAI HTTP base 推出 wss://…/live/sessions（无查询参数）。"""
    if (url or "").strip():
        return url.strip()
    http = (base_url or DEFAULT_HTTP_BASE).rstrip("/")
    if http.startswith("https://"):
        return "wss://" + http[len("https://") :] + "/live/sessions"
    if http.startswith("http://"):
        return "ws://" + http[len("http://") :] + "/live/sessions"
    return http + "/live/sessions"


async def connect_live(*, user_id: str) -> Upstream:
    """按 settings.realtime 连 GPT-Live（模型在 session.start 里给，不在 URL 上）。失败抛 UpstreamError。
    安全标识走 session.start 的 safety_identifier 字段（见 live.py），这里只带鉴权头。"""
    from ..config import get_settings

    settings = get_settings()
    cfg = settings.realtime
    if not settings.openai_api_key:
        raise UpstreamError("服务器没有配置 OpenAI 密钥", code="not_configured")
    url = live_url(cfg.live_url, settings.openai_base_url)
    headers = {"Authorization": f"Bearer {settings.openai_api_key}"}
    return await _open(url, headers, "GPT-Live", cfg.proxy, cfg.connect_timeout_s)


async def _open(url: str, headers: dict, label: str, proxy_conf: str, timeout: float) -> Upstream:
    from websockets.asyncio.client import connect as ws_connect
    from websockets.exceptions import InvalidStatus

    proxy = resolve_proxy(url, proxy_conf)
    log.info("连接 %s：%s（代理：%s）", label, url.split("?")[0], _redact(proxy))
    try:
        conn = await ws_connect(
            url,
            additional_headers=headers,
            proxy=proxy,
            open_timeout=timeout,
            max_size=16 * 1024 * 1024,   # 单条事件（音频增量）上限
            ping_interval=20,
            ping_timeout=20,
            close_timeout=3,
            compression=None,             # 音频是 base64，压缩收益小、耗 CPU
        )
    except InvalidStatus as e:
        status = getattr(e.response, "status_code", None)
        body = getattr(e.response, "body", b"") or b""
        log.warning("%s 握手被拒：HTTP %s %.300s", label, status, body.decode("utf-8", "replace") if isinstance(body, bytes) else body)
        if status in (401, 403):
            raise UpstreamError("实时语音服务鉴权失败（密钥或模型权限）", code="upstream_auth") from e
        if status == 429:
            raise UpstreamError("实时语音服务太忙或额度用完了，请稍后再试", code="upstream_busy") from e
        raise UpstreamError(f"实时语音服务拒绝连接（HTTP {status}）") from e
    except TimeoutError as e:
        raise UpstreamError("连接实时语音服务超时（检查服务器网络 / 代理）", code="upstream_timeout") from e
    except Exception as e:  # noqa: BLE001 —— DNS / 代理 / TLS 等
        log.warning("%s 连接失败：%s: %s", label, type(e).__name__, e)
        raise UpstreamError(f"连不上实时语音服务（{type(e).__name__}）") from e
    return WebsocketsUpstream(conn)
