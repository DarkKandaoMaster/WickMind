"use client";

// 课堂浮窗（浮在 PPT 上）。首选 Document Picture-in-Picture：documentPictureInPicture.requestWindow({width, height})，
// 把主文档的样式表复制过去，再用 portal 把 React 树渲染进 pip 窗口的 body（事件、状态都还在主页面这棵树里），
// 里面放的是课堂控制台 LiveConsole（问小灯 / 发题 / 作业三个标签 + 迷你条）。
// 档位：迷你条 360×120 / 中 420×560 / 大 560×760（resize() 用 pip 窗口的 resizeTo，要在按钮点击里调；没变过去就返回提示，不静默）；
// 窗口本身也能拖边自由缩放，usePip 跟踪 pip 窗口的内尺寸交给控制台排版。
// 不支持（Firefox / 非安全上下文 / 只是被启动参数标成安全的 HTTP 地址）就退化成
// window.open("/teacher/live/pip?id=…", "popup,width=360,height=120")，那个页面（PipPopup）只有迷你条，自己轮询课堂状态，
// "主窗口"经 BroadcastChannel 让主窗口回到前台。两条路都失败时经 onError 给出可见提示，不静默。

import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import type { LiveOut, LiveQuestion } from "@/lib/api-live";
import { fmtSeconds, useSecondsLeft } from "./Countdown";
import { LIVE_TOKENS, LiveMascot, MONO, SANS } from "./tokens";

export const LIVE_CHANNEL = "wickmind-live";

/** 主窗口 ↔ 浮窗（window.open 退化时）的消息 */
export type LiveChannelMsg = { type: "snapshot"; liveId: string; lastLine: string } | { type: "focus" } | { type: "hello"; liveId: string };

export type PipPreset = "mini" | "mid" | "large";
export const PIP_PRESETS: Record<PipPreset, { w: number; h: number; label: string }> = {
  mini: { w: 360, h: 120, label: "迷你" },
  mid: { w: 420, h: 560, label: "中" },
  large: { w: 560, h: 760, label: "大" },
};
/** 内高低于这个值就只画迷你条 */
export const MINI_MAX_H = 220;

const PRESET_KEY = "wm-live-pip-preset";

function savedPreset(): PipPreset {
  try {
    const v = localStorage.getItem(PRESET_KEY);
    if (v === "mini" || v === "mid" || v === "large") return v;
  } catch {
    /* 无痕模式 */
  }
  return "mini";
}

function savePreset(p: PipPreset) {
  try {
    localStorage.setItem(PRESET_KEY, p);
  } catch {
    /* 无痕模式 */
  }
}

interface DocPip {
  requestWindow(opts: { width: number; height: number; disallowReturnToOpener?: boolean }): Promise<Window>;
  window: Window | null;
}

function docPip(): DocPip | null {
  if (typeof window === "undefined") return null;
  return ((window as unknown as { documentPictureInPicture?: DocPip }).documentPictureInPicture ?? null) as DocPip | null;
}

/** Document PiP 只在真正的安全上下文（HTTPS 或本机地址）里能用。
 *  用 --unsafely-treat-insecure-origin-as-secure 标成安全的 HTTP 地址（如公网 http://47.97.245.232:3000）：
 *  isSecureContext 为 true、requestWindow 也 resolve，但 Edge 129 实测窗口随即被浏览器关掉（closed、0×0、立刻 pagehide），
 *  还用掉了这次点击的用户激活，后面的 window.open 被弹窗拦截 → 点了毫无反应。这种地址直接走小弹窗。 */
export function pipSupported(): boolean {
  if (!docPip()) return false;
  const { protocol, hostname } = window.location;
  return protocol === "https:" || hostname === "localhost" || hostname === "127.0.0.1" || hostname === "[::1]" || hostname.endsWith(".localhost");
}

