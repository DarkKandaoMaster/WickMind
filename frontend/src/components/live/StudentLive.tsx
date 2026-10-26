"use client";

// 学生课堂答题页 /live（手机优先，桌面也能用）。每 2 s 拉 GET /api/live/current（顺便算"在线"），页面在后台时不拉。
// 四个状态：没有课堂 → "老师还没开始上课"；有课堂没题 → "正在上课 · 等老师发题"；
// 题目 open → 大号题干 + ≥56 高的选项按钮 + 倒计时，截止前可改；收卷 → 分布条 + 我的对错 + 正确答案 + 解析。
// 课前小测（current.quiz）：作答中一道道做（StudentQuiz），收卷后逐题看对错与解析；收卷后的单题结果和小测结果按谁最近出现决定显示哪个。

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  answerKey,
  liveApi,
  liveErrorText,
  liveStatus,
  normalizeCounts,
  ratePct,
  secondsLeft,
  submitValue,
  type LiveCurrent,
  type LiveResults,
  type StudentQuestion,
} from "@/lib/api-live";
import { Countdown } from "./Countdown";
import { Histogram } from "./Histogram";
import { QuestionCard, histItems, type CardQuestion } from "./QuestionCard";
import { StudentQuizAnswer, StudentQuizReview } from "./StudentQuiz";
import { LiveMascot, MONO, PAGE_ROOT } from "./tokens";

const POLL_MS = 2000;

const panel = {
  background: "var(--panel)",
  border: "1px solid var(--line)",
  borderRadius: 8,
  padding: 16,
  display: "flex",
  flexDirection: "column",
  gap: 14,
} as const;

