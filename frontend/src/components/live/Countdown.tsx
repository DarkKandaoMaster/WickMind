"use client";

// 倒计时：按服务器时钟（lib/api-live serverNow）算剩余秒数，250 ms 刷一次；到 0 时回调一次 onElapsed。
// size：xl = 投影大字（老师课堂主区），md = 学生手机，sm = 浮窗 / 行内。最后 10 秒数字变琥珀深色。

import { useEffect, useRef, useState } from "react";
import { secondsLeft } from "@/lib/api-live";
import { MONO } from "./tokens";

interface Props {
  closesAt: string | null | undefined;
  /** 总时长（秒），用来画进度条；不给就不画 */
  total?: number | null;
  size?: "xl" | "md" | "sm";
  onElapsed?: () => void;
  /** 不画进度条 */
  bare?: boolean;
}

export function fmtSeconds(s: number): string {
  const n = Math.ceil(s);
  const m = Math.floor(n / 60);
  return `${m}:${String(n % 60).padStart(2, "0")}`;
}

/** 剩余秒数的 hook（null = 没有截止时间） */
export function useSecondsLeft(closesAt: string | null | undefined): number | null {
  const [left, setLeft] = useState<number | null>(() => secondsLeft(closesAt));
  useEffect(() => {
    setLeft(secondsLeft(closesAt));
    if (!closesAt) return;
    const t = window.setInterval(() => setLeft(secondsLeft(closesAt)), 250);
    return () => window.clearInterval(t);
  }, [closesAt]);
  return left;
}

const FONT = { xl: 132, md: 40, sm: 15 } as const;

export function Countdown({ closesAt, total, size = "md", onElapsed, bare }: Props) {
  const left = useSecondsLeft(closesAt);
  const fired = useRef<string | null>(null);

  useEffect(() => {
    if (left === null || left > 0 || !closesAt || fired.current === closesAt) return;
    fired.current = closesAt;
    onElapsed?.();
  }, [left, closesAt, onElapsed]);

  if (left === null) return null;
  const urgent = left <= 10;
  const pct = total && total > 0 ? Math.max(0, Math.min(1, left / total)) : null;

  return (
    <div
      role="timer"
      aria-label={`剩余 ${Math.ceil(left)} 秒`}
      style={{ display: "flex", flexDirection: "column", gap: size === "xl" ? 14 : 6, alignItems: size === "sm" ? "flex-start" : "stretch" }}
    >
      <span
        style={{
          fontFamily: MONO,
          fontSize: FONT[size],
          fontWeight: size === "sm" ? 500 : 700,
          lineHeight: 1,
          letterSpacing: size === "xl" ? "-0.02em" : undefined,
          color: urgent && left > 0 ? "var(--amber-deep)" : "var(--ink)",
          fontVariantNumeric: "tabular-nums",
        }}
      >
        {left > 0 ? fmtSeconds(left) : "时间到"}
      </span>
      {!bare && pct !== null && size !== "sm" && (
        <span aria-hidden="true" style={{ display: "block", height: size === "xl" ? 8 : 6, borderRadius: 4, background: "var(--track)", overflow: "hidden" }}>
          <span
            style={{
              display: "block",
              height: "100%",
              width: `${pct * 100}%`,
              background: "var(--amber)",
              borderRadius: 4,
              transition: "width 250ms linear",
            }}
          />
        </span>
      )}
    </div>
  );
}
