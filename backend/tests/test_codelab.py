"""编程生成器（P1-4）：题库加载 / 抽题、生成产物（expected 由参考答案真跑）、私有字段不出后端、
模型兜底出题、提交 → code_result → 本节"编程"步骤完成、代码追踪题的运行校验钩子。

用测试小课程包 mini-ds：traversal-recursive 的 labs = [inorder-complete（纯 C，教材例子的 expected 故意写错）,
postorder-write（C++）]；binary-search 没有题库题（走模型兜底）。需要编译器的用例在找不到 gcc / g++ 时 skip。
"""

from __future__ import annotations

import asyncio
import json
import random

import pytest

from app.agent import labbank
from app.agent.generators import codelab, quiz
from app.agent.generators.base import Artifact, GenContext, public_artifact, widget_config
from app.coderun import runner
from app.db import base as dbbase
from app.db.models import LearnerEvent, Message
from app.packs.loader import get_active_pack

needs_gcc = pytest.mark.skipif(not runner.available(), reason="找不到 gcc / g++（config [coderun] gcc_dir）")

PID = "undergrad"
TOPIC = "traversal-recursive"
INORDER_SOLUTION_MARK = "putchar(t->data)"      # inorder-complete 参考答案里的一句（starter 里没有）
HIDDEN_STDIN = "ABC####"                        # inorder-complete 的隐藏用例输入


def _events(resp):
    return [json.loads(line[len("data: ") :]) for line in resp.text.splitlines() if line.startswith("data: ")]


@pytest.fixture(autouse=True)
def _tmp_cache(tmp_path, monkeypatch):
    """expected 缓存写到临时目录，不碰 data/coderun-cache.json。"""
    monkeypatch.setattr(runner, "CACHE_FILE", tmp_path / "coderun-cache.json")


def _ctx(session_id: str = "") -> GenContext:
    pack = get_active_pack()
    return GenContext(pack=pack, profile=pack.profile(PID), topic=pack.topic(TOPIC), session_id=session_id)


# ---------------------------------------------------------------- labbank
def test_load_labs_from_pack_and_order():
    pack = get_active_pack()
    labs = labbank.load_labs(pack.dir, TOPIC)
    assert [x.id for x in labs] == ["inorder-complete", "postorder-write"]
    ino = labs[0]
    assert ino.lang == "c" and ino.mode == "complete" and ino.compare == "trim" and ino.time_limit_ms == 1000
    assert [t.hidden for t in ino.tests] == [False, False, True] and ino.tests[0].expected == "WRONG\n"
    assert labbank.load_labs(pack.dir, "binary-search") == [] and labbank.load_labs(pack.dir, "../x") == []
    ordered = labbank.order_by_syllabus(list(reversed(labs)), pack.topic(TOPIC).labs)
    assert [x.id for x in ordered] == ["inorder-complete", "postorder-write"]


@pytest.mark.parametrize(
    "patch, msg",
    [
        ({"mode": "guess"}, "mode"),
        ({"lang": "java"}, "lang"),
        ({"hints": ["a", "b", "c"]}, "hints"),
        ({"tests": [{"name": "x", "stdin": "1", "hidden": True}]}, "非隐藏"),
        ({"tests": [{"name": "x", "stdin": "1"}, {"name": "x", "stdin": "2"}]}, "重复"),
        ({"id": "Bad Id"}, "id"),
        ({"solution": "  "}, "solution"),
        ({"extra_field": 1}, "extra_field"),
    ],
)
def test_validate_lab_errors(patch, msg):
    base = {"id": "a-1", "topic": "t", "title": "x", "mode": "write", "lang": "cpp", "goal": "g",
            "starter": "s", "solution": "int main(){}", "tests": [{"name": "n", "stdin": ""}]}
    labbank.validate_lab(base)  # 基础的是合法的
    with pytest.raises(labbank.LabError, match=msg):
        labbank.validate_lab({**base, **patch}, where="x.yaml")


def test_load_labs_skips_bad_file(tmp_path):
    d = tmp_path / "labs" / "t1"
    d.mkdir(parents=True)
    (d / "ok.yaml").write_text(
        "id: ok\ntopic: t1\ntitle: x\nmode: write\nlang: c\ngoal: g\nstarter: s\nsolution: s\ntests: [{name: a, stdin: '1'}]\n",
        encoding="utf-8")
    (d / "bad.yaml").write_text("id: bad\ntopic: other\n", encoding="utf-8")
    (d / "wrongdir.yaml").write_text(
        "id: wd\ntopic: t2\ntitle: x\nmode: write\nlang: c\ngoal: g\nstarter: s\nsolution: s\ntests: [{name: a, stdin: '1'}]\n",
        encoding="utf-8")
    assert [x.id for x in labbank.load_labs(tmp_path, "t1")] == ["ok"]


