"use client";

// 一道随堂题的展示。variant：
// - project：投影（老师课堂主区），大字；reveal 时正确项琥珀浅底（答题中不要 reveal，屏幕是投给全班的）
// - preview：发题抽屉里的预览（中号字）；reveal 时标出答案
// - answer：学生作答，选项是 ≥56 高的大按钮；填空题是输入框 + 提交
// - result：学生看结果，正确项绿、我答错的红（练习结算才用红绿，见方格纸规范）

import { useEffect, useState } from "react";
import { choiceKeys, kindLabel, optionText, TF_VALUES } from "@/lib/api-live";
import type { HistItem } from "./Histogram";
import { MONO } from "./tokens";

export interface CardQuestion {
  kind: string;
  stem: string;
  options?: string[] | null;
}

interface Props {
  q: CardQuestion;
  variant: "project" | "preview" | "answer" | "result";
  /** 正确答案的选项键（A / 对 / 填空原文） */
  correctKey?: string | null;
  reveal?: boolean;
  /** 我的答案的选项键 */
  mineKey?: string | null;
  onPick?: (key: string) => void;
  disabled?: boolean;
  /** 正在提交的键（按钮上显示"提交中"） */
  pendingKey?: string | null;
}

/** 选项（键 + 显示文字）；判断题 = 对 / 错 */
export function optionsOf(q: CardQuestion): { key: string; text: string }[] {
  if (q.kind === "truefalse") return TF_VALUES.map((v) => ({ key: v, text: v === "对" ? "正确" : "错误" }));
  const keys = choiceKeys(q);
  return (q.options ?? []).map((o, i) => ({ key: keys[i], text: optionText(o) }));
}

/** 填空题：标准答案可能有多个（| 分隔） */
export function fillMatches(answer: string | null | undefined, value: string): boolean {
  if (!answer) return false;
  return answer.split("|").some((x) => x.trim() === value.trim());
}

/** 柱状图数据：选择 / 判断按选项顺序；填空按人数取前 6 */
export function histItems(q: CardQuestion, counts: Record<string, number>, correctKey?: string | null, mineKey?: string | null): HistItem[] {
  if (q.kind === "fill") {
    return Object.entries(counts)
      .sort((a, b) => b[1] - a[1])
      .slice(0, 6)
      .map(([k, n]) => ({ key: k, label: k, count: n, correct: fillMatches(correctKey, k), mine: !!mineKey && k.trim() === mineKey.trim() }));
  }
  return optionsOf(q).map((o) => ({
    key: o.key,
    label: q.kind === "truefalse" ? o.text : o.key,
    count: counts[o.key] ?? 0,
    correct: !!correctKey && o.key === correctKey,
    mine: !!mineKey && o.key === mineKey,
  }));
}

const STEM = { project: 40, preview: 17, answer: 20, result: 18 } as const;
const OPT = { project: 28, preview: 15, answer: 17, result: 16 } as const;

