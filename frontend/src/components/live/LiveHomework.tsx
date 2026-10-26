"use client";

// 课堂里的作业：课前作业按题的全班答题情况 + 小灯一句点评；下课前布置课后作业。
// - useHomeworkBoard：本班作业列表 + 选中的一份 + 按题统计（GET /api/teacher/assignments/{id}/questions?comment=0|1），
//   状态放在 TeacherLive，课堂小窗"作业"标签（HomeworkPanel，小号）与主屏 assignment 视图（HomeworkProjection，大号）看的是同一份。
// - 统计口径在后端 assignments/stats.py：练习按 quiz_result.items 每人第一次作答；编程题算一题，全部用例通过才算对；items 最差在前。
// - 后端还没有按题统计接口（旧版本，404 Not Found / 405）时显示"暂时取不到"，不报错。
// - 视觉与随堂题结算同一体系：琥珀 = 答对的部分，墨色文字；不用红绿（这是全班统计，不是某个人的结算）。

import { useCallback, useEffect, useMemo, useState, type CSSProperties } from "react";
import {
  liveApi,
  liveErrorText,
  liveStatus,
  ratePct,
  type HwAssignment,
  type HwKind,
  type HwQuestionItem,
  type HwQuestionStats,
  type HwSyllabus,
} from "@/lib/api-live";
import { LiveMascot, MONO } from "./tokens";

// ---------------------------------------------------------------- 数据

type StatsState = "idle" | "loading" | "ready" | "missing" | "error";

export interface HomeworkBoard {
  list: HwAssignment[] | null;
  listError: string | null;
  selectedId: string | null;
  selected: HwAssignment | null;
  stats: HwQuestionStats | null;
  state: StatsState;
  error: string | null;
  commentBusy: boolean;
  select: (id: string) => void;
  refresh: () => Promise<void>;
  askComment: () => Promise<void>;
  reloadList: (pick?: string) => Promise<void>;
}

/** 后端没有这个路由（FastAPI 默认 404 "Not Found"）或方法不对 */
function routeMissing(e: unknown): boolean {
  const st = liveStatus(e);
  return st === 405 || (st === 404 && e instanceof Error && /^not found$/i.test(e.message.trim()));
}

/** 默认选哪份：最近一份课前预习 → 最近一份 */
function defaultPick(list: HwAssignment[]): string | null {
  return (list.find((a) => a.kind === "preview") ?? list[0])?.id ?? null;
}

export function useHomeworkBoard(classId: string | null, enabled: boolean): HomeworkBoard {
  const [list, setList] = useState<HwAssignment[] | null>(null);
  const [listError, setListError] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [stats, setStats] = useState<HwQuestionStats | null>(null);
  const [state, setState] = useState<StatsState>("idle");
  const [error, setError] = useState<string | null>(null);
  const [commentBusy, setCommentBusy] = useState(false);

  const reloadList = useCallback(
    async (pick?: string) => {
      if (!classId) return;
      try {
        const all = await liveApi.assignments(classId);
        const rows = all.filter((a) => !a.archived && (!a.class || a.class.id === classId));
        setList(rows);
        setListError(null);
        setSelectedId((cur) => (pick && rows.some((a) => a.id === pick) ? pick : cur && rows.some((a) => a.id === cur) ? cur : defaultPick(rows)));
      } catch (e) {
        setListError(liveErrorText(e));
      }
    },
    [classId],
  );

  useEffect(() => {
    if (enabled && classId) void reloadList();
  }, [enabled, classId, reloadList]);

  const load = useCallback(async (id: string, comment: boolean) => {
    if (comment) setCommentBusy(true);
    else setState((s) => (s === "ready" ? s : "loading"));
    try {
      const r = await liveApi.assignmentQuestions(id, comment);
      setStats((prev) => (prev && prev.assignment_id === id && !r.comment && prev.comment ? { ...r, comment: prev.comment, comment_source: prev.comment_source } : r));
      setState("ready");
      setError(null);
    } catch (e) {
      if (routeMissing(e)) {
        setState("missing");
        setError(null);
      } else if (comment) {
        setError(`小灯没点评成：${liveErrorText(e)}`);
      } else {
        setState("error");
        setError(liveErrorText(e));
      }
    } finally {
      if (comment) setCommentBusy(false);
    }
  }, []);

  useEffect(() => {
    if (!selectedId) {
      setStats(null);
      setState("idle");
      return;
    }
    setStats((s) => (s && s.assignment_id === selectedId ? s : null));
    setState("loading");
    void load(selectedId, false);
  }, [selectedId, load]);

  const selected = useMemo(() => list?.find((a) => a.id === selectedId) ?? null, [list, selectedId]);

  return {
    list,
    listError,
    selectedId,
    selected,
    stats: stats && stats.assignment_id === selectedId ? stats : null,
    state,
    error,
    commentBusy,
    select: setSelectedId,
    refresh: async () => {
      if (selectedId) await load(selectedId, false);
    },
    askComment: async () => {
      if (selectedId) await load(selectedId, true);
    },
    reloadList,
  };
}

