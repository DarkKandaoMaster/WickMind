"""课前小测（一组 draft 一次发出）与本课总览：POST /api/live/{id}/quiz、…/quiz/{batch}/close、…/quiz/{batch}/results、
GET /api/live/{id}/overview，学生 GET /api/live/current 的 quiz 字段。"""

from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.db import base as dbbase
from app.db.models import LiveQuestion
from app.live import service as live_service
from tests import authutil

Q1 = {"kind": "choice", "stem": "一棵树中结点 A 有 3 棵子树，A 的度是？", "options": ["1", "2", "3", "4"], "answer": "C",
      "explanation": "结点的度 = 子树个数。"}
Q2 = {"kind": "truefalse", "stem": "二叉树就是度为 2 的有序树。", "answer": "错", "explanation": "二叉树可以没有度为 2 的结点。"}
Q3 = {"kind": "fill", "stem": "含 n 个结点的二叉链表有几个空指针域？", "answer": "n+1", "explanation": "2n − (n − 1)。"}


@pytest.fixture(autouse=True)
def _reset():
    live_service.reset_summary_cache()
    yield
    live_service.reset_summary_cache()


@pytest.fixture
def model_calls(monkeypatch):
    calls: list[dict] = []

    async def _fake(kind, *, instructions, input):
        calls.append({"kind": kind, "instructions": instructions})
        if kind == "quiz_summary":
            return "第 2 题多数人以为二叉树就是度为 2 的树，建议对照五种基本形态再讲一遍。"
        if kind == "overview":
            return "本课术语基本掌握，二叉树与度为 2 的树的区别课后再巩固。"
        return "一句分析。"

    monkeypatch.setattr(live_service, "_model", _fake)
    return calls


def _student(app_db, class_id: str, username: str) -> TestClient:
    c = TestClient(app_db)
    authutil.register_ok(c, username, invite_code=authutil.make_invite("student", class_id))
    return c


def _live(t) -> dict:
    r = t.post("/api/live", json={"class_id": t.class_id})
    assert r.status_code == 200, r.text
    return r.json()


