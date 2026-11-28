"use client";

// 知识星图画布（游戏版 /graph，K12 学段）：整屏 SVG。布局与配色见 star-layout.ts。
// - 背景（StarSky）：kid = 傍晚紫蓝渐变 + 胖星星 + 云；teen = 深空细星 + 淡银河。纯 CSS / SVG，固定在屏幕上，拖动时轻微视差。
// - 星云：同一模块的星球归在一团淡色星云里，左上角写模块名与"已点亮 x / n"。
// - 星球：按模块分色；已掌握 = 亮、带光环与小星星；学习中 = 模块色 + 环绕的掌握度进度弧；没学 = 同一色相的低饱和灰彩、不发光不带高光；
//   选学 = 小一号 + 虚线轮廓；不在本册（看"全部"时）= 更小更淡。星球下方写知识点名（kid 白底药丸大字，teen 浅色字带描边）。
// - 先修边 = 细星轨（看本册时隔着被隐藏节点连上的画虚线）；推荐路径 = 前 3 站之间连发光的流动小路、后面几段只画淡细虚线（悬停 / 选中某站时它那段亮起）+ 航标 1、2、3…，起点站着小灯"从这里出发"。
// - 交互：拖动平移、滚轮 / 双指缩放（围绕指针）；"适配 / 缩小 / 放大"按钮（.g-round）。初始适配可视区（扣掉顶栏与右侧面板）。
// - 标签防重叠：每次缩放后按优先级（选中 > 悬停 > 推荐路径 > 学过的 > 本册 > 其它）贪心摆放，撞上已摆的标签或别的星球就先不显示
//   （缩小时次要标签自动隐藏；标签字号在屏幕上不小于 12～13px）。隐藏的标签悬停时显示。
// - 选中星球：其余压暗（sm-dim 滤镜：去饱和 + 混入夜色，保持不透明，不透出背后的星星），进出边加亮。

import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type PointerEvent as RPointerEvent } from "react";
import type { LayoutEdge } from "./layout";
import { STATUS_LABEL, type GNode } from "./model";
import { KID_LAYOUT, TEEN_LAYOUT, hash01, moduleColor, mutedColor, starCurve, starLayout, textEm, wrapLabel } from "./star-layout";
import { cn } from "@/lib/utils";

export interface Inset {
  top: number;
  right: number;
  bottom: number;
  left: number;
}

const MIN_S = 0.28;
const MAX_S = 2.2;
const clamp = (v: number, lo: number, hi: number) => Math.max(lo, Math.min(hi, v));
/** 推荐路径默认点亮的站数（前几站之间连发光小路，后面的段淡化，悬停 / 选中时亮） */
const TRAIL_LIT = 3;

/** 压暗滤镜：去饱和 s、按权重 a 混进天空色 sky（不透明，等于"盖了一层夜色"） */
function dimMatrix(s: number, a: number, sky: [number, number, number]): string {
  const r = [0.213 + 0.787 * s, 0.715 - 0.715 * s, 0.072 - 0.072 * s];
  const g = [0.213 - 0.213 * s, 0.715 + 0.285 * s, 0.072 - 0.072 * s];
  const b = [0.213 - 0.213 * s, 0.715 - 0.715 * s, 0.072 + 0.928 * s];
  const row = (m: number[], k: number) => [...m.map((v) => +(v * a).toFixed(4)), 0, +((1 - a) * k).toFixed(4)].join(" ");
  return `${row(r, sky[0])} ${row(g, sky[1])} ${row(b, sky[2])} 0 0 0 1 0`;
}
const DIM_KID = dimMatrix(0.35, 0.45, [0.353, 0.286, 0.722]);
const DIM_TEEN = dimMatrix(0.35, 0.38, [0.047, 0.078, 0.149]);

const DIM = {
  kid: { R: 30, font: 16, minScreen: 13, perLine: 7, modFont: 15, modMin: 12 },
  teen: { R: 24, font: 13.5, minScreen: 12, perLine: 8, modFont: 12.5, modMin: 11 },
};

interface View {
  s: number;
  tx: number;
  ty: number;
}

