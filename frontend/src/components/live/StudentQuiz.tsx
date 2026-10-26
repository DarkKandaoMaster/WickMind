"use client";

// 学生手机上的课前小测：老师一次发 3～5 道（同一个 batch），学生一道道做。
// 作答中：进度"第 2 / 4 题" + 每题方块（做过的墨色）+ 倒计时；选项点了就交（POST /api/live/questions/{qid}/answer，截止前可改）；
// 上一题 / 下一题；全部做完一页"已全部作答，等老师收卷"（可以回去检查）。收卷后：答对几道 + 逐题看对错、正确答案与解析。

import { useEffect, useState } from "react";
import { answerKey, liveApi, liveErrorText, liveStatus, submitValue, type StudentQuiz } from "@/lib/api-live";
import { Countdown } from "./Countdown";
import { QuestionCard } from "./QuestionCard";
import { LiveMascot, MONO } from "./tokens";

const panel = {
  background: "var(--panel)",
  border: "1px solid var(--line)",
  borderRadius: 8,
  padding: 16,
  display: "flex",
  flexDirection: "column",
  gap: 14,
} as const;

const navBtn = {
  flex: 1,
  minHeight: 48,
  borderRadius: 8,
  border: "1px solid var(--btn-line)",
  background: "var(--panel)",
  color: "var(--ink)",
  fontFamily: "inherit",
  fontSize: 15,
  cursor: "pointer",
} as const;

export function StudentQuizAnswer({ quiz, answering }: { quiz: StudentQuiz; answering: boolean }) {
  const qs = [...quiz.questions].sort((a, b) => a.index - b.index);
  const [idx, setIdx] = useState(0);
  const [done, setDone] = useState(false);
  const [mine, setMine] = useState<Record<string, string>>({});
  const [pending, setPending] = useState<{ qid: string; key: string } | null>(null);
  const [err, setErr] = useState<string | null>(null);

  // 服务端记着的答案（刷新页面 / 换设备）先填进来，本地改过的不覆盖
  useEffect(() => {
    setMine((m) => {
      let changed = false;
      const n = { ...m };
      for (const q of quiz.questions) {
        if (q.my_answer && !n[q.id]) {
          n[q.id] = answerKey(q, q.my_answer) ?? q.my_answer;
          changed = true;
        }
      }
      return changed ? n : m;
    });
  }, [quiz.questions]);

  const q = qs[Math.min(idx, qs.length - 1)];
  const answeredN = qs.filter((x) => mine[x.id]).length;

  const pick = async (key: string) => {
    if (!q || !answering) return;
    const prev = mine[q.id];
    if (prev === key && q.kind !== "fill") return;
    setPending({ qid: q.id, key });
    setErr(null);
    setMine((m) => ({ ...m, [q.id]: key }));
    try {
      await liveApi.answer(q.id, submitValue(key));
      // 选择 / 判断题交了就自动到下一道没做的（最后一道做完 → 完成页）
      if (q.kind !== "fill" || !prev) {
        const nextUndone = qs.findIndex((x, i) => i > idx && !mine[x.id] && x.id !== q.id);
        if (nextUndone >= 0) window.setTimeout(() => setIdx(nextUndone), 250);
        else if (qs.every((x) => x.id === q.id || mine[x.id])) window.setTimeout(() => setDone(true), 250);
      }
    } catch (e) {
      setMine((m) => {
        const n = { ...m };
        if (prev) n[q.id] = prev;
        else delete n[q.id];
        return n;
      });
      setErr(liveStatus(e) === 409 ? "已经收卷了，这次没交上。" : `没交上：${liveErrorText(e)}`);
    } finally {
      setPending(null);
    }
  };

  if (!q) return null;

  return (
    <section style={panel} aria-label="课前小测">
      <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
        <span style={{ fontSize: 14, fontWeight: 700 }}>课前小测</span>
        <span style={{ fontFamily: MONO, fontSize: 13, color: "var(--ink-2)" }}>{done ? `已做 ${answeredN} / ${qs.length}` : `第 ${idx + 1} / ${qs.length} 题`}</span>
        <span style={{ marginLeft: "auto" }}>
          <Countdown closesAt={quiz.closes_at} size="md" bare />
        </span>
      </div>
      <div role="tablist" aria-label="题目" style={{ display: "flex", gap: 6 }}>
        {qs.map((x, i) => {
          const cur = !done && i === idx;
          const has = !!mine[x.id];
          return (
            <button
              key={x.id}
              type="button"
              role="tab"
              aria-selected={cur}
              aria-label={`第 ${i + 1} 题${has ? "（已作答）" : ""}`}
              onClick={() => {
                setDone(false);
                setIdx(i);
              }}
              style={{ flex: 1, height: 36, borderRadius: 6, border: cur ? "2px solid var(--ink)" : "1px solid var(--btn-line)", background: has ? "var(--ink)" : "var(--panel)", color: has ? "#FFFFFF" : "var(--ink)", fontFamily: MONO, fontSize: 14, cursor: "pointer" }}
            >
              {i + 1}
            </button>
          );
        })}
      </div>

      {done ? (
        <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 12, padding: "20px 0", textAlign: "center" }}>
          <LiveMascot size={56} />
          <div style={{ fontSize: 18, fontWeight: 700 }}>{answeredN === qs.length ? "已全部作答，等老师收卷" : `还有 ${qs.length - answeredN} 道没做`}</div>
          <div style={{ fontSize: 14, color: "var(--ink-2)", lineHeight: 1.7 }}>截止前点上面的题号可以回去改。</div>
        </div>
      ) : (
        <>
          <QuestionCard key={q.id} q={q} variant="answer" mineKey={mine[q.id] ?? null} pendingKey={pending?.qid === q.id ? pending.key : null} onPick={pick} disabled={!answering} />
          <div aria-live="polite" style={{ fontSize: 13, color: err ? "var(--bad)" : "var(--ink-2)", minHeight: 20 }}>
            {err ?? (mine[q.id] ? "已提交 · 截止前可以改" : q.kind === "fill" ? "填好后点提交" : "点一个选项就提交了")}
          </div>
          <div style={{ display: "flex", gap: 10 }}>
            <button type="button" disabled={idx === 0} onClick={() => setIdx((i) => Math.max(0, i - 1))} style={{ ...navBtn, opacity: idx === 0 ? 0.45 : 1 }}>
              ‹ 上一题
            </button>
            {idx < qs.length - 1 ? (
              <button type="button" onClick={() => setIdx((i) => Math.min(qs.length - 1, i + 1))} style={navBtn}>
                下一题 ›
              </button>
            ) : (
              <button type="button" onClick={() => setDone(true)} style={{ ...navBtn, border: 0, background: "var(--ink)", color: "#FFFFFF" }}>
                做完了
              </button>
            )}
          </div>
        </>
      )}
    </section>
  );
}

