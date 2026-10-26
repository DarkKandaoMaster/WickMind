"use client";

// 老师课堂模式（/teacher/live）：投影布局，没有外壳顶栏，只有一条 48 高工具条。
// 主区视图：demo（小灯的产物 iframe）/ question（投影统计：大号倒计时、已答 / 在线、实时柱状图）/ result（分布 + 正确答案 + 小灯一句分析）
// / quiz（课前小测：作答中每题已答，收卷后每题正确率 + 小灯一句）/ overview（本课总览，结尾镜头）/ join（扫码进课堂：二维码 + 邀请码）。
// 课前小测 = 一组题同一个 batch 同时 open（POST /api/live/{id}/quiz），单题流程只认不带 batch 的题；到点收卷（单题和小测）都只由本页 close 一次。
// 右栏 360 = 小灯（老师会话）；发题抽屉盖在右栏上。进入页面就 POST /api/live（同班已有 open 的课堂会原样返回）。
// 状态每 2 s 轮询 GET /api/live/{id}；题目 open 时同时轮询 results；到点由本页 close 一次（小窗里发的题也一样）。
// "浮窗" = 课堂控制台 LiveConsole（Document PiP，portal 渲染，和本页共用全部状态）；小窗里发起的演示只在小窗里播，
// 点"投到主屏"才换主区。?console=inline[&size=][&tab=] 把控制台画在本页一个固定框里，供无头截图 / 调试。

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import {
  answerKey,
  liveApi,
  liveErrorText,
  liveStatus,
  normalizeCounts,
  parseServerTime,
  ratePct,
  type ClassBrief,
  type LiveArtifact,
  type LiveOut,
  type LiveOverview,
  type LiveQuestion,
  type LiveQuizResults,
  type LiveResults,
} from "@/lib/api-live";
import { Countdown, fmtSeconds, useSecondsLeft } from "./Countdown";
import { Histogram } from "./Histogram";
import { LiveFrame, type FrameState } from "./LiveFrame";
import { LiveConsole, type ConsoleTab } from "./LiveConsole";
import { JoinProjection, useJoinInvite } from "./LiveJoin";
import { OverviewProjection, QuizProjection } from "./LiveStats";
import { firstSentence, LIVE_CHANNEL, PIP_PRESETS, PipHost, useQuestionLine, usePip, type LiveChannelMsg, type PipPreset } from "./PipHost";
import { QuestionCard, histItems } from "./QuestionCard";
import { QuestionDrawer, type QuizOpened } from "./QuestionDrawer";
import { TeacherChat, type TeacherChatHandle } from "./TeacherChat";
import { LiveMascot, MONO, PAGE_ROOT } from "./tokens";
import { looksLikeDemo, useLiveChat } from "./useLiveChat";

type Phase = "loading" | "forbidden" | "noclass" | "error" | "ready";
type View = "demo" | "question" | "result" | "quiz" | "overview" | "join";
type Origin = "main" | "console";

function asPreset(v: string | null): PipPreset {
  return v === "mini" || v === "large" ? v : "mid";
}
function asTab(v: string | null): ConsoleTab | undefined {
  return v === "ask" || v === "issue" || v === "overview" ? v : undefined;
}

const POLL_MS = 2000;

const tbBtn: CSSProperties = {
  height: 32,
  padding: "0 12px",
  borderRadius: 6,
  border: "1px solid var(--btn-line)",
  background: "var(--panel)",
  color: "var(--ink)",
  fontFamily: "inherit",
  fontSize: 13,
  cursor: "pointer",
  display: "inline-flex",
  alignItems: "center",
  gap: 6,
  textDecoration: "none",
  flex: "none",
};
const tbPrimary: CSSProperties = { ...tbBtn, border: 0, background: "var(--ink)", color: "#FFFFFF" };
const bigBtn: CSSProperties = { height: 40, padding: "0 18px", borderRadius: 6, fontFamily: "inherit", fontSize: 14, cursor: "pointer", border: "1px solid var(--btn-line)", background: "var(--panel)", color: "var(--ink)" };

function todayTitle(cls: ClassBrief): string {
  const d = new Date();
  return `${cls.name} · ${d.getMonth() + 1} 月 ${d.getDate()} 日课堂`;
}

function totalSecondsOf(q: LiveQuestion | null | undefined, fallback: number | null): number | null {
  const a = parseServerTime(q?.opened_at);
  const b = parseServerTime(q?.closes_at);
  if (a !== null && b !== null && b > a) return Math.round((b - a) / 1000);
  return fallback;
}

