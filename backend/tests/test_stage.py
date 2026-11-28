"""舞台动画（课堂版 §A）：剧本 schema 校验、规则匹配、确定性剧本的最终状态、模型写剧本（假模型）、产物契约、编排器接入、JS 对拍。"""

from __future__ import annotations

import asyncio
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from app.agent import generators
from app.agent import stage_scripts as ss
from app.agent.generators import base as gbase
from app.agent.generators import stage_demo as sd
from app.ds import tree as ds
from app.packs.loader import get_active_pack

ROOT = Path(__file__).resolve().parents[2]
STAGE_MD = ROOT / "backend" / "app" / "agent" / "templates" / "generators" / "stage.md"


def _events(resp):
    return [json.loads(line[6:]) for line in resp.text.splitlines() if line.startswith("data: ")]


def _final(script: dict) -> dict:
    return ss.simulate(script)[-1]["scenes"]


def _examples() -> list[str]:
    return re.findall(r"```json\n(.*?)\n```", STAGE_MD.read_text(encoding="utf-8"), re.S)


def _ctx():
    pack = get_active_pack()
    return generators.GenContext(pack=pack, profile=pack.profile(), topic=None)


MINI = {
    "title": "小剧本",
    "scene": [{"id": "T", "kind": "tree", "tree": "AB##C##"}, {"id": "S", "kind": "stack"}, {"id": "N", "kind": "note"}],
    "steps": [{"say": "进入 A", "ops": [{"op": "focus", "target": "T.A"}, {"op": "push", "target": "S", "value": "A"}]},
              {"say": "访问 B", "ops": [{"op": "focus", "target": "T.B", "style": "visited"}, {"op": "edge", "target": "T.B-A"},
                                       {"op": "note", "target": "N", "text": "好"}]}],
}


# ---------------------------------------------------------------- schema 与模拟
def test_validate_and_simulate_minimal():
    sc = ss.validate(MINI)
    assert sc["intro"] == "" and sc["scene"][1]["items"] == []
    s1, s2 = ss.simulate(sc)
    assert s1["scenes"]["T"]["cur"] == ["A"] and s1["scenes"]["S"]["items"] == ["A"]
    # current 只在本步有效；visited 保留；边按 双亲-孩子 规范化
    assert s2["scenes"]["T"]["cur"] == [] and s2["scenes"]["T"]["marks"] == {"B": "visited"}
    assert s2["scenes"]["T"]["ecur"] == ["A-B"] and s2["scenes"]["N"]["text"] == "好"


def test_validate_accepts_json_text_with_fence_and_numbers():
    raw = "好的：\n```json\n" + json.dumps({**MINI, "scene": [{"id": "A", "kind": "array", "items": [1, 2, 3], "index_from": 1}],
                                            "steps": [{"say": "改", "ops": [{"op": "set", "target": "A[3]", "value": 9},
                                                                             {"op": "label", "target": "A.1", "text": "首"}]}]}) + "\n```"
    sc = ss.validate(raw)
    last = _final(sc)["A"]
    assert last["items"] == ["1", "2", "9"] and last["labels"] == {"0": "首"}


@pytest.mark.parametrize("patch, needle", [
    ({"scene": [{"id": "T", "kind": "tree", "tree": "AB##"}]}, "扩展先序串"),
    ({"scene": [{"id": "T", "kind": "tree", "tree": "AA###"}]}, "重名"),
    ({"scene": [{"id": "T", "kind": "tree", "tree": "A##"}, {"id": "T", "kind": "stack"}]}, "id 重复"),
    ({"scene": [{"id": "1x", "kind": "stack"}]}, "场景 id"),
    ({"steps": [{"say": "", "ops": []}]}, "say"),
    ({"steps": [{"say": "x", "ops": [{"op": "focus", "target": "T.Z"}]}]}, "没有结点「Z」"),
    ({"steps": [{"say": "x", "ops": [{"op": "pop", "target": "S"}]}]}, "已经空了"),
    ({"steps": [{"say": "x", "ops": [{"op": "edge", "target": "T.B-C"}]}]}, "没有边"),
    ({"steps": [{"say": "x", "ops": [{"op": "focus", "target": "T.A", "style": "red"}]}]}, "style"),
    ({"steps": [{"say": "x", "ops": [{"op": "fly", "target": "T.A"}]}]}, "op"),
    ({"steps": [{"say": "x", "ops": [{"op": "push", "target": "NOPE", "value": "1"}]}]}, "NOPE"),
    ({"steps": [{"say": "x"}] * 61}, "steps"),
    ({"scene": []}, "scene"),
])
def test_validate_rejects(patch, needle):
    with pytest.raises(ss.ScriptError) as e:
        ss.validate({**MINI, **patch})
    assert needle in str(e.value)


