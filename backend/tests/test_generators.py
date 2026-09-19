import json

from app.agent import generators
from app.agent.generators.base import clean_html
from app.packs.loader import get_active_pack


def _events(resp):
    return [json.loads(line[6:]) for line in resp.text.splitlines() if line.startswith("data: ")]


def test_clean_html_strips_fence_and_trailing_junk():
    raw = "```html\n<!DOCTYPE html><html><body>hi</body></html>\n```\n后记"
    assert clean_html(raw) == "<!DOCTYPE html><html><body>hi</body></html>"
    assert clean_html("说明：\n<html><body>x</body></html>") == "<html><body>x</body></html>"


def test_tools_follow_profile_modalities():
    pack = get_active_pack()
    for p in pack.profiles:
        names = {t["name"] for t in generators.tools_for(p)}
        assert ("create_animation" in names) == ("animation" in p.modalities)


def test_chat_with_tool_call_emits_artifact(client, monkeypatch):
    pack = client.get("/api/pack").json()
    pid = next(p["id"] for p in pack["profiles"] if "animation" in p["modalities"])
    s = client.post("/api/sessions", json={"profile_id": pid}).json()

    calls = []

    async def fake_stream(**kw):
        calls.append(kw)
        if kw.get("previous_response_id"):
            # 第二轮：收尾
            assert kw["input"][0]["type"] == "function_call_output"
            yield {"type": "delta", "text": "点开始就能看到啦。"}
            yield {"type": "done", "text": "点开始就能看到啦。", "usage": {"input": 1, "output": 1}, "response_id": "r2"}
            return
        assert kw["tools"] and kw["tools"][0]["name"] == "create_animation"
        yield {"type": "delta", "text": "我来做个动画。"}
        yield {
            "type": "tool_call",
            "call_id": "c1",
            "name": "create_animation",
            "arguments": json.dumps({"topic_id": "sorting", "title": "冒泡排序", "concept_overview": "x", "key_points": ["a"], "design_idea": "y"}),
        }
        yield {"type": "done", "text": "我来做个动画。", "usage": {"input": 1, "output": 1}, "response_id": "r1"}

    async def fake_generate(**kw):
        assert "动画" in kw["instructions"] and "冒泡排序" in kw["input"]
        return "<!DOCTYPE html><html><body><canvas id=\"canvas\"></canvas></body></html>"

    monkeypatch.setattr("app.agent.orchestrator.llm.stream_text", fake_stream)
    monkeypatch.setattr("app.agent.generators.animation.llm.generate_text", fake_generate)

    async def no_rag(*a, **k):
        return []

    monkeypatch.setattr("app.agent.orchestrator.retriever.retrieve", no_rag)

    r = client.post("/api/chat", json={"session_id": s["id"], "text": "给我看看冒泡排序的动画"})
    evs = _events(r)
    types = [e["type"] for e in evs]
    assert types == ["delta", "status", "artifact", "status", "delta", "delta", "done"]
    art = evs[2]["artifact"]
    assert art["kind"] == "html" and art["title"] == "冒泡排序" and art["html"].startswith("<!DOCTYPE")
    assert art["meta"]["topic_id"] == "sorting"
    assert "工作区工具" in calls[0]["instructions"]

    detail = client.get(f"/api/sessions/{s['id']}").json()
    last = detail["messages"][-1]
    assert last["content"] == "我来做个动画。\n\n点开始就能看到啦。"
    assert last["artifacts"][0]["id"] == art["id"]


def test_kickoff_has_no_tools(client, fake_llm):
    pid = client.get("/api/pack").json()["default_profile"]
    s = client.post("/api/sessions", json={"profile_id": pid}).json()
    client.post("/api/chat", json={"session_id": s["id"], "text": None})
    assert not fake_llm[-1].get("tools")
