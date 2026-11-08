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


def test_pack_single_profile(client):
    """数据结构版课程包只有一个 profile；不开 voice。"""
    pack = client.get("/api/pack").json()
    assert pack["id"] == "mini-ds" and [p["id"] for p in pack["profiles"]] == ["undergrad"]
    prof = pack["profiles"][0]
    assert "voice" not in prof["modalities"]
    assert [s["id"] for s in prof["lesson_steps"]] == ["preview", "demo", "quiz", "code", "summary"]
    syl = client.get("/api/pack/syllabus/undergrad").json()
    assert [[t["number"] for t in ch["topics"]] for ch in syl] == [["5.1", "5.5"], ["7.3", "7.7"]]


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


def test_voice_flag_marks_user_message(client, fake_llm):
    """带 voice: true 发消息后，历史消息里该 user 消息 voice 为 true，助手消息不是。"""
    pid = client.get("/api/pack").json()["default_profile"]
    s = client.post("/api/sessions", json={"profile_id": pid}).json()

    r = client.post("/api/chat", json={"session_id": s["id"], "text": "什么是队列？", "voice": True})
    assert _events(r)[-1]["type"] == "done"

    detail = client.get(f"/api/sessions/{s['id']}").json()
    by_role = {m["role"]: m for m in detail["messages"]}
    assert by_role["user"]["voice"] is True
    assert by_role["assistant"]["voice"] in (False, None)

    # 不传 voice 时默认为 False
    r2 = client.post("/api/chat", json={"session_id": s["id"], "text": "继续"})
    assert _events(r2)[-1]["type"] == "done"
    detail2 = client.get(f"/api/sessions/{s['id']}").json()
    last_user = [m for m in detail2["messages"] if m["role"] == "user"][-1]
    assert last_user["voice"] in (False, None)

    listed = client.get("/api/sessions").json()
    assert listed["items"][0]["id"] == s["id"] and listed["next_cursor"] is None
    assert client.delete(f"/api/sessions/{s['id']}").json()["ok"]
    assert client.get(f"/api/sessions/{s['id']}").status_code == 404


def test_chat_rejects_blank(client):
    pid = client.get("/api/pack").json()["default_profile"]
    s = client.post("/api/sessions", json={"profile_id": pid}).json()
    assert client.post("/api/chat", json={"session_id": s["id"], "text": "   "}).status_code == 400
    assert client.post("/api/chat", json={"session_id": "missing", "text": "hi"}).status_code == 404


def test_classroom_teacher_assignment_routes_removed(client):
    """比赛版去掉了课堂 / 作业 / 老师端接口；syllabus 的节不再带 open。"""
    for path in ("/api/live/current", "/api/assignments", "/api/teacher/classes"):
        assert client.get(path).status_code == 404, path
    chapters = client.get("/api/pack/syllabus/undergrad").json()
    assert chapters and all("open" not in t for ch in chapters for t in ch["topics"])



# ---------------------------------------------------------------- 多课程包
def test_pack_by_query_and_by_account(anon_client):
    from tests import authutil

    assert anon_client.get("/api/pack").json()["id"] == "mini-ds"  # 没上下文：default_pack
    pk = anon_client.get("/api/pack", params={"pack_id": "mini-k12"}).json()
    assert pk["id"] == "mini-k12" and [p["id"] for p in pk["profiles"]] == ["k1", "k2"]
    k1 = pk["profiles"][0]
    assert k1["voice_first"] is True and k1["examples"] == ["给我讲个故事", "考考我"] and k1["composer_hint"] == "想听故事吗？"
    assert [s["kind"] for s in k1["lesson_steps"]] == ["storybook", "game", "summary"]
    assert pk["textbooks"] == ["tb-junior", "tb-junior-b", "tb-primary"]
    assert anon_client.get("/api/pack", params={"pack_id": "nope"}).status_code == 404
    # 登录后：账号的课程包
    authutil.register_ok(anon_client, "多包同学", stage_id="primary")
    assert anon_client.get("/api/pack").json()["id"] == "mini-k12"
    assert anon_client.get("/api/pack", params={"pack_id": "mini-ds"}).json()["id"] == "mini-ds"


def test_syllabus_multi_profile(anon_client):
    syl = anon_client.get("/api/pack/syllabus/k1", params={"pack_id": "mini-k12"}).json()
    assert [[t["number"] for t in ch["topics"]] for ch in syl] == [["1.1", "1.2", "1.3"], ["2.1", "2.2"]]
    t = {x["id"]: x for ch in syl for x in ch["topics"]}
    assert t["image-recognition"]["prerequisites"] == ["what-is-ai"]
    assert t["sorting"]["depth"] == {"k1": "体验", "k2": "原理"} and t["sorting"]["profiles"] == []
    assert t["image-recognition"]["resources"] == [
        {"kind": "video", "title": "图像识别小视频", "url": "https://example.com/v.mp4", "note": "3 分钟"}]
    assert all("open" not in x for x in t.values())
    k2 = anon_client.get("/api/pack/syllabus/k2", params={"pack_id": "mini-k12"}).json()
    assert {x["id"]: x for ch in k2 for x in ch["topics"]}["searching"]["profiles"] == ["k2"]
    assert anon_client.get("/api/pack/syllabus/undergrad", params={"pack_id": "mini-k12"}).status_code == 404


def test_sessions_and_chat_follow_session_pack(client, fake_llm):
    """账号没选学段（默认 mini-ds）也能在 mini-k12 里开会话；/api/chat 按会话的课程包走。"""
    s = client.post("/api/sessions", json={"pack_id": "mini-k12", "profile_id": "k1", "topic_id": "sorting"}).json()
    assert (s["pack_id"], s["profile_id"], s["topic"]["number"]) == ("mini-k12", "k1", "2.2")
    evs = _events(client.post("/api/chat", json={"session_id": s["id"], "text": None}))
    assert evs[-1]["type"] == "done"
    lesson = [e for e in evs if e["type"] == "lesson"][-1]
    assert [x["kind"] for x in lesson["steps"]] == ["storybook", "game", "summary"]
    assert "1～3 年级" in fake_llm[-1]["instructions"]
    detail = client.get(f"/api/sessions/{s['id']}").json()
    assert detail["lesson"]["topic"]["id"] == "sorting"
    # 会话列表按课程包分开
    assert s["id"] in {x["id"] for x in client.get("/api/sessions", params={"pack_id": "mini-k12"}).json()["items"]}
    assert s["id"] not in {x["id"] for x in client.get("/api/sessions").json()["items"]}
    # 学习事件记到会话的课程包上
    r = client.post("/api/learner/events", json={"session_id": s["id"], "kind": "quiz_result",
                                                  "payload": {"correct": 2, "total": 2}}).json()
    assert r["mastery"]["topic_id"] == "sorting"
    assert client.get("/api/learner/mastery", params={"pack_id": "mini-k12"}).json()[0]["profile_id"] == "k1"
    assert client.get("/api/learner/mastery").json() == []
    m = client.get("/api/learner/map", params={"pack_id": "mini-k12", "profile_id": "k1"}).json()
    assert m["pack_id"] == "mini-k12" and m["totals"]["topics"] == 5
    assert client.post("/api/sessions", json={"pack_id": "nope"}).status_code == 400
    assert client.post("/api/sessions", json={"pack_id": "mini-k12", "profile_id": "zz"}).status_code == 400
