"""课堂（live，课堂版方案 §B）：开课幂等、别人的班 404、发题状态机、closed 后答题 409、
分布与正确率、analysis 只生成一次、AI 出题（假模型）、节开放过滤、_migrate 建表。

全部用 conftest 的 client（测试班学生）/ teacher_client（测试班老师）+ 假模型（替换 live.service._model），不联网。
"""

from __future__ import annotations

import json
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect

from app.db import base as dbbase
from app.db.models import LiveQuestion
from app.live import service as live_service
from tests import authutil

CHOICE = {"kind": "choice", "stem": "一棵树中结点 A 有 3 棵子树，A 的度是？", "options": ["1", "2", "3", "4"],
          "answer": "C", "explanation": "结点的度 = 子树个数。"}


class _Calls(list):
    """调用记录；replies[kind] 里排队的回复优先返回。"""

    def __init__(self):
        super().__init__()
        self.replies: dict[str, list[str]] = {"question": [], "analysis": []}


@pytest.fixture
def model_calls(monkeypatch):
    """假模型：出题返回一道"结点的度"选择题（答案写成选项原文），分析返回一句话；记录每次调用。"""
    calls = _Calls()
    replies = calls.replies

    async def _fake(kind, *, instructions, input):
        calls.append({"kind": kind, "instructions": instructions, "input": input})
        if replies[kind]:
            return replies[kind].pop(0)
        if kind == "question":
            return "```json\n" + json.dumps({
                "kind": "choice", "stem": "度为 2 的结点有 5 个、度为 1 的有 3 个的二叉树，叶子有几个？",
                "options": ["4", "5", "6", "8"], "answer": "6", "explanation": "n0 = n2 + 1。", "book_page": 118,
            }, ensure_ascii=False) + "\n```"
        return "“多数人把度和结点个数混了，建议对照图 5.1 再讲一遍度的定义。”"

    monkeypatch.setattr(live_service, "_model", _fake)
    return calls


def _student(app_db, class_id: str, username: str) -> TestClient:
    c = TestClient(app_db)
    c.__enter__()
    authutil.register_ok(c, username, invite_code=authutil.make_invite("student", class_id))
    return c


def _open_live(t, title=None) -> dict:
    r = t.post("/api/live", json={"class_id": t.class_id, **({"title": title} if title else {})})
    assert r.status_code == 200, r.text
    return r.json()


def _add(t, live_id, body=None) -> dict:
    r = t.post(f"/api/live/{live_id}/questions", json=body or CHOICE)
    assert r.status_code == 200, r.text
    return r.json()


def _expire(qid: str, seconds_ago: float = 5) -> None:
    with authutil.db() as s:
        q = s.get(LiveQuestion, qid)
        q.closes_at = live_service.utcnow() - timedelta(seconds=seconds_ago)
        s.commit()


# ---------------------------------------------------------------- 开课 / 权限
def test_open_live_idempotent_and_shape(teacher_client):
    t = teacher_client
    a = _open_live(t, "第五章 树")
    b = _open_live(t, "另一个标题")
    assert a["id"] == b["id"] and b["title"] == "第五章 树"
    for k in ("id", "class_id", "class_name", "title", "status", "online", "question", "questions", "server_time"):
        assert k in a
    assert a["status"] == "open" and a["class_name"] == "测试班" and a["question"] is None and a["questions"] == []
    assert t.get(f"/api/live/{a['id']}").json()["id"] == a["id"]
    # 下课后再开课 = 新课堂
    assert t.post(f"/api/live/{a['id']}/close").json()["status"] == "closed"
    c = _open_live(t)
    assert c["id"] != a["id"] and c["title"]  # 默认标题非空


