"use client";

// /graph（K12，profile.scene_style 有值）："知识星图"。数据与交互和方格纸版一样（GET /api/learner/graph → components/graph/model.ts，
// "只看本册"用 layout.ts 的 visibleSubgraph），只换表现层：
// - 整屏星空画布（components/graph/star-canvas.tsx）；
// - 顶部 HUD：回家、彩带"知识星图"（副标题 = 点亮几颗）、星星计数（同首页：闯关星星合计，没有就用练习星星）；
// - 右侧游戏面板（手机上是底部可展开的抽屉）："只看本册 / 全部"两个药丸、小灯推荐的路线（每站一句理由）、我的兴趣、图例；
// - 点星球 → 面板换成星球卡：模块、标题、掌握度环、深度 / 本册 / 选学标签、推荐理由、先修 / 后继（点了跳过去）、
//   "去闯这一关"（本册里第一节映射到它的课，lessonHref）、"问小灯"（这一节的上课会话开实时通话；不能通话时进这一关）。

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import type { SceneStyle } from "@/lib/game";
import { lessonHref } from "@/lib/lesson";
import { stopVoice } from "@/lib/voice";
import { findLesson, useCourse } from "@/store/course";
import { shortVolume, textbookOf, useCatalog } from "@/store/catalog";
import { learningKey, useLearning } from "@/store/learning";
import { visibleSubgraph, type LayoutEdge } from "@/components/graph/layout";
import { STATUS_LABEL, neighbors, normalizeGraph, type GNode, type GraphData } from "@/components/graph/model";
import { StarCanvas, type Inset } from "@/components/graph/star-canvas";
import { moduleColor } from "@/components/graph/star-layout";
import { GameRoot } from "./stage";
import { Hud, Ribbon, RoundButton, StarPill } from "./hud";
import { CloseIcon, HomeIcon, LampFigure, StarIcon } from "./icons";
import { CallSheet, useLampCall } from "./lamp-guide";
import { cn } from "@/lib/utils";

type Scope = "textbook" | "all";