def test_pick_prefers_unpassed_then_mode():
    labs = labbank.load_labs(get_active_pack().dir, TOPIC)
    assert labbank.pick(labs).id == "inorder-complete"
    assert labbank.pick(labs, {"inorder-complete"}).id == "postorder-write"
    assert labbank.pick(labs, mode="write").id == "postorder-write"
    # 想要 write 但 write 题已通过：先退到"没通过的任意 mode"
    assert labbank.pick(labs, {"postorder-write"}, mode="write").id == "inorder-complete"
    # 全部通过过：仍然给一道（按 mode）
    assert labbank.pick(labs, {"inorder-complete", "postorder-write"}, mode="write").id == "postorder-write"
    assert labbank.pick([], set()) is None
    assert labbank.pick(labs, ordered=False, rng=random.Random(0)).id in {"inorder-complete", "postorder-write"}


def test_passed_lab_ids_only_full_passes(client):
    pack = get_active_pack()
    db = dbbase.get_session_factory()()
    try:
        for lab, passed, total, topic, user in [
            ("inorder-complete", 3, 3, TOPIC, "u0"),
            ("postorder-write", 1, 2, TOPIC, "u0"),        # 没全过
            ("other-lab", 2, 2, "binary-search", "u0"),    # 别的知识点
            ("anon-lab", 2, 2, TOPIC, None),               # 老库的匿名数据：谁都看不到
            ("mine-only", 2, 2, TOPIC, "u1"),              # 别的账号
        ]:
            db.add(LearnerEvent(pack_id=pack.id, profile_id=PID, kind="code_result", topic_id=topic, user_id=user,
                                payload={"lab_id": lab, "passed": passed, "total": total}))
        db.commit()
        assert labbank.passed_lab_ids(db, "u0", pack, PID, TOPIC) == {"inorder-complete"}
        assert labbank.passed_lab_ids(db, "u0", pack.id, PID) == {"inorder-complete", "other-lab"}
        assert labbank.passed_lab_ids(db, None, pack.id, PID) == set()
        assert labbank.passed_lab_ids(db, "u1", pack.id, PID, TOPIC) == {"mine-only"}
    finally:
        db.close()


# ---------------------------------------------------------------- public_artifact / to_dict(public)
def test_public_artifact_strips_private_and_underscore():
    art = Artifact(kind="html", title="t", html="<p/>", data={"lab_id": "x", "private": {"solution": "s"}, "_secret": 1, "lang": "c"})
    full = art.to_dict()
    pub = art.to_dict(public=True)
    assert full["data"]["private"] == {"solution": "s"} and full["data"]["_secret"] == 1
    assert pub["data"] == {"lab_id": "x", "lang": "c"}
    assert art.data["private"] == {"solution": "s"}  # 没改原对象
    assert public_artifact({"id": "a", "kind": "material"}) == {"id": "a", "kind": "material"}
    assert public_artifact(None) is None