def test_other_teacher_and_student_forbidden(app_db, teacher_client, client):
    t = teacher_client
    lv = _open_live(t)
    q = _add(t, lv["id"])
    authutil.bootstrap_class("other_teacher", "别的班")
    with TestClient(app_db) as o:
        assert authutil.login(o, "other_teacher").status_code == 200
        assert o.post("/api/live", json={"class_id": t.class_id}).status_code == 404
        assert o.get(f"/api/live/{lv['id']}").status_code == 404
        assert o.post(f"/api/live/{lv['id']}/close").status_code == 404
        assert o.post(f"/api/live/{lv['id']}/questions", json=CHOICE).status_code == 404
        assert o.post(f"/api/live/{lv['id']}/questions/{q['id']}/open", json={"seconds": 30}).status_code == 404
        assert o.get(f"/api/live/{lv['id']}/questions/{q['id']}/results").status_code == 404
        assert o.get(f"/api/live/questions/{q['id']}/results").status_code == 404
    # 学生访问老师接口 403；不存在的班 404
    assert client.post("/api/live", json={"class_id": t.class_id}).status_code == 403
    assert client.get(f"/api/live/{lv['id']}").status_code == 403
    assert t.post("/api/live", json={"class_id": "nope"}).status_code == 404


def test_anonymous_401(anon_client):
    assert anon_client.get("/api/live/current").status_code == 401
    assert anon_client.post("/api/live", json={"class_id": "x"}).status_code == 401


# ---------------------------------------------------------------- 状态机
def test_question_state_machine(teacher_client, client):
    t, s = teacher_client, client
    lv = _open_live(t)
    q1 = _add(t, lv["id"])
    assert q1["status"] == "draft" and q1["answer"] == "C" and q1["ord"] == 1 and q1["source"] == "teacher"
    q2 = _add(t, lv["id"], {**CHOICE, "options": ["A. 1", "B. 2", "C. 3", "D. 4"], "answer": "3"})
    assert q2["ord"] == 2 and q2["options"] == ["1", "2", "3", "4"] and q2["answer"] == "C"  # 去前缀、选项原文 → 字母
    # 草稿：学生看不到、不能答；不能 close、不能取 results
    assert s.get("/api/live/current").json()["question"] is None
    assert s.post(f"/api/live/questions/{q1['id']}/answer", json={"answer": "C"}).status_code == 409
    assert t.post(f"/api/live/{lv['id']}/questions/{q1['id']}/close").status_code == 409
    assert t.get(f"/api/live/{lv['id']}/questions/{q1['id']}/results").status_code == 409
    # 草稿能改
    r = t.patch(f"/api/live/{lv['id']}/questions/{q1['id']}", json={"stem": "改过的题干"})
    assert r.status_code == 200 and r.json()["stem"] == "改过的题干"

    o = t.post(f"/api/live/{lv['id']}/questions/{q1['id']}/open", json={"seconds": 60})
    assert o.status_code == 200, o.text
    o = o.json()
    assert o["status"] == "open" and o["opened_at"] and o["closes_at"]
    # 同一时刻只能一题 open；open 过的不能再 open / 改
    assert t.post(f"/api/live/{lv['id']}/questions/{q2['id']}/open", json={"seconds": 30}).status_code == 409
    assert t.post(f"/api/live/{lv['id']}/questions/{q1['id']}/open", json={"seconds": 30}).status_code == 409
    assert t.patch(f"/api/live/{lv['id']}/questions/{q1['id']}", json={"stem": "x"}).status_code == 409
    g = t.get(f"/api/live/{lv['id']}").json()
    assert g["question"]["id"] == q1["id"] and g["question"]["status"] == "open"
    assert [x["status"] for x in g["questions"]] == ["open", "draft"]

    c = t.post(f"/api/live/{lv['id']}/questions/{q1['id']}/close")
    assert c.status_code == 200 and c.json()["status"] == "closed"
    assert t.post(f"/api/live/{lv['id']}/questions/{q1['id']}/close").status_code == 200  # 幂等
    assert t.post(f"/api/live/{lv['id']}/questions/{q1['id']}/open", json={"seconds": 30}).status_code == 409
    # 上一题关了，下一题能发
    assert t.post(f"/api/live/{lv['id']}/questions/{q2['id']}/open", json={"seconds": 30}).status_code == 200
    # 秒数越界 422
    q3 = _add(t, lv["id"])
    assert t.post(f"/api/live/{lv['id']}/questions/{q3['id']}/open", json={"seconds": 5}).status_code == 422


