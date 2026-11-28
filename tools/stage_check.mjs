// 舞台动画对拍：Python（backend/app/agent/stage_scripts.py）生成确定性剧本、逐步模拟出每一步的规范状态，并用 app/ds/tree.py
// 独立算出期望结果；node 加载 stage/_core.js 的解释器（不需要 DOM）把同一剧本跑一遍，
// ① 每一步的状态与 Python 模拟逐字段一致；② 最终状态与 ds/tree.py 的结果一致（遍历序列、层序、建好的树、层次 / 度 / 深度、顺序存储、性质计数）。
// 全部一致退出 0，否则打印差异并退出 1。
//
//   node tools/stage_check.mjs            （Python 默认用 myenv，可用环境变量 PY 覆盖）
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { execFileSync, spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const CORE = path.join(ROOT, "backend", "app", "agent", "templates", "generators", "stage", "_core.js");
const PY = process.env.PY || (process.platform === "win32"
  ? path.join(execFileSync("conda.exe", ["info", "--base"], { encoding: "utf8" }).trim(), "envs/myenv/python.exe")
  : "python");

// ---------------------------------------------------------------- Python：剧本 + 逐步状态 + 期望
const PY_CODE = String.raw`
import json, re, sys
from pathlib import Path
from app.agent import stage_scripts as ss
from app.ds import tree as ds

TREES = ["ABD##E##C#F##", "ABC##DE#G##F###", "A#B#C#D##", "ABDH##I##E##CF##G##", "A##", "AB##C##", "AB#D##C##",
         ss.gen_binary(14), ss.gen_binary(16), ss.gen_binary(20, max_depth=6)]
GENERAL = [ss.BOOK_GENERAL, "A(B,C,D)", "A(B(C(D)))"] + [ss.gen_general(n) for n in (1, 2, 4, 8, 12, 16, 20)]

def levels_bin(root):
    out, q = {}, [(root, 1)]
    while q:
        n, lv = q.pop(0)
        out[n.data] = lv
        q += [(c, lv + 1) for c in (n.left, n.right) if c]
    return out

def general_info(s):
    # 独立的小解析器：A(B,C(D)) → {结点: (层次, 度)}
    s = "".join(s.split()); pos = 0; info = {}
    def tree(lv):
        nonlocal pos
        st = pos
        while pos < len(s) and s[pos] not in "(),": pos += 1
        name = s[st:pos]; deg = 0
        if pos < len(s) and s[pos] == "(":
            pos += 1
            while True:
                tree(lv + 1); deg += 1
                c = s[pos]; pos += 1
                if c == ")": break
        info[name] = (lv, deg)
    tree(1)
    return info

cases = []
def add(kind, params, script=None, eq=None, contains=None):
    script = script or ss.build(kind, params)
    cases.append({"name": f"{kind} {json.dumps(params, ensure_ascii=False)}", "script": script, "snaps": ss.simulate(script),
                  "eq": eq or {}, "contains": contains or {}})

for t in TREES:
    root = ds.parse_preorder(t)
    nodes = ds.traverse(root, "pre")
    for o in ("pre", "in", "post"):
        add("traverse", {"tree": t, "order": o}, eq={"OUT.items": ds.traverse(root, o), "S.items": [],
            "T.marks": {n: "visited" for n in sorted(nodes)}, "T.tree": t})
    add("level_order", {"tree": t}, eq={"OUT.items": ds.traverse(root, "level"), "Q.items": []})
    add("build_preorder", {"input": t}, eq={"T.tree": ds.to_preorder(root), "S.items": [],
        "IN.marks": {str(i): "visited" for i in range(len(t))}})
    lv = levels_bin(root)
    add("tree_terms", {"tree": t}, eq={"T.labels": {n: f"第 {lv[n]} 层" for n in sorted(lv)}},
        contains={"N.text": [f"结点 {ds.count_nodes(root)} 个", f"叶子 {ds.count_leaves(root)} 个", f"深度 {ds.depth(root)}"]})
    if ds.depth(root) <= 5:
        arr = ds.seq_storage(root)
        add("seq_storage", {"tree": t}, eq={"BT.items": ["#" if v is None else v for v in arr[1:]],
            "T.labels": {v: str(k) for k, v in enumerate(arr) if v is not None}})
add("build_preorder", {}, eq={"T.tree": ss.BOOK_BUILD, "S.items": []})
for g in GENERAL:
    info = general_info(g)
    deg = max(d for _, d in info.values())
    add("tree_terms", {"tree": g}, eq={"T.labels": {n: f"第 {l} 层" for n, (l, _) in sorted(info.items())},
        "T.marks": {n: "visited" for n, (_, d) in sorted(info.items()) if d == 0}},
        contains={"N.text": [f"结点 {len(info)} 个", f"树的度 {deg}", f"深度 {max(l for l, _ in info.values())}",
                             f"叶子 {sum(d == 0 for _, d in info.values())} 个"]})
add("binary_shapes", {}, eq={"T.tree": "AB##C##", "SH.items": ["(a) 空二叉树", "(b) 仅有根", "(c) 右子树空", "(d) 左子树空", "(e) 左右都有"]})
for k in range(1, 7):
    eq = {"CNT.items": [str(2 ** (i - 1)) for i in range(1, k + 1)], "SUM.items": [str(2 ** i - 1) for i in range(1, k + 1)]}
    if k <= 4:
        full = ss.full_tree(k)
        r = ds.parse_preorder(full)
        assert ds.count_nodes(r) == 2 ** k - 1 and ds.depth(r) == k and ds.count_leaves(r) == 2 ** (k - 1)
        eq["T.tree"] = full
        eq["T.marks"] = {n: "visited" for n in sorted(ds.traverse(r, "pre"))}
    add("props_count", {"k": k}, eq=eq)
# 提示词里给模型看的两个示例剧本：也要能过校验、两边模拟一致
md = (Path("app/agent/templates/generators/stage.md")).read_text(encoding="utf-8")
for i, block in enumerate(re.findall(r"\x60\x60\x60json\n(.*?)\n\x60\x60\x60", md, re.S)):
    sc = ss.validate(block)
    eq = {"OUT.items": ds.traverse(ds.parse_preorder("AB#D##C##"), "post"), "S.items": []} if i == 0 else {"OUT.items": ["c"]}
    add("prompt_example", {"i": i + 1}, script=sc, eq=eq)
# 规则匹配的几句原话
for text in ["画一棵 8 个结点的树，把根、叶子、每个结点的度和层次标出来", "演示二叉树的五种基本形态", "后序遍历 AB#D##C##",
             "层次遍历", "先序建立二叉链表 ABC##DE#G##F###", "二叉树的顺序存储", "深度为 3 的满二叉树最多有几个结点", "树的基本术语"]:
    kind, params = ss.match_request(text)
    add(kind, params)
    cases[-1]["name"] = f"match「{text}」→ {kind}"
sys.stdout.write(json.dumps(cases, ensure_ascii=False))
`;

const py = spawnSync(PY, ["-c", PY_CODE], { cwd: path.join(ROOT, "backend"), encoding: "utf8", maxBuffer: 256 * 1024 * 1024,
  env: { ...process.env, PYTHONIOENCODING: "utf-8" } });
if (py.status !== 0) {
  console.error("Python 生成用例失败：\n" + py.stderr);
  process.exit(1);
}
const cases = JSON.parse(py.stdout);

// ---------------------------------------------------------------- node：加载解释器
const ctx = { console };
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(CORE, "utf8"), ctx, { filename: "_core.js" });
const ST = vm.runInContext("ST", ctx);

