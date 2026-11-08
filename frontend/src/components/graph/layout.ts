// 知识图谱的分层布局（纯函数，不依赖 React / DOM；只用 type 导入，node 可以直接跑断言）。
//
// 做法是简化的 Sugiyama：
// 1. 分层 assignLayers：节点都带 layer 且每条边都满足 layer(from) < layer(to) 时用后端的（压成连续的 0,1,2…）；
//    否则按边做最长路径分层（没有先修的在第 0 层；遇到环当作根）。
// 2. 长边拆成虚拟点：跨 k 层的边在中间每层放一个虚拟点，排序和走线都经过它，长边不会压在卡片上。
// 3. 层内排序：第 0 层按模块首次出现的顺序聚簇；之后上下来回做重心（barycenter）扫描，
//    同一模块的真节点作为一组按"组重心"排、组内再按各自重心排（模块不被拆散），虚拟点各自单独成组；
//    每趟扫描后数一次交叉，留交叉最少的那次。
// 4. 坐标：列 x = pad + layer × (卡宽 + 列距)；列内自上而下堆叠（模块切换处多留 moduleGap），各列垂直居中。
// 5. 走线：卡片右边中点 → 虚拟点（列内水平直线）→ 下一列卡片左边中点，列间用水平切线的三次贝塞尔；
//    同一张卡进出多条边时端口在卡高中间一段上按对侧 y 排开。
//
// visibleSubgraph()：只看一部分节点（如"只看本册"）时，被滤掉的中间节点沿先修链接到可见祖先，边标 indirect。

export interface LayoutInputNode {
  id: string;
  module: string;
  layer?: number | null;
}

export interface LayoutEdge {
  from: string;
  to: string;
  /** 经过被隐藏的中间节点连上的（只看本册时） */
  indirect?: boolean;
}

export interface LayoutOptions {
  cardW: number;
  cardH: number;
  /** 列距（卡片之间的水平空隙） */
  gapX: number;
  /** 列内上下空隙 */
  gapY: number;
  /** 模块切换处额外留的空隙 */
  moduleGap: number;
  /** 虚拟点占的高度 */
  dummyH: number;
  /** 四周留白 */
  pad: number;
  /** 上下扫描趟数（一趟 = 向下一次 + 向上一次） */
  sweeps?: number;
}