def test_question_validation(teacher_client):
    t = teacher_client
    lv = _open_live(t)
    bad = [
        {**CHOICE, "answer": "E"},                       # 不在选项里
        {**CHOICE, "options": ["只有一个"]},
        {**CHOICE, "options": ["1", "1", "2", "3"]},     # 重复
        {**CHOICE, "stem": "  "},
        {"kind": "truefalse", "stem": "满二叉树一定是完全二叉树。", "answer": "也许"},
        {"kind": "fill", "stem": "深度为 4 的满二叉树有几个结点？", "answer": " | "},
    ]
    for body in bad:
        assert t.post(f"/api/live/{lv['id']}/questions", json=body).status_code == 422, body
    tf = _add(t, lv["id"], {"kind": "truefalse", "stem": "满二叉树一定是完全二叉树。", "answer": "正确"})
    assert tf["answer"] == "对" and tf["options"] is None
    fill = _add(t, lv["id"], {"kind": "fill", "stem": "深度为 4 的满二叉树有几个结点？", "answer": "15｜十五"})
    assert fill["answer"] == "15|十五"


def test_auto_close_by_time(teacher_client, client):
    t, s = teacher_client, client
    lv = _open_live(t)
    q = _add(t, lv["id"])
    t.post(f"/api/live/{lv['id']}/questions/{q['id']}/open", json={"seconds": 30})
    assert s.post(f"/api/live/questions/{q['id']}/answer", json={"answer": "B"}).status_code == 200
    _expire(q["id"])
    # 到点：学生答题 409，current 给结果，老师看到 closed，下一题可以直接发
    assert s.post(f"/api/live/questions/{q['id']}/answer", json={"answer": "C"}).status_code == 409
    cur = s.get("/api/live/current").json()
    assert cur["question"] is None and cur["results"]["question_id"] == q["id"]
    assert cur["results"]["my_answer"] == "B" and cur["results"]["my_correct"] is False
    assert t.get(f"/api/live/{lv['id']}").json()["question"]["status"] == "closed"
    q2 = _add(t, lv["id"])
    assert t.post(f"/api/live/{lv['id']}/questions/{q2['id']}/open", json={"seconds": 30}).status_code == 200


# ---------------------------------------------------------------- 学生作答
def test_current_and_answers(teacher_client, client):
    t, s = teacher_client, client
    assert s.get("/api/live/current").json()["live"] is None
    lv = _open_live(t, "树")
    cur = s.get("/api/live/current").json()
    assert cur["live"] == {"id": lv["id"], "title": "树"} and cur["question"] is None and cur["results"] is None
    assert cur["server_time"].endswith("Z")
    assert t.get(f"/api/live/{lv['id']}").json()["online"] == 1  # current 记了心跳
    q = _add(t, lv["id"])
    t.post(f"/api/live/{lv['id']}/questions/{q['id']}/open", json={"seconds": 60})
    cur = s.get("/api/live/current").json()
    assert cur["question"]["id"] == q["id"] and cur["question"]["my_answer"] is None
    assert "answer" not in cur["question"] and cur["question"]["options"] == CHOICE["options"]
    # 不合法 422；提交、覆盖；老师不能答
    assert s.post(f"/api/live/questions/{q['id']}/answer", json={"answer": "Z"}).status_code == 422
    r = s.post(f"/api/live/questions/{q['id']}/answer", json={"answer": "b"})
    assert r.status_code == 200 and r.json() == {"ok": True, "answer": "B"}
    assert s.post(f"/api/live/questions/{q['id']}/answer", json={"answer": "C"}).status_code == 200
    assert s.get("/api/live/current").json()["question"]["my_answer"] == "C"
    assert t.post(f"/api/live/questions/{q['id']}/answer", json={"answer": "C"}).status_code == 403
    # open 时学生取 results 409，老师可以（实时柱状图），analysis 为 null
    assert s.get(f"/api/live/questions/{q['id']}/results").status_code == 409
    tr = t.get(f"/api/live/{lv['id']}/questions/{q['id']}/results").json()
    assert tr["status"] == "open" and tr["answered"] == 1 and tr["counts"] == {"A": 0, "B": 0, "C": 1, "D": 0}
    assert tr["analysis"] is None
    t.post(f"/api/live/{lv['id']}/questions/{q['id']}/close")
    assert s.post(f"/api/live/questions/{q['id']}/answer", json={"answer": "A"}).status_code == 409
    sr = s.get(f"/api/live/questions/{q['id']}/results").json()
    assert sr["my_answer"] == "C" and sr["my_correct"] is True and sr["answer"] == "C"
    # 下课后学生看不到课堂
    t.post(f"/api/live/{lv['id']}/close")
    assert s.get("/api/live/current").json()["live"] is None