function stable(v) {
  if (Array.isArray(v)) return "[" + v.map(stable).join(",") + "]";
  if (v && typeof v === "object") return "{" + Object.keys(v).sort().map((k) => JSON.stringify(k) + ":" + stable(v[k])).join(",") + "}";
  return JSON.stringify(v);
}
function pick(snap, p) {
  const [sid, field] = p.split(".");
  return snap.scenes[sid] ? snap.scenes[sid][field] : undefined;
}

let bad = 0, stepsTotal = 0;
for (const c of cases) {
  const errs = [];
  const r = JSON.parse(JSON.stringify(ST.run(c.script)));   // 跨 vm 上下文的对象转成本地对象
  if (r.error) errs.push("JS 解释器报错：" + r.error);
  if (r.steps.length !== c.snaps.length) errs.push(`步数不同：JS ${r.steps.length}，Python ${c.snaps.length}`);
  for (let i = 0; i < Math.min(r.steps.length, c.snaps.length); i++) {
    if (stable(r.steps[i]) !== stable(c.snaps[i])) {
      errs.push(`第 ${i + 1} 步状态不同：\n    JS ${stable(r.steps[i])}\n    PY ${stable(c.snaps[i])}`);
      break;
    }
  }
  const last = r.steps[r.steps.length - 1];
  if (last) {
    for (const [p, want] of Object.entries(c.eq)) {
      const got = pick(last, p);
      if (stable(got) !== stable(want)) errs.push(`最终 ${p}：得到 ${stable(got)}，期望 ${stable(want)}`);
    }
    for (const [p, subs] of Object.entries(c.contains)) {
      const got = String(pick(last, p) ?? "");
      for (const s of subs) if (!got.includes(s)) errs.push(`最终 ${p}「${got}」里没有「${s}」`);
    }
  }
  // 结构：每步有 say、步数 1～60、渲染需要的树都能解析
  if (!(c.script.steps.length >= 1 && c.script.steps.length <= 60)) errs.push(`步数 ${c.script.steps.length} 不在 1～60`);
  c.script.steps.forEach((s, i) => { if (!s.say || !s.say.trim()) errs.push(`第 ${i + 1} 步没有 say`); });
  r.steps.forEach((s) => Object.values(s.scenes).forEach((x) => { if (x.kind === "tree") ST.layout(ST.parseTree(x.tree)); }));
  stepsTotal += r.steps.length;
  if (errs.length) {
    bad++;
    console.log(`✗ ${c.name}\n  ` + errs.join("\n  "));
  }
}
if (bad) {
  console.log(`\n${bad} / ${cases.length} 组不一致`);
  process.exit(1);
}
console.log(`全部一致：${cases.length} 组剧本、${stepsTotal} 步，JS 解释器与 Python 模拟逐步一致，最终状态与 ds/tree.py 一致`);
