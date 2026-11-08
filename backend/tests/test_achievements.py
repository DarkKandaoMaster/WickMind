"""成就与徽章（/api/learner/achievements；learner/achievements.py）+ 错题重做不改掌握度。"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from app.db import base as dbbase
from app.db.models import LearnerEvent
from app.learner.achievements import BADGES, streak_days
from tests import authutil


def _session(c):
    return c.post("/api/sessions", json={}).json()["id"]


def _event(c, sid, kind, topic="what-is-ai", **payload):
    r = c.post("/api/learner/events", json={"session_id": sid, "kind": kind, "topic_id": topic, "payload": payload})
    assert r.status_code == 200, r.text
    return r.json()


def test_streak_days():
    today = date(2026, 11, 6)
    d = lambda n: today - timedelta(days=n)  # noqa: E731
    assert streak_days(set(), today) == 0
    assert streak_days({d(0), d(1), d(2)}, today) == 3
    assert streak_days({d(1), d(2)}, today) == 2       # 今天还没学：从昨天数
    assert streak_days({d(0), d(2), d(3)}, today) == 1
    assert streak_days({d(2), d(3)}, today) == 0


def test_badges_quiz_retry_and_idempotent(anon_client):
    authutil.register_ok(anon_client, "徽章同学", stage_id="junior")
    sid = _session(anon_client)
    a0 = anon_client.get("/api/learner/achievements").json()
    assert a0["streak_days"] == 0 and a0["stars_total"] == 0 and a0["quizzes_done"] == 0 and a0["recent_badge"] is None
    assert [b["id"] for b in a0["badges"]] == [b["id"] for b in BADGES] and not any(b["earned"] for b in a0["badges"])

    r = _event(anon_client, sid, "quiz_result", correct=3, total=3, stars=3)
    assert {b["id"] for b in r["new_badges"]} == {"first-quiz", "perfect-quiz"}
    assert r["mastery"]["after"] == 0.5
    # 错题重做：只记事件、不改掌握度、不算练习次数
    r2 = _event(anon_client, sid, "quiz_result", correct=1, total=2, stars=1, retry=True)
    assert r2["mastery"] is None and r2["new_badges"] == []
    assert anon_client.get("/api/learner/mastery").json()[0]["score"] == 0.5
    # 同样的徽章不重复发
    assert _event(anon_client, sid, "quiz_result", correct=2, total=2, stars=3)["new_badges"] == []

    a = anon_client.get("/api/learner/achievements").json()
    assert a["quizzes_done"] == 2 and a["stars_total"] == 7 and a["streak_days"] == 1
    earned = [b for b in a["badges"] if b["earned"]]
    assert [b["id"] for b in earned][:2] == ["first-quiz", "perfect-quiz"] and all(b["earned_at"] for b in earned)
    assert a["recent_badge"]["id"] in ("first-quiz", "perfect-quiz")
    assert {"id", "title", "desc", "earned_at"} <= set(a["recent_badge"])
    badges = [e for e in anon_client.get("/api/learner/events").json() if e["kind"] == "badge"]
    assert len(badges) == 2 and {e["payload"]["title"] for e in badges} == {"第一次练习", "一次全对"}


def test_explorer_story_coder_and_streak_badges(anon_client):
    u = authutil.register_ok(anon_client, "探索同学", stage_id="junior")
    sid = _session(anon_client)
    # 前两天也学过（直接写库）→ 今天再学一次，连续 3 天
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    with dbbase.get_session_factory()() as db:
        for days in (1, 2):
            db.add(LearnerEvent(user_id=u["id"], pack_id="mini-k12", profile_id="k2", kind="demo_done",
                                topic_id="sorting", payload={}, created_at=now - timedelta(days=days)))
        db.commit()
    got: set[str] = set()
    got |= {b["id"] for b in _event(anon_client, sid, "story_done", pages=6)["new_badges"]}
    got |= {b["id"] for b in _event(anon_client, sid, "quiz_result", correct=1, total=3, stars=1)["new_badges"]}
    got |= {b["id"] for b in _event(anon_client, sid, "code_result", passed=5, total=5, artifact_id="x", lab_id="l")["new_badges"]}
    assert {"story-lover", "explorer", "first-quiz", "coder", "streak-3"} <= got
    assert "perfect-quiz" not in got and "streak-7" not in got
    a = anon_client.get("/api/learner/achievements").json()
    assert a["streak_days"] == 3
    # 演示账号的徽章 / 别的学段互不影响
    a_k1 = anon_client.get("/api/learner/achievements", params={"profile_id": "k1"}).json()
    assert not any(b["earned"] for b in a_k1["badges"])


def test_five_mastered_badge(anon_client):
    authutil.register_ok(anon_client, "掌握同学", stage_id="junior")
    sid = _session(anon_client)
    topics = ["what-is-ai", "ai-around-us", "ai-history", "image-recognition", "what-is-algorithm"]
    last = None
    for t in topics:
        for _ in range(2):  # 两次全对：0 → 0.5 → 0.75
            last = _event(anon_client, sid, "quiz_result", topic=t, correct=4, total=4, stars=3)
    assert "five-mastered" in {b["id"] for b in last["new_badges"]}