def test_current_heartbeat_opt_out(app_db, teacher_client, client):
    """?heartbeat=0（学生首页横幅轮询）只看有没有课，不算在线；默认 / heartbeat=1 照旧记心跳。"""
    t, s = teacher_client, client
    lv = _open_live(t, "树")
    cur = s.get("/api/live/current", params={"heartbeat": 0}).json()
    assert cur["live"] == {"id": lv["id"], "title": "树"}
    assert t.get(f"/api/live/{lv['id']}").json()["online"] == 0
    s2 = _student(app_db, t.class_id, "心跳二号")
    try:
        assert s2.get("/api/live/current", params={"heartbeat": "false"}).json()["live"]["id"] == lv["id"]
        assert t.get(f"/api/live/{lv['id']}").json()["online"] == 0
        s2.get("/api/live/current", params={"heartbeat": 1})
        assert t.get(f"/api/live/{lv['id']}").json()["online"] == 1
        s.get("/api/live/current")
        assert t.get(f"/api/live/{lv['id']}").json()["online"] == 2
    finally:
        s2.__exit__(None, None, None)


def test_other_class_student_404(app_db, teacher_client, client):
    t = teacher_client
    lv = _open_live(t)
    q = _add(t, lv["id"])
    t.post(f"/api/live/{lv['id']}/questions/{q['id']}/open", json={"seconds": 60})
    _tid, other_class = authutil.bootstrap_class("t2", "二班")
    o = _student(app_db, other_class, "s_other")
    try:
        assert o.get("/api/live/current").json()["live"] is None
        assert o.post(f"/api/live/questions/{q['id']}/answer", json={"answer": "C"}).status_code == 404
    finally:
        o.__exit__(None, None, None)


def test_results_distribution_and_analysis_once(app_db, teacher_client, client, model_calls):
    t = teacher_client
    lv = _open_live(t)
    q = _add(t, lv["id"])
    t.post(f"/api/live/{lv['id']}/questions/{q['id']}/open", json={"seconds": 60})
    picks = ["C", "C", "B", "C", "A"]
    studs = [client] + [_student(app_db, t.class_id, f"live_s{i:03d}") for i in range(1, len(picks))]
    try:
        for c, a in zip(studs, picks):
            assert c.post(f"/api/live/questions/{q['id']}/answer", json={"answer": a}).status_code == 200
        t.post(f"/api/live/{lv['id']}/questions/{q['id']}/close")
        r = t.get(f"/api/live/{lv['id']}/questions/{q['id']}/results")
        assert r.status_code == 200, r.text
        res = r.json()
        assert res["counts"] == {"A": 1, "B": 1, "C": 3, "D": 0}
        assert res["answered"] == 5 and res["total_online"] >= 5
        assert res["correct_rate"] == pytest.approx(0.6)
        assert res["answer"] == "C" and res["explanation"] == CHOICE["explanation"]
        assert res["analysis"] == "多数人把度和结点个数混了，建议对照图 5.1 再讲一遍度的定义。"  # 去掉引号
        assert [c["kind"] for c in model_calls] == ["analysis"]
        assert "C：3 人" in model_calls[0]["instructions"] and "60%" in model_calls[0]["instructions"]
        # 第二次 / 学生 / GET live 都读缓存，不再调模型
        assert t.get(f"/api/live/{lv['id']}/questions/{q['id']}/results").json()["analysis"] == res["analysis"]
        assert studs[2].get(f"/api/live/questions/{q['id']}/results").json()["analysis"] == res["analysis"]
        assert t.get(f"/api/live/{lv['id']}").json()["question"]["analysis"] == res["analysis"]
        assert len(model_calls) == 1
    finally:
        for c in studs[1:]:
            c.__exit__(None, None, None)


