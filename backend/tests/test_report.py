"""一页学习报告 GET /api/learner/report：空报告、before / after 推算、days 范围、按账号隔离。"""

from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.db import base as dbbase
from app.db.models import LearnerEvent
from app.learner.report import ANONYMOUS_NAME
from app.packs.loader import get_active_pack


def _session(client, profile="undergrad"):
    r = client.post("/api/sessions", json={"profile_id": profile})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _quiz(client, sid, topic, correct, total):
    items = [{"i": i, "type": "choice", "correct": i < correct, "mistakes": 0} for i in range(total)]
    r = client.post(
        "/api/learner/events",
        json={"session_id": sid, "kind": "quiz_result", "topic_id": topic,
              "payload": {"correct": correct, "total": total, "items": items}},
    )
    assert r.status_code == 200, r.text
    return r.json()["event_id"]


def _set_time(event_id, when):
    with dbbase.get_session_factory()() as db:
        ev = db.get(LearnerEvent, event_id)
        ev.created_at = when
        db.commit()


def _report(client, profile="undergrad", days=None):
    url = f"/api/learner/report?profile_id={profile}" + (f"&days={days}" if days else "")
    r = client.get(url)
    assert r.status_code == 200, r.text
    return r.json()


def test_empty_report(client):
    rep = _report(client)
    pack = get_active_pack()
    assert rep["profile"] == {"id": "undergrad", "name": pack.profile("undergrad").name}
    assert rep["course_title"] == pack.name
    assert rep["student"] == ANONYMOUS_NAME
    assert rep["range"]["days"] == 7
    assert rep["totals"] == {
        "sessions": 0, "lessons_done": 0, "quizzes": 0, "correct": 0, "total": 0,
        "code_submits": 0, "code_passed": 0, "code_total": 0, "code_labs": 0, "code_labs_solved": 0, "minutes_estimate": 0,
    }
    assert rep["topics"] == [] and rep["highlights"] == []
    assert rep["mastered_now"] == 0 and rep["mastered_gain"] == 0
    assert len(rep["daily"]) == 7 and all(d["events"] == 0 and d["minutes"] == 0 for d in rep["daily"])
    assert rep["daily"][0]["date"] == rep["range"]["from"] and rep["daily"][-1]["date"] == rep["range"]["to"]
    # 没有记录也给"从哪开始"的建议（next_topics）
    assert rep["suggestions"] and rep["suggestions"][0]["kind"] == "next"
    assert rep["suggestions"][0]["text"].startswith("可以开始学 5.1")

    assert client.get("/api/learner/report?profile_id=nope").status_code == 404
    assert client.get("/api/learner/report?profile_id=undergrad&days=0").status_code == 422
    assert client.get("/api/learner/report?profile_id=undergrad&days=91").status_code == 422


def test_before_after_and_days(client):
    sid = _session(client)
    old = _quiz(client, sid, "tree-basics", 2, 4)  # 0 → 0.25
    _set_time(old, datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=10))
    _quiz(client, sid, "tree-basics", 4, 4)  # 0.25 → 0.625
    client.post("/api/learner/events", json={"session_id": sid, "kind": "animation_started", "topic_id": "binary-search"})

    rep = _report(client)
    by_id = {t["id"]: t for t in rep["topics"]}
    assert list(by_id) == ["tree-basics", "binary-search"]  # 按节号顺序
    t = by_id["tree-basics"]
    assert t["number"] == "5.1" and t["before"] == 0.25 and t["after"] == 0.625 and t["attempts"] == 1
    assert [e["label"] for e in t["events"]] == ["练习"]
    # 只看过动画开头：掌握度没变，before = after = 当前值
    assert by_id["binary-search"]["before"] == by_id["binary-search"]["after"] == 0.0
    assert by_id["binary-search"]["attempts"] == 0
    assert rep["totals"]["quizzes"] == 1 and rep["totals"]["correct"] == 4 and rep["totals"]["total"] == 4
    assert rep["totals"]["sessions"] == 1 and rep["totals"]["minutes_estimate"] > 0
    assert rep["mastered_now"] == 1 and rep["mastered_gain"] == 1
    assert rep["highlights"][0].startswith("5.1 树的定义和基本术语 从 25% 提到") and "已掌握" in rep["highlights"][0]
    assert any("答对 4 / 4" in h for h in rep["highlights"])
    assert sum(d["events"] for d in rep["daily"]) == 2 and rep["daily"][-1]["events"] == 2
    assert 2 <= len(rep["suggestions"]) <= 3

    rep30 = _report(client, days=30)
    t30 = next(t for t in rep30["topics"] if t["id"] == "tree-basics")
    assert t30["before"] == 0.0 and t30["after"] == 0.625 and t30["attempts"] == 2
    assert rep30["totals"]["quizzes"] == 2 and rep30["totals"]["correct"] == 6 and rep30["totals"]["total"] == 8
    assert len(rep30["daily"]) == 30 and sum(d["events"] for d in rep30["daily"]) == 3


def test_same_timestamp_events_find_chain_head(client):
    """Windows 时钟精度粗，连续两条事件可能同一时刻：按 mastery 链找第一条。"""
    sid = _session(client)
    a = _quiz(client, sid, "tree-basics", 2, 4)  # 0 → 0.25
    b = _quiz(client, sid, "tree-basics", 4, 4)  # 0.25 → 0.625
    same = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=5)
    _set_time(a, same)
    _set_time(b, same)
    # id 是随机 uuid：同一时刻按 (created_at, id) 排出来的先后是随机的，结果不能依赖它
    with dbbase.get_session_factory()() as db:
        assert len(list(db.scalars(select(LearnerEvent)))) == 2
    t = _report(client)["topics"][0]
    assert t["before"] == 0.0 and t["after"] == 0.625


def test_report_isolated_by_user(client):
    r = client.post("/api/auth/register", json={"username": "账号A", "password": "secret123"})
    assert r.status_code == 200
    sid = _session(client)
    _quiz(client, sid, "tree-basics", 3, 4)
    rep = _report(client)
    assert rep["student"] == "账号A" and rep["totals"]["quizzes"] == 1 and rep["topics"]

    client.post("/api/auth/logout")
    anon = _report(client)
    assert anon["student"] == ANONYMOUS_NAME and anon["topics"] == [] and anon["totals"]["quizzes"] == 0

    client.post("/api/auth/register", json={"username": "账号B", "password": "secret123"})
    b = _report(client)
    assert b["student"] == "账号B" and b["topics"] == [] and b["mastered_now"] == 0


def test_report_code_pass_rate(client):
    """编程通过率：passed 之和 / total 之和；按 lab_id 数题、全部通过过的题。"""
    sid = _session(client)
    for lab, passed, total in (("lab-a", 3, 5), ("lab-a", 5, 5), ("lab-b", 1, 4)):
        r = client.post(
            "/api/learner/events",
            json={"session_id": sid, "kind": "code_result", "topic_id": "traversal-recursive",
                  "payload": {"artifact_id": "x", "lab_id": lab, "passed": passed, "total": total}},
        )
        assert r.status_code == 200, r.text
    rep = _report(client)
    t = rep["totals"]
    assert (t["code_submits"], t["code_passed"], t["code_total"], t["code_labs"], t["code_labs_solved"]) == (3, 9, 14, 2, 1)
    assert any(h.startswith("编程题提交 3 次（2 道题，1 道全部通过），测试用例通过率 64%") for h in rep["highlights"])