export interface PlacedNode {
  id: string;
  layer: number;
  /** 列内序号（只算真节点） */
  order: number;
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface RoutedEdge {
  from: string;
  to: string;
  indirect: boolean;
  /** SVG path 的 d */
  d: string;
  /** 依次经过的点（起点、各虚拟点左右、终点） */
  points: [number, number][];
}

export interface GraphLayout {
  nodes: Record<string, PlacedNode>;
  edges: RoutedEdge[];
  width: number;
  height: number;
  /** 每列的真节点 id（自上而下） */
  columns: string[][];
  /** 最终排序下相邻两层之间的边交叉数（含虚拟点段） */
  crossings: number;
}

export const DEFAULT_LAYOUT: LayoutOptions = {
  cardW: 168,
  cardH: 68,
  gapX: 56,
  gapY: 12,
  moduleGap: 14,
  dummyH: 10,
  pad: 24,
  sweeps: 6,
};

// ---------------------------------------------------------------- 分层

/** 每个节点的层号（0 起，连续）。只看 nodes 里有的边。 */
export function assignLayers(nodes: LayoutInputNode[], edges: LayoutEdge[]): Record<string, number> {
  const ids = new Set(nodes.map((n) => n.id));
  const es = edges.filter((e) => ids.has(e.from) && ids.has(e.to) && e.from !== e.to);
  const given = nodes.every((n) => typeof n.layer === "number" && Number.isFinite(n.layer) && n.layer >= 0);
  if (given) {
    const raw: Record<string, number> = {};
    for (const n of nodes) raw[n.id] = n.layer as number;
    if (es.every((e) => raw[e.from] < raw[e.to])) return denseRank(raw);
  }
  // 最长路径分层
  const preds: Record<string, string[]> = {};
  for (const n of nodes) preds[n.id] = [];
  for (const e of es) preds[e.to].push(e.from);
  const layer: Record<string, number> = {};
  const visit = (id: string, stack: Set<string>): number => {
    if (id in layer) return layer[id];
    if (stack.has(id)) return -1; // 环：这条先修不算
    stack.add(id);
    let v = 0;
    for (const p of preds[id]) {
      const lp = visit(p, stack);
      if (lp >= 0) v = Math.max(v, lp + 1);
    }
    stack.delete(id);
    layer[id] = v;
    return v;
  };
  for (const n of nodes) visit(n.id, new Set());
  return denseRank(layer);
}

function denseRank(raw: Record<string, number>): Record<string, number> {
  const vals = [...new Set(Object.values(raw))].sort((a, b) => a - b);
  const rank = new Map(vals.map((v, i) => [v, i]));
  const out: Record<string, number> = {};
  for (const [k, v] of Object.entries(raw)) out[k] = rank.get(v) ?? 0;
  return out;
}

// ---------------------------------------------------------------- 过滤保边

/**
 * 只保留 keep 为真的节点；被滤掉的中间节点沿先修链往上找可见祖先补边（标 indirect）。
 * 已有直接边的不重复；返回的节点保持原顺序。
 */
export function visibleSubgraph<N extends { id: string }>(
  nodes: N[],
  edges: { from: string; to: string }[],
  keep: (n: N) => boolean,
): { nodes: N[]; edges: LayoutEdge[] } {
  const all = new Set(nodes.map((n) => n.id));
  const kept = nodes.filter(keep);
  const vis = new Set(kept.map((n) => n.id));
  const preds: Record<string, string[]> = {};
  for (const id of all) preds[id] = [];
  for (const e of edges) if (all.has(e.from) && all.has(e.to) && e.from !== e.to) preds[e.to].push(e.from);

  // 某个隐藏节点的可见祖先（最近的那一层）
  const memo = new Map<string, Set<string>>();
  const visibleAncestors = (id: string, stack: Set<string>): Set<string> => {
    const hit = memo.get(id);
    if (hit) return hit;
    const out = new Set<string>();
    if (stack.has(id)) return out;
    stack.add(id);
    for (const p of preds[id]) {
      if (vis.has(p)) out.add(p);
      else for (const a of visibleAncestors(p, stack)) out.add(a);
    }
    stack.delete(id);
    memo.set(id, out);
    return out;
  };

  const out: LayoutEdge[] = [];
  const seen = new Set<string>();
  for (const n of kept) {
    const direct = preds[n.id].filter((p) => vis.has(p));
    for (const p of direct) {
      const k = `${p}>${n.id}`;
      if (!seen.has(k)) {
        seen.add(k);
        out.push({ from: p, to: n.id, indirect: false });
      }
    }
    for (const h of preds[n.id].filter((p) => !vis.has(p))) {
      for (const a of visibleAncestors(h, new Set([n.id]))) {
        const k = `${a}>${n.id}`;
        if (a !== n.id && !seen.has(k)) {
          seen.add(k);
          out.push({ from: a, to: n.id, indirect: true });
        }
      }
    }
  }
  return { nodes: kept, edges: out };
}

// ---------------------------------------------------------------- 排序

interface Item {
  key: string;
  /** 真节点 id；虚拟点为 null */
  node: string | null;
  module: string | null;
  layer: number;
  /** 输入顺序（模块聚簇后的），排序同分时用 */
  seq: number;
}

/** 相邻两层之间的交叉数：order[l] 是第 l 层的 key 序列，down[key] 是它连到下一层的 key */
export function countCrossings(order: string[][], down: Record<string, string[]>): number {
  let total = 0;
  for (let l = 0; l + 1 < order.length; l++) {
    const posB = new Map(order[l + 1].map((k, i) => [k, i]));
    const pairs: [number, number][] = [];
    order[l].forEach((k, i) => {
      for (const t of down[k] ?? []) {
        const j = posB.get(t);
        if (j !== undefined) pairs.push([i, j]);
      }
    });
    pairs.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
    for (let a = 0; a < pairs.length; a++)
      for (let b = a + 1; b < pairs.length; b++) if (pairs[a][0] < pairs[b][0] && pairs[a][1] > pairs[b][1]) total++;
  }
  return total;
}

function sortLayer(items: Item[], bary: Map<string, number>, moduleRank: Map<string, number>): Item[] {
  // 真节点按模块成组，虚拟点各自成组
  const groups = new Map<string, Item[]>();
  for (const it of items) {
    const g = it.node ? `m:${it.module}` : `d:${it.key}`;
    const arr = groups.get(g);
    if (arr) arr.push(it);
    else groups.set(g, [it]);
  }
  const gs = [...groups.entries()].map(([g, arr]) => {
    const b = arr.reduce((s, it) => s + (bary.get(it.key) ?? 0), 0) / arr.length;
    const rank = g.startsWith("m:") ? (moduleRank.get(g.slice(2)) ?? 0) : Number.MAX_SAFE_INTEGER;
    const seq = Math.min(...arr.map((it) => it.seq));
    arr.sort((a, b2) => (bary.get(a.key) ?? 0) - (bary.get(b2.key) ?? 0) || a.seq - b2.seq);
    return { b, rank, seq, arr };
  });
  gs.sort((a, b) => a.b - b.b || a.rank - b.rank || a.seq - b.seq);
  return gs.flatMap((g) => g.arr);
}

/**
 * 相邻交换微调：同一列里相邻两项，若同模块（或至少一个是虚拟点）且交换后与上下两层的交叉变少就交换；
 * 不同模块的两张卡不交换，保证模块聚簇不被拆开。
 */
function transpose(order: string[][], items: Map<string, Item>, up: Record<string, string[]>, down: Record<string, string[]>): string[][] {
  const next = order.map((c) => [...c]);
  const pos = new Map<string, number>();
  const reindex = () => next.forEach((c) => c.forEach((k, i) => pos.set(k, i)));
  reindex();
  // u 在 v 前面时，u、v 各自连到同一侧邻层的边之间的交叉数
  const pairX = (u: string, v: string) => {
    let x = 0;
    for (const nb of [up, down]) {
      for (const a of nb[u] ?? []) for (const b of nb[v] ?? []) if ((pos.get(a) ?? 0) > (pos.get(b) ?? 0)) x++;
    }
    return x;
  };
  const swappable = (u: string, v: string) => {
    const a = items.get(u)!;
    const b = items.get(v)!;
    return !a.node || !b.node || a.module === b.module;
  };
  for (let round = 0; round < 6; round++) {
    let improved = false;
    for (const col of next) {
      for (let i = 0; i + 1 < col.length; i++) {
        const u = col[i];
        const v = col[i + 1];
        if (!swappable(u, v)) continue;
        // 虚拟点和真节点交换时，若会把虚拟点挤进一个模块中间，也只是走线穿过同模块两卡之间，可以接受
        if (pairX(u, v) > pairX(v, u)) {
          col[i] = v;
          col[i + 1] = u;
          pos.set(u, i + 1);
          pos.set(v, i);
          improved = true;
        }
      }
    }
    if (!improved) break;
  }
  return next;
}

// ---------------------------------------------------------------- 主函数

export function layoutGraph(nodes: LayoutInputNode[], edges: LayoutEdge[], opts: Partial<LayoutOptions> = {}): GraphLayout {
  const o: LayoutOptions = { ...DEFAULT_LAYOUT, ...opts };
  if (nodes.length === 0) return { nodes: {}, edges: [], width: o.pad * 2, height: o.pad * 2, columns: [], crossings: 0 };

  const layer = assignLayers(nodes, edges);
  const ids = new Set(nodes.map((n) => n.id));
  const es = edges.filter((e) => ids.has(e.from) && ids.has(e.to) && e.from !== e.to);
  const L = Math.max(...Object.values(layer)) + 1;

  // 模块首次出现的顺序 → 初始排序按模块聚簇
  const moduleRank = new Map<string, number>();
  for (const n of nodes) if (!moduleRank.has(n.module)) moduleRank.set(n.module, moduleRank.size);
  const inputIdx = new Map(nodes.map((n, i) => [n.id, i]));
  const clustered = [...nodes].sort(
    (a, b) => (moduleRank.get(a.module)! - moduleRank.get(b.module)!) || inputIdx.get(a.id)! - inputIdx.get(b.id)!,
  );

  const items = new Map<string, Item>();
  clustered.forEach((n, i) => items.set(n.id, { key: n.id, node: n.id, module: n.module, layer: layer[n.id], seq: i }));

  // 长边拆虚拟点；segs[e] = 这条边经过的 key 序列（含两端）
  const down: Record<string, string[]> = {};
  const up: Record<string, string[]> = {};
  const link = (a: string, b: string) => {
    (down[a] ??= []).push(b);
    (up[b] ??= []).push(a);
  };
  const chains: { e: LayoutEdge; keys: string[] }[] = [];
  let seq = nodes.length;
  for (const e of es) {
    const la = layer[e.from];
    const lb = layer[e.to];
    if (la >= lb) {
      chains.push({ e, keys: [e.from, e.to] }); // 只有环会出现：不参与排序，直接连
      continue;
    }
    const keys = [e.from];
    for (let l = la + 1; l < lb; l++) {
      const k = `~${e.from}>${e.to}@${l}`;
      items.set(k, { key: k, node: null, module: null, layer: l, seq: seq++ });
      keys.push(k);
    }
    keys.push(e.to);
    for (let i = 0; i + 1 < keys.length; i++) link(keys[i], keys[i + 1]);
    chains.push({ e, keys });
  }

  let order: string[][] = Array.from({ length: L }, () => [] as string[]);
  for (const it of [...items.values()].sort((a, b) => a.seq - b.seq)) order[it.layer].push(it.key);

  const sweepOnce = (cur: string[][], dir: "down" | "up"): string[][] => {
    const next = cur.map((c) => [...c]);
    const range = dir === "down" ? [...Array(L).keys()].slice(1) : [...Array(L).keys()].reverse().slice(1);
    for (const l of range) {
      const ref = dir === "down" ? next[l - 1] : next[l + 1];
      const refPos = new Map(ref.map((k, i) => [k, i]));
      const curLen = next[l].length;
      const scale = curLen > 1 ? (ref.length - 1) / (curLen - 1) : 0;
      const bary = new Map<string, number>();
      next[l].forEach((k, i) => {
        const nb = (dir === "down" ? up[k] : down[k]) ?? [];
        const ps = nb.map((x) => refPos.get(x)).filter((x): x is number => x !== undefined);
        bary.set(k, ps.length ? ps.reduce((s, x) => s + x, 0) / ps.length : i * scale);
      });
      next[l] = sortLayer(
        next[l].map((k) => items.get(k)!),
        bary,
        moduleRank,
      ).map((it) => it.key);
    }
    return next;
  };

  let best = order;
  let bestX = countCrossings(order, down);
  const sweeps = o.sweeps ?? 6;
  for (let s = 0; s < sweeps && bestX > 0; s++) {
    order = sweepOnce(order, "down");
    let x = countCrossings(order, down);
    if (x < bestX) {
      best = order;
      bestX = x;
    }
    order = sweepOnce(order, "up");
    x = countCrossings(order, down);
    if (x < bestX) {
      best = order;
      bestX = x;
    }
  }
  order = transpose(best, items, up, down);
  bestX = countCrossings(order, down);

  // 坐标
  const yOf = new Map<string, number>(); // 真节点 = 卡片顶；虚拟点 = 中心线
  const colH: number[] = [];
  for (let l = 0; l < L; l++) {
    let y = 0;
    let prevModule: string | null = null;
    order[l].forEach((k, i) => {
      const it = items.get(k)!;
      if (i > 0) y += o.gapY;
      if (it.node) {
        if (prevModule !== null && prevModule !== it.module) y += o.moduleGap;
        prevModule = it.module;
        yOf.set(k, y);
        y += o.cardH;
      } else {
        yOf.set(k, y + o.dummyH / 2);
        y += o.dummyH;
      }
    });
    colH.push(y);
  }
  const maxH = Math.max(...colH);
  for (let l = 0; l < L; l++) {
    const off = o.pad + (maxH - colH[l]) / 2;
    for (const k of order[l]) yOf.set(k, yOf.get(k)! + off);
  }
  const colX = (l: number) => o.pad + l * (o.cardW + o.gapX);

  const placed: Record<string, PlacedNode> = {};
  const columns: string[][] = [];
  for (let l = 0; l < L; l++) {
    const col: string[] = [];
    for (const k of order[l]) {
      const it = items.get(k)!;
      if (!it.node) continue;
      placed[k] = { id: k, layer: l, order: col.length, x: colX(l), y: yOf.get(k)!, w: o.cardW, h: o.cardH };
      col.push(k);
    }
    columns.push(col);
  }

  // 端口：同一张卡的进 / 出边按对侧 y 排开
  const centerY = (k: string) => (items.get(k)!.node ? yOf.get(k)! + o.cardH / 2 : yOf.get(k)!);
  const outPort = new Map<string, number>(); // `${chainIndex}` → y
  const inPort = new Map<string, number>();
  const spread = (list: { idx: number; other: number }[], node: string, target: Map<string, number>) => {
    list.sort((a, b) => a.other - b.other || a.idx - b.idx);
    const n = list.length;
    const step = n > 1 ? Math.min(10, (o.cardH * 0.5) / (n - 1)) : 0;
    list.forEach((x, i) => target.set(String(x.idx), centerY(node) + (i - (n - 1) / 2) * step));
  };
  const outs = new Map<string, { idx: number; other: number }[]>();
  const ins = new Map<string, { idx: number; other: number }[]>();
  chains.forEach((c, idx) => {
    const ks = c.keys;
    (outs.get(ks[0]) ?? outs.set(ks[0], []).get(ks[0])!).push({ idx, other: centerY(ks[1]) });
    const last = ks[ks.length - 1];
    (ins.get(last) ?? ins.set(last, []).get(last)!).push({ idx, other: centerY(ks[ks.length - 2]) });
  });
  for (const [k, list] of outs) spread(list, k, outPort);
  for (const [k, list] of ins) spread(list, k, inPort);

  const r = (v: number) => Math.round(v * 10) / 10;
  const routed: RoutedEdge[] = chains.map((c, idx) => {
    const ks = c.keys;
    const a = placed[ks[0]];
    const b = placed[ks[ks.length - 1]];
    const pts: [number, number][] = [[a.x + a.w, outPort.get(String(idx))!]];
    for (const k of ks.slice(1, -1)) {
      const l = items.get(k)!.layer;
      pts.push([colX(l), yOf.get(k)!], [colX(l) + o.cardW, yOf.get(k)!]);
    }
    pts.push([b.x, inPort.get(String(idx))!]);
    let d = `M${r(pts[0][0])},${r(pts[0][1])}`;
    for (let i = 1; i < pts.length; i++) {
      const [x0, y0] = pts[i - 1];
      const [x1, y1] = pts[i];
      // 奇数段 = 列间（贝塞尔），偶数段 = 虚拟点在列内穿过（直线）
      if (i % 2 === 1) {
        const dx = Math.max(16, (x1 - x0) / 2);
        d += ` C${r(x0 + dx)},${r(y0)} ${r(x1 - dx)},${r(y1)} ${r(x1)},${r(y1)}`;
      } else {
        d += ` L${r(x1)},${r(y1)}`;
      }
    }
    return { from: c.e.from, to: c.e.to, indirect: !!c.e.indirect, d, points: pts };
  });

  return {
    nodes: placed,
    edges: routed,
    width: o.pad * 2 + L * o.cardW + (L - 1) * o.gapX,
    height: o.pad * 2 + maxH,
    columns,
    crossings: bestX,
  };
}

/** 卡宽 / 列距随容器宽度自适应：尽量一屏放下，放不下就取最小值（横向滚动） */
export function fitColumns(containerW: number, layers: number): Pick<LayoutOptions, "cardW" | "gapX"> {
  const pad = DEFAULT_LAYOUT.pad * 2;
  const n = Math.max(1, layers);
  for (const gapX of [64, 56, 48, 40]) {
    const w = (containerW - pad - (n - 1) * gapX) / n;
    if (w >= 148) return { cardW: Math.min(196, Math.floor(w)), gapX };
  }
  return { cardW: 148, gapX: 40 };
}