export function QuestionCard({ q, variant, correctKey, reveal, mineKey, onPick, disabled, pendingKey }: Props) {
  const opts = optionsOf(q);
  const big = variant === "project";

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: big ? 28 : 14, minWidth: 0 }}>
      <div style={{ display: "flex", flexDirection: "column", gap: big ? 12 : 6 }}>
        <span style={{ fontSize: big ? 18 : 12, color: "var(--ink-2)" }}>{kindLabel(q.kind)}</span>
        <p style={{ margin: 0, fontSize: STEM[variant], fontWeight: 700, lineHeight: 1.45, whiteSpace: "pre-wrap", wordBreak: "break-word" }}>
          {q.stem}
        </p>
      </div>

      {q.kind === "fill" ? (
        variant === "answer" ? (
          <FillInput mine={mineKey ?? ""} disabled={disabled} pending={!!pendingKey} onSubmit={(v) => onPick?.(v)} />
        ) : (reveal || variant === "result") && correctKey ? (
          <div style={{ fontSize: OPT[variant] }}>
            答案：<span style={{ fontFamily: MONO, fontWeight: 700 }}>{correctKey.split("|").join(" / ")}</span>
          </div>
        ) : null
      ) : variant === "answer" ? (
        <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          {opts.map((o) => {
            const sel = mineKey === o.key;
            return (
              <button
                key={o.key}
                type="button"
                disabled={disabled}
                aria-pressed={sel}
                onClick={() => onPick?.(o.key)}
                style={{
                  minHeight: 56,
                  boxSizing: "border-box",
                  display: "flex",
                  alignItems: "center",
                  gap: 12,
                  padding: "10px 14px",
                  borderRadius: 8,
                  border: sel ? "2px solid var(--ink)" : "1px solid var(--btn-line)",
                  background: sel ? "var(--ink)" : "var(--panel)",
                  color: sel ? "#FFFFFF" : "var(--ink)",
                  fontFamily: "inherit",
                  fontSize: OPT.answer,
                  textAlign: "left",
                  cursor: disabled ? "default" : "pointer",
                  opacity: disabled && !sel ? 0.55 : 1,
                  WebkitTapHighlightColor: "transparent",
                }}
              >
                <span
                  style={{
                    flex: "none",
                    width: 32,
                    height: 32,
                    borderRadius: 16,
                    display: "inline-flex",
                    alignItems: "center",
                    justifyContent: "center",
                    fontFamily: MONO,
                    fontWeight: 700,
                    fontSize: 15,
                    background: sel ? "var(--amber)" : "var(--chip)",
                    color: "var(--ink)",
                  }}
                >
                  {q.kind === "truefalse" ? (o.key === "对" ? "√" : "×") : o.key}
                </span>
                <span style={{ flex: 1, minWidth: 0, lineHeight: 1.5, wordBreak: "break-word" }}>{o.text}</span>
                {pendingKey === o.key && <span style={{ flex: "none", fontSize: 12, opacity: 0.8 }}>提交中</span>}
              </button>
            );
          })}
        </div>
      ) : (
        <ul
          style={{
            listStyle: "none",
            margin: 0,
            padding: 0,
            display: "grid",
            gridTemplateColumns: big && opts.length > 2 && opts.every((o) => o.text.length <= 18) ? "1fr 1fr" : "1fr",
            gap: big ? 16 : 8,
          }}
        >
          {opts.map((o) => {
            const isCorrect = (reveal || variant === "result") && correctKey === o.key;
            const isWrongMine = variant === "result" && mineKey === o.key && correctKey !== o.key;
            const bg = variant === "result" ? (isCorrect ? "var(--ok-soft)" : isWrongMine ? "var(--bad-soft)" : "var(--panel)") : isCorrect ? "var(--amber-soft)" : "var(--panel)";
            const bd = variant === "result" ? (isCorrect ? "var(--ok)" : isWrongMine ? "var(--bad)" : "var(--line)") : isCorrect ? "var(--amber)" : "var(--line)";
            return (
              <li
                key={o.key}
                style={{
                  display: "flex",
                  alignItems: "center",
                  gap: big ? 18 : 10,
                  padding: big ? "18px 22px" : "8px 12px",
                  borderRadius: 8,
                  border: `${isCorrect || isWrongMine ? 2 : 1}px solid ${bd}`,
                  background: bg,
                  fontSize: OPT[variant],
                  lineHeight: 1.45,
                }}
              >
                <span style={{ flex: "none", fontFamily: MONO, fontWeight: 700, color: isCorrect && variant !== "result" ? "var(--amber-deep)" : "var(--ink)" }}>
                  {q.kind === "truefalse" ? (o.key === "对" ? "√" : "×") : o.key}
                </span>
                <span style={{ flex: 1, minWidth: 0, wordBreak: "break-word" }}>{o.text}</span>
                {isCorrect && (
                  <span style={{ flex: "none", fontSize: big ? 16 : 12, color: variant === "result" ? "var(--ok)" : "var(--amber-deep)", fontWeight: 500 }}>正确答案</span>
                )}
                {variant === "result" && mineKey === o.key && (
                  <span style={{ flex: "none", fontSize: 12, color: isWrongMine ? "var(--bad)" : "var(--ok)" }}>我的选择</span>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

function FillInput({ mine, disabled, pending, onSubmit }: { mine: string; disabled?: boolean; pending: boolean; onSubmit: (v: string) => void }) {
  const [value, setValue] = useState(mine);
  // 服务端回来的已提交答案变了（换了题 / 别的设备改了）才覆盖输入框
  useEffect(() => setValue(mine), [mine]);
  const trimmed = value.trim();
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        if (trimmed && !disabled) onSubmit(trimmed);
      }}
      style={{ display: "flex", gap: 8 }}
    >
      <label htmlFor="live-fill" style={{ position: "absolute", width: 1, height: 1, overflow: "hidden", clip: "rect(0 0 0 0)" }}>
        你的答案
      </label>
      <input
        id="live-fill"
        value={value}
        onChange={(e) => setValue(e.target.value.slice(0, 200))}
        disabled={disabled}
        placeholder="填你的答案"
        autoComplete="off"
        style={{
          flex: 1,
          minWidth: 0,
          minHeight: 56,
          boxSizing: "border-box",
          padding: "0 14px",
          borderRadius: 8,
          border: "1px solid var(--btn-line)",
          background: "var(--panel)",
          fontFamily: MONO,
          fontSize: 18,
          color: "var(--ink)",
        }}
      />
      <button
        type="submit"
        disabled={disabled || !trimmed || pending || trimmed === mine}
        style={{
          flex: "none",
          minHeight: 56,
          padding: "0 20px",
          borderRadius: 8,
          border: 0,
          background: "var(--ink)",
          color: "#FFFFFF",
          fontFamily: "inherit",
          fontSize: 16,
          cursor: "pointer",
          opacity: disabled || !trimmed || trimmed === mine ? 0.5 : 1,
        }}
      >
        {pending ? "提交中" : mine ? "改答案" : "提交"}
      </button>
    </form>
  );
}
