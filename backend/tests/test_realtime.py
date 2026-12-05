"""实时语音通话（api/realtime.py + realtime/）：假上游，不连 OpenAI。

覆盖：鉴权（未登录 / 别人的会话）、学段不开 voice 拒绝、上游连不上、事件转发、打断（truncate）、
检索工具 → citation、转写按对话顺序落库（学生转写晚到也排在小灯回答前面）、通话指令（复用提示词 + 口语规则）、
演示工具 show_demo（artifact 事件、挂到小灯消息落库、没有演示 / 失败退回语言讲解）。
"""

from __future__ import annotations

import asyncio
import json

import pytest

from app.db.models import LearnerEvent, Message
from app.rag.chunker import Chunk
from app.rag.index import Hit
from app.realtime import upstream as rtupstream
from tests import authutil


class FakeUpstream:
    """假 OpenAI Realtime：记录收到的事件；session.update → session.updated；response.create → 一段固定回答。
    测试线程里用 push() 塞上游事件（线程安全）。"""

    def __init__(self):
        self.sent: list[dict] = []
        self.queue: asyncio.Queue | None = None
        self.loop: asyncio.AbstractEventLoop | None = None
        self.closed = False
        self.replies = ["你好呀，我是小灯，有问题随时问我。"]
        self.n = 0

    def bind(self):
        self.loop = asyncio.get_running_loop()
        self.queue = asyncio.Queue()

    def push(self, ev: dict) -> None:
        assert self.loop is not None
        self.loop.call_soon_threadsafe(self.queue.put_nowait, ev)

    async def send(self, event: dict) -> None:
        self.sent.append(event)
        t = event.get("type")
        if t == "session.update":
            await self.queue.put({"type": "session.updated", "session": {"secret": "不该转给前端"}})
        elif t == "response.create":
            self.n += 1
            rid, iid = f"r{self.n}", f"a{self.n}"
            text = self.replies[min(self.n - 1, len(self.replies) - 1)]
            for ev in (
                {"type": "response.created", "response": {"id": rid, "status": "in_progress"}},
                {"type": "response.output_item.added", "response_id": rid, "item": {"id": iid, "type": "message", "role": "assistant"}},
                {"type": "response.output_audio.delta", "response_id": rid, "item_id": iid, "delta": "AAAA"},
                {"type": "response.output_audio_transcript.delta", "response_id": rid, "item_id": iid, "delta": text[:3]},
                {"type": "response.output_audio.done", "response_id": rid, "item_id": iid},
                {"type": "response.output_audio_transcript.done", "response_id": rid, "item_id": iid, "transcript": text},
                {"type": "response.done", "response": {"id": rid, "status": "completed", "output": [{"id": iid, "type": "message"}]}},
            ):
                await self.queue.put(ev)

    async def recv(self) -> dict:
        ev = await self.queue.get()
        if ev.get("type") == "__close__":
            raise rtupstream.UpstreamClosed("closed")
        return ev

    async def close(self) -> None:
        self.closed = True

    def types(self) -> list[str]:
        return [e["type"] for e in self.sent]


@pytest.fixture
def fake_up(monkeypatch):
    fake = FakeUpstream()

    async def _connect(*, model, user_id):
        fake.bind()
        fake.model = model
        return fake

    monkeypatch.setattr(rtupstream, "connect", _connect)
    return fake


def _primary(c, name="rt_kid"):
    """小学（测试）学段 = mini-k12 / k1，modalities 含 voice。"""
    authutil.register_ok(c, name, stage_id="primary")
    return c.post("/api/sessions", json={}).json()["id"]


def _recv_until(ws, kind: str, limit: int = 40) -> tuple[dict, list[dict]]:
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


# ---------------------------------------------------------------- 拒绝
def test_unauthenticated_refused(anon_client, fake_up):
    with anon_client.websocket_connect("/api/realtime/ws?session_id=nope") as ws:
        ev = ws.receive_json()
    assert ev["type"] == "error" and ev["fatal"] and ev["code"] == "unauthorized"
    assert fake_up.sent == []


def test_other_users_session_refused(anon_client, fake_up):
    sid = _primary(anon_client, "rt_owner")
    anon_client.post("/api/auth/logout")
    authutil.register_ok(anon_client, "rt_other", stage_id="primary")
    with anon_client.websocket_connect(f"/api/realtime/ws?session_id={sid}") as ws:
        ev = ws.receive_json()
    assert ev["code"] == "not_found" and ev["fatal"]