export function TeacherLive() {
  const router = useRouter();
  const params = useSearchParams();
  const wantClass = params.get("class");
  const inlineConsole = params.get("console") === "inline";
  const [inlinePreset, setInlinePreset] = useState<PipPreset>(() => asPreset(params.get("size")));
  // 调试框也能指定任意尺寸（&w=320&h=480），模拟老师把小窗拖成别的大小
  const [inlineCustom, setInlineCustom] = useState<{ w: number; h: number } | null>(() => {
    const w = Number(params.get("w"));
    const h = Number(params.get("h"));
    return w > 0 && h > 0 ? { w, h } : null;
  });
  const inlineSize = inlineCustom ?? { w: PIP_PRESETS[inlinePreset].w, h: PIP_PRESETS[inlinePreset].h };

  const [phase, setPhase] = useState<Phase>("loading");
  const [errText, setErrText] = useState("");
  const [classes, setClasses] = useState<ClassBrief[]>([]);
  const [live, setLive] = useState<LiveOut | null>(null);
  const [results, setResults] = useState<LiveResults | null>(null);
  const [view, setView] = useState<View>("demo");
  const [drawer, setDrawer] = useState<null | "drafts" | "ai" | "manual" | "auto">(null);
  const [exitOpen, setExitOpen] = useState(false);
  const [netErr, setNetErr] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [artifacts, setArtifacts] = useState<LiveArtifact[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [progress, setProgress] = useState<Record<string, string>>({});
  const [frameState, setFrameState] = useState<Record<string, FrameState>>({});
  /** 小窗"问小灯"里正在播的演示（与主区的 activeId 分开） */
  const [consoleArtId, setConsoleArtId] = useState<string | null>(null);
  /** 这一句是从哪儿发的：小窗发的演示只在小窗播，不换主区 */
  const originRef = useRef<Origin>("main");

  const liveRef = useRef<LiveOut | null>(null);
  useEffect(() => {
    liveRef.current = live;
  }, [live]);
  const lastSecondsRef = useRef<number | null>(60);
  const chatRef = useRef<TeacherChatHandle>(null);

  // ---------------------------------------------------------------- 开课
  useEffect(() => {
    let alive = true;
    (async () => {
      try {
        const list = await liveApi.classes();
        if (!alive) return;
        setClasses(list);
        const cls = list.find((c) => c.id === wantClass || c.name === wantClass) ?? list[0];
        if (!cls) {
          setPhase("noclass");
          return;
        }
        const l = await liveApi.start(cls.id, todayTitle(cls));
        if (!alive) return;
        setLive(l);
        setPhase("ready");
      } catch (e) {
        if (!alive) return;
        const st = liveStatus(e);
        if (st === 403) setPhase("forbidden");
        else {
          setErrText(liveErrorText(e));
          setPhase("error");
        }
      }
    })();
    return () => {
      alive = false;
    };
  }, [wantClass]);

  const cls = classes.find((c) => c.id === live?.class_id) ?? null;
  // 单题流程只认不带 batch 的题（小测的题另走 quiz 视图）
  const rawQ = live?.question ?? null;
  const question = rawQ && !rawQ.batch ? rawQ : null;
  const qOpen = question?.status === "open";

  // ---------------------------------------------------------------- 课前小测状态
  const [quizBatch, setQuizBatch] = useState<string | null>(null);
  const [quizRes, setQuizRes] = useState<LiveQuizResults | null>(null);
  const [quizSeconds, setQuizSeconds] = useState<number | null>(180);
  /** 发题标签收卷后默认显示哪一个的结果 */
  const [recent, setRecent] = useState<"question" | "quiz" | null>(null);
  const openBatchQ = (live?.questions ?? []).find((q) => q.batch && q.status === "open") ?? (rawQ?.batch && rawQ.status === "open" ? rawQ : null);
  const liveOpenBatch = openBatchQ?.batch ?? null;
  const quizCur = quizRes && quizRes.batch === quizBatch ? quizRes : null;
  const quizOpen = !!quizBatch && (quizCur ? quizCur.status === "open" : liveOpenBatch === quizBatch);
  const quizClosesAt = quizCur?.closes_at ?? openBatchQ?.closes_at ?? null;
  const quizRef = useRef<{ batch: string | null; open: boolean }>({ batch: null, open: false });
  useEffect(() => {
    quizRef.current = { batch: quizBatch, open: quizOpen };
  }, [quizBatch, quizOpen]);

  // ---------------------------------------------------------------- 轮询
  const refresh = useCallback(async () => {
    const cur = liveRef.current;
    if (!cur) return;
    try {
      const l = await liveApi.get(cur.id);
      setLive(l);
      setNetErr(null);
    } catch (e) {
      setNetErr(liveErrorText(e));
    }
  }, []);

  const fetchQuiz = useCallback(async (batch: string, summary?: "rule" | "0") => {
    const cur = liveRef.current;
    if (!cur) return null;
    try {
      const r = await liveApi.quizResults(cur.id, batch, summary);
      // 模型句没回来（null）时保留已有的规则句
      setQuizRes((prev) => (prev && prev.batch === batch && !r.summary && prev.summary ? { ...r, summary: prev.summary, summary_source: prev.summary_source } : r));
      return r;
    } catch {
      return null;
    }
  }, []);

  const fetchResults = useCallback(async (qid: string) => {
    const cur = liveRef.current;
    if (!cur) return;
    try {
      const r = await liveApi.results(cur.id, qid);
      setResults({ ...r, question_id: r.question_id ?? qid });
    } catch {
      /* open 期间拿不到就只显示倒计时 */
    }
  }, []);

  useEffect(() => {
    if (phase !== "ready" || !live?.id) return;
    let inflight = false;
    const tick = async () => {
      if (inflight) return;
      inflight = true;
      await refresh();
      const q = liveRef.current?.question;
      if (q && q.status === "open" && !q.batch) await fetchResults(q.id);
      if (quizRef.current.batch && quizRef.current.open) await fetchQuiz(quizRef.current.batch, "0");
      inflight = false;
    };
    const t = window.setInterval(tick, POLL_MS);
    return () => window.clearInterval(t);
  }, [phase, live?.id, refresh, fetchResults, fetchQuiz]);

  // 题目状态切换 → 主区视图
  const prevQ = useRef<{ id: string | null; status: string | null; init: boolean }>({ id: null, status: null, init: false });
  useEffect(() => {
    if (!live) return;
    const p = prevQ.current;
    const id = question?.id ?? null;
    const status = question?.status ?? null;
    if (!p.init) {
      prevQ.current = { id, status, init: true };
      if (status === "open") setView("question");
      return;
    }
    if (id !== p.id || status !== p.status) {
      if (status === "open") {
        setView("question");
        if (id !== p.id) setResults(null);
      } else if (status === "closed" && id) {
        setView("result");
        void fetchResults(id);
      }
      prevQ.current = { id, status, init: true };
    }
  }, [live, question?.id, question?.status, fetchResults]);

  // 到点收卷（只由这里做一次，显示用的倒计时组件不负责）
  const left = useSecondsLeft(qOpen ? question?.closes_at : null);
  const closingRef = useRef<string | null>(null);
  useEffect(() => {
    if (!live || !question || !qOpen || left === null || left > 0) return;
    if (closingRef.current === question.id) return;
    closingRef.current = question.id;
    const lid = live.id;
    const qid = question.id;
    (async () => {
      try {
        await liveApi.closeQuestion(lid, qid);
      } catch {
        /* 已经被别处收卷（409）也没关系 */
      }
      await refresh();
      await fetchResults(qid);
    })();
  }, [left, qOpen, live, question, refresh, fetchResults]);

  // 小测在别处（另一个标签页 / 刷新前）发出：接上。LiveOut.batch = 当前 / 最近发出的组（最近发的是单题时为 null）
  const recentBatch = live?.batch ?? liveOpenBatch;
  const prevBatch = useRef<string | null>(null);
  useEffect(() => {
    if (!recentBatch || recentBatch === prevBatch.current) return;
    prevBatch.current = recentBatch;
    setQuizBatch(recentBatch);
    setRecent("quiz");
    if (liveOpenBatch === recentBatch) setView("quiz");
    else void fetchQuiz(recentBatch);
  }, [recentBatch, liveOpenBatch, fetchQuiz]);

  /** 收卷后：先要规则句（立即上屏），再要小灯一句（模型）替换 */
  const finishQuiz = useCallback(
    async (batch: string) => {
      await refresh();
      await fetchQuiz(batch, "rule");
      await fetchQuiz(batch);
    },
    [refresh, fetchQuiz],
  );

  const quizLeft = useSecondsLeft(quizOpen ? quizClosesAt : null);
  const closingQuizRef = useRef<string | null>(null);
  useEffect(() => {
    if (!live || !quizBatch || !quizOpen || quizLeft === null || quizLeft > 0) return;
    if (closingQuizRef.current === quizBatch) return;
    closingQuizRef.current = quizBatch;
    const lid = live.id;
    const b = quizBatch;
    (async () => {
      try {
        await liveApi.closeQuiz(lid, b);
      } catch {
        /* 已经收过（409）也没关系 */
      }
      await finishQuiz(b);
    })();
  }, [quizLeft, quizOpen, quizBatch, live, finishQuiz]);

  const closeQuizNow = useCallback(async () => {
    const l = liveRef.current;
    const b = quizRef.current.batch;
    if (!l || !b) return;
    closingQuizRef.current = b;
    try {
      await liveApi.closeQuiz(l.id, b);
    } catch (e) {
      setNotice(liveErrorText(e));
    }
    await finishQuiz(b);
  }, [finishQuiz]);

  const onQuizOpened = useCallback(
    (q: QuizOpened, seconds: number) => {
      setQuizSeconds(seconds);
      setRecent("quiz");
      setDrawer(null);
      setView("quiz");
      if (q.batch) {
        prevBatch.current = q.batch;
        setQuizBatch(q.batch);
        setQuizRes(null);
        void fetchQuiz(q.batch, "0");
      }
      void refresh();
    },
    [fetchQuiz, refresh],
  );

  // ---------------------------------------------------------------- 本课总览
  const [overview, setOverview] = useState<LiveOverview | null>(null);
  const [ovError, setOvError] = useState<string | null>(null);
  const ovLoading = useRef(false);
  /** 先规则句（立即），再小灯一句（模型） */
  const loadOverview = useCallback(async () => {
    const cur = liveRef.current;
    if (!cur || ovLoading.current) return;
    ovLoading.current = true;
    try {
      const r = await liveApi.overview(cur.id, "rule");
      setOverview(r);
      setOvError(null);
      const m = await liveApi.overview(cur.id, "1");
      setOverview(m.summary ? m : { ...m, summary: r.summary, summary_source: r.summary_source });
    } catch (e) {
      setOvError(liveErrorText(e));
    } finally {
      ovLoading.current = false;
    }
  }, []);

  // 收卷后分析可能晚到：没拿到就每 2 s 再要，最多 8 次（主区在别的视图、只在小窗里看结果时也要）。
  // 依赖只用题目 id / 状态：live 每 2 s 轮询会换掉 question 对象，用整个对象当依赖会让计数一直从 0 重来。
  const closedQid = question?.status === "closed" ? question.id : null;
  const haveAnalysis = !!closedQid && results?.question_id === closedQid && !!results.analysis;
  useEffect(() => {
    if (!closedQid || haveAnalysis) return;
    let n = 0;
    const t = window.setInterval(() => {
      n += 1;
      if (n > 8) {
        window.clearInterval(t);
        return;
      }
      void fetchResults(closedQid);
    }, POLL_MS);
    return () => window.clearInterval(t);
  }, [closedQid, haveAnalysis, fetchResults]);

  // ---------------------------------------------------------------- 小灯
  const onArtifact = useCallback((a: LiveArtifact, fromHistory: boolean) => {
    setArtifacts((list) => (list.some((x) => x.id === a.id) ? list : [...list, a]));
    setConsoleArtId(a.id);
    if (fromHistory) setActiveId(a.id);
    else if (originRef.current === "main") {
      setActiveId(a.id);
      setView("demo");
    }
  }, []);
  const chat = useLiveChat(phase === "ready" ? (live?.id ?? null) : null, onArtifact);
  // 主区只放主窗口这边出的 / 投过来的（小窗里出的演示不自动上大屏）
  const active = artifacts.find((a) => a.id === activeId) ?? null;
  const consoleArt = artifacts.find((a) => a.id === consoleArtId) ?? artifacts[artifacts.length - 1] ?? null;

  const sendFrom = useCallback(
    (origin: Origin, text: string, opts?: { demo?: boolean }) => {
      if (chat.busy) return;
      originRef.current = origin;
      // 演示类请求走快速通道（不经编排器的模型回合）；其它照旧 /api/chat
      if (opts?.demo || looksLikeDemo(text)) {
        void chat.sendDemo(text, origin === "console" ? "在小窗里播放" : "已放到大屏");
        return;
      }
      // 带上发话这一侧正在看的演示（小窗就是小窗里播的那个）
      const ctxArt = origin === "console" ? consoleArt : active;
      const st = ctxArt ? frameState[ctxArt.id] : undefined;
      void chat.send(text, ctxArt && ctxArt.kind !== "material" ? { artifact_id: ctxArt.id, ...(st ?? {}) } : null);
    },
    [chat, active, consoleArt, frameState],
  );
  const sendChat = useCallback((text: string, opts?: { demo?: boolean }) => sendFrom("main", text, opts), [sendFrom]);
  const sendConsole = useCallback((text: string, opts?: { demo?: boolean }) => sendFrom("console", text, opts), [sendFrom]);

  const lastLine = useMemo(() => {
    for (let i = chat.messages.length - 1; i >= 0; i--) {
      const m = chat.messages[i];
      if (m.role === "assistant" && m.content.trim()) return firstSentence(m.content);
    }
    return "";
  }, [chat.messages]);

  // ---------------------------------------------------------------- 发题
  const onOpened = useCallback((q: LiveQuestion, seconds: number) => {
    lastSecondsRef.current = seconds;
    setRecent("question");
    setResults(null);
    setLive((l) => (l ? { ...l, question: { ...q, status: "open" }, questions: (l.questions ?? []).map((x) => (x.id === q.id ? { ...x, status: "open" } : x)) } : l));
    setDrawer(null);
    setView("question");
  }, []);

  const closeNow = useCallback(async () => {
    const l = liveRef.current;
    const q = l?.question;
    if (!l || !q || q.status !== "open") return;
    closingRef.current = q.id;
    try {
      await liveApi.closeQuestion(l.id, q.id);
    } catch (e) {
      setNotice(liveErrorText(e));
    }
    await refresh();
    await fetchResults(q.id);
  }, [refresh, fetchResults]);

  // ---------------------------------------------------------------- 浮窗
  const pip = usePip(live ? `/teacher/live/pip?id=${encodeURIComponent(live.id)}` : null, setNotice);
  const qLine = useQuestionLine(question || !live ? live : { ...live, question: null }, qOpen ? (results?.question_id === question?.id ? results.answered : (question?.answered ?? null)) : null);
  const join = useJoinInvite(live?.class_id ?? null, phase === "ready" && view === "join");

  /** 小窗里的"投到主屏"：主区换成对应视图，并试着把主窗口叫到前台 */
  const project = useCallback((v: View) => {
    setDrawer(null);
    setView(v);
    window.focus();
  }, []);

  useEffect(() => {
    if (typeof BroadcastChannel === "undefined" || !live) return;
    const ch = new BroadcastChannel(LIVE_CHANNEL);
    ch.onmessage = (e: MessageEvent<LiveChannelMsg>) => {
      const m = e.data;
      if (!m) return;
      if (m.type === "focus") window.focus();
      else if (m.type === "hello") ch.postMessage({ type: "snapshot", liveId: live.id, lastLine } satisfies LiveChannelMsg);
    };
    ch.postMessage({ type: "snapshot", liveId: live.id, lastLine } satisfies LiveChannelMsg);
    return () => ch.close();
  }, [live?.id, lastLine]); // eslint-disable-line react-hooks/exhaustive-deps

  // ---------------------------------------------------------------- 退出
  const endClass = async () => {
    if (live) {
      try {
        await liveApi.close(live.id);
      } catch {
        /* 已经关了 */
      }
    }
    pip.close();
    router.push("/teacher");
  };

  // ---------------------------------------------------------------- 渲染
  if (phase !== "ready" || !live) {
    return (
      <div style={{ ...PAGE_ROOT, position: "fixed", inset: 0, zIndex: 40, display: "flex", alignItems: "center", justifyContent: "center" }}>
        <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 14, padding: 32, background: "var(--panel)", border: "1px solid var(--line)", borderRadius: 8, maxWidth: 420, textAlign: "center" }}>
          <LiveMascot size={48} />
          <div style={{ fontSize: 16, fontWeight: 700 }}>
            {phase === "loading" ? "正在开课…" : phase === "forbidden" ? "课堂模式只给老师用" : phase === "noclass" ? "还没有班级" : "课堂没开起来"}
          </div>
          <div style={{ fontSize: 13.5, color: "var(--ink-2)", lineHeight: 1.7 }}>
            {phase === "forbidden"
              ? "学生请打开课堂答题页。"
              : phase === "noclass"
                ? "先在班级页建一个班级，再进入课堂。"
                : phase === "error"
                  ? errText
                  : ""}
          </div>
          {phase === "forbidden" && (
            <Link href="/live" style={{ ...tbPrimary, height: 40, padding: "0 18px" }}>
              去课堂答题页
            </Link>
          )}
          {(phase === "noclass" || phase === "error") && (
            <Link href="/teacher" style={{ ...tbBtn, height: 40, padding: "0 18px" }}>
              回课程页
            </Link>
          )}
        </div>
      </div>
    );
  }

  const online = live.online ?? results?.total_online ?? null;
  const resQ = results && results.question_id === question?.id ? results : null;
  const corr = question ? answerKey(question, resQ?.answer ?? question.answer) : null;
  const counts = question ? normalizeCounts(question, resQ?.counts) : {};
  const answered = resQ?.answered ?? question?.answered ?? 0;
  const analysis = resQ?.analysis ?? question?.analysis ?? null;
  const draftsCount = (live.questions ?? []).filter((q) => q.status === "draft").length;
  const studentUrl = typeof window !== "undefined" ? `${window.location.host}/live` : "/live";
  const liveTitle = live.title || live.class_name || cls?.name || "课堂";
  // 小窗迷你条上的状态：小测进行中 / 刚收卷时说小测，否则说单题
  const consoleLine = quizOpen
    ? { text: `小测 ${quizLeft !== null && quizLeft > 0 ? fmtSeconds(quizLeft) : "时间到"} · 做完 ${quizCur?.students_finished ?? 0}`, urgent: quizLeft !== null && quizLeft <= 10 }
    : recent === "quiz" && quizCur
      ? { text: "小测已收卷", urgent: false }
      : qLine;

  // 课堂控制台：浮窗（Document PiP）和调试框共用；小窗里发的演示只在小窗播，"投到主屏"再换主区
  const renderConsole = (size: { w: number; h: number }, onPreset: (p: PipPreset) => Promise<string | null> | string | null) => (
    <LiveConsole
      size={size}
      onPreset={onPreset}
      initialTab={inlineConsole ? asTab(params.get("tab")) : undefined}
      onFocusMain={() => window.focus()}
      title={liveTitle}
      live={live}
      online={online}
      questionLine={consoleLine}
      lastLine={lastLine}
      chat={{ messages: chat.messages, busy: chat.busy, status: chat.status, error: chat.error, ready: !!chat.sessionId, sessionId: chat.sessionId, stop: chat.stop }}
      onSend={sendConsole}
      artifact={consoleArt}
      onPickArtifact={(a) => setConsoleArtId(a.id)}
      onProjectArtifact={(a) => {
        setActiveId(a.id);
        project("demo");
      }}
      onFrameState={(id, s) => setFrameState((m) => ({ ...m, [id]: s }))}
      question={question}
      results={results}
      lastSeconds={lastSecondsRef.current}
      contextBrief={consoleArt?.meta?.brief ?? active?.meta?.brief ?? null}
      onOpened={onOpened}
      onChanged={() => void refresh()}
      onCloseNow={() => void closeNow()}
      onProjectQuestion={() => project(qOpen ? "question" : "result")}
      recent={recent}
      quiz={quizCur}
      quizOpen={quizOpen}
      quizSeconds={quizSeconds}
      onQuizOpened={onQuizOpened}
      onCloseQuiz={() => void closeQuizNow()}
      onProjectQuiz={() => project("quiz")}
      overview={overview}
      overviewError={ovError}
      onLoadOverview={() => void loadOverview()}
      onProjectOverview={() => {
        void loadOverview();
        project("overview");
      }}
      onProjectJoin={() => project("join")}
    />
  );

  return (
    <div style={{ ...PAGE_ROOT, position: "fixed", inset: 0, zIndex: 40, display: "flex", flexDirection: "column" }}>
      {/* 工具条 */}
      <header style={{ flex: "none", height: 48, boxSizing: "border-box", display: "flex", alignItems: "center", gap: 10, padding: "0 12px 0 16px", background: "var(--panel)", borderBottom: "1px solid var(--line)" }}>
        <LiveMascot size={22} />
        <span style={{ fontSize: 15, fontWeight: 700, minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{live.title || live.class_name || cls?.name || "课堂"}</span>
        <span style={{ flex: "none", fontSize: 12, padding: "2px 8px", borderRadius: 4, background: "var(--amber-soft)", color: "var(--amber-deep)" }}>上课中</span>
        <span style={{ flex: "none", fontSize: 13, color: "var(--ink-2)" }}>
          在线 <span style={{ fontFamily: MONO, color: "var(--ink)", fontWeight: 500 }}>{online ?? "–"}</span>
          {cls?.student_count ? <span style={{ fontFamily: MONO }}> / {cls.student_count}</span> : null}
        </span>
        {question && question.status !== "draft" && (
          <button type="button" onClick={() => setView(qOpen ? "question" : "result")} style={{ ...tbBtn, height: 28, background: qLine.urgent ? "var(--amber-soft)" : "var(--chip)", border: 0, fontFamily: MONO, fontSize: 12.5 }}>
            {qLine.text}
          </button>
        )}
        {quizBatch && (
          <button type="button" onClick={() => setView("quiz")} style={{ ...tbBtn, height: 28, background: quizOpen && quizLeft !== null && quizLeft <= 10 ? "var(--amber-soft)" : "var(--chip)", border: 0, fontFamily: MONO, fontSize: 12.5 }}>
            {quizOpen ? `小测 ${quizLeft !== null ? fmtSeconds(quizLeft) : ""} · 做完 ${quizCur?.students_finished ?? 0}` : "小测已收卷"}
          </button>
        )}
        {netErr && <span style={{ flex: "none", fontSize: 12, color: "var(--bad)" }}>连接不稳，正在重试</span>}
        <span style={{ flex: 1 }} />
        <button type="button" onClick={() => setDrawer(qOpen || quizOpen ? null : "auto")} disabled={qOpen || quizOpen} title={qOpen ? "这道题还没收卷" : quizOpen ? "小测还没收卷" : undefined} style={{ ...tbPrimary, opacity: qOpen || quizOpen ? 0.5 : 1 }}>
          发题{draftsCount ? <span style={{ fontFamily: MONO, fontSize: 12, opacity: 0.8 }}>{draftsCount}</span> : null}
        </button>
        <button
          type="button"
          onClick={() => {
            setDrawer(null);
            chatRef.current?.focus("演示：", { demo: true });
          }}
          style={tbBtn}
        >
          生成动画
        </button>
        <button type="button" onClick={() => (pip.active ? pip.close() : void pip.open())} aria-pressed={pip.active} style={tbBtn}>
          {pip.active ? "收起浮窗" : "浮窗"}
        </button>
        <button type="button" onClick={() => setView("join")} aria-pressed={view === "join"} style={tbBtn}>
          扫码进课堂
        </button>
        <button
          type="button"
          onClick={() => {
            void loadOverview();
            setView("overview");
          }}
          aria-pressed={view === "overview"}
          style={tbBtn}
        >
          本课总览
        </button>
        <Link href="/teacher/assignments/new" target="_blank" rel="noreferrer" style={tbBtn}>
          布置作业
        </Link>
        <button type="button" onClick={() => setExitOpen(true)} style={tbBtn}>
          退出
        </button>
      </header>

      <div style={{ flex: 1, minHeight: 0, display: "flex", position: "relative" }}>
        {/* 主区 */}
        <main style={{ flex: 1, minWidth: 0, display: "flex", flexDirection: "column", padding: 20, gap: 12 }}>
          {view === "demo" && (
            <>
              {active ? (
                <section style={{ flex: 1, minHeight: 0, display: "flex", flexDirection: "column", background: "var(--panel)", border: "1px solid var(--line)", borderRadius: 8, overflow: "hidden" }}>
                  <div style={{ flex: "none", height: 44, display: "flex", alignItems: "center", gap: 10, padding: "0 16px", borderBottom: "1px solid var(--line-soft)" }}>
                    <span style={{ fontSize: 13, color: "var(--ink-2)" }}>演示</span>
                    <span style={{ fontSize: 15, fontWeight: 700, minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{active.title}</span>
                    {progress[active.id] && <span style={{ fontFamily: MONO, fontSize: 13, color: "var(--ink-2)" }}>{progress[active.id]}</span>}
                    <span style={{ flex: 1 }} />
                    {artifacts.length > 1 && (
                      <>
                        <button type="button" aria-label="上一个演示" disabled={artifacts[0].id === active.id} onClick={() => setActiveId(artifacts[artifacts.findIndex((a) => a.id === active.id) - 1]?.id ?? active.id)} style={{ ...tbBtn, height: 28, opacity: artifacts[0].id === active.id ? 0.4 : 1 }}>
                          ‹ 上一个
                        </button>
                        <span style={{ fontFamily: MONO, fontSize: 12, color: "var(--ink-2)" }}>
                          {artifacts.findIndex((a) => a.id === active.id) + 1} / {artifacts.length}
                        </span>
                        <button type="button" aria-label="下一个演示" disabled={artifacts[artifacts.length - 1].id === active.id} onClick={() => setActiveId(artifacts[artifacts.findIndex((a) => a.id === active.id) + 1]?.id ?? active.id)} style={{ ...tbBtn, height: 28, opacity: artifacts[artifacts.length - 1].id === active.id ? 0.4 : 1 }}>
                          下一个 ›
                        </button>
                      </>
                    )}
                  </div>
                  <LiveFrame
                    artifact={active}
                    sessionId={chat.sessionId}
                    onProgress={(t) => setProgress((p) => ({ ...p, [active.id]: t }))}
                    onState={(s) => setFrameState((m) => ({ ...m, [active.id]: s }))}
                  />
                </section>
              ) : (
                <section style={{ flex: 1, minHeight: 0, display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", gap: 20, background: "var(--panel)", border: "1px solid var(--line)", borderRadius: 8, textAlign: "center", padding: 32 }}>
                  <LiveMascot size={72} />
                  <div style={{ fontSize: 30, fontWeight: 700 }}>课堂开始了</div>
                  <div style={{ display: "flex", flexDirection: "column", gap: 8, alignItems: "center" }}>
                    <span style={{ fontSize: 16, color: "var(--ink-2)" }}>同学们用手机打开</span>
                    <span style={{ fontFamily: MONO, fontSize: 36, fontWeight: 700, padding: "8px 20px", borderRadius: 8, background: "var(--chip)" }}>{studentUrl}</span>
                    <span style={{ fontSize: 14, color: "var(--ink-2)" }}>登录后就能收到随堂题</span>
                  </div>
                  <div style={{ fontSize: 14, color: "var(--ink-2)", maxWidth: 520, lineHeight: 1.8 }}>想演示什么，在右边跟小灯说一句，动画会放在这里。</div>
                </section>
              )}
            </>
          )}

          {view === "quiz" && <QuizProjection res={quizCur} lastSeconds={quizSeconds} onCloseNow={() => void closeQuizNow()} onBack={() => setView("demo")} />}
          {view === "overview" && <OverviewProjection data={overview} error={ovError} onRefresh={() => void loadOverview()} onBack={() => setView("demo")} />}
          {view === "join" && <JoinProjection code={join.code} error={join.error} onRetry={() => void join.reload()} onBack={() => setView("demo")} />}

          {(view === "question" || view === "result") && question && (
            <section style={{ flex: 1, minHeight: 0, display: "flex", gap: 20 }}>
              <div style={{ flex: "1 1 58%", minWidth: 0, overflowY: "auto", background: "var(--panel)", border: "1px solid var(--line)", borderRadius: 8, padding: "32px 36px", display: "flex", flexDirection: "column", gap: 24 }}>
                <QuestionCard q={question} variant="project" reveal={view === "result"} correctKey={corr} />
                {view === "result" && (resQ?.explanation ?? question.explanation) && (
                  <div style={{ fontSize: 20, lineHeight: 1.7, color: "var(--ink)", borderTop: "1px solid var(--line-soft)", paddingTop: 18 }}>
                    <span style={{ color: "var(--ink-2)" }}>解析　</span>
                    {resQ?.explanation ?? question.explanation}
                  </div>
                )}
              </div>
              <div style={{ flex: "1 1 42%", minWidth: 320, display: "flex", flexDirection: "column", gap: 16 }}>
                <div style={{ background: "var(--panel)", border: "1px solid var(--line)", borderRadius: 8, padding: "24px 28px", display: "flex", flexDirection: "column", gap: 18 }}>
                  {view === "question" ? (
                    <Countdown closesAt={question.closes_at} total={totalSecondsOf(question, lastSecondsRef.current)} size="xl" />
                  ) : (
                    <div style={{ display: "flex", alignItems: "baseline", gap: 14 }}>
                      <span style={{ fontFamily: MONO, fontSize: 96, fontWeight: 700, lineHeight: 1 }}>{ratePct(resQ?.correct_rate) ?? "–"}</span>
                      <span style={{ fontSize: 22, color: "var(--ink-2)" }}>% 答对</span>
                    </div>
                  )}
                  <div style={{ fontSize: 22, color: "var(--ink-2)" }}>
                    已答 <span style={{ fontFamily: MONO, fontSize: 34, fontWeight: 700, color: "var(--ink)" }}>{answered}</span>
                    <span style={{ margin: "0 8px" }}>/</span>
                    在线 <span style={{ fontFamily: MONO, fontSize: 34, fontWeight: 700, color: "var(--ink)" }}>{resQ?.total_online ?? online ?? "–"}</span>
                  </div>
                </div>
                <div style={{ flex: 1, minHeight: 0, background: "var(--panel)", border: "1px solid var(--line)", borderRadius: 8, padding: "24px 28px", display: "flex", flexDirection: "column", justifyContent: "flex-end", gap: 16 }}>
                  {question.kind === "fill" ? (
                    Object.keys(counts).length ? (
                      <Histogram items={histItems(question, counts, view === "result" ? corr : null)} total={answered} layout="horizontal" size="xl" />
                    ) : (
                      <div style={{ fontSize: 18, color: "var(--ink-2)" }}>{view === "question" ? "答案会在这里汇总" : "没有人作答"}</div>
                    )
                  ) : (
                    <Histogram items={histItems(question, counts, view === "result" ? corr : null)} total={answered} size="xl" height={220} />
                  )}
                </div>
                {view === "result" && (
                  <div style={{ display: "flex", gap: 12, alignItems: "flex-start", background: "var(--amber-soft)", borderRadius: 8, padding: "16px 18px" }}>
                    <LiveMascot size={32} />
                    <div style={{ fontSize: 20, lineHeight: 1.6, color: "var(--amber-deep)" }}>{analysis || "小灯正在看大家的答案…"}</div>
                  </div>
                )}
                <div style={{ display: "flex", gap: 10 }}>
                  {view === "question" ? (
                    <button type="button" onClick={closeNow} style={{ ...bigBtn, background: "var(--ink)", color: "#FFFFFF", border: 0 }}>
                      现在收卷
                    </button>
                  ) : (
                    <button type="button" onClick={() => setDrawer("auto")} style={{ ...bigBtn, background: "var(--ink)", color: "#FFFFFF", border: 0 }}>
                      再发一题
                    </button>
                  )}
                  <button type="button" onClick={() => setView("demo")} style={bigBtn}>
                    回到演示
                  </button>
                  {view === "question" && left !== null && left > 0 && <span style={{ alignSelf: "center", fontSize: 13, color: "var(--ink-2)" }}>剩 {fmtSeconds(left)} 自动收卷</span>}
                </div>
              </div>
            </section>
          )}
          {notice && (
            <div role="status" style={{ flex: "none", display: "flex", alignItems: "center", gap: 10, fontSize: 13, padding: "8px 12px", borderRadius: 6, background: "var(--bad-soft)", color: "var(--bad)" }}>
              {notice}
              <button type="button" onClick={() => setNotice(null)} style={{ marginLeft: "auto", border: 0, background: "transparent", color: "inherit", cursor: "pointer", fontFamily: "inherit" }}>
                知道了
              </button>
            </div>
          )}
        </main>

        <TeacherChat
          ref={chatRef}
          messages={chat.messages}
          busy={chat.busy}
          status={chat.status}
          error={chat.error}
          ready={!!chat.sessionId}
          activeArtifactId={view === "demo" ? (active?.id ?? null) : null}
          onSend={sendChat}
          onStop={chat.stop}
          onShowArtifact={(a) => {
            setActiveId(a.id);
            setView("demo");
          }}
        />

        {drawer && (
          <QuestionDrawer
            live={live}
            contextBrief={active?.meta?.brief ?? null}
            initialTab={drawer === "auto" ? undefined : drawer}
            onClose={() => setDrawer(null)}
            onOpened={onOpened}
            onQuizOpened={onQuizOpened}
            onChanged={() => void refresh()}
          />
        )}
      </div>

      {exitOpen && (
        <div role="dialog" aria-label="退出课堂" style={{ position: "fixed", inset: 0, zIndex: 60, background: "rgba(22,33,59,.32)", display: "flex", alignItems: "center", justifyContent: "center" }}>
          <div style={{ width: 400, background: "var(--panel)", borderRadius: 8, border: "1px solid var(--line)", padding: 24, display: "flex", flexDirection: "column", gap: 14 }}>
            <div style={{ fontSize: 16, fontWeight: 700 }}>退出课堂模式</div>
            <div style={{ fontSize: 14, color: "var(--ink-2)", lineHeight: 1.7 }}>下课会结束本次课堂，学生手机上回到“老师还没开始上课”；只离开的话课堂继续，回来还是这一节。</div>
            <div style={{ display: "flex", gap: 10, justifyContent: "flex-end" }}>
              <button type="button" onClick={() => setExitOpen(false)} style={bigBtn}>
                取消
              </button>
              <button
                type="button"
                onClick={() => {
                  pip.close();
                  router.push("/teacher");
                }}
                style={bigBtn}
              >
                只离开
              </button>
              <button type="button" onClick={endClass} style={{ ...bigBtn, border: 0, background: "var(--ink)", color: "#FFFFFF" }}>
                下课
              </button>
            </div>
          </div>
        </div>
      )}

      <PipHost container={pip.container}>{renderConsole(pip.size, pip.resize)}</PipHost>

      {inlineConsole && (
        <div
          aria-label="课堂控制台（调试框）"
          style={{
            position: "fixed",
            left: 16,
            bottom: 16,
            zIndex: 70,
            width: inlineSize.w,
            height: inlineSize.h,
            border: "1px solid var(--line)",
            borderRadius: 8,
            overflow: "hidden",
            boxShadow: "0 12px 32px rgba(22,33,59,.18)",
            background: "var(--panel)",
          }}
        >
          {renderConsole(inlineSize, (p) => {
            setInlinePreset(p);
            setInlineCustom(null);
            return null;
          })}
        </div>
      )}
    </div>
  );
}
