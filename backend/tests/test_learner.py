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
    # 纸面中性色一并注入，模板里用变量、不写死
    assert "--paper:#FFFDF8" in html and "--danger-soft:#FBEAE7" in html and "WIDGET_PROGRESS" in html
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


def test_next_topics_ignores_prerequisite_outside_profile():
    """回归测试：t.prerequisites 未按学段过滤会导致有效前置已掌握的知识点永远进不了候选。

    构造一个知识点树：t-c 在学段 px 里可见，但它的一个前置 t-b 只属于另一个学段（px 学不到、
    也就永远拿不到 t-b 的掌握度）。next_topics 必须像 lesson._topic_status 一样，用
    pack.prerequisites_for() 过滤后的前置判断"能不能开始"，而不是原始的 t.prerequisites。
    """
    from pathlib import Path

    from app.learner import lesson, service
    from app.packs.loader import Chapter, Pack, Profile, Topic

    profile = Profile(id="px", name="测试学段")
    t_a = Topic(id="t-a", title="A", profiles=["px"])
    t_b = Topic(id="t-b", title="B（另一个学段专属）", profiles=["other"])
    # 排在 t-c 前面、同样"有前置且已掌握"，好让 t-c 落在候选列表的第二位而不是第一位，
    # 这样 _topic_status 才会走到 ready 分支，而不是被 nexts[0] 提前判成 next。
    t_e = Topic(id="t-e", title="E", profiles=["px"], prerequisites=["t-a"])
    t_c = Topic(id="t-c", title="C（前置含跨学段知识点）", profiles=["px"], prerequisites=["t-a", "t-b"])
    pack = Pack(
        id="fake-pack", name="假课程包", default_profile="px", profiles=[profile],
        chapters=[Chapter(id="ch1", title="第一章", topics=[t_a, t_b, t_e, t_c])], dir=Path("."),
    )

    # px 学不到 t-b：prerequisites_for 应该把它过滤掉
    assert pack.prerequisites_for("px", t_c) == ["t-a"]

    scores = {"t-a": 0.9}  # t-a（px 里唯一的真实前置）已掌握；t-b 没有、也不可能有掌握度
    nexts = service.next_topics(pack, "px", scores)
    assert "t-c" in nexts, "有效前置（学段内）已掌握时，t-c 应该进入下一节候选"
    assert nexts[0] == "t-e" and nexts[1] == "t-c"

    plan = {
        "profile": profile, "scores": scores, "nums": pack.topic_numbers("px"),
        "mm": {}, "current": None, "nexts": nexts,
    }
    assert lesson._topic_status(pack, plan, t_c) == ("ready", None)


def test_mastery_isolated_by_profile(client, fake_llm):
    """同一知识点在不同学段各记各的；摘要、查询、重置都只看当前学段。"""
    s2 = client.post("/api/sessions", json={"profile_id": "p2"}).json()
    s3 = client.post("/api/sessions", json={"profile_id": "p3"}).json()
    ev = lambda sid, c, t: client.post(
        "/api/learner/events",
        json={"session_id": sid, "kind": "quiz_result", "topic_id": "sorting", "payload": {"correct": c, "total": t}},
    ).json()
    assert ev(s2["id"], 1, 4)["mastery"]["score"] == 0.125
    # p3 从零开始，不受 p2 影响
    assert ev(s3["id"], 4, 4)["mastery"]["score"] == 0.5

    allm = client.get("/api/learner/mastery").json()
    assert {(m["profile_id"], m["score"]) for m in allm} == {("p2", 0.125), ("p3", 0.5)}
    assert [m["score"] for m in client.get("/api/learner/mastery", params={"profile_id": "p3"}).json()] == [0.5]
    assert len(client.get("/api/learner/events", params={"profile_id": "p2"}).json()) == 1

    # p3 会话的系统提示只含 p3 的记录
    client.post("/api/chat", json={"session_id": s3["id"], "text": "接下来学什么？"})
    ins = fake_llm[-1]["instructions"]
    assert "排序算法：50" in ins and "排序算法：13" not in ins

    # 只重置 p2
    assert client.delete("/api/learner/mastery", params={"profile_id": "p2"}).json()["deleted"] == 2
    left = client.get("/api/learner/mastery").json()
    assert len(left) == 1 and left[0]["profile_id"] == "p3"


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
        c.execute(text("INSERT INTO mastery VALUES (1, 'k12-ai', 'sorting', 0.4, 2, '2026-09-20 00:00:00')"))
        c.execute(text("INSERT INTO mastery VALUES (2, 'k12-ai', 'llm', 0.7, 1, '2026-09-20 00:00:00')"))
        c.execute(text("INSERT INTO learner_events VALUES ('e1', NULL, 'k12-ai', 'p2', 'quiz_result', 'sorting', NULL, '2026-09-20 00:00:00')"))
        c.execute(text("INSERT INTO learner_events VALUES ('e2', NULL, 'k12-ai', 'p3', 'quiz_result', 'sorting', NULL, '2026-09-20 01:00:00')"))
    eng.dispose()

    eng = create_engine(url)
    base.Base.metadata.create_all(eng)
    base._migrate(eng)
    base._migrate(eng)  # 幂等
    with eng.connect() as c:
        rows = c.execute(text("SELECT topic_id, profile_id FROM mastery ORDER BY id")).all()
    assert rows == [("sorting", "p3"), ("llm", "")]
    eng.dispose()


def test_animation_events_only_raise_mastery(client):
    pid = client.get("/api/pack").json()["default_profile"]
    s = client.post("/api/sessions", json={"profile_id": pid}).json()

    def post(kind, topic="sorting", payload=None):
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
    post("quiz_result", "control-flow", {"correct": 4, "total": 4})  # 0 → 0.5
    post("quiz_result", "control-flow", {"correct": 4, "total": 4})  # 0.5 → 0.75
    before = next(m for m in client.get("/api/learner/mastery").json() if m["topic_id"] == "control-flow")
    r = post("animation_finished", "control-flow")
    assert r["mastery"]["score"] == before["score"] == 0.75 and r["mastery"]["attempts"] == before["attempts"]


def test_summary_describes_animation_events(client):
    from app.db.base import get_session_factory
    from app.learner import service
    from app.packs.loader import get_active_pack

    pid = client.get("/api/pack").json()["default_profile"]
    s = client.post("/api/sessions", json={"profile_id": pid}).json()
    for kind in ("animation_started", "animation_finished"):
        client.post("/api/learner/events", json={"session_id": s["id"], "kind": kind, "topic_id": "sorting"})
    with get_session_factory()() as db:
        text = service.summary(db, get_active_pack(), pid)
    assert "开始看动画讲解" in text and "看完了动画讲解" in text and "animation_" not in text
