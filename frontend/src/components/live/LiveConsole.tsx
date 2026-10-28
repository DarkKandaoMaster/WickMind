"use client";

// 课堂控制台：浮在 PPT 上的小窗（Document PiP，经 portal 渲染，状态都在 TeacherLive 这棵树里），老师上课不用切出 PPT。
// - 内高 < MINI_MAX_H：只画迷你条（课堂名 · 在线 · 当前题 / 小灯最新一句 + 问小灯 / 发题 / 总览 / 放大 / 主窗口），
//   "放大"= 小窗切到"中"档变成控制台（不是回主窗口，回主窗口是"主窗口"），点标签入口也先把小窗调到"中"再切过去。
// - 否则：头部（课堂名 · 在线 · 档位 迷你 / 中 / 大 · 主窗口）+ 三个标签：
//   问小灯 = 老师的普通会话（与主窗口右栏同一个 useLiveChat），小灯出的演示先在小窗里小号播放，「投到主屏」= 主窗口主区大号显示；
//   发题 = QuestionComposer（与主窗口抽屉共用，含课前小测）+ 作答中的倒计时 / 已答 / 实时分布 + 收卷后的分布 / 正确答案 / 小灯一句分析，
//          「投到主屏」= 主窗口 question / result / quiz 视图；
//   本课总览 = 本课所有题正确率小图 + 小灯一句总结（先规则句再模型句），「投到主屏」= 主窗口 overview 视图；"扫码进课堂"= 主窗口 join 视图；
//          "布置课后作业"一键（精简表单：小节 + 截止，其余默认）。
// - 到点收卷不在这里做，仍由 TeacherLive 统一 close 一次。窄了就紧凑排版（不横向溢出）。
// - 调试 / 截图：/teacher/live?console=inline[&size=mini|mid|large][&tab=ask|issue|overview][&w=&h=] 把它画在主页面一个固定框里（无头浏览器开不了 PiP）。

import { useEffect, useState, type CSSProperties } from "react";
import { answerKey, normalizeCounts, parseServerTime, ratePct, type LiveArtifact, type LiveOut, type LiveOverview, type LiveQuestion, type LiveQuizResults, type LiveResults } from "@/lib/api-live";
import { Countdown } from "./Countdown";
import { Histogram } from "./Histogram";
import { HomeworkForm } from "./LiveHomework";
import { LampLine, overviewRows, quizRows, RateList } from "./LiveStats";
import { LiveFrame, type FrameState } from "./LiveFrame";
import { MINI_MAX_H, PIP_PRESETS, PipBar, type PipPreset } from "./PipHost";
import { histItems, optionsOf } from "./QuestionCard";
import { QuestionComposer, type QuizOpened } from "./QuestionDrawer";
import { TeacherChat } from "./TeacherChat";
import type { ChatLine } from "./useLiveChat";
import { LIVE_TOKENS, LiveMascot, MONO, SANS } from "./tokens";

export type ConsoleTab = "ask" | "issue" | "overview";

export interface LiveConsoleProps {
  /** 控制台可用的内尺寸（pip 窗口的 innerWidth / innerHeight，或调试框的大小） */
  size: { w: number; h: number };
  /** 切档位；返回非空字符串 = 没切成，显示给老师 */
  onPreset: (p: PipPreset) => Promise<string | null> | string | null;
  initialTab?: ConsoleTab;
  onFocusMain: () => void;

  title: string;
  live: LiveOut;
  online: number | null;
  questionLine: { text: string; urgent: boolean };
  lastLine: string;

  // 问小灯
  chat: { messages: ChatLine[]; busy: boolean; status: string; error: string | null; ready: boolean; sessionId: string | null; stop: () => void };
  onSend: (text: string, opts?: { demo?: boolean }) => void;
  artifact: LiveArtifact | null;
  onPickArtifact: (a: LiveArtifact) => void;
  onProjectArtifact: (a: LiveArtifact) => void;
  onFrameState: (artifactId: string, st: FrameState) => void;