function useNarrow(q = "(max-width: 760px)") {
  const [m, setM] = useState(false);
  useEffect(() => {
    const mq = window.matchMedia(q);
    const on = () => setM(mq.matches);
    on();
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, [q]);
  return m;
}

export function StarMapView({ gameStyle }: { gameStyle: SceneStyle }) {
  const router = useRouter();
  const teen = gameStyle === "teen";
  const ready = useLearning((s) => s.ready);
  const packId = useLearning((s) => s.packId);
  const profileId = useLearning((s) => s.profileId);
  const textbookId = useLearning((s) => s.textbookId);
  const key = learningKey({ packId, profileId, textbookId });
  const catalog = useCatalog((s) => s.catalog);
  const loadCatalog = useCatalog((s) => s.load);
  const textbook = useCourse((s) => s.textbook);
  const loadTextbook = useCourse((s) => s.loadTextbook);
  const narrow = useNarrow();
  const short = useNarrow("(max-height: 820px)");

  const [data, setData] = useState<GraphData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [scope, setScope] = useState<Scope | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [focus, setFocus] = useState<{ id: string; seq: number } | null>(null);
  const [sheetOpen, setSheetOpen] = useState(false);
  const seq = useRef(0);

  useEffect(() => {
    void loadCatalog();
    void loadTextbook(true);
  }, [loadCatalog, loadTextbook]);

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
      .catch((e: Error) => alive && setError(e.message || "知识星图加载失败"));
    return () => {
      alive = false;
    };
    // key 已经包含 pack / profile / textbook
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ready, key]);

  const inBook = useMemo(() => data?.nodes.filter((n) => n.in_textbook).length ?? 0, [data]);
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

  const stars = useMemo(() => (textbook ? textbook.units.reduce((n, u) => n + (u.stars ?? 0), 0) : 0), [textbook]);
  const tb = textbookOf(textbookId, catalog);
  const tbLabel = tb ? [tb.short, shortVolume(tb.volume)].filter(Boolean).join(" ") : "";
  const lit = view?.nodes.filter((n) => n.status === "mastered").length ?? 0;

  const selNode = selected ? (data?.byId.get(selected) ?? null) : null;
  const colorIndex = useMemo(() => {
    const out: Record<string, number> = {};
    for (const n of data?.nodes ?? []) if (!(n.module in out)) out[n.module] = Object.keys(out).length;
    return out;
  }, [data]);

  // 去闯这一关：本册里第一节映射到这个知识点的课
  const lessonOf = useCallback(
    (id: string) => {
      const hit = findLesson(textbook, { topicId: id });
      return lessonHref(id, { textbookId, lessonId: hit?.lesson.id ?? null });
    },
    [textbook, textbookId],
  );
  const lessonLabel = (id: string) => {
    const hit = findLesson(textbook, { topicId: id });
    return hit ? `${hit.unit.number} · ${hit.lesson.number} ${hit.lesson.title}` : null;
  };
  const go = (href: string) => {
    stopVoice();
    router.push(href);
  };

  // 问小灯：这一节的上课会话开实时通话
  const callTopic = useRef<string | null>(null);
  const sessionFor = useCallback(async () => {
    const id = callTopic.current;
    if (!id) return null;
    const hit = findLesson(useCourse.getState().textbook, { topicId: id });
    try {
      const s = await api.createSession({ topic_id: id, textbook_id: textbookId, lesson_id: hit?.lesson.id ?? null });
      return s.id;
    } catch {
      return null;
    }
  }, [textbookId]);
  const { call, start, close, blocked } = useLampCall(sessionFor);
  const [toast, setToast] = useState<string | null>(null);
  const ask = (id: string) => {
    if (blocked) {
      go(lessonOf(id));
      return;
    }
    callTopic.current = id;
    void start().then((err) => err && setToast(err));
  };
  useEffect(() => {
    if (!toast) return;
    const t = window.setTimeout(() => setToast(null), 3000);
    return () => window.clearTimeout(t);
  }, [toast]);

  const panelW = short ? 320 : 344;
  const inset: Inset = narrow
    ? { top: 76, right: 12, bottom: 84, left: 12 }
    : { top: short ? 78 : 96, right: panelW + 36, bottom: 76, left: 28 };

  return (
    <GameRoot gameStyle={gameStyle} className="sm-page">
      {view && data && view.nodes.length > 0 ? (
        <StarCanvas
          key={effScope}
          nodes={view.nodes}
          edges={view.edges}
          path={data.path}
          selectedId={selected}
          focus={focus}
          onSelect={(id) => {
            setSelected(id);
            if (id) setSheetOpen(true);
          }}
          gameStyle={gameStyle}
          outOfBookSmall={effScope === "all" && data.hasTextbook}
          inset={inset}
          colorIndex={colorIndex}
        />
      ) : (
        <div className={cn("sm-root", teen ? "sm-teen" : "sm-kid", "sm-shown")}>
          <div className="g-toast" role="status">
            {error ? `知识星图没加载出来：${error}` : data && data.nodes.length === 0 ? "这个学段还没有知识点。" : "正在点亮星星…"}
          </div>
        </div>
      )}

      <Hud>
        <RoundButton label="回到小灯的家" onClick={() => go("/")}>
          <HomeIcon />
        </RoundButton>
        <div className="g-hud-mid">
          <Ribbon title="知识星图" sub={view ? `点亮了 ${lit} / ${view.nodes.length} 颗星球${tbLabel && effScope === "textbook" ? ` · ${tbLabel}` : ""}` : tbLabel || null} />
        </div>
        <StarPill value={stars} />
      </Hud>

      {data && view && (
        <aside
          className={cn("sm-panel", narrow && "is-narrow", narrow && (sheetOpen || selNode) && "is-open")}
          style={narrow ? undefined : { width: panelW }}
          aria-label={selNode ? "星球详情" : "推荐路线与兴趣"}
        >
          {narrow && !selNode && (
            <button type="button" className="sm-handle" onClick={() => setSheetOpen((o) => !o)} aria-expanded={sheetOpen}>
              <i aria-hidden />
              <span>
                小灯推荐的路线 · {data.path.length} 站{sheetOpen ? "" : "（点开看看）"}
              </span>
            </button>
          )}
          {selNode ? (
            <PlanetCard
              key={selNode.id}
              data={data}
              node={selNode}
              teen={teen}
              colorIndex={colorIndex[selNode.module] ?? 0}
              step={data.path.indexOf(selNode.id) + 1 || undefined}
              onClose={() => setSelected(null)}
              onPick={pick}
              onGo={() => go(lessonOf(selNode.id))}
              onAsk={() => ask(selNode.id)}
              askLabel={blocked ? "去问小灯" : "问小灯"}
              lesson={lessonLabel(selNode.id)}
            />
          ) : (
            <div className="sm-panel-body">
              <div className="sm-scope" role="group" aria-label="显示范围">
                <button type="button" aria-pressed={effScope === "textbook"} disabled={!data.hasTextbook} onClick={() => setScope("textbook")} title={data.hasTextbook ? undefined : "当前教材没有对应到知识点"}>
                  只看本册 <small>{inBook}</small>
                </button>
                <button type="button" aria-pressed={effScope === "all"} onClick={() => setScope("all")}>
                  全部 <small>{data.nodes.length}</small>
                </button>
              </div>
              <PathList data={data} teen={teen} onPick={pick} onGo={(id) => go(lessonOf(id))} />
              <Interests data={data} onPick={pick} />
              <Legend teen={teen} />
            </div>
          )}
        </aside>
      )}

      {toast && (
        <div className="g-toast" role="status">
          {toast}
        </div>
      )}
      <CallSheet call={call} onClose={close} />
    </GameRoot>
  );
}

