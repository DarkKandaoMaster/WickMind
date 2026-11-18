"""讲解动画联动：演示直出的提示文字（不提不存在的按钮）+ 演示播完后的自动点评（intent="demo_review"）。"""

from __future__ import annotations

import json

import pytest

from app.db import base as dbbase
from app.db.models import DEMO_REVIEW_MARKER, HIDDEN_MARKERS, ChatSession

from .authutil import register_ok

PID = "undergrad"
DEMO_TOPIC = "traversal-recursive"   # mini-ds：五步 预习 → 演示 → 练习 → 编程 → 小结，demos = traverse
OLD_BUTTONS = ("点“播放”", "点\"播放\"", "换一个输入", "拖动进度条")


def _events(resp):
    return [json.loads(line[len("data: "):]) for line in resp.text.splitlines() if line.startswith("data: ")]


@pytest.fixture
def scripted_llm(monkeypatch):
    calls: list[dict] = []

    async def _fake(**kw):
        calls.append(kw)
        yield {"type": "delta", "text": "看到了吧。"}
        yield {"type": "done", "text": "看到了吧。", "usage": {"input": 1, "output": 1}, "response_id": "r1"}

    monkeypatch.setattr("app.agent.orchestrator.llm.stream_text", _fake)

    async def no_rag(*a, **k):
        return []

    monkeypatch.setattr("app.agent.orchestrator.retriever.retrieve", no_rag)
    return calls


def _demo_artifact(client) -> tuple[str, dict]:
    """开场（预习讲解）→ "继续" 直出默认演示；返回 (会话 id, 演示产物)。"""
    s = client.post("/api/sessions", json={"profile_id": PID, "topic_id": DEMO_TOPIC}).json()
    client.post("/api/chat", json={"session_id": s["id"], "text": None})
    evs = _events(client.post("/api/chat", json={"session_id": s["id"], "text": "继续"}))
    art = next(e["artifact"] for e in evs if e["type"] == "artifact")
    return s["id"], art


def test_direct_demo_note_describes_autoplay_player(client, scripted_llm):
    _sid, art = _demo_artifact(client)
    assert art["meta"]["auto"] is True
    note = scripted_llm[-1]["input"][-1]["content"]
    assert note.startswith("【系统消息") and "不要调用任何工具" in note
    assert "自动从头播放" in note and "暂停 / 重播 / 上一步 / 下一步 / 速度" in note
    assert not any(b in note for b in OLD_BUTTONS)
    assert "下一步「练习」" in note
    # 大学学段没开 voice：不说"朗读"
    assert "朗读" not in note


def test_demo_review_intent(client, scripted_llm):
    sid, art = _demo_artifact(client)
    n_calls = len(scripted_llm)
    evs = _events(client.post("/api/chat", json={
        "session_id": sid, "text": None, "intent": "demo_review", "workspace": {"artifact_id": art["id"]},
    }))
    types = [e["type"] for e in evs]
    assert "citation" not in types and "artifact" not in types and "status" not in types
    assert types[-2:] == ["lesson", "done"] and evs[-1]["message_id"]
    assert len(scripted_llm) == n_calls + 1
    call = scripted_llm[-1]
    assert call["tools"] is None  # 不给生成器工具
    req = call["input"][-1]["content"]
    assert req.startswith("【演示点评】") and art["title"] in req
    assert "下一步「练习」" in req  # 当前步骤 = 练习（演示已完成）
    assert "这一轮：学生刚看完工作区里的演示" in call["instructions"]
    assert "立刻调用工具" not in call["instructions"]  # 不走"生成器步骤"那段指示
    assert DEMO_REVIEW_MARKER not in json.dumps(call["input"], ensure_ascii=False)

    # 隐藏标记不出现在会话详情；已点评的产物列在 demo_reviews 里
    detail = client.get(f"/api/sessions/{sid}").json()
    assert all(m["content"] not in HIDDEN_MARKERS for m in detail["messages"])
    assert detail["messages"][-1]["role"] == "assistant" and detail["messages"][-1]["content"] == "看到了吧。"
    assert detail["demo_reviews"] == [art["id"]]
    with dbbase.get_session_factory()() as db:
        sess = db.get(ChatSession, sid)
        hidden = [m for m in sess.messages if m.content == DEMO_REVIEW_MARKER]
        assert len(hidden) == 1 and hidden[0].citations == [{"kind": "demo_review", "artifact_id": art["id"]}]

    # 同一个产物再来一次（重播 / 刷新后）：无操作，不调模型、不落库
    evs = _events(client.post("/api/chat", json={
        "session_id": sid, "text": None, "intent": "demo_review", "workspace": {"artifact_id": art["id"]},
    }))
    assert [e["type"] for e in evs] == ["lesson", "done"] and evs[-1]["message_id"] is None
    assert len(scripted_llm) == n_calls + 1

    # 下一句话的历史里看不到点评标记
    client.post("/api/chat", json={"session_id": sid, "text": "为什么中序是左根右？"})
    assert all(h.get("content") != DEMO_REVIEW_MARKER for h in scripted_llm[-1]["input"])


def test_demo_review_noop_for_bad_target(client, scripted_llm):
    sid, _art = _demo_artifact(client)
    n = len(scripted_llm)
    for ws in (None, {"artifact_id": "nope"}):
        body = {"session_id": sid, "text": None, "intent": "demo_review", **({"workspace": ws} if ws else {})}
        evs = _events(client.post("/api/chat", json=body))
        assert evs[-1] == {"type": "done", "message_id": None, "usage": None}
    assert len(scripted_llm) == n


def test_demo_review_only_in_lesson_sessions(client, scripted_llm):
    s = client.post("/api/sessions", json={}).json()
    r = client.post("/api/chat", json={"session_id": s["id"], "text": None, "intent": "demo_review"})
    assert r.status_code == 400


def test_demo_review_prebuilt_with_voice(anon_client, scripted_llm):
    """K12 预制动画：直出说明叫"讲解动画"、不提旧按钮；点评轮引到本节的下一步。"""
    register_ok(anon_client, "k12demo", stage_id="junior")
    s = anon_client.post("/api/sessions", json={"topic_id": "sorting"}).json()
    anon_client.post("/api/chat", json={"session_id": s["id"], "text": None})
    evs = _events(anon_client.post("/api/chat", json={"session_id": s["id"], "text": "好的，继续"}))
    art = next(e["artifact"] for e in evs if e["type"] == "artifact")
    assert art["meta"]["generator"] == "prebuilt"
    note = scripted_llm[-1]["input"][-1]["content"]
    assert "讲解动画" in note and not any(b in note for b in OLD_BUTTONS)
    evs = _events(anon_client.post("/api/chat", json={
        "session_id": s["id"], "text": None, "intent": "demo_review", "workspace": {"artifact_id": art["id"]},
    }))
    assert evs[-1]["message_id"]
    lesson = [e for e in evs if e["type"] == "lesson"][-1]
    nxt = lesson["current"]["label"]
    assert f"下一步「{nxt}」" in scripted_llm[-1]["input"][-1]["content"]


def test_demo_player_text_mentions_voice_only_when_enabled():
    from app.agent import orchestrator
    from app.packs.loader import get_pack

    pack = get_pack("mini-k12")
    assert "朗读" in orchestrator.demo_player_text(pack.profile("k1"))      # k1 开了 voice
    assert "朗读" not in orchestrator.demo_player_text(pack.profile("k2"))
