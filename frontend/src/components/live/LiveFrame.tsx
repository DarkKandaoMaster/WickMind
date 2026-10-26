"use client";

// 课堂主区的产物渲染器（最小版，不依赖外壳的工作区组件）：
// html 产物 = srcDoc + sandbox iframe（没有 allow-same-origin，origin 是 "null"）；只认当前 iframe 发来的
// WIDGET_PROGRESS {text}（计数）、WIDGET_STATE {summary, detail}（随下一句话发给小灯）、CODE_RUN / CODE_SUBMIT（代发后回 CODE_RESULT）。
// material（讲义 / 习题文件）画一张下载卡。主窗口主区与课堂小窗（LiveConsole 的"问小灯"标签）共用。

import { useEffect, useRef } from "react";
import { liveApi, liveErrorText, type LiveArtifact } from "@/lib/api-live";

export interface FrameState {
  summary?: string;
  detail?: Record<string, string>;
}

interface Props {
  artifact: LiveArtifact;
  sessionId: string | null;
  onProgress?: (text: string) => void;
  onState?: (state: FrameState) => void;
  /** 缩略播放：可用的框尺寸（px）+ 按多宽排版后缩放进去；不给 = 铺满（主区） */
  box?: { w: number; h: number };
  virtualWidth?: number;
}

function parseState(data: { summary?: unknown; detail?: unknown }): FrameState | null {
  const st: FrameState = {};
  if (typeof data.summary === "string" && data.summary.trim()) st.summary = data.summary.trim().slice(0, 120);
  if (data.detail && typeof data.detail === "object" && !Array.isArray(data.detail)) {
    const d: Record<string, string> = {};
    for (const [k, v] of Object.entries(data.detail as Record<string, unknown>).slice(0, 20)) {
      if (v === null || v === undefined || typeof v === "object") continue;
      const s = String(v);
      if (s) d[k.slice(0, 40)] = s.slice(0, 4000);
    }
    if (Object.keys(d).length) st.detail = d;
  }
  return st.summary || st.detail ? st : null;
}

export function LiveFrame({ artifact, sessionId, onProgress, onState, box, virtualWidth }: Props) {
  const ref = useRef<HTMLIFrameElement>(null);
  const cb = useRef({ onProgress, onState, sessionId });
  useEffect(() => {
    cb.current = { onProgress, onState, sessionId };
  });

  useEffect(() => {
    const handler = (e: MessageEvent) => {
      if (e.source !== ref.current?.contentWindow) return;
      const data = e.data as Record<string, unknown> | null;
      if (!data || typeof data !== "object") return;
      if (data.type === "WIDGET_PROGRESS" && typeof data.text === "string") cb.current.onProgress?.(data.text);
      else if (data.type === "WIDGET_STATE") {
        const st = parseState(data);
        if (st) cb.current.onState?.(st);
      } else if ((data.type === "CODE_RUN" || data.type === "CODE_SUBMIT") && typeof data.id === "string") {
        const target = e.source as Window;
        const kind = data.type === "CODE_RUN" ? "run" : "submit";
        const code = typeof data.code === "string" ? data.code.slice(0, 200_000) : "";
        const lang = data.lang === "c" || data.lang === "py" ? data.lang : "cpp";
        const stdin = typeof data.stdin === "string" ? data.stdin.slice(0, 1_000_000) : "";
        const reply = (body: Record<string, unknown>) => {
          try {
            target.postMessage({ type: "CODE_RESULT", id: data.id, kind, ...body }, "*");
          } catch {
            /* iframe 换掉了 */
          }
        };
        const sid = cb.current.sessionId;
        const p =
          kind === "run"
            ? liveApi.codeRun({ code, lang, stdin })
            : sid
              ? liveApi.codeSubmit({ session_id: sid, artifact_id: artifact.id, code, lang }).then((r) => {
                  const { lesson: _l, mastery: _m, ...rest } = r;
                  void _l;
                  void _m;
                  return rest;
                })
              : Promise.reject(new Error("会话还没加载好"));
        p.then((result) => reply({ result })).catch((err) => reply({ error: liveErrorText(err) }));
      }
    };
    // iframe 的 postMessage 发到它所在的窗口：在课堂小窗（Document PiP，经 portal 渲染）里是小窗的 window，不是主窗口
    const win = ref.current?.ownerDocument.defaultView ?? window;
    win.addEventListener("message", handler);
    return () => win.removeEventListener("message", handler);
  }, [artifact.id]);

  if (artifact.kind === "material") {
    const d = (artifact.data ?? {}) as { url?: string; filename?: string; format_name?: string; pages?: number };
    return (
      <div style={{ flex: 1, display: "flex", alignItems: "center", justifyContent: "center", padding: 32 }}>
        <div style={{ display: "flex", flexDirection: "column", gap: 12, alignItems: "flex-start", padding: 24, border: "1px solid var(--line)", borderRadius: 8, background: "var(--panel)", maxWidth: 480 }}>
          <span style={{ fontSize: 12, color: "var(--ink-2)" }}>{d.format_name ?? "文件"}{d.pages ? ` · ${d.pages} 页` : ""}</span>
          <span style={{ fontSize: 20, fontWeight: 700 }}>{artifact.title}</span>
          {d.url && (
            <a href={d.url} download={d.filename} style={{ height: 40, display: "inline-flex", alignItems: "center", padding: "0 16px", borderRadius: 6, background: "var(--ink)", color: "#FFFFFF", textDecoration: "none", fontSize: 14 }}>
              下载 {d.filename ?? ""}
            </a>
          )}
        </div>
      </div>
    );
  }

  if (!artifact.html) {
    return <div style={{ flex: 1, display: "flex", alignItems: "center", justifyContent: "center", color: "var(--ink-2)" }}>这个产物没有可显示的内容。</div>;
  }

  // 小窗里的缩略播放：iframe 按 virtualWidth 宽排版，再整体缩放到 box 里（产物是按大屏排的，直接塞进 400 宽会挤成一列、看不到图）
  if (box && virtualWidth && box.w > 0 && box.h > 0 && box.w < virtualWidth) {
    const s = box.w / virtualWidth;
    return (
      <div style={{ flex: 1, minHeight: 0, position: "relative", overflow: "hidden", background: "#FFFFFF" }}>
        <iframe
          key={artifact.id}
          ref={ref}
          title={artifact.title}
          srcDoc={artifact.html}
          sandbox="allow-scripts allow-forms allow-modals allow-popups"
          style={{ position: "absolute", top: 0, left: 0, width: virtualWidth, height: Math.round(box.h / s), border: 0, background: "#FFFFFF", display: "block", transform: `scale(${s})`, transformOrigin: "0 0" }}
        />
      </div>
    );
  }

  return (
    <iframe
      key={artifact.id}
      ref={ref}
      title={artifact.title}
      srcDoc={artifact.html}
      sandbox="allow-scripts allow-forms allow-modals allow-popups"
      style={{ flex: 1, width: "100%", minHeight: 0, border: 0, background: "#FFFFFF", display: "block" }}
    />
  );
}
