// 知识星图（游戏版 /graph）的布局与配色（纯函数，不依赖 React / DOM）。
//
// 和方格纸版的分层 DAG（layout.ts）不同，星图按"模块 = 星云"归拢：
// 1. 节点按模块分组（按第一次出现的顺序 = 课程包大纲顺序）；
// 2. 模块内按层（layer，先修在左）排成小网格：同一层的节点竖着放，一列最多 maxRows 个，放不下换下一列；
//    列短的上下居中（错落一点，像星座）；
// 3. 各星云按顺序做"货架装箱"排成几行：试一组行宽，挑整体最贴合可视区宽高比（缩放比例最大）的那个；
// 4. 每个星球在格子里按 id 哈希做一点点抖动，不那么像表格。
// 先修边与推荐路径只在画的时候按星球中心连曲线（starCurve），不参与布局。
//
// moduleColor()：模块配色，从游戏 token 的几种色相（珊瑚 / 天空 / 草绿 / 阳光 / 浆果）出发、按色相派生补足，
// kid 饱和明亮、teen 克制；成就墙的能量瓶也用它，同一个模块两页颜色一致。

export interface StarInputNode {
  id: string;
  module: string;
  layer?: number | null;
}

export interface StarLayoutOptions {
  slotW: number;
  slotH: number;
  /** 一列最多几个 */
  maxRows: number;
  /** 星云内边距 */
  pad: number;
  /** 星云顶上留给模块名的高度 */
  top: number;
  /** 星云之间的间距 */
  gap: number;
  /** 抖动幅度（px） */
  jitter: number;
}

export interface StarPos {
  x: number;
  y: number;
  /** 所在星云序号 */
  cluster: number;
}

export interface Nebula {
  index: number;
  module: string;
  x: number;
  y: number;
  w: number;
  h: number;
  ids: string[];
}

export interface StarLayout {
  nodes: Record<string, StarPos>;
  nebulae: Nebula[];
  width: number;
  height: number;
  /** 模块 → 星云序号（配色用） */
  moduleIndex: Record<string, number>;
}

export const KID_LAYOUT: StarLayoutOptions = { slotW: 158, slotH: 134, maxRows: 3, pad: 22, top: 34, gap: 34, jitter: 7 };
export const TEEN_LAYOUT: StarLayoutOptions = { slotW: 142, slotH: 116, maxRows: 3, pad: 20, top: 30, gap: 30, jitter: 6 };