def test_analysis_fallback_and_no_answers(teacher_client, client, monkeypatch):
    t = teacher_client
    lv = _open_live(t)

    async def _boom(kind, **_k):
        raise RuntimeError("模型挂了")

    monkeypatch.setattr(live_service, "_model", _boom)
    q0 = _add(t, lv["id"])
    t.post(f"/api/live/{lv['id']}/questions/{q0['id']}/open", json={"seconds": 30})
    t.post(f"/api/live/{lv['id']}/questions/{q0['id']}/close")
    r0 = t.get(f"/api/live/{lv['id']}/questions/{q0['id']}/results").json()
    assert r0["answered"] == 0 and r0["correct_rate"] is None and r0["analysis"] == "这道题没有人作答。"

    q = _add(t, lv["id"])
    t.post(f"/api/live/{lv['id']}/questions/{q['id']}/open", json={"seconds": 30})
    client.post(f"/api/live/questions/{q['id']}/answer", json={"answer": "B"})
    t.post(f"/api/live/{lv['id']}/questions/{q['id']}/close")
    r = t.get(f"/api/live/{lv['id']}/questions/{q['id']}/results").json()
    assert r["correct_rate"] == 0 and "选 B 的最多" in r["analysis"]


def test_truefalse_and_fill_results(app_db, teacher_client, client):
    t = teacher_client
    lv = _open_live(t)
    other = _student(app_db, t.class_id, "s_tf")
    try:
        tf = _add(t, lv["id"], {"kind": "truefalse", "stem": "满二叉树一定是完全二叉树。", "answer": "对"})
        t.post(f"/api/live/{lv['id']}/questions/{tf['id']}/open", json={"seconds": 30})
        client.post(f"/api/live/questions/{tf['id']}/answer", json={"answer": "对"})
        other.post(f"/api/live/questions/{tf['id']}/answer", json={"answer": "false"})
        r = t.get(f"/api/live/{lv['id']}/questions/{tf['id']}/results").json()
        assert r["counts"] == {"对": 1, "错": 1} and r["correct_rate"] == 0.5
        t.post(f"/api/live/{lv['id']}/questions/{tf['id']}/close")

        fill = _add(t, lv["id"], {"kind": "fill", "stem": "深度为 4 的满二叉树有几个结点？", "answer": "15|十五"})
        t.post(f"/api/live/{lv['id']}/questions/{fill['id']}/open", json={"seconds": 30})
        client.post(f"/api/live/questions/{fill['id']}/answer", json={"answer": " １５ "})  # 全角数字也算对
        other.post(f"/api/live/questions/{fill['id']}/answer", json={"answer": "16"})
        r = t.get(f"/api/live/{lv['id']}/questions/{fill['id']}/results").json()
        assert r["counts"] == {"15": 1, "16": 1} and r["correct_rate"] == 0.5
    finally:
        other.__exit__(None, None, None)


# ---------------------------------------------------------------- AI 出题
def test_generate_question(teacher_client, model_calls):
    t = teacher_client
    lv = _open_live(t)
    r = t.post(f"/api/live/{lv['id']}/questions/generate",
               json={"prompt": "出一道关于结点的度的选择题", "context": "课件第 12 页：结点的度、叶子、分支结点", "topic_id": "tree-basics"})
    assert r.status_code == 200, r.text
    q = r.json()
    assert q["status"] == "draft" and q["source"] == "ai" and q["kind"] == "choice"
    assert q["answer"] == "C" and q["options"] == ["4", "5", "6", "8"] and q["book_page"] == 118  # 选项原文 "6" → C
    ins = model_calls[0]["instructions"]
    assert "出一道关于结点的度的选择题" in ins and "课件第 12 页" in ins and "5.1" in ins
    # 不自动发送
    assert t.get(f"/api/live/{lv['id']}").json()["question"] is None