def test_stage_without_voice_refused(anon_client, fake_up):
    authutil.register_ok(anon_client, "rt_junior", stage_id="junior")  # k2 没开 voice
    sid = anon_client.post("/api/sessions", json={}).json()["id"]
    with anon_client.websocket_connect(f"/api/realtime/ws?session_id={sid}") as ws:
        ev = ws.receive_json()
    assert ev["code"] == "voice_disabled" and ev["fatal"]
    assert fake_up.sent == []


def test_upstream_failure_reported(anon_client, monkeypatch):
    async def _fail(*, model, user_id):
        raise rtupstream.UpstreamError("连不上实时语音服务（ConnectError）")

    monkeypatch.setattr(rtupstream, "connect", _fail)
    sid = _primary(anon_client)
    with anon_client.websocket_connect(f"/api/realtime/ws?session_id={sid}") as ws:
        ev = ws.receive_json()
    assert ev["type"] == "error" and ev["fatal"] and ev["code"] == "upstream_unavailable"
    assert "连不上" in ev["message"]


def test_status_requires_login(anon_client):
    assert anon_client.get("/api/realtime/status").status_code == 401
    authutil.register_ok(anon_client, "rt_status", stage_id="primary")
    data = anon_client.get("/api/realtime/status").json()
    assert data["enabled"] is True and data["max_seconds"] > 0


# ---------------------------------------------------------------- 通话
def test_call_flow_tool_citation_and_transcripts(anon_client, fake_up, monkeypatch):
    sid = _primary(anon_client)
    queries = []

    async def fake_retrieve(pack_id, query, *, profile_id=None, top_k=None, min_score=None, topic_id=None, textbook_id=None):
        queries.append((pack_id, query, profile_id, topic_id, textbook_id))
        c = Chunk(id="n1", source="sorting.md", topic_id="sorting", title="排序", heading="冒泡排序", text="相邻两个比大小", profile="k1")
        return [Hit(c, 0.8)]

    monkeypatch.setattr("app.rag.retriever.retrieve", fake_retrieve)
    fake_up.replies = ["你好呀，我是小灯。", "排序就是把东西按大小排好队。"]

    with anon_client.websocket_connect(f"/api/realtime/ws?session_id={sid}") as ws:
        ready, _ = _recv_until(ws, "ready")
        assert ready["sample_rate"] == 24000
        # 打招呼那一段：音频与字幕都转过来，原始 session 配置不转
        _, seen = _recv_until(ws, "response_done")
        kinds = [e["type"] for e in seen]
        assert "audio" in kinds and "assistant_transcript" in kinds and "assistant_item" in kinds
        assert all("secret" not in json.dumps(e, ensure_ascii=False) for e in seen)

        # 上游配置：模型 / 音频格式 / 转写 / VAD / 检索工具；指令里有口语规则
        upd = fake_up.sent[0]
        assert upd["type"] == "session.update"
        sess = upd["session"]
        assert sess["type"] == "realtime" and sess["audio"]["input"]["format"] == {"type": "audio/pcm", "rate": 24000}
        assert sess["audio"]["input"]["transcription"]["model"]
        assert sess["tools"][0]["name"] == "search_course"
        assert "语音通话" in sess["instructions"]

        # 浏览器发音频（二进制 PCM16）→ 上游 input_audio_buffer.append（base64）
        ws.send_bytes(b"\x00\x01" * 160)
        # 学生说话 → 上游提交 u1 → 模型调检索工具
        fake_up.push({"type": "input_audio_buffer.speech_started", "item_id": "u1", "audio_start_ms": 100})
        _recv_until(ws, "speech_started")
        fake_up.push({"type": "input_audio_buffer.speech_stopped", "item_id": "u1"})
        fake_up.push({"type": "input_audio_buffer.committed", "item_id": "u1"})
        fake_up.push({"type": "response.created", "response": {"id": "rt", "status": "in_progress"}})
        fake_up.push({"type": "response.function_call_arguments.done", "response_id": "rt", "call_id": "c1",
                      "name": "search_course", "arguments": json.dumps({"query": "什么是排序"})})
        fake_up.push({"type": "response.done", "response": {"id": "rt", "status": "completed", "output": [{"type": "function_call"}]}})
        cit, seen = _recv_until(ws, "citation")
        assert cit["citation"]["title"] == "排序" and cit["citation"]["topic_id"] == "sorting"
        assert any(e["type"] == "tool" and e["status"] == "start" for e in seen)
        # 检索完 → function_call_output + response.create → 第二段回答（带出处）
        _recv_until(ws, "assistant_transcript")
        # 学生的转写晚到（上游不保证顺序）
        fake_up.push({"type": "conversation.item.input_audio_transcription.completed", "item_id": "u1", "content_index": 0,
                      "transcript": "什么是排序呀"})
        ut, _ = _recv_until(ws, "user_transcript")
        assert ut["text"] == "什么是排序呀"
        # 打断：只对见过的小灯回答发 truncate
        ws.send_text(json.dumps({"type": "interrupt", "item_id": "a2", "audio_end_ms": 480}))
        ws.send_text(json.dumps({"type": "interrupt", "item_id": "bogus", "audio_end_ms": 10}))
        ws.send_text(json.dumps({"type": "hangup"}))
        ended, _ = _recv_until(ws, "ended")
        assert ended["reason"] == "hangup" and ended["saved"] == 3

    assert queries and queries[0][0] == "mini-k12" and queries[0][2] == "k1"
    types = fake_up.types()
    assert "input_audio_buffer.append" in types
    outs = [e for e in fake_up.sent if e["type"] == "conversation.item.create" and e["item"]["type"] == "function_call_output"]
    assert outs and outs[0]["item"]["call_id"] == "c1" and "相邻两个比大小" in outs[0]["item"]["output"]
    truncs = [e for e in fake_up.sent if e["type"] == "conversation.item.truncate"]
    assert truncs == [{"type": "conversation.item.truncate", "item_id": "a2", "content_index": 0, "audio_end_ms": 480}]
    assert fake_up.closed

    msgs = _db_messages(sid)
    assert [(m.role, m.content) for m in msgs] == [
        ("assistant", "你好呀，我是小灯。"),
        ("user", "什么是排序呀"),
        ("assistant", "排序就是把东西按大小排好队。"),
    ]
    assert all(m.source == "realtime" for m in msgs)
    assert msgs[1].voice is True and not msgs[0].citations
    assert msgs[2].citations and msgs[2].citations[0]["title"] == "排序"
    # 接口里带 source，挂断后文字对话接着用
    detail = anon_client.get(f"/api/sessions/{sid}").json()
    assert [m["source"] for m in detail["messages"]] == ["realtime"] * 3
    assert detail["title"] == "语音通话"
    with authutil.db() as db:
        kinds = {e.kind for e in db.query(LearnerEvent).filter(LearnerEvent.session_id == sid)}
    assert "voice_call" in kinds and "interest" in kinds


