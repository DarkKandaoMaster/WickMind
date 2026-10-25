"use client";

// 课堂浮窗：浮在 PPT 上的一条 360×120 迷你条（课堂名 · 在线 n · 当前题状态 / 小灯最新一句 + "发题""放大"）。
// 首选 Document Picture-in-Picture：documentPictureInPicture.requestWindow({width: 360, height: 120})，
// 把主文档的样式表复制过去，再用 portal 把 React 树渲染进 pip 窗口的 body（事件、状态都还在主页面这棵树里）。
// 不支持（Firefox / 非安全上下文）就退化成 window.open("/teacher/live/pip?id=…", "popup,width=360,height=120")，
// 那个页面自己轮询课堂状态，"放大""发题"经 BroadcastChannel 通知主窗口。

import { useCallback, useEffect, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import type { LiveOut, LiveQuestion } from "@/lib/api-live";
import { fmtSeconds, useSecondsLeft } from "./Countdown";
import { LIVE_TOKENS, LiveMascot, MONO, SANS } from "./tokens";

export const LIVE_CHANNEL = "wickmind-live";

/** 主窗口 ↔ 浮窗（window.open 退化时）的消息 */
export type LiveChannelMsg =
  | { type: "snapshot"; liveId: string; lastLine: string }
  | { type: "focus" }
  | { type: "drawer" }
  | { type: "hello"; liveId: string };

interface DocPip {
  requestWindow(opts: { width: number; height: number; disallowReturnToOpener?: boolean }): Promise<Window>;
  window: Window | null;
}

function docPip(): DocPip | null {
  if (typeof window === "undefined") return null;
  return ((window as unknown as { documentPictureInPicture?: DocPip }).documentPictureInPicture ?? null) as DocPip | null;
}

export function pipSupported(): boolean {
  return !!docPip();
}

/** 把主文档的样式表复制到 pip 文档（同源样式表抄规则，跨源的抄 link） */
function copyStyles(target: Document) {
  for (const sheet of Array.from(document.styleSheets)) {
    try {
      const css = Array.from(sheet.cssRules)
        .map((r) => r.cssText)
        .join("\n");
      const style = target.createElement("style");
      style.textContent = css;
      target.head.appendChild(style);
    } catch {
      if (sheet.href) {
        const link = target.createElement("link");
        link.rel = "stylesheet";
        link.href = sheet.href;
        target.head.appendChild(link);
      }
    }
  }
}

/** 浮窗的开关：open() 先试 Document PiP，不行退化成小弹窗；返回 pip 窗口里的挂载点 */
export function usePip(fallbackUrl: string | null) {
  const [container, setContainer] = useState<HTMLElement | null>(null);
  const [popup, setPopup] = useState<Window | null>(null);

  const close = useCallback(() => {
    docPip()?.window?.close();
    setContainer(null);
    setPopup((p) => {
      try {
        p?.close();
      } catch {
        /* ignore */
      }
      return null;
    });
  }, []);

  const open = useCallback(async () => {
    const dp = docPip();
    if (dp) {
      try {
        dp.window?.close();
        const w = await dp.requestWindow({ width: 360, height: 120 });
        copyStyles(w.document);
        w.document.title = "WickMind 课堂";
        w.document.body.style.margin = "0";
        const div = w.document.createElement("div");
        div.style.height = "100vh";
        w.document.body.appendChild(div);
        w.addEventListener("pagehide", () => setContainer(null), { once: true });
        setContainer(div);
        return "pip" as const;
      } catch {
        /* 用户拒绝 / 没有用户激活：走退化 */
      }
    }
    if (!fallbackUrl) return null;
    const w = window.open(fallbackUrl, "wickmind-live-pip", "popup,width=360,height=120");
    if (w) setPopup(w);
    return w ? ("popup" as const) : null;
  }, [fallbackUrl]);

  // 弹窗被用户关掉
  useEffect(() => {
    if (!popup) return;
    const t = window.setInterval(() => {
      if (popup.closed) setPopup(null);
    }, 1000);
    return () => window.clearInterval(t);
  }, [popup]);

  // 主页面卸载时关掉浮窗
  useEffect(() => () => docPip()?.window?.close(), []);

  return { container, active: !!container || !!popup, open, close };
}

/** 把 children 渲染进 pip 窗口 */
export function PipHost({ container, children }: { container: HTMLElement | null; children: ReactNode }) {
  if (!container) return null;
  return createPortal(children, container);
}

/** 本节课下一道备好的题（draft，按 ord / 创建顺序） */
export function nextDraft(live: LiveOut | null): LiveQuestion | null {
  const drafts = (live?.questions ?? []).filter((q) => q.status === "draft");
  drafts.sort((a, b) => (a.ord ?? 0) - (b.ord ?? 0));
  return drafts[0] ?? null;
}

/** 当前题状态的一句话 */
export function useQuestionLine(live: LiveOut | null, answered: number | null): { text: string; urgent: boolean } {
  const q = live?.question ?? null;
  const left = useSecondsLeft(q?.status === "open" ? q.closes_at : null);
  if (!q) return { text: "还没发题", urgent: false };
  if (q.status === "open") {
    const a = answered !== null ? ` · 已答 ${answered}` : "";
    return { text: left !== null && left > 0 ? `答题中 ${fmtSeconds(left)}${a}` : `时间到${a}`, urgent: left !== null && left <= 10 };
  }
  if (q.status === "draft") return { text: "还没发题", urgent: false };
  return { text: q.ord ? `第 ${q.ord} 题已收卷` : "上一题已收卷", urgent: false };
}

export interface PipBarProps {
  title: string;
  online: number | null;
  questionLine: { text: string; urgent: boolean };
  lastLine: string;
  issueLabel: string;
  issueDisabled?: boolean;
  onIssue: () => void;
  onFocus: () => void;
}

/** 迷你条本体（inline style + token 兜底，pip 窗口里没有外壳样式也能正常显示） */
export function PipBar({ title, online, questionLine, lastLine, issueLabel, issueDisabled, onIssue, onFocus }: PipBarProps) {
  const btn = {
    height: 32,
    padding: "0 12px",
    borderRadius: 6,
    fontFamily: "inherit",
    fontSize: 13,
    cursor: "pointer",
    flex: "none",
  } as const;
  return (
    <div
      style={{
        ...LIVE_TOKENS,
        fontFamily: SANS,
        color: "var(--ink)",
        background: "var(--panel)",
        height: "100vh",
        minHeight: 100,
        boxSizing: "border-box",
        padding: "10px 12px",
        display: "flex",
        flexDirection: "column",
        gap: 8,
        overflow: "hidden",
      }}
    >
      <div style={{ display: "flex", alignItems: "center", gap: 8, minWidth: 0 }}>
        <LiveMascot size={20} />
        <span style={{ fontSize: 14, fontWeight: 700, minWidth: 0, flex: "0 1 auto", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{title}</span>
        <span style={{ flex: "none", fontSize: 12, color: "var(--ink-2)" }}>
          在线 <span style={{ fontFamily: MONO, color: "var(--ink)" }}>{online ?? "–"}</span>
        </span>
        <span
          style={{
            marginLeft: "auto",
            flex: "none",
            fontSize: 12,
            padding: "2px 8px",
            borderRadius: 4,
            background: questionLine.urgent ? "var(--amber-soft)" : "var(--chip)",
            color: questionLine.urgent ? "var(--amber-deep)" : "var(--ink)",
            fontFamily: MONO,
            whiteSpace: "nowrap",
          }}
        >
          {questionLine.text}
        </span>
      </div>
      <div
        title={lastLine}
        style={{ fontSize: 12.5, lineHeight: 1.45, color: lastLine ? "var(--ink)" : "var(--ink-2)", overflow: "hidden", display: "-webkit-box", WebkitLineClamp: 1, WebkitBoxOrient: "vertical" }}
      >
        {lastLine || "小灯在这儿。点“放大”回到课堂页跟小灯说话。"}
      </div>
      <div style={{ display: "flex", gap: 8, marginTop: "auto" }}>
        <button type="button" onClick={onIssue} disabled={issueDisabled} style={{ ...btn, border: 0, background: "var(--ink)", color: "#FFFFFF", opacity: issueDisabled ? 0.5 : 1 }}>
          {issueLabel}
        </button>
        <button type="button" onClick={onFocus} style={{ ...btn, border: "1px solid var(--btn-line)", background: "var(--panel)", color: "var(--ink)" }}>
          放大
        </button>
      </div>
    </div>
  );
}

/** 小灯回复的第一句（浮窗只放一行） */
export function firstSentence(md: string): string {
  const plain = md
    .replace(/```[\s\S]*?```/g, " ")
    .replace(/[#>*_`$]/g, "")
    .replace(/\s+/g, " ")
    .trim();
  const m = /^(.{1,80}?[。！？!?])/.exec(plain);
  return (m ? m[1] : plain.slice(0, 80)).trim();
}
