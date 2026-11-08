"use client";

// 知识图谱画布：分层 DAG（layout.ts 算坐标），SVG 画边、绝对定位的按钮画节点卡。
// - 节点卡：墨色描边（推荐路径上的加粗），内部琥珀浅底按掌握度比例从左往右填，底边一条琥珀细条同比例；选学 = 虚线边。
// - 边：细灰线 + 小箭头；经过被隐藏节点连上的（只看本册时）用虚线；选中节点的进出边换墨色，其余节点淡出。
// - 推荐路径：相邻两步之间有边就把那条边画成琥珀粗线，没有直接边就补一条琥珀虚线。
// - 缩放：CSS transform；"适配窗口 / 缩小 / 放大"三个按钮；外层按缩放后的尺寸撑开，可横向滚动。
// - 卡宽与列距按容器宽度自适应（fitColumns），容器变了重新布局。

import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { assignLayers, fitColumns, layoutGraph, type LayoutEdge, type PlacedNode } from "./layout";
import { STATUS_LABEL, nodeLabel, type GNode } from "./model";
import { Legend, StatusDot, StepBadge } from "./bits";
import { cn } from "@/lib/utils";

const MIN_SCALE = 0.35;
const MAX_SCALE = 1.6;
const STEP = 0.15;
const CARD_H = 68;

const clamp = (v: number, lo: number, hi: number) => Math.max(lo, Math.min(hi, v));