export function StarCanvas({
  nodes,
  edges,
  path,
  selectedId,
  focus,
  onSelect,
  gameStyle,
  outOfBookSmall,
  inset,
  colorIndex,
}: {
  nodes: GNode[];
  edges: LayoutEdge[];
  path: string[];
  selectedId: string | null;
  focus: { id: string; seq: number } | null;
  onSelect: (id: string | null) => void;
  gameStyle: "kid" | "teen";
  /** 看"全部"且有本册时：不在本册的星球画小一号、淡一些 */
  outOfBookSmall: boolean;
  inset: Inset;
  /** 模块 → 配色序号（按全部知识点的模块顺序定，切"只看本册 / 全部"时颜色不变） */
  colorIndex?: Record<string, number>;
}) {
  const teen = gameStyle === "teen";
  const D = DIM[gameStyle];
  const root = useRef<HTMLDivElement>(null);
  const svgRef = useRef<SVGSVGElement>(null);
  const [size, setSize] = useState({ w: 0, h: 0 });
  const [view, setView] = useState<View>({ s: 1, tx: 0, ty: 0 });
  const [moved, setMoved] = useState(false);
  const [anim, setAnim] = useState(false);
  const [hover, setHover] = useState<string | null>(null);
  const [shown, setShown] = useState(false);

  useLayoutEffect(() => {
    const el = root.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setSize({ w: el.clientWidth, h: el.clientHeight }));
    ro.observe(el);
    setSize({ w: el.clientWidth, h: el.clientHeight });
    return () => ro.disconnect();
  }, []);

  const availW = Math.max(120, size.w - inset.left - inset.right);
  const availH = Math.max(120, size.h - inset.top - inset.bottom);
  const layout = useMemo(
    () => starLayout(nodes, availW, availH, teen ? TEEN_LAYOUT : KID_LAYOUT),
    // 可视区宽高比变化不大时不重排：按 0.1 取整
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [nodes, teen, Math.round((availW / availH) * 10)],
  );

  // 缩得很小时星球 / 航标 / 起点标记在世界坐标里放大一点（屏幕上不至于成小点）
  const [kq, setKq] = useState(1);
  const radius = useCallback(
    (n: GNode) => D.R * kq * (n.optional ? 0.8 : 1) * (outOfBookSmall && !n.in_textbook ? 0.72 : 1),
    [D.R, outOfBookSmall, kq],
  );

  const fitView = useCallback((): View => {
    if (!layout.width) return { s: 1, tx: inset.left, ty: inset.top };
    const s = clamp(Math.min(availW / layout.width, availH / layout.height), MIN_S, 1.25);
    return { s, tx: inset.left + (availW - layout.width * s) / 2, ty: inset.top + (availH - layout.height * s) / 2 };
  }, [layout, availW, availH, inset.left, inset.top]);

  // 没手动动过：跟着可视区 / 布局自动适配
  useEffect(() => {
    if (moved || !size.w) return;
    setView(fitView());
  }, [fitView, moved, size.w]);

  useEffect(() => {
    if (!size.w) return;
    const t = window.requestAnimationFrame(() => setShown(true));
    return () => window.cancelAnimationFrame(t);
  }, [size.w]);

  const animate = useCallback((v: View) => {
    setAnim(true);
    setView(v);
    window.setTimeout(() => setAnim(false), 420);
  }, []);

  // 聚焦：把星球移到可视区中间
  useEffect(() => {
    if (!focus) return;
    const p = layout.nodes[focus.id];
    if (!p) return;
    setMoved(true);
    setView((v) => {
      const s = v.s < 0.8 ? 0.95 : v.s;
      const next = { s, tx: inset.left + availW / 2 - p.x * s, ty: inset.top + availH / 2 - p.y * s };
      setAnim(true);
      window.setTimeout(() => setAnim(false), 420);
      return next;
    });
    // 只在 focus 变时
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [focus]);

  const zoomAt = useCallback((f: number, px: number, py: number, smooth = false) => {
    setMoved(true);
    const apply = (v: View): View => {
      const s = clamp(v.s * f, MIN_S, MAX_S);
      const k = s / v.s;
      return { s, tx: px - (px - v.tx) * k, ty: py - (py - v.ty) * k };
    };
    if (smooth) {
      setAnim(true);
      window.setTimeout(() => setAnim(false), 420);
    }
    setView(apply);
  }, []);

  // 滚轮缩放（要 preventDefault，React 的 onWheel 是 passive）
  useEffect(() => {
    const el = root.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      const r = el.getBoundingClientRect();
      const dy = e.deltaMode === 1 ? e.deltaY * 16 : e.deltaY;
      zoomAt(Math.exp(-dy * (e.ctrlKey ? 0.01 : 0.0016)), e.clientX - r.left, e.clientY - r.top);
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, [zoomAt]);

  // 拖动 / 双指
  const pointers = useRef(new Map<number, { x: number; y: number }>());
  const drag = useRef<{ x: number; y: number; tx: number; ty: number; moved: boolean } | null>(null);
  const pinch = useRef<{ d: number; mx: number; my: number; v: View } | null>(null);
  const suppress = useRef(false);
  const viewRef = useRef(view);
  useEffect(() => {
    viewRef.current = view;
  }, [view]);

  const local = (e: { clientX: number; clientY: number }) => {
    const r = root.current!.getBoundingClientRect();
    return { x: e.clientX - r.left, y: e.clientY - r.top };
  };
  const onDown = (e: RPointerEvent) => {
    if (e.pointerType === "mouse" && e.button !== 0) return;
    const p = local(e);
    pointers.current.set(e.pointerId, p);
    if (pointers.current.size === 1) {
      drag.current = { x: p.x, y: p.y, tx: viewRef.current.tx, ty: viewRef.current.ty, moved: false };
    } else if (pointers.current.size === 2) {
      const [a, b] = [...pointers.current.values()];
      pinch.current = { d: Math.hypot(a.x - b.x, a.y - b.y) || 1, mx: (a.x + b.x) / 2, my: (a.y + b.y) / 2, v: viewRef.current };
      drag.current = null;
      svgRef.current?.setPointerCapture(e.pointerId);
    }
  };
  const onMove = (e: RPointerEvent) => {
    if (!pointers.current.has(e.pointerId)) return;
    const p = local(e);
    pointers.current.set(e.pointerId, p);
    if (pinch.current && pointers.current.size >= 2) {
      const [a, b] = [...pointers.current.values()];
      const d = Math.hypot(a.x - b.x, a.y - b.y) || 1;
      const st = pinch.current;
      const s = clamp(st.v.s * (d / st.d), MIN_S, MAX_S);
      const mx = (a.x + b.x) / 2;
      const my = (a.y + b.y) / 2;
      const k = s / st.v.s;
      setMoved(true);
      setView({ s, tx: mx - (st.mx - st.v.tx) * k, ty: my - (st.my - st.v.ty) * k });
      suppress.current = true;
      return;
    }
    const dr = drag.current;
    if (!dr) return;
    const dx = p.x - dr.x;
    const dy = p.y - dr.y;
    if (!dr.moved && Math.hypot(dx, dy) > 5) {
      dr.moved = true;
      setMoved(true);
      setAnim(false);
      svgRef.current?.setPointerCapture(e.pointerId);
    }
    if (dr.moved) setView((v) => ({ ...v, tx: dr.tx + dx, ty: dr.ty + dy }));
  };
  const onUp = (e: RPointerEvent) => {
    pointers.current.delete(e.pointerId);
    if (drag.current?.moved) suppress.current = true;
    if (pointers.current.size < 2) pinch.current = null;
    if (pointers.current.size === 0) {
      drag.current = null;
      if (suppress.current) window.setTimeout(() => (suppress.current = false), 0);
    }
  };

  // ---------------------------------------------------------------- 数据整理

  const step = useMemo(() => new Map(path.map((id, i) => [id, i + 1])), [path]);
  const visiblePath = useMemo(() => path.filter((id) => layout.nodes[id]), [path, layout]);
  const byId = useMemo(() => new Map(nodes.map((n) => [n.id, n])), [nodes]);

  const related = useMemo(() => {
    if (!selectedId) return null;
    const s = new Set([selectedId]);
    for (const e of edges) {
      if (e.from === selectedId) s.add(e.to);
      if (e.to === selectedId) s.add(e.from);
    }
    return s;
  }, [selectedId, edges]);

  useEffect(() => {
    // 0.05 一档，免得拖动缩放时每帧重算标签
    setKq(Math.round(clamp(Math.sqrt(0.9 / view.s), 1, 1.35) * 20) / 20);
  }, [view.s]);

  // 航标 / 起点药丸：屏幕上的字不小于约 11px
  const kb = Math.round(clamp(Math.max(kq, 0.95 / view.s), 1, 1.7) * 20) / 20;

  // 标签：字号（世界坐标）随缩放补偿，保证屏幕上不小于 minScreen
  const fw = Math.max(D.font, D.minScreen / view.s);
  const lh = fw * 1.24;
  const padX = teen ? 2 : fw * 0.45;
  const padY = teen ? 0 : fw * 0.18;

  const labels = useMemo(() => {
    type L = { id: string; lines: string[]; x: number; y: number; w: number; h: number; pri: number };
    const all: L[] = nodes
      .filter((n) => layout.nodes[n.id])
      .map((n, idx) => {
        const p = layout.nodes[n.id];
        const r = radius(n);
        const lines = wrapLabel(n.title, D.perLine);
        const w = Math.max(...lines.map(textEm)) * fw + padX * 2;
        const h = lines.length * lh + padY * 2;
        const y = p.y + r + (n.status === "mastered" ? 9 : 6) + (n.status === "learning" ? 4 : 0);
        const pri =
          n.id === selectedId ? 0 : n.id === hover ? 1 : step.has(n.id) ? 2 : n.status !== "new" ? 3 : n.in_textbook ? 4 : 5;
        return { id: n.id, lines, x: p.x - w / 2, y, w, h, pri: pri * 1000 + idx };
      })
      .sort((a, b) => a.pri - b.pri);
    const placed: L[] = [];
    const show = new Set<string>();
    // 标签之间至少留 gap（世界坐标，按屏幕 8px 算）
    const gap = 8 / view.s;
    type Box = { x: number; y: number; w: number; h: number };
    const hit = (a: Box, b: Box) => a.x < b.x + b.w + gap && b.x < a.x + a.w + gap && a.y < b.y + b.h + gap / 2 && b.y < a.y + a.h + gap / 2;
    const planets = nodes
      .filter((n) => layout.nodes[n.id])
      .map((n) => {
        const p = layout.nodes[n.id];
        const r = radius(n) * 0.92;
        return { id: n.id, x: p.x - r, y: p.y - r, w: r * 2, h: r * 2 };
      });
    // 第一站的"从这里出发"药丸（替代航标数字）：在星球右上 / 左上 / 正上方里挑压得最少的位置，其它标签躲开它
    let startBox: Box | null = null;
    const first = visiblePath[0] ? byId.get(visiblePath[0]) : undefined;
    if (first && layout.nodes[first.id]) {
      const p = layout.nodes[first.id];
      const r = radius(first);
      const pw = (teen ? 88 : 112) * kb;
      const ph = (teen ? 20 : 27) * kb;
      const modFwNow = Math.max(D.modFont, D.modMin / view.s);
      const modBoxes = layout.nebulae.map((nb) => ({ x: nb.x + 12, y: nb.y + 6, w: Math.max(40, nb.w - 24), h: modFwNow * 1.7 }));
      const cands: Box[] = [
        { x: p.x + r * 0.35, y: p.y - r - ph * 0.55, w: pw, h: ph },
        { x: p.x - r * 0.35 - pw, y: p.y - r - ph * 0.55, w: pw, h: ph },
        { x: p.x - pw / 2, y: p.y - r - ph - 6, w: pw, h: ph },
      ];
      const score = (b: Box) =>
        planets.filter((q) => q.id !== first.id && hit(b, q)).length * 3 +
        all.filter((l) => hit(b, l)).reduce((n, l) => n + (step.has(l.id) ? 2 : 1), 0) +
        modBoxes.filter((m) => hit(b, m)).length * 2 +
        (b.x < 0 || b.y < 0 || b.x + b.w > layout.width ? 4 : 0);
      startBox = cands.reduce((best, c) => (score(c) < score(best) ? c : best), cands[0]);
    }
    for (const l of all) {
      const forced = l.pri < 2000;
      if (!forced) {
        if (placed.some((q) => hit(l, q))) continue;
        if (planets.some((q) => q.id !== l.id && hit(l, q))) continue;
        if (startBox && hit(l, startBox)) continue;
      }
      placed.push(l);
      show.add(l.id);
    }
    return { all: new Map(all.map((l) => [l.id, l])), show, startBox };
  }, [nodes, layout, radius, D.perLine, D.modFont, D.modMin, fw, lh, padX, padY, selectedId, hover, step, view.s, visiblePath, byId, teen, kb]);

  const moduleShort = useMemo(() => {
    const m = new Map<string, { short: string; total: number; lit: number }>();
    for (const n of nodes) {
      const cur = m.get(n.module) ?? { short: n.moduleShort || n.module_title || n.module, total: 0, lit: 0 };
      cur.total += 1;
      if (n.status === "mastered") cur.lit += 1;
      m.set(n.module, cur);
    }
    return m;
  }, [nodes]);

  const colorOf = (n: GNode) => colorIndex?.[n.module] ?? layout.moduleIndex[n.module] ?? 0;
  const W = size.w;
  const H = size.h;
  const modFw = Math.max(D.modFont, D.modMin / view.s);

  const fitNow = () => {
    setMoved(false);
    animate(fitView());
  };

  return (
    <div ref={root} className={cn("sm-root", teen ? "sm-teen" : "sm-kid", shown && "sm-shown")}>
      <StarSky teen={teen} tx={view.tx} ty={view.ty} />
      <svg
        ref={svgRef}
        className="sm-svg"
        width={W}
        height={H}
        viewBox={`0 0 ${W || 1} ${H || 1}`}
        onPointerDown={onDown}
        onPointerMove={onMove}
        onPointerUp={onUp}
        onPointerCancel={onUp}
        onClick={(e) => {
          if (suppress.current) return;
          if ((e.target as Element).closest("[data-planet]")) return;
          onSelect(null);
        }}
        role="group"
        aria-label="知识星图：拖动平移，滚轮缩放"
      >
        <defs>
          {layout.nebulae.map((nb) => {
            const ci = colorIndex?.[nb.module] ?? nb.index;
            const c = moduleColor(ci, gameStyle);
            const q = mutedColor(ci, gameStyle);
            return (
              <g key={nb.index}>
                <radialGradient id={`sm-p-${ci}`} cx="36%" cy="30%" r="75%">
                  <stop offset="0" stopColor={c.light} />
                  <stop offset=".55" stopColor={c.base} />
                  <stop offset="1" stopColor={c.dark} />
                </radialGradient>
                <radialGradient id={`sm-q-${ci}`} cx="36%" cy="30%" r="75%">
                  <stop offset="0" stopColor={q.light} />
                  <stop offset=".6" stopColor={q.base} />
                  <stop offset="1" stopColor={q.dark} />
                </radialGradient>
                <radialGradient id={`sm-gl-${ci}`}>
                  <stop offset=".45" stopColor={c.base} stopOpacity={teen ? 0.45 : 0.55} />
                  <stop offset="1" stopColor={c.base} stopOpacity="0" />
                </radialGradient>
              </g>
            );
          })}
          <filter id="sm-blur" x="-30%" y="-30%" width="160%" height="160%">
            <feGaussianBlur stdDeviation={teen ? 22 : 16} />
          </filter>
          {/* 选中某颗星时，无关的星球压暗：去饱和 + 变暗，但保持不透明（不透出背后的天空星星） */}
          <filter id="sm-dim" x="-10%" y="-10%" width="120%" height="120%" colorInterpolationFilters="sRGB">
            <feColorMatrix type="matrix" values={teen ? DIM_TEEN : DIM_KID} />
          </filter>
          <filter id="sm-glow" x="-20%" y="-20%" width="140%" height="140%">
            <feGaussianBlur stdDeviation="4" />
          </filter>
          <marker id="sm-arrow" viewBox="0 0 8 8" refX="6" refY="4" markerWidth="5" markerHeight="5" orient="auto">
            <path d="M0,0.8 L7,4 L0,7.2 z" fill={teen ? "rgba(180,205,230,.55)" : "rgba(255,255,255,.8)"} />
          </marker>
        </defs>
        <rect data-bg x={0} y={0} width={W} height={H} fill="transparent" />
        <g className={cn("sm-world", anim && "sm-anim")} style={{ transform: `translate(${view.tx}px, ${view.ty}px) scale(${view.s})` }}>
          {/* 星云 */}
          {layout.nebulae.map((nb) => {
            const c = moduleColor(colorIndex?.[nb.module] ?? nb.index, gameStyle);
            const meta = moduleShort.get(nb.module);
            const dim = !!related && !nb.ids.some((id) => related.has(id));
            const title = meta?.short ?? nb.module;
            // 模块名放不下星云宽度时：先去掉计数，再缩字号（不压到隔壁星云）
            const room = nb.w - 24;
            const em = (withCount: boolean) => (textEm(title) + (withCount ? textEm(meta ? `★${meta.lit}/${meta.total}` : "") * 0.8 + 0.45 : 0)) * (teen ? 1.14 : 1) + 1.1;
            const showCount = em(true) * modFw <= room;
            const mf = showCount ? modFw : Math.min(modFw, room / em(false));
            const count = showCount && meta ? `${meta.lit}/${meta.total}` : "";
            const tw = (em(showCount) - 1.1) * mf;
            return (
              <g key={nb.index} className="sm-fade" opacity={dim ? 0.35 : 1}>
                <g fill={teen ? c.base : c.soft} opacity={teen ? 0.15 : 0.34} filter="url(#sm-blur)">
                  <ellipse cx={nb.x + nb.w / 2} cy={nb.y + nb.h * 0.56} rx={nb.w * 0.5} ry={nb.h * 0.44} />
                  <ellipse cx={nb.x + nb.w * (0.25 + hash01(nb.module, 5) * 0.15)} cy={nb.y + nb.h * 0.4} rx={nb.w * 0.3} ry={nb.h * 0.32} />
                  <ellipse cx={nb.x + nb.w * (0.6 + hash01(nb.module, 6) * 0.15)} cy={nb.y + nb.h * 0.68} rx={nb.w * 0.32} ry={nb.h * 0.3} />
                </g>
                {teen ? (
                  <text x={nb.x + 14} y={nb.y + 18 + mf * 0.4} className="sm-mod-teen" fill={c.light} style={{ fontSize: mf }}>
                    {title}
                    {count && (
                      <tspan dx={mf * 0.5} opacity=".6">
                        {count}
                      </tspan>
                    )}
                  </text>
                ) : (
                  <g transform={`translate(${nb.x + 12} ${nb.y + 6})`}>
                    <rect width={tw + mf * 1.1} height={mf * 1.7} rx={mf * 0.85} fill={c.dark} opacity=".9" />
                    <text x={mf * 0.55} y={mf * 1.2} className="sm-mod-kid" style={{ fontSize: mf }}>
                      {title}
                      {count && (
                        <tspan dx={mf * 0.45} opacity=".85" style={{ fontSize: mf * 0.8 }}>
                          ★{count}
                        </tspan>
                      )}
                    </text>
                  </g>
                )}
              </g>
            );
          })}

          {/* 先修星轨 */}
          <g fill="none" strokeLinecap="round">
            {edges.map((e) => {
              const a = layout.nodes[e.from];
              const b = layout.nodes[e.to];
              const na = byId.get(e.from);
              const nbn = byId.get(e.to);
              if (!a || !b || !na || !nbn) return null;
              const hot = !!selectedId && (e.from === selectedId || e.to === selectedId);
              const dim = !!related && !hot;
              return (
                <path
                  key={`${e.from}>${e.to}`}
                  d={starCurve(a.x, a.y, radius(na) + 4, b.x, b.y, radius(nbn) + 8, 0.12)}
                  className="sm-fade"
                  stroke={hot ? (teen ? "#ffd58a" : "#fff") : teen ? "rgba(170,200,230,.30)" : "rgba(255,255,255,.5)"}
                  strokeWidth={hot ? (teen ? 2 : 3) : teen ? 1.2 : 2}
                  strokeDasharray={e.indirect ? "4 6" : undefined}
                  markerEnd="url(#sm-arrow)"
                  opacity={dim ? 0.25 : 1}
                />
              );
            })}
          </g>

          {/* 推荐路径：默认只把前 TRAIL_LIT 站连成发光小路；后面几段画成很淡的细虚线（站号航标照常标），
              悬停 / 选中某一站时，与它相连的那一段亮起来（跨模块的长线不再满屏乱穿） */}
          <g fill="none" strokeLinecap="round" opacity={related ? 0.55 : 1} className="sm-fade">
            {visiblePath.slice(0, -1).map((id, i) => {
              const a = layout.nodes[id];
              const b = layout.nodes[visiblePath[i + 1]];
              const d = starCurve(a.x, a.y, radius(byId.get(id)!) + 6, b.x, b.y, radius(byId.get(visiblePath[i + 1])!) + 10, -0.2);
              const focusId = hover ?? selectedId;
              const lit = i < TRAIL_LIT - 1 || (!!focusId && (id === focusId || visiblePath[i + 1] === focusId));
              return lit ? (
                <g key={`p-${id}`}>
                  <path d={d} stroke={teen ? "#ffc870" : "#fff3b0"} strokeWidth={teen ? 7 : 14} opacity={teen ? 0.28 : 0.45} filter="url(#sm-glow)" />
                  <path
                    d={d}
                    className="sm-trail"
                    stroke={teen ? "#ffd58a" : "#ffd23f"}
                    strokeWidth={teen ? 2.6 : 7}
                    strokeDasharray={teen ? "9 9" : "0.1 15"}
                  />
                </g>
              ) : (
                <path
                  key={`p-${id}`}
                  d={d}
                  stroke={teen ? "#ffd58a" : "#fff3b0"}
                  strokeWidth={teen ? 1.4 : 3}
                  strokeDasharray={teen ? "3 7" : "0.1 10"}
                  opacity={teen ? 0.3 : 0.4}
                />
              );
            })}
          </g>

          {/* 星球 */}
          {nodes.map((n) => {
            const p = layout.nodes[n.id];
            if (!p) return null;
            const r = radius(n);
            const ci = colorOf(n);
            const s = step.get(n.id);
            const sel = n.id === selectedId;
            const dim = !!related && !related.has(n.id);
            const faint = outOfBookSmall && !n.in_textbook;
            const pct = Math.round(n.mastery * 100);
            return (
              <g
                key={n.id}
                data-planet={n.id}
                className={cn("sm-planet sm-fade", sel && "is-sel")}
                transform={`translate(${p.x} ${p.y})`}
                opacity={dim ? 1 : faint ? 0.62 : 1}
                filter={dim ? "url(#sm-dim)" : undefined}
                role="button"
                tabIndex={0}
                aria-pressed={sel}
                aria-label={[n.title, n.module_title, STATUS_LABEL[n.status], `掌握度 ${pct}%`, s ? `推荐路线第 ${s} 站` : null, n.optional ? "选学" : null, n.in_textbook ? null : "不在本册"]
                  .filter(Boolean)
                  .join("，")}
                onClick={() => {
                  if (suppress.current) return;
                  onSelect(sel ? null : n.id);
                }}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    onSelect(sel ? null : n.id);
                  }
                }}
                onPointerEnter={() => setHover(n.id)}
                onPointerLeave={() => setHover((h) => (h === n.id ? null : h))}
              >
                <title>{`${n.title} · ${STATUS_LABEL[n.status]} ${pct}%`}</title>
                <g className="sm-planet-body">
                  <Planet n={n} r={r} ci={ci} teen={teen} />
                </g>
                {sel && <circle className="sm-sel-ring" r={r + 11} fill="none" stroke={teen ? "#ffc870" : "#fff"} strokeWidth={teen ? 2 : 3.5} />}
                {s && n.id !== visiblePath[0] ? (
                  <g transform={`translate(${r * 0.78} ${-r * 0.82}) scale(${kb})`}>
                    <circle r={teen ? 10 : 13} fill={teen ? "#d9962b" : "#ffc93c"} stroke={teen ? "#0b1220" : "#fff"} strokeWidth={teen ? 2 : 3} />
                    <text y={teen ? 4 : 5} textAnchor="middle" className="sm-beacon" style={{ fontSize: teen ? 11 : 14 }}>
                      {s}
                    </text>
                  </g>
                ) : null}
              </g>
            );
          })}

          {/* 标签（单独一层，压在星球上面） */}
          <g pointerEvents="none">
            {nodes.map((n) => {
              const l = labels.all.get(n.id);
              if (!l || !labels.show.has(n.id)) return null;
              const dim = !!related && !related.has(n.id);
              return (
                <g key={n.id} className="sm-fade" opacity={dim ? 0.3 : 1}>
                  {!teen && <rect x={l.x} y={l.y} width={l.w} height={l.h} rx={Math.min(l.h / 2, fw * 0.7)} className="sm-label-bg" />}
                  <text className={teen ? "sm-label-teen" : "sm-label-kid"} style={{ fontSize: fw }} textAnchor="middle">
                    {l.lines.map((line, i) => (
                      <tspan key={i} x={l.x + l.w / 2} y={l.y + padY + lh * i + fw * 0.98}>
                        {line}
                      </tspan>
                    ))}
                  </text>
                </g>
              );
            })}
          </g>

          {/* 第一站：从这里出发（最上层） */}
          {labels.startBox && (
            <g
              transform={`translate(${labels.startBox.x} ${labels.startBox.y}) scale(${kb})`}
              pointerEvents="none"
              className="sm-start sm-fade"
              opacity={related && visiblePath[0] && !related.has(visiblePath[0]) ? 0.3 : 1}
            >
              <rect width={teen ? 88 : 112} height={teen ? 20 : 27} rx={teen ? 10 : 13.5} className="sm-start-tag" />
              <g transform={teen ? "translate(0 -3)" : "translate(0 -4)"}>
                <MiniLamp size={teen ? 22 : 29} />
              </g>
              <text x={teen ? 23 : 30} y={teen ? 14.5 : 19} className="sm-start-text" style={{ fontSize: teen ? 11.5 : 14 }}>
                从这里出发
              </text>
            </g>
          )}
        </g>
      </svg>

      <div className="sm-zoom" role="group" aria-label="缩放" style={{ left: inset.left, bottom: Math.max(12, inset.bottom - 64) }}>
        <button type="button" className="g-round sm" aria-label="适配窗口" title="适配窗口" onClick={fitNow}>
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
            <path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5" />
          </svg>
        </button>
        <button type="button" className="g-round sm" aria-label="缩小" title="缩小" disabled={view.s <= MIN_S + 1e-3} onClick={() => zoomAt(1 / 1.3, W / 2, H / 2, true)}>
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" aria-hidden>
            <path d="M5 12h14" />
          </svg>
        </button>
        <button type="button" className="g-round sm" aria-label="放大" title="放大" disabled={view.s >= MAX_S - 1e-3} onClick={() => zoomAt(1.3, W / 2, H / 2, true)}>
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" aria-hidden>
            <path d="M5 12h14M12 5v14" />
          </svg>
        </button>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- 星球

