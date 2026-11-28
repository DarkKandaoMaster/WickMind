"use client";

// 知识图谱（比赛版施工说明 §5 GET /api/learner/graph）：
// 页头"知识图谱" + 当前学段 · 教材 + "只看本册 / 全部知识点"切换
// → 主栏：图例 + 缩放按钮 + 分层 DAG（components/graph/graph-canvas.tsx，布局见 components/graph/layout.ts）；
//   右栏：推荐路径（path + reasons，第一步"去学这一节"）+ 兴趣偏好（interests，空就不显示）；
// → 点节点开抽屉（先修 / 后继可点跳转，"去学这一节" / "问小灯"都去节页）。
// 只看本册时被滤掉的中间节点沿先修链接到可见祖先（虚线边）。新用户全 0 时节点都不填充，推荐路径仍高亮入门点。

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "@/lib/api";
import { EmptyNote, ErrorLine, PageHead, Skeleton } from "@/components/ui-kit";
import { GraphCanvas } from "@/components/graph/graph-canvas";
import { visibleSubgraph, type LayoutEdge } from "@/components/graph/layout";
import { normalizeGraph, type GraphData } from "@/components/graph/model";
import { NodeDrawer } from "@/components/graph/node-drawer";
import { InterestCard, PathCard } from "@/components/graph/side-cards";
import { shortVolume, stageOf, textbookOf, useCatalog } from "@/store/catalog";
import { learningKey, useLearning } from "@/store/learning";
import { cn } from "@/lib/utils";
import { useGameStyle } from "@/components/game/stage";
import { StarMapView } from "@/components/game/star-map";

type Scope = "textbook" | "all";

/** 游戏版：K12 学段（profile.scene_style 有值）换成"知识星图"（components/game/star-map.tsx）；大学照旧 */
export default function GraphPage() {
  const gameStyle = useGameStyle();
  return gameStyle ? <StarMapView gameStyle={gameStyle} /> : <ClassicGraphPage />;
}