def test_errors_carry_step_number():
    bad = {**MINI, "steps": MINI["steps"] + [{"say": "y", "ops": [{"op": "pop", "target": "S"}, {"op": "pop", "target": "S"}]}]}
    with pytest.raises(ss.ScriptError, match="第 3 步第 2 个操作"):
        ss.validate(bad)


def test_tree_set_drops_marks_and_pointers_of_removed_nodes():
    sc = ss.validate({"title": "t", "scene": [{"id": "T", "kind": "tree", "tree": "AB##C##"}],
                      "steps": [{"say": "a", "ops": [{"op": "focus", "target": "T.C", "style": "done"}, {"op": "pointer", "name": "p", "target": "T.C"},
                                                     {"op": "label", "target": "T.B", "text": "左"}]},
                                {"say": "b", "ops": [{"op": "tree_set", "target": "T", "tree": "AB###"}]}]})
    last = ss.simulate(sc)[-1]
    assert last["scenes"]["T"]["marks"] == {} and last["scenes"]["T"]["labels"] == {"B": "左"} and last["pointers"] == {}


def test_parse_tree_general_and_binary():
    g = ss.parse_tree(" (A(B(E,F),C,D(G))) ")
    assert not g.binary and g.norm == "A(B(E,F),C,D(G))" and g.tree_degree() == 3 and g.depth() == 3
    assert g.leaves() == ["E", "F", "C", "G"]
    b = ss.parse_tree("ABD##E##C#F##")
    assert b.binary and b.kids["C"] == [None, "F"] and b.depth() == 3
    assert ss.parse_tree("#").root is None and ss.parse_tree("A").norm == "A"
    for bad in ["A(B,", "A(B))", "A(B,B)", "AB#", ""]:
        with pytest.raises(ss.ScriptError):
            ss.parse_tree(bad)


def test_prompt_examples_are_valid_scripts():
    blocks = _examples()
    assert len(blocks) == 2
    first = ss.validate(blocks[0])
    assert _final(first)["OUT"]["items"] == ds.traverse(ds.parse_preorder("AB#D##C##"), "post")
    assert len(first["steps"]) <= 25
    ss.validate(blocks[1])


# ---------------------------------------------------------------- 规则匹配
@pytest.mark.parametrize("text, kind", [
    ("画一棵 8 个结点的树，把根、叶子、每个结点的度和层次标出来", "tree_terms"),
    ("演示二叉树的五种基本形态", "binary_shapes"),
    ("后序遍历", "traverse"),
    ("演示一下中序遍历 ABD##E##C#F##", "traverse"),
    ("层次遍历这棵树", "level_order"),
    ("按先序次序建立二叉链表", "build_preorder"),
    ("二叉树的顺序存储是怎么放的", "seq_storage"),
    ("一棵深度为 4 的满二叉树有几个结点", "props_count"),
    ("二叉树的性质", "props_count"),
    ("树的基本术语", "tree_terms"),
    ("结点的度和叶子", "tree_terms"),
])
def test_match_request_kinds(text, kind):
    m = ss.match_request(text)
    assert m is not None and m[0] == kind
    ss.build(*m)   # 匹配出来的参数都能直接建剧本


@pytest.mark.parametrize("text", ["换一棵更深的", "求二叉树的深度", "讲讲哈夫曼编码", "", "演示快速排序"])
def test_match_request_none(text):
    assert ss.match_request(text) is None