function Planet({ n, r, ci, teen }: { n: GNode; r: number; ci: number; teen: boolean }) {
  const lit = n.status !== "new";
  const mastered = n.status === "mastered";
  const band = hash01(n.id, 3) > 0.5;
  const ringTilt = -14 - hash01(n.id, 4) * 14;
  const q = mutedColor(ci, teen ? "teen" : "kid");
  const outline = teen ? (lit ? undefined : q.light) : mastered ? "#fff" : lit ? "rgba(43,35,64,.35)" : q.dark;
  const arcR = r + (teen ? 5 : 7);
  const C = 2 * Math.PI * arcR;
  return (
    <>
      {mastered && <circle r={r * (teen ? 1.9 : 1.75)} fill={`url(#sm-gl-${ci})`} />}
      {mastered && (
        <g transform={`rotate(${ringTilt})`}>
          <ellipse rx={r * 1.5} ry={r * 0.4} fill="none" stroke={teen ? "rgba(255,220,160,.55)" : "rgba(255,255,255,.85)"} strokeWidth={teen ? 1.6 : 3.5} />
        </g>
      )}
      <circle r={r} fill={lit ? `url(#sm-p-${ci})` : `url(#sm-q-${ci})`} stroke={outline} strokeWidth={teen ? (lit ? 0 : 1) : mastered ? 3 : 2.5} />
      {lit ? (
        band && <path d={`M${-r * 0.96},${r * 0.22} Q0,${r * 0.42} ${r * 0.96},${r * 0.12}`} fill="none" stroke="#fff" strokeOpacity={teen ? 0.16 : 0.32} strokeWidth={r * 0.18} strokeLinecap="round" />
      ) : (
        <g fill={q.soft} opacity={teen ? 0.7 : 0.4}>
          <circle cx={-r * 0.32} cy={r * 0.18} r={r * 0.2} />
          <circle cx={r * 0.35} cy={-r * 0.2} r={r * 0.13} />
          <circle cx={r * 0.18} cy={r * 0.5} r={r * 0.1} />
        </g>
      )}
      {lit && <ellipse cx={-r * 0.36} cy={-r * 0.42} rx={r * 0.3} ry={r * 0.17} transform={`rotate(-30 ${-r * 0.36} ${-r * 0.42})`} fill="#fff" opacity={teen ? 0.35 : 0.6} />}
      {mastered && (
        <g transform={`rotate(${ringTilt})`}>
          <path d={`M${-r * 1.5},0 A${r * 1.5},${r * 0.4} 0 0 0 ${r * 1.5},0`} fill="none" stroke={teen ? "rgba(255,220,160,.75)" : "#fff"} strokeWidth={teen ? 1.6 : 3.5} />
        </g>
      )}
      {n.status === "learning" && (
        <g transform="rotate(-90)">
          <circle r={arcR} fill="none" stroke={teen ? "rgba(255,255,255,.14)" : "rgba(255,255,255,.45)"} strokeWidth={teen ? 3 : 5} />
          <circle
            r={arcR}
            fill="none"
            stroke={teen ? "#ffc870" : "#ffd23f"}
            strokeWidth={teen ? 3 : 5}
            strokeLinecap="round"
            strokeDasharray={`${Math.max(0.04, n.mastery) * C} ${C}`}
          />
        </g>
      )}
      {n.optional && <circle r={r + (n.status === "learning" ? (teen ? 9 : 12) : 5)} fill="none" stroke={teen ? "rgba(200,220,240,.6)" : "#fff"} strokeWidth={teen ? 1.2 : 2} strokeDasharray="4 5" />}
      {mastered && (
        <g fill={teen ? "#ffe2a8" : "#fff6b8"} className="sm-twinkle">
          <Sparkle x={r * 1.02} y={-r * 1.05} s={teen ? 5 : 8} />
          <Sparkle x={-r * 1.18} y={-r * 0.45} s={teen ? 3.5 : 5} />
          <Sparkle x={r * 0.5} y={r * 1.15} s={teen ? 3 : 4.5} />
        </g>
      )}
    </>
  );
}

