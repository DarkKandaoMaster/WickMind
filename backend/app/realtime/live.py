"""一次通话（GPT-Live 版）：浏览器 WebSocket ↔ 后端 ↔ OpenAI GPT-Live（wss://…/v1/live/sessions）。

settings.realtime.api == "live" 时 api/realtime.py 用这里的 LiveBridge 代替 bridge.CallBridge。
对浏览器的协议与 bridge.py 顶部写的**完全相同**（前端 lib/realtime.ts 不用改），差别都在后端这一侧合成：

协议依据（2026-12-06 官方文档，见 config.RealtimeConfig 注释里的页面）：
- 首条消息 session.start {session: {model, instructions, input[], audio{format, output{voice}}, delegation, safety_identifier}}，
  等 session.started 再发别的；音频 session.input_audio.append {audio: base64}，没有手动 commit / response.create 触发轮次，
  音频要一直流（静音也要发）。
- 下行 session.output_audio.delta {delta}（主 WebSocket 上没有时间戳、没有 item、没有"说完了"事件）、
  session.input_transcript.delta / session.output_transcript.delta {delta, start_ms, end_ms}（没有 item、没有轮次结束标记）。
- 工具只能放在委托后端 delegation.responses.tools：Live 模型决定委托 → session.delegation.created →
  response.event{event: Responses 流事件}；从内层 response.output_item.done 取 function_call（name / arguments / call_id），
  结果用 response.item.create {item: function_call_output} 交回，交齐后 response.create 让后端接着跑，
  后端的结论由 Live 模型转述出来。
- 收尾 session.close → session.closed {reason, usage.seconds}。

实测（12-06 直连探测）：Live 的输出音频是**连续流**（说话之外是全零静音帧，每 100 ms 一帧、按实时速度来），
所以后端按音量做"门"：有声帧才转给前端（带 300 ms 预卷、800 ms 拖尾），这样前端的"正在说 / 在听"判断与打断逻辑照旧可用。

协议里前端事件在 Live 下怎么来的：
  ready                       session.started 之后
  speech_started / stopped    由输入字幕合成：新一句的第一条 input_transcript.delta → started；1.2 s 没有新字 → stopped
                              （没有 VAD 事件；字幕比声音晚约 1～1.5 s，所以 started 也晚这么多）
  response_started / done     合成：学生说完 / 小灯开口 / 后端开始 → started；小灯不出声、后端也不忙 → done（status 恒为 completed）
  assistant_item / audio      音量门打开时开一段小灯回答（item_id = 后端自编的 live-aN，一次轮到小灯说话算一段）
  audio_done                  音量门关上（拖尾 800 ms 静音）
  user_transcript / assistant_transcript（完整句）  Live 没有，不发；*_delta 照发
  tool / citation / artifact / notice / error / ended   与 Realtime 相同（工具执行逻辑直接复用 CallBridge）
打断：
  学生插话：Live 是全双工，模型自己停；后端在小灯说话时收到学生的新一句字幕就发 speech_started（前端据此停掉本地排队音频，
          本地最多排着几百毫秒，因为上游按实时速度给），并把被打断那段标成 interrupted（落库加"……"）。
  "打断"按钮（前端发 interrupt 不带 item_id，或带 item_id 但不是紧跟在 speech_started 后面）：Live 没有 response.cancel / truncate，改发
          session.instructions.append（文档：追加指令可以打断正在说的话）让它马上停下等学生，
          并在小灯这段声音结束前（最多 3 s）不再往前端转音频。委托后端正在跑的检索不取消。
转写落库：沿用 bridge.TranscriptLog；按"轮到谁说"切分（字幕的 start_ms 判断晚到的字属于哪一句），
  一段 2.5 s 没有新字且后面已经有别的段，就算完成、按顺序落库；挂断时全部落库。
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import time
from collections import deque
from typing import Any

import numpy as np

from ..config import RealtimeConfig, get_settings
from . import prompt as rtprompt
from .bridge import SAMPLE_RATE, CallBridge, CallEnded, ClientGone, Entry
from .upstream import UpstreamClosed, UpstreamError, closed_error, safety_identifier

log = logging.getLogger("wickmind.realtime")

FRAME_BYTES = SAMPLE_RATE // 10 * 2   # 100 ms PCM16
GATE_RMS = 100              # 有声帧阈值（实测静音帧 RMS 0～45，说话 700～2600）
PREROLL = 3                 # 门打开时补发前面几帧（避免吃掉字头）
HANGOVER = 8                # 连续这么多帧静音才关门（800 ms，句中停顿不算说完）
USER_QUIET = 1.2            # 这么久没有新的输入字幕 = 学生停下了
ENTRY_SETTLE = 2.5          # 一段转写这么久没有新字、后面已经有别的段 → 算完成
EXPECT_REPLY = 10.0         # 学生说完后最多等这么久小灯开口（之后显示回"在听"）
AFTER_BACKEND = 4.0         # 后端跑完后等小灯开口转述的时间
AFTER_SPEECH = 1.0          # 小灯一段声音结束后的余量
BARGE_WINDOW = 2.0          # speech_started 之后这么久内前端发来的 interrupt 当作"插话"，不是按钮
BUTTON_DROP_MAX = 3.0       # 按了打断后最多丢这么久的音频
START_TIMEOUT = 20          # 等 session.started
PUMP_GAP = 0.2              # 浏览器这么久没发音频（静音键 / 还没开麦）就补静音帧，Live 的时间轴靠输入音频推进
CLOSE_WAIT = 3.0            # 挂断时等 session.closed（拿最终计费时长）

GREETING = "通话刚接通，学生还没说话。现在用中文普通话跟学生打个招呼，一两句话，说明可以随时问你问题，然后停下来听。"
INTERRUPT = "学生按了打断：马上停下，不要再说刚才的内容，安静等学生开口。"
LIVE_BENIGN_ERRORS: set[str] = set()
SILENCE = base64.b64encode(bytes(FRAME_BYTES)).decode("ascii")


def session_start(cfg: RealtimeConfig, ctx: rtprompt.CallContext, delegate_model: str) -> dict:
    """session.start 事件（字段以 reference/resources/live/primary-websocket 为准）。"""
    responses: dict[str, Any] = {
        "model": cfg.live_delegate_model or delegate_model,
        "instructions": ctx.delegate_instructions,
        "tools": rtprompt.call_tools(ctx),
        "tool_choice": "auto",
        "parallel_tool_calls": False,   # 迁移指南建议先一次一个调用
    }
    if cfg.live_delegate_reasoning:
        responses["reasoning"] = {"effort": cfg.live_delegate_reasoning}
    if cfg.live_delegate_service_tier:
        responses["service_tier"] = cfg.live_delegate_service_tier
    inputs = list(ctx.history)
    if cfg.greet:   # 文档：要模型先开口，就在 session.input 里放一条 developer 消息
        inputs.append({"type": "message", "role": "developer", "content": [{"type": "input_text", "text": GREETING}]})
    session: dict[str, Any] = {
        "model": cfg.live_model,
        "instructions": ctx.instructions,
        "audio": {"format": {"type": "audio/pcm", "rate": SAMPLE_RATE}, "output": {"voice": cfg.live_voice or cfg.voice}},
        "delegation": {"type": "responses", "responses": responses},
        "safety_identifier": safety_identifier(ctx.user_id),
    }
    if inputs:
        session["input"] = inputs
    return {"type": "session.start", "event_id": "wm_start", "session": session}


def _rms(b64: str) -> tuple[bytes, float]:
    try:
        raw = base64.b64decode(b64)
    except Exception:  # noqa: BLE001
        return b"", 0.0
    n = len(raw) // 2
    if not n:
        return raw, 0.0
    a = np.frombuffer(raw[: n * 2], dtype="<i2").astype(np.float32)
    return raw, float(np.sqrt(np.mean(a * a)))


class LiveBridge(CallBridge):
    """复用 CallBridge 的工具执行（检索出处、自动放演示、演示缓存、记兴趣）、落库与结束流程；上游协议换成 GPT-Live。"""

    def __init__(self, client, upstream, ctx: rtprompt.CallContext, cfg: RealtimeConfig):
        super().__init__(client, upstream, ctx, cfg)
        self.gate_open = False
        self.preroll: deque[str] = deque(maxlen=PREROLL)
        self.quiet = 0
        self.drop_until = 0.0
        self.drop_quiet = 0
        self.cur_user: Entry | None = None
        self.cur_asst: Entry | None = None
        self.last_role: str | None = None
        self.n_user = 0
        self.n_asst = 0
        self.seg_start: dict[str, int | None] = {}   # 段 id → 第一条字幕的 start_ms（会话时间轴）
        self.user_end_ms: int | None = None
        self.touched: dict[str, float] = {}
        self.user_last = 0.0
        self.speech_started_at = 0.0
        self.expect_until = 0.0
        self.resp_seq = 0
        self.last_input = 0.0
        self.deleg_active: set[str] = set()           # 正在跑的后端 response id
        self.deleg_rid: dict[str, str] = {}           # delegation_id → 当前 response id
        self.pending_calls: dict[str, set[str]] = {}  # response id → 还没交回结果的 call_id
        self.awaiting_continue = 0                    # 发了 response.create、还没等到新的 response.created
        self.tools_running = 0
        self.usage_seconds: int | None = None
        self.up_session_id = ""

    # ---- 生命周期
    async def configure(self) -> None:
        try:
            await self._start()
        except UpstreamClosed as e:
            log.warning("GPT-Live 启动阶段上游断开：code=%s reason=%s", e.code, e.reason)
            raise closed_error(e) from e

    async def _start(self) -> None:
        await self.up.send(session_start(self.cfg, self.ctx, get_settings().models.chat))
        deadline = time.monotonic() + START_TIMEOUT
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                raise UpstreamError("实时语音服务没有响应（启动会话超时）", code="upstream_timeout")
            try:
                ev = await asyncio.wait_for(self.up.recv(), timeout=left)
            except asyncio.TimeoutError as e:
                raise UpstreamError("实时语音服务没有响应（启动会话超时）", code="upstream_timeout") from e
            t = ev.get("type")
            if t == "session.started":
                self.up_session_id = (ev.get("session") or {}).get("id") or ""
                log.info("GPT-Live 会话 %s 已开始（模型 %s）", self.up_session_id, self.cfg.live_model)
                break
            if t == "error":
                err = ev.get("error") or {}
                log.warning("GPT-Live 启动失败：%s", json.dumps(err, ensure_ascii=False))
                code = str(err.get("code") or "")
                mapped = closed_error(UpstreamClosed(reason=f"{code} {err.get('type') or ''} {err.get('message') or ''}"))
                if mapped.code != "upstream_unavailable":
                    raise mapped
                raise UpstreamError(f"实时语音会话启动失败：{err.get('message') or code or '未知错误'}", code="upstream_config")
            if t == "session.closed":
                raise UpstreamClosed(reason=f"session.closed {ev.get('reason') or ''}")
        self.last_input = time.monotonic()

    async def close_upstream(self) -> None:
        """session.close → 等 session.closed（拿最终计费时长）；最多 CLOSE_WAIT 秒，之后由调用方关连接。"""
        try:
            await self.up.send({"type": "session.close", "event_id": "wm_close"})
            deadline = time.monotonic() + CLOSE_WAIT
            while (left := deadline - time.monotonic()) > 0:
                ev = await asyncio.wait_for(self.up.recv(), timeout=left)
                if ev.get("type") == "session.usage.updated":
                    self.usage_seconds = (ev.get("usage") or {}).get("seconds", self.usage_seconds)
                if ev.get("type") == "session.closed":
                    self.usage_seconds = (ev.get("usage") or {}).get("seconds", self.usage_seconds)
                    log.info("GPT-Live 会话 %s 已关闭：%s，计费 %s 秒", self.up_session_id, ev.get("reason"),
                             self.usage_seconds)
                    return
        except (asyncio.TimeoutError, UpstreamClosed):
            pass
        except Exception:  # noqa: BLE001
            log.debug("GPT-Live 收尾出错", exc_info=True)
        log.info("GPT-Live 会话 %s 没等到 session.closed（最后计费 %s 秒）", self.up_session_id, self.usage_seconds)

    # ---- 浏览器 → 上游
    async def _client_loop(self) -> None:
        while True:
            msg = await self.client.receive()
            if msg["type"] == "websocket.disconnect":
                self._client_open = False
                raise ClientGone()
            data = msg.get("bytes")
            if data is not None:
                # 静音时不转麦克风，由 _pump 补静音帧（Live 要求音频一直流）
                if self.muted or not data or len(data) > 256 * 1024 or len(data) % 2:
                    continue
                self.last_input = time.monotonic()
                await self.up.send({"type": "session.input_audio.append", "audio": base64.b64encode(data).decode("ascii")})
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
            elif t == "interrupt":
                await self._interrupt(ev.get("item_id"), ev.get("audio_end_ms"))

    async def _interrupt(self, item_id: Any, audio_end_ms: Any) -> None:
        now = time.monotonic()
        self.last_activity = now
        e = self.log.get(item_id) if isinstance(item_id, str) else None
        if isinstance(item_id, str) and item_id and now - self.speech_started_at < BARGE_WINDOW:
            # 前端收到 speech_started 停了本地播放后发来的（带 item_id）：插话，模型自己会停
            if e is not None and e.role == "assistant":
                e.interrupted = True
            return
        # "打断"按钮
        target = e if (e is not None and e.role == "assistant") else (self.cur_asst if self.gate_open else None)
        if target is not None:
            target.interrupted = True
        await self.up.send({"type": "session.instructions.append", "event_id": f"wm_interrupt_{int(now * 1000)}",
                            "delegation_id": None, "content": INTERRUPT})
        self.drop_until = now + BUTTON_DROP_MAX
        self.drop_quiet = 0
        if self.gate_open:
            self.gate_open = False
            self.preroll.clear()
            await self.emit({"type": "audio_done", "item_id": self.cur_asst.item_id if self.cur_asst else None})
        self.expect_until = now + AFTER_SPEECH

    # ---- 上游 → 浏览器
    async def _on_upstream(self, ev: dict) -> None:
        t = ev.get("type") or ""
        if t == "session.output_audio.delta":
            await self._on_audio(ev.get("delta") or "")
        elif t == "session.output_transcript.delta":
            await self._on_output_text(ev)
        elif t == "session.input_transcript.delta":
            await self._on_input_text(ev)
        elif t == "session.delegation.created":
            d = ev.get("delegation") or {}
            log.info("GPT-Live 委托 %s → %s", d.get("id"), d.get("target"))
            self.last_activity = time.monotonic()
        elif t == "response.event":
            await self._on_response_event(ev)
        elif t == "session.usage.updated":
            self.usage_seconds = (ev.get("usage") or {}).get("seconds", self.usage_seconds)
        elif t == "session.closed":
            self.usage_seconds = (ev.get("usage") or {}).get("seconds", self.usage_seconds)
            log.warning("GPT-Live 会话被上游结束：%s", ev.get("reason"))
            raise UpstreamClosed(reason=f"session.closed {ev.get('reason') or ''}")
        elif t == "error":
            err = ev.get("error") or {}
            code = err.get("code") or err.get("type") or "error"
            log.warning("GPT-Live 错误：%s", json.dumps(err, ensure_ascii=False)[:500])
            if code not in LIVE_BENIGN_ERRORS and not str(err.get("client_event_id") or "").startswith("wm_interrupt"):
                await self.emit({"type": "error", "code": "upstream", "message": "小灯这边出了点问题，可以再说一遍",
                                 "fatal": False})
        # 其余（info、session.updated、session.*.appended ……）不转

    async def _on_audio(self, b64: str) -> None:
        if not b64:
            return
        _raw, level = _rms(b64)
        loud = level >= GATE_RMS
        now = time.monotonic()
        if self.drop_until:
            # 按了打断：这段声音结束前（或超时）不往前端转
            self.drop_quiet = 0 if loud else self.drop_quiet + 1
            if now < self.drop_until and self.drop_quiet < HANGOVER:
                return
            self.drop_until = 0.0
            if loud:
                return
        if loud:
            self.last_activity = now
        if not self.gate_open:
            if not loud:
                self.preroll.append(b64)
                return
            if not self.response_active:
                await self._response_started()
            entry = await self._assistant_entry(None)   # 轮到小灯说就开新的一段
            self.gate_open = True
            self.quiet = 0
            for chunk in list(self.preroll):
                await self.emit({"type": "audio", "item_id": entry.item_id, "delta": chunk})
            self.preroll.clear()
            await self.emit({"type": "audio", "item_id": entry.item_id, "delta": b64})
            return
        item = self.cur_asst.item_id if self.cur_asst else None
        await self.emit({"type": "audio", "item_id": item, "delta": b64})
        self.quiet = 0 if loud else self.quiet + 1
        if self.quiet >= HANGOVER:
            self.gate_open = False
            await self.emit({"type": "audio_done", "item_id": item})
            self.expect_until = max(self.expect_until, now + AFTER_SPEECH)

    async def _response_started(self) -> None:
        self.response_active = True
        self.resp_seq += 1
        await self.emit({"type": "response_started", "response_id": f"live-r{self.resp_seq}"})

    async def _assistant_entry(self, start_ms: int | None) -> Entry:
        """当前小灯这一段；轮到小灯说（上一个说话的是学生）就开新的一段。start_ms 早于学生这句开始 = 学生插话前晚到的字幕。"""
        cur = self.cur_asst
        reuse = cur is not None and (
            self.last_role == "assistant"
            or (start_ms is not None and self.cur_user is not None
                and (self.seg_start.get(self.cur_user.item_id) or 0) > start_ms)
        )
        if reuse:
            assert cur is not None
            if start_ms is not None and self.seg_start.get(cur.item_id) is None:
                self.seg_start[cur.item_id] = start_ms
            if self.last_role == "assistant" and (self.pending_citations or self.pending_artifacts):
                cur.citations.extend(self.pending_citations)
                cur.artifacts.extend(self.pending_artifacts)
                self.pending_citations = []
                self.pending_artifacts = []
            self.touched[cur.item_id] = time.monotonic()
            return cur
        if not self.response_active:
            await self._response_started()
        self.n_asst += 1
        iid = f"live-a{self.n_asst}"
        e = self.log.add("assistant", iid, self.pending_citations, self.pending_artifacts)
        self.pending_citations = []
        self.pending_artifacts = []
        self.assistant_items.add(iid)
        self.seg_start[iid] = start_ms
        self.touched[iid] = time.monotonic()
        self.cur_asst = e
        self.last_role = "assistant"
        await self.emit({"type": "assistant_item", "item_id": iid, "response_id": f"live-r{self.resp_seq}"})
        return e

    async def _on_output_text(self, ev: dict) -> None:
        text = ev.get("delta") or ""
        if not text:
            return
        e = await self._assistant_entry(ev.get("start_ms"))
        self.log.delta(e.item_id, "assistant", text)
        self.touched[e.item_id] = time.monotonic()
        await self.emit({"type": "assistant_transcript_delta", "item_id": e.item_id, "delta": text})

    async def _on_input_text(self, ev: dict) -> None:
        text = ev.get("delta") or ""
        if not text:
            return
        now = time.monotonic()
        start_ms = ev.get("start_ms")
        end_ms = ev.get("end_ms")
        self.last_activity = now
        new_turn = False
        if self.cur_user is None:
            new_turn = True
        elif self.last_role == "assistant" and self.cur_asst is not None:
            a_start = self.seg_start.get(self.cur_asst.item_id)
            # 小灯这一段开始以后才说的字 = 新的一句；小灯刚开口还没有字幕时，算学生上一句晚到的尾巴
            new_turn = a_start is not None and start_ms is not None and start_ms >= a_start - 200
        elif (self.last_role == "user" and start_ms is not None and self.user_end_ms is not None
              and start_ms - self.user_end_ms > 4000):
            new_turn = True   # 学生隔了好一会儿又开口（小灯没接话）
        if new_turn:
            self.n_user += 1
            iid = f"live-u{self.n_user}"
            e = self.log.add("user", iid)
            self.seg_start[iid] = start_ms
            self.cur_user = e
            self.last_role = "user"
            if self.gate_open and self.cur_asst is not None:   # 小灯正在说，学生插话
                self.cur_asst.interrupted = True
            await self._speech_started(iid, now)
        elif self.last_role == "user" and not self.user_speaking:
            await self._speech_started(self.cur_user.item_id, now)  # 同一句停顿后接着说
        assert self.cur_user is not None
        self.log.delta(self.cur_user.item_id, "user", text)
        self.touched[self.cur_user.item_id] = now
        if self.last_role == "user":
            self.user_last = now
            if isinstance(end_ms, int):
                self.user_end_ms = end_ms
        await self.emit({"type": "user_transcript_delta", "item_id": self.cur_user.item_id, "delta": text})

    async def _speech_started(self, iid: str, now: float) -> None:
        self.user_speaking = True
        self.user_last = now
        self.speech_started_at = now
        await self.emit({"type": "speech_started", "item_id": iid})

    # ---- 委托后端（Responses）
    async def _on_response_event(self, ev: dict) -> None:
        did = ev.get("delegation_id") or ""
        inner = ev.get("event") or {}
        it = inner.get("type") or ""
        now = time.monotonic()
        if it == "response.created":
            rid = (inner.get("response") or {}).get("id") or ""
            self.deleg_active.add(rid)
            self.deleg_rid[did] = rid
            self.awaiting_continue = max(0, self.awaiting_continue - 1)
            self.last_activity = now
            if not self.response_active:
                await self._response_started()
        elif it == "response.output_item.done":
            item = inner.get("item") or {}
            if item.get("type") == "function_call" and item.get("call_id"):
                rid = self.deleg_rid.get(did, did)
                try:
                    args = json.loads(item.get("arguments") or "{}")
                except json.JSONDecodeError:
                    args = {}
                call_id = item["call_id"]
                self.pending_calls.setdefault(rid, set()).add(call_id)
                log.info("GPT-Live 后端调用 %s %s", item.get("name"), item.get("arguments"))
                self.tools_running += 1
                task = asyncio.create_task(self._live_tool(rid, call_id, item.get("name"), args if isinstance(args, dict) else {}),
                                           name="live-tool")
                self._bg.add(task)
                task.add_done_callback(self._bg.discard)
            elif item.get("type") == "message":
                text = "".join(p.get("text") or "" for p in item.get("content") or [] if isinstance(p, dict))
                log.info("GPT-Live 后端结论：%.300s", text)
        elif it in ("response.completed", "response.failed", "response.incomplete", "response.cancelled"):
            resp = inner.get("response") or {}
            rid = resp.get("id") or ""
            self.deleg_active.discard(rid)
            if it != "response.completed":
                log.warning("GPT-Live 后端回答 %s：%s", it, json.dumps(resp.get("error") or resp.get("incomplete_details"),
                                                                ensure_ascii=False))
            if not self._backend_busy():
                self.expect_until = max(self.expect_until, now + AFTER_BACKEND)
        elif it == "error":
            log.warning("GPT-Live 后端错误：%s", json.dumps(inner, ensure_ascii=False)[:500])

    async def _live_tool(self, rid: str, call_id: str, name: str | None, args: dict) -> None:
        try:
            try:
                out = await self._run_tool(call_id, name, args)
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001 —— 工具出错也要交回结果，否则后端卡住
                log.warning("通话工具 %s 出错", name, exc_info=True)
                if name == rtprompt.SEARCH_TOOL:
                    await self._emit_quiet({"type": "tool", "name": name, "status": "done", "hits": 0})
                out = {"type": "function_call_output", "call_id": call_id,
                       "output": "工具出错了，没查到。用你自己的知识简短回答，不要说成是课本上写的。"}
            await self.up.send({"type": "response.item.create", "event_id": f"wm_out_{call_id}", "item": out})
            pending = self.pending_calls.get(rid, set())
            pending.discard(call_id)
            if not pending:
                self.pending_calls.pop(rid, None)
                self.awaiting_continue += 1
                await self.up.send({"type": "response.create", "event_id": f"wm_continue_{call_id}"})
        finally:
            self.tools_running -= 1

    def _backend_busy(self) -> bool:
        return bool(self.deleg_active) or self.tools_running > 0 or self.awaiting_continue > 0

    # ---- 计时：100 ms 一拍（补静音、合成 speech_stopped / response_done、转写分段落库），整秒查时长与空闲
    async def _watchdog(self) -> None:
        warned = False
        last_sec = time.monotonic()
        while True:
            await asyncio.sleep(0.1)
            now = time.monotonic()
            await self._pump(now)
            await self._tick(now)
            if now - last_sec < 1:
                continue
            last_sec = now
            elapsed = now - self.started
            if elapsed >= self.cfg.max_call_seconds:
                raise CallEnded("max_duration")
            if not warned and self.cfg.max_call_seconds - elapsed <= 30:
                warned = True
                await self.emit({"type": "notice", "text": "还剩 30 秒，通话就要结束了"})
            if self.response_active or self.user_speaking or self.gate_open or self._backend_busy():
                self.last_activity = now
            elif now - self.last_activity >= self.cfg.idle_timeout_seconds:
                raise CallEnded("idle")
            await self.log.flush()

    async def _pump(self, now: float) -> None:
        gap = now - self.last_input
        if gap < PUMP_GAP:
            return
        frames = min(5, int(gap / 0.1))
        for _ in range(frames):
            await self.up.send({"type": "session.input_audio.append", "audio": SILENCE})
        self.last_input += frames * 0.1

    async def _tick(self, now: float) -> None:
        if self.user_speaking and now - self.user_last >= USER_QUIET:
            self.user_speaking = False
            await self.emit({"type": "speech_stopped", "item_id": self.cur_user.item_id if self.cur_user else None})
            if not self.response_active and not self.gate_open:
                await self._response_started()
            self.expect_until = max(self.expect_until, now + EXPECT_REPLY)
        if (self.response_active and not self.gate_open and not self.user_speaking and not self._backend_busy()
                and now >= self.expect_until):
            self.response_active = False
            await self.emit({"type": "response_done", "response_id": f"live-r{self.resp_seq}", "status": "completed"})
        # 转写分段：不是最后一段、一会儿没有新字 → 完成
        entries = self.log.entries
        for e in entries[:-1]:
            if not e.done and now - self.touched.get(e.item_id, e.since) >= ENTRY_SETTLE:
                e.done = True
