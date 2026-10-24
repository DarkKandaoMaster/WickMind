// 算法演示追踪器对拍：在 node 里加载 algoviz/*.js（不需要 DOM），对一批输入跑出最终结果，
// 与 backend/app/ds/tree.py 的结果逐一比较；同时检查每一步的结构（代码行号在范围内、有解说、当前结点存在）。
// 全部一致退出 0，否则打印差异并退出 1。
//
//   node tools/algoviz_check.mjs            （Python 默认用 myenv，可用环境变量 PY 覆盖）
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const JS_DIR = path.join(ROOT, "backend", "app", "agent", "templates", "generators", "algoviz");
const PY = process.env.PY || "D:/Programs/DevEnvironments/Anaconda/anaconda3/envs/myenv/python.exe";

// ---------------------------------------------------------------- 加载追踪器
const ctx = { console };
vm.createContext(ctx);
// 顺序：_core.js → 其它公共件（_sort.js / _graph.js）→ 各追踪器；_render.js 要 DOM，不加载
const rank = (f) => (f === "_core.js" ? 0 : f.startsWith("_") ? 1 : 2);
const files = fs.readdirSync(JS_DIR).filter((f) => f.endsWith(".js") && f !== "_render.js").sort((a, b) => rank(a) - rank(b) || a.localeCompare(b));
for (const f of files) vm.runInContext(fs.readFileSync(path.join(JS_DIR, f), "utf8"), ctx, { filename: f });
const AV = vm.runInContext("AV", ctx);

// ---------------------------------------------------------------- 用例
const TREES = ["ABD##E##C#F##", "ABC##DE#G##F###", "A#B#C#D##", "ABDH##I##E##CF##G##", "A##", "AB##C##"];
const WEIGHTS = [[5, 29, 7, 8, 14, 23, 3, 11], [7, 5, 2, 4], [3, 12, 7, 4, 2, 8, 11], [1, 1, 1, 1], [2, 3], [9, 9, 9, 3, 3, 1, 20, 6, 6, 2, 8, 5]];
const cases = [];
for (const t of TREES) {
  for (const order of ["pre", "in", "post"]) cases.push({ algo: "traverse", params: { order, tree: t } });
  cases.push({ algo: "inorder_stack", params: { tree: t } });
  cases.push({ algo: "level_order", params: { tree: t } });
  cases.push({ algo: "build_preorder", params: { tree: t } });
  for (const metric of ["depth", "count", "leaves", "copy"]) cases.push({ algo: "tree_metrics", params: { metric, tree: t } });
  cases.push({ algo: "seq_storage", params: { tree: t } });
  cases.push({ algo: "inorder_thread", params: { tree: t } });
}
for (const w of WEIGHTS) {
  cases.push({ algo: "huffman_build", params: { weights: w } });
  cases.push({ algo: "huffman_code", params: { weights: w } });
  cases.push({ algo: "huffman_code", params: { weights: w, symbols: w.map((_, i) => String.fromCharCode(97 + i)) } });
}
for (const [pre, ino] of [["ABDECF", "DBEACF"], ["ABCDEFGHI", "BCAEDGHFI"], ["A", "A"], ["ABC", "CBA"]]) {
  cases.push({ algo: "rebuild_pre_in", params: { pre, in: ino } });
}
// ---- 第 8 章 排序：{}（教材例子）+ 若干组；相同关键字检查稳定性（order）
const SORTS = ["insertion_sort", "binary_insertion_sort", "shell_sort", "bubble_sort", "quick_sort", "selection_sort", "heap_sort", "merge_sort", "radix_sort"];
const ARRS = [[49, 38, 65, 97, 76, 13, 27, 49], [5, 4, 3, 2, 1], [1, 2, 3, 4, 5, 6], [7, 7, 7, 1], [2, 1],
  [33, 12, 99, 12, 5, 61, 48, 70, 5, 23, 88, 1, 47, 56, 12, 9]];