export function StudentQuizReview({ quiz }: { quiz: StudentQuiz }) {
  const qs = [...quiz.questions].sort((a, b) => a.index - b.index);
  const right = qs.filter((q) => q.my_correct).length;
  return (
    <>
      <section style={{ ...panel, flexDirection: "row", alignItems: "center" }} aria-label="小测结果">
        <LiveMascot size={40} />
        <div style={{ display: "flex", flexDirection: "column", gap: 2 }}>
          <span style={{ fontSize: 14, fontWeight: 700 }}>课前小测已收卷</span>
          <span style={{ fontSize: 14, color: "var(--ink-2)" }}>
            答对 <span style={{ fontFamily: MONO, fontSize: 20, fontWeight: 700, color: "var(--ink)" }}>{right}</span> / {qs.length} 道
          </span>
        </div>
      </section>
      {qs.map((q) => {
        const corr = answerKey(q, q.answer);
        const my = answerKey(q, q.my_answer);
        const ok = q.my_correct ?? (my !== null && corr !== null ? my === corr : null);
        return (
          <section key={q.id} style={panel} aria-label={`第 ${q.index} 题`}>
            <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
              <span style={{ fontFamily: MONO, fontSize: 13, color: "var(--ink-2)" }}>第 {q.index} 题</span>
              <span style={{ fontSize: 13, fontWeight: 700, padding: "2px 8px", borderRadius: 4, background: my === null ? "var(--chip)" : ok ? "var(--ok-soft)" : "var(--bad-soft)", color: my === null ? "var(--ink)" : ok ? "var(--ok)" : "var(--bad)" }}>
                {my === null ? "没作答" : ok ? "答对了" : "答错了"}
              </span>
            </div>
            <QuestionCard q={q} variant="result" correctKey={corr} mineKey={my} />
            {q.explanation && (
              <div style={{ fontSize: 14, lineHeight: 1.75, borderTop: "1px solid var(--line-soft)", paddingTop: 10 }}>
                <span style={{ color: "var(--ink-2)" }}>解析：</span>
                {q.explanation}
              </div>
            )}
          </section>
        );
      })}
      <div style={{ fontSize: 13, color: "var(--ink-2)", textAlign: "center" }}>老师发下一题时这里会自动切换。</div>
    </>
  );
}