# ---------------------------------------------------------------- 生成器：题库
@needs_gcc
def test_generator_uses_bank_and_recomputes_expected(monkeypatch):
    monkeypatch.setattr(codelab, "_passed_ids", lambda ctx, tid: set())

    async def no_model(**kw):
        raise AssertionError("题库有题时不应调用模型")

    monkeypatch.setattr("app.agent.generators.codelab.llm.generate_text", no_model)
    art = asyncio.run(codelab.CodelabGenerator().run({"topic_id": TOPIC, "title": "随便"}, _ctx()))
    assert art.kind == "html" and art.title == "补全中序遍历"
    d = art.data
    assert d["lab_id"] == "inorder-complete" and d["lang"] == "c" and d["mode"] == "complete"
    priv = d["private"]
    assert priv["compare"] == "trim" and priv["time_limit_ms"] == 1000 and INORDER_SOLUTION_MARK in priv["solution"]
    # 教材例子的 expected 在 yaml 里写错了（WRONG）：以参考答案真跑的为准
    assert [(t["name"], t["expected"], t["hidden"]) for t in priv["tests"]] == [
        ("教材例子", "DBEACF\n", False), ("只有根", "A\n", False), ("左斜树", "CBA\n", True)]
    assert art.meta["topic_id"] == TOPIC and art.meta["lab_id"] == "inorder-complete" and art.meta["origin"] == "bank"

    cfg = widget_config(art.html)
    assert set(cfg) == {"title", "goal", "mode", "lang", "langs", "code_langs", "source", "starter", "starters", "tests", "total",
                        "hints", "hints_by_lang", "artifact_id", "topicId"}
    assert cfg["code_langs"] == ["cpp", "c", "py"]   # mini-ds 没写 code_langs：缺省三种语言都可切
    assert cfg["langs"] == ["c"] and cfg["starters"] == {"c": cfg["starter"]} and cfg["hints_by_lang"] == {}
    assert d["langs"] == ["c"] and priv["solutions"] == {"c": priv["solution"]}
    assert cfg["artifact_id"] == art.id and cfg["total"] == 3 and cfg["topicId"] == TOPIC
    assert cfg["tests"] == [{"name": "教材例子", "stdin": "ABD##E##C#F##\n", "expected": "DBEACF\n"},
                            {"name": "只有根", "stdin": "A##\n", "expected": "A\n"}]
    for text in (art.html, art.meta["brief"]):
        assert INORDER_SOLUTION_MARK not in text and HIDDEN_STDIN not in text
    assert "另有 1 个隐藏用例" in art.meta["brief"] and len(art.meta["brief"]) <= 1500

    # 按 mode 抽 / 避开已通过的
    art2 = asyncio.run(codelab.CodelabGenerator().run({"topic_id": TOPIC, "mode": "write"}, _ctx()))
    assert art2.data["lab_id"] == "postorder-write" and art2.data["lang"] == "cpp"
    monkeypatch.setattr(codelab, "_passed_ids", lambda ctx, tid: {"inorder-complete"})
    art3 = asyncio.run(codelab.CodelabGenerator().run({"topic_id": TOPIC}, _ctx()))
    assert art3.data["lab_id"] == "postorder-write"


def test_generator_without_compiler_uses_written_expected_or_fails(monkeypatch):
    monkeypatch.setattr(codelab, "_passed_ids", lambda ctx, tid: set())
    monkeypatch.setattr(codelab.runner, "available", lambda *a, **k: False)
    # inorder-complete 有两个用例没写 expected → 出不了；没有编译器也不让模型出
    with pytest.raises(codelab.LabUnavailable):
        asyncio.run(codelab.CodelabGenerator().run({"topic_id": TOPIC}, _ctx()))
    with pytest.raises(codelab.LabUnavailable):
        asyncio.run(codelab.CodelabGenerator().run({"topic_id": "binary-search"}, _ctx()))
    lab = labbank.validate_lab({"id": "w", "topic": "t", "title": "x", "goal": "g", "starter": "s", "solution": "s",
                                "tests": [{"name": "a", "stdin": "1", "expected": "2\n"}]})
    assert codelab.compute_tests(lab) == [{"name": "a", "stdin": "1", "expected": "2\n", "hidden": False}]


# ---------------------------------------------------------------- 生成器：模型兜底
MODEL_LAB = {
    "title": "求 1 到 n 的和", "mode": "write", "lang": "c", "source": "自编",
    "goal": "读入 n，输出 1+2+…+n。",
    "starter": "#include <stdio.h>\nint main(void){ int n; scanf(\"%d\", &n); /* TODO */ return 0; }\n",
    "solution": "#include <stdio.h>\nint main(void){ int n, s = 0; if (scanf(\"%d\", &n) != 1) n = 0; for (int i = 1; i <= n; i++) s += i; printf(\"%d\\n\", s); return 0; }\n",
    "tests": [{"name": "十", "stdin": "10\n", "expected": "54\n"}, {"name": "一", "stdin": "1\n"}, {"name": "零", "stdin": "0\n", "hidden": True}],
    "compare": "trim",
    "hints": ["用循环累加", "s += i"],
}


