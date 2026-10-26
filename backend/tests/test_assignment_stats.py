"""课前作业的按题统计 + 小灯一句点评：GET /api/teacher/assignments/{id}/questions?comment=0|1（assignments/stats.py）。

小课程包 mini-ds：traversal-recursive 没有题库文件（用 monkeypatch 补一份），labs 有 inorder-complete（标题"补全中序遍历"）。
练习 / 编程事件走 POST /api/learner/events（code_result 的 payload 与 /api/code/submit 记的一致）。
"""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app.assignments import stats
from app.db import base as dbbase
from app.db.models import Message
from tests import authutil

TOPIC = "traversal-recursive"

BANK = [
    {"id": "tr-a", "type": "choice", "tags": ["concept"], "book_page": 148, "question": "二叉树先序遍历的访问顺序是？",
     "options": ["根左右", "左根右"], "answer": 0},
    {"id": "tr-b", "type": "steps", "tags": ["simulate"], "prompt": "手工模拟中序遍历的**栈**变化", "rows": []},
    {"id": "tr-c", "type": "match", "tags": [], "prompt": "把遍历和顺序连起来", "pairs": [["先序", "根左右"], ["中序", "左根右"]]},
]


@pytest.fixture(autouse=True)
def _bank(monkeypatch):
    monkeypatch.setattr(stats.quizbank, "load_bank", lambda pack_dir, topic: BANK if topic == TOPIC else [])
    stats.reset_cache()
    yield
    stats.reset_cache()


@pytest.fixture
def model_calls(monkeypatch):
    calls: list[dict] = []

    async def _fake(kind, *, instructions, input):
        calls.append({"kind": kind, "instructions": instructions})
        return "中序遍历的栈那题一半人没模拟对，建议课上带着画一遍栈。"

    monkeypatch.setattr(stats, "_model", _fake)
    return calls


def _student(app_db, class_id: str, username: str) -> TestClient:
    c = TestClient(app_db)
    authutil.register_ok(c, username, username, invite_code=authutil.make_invite("student", class_id))
    return c


def _assign(t, topic=TOPIC) -> dict:
    r = t.post("/api/teacher/assignments", json={"class_id": t.class_id, "kind": "homework", "topic_ids": [topic]})
    assert r.status_code == 200, r.text
    return r.json()["assignments"][0]


def _lesson(c) -> str:
    r = c.post("/api/sessions", json={"topic_id": TOPIC})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _event(c, sid, kind, payload):
    r = c.post("/api/learner/events", json={"session_id": sid, "kind": kind, "topic_id": TOPIC, "payload": payload})
    assert r.status_code == 200, r.text


def _quiz(c, sid, items, artifact_id=None):
    p = {"correct": sum(1 for i in items if i.get("correct")), "total": len(items),
         "items": [{"i": k, "tags": [], "mistakes": 0, **it} for k, it in enumerate(items)]}
    if artifact_id:
        p["artifact_id"] = artifact_id
    _event(c, sid, "quiz_result", p)


def _code(c, sid, lab_id, passed, total=5):
    _event(c, sid, "code_result", {"lab_id": lab_id, "passed": passed, "total": total})


def _get(t, aid, comment=False):
    r = t.get(f"/api/teacher/assignments/{aid}/questions", params={"comment": 1 if comment else 0})
    assert r.status_code == 200, r.text
    return r.json()


def _by_key(data) -> dict:
    return {i["key"]: i for i in data["items"]}


