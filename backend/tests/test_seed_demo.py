"""tools/seed_demo.py：手写演示动画种进库（内存 SQLite，不碰 MySQL / OpenAI）。

依赖 packs/k12-ai/prebuilt 的 K12 手写动画与多学段课程包；测试已迁到小课程包 mini-ds，整文件跳过，P1-9 处置。
"""

from __future__ import annotations

import pytest

pytest.skip("K12 预置动画功能将在 P1-9 处置", allow_module_level=True)

import sys
from pathlib import Path

from app.db import base as dbbase
from app.db.models import ChatSession, Message
from app.learner import lesson as lessons
from app.packs.loader import load_pack

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import seed_demo  # noqa: E402

ANIM_DIR = ROOT / "packs" / "k12-ai" / "prebuilt" / "animations"
EXPECTED = {
    "how-machines-learn.p2.html": ("p2", "how-machines-learn"),
    "sorting.p2.html": ("p2", "sorting"),
    "searching.p4.html": ("p4", "searching"),
    "ai-can-cannot.p2.html": ("p2", "ai-can-cannot"),
}


def _count(db, model) -> int:
    return db.query(model).count()


def test_prebuilt_files_follow_contract():
    files = {p.name for p in ANIM_DIR.glob("*.html")}
    assert set(EXPECTED) <= files
    for name, (pid, tid) in EXPECTED.items():
        a = seed_demo.read_animation(ANIM_DIR / name)
        assert (a["profile_id"], a["topic_id"]) == (pid, tid)
        html = a["html"]
        for needle in ('id="caption"', 'id="main-btn"', 'id="reset-btn"', 'id="step-btn"',
                       "animation_'+event", f"var TOPIC='{tid}'", "SET_WIDGET_STATE", "requestAnimationFrame"):
            assert needle in html, (name, needle)
        assert "<script src" not in html and "http" not in html.replace("http://www.w3.org/2000/svg", "")
        assert len(html) <= 18_000, (name, len(html))


def test_seed_is_idempotent_and_marks_animation_step():
    dbbase.reset_for_tests("sqlite://")
    pack = load_pack("k12-ai")
    db = dbbase.get_session_factory()()
    try:
        rows = seed_demo.seed(db, pack, ANIM_DIR)
        assert {r["file"] for r in rows} == set(EXPECTED)
        assert all(r["created_session"] and r["action"] == "inserted" for r in rows)
        n_sessions, n_messages = _count(db, ChatSession), _count(db, Message)
        assert n_sessions == 4 and n_messages == 4

        s = lessons.find_lesson_session(db, pack.id, "p2", "how-machines-learn")
        assert s is not None and s.user_id is None and s.title == pack.topic("how-machines-learn").title
        msg = s.messages[0]
        assert msg.role == "assistant" and msg.content == seed_demo.MESSAGE
        art = msg.artifacts[0]
        assert art["kind"] == "html" and art["html"].startswith("<!DOCTYPE html>")
        assert art["meta"]["topic_id"] == "how-machines-learn" and art["meta"]["prebuilt"] is True
        assert lessons.artifact_modality(art) == "animation"

        st = lessons.lesson_state(db, pack, s)
        steps = {x["id"]: x["state"] for x in st["steps"]}
        assert steps["animation"] == "done"

        # 再跑一次：不新建会话、不重复插消息
        again = seed_demo.seed(db, pack, ANIM_DIR)
        assert all(not r["created_session"] and r["action"] == "skipped" for r in again)
        assert _count(db, ChatSession) == n_sessions and _count(db, Message) == n_messages

        # --refresh：覆盖原产物，不新增
        ref = seed_demo.seed(db, pack, ANIM_DIR, refresh=True)
        assert all(r["action"] == "refreshed" for r in ref) and _count(db, Message) == n_messages

        # 按账号隔离：给另一个账号种，会新建它自己的会话
        mine = seed_demo.seed(db, pack, ANIM_DIR, user_id="u-demo")
        assert all(r["created_session"] for r in mine)
        assert lessons.find_lesson_session(db, pack.id, "p2", "sorting", "u-demo").user_id == "u-demo"
        assert _count(db, ChatSession) == 2 * n_sessions
    finally:
        db.close()


def test_seeded_session_via_api(client):
    pack = load_pack("k12-ai")
    db = dbbase.get_session_factory()()
    try:
        rows = seed_demo.seed(db, pack, ANIM_DIR)
    finally:
        db.close()
    sid = next(r["session_id"] for r in rows if r["topic_id"] == "sorting")
    d = client.get(f"/api/sessions/{sid}").json()
    assert d["topic"]["id"] == "sorting"
    arts = d["messages"][0]["artifacts"]
    assert arts[0]["meta"]["generator"] == "create_animation"
    assert {s["id"]: s["state"] for s in d["lesson"]["steps"]}["animation"] == "done"
    # 上课会话只有一条 assistant 消息也要出现在会话列表里
    assert sid in {s["id"] for s in client.get("/api/sessions").json()["items"]}
