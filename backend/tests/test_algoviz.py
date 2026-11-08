"""算法演示（P1-5）：ds/tree.py 的确定性算法、create_algo_demo 生成器、上课时默认演示直出、demo_done 步骤判定、JS 对拍。"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from app.agent.generators import algo_demo as ad
from app.agent.generators import base as gbase
from app.agent.generators import get as get_generator
from app.db import base as dbbase
from app.db.models import LearnerEvent
from app.ds import tree as ds

ROOT = Path(__file__).resolve().parents[2]
PID = "undergrad"
DEMO_TOPIC = "traversal-recursive"   # mini-ds：五步全有，demos = traverse 中序 ABD##E##C#F##
BOOK_TREE = "ABD##E##C#F##"
BOOK_WEIGHTS = [5, 29, 7, 8, 14, 23, 3, 11]   # 教材例 5.2


def _events(resp):
    return [json.loads(line[len("data: "):]) for line in resp.text.splitlines() if line.startswith("data: ")]


# ---------------------------------------------------------------- ds/tree.py
def test_parse_and_traverse_book_example():
    root = ds.parse_preorder(BOOK_TREE)
    assert "".join(ds.traverse(root, "pre")) == "ABDECF"
    assert "".join(ds.traverse(root, "in")) == "DBEACF"
    assert "".join(ds.traverse(root, "post")) == "DEBFCA"
    assert "".join(ds.traverse(root, "level")) == "ABCDEF"
    assert ds.to_preorder(root) == BOOK_TREE
    assert (ds.depth(root), ds.count_nodes(root), ds.count_leaves(root)) == (3, 6, 3)
    # 空格忽略；教材图 5.10(b) 的输入串
    r2 = ds.parse_preorder("ABC## DE#G## F###")
    assert "".join(ds.traverse(r2, "pre")) == "ABCDEGF" and "".join(ds.traverse(r2, "in")) == "CBEGDFA"
    assert ds.parse_preorder("#") is None and ds.to_preorder(None) == "#"


@pytest.mark.parametrize("bad", ["", "AB#", "A##B", "ABD##E##C#F###"])
def test_parse_preorder_rejects_bad(bad):
    with pytest.raises(ValueError):
        ds.parse_preorder(bad)


def test_traverse_unknown_order():
    with pytest.raises(ValueError):
        ds.traverse(ds.parse_preorder("A##"), "zigzag")


def test_rebuild_pre_in():
    root = ds.rebuild_pre_in("ABDECF", "DBEACF")
    assert ds.to_preorder(root) == BOOK_TREE
    assert ds.rebuild_pre_in("", "") is None
    for pre, ino in [("ABC", "AB"), ("AAB", "ABA"), ("ABC", "ABD"), ("ABC", "CAB")]:
        with pytest.raises(ValueError):
            ds.rebuild_pre_in(pre, ino)


def test_huffman_matches_book_table_5_2():
    b = ds.huffman_build(BOOK_WEIGHTS)
    assert b["wpl"] == 271 and ds.huffman_wpl(BOOK_WEIGHTS) == 271
    assert len(b["ht"]) == 15
    # 教材表 5.2(b) HT 终态（ht[k-1] = 第 k 行：weight, parent, lchild, rchild）
    assert b["ht"] == [
        [5, 9, 0, 0], [29, 14, 0, 0], [7, 10, 0, 0], [8, 10, 0, 0], [14, 12, 0, 0], [23, 13, 0, 0], [3, 9, 0, 0],
        [11, 11, 0, 0], [8, 11, 7, 1], [15, 12, 3, 4], [19, 13, 9, 8], [29, 14, 5, 10], [42, 15, 11, 6],
        [58, 15, 2, 12], [100, 0, 13, 14],
    ]
    assert b["steps"][0] == {"i": 9, "s1": 7, "s2": 1, "weight": 8}
    # 权值相同（新结点 8 与叶子 8）时取下标小的叶子 4 作 s1
    assert b["steps"][1] == {"i": 10, "s1": 3, "s2": 4, "weight": 15}


def test_huffman_codes_book_example():
    codes = ds.huffman_codes(BOOK_WEIGHTS, list("abcdefgh"))
    assert codes == {"a": "0001", "b": "10", "c": "1110", "d": "1111", "e": "110", "f": "01", "g": "0000", "h": "001"}
    assert sum(w * len(codes[s]) for w, s in zip(BOOK_WEIGHTS, "abcdefgh")) == 271
    # 前缀编码
    vals = list(codes.values())
    assert not any(a != b and b.startswith(a) for a in vals for b in vals)
    assert ds.huffman_codes([1, 2]) == {"1": "0", "2": "1"}
    for bad in ([5], [3, 0], [3, -1]):
        with pytest.raises(ValueError):
            ds.huffman_build(bad)
    with pytest.raises(ValueError):
        ds.huffman_codes([1, 2, 3], ["a", "b"])


def test_seq_storage():
    assert ds.seq_storage(ds.parse_preorder(BOOK_TREE)) == [None, "A", "B", "C", "D", "E", None, "F"]
    assert ds.seq_storage(ds.parse_preorder("A#B##")) == [None, "A", None, "B"]
    assert ds.seq_storage(None) == [None]


# ---------------------------------------------------------------- 生成器
REQUIRED = ["traverse", "inorder_stack", "level_order", "build_preorder", "tree_metrics", "seq_storage", "huffman_build", "huffman_code"]


def test_required_tracers_available_and_registered():
    assert set(REQUIRED) <= set(ad.available_algos())
    gen = get_generator("create_algo_demo")
    assert gen is not None and gen.modality == "animation" and gen.expected_seconds == 1
    spec = gen.tool_spec()
    assert set(spec["parameters"]["properties"]["algo"]["enum"]) == set(ad.available_algos())
    assert gbase.GENERATOR_MODALITY["create_algo_demo"] == "animation"


@pytest.mark.parametrize(
    "algo,params",
    [
        ("traverse", {"order": "xx", "tree": BOOK_TREE}),
        ("traverse", {"order": "in", "tree": "AB#"}),
        ("traverse", {"order": "in", "tree": "A,B"}),
        ("traverse", {"order": "in", "tree": "#"}),
        ("traverse", {"order": "in", "tree": "ABCDEFGHIJKLMNOPQRSTU" + "#" * 22}),
        ("seq_storage", {"tree": "A#B#C#D#E#F##"}),          # 深 6 > 5
        ("huffman_build", {"weights": [5]}),
        ("huffman_build", {"weights": list(range(1, 14))}),
        ("huffman_build", {"weights": [3, 0]}),
        ("huffman_build", {"weights": [3, "x"]}),
        ("huffman_code", {"weights": [3, 4], "symbols": ["a"]}),
        ("tree_metrics", {"tree": BOOK_TREE, "metric": "width"}),
        ("nope", {}),
    ],
)
def test_normalize_rejects(algo, params):
    with pytest.raises(ValueError):
        ad.normalize(algo, params)


def test_normalize_defaults_and_strings():
    assert ad.normalize("traverse", {"tree": " ABD##E## C#F## "}) == {"order": "in", "tree": BOOK_TREE}
    assert ad.normalize("huffman_build", {"weights": "5, 29，7 8"}) == {"weights": [5, 29, 7, 8]}
    assert ad.normalize("huffman_code", {"weights": [1, 2], "symbols": "x y"}) == {"weights": [1, 2], "symbols": ["x", "y"]}
    assert ad.normalize("tree_metrics", {"tree": "A##"}) == {"metric": "depth", "tree": "A##"}


def test_generator_renders_self_contained_html():
    import asyncio

    from app.agent.generators.base import GenContext
    from app.packs.loader import get_active_pack

    pack = get_active_pack()
    profile = pack.profile(PID)
    gen = get_generator("create_algo_demo")
    ctx = GenContext(pack=pack, profile=profile, topic=pack.topic(DEMO_TOPIC))
    art = asyncio.run(gen.run({"topic_id": DEMO_TOPIC, "algo": "huffman_code", "params": json.dumps({"weights": BOOK_WEIGHTS, "symbols": list("abcdefgh")}),
                         "intro": "例 5.3 的 8 个字符"}, ctx))
    html = art.html
    assert art.kind == "html" and art.title == "根据哈夫曼树求哈夫曼编码"
    assert art.meta["generator"] == "create_algo_demo" and art.meta["topic_id"] == DEMO_TOPIC and art.meta["algo"] == "huffman_code"
    # 占位符都替换掉了；脚本全部内联，没有外链资源
    for ph in ("__CONFIG__", "__THEME__", "__SCRIPTS__", "__TITLE__"):
        assert ph not in html
    assert "src=" not in html and "http://" not in html.replace("http://www.w3.org/2000/svg", "") and "https://" not in html
    assert "AV.tracers.huffman_code" in html and "AV.tracers.traverse" not in html  # 只内联本算法的追踪器
    cfg = gbase.widget_config(html)
    assert cfg["algo"] == "huffman_code" and cfg["params"]["weights"] == BOOK_WEIGHTS and cfg["topicId"] == DEMO_TOPIC
    assert cfg["intro"] == "例 5.3 的 8 个字符"
    # 主题色来自 profile（ocean），模板里不写死颜色
    assert gbase.THEME_COLORS["ocean"]["primary"] in html
    brief = art.meta["brief"]
    assert "WPL = 271" in brief and "a=0001" in brief and "f=01" in brief and len(brief) <= gbase.BRIEF_LIMIT
    # 老产物没有 brief 时 brief_of 按 widget-config 现算
    assert "a=0001" in gbase.brief_of({"kind": "html", "title": "x", "html": html, "meta": {"generator": "create_algo_demo"}})


def test_brief_has_traversal_results():
    cfg = ad.build_config("traverse", {"order": "post", "tree": BOOK_TREE})
    b = ad.build_brief(cfg)
    assert cfg["title"] == "后序遍历的递归算法"
    assert "后序序列 D E B F C A" in b and "中序 DBEACF" in b


# ---------------------------------------------------------------- 上课：默认演示直出 + demo_done
@pytest.fixture
def scripted_llm(monkeypatch):
    calls: list[dict] = []

    async def _fake(**kw):
        calls.append(kw)
        yield {"type": "delta", "text": "好的。"}
        yield {"type": "done", "text": "好的。", "usage": {"input": 1, "output": 1}, "response_id": "r1"}

    monkeypatch.setattr("app.agent.orchestrator.llm.stream_text", _fake)

    async def no_rag(*a, **k):
        return []

    monkeypatch.setattr("app.agent.orchestrator.retriever.retrieve", no_rag)
    return calls


def _to_demo_step(client):
    s = client.post("/api/sessions", json={"profile_id": PID, "topic_id": DEMO_TOPIC}).json()
    evs = _events(client.post("/api/chat", json={"session_id": s["id"], "text": None}))  # 开场 = 预习讲解
    lesson = [e for e in evs if e["type"] == "lesson"][-1]
    assert lesson["current"]["kind"] == "animation"
    return s["id"]


def test_demo_step_outputs_default_demo_without_model_tools(client, scripted_llm):
    sid = _to_demo_step(client)
    evs = _events(client.post("/api/chat", json={"session_id": sid, "text": "继续"}))
    types = [e["type"] for e in evs]
    assert types == ["status", "artifact", "status", "delta", "lesson", "done"]
    st = evs[0]
    assert st["modality"] == "animation" and st["expected_seconds"] == 1 and st["text"]
    art = evs[1]["artifact"]
    assert art["meta"]["generator"] == "create_algo_demo" and art["meta"]["auto"] is True
    assert art["meta"]["modality"] == "animation" and art["meta"]["topic_id"] == DEMO_TOPIC
    assert art["meta"]["params"] == {"order": "in", "tree": BOOK_TREE} and art["title"] == "中序遍历的递归算法"
    assert evs[2]["text"] == ""
    # 模型这一轮只说话：不给工具，最后一条输入是系统补的说明（含 brief 与"引出下一步"）
    call = scripted_llm[-1]
    assert call["tools"] is None
    note = call["input"][-1]["content"]
    assert note.startswith("【系统消息") and "不要调用任何工具" in note and "引出下一步「练习」" in note
    assert "中序遍历的递归算法" in note
    lesson = evs[-2]
    assert [x["state"] for x in lesson["steps"]] == ["done", "done", "current", "todo", "todo"]
    # 产物进了消息，会话详情里能看到
    detail = client.get(f"/api/sessions/{sid}").json()
    assert any(a["meta"].get("algo") == "traverse" for m in detail["messages"] for a in (m.get("artifacts") or []))


def test_demo_step_question_goes_to_model_with_demo_tool(client, scripted_llm):
    sid = _to_demo_step(client)
    evs = _events(client.post("/api/chat", json={"session_id": sid, "text": "为什么中序是左根右？"}))
    assert "artifact" not in [e["type"] for e in evs]
    names = [t["name"] for t in scripted_llm[-1]["tools"]]
    assert names == ["create_stage_demo", "create_algo_demo", "create_animation"]   # 舞台动画优先（课堂版 §A）
    assert [e for e in evs if e["type"] == "lesson"][-1]["current"]["kind"] == "animation"


def test_demo_done_event_completes_animation_step(client, scripted_llm):
    sid = _to_demo_step(client)
    r = client.post("/api/learner/events", json={
        "session_id": sid, "kind": "demo_done", "topic_id": DEMO_TOPIC,
        "payload": {"widget": "algoviz", "artifact_id": "nope", "algo": "traverse", "steps": 27},
    }).json()
    assert r["ok"] and r["lesson"]["current"]["kind"] == "game"
    # 只记录、不改掌握度
    assert r["mastery"] is None or r["mastery"].get("after") in (None, 0, 0.0)
    with dbbase.get_session_factory()() as db:
        ev = db.query(LearnerEvent).filter(LearnerEvent.session_id == sid, LearnerEvent.kind == "demo_done").one()
        assert ev.topic_id == DEMO_TOPIC and "mastery_after" not in (ev.payload or {})


def test_no_default_demo_for_topic_without_demos(client, scripted_llm):
    from app.agent import orchestrator
    from app.packs.loader import get_active_pack

    pack = get_active_pack()
    assert orchestrator.default_demo(pack, "binary-search") is None
    assert orchestrator.default_demo(pack, DEMO_TOPIC) == {"algo": "traverse", "params": {"order": "in", "tree": BOOK_TREE}, "title": None}


# ---------------------------------------------------------------- JS 追踪器与 Python 对拍
@pytest.mark.skipif(shutil.which("node") is None, reason="没有 node")
def test_js_tracers_match_python():
    import sys

    env = {**__import__("os").environ, "PY": sys.executable}
    r = subprocess.run(["node", str(ROOT / "tools" / "algoviz_check.mjs")], capture_output=True, text=True, encoding="utf-8", env=env, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "全部一致" in r.stdout


# ---------------------------------------------------------------- P2-7：第 8 章排序、第 6 章图
from app.ds import graph as dgraph  # noqa: E402
from app.ds import sorting as dsort  # noqa: E402

SORT_ALGOS = ["insertion_sort", "binary_insertion_sort", "shell_sort", "bubble_sort", "quick_sort", "selection_sort",
              "heap_sort", "merge_sort", "radix_sort"]
GRAPH_ALGOS = ["graph_dfs", "graph_bfs", "prim", "kruskal", "dijkstra", "topo_sort"]


def test_new_tracers_registered_with_lib():
    algos = set(ad.available_algos())
    assert set(SORT_ALGOS) | set(GRAPH_ALGOS) <= algos
    assert ad.SORT_ALGOS == SORT_ALGOS and ad.GRAPH_ALGOS == GRAPH_ALGOS
    for a in SORT_ALGOS + GRAPH_ALGOS:
        lib = ad.ALGOS[a]["lib"]
        html = ad.render_html(ad.build_config(a, {}))
        assert f"AV.tracers.{a} " in html or f"AV.tracers.{a}=" in html.replace(" ", "")
        assert ("AV.S = {}" in html) == (lib == "_sort") and ("AV.G = {}" in html) == (lib == "_graph")
        assert "__CONFIG__" not in html and "https://" not in html


def test_sorting_matches_book_figures():
    B = dsort.DEFAULTS
    # 图 8.2 希尔排序（增量 5、3、1）
    assert dsort.shell_sort(B["shell_sort"], [5, 3, 1])["passes"][:2] == [
        [13, 27, 49, 55, 4, 49, 38, 65, 97, 76], [13, 4, 49, 38, 27, 49, 55, 65, 97, 76]]
    # 图 8.3 冒泡：第六趟没有交换就结束
    assert len(dsort.bubble_sort(B["bubble_sort"])["passes"]) == 6
    # 图 8.4 快速排序第一趟：{27 38 13} 49 {76 97 65 49*}
    q = dsort.quick_sort(B["quick_sort"])
    assert q["passes"][0] == [27, 38, 13, 49, 76, 97, 65, 49] and q["pivots"][0] == 4
    # 图 8.6 简单选择：第一趟 (13) 38 65 97 49* 49 27 76，而且不稳定（49* 跑到 49 前面）
    sel = dsort.selection_sort(B["selection_sort"])
    assert sel["passes"][0] == [13, 38, 65, 97, 49, 49, 27, 76] and sel["order"][3:5] == [4, 0]
    # 图 8.11 建初堆：97 76 65 49* 49 13 27 38
    h = dsort.heap_sort(B["heap_sort"])
    assert h["passes"][0] == [97, 76, 65, 49, 49, 13, 27, 38] and h["order"][:1] == [5]
    # 图 8.15 链式基数排序三趟收集
    assert dsort.radix_sort(B["radix_sort"])["passes"] == [
        [930, 63, 83, 184, 505, 278, 8, 109, 589, 269], [505, 8, 109, 930, 63, 269, 278, 83, 184, 589],
        [8, 63, 83, 109, 184, 269, 278, 505, 589, 930]]
    # 稳定的排序：49 仍在 49* 前面
    for a in ("insertion_sort", "binary_insertion_sort", "bubble_sort", "merge_sort"):
        r = dsort.SORTS[a](dsort.BOOK)
        assert r["result"] == sorted(dsort.BOOK) and r["order"].index(0) < r["order"].index(7), a
    assert dsort.merge_sort(B["merge_sort"])["merges"][-1] == (1, 4, 7)


@pytest.mark.parametrize("algo", SORT_ALGOS)
def test_sort_brief_has_result_and_passes(algo):
    cfg = ad.build_config(algo, {})
    brief = ad.build_brief(cfg)
    assert cfg["title"] == ad.default_title(algo, cfg["params"])
    assert "排序结果" in brief and "依次为" in brief and len(brief) <= gbase.BRIEF_LIMIT


@pytest.mark.parametrize(
    "algo,params",
    [
        ("insertion_sort", {"arr": [5]}),
        ("bubble_sort", {"arr": [1, 100]}),
        ("quick_sort", {"arr": "3 x"}),
        ("heap_sort", {"arr": list(range(1, 18))}),
        ("radix_sort", {"arr": [1000, 1]}),
        ("shell_sort", {"arr": [5, 4, 3], "gaps": [3, 1]}),
        ("shell_sort", {"arr": [5, 4, 3, 2, 1], "gaps": [2, 3, 1]}),
        ("shell_sort", {"arr": [5, 4, 3, 2, 1], "gaps": [3, 2]}),
        ("graph_dfs", {"edges": "v1-v1"}),
        ("graph_dfs", {"edges": "v1-v2", "start": "v9"}),
        ("graph_bfs", {"n": 11, "edges": [[1, 2]]}),
        ("prim", {"edges": "v1-v2 3, v3-v4 2"}),
        ("prim", {"edges": "v1-v2, v2-v3 2"}),
        ("kruskal", {"edges": "v1-v2 3", "directed": True}),
        ("dijkstra", {"edges": "v1-v2 0"}),
        ("topo_sort", {"edges": "v1-v2", "directed": False}),
    ],
)
def test_new_normalize_rejects(algo, params):
    with pytest.raises(ValueError):
        ad.normalize(algo, params)


def test_sort_and_graph_normalize_defaults():
    assert ad.normalize("insertion_sort", {}) == {"arr": [49, 38, 65, 97, 76, 13, 27, 49]}
    assert ad.normalize("shell_sort", {"arr": "9 8 7 6"}) == {"arr": [9, 8, 7, 6], "gaps": [3, 1]}
    assert ad.normalize("radix_sort", {})["arr"][0] == 278
    g = ad.normalize("graph_bfs", {"edges": "A-B, B-C", "start": "B"})
    assert g == {"vertices": ["A", "B", "C"], "edges": [["A", "B"], ["B", "C"]], "directed": False, "start": "B"}
    g = ad.normalize("topo_sort", {"n": 3, "edges": [[1, 2], [2, 3]]})
    assert g == {"vertices": ["v1", "v2", "v3"], "edges": [["v1", "v2"], ["v2", "v3"]]}
    assert ad.normalize("dijkstra", {})["start"] == "v0" and ad.normalize("dijkstra", {})["directed"] is True


def test_graph_algorithms_match_book():
    P = {a: ad.normalize(a, {}) for a in GRAPH_ALGOS}
    assert dgraph.dfs(P["graph_dfs"])["order"] == ["v1", "v2", "v4", "v8", "v5", "v3", "v6", "v7"]   # 图 6.17(b)
    assert dgraph.bfs(P["graph_bfs"])["order"] == [f"v{i}" for i in range(1, 9)]                       # 图 6.17(c)
    pr = dgraph.prim(P["prim"])                                                                      # 表 6.1
    assert [e[:2] for e in pr["edges"]] == [["v1", "v3"], ["v3", "v6"], ["v6", "v4"], ["v3", "v2"], ["v2", "v5"]] and pr["total"] == 15
    kr = dgraph.kruskal(P["kruskal"])                                                                # 图 6.20
    assert [e[2] for e in kr["edges"]] == [1, 2, 3, 4, 5] and kr["total"] == 15 and kr["rejected"] == [["v1", "v4", 5]]
    dj = dgraph.dijkstra(P["dijkstra"])                                                              # 表 6.4
    assert dj["D"] == [0, None, 10, 50, 30, 60] and dj["path"] == [-1, -1, 0, 4, 0, 3]
    assert dj["order"] == ["v0", "v2", "v4", "v3", "v5"]
    tp = dgraph.topo_sort(P["topo_sort"])                                                            # 图 6.27
    assert tp["order"][:3] == ["v6", "v1", "v4"] and not tp["cycle"]
    assert dgraph.topo_sort(P["topo_sort"], "min")["order"] == ["v1", "v3", "v2", "v6", "v4", "v5"]
    assert dgraph.topo_sort(ad.normalize("topo_sort", {"edges": "A→B, B→C, C→A"}))["cycle"] is True
    brief = ad.build_brief(ad.build_config("dijkstra", {}))
    assert "v5：60，路径 (v0, v4, v3, v5)" in brief and "v1：不可达" in brief


# ---------------------------------------------------------------- P2-7（续）：第 2、3、4、7 章 线性结构与查找
from app.ds import linear as dlin  # noqa: E402

LINEAR_ALGOS = ["linked_list_insert", "linked_list_delete", "seq_stack", "circular_queue", "kmp_next", "kmp_match",
                "bst_insert", "bst_search", "bst_delete", "hash_linear"]


def test_linear_tracers_registered_with_lib():
    assert ad.LINEAR_ALGOS == LINEAR_ALGOS and set(LINEAR_ALGOS) <= set(ad.available_algos())
    for a in LINEAR_ALGOS:
        assert ad.ALGOS[a]["lib"] == "_linear"
        html = ad.render_html(ad.build_config(a, {}))
        assert f"AV.tracers.{a} " in html and "AV.L = {}" in html and "AV.S = {}" not in html and "AV.G = {}" not in html
        assert "__CONFIG__" not in html and "https://" not in html
        brief = ad.build_brief(ad.build_config(a, {}))
        assert "输入：" in brief and "页面：" in brief and len(brief) <= gbase.BRIEF_LIMIT


def test_linear_algorithms_match_book():
    # 算法 2.9 / 2.10
    assert dlin.list_insert(list("abcde"), 3, "x")["result"] == list("abxcde")
    assert dlin.list_insert(list("abcde"), 6, "x")["result"] == list("abcdex")
    assert not dlin.list_insert(list("abcde"), 7, "x")["ok"] and not dlin.list_insert(list("abcde"), 0, "x")["ok"]
    assert dlin.list_delete(list("abcde"), 5)["deleted"] == "e" and not dlin.list_delete(list("abcde"), 6)["ok"]
    # 顺序栈：满了再入栈返回 ERROR；循环队列：图 3.14，少用一个单元
    st = dlin.run("seq_stack", ad.normalize("seq_stack", {}))
    assert st["stack"] == ["1", "2", "4", "5"] and st["results"][7] == "ERROR"
    q = dlin.run("circular_queue", ad.normalize("circular_queue", {}))
    assert q["queue"] == ["J6", "J7", "J8", "J9"] and q["results"][13] == "ERROR" and (q["front"], q["rear"]) == (5, 3)
    # 图 4.10 / 图 4.13；例 4.1
    assert dlin.get_next("abaabcac") == [0, 1, 1, 2, 2, 3, 1, 2]
    assert dlin.get_next("aaaab") == [0, 1, 2, 3, 4] and dlin.get_nextval("aaaab") == [0, 0, 0, 0, 4]
    assert dlin.index_match("abaabaabcde", "abaabc", "bf")["pos"] == 4
    assert dlin.index_match("abaabaabcde", "abaabc", "kmp") == {"pos": 4, "compares": 10}
    assert dlin.index_match("abc", "d", "kmp")["pos"] == 0
    # 图 7.8 / 图 7.5(a) / 图 7.10(c)
    assert dlin.bst_build([45, 24, 53, 45, 12, 24, 90])["inorder"] == [12, 24, 45, 53, 90]
    keys = [45, 12, 53, 3, 37, 100, 24, 61, 90, 78]
    assert dlin.bst_build(keys)["inorder"] == [3, 12, 24, 37, 45, 53, 61, 78, 90, 100]
    assert dlin.bst_search(keys, 100) == {"path": [45, 53, 100], "found": True}
    assert dlin.bst_search(keys, 40) == {"path": [45, 12, 37], "found": False}
    d = dlin.bst_delete([53, 17, 78, 9, 45, 70, 94, 23, 60, 75, 88], 78)
    assert d["case"] == "both" and d["pre"] == [53, 17, 9, 45, 23, 75, 70, 60, 94, 88]
    assert dlin.bst_delete([53, 17, 78, 9, 45, 23, 65, 87], 45)["case"] == "no-right"
    assert dlin.bst_delete([53, 17, 78, 9, 23, 94, 88], 78)["case"] == "no-left"
    assert dlin.bst_delete([53, 17], 53)["pre"] == [17]
    # 例 7.3 / 表 7.4：ASL成功 = 30/12 = 2.5，ASL失败 = 91/13 = 7
    h = dlin.hash_build([19, 14, 23, 1, 68, 20, 84, 27, 55, 11, 10, 79], 16, 13)
    assert h["table"] == [None, 14, 1, 68, 27, 55, 19, 20, 84, 79, 23, 11, 10, None, None, None]
    assert h["succ"] == [30, 12] and h["unsucc"] == [91, 13]
    assert dlin.hash_search(h["table"], 16, 13, 79)["cmps"] == 9 and dlin.hash_search(h["table"], 16, 13, 40)["pos"] == -1
    brief = ad.build_brief(ad.build_config("hash_linear", {"key": 79}))
    assert "30/12 = 2.5" in brief and "91/13 = 7" in brief and "在地址 9 找到" in brief


def test_linear_normalize_defaults():
    assert ad.normalize("linked_list_insert", {}) == {"list": list("abcde"), "i": 3, "e": "x"}
    assert ad.normalize("linked_list_delete", {"list": "p q"}) == {"list": ["p", "q"], "i": 2}
    assert ad.normalize("seq_stack", {"size": "3", "ops": "PUSH a; pop"}) == {"size": 3, "ops": ["push a", "pop"]}
    assert ad.normalize("kmp_match", {"mode": "BF", "nextval": "x"}) == {"text": "abaabaabcde", "pattern": "abaabc", "mode": "bf", "nextval": False}
    assert ad.normalize("hash_linear", {"keys": "1 2 3", "m": 10}) == {"keys": [1, 2, 3], "m": 10, "p": 7}
    assert ad.normalize("bst_search", {}) == {"keys": [45, 12, 53, 3, 37, 100, 24, 61, 90, 78], "key": 100}


@pytest.mark.parametrize(
    "algo,params",
    [
        ("linked_list_insert", {"list": "a b c d e f g h i"}),
        ("linked_list_insert", {"e": "too long"}),
        ("linked_list_delete", {"i": 21}),
        ("seq_stack", {"ops": "push"}),
        ("seq_stack", {"ops": "enq 1"}),
        ("circular_queue", {"size": 2}),
        ("kmp_next", {"pattern": "abcdefghijklm"}),
        ("kmp_match", {"mode": "rk"}),
        ("bst_insert", {"keys": [0, 5]}),
        ("bst_delete", {"key": "x"}),
        ("hash_linear", {"keys": [1, 1]}),
        ("hash_linear", {"keys": [1, 2, 3, 4, 5], "m": 5}),
        ("hash_linear", {"m": 16, "p": 17}),
    ],
)
def test_linear_normalize_rejects(algo, params):
    with pytest.raises(ValueError):
        ad.normalize(algo, params)


def test_real_pack_demos_pass_validation():
    """真课程包里所有 demos 都要能通过参数校验（追踪器存在 + 参数合法）。"""
    from app.config import PACKS_DIR
    from app.packs.loader import load_pack

    pack = load_pack("data-structures", base_dir=PACKS_DIR)
    seen = {}
    for ch in pack.chapters:
        for t in ch.topics:
            for d in t.demos:
                ad.build_config(d.algo, d.params, title=d.title, topic_id=t.id)
                seen.setdefault(t.id, []).append(d.algo)
    assert seen["linked-list"] == ["linked_list_insert", "linked_list_delete"]
    assert seen["seq-stack"] == ["seq_stack"] and seen["circular-queue"] == ["circular_queue"]
    assert seen["string-bf"] == ["kmp_match"] and seen["string-kmp"] == ["kmp_match", "kmp_next", "kmp_next"]
    assert seen["bst"] == ["bst_insert", "bst_search", "bst_search", "bst_delete"] and seen["hash-collision"] == ["hash_linear"]
    assert pack.topic("string-bf").demos[0].params == {"mode": "bf"}


def test_code_label_for_non_book_pack():
    """K12 这类没有 book 的课程包：追踪器代码面板不叫"教材算法"（代码出自数据结构教材）。"""
    cfg = ad.build_config("bubble_sort", {"arr": [3, 1, 2]})
    assert "<span>教材算法</span>" in ad.render_html(cfg)
    cfg["code_label"] = ad.CODE_LABEL_GENERIC
    html = ad.render_html(cfg)
    assert "<span>教材算法</span>" not in html and f"<span>{ad.CODE_LABEL_GENERIC}</span>" in html
