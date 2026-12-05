"""实时语音通话的 GPT-Live 路径（settings.realtime.api = "live"，realtime/live.py）：假上游，不连 OpenAI。

覆盖：session.start 内容（短指令 + 委托后端指令 / 工具 / 开场白 / 历史）、浏览器音频 → session.input_audio.append、
上游连续音频按音量门转发（静音帧不转）、输入字幕合成 speech_started、委托后端的函数调用 → tool / citation / artifact
→ response.item.create + response.create、打断按钮 → session.instructions.append、挂断落库与 session.close、启动失败。
"""

from __future__ import annotations

import asyncio
import base64
import json

import numpy as np
import pytest

from app.config import get_settings
from app.db.models import Message
from app.rag.chunker import Chunk
from app.rag.index import Hit
from app.realtime import upstream as rtupstream
from tests import authutil

LOUD = base64.b64encode(np.full(2400, 3000, dtype="<i2").tobytes()).decode()
QUIET = base64.b64encode(bytes(4800)).decode()


class FakeLive:
    """假 GPT-Live：session.start → session.started + 一段开场白（有声帧 + 字幕 + 静音帧）；session.close → session.closed。"""

    def __init__(self):
        self.sent: list[dict] = []
        self.queue: asyncio.Queue | None = None
        self.loop: asyncio.AbstractEventLoop | None = None
        self.closed = False
        self.start_error: dict | None = None

    def bind(self):
        self.loop = asyncio.get_running_loop()
        self.queue = asyncio.Queue()

    def push(self, *evs: dict) -> None:
        for ev in evs:
            self.loop.call_soon_threadsafe(self.queue.put_nowait, ev)

    def speech(self, text: str, start_ms: int) -> list[dict]:
        evs = [{"type": "session.output_audio.delta", "delta": QUIET}]
        for i, ch in enumerate(text):
            evs.append({"type": "session.output_audio.delta", "delta": LOUD})
            evs.append({"type": "session.output_transcript.delta", "delta": ch, "start_ms": start_ms + i * 200,
                        "end_ms": start_ms + i * 200 + 200, "event_id": f"o{start_ms}{i}"})
        evs += [{"type": "session.output_audio.delta", "delta": QUIET}] * 10
        return evs

    async def send(self, event: dict) -> None:
        self.sent.append(event)
        t = event.get("type")
        if t == "session.start":
            if self.start_error:
                await self.queue.put({"type": "error", "event_id": "e1", "error": self.start_error})
                return
            await self.queue.put({"type": "session.started", "session": {"id": "live_test", "instructions": "不该转给前端"}})
            for ev in self.speech("你好呀我是小灯", 400):
                await self.queue.put(ev)
        elif t == "session.close":
            await self.queue.put({"type": "session.closed", "reason": "close_requested", "usage": {"seconds": 12}})

    async def recv(self) -> dict:
        ev = await self.queue.get()
        if ev.get("type") == "__close__":
            raise rtupstream.UpstreamClosed("closed")
        return ev

    async def close(self) -> None:
        self.closed = True

    def of(self, kind: str) -> list[dict]:
        return [e for e in self.sent if e["type"] == kind]


@pytest.fixture
def live_up(monkeypatch):
    fake = FakeLive()

    async def _connect_live(*, user_id):
        fake.bind()
        return fake

    async def _no_realtime(**kw):
        raise AssertionError("api = live 时不该连 Realtime")

    monkeypatch.setattr(rtupstream, "connect_live", _connect_live)
    monkeypatch.setattr(rtupstream, "connect", _no_realtime)
    monkeypatch.setattr(get_settings().realtime, "api", "live")
    return fake


def _primary(c, name):
    authutil.register_ok(c, name, stage_id="primary")
    return c.post("/api/sessions", json={}).json()["id"]


def _recv_until(ws, kind: str, limit: int = 80) -> tuple[dict, list[dict]]:
    seen = []
    for _ in range(limit):
        ev = ws.receive_json()
        seen.append(ev)
        if ev["type"] == kind:
            return ev, seen
    raise AssertionError(f"没等到 {kind}：{[e['type'] for e in seen]}")


def _db_messages(sid: str) -> list[Message]:
    with authutil.db() as db:
        return list(db.query(Message).filter(Message.session_id == sid).order_by(Message.seq))


def _resp(did: str, inner: dict) -> dict:
    return {"type": "response.event", "event_id": "x", "delegation_id": did, "event": inner}


