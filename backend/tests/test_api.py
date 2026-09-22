import json


def _events(resp):
    return [json.loads(line[len("data: ") :]) for line in resp.text.splitlines() if line.startswith("data: ")]


def test_pack_and_syllabus(client):
    pack = client.get("/api/pack").json()
    assert pack["profiles"]
    pid = pack["profiles"][0]["id"]
    syl = client.get(f"/api/pack/syllabus/{pid}").json()
    assert syl and syl[0]["topics"]
    assert client.get("/api/pack/syllabus/nope").status_code == 404


def test_session_lifecycle_and_chat(client, fake_llm):
    pid = client.get("/api/pack").json()["default_profile"]
    s = client.post("/api/sessions", json={"profile_id": pid}).json()
    assert s["profile_id"] == pid

    # 主动开场：text 为 None
    r = client.post("/api/chat", json={"session_id": s["id"], "text": None})
    evs = _events(r)
    assert [e["type"] for e in evs] == ["delta", "delta", "delta", "done"]
    kick_input = fake_llm[-1]["input"]
    assert kick_input[-1]["role"] == "user" and "主动开场" in kick_input[-1]["content"]

    # 正常提问
    r = client.post("/api/chat", json={"session_id": s["id"], "text": "什么是排序？"})
    assert _events(r)[-1]["type"] == "done"
    sent = fake_llm[-1]["input"]
    # 开场标记不进入历史；历史 = 开场回复 + 本次提问
    assert [m["role"] for m in sent] == ["assistant", "user"]
    assert sent[-1]["content"] == "什么是排序？"
    assert "小灯" in fake_llm[-1]["instructions"]

    detail = client.get(f"/api/sessions/{s['id']}").json()
    assert [m["role"] for m in detail["messages"]] == ["assistant", "user", "assistant"]
    assert detail["title"] == "什么是排序？"

    listed = client.get("/api/sessions").json()
    assert listed["items"][0]["id"] == s["id"] and listed["next_cursor"] is None
    assert client.delete(f"/api/sessions/{s['id']}").json()["ok"]
    assert client.get(f"/api/sessions/{s['id']}").status_code == 404


def test_chat_rejects_blank(client):
    pid = client.get("/api/pack").json()["default_profile"]
    s = client.post("/api/sessions", json={"profile_id": pid}).json()
    assert client.post("/api/chat", json={"session_id": s["id"], "text": "   "}).status_code == 400
    assert client.post("/api/chat", json={"session_id": "missing", "text": "hi"}).status_code == 404