def test_match_request_params():
    assert ss.match_request("后序遍历 AB#D##C##") == ("traverse", {"tree": "AB#D##C##", "order": "post"})
    assert ss.match_request("一棵深度为 3 的满二叉树") == ("props_count", {"k": 3})
    kind, p = ss.match_request("画一棵 8 个结点的树，把根、叶子、度和层次标出来")
    sh = ss.parse_tree(p["tree"])
    assert kind == "tree_terms" and len(sh.nodes) == 8 and not sh.binary
    kind, p = ss.match_request("画一棵八个结点的二叉树，标出每个结点的度")
    assert kind == "tree_terms" and ss.parse_tree(p["tree"]).binary and len(ss.parse_tree(p["tree"]).nodes) == 8
    # 显式的树优先于话里找到的；order 只在原话是遍历请求时才用（order=level 走层次遍历）
    assert ss.match_request("遍历一下", tree="AB##C##", order="level") == ("level_order", {"tree": "AB##C##"})
    assert ss.match_request("遍历这棵树", order="post") == ("traverse", {"tree": None, "order": "post"})
    assert ss.match_request("中序遍历", order="post")[1]["order"] == "in"        # 原话说了次序，以原话为准
    assert ss.match_request("演示一下", order="in") is None                      # 原话不是遍历请求：order 不起作用
    with pytest.raises(ss.ScriptError):                                         # 直接调 match_request 才会抛；生成器会先清洗
        ss.match_request("先序遍历", tree="AB#")


TERMS_TEXT = "画一棵 8 个结点的树，把根、叶子、每个结点的度和层次标出来"


@pytest.mark.parametrize("order", ["pre", "in", "post", "level"])
def test_terms_intent_beats_model_order(order):
    """真实模型试跑的问题 1：模型给术语请求附带了 order / tree，不能把它变成遍历。"""
    kind, p = ss.match_request(TERMS_TEXT, order=order)
    assert kind == "tree_terms" and len(ss.parse_tree(p["tree"]).nodes) == 8
    kind, p = ss.match_request(TERMS_TEXT, tree="ABD##E##C#F##", order=order)
    assert (kind, p) == ("tree_terms", {"tree": "ABD##E##C#F##"})
    art = asyncio.run(generators.get("create_stage_demo").run({"request": TERMS_TEXT, "order": order}, _ctx()))
    assert art.meta["stage_kind"] == "tree_terms" and "术语" in art.title and "遍历" not in art.title


@pytest.mark.parametrize("text", [
    "演示一下：一棵二叉树只有左孩子链，退化成单链表时中序遍历是什么样的，顺便比较它和满二叉树的深度",
    "比较先序和后序遍历的区别",
    "先序遍历这棵树，再把每个结点的度标出来",
])
def test_compound_requests_go_to_model(text):
    assert ss.match_request(text) is None and ss.match_request(text, order="in") is None


def test_request_kinds_absorb():
    assert ss.request_kinds("按先序次序建立二叉链表") == ["build_preorder"]
    assert ss.request_kinds("层次遍历") == ["level_order"]
    assert ss.request_kinds("一棵深度为 4 的满二叉树有几个结点") == ["props_count"]
    assert ss.request_kinds(TERMS_TEXT) == ["tree_terms"]


def test_generated_trees_are_deterministic_and_bounded():
    for n in range(1, 21):
        t = ss.gen_binary(n)
        r = ds.parse_preorder(t)
        assert ds.count_nodes(r) == n and ds.depth(r) <= 5 and t == ss.gen_binary(n)
        g = ss.parse_tree(ss.gen_general(n))
        assert len(g.nodes) == n


# ---------------------------------------------------------------- 确定性剧本：最终状态与 ds/tree.py 一致
@pytest.mark.parametrize("tree", ["ABD##E##C#F##", "ABC##DE#G##F###", "A#B#C#D##", "A##", ss.gen_binary(20, max_depth=6)])
@pytest.mark.parametrize("order", ["pre", "in", "post"])
def test_traverse_script(tree, order):
    sc = ss.build("traverse", {"tree": tree, "order": order})
    last = _final(sc)
    assert last["OUT"]["items"] == ds.traverse(ds.parse_preorder(tree), order)
    assert last["S"]["items"] == [] and len(sc["steps"]) <= ss.MAX_STEPS
    assert set(last["T"]["marks"]) == set(ds.traverse(ds.parse_preorder(tree), "pre"))
    assert sc["scene"][3]["kind"] == "code" and any(op["op"] == "line" for st in sc["steps"] for op in st["ops"])