def test_live_call_flow(anon_client, live_up, monkeypatch):
    sid = _primary(anon_client, "lv_kid")

    async def fake_retrieve(pack_id, query, *, profile_id=None, top_k=None, min_score=None, topic_id=None, textbook_id=None):
        c = Chunk(id="n1", source="sorting.md", topic_id="sorting", title="排序", heading="冒泡排序", text="相邻两个比大小", profile="k1")
        return [Hit(c, 0.8)]

    monkeypatch.setattr("app.rag.retriever.retrieve", fake_retrieve)

    with anon_client.websocket_connect(f"/api/realtime/ws?session_id={sid}") as ws:
        ready, _ = _recv_until(ws, "ready")
        assert ready["sample_rate"] == 24000
        # 开场白：有声帧才转（静音预卷最多 3 帧 + 有声 7 帧 + 拖尾），门关上发 audio_done
        _, seen = _recv_until(ws, "audio_done")
        kinds = [e["type"] for e in seen]
        assert kinds.index("response_started") < kinds.index("assistant_item") < kinds.index("audio")
        assert kinds.count("audio") == 1 + 7 + 8   # 1 帧预卷 + 7 帧有声 + 8 帧拖尾（之后的静音不转）
        assert all("不该转给前端" not in json.dumps(e, ensure_ascii=False) for e in seen)

        # session.start：模型 / 短指令 / 委托后端（模型取 [models] chat、两个工具、一次一个调用）/ 开场白 / 安全标识
        start = live_up.sent[0]
        assert start["type"] == "session.start"
        sess = start["session"]
        assert sess["model"] == "gpt-live-1.1"
        assert sess["audio"] == {"format": {"type": "audio/pcm", "rate": 24000}, "output": {"voice": "marin"}}
        assert "Delegation policy" in sess["instructions"] and "常说到的词" in sess["instructions"]
        resp = sess["delegation"]["responses"]
        assert sess["delegation"]["type"] == "responses" and resp["model"] == get_settings().models.chat
        assert [t["name"] for t in resp["tools"]] == ["search_course", "show_demo"]
        assert resp["parallel_tool_calls"] is False and "语音通话的后端" in resp["instructions"]
        assert sess["input"][-1]["role"] == "developer" and "打个招呼" in sess["input"][-1]["content"][0]["text"]
        assert len(sess["safety_identifier"]) == 64

        # 浏览器音频 → session.input_audio.append（base64 原样）
        ws.send_bytes(b"\x01\x02" * 2400)
        # 学生说话（输入字幕）→ speech_started
        live_up.push({"type": "session.input_transcript.delta", "delta": "冒泡排序", "start_ms": 5000, "end_ms": 5800})
        st, _ = _recv_until(ws, "speech_started")
        uid = st["item_id"]
        # Live 委托后端 → 后端调 search_course
        live_up.push(
            {"type": "session.delegation.created", "offset_ms": 6000,
             "delegation": {"id": "d1", "type": "delegation", "target": "responses", "response_id": "r1"}},
            _resp("d1", {"type": "response.created", "response": {"id": "r1", "status": "in_progress"}}),
            _resp("d1", {"type": "response.output_item.done", "item": {
                "type": "function_call", "call_id": "c1", "name": "search_course",
                "arguments": json.dumps({"query": "冒泡排序是怎么排的"})}}),
        )
        cit, seen = _recv_until(ws, "citation")
        assert cit["citation"]["topic_id"] == "sorting"
        assert any(e["type"] == "tool" and e["status"] == "start" for e in seen)
        art, _ = _recv_until(ws, "artifact")   # 命中带演示的知识点：顺手放演示
        assert art["artifact"]["meta"]["call"] is True
        # 后端第一轮结束、第二轮出结论；Live 说出答案
        live_up.push(_resp("d1", {"type": "response.completed", "response": {"id": "r1", "status": "completed"}}))
        live_up.push(_resp("d1", {"type": "response.created", "response": {"id": "r2", "status": "in_progress"}}))
        live_up.push(_resp("d1", {"type": "response.completed", "response": {"id": "r2", "status": "completed"}}))
        live_up.push(*live_up.speech("你看屏幕上", 9000))
        item, _ = _recv_until(ws, "assistant_item")
        _recv_until(ws, "audio_done")
        # 打断按钮（不是紧跟 speech_started）→ 追加指令让它停下
        ws.send_text(json.dumps({"type": "interrupt"}))
        ws.send_text(json.dumps({"type": "hangup"}))
        ended, _ = _recv_until(ws, "ended")
        assert ended["reason"] == "hangup" and ended["saved"] == 3

    appends = [e["audio"] for e in live_up.of("session.input_audio.append")]
    assert base64.b64encode(b"\x01\x02" * 2400).decode() in appends
    outs = live_up.of("response.item.create")
    assert outs and outs[0]["item"]["type"] == "function_call_output" and outs[0]["item"]["call_id"] == "c1"
    assert "相邻两个比大小" in outs[0]["item"]["output"] and "已经在学生屏幕上自动播放" in outs[0]["item"]["output"]
    assert live_up.of("response.create")
    assert live_up.sent.index(outs[0]) < live_up.sent.index(live_up.of("response.create")[0])
    inst = live_up.of("session.instructions.append")
    assert inst and inst[0]["delegation_id"] is None and "停下" in inst[0]["content"]
    assert live_up.of("session.close") and live_up.closed

    msgs = _db_messages(sid)
    assert [(m.role, m.content) for m in msgs] == [
        ("assistant", "你好呀我是小灯"), ("user", "冒泡排序"), ("assistant", "你看屏幕上"),
    ]
    assert all(m.source == "realtime" for m in msgs) and msgs[1].voice is True
    assert msgs[2].citations and msgs[2].citations[0]["topic_id"] == "sorting"
    assert msgs[2].artifacts and msgs[2].artifacts[0]["id"] == art["artifact"]["id"]
    assert uid.startswith("live-u") and item["item_id"].startswith("live-a")
    detail = anon_client.get(f"/api/sessions/{sid}").json()
    assert detail["title"] == "语音通话"