def _add(t, lid, body) -> dict:
    r = t.post(f"/api/live/{lid}/questions", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def _quiz(t, lid, qids, seconds=120):
    return t.post(f"/api/live/{lid}/quiz", json={"question_ids": qids, "seconds": seconds})


def _answer(c, qid, a):
    return c.post(f"/api/live/questions/{qid}/answer", json={"answer": a})


def _setup(t):
    lv = _live(t)
    qs = [_add(t, lv["id"], b) for b in (Q1, Q2, Q3)]
    return lv["id"], qs


def test_open_quiz_and_conflicts(app_db, teacher_client, client):
    lid, (a, b, c) = _setup(teacher_client)
    # 2～8 道
    assert _quiz(teacher_client, lid, [a["id"]]).status_code == 422
    assert _quiz(teacher_client, lid, [a["id"], a["id"]]).status_code == 422
    assert _quiz(teacher_client, lid, [a["id"], "nope"]).status_code == 404
    # 已有单题 open → 409
    assert teacher_client.post(f"/api/live/{lid}/questions/{c['id']}/open", json={"seconds": 60}).status_code == 200
    r = _quiz(teacher_client, lid, [a["id"], b["id"]])
    assert r.status_code == 409
    teacher_client.post(f"/api/live/{lid}/questions/{c['id']}/close")
    # 非 draft（c 已发过）→ 409
    assert _quiz(teacher_client, lid, [a["id"], c["id"]]).status_code == 409
    # 组内顺序按给定顺序：b 在前
    r = _quiz(teacher_client, lid, [b["id"], a["id"]], seconds=300)
    assert r.status_code == 200, r.text
    lv = r.json()
    qs = {q["id"]: q for q in lv["questions"]}
    batch = qs[a["id"]]["batch"]
    assert batch and qs[b["id"]]["batch"] == batch and qs[c["id"]]["batch"] is None
    assert qs[a["id"]]["status"] == qs[b["id"]]["status"] == "open"
    assert qs[a["id"]]["opened_at"] == qs[b["id"]]["opened_at"] and qs[a["id"]]["closes_at"] == qs[b["id"]]["closes_at"]
    assert qs[b["id"]]["ord"] < qs[a["id"]]["ord"]
    assert lv["batch"] == batch
    # 小测进行中：单题 open 409，再发一组 409
    d = _add(teacher_client, lid, Q1)
    e = _add(teacher_client, lid, Q2)
    r = teacher_client.post(f"/api/live/{lid}/questions/{d['id']}/open", json={"seconds": 60})
    assert r.status_code == 409 and "小测" in r.json()["detail"]
    assert _quiz(teacher_client, lid, [d["id"], e["id"]]).status_code == 409
    # 跨课堂：另一个班的课堂的题 → 409
    with dbbase.get_session_factory()() as db:
        from app.db.models import Class
        other = Class(name="二班", teacher_id=teacher_client.teacher_id, pack_id="mini-ds")
        db.add(other)
        db.commit()
        oid = other.id
    r2 = teacher_client.post("/api/live", json={"class_id": oid})
    olv = r2.json()
    oq = _add(teacher_client, olv["id"], Q1)
    teacher_client.post(f"/api/live/{lid}/quiz/{batch}/close")
    r = _quiz(teacher_client, lid, [d["id"], oq["id"]])
    assert r.status_code == 409 and "不是这堂课" in r.json()["detail"]
    # 收卷后可以发下一组
    assert _quiz(teacher_client, lid, [d["id"], e["id"]]).status_code == 200


def test_student_current_quiz_and_results(app_db, teacher_client, client, model_calls):
    lid, (a, b, c) = _setup(teacher_client)
    s2 = _student(app_db, teacher_client.class_id, "stu_two")
    cur = client.get("/api/live/current").json()
    assert cur["quiz"] is None and cur["question"] is None
    batch = next(q for q in _quiz(teacher_client, lid, [a["id"], b["id"], c["id"]]).json()["questions"]
                 if q["id"] == a["id"])["batch"]

    cur = client.get("/api/live/current").json()
    assert cur["question"] is None and cur["results"] is None
    qz = cur["quiz"]
    assert qz["batch"] == batch and qz["status"] == "open" and qz["closes_at"].endswith("Z")
    assert [q["index"] for q in qz["questions"]] == [1, 2, 3]
    assert all(q["answer"] is None and q["my_answer"] is None for q in qz["questions"])

    # 组内作答：截止前可改；学生 1 全答（第 2 题改成对），学生 2 只答第 1 题
    assert _answer(client, a["id"], "C").status_code == 200
    assert _answer(client, b["id"], "对").status_code == 200
    assert _answer(client, b["id"], "错").status_code == 200
    assert _answer(client, c["id"], "n + 1").status_code == 200
    assert _answer(s2, a["id"], "D").status_code == 200
    mine = {q["id"]: q["my_answer"] for q in client.get("/api/live/current").json()["quiz"]["questions"]}
    assert mine == {a["id"]: "C", b["id"]: "错", c["id"]: "n + 1"}

    # 实时结果（open）：没有 summary
    r = teacher_client.get(f"/api/live/{lid}/quiz/{batch}/results").json()
    assert r["status"] == "open" and r["summary"] is None and r["summary_source"] is None
    assert r["students_answered"] == 2 and r["students_finished"] == 1
    q1 = r["questions"][0]
    assert q1["index"] == 1 and q1["answered"] == 2 and q1["correct"] == 1 and q1["correct_rate"] == 0.5
    assert q1["counts"] == {"A": 0, "B": 0, "C": 1, "D": 1}
    assert r["questions"][1]["counts"] == {"对": 0, "错": 1}
    assert model_calls == []

    # 收卷
    lv = teacher_client.post(f"/api/live/{lid}/quiz/{batch}/close").json()
    assert all(q["status"] == "closed" for q in lv["questions"] if q["batch"] == batch)
    assert _answer(client, a["id"], "A").status_code == 409

    cur = client.get("/api/live/current").json()
    qz = cur["quiz"]
    assert qz["status"] == "closed"
    got = {q["index"]: (q["answer"], q["my_correct"]) for q in qz["questions"]}
    assert got == {1: ("C", True), 2: ("错", True), 3: ("n+1", True)}
    assert qz["questions"][0]["explanation"] == Q1["explanation"]
    cur2 = s2.get("/api/live/current").json()["quiz"]
    assert [q["my_correct"] for q in cur2["questions"]] == [False, None, None]

    # 规则句立即可用，不调模型
    r = teacher_client.get(f"/api/live/{lid}/quiz/{batch}/results", params={"summary": "rule"}).json()
    assert r["summary_source"] == "rule"
    assert r["summary"].startswith("错得最多的是第 1 题：") and "50%" in r["summary"]
    assert model_calls == []
    # 模型句：第一次生成，之后读缓存
    r = teacher_client.get(f"/api/live/{lid}/quiz/{batch}/results").json()
    assert r["summary_source"] == "model" and r["summary"].startswith("第 2 题")
    assert len(model_calls) == 1 and "第 1 题（单选）" in model_calls[0]["instructions"]
    r = teacher_client.get(f"/api/live/{lid}/quiz/{batch}/results").json()
    assert r["summary_source"] == "model" and len(model_calls) == 1

    # 下一道单题发出后，current 回到单题行为、quiz 为 null
    d = _add(teacher_client, lid, Q1)
    teacher_client.post(f"/api/live/{lid}/questions/{d['id']}/open", json={"seconds": 60})
    cur = client.get("/api/live/current").json()
    assert cur["quiz"] is None and cur["question"]["id"] == d["id"]


def test_quiz_auto_close_and_fallbacks(app_db, teacher_client, client, monkeypatch):
    async def _boom(kind, **_k):
        raise RuntimeError("模型挂了")

    monkeypatch.setattr(live_service, "_model", _boom)
    lid, (a, b, _c) = _setup(teacher_client)
    lv = _quiz(teacher_client, lid, [a["id"], b["id"]]).json()
    batch = lv["batch"]
    _answer(client, a["id"], "C")
    _answer(client, b["id"], "错")
    # 到点：closes_at 改到过去 → settle 当 closed
    with dbbase.get_session_factory()() as db:
        for q in db.query(LiveQuestion).filter(LiveQuestion.batch == batch):
            q.closes_at = q.closes_at - timedelta(seconds=600)
        db.commit()
    r = teacher_client.get(f"/api/live/{lid}/quiz/{batch}/results").json()
    assert r["status"] == "closed"
    assert r["summary_source"] == "rule" and r["summary"] == "2 道题全班都答对了，可以直接往下讲。"
    assert client.get("/api/live/current").json()["quiz"]["status"] == "closed"
    assert teacher_client.get(f"/api/live/{lid}/quiz/nope/results").status_code == 404


def test_overview_and_cache(app_db, teacher_client, client, model_calls):
    lid, (a, b, c) = _setup(teacher_client)
    ov = teacher_client.get(f"/api/live/{lid}/overview").json()
    assert ov["items"] == [] and ov["summary"] is None and ov["students_seen"] == 0
    ov = teacher_client.get(f"/api/live/{lid}/overview", params={"summary": 1}).json()
    assert ov["summary"] == "本课还没有收卷的题。" and ov["summary_source"] == "rule" and model_calls == []

    # 单题 c 先发、收；再发小测 [a, b]
    teacher_client.post(f"/api/live/{lid}/questions/{c['id']}/open", json={"seconds": 60})
    _answer(client, c["id"], "n+1")
    teacher_client.post(f"/api/live/{lid}/questions/{c['id']}/close")
    batch = _quiz(teacher_client, lid, [a["id"], b["id"]]).json()["batch"]
    s2 = _student(app_db, teacher_client.class_id, "stu_two")
    _answer(client, a["id"], "C")
    _answer(s2, a["id"], "A")
    _answer(s2, b["id"], "对")
    teacher_client.post(f"/api/live/{lid}/quiz/{batch}/close")

    ov = teacher_client.get(f"/api/live/{lid}/overview", params={"summary": "rule"}).json()
    assert [x["id"] for x in ov["items"]] == [c["id"], a["id"], b["id"]]
    assert [x["index_in_batch"] for x in ov["items"]] == [None, 1, 2]
    assert [x["batch"] for x in ov["items"]] == [None, batch, batch]
    assert [(x["answered"], x["correct"], x["correct_rate"]) for x in ov["items"]] == [(1, 1, 1.0), (2, 1, 0.5), (1, 0, 0.0)]
    assert ov["students_seen"] == 2
    assert ov["summary_source"] == "rule" and ov["summary"].startswith("本课 3 道题平均正确率 50%，最难的是第 3 题")
    assert model_calls == []

    ov = teacher_client.get(f"/api/live/{lid}/overview", params={"summary": 1}).json()
    assert ov["summary_source"] == "model" and len(model_calls) == 1 and model_calls[0]["kind"] == "overview"
    teacher_client.get(f"/api/live/{lid}/overview", params={"summary": 1})
    assert len(model_calls) == 1  # 指纹没变
    # 再收一道题 → 指纹变了，重算
    d = _add(teacher_client, lid, Q1)
    teacher_client.post(f"/api/live/{lid}/questions/{d['id']}/open", json={"seconds": 60})
    _answer(client, d["id"], "C")
    teacher_client.post(f"/api/live/{lid}/questions/{d['id']}/close")
    ov = teacher_client.get(f"/api/live/{lid}/overview", params={"summary": 1}).json()
    assert len(ov["items"]) == 4 and len(model_calls) == 2


def test_other_teacher_404_and_student_403(app_db, teacher_client, client):
    lid, (a, b, _c) = _setup(teacher_client)
    batch = _quiz(teacher_client, lid, [a["id"], b["id"]]).json()["batch"]
    other = TestClient(app_db)
    authutil.register_ok(other, "other_teacher", "王老师", invite_code=authutil.make_invite("teacher"))
    assert other.post(f"/api/live/{lid}/quiz", json={"question_ids": [a["id"], b["id"]], "seconds": 60}).status_code == 404
    assert other.get(f"/api/live/{lid}/quiz/{batch}/results").status_code == 404
    assert other.post(f"/api/live/{lid}/quiz/{batch}/close").status_code == 404
    assert other.get(f"/api/live/{lid}/overview").status_code == 404
    assert client.get(f"/api/live/{lid}/overview").status_code == 403
    assert client.post(f"/api/live/{lid}/quiz/{batch}/close").status_code == 403