def test_mute_drops_audio_and_history_is_sent(anon_client, fake_up, monkeypatch):
    sid = _primary(anon_client)
    # 先有一轮文字对话：通话开始时带进上游
    from app.agent import llm

    async def fake_stream(**kw):
        yield {"type": "delta", "text": "好的"}
        yield {"type": "done", "text": "好的", "usage": None, "response_id": "x"}

    monkeypatch.setattr(llm, "stream_text", fake_stream)
    r = anon_client.post("/api/chat", json={"session_id": sid, "text": "我想学排序"})
    assert r.status_code == 200
    with anon_client.websocket_connect(f"/api/realtime/ws?session_id={sid}") as ws:
        _recv_until(ws, "ready")
        _recv_until(ws, "response_done")
        ws.send_text(json.dumps({"type": "mute", "muted": True}))
        ws.send_bytes(b"\x00\x00" * 100)
        ws.send_text(json.dumps({"type": "hangup"}))
        _recv_until(ws, "ended")
    items = [e["item"] for e in fake_up.sent if e["type"] == "conversation.item.create"]
    texts = [(i["role"], i["content"][0]["type"], i["content"][0]["text"]) for i in items if i["type"] == "message"]
    assert ("user", "input_text", "我想学排序") in texts and ("assistant", "output_text", "好的") in texts
    assert "input_audio_buffer.append" not in fake_up.types()
    assert "input_audio_buffer.clear" in fake_up.types()


def test_upstream_closed_mid_call(anon_client, fake_up):
    sid = _primary(anon_client)
    with anon_client.websocket_connect(f"/api/realtime/ws?session_id={sid}") as ws:
        _recv_until(ws, "response_done")
        fake_up.push({"type": "__close__"})
        ended, _ = _recv_until(ws, "ended")
    assert ended["reason"] == "upstream_closed"
    assert [m.content for m in _db_messages(sid)] == ["你好呀，我是小灯，有问题随时问我。"]