def test_live_barge_in_marks_interrupted(anon_client, live_up):
    """小灯说话时（音量门开着）来了学生新一句的字幕：发 speech_started（前端停播），那段落库带"……"。"""
    sid = _primary(anon_client, "lv_barge")
    with anon_client.websocket_connect(f"/api/realtime/ws?session_id={sid}") as ws:
        _recv_until(ws, "audio_done")
        live_up.push({"type": "session.input_transcript.delta", "delta": "冒泡排序", "start_ms": 5000, "end_ms": 5800})
        _recv_until(ws, "speech_started")
        evs = live_up.speech("冒泡排序就是相邻两个数比大小", 6000)
        live_up.push(*evs[:8])   # 说到一半
        _recv_until(ws, "assistant_item")
        live_up.push({"type": "session.input_transcript.delta", "delta": "等一下", "start_ms": 7000, "end_ms": 7400})
        _recv_until(ws, "speech_started")
        ws.send_text(json.dumps({"type": "interrupt", "item_id": "live-a2", "audio_end_ms": 300}))
        ws.send_text(json.dumps({"type": "hangup"}))
        _recv_until(ws, "ended")
    # 插话引起的 interrupt 不再追加"停下"指令（模型是全双工，自己会停）
    assert not live_up.of("session.instructions.append")
    msgs = _db_messages(sid)
    assert [m.role for m in msgs] == ["assistant", "user", "assistant", "user"]
    assert msgs[2].content == "冒泡排……" and msgs[3].content == "等一下"


def test_live_start_error_reported(anon_client, live_up):
    live_up.start_error = {"type": "invalid_request_error", "code": "model_not_found",
                           "message": "The model `gpt-live-1.1` does not exist or you do not have access to it."}
    sid = _primary(anon_client, "lv_err")
    with anon_client.websocket_connect(f"/api/realtime/ws?session_id={sid}") as ws:
        ev = ws.receive_json()
    assert ev["type"] == "error" and ev["fatal"] and ev["code"] == "upstream_auth"


def test_live_url():
    assert rtupstream.live_url() == "wss://api.openai.com/v1/live/sessions"
    assert rtupstream.live_url(base_url="https://example.com/v1/") == "wss://example.com/v1/live/sessions"
    assert rtupstream.live_url("wss://x/y") == "wss://x/y"


def test_env_overrides_api(monkeypatch):
    from app import config

    monkeypatch.setenv("WICKMIND_REALTIME_API", "live")
    assert config.get_settings.__wrapped__().realtime.api == "live"   # 不碰缓存（conftest 改过缓存里的设置）
    monkeypatch.delenv("WICKMIND_REALTIME_API")
    assert config.get_settings.__wrapped__().realtime.api == "realtime"