function Sparkle({ x, y, s }: { x: number; y: number; s: number }) {
  return <path transform={`translate(${x} ${y})`} d={`M0,${-s} Q${s * 0.18},${-s * 0.18} ${s},0 Q${s * 0.18},${s * 0.18} 0,${s} Q${-s * 0.18},${s * 0.18} ${-s},0 Q${-s * 0.18},${-s * 0.18} 0,${-s}Z`} />;
}

/** 小灯（同 components/game/icons.tsx 的 LampFigure 造型，画在 SVG 里） */
function MiniLamp({ size }: { size: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" overflow="visible">
      <g className="sm-lamp-flame">
        <path d="M32 6C43 19 50 27 50 38a18 18 0 0 1-36 0C14 27 21 19 32 6Z" fill="#F5AE39" />
        <path d="M32 18c6 8 10 13 10 20a10 10 0 0 1-20 0c0-7 4-12 10-20Z" fill="#FFE196" />
        <circle cx="25.5" cy="36.5" r="2.7" fill="#392A1E" />
        <circle cx="38.5" cy="36.5" r="2.7" fill="#392A1E" />
        <circle cx="21.5" cy="41" r="2.2" fill="#FF8A66" opacity=".55" />
        <circle cx="42.5" cy="41" r="2.2" fill="#FF8A66" opacity=".55" />
        <ellipse cx="32" cy="44.3" rx="3.4" ry="2.4" fill="#392A1E" />
      </g>
      <rect x="25" y="53" width="14" height="5" rx="2.5" fill="#16213B" />
      <rect x="20" y="57" width="24" height="4" rx="2" fill="#3B4760" />
    </svg>
  );
}