/** 字符串哈希 → [0, 1) */
export function hash01(s: string, salt = 0): number {
  let h = 2166136261 ^ salt;
  for (let i = 0; i < s.length; i++) {
    h ^= s.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return ((h >>> 0) % 10007) / 10007;
}

interface Cluster {
  module: string;
  w: number;
  h: number;
  /** 节点在星云内的相对坐标（星球中心） */
  local: { id: string; x: number; y: number }[];
}

function buildCluster(module: string, nodes: StarInputNode[], o: StarLayoutOptions): Cluster {
  const byLayer = new Map<number, StarInputNode[]>();
  for (const n of nodes) {
    const l = typeof n.layer === "number" && Number.isFinite(n.layer) ? n.layer : 0;
    if (!byLayer.has(l)) byLayer.set(l, []);
    byLayer.get(l)!.push(n);
  }
  const columns: StarInputNode[][] = [];
  for (const l of [...byLayer.keys()].sort((a, b) => a - b)) {
    const list = byLayer.get(l)!;
    for (let i = 0; i < list.length; i += o.maxRows) columns.push(list.slice(i, i + o.maxRows));
  }
  // 只有一列又很长、或者列太多时不再调整：maxRows 已经限了列高
  const rows = Math.max(1, ...columns.map((c) => c.length));
  const local: Cluster["local"] = [];
  columns.forEach((col, ci) => {
    const off = (rows - col.length) / 2;
    col.forEach((n, ri) => {
      const jx = (hash01(n.id, 1) - 0.5) * 2 * o.jitter;
      const jy = (hash01(n.id, 2) - 0.5) * 2 * o.jitter;
      local.push({
        id: n.id,
        x: o.pad + (ci + 0.5) * o.slotW + jx,
        y: o.top + o.pad + (off + ri) * o.slotH + o.slotH * 0.36 + jy,
      });
    });
  });
  return { module, w: columns.length * o.slotW + o.pad * 2, h: rows * o.slotH + o.pad * 2 + o.top, local };
}

interface Packed {
  boxes: { x: number; y: number }[];
  width: number;
  height: number;
}

function shelfPack(clusters: Cluster[], rowW: number, gap: number): Packed {
  const rows: number[][] = [];
  let cur: number[] = [];
  let curW = 0;
  clusters.forEach((c, i) => {
    const add = (cur.length ? gap : 0) + c.w;
    if (cur.length && curW + add > rowW) {
      rows.push(cur);
      cur = [];
      curW = 0;
    }
    curW += (cur.length ? gap : 0) + c.w;
    cur.push(i);
  });
  if (cur.length) rows.push(cur);
  const rowWidths = rows.map((r) => r.reduce((s, i, k) => s + clusters[i].w + (k ? gap : 0), 0));
  const width = Math.max(0, ...rowWidths);
  const boxes: { x: number; y: number }[] = new Array(clusters.length);
  let y = 0;
  rows.forEach((r, ri) => {
    const h = Math.max(...r.map((i) => clusters[i].h));
    let x = (width - rowWidths[ri]) / 2;
    r.forEach((i) => {
      boxes[i] = { x, y: y + (h - clusters[i].h) / 2 };
      x += clusters[i].w + gap;
    });
    y += h + gap;
  });
  return { boxes, width, height: Math.max(0, y - gap) };
}

/** 星图布局：availW / availH 是可视区大小（挑行宽用，让整体宽高比贴近可视区） */
export function starLayout(nodes: StarInputNode[], availW: number, availH: number, o: StarLayoutOptions): StarLayout {
  const order: string[] = [];
  const groups = new Map<string, StarInputNode[]>();
  for (const n of nodes) {
    const m = n.module || "";
    if (!groups.has(m)) {
      groups.set(m, []);
      order.push(m);
    }
    groups.get(m)!.push(n);
  }
  const clusters = order.map((m) => buildCluster(m, groups.get(m)!, o));
  const moduleIndex: Record<string, number> = {};
  order.forEach((m, i) => (moduleIndex[m] = i));
  if (!clusters.length) return { nodes: {}, nebulae: [], width: 0, height: 0, moduleIndex };

  const total = clusters.reduce((s, c) => s + c.w, 0) + o.gap * (clusters.length - 1);
  const minW = Math.max(...clusters.map((c) => c.w));
  const aw = Math.max(1, availW);
  const ah = Math.max(1, availH);
  let best: Packed | null = null;
  let bestScore = -1;
  const steps = 24;
  for (let k = 0; k <= steps; k++) {
    const rowW = minW + ((total - minW) * k) / steps;
    const p = shelfPack(clusters, rowW, o.gap);
    const score = Math.min(aw / p.width, ah / p.height);
    if (score > bestScore + 1e-6) {
      bestScore = score;
      best = p;
    }
  }
  const packed = best!;
  const out: Record<string, StarPos> = {};
  const nebulae: Nebula[] = clusters.map((c, i) => {
    const b = packed.boxes[i];
    for (const l of c.local) out[l.id] = { x: b.x + l.x, y: b.y + l.y, cluster: i };
    return { index: i, module: c.module, x: b.x, y: b.y, w: c.w, h: c.h, ids: c.local.map((l) => l.id) };
  });
  return { nodes: out, nebulae, width: packed.width, height: packed.height, moduleIndex };
}

/** 两颗星球之间的弧线（从 a 的边缘到 b 的边缘，向一侧弯 bend × 距离） */
export function starCurve(ax: number, ay: number, ar: number, bx: number, by: number, br: number, bend = 0.14): string {
  const dx = bx - ax;
  const dy = by - ay;
  const len = Math.hypot(dx, dy) || 1;
  const ux = dx / len;
  const uy = dy / len;
  const x0 = ax + ux * ar;
  const y0 = ay + uy * ar;
  const x1 = bx - ux * br;
  const y1 = by - uy * br;
  const cx = (x0 + x1) / 2 - uy * len * bend;
  const cy = (y0 + y1) / 2 + ux * len * bend;
  return `M${x0.toFixed(1)},${y0.toFixed(1)} Q${cx.toFixed(1)},${cy.toFixed(1)} ${x1.toFixed(1)},${y1.toFixed(1)}`;
}

// ---------------------------------------------------------------- 配色

/** 色相：先用游戏 token 的五色（珊瑚 / 天空 / 草绿 / 阳光 / 浆果），再按色相插空派生 */
const HUES = [6, 205, 130, 44, 272, 26, 172, 326, 232, 88, 190, 350, 60, 250];

export interface ModuleColor {
  base: string;
  light: string;
  dark: string;
  /** 星云 / 能量瓶背景用的淡色 */
  soft: string;
}

export function moduleColor(index: number, style: "kid" | "teen"): ModuleColor {
  const h = HUES[((index % HUES.length) + HUES.length) % HUES.length] + Math.floor(index / HUES.length) * 9;
  if (style === "kid") {
    return {
      base: `hsl(${h} 86% 62%)`,
      light: `hsl(${h} 95% 80%)`,
      dark: `hsl(${h} 62% 42%)`,
      soft: `hsl(${h} 90% 86%)`,
    };
  }
  return {
    base: `hsl(${h} 46% 58%)`,
    light: `hsl(${h} 60% 76%)`,
    dark: `hsl(${h} 38% 32%)`,
    soft: `hsl(${h} 50% 62%)`,
  };
}

/** 还没学的星球：保留模块色相，压低饱和度（kid 灰粉彩、teen 几乎是灰，只带一点色相），不发光 */
export function mutedColor(index: number, style: "kid" | "teen"): ModuleColor {
  const h = HUES[((index % HUES.length) + HUES.length) % HUES.length] + Math.floor(index / HUES.length) * 9;
  if (style === "kid") {
    return {
      base: `hsl(${h} 26% 70%)`,
      light: `hsl(${h} 30% 80%)`,
      dark: `hsl(${h} 20% 52%)`,
      soft: `hsl(${h} 22% 44%)`,
    };
  }
  return {
    base: `hsl(${h} 13% 38%)`,
    light: `hsl(${h} 15% 48%)`,
    dark: `hsl(${h} 13% 23%)`,
    soft: `hsl(${h} 12% 26%)`,
  };
}

/** 知识点短名拆成最多两行（每行 perLine 个"全角宽"），超出加省略号 */
export function wrapLabel(text: string, perLine: number, maxLines = 2): string[] {
  const chars = [...text.trim()];
  const w = (c: string) => (/[\u0000-ÿ]/.test(c) ? 0.56 : 1);
  const lines: string[] = [];
  let cur = "";
  let curW = 0;
  for (let i = 0; i < chars.length; i++) {
    const c = chars[i];
    if (curW + w(c) > perLine + 0.01) {
      if (lines.length === maxLines - 1) {
        cur = cur.replace(/.$/u, "…");
        lines.push(cur);
        return lines;
      }
      lines.push(cur);
      cur = "";
      curW = 0;
      if (c === " ") continue;
    }
    cur += c;
    curW += w(c);
  }
  if (cur) lines.push(cur);
  return lines;
}

/** 一行字的估计宽度（em） */
export function textEm(s: string): number {
  let n = 0;
  for (const c of s) n += /[\u0000-ÿ]/.test(c) ? 0.56 : 1;
  return n;
}