def test_first_attempt_and_code_rules(app_db, teacher_client, client):
    a = _assign(teacher_client)
    s2 = _student(app_db, teacher_client.class_id, "stu_two")
    _student(app_db, teacher_client.class_id, "stu_idle")  # 没做过：不进 students_answered
    sid1, sid2 = _lesson(client), _lesson(s2)

    # 学生 1：tr-a 第一次错、第二次对 → 按第一次算错；steps 题部分对（correct false, credit 0.5）→ 错
    _quiz(client, sid1, [{"item_id": "tr-a", "type": "choice", "correct": False},
                         {"item_id": "tr-b", "type": "steps", "correct": False, "credit": 0.5},
                         {"item_id": "tr-c", "type": "match", "correct": False, "mistakes": 3}])
    _quiz(client, sid1, [{"item_id": "tr-a", "type": "choice", "correct": True}])
    # 学生 2：tr-a 对；steps 只有 credit 1（缺 correct）→ 对；match 一次连对
    _quiz(s2, sid2, [{"item_id": "tr-a", "type": "choice", "correct": True},
                     {"item_id": "tr-b", "type": "steps", "credit": 1.0},
                     {"item_id": "tr-c", "type": "match", "correct": True, "mistakes": 0}])
    # 编程：学生 1 先 3/5 后 5/5 → 对；学生 2 只有 4/5 → 错；没有 lab_id 的事件忽略
    _code(client, sid1, "inorder-complete", 3)
    _code(client, sid1, "inorder-complete", 5)
    _code(s2, sid2, "inorder-complete", 4)
    _event(s2, sid2, "code_result", {"passed": 1, "total": 1})

    d = _get(teacher_client, a["id"])
    assert d["assignment_id"] == a["id"] and d["topic_id"] == TOPIC and d["kind"] == "homework"
    assert d["topic_title"] and d["title"] == a["title"]
    assert d["students_total"] == 3 and d["students_answered"] == 2
    assert d["comment"] is None and d["comment_source"] is None
    assert d["generated_at"].endswith("Z") and d["server_time"].endswith("Z")
    k = _by_key(d)
    assert set(k) == {"quiz:tr-a", "quiz:tr-b", "quiz:tr-c", "lab:inorder-complete"}
    qa = k["quiz:tr-a"]
    assert (qa["answered"], qa["correct"], qa["correct_rate"]) == (2, 1, 0.5)
    assert qa["kind"] == "quiz" and qa["type"] == "choice" and qa["tags"] == ["concept"] and qa["book_page"] == 148
    assert qa["stem"] == "二叉树先序遍历的访问顺序是？" and qa["avg_mistakes"] is None
    assert k["quiz:tr-b"]["stem"] == "手工模拟中序遍历的栈变化"  # markdown 去掉
    assert (k["quiz:tr-b"]["answered"], k["quiz:tr-b"]["correct"]) == (2, 1)
    assert k["quiz:tr-c"]["avg_mistakes"] == 1.5
    lab = k["lab:inorder-complete"]
    assert lab["kind"] == "code" and lab["stem"] == "补全中序遍历" and lab["type"] == "complete"
    assert (lab["answered"], lab["correct"], lab["correct_rate"]) == (2, 1, 0.5)
    rates = [i["correct_rate"] for i in d["items"]]
    assert rates == sorted(rates)


def test_stem_from_widget_config_and_unknown(app_db, teacher_client, client):
    a = _assign(teacher_client)
    sid = _lesson(client)
    cfg = {"title": "练习", "items": [{"id": "gen-abc123", "type": "fill", "tags": ["trace"],
                                       "question": "<b>模型补的题</b>：下面程序输出什么？"}]}
    html = f'<script type="application/json" id="widget-config">{json.dumps(cfg, ensure_ascii=False)}</script>'
    with dbbase.get_session_factory()() as db:
        db.add(Message(session_id=sid, seq=99, role="assistant", content="出一组练习",
                       artifacts=[{"id": "art1", "kind": "html", "title": "练习", "html": html, "meta": {"topic_id": TOPIC}}]))
        db.commit()
    _quiz(client, sid, [{"item_id": "gen-abc123", "type": "fill", "correct": True},
                        {"item_id": "gen-zzz", "type": "fill", "correct": False}], artifact_id="art1")
    _code(client, sid, "gen-lab-1", 0)
    k = _by_key(_get(teacher_client, a["id"]))
    assert k["quiz:gen-abc123"]["stem"] == "模型补的题：下面程序输出什么？"
    assert k["quiz:gen-abc123"]["tags"] == ["trace"]
    assert k["quiz:gen-zzz"]["stem"] == stats.UNKNOWN_STEM
    assert k["lab:gen-lab-1"]["stem"] == stats.UNKNOWN_STEM
    assert len(k["quiz:gen-abc123"]["stem"]) <= stats.STEM_MAX