for (const a of SORTS) {
  cases.push({ algo: a, params: {} });
  for (const arr of ARRS) cases.push({ algo: a, params: { arr } });
}
cases.push({ algo: "shell_sort", params: { arr: [49, 38, 65, 97, 76, 13, 27, 49, 55, 4], gaps: [5, 3, 1] } });
cases.push({ algo: "shell_sort", params: { arr: "9 8 7 6 5 4 3 2 1", gaps: "4, 2, 1" } });
cases.push({ algo: "radix_sort", params: { arr: [0, 999, 100, 10, 1, 505, 55, 5] } });
cases.push({ algo: "radix_sort", params: { arr: "9, 3, 7, 3" } });
cases.push({ algo: "quick_sort", params: { arr: "49，38、65 97" } });
// ---- 第 6 章 图：{}（教材例图）+ 自定义（非连通、有向、字符串写法、整数顶点、等权、环、不可达）
const UG = [
  { vertices: ["A", "B", "C", "D", "E"], edges: [["A", "B"], ["A", "C"], ["B", "D"], ["C", "D"], ["D", "E"]], start: "C" },
  { edges: "v1-v2, v2-v3, v4-v5, v1-v3", start: "v2" },                                   // 不连通，顶点自动编号
  { n: 6, edges: [[1, 2], [1, 3], [2, 4], [3, 5], [5, 6], [4, 6]], directed: true },        // 有向，整数写顶点
  { vertices: "a b c d e f g", edges: "a-b, a-c, a-d, b-e, c-f, d-g, e-f, f-g", directed: "无向" },
];
for (const a of ["graph_dfs", "graph_bfs"]) {
  cases.push({ algo: a, params: {} }, { algo: a, params: { start: "v3" } });
  for (const g of UG) cases.push({ algo: a, params: g });
}
const WG = [
  { vertices: ["A", "B", "C", "D"], edges: [["A", "B", 1], ["B", "C", 1], ["C", "D", 1], ["D", "A", 1], ["A", "C", 1]] },   // 全部等权
  { edges: "v1-v2 4, v1-v3 2, v2-v3 5, v2-v4 10, v3-v5 3, v4-v5 4, v4-v6 11", start: "v4" },
  { n: 7, edges: [[1, 2, 7], [1, 4, 5], [2, 3, 8], [2, 4, 9], [2, 5, 7], [3, 5, 5], [4, 5, 15], [4, 6, 6], [5, 6, 8], [5, 7, 9], [6, 7, 11]] },
];
for (const a of ["prim", "kruskal"]) {
  cases.push({ algo: a, params: {} });
  for (const g of WG) cases.push({ algo: a, params: g });
}
cases.push({ algo: "prim", params: { start: "v4" } });
cases.push({ algo: "dijkstra", params: {} }, { algo: "dijkstra", params: { start: "v1" } });
for (const g of WG) cases.push({ algo: "dijkstra", params: { ...g, directed: false } });
cases.push({ algo: "dijkstra", params: { vertices: "s a b c t", edges: "s→a 10, s→b 5, b→a 3, a→c 1, b→c 9, b→t 2, c→t 4, t→c 6", directed: true, start: "s" } });
cases.push({ algo: "topo_sort", params: {} });
for (const g of [
  { edges: "v1→v2, v1→v3, v2→v4, v3→v4, v4→v5" },
  { vertices: ["c1", "c2", "c3", "c4", "c5", "c6", "c7", "c8", "c9"], edges: [["c1", "c2"], ["c1", "c3"], ["c1", "c4"], ["c2", "c3"], ["c3", "c5"], ["c4", "c5"], ["c3", "c7"], ["c5", "c7"], ["c9", "c6"], ["c6", "c8"]] },
  { edges: "A→B, B→C, C→A, C→D" },                       // 有环
  { n: 5, edges: [[1, 2], [3, 4]] },                       // 有孤立顶点
]) cases.push({ algo: "topo_sort", params: g });
// 非法输入必须被 JS 端 normalize 拒绝
const BAD = [
  { algo: "traverse", params: { order: "in", tree: "AB#" } },
  { algo: "traverse", params: { order: "in", tree: "A###" } },
  { algo: "traverse", params: { order: "xx", tree: "A##" } },
  { algo: "huffman_build", params: { weights: [5] } },
  { algo: "huffman_build", params: { weights: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13] } },
  { algo: "huffman_build", params: { weights: [3, 0] } },
  { algo: "huffman_code", params: { weights: [3, 4], symbols: ["a"] } },
  { algo: "seq_storage", params: { tree: "A#B#C#D#E#F##" } },
  { algo: "rebuild_pre_in", params: { pre: "ABC", in: "ACD" } },
  { algo: "rebuild_pre_in", params: { pre: "ABC", in: "CAB" } },
  { algo: "inorder_thread", params: { tree: "ABCDEFGHIJKLMNOP" + "#".repeat(17) } },
  { algo: "insertion_sort", params: { arr: [5] } },
  { algo: "bubble_sort", params: { arr: [1, 100] } },
  { algo: "quick_sort", params: { arr: [3, 0] } },
  { algo: "heap_sort", params: { arr: "3 x 4" } },
  { algo: "merge_sort", params: { arr: Array.from({ length: 17 }, (_, i) => i + 1) } },
  { algo: "selection_sort", params: { arr: [3, -1] } },
  { algo: "radix_sort", params: { arr: [1000, 2] } },
  { algo: "shell_sort", params: { arr: [5, 4, 3], gaps: [3, 1] } },
  { algo: "shell_sort", params: { arr: [5, 4, 3, 2, 1], gaps: [2, 3, 1] } },
  { algo: "shell_sort", params: { arr: [5, 4, 3, 2, 1], gaps: [3, 2] } },
  { algo: "graph_dfs", params: { edges: "v1-v1" } },
  { algo: "graph_dfs", params: { edges: "v1-v2, v2-v1" } },
  { algo: "graph_dfs", params: { edges: "v1-v2", start: "v9" } },
  { algo: "graph_bfs", params: { vertices: "A B", edges: "A-C" } },
  { algo: "graph_bfs", params: { n: 11, edges: [[1, 2]] } },
  { algo: "graph_bfs", params: { edges: "A-B", directed: "maybe" } },
  { algo: "prim", params: { edges: "v1-v2 3, v3-v4 2" } },          // 不连通
  { algo: "prim", params: { edges: "v1-v2, v2-v3 2" } },            // 缺权值
  { algo: "kruskal", params: { edges: "v1-v2 1000" } },
  { algo: "kruskal", params: { edges: "v1-v2 3", directed: true } },
  { algo: "dijkstra", params: { edges: "v1-v2 0" } },
  { algo: "topo_sort", params: { edges: "v1-v2", directed: false } },
  { algo: "topo_sort", params: { vertices: "A A", edges: "A-B" } },
  { algo: "topo_sort", params: { edges: "A-B-C-D" } },
];