// ---------------------------------------------------------------- 背景

const KID_STARS = Array.from({ length: 30 }, (_, i) => ({
  x: hash01(`ks${i}`, 1) * 1600,
  y: hash01(`ks${i}`, 2) * 640,
  s: 5 + hash01(`ks${i}`, 3) * 11,
  c: hash01(`ks${i}`, 4) > 0.45 ? "#FFE58A" : "#ffffff",
  tw: i % 4 === 0,
})).filter((s) => Math.hypot(s.x - 150, s.y - 190) > 90);
const TEEN_STARS = Array.from({ length: 140 }, (_, i) => ({
  x: hash01(`ts${i}`, 1) * 1600,
  y: hash01(`ts${i}`, 2) * 900,
  r: 0.5 + hash01(`ts${i}`, 3) * 1.3,
  o: 0.3 + hash01(`ts${i}`, 4) * 0.6,
  tw: i % 9 === 0,
}));

function fatStar(s: number) {
  // 圆润五角星
  const pts: string[] = [];
  for (let i = 0; i < 10; i++) {
    const a = (Math.PI / 5) * i - Math.PI / 2;
    const rr = i % 2 ? s * 0.5 : s;
    pts.push(`${(Math.cos(a) * rr).toFixed(1)},${(Math.sin(a) * rr).toFixed(1)}`);
  }
  return `M${pts.join("L")}Z`;
}