function ClassicGraphPage() {
  const ready = useLearning((s) => s.ready);
  const stageId = useLearning((s) => s.stageId);
  const packId = useLearning((s) => s.packId);
  const profileId = useLearning((s) => s.profileId);
  const textbookId = useLearning((s) => s.textbookId);
  const catalog = useCatalog((s) => s.catalog);
  const loadCatalog = useCatalog((s) => s.load);
  const key = learningKey({ packId, profileId, textbookId });

  const [data, setData] = useState<GraphData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [scope, setScope] = useState<Scope | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [focus, setFocus] = useState<{ id: string; seq: number } | null>(null);
  const seq = useRef(0);

  useEffect(() => {
    void loadCatalog();
  }, [loadCatalog]);

  useEffect(() => {
    if (!ready || !profileId) return;
    let alive = true;
    setData(null);
    setError(null);
    setScope(null);
    setSelected(null);
    api
      .graph({ packId, profileId, textbookId })
      .then((g) => alive && setData(normalizeGraph(g)))
      .catch((e: Error) => alive && setError(e.message || "知识图谱加载失败"));
    return () => {
      alive = false;
    };
    // key 已经包含 pack / profile / textbook
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ready, key]);

  const inBook = useMemo(() => data?.nodes.filter((n) => n.in_textbook).length ?? 0, [data]);
  // 默认：本册有对应知识点、且不是全部 → 只看本册；否则全部
  const effScope: Scope = scope ?? (data && data.hasTextbook && inBook < data.nodes.length ? "textbook" : "all");

  const view = useMemo(() => {
    if (!data) return null;
    if (effScope === "textbook" && data.hasTextbook) return visibleSubgraph(data.nodes, data.edges, (n) => n.in_textbook);
    return { nodes: data.nodes, edges: data.edges.map<LayoutEdge>((e) => ({ ...e, indirect: false })) };
  }, [data, effScope]);

  const pick = useCallback(
    (id: string) => {
      if (!data?.byId.has(id)) return;
      if (view && !view.nodes.some((n) => n.id === id)) setScope("all");
      setSelected(id);
      seq.current += 1;
      setFocus({ id, seq: seq.current });
    },
    [data, view],
  );
  const close = useCallback(() => setSelected(null), []);

  const st = stageOf(stageId, catalog);
  const tb = textbookOf(textbookId, catalog);
  const mastered = data?.nodes.filter((n) => n.status === "mastered").length ?? 0;
  const sub = [
    st ? `${st.name}${st.grades ? `（${st.grades}）` : ""}` : null,
    tb ? `${tb.short} ${shortVolume(tb.volume)}${tb.title ? `《${tb.title}》` : ""}` : null,
    data ? `已掌握 ${mastered} / ${data.nodes.length} 个知识点` : null,
  ]
    .filter(Boolean)
    .join(" · ");

  const selNode = selected ? (data?.byId.get(selected) ?? null) : null;
  const selStep = selected && data ? data.path.indexOf(selected) + 1 || undefined : undefined;

  return (
    <div className="flex flex-1 flex-col gap-4 p-4 md:p-6">
      <PageHead
        title="知识图谱"
        sub={sub || (ready ? null : "正在确定学段…")}
        actions={
          data && data.nodes.length > 0 ? (
            <ScopeSwitch
              value={effScope}
              onChange={(v) => setScope(v)}
              bookCount={inBook}
              allCount={data.nodes.length}
              bookDisabled={!data.hasTextbook}
            />
          ) : null
        }
      />

      {error ? (
        <ErrorLine>知识图谱加载失败：{error}</ErrorLine>
      ) : !data || !view ? (
        <div className="flex flex-wrap items-start gap-4 md:gap-6">
          <Skeleton className="h-[62vh] min-h-[360px] min-w-0 flex-[999_1_560px] md:h-[min(72vh,780px)]" />
          <div className="flex flex-[1_1_272px] flex-col gap-4 md:flex-[0_0_272px]">
            <Skeleton className="h-64" />
            <Skeleton className="h-28" />
          </div>
        </div>
      ) : data.nodes.length === 0 ? (
        <EmptyNote>这个学段还没有知识点。</EmptyNote>
      ) : (
        <div className="flex flex-wrap items-start gap-4 md:gap-6">
          <section aria-label="知识点关系图" className="panel min-w-0 flex-[999_1_560px] overflow-hidden">
            <GraphCanvas
              key={effScope}
              nodes={view.nodes}
              edges={view.edges}
              path={data.path}
              selectedId={selected}
              focusId={focus}
              onSelect={(id) => setSelected(id)}
            />
            {effScope === "textbook" && (
              <p className="m-0 border-t border-line-soft px-4 py-2.5 text-[12px] text-ink-2">
                只显示本册涉及的 {view.nodes.length} 个知识点；虚线 = 中间隔着本册没有的先修。
              </p>
            )}
          </section>
          <aside aria-label="推荐与兴趣" className="flex min-w-0 flex-[1_1_272px] flex-col gap-4 md:flex-[0_0_272px]">
            <PathCard data={data} selectedId={selected} onPick={pick} />
            <InterestCard data={data} onPick={pick} />
          </aside>
        </div>
      )}

      {data && selNode && <NodeDrawer key="drawer" data={data} node={selNode} pathStep={selStep} onClose={close} onPick={pick} />}
    </div>
  );
}

function ScopeSwitch({
  value,
  onChange,
  bookCount,
  allCount,
  bookDisabled,
}: {
  value: Scope;
  onChange: (v: Scope) => void;
  bookCount: number;
  allCount: number;
  bookDisabled: boolean;
}) {
  const opts: { v: Scope; label: string; n: number; disabled?: boolean }[] = [
    { v: "textbook", label: "只看本册", n: bookCount, disabled: bookDisabled },
    { v: "all", label: "全部知识点", n: allCount },
  ];
  return (
    <div role="group" aria-label="显示范围" className="inline-flex rounded-md border border-btn-line bg-panel p-0.5">
      {opts.map((o) => {
        const on = value === o.v;
        return (
          <button
            key={o.v}
            type="button"
            aria-pressed={on}
            disabled={o.disabled}
            title={o.disabled ? "当前教材没有对应到知识点" : undefined}
            onClick={() => onChange(o.v)}
            className={cn(
              "flex h-8 cursor-pointer items-center gap-1.5 rounded-[4px] border-0 px-3 text-[13px] transition-colors duration-150 disabled:cursor-default disabled:opacity-50",
              on ? "bg-ink font-medium text-white" : "bg-transparent text-ink hover:bg-chip",
            )}
          >
            {o.label}
            <span className={cn("font-mono text-[11px]", on ? "text-on-ink-2" : "text-ink-2")}>{o.n}</span>
          </button>
        );
      })}
    </div>
  );
}
