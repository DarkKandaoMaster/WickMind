import json


def test_quiz_config_parse_and_render():
    from app.agent.generators import quiz

    raw = json.dumps(
        {
            "title": "排序闯关",
            "intro": "来试试",
            "items": [
                {"type": "choice", "question": "q", "options": ["a", "b", "c"], "answer": 1, "explanation": "e"},
                {"type": "choice", "question": "bad", "options": ["a"], "answer": 5},
                {"type": "truefalse", "statement": "s", "answer": False},
                {"type": "match", "prompt": "m", "pairs": [["a", "A"], ["b", "B"], ["c"]]},
                {"type": "order", "prompt": "o", "steps": ["1", "2", "3"]},
                {"type": "essay", "question": "x"},
            ],
        },
        ensure_ascii=False,
    )
    cfg = quiz.parse_config(raw)
    assert [i["type"] for i in cfg["items"]] == ["choice", "truefalse", "match", "order"]
    assert cfg["items"][2]["pairs"] == [["a", "A"], ["b", "B"]]
    cfg["topicId"] = "sorting"
    html = quiz.render_html(cfg)
    assert html.count("<!DOCTYPE") == 1 and '"topicId": "sorting"' in html and "排序闯关" in html


def test_learner_events_update_mastery(client):
    pack = client.get("/api/pack").json()
    pid = pack["default_profile"]
    s = client.post("/api/sessions", json={"profile_id": pid}).json()

    r = client.post(
        "/api/learner/events",
        json={"session_id": s["id"], "kind": "quiz_result", "topic_id": "sorting", "payload": {"correct": 3, "total": 4, "score": 350}},
    ).json()
    assert r["ok"] and r["mastery"]["topic_id"] == "sorting"
    assert abs(r["mastery"]["score"] - 0.375) < 1e-6 and r["mastery"]["attempts"] == 1

    r2 = client.post(
        "/api/learner/events", json={"session_id": s["id"], "kind": "code_check_passed", "topic_id": "sorting", "payload": {}}
    ).json()
    assert abs(r2["mastery"]["score"] - (0.375 + 0.4 * (1 - 0.375))) < 1e-6

    # 只记录不更新
    r3 = client.post("/api/learner/events", json={"session_id": s["id"], "kind": "code_run", "topic_id": "sorting"}).json()
    assert r3["mastery"] is None
    # 未知知识点不建掌握度
    r4 = client.post(
        "/api/learner/events",
        json={"session_id": s["id"], "kind": "quiz_result", "topic_id": "nope", "payload": {"correct": 1, "total": 1}},
    ).json()
    assert r4["mastery"] is None

    m = client.get("/api/learner/mastery").json()
    assert len(m) == 1 and m[0]["attempts"] == 2
    evs = client.get("/api/learner/events").json()
    assert len(evs) == 4 and evs[0]["kind"] == "quiz_result"
    assert client.post("/api/learner/events", json={"session_id": "x", "kind": "quiz_result"}).status_code == 404