def test_level_and_build_scripts():
    sc = ss.build("level_order", {"tree": "ABD##E##C#F##"})
    assert _final(sc)["OUT"]["items"] == list("ABCDEF") and _final(sc)["Q"]["items"] == []
    sc = ss.build("build_preorder", {})
    last = _final(sc)
    assert last["T"]["tree"] == ss.BOOK_BUILD and last["S"]["items"] == []
    # 建树过程中树是一步步长出来的（tree_set），结点数单调不减
    sizes = [len(ss.parse_tree(s["scenes"]["T"]["tree"]).nodes) for s in ss.simulate(sc)]
    assert sizes == sorted(sizes) and sizes[-1] == 7
    assert ss.partial_preorder("AB") == "AB###" and ss.partial_preorder("AB##C") == "AB##C##"


def test_terms_shapes_storage_props():
    sc = ss.build("tree_terms", {})
    last = _final(sc)
    assert last["T"]["labels"]["A"] == "第 1 层" and last["T"]["labels"]["M"] == "第 4 层"
    assert "树的度 3" in last["N"]["text"] and "深度 4" in last["N"]["text"] and "叶子 7 个" in last["N"]["text"]
    assert ss.build("binary_shapes")["steps"][0]["say"].startswith("(a) 空二叉树")
    assert _final(ss.build("binary_shapes"))["SH"]["items"][-1] == "(e) 左右都有"
    last = _final(ss.build("seq_storage", {"tree": "ABD##E##C#F##"}))
    assert last["BT"]["items"] == ["A", "B", "C", "D", "E", "#", "F"]
    with pytest.raises(ss.ScriptError, match="太深"):
        ss.build("seq_storage", {"tree": "A#B#C#D#E#F##"})
    last = _final(ss.build("props_count", {"k": 4}))
    assert last["CNT"]["items"] == ["1", "2", "4", "8"] and last["SUM"]["items"][-1] == "15"
    assert "n0 = n2 + 1" in last["N"]["text"]
    with pytest.raises(ss.ScriptError):
        ss.build("props_count", {"k": 9})
    with pytest.raises(ss.ScriptError):
        ss.build("nope")


# ---------------------------------------------------------------- 生成器：规则路径与产物契约
def test_registered_first_in_animation_modality():
    pack = get_active_pack()
    names = [g.name for g in generators.generators_for(pack.profile()) if g.modality == "animation"]
    assert names[:2] == ["create_stage_demo", "create_algo_demo"] and names[-1] == "create_animation"
    gen = generators.get("create_stage_demo")
    spec = gen.tool_spec()
    assert spec["parameters"]["required"] == ["request"] and set(spec["parameters"]["properties"]) >= {"request", "tree", "order", "context"}


def test_rule_path_artifact_contract(monkeypatch):
    async def boom(**kw):  # 规则路径不许调模型
        raise AssertionError("不该调模型")

    monkeypatch.setattr("app.agent.generators.stage_demo.llm.generate_text", boom)
    gen = generators.get("create_stage_demo")
    args = {"request": "后序遍历 AB#D##C##", "topic_id": "traversal-recursive"}
    assert gen.estimate_seconds(args) == 1
    art = asyncio.run(gen.run(args, _ctx()))
    meta = art.meta
    assert meta["generator"] == "create_stage_demo" and meta["modality"] == "animation" and meta["source"] == "rule"
    assert meta["stage_kind"] == "traverse" and meta["topic_id"] == "traversal-recursive"
    html = art.html
    assert html.startswith("<!DOCTYPE html>") and "__CONFIG__" not in html and "__THEME__" not in html and "__SCRIPTS__" not in html
    assert "https://" not in html and "http://" not in html.replace("http://www.w3.org/2000/svg", "")
    assert "ST.run" in html and "WIDGET_PROGRESS" in html and "demo_done" in html and "--accent" in html
    cfg = gbase.widget_config(html)
    assert cfg["source"] == "rule" and cfg["kind"] == "traverse" and cfg["topicId"] == "traversal-recursive"
    assert cfg["script"]["scene"][0]["tree"] == "AB#D##C##" and cfg["title"] == art.title
    brief = meta["brief"]
    assert len(brief) <= gbase.BRIEF_LIMIT and "后序序列 = D B C A" in brief and "后序 DBCA" in brief
    assert gbase.brief_of(art.to_dict()) == brief and gbase.artifact_modality(art.to_dict()) == "animation"
    # 没有私有字段：公开版与完整版一致
    assert gbase.public_artifact(art.to_dict()) == art.to_dict() and art.data is None


