"""一次通话：浏览器 WebSocket ↔ 后端 ↔ OpenAI Realtime。

浏览器 → 后端
  二进制帧                 麦克风音频：PCM16 小端、24 kHz、单声道（与上游 audio/pcm rate 24000 一致，后端只做 base64）
  {"type": "interrupt", "item_id"?, "audio_end_ms"?}
                           学生插话 / 点"打断"：后端发 response.cancel（有回答在进行时）+ conversation.item.truncate
                           （item_id = 正在播放的小灯回答，audio_end_ms = 已经播出去的毫秒数）
  {"type": "mute", "muted"} 静音（后端丢掉音频帧并清空上游输入缓冲）
  {"type": "hangup"}        挂断

后端 → 浏览器（JSON 文本帧；只转前端用得到的，绝不转密钥和原始 session 配置）
  ready {max_seconds, idle_seconds, sample_rate}           上游会话配置好、可以说话了
  speech_started / speech_stopped {item_id}                上游 VAD：学生开始 / 停止说话（speech_started 时前端停播）
  user_transcript_delta {item_id, delta} / user_transcript {item_id, text, failed?}
  response_started {response_id}
  assistant_item {item_id, response_id}                    小灯的一段回答开始（之后的 citation 已经发过的挂在它上面）
  audio {item_id, delta}                                   PCM16 24 kHz base64
  audio_done {item_id}
  assistant_transcript_delta {item_id, delta} / assistant_transcript {item_id, text}
  response_done {response_id, status}
  tool {name, status: start|done, hits?}                   检索中 / 检索完
  citation {citation}                                      出处（与文字问答的 citation 同结构），挂到下一段小灯回答
  artifact {artifact}                                      小灯调 show_demo 放的现成演示（公开版产物，与文字问答的 artifact 同结构）；
                                                           前端换下当前显示的演示（同一通话里同一知识点再放会重发同一个产物）
  error {code, message, fatal}
  ended {reason, message, saved}                           通话结束（之后后端关连接）

转写落库：学生每句话（输入转写）与小灯每段回答（输出转写）按对话顺序写进该会话的 messages（source = "realtime"，
学生的 voice = True，小灯的带检索出处）。上游事件顺序不保证"学生转写完成"早于"小灯回答"，所以按 conversation 里
item 的先后排队（TranscriptLog），队头完成才写；队头卡住（转写失败 / 太慢）超时后用已有文字或跳过。
通话里放的演示（完整产物）挂在它之后的那段小灯回答的 artifacts 上（和 citation 一样）；那段没落成消息（被打断、没有文字）
就顺延到下一条小灯消息，挂断时还没挂上的单独补一条小灯消息（content = 演示标题）。
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any

from starlette.concurrency import run_in_threadpool
from starlette.websockets import WebSocket, WebSocketDisconnect

from ..agent.generators.base import public_artifact
from ..config import RealtimeConfig
from ..db import base as dbbase
from ..db.models import ChatSession, Message, _now
from . import prompt as rtprompt
from .upstream import Upstream, UpstreamClosed, UpstreamError, closed_error

log = logging.getLogger("wickmind.realtime")

SAMPLE_RATE = 24000
MAX_AUDIO_FRAME = 256 * 1024       # 单个浏览器音频帧上限（字节），约 5 s
HEAD_STUCK_SECONDS = 12            # 队头转写卡住多久后放弃等待
CONFIGURE_TIMEOUT = 15             # 等 session.updated
DEMO_DEDUP_SECONDS = 30            # 同一知识点的演示这么久内已经放过，show_demo 不再重放
# 这些上游错误是正常竞态（学生插话时回答已经结束 / 工具结果回来时学生已经开始新一轮），不打扰前端
BENIGN_ERRORS = {
    "response_cancel_not_active",
    "conversation_already_has_active_response",
    "input_audio_buffer_commit_empty",
    "item_truncate_invalid_item_id",
}

END_MESSAGES = {
    "hangup": "通话已结束",
    "client_gone": "连接断开了",
    "max_duration": "通话时间到了，已自动挂断",
    "idle": "好一会儿没说话，通话已自动结束",
    "upstream_closed": "实时语音服务断开了，请重新拨打",
    "upstream_error": "实时语音服务出错了，请重新拨打",
    "server_error": "服务器出错了，请重新拨打",
}


class ClientGone(Exception):
    pass


class CallEnded(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


# ---------------------------------------------------------------- 转写排队落库
@dataclass
class Entry:
    role: str                      # user / assistant
    item_id: str
    text: str = ""                 # 增量累计（完成时换成最终文本）
    done: bool = False
    citations: list[dict] = field(default_factory=list)
    artifacts: list[dict] = field(default_factory=list)   # 通话里放的演示（完整产物 dict），只有小灯的段有
    interrupted: bool = False
    since: float = field(default_factory=time.monotonic)


class TranscriptLog:
    """按 conversation 顺序排队的转写；flush() 把队头已完成的写进库。"""

    def __init__(self, ctx: rtprompt.CallContext):
        self.ctx = ctx
        self.entries: list[Entry] = []
        self.by_id: dict[str, Entry] = {}
        self.saved = 0
        self.user_turns = 0
        self.assistant_turns = 0
        self.carry: list[dict] = []   # 挂在没落成消息的小灯段上的演示，顺延给下一条小灯消息
        self._lock = asyncio.Lock()

    def add(self, role: str, item_id: str, citations: list[dict] | None = None,
            artifacts: list[dict] | None = None) -> Entry:
        e = self.by_id.get(item_id)
        if e is None:
            e = Entry(role=role, item_id=item_id, citations=list(citations or []), artifacts=list(artifacts or []))
            self.entries.append(e)
            self.by_id[item_id] = e
        return e

    def get(self, item_id: str | None) -> Entry | None:
        return self.by_id.get(item_id or "")

    def delta(self, item_id: str, role: str, text: str) -> None:
        e = self.get(item_id) or self.add(role, item_id)
        if not e.done:
            e.text += text

    def finish(self, item_id: str, role: str, text: str | None) -> None:
        e = self.get(item_id) or self.add(role, item_id)
        if text is not None:
            e.text = text
        e.done = True

    async def flush(self, *, final: bool = False) -> None:
        async with self._lock:
            rows: list[Entry] = []
            now = time.monotonic()
            while self.entries:
                head = self.entries[0]
                later_done = any(x.done for x in self.entries[1:])
                if not head.done:
                    stuck = later_done and now - head.since > HEAD_STUCK_SECONDS
                    if not (final or stuck):
                        break
                self.entries.pop(0)
                self.by_id.pop(head.item_id, None)
                if head.text.strip():
                    if head.role == "assistant" and self.carry:
                        head.artifacts = [*self.carry, *head.artifacts]
                        self.carry = []
                    rows.append(head)
                elif head.role == "assistant" and head.artifacts:
                    self.carry.extend(head.artifacts)
            if final and self.carry:
                titles = "、".join(f"《{a.get('title') or '演示'}》" for a in self.carry)
                rows.append(Entry(role="assistant", item_id="demo-carry", text=f"演示{titles}", done=True,
                                  artifacts=self.carry))
                self.carry = []
            if rows:
                await run_in_threadpool(self._write, rows)

    def _write(self, rows: list[Entry]) -> None:
        from sqlalchemy import func, select

        ctx = self.ctx
        with dbbase.get_session_factory()() as db:
            s = db.get(ChatSession, ctx.session_id)
            if s is None or s.user_id != ctx.user_id:
                log.info("会话 %s 已不存在，通话转写不落库", ctx.session_id)
                return
            seq = db.scalar(select(func.max(Message.seq)).where(Message.session_id == ctx.session_id))
            nxt = (seq + 1) if seq is not None else 0
            for e in rows:
                text = e.text.strip()
                if e.role == "assistant" and e.interrupted and not text.endswith(("…", "……")):
                    text += "……"
                db.add(Message(
                    session_id=ctx.session_id, seq=nxt, role=e.role, content=text,
                    citations=(e.citations or None) if e.role == "assistant" else None,
                    artifacts=(e.artifacts or None) if e.role == "assistant" else None,
                    voice=e.role == "user", source="realtime",
                ))
                nxt += 1
                if e.role == "user":
                    self.user_turns += 1
                    if not s.title:
                        s.title = "语音通话"  # 转写不给学生看（和实际说的有出入），标题不取转写原文
                else:
                    self.assistant_turns += 1
            s.updated_at = _now()
            db.commit()
            self.saved += len(rows)


# ---------------------------------------------------------------- 会话配置
# 能收 prompt 的转写模型才拼术语（gpt-transcribe / gpt-live-transcribe / gpt-realtime-whisper 不收或不建议）
PROMPT_TRANSCRIBE_MODELS = ("gpt-4o-transcribe", "gpt-4o-mini-transcribe", "whisper-1")


def transcription_config(cfg: RealtimeConfig, terms: str = "") -> dict | None:
    """terms：课程术语（知识点标题，顿号分隔），追加在配置的转写提示后面。"""
    model = (cfg.transcription_model or "").strip()
    if not model:
        return None
    out: dict[str, Any] = {"model": model}
    lang = (cfg.transcription_language or "").strip()
    if lang:
        # 文档：gpt-transcribe / gpt-live-transcribe 用 languages 数组，其余用 language，两个不能同时给
        if model in ("gpt-transcribe", "gpt-live-transcribe"):
            out["languages"] = [lang]
        else:
            out["language"] = lang
    prompt = cfg.transcription_prompt or ""
    if terms and model in PROMPT_TRANSCRIBE_MODELS:
        prompt += f"课程里常说到的词：{terms}。"
    if prompt and model not in ("gpt-realtime-whisper",):
        out["prompt"] = prompt
    return out


def turn_detection_config(cfg: RealtimeConfig) -> dict | None:
    kind = (cfg.turn_detection or "").strip()
    if kind == "semantic_vad":
        return {"type": "semantic_vad", "eagerness": cfg.vad_eagerness or "auto",
                "create_response": True, "interrupt_response": True}
    if kind == "server_vad":
        return {"type": "server_vad", "threshold": cfg.vad_threshold, "prefix_padding_ms": cfg.vad_prefix_padding_ms,
                "silence_duration_ms": cfg.vad_silence_duration_ms, "create_response": True, "interrupt_response": True}
    return None


def session_update(cfg: RealtimeConfig, ctx: rtprompt.CallContext) -> dict:
    """session.update 事件（字段以 client-events 参考为准）。"""
    pcm = {"type": "audio/pcm", "rate": SAMPLE_RATE}
    audio_in: dict[str, Any] = {
        "format": pcm,
        "transcription": transcription_config(cfg, rtprompt.term_titles(ctx.pack, ctx.profile)),
        "turn_detection": turn_detection_config(cfg),
        "noise_reduction": {"type": cfg.noise_reduction} if cfg.noise_reduction else None,
    }
    session: dict[str, Any] = {
        "type": "realtime",
        "instructions": ctx.instructions,
        "output_modalities": ["audio"],
        "audio": {"input": audio_in, "output": {"format": pcm, "voice": cfg.voice, "speed": cfg.speed}},
        "tools": rtprompt.call_tools(ctx),
        "tool_choice": "auto",
        "max_output_tokens": cfg.max_output_tokens,
    }
    if cfg.reasoning_effort:
        session["reasoning"] = {"effort": cfg.reasoning_effort}
    return {"type": "session.update", "session": session}


GREETING = "（通话刚接通，学生还没说话）用一两句话跟学生打个招呼，说明可以随时问你问题，然后等学生开口。"


# ---------------------------------------------------------------- 桥
class CallBridge:
    def __init__(self, client: WebSocket, upstream: Upstream, ctx: rtprompt.CallContext, cfg: RealtimeConfig):
        self.client = client
        self.up = upstream
        self.ctx = ctx
        self.cfg = cfg
        self.log = TranscriptLog(ctx)
        self.started = time.monotonic()
        self.last_activity = self.started
        self.response_active = False
        self.user_speaking = False
        self.muted = False
        self.pending_citations: list[dict] = []
        self.pending_artifacts: list[dict] = []               # 放过、还没挂到小灯回答上的演示（完整产物）
        self.demo_cache: dict[str, dict] = {}                 # topic_id → 本通话里已生成的演示（重复调用直接复用）
        self.recorded_artifacts: set[str] = set()             # 已记进待落库的演示产物 id（重复放不重复落库）
        self.demo_emitted_at: dict[str, float] = {}           # topic_id → 最近一次发给前端的时刻（monotonic），show_demo 去重用
        self.tool_tasks: dict[str, list[asyncio.Task]] = {}   # response_id → 检索任务
        self.assistant_items: set[str] = set()
        self._send_lock = asyncio.Lock()
        self._client_open = True
        self._bg: set[asyncio.Task] = set()

    # ---- 发给浏览器
    async def emit(self, ev: dict) -> None:
        if not self._client_open:
            return
        async with self._send_lock:
            try:
                await self.client.send_text(json.dumps(ev, ensure_ascii=False))
            except Exception as e:  # noqa: BLE001 —— 浏览器已经走了
                self._client_open = False
                raise ClientGone() from e

    async def _emit_quiet(self, ev: dict) -> None:
        try:
            await self.emit(ev)
        except ClientGone:
            pass

    # ---- 生命周期
    async def configure(self) -> None:
        """发 session.update、等 session.updated；再放进最近的文字历史；需要时让小灯先打招呼。
        上游这时关连接（额度用完、模型无权限……）一律转成 UpstreamError，给前端明确的错误。"""
        try:
            await self._configure()
        except UpstreamClosed as e:
            log.warning("Realtime 配置阶段上游断开：code=%s reason=%s", e.code, e.reason)
            raise closed_error(e) from e

    async def _configure(self) -> None:
        await self.up.send(session_update(self.cfg, self.ctx))
        deadline = time.monotonic() + CONFIGURE_TIMEOUT
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                raise UpstreamError("实时语音服务没有响应（配置会话超时）", code="upstream_timeout")
            try:
                ev = await asyncio.wait_for(self.up.recv(), timeout=left)
            except asyncio.TimeoutError as e:
                raise UpstreamError("实时语音服务没有响应（配置会话超时）", code="upstream_timeout") from e
            t = ev.get("type")
            if t == "session.updated":
                break
            if t == "error":
                err = ev.get("error") or {}
                log.warning("Realtime 会话配置失败：%s %s", err.get("code"), err.get("message"))
                mapped = closed_error(UpstreamClosed(reason=f"{err.get('code') or ''} {err.get('type') or ''}"))
                if mapped.code != "upstream_unavailable":
                    raise mapped
                raise UpstreamError(f"实时语音会话配置失败：{err.get('message') or err.get('code') or '未知错误'}",
                                    code="upstream_config")
        for item in self.ctx.history:
            await self.up.send({"type": "conversation.item.create", "item": item})
        if self.cfg.greet:
            await self.up.send({"type": "conversation.item.create", "item": {
                "type": "message", "role": "system", "content": [{"type": "input_text", "text": GREETING}]}})
            await self.up.send({"type": "response.create"})

    async def run(self) -> str:
        """配置好后三路并行：浏览器 → 上游、上游 → 浏览器、计时。返回结束原因。"""
        await self.emit({
            "type": "ready", "max_seconds": self.cfg.max_call_seconds, "idle_seconds": self.cfg.idle_timeout_seconds,
            "sample_rate": SAMPLE_RATE,
        })
        tasks = [
            asyncio.create_task(self._client_loop(), name="rt-client"),
            asyncio.create_task(self._upstream_loop(), name="rt-upstream"),
            asyncio.create_task(self._watchdog(), name="rt-watchdog"),
        ]
        reason = "server_error"
        try:
            done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for t in done:
                exc = t.exception()
                if isinstance(exc, CallEnded):
                    reason = exc.reason
                elif isinstance(exc, (ClientGone, WebSocketDisconnect)):
                    reason = "client_gone"
                elif isinstance(exc, UpstreamClosed):
                    reason = "upstream_closed"
                    err = closed_error(exc)
                    log.warning("Realtime 通话中上游断开：code=%s reason=%s", exc.code, exc.reason)
                    if err.code != "upstream_unavailable":
                        await self._emit_quiet({"type": "error", "code": err.code, "message": str(err), "fatal": True})
                elif exc is not None:
                    log.error("通话任务 %s 出错", t.get_name(), exc_info=exc)
                    reason = "server_error"
                break
        finally:
            for t in [*tasks, *self._bg]:
                if not t.done():
                    t.cancel()
            await asyncio.gather(*tasks, *self._bg, return_exceptions=True)
        return reason

    async def finish(self, reason: str) -> None:
        """落库剩下的转写、记一条学习事件、通知浏览器。上游与浏览器连接由调用方关。"""
        if self.pending_artifacts:   # 放了演示、之后小灯没再开口：挂断时单独补一条
            self.log.carry.extend(self.pending_artifacts)
            self.pending_artifacts = []
        try:
            await self.log.flush(final=True)
        except Exception:  # noqa: BLE001
            log.exception("通话转写落库失败")
        seconds = round(time.monotonic() - self.started)
        if self.log.user_turns or self.log.assistant_turns:
            try:
                await run_in_threadpool(self._record_call, seconds, reason)
            except Exception:  # noqa: BLE001
                log.warning("记通话学习事件失败", exc_info=True)
        await self._emit_quiet({"type": "ended", "reason": reason, "message": END_MESSAGES.get(reason, "通话已结束"),
                                "saved": self.log.saved, "seconds": seconds})

    def _record_call(self, seconds: int, reason: str) -> None:
        from ..learner import service as learner

        with dbbase.get_session_factory()() as db:
            learner.record_event(
                db, pack_id=self.ctx.pack.id, profile_id=self.ctx.profile.id, kind="voice_call",
                topic_id=self.ctx.topic_id, session_id=self.ctx.session_id, user_id=self.ctx.user_id,
                payload={"seconds": seconds, "user_turns": self.log.user_turns,
                         "assistant_turns": self.log.assistant_turns, "reason": reason},
            )

    # ---- 浏览器 → 上游
    async def _client_loop(self) -> None:
        while True:
            msg = await self.client.receive()
            if msg["type"] == "websocket.disconnect":
                self._client_open = False
                raise ClientGone()
            data = msg.get("bytes")
            if data is not None:
                if self.muted or not data or len(data) > MAX_AUDIO_FRAME or len(data) % 2:
                    continue
                await self.up.send({"type": "input_audio_buffer.append", "audio": base64.b64encode(data).decode("ascii")})
                continue
            raw = msg.get("text")
            if not raw:
                continue
            try:
                ev = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if not isinstance(ev, dict):
                continue
            t = ev.get("type")
            if t == "hangup":
                raise CallEnded("hangup")
            if t == "mute":
                self.muted = bool(ev.get("muted"))
                if self.muted:
                    await self.up.send({"type": "input_audio_buffer.clear"})
            elif t == "interrupt":
                await self._interrupt(ev.get("item_id"), ev.get("audio_end_ms"))

    async def _interrupt(self, item_id: Any, audio_end_ms: Any) -> None:
        self.last_activity = time.monotonic()
        if self.response_active:
            await self.up.send({"type": "response.cancel"})
        if isinstance(item_id, str) and item_id in self.assistant_items and isinstance(audio_end_ms, (int, float)):
            await self.up.send({"type": "conversation.item.truncate", "item_id": item_id, "content_index": 0,
                                "audio_end_ms": max(0, int(audio_end_ms))})
            e = self.log.get(item_id)
            if e is not None:
                e.interrupted = True

    # ---- 上游 → 浏览器
    async def _upstream_loop(self) -> None:
        while True:
            ev = await self.up.recv()
            await self._on_upstream(ev)

    async def _on_upstream(self, ev: dict) -> None:
        t = ev.get("type") or ""
        if t == "response.output_audio.delta":
            await self.emit({"type": "audio", "item_id": ev.get("item_id"), "delta": ev.get("delta") or ""})
        elif t == "response.output_audio.done":
            await self.emit({"type": "audio_done", "item_id": ev.get("item_id")})
        elif t == "response.output_audio_transcript.delta":
            self.log.delta(ev.get("item_id") or "", "assistant", ev.get("delta") or "")
            await self.emit({"type": "assistant_transcript_delta", "item_id": ev.get("item_id"), "delta": ev.get("delta") or ""})
        elif t == "response.output_audio_transcript.done":
            self.log.finish(ev.get("item_id") or "", "assistant", ev.get("transcript"))
            await self.emit({"type": "assistant_transcript", "item_id": ev.get("item_id"), "text": ev.get("transcript") or ""})
            await self.log.flush()
        elif t == "input_audio_buffer.speech_started":
            self.user_speaking = True
            self.last_activity = time.monotonic()
            await self.emit({"type": "speech_started", "item_id": ev.get("item_id")})
        elif t == "input_audio_buffer.speech_stopped":
            self.user_speaking = False
            self.last_activity = time.monotonic()
            await self.emit({"type": "speech_stopped", "item_id": ev.get("item_id")})
        elif t == "input_audio_buffer.committed":
            if ev.get("item_id"):
                self.log.add("user", ev["item_id"])
        elif t == "conversation.item.input_audio_transcription.delta":
            self.log.delta(ev.get("item_id") or "", "user", ev.get("delta") or "")
            await self.emit({"type": "user_transcript_delta", "item_id": ev.get("item_id"), "delta": ev.get("delta") or ""})
        elif t == "conversation.item.input_audio_transcription.completed":
            text = (ev.get("transcript") or "").strip()
            self.log.finish(ev.get("item_id") or "", "user", text)
            await self.emit({"type": "user_transcript", "item_id": ev.get("item_id"), "text": text})
            await self.log.flush()
        elif t == "conversation.item.input_audio_transcription.failed":
            err = ev.get("error") or {}
            log.info("输入转写失败：%s", err.get("message"))
            self.log.finish(ev.get("item_id") or "", "user", None)
            await self.emit({"type": "user_transcript", "item_id": ev.get("item_id"), "text": "", "failed": True})
            await self.log.flush()
        elif t == "response.created":
            self.response_active = True
            self.last_activity = time.monotonic()
            rid = (ev.get("response") or {}).get("id")
            await self.emit({"type": "response_started", "response_id": rid})
        elif t == "response.output_item.added":
            item = ev.get("item") or {}
            if item.get("type") == "message" and item.get("role") == "assistant" and item.get("id"):
                self.assistant_items.add(item["id"])
                self.log.add("assistant", item["id"], self.pending_citations, self.pending_artifacts)
                self.pending_citations = []
                self.pending_artifacts = []
                await self.emit({"type": "assistant_item", "item_id": item["id"], "response_id": ev.get("response_id")})
        elif t == "response.function_call_arguments.done":
            self._start_tool(ev)
        elif t == "response.done":
            await self._on_response_done(ev.get("response") or {})
        elif t == "error":
            err = ev.get("error") or {}
            code = err.get("code") or err.get("type") or "error"
            if code in BENIGN_ERRORS:
                log.debug("Realtime 良性错误：%s", code)
            else:
                log.warning("Realtime 错误：%s %s", code, err.get("message"))
                await self.emit({"type": "error", "code": "upstream", "message": "小灯这边出了点问题，可以再说一遍",
                                 "fatal": False})
        # 其余（session.*、rate_limits.updated、content_part.*、conversation.item.* ……）不转

    async def _on_response_done(self, resp: dict) -> None:
        self.response_active = False
        self.last_activity = time.monotonic()
        rid = resp.get("id") or ""
        status = resp.get("status") or ""
        # 这次回答里被打断 / 没收到 transcript.done 的段：用已收到的文字收尾
        for out in resp.get("output") or []:
            if out.get("type") == "message" and out.get("id"):
                e = self.log.get(out["id"])
                if e is not None and not e.done:
                    e.done = True
                    e.interrupted = e.interrupted or status == "cancelled"
        await self.emit({"type": "response_done", "response_id": rid, "status": status})
        await self.log.flush()
        tasks = self.tool_tasks.pop(rid, [])
        if tasks:
            if status == "cancelled":
                for t in tasks:
                    t.cancel()
                return
            task = asyncio.create_task(self._finish_tools(tasks), name="rt-tools")
            self._bg.add(task)
            task.add_done_callback(self._bg.discard)

    def _start_tool(self, ev: dict) -> None:
        name = ev.get("name")
        call_id = ev.get("call_id")
        rid = ev.get("response_id") or ""
        if not call_id:
            return
        try:
            args = json.loads(ev.get("arguments") or "{}")
        except json.JSONDecodeError:
            args = {}
        task = asyncio.create_task(self._run_tool(call_id, name, args if isinstance(args, dict) else {}))
        self._bg.add(task)
        task.add_done_callback(self._bg.discard)
        self.tool_tasks.setdefault(rid, []).append(task)

    async def _run_tool(self, call_id: str, name: str | None, args: dict) -> dict:
        if name == rtprompt.DEMO_TOOL:
            return await self._run_demo(call_id, args)
        if name != rtprompt.SEARCH_TOOL:
            return {"type": "function_call_output", "call_id": call_id, "output": "未知工具"}
        await self.emit({"type": "tool", "name": name, "status": "start"})
        res = await rtprompt.run_search(self.ctx, str(args.get("query") or ""))
        for c in res.citations:
            await self.emit({"type": "citation", "citation": c})
        self.pending_citations.extend(res.citations)
        await self.emit({"type": "tool", "name": name, "status": "done", "hits": len(res.citations)})
        if res.top_topic and not self.ctx.is_lesson:
            try:
                await run_in_threadpool(self._record_interest, res.top_topic)
            except Exception:  # noqa: BLE001
                log.warning("记兴趣失败", exc_info=True)
        output = res.output
        # 检索命中的知识点有现成演示、这通电话里还没放过：直接放出来（模型常常只查课本不调 show_demo）
        if res.demo_topic and res.demo_topic not in self.demo_cache:
            art = await self._show_demo(res.demo_topic)
            if art is not None:
                output += "\n\n" + rtprompt.demo_output(art)
        return {"type": "function_call_output", "call_id": call_id, "output": output}

    async def _show_demo(self, topic_id: str, *, skip_recent: bool = False) -> dict | None:
        """取（或复用）课程包现成演示 → 发 artifact 给前端 → 记进待落库；没有 / 失败返回 None，不影响通话。
        skip_recent：同一知识点的演示 DEMO_DEDUP_SECONDS 内已经发过就不再发（检索刚自动放过、模型又调 show_demo 时
        前端不重放），照常返回产物；超过这个时间再调（学生要"再放一遍"）才重发。"""
        art = self.demo_cache.get(topic_id)
        if art is None:
            try:
                art = await rtprompt.build_demo(self.ctx, topic_id)
            except Exception:  # noqa: BLE001
                log.warning("通话演示生成失败：%s", topic_id, exc_info=True)
                art = None
            if art is None:
                log.warning("通话里没有可放的演示：%r", topic_id)
                return None
            self.demo_cache[topic_id] = art
        now = time.monotonic()
        last = self.demo_emitted_at.get(topic_id)
        if skip_recent and last is not None and now - last < DEMO_DEDUP_SECONDS:
            log.info("演示 %s %.0f 秒前刚放过，不重放", topic_id, now - last)
            return art
        self.demo_emitted_at[topic_id] = now
        await self.emit({"type": "artifact", "artifact": public_artifact(art)})
        if art.get("id") not in self.recorded_artifacts:
            self.recorded_artifacts.add(art.get("id"))
            self.pending_artifacts.append(art)
        return art

    async def _run_demo(self, call_id: str, args: dict) -> dict:
        """show_demo：放现成演示；没有 / 失败就让小灯用语言讲。"""
        art = await self._show_demo(str(args.get("topic_id") or "").strip(), skip_recent=True)
        output = rtprompt.demo_output(art) if art is not None else rtprompt.DEMO_MISSING
        return {"type": "function_call_output", "call_id": call_id, "output": output}

    def _record_interest(self, topic_id: str) -> None:
        from ..learner import service as learner

        with dbbase.get_session_factory()() as db:
            learner.record_event(
                db, pack_id=self.ctx.pack.id, profile_id=self.ctx.profile.id, kind="interest", topic_id=topic_id,
                payload={"topic_id": topic_id, "source": "ask"}, session_id=self.ctx.session_id, user_id=self.ctx.user_id,
            )

    async def _finish_tools(self, tasks: list[asyncio.Task]) -> None:
        """回答（含函数调用）结束后：等检索完 → 交回 function_call_output → response.create 让小灯接着说。"""
        outputs = await asyncio.gather(*tasks, return_exceptions=True)
        sent = False
        for out in outputs:
            if isinstance(out, dict):
                await self.up.send({"type": "conversation.item.create", "item": out})
                sent = True
            elif isinstance(out, BaseException) and not isinstance(out, asyncio.CancelledError):
                log.warning("通话检索出错：%s", out)
        if sent:
            await self.up.send({"type": "response.create"})

    # ---- 计时
    async def _watchdog(self) -> None:
        warned = False
        while True:
            await asyncio.sleep(1)
            now = time.monotonic()
            elapsed = now - self.started
            if elapsed >= self.cfg.max_call_seconds:
                raise CallEnded("max_duration")
            if not warned and self.cfg.max_call_seconds - elapsed <= 30:
                warned = True
                await self.emit({"type": "notice", "text": "还剩 30 秒，通话就要结束了"})
            busy = self.response_active or self.user_speaking
            if busy:
                self.last_activity = now
            elif now - self.last_activity >= self.cfg.idle_timeout_seconds:
                raise CallEnded("idle")
            await self.log.flush()