export function StudentLive() {
  const [data, setData] = useState<LiveCurrent | null>(null);
  const [netErr, setNetErr] = useState<string | null>(null);
  const [mine, setMine] = useState<Record<string, string>>({});
  const [pending, setPending] = useState<{ qid: string; key: string } | null>(null);
  const [submitErr, setSubmitErr] = useState<string | null>(null);
  const [, force] = useState(0);
  const cache = useRef<Record<string, StudentQuestion>>({});
  const lastQ = useRef<StudentQuestion | null>(null);
  /** 最近出现的是单题还是小测（两边都收卷后显示最近的那个） */
  const lastSeen = useRef<{ kind: "single" | "quiz" | null; q: string | null; batch: string | null }>({ kind: null, q: null, batch: null });

  const poll = useCallback(async () => {
    try {
      const d = await liveApi.current();
      if (d.quiz && d.quiz.batch !== lastSeen.current.batch) lastSeen.current = { ...lastSeen.current, kind: "quiz", batch: d.quiz.batch };
      if (d.question && d.question.id !== lastSeen.current.q) lastSeen.current = { ...lastSeen.current, kind: "single", q: d.question.id };
      if (d.question) {
        cache.current[d.question.id] = d.question;
        lastQ.current = d.question;
        const srv = d.question.my_answer;
        if (srv) setMine((m) => (m[d.question!.id] ? m : { ...m, [d.question!.id]: srv }));
      }
      setData(d);
      setNetErr(null);
    } catch (e) {
      setNetErr(liveErrorText(e));
    }
  }, []);

  useEffect(() => {
    void poll();
    let inflight = false;
    const tick = async () => {
      if (document.visibilityState !== "visible" || inflight) return;
      inflight = true;
      await poll();
      inflight = false;
    };
    const t = window.setInterval(tick, POLL_MS);
    const onVis = () => {
      if (document.visibilityState === "visible") void tick();
    };
    document.addEventListener("visibilitychange", onVis);
    return () => {
      window.clearInterval(t);
      document.removeEventListener("visibilitychange", onVis);
    };
  }, [poll]);

  const q = data?.question ?? null;
  const left = q ? secondsLeft(q.closes_at) : null;
  const answering = !!q && (left === null || left > 0);

  // 倒计时到 0 时立刻重渲染一次（切成"时间到"），不等下一次轮询
  useEffect(() => {
    if (!q || left === null || left <= 0) return;
    const t = window.setTimeout(() => force((n) => n + 1), Math.ceil(left * 1000) + 50);
    return () => window.clearTimeout(t);
  }, [q, left]);

  const pick = async (key: string) => {
    if (!q || !answering) return;
    const prev = mine[q.id];
    if (prev === key && q.kind !== "fill") return;
    setPending({ qid: q.id, key });
    setSubmitErr(null);
    setMine((m) => ({ ...m, [q.id]: key }));
    try {
      await liveApi.answer(q.id, submitValue(key));
    } catch (e) {
      setMine((m) => {
        const n = { ...m };
        if (prev) n[q.id] = prev;
        else delete n[q.id];
        return n;
      });
      setSubmitErr(liveStatus(e) === 409 ? "已经收卷了，这次没交上。" : `没交上：${liveErrorText(e)}`);
    } finally {
      setPending(null);
    }
  };

  const live = data?.live ?? null;
  const results = data?.results ?? null;
  const quiz = data?.quiz ?? null;
  const quizLeft = quiz?.status === "open" ? secondsLeft(quiz.closes_at) : null;
  const quizAnswering = !!quiz && quiz.status === "open" && (quizLeft === null || quizLeft > 0);
  const preferQuiz = lastSeen.current.kind === "quiz";

  let body: React.ReactNode;
  if (!data) {
    body = <Center title={netErr ? "连不上服务器" : "正在进入课堂…"} sub={netErr ? "正在重试，不用刷新。" : ""} />;
  } else if (!live) {
    body = <Center title="老师还没开始上课" sub="开始上课后这里会自动出现题目，不用刷新。" link={{ href: "/", text: "回首页" }} />;
  } else if (quiz && quiz.status === "open") {
    body = quizAnswering ? <StudentQuizAnswer quiz={quiz} answering /> : <Center title="时间到" sub="小测的答案已经交上了，等老师收卷公布结果。" />;
  } else if (quiz && preferQuiz && !(q && answering)) {
    body = <StudentQuizReview quiz={quiz} />;
  } else if (q && answering) {
    const myKey = mine[q.id] ?? null;
    body = (
      <section style={panel} aria-label="随堂题">
        <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
          <span style={{ fontSize: 14, fontWeight: 700 }}>随堂题</span>
          <span style={{ fontSize: 12, color: "var(--ink-2)" }}>截止前可以改答案</span>
          <span style={{ marginLeft: "auto" }}>
            <Countdown closesAt={q.closes_at} size="md" bare />
          </span>
        </div>
        <QuestionCard q={q} variant="answer" mineKey={myKey} pendingKey={pending?.qid === q.id ? pending.key : null} onPick={pick} />
        <div aria-live="polite" style={{ fontSize: 13, color: submitErr ? "var(--bad)" : "var(--ink-2)", minHeight: 20 }}>
          {submitErr ?? (myKey ? `已提交${q.kind === "fill" ? "" : `：${q.kind === "truefalse" ? (myKey === "对" ? "正确" : "错误") : myKey}`} · 截止前可以改` : q.kind === "fill" ? "填好后点提交" : "点一个选项就提交了")}
        </div>
      </section>
    );
  } else if (q && !answering && !(results && (!results.question_id || results.question_id === q.id) && results.counts)) {
    body = <Center title="时间到" sub={mine[q.id] ? "你的答案已经交上了，等老师公布结果。" : "这道题没来得及交，等老师公布结果。"} />;
  } else if (results) {
    body = <ResultView results={results} q={pickQuestion(results, cache.current, lastQ.current)} myLocal={mine} />;
  } else {
    body = <Waiting title={live.title} />;
  }

  return (
    <div style={{ ...PAGE_ROOT, position: "fixed", inset: 0, zIndex: 40, overflowY: "auto", display: "flex", flexDirection: "column" }}>
      <header style={{ flex: "none", height: 56, boxSizing: "border-box", display: "flex", alignItems: "center", gap: 10, padding: "0 16px", background: "var(--panel)", borderBottom: "1px solid var(--line)" }}>
        <Link href="/" aria-label="回首页" style={{ display: "inline-flex" }}>
          <LiveMascot size={24} />
        </Link>
        <span style={{ fontSize: 16, fontWeight: 700, flex: "none" }}>课堂</span>
        {live && <span style={{ fontSize: 13, color: "var(--ink-2)", minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{live.title}</span>}
        {netErr && data && <span style={{ marginLeft: "auto", flex: "none", fontSize: 12, color: "var(--bad)" }}>网络不稳，重试中</span>}
      </header>
      <main style={{ width: "100%", maxWidth: 560, margin: "0 auto", boxSizing: "border-box", padding: 16, display: "flex", flexDirection: "column", gap: 14 }}>{body}</main>
    </div>
  );
}

function pickQuestion(r: LiveResults, cache: Record<string, StudentQuestion>, last: StudentQuestion | null): CardQuestion | null {
  if (r.stem) return { kind: r.kind ?? "choice", stem: r.stem, options: r.options ?? null };
  const c = r.question_id ? cache[r.question_id] : last;
  return c ?? null;
}

function ResultView({ results, q, myLocal }: { results: LiveResults; q: CardQuestion | null; myLocal: Record<string, string> }) {
  const kind = q?.kind ?? results.kind ?? (results.counts && "对" in results.counts ? "truefalse" : "choice");
  const shape: CardQuestion = q ?? { kind, stem: "", options: kind === "choice" ? Object.keys(results.counts ?? {}).map(() => "") : null };
  const correct = answerKey(shape, results.answer);
  const myRaw = results.my_answer ?? (results.question_id ? myLocal[results.question_id] : undefined) ?? null;
  const my = answerKey(shape, myRaw);
  const right = results.my_correct ?? (my !== null && correct !== null ? my === correct : null);
  const counts = normalizeCounts(shape, results.counts);
  const rate = ratePct(results.correct_rate);
  const showAns = shape.kind === "truefalse" ? (correct === "对" ? "正确" : "错误") : correct;

  return (
    <>
      <section style={panel} aria-label="结果">
        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
          {my === null ? (
            <span style={{ fontSize: 15, fontWeight: 700, padding: "4px 10px", borderRadius: 4, background: "var(--chip)" }}>这题没作答</span>
          ) : right === null ? (
            <span style={{ fontSize: 15, fontWeight: 700, padding: "4px 10px", borderRadius: 4, background: "var(--chip)" }}>已作答</span>
          ) : (
            <span style={{ fontSize: 15, fontWeight: 700, padding: "4px 10px", borderRadius: 4, background: right ? "var(--ok-soft)" : "var(--bad-soft)", color: right ? "var(--ok)" : "var(--bad)" }}>
              {right ? "答对了" : "答错了"}
            </span>
          )}
          {showAns && (
            <span style={{ fontSize: 14 }}>
              正确答案 <span style={{ fontFamily: MONO, fontWeight: 700 }}>{showAns}</span>
            </span>
          )}
        </div>
        {q && q.stem && <QuestionCard q={q} variant="result" correctKey={correct} mineKey={my} />}
        {results.explanation && (
          <div style={{ fontSize: 14.5, lineHeight: 1.75, borderTop: "1px solid var(--line-soft)", paddingTop: 12 }}>
            <span style={{ color: "var(--ink-2)" }}>解析：</span>
            {results.explanation}
          </div>
        )}
      </section>
      <section style={panel} aria-label="全班分布">
        <div style={{ display: "flex", alignItems: "baseline", gap: 8 }}>
          <span style={{ fontSize: 14, fontWeight: 700 }}>全班</span>
          <span style={{ fontSize: 13, color: "var(--ink-2)" }}>
            已答 <span style={{ fontFamily: MONO, color: "var(--ink)" }}>{results.answered}</span> 人{rate !== null && <> · 答对 <span style={{ fontFamily: MONO, color: "var(--ink)" }}>{rate}%</span></>}
          </span>
        </div>
        <Histogram items={histItems(shape, counts, correct, my)} total={results.answered} layout="horizontal" />
      </section>
      <div style={{ fontSize: 13, color: "var(--ink-2)", textAlign: "center" }}>老师发下一题时这里会自动切换。</div>
    </>
  );
}

function Waiting({ title }: { title: string }) {
  return (
    <>
      <section style={{ ...panel, alignItems: "center", textAlign: "center", padding: "36px 16px" }}>
        <LiveMascot size={56} />
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <span aria-hidden="true" style={{ width: 8, height: 8, borderRadius: 4, background: "var(--amber)" }} />
          <span style={{ fontSize: 18, fontWeight: 700 }}>正在上课</span>
        </div>
        <div style={{ fontSize: 14, color: "var(--ink-2)", lineHeight: 1.7 }}>{title ? `${title} · ` : ""}等老师发题，题目会自动出现在这里。</div>
      </section>
      <Link href="/course" style={{ ...panel, flexDirection: "row", alignItems: "center", textDecoration: "none", color: "var(--ink)", minHeight: 56, boxSizing: "border-box" }}>
        <span style={{ fontSize: 15, fontWeight: 500 }}>先看本节讲义要点</span>
        <span style={{ marginLeft: "auto", color: "var(--ink-2)" }}>›</span>
      </Link>
    </>
  );
}

function Center({ title, sub, link }: { title: string; sub: string; link?: { href: string; text: string } }) {
  return (
    <section style={{ ...panel, alignItems: "center", textAlign: "center", padding: "40px 16px", marginTop: 24 }}>
      <LiveMascot size={56} />
      <div style={{ fontSize: 18, fontWeight: 700 }}>{title}</div>
      {sub && <div style={{ fontSize: 14, color: "var(--ink-2)", lineHeight: 1.7 }}>{sub}</div>}
      {link && (
        <Link href={link.href} style={{ height: 44, display: "inline-flex", alignItems: "center", padding: "0 18px", borderRadius: 6, border: "1px solid var(--btn-line)", background: "var(--panel)", color: "var(--ink)", textDecoration: "none", fontSize: 14 }}>
          {link.text}
        </Link>
      )}
    </section>
  );
}
