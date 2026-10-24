"""作业与班级视图（方案 §8）：老师建班 → 4 个学生入班 → 布置预习 + 作业 → 学生 A 完成、B 做一半、C 没开始、D 截止后完成
→ progress 状态 / completed_at / 汇总；学生端列表与 for-topic；CSV；归档；班级掌握度；学生报告；step_done_at。

小课程包 mini-ds：traversal-recursive(5.5) 五步 preview/demo/quiz/code/summary；tree-basics(5.1) 三步 preview/quiz/summary。
学生的"讲解"直接往上课会话里插一条 assistant 消息模拟；演示 / 练习 / 编程 / 小结走 POST /api/learner/events。
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.db import base as dbbase
from app.db.models import Assignment, LearnerEvent, Message, User
from scripts import invite

TOPIC = "traversal-recursive"
BASICS = "tree-basics"


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _z(dt: datetime) -> str:
    return dt.isoformat() + "Z"


def _parse(s: str | None) -> datetime | None:
    return datetime.fromisoformat(s.rstrip("Z")) if s else None


def _register(c, username, display_name=None):
    body = {"username": username, "password": "secret123"}
    if display_name:
        body["display_name"] = display_name
    r = c.post("/api/auth/register", json=body)
    assert r.status_code == 200, r.text
    return r.json()["user"]


def _db():
    return dbbase.get_session_factory()()


def _open_lesson(c, topic=TOPIC) -> str:
    r = c.post("/api/sessions", json={"topic_id": topic})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _explain(sid: str, text="我们先看三种遍历的定义。") -> None:
    with _db() as db:
        n = db.query(Message).filter(Message.session_id == sid).count()
        db.add(Message(session_id=sid, seq=n + 1, role="assistant", content=text))
        db.commit()


def _event(c, sid, kind, payload=None, topic=TOPIC):
    r = c.post("/api/learner/events", json={"session_id": sid, "kind": kind, "topic_id": topic, "payload": payload or {}})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
def world(client):
    """老师（client）+ 本班 4 个学生 A～D（各自的 TestClient）+ 另一个老师的班与学生 E。"""
    from app.main import app

    _register(client, "teacher_li", "李老师")
    invite.main(["set-role", "teacher_li", "teacher"])
    cid = client.post("/api/teacher/classes", json={"name": "数据结构1班"}).json()["id"]
    students = {}
    for key, name in zip("ABCD", ["学生甲", "学生乙", "学生丙", "学生丁"]):
        sc = TestClient(app)
        u = _register(sc, f"stu_{key.lower()}", name)
        invite.main(["join-class", f"stu_{key.lower()}", cid])
        students[key] = {"client": sc, "user": u}

    other_t = TestClient(app)
    _register(other_t, "teacher_wang", "王老师")
    invite.main(["set-role", "teacher_wang", "teacher"])
    cid2 = other_t.post("/api/teacher/classes", json={"name": "2班"}).json()["id"]
    e = TestClient(app)
    ue = _register(e, "stu_e", "学生戊")
    invite.main(["join-class", "stu_e", cid2])
    return {"teacher": client, "class_id": cid, "students": students, "other_teacher": other_t,
            "other_class_id": cid2, "E": {"client": e, "user": ue}}


def _assign(world, due: datetime):
    t, cid = world["teacher"], world["class_id"]
    r = t.post("/api/teacher/assignments", json={
        "class_id": cid, "kind": "preview", "topic_ids": [BASICS, TOPIC], "due_at": _z(due), "note": "上课前看完",
    })
    assert r.status_code == 200, r.text
    previews = r.json()["assignments"]
    r = t.post("/api/teacher/assignments", json={
        "class_id": cid, "kind": "homework", "topic_ids": [TOPIC], "require_code_pass": True, "due_at": _z(due),
    })
    assert r.status_code == 200, r.text
    homework = r.json()["assignments"][0]
    return previews, homework


def _complete_homework(c) -> str:
    sid = _open_lesson(c)
    _explain(sid)
    _event(c, sid, "demo_done", {"algo": "traverse"})
    _event(c, sid, "quiz_result", {"correct": 4, "total": 5})
    _event(c, sid, "code_result", {"passed": 3, "total": 5, "lab_id": "inorder-complete"})
    _event(c, sid, "code_result", {"passed": 5, "total": 5, "lab_id": "inorder-complete"})
    _event(c, sid, "lesson_summary", {})
    return sid


# ---------------------------------------------------------------- 建作业
def test_create_defaults_and_validation(world):
    t, cid = world["teacher"], world["class_id"]
    previews, homework = _assign(world, _now() + timedelta(days=2))
    by_topic = {p["topic"]["id"]: p for p in previews}
    assert [s["id"] for s in by_topic[TOPIC]["required_steps"]] == ["preview", "demo"]
    assert [s["id"] for s in by_topic[BASICS]["required_steps"]] == ["preview"]  # 概念节没有演示：取交集
    assert by_topic[BASICS]["title"] == "预习：5.1 树的定义和基本术语"
    assert by_topic[TOPIC]["topic"]["number"] == "5.5" and by_topic[TOPIC]["class"] == {"id": cid, "name": "数据结构1班"}
    assert by_topic[TOPIC]["note"] == "上课前看完" and by_topic[TOPIC]["due_at"].endswith("Z")
    assert [s["id"] for s in homework["required_steps"]] == ["quiz", "code", "summary"]
    assert homework["title"].startswith("作业：5.5 ") and homework["require_code_pass"] is True

    # tree-basics 的作业默认步骤 = [quiz, summary]
    hw2 = t.post("/api/teacher/assignments", json={"kind": "homework", "topic_ids": [BASICS], "title": "第一周作业"}).json()
    assert hw2["assignments"][0]["title"] == "第一周作业" and hw2["assignments"][0]["class"] is None
    assert [s["id"] for s in hw2["assignments"][0]["required_steps"]] == ["quiz", "summary"]

    bad = [
        ({"kind": "homework", "topic_ids": ["nope"]}, 400),
        ({"kind": "homework", "topic_ids": []}, 422),
        ({"kind": "exam", "topic_ids": [TOPIC]}, 422),
        ({"kind": "homework", "topic_ids": [TOPIC], "required_steps": ["xyz"]}, 422),
        ({"kind": "preview", "topic_ids": [BASICS], "required_steps": ["demo", "code"]}, 422),  # 该节没有这些步骤
        ({"kind": "homework", "topic_ids": [TOPIC], "class_id": world["other_class_id"]}, 404),
        ({"kind": "homework", "topic_ids": [TOPIC], "opens_at": _z(_now()), "due_at": _z(_now() - timedelta(hours=1))}, 422),
        ({"kind": "homework", "topic_ids": [TOPIC], "min_mastery": 1.5}, 422),
    ]
    for body, code in bad:
        assert t.post("/api/teacher/assignments", json=body).status_code == code, body

    # 学生不能布置；别的老师看不到、改不了
    stu = world["students"]["A"]["client"]
    assert stu.post("/api/teacher/assignments", json={"kind": "homework", "topic_ids": [TOPIC]}).status_code == 403
    other = world["other_teacher"]
    assert other.get(f"/api/teacher/assignments/{homework['id']}/progress").status_code == 404
    assert other.patch(f"/api/teacher/assignments/{homework['id']}", json={"note": "x"}).status_code == 404
    assert other.get("/api/teacher/assignments").json() == []


# ---------------------------------------------------------------- 完成情况
def test_progress_statuses(world):
    t, S = world["teacher"], world["students"]
    due = _now() + timedelta(days=2)
    previews, homework = _assign(world, due)
    preview = next(p for p in previews if p["topic"]["id"] == TOPIC)
    a, b, d = S["A"]["client"], S["B"]["client"], S["D"]["client"]

    # A：全部做完；编程第一次 3/5 时作业还不算完成（require_code_pass）
    sid_a = _open_lesson(a)
    _explain(sid_a)
    _event(a, sid_a, "demo_done", {"algo": "traverse"})
    _event(a, sid_a, "quiz_result", {"correct": 4, "total": 5})
    _event(a, sid_a, "code_result", {"passed": 3, "total": 5})
    _event(a, sid_a, "lesson_summary", {})
    row_a = next(r for r in t.get(f"/api/teacher/assignments/{homework['id']}/progress").json()["rows"]
                 if r["student"]["username"] == "stu_a")
    assert row_a["status"] == "in_progress" and row_a["steps"] == {"quiz": True, "code": False, "summary": True}
    _event(a, sid_a, "code_result", {"passed": 5, "total": 5})

    # B：讲解 + 练习，没编程没小结；演示只有产物没有 demo_done（作业不认）
    sid_b = _open_lesson(b)
    with _db() as db:
        db.add(Message(session_id=sid_b, seq=1, role="assistant", content="先讲概念。", artifacts=[
            {"id": "x1", "kind": "html", "title": "演示", "meta": {"modality": "animation", "topic_id": TOPIC}}]))
        db.commit()
    _event(b, sid_b, "quiz_result", {"correct": 2, "total": 5})

    # D：全部做完，但时间在截止之后（把 D 的事件时间挪到截止后一天）
    _complete_homework(d)
    late_at = due + timedelta(days=1)
    with _db() as db:
        d_id = db.query(User).filter(User.username == "stu_d").one().id
        for ev in db.query(LearnerEvent).filter(LearnerEvent.user_id == d_id):
            ev.created_at = late_at
        db.commit()

    p = t.get(f"/api/teacher/assignments/{homework['id']}/progress").json()
    assert p["assignment"]["id"] == homework["id"]
    rows = {r["student"]["username"]: r for r in p["rows"]}
    names = [r["student"]["display_name"] for r in p["rows"]]
    assert names == sorted(names)  # 按姓名排序
    assert set(rows) == {"stu_a", "stu_b", "stu_c", "stu_d"}  # 别的班的学生戊不在
    assert {k: r["status"] for k, r in rows.items()} == {
        "stu_a": "done", "stu_b": "in_progress", "stu_c": "not_started", "stu_d": "late"}
    assert p["summary"] == {"total": 4, "done": 1, "late": 1, "in_progress": 1, "not_started": 1, "overdue": 0}

    ra = rows["stu_a"]
    assert ra["steps"] == {"quiz": True, "code": True, "summary": True}
    assert ra["quiz"] == {"correct": 4, "total": 5} and ra["code"] == {"passed": 5, "total": 5}
    assert ra["mastery"] > 0 and ra["session_id"] == sid_a and ra["last_active_at"]
    with _db() as db:  # completed_at = 最后完成的那一步（5/5 的编程提交）
        pass_ev = (db.query(LearnerEvent).filter(LearnerEvent.session_id == sid_a, LearnerEvent.kind == "code_result")
                   .order_by(LearnerEvent.created_at.desc()).first())
        assert _parse(ra["completed_at"]) == pass_ev.created_at
    assert ra["step_done_at"]["code"] == ra["completed_at"]
    assert rows["stu_d"]["completed_at"] and _parse(rows["stu_d"]["completed_at"]) == late_at
    assert rows["stu_c"]["completed_at"] is None and rows["stu_c"]["session_id"] is None
    assert rows["stu_c"]["quiz"] is None and rows["stu_c"]["code"] is None and rows["stu_c"]["mastery"] == 0
    assert rows["stu_b"]["steps"] == {"quiz": True, "code": False, "summary": False}

    # 预习：A 讲解 + demo_done → done；B 只有演示产物没有 demo_done → 进行中
    pp = {r["student"]["username"]: r for r in t.get(f"/api/teacher/assignments/{preview['id']}/progress").json()["rows"]}
    assert pp["stu_a"]["status"] == "done" and pp["stu_a"]["steps"] == {"preview": True, "demo": True}
    assert pp["stu_b"]["status"] == "in_progress" and pp["stu_b"]["steps"] == {"preview": True, "demo": False}

    # 截止之后再看：没完成的变 overdue，完成的不变
    from app.assignments import service as asg
    from app.packs.loader import get_active_pack

    with _db() as db:
        a_obj = db.get(Assignment, homework["id"])
        later = asg.progress(db, get_active_pack(), a_obj, now=due + timedelta(days=3))
    assert {r["student"]["username"]: r["status"] for r in later["rows"]} == {
        "stu_a": "done", "stu_b": "overdue", "stu_c": "overdue", "stu_d": "late"}
    assert later["summary"]["overdue"] == 2

    # 老师列表带完成统计
    lst = t.get("/api/teacher/assignments").json()
    hw = next(x for x in lst if x["id"] == homework["id"])
    assert hw["summary"]["done"] == 1 and hw["summary"]["late"] == 1 and len(lst) == 3


def test_min_mastery(world):
    t, S = world["teacher"], world["students"]
    hw = t.post("/api/teacher/assignments", json={
        "class_id": world["class_id"], "kind": "homework", "topic_ids": [BASICS], "min_mastery": 0.6,
    }).json()["assignments"][0]
    c = S["A"]["client"]
    sid = _open_lesson(c, BASICS)
    _event(c, sid, "quiz_result", {"correct": 1, "total": 5}, topic=BASICS)  # 0.8 × 0.2 = 0.16
    _event(c, sid, "lesson_summary", {}, topic=BASICS)
    row = next(r for r in t.get(f"/api/teacher/assignments/{hw['id']}/progress").json()["rows"]
               if r["student"]["username"] == "stu_a")
    assert row["steps"] == {"quiz": True, "summary": True} and row["status"] == "in_progress"
    _event(c, sid, "quiz_result", {"correct": 5, "total": 5}, topic=BASICS)  # → 0.832
    row = next(r for r in t.get(f"/api/teacher/assignments/{hw['id']}/progress").json()["rows"]
               if r["student"]["username"] == "stu_a")
    assert row["status"] == "done" and row["mastery"] >= 0.6


# ---------------------------------------------------------------- 学生端
def test_student_lists_and_for_topic(world):
    t, S = world["teacher"], world["students"]
    due = _now() + timedelta(days=2)
    previews, homework = _assign(world, due)
    # 别的老师给自己班布置的同一节：本班学生看不到
    world["other_teacher"].post("/api/teacher/assignments", json={"kind": "homework", "topic_ids": [TOPIC]})
    # 还没开放的：学生看不到
    t.post("/api/teacher/assignments", json={"kind": "homework", "topic_ids": [BASICS],
                                             "opens_at": _z(_now() + timedelta(days=1))})
    # 不设截止的（发给老师所有班级）：排在有截止的后面
    nodue = t.post("/api/teacher/assignments", json={"kind": "homework", "topic_ids": [BASICS]}).json()["assignments"][0]

    a, c = S["A"]["client"], S["C"]["client"]
    lst = c.get("/api/assignments").json()
    assert len(lst) == 4 and all(x["status"] == "not_started" for x in lst)
    assert lst[-1]["id"] == nodue["id"] and lst[-1]["due_at"] is None
    item = next(x for x in lst if x["id"] == homework["id"])
    assert item["topic"]["id"] == TOPIC and item["topic"]["number"] == "5.5"
    assert item["required_steps"] == [
        {"id": "quiz", "label": "练习", "kind": "game", "done": False},
        {"id": "code", "label": "编程", "kind": "codelab", "done": False},
        {"id": "summary", "label": "小结", "kind": "summary", "done": False},
    ]
    assert set(item) >= {"id", "kind", "title", "topic", "required_steps", "note", "due_at", "status", "completed_at"}

    _complete_homework(a)
    lst_a = a.get("/api/assignments").json()
    st = {x["id"]: x["status"] for x in lst_a}
    assert st[homework["id"]] == "done"
    assert [x["status"] in ("done", "late") for x in lst_a] == sorted(x["status"] in ("done", "late") for x in lst_a)
    done_item = next(x for x in lst_a if x["id"] == homework["id"])
    assert done_item["completed_at"] and all(s["done"] for s in done_item["required_steps"])

    # for-topic：只给本班未完成的
    assert [x["id"] for x in a.get(f"/api/assignments/for-topic/{TOPIC}").json()] == []
    assert {x["id"] for x in a.get(f"/api/assignments/for-topic/{BASICS}").json()} == {
        next(p["id"] for p in previews if p["topic"]["id"] == BASICS), nodue["id"]}
    ft_c = c.get(f"/api/assignments/for-topic/{TOPIC}").json()
    assert {x["id"] for x in ft_c} == {homework["id"], next(p["id"] for p in previews if p["topic"]["id"] == TOPIC)}
    assert c.get("/api/assignments/for-topic/nope").status_code == 404
    # 别的班的学生戊只看到自己老师布置的
    e_list = world["E"]["client"].get("/api/assignments").json()
    assert len(e_list) == 1 and e_list[0]["id"] not in {x["id"] for x in lst}

    # 归档后学生看不到；老师默认列表也不含，include_archived 才有
    r = t.post(f"/api/teacher/assignments/{homework['id']}/archive")
    assert r.status_code == 200 and r.json()["archived"] is True
    assert homework["id"] not in {x["id"] for x in c.get("/api/assignments").json()}
    assert homework["id"] not in {x["id"] for x in c.get(f"/api/assignments/for-topic/{TOPIC}").json()}
    assert homework["id"] not in {x["id"] for x in t.get("/api/teacher/assignments").json()}
    assert homework["id"] in {x["id"] for x in t.get("/api/teacher/assignments?include_archived=true").json()}
    # 取消归档（PATCH）
    assert t.patch(f"/api/teacher/assignments/{homework['id']}", json={"archived": False}).json()["archived"] is False
    assert homework["id"] in {x["id"] for x in c.get("/api/assignments").json()}

    # 按班级筛：发给本班的 + 发给全部班级的
    by_class = t.get(f"/api/teacher/assignments?class_id={world['class_id']}").json()
    assert {x["id"] for x in by_class} >= {homework["id"], nodue["id"]}
    assert t.get(f"/api/teacher/assignments?class_id={world['other_class_id']}").status_code == 404


def test_patch_assignment(world):
    t = world["teacher"]
    _, hw = _assign(world, _now() + timedelta(days=2))
    url = f"/api/teacher/assignments/{hw['id']}"
    new_due = _now() + timedelta(days=5)
    r = t.patch(url, json={"note": "改了截止时间", "due_at": _z(new_due), "required_steps": ["quiz", "summary"]})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["note"] == "改了截止时间" and [s["id"] for s in out["required_steps"]] == ["quiz", "summary"]
    assert abs((_parse(out["due_at"]) - new_due).total_seconds()) < 1
    assert out["title"] == hw["title"] and out["require_code_pass"] is True  # 没出现的字段不动
    assert t.patch(url, json={"required_steps": ["nope"]}).status_code == 422
    assert t.patch(url, json={"class_id": world["other_class_id"]}).status_code == 404
    assert t.patch(url, json={"due_at": None}).json()["due_at"] is None
    assert t.patch(url, json={"title": ""}).json()["title"] == hw["title"]  # 空标题 = 默认标题
    assert t.get(url).json()["note"] == "改了截止时间"
    assert t.patch("/api/teacher/assignments/nope", json={"note": "x"}).status_code == 404


# ---------------------------------------------------------------- CSV / 掌握度 / 学生报告
def test_progress_csv_bom_and_chinese(world):
    t, S = world["teacher"], world["students"]
    _, hw = _assign(world, _now() + timedelta(days=2))
    _complete_homework(S["A"]["client"])
    r = t.get(f"/api/teacher/assignments/{hw['id']}/progress.csv")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    assert "filename*=UTF-8''" in r.headers["content-disposition"]
    raw = r.content
    assert raw.startswith(b"\xef\xbb\xbf")
    text = raw.decode("utf-8-sig")
    lines = text.splitlines()
    assert lines[0].split(",")[:6] == ["姓名", "用户名", "状态", "练习", "编程", "小结"]
    a_line = next(line for line in lines if "学生甲" in line)
    assert "已完成" in a_line and "4/5" in a_line and "5/5" in a_line and "✓" in a_line
    assert any("学生丙" in line and "未开始" in line for line in lines)
    assert len(lines) == 5


def test_class_mastery(world):
    t, S = world["teacher"], world["students"]
    cid = world["class_id"]
    _complete_homework(S["A"]["client"])
    m = t.get(f"/api/teacher/classes/{cid}/mastery?chapter=ch5").json()
    assert m["class"] == {"id": cid, "name": "数据结构1班"}
    assert [x["id"] for x in m["topics"]] == [BASICS, TOPIC] and m["topics"][1]["number"] == "5.5"
    assert len(m["students"]) == 4
    rows = {r["student"]["username"]: r for r in m["students"]}
    assert rows["stu_a"]["mastery"][TOPIC] > 0 and rows["stu_a"]["mastery"][BASICS] is None
    assert rows["stu_c"]["mastery"] == {BASICS: None, TOPIC: None} and rows["stu_c"]["last_active_at"] is None
    assert rows["stu_a"]["last_active_at"]
    assert m["topic_avg"][TOPIC] == rows["stu_a"]["mastery"][TOPIC] and m["topic_avg"][BASICS] is None
    assert [x["id"] for x in t.get(f"/api/teacher/classes/{cid}/mastery?chapter=5").json()["topics"]] == [BASICS, TOPIC]
    assert len(t.get(f"/api/teacher/classes/{cid}/mastery").json()["topics"]) == 4  # 不传 = 全部章
    assert t.get(f"/api/teacher/classes/{cid}/mastery?chapter=ch9").status_code == 404

    students = t.get(f"/api/teacher/classes/{cid}/students").json()
    assert [s["display_name"] for s in students] == sorted(s["display_name"] for s in students)
    assert next(s for s in students if s["username"] == "stu_a")["mastered"] in (0, 1)


def test_student_report_scoped(world):
    t, S = world["teacher"], world["students"]
    _complete_homework(S["A"]["client"])
    uid = S["A"]["user"]["id"]
    r = t.get(f"/api/teacher/students/{uid}/report?days=7")
    assert r.status_code == 200, r.text
    rep = r.json()
    assert rep["student"] == "学生甲"
    assert rep["totals"]["code_submits"] == 2
    # 别的老师、别的班的学生、老师自己：404；学生：403
    assert world["other_teacher"].get(f"/api/teacher/students/{uid}/report").status_code == 404
    assert t.get(f"/api/teacher/students/{world['E']['user']['id']}/report").status_code == 404
    with _db() as db:
        tid = db.query(User).filter(User.username == "teacher_li").one().id
    assert t.get(f"/api/teacher/students/{tid}/report").status_code == 404
    assert S["B"]["client"].get(f"/api/teacher/students/{uid}/report").status_code == 403


# ---------------------------------------------------------------- step_done_at
def test_step_done_at(world):
    from app.db.models import ChatSession
    from app.learner import lesson as lessons
    from app.packs.loader import get_active_pack

    c = world["students"]["B"]["client"]
    sid = _open_lesson(c)
    pack = get_active_pack()
    with _db() as db:
        s = db.get(ChatSession, sid)
        assert lessons.step_done_at(db, pack, s) == dict.fromkeys(["explain", "animation", "game", "codelab", "summary"])
    _explain(sid, "   ")  # 空白消息不算讲解
    _explain(sid)
    _event(c, sid, "code_result", {"passed": 2, "total": 5})
    _event(c, sid, "quiz_result", {"correct": 1, "total": 2})
    with _db() as db:
        s = db.get(ChatSession, sid)
        got = lessons.step_done_at(db, pack, s)
        strict = lessons.step_done_at(db, pack, s, require_code_pass=True)
        msgs = db.query(Message).filter(Message.session_id == sid).order_by(Message.seq).all()
    assert got["explain"] == msgs[1].created_at
    assert got["codelab"] is not None and got["game"] is not None and got["animation"] is None and got["summary"] is None
    assert strict["codelab"] is None and strict["game"] == got["game"]
    with _db() as db:  # 自由会话全 None
        free = ChatSession(user_id=None, pack_id=pack.id, profile_id="undergrad")
        db.add(free)
        db.commit()
        assert set(lessons.step_done_at(db, pack, free).values()) == {None}


# ---------------------------------------------------------------- 布置作业页的章节树
def test_teacher_syllabus(world):
    t = world["teacher"]
    data = t.get("/api/teacher/syllabus").json()
    assert data["default_steps"] == {"preview": ["preview", "demo"], "homework": ["quiz", "code", "summary"]}
    assert [s["id"] for s in data["steps"]] == ["preview", "demo", "quiz", "code", "summary"]
    topics = {x["id"]: x for ch in data["chapters"] for x in ch["topics"]}
    assert [s["id"] for s in topics[TOPIC]["steps"]] == ["preview", "demo", "quiz", "code", "summary"]
    assert [s["id"] for s in topics[BASICS]["steps"]] == ["preview", "quiz", "summary"]
    assert topics[TOPIC]["number"] == "5.5" and all(ch["number"] for ch in data["chapters"])
    assert world["students"]["A"]["client"].get("/api/teacher/syllabus").status_code == 403