def test_bad_explicit_tree_is_dropped_on_rule_path(monkeypatch):
    """模型给的树串不合法：丢掉它照常走规则（用默认树），不调模型、不抛。"""
    async def boom(**kw):
        raise AssertionError("不该调模型")

    monkeypatch.setattr("app.agent.generators.stage_demo.llm.generate_text", boom)
    gen = generators.get("create_stage_demo")
    args = {"request": "先序遍历", "tree": "AB#", "order": "zigzag"}
    clean, warns = sd.clean_args(args)
    assert "tree" not in clean and "order" not in clean and len(warns) == 2 and "不合法" in warns[0]
    assert gen.estimate_seconds(args) == 1
    art = asyncio.run(gen.run(args, _ctx()))
    assert art.meta["source"] == "rule" and art.meta["stage_kind"] == "traverse"
    assert gbase.widget_config(art.html)["script"]["scene"][0]["tree"] == ss.BOOK_TREE


LEFT_CHAIN = "演示一下：一棵二叉树只有左孩子链，退化成单链表时中序遍历是什么样的，顺便比较它和满二叉树的深度"


def test_bad_tree_on_unmatched_request_goes_to_model_with_warning(monkeypatch):
    """真实模型试跑的问题 2：tree 的 # 多了 + 规则匹配不到 → 不抛，走模型写剧本，提示里带上"树串不合法"的原因。"""
    calls = []

    async def fake_generate(**kw):
        calls.append(kw)
        return _examples()[0]

    monkeypatch.setattr("app.agent.generators.stage_demo.llm.generate_text", fake_generate)
    gen = generators.get("create_stage_demo")
    args = {"request": LEFT_CHAIN, "tree": "ABCDEFG############", "order": "in"}
    assert gen.estimate_seconds(args) is None
    art = asyncio.run(gen.run(args, _ctx()))
    assert art.meta["source"] == "model" and len(calls) == 1
    inp = calls[0]["input"]
    assert "ABCDEFG############" in inp and "不合法" in inp and "多余字符" in inp and "n+1 个 #" in inp
    assert "## 指定的树" not in inp   # 非法的树不当成"指定的树"给模型


def test_rule_build_failure_falls_back_to_model(monkeypatch):
    """规则命中但这个演示做不了（顺序存储要深度 ≤ 5）：改由模型写，原因带进提示。"""
    calls = []

    async def fake_generate(**kw):
        calls.append(kw)
        return _examples()[1]

    monkeypatch.setattr("app.agent.generators.stage_demo.llm.generate_text", fake_generate)
    art = asyncio.run(generators.get("create_stage_demo").run({"request": "顺序存储", "tree": "A#B#C#D#E#F##"}, _ctx()))
    assert art.meta["source"] == "model" and "太深" in calls[0]["input"]


def test_model_path_failure_still_raises(monkeypatch):
    async def junk(**kw):
        return "不是 JSON"

    monkeypatch.setattr("app.agent.generators.stage_demo.llm.generate_text", junk)
    with pytest.raises(ss.ScriptError, match="两次"):
        asyncio.run(generators.get("create_stage_demo").run({"request": LEFT_CHAIN, "tree": "AB#"}, _ctx()))


def test_tree_param_description_explains_format():
    desc = generators.get("create_stage_demo").tool_spec()["parameters"]["properties"]["tree"]["description"]
    assert "扩展先序串" in desc and "n+1 个 #" in desc and "AB#D##C##" in desc