// ---------------------------------------------------------------- 面板：推荐路线

function PathList({ data, teen, onPick, onGo }: { data: GraphData; teen: boolean; onPick: (id: string) => void; onGo: (id: string) => void }) {
  const steps = data.path.map((id) => data.byId.get(id)!).filter(Boolean);
  return (
    <section className="sm-sec" aria-labelledby="sm-path-title">
      <h3 id="sm-path-title">
        <span className="sm-sec-ic" aria-hidden>
          <LampFigure />
        </span>
        小灯推荐的路线
        {steps.length > 0 && <small>{steps.length} 站</small>}
      </h3>
      {steps.length === 0 ? (
        <p className="sm-empty">{teen ? "本学段的知识点都点亮了，可以去挑战选学内容。" : "星球全都点亮啦！去挑战选学的星球吧～"}</p>
      ) : (
        <ol className="sm-path">
          {steps.map((n, i) => (
            <li key={n.id} className={cn(i === 0 && "is-first")}>
              <span className="sm-step" aria-hidden>
                {i + 1}
              </span>
              <div className="sm-step-body">
                <button type="button" className="sm-step-title" onClick={() => onPick(n.id)}>
                  {n.title}
                  <em className={cn("sm-st", `st-${n.status}`)}>{STATUS_LABEL[n.status]}</em>
                </button>
                {data.reasons[n.id] && <p>{data.reasons[n.id]}</p>}
                {i === 0 && (
                  <button type="button" className="g-btn sm" onClick={() => onGo(n.id)}>
                    从这里出发
                  </button>
                )}
              </div>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}

function Interests({ data, onPick }: { data: GraphData; onPick: (id: string) => void }) {
  const { topics, modalities } = data.interests;
  return (
    <section className="sm-sec" aria-labelledby="sm-int-title">
      <h3 id="sm-int-title">
        <span className="sm-sec-ic heart" aria-hidden>
          ♥
        </span>
        我的兴趣
      </h3>
      {!topics.length && !modalities.length ? (
        <p className="sm-empty">多问问小灯、点名想玩的方式（看动画、考考我），这里会记下你最喜欢的星球。</p>
      ) : (
        <div className="sm-tags">
          {topics.map((t, i) =>
            t.id ? (
              <button key={`${t.id}-${i}`} type="button" className="sm-tag" onClick={() => onPick(t.id!)}>
                {t.label}
              </button>
            ) : (
              <span key={`${t.label}-${i}`} className="sm-tag">
                {t.label}
              </span>
            ),
          )}
          {modalities.map((m, i) => (
            <span key={m} className={cn("sm-tag mode", i === 0 && "top")}>
              {m}
            </span>
          ))}
        </div>
      )}
    </section>
  );
}

function Legend({ teen }: { teen: boolean }) {
  const items: { k: string; label: string }[] = [
    { k: "lit", label: teen ? "已掌握" : "点亮了" },
    { k: "half", label: teen ? "学习中" : "正在点亮" },
    { k: "stone", label: teen ? "未开始" : "等你探索" },
    { k: "opt", label: "选学" },
  ];
  return (
    <div className="sm-legend" aria-label="图例">
      {items.map((it) => (
        <span key={it.k}>
          <i className={`lg-${it.k}`} aria-hidden />
          {it.label}
        </span>
      ))}
      <span>
        <i className="lg-path" aria-hidden />
        推荐路线
      </span>
    </div>
  );
}

// ---------------------------------------------------------------- 星球卡

function PlanetCard({
  data,
  node,
  teen,
  colorIndex,
  step,
  onClose,
  onPick,
  onGo,
  onAsk,
  askLabel,
  lesson,
}: {
  data: GraphData;
  node: GNode;
  teen: boolean;
  colorIndex: number;
  step?: number;
  onClose: () => void;
  onPick: (id: string) => void;
  onGo: () => void;
  onAsk: () => void;
  askLabel: string;
  /** 本册里对应的课（"第一章 · 1.1 人工智能的起源"），不在本册为 null */
  lesson: string | null;
}) {
  const head = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    head.current?.focus({ preventScroll: true });
  }, [node.id]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const { prereqs, next } = neighbors(data, node.id);
  const reason = data.reasons[node.id];
  const pct = Math.round(node.mastery * 100);
  const c = moduleColor(colorIndex, teen ? "teen" : "kid");
  const R = 44;
  const C = 2 * Math.PI * R;

  return (
    <div className="sm-card" role="dialog" aria-modal="false" aria-labelledby="sm-card-title">
      <button type="button" className="g-close" onClick={onClose} aria-label="关闭" title="关闭">
        <CloseIcon />
      </button>
      <span className="sm-card-mod" style={{ background: teen ? undefined : c.dark, color: teen ? c.light : undefined }}>
        {node.moduleShort || node.module_title}
      </span>
      <h2 id="sm-card-title" ref={head} tabIndex={-1}>
        {node.title}
      </h2>
      <div className="sm-card-top">
        <div className="sm-ring" role="img" aria-label={`掌握度 ${pct}%`}>
          <svg viewBox="0 0 108 108">
            <circle cx="54" cy="54" r={R} fill="none" className="sm-ring-track" strokeWidth="10" />
            <circle
              cx="54"
              cy="54"
              r={R}
              fill="none"
              stroke={teen ? "#ffc870" : "#ffc93c"}
              strokeWidth="10"
              strokeLinecap="round"
              strokeDasharray={`${Math.max(0.001, node.mastery) * C} ${C}`}
              transform="rotate(-90 54 54)"
            />
            <circle cx="54" cy="54" r="30" fill={node.status === "new" ? (teen ? "#3c4556" : "#b3aac8") : c.base} />
            <ellipse cx="45" cy="44" rx="9" ry="5" fill="#fff" opacity=".5" transform="rotate(-30 45 44)" />
          </svg>
          <b>{pct}%</b>
        </div>
        <div className="sm-card-meta">
          <span className={cn("sm-st big", `st-${node.status}`)}>{STATUS_LABEL[node.status]}</span>
          <span className="sm-chips">
            {node.depth && <span className="sm-chip">{node.depth}</span>}
            {node.in_textbook && <span className="sm-chip">本册</span>}
            {node.optional && <span className="sm-chip dashed">选学</span>}
          </span>
        </div>
      </div>
      {(reason || step) && (
        <p className="sm-reason">
          {step ? <span className="sm-step small">{step}</span> : <StarIcon />}
          <span>
            {step ? `推荐路线第 ${step} 站` : "小灯的建议"}
            {reason ? `：${reason}` : ""}
          </span>
        </p>
      )}
      <p className="sm-lesson">
        <b>{teen ? "本册位置" : "在课本里"}</b>
        {lesson ?? (teen ? "本册没有这一节，可以直接进入学习" : "这本书里没有这一课，也可以直接去闯")}
      </p>
      <Rel title="先去这些星球" empty="没有先修，可以直接出发" items={prereqs} onPick={onPick} />
      <Rel title="点亮后可以飞往" empty="这是这条航线的终点" items={next} onPick={onPick} />
      <div className="sm-card-acts">
        <button type="button" className="g-btn" onClick={onGo}>
          去闯这一关
        </button>
        <button type="button" className="g-btn alt" onClick={onAsk}>
          {askLabel}
        </button>
      </div>
    </div>
  );
}

function Rel({ title, empty, items, onPick }: { title: string; empty: string; items: GNode[]; onPick: (id: string) => void }) {
  return (
    <section className="sm-rel">
      <h4>{title}</h4>
      {items.length === 0 ? (
        <p className="sm-empty">{empty}</p>
      ) : (
        <div className="sm-tags">
          {items.map((n) => (
            <button key={n.id} type="button" className={cn("sm-tag", `st-${n.status}`)} onClick={() => onPick(n.id)}>
              <i aria-hidden />
              {n.title}
            </button>
          ))}
        </div>
      )}
    </section>
  );
}