// ---------------------------------------------------------------- 跑 JS
const errors = [];
const jsOut = [];
const normed = [];
const runnable = cases.filter((c) => AV.tracers[c.algo]);
for (const c of runnable) {
  const t = AV.tracers[c.algo];
  let p, out, code;
  try {
    p = t.normalize(c.params);
    code = t.code(p);
    out = t.run(p);
  } catch (e) {
    errors.push(`${c.algo} ${JSON.stringify(c.params)} 抛错：${e.message}`);
    jsOut.push(null);
    normed.push(null);
    continue;
  }
  normed.push(p);
  out.steps.forEach((s, i) => {
    const where = `${c.algo} ${JSON.stringify(c.params)} 第 ${i + 1} 步`;
    if (s.main && s.main.type === "array") {
      for (const row of s.main.rows || []) if (!Array.isArray(row.cells) || !row.cells.length) errors.push(`${where}：数组行为空`);
    }
    if (s.main && s.main.type === "graph") {
      const nV = s.main.g.names.length, nE = s.main.g.edges.length;
      for (const k of Object.keys(s.main.node || {})) if (!(+k >= 0 && +k < nV)) errors.push(`${where}：顶点下标 ${k} 越界`);
      for (const k of Object.keys(s.main.edge || {})) if (!(+k >= 0 && +k < nE)) errors.push(`${where}：边下标 ${k} 越界`);
    }
    if (!(s.line >= 1 && s.line <= code.length)) errors.push(`${where}：代码行号 ${s.line} 越界（共 ${code.length} 行）`);
    if (!s.say || typeof s.say !== "string") errors.push(`${where}：没有解说`);
    const roots = (s.tree && s.tree.roots) || [];
    if (s.tree && s.tree.current && !AV.find(roots, s.tree.current)) errors.push(`${where}：当前结点 ${s.tree.current} 不在树里`);
  });
  if (out.steps.length < 2) errors.push(`${c.algo} ${JSON.stringify(c.params)}：步骤太少`);
  jsOut.push(out.result);
}
for (const b of BAD) {
  const t = AV.tracers[b.algo];
  if (!t) continue;
  try { t.normalize(b.params); errors.push(`${b.algo} ${JSON.stringify(b.params)} 应被拒绝却通过了`); } catch { /* 正确 */ }
}