def test_generate_retry_then_502(teacher_client, model_calls):
    t = teacher_client
    lv = _open_live(t)
    good = json.dumps({"kind": "truefalse", "stem": "二叉树是度不超过 2 的树。", "answer": "错", "explanation": "二叉树区分左右。"},
                      ensure_ascii=False)
    model_calls.replies["question"] = ["不是 JSON", good]
    r = t.post(f"/api/live/{lv['id']}/questions/generate", json={"prompt": "出一道判断题"})
    assert r.status_code == 200 and r.json()["answer"] == "错"
    assert len(model_calls) == 2 and "上一次的输出不合格" in model_calls[1]["input"]
    bad = json.dumps({"kind": "choice", "stem": "x", "options": ["1", "2", "3", "4"], "answer": "E"})
    model_calls.replies["question"] = [bad, bad]
    assert t.post(f"/api/live/{lv['id']}/questions/generate", json={}).status_code == 502
    # 下课后不能再出题
    t.post(f"/api/live/{lv['id']}/close")
    assert t.post(f"/api/live/{lv['id']}/questions/generate", json={}).status_code == 409
    assert t.post(f"/api/live/{lv['id']}/questions", json=CHOICE).status_code == 409


# ---------------------------------------------------------------- 课堂快速演示（不经编排器）
TERMS_REQ = "画一棵 8 个结点的树，把根、叶子、度和层次标出来"


def _stage_examples() -> list[str]:
    import re
    from pathlib import Path

    md = Path(__file__).resolve().parents[1] / "app" / "agent" / "templates" / "generators" / "stage.md"
    return re.findall(r"```json\n(.*?)\n```", md.read_text(encoding="utf-8"), re.S)


def test_live_demo_rule_path(teacher_client, client, monkeypatch):
    """规则命中：不调模型，path = rule，产物带 widget-config；没带 session_id 新建会话，带了就接着写；会话历史里有原话 + 产物。"""
    from app.agent.generators import base as gbase

    async def boom(**kw):
        raise AssertionError("规则路径不该调模型")

    monkeypatch.setattr("app.agent.generators.stage_demo.llm.generate_text", boom)
    t = teacher_client
    lv = _open_live(t)
    r = t.post(f"/api/live/{lv['id']}/demo", json={"request": TERMS_REQ})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["path"] == "rule" and out["seconds"] < 5 and out["session_id"] and out["message_id"]
    art = out["artifact"]
    assert art["kind"] == "html" and art["meta"]["generator"] == "create_stage_demo" and art["meta"]["modality"] == "animation"
    assert art["meta"]["source"] == "rule" and art["meta"]["stage_kind"] == "tree_terms" and art["meta"]["live_demo"] is True
    cfg = gbase.widget_config(art["html"])
    assert cfg and cfg["source"] == "rule" and cfg["kind"] == "tree_terms" and cfg["title"] == art["title"]
    sid = out["session_id"]
    # 同一会话再来一段（显式 tree / order，非法 order 丢掉照常走规则）
    r2 = t.post(f"/api/live/{lv['id']}/demo", json={"request": "后序遍历", "tree": "AB#D##C##", "order": "zigzag", "session_id": sid})
    assert r2.status_code == 200, r2.text
    assert r2.json()["session_id"] == sid and r2.json()["path"] == "rule"
    assert gbase.widget_config(r2.json()["artifact"]["html"])["script"]["scene"][0]["tree"] == "AB#D##C##"
    msgs = t.get(f"/api/sessions/{sid}").json()["messages"]
    assert [m["role"] for m in msgs] == ["user", "assistant", "user", "assistant"]
    assert msgs[0]["content"] == TERMS_REQ and msgs[1]["content"] == f"已放到大屏：{art['title']}"
    assert msgs[1]["artifacts"][0]["id"] == art["id"] and msgs[1]["id"] == out["message_id"]
    # 权限：学生 403；别人的会话 404；空请求 422；下课后 409
    assert client.post(f"/api/live/{lv['id']}/demo", json={"request": TERMS_REQ}).status_code == 403
    student_sid = client.post("/api/sessions", json={}).json()["id"]
    assert t.post(f"/api/live/{lv['id']}/demo", json={"request": TERMS_REQ, "session_id": student_sid}).status_code == 404
    assert t.post(f"/api/live/{lv['id']}/demo", json={"request": ""}).status_code == 422
    t.post(f"/api/live/{lv['id']}/close")
    assert t.post(f"/api/live/{lv['id']}/demo", json={"request": TERMS_REQ}).status_code == 409