def test_permissions(app_db, teacher_client, client):
    a = _assign(teacher_client)
    assert client.get(f"/api/teacher/assignments/{a['id']}/questions").status_code == 403
    other = TestClient(app_db)
    authutil.register_ok(other, "other_teacher", "王老师", invite_code=authutil.make_invite("teacher"))
    assert other.get(f"/api/teacher/assignments/{a['id']}/questions").status_code == 404
    assert teacher_client.get("/api/teacher/assignments/nope/questions").status_code == 404


def test_empty_assignment(teacher_client, client, model_calls):
    a = _assign(teacher_client)
    d = _get(teacher_client, a["id"])
    assert d["items"] == [] and d["students_answered"] == 0 and d["students_total"] == 1
    d = _get(teacher_client, a["id"], comment=True)
    assert d["comment_source"] == "rule" and d["comment"] and model_calls == []


def test_comment_model_cached(app_db, teacher_client, client, model_calls):
    a = _assign(teacher_client)
    sid = _lesson(client)
    _quiz(client, sid, [{"item_id": "tr-b", "type": "steps", "correct": False, "credit": 0.5}])
    d0 = _get(teacher_client, a["id"])
    assert d0["comment"] is None and model_calls == []  # comment=0 不调模型
    d1 = _get(teacher_client, a["id"], comment=True)
    assert d1["comment_source"] == "model" and d1["comment"].startswith("中序遍历的栈那题")
    assert len(d1["comment"]) <= stats.COMMENT_MAX
    assert len(model_calls) == 1 and "手工模拟中序遍历的栈变化" in model_calls[0]["instructions"]
    _get(teacher_client, a["id"], comment=True)
    assert len(model_calls) == 1  # 指纹没变，用缓存
    # 数据变了（同一学生重做不改首次作答 → 指纹不变；新学生做了才变）
    _quiz(client, sid, [{"item_id": "tr-b", "type": "steps", "correct": True, "credit": 1}])
    _get(teacher_client, a["id"], comment=True)
    assert len(model_calls) == 1
    s2 = _student(app_db, teacher_client.class_id, "stu_two")
    _quiz(s2, _lesson(s2), [{"item_id": "tr-b", "type": "steps", "correct": True, "credit": 1}])
    _get(teacher_client, a["id"], comment=True)
    assert len(model_calls) == 2


def test_comment_model_failure_falls_back(teacher_client, client, monkeypatch):
    async def _boom(kind, **_k):
        raise RuntimeError("模型挂了")

    monkeypatch.setattr(stats, "_model", _boom)
    a = _assign(teacher_client)
    sid = _lesson(client)
    _quiz(client, sid, [{"item_id": "tr-a", "type": "choice", "correct": False}])
    d = _get(teacher_client, a["id"], comment=True)
    assert d["comment_source"] == "rule"
    assert "二叉树先序遍历" in d["comment"] and "0/1" in d["comment"]


def test_plain_stem_keeps_content():
    assert stats.plain_stem("先序 '#' 串 AB#C##D## 中 *p 的前驱") == "先序 '#' 串 AB#C##D## 中 *p 的前驱"
    assert stats.plain_stem("`#include <stdio.h>` 且 a<b && c>d，**加粗**") == "#include <stdio.h> 且 a<b && c>d，加粗"
    assert len(stats.plain_stem("很长" * 200)) == stats.STEM_MAX
