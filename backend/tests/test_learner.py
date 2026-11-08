import json


def test_quiz_config_parse_and_render():
    from app.agent.generators import quiz

    raw = json.dumps(
        {
            "title": "查找闯关",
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
    cfg["topicId"] = "binary-search"
    from app.agent.generators.base import theme_css
    from app.packs.loader import get_active_pack

    html = quiz.render_html(cfg, theme_css(get_active_pack().profile("undergrad")))
    # 固定模板跟随课程包主题色：靛蓝硬编码已换成变量，:root 里注入主色（方格纸：墨色 + 琥珀）
    assert "--primary:#16213B" in html and "--accent:#D9962B" in html and "#6366f1" not in html and "__THEME__" not in html
    # 纸面中性色一并注入，模板里用变量、不写死
    assert "--paper:#FFFFFF" in html and "--danger-soft:#FBE9E7" in html and "WIDGET_PROGRESS" in html
    assert html.count("<!DOCTYPE") == 1 and '"topicId": "binary-search"' in html and "查找闯关" in html


def test_learner_events_update_mastery(client):
    pack = client.get("/api/pack").json()
    pid = pack["default_profile"]
    s = client.post("/api/sessions", json={"profile_id": pid}).json()

    r = client.post(
        "/api/learner/events",
        json={"session_id": s["id"], "kind": "quiz_result", "topic_id": "binary-search", "payload": {"correct": 3, "total": 4, "score": 350}},
    ).json()
    assert r["ok"] and r["mastery"]["topic_id"] == "binary-search"
    assert abs(r["mastery"]["score"] - 0.375) < 1e-6 and r["mastery"]["attempts"] == 1

    r2 = client.post(
        "/api/learner/events", json={"session_id": s["id"], "kind": "code_check_passed", "topic_id": "binary-search", "payload": {}}
    ).json()
    assert abs(r2["mastery"]["score"] - (0.375 + 0.4 * (1 - 0.375))) < 1e-6

    # 只记录不更新
    r3 = client.post("/api/learner/events", json={"session_id": s["id"], "kind": "code_run", "topic_id": "binary-search"}).json()
    assert r3["mastery"] is None
    # 未知知识点不建掌握度
    r4 = client.post(
        "/api/learner/events",
        json={"session_id": s["id"], "kind": "quiz_result", "topic_id": "nope", "payload": {"correct": 1, "total": 1}},
    ).json()
    assert r4["mastery"] is None

    m = client.get("/api/learner/mastery").json()
    assert len(m) == 1 and m[0]["attempts"] == 2
    evs = [e for e in client.get("/api/learner/events").json() if e["kind"] != "badge"]  # 徽章事件另算
    assert len(evs) == 4 and evs[0]["kind"] == "quiz_result"
    assert client.post("/api/learner/events", json={"session_id": "x", "kind": "quiz_result"}).status_code == 404

    # 重置学习记录
    assert client.delete("/api/learner/mastery").json()["deleted"] == 7  # 1 条掌握度 + 4 条事件 + 2 枚徽章（第一次练习、一次全对）
    assert client.get("/api/learner/mastery").json() == [] and client.get("/api/learner/events").json() == []


def test_learner_summary_reaches_prompt(client, fake_llm):
    from app.learner import service
    from app.packs.loader import get_active_pack

    pack = get_active_pack()
    pid = "undergrad"
    s = client.post("/api/sessions", json={"profile_id": pid}).json()
    # 没记录 → 摘要为空，提示词里没有学习记录段
    client.post("/api/chat", json={"session_id": s["id"], "text": None})
    assert "这位学生的学习记录" not in fake_llm[-1]["instructions"]

    ev = lambda topic, c, t: client.post(
        "/api/learner/events",
        json={"session_id": s["id"], "kind": "quiz_result", "topic_id": topic, "payload": {"correct": c, "total": t}},
    )
    ev("tree-basics", 4, 4)
    ev("binary-search", 1, 6)
    client.post("/api/chat", json={"session_id": s["id"], "text": "接下来学什么？"})
    ins = fake_llm[-1]["instructions"]
    assert "这位学生的学习记录" in ins and "树的定义和基本术语：50" in ins and "折半查找与判定树：8" in ins
    assert "需要巩固：折半查找与判定树" in ins
    # tree-basics 50 分未达 60，traversal-recursive 还不能解锁；未掌握、无前置的知识点按顺序推荐
    assert "可以往下学的：树的定义和基本术语、折半查找与判定树" in ins

    # 再练一次 → 75 分掌握 → 解锁"遍历二叉树"
    ev("tree-basics", 4, 4)
    from app.db.base import get_session_factory

    db = get_session_factory()()
    try:
        scores = {m.topic_id: m.score for m in service.all_mastery(db, pack.id, user_id=client.user_id)}
        assert "traversal-recursive" in service.next_topics(pack, pid, scores)
        assert "tree-basics" not in service.next_topics(pack, pid, scores)
    finally:
        db.close()

    m = client.get("/api/learner/mastery").json()
    assert {x["title"] for x in m} == {"树的定义和基本术语", "折半查找与判定树"}


def test_migrate_adds_profile_id_to_old_mastery_table(tmp_path):
    """老库（mastery 没有 profile_id）启动时自动补列，并按学习事件归到对应学段。"""
    from sqlalchemy import create_engine, text

    from app.db import base

    url = f"sqlite:///{(tmp_path / 'old.db').as_posix()}"
    eng = create_engine(url)
    with eng.begin() as c:
        c.execute(text("CREATE TABLE mastery (id INTEGER PRIMARY KEY, pack_id VARCHAR(64), topic_id VARCHAR(64), score FLOAT, attempts INTEGER, updated_at DATETIME)"))
        c.execute(text("CREATE UNIQUE INDEX ux_mastery_pack_topic ON mastery (pack_id, topic_id)"))
        c.execute(text("CREATE TABLE learner_events (id VARCHAR(32) PRIMARY KEY, session_id VARCHAR(32), pack_id VARCHAR(64), profile_id VARCHAR(64), kind VARCHAR(32), topic_id VARCHAR(64), payload JSON, created_at DATETIME)"))
        c.execute(text("INSERT INTO mastery VALUES (1, 'mini-ds', 'binary-search', 0.4, 2, '2026-09-20 00:00:00')"))
        c.execute(text("INSERT INTO mastery VALUES (2, 'mini-ds', 'tree-basics', 0.7, 1, '2026-09-20 00:00:00')"))
        c.execute(text("INSERT INTO learner_events VALUES ('e1', NULL, 'mini-ds', 'old-profile', 'quiz_result', 'binary-search', NULL, '2026-09-20 00:00:00')"))
        c.execute(text("INSERT INTO learner_events VALUES ('e2', NULL, 'mini-ds', 'undergrad', 'quiz_result', 'binary-search', NULL, '2026-09-20 01:00:00')"))
    eng.dispose()

    eng = create_engine(url)
    base.Base.metadata.create_all(eng)
    base._migrate(eng)
    base._migrate(eng)  # 幂等
    with eng.connect() as c:
        rows = c.execute(text("SELECT topic_id, profile_id FROM mastery ORDER BY id")).all()
    assert rows == [("binary-search", "undergrad"), ("tree-basics", "")]
    eng.dispose()


def test_animation_events_only_raise_mastery(client):
    pid = client.get("/api/pack").json()["default_profile"]
    s = client.post("/api/sessions", json={"profile_id": pid}).json()

    def post(kind, topic="binary-search", payload=None):
        return client.post(
            "/api/learner/events",
            json={"session_id": s["id"], "kind": kind, "topic_id": topic, "payload": payload or {}},
        ).json()

    # animation_started 只记录
    assert post("animation_started")["mastery"] is None
    # animation_finished：观测 0.5、α=0.15，从 0 起 → 0.075
    r = post("animation_finished")
    assert abs(r["mastery"]["score"] - 0.075) < 1e-6 and r["mastery"]["attempts"] == 1
    r = post("animation_finished")
    assert abs(r["mastery"]["score"] - (0.075 + 0.15 * (0.5 - 0.075))) < 1e-4  # 分数存 4 位小数
    # 反复看动画也不会超过 0.5
    for _ in range(60):
        r = post("animation_finished")
    assert r["mastery"]["score"] <= 0.5

    # 已经 ≥ 0.5 时看动画不降低
    post("quiz_result", "tree-basics", {"correct": 4, "total": 4})  # 0 → 0.5
    post("quiz_result", "tree-basics", {"correct": 4, "total": 4})  # 0.5 → 0.75
    before = next(m for m in client.get("/api/learner/mastery").json() if m["topic_id"] == "tree-basics")
    r = post("animation_finished", "tree-basics")
    assert r["mastery"]["score"] == before["score"] == 0.75 and r["mastery"]["attempts"] == before["attempts"]


def test_summary_describes_animation_events(client):
    from app.db.base import get_session_factory
    from app.learner import service
    from app.packs.loader import get_active_pack

    pid = client.get("/api/pack").json()["default_profile"]
    s = client.post("/api/sessions", json={"profile_id": pid}).json()
    for kind in ("animation_started", "animation_finished", "demo_done"):
        client.post("/api/learner/events", json={"session_id": s["id"], "kind": kind, "topic_id": "binary-search"})
    client.post("/api/learner/events", json={"session_id": s["id"], "kind": "code_result", "topic_id": "binary-search",
                                             "payload": {"artifact_id": "x", "lab_id": "l", "passed": 2, "total": 5}})
    with get_session_factory()() as db:
        text = service.summary(db, get_active_pack(), pid, user_id=client.user_id)
    assert "开始看演示" in text and "看完了演示" in text and "看完了算法演示" in text and "animation_" not in text
    assert "提交了编程题，通过 2/5 个测试用例" in text and "学段" not in text
