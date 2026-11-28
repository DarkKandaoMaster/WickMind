"""知识图谱 / 推荐 / 兴趣（/api/learner/graph、recommend；learner/graph.py），用 mini-k12。"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from app.db import base as dbbase
from app.db.models import LearnerEvent, Mastery
from app.rag.chunker import Chunk
from app.rag.index import Hit
from tests import authutil


def _events(resp):
    return [json.loads(line[len("data: "):]) for line in resp.text.splitlines() if line.startswith("data: ")]


def _mastery(uid, profile, topic, score, attempts=1, days_ago=0):
    at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=days_ago)
    with dbbase.get_session_factory()() as db:
        db.add(Mastery(user_id=uid, pack_id="mini-k12", profile_id=profile, topic_id=topic, score=score, attempts=attempts, updated_at=at))
        db.commit()


def test_graph_trims_by_profile_and_bridges_hidden_prereqs(anon_client):
    authutil.register_ok(anon_client, "小学生", stage_id="primary")
    g = anon_client.get("/api/learner/graph").json()
    assert g["pack_id"] == "mini-k12" and g["profile_id"] == "k1" and g["textbook_id"] == "tb-primary"
    ids = [n["id"] for n in g["nodes"]]
    assert ids == ["what-is-ai", "ai-around-us", "image-recognition", "what-is-algorithm", "sorting"]
    edges = {(e["from"], e["to"]) for e in g["edges"]}
    # image-recognition 的先修 ai-history 对 k1 不可见 → 接到它的先修 what-is-ai
    assert ("what-is-ai", "image-recognition") in edges and not any("ai-history" in e for e in edges)
    node = {n["id"]: n for n in g["nodes"]}
    assert {k: node[k]["layer"] for k in ids} == {
        "what-is-ai": 0, "ai-around-us": 1, "image-recognition": 1, "what-is-algorithm": 0, "sorting": 1}
    n = node["sorting"]
    assert (n["module"], n["module_title"], n["depth"], n["status"], n["mastery"]) == ("m-algo", "算法", "体验", "new", 0.0)
    assert node["sorting"]["in_textbook"] and not node["what-is-algorithm"]["in_textbook"]  # tb-primary 没收 what-is-algorithm
    assert set(g["interests"]) == {"topics", "modalities"}


def test_graph_k2_path_and_reasons(anon_client):
    u = authutil.register_ok(anon_client, "初中生", stage_id="junior")
    g = anon_client.get("/api/learner/graph").json()
    assert len(g["nodes"]) == 7 and g["textbook_id"] == "tb-junior"
    node = {n["id"]: n for n in g["nodes"]}
    assert node["ai-history"]["layer"] == 1 and node["image-recognition"]["layer"] == 2 and node["searching"]["layer"] == 2
    assert not node["ai-around-us"]["in_textbook"] and node["searching"]["in_textbook"]
    path = g["path"]
    assert 3 <= len(path) <= 6 and path[0] in ("what-is-ai", "what-is-algorithm")
    assert set(g["reasons"]) == set(path) and all(g["reasons"].values())
    # 路径上每个知识点的先修要么已掌握、要么在它前面
    order = {t: i for i, t in enumerate(path)}
    for e in g["edges"]:
        if e["to"] in order and e["from"] in order:
            assert order[e["from"]] < order[e["to"]]
    # 学过一部分但先修没掌握：先补先修，理由写清楚
    _mastery(u["id"], "k2", "what-is-ai", 0.9, 2)
    _mastery(u["id"], "k2", "sorting", 0.3)
    _mastery(u["id"], "k2", "what-is-algorithm", 0.4)
    g = anon_client.get("/api/learner/graph").json()
    node = {n["id"]: n for n in g["nodes"]}
    assert node["what-is-ai"]["status"] == "mastered" and node["sorting"]["status"] == "learning"
    assert g["path"][0] == "what-is-algorithm"
    # k2 是游戏版学段（scene_style teen）：理由用知识点名、不说"先修"（数据结构那种编号写法见 _reason 的 by_title=False）
    assert g["reasons"]["what-is-algorithm"] == "学「排序」要先会「什么是算法」，现在只有 40%，先补一补"
    assert "what-is-ai" not in g["path"] and g["path"].index("what-is-algorithm") < g["path"].index("sorting")
    # 换教材：in_textbook 跟着变；不属于学段的教材 404
    g2 = anon_client.get("/api/learner/graph", params={"textbook_id": "tb-junior-b"}).json()
    assert [n["id"] for n in g2["nodes"] if n["in_textbook"]] == ["what-is-ai"]
    assert anon_client.get("/api/learner/graph", params={"textbook_id": "tb-primary"}).status_code == 404


def test_interest_events_from_chat(anon_client, fake_llm, monkeypatch):
    authutil.register_ok(anon_client, "初中生2", stage_id="junior")

    async def fake_retrieve(pack_id, query, **kw):
        c = Chunk(id="n1", source="sorting.md", topic_id="sorting", title="排序", heading="冒泡排序", text="两两比较", profile="k2")
        return [Hit(c, 0.8)]

    monkeypatch.setattr("app.agent.orchestrator.retriever.retrieve", fake_retrieve)
    s = anon_client.post("/api/sessions", json={}).json()
    assert s["pack_id"] == "mini-k12" and s["profile_id"] == "k2"
    for text in ("冒泡排序是怎么做的？", "能做个动画吗", "冒泡排序为什么慢"):
        assert _events(anon_client.post("/api/chat", json={"session_id": s["id"], "text": text}))[-1]["type"] == "done"
    evs = [e for e in anon_client.get("/api/learner/events").json() if e["kind"] == "interest"]
    assert {(e["payload"].get("topic_id"), e["payload"].get("modality"), e["payload"]["source"]) for e in evs} == {
        ("sorting", None, "ask"), (None, "animation", "request")}
    g = anon_client.get("/api/learner/graph").json()
    assert g["interests"]["topics"] == [{"id": "sorting", "title": "排序", "count": 3}]
    assert g["interests"]["modalities"] == [{"id": "animation", "label": "演示", "count": 1}]
    # 兴趣不改掌握度
    assert anon_client.get("/api/learner/mastery").json() == []
    # 推荐的资料按兴趣排在前面
    rec = anon_client.get("/api/learner/recommend").json()
    assert rec["resources"][0]["topic_id"] == "sorting" and "常问" in rec["resources"][0]["reason"]
    assert {"topic_id", "kind", "title", "url", "reason"} <= set(rec["resources"][0])
    # 报告里也有兴趣与 30 天日历
    rep = anon_client.get("/api/learner/report").json()
    assert rep["interests"]["topics"][0]["id"] == "sorting"
    assert len(rep["calendar"]) == 30 and rep["calendar"][-1]["count"] == 3  # 今天 3 条学生消息（兴趣事件不算）


def test_recommend_next_and_review(anon_client):
    u = authutil.register_ok(anon_client, "初中生3", stage_id="junior")
    _mastery(u["id"], "k2", "what-is-ai", 0.9, 3, days_ago=10)
    _mastery(u["id"], "k2", "what-is-algorithm", 0.2, 1)
    with dbbase.get_session_factory()() as db:
        db.add(LearnerEvent(user_id=u["id"], pack_id="mini-k12", profile_id="k2", kind="quiz_result", topic_id="ai-history",
                            payload={"correct": 1, "total": 4, "mastery_before": 0.7, "mastery_after": 0.55}))
        db.add(Mastery(user_id=u["id"], pack_id="mini-k12", profile_id="k2", topic_id="ai-history", score=0.55, attempts=2))
        db.commit()
    rec = anon_client.get("/api/learner/recommend").json()
    assert 1 <= len(rec["next"]) <= 3 and all({"topic_id", "title", "reason"} <= set(x) for x in rec["next"])
    review = {x["topic_id"]: x["reason"] for x in rec["review"]}
    assert "从 70% 降到 55%" in review["ai-history"]
    assert "10 天没复习" in review["what-is-ai"]
    # what-is-algorithm 掌握度 20%：要么在 next 第一个（先补），要么在 review 里
    assert rec["next"][0]["topic_id"] == "what-is-algorithm" or "what-is-algorithm" in review


def test_path_ties_follow_textbook_lesson_order(anon_client):
    """候选同分时教材里更靠前的课先推：新账号的推荐第一个 = 教材第一课的知识点。"""
    from app.learner import graph as lgraph
    from app.packs import loader
    from app.packs.loader import Lesson, Textbook, Unit

    u = authutil.register_ok(anon_client, "初中生3", stage_id="junior")
    # tb-junior：第一课是 what-is-ai（与课程顺序一致）
    assert anon_client.get("/api/learner/graph").json()["path"][0] == "what-is-ai"
    pack = loader.get_pack("mini-k12")
    # 把两课反过来：what-is-algorithm 在教材里更靠前 → 同分时它排第一（课程顺序里它在 what-is-ai 之后）
    tb = Textbook(id="tb-swap", profile="k2", title="反序", units=[Unit(id="u1", title="一", lessons=[
        Lesson(id="a", title="算法", topics=["what-is-algorithm"]),
        Lesson(id="b", title="智能", topics=["what-is-ai"]),
    ])])
    with dbbase.get_session_factory()() as db:
        path = lgraph.graph(db, pack, "k2", user_id=u["id"], textbook=tb)["path"]
    assert path[:2] == ["what-is-algorithm", "what-is-ai"]