@needs_gcc
def test_model_fallback_retries_once_then_runs_solution(monkeypatch):
    monkeypatch.setattr(codelab, "_passed_ids", lambda ctx, tid: set())
    calls = []
    broken = {**MODEL_LAB, "solution": "int main(void){ return 1 }"}   # 编译不过

    async def fake(**kw):
        calls.append(kw)
        return json.dumps(broken if len(calls) == 1 else MODEL_LAB, ensure_ascii=False)

    monkeypatch.setattr("app.agent.generators.codelab.llm.generate_text", fake)
    art = asyncio.run(codelab.CodelabGenerator().run({"topic_id": "binary-search", "mode": "write", "focus": "循环"}, _ctx()))
    assert len(calls) == 2 and "上一次出的题不能用" in calls[1]["input"]
    # mini-ds 没写 code_langs = cpp / c / py 全开（缺省），默认 cpp；语言行由 codelab.lang_rule 生成
    assert "C++ / C / Python 编程题" in calls[0]["instructions"] and "默认 `cpp`" in calls[0]["instructions"]
    assert "{{" not in calls[0]["instructions"]
    assert art.data["lab_id"].startswith("gen-") and art.meta["origin"] == "model" and art.meta["topic_id"] == "binary-search"
    # 模型写的 expected（54）不算数，真跑是 55
    assert [t["expected"] for t in art.data["private"]["tests"]] == ["55\n", "1\n", "0\n"]
    assert "scanf(\"%d\", &n) != 1" not in art.html

    calls.clear()

    async def always_bad(**kw):
        calls.append(kw)
        return "这不是 JSON"

    monkeypatch.setattr("app.agent.generators.codelab.llm.generate_text", always_bad)
    with pytest.raises(codelab.LabUnavailable):
        asyncio.run(codelab.CodelabGenerator().run({"topic_id": "binary-search"}, _ctx()))
    assert len(calls) == 2


# ---------------------------------------------------------------- 私有字段不出后端 + 提交 → 步骤完成
@pytest.fixture
def codelab_llm(monkeypatch):
    """给了 create_codelab 工具就调用它（traversal-recursive）；收尾轮说一句话。"""
    calls: list[dict] = []

    async def _fake(**kw):
        calls.append(kw)
        if kw.get("previous_response_id"):
            yield {"type": "delta", "text": "写完点提交。"}
            yield {"type": "done", "text": "写完点提交。", "usage": {"input": 1, "output": 1}, "response_id": "r2"}
            return
        names = [t["name"] for t in kw.get("tools") or []]
        yield {"type": "delta", "text": "来写代码。"}
        if "create_codelab" in names:
            yield {"type": "tool_call", "call_id": "c1", "name": "create_codelab",
                   "arguments": json.dumps({"topic_id": TOPIC, "title": "x"})}
        yield {"type": "done", "text": "来写代码。", "usage": {"input": 1, "output": 1}, "response_id": "r1"}

    monkeypatch.setattr("app.agent.orchestrator.llm.stream_text", _fake)
    monkeypatch.setattr(codelab, "_passed_ids", lambda ctx, tid: set())
    return calls


@needs_gcc
def test_private_fields_not_in_sse_or_detail_and_submit_completes_step(client, codelab_llm):
    s = client.post("/api/sessions", json={"profile_id": PID}).json()
    resp = client.post("/api/chat", json={"session_id": s["id"], "text": "给我一道编程题"})
    assert INORDER_SOLUTION_MARK not in resp.text and HIDDEN_STDIN not in resp.text
    art = next(e for e in _events(resp) if e["type"] == "artifact")["artifact"]
    assert art["meta"]["modality"] == "codelab" and art["data"] == {
        "lab_id": "inorder-complete", "lang": "c", "langs": ["c"], "mode": "complete"}

    detail = client.get(f"/api/sessions/{s['id']}")
    assert INORDER_SOLUTION_MARK not in detail.text and HIDDEN_STDIN not in detail.text and art["id"] in detail.text
    # 库里是完整的（服务端判题读库）
    with dbbase.get_session_factory()() as db:
        stored = [a for m in db.query(Message).filter(Message.session_id == s["id"]).all() for a in (m.artifacts or [])]
    assert INORDER_SOLUTION_MARK in stored[0]["data"]["private"]["solution"]

    sol = stored[0]["data"]["private"]["solution"]
    d = client.post("/api/code/submit", json={"session_id": s["id"], "artifact_id": art["id"], "code": sol}).json()
    assert d["status"] == "ok" and d["passed"] == d["total"] == 3
    assert [c["hidden"] for c in d["cases"]] == [False, False, True] and "stdin" not in d["cases"][2]
    assert d["lesson"] is None  # 自由提问会话没有本节进度