def test_one_call_per_user(anon_client, fake_up):
    sid = _primary(anon_client)
    with anon_client.websocket_connect(f"/api/realtime/ws?session_id={sid}") as ws:
        _recv_until(ws, "ready")
        with anon_client.websocket_connect(f"/api/realtime/ws?session_id={sid}") as ws2:
            ev = ws2.receive_json()
        assert ev["code"] == "busy"
        ws.send_text(json.dumps({"type": "hangup"}))
        _recv_until(ws, "ended")


# ---------------------------------------------------------------- 指令与配置
def test_lesson_instructions_voice_mode(anon_client):
    from app.db import base as dbbase
    from app.db.models import ChatSession
    from app.packs.loader import get_pack
    from app.realtime import prompt as rtprompt

    authutil.register_ok(anon_client, "rt_lesson", stage_id="primary")
    s = anon_client.post("/api/sessions", json={"topic_id": "what-is-ai", "lesson_id": "l1"}).json()
    pack = get_pack("mini-k12")
    with dbbase.get_session_factory()() as db:
        sess = db.get(ChatSession, s["id"])
        text = rtprompt.build_instructions(db, pack, pack.profile("k1"), sess)
    assert "【上课】本节课" in text and "实时语音通话" in text
    assert "要用工具" not in text  # 不走"当前步骤要调用工作区工具"那段
    assert "本课在教材的位置" in text
    assert f"不超过 {rtprompt.voice_chars(pack.profile('k1'))} 字" in text
    # 术语提示：本学段知识点"标题：摘要"，来自课程包
    terms = rtprompt.term_lines(pack, pack.profile("k1"))
    assert terms and "常说到的词" in text and terms in text
    # 声音与语气来自课程包 prompts/voice_notes.md，只留本学段小节
    assert "声音与语气" in text and "声音明亮温暖" in text and "像幼儿园老师一样活泼" in text
    assert "沉稳一些" not in text


def test_session_update_fields():
    from app.config import RealtimeConfig
    from app.packs.loader import get_pack
    from app.realtime import bridge, prompt as rtprompt

    pack = get_pack("mini-k12")
    ctx = rtprompt.CallContext(user_id="u", session_id="s", pack=pack, profile=pack.profile("k1"), topic_id=None,
                               textbook_id=None, lesson_id=None, instructions="x")
    cfg = RealtimeConfig(transcription_model="gpt-live-transcribe", turn_detection="server_vad", reasoning_effort="")
    sess = bridge.session_update(cfg, ctx)["session"]
    assert sess["audio"]["input"]["transcription"] == {"model": "gpt-live-transcribe", "languages": ["zh"]}
    assert sess["audio"]["input"]["turn_detection"]["type"] == "server_vad"
    assert "reasoning" not in sess
    cfg2 = RealtimeConfig(noise_reduction="", turn_detection="semantic_vad")
    sess2 = bridge.session_update(cfg2, ctx)["session"]
    assert sess2["audio"]["input"]["noise_reduction"] is None
    # gpt-4o-transcribe：转写提示里追加课程术语（知识点 / 演示标题，来自课程包）
    tr = sess2["audio"]["input"]["transcription"]
    assert tr["model"] == "gpt-4o-transcribe" and tr["language"] == "zh"
    assert tr["prompt"].startswith("课程里常说到的词：") and "排序" in tr["prompt"]
    assert len(tr["prompt"]) <= rtprompt.TRANSCRIBE_TERMS_CHARS + 20
    assert sess2["audio"]["input"]["turn_detection"]["eagerness"] == "auto"


def test_proxy_resolution(monkeypatch):
    for k in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy", "NO_PROXY", "no_proxy"):
        monkeypatch.delenv(k, raising=False)
    url = rtupstream.realtime_url("gpt-realtime-2.1-mini")
    assert url == "wss://api.openai.com/v1/realtime?model=gpt-realtime-2.1-mini"
    assert rtupstream.realtime_url("m", base_url="https://example.com/v1/") == "wss://example.com/v1/realtime?model=m"
    assert rtupstream.resolve_proxy(url) is None
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:7890")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    assert rtupstream.resolve_proxy(url) == "http://127.0.0.1:7890"
    assert rtupstream.resolve_proxy("ws://127.0.0.1:9/x") is None          # NO_PROXY 命中
    assert rtupstream.resolve_proxy(url, "none") is None                   # 配置强制直连
    assert rtupstream.resolve_proxy(url, "http://10.0.0.1:3128") == "http://10.0.0.1:3128"
    monkeypatch.setenv("NO_PROXY", "api.openai.com")
    assert rtupstream.resolve_proxy(url) is None