def test_live_demo_model_path(teacher_client, monkeypatch):
    """规则匹配不到：生成器自己调模型写剧本（假模型），path = model；模型两次都写坏 → 502，会话里不留半截消息。"""
    calls = []
    examples = _stage_examples()

    async def fake_generate(**kw):
        calls.append(kw)
        return "```json\n" + examples[1] + "\n```"

    monkeypatch.setattr("app.agent.generators.stage_demo.llm.generate_text", fake_generate)
    t = teacher_client
    lv = _open_live(t)
    sid = t.post("/api/sessions", json={}).json()["id"]
    r = t.post(f"/api/live/{lv['id']}/demo", json={"request": "演示顺序栈的入栈出栈", "session_id": sid})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["path"] == "model" and out["session_id"] == sid and len(calls) == 1
    assert calls[0]["model"] == "gpt-6-sol" and "演示顺序栈" in calls[0]["input"]
    assert out["artifact"]["meta"]["source"] == "model" and out["artifact"]["title"] == "顺序栈的入栈与出栈"

    async def bad(**kw):
        return "不是剧本"

    monkeypatch.setattr("app.agent.generators.stage_demo.llm.generate_text", bad)
    r = t.post(f"/api/live/{lv['id']}/demo", json={"request": "演示顺序栈的入栈出栈", "session_id": sid})
    assert r.status_code == 502 and "没做出演示" in r.json()["detail"]
    assert len(t.get(f"/api/sessions/{sid}").json()["messages"]) == 2


# ---------------------------------------------------------------- 节开放
def test_topic_visibility(teacher_client, client):
    t, s = teacher_client, client
    rows = t.get("/api/teacher/topics").json()
    assert [r["topic_id"] for r in rows] == ["tree-basics", "traversal-recursive", "binary-search", "red-black-tree"]
    assert all(r["open"] for r in rows) and rows[0]["number"] == "5.1"
    r = t.patch("/api/teacher/topics/traversal-recursive", json={"open": False})
    assert r.status_code == 200 and r.json()["open"] is False
    assert {x["topic_id"]: x["open"] for x in t.get("/api/teacher/topics").json()}["traversal-recursive"] is False
    syl = s.get("/api/pack/syllabus/undergrad").json()
    opened = {tp["id"]: tp["open"] for ch in syl for tp in ch["topics"]}
    assert opened == {"tree-basics": True, "traversal-recursive": False, "binary-search": True, "red-black-tree": True}
    # 学生进不了未开放的节，老师可以；自由会话不受影响
    assert s.post("/api/sessions", json={"topic_id": "traversal-recursive"}).status_code == 403
    assert s.post("/api/sessions", json={"topic_id": "tree-basics"}).status_code == 200
    assert s.post("/api/sessions", json={}).status_code == 200
    assert t.post("/api/sessions", json={"topic_id": "traversal-recursive"}).status_code == 200
    # 重新开放
    t.patch("/api/teacher/topics/traversal-recursive", json={"open": True})
    assert s.post("/api/sessions", json={"topic_id": "traversal-recursive"}).status_code == 200
    # 权限 / 不存在
    assert s.patch("/api/teacher/topics/tree-basics", json={"open": False}).status_code == 403
    assert s.get("/api/teacher/topics").status_code == 403
    assert t.patch("/api/teacher/topics/nope", json={"open": False}).status_code == 404


def test_syllabus_anonymous_has_open(anon_client):
    syl = anon_client.get("/api/pack/syllabus/undergrad")
    assert syl.status_code == 200
    assert all(tp["open"] is True for ch in syl.json() for tp in ch["topics"])


# ---------------------------------------------------------------- 迁移
def test_migrate_creates_live_tables(tmp_path):
    eng = create_engine(f"sqlite:///{(tmp_path / 'old.db').as_posix()}")
    from app.db.models import Class, User

    User.__table__.create(eng)
    Class.__table__.create(eng)
    dbbase._migrate(eng)
    dbbase._migrate(eng)  # 幂等
    names = set(inspect(eng).get_table_names())
    assert {"live_sessions", "live_questions", "live_answers", "topic_visibility", "invite_codes"} <= names
    ix = {i["name"] for i in inspect(eng).get_indexes("live_answers")}
    assert "ux_live_answers_question_user" in ix
    eng.dispose()