function errName(e: unknown): string {
  return e instanceof Error ? `${e.name}: ${e.message}` : String(e);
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

const sleep = (ms: number) => new Promise((r) => window.setTimeout(r, ms));

/** 浮窗的开关：open() 先试 Document PiP，不行退化成小弹窗；返回 pip 窗口里的挂载点、窗口内尺寸与改档位的函数。onError 收给老师看的提示 */
export function usePip(fallbackUrl: string | null, onError?: (msg: string) => void) {
  const [container, setContainer] = useState<HTMLElement | null>(null);
  const [pipWin, setPipWin] = useState<Window | null>(null);
  const [size, setSize] = useState<{ w: number; h: number }>({ w: PIP_PRESETS.mini.w, h: PIP_PRESETS.mini.h });
  const [popup, setPopup] = useState<Window | null>(null);
  // Document PiP 在这台浏览器上失败过一次（被拒 / 刚开就被关），之后都直接走小弹窗
  const pipFailed = useRef(false);

  const close = useCallback(() => {
    docPip()?.window?.close();
    setContainer(null);
    setPipWin(null);
    setPopup((p) => {
      try {
        p?.close();
      } catch {
        /* ignore */
      }
      return null;
    });
  }, []);

  const openPopup = useCallback(() => {
    if (!fallbackUrl) return null;
    const w = window.open(fallbackUrl, "wickmind-live-pip", "popup,width=360,height=120");
    if (w) setPopup(w);
    return w;
  }, [fallbackUrl]);

  const open = useCallback(async () => {
    if (!fallbackUrl) {
      onError?.("课堂还没准备好，稍等一下再点“浮窗”。");
      return null;
    }
    const dp = docPip();
    if (dp && pipSupported() && !pipFailed.current) {
      let reason = "";
      try {
        dp.window?.close();
        const want = PIP_PRESETS[savedPreset()];
        const w = await dp.requestWindow({ width: want.w, height: want.h });
        let gone = w.closed;
        w.addEventListener(
          "pagehide",
          () => {
            gone = true;
            setContainer(null);
            setPipWin(null);
          },
          { once: true },
        );
        // 浏览器不认这个地址时窗口会在几毫秒内被关掉，等一下再确认
        await sleep(150);
        if (!gone && !w.closed) {
          copyStyles(w.document);
          w.document.title = "WickMind 课堂";
          w.document.body.style.margin = "0";
          w.document.body.style.overflow = "hidden";
          const div = w.document.createElement("div");
          div.style.height = "100vh";
          w.document.body.appendChild(div);
          const track = () => setSize({ w: w.innerWidth || want.w, h: w.innerHeight || want.h });
          track();
          w.addEventListener("resize", track);
          setPipWin(w);
          setContainer(div);
          return "pip" as const;
        }
        reason = "浏览器刚打开就把它关了";
      } catch (e) {
        reason = errName(e); // 用户拒绝 / 没有用户激活 / 尺寸不合法…
      }
      pipFailed.current = true;
      console.warn("[live] Document PiP 失败，改用小弹窗：", reason);
      // requestWindow 多半已用掉这次点击的用户激活，这里的 window.open 常被拦截，拦截了就请老师再点一次
      if (openPopup()) return "popup" as const;
      onError?.(`浮窗没打开（${reason}）。再点一次“浮窗”改用小弹窗。`);
      return null;
    }
    if (openPopup()) return "popup" as const;
    onError?.("小弹窗被浏览器拦截了：点地址栏右侧的弹窗拦截图标，选“始终允许”本站弹窗，再点一次“浮窗”。");
    return null;
  }, [fallbackUrl, onError, openPopup]);

  /** 改档位：必须在小窗里的按钮点击里调（resizeTo 要用户激活）。成功返回 null，没变过去返回给老师看的一句话 */
  const resize = useCallback(
    async (preset: PipPreset): Promise<string | null> => {
      const w = pipWin;
      if (!w || w.closed) return "小窗已经关了。";
      const want = PIP_PRESETS[preset];
      savePreset(preset);
      // resizeTo 设的是外框尺寸：加上标题栏 / 边框的差值，让内容区正好是档位尺寸
      const dw = Math.max(0, w.outerWidth - w.innerWidth);
      const dh = Math.max(0, w.outerHeight - w.innerHeight);
      try {
        w.resizeTo(want.w + dw, want.h + dh);
      } catch (e) {
        return `浏览器没让改大小（${errName(e)}），可以直接拖小窗的边。`;
      }
      await sleep(350);
      if (w.closed) return null;
      const okW = Math.abs(w.innerWidth - want.w) <= 40;
      const okH = Math.abs(w.innerHeight - want.h) <= 60;
      if (okW && okH) return null;
      return `小窗没变到 ${want.w}×${want.h}（浏览器限制了大小，现在 ${w.innerWidth}×${w.innerHeight}），可以直接拖小窗的边。`;
    },
    [pipWin],
  );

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

  return { container, size, active: !!container || !!popup, open, close, resize };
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

export interface PipBarAction {
  label: string;
  onClick: () => void;
  primary?: boolean;
  disabled?: boolean;
  /** 靠右放（如"放大"） */
  end?: boolean;
  title?: string;
}

export interface PipBarProps {
  title: string;
  online: number | null;
  questionLine: { text: string; urgent: boolean };
  lastLine: string;
  actions: PipBarAction[];
}

/** 迷你条本体（inline style + token 兜底，pip 窗口 / 小弹窗里没有外壳样式也能正常显示） */
export function PipBar({ title, online, questionLine, lastLine, actions }: PipBarProps) {
  const btn = {
    height: 32,
    padding: "0 10px",
    borderRadius: 6,
    fontFamily: "inherit",
    fontSize: 13,
    cursor: "pointer",
    flex: "none",
    whiteSpace: "nowrap",
  } as const;
  return (
    <div
      style={{
        ...LIVE_TOKENS,
        fontFamily: SANS,
        color: "var(--ink)",
        background: "var(--panel)",
        height: "100%",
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
        {lastLine || "小灯在这儿，有事点“问小灯”。"}
      </div>
      <div style={{ display: "flex", gap: 6, marginTop: "auto", minWidth: 0, overflow: "hidden" }}>
        {actions.map((a) => (
          <button
            key={a.label}
            type="button"
            title={a.title}
            onClick={a.onClick}
            disabled={a.disabled}
            style={{
              ...btn,
              ...(a.end ? { marginLeft: "auto" } : null),
              border: a.primary ? 0 : "1px solid var(--btn-line)",
              background: a.primary ? "var(--ink)" : "var(--panel)",
              color: a.primary ? "#FFFFFF" : "var(--ink)",
              opacity: a.disabled ? 0.5 : 1,
            }}
          >
            {a.label}
          </button>
        ))}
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
