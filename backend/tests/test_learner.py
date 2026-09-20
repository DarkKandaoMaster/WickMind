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
    from app.agent.generators.base import theme_css
    from app.packs.loader import get_active_pack

    html = quiz.render_html(cfg, theme_css(get_active_pack().profile("p2")))
    # 固定模板跟随学段主题色：靛蓝硬编码已换成变量，:root 里注入 meadow 主色
    assert "--primary:#399d57" in html and "#6366f1" not in html and "__THEME__" not in html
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

    # 重置学习记录
    assert client.delete("/api/learner/mastery").json()["deleted"] == 5
    assert client.get("/api/learner/mastery").json() == [] and client.get("/api/learner/events").json() == []


def test_learner_summary_reaches_prompt(client, fake_llm):
    from app.learner import service
    from app.packs.loader import get_active_pack

    pack = get_active_pack()
    pid = "p2"
    s = client.post("/api/sessions", json={"profile_id": pid}).json()
    # 没记录 → 摘要为空，提示词里没有学习记录段
    client.post("/api/chat", json={"session_id": s["id"], "text": None})
    assert "这位学生的学习记录" not in fake_llm[-1]["instructions"]

    ev = lambda topic, c, t: client.post(
        "/api/learner/events",
        json={"session_id": s["id"], "kind": "quiz_result", "topic_id": topic, "payload": {"correct": c, "total": t}},
    )
    ev("what-is-algorithm", 4, 4)
    ev("sorting", 1, 6)
    client.post("/api/chat", json={"session_id": s["id"], "text": "接下来学什么？"})
    ins = fake_llm[-1]["instructions"]
    assert "这位学生的学习记录" in ins and "什么是算法：50" in ins and "排序算法：8" in ins
    assert "需要巩固：排序算法" in ins
    # what-is-algorithm 50 分未达 60，control-flow 还不能解锁；清单里第一个未掌握、无前置的知识点会被推荐
    assert "可以往下学的：什么是人工智能" in ins

    # 再练一次算法 → 75 分掌握 → 解锁"顺序、分支与循环"
    ev("what-is-algorithm", 4, 4)
    from app.db.base import get_session_factory

    db = get_session_factory()()
    try:
        scores = {m.topic_id: m.score for m in service.all_mastery(db, pack.id)}
        assert "control-flow" in service.next_topics(pack, pid, scores)
        assert "what-is-algorithm" not in service.next_topics(pack, pid, scores)
    finally:
        db.close()

    m = client.get("/api/learner/mastery").json()
    assert {x["title"] for x in m} == {"什么是算法", "排序算法"}
