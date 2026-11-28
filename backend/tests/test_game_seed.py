"""游戏版补全（2026-11-28）：演示账号的闯关 / 兴趣种子、贴纸册接口、徽章进度、低掌握度的推荐理由。

测试包 mini-k12：教材 tb-primary（学段 primary → k1）只有 l4 一课有专属场景（sticker sort-master，core = learn / anim / play / quiz），
所以闯关种子只种 l4 一课（梯度第一档 3★）。
"""

from __future__ import annotations

TB = "tb-primary"


def _demo(c, stage="primary"):
    r = c.post("/api/auth/demo", json={"stage_id": stage})
    assert r.status_code == 200, r.text
    return r.json()["user"]


def _counts(c) -> tuple[int, int]:
    events = c.get("/api/learner/events").json()
    stars = c.get("/api/learner/textbook").json()["totals"]["stars"]
    return len(events), stars


def test_demo_seed_game_progress_matches_textbook_and_stickers(anon_client):
    _demo(anon_client)
    tb = anon_client.get("/api/learner/textbook").json()
    lessons = {ls["id"]: ls for u in tb["units"] for ls in u["lessons"]}
    l4 = lessons["l4"]
    assert (l4["passed"], l4["stars"], l4["core_done"], l4["core_total"]) == (True, 3, 4, 4)
    assert tb["totals"]["stars"] == 3
    # 其它课（通用场景）没种
    assert lessons["l1"]["stars"] == 0 and lessons["l1"]["passed"] is False

    st = anon_client.get("/api/learner/stickers").json()
    assert st["textbook_id"] == TB and st["total"] == 1 and st["earned"] == 1
    s = st["stickers"][0]
    assert (s["id"], s["title"], s["lesson_id"], s["unit_id"], s["earned"], s["stars"]) == ("sort-master", "排序小能手", "l4", "u2", True, 3)
    assert s["lesson_number"] and s["lesson_title"] and s["earned_at"].endswith("Z")

    # 与单课进度接口一致
    p = anon_client.get("/api/lesson/progress", params={"textbook_id": TB, "lesson_id": "l4"}).json()
    assert p["passed"] is True and p["stars"] == 3

    # 动画产物是真实的预制产物，打开同一活动直接复用
    sid = anon_client.post("/api/sessions", json={"topic_id": "sorting", "textbook_id": TB, "lesson_id": "l4"}).json()["id"]
    r = anon_client.post("/api/lesson/activity", json={"session_id": sid, "activity_id": "anim"}).json()
    assert r["reused"] is True and r["artifact"]["html"] and r["artifact"]["meta"]["activity_id"] == "anim"


def test_demo_seed_interests_and_idempotent(anon_client):
    _demo(anon_client)
    g = anon_client.get("/api/learner/graph").json()
    assert g["interests"]["topics"] and g["interests"]["modalities"]
    assert g["interests"]["topics"][0]["count"] >= 2
    before = _counts(anon_client)
    assert any(e["kind"] == "interest" for e in anon_client.get("/api/learner/events").json())
    anon_client.post("/api/auth/logout")
    _demo(anon_client)   # 再进一次：不重种
    assert _counts(anon_client) == before


def test_stickers_unearned_for_new_account(client):
    # client = 直接注册、不带学段的账号：学段兜底为默认（junior / tb-junior，没有专属场景）→ 空贴纸册
    st = client.get("/api/learner/stickers").json()
    assert st["total"] == 0 and st["stickers"] == []


def test_stickers_requires_login(anon_client):
    assert anon_client.get("/api/learner/stickers").status_code == 401


def test_badge_progress(anon_client):
    _demo(anon_client)
    badges = {b["id"]: b for b in anon_client.get("/api/learner/achievements").json()["badges"]}
    assert badges["first-quiz"]["progress"] is None and badges["perfect-quiz"]["progress"] is None
    for bid, target in (("streak-3", 3), ("streak-7", 7), ("five-mastered", 5), ("explorer", 3)):
        p = badges[bid]["progress"]
        assert p["target"] == target and 0 <= p["current"] <= target
        if badges[bid]["earned"]:
            assert p["current"] == target
    # 原有字段不变
    assert {"id", "title", "desc", "earned", "earned_at"} <= set(badges["streak-3"])


def test_reason_low_mastery_wording():
    from app.learner import graph as graphs
    from app.packs.loader import get_pack

    pack = get_pack("mini-k12")
    t = pack.topic("sorting")
    ctx = {"scores": {t.id: 0.01}, "prereqs": {t.id: []}, "status": {t.id: "learning"}, "nums": pack.topic_numbers("k1")}
    assert graphs._reason(pack, ctx, t, [t.id], {}, {}) == "刚开了个头，接着学"
    ctx["scores"][t.id] = 0.4
    assert "掌握度 40%" in graphs._reason(pack, ctx, t, [t.id], {}, {})
    # 游戏版学段（by_title）：不写知识点编号、不说"先修"
    ctx = {"scores": {t.id: 0.4}, "prereqs": {t.id: []}, "status": {t.id: "new"}, "nums": pack.topic_numbers("k1"), "by_title": True}
    line = graphs._reason(pack, ctx, t, [t.id], {t.id: t.id}, {})
    assert "先修" not in line and f"「{t.title}」" in line and "40%" in line
    ctx["by_title"] = False
    assert "先修" in graphs._reason(pack, ctx, t, [t.id], {t.id: t.id}, {})