# ---------------------------------------------------------------- 模型路径（假模型）
def test_model_path_writes_script(monkeypatch):
    calls = []

    async def fake_generate(**kw):
        calls.append(kw)
        return "```json\n" + _examples()[1] + "\n```"

    monkeypatch.setattr("app.agent.generators.stage_demo.llm.generate_text", fake_generate)
    gen = generators.get("create_stage_demo")
    args = {"request": "演示顺序栈的入栈出栈", "context": "老师：栈是后进先出的"}
    assert gen.estimate_seconds(args) is None   # → settings [expected_seconds] animation
    art = asyncio.run(gen.run(args, _ctx()))
    assert len(calls) == 1 and calls[0]["model"] == "gpt-6.2-astra" and calls[0]["reasoning_effort"] == "low"
    assert "舞台动画剧本" in calls[0]["instructions"] and "演示顺序栈" in calls[0]["input"] and "后进先出" in calls[0]["input"]
    assert art.meta["source"] == "model" and art.meta["stage_kind"] is None and art.title == "顺序栈的入栈与出栈"
    assert "出栈序列 = c" in art.meta["brief"]


def test_model_path_retries_once_then_fails(monkeypatch):
    replies = iter(["不是 JSON", _examples()[1]])
    calls = []

    async def fake_generate(**kw):
        calls.append(kw)
        return next(replies)

    monkeypatch.setattr("app.agent.generators.stage_demo.llm.generate_text", fake_generate)
    gen = generators.get("create_stage_demo")
    art = asyncio.run(gen.run({"request": "演示顺序栈"}, _ctx()))
    assert art.meta["source"] == "model" and len(calls) == 2
    assert "没通过校验" in calls[1]["input"] and "没有找到 JSON" in calls[1]["input"]

    bad = json.dumps({**MINI, "steps": [{"say": "x", "ops": [{"op": "pop", "target": "S"}]}]})
    calls.clear()

    async def always_bad(**kw):
        calls.append(kw)
        return bad

    monkeypatch.setattr("app.agent.generators.stage_demo.llm.generate_text", always_bad)
    with pytest.raises(ss.ScriptError, match="两次"):
        asyncio.run(gen.run({"request": "演示顺序栈"}, _ctx()))
    assert len(calls) == 2


# ---------------------------------------------------------------- 编排器：自由提问里模型调 create_stage_demo
def test_orchestrator_tool_call_stage(client, monkeypatch):
    s = client.post("/api/sessions", json={}).json()

    async def fake_stream(**kw):
        if kw.get("previous_response_id"):
            yield {"type": "done", "text": "", "usage": None, "response_id": "r2"}
            return
        names = [t["name"] for t in kw["tools"]]
        assert names.index("create_stage_demo") < names.index("create_algo_demo")
        yield {"type": "tool_call", "call_id": "c1", "name": "create_stage_demo",
               "arguments": json.dumps({"request": "演示二叉树的五种基本形态"})}
        yield {"type": "done", "text": "", "usage": None, "response_id": "r1"}

    async def no_rag(*a, **k):
        return []

    monkeypatch.setattr("app.agent.orchestrator.llm.stream_text", fake_stream)
    monkeypatch.setattr("app.agent.orchestrator.retriever.retrieve", no_rag)
    evs = _events(client.post("/api/chat", json={"session_id": s["id"], "text": "演示二叉树的五种基本形态"}))
    st = next(e for e in evs if e["type"] == "status" and e["text"])
    assert st["modality"] == "animation" and st["expected_seconds"] == 1
    art = next(e for e in evs if e["type"] == "artifact")["artifact"]
    assert art["meta"]["generator"] == "create_stage_demo" and art["meta"]["stage_kind"] == "binary_shapes"
    assert art["title"] == "二叉树的五种基本形态"


# ---------------------------------------------------------------- JS 解释器与 Python 对拍
@pytest.mark.skipif(shutil.which("node") is None, reason="没有 node")
def test_js_core_matches_python():
    env = {**__import__("os").environ, "PY": sys.executable}
    r = subprocess.run(["node", str(ROOT / "tools" / "stage_check.mjs")], capture_output=True, text=True, encoding="utf-8",
                       env=env, timeout=180)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "全部一致" in r.stdout