// ---------------------------------------------------------------- Python 结果
const pyCode = String.raw`
import json, sys
sys.path.insert(0, sys.argv[1])
from app.ds import tree as ds
from app.ds import sorting, graph
from app.agent.generators import algo_demo as ad
SORT_ALGOS, GRAPH_ALGOS = ad.SORT_ALGOS, ad.GRAPH_ALGOS
cases = json.loads(sys.stdin.read())
out = []
for c in cases:
    a, p = c["algo"], c["params"]
    if a in ("traverse", "inorder_stack", "level_order"):
        order = p.get("order", "in") if a == "traverse" else ("in" if a == "inorder_stack" else "level")
        out.append({"seq": ds.traverse(ds.parse_preorder(p["tree"]), order)})
    elif a == "build_preorder":
        out.append({"pre": ds.to_preorder(ds.parse_preorder(p["tree"]))})
    elif a == "tree_metrics":
        r = ds.parse_preorder(p["tree"])
        m = p["metric"]
        out.append({"pre": ds.to_preorder(r)} if m == "copy" else {"value": {"depth": ds.depth, "count": ds.count_nodes, "leaves": ds.count_leaves}[m](r)})
    elif a == "seq_storage":
        out.append({"slots": ds.seq_storage(ds.parse_preorder(p["tree"]))})
    elif a == "huffman_build":
        b = ds.huffman_build(p["weights"])
        out.append({"ht": b["ht"], "wpl": b["wpl"]})
    elif a == "huffman_code":
        out.append({"codes": ds.huffman_codes(p["weights"], p.get("symbols"))})
    elif a == "inorder_thread":
        r = ds.parse_preorder(p["tree"])
        seq = ds.traverse(r, "in")
        res, stack = {}, [r]
        while stack:
            n = stack.pop()
            k = seq.index(n.data)
            res[n.data] = [None if n.left else (seq[k - 1] if k > 0 else "Thrt"), None if n.right else (seq[k + 1] if k + 1 < len(seq) else "Thrt")]
            stack += [c for c in (n.left, n.right) if c]
        out.append({"threads": res})
    elif a in SORT_ALGOS or a in GRAPH_ALGOS:
        np = c["normed"]
        if np is None:
            out.append(None)
            continue
        try:
            pn = ad.normalize(a, c["params"])
        except Exception as e:  # noqa: BLE001
            pn = {"error": str(e)}
        res = sorting.run(a, np) if a in SORT_ALGOS else graph.run(a, np)
        res["normalized"] = pn
        out.append(res)
    elif a == "rebuild_pre_in":
        r = ds.rebuild_pre_in(p["pre"], p["in"])
        out.append({"pre": ds.to_preorder(r), "post": "".join(ds.traverse(r, "post"))})
    else:
        out.append(None)
print(json.dumps(out, ensure_ascii=False))
`;
const py = spawnSync(PY, ["-c", pyCode, path.join(ROOT, "backend")], { input: JSON.stringify(runnable.map((c, i) => ({ ...c, normed: normed[i] }))), encoding: "utf8", env: { ...process.env, PYTHONIOENCODING: "utf-8" } });
if (py.status !== 0) {
  console.error("Python 对拍失败：", py.stderr || py.error);
  process.exit(1);
}
const pyOut = JSON.parse(py.stdout);