  // 发题
  question: LiveQuestion | null;
  results: LiveResults | null;
  lastSeconds: number | null;
  contextBrief: string | null;
  onOpened: (q: LiveQuestion, seconds: number) => void;
  onChanged: () => void;
  onCloseNow: () => void;
  onProjectQuestion: () => void;

  /** 收卷后发题标签默认显示哪一个的结果 */
  recent: "question" | "quiz" | null;

  // 课前小测
  quiz: LiveQuizResults | null;
  quizOpen: boolean;
  quizSeconds: number | null;
  onQuizOpened: (q: QuizOpened, seconds: number, questionIds: string[]) => void;
  onCloseQuiz: () => void;
  onProjectQuiz: () => void;

  // 本课总览 / 扫码
  overview: LiveOverview | null;
  overviewError: string | null;
  onLoadOverview: () => void;
  onProjectOverview: () => void;
  onProjectJoin: () => void;
}

const btn = (compact: boolean): CSSProperties => ({
  height: compact ? 28 : 30,
  padding: compact ? "0 8px" : "0 10px",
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
const primary = (compact: boolean): CSSProperties => ({ ...btn(compact), border: 0, background: "var(--ink)", color: "#FFFFFF" });

function matchPreset(size: { w: number; h: number }): PipPreset | null {
  for (const p of Object.keys(PIP_PRESETS) as PipPreset[]) {
    const v = PIP_PRESETS[p];
    if (Math.abs(size.w - v.w) <= 24 && Math.abs(size.h - v.h) <= 40) return p;
  }
  return null;
}

function totalSecondsOf(q: LiveQuestion, fallback: number | null): number | null {
  const a = parseServerTime(q.opened_at);
  const b = parseServerTime(q.closes_at);
  return a !== null && b !== null && b > a ? Math.round((b - a) / 1000) : fallback;
}

export function LiveConsole(props: LiveConsoleProps) {
  const { size, onPreset, title, online, questionLine, lastLine, question } = props;
  const [tab, setTab] = useState<ConsoleTab>(props.initialTab ?? "ask");
  const [notice, setNotice] = useState<string | null>(null);
  const compact = size.w < 400;
  const mini = size.h < MINI_MAX_H;
  const qOpen = question?.status === "open";
  const busyIssue = qOpen || props.quizOpen;
  const draftsCount = (props.live.questions ?? []).filter((q) => q.status === "draft").length;

  useEffect(() => {
    if (!notice) return;
    const t = window.setTimeout(() => setNotice(null), 8000);
    return () => window.clearTimeout(t);
  }, [notice]);

  const pick = async (p: PipPreset) => {
    const msg = await onPreset(p);
    setNotice(msg || null);
  };

  const goTab = (t: ConsoleTab) => {
    setTab(t);
    if (mini) void pick("mid");
  };

  const root: CSSProperties = {
    ...LIVE_TOKENS,
    fontFamily: SANS,
    color: "var(--ink)",
    background: "var(--panel)",
    height: "100%",
    width: "100%",
    boxSizing: "border-box",
    display: "flex",
    flexDirection: "column",
    overflow: "hidden",
  };

  if (mini) {
    return (
      <div style={root}>
        <PipBar
          title={title}
          online={online}
          questionLine={questionLine}
          lastLine={notice ?? lastLine}
          actions={[
            { label: "问小灯", onClick: () => goTab("ask") },
            { label: busyIssue ? "看统计" : "发题", primary: true, onClick: () => goTab("issue") },
            { label: "总览", onClick: () => goTab("overview") },
            { label: "放大", onClick: () => void pick("mid"), end: true, title: "把小窗放大成控制台" },
            { label: "主窗口", onClick: props.onFocusMain, title: "回到课堂主窗口" },
          ]}
        />
      </div>
    );
  }

  const cur = matchPreset(size);
  const issueLabel = qOpen ? questionLine.text.replace(/ · 已答.*$/, "") : props.quizOpen ? "小测进行中" : `发题${draftsCount ? ` ${draftsCount}` : ""}`;
  const tabs: { id: ConsoleTab; label: string }[] = [
    { id: "ask", label: "问小灯" },
    { id: "issue", label: issueLabel },
    { id: "overview", label: "本课总览" },
  ];

  return (
    <div style={root}>
      <header style={{ flex: "none", height: 40, display: "flex", alignItems: "center", gap: compact ? 6 : 8, padding: compact ? "0 8px" : "0 10px", borderBottom: "1px solid var(--line-soft)", minWidth: 0 }}>
        <LiveMascot size={20} />
        <span style={{ flex: "1 1 auto", minWidth: 0, fontSize: 13.5, fontWeight: 700, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{title}</span>
        <span style={{ flex: "none", fontSize: 12, color: "var(--ink-2)", whiteSpace: "nowrap" }}>
          {compact ? "" : "在线 "}
          <span style={{ fontFamily: MONO, color: "var(--ink)" }}>{online ?? "–"}</span>
          {compact ? " 人" : ""}
        </span>
        <div role="group" aria-label="小窗大小" style={{ flex: "none", display: "flex", border: "1px solid var(--btn-line)", borderRadius: 6, overflow: "hidden" }}>
          {(Object.keys(PIP_PRESETS) as PipPreset[]).map((p, i) => (
            <button
              key={p}
              type="button"
              aria-pressed={cur === p}
              title={`${PIP_PRESETS[p].w}×${PIP_PRESETS[p].h}`}
              onClick={() => void pick(p)}
              style={{ height: 26, padding: compact ? "0 6px" : "0 8px", border: 0, borderLeft: i ? "1px solid var(--btn-line)" : 0, background: cur === p ? "var(--ink)" : "var(--panel)", color: cur === p ? "#FFFFFF" : "var(--ink)", fontFamily: "inherit", fontSize: 12, cursor: "pointer" }}
            >
              {PIP_PRESETS[p].label}
            </button>
          ))}
        </div>
        <button type="button" onClick={props.onFocusMain} title="回到课堂主窗口" style={{ ...btn(true), height: 28 }}>
          主窗口
        </button>
      </header>

      <nav aria-label="课堂控制台" style={{ flex: "none", display: "flex", borderBottom: "1px solid var(--line)" }}>
        {tabs.map((t) => (
          <button
            key={t.id}
            type="button"
            aria-pressed={tab === t.id}
            onClick={() => setTab(t.id)}
            style={{
              flex: 1,
              minWidth: 0,
              height: 36,
              padding: "0 4px",
              border: 0,
              borderBottom: `2px solid ${tab === t.id ? "var(--ink)" : "transparent"}`,
              marginBottom: -1,
              background: t.id === "issue" && qOpen && questionLine.urgent ? "var(--amber-soft)" : "transparent",
              fontFamily: t.id === "issue" && qOpen ? MONO : "inherit",
              fontSize: 13,
              fontWeight: tab === t.id ? 600 : 400,
              color: tab === t.id ? "var(--ink)" : "var(--ink-2)",
              cursor: "pointer",
              overflow: "hidden",
              textOverflow: "ellipsis",
              whiteSpace: "nowrap",
            }}
          >
            {t.label}
          </button>
        ))}
      </nav>

      <div style={{ flex: 1, minHeight: 0, display: "flex", flexDirection: "column" }}>
        {tab === "ask" && <AskTab {...props} compact={compact} />}
        {tab === "issue" && <IssueTab {...props} compact={compact} />}
        {tab === "overview" && <OverviewTab {...props} compact={compact} />}
      </div>

      {notice && (
        <div role="status" style={{ flex: "none", display: "flex", alignItems: "center", gap: 8, padding: "6px 10px", fontSize: 12, background: "var(--amber-soft)", color: "var(--amber-deep)" }}>
          <span style={{ flex: 1, minWidth: 0 }}>{notice}</span>
          <button type="button" onClick={() => setNotice(null)} style={{ flex: "none", border: 0, background: "transparent", color: "inherit", fontFamily: "inherit", fontSize: 12, cursor: "pointer" }}>
            知道了
          </button>
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- 问小灯

function AskTab(props: LiveConsoleProps & { compact: boolean }) {
  const { artifact, chat, size, compact } = props;
  const [hidden, setHidden] = useState<string | null>(null);
  const [progress, setProgress] = useState<Record<string, string>>({});
  const showPlayer = !!artifact && hidden !== artifact.id;
  // 演示占一半多一点（下面还要留得下对话和输入框）；iframe 按 760 宽排版再缩放进来，看得到整幅图
  const playerH = Math.max(150, Math.min(460, Math.round((size.h - 76) * 0.58)));

  return (
    <>
      {showPlayer && artifact && (
        <section aria-label="小窗里的演示" style={{ flex: `0 0 ${playerH}px`, minHeight: 0, display: "flex", flexDirection: "column", borderBottom: "1px solid var(--line)" }}>
          <div style={{ flex: "none", height: 34, display: "flex", alignItems: "center", gap: 6, padding: compact ? "0 8px" : "0 10px", borderBottom: "1px solid var(--line-soft)", minWidth: 0 }}>
            <span style={{ flex: "none", fontSize: 12, color: "var(--ink-2)" }}>演示</span>
            <span title={artifact.title} style={{ flex: 1, minWidth: 0, fontSize: 13, fontWeight: 600, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
              {artifact.title}
            </span>
            {progress[artifact.id] && !compact && <span style={{ flex: "none", fontFamily: MONO, fontSize: 12, color: "var(--ink-2)" }}>{progress[artifact.id]}</span>}
            <button type="button" onClick={() => props.onProjectArtifact(artifact)} style={{ ...primary(true), height: 26 }}>
              投到主屏
            </button>
            <button type="button" aria-label="收起演示" onClick={() => setHidden(artifact.id)} style={{ flex: "none", width: 26, height: 26, border: 0, background: "transparent", color: "var(--ink-2)", cursor: "pointer", fontSize: 16, lineHeight: 1 }}>
              ×
            </button>
          </div>
          <div style={{ flex: 1, minHeight: 0, display: "flex", flexDirection: "column" }}>
            <LiveFrame
              artifact={artifact}
              sessionId={chat.sessionId}
              onProgress={(t) => setProgress((p) => ({ ...p, [artifact.id]: t }))}
              onState={(s) => props.onFrameState(artifact.id, s)}
              box={{ w: size.w, h: playerH - 35 }}
              virtualWidth={760}
            />
          </div>
        </section>
      )}
      <TeacherChat
        variant="console"
        messages={chat.messages}
        busy={chat.busy}
        status={chat.status}
        error={chat.error}
        ready={chat.ready}
        activeArtifactId={showPlayer ? (artifact?.id ?? null) : null}
        onSend={props.onSend}
        onStop={chat.stop}
        onShowArtifact={(a) => {
          setHidden(null);
          props.onPickArtifact(a);
        }}
      />
    </>
  );
}

// ---------------------------------------------------------------- 发题

function IssueTab(props: LiveConsoleProps & { compact: boolean }) {
  const { question, results, live, compact, size } = props;
  const [compose, setCompose] = useState(false);
  const qOpen = question?.status === "open";

  // 题目 / 小测状态变了（发出 / 收卷）就回到状态视图
  useEffect(() => {
    setCompose(false);
  }, [question?.id, question?.status, props.quiz?.batch, props.quizOpen]);

  // 小测进行中一律看小测；收卷后（最近一次是小测）默认看小测结果，点"再发一题"出下一题
  if (props.quizOpen || (props.recent === "quiz" && props.quiz && !compose)) {
    return <QuizStatus {...props} onNext={() => setCompose(true)} />;
  }
  const showStatus = !!question && question.status !== "draft" && (qOpen || !compose) && props.recent !== "quiz";
  if (!showStatus) {
    return (
      <>
        {compose && (question || props.quiz) && (
          <div style={{ flex: "none", display: "flex", alignItems: "center", gap: 8, padding: "6px 12px", borderBottom: "1px solid var(--line-soft)", fontSize: 12, color: "var(--ink-2)" }}>
            <span style={{ flex: 1, minWidth: 0 }}>出下一题</span>
            <button type="button" onClick={() => setCompose(false)} style={{ ...btn(true), height: 26 }}>
              看上一题结果
            </button>
          </div>
        )}
        <QuestionComposer live={live} contextBrief={props.contextBrief} onOpened={props.onOpened} onQuizOpened={props.onQuizOpened} onChanged={props.onChanged} compact />
      </>
    );
  }

  const q = question!;
  const resQ = results && results.question_id === q.id ? results : null;
  const corr = answerKey(q, resQ?.answer ?? q.answer);
  const counts = normalizeCounts(q, resQ?.counts);
  const answered = resQ?.answered ?? q.answered ?? 0;
  const onlineN = resQ?.total_online ?? props.online;
  const analysis = resQ?.analysis ?? q.analysis ?? null;
  const reveal = !qOpen;
  const histH = Math.max(60, Math.min(220, Math.round(size.h * 0.22)));
  const corrText = corr ? (q.kind === "fill" ? corr.split("|").join(" / ") : (optionsOf(q).find((o) => o.key === corr)?.text ?? corr)) : null;
  const pad = compact ? 10 : 12;

  return (
    <>
      <div style={{ flex: 1, minHeight: 0, overflowY: "auto", padding: pad, display: "flex", flexDirection: "column", gap: 12 }}>
        <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
          <span style={{ fontSize: 12, color: "var(--ink-2)" }}>{qOpen ? "答题中" : `第 ${q.ord ?? "–"} 题 · 已收卷`}</span>
          <p title={q.stem} style={{ margin: 0, fontSize: 14, fontWeight: 600, lineHeight: 1.5, overflow: "hidden", display: "-webkit-box", WebkitLineClamp: 3, WebkitBoxOrient: "vertical", wordBreak: "break-word" }}>
            {q.stem}
          </p>
        </div>

        <div style={{ display: "flex", alignItems: "flex-end", gap: 14, flexWrap: "wrap" }}>
          {qOpen ? (
            <div style={{ minWidth: 110 }}>
              <Countdown closesAt={q.closes_at} total={totalSecondsOf(q, props.lastSeconds)} size="md" />
            </div>
          ) : (
            <div style={{ display: "flex", alignItems: "baseline", gap: 6 }}>
              <span style={{ fontFamily: MONO, fontSize: 40, fontWeight: 700, lineHeight: 1 }}>{ratePct(resQ?.correct_rate) ?? "–"}</span>
              <span style={{ fontSize: 13, color: "var(--ink-2)" }}>% 答对</span>
            </div>
          )}
          <div style={{ fontSize: 13, color: "var(--ink-2)", paddingBottom: 2 }}>
            已答 <span style={{ fontFamily: MONO, fontSize: 18, fontWeight: 700, color: "var(--ink)" }}>{answered}</span>
            <span style={{ margin: "0 4px" }}>/</span>
            在线 <span style={{ fontFamily: MONO, fontSize: 18, fontWeight: 700, color: "var(--ink)" }}>{onlineN ?? "–"}</span>
          </div>
        </div>

        <div style={{ padding: "4px 0" }}>
          {q.kind === "fill" ? (
            Object.keys(counts).length ? (
              <Histogram items={histItems(q, counts, reveal ? corr : null)} total={answered} layout="horizontal" size="md" />
            ) : (
              <div style={{ fontSize: 13, color: "var(--ink-2)" }}>{qOpen ? "答案会在这里汇总" : "没有人作答"}</div>
            )
          ) : (
            <Histogram items={histItems(q, counts, reveal ? corr : null)} total={answered} size="md" height={histH} />
          )}
        </div>

        {reveal && corrText && (
          <div style={{ fontSize: 13, lineHeight: 1.6 }}>
            <span style={{ color: "var(--ink-2)" }}>正确答案　</span>
            {q.kind === "choice" && <span style={{ fontFamily: MONO, fontWeight: 700, marginRight: 6 }}>{corr}</span>}
            <span style={{ fontWeight: 500 }}>{corrText}</span>
          </div>
        )}
        {reveal && (
          <div style={{ display: "flex", gap: 8, alignItems: "flex-start", background: "var(--amber-soft)", borderRadius: 8, padding: "8px 10px" }}>
            <LiveMascot size={20} />
            <div style={{ fontSize: 12.5, lineHeight: 1.6, color: "var(--amber-deep)" }}>{analysis || "小灯正在看大家的答案…"}</div>
          </div>
        )}
      </div>
      <div style={{ flex: "none", display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap", padding: `8px ${pad}px`, borderTop: "1px solid var(--line-soft)" }}>
        {qOpen ? (
          <button type="button" onClick={props.onCloseNow} style={primary(compact)}>
            现在收卷
          </button>
        ) : (
          <button type="button" onClick={() => setCompose(true)} style={primary(compact)}>
            再发一题
          </button>
        )}
        <button type="button" onClick={props.onProjectQuestion} style={{ ...btn(compact), marginLeft: "auto" }}>
          投到主屏
        </button>
      </div>
    </>
  );
}

// ---------------------------------------------------------------- 课前小测（小窗）

function QuizStatus(props: LiveConsoleProps & { compact: boolean; onNext: () => void }) {
  const { quiz, quizOpen, compact } = props;
  const pad = compact ? 10 : 12;
  if (!quiz) {
    return <div style={{ flex: 1, padding: pad, fontSize: 13, color: "var(--ink-2)" }}>正在取小测情况…</div>;
  }
  const rows = quizRows(quiz);
  return (
    <>
      <div style={{ flex: 1, minHeight: 0, overflowY: "auto", padding: pad, display: "flex", flexDirection: "column", gap: 12 }}>
        <div style={{ display: "flex", alignItems: "flex-end", gap: 14, flexWrap: "wrap" }}>
          <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
            <span style={{ fontSize: 12, color: "var(--ink-2)" }}>{quizOpen ? `课前小测 · ${rows.length} 题 · 作答中` : `课前小测 · ${rows.length} 题 · 已收卷`}</span>
            {quizOpen ? (
              <div style={{ minWidth: 110 }}>
                <Countdown closesAt={quiz.closes_at} total={props.quizSeconds} size="md" />
              </div>
            ) : (
              <div style={{ display: "flex", alignItems: "baseline", gap: 6 }}>
                <span style={{ fontFamily: MONO, fontSize: 40, fontWeight: 700, lineHeight: 1 }}>{ratePct(overallRateOf(rows)) ?? "–"}</span>
                <span style={{ fontSize: 13, color: "var(--ink-2)" }}>% 答对</span>
              </div>
            )}
          </div>
          <div style={{ fontSize: 13, color: "var(--ink-2)", paddingBottom: 2 }}>
            做完 <span style={{ fontFamily: MONO, fontSize: 18, fontWeight: 700, color: "var(--ink)" }}>{quiz.students_finished}</span>
            <span style={{ margin: "0 4px" }}>/</span>
            {quizOpen ? "在线" : "参与"} <span style={{ fontFamily: MONO, fontSize: 18, fontWeight: 700, color: "var(--ink)" }}>{quizOpen ? (quiz.online ?? props.online ?? "–") : quiz.students_answered}</span>
          </div>
        </div>
        {/* 小窗只有老师看得到大小，作答中也给每题正确率（不涉及选项） */}
        <RateList rows={rows} size="sm" />
        {!quizOpen && <LampLine text={quiz.summary} />}
      </div>
      <div style={{ flex: "none", display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap", padding: `8px ${pad}px`, borderTop: "1px solid var(--line-soft)" }}>
        {quizOpen ? (
          <button type="button" onClick={props.onCloseQuiz} style={primary(compact)}>
            现在收卷
          </button>
        ) : (
          <button type="button" onClick={props.onNext} style={primary(compact)}>
            再发一题
          </button>
        )}
        <button type="button" onClick={props.onProjectQuiz} style={{ ...btn(compact), marginLeft: "auto" }}>
          投到主屏
        </button>
      </div>
    </>
  );
}

function overallRateOf(rows: { answered: number; correct: number }[]): number | null {
  const a = rows.reduce((s, r) => s + r.answered, 0);
  return a > 0 ? rows.reduce((s, r) => s + r.correct, 0) / a : null;
}

// ---------------------------------------------------------------- 本课总览（小窗）

function OverviewTab(props: LiveConsoleProps & { compact: boolean }) {
  const { overview, compact, onLoadOverview } = props;
  const [mode, setMode] = useState<"stats" | "homework">("stats");
  const [published, setPublished] = useState<string | null>(null);
  const pad = compact ? 10 : 12;

  // 打开标签就汇总一次（先规则句，再小灯一句）
  useEffect(() => {
    onLoadOverview();
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  if (mode === "homework") {
    return (
      <HomeworkForm
        classId={props.live.class_id}
        defaultTopicId={null}
        compact={compact}
        kindChoice={false}
        onCancel={() => setMode("stats")}
        onCreated={(a) => {
          setPublished(a.title);
          setMode("stats");
        }}
      />
    );
  }

  const rows = overview ? overviewRows(overview) : [];
  return (
    <>
      <div style={{ flex: 1, minHeight: 0, overflowY: "auto", padding: pad, display: "flex", flexDirection: "column", gap: 10 }}>
        <button type="button" onClick={props.onProjectJoin} style={{ ...btn(compact), alignSelf: "stretch", height: 34, display: "flex", alignItems: "center", gap: 8 }}>
          <span style={{ fontWeight: 600 }}>扫码进课堂</span>
          <span style={{ color: "var(--ink-2)", fontSize: 12 }}>二维码 + 邀请码投到主屏</span>
        </button>
        {!overview && <div style={{ fontSize: 13, color: "var(--ink-2)" }}>{props.overviewError ? `本课总览暂时取不到：${props.overviewError}` : "正在汇总本课…"}</div>}
        {overview && (
          <>
            <div style={{ display: "flex", alignItems: "baseline", gap: 8, flexWrap: "wrap" }}>
              <span style={{ fontSize: 12.5, color: "var(--ink-2)" }}>本课</span>
              <span style={{ fontFamily: MONO, fontSize: 20, fontWeight: 700 }}>{rows.length}</span>
              <span style={{ fontSize: 12.5, color: "var(--ink-2)" }}>题 · 参与</span>
              <span style={{ fontFamily: MONO, fontSize: 20, fontWeight: 700 }}>{overview.students_seen}</span>
              <span style={{ fontSize: 12.5, color: "var(--ink-2)" }}>人</span>
              <span style={{ marginLeft: "auto", fontFamily: MONO, fontSize: 13 }}>{ratePct(overallRateOf(rows)) ?? "–"}% 答对</span>
            </div>
            {rows.length ? <RateList rows={rows} size="sm" /> : <div style={{ fontSize: 13, color: "var(--ink-2)" }}>这节课还没有收卷的题。</div>}
            <LampLine text={overview.summary} pending="小灯在回顾这节课…" />
          </>
        )}
        {published && <div style={{ fontSize: 12.5, color: "var(--ink)" }}>已布置：{published}（学生首页能看到）</div>}
      </div>
      <div style={{ flex: "none", display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap", padding: `8px ${pad}px`, borderTop: "1px solid var(--line-soft)" }}>
        <button type="button" onClick={onLoadOverview} style={btn(compact)}>
          刷新
        </button>
        <button type="button" onClick={props.onProjectOverview} disabled={!overview} style={{ ...btn(compact), opacity: overview ? 1 : 0.5 }}>
          投到主屏
        </button>
        <button type="button" onClick={() => setMode("homework")} style={{ ...primary(compact), marginLeft: "auto" }}>
          布置课后作业
        </button>
      </div>
    </>
  );
}
