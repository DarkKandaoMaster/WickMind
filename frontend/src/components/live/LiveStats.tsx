"use client";

// 课前小测与本课总览的展示件：小窗里的小图（size="sm"）与主窗口投影（size="xl"）用同一套。
// 视觉与随堂题结算同一体系：琥珀 = 答对的部分；作答中（还没收卷，屏幕是投给全班的）只画"已答多少人"的墨色条，不露正确率。

import type { CSSProperties } from "react";
import { ratePct, type LiveOverview, type LiveQuizResults } from "@/lib/api-live";
import { Countdown } from "./Countdown";
import { LiveMascot, MONO } from "./tokens";

export interface RateRow {
  key: string;
  /** 行首小标签：第 2 题 / 小测 3 */
  tag: string;
  stem: string;
  answered: number;
  correct: number;
  correct_rate: number | null;
}

/** 每题一行：题干一行截断 + 横条。reveal=false 时横条 = 已答 / total（墨色），true 时 = 正确率（琥珀） */
export function RateList({ rows, size = "sm", reveal = true, total }: { rows: RateRow[]; size?: "sm" | "xl"; reveal?: boolean; total?: number | null }) {
  const xl = size === "xl";
  return (
    <ul style={{ listStyle: "none", margin: 0, padding: 0, display: "flex", flexDirection: "column", gap: xl ? 18 : 8 }}>
      {rows.map((r) => {
        const pct = reveal ? ratePct(r.correct_rate) : total ? Math.round((r.answered / total) * 100) : null;
        return (
          <li key={r.key} style={{ display: "flex", flexDirection: "column", gap: xl ? 6 : 3, minWidth: 0 }}>
            <div style={{ display: "flex", alignItems: "baseline", gap: xl ? 12 : 6, minWidth: 0 }}>
              <span style={{ flex: "none", fontFamily: MONO, fontSize: xl ? 18 : 11, padding: xl ? "2px 10px" : "1px 6px", borderRadius: 4, background: "var(--chip)", color: "var(--ink-2)", whiteSpace: "nowrap" }}>{r.tag}</span>
              <span title={r.stem} style={{ flex: 1, minWidth: 0, fontSize: xl ? 24 : 12.5, fontWeight: xl ? 500 : 400, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                {r.stem}
              </span>
              <span style={{ flex: "none", fontFamily: MONO, fontVariantNumeric: "tabular-nums", fontSize: xl ? 28 : 13, fontWeight: 700 }}>
                {reveal ? (pct === null ? "–" : `${pct}%`) : `${r.answered}`}
                {!reveal && <span style={{ fontSize: xl ? 16 : 11, fontWeight: 400, color: "var(--ink-2)" }}> 人答</span>}
              </span>
            </div>
            <div style={{ display: "flex", alignItems: "center", gap: xl ? 12 : 6 }}>
              <span style={{ flex: 1, minWidth: 0, height: xl ? 20 : 8, borderRadius: 3, background: "var(--track)", overflow: "hidden" }}>
                <span style={{ display: "block", height: "100%", width: `${Math.min(100, pct ?? 0)}%`, minWidth: pct ? 3 : 0, background: reveal ? "var(--amber)" : "var(--ink)", borderRadius: 3, transition: "width 400ms ease" }} />
              </span>
              {reveal && (
                <span style={{ flex: "none", fontFamily: MONO, fontSize: xl ? 16 : 11, color: "var(--ink-2)", whiteSpace: "nowrap" }}>
                  {r.correct}/{r.answered} 人
                </span>
              )}
            </div>
          </li>
        );
      })}
    </ul>
  );
}

export function LampLine({ text, size = "sm", pending }: { text: string | null | undefined; size?: "sm" | "xl"; pending?: string }) {
  const xl = size === "xl";
  return (
    <div style={{ display: "flex", gap: xl ? 12 : 8, alignItems: "flex-start", background: "var(--amber-soft)", borderRadius: 8, padding: xl ? "16px 18px" : "8px 10px" }}>
      <LiveMascot size={xl ? 32 : 20} />
      <div style={{ fontSize: xl ? 20 : 12.5, lineHeight: 1.6, color: "var(--amber-deep)" }}>{text || pending || "小灯正在看大家的答案…"}</div>
    </div>
  );
}

export function quizRows(res: LiveQuizResults): RateRow[] {
  return [...res.questions].sort((a, b) => a.index - b.index).map((q) => ({ key: q.id, tag: `第 ${q.index} 题`, stem: q.stem, answered: q.answered, correct: q.correct, correct_rate: q.correct_rate }));
}

export function overviewRows(o: LiveOverview): RateRow[] {
  return o.items.map((it, i) => ({
    key: it.id,
    // 小灯规则句里的"第 k 题"是 items 里的位置，标签跟它一致
    tag: `第 ${i + 1} 题`,
    stem: it.stem,
    answered: it.answered,
    correct: it.correct,
    correct_rate: it.correct_rate,
  }));
}

/** 全部作答里答对的比例 */
export function overallRate(rows: RateRow[]): number | null {
  const a = rows.reduce((s, r) => s + r.answered, 0);
  return a > 0 ? rows.reduce((s, r) => s + r.correct, 0) / a : null;
}

const card: CSSProperties = { background: "var(--panel)", border: "1px solid var(--line)", borderRadius: 8 };
export const bigBtn: CSSProperties = { height: 40, padding: "0 18px", borderRadius: 6, fontFamily: "inherit", fontSize: 14, cursor: "pointer", border: "1px solid var(--btn-line)", background: "var(--panel)", color: "var(--ink)" };
const bigPrimary: CSSProperties = { ...bigBtn, border: 0, background: "var(--ink)", color: "#FFFFFF" };

function BigNumber({ value, unit }: { value: string | number; unit: string }) {
  return (
    <div style={{ display: "flex", alignItems: "baseline", gap: 14 }}>
      <span style={{ fontFamily: MONO, fontSize: 96, fontWeight: 700, lineHeight: 1 }}>{value}</span>
      <span style={{ fontSize: 22, color: "var(--ink-2)" }}>{unit}</span>
    </div>
  );
}

function Pair({ a, an, b, bn }: { a: string; an: number | string; b: string; bn: number | string }) {
  return (
    <div style={{ fontSize: 22, color: "var(--ink-2)" }}>
      {a} <span style={{ fontFamily: MONO, fontSize: 34, fontWeight: 700, color: "var(--ink)" }}>{an}</span>
      <span style={{ margin: "0 8px" }}>/</span>
      {b} <span style={{ fontFamily: MONO, fontSize: 34, fontWeight: 700, color: "var(--ink)" }}>{bn}</span>
    </div>
  );
}

/** 主窗口 quiz 视图：作答中 = 大号倒计时 + 每题已答；收卷后 = 每题正确率 + 小灯一句 */
export function QuizProjection({ res, lastSeconds, onCloseNow, onBack }: { res: LiveQuizResults | null; lastSeconds: number | null; onCloseNow: () => void; onBack: () => void }) {
  if (!res) {
    return (
      <section style={{ ...card, flex: 1, minHeight: 0, display: "flex", alignItems: "center", justifyContent: "center", fontSize: 20, color: "var(--ink-2)" }}>
        正在取小测情况…
      </section>
    );
  }
  const open = res.status === "open";
  const rows = quizRows(res);
  const rate = ratePct(overallRate(rows));
  return (
    <section style={{ flex: 1, minHeight: 0, display: "flex", gap: 20 }}>
      <div style={{ ...card, flex: "1 1 58%", minWidth: 0, overflowY: "auto", padding: "32px 36px", display: "flex", flexDirection: "column", gap: 24 }}>
        <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          <span style={{ fontSize: 18, color: "var(--ink-2)" }}>课前小测 · {rows.length} 题</span>
          <span style={{ fontSize: 34, fontWeight: 700, lineHeight: 1.3 }}>{open ? "一道道做，截止前可以改" : "每道题答对了多少"}</span>
        </div>
        <RateList rows={rows} size="xl" reveal={!open} total={res.online || res.students_answered || null} />
      </div>
      <div style={{ flex: "1 1 42%", minWidth: 320, display: "flex", flexDirection: "column", gap: 16 }}>
        <div style={{ ...card, padding: "24px 28px", display: "flex", flexDirection: "column", gap: 18 }}>
          {open ? <Countdown closesAt={res.closes_at} total={lastSeconds} size="xl" /> : <BigNumber value={rate ?? "–"} unit="% 答对" />}
          <Pair a="做完" an={res.students_finished} b={open ? "在线" : "参与"} bn={open ? (res.online ?? "–") : res.students_answered} />
        </div>
        <div style={{ flex: 1 }} />
        {!open && <LampLine text={res.summary} size="xl" />}
        <div style={{ display: "flex", gap: 10 }}>
          {open && (
            <button type="button" onClick={onCloseNow} style={bigPrimary}>
              现在收卷
            </button>
          )}
          <button type="button" onClick={onBack} style={bigBtn}>
            回到演示
          </button>
        </div>
      </div>
    </section>
  );
}

/** 主窗口 overview 视图：本课所有题的正确率 + 小灯一句总结（结尾镜头） */
export function OverviewProjection({ data, error, onRefresh, onBack }: { data: LiveOverview | null; error: string | null; onRefresh: () => void; onBack: () => void }) {
  if (!data) {
    return (
      <section style={{ ...card, flex: 1, minHeight: 0, display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", gap: 16, padding: 32 }}>
        <LiveMascot size={56} />
        <div style={{ fontSize: 22, fontWeight: 700 }}>{error ? "本课总览暂时取不到" : "正在汇总本课…"}</div>
        {error && <div style={{ fontSize: 14, color: "var(--ink-2)" }}>{error}</div>}
        <button type="button" onClick={onBack} style={bigBtn}>
          回到演示
        </button>
      </section>
    );
  }
  const rows = overviewRows(data);
  const rate = ratePct(overallRate(rows));
  return (
    <section style={{ flex: 1, minHeight: 0, display: "flex", gap: 20 }}>
      <div style={{ ...card, flex: "1 1 58%", minWidth: 0, overflowY: "auto", padding: "32px 36px", display: "flex", flexDirection: "column", gap: 24 }}>
        <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          <span style={{ fontSize: 18, color: "var(--ink-2)" }}>{data.title}</span>
          <span style={{ fontSize: 34, fontWeight: 700, lineHeight: 1.3 }}>这节课的题，大家答得怎么样</span>
        </div>
        {rows.length ? <RateList rows={rows} size="xl" /> : <div style={{ fontSize: 20, color: "var(--ink-2)" }}>这节课还没有收卷的题。</div>}
      </div>
      <div style={{ flex: "1 1 42%", minWidth: 320, display: "flex", flexDirection: "column", gap: 16 }}>
        <div style={{ ...card, padding: "24px 28px", display: "flex", flexDirection: "column", gap: 18 }}>
          <BigNumber value={rate ?? "–"} unit="% 答对" />
          <Pair a="题目" an={rows.length} b="参与" bn={data.students_seen} />
        </div>
        <div style={{ flex: 1 }} />
        <LampLine text={data.summary} size="xl" pending="小灯在回顾这节课…" />
        <div style={{ display: "flex", gap: 10 }}>
          <button type="button" onClick={onRefresh} style={bigBtn}>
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