def test_upstream_quota_close_during_configure(anon_client, fake_up):
    """上游在配置阶段因额度用完关连接（实测：1013 insufficient_quota.credit_balance_exhausted）→ 明确的错误事件。"""

    async def _send(event):
        raise rtupstream.UpstreamClosed("closed", reason="insufficient_quota.credit_balance_exhausted", code=1013)

    fake_up.send = _send
    sid = _primary(anon_client)
    with anon_client.websocket_connect(f"/api/realtime/ws?session_id={sid}") as ws:
        ev = ws.receive_json()
    assert ev["type"] == "error" and ev["fatal"] and ev["code"] == "upstream_quota"
    assert "额度" in ev["message"]


# ---------------------------------------------------------------- 演示工具 show_demo
def _demo_call(fake_up, rid: str, call_id: str, topic_id: str) -> None:
    fake_up.push({"type": "response.created", "response": {"id": rid, "status": "in_progress"}})
    fake_up.push({"type": "response.function_call_arguments.done", "response_id": rid, "call_id": call_id,
                  "name": "show_demo", "arguments": json.dumps({"topic_id": topic_id})})
    fake_up.push({"type": "response.done", "response": {"id": rid, "status": "completed", "output": [{"type": "function_call"}]}})


def _outputs(fake_up) -> dict[str, str]:
    return {e["item"]["call_id"]: e["item"]["output"] for e in fake_up.sent
            if e["type"] == "conversation.item.create" and e["item"]["type"] == "function_call_output"}


def test_demo_tool_spec_and_instructions():
    from app.config import RealtimeConfig
    from app.packs.loader import get_pack
    from app.realtime import bridge, prompt as rtprompt

    pack = get_pack("mini-k12")
    k1 = pack.profile("k1")
    ctx = rtprompt.CallContext(user_id="u", session_id="s", pack=pack, profile=k1, topic_id="sorting",
                               textbook_id=None, lesson_id=None, instructions="x")
    tools = bridge.session_update(RealtimeConfig(), ctx)["session"]["tools"]
    assert [t["name"] for t in tools] == ["search_course", "show_demo"]
    demo = tools[1]
    assert demo["parameters"]["properties"]["topic_id"]["enum"] == ["sorting"]
    assert "sorting：排序" in demo["description"] and "本节课的知识点是 sorting" in demo["description"]
    # 学段不开 animation：一个带演示的知识点都没有 → 只给检索
    no_anim = k1.model_copy(update={"modalities": [m for m in k1.modalities if m != "animation"]})
    ctx2 = rtprompt.CallContext(user_id="u", session_id="s", pack=pack, profile=no_anim, topic_id=None,
                                textbook_id=None, lesson_id=None)
    assert [t["name"] for t in rtprompt.call_tools(ctx2)] == ["search_course"]
    assert rtprompt.demo_topics(pack, no_anim) == []


def test_demo_instructions_mention_tool(anon_client):
    from app.db import base as dbbase
    from app.db.models import ChatSession
    from app.packs.loader import get_pack
    from app.realtime import prompt as rtprompt

    authutil.register_ok(anon_client, "rt_demo_inst", stage_id="primary")
    s = anon_client.post("/api/sessions", json={}).json()
    pack = get_pack("mini-k12")
    with dbbase.get_session_factory()() as db:
        text = rtprompt.build_instructions(db, pack, pack.profile("k1"), db.get(ChatSession, s["id"]))
    assert "show_demo" in text and "你看屏幕上" in text