export function GraphCanvas({
  nodes,
  edges,
  path,
  selectedId,
  focusId,
  onSelect,
}: {
  nodes: GNode[];
  edges: LayoutEdge[];
  /** 推荐路径（完整的，含当前看不见的节点；步号按它算） */
  path: string[];
  selectedId: string | null;
  /** 变了就把这个节点滚到可见处 */
  focusId: { id: string; seq: number } | null;
  onSelect: (id: string | null) => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const [boxW, setBoxW] = useState(0);
  const [scale, setScale] = useState(1);
  const [userZoomed, setUserZoomed] = useState(false);
  const [shown, setShown] = useState(false);

  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setBoxW(el.clientWidth));
    ro.observe(el);
    setBoxW(el.clientWidth);
    return () => ro.disconnect();
  }, []);

  const layerCount = useMemo(() => {
    const ly = assignLayers(nodes, edges);
    return Object.values(ly).reduce((m, v) => Math.max(m, v + 1), 0);
  }, [nodes, edges]);

  const layout = useMemo(() => {
    const cols = fitColumns(boxW || 960, layerCount);
    return layoutGraph(nodes, edges, { ...cols, cardH: CARD_H });
  }, [nodes, edges, boxW, layerCount]);

  const fitScale = () => {
    const el = box.current;
    if (!el || !layout.width) return 1;
    return clamp(Math.min(el.clientWidth / layout.width, el.clientHeight / layout.height), MIN_SCALE, 1);
  };
  // 没手动缩放过：宽度放得下就 1，放不下缩到能看清的程度（最小 0.7），其余靠横向滚动
  useEffect(() => {
    if (userZoomed || !boxW || !layout.width) return;
    setScale(clamp(boxW / layout.width, 0.7, 1));
  }, [boxW, layout.width, userZoomed]);

  useEffect(() => {
    const t = window.requestAnimationFrame(() => setShown(true));
    return () => window.cancelAnimationFrame(t);
  }, []);

  // 聚焦：把节点滚进可见区
  useEffect(() => {
    if (!focusId) return;
    const el = box.current?.querySelector<HTMLElement>(`[data-node="${CSS.escape(focusId.id)}"]`);
    el?.scrollIntoView({ block: "nearest", inline: "nearest", behavior: "smooth" });
  }, [focusId, layout]);

  const step = useMemo(() => new Map(path.map((id, i) => [id, i + 1])), [path]);
  const visiblePath = useMemo(() => path.filter((id) => layout.nodes[id]), [path, layout]);

  // 图比视口高 / 宽（如大学 73 个知识点）时，首次画出来把推荐路径第一步滚到视口中间，免得一打开只看到空白的左上角。
  // 只在容器自己里滚（不用 scrollIntoView，免得带着整页滚）；用户手动缩放后不再自动滚。
  const autoScrolled = useRef<string | null>(null);
  useEffect(() => {
    const el = box.current;
    const first = visiblePath[0] ? layout.nodes[visiblePath[0]] : undefined;
    if (!el || !first || userZoomed || !boxW) return;
    const key = `${first.id}:${layout.width}x${layout.height}@${scale}`;
    if (autoScrolled.current === key) return;
    autoScrolled.current = key;
    el.scrollTop = Math.max(0, (first.y + first.h / 2) * scale - el.clientHeight / 2);
    el.scrollLeft = Math.max(0, (first.x + first.w / 2) * scale - el.clientWidth / 2);
  }, [visiblePath, layout, scale, userZoomed, boxW]);
  const pathPairs = useMemo(() => {
    const set = new Set<string>();
    for (let i = 0; i + 1 < visiblePath.length; i++) set.add(`${visiblePath[i]}>${visiblePath[i + 1]}`);
    return set;
  }, [visiblePath]);

  // 选中节点的邻居（用于淡出无关节点）
  const related = useMemo(() => {
    if (!selectedId) return null;
    const s = new Set([selectedId]);
    for (const e of edges) {
      if (e.from === selectedId) s.add(e.to);
      if (e.to === selectedId) s.add(e.from);
    }
    return s;
  }, [selectedId, edges]);

  // 路径上相邻两步之间没有直接边时补的连线
  const extraPath = useMemo(() => {
    const out: { key: string; d: string }[] = [];
    const routed = new Set(layout.edges.map((e) => `${e.from}>${e.to}`));
    for (let i = 0; i + 1 < visiblePath.length; i++) {
      const a = layout.nodes[visiblePath[i]];
      const b = layout.nodes[visiblePath[i + 1]];
      if (!a || !b || routed.has(`${a.id}>${b.id}`)) continue;
      out.push({ key: `${a.id}>${b.id}`, d: connector(a, b) });
    }
    return out;
  }, [layout, visiblePath]);

  const zoom = (next: number) => {
    setUserZoomed(true);
    setScale(clamp(Math.round(next * 100) / 100, MIN_SCALE, MAX_SCALE));
  };

  const W = layout.width;
  const H = layout.height;

  return (
    <div className="flex min-w-0 flex-col">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-line-soft px-4 py-3">
        <Legend />
        <div className="ml-auto flex items-center gap-1.5" role="group" aria-label="缩放">
          <button type="button" className="btn btn-sm" onClick={() => zoom(fitScale())}>
            适配窗口
          </button>
          <button type="button" className="btn btn-sm w-8 px-0" aria-label="缩小" title="缩小" onClick={() => zoom(scale - STEP)} disabled={scale <= MIN_SCALE}>
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden>
              <path d="M5 12h14" />
            </svg>
          </button>
          <span className="w-11 text-center font-mono text-[12px] text-ink-2" aria-live="polite">
            {Math.round(scale * 100)}%
          </span>
          <button type="button" className="btn btn-sm w-8 px-0" aria-label="放大" title="放大" onClick={() => zoom(scale + STEP)} disabled={scale >= MAX_SCALE}>
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden>
              <path d="M5 12h14M12 5v14" />
            </svg>
          </button>
        </div>
      </div>

      <div
        ref={box}
        className={cn("relative h-[62vh] min-h-[360px] overflow-auto transition-opacity duration-150 md:h-[min(72vh,780px)]", shown ? "opacity-100" : "opacity-0")}
        onClick={(e) => {
          if (e.target === e.currentTarget) onSelect(null);
        }}
      >
        <div className="relative" style={{ width: W * scale, height: H * scale }} onClick={(e) => e.target === e.currentTarget && onSelect(null)}>
          <div
            className="absolute left-0 top-0 origin-top-left transition-transform duration-150"
            style={{ width: W, height: H, transform: `scale(${scale})` }}
            onClick={(e) => e.target === e.currentTarget && onSelect(null)}
          >
            <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`} className="absolute left-0 top-0" aria-hidden onClick={() => onSelect(null)}>
              <defs>
                <marker id="kg-arrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto">
                  <path d="M0,0.8 L7,4 L0,7.2 z" fill="var(--btn-line)" />
                </marker>
                <marker id="kg-arrow-ink" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto">
                  <path d="M0,0.8 L7,4 L0,7.2 z" fill="var(--ink)" />
                </marker>
                <marker id="kg-arrow-amber" viewBox="0 0 8 8" refX="6" refY="4" markerWidth="4" markerHeight="4" orient="auto">
                  <path d="M0,0.5 L7,4 L0,7.5 z" fill="var(--amber)" />
                </marker>
              </defs>
              {/* 普通边（推荐路径上的另画） */}
              <g fill="none">
                {layout.edges.map((e) => {
                  const k = `${e.from}>${e.to}`;
                  if (pathPairs.has(k)) return null;
                  const hot = !!selectedId && (e.from === selectedId || e.to === selectedId);
                  const dim = !!related && !hot;
                  return (
                    <path
                      key={k}
                      d={e.d}
                      stroke={hot ? "var(--ink)" : "var(--btn-line)"}
                      strokeWidth={hot ? 1.6 : 1.2}
                      strokeDasharray={e.indirect ? "4 3" : undefined}
                      markerEnd={`url(#${hot ? "kg-arrow-ink" : "kg-arrow"})`}
                      className="transition-opacity duration-150"
                      opacity={dim ? 0.35 : 1}
                    />
                  );
                })}
              </g>
              {/* 推荐路径：琥珀粗线 */}
              <g fill="none" strokeLinecap="round" strokeLinejoin="round">
                {layout.edges
                  .filter((e) => pathPairs.has(`${e.from}>${e.to}`))
                  .map((e) => (
                    <path key={`p-${e.from}>${e.to}`} d={e.d} stroke="var(--amber)" strokeWidth={4} markerEnd="url(#kg-arrow-amber)" />
                  ))}
                {extraPath.map((p) => (
                  <path key={`x-${p.key}`} d={p.d} stroke="var(--amber)" strokeWidth={3} strokeDasharray="2 7" markerEnd="url(#kg-arrow-amber)" />
                ))}
              </g>
            </svg>

            {nodes.map((n) => {
              const p = layout.nodes[n.id];
              if (!p) return null;
              const s = step.get(n.id);
              const onPath = s !== undefined;
              const sel = n.id === selectedId;
              const dim = !!related && !related.has(n.id);
              const pct = Math.round(n.mastery * 100);
              return (
                <button
                  key={n.id}
                  type="button"
                  data-node={n.id}
                  onClick={() => onSelect(sel ? null : n.id)}
                  aria-pressed={sel}
                  aria-label={[
                    nodeLabel(n),
                    n.module_title,
                    STATUS_LABEL[n.status],
                    `掌握度 ${pct}%`,
                    onPath ? `推荐路径第 ${s} 步` : null,
                    n.optional ? "选学" : null,
                  ]
                    .filter(Boolean)
                    .join("，")}
                  className={cn(
                    "absolute flex cursor-pointer flex-col justify-between overflow-hidden rounded-lg bg-panel px-2.5 py-2 text-left text-ink",
                    "transition-[opacity,box-shadow,transform] duration-150 hover:-translate-y-px hover:shadow-[0_4px_12px_rgba(22,33,59,0.12)]",
                    onPath ? "border-2 border-ink" : "border border-ink",
                    n.optional && "border-dashed",
                    sel && "outline-2 outline-offset-2 outline-amber",
                    dim && "opacity-40",
                  )}
                  style={{ left: p.x, top: p.y, width: p.w, height: p.h }}
                >
                  {/* 掌握度填充 */}
                  <span aria-hidden className="pointer-events-none absolute inset-y-0 left-0 bg-amber-soft transition-[width] duration-500" style={{ width: `${pct}%` }} />
                  <span aria-hidden className="pointer-events-none absolute bottom-0 left-0 h-[3px] bg-amber transition-[width] duration-500" style={{ width: `${pct}%` }} />
                  <span className="relative flex w-full min-w-0 items-center gap-1.5 text-[11px] leading-4 text-ink-2">
                    <StatusDot status={n.status} />
                    {n.number && <span className="shrink-0 font-mono text-ink">{n.number}</span>}
                    <span className="min-w-0 truncate">{n.moduleShort}</span>
                    {onPath && <StepBadge n={s} className="ml-auto" />}
                  </span>
                  <span className="relative line-clamp-2 w-full text-[13px] font-bold leading-[1.3]">{n.title}</span>
                </button>
              );
            })}
          </div>
        </div>
      </div>
    </div>
  );
}

/** 两张卡之间补一条连线：b 在右边就右出左进，同列就从右侧绕，b 在左边就左出右进 */
function connector(a: PlacedNode, b: PlacedNode): string {
  const ay = a.y + a.h / 2;
  const by = b.y + b.h / 2;
  if (b.x > a.x + a.w) {
    const x0 = a.x + a.w;
    const x1 = b.x;
    const dx = (x1 - x0) / 2;
    return `M${x0},${ay} C${x0 + dx},${ay} ${x1 - dx},${by} ${x1},${by}`;
  }
  if (Math.abs(b.x - a.x) < 1) {
    const x = a.x + a.w;
    return `M${x},${ay} C${x + 30},${ay} ${x + 30},${by} ${x + 2},${by}`;
  }
  const x0 = a.x;
  const x1 = b.x + b.w;
  const dx = Math.max(24, (x0 - x1) / 2);
  return `M${x0},${ay} C${x0 - dx},${ay} ${x1 + dx},${by} ${x1},${by}`;
}
