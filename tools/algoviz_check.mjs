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
const files = fs.readdirSync(JS_DIR).filter((f) => f.endsWith(".js") && f !== "_render.js").sort((a, b) => (a === "_core.js" ? -1 : b === "_core.js" ? 1 : a.localeCompare(b)));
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
];

// ---------------------------------------------------------------- 跑 JS
const errors = [];
const jsOut = [];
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
    continue;
  }
  out.steps.forEach((s, i) => {
    const where = `${c.algo} ${JSON.stringify(c.params)} 第 ${i + 1} 步`;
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
    elif a == "rebuild_pre_in":
        r = ds.rebuild_pre_in(p["pre"], p["in"])
        out.append({"pre": ds.to_preorder(r), "post": "".join(ds.traverse(r, "post"))})
    else:
        out.append(None)
print(json.dumps(out, ensure_ascii=False))
`;
const py = spawnSync(PY, ["-c", pyCode, path.join(ROOT, "backend")], { input: JSON.stringify(runnable), encoding: "utf8", env: { ...process.env, PYTHONIOENCODING: "utf-8" } });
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
  for (const k of Object.keys(b)) {
    if (canon(a[k]) !== canon(b[k])) errors.push(`${c.algo} ${JSON.stringify(c.params)} 的 ${k} 不一致：\n  JS ${JSON.stringify(a[k])}\n  PY ${JSON.stringify(b[k])}`);
  }
});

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