def test_show_demo_emits_artifact_and_saves(anon_client, fake_up, monkeypatch):
    import time as _time
    from types import SimpleNamespace

    from app.realtime import bridge

    offset = [0.0]
    monkeypatch.setattr(bridge, "time", SimpleNamespace(monotonic=lambda: _time.monotonic() + offset[0]))
    sid = _primary(anon_client, "rt_demo")
    fake_up.replies = ["你好呀，我是小灯。", "你看屏幕上，相邻两个数在比大小。", "好的。", "再看一遍。"]
    with anon_client.websocket_connect(f"/api/realtime/ws?session_id={sid}") as ws:
        _recv_until(ws, "response_done")
        _demo_call(fake_up, "rd", "d1", "sorting")
        art_ev, _ = _recv_until(ws, "artifact")
        art = art_ev["artifact"]
        assert art["title"] == "冒泡排序动画" and art["kind"] == "html" and art["html"]
        assert art["meta"]["modality"] == "animation" and art["meta"]["call"] is True
        _recv_until(ws, "assistant_transcript")
        # 30 秒内同一知识点再调 show_demo：不重放（前端不再收到 artifact），工具结果照常
        _demo_call(fake_up, "rd2", "d2", "sorting")
        _, seen = _recv_until(ws, "assistant_transcript")
        assert all(e["type"] != "artifact" for e in seen)
        # 超过 30 秒再调（学生要"再放一遍"）：重发同一个产物，不重复落库
        offset[0] = bridge.DEMO_DEDUP_SECONDS + 1
        _demo_call(fake_up, "rd3", "d3", "sorting")
        again, _ = _recv_until(ws, "artifact")
        assert again["artifact"]["id"] == art["id"]
        _recv_until(ws, "assistant_transcript")
        ws.send_text(json.dumps({"type": "hangup"}))
        _recv_until(ws, "ended")

    outs = _outputs(fake_up)
    assert "演示《冒泡排序动画》已经在学生屏幕上自动播放" in outs["d1"]
    assert outs["d2"] == outs["d1"] and "d3" in outs   # 不重放时工具结果照常
    msgs = _db_messages(sid)
    with_art = [m for m in msgs if m.artifacts]
    assert len(with_art) == 1
    m = with_art[0]
    assert m.role == "assistant" and m.source == "realtime" and m.content == "你看屏幕上，相邻两个数在比大小。"
    assert m.artifacts[0]["id"] == art["id"] and m.artifacts[0]["html"]
    # 会话详情照常带出产物（公开版）
    detail = anon_client.get(f"/api/sessions/{sid}").json()
    assert any(a["id"] == art["id"] for dm in detail["messages"] for a in (dm.get("artifacts") or []))


def test_show_demo_without_demo_falls_back_to_words(anon_client, fake_up):
    sid = _primary(anon_client, "rt_nodemo")
    fake_up.replies = ["你好呀。", "人工智能就是让机器变聪明。"]
    with anon_client.websocket_connect(f"/api/realtime/ws?session_id={sid}") as ws:
        _recv_until(ws, "response_done")
        _demo_call(fake_up, "rd", "d1", "what-is-ai")   # 没配演示的知识点
        _, seen = _recv_until(ws, "assistant_transcript")
        assert all(e["type"] != "artifact" for e in seen)
        ws.send_text(json.dumps({"type": "hangup"}))
        ended, _ = _recv_until(ws, "ended")
    assert ended["reason"] == "hangup"
    from app.realtime import prompt as rtprompt

    assert _outputs(fake_up)["d1"] == rtprompt.DEMO_MISSING
    assert not any(m.artifacts for m in _db_messages(sid))


def test_show_demo_failure_does_not_break_call(anon_client, fake_up, monkeypatch):
    from app.realtime import prompt as rtprompt

    async def boom(ctx, topic_id):
        raise RuntimeError("读不了预制文件")

    monkeypatch.setattr(rtprompt, "build_demo", boom)
    sid = _primary(anon_client, "rt_demo_fail")
    fake_up.replies = ["你好呀。", "我用话给你讲。"]
    with anon_client.websocket_connect(f"/api/realtime/ws?session_id={sid}") as ws:
        _recv_until(ws, "response_done")
        _demo_call(fake_up, "rd", "d1", "sorting")
        _recv_until(ws, "assistant_transcript")
        ws.send_text(json.dumps({"type": "hangup"}))
        ended, _ = _recv_until(ws, "ended")
    assert ended["reason"] == "hangup"
    assert _outputs(fake_up)["d1"] == rtprompt.DEMO_MISSING


def test_show_demo_kept_when_reply_empty(anon_client, fake_up):
    """放了演示、小灯那段没有文字（没落成消息）：挂断时单独补一条小灯消息带着演示。"""
    sid = _primary(anon_client, "rt_demo_carry")
    fake_up.replies = ["你好呀。", ""]
    with anon_client.websocket_connect(f"/api/realtime/ws?session_id={sid}") as ws:
        _recv_until(ws, "response_done")
        _demo_call(fake_up, "rd", "d1", "sorting")
        _recv_until(ws, "artifact")
        _recv_until(ws, "assistant_transcript")
        ws.send_text(json.dumps({"type": "hangup"}))
        _recv_until(ws, "ended")
    msgs = _db_messages(sid)
    with_art = [m for m in msgs if m.artifacts]
    assert len(with_art) == 1 and with_art[0].role == "assistant" and with_art[0].source == "realtime"
    assert "冒泡排序动画" in with_art[0].content