@needs_gcc
def test_lesson_codelab_step_done_after_submit(client, codelab_llm):
    sid = client.post("/api/sessions", json={"profile_id": PID, "topic_id": TOPIC}).json()["id"]
    pack = get_active_pack()
    # 直接把一道题库题放进会话（不走前面的步骤），提交前编程步骤没完成
    art = asyncio.run(codelab.CodelabGenerator().run({"topic_id": TOPIC}, _ctx(sid)))
    with dbbase.get_session_factory()() as db:
        db.add(Message(session_id=sid, seq=3, role="assistant", content="右边是编程题。",
                       artifacts=[{**art.to_dict(), "meta": {**art.meta, "modality": "codelab"}}]))
        db.commit()
    lesson = client.get(f"/api/sessions/{sid}").json()["lesson"]
    assert {x["kind"]: x["state"] for x in lesson["steps"]}["codelab"] != "done"

    starter = widget_config(art.html)["starter"]
    d = client.post("/api/code/submit", json={"session_id": sid, "artifact_id": art.id, "code": starter}).json()
    assert d["status"] == "ok" and d["passed"] < d["total"]       # 起始代码能编译、但不对
    assert {x["kind"]: x["state"] for x in d["lesson"]["steps"]}["codelab"] == "done"

    # 编译不过：不记事件
    with dbbase.get_session_factory()() as db:
        n0 = db.query(LearnerEvent).filter(LearnerEvent.session_id == sid, LearnerEvent.kind == "code_result").count()
    bad = client.post("/api/code/submit", json={"session_id": sid, "artifact_id": art.id, "code": "int main( {"}).json()
    assert bad["status"] == "compile_error" and bad["error_lines"]
    with dbbase.get_session_factory()() as db:
        n1 = db.query(LearnerEvent).filter(LearnerEvent.session_id == sid, LearnerEvent.kind == "code_result").count()
        ev = db.query(LearnerEvent).filter(LearnerEvent.session_id == sid, LearnerEvent.kind == "code_result").first()
    assert n0 == n1 == 1 and ev.payload["lab_id"] == "inorder-complete" and ev.topic_id == TOPIC

    # 小结数据里带编程成绩（通过率最高的一次）
    from app.learner import lesson as lessons

    sol = art.data["private"]["solution"]
    client.post("/api/code/submit", json={"session_id": sid, "artifact_id": art.id, "code": sol})
    with dbbase.get_session_factory()() as db:
        from app.db.models import ChatSession

        p = lessons.summary_payload(db, pack, db.get(ChatSession, sid))
    assert p["code_passed"] == p["code_total"] == 3


# ---------------------------------------------------------------- 代码追踪题的运行校验（quiz.verify_hook）
TRACE_PROGRAM = (
    "#include <stdio.h>\n#include <stdlib.h>\n"
    "typedef struct N{char d; struct N *l,*r;}N;\n"
    "N *b(void){int c=getchar(); if(c==EOF||c=='\\n'||c=='#') return NULL; N *t=malloc(sizeof(N)); t->d=(char)c; t->l=b(); t->r=b(); return t;}\n"
    "void f(N *t){ if(t){ printf(\"%c \", t->d); f(t->l); f(t->r);} }\n"
    "int main(void){ f(b()); return 0; }\n"
)


def test_verify_hook_installed_at_import():
    # conftest 默认把钩子关掉；codelab 模块导入时装的是 _trace_hook
    assert quiz.verify_hook is None
    quiz.set_verify_hook(codelab._trace_hook)
    try:
        assert quiz.verify_hook is codelab._trace_hook
    finally:
        quiz.set_verify_hook(None)


@needs_gcc
def test_verify_trace_item_runs_program():
    item = {"id": "t1", "type": "fill", "verify": "run", "stdin": "ABD##E##C#F##\n", "normalize": "seq",
            "code": {"lang": "c", "text": TRACE_PROGRAM}, "answers": ["A,B,D,E,C,F", "ABDECF"]}
    assert codelab.verify_trace_item(item) == ["A,B,D,E,C,F", "ABDECF"]          # 原答案对：保留多种写法
    assert codelab.verify_trace_item({**item, "answers": ["DBEACF"]}) == ["A B D E C F"]  # 原答案错：以运行结果为准
    assert codelab.verify_trace_item({**item, "code": {"lang": "c", "text": "int main( {"}}) is None  # 跑不通：丢题
    # 只是片段（没有 main）：没法跑，原样保留
    snippet = {**item, "code": {"lang": "c", "text": "void f(BiTree T){ if(T){ f(T->lchild); } }"}}
    assert codelab.verify_trace_item(snippet) == ["A,B,D,E,C,F", "ABDECF"]

    # 练习生成器里经 quiz._verify 走线程池
    quiz.set_verify_hook(codelab._trace_hook)
    try:
        out = asyncio.run(quiz._verify({**item, "answers": ["X"]}))
        assert out["answers"] == ["A B D E C F"] and out["derive"] is None
    finally:
        quiz.set_verify_hook(None)