// ---------------------------------------------------------------- 展示件

const TYPE_LABEL: Record<string, string> = {
  choice: "选择",
  truefalse: "判断",
  match: "连线",
  order: "排序",
  fill: "填空",
  tree_order: "点树",
  steps: "手工模拟",
};

export function itemTypeLabel(it: HwQuestionItem): string {
  if (it.kind === "code") return "编程";
  return TYPE_LABEL[it.type ?? ""] ?? "练习";
}

export function kindText(kind: string): string {
  return kind === "preview" ? "课前预习" : "作业";
}

/** 全部作答里答对的比例（各题 correct / answered 之和） */
export function overallRate(items: HwQuestionItem[]): number | null {
  const a = items.reduce((s, i) => s + i.answered, 0);
  return a > 0 ? items.reduce((s, i) => s + i.correct, 0) / a : null;
}

/** 每题正确率横条（最差在前，后端已排好）；sm = 小窗，xl = 主屏投影 */
export function RateBars({ items, size = "sm", limit }: { items: HwQuestionItem[]; size?: "sm" | "xl"; limit?: number }) {
  const xl = size === "xl";
  const shown = limit ? items.slice(0, limit) : items;
  return (
    <ul style={{ listStyle: "none", margin: 0, padding: 0, display: "flex", flexDirection: "column", gap: xl ? 16 : 8 }}>
      {shown.map((it) => {
        const pct = ratePct(it.correct_rate);
        return (
          <li key={it.key} style={{ display: "flex", flexDirection: "column", gap: xl ? 6 : 3, minWidth: 0 }}>
            <div style={{ display: "flex", alignItems: "baseline", gap: xl ? 12 : 6, minWidth: 0 }}>
              <span style={{ flex: "none", fontSize: xl ? 16 : 11, padding: xl ? "2px 10px" : "1px 6px", borderRadius: 4, background: "var(--chip)", color: "var(--ink-2)" }}>{itemTypeLabel(it)}</span>
              <span title={it.stem} style={{ flex: 1, minWidth: 0, fontSize: xl ? 22 : 12.5, fontWeight: xl ? 500 : 400, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                {it.stem}
              </span>
              <span style={{ flex: "none", fontFamily: MONO, fontVariantNumeric: "tabular-nums", fontSize: xl ? 26 : 13, fontWeight: 700 }}>{pct === null ? "–" : `${pct}%`}</span>
            </div>
            <div style={{ display: "flex", alignItems: "center", gap: xl ? 12 : 6 }}>
              <span style={{ flex: 1, minWidth: 0, height: xl ? 18 : 8, borderRadius: 3, background: "var(--track)", overflow: "hidden" }}>
                <span style={{ display: "block", height: "100%", width: `${pct ?? 0}%`, minWidth: pct ? 3 : 0, background: "var(--amber)", borderRadius: 3, transition: "width 400ms ease" }} />
              </span>
              <span style={{ flex: "none", fontFamily: MONO, fontSize: xl ? 16 : 11, color: "var(--ink-2)", whiteSpace: "nowrap" }}>
                {it.correct}/{it.answered} 人
              </span>
            </div>
          </li>
        );
      })}
    </ul>
  );
}

function CommentBox({ text, busy, size = "sm" }: { text: string | null; busy: boolean; size?: "sm" | "xl" }) {
  const xl = size === "xl";
  return (
    <div style={{ display: "flex", gap: xl ? 12 : 8, alignItems: "flex-start", background: "var(--amber-soft)", borderRadius: 8, padding: xl ? "16px 18px" : "8px 10px" }}>
      <LiveMascot size={xl ? 32 : 20} />
      <div style={{ fontSize: xl ? 20 : 12.5, lineHeight: 1.6, color: "var(--amber-deep)" }}>{busy ? "小灯在看大家的答题情况…" : text}</div>
    </div>
  );
}

// ---------------------------------------------------------------- 小窗"作业"标签

const sBtn = (compact: boolean): CSSProperties => ({
  height: compact ? 30 : 32,
  padding: "0 10px",
  borderRadius: 6,
  border: "1px solid var(--btn-line)",
  background: "var(--panel)",
  color: "var(--ink)",
  fontFamily: "inherit",
  fontSize: 12.5,
  cursor: "pointer",
  flex: "none",
  whiteSpace: "nowrap",
});
const sPrimary = (compact: boolean): CSSProperties => ({ ...sBtn(compact), border: 0, background: "var(--ink)", color: "#FFFFFF" });
const sField: CSSProperties = {
  width: "100%",
  minWidth: 0,
  boxSizing: "border-box",
  height: 32,
  padding: "0 8px",
  borderRadius: 6,
  border: "1px solid var(--btn-line)",
  background: "var(--panel)",
  fontFamily: "inherit",
  fontSize: 13,
  color: "var(--ink)",
};
const sLabel: CSSProperties = { fontSize: 12, fontWeight: 500, color: "var(--ink-2)" };

interface PanelProps {
  board: HomeworkBoard;
  classId: string;
  compact: boolean;
  onProject: () => void;
}

export function HomeworkPanel({ board, classId, compact, onProject }: PanelProps) {
  const [mode, setMode] = useState<"stats" | "new">("stats");
  const { list, stats, state } = board;
  const pad = compact ? 10 : 12;

  if (mode === "new") {
    return (
      <HomeworkForm
        classId={classId}
        defaultTopicId={board.selected?.topic?.id ?? null}
        compact={compact}
        onCancel={() => setMode("stats")}
        onCreated={(a) => {
          void board.reloadList(a.id);
          setMode("stats");
        }}
      />
    );
  }

  return (
    <div style={{ flex: 1, minHeight: 0, display: "flex", flexDirection: "column" }}>
      <div style={{ flex: "none", display: "flex", gap: 6, alignItems: "center", padding: `${pad}px ${pad}px 0` }}>
        <label htmlFor="hw-pick" style={{ position: "absolute", width: 1, height: 1, overflow: "hidden", clip: "rect(0 0 0 0)" }}>
          选一份作业
        </label>
        <select id="hw-pick" value={board.selectedId ?? ""} onChange={(e) => board.select(e.target.value)} disabled={!list?.length} style={{ ...sField, flex: 1 }}>
          {!list?.length && <option value="">{list ? "本班还没有作业" : board.listError ? "作业列表取不到" : "正在取作业…"}</option>}
          {(list ?? []).map((a) => (
            <option key={a.id} value={a.id}>
              {a.title || `${kindText(a.kind)} · ${a.topic?.number ?? ""} ${a.topic?.title ?? ""}`}
              {a.summary ? `（完成 ${a.summary.done + a.summary.late}/${a.summary.total}）` : ""}
            </option>
          ))}
        </select>
        <button type="button" onClick={() => void board.refresh()} disabled={!board.selectedId} style={sBtn(compact)} title="重新统计">
          刷新
        </button>
      </div>

      <div style={{ flex: 1, minHeight: 0, overflowY: "auto", padding: pad, display: "flex", flexDirection: "column", gap: 10 }}>
        {board.listError && !list && <div style={{ fontSize: 12.5, color: "var(--ink-2)" }}>作业列表暂时取不到：{board.listError}</div>}
        {list && !list.length && <div style={{ fontSize: 13, color: "var(--ink-2)", lineHeight: 1.7 }}>本班还没有布置过作业。下课前可以在下面布置一份课后作业。</div>}
        {board.selectedId && state === "loading" && !stats && <div style={{ fontSize: 13, color: "var(--ink-2)" }}>正在统计…</div>}
        {state === "missing" && <div style={{ fontSize: 13, color: "var(--ink-2)", lineHeight: 1.7 }}>按题的答题情况暂时取不到（服务器还没有这个统计）。完成人数可以在主窗口的作业页看。</div>}
        {state === "error" && <div style={{ fontSize: 13, color: "var(--ink-2)" }}>统计暂时取不到：{board.error}</div>}

        {stats && (
          <>
            <div style={{ display: "flex", alignItems: "baseline", gap: 8, flexWrap: "wrap" }}>
              <span style={{ fontSize: 12.5, color: "var(--ink-2)" }}>做了</span>
              <span style={{ fontFamily: MONO, fontSize: 20, fontWeight: 700 }}>{stats.students_answered}</span>
              <span style={{ fontFamily: MONO, fontSize: 13, color: "var(--ink-2)" }}>/ {stats.students_total} 人</span>
              <span style={{ marginLeft: "auto", fontSize: 12, color: "var(--ink-2)" }}>
                {stats.items.length} 题 · 答对率最低的在前
              </span>
            </div>
            {stats.items.length ? <RateBars items={stats.items} size="sm" /> : <div style={{ fontSize: 13, color: "var(--ink-2)" }}>还没有人做这份作业里的练习或编程题。</div>}
            {(stats.comment || board.commentBusy) && <CommentBox text={stats.comment} busy={board.commentBusy} />}
            {board.error && state === "ready" && <div style={{ fontSize: 12.5, color: "var(--bad)" }}>{board.error}</div>}
          </>
        )}
      </div>

      <div style={{ flex: "none", display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap", padding: `8px ${pad}px`, borderTop: "1px solid var(--line-soft)" }}>
        <button type="button" onClick={() => void board.askComment()} disabled={!stats || board.commentBusy || !stats.items.length} style={{ ...sBtn(compact), opacity: !stats || !stats.items.length ? 0.5 : 1 }}>
          {board.commentBusy ? "小灯在看…" : stats?.comment ? "再点评一次" : "小灯点评"}
        </button>
        <button type="button" onClick={onProject} disabled={!stats} style={{ ...sBtn(compact), opacity: stats ? 1 : 0.5 }}>
          投到主屏
        </button>
        <button type="button" onClick={() => setMode("new")} style={{ ...sPrimary(compact), marginLeft: "auto" }}>
          布置课后作业
        </button>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- 布置课后作业（精简表单）

const p2 = (n: number) => String(n).padStart(2, "0");
function inDays(n: number): string {
  const d = new Date();
  d.setDate(d.getDate() + n);
  return `${d.getFullYear()}-${p2(d.getMonth() + 1)}-${p2(d.getDate())}`;
}

interface FormProps {
  classId: string;
  /** 默认小节：当前选中作业的那一节（课前预习了哪节，课后作业多半也是这节） */
  defaultTopicId: string | null;
  compact: boolean;
  onCancel: () => void;
  onCreated: (a: HwAssignment) => void;
  /** false = 固定"课后作业"，不显示类型切换（课堂小窗本课总览里一键布置） */
  kindChoice?: boolean;
}

export function HomeworkForm({ classId, defaultTopicId, compact, onCancel, onCreated, kindChoice = true }: FormProps) {
  const [syl, setSyl] = useState<HwSyllabus | null>(null);
  const [openMap, setOpenMap] = useState<Record<string, boolean> | null>(null);
  const [loadErr, setLoadErr] = useState<string | null>(null);
  const [kind, setKind] = useState<HwKind>("homework");
  const [topicId, setTopicId] = useState("");
  const [date, setDate] = useState(() => inDays(7));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    liveApi
      .syllabus()
      .then((s) => alive && setSyl(s))
      .catch((e) => alive && setLoadErr(liveErrorText(e)));
    liveApi
      .topicVisibility()
      .then((rows) => alive && setOpenMap(Object.fromEntries(rows.map((r) => [r.topic_id, r.open]))))
      .catch(() => alive && setOpenMap({})); // 接口没有 = 全部开放
    return () => {
      alive = false;
    };
  }, []);

  const isOpen = useCallback((id: string) => openMap?.[id] !== false, [openMap]);
  const chapters = useMemo(() => (syl?.chapters ?? []).map((c) => ({ ...c, topics: c.topics.filter((t) => isOpen(t.id)) })).filter((c) => c.topics.length), [syl, isOpen]);
  const all = useMemo(() => chapters.flatMap((c) => c.topics), [chapters]);

  // 没指定默认小节时，用本班最近一份作业的那一节（课前预习了哪节，课后作业多半也是这节）
  const [recentTopic, setRecentTopic] = useState<string | null | undefined>(defaultTopicId ? null : undefined);
  useEffect(() => {
    if (defaultTopicId) return;
    let alive = true;
    liveApi
      .assignments(classId)
      .then((rows) => alive && setRecentTopic(rows.find((a) => !a.archived && a.topic)?.topic?.id ?? null))
      .catch(() => alive && setRecentTopic(null));
    return () => {
      alive = false;
    };
  }, [classId, defaultTopicId]);

  // 默认小节：指定的 → 最近一份作业那一节（开放的话）→ 第一节开放的
  useEffect(() => {
    if (!syl || openMap === null || topicId || recentTopic === undefined) return;
    const want = defaultTopicId ?? recentTopic;
    setTopicId(want && all.some((t) => t.id === want) ? want : (all[0]?.id ?? ""));
  }, [syl, openMap, all, defaultTopicId, recentTopic, topicId]);

  const topic = all.find((t) => t.id === topicId) ?? null;
  const steps = useMemo(() => {
    if (!syl || !topic) return [];
    const def = syl.default_steps[kind] ?? [];
    const mine = topic.steps.map((s) => s.id);
    const pick = def.filter((id) => mine.includes(id));
    return pick.length ? pick : mine;
  }, [syl, topic, kind]);
  const title = topic ? `${kindText(kind)} · ${topic.number} ${topic.title}` : "";
  const fullFormUrl = `${typeof window !== "undefined" ? window.location.origin : ""}/teacher/assignments/new?class=${encodeURIComponent(classId)}${topicId ? `&topic=${encodeURIComponent(topicId)}` : ""}`;

  const submit = async () => {
    if (!topic || !steps.length || busy) return;
    setBusy(true);
    setError(null);
    try {
      const res = await liveApi.createAssignment({
        class_id: classId,
        kind,
        topic_ids: [topic.id],
        title,
        required_steps: steps,
        due_at: date ? new Date(`${date}T23:59`).toISOString() : null,
      });
      const a = res.assignments[0];
      if (a) onCreated(a);
      else setError("发布了，但没拿到这份作业。去主窗口的作业页看一下。");
    } catch (e) {
      setError(liveErrorText(e));
    } finally {
      setBusy(false);
    }
  };

  const pad = compact ? 10 : 12;
  const stepLabels = topic ? topic.steps.filter((s) => steps.includes(s.id)).map((s) => s.label) : [];

  return (
    <div style={{ flex: 1, minHeight: 0, display: "flex", flexDirection: "column" }}>
      <div style={{ flex: 1, minHeight: 0, overflowY: "auto", padding: pad, display: "flex", flexDirection: "column", gap: 10 }}>
        <div style={{ fontSize: 14, fontWeight: 700 }}>{kindChoice ? "布置作业" : "布置课后作业"}</div>
        {loadErr && <div style={{ fontSize: 12.5, color: "var(--bad)" }}>章节取不到：{loadErr}</div>}

        {kindChoice && (
        <>
        <span style={sLabel}>类型</span>
        <div role="group" aria-label="作业类型" style={{ display: "flex", border: "1px solid var(--btn-line)", borderRadius: 6, overflow: "hidden", alignSelf: "flex-start" }}>
          {(["homework", "preview"] as HwKind[]).map((k, i) => (
            <button
              key={k}
              type="button"
              aria-pressed={kind === k}
              onClick={() => setKind(k)}
              style={{ height: 30, padding: "0 12px", border: 0, borderRight: i === 0 ? "1px solid var(--btn-line)" : 0, background: kind === k ? "var(--ink)" : "var(--panel)", color: kind === k ? "#FFFFFF" : "var(--ink)", fontFamily: "inherit", fontSize: 13, cursor: "pointer" }}
            >
              {k === "homework" ? "课后作业" : "课前预习"}
            </button>
          ))}
        </div>
        </>
        )}

        <label htmlFor="hw-topic" style={sLabel}>
          小节（只列已开放的）
        </label>
        <select id="hw-topic" value={topicId} onChange={(e) => setTopicId(e.target.value)} disabled={!all.length} style={sField}>
          {!all.length && <option value="">{syl ? "还没有开放的节" : "正在取章节…"}</option>}
          {chapters.map((c) => (
            <optgroup key={c.id} label={`第 ${c.number} 章 ${c.title}`}>
              {c.topics.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.number} {t.title}
                </option>
              ))}
            </optgroup>
          ))}
        </select>

        <label htmlFor="hw-due" style={sLabel}>
          截止日期（当天 23:59）
        </label>
        <input id="hw-due" type="date" value={date} onChange={(e) => setDate(e.target.value)} style={sField} />

        {topic && (
          <div style={{ fontSize: 12.5, color: "var(--ink-2)", lineHeight: 1.7 }}>
            标题“{title}”；要做：{stepLabels.join("、") || "（这一节没有可选步骤）"}。
          </div>
        )}
        <a href={fullFormUrl} target="_blank" rel="noreferrer" style={{ fontSize: 12.5, color: "var(--ink)", textDecoration: "underline", alignSelf: "flex-start" }}>
          要改步骤、编程全过、掌握度门槛或留言 → 在主窗口打开完整表单
        </a>
        {error && <div style={{ fontSize: 12.5, color: "var(--bad)" }}>{error}</div>}
      </div>
      <div style={{ flex: "none", display: "flex", gap: 6, alignItems: "center", padding: `8px ${pad}px`, borderTop: "1px solid var(--line-soft)" }}>
        <button type="button" onClick={onCancel} style={sBtn(compact)}>
          返回
        </button>
        <button type="button" onClick={() => void submit()} disabled={!topic || !steps.length || busy} style={{ ...sPrimary(compact), marginLeft: "auto", opacity: !topic || !steps.length || busy ? 0.5 : 1 }}>
          {busy ? "发布中…" : "发布给全班"}
        </button>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- 主屏 assignment 视图

const bigBtn: CSSProperties = { height: 40, padding: "0 18px", borderRadius: 6, fontFamily: "inherit", fontSize: 14, cursor: "pointer", border: "1px solid var(--btn-line)", background: "var(--panel)", color: "var(--ink)" };

export function HomeworkProjection({ board, onBack }: { board: HomeworkBoard; onBack: () => void }) {
  const { stats, selected } = board;
  const rate = stats ? ratePct(overallRate(stats.items)) : null;
  const worst = stats?.items.find((i) => i.correct_rate !== null) ?? null;

  if (!stats) {
    return (
      <section style={{ flex: 1, minHeight: 0, display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", gap: 16, background: "var(--panel)", border: "1px solid var(--line)", borderRadius: 8, padding: 32, textAlign: "center" }}>
        <LiveMascot size={56} />
        <div style={{ fontSize: 22, fontWeight: 700 }}>{board.state === "missing" ? "按题统计暂时取不到" : board.state === "error" ? "统计暂时取不到" : selected ? "正在统计…" : "还没选作业"}</div>
        <div style={{ fontSize: 14, color: "var(--ink-2)" }}>{board.state === "error" ? board.error : "在课堂小窗的“作业”标签里选一份作业。"}</div>
        <button type="button" onClick={onBack} style={bigBtn}>
          回到演示
        </button>
      </section>
    );
  }

  return (
    <section style={{ flex: 1, minHeight: 0, display: "flex", gap: 20 }}>
      <div style={{ flex: "1 1 58%", minWidth: 0, overflowY: "auto", background: "var(--panel)", border: "1px solid var(--line)", borderRadius: 8, padding: "32px 36px", display: "flex", flexDirection: "column", gap: 24 }}>
        <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          <span style={{ fontSize: 18, color: "var(--ink-2)" }}>
            {kindText(stats.kind)} · {stats.topic_number ? `${stats.topic_number} ` : ""}
            {stats.topic_title}
          </span>
          <span style={{ fontSize: 34, fontWeight: 700, lineHeight: 1.3 }}>每道题答对了多少</span>
        </div>
        {stats.items.length ? <RateBars items={stats.items} size="xl" /> : <div style={{ fontSize: 20, color: "var(--ink-2)" }}>还没有人做这份作业里的练习或编程题。</div>}
      </div>
      <div style={{ flex: "1 1 42%", minWidth: 320, display: "flex", flexDirection: "column", gap: 16 }}>
        <div style={{ background: "var(--panel)", border: "1px solid var(--line)", borderRadius: 8, padding: "24px 28px", display: "flex", flexDirection: "column", gap: 18 }}>
          <div style={{ display: "flex", alignItems: "baseline", gap: 14 }}>
            <span style={{ fontFamily: MONO, fontSize: 96, fontWeight: 700, lineHeight: 1 }}>{rate ?? "–"}</span>
            <span style={{ fontSize: 22, color: "var(--ink-2)" }}>% 答对</span>
          </div>
          <div style={{ fontSize: 22, color: "var(--ink-2)" }}>
            做了 <span style={{ fontFamily: MONO, fontSize: 34, fontWeight: 700, color: "var(--ink)" }}>{stats.students_answered}</span>
            <span style={{ margin: "0 8px" }}>/</span>
            全班 <span style={{ fontFamily: MONO, fontSize: 34, fontWeight: 700, color: "var(--ink)" }}>{stats.students_total}</span>
          </div>
        </div>
        {worst && (
          <div style={{ background: "var(--panel)", border: "1px solid var(--line)", borderRadius: 8, padding: "20px 28px", display: "flex", flexDirection: "column", gap: 8 }}>
            <span style={{ fontSize: 16, color: "var(--ink-2)" }}>错得最多</span>
            <span style={{ fontSize: 22, fontWeight: 700, lineHeight: 1.5, wordBreak: "break-word" }}>{worst.stem}</span>
            <span style={{ fontSize: 18, color: "var(--ink-2)" }}>
              {itemTypeLabel(worst)} · 答对 <span style={{ fontFamily: MONO, color: "var(--ink)", fontWeight: 700 }}>{ratePct(worst.correct_rate)}%</span>
              {worst.book_page ? ` · 教材第 ${worst.book_page} 页` : ""}
            </span>
          </div>
        )}
        <div style={{ flex: 1 }} />
        {(stats.comment || board.commentBusy) && <CommentBox text={stats.comment} busy={board.commentBusy} size="xl" />}
        <div style={{ display: "flex", gap: 10 }}>
          {!stats.comment && (
            <button type="button" onClick={() => void board.askComment()} disabled={board.commentBusy || !stats.items.length} style={{ ...bigBtn, border: 0, background: "var(--ink)", color: "#FFFFFF", opacity: board.commentBusy || !stats.items.length ? 0.6 : 1 }}>
              {board.commentBusy ? "小灯在看…" : "小灯点评"}
            </button>
          )}
          <button type="button" onClick={() => void board.refresh()} style={bigBtn}>
            刷新
          </button>
          <button type="button" onClick={onBack} style={bigBtn}>
            回到演示
          </button>
        </div>
      </div>
    </section>
  );
}