function StarSky({ teen, tx, ty }: { teen: boolean; tx: number; ty: number }) {
  const px = Math.max(-30, Math.min(30, tx * 0.03));
  const py = Math.max(-30, Math.min(30, ty * 0.03));
  return (
    <div className="sm-sky" aria-hidden>
      <svg viewBox="0 0 1600 900" preserveAspectRatio="xMidYMid slice" style={{ transform: `translate(${px}px, ${py}px)` }}>
        {teen ? (
          <>
            <ellipse cx="900" cy="420" rx="900" ry="120" transform="rotate(-18 900 420)" fill="#8fa8ff" opacity=".06" />
            <ellipse cx="880" cy="430" rx="620" ry="60" transform="rotate(-18 880 430)" fill="#c9d6ff" opacity=".05" />
            <defs>
              <radialGradient id="sm-neb-a">
                <stop offset="0" stopColor="#6b4fc0" stopOpacity=".22" />
                <stop offset="1" stopColor="#6b4fc0" stopOpacity="0" />
              </radialGradient>
              <radialGradient id="sm-neb-b">
                <stop offset="0" stopColor="#1f7f9b" stopOpacity=".18" />
                <stop offset="1" stopColor="#1f7f9b" stopOpacity="0" />
              </radialGradient>
            </defs>
            <circle cx="1240" cy="180" r="320" fill="url(#sm-neb-a)" />
            <circle cx="240" cy="760" r="340" fill="url(#sm-neb-b)" />
            {TEEN_STARS.map((s, i) => (
              <circle key={i} cx={s.x} cy={s.y} r={s.r} fill="#fff" opacity={s.o} className={s.tw ? "sm-twinkle" : undefined} />
            ))}
            <g stroke="rgba(200,220,255,.18)" strokeWidth="1" fill="none">
              <path d="M1380 820 L1450 760 L1500 840 L1570 800" />
            </g>
          </>
        ) : (
          <>
            <defs>
              <mask id="sm-moon">
                <rect width="1600" height="900" fill="#fff" />
                <circle cx="178" cy="172" r="48" fill="#000" />
              </mask>
            </defs>
            <radialGradient id="sm-moon-glow">
              <stop offset=".55" stopColor="#fff4c4" stopOpacity=".35" />
              <stop offset="1" stopColor="#fff4c4" stopOpacity="0" />
            </radialGradient>
            <circle cx="150" cy="190" r="96" fill="url(#sm-moon-glow)" />
            <circle cx="150" cy="190" r="54" fill="#fff4c4" mask="url(#sm-moon)" />
            {KID_STARS.map((s, i) => (
              <path
                key={i}
                d={fatStar(s.s)}
                transform={`translate(${s.x} ${s.y})`}
                fill={s.c}
                stroke={s.c}
                strokeWidth={s.s * 0.35}
                strokeLinejoin="round"
                opacity=".9"
                className={s.tw ? "sm-twinkle" : undefined}
              />
            ))}
            <g fill="#fff" opacity=".22">
              <ellipse cx="1180" cy="300" rx="120" ry="34" />
              <ellipse cx="1130" cy="285" rx="60" ry="40" />
              <ellipse cx="1220" cy="280" rx="70" ry="44" />
            </g>
            <g fill="#ffe3f1" opacity=".7">
              <ellipse cx="160" cy="900" rx="320" ry="110" />
              <ellipse cx="520" cy="930" rx="300" ry="100" />
              <ellipse cx="900" cy="915" rx="280" ry="96" />
              <ellipse cx="1260" cy="930" rx="320" ry="110" />
              <ellipse cx="1560" cy="900" rx="260" ry="110" />
            </g>
            <g fill="#fff" opacity=".85">
              <ellipse cx="80" cy="930" rx="220" ry="80" />
              <ellipse cx="700" cy="955" rx="260" ry="80" />
              <ellipse cx="1400" cy="955" rx="260" ry="80" />
            </g>
          </>
        )}
      </svg>
    </div>
  );
}