// 对象按键排序后再比（JS 与 Python 字典的键顺序可能不同）
const canon = (x) => JSON.stringify(x, (k, v) => (v && typeof v === "object" && !Array.isArray(v) ? Object.fromEntries(Object.keys(v).sort().map((kk) => [kk, v[kk]])) : v));
runnable.forEach((c, i) => {
  const a = jsOut[i], b = pyOut[i];
  if (a === null) return;
  if (b === null) { errors.push(`${c.algo}：Python 侧没有对应结果`); return; }
  if (b.normalized !== undefined) {
    if (canon(b.normalized) !== canon(normed[i])) errors.push(`${c.algo} ${JSON.stringify(c.params)} 的参数规整 JS / Python 不一致：
  JS ${JSON.stringify(normed[i])}
  PY ${JSON.stringify(b.normalized)}`);
    delete b.normalized;
  }
  for (const k of Object.keys(b)) {
    if (k === "digits" || k === "stable") continue;   // Python 多给的说明字段
    if (canon(a[k]) !== canon(b[k])) errors.push(`${c.algo} ${JSON.stringify(c.params)} 的 ${k} 不一致：\n  JS ${JSON.stringify(a[k])}\n  PY ${JSON.stringify(b[k])}`);
  }
});

// 第 6、8 章的非法输入：Python 端（algo_demo.normalize）也必须拒绝
const pyBad = String.raw`
import json, sys
sys.path.insert(0, sys.argv[1])
from app.agent.generators import algo_demo as ad
out = []
for c in json.loads(sys.stdin.read()):
    try:
        ad.normalize(c["algo"], c["params"])
        out.append(False)
    except ValueError:
        out.append(True)
print(json.dumps(out))
`;
const newBad = BAD.filter((b) => !["traverse", "huffman_build", "huffman_code", "seq_storage", "rebuild_pre_in", "inorder_thread"].includes(b.algo));
const pb = spawnSync(PY, ["-c", pyBad, path.join(ROOT, "backend")], { input: JSON.stringify(newBad), encoding: "utf8", env: { ...process.env, PYTHONIOENCODING: "utf-8" } });
if (pb.status !== 0) { console.error("Python 非法输入检查失败：", pb.stderr); process.exit(1); }
JSON.parse(pb.stdout).forEach((ok, i) => { if (!ok) errors.push(`Python normalize 应拒绝却通过了：${newBad[i].algo} ${JSON.stringify(newBad[i].params)}`); });

const algos = [...new Set(runnable.map((c) => c.algo))];
const skipped = [...new Set(cases.filter((c) => !AV.tracers[c.algo]).map((c) => c.algo))];
console.log(`追踪器 ${Object.keys(AV.tracers).length} 个（${Object.keys(AV.tracers).join("、")}）`);
console.log(`对拍用例 ${runnable.length} 个，覆盖 ${algos.length} 个算法；非法输入 ${BAD.length} 个${skipped.length ? `；没有追踪器、跳过：${skipped.join("、")}` : ""}`);
if (errors.length) {
  console.error(`不一致 / 错误 ${errors.length} 处：`);
  errors.slice(0, 40).forEach((e) => console.error(" - " + e));
  process.exit(1);
}
console.log("全部一致");
