"use client";

// 课堂页右栏 360：小灯（老师会话）。回答用现有 Markdown 渲染（shiki 代码块，不走 HTML 注入），
// 出处一行；回复里带的产物显示成一行"算法演示 · 标题 在左边"，点了把它放回主区。
// variant："aside" = 主窗口右栏 360；"console" = 课堂小窗"问小灯"标签（铺满容器、没有标题行、输入区多一个"生成动画"），
// 两处用同一个 useLiveChat 会话，看到的是同一份对话。

import { forwardRef, useEffect, useId, useImperativeHandle, useRef, useState } from "react";
import { Markdown } from "@/components/chat/markdown";
import type { LiveArtifact, LiveCitation } from "@/lib/api-live";
import type { ChatLine } from "./useLiveChat";
import { LiveMascot } from "./tokens";

export interface TeacherChatHandle {
  /** 聚焦输入框；prefix 非空且输入框为空时先填上；demo = 这次发送一定走快速演示（工具条"生成动画"） */
  focus: (prefix?: string, opts?: { demo?: boolean }) => void;
}

interface Props {
  messages: ChatLine[];
  busy: boolean;
  status: string;
  error: string | null;
  ready: boolean;
  activeArtifactId: string | null;
  /** demo = 工具条"生成动画"打开的输入，一定走快速演示通道 */
  onSend: (text: string, opts?: { demo?: boolean }) => void;
  onStop: () => void;
  onShowArtifact: (a: LiveArtifact) => void;
  variant?: "aside" | "console";
}

const MODALITY: Record<string, string> = { animation: "演示", game: "练习", codelab: "编程", material: "讲义" };

function artifactLabel(a: LiveArtifact): string {
  const m = typeof a.meta?.modality === "string" ? a.meta.modality : "";
  return MODALITY[m] ?? (a.kind === "material" ? "讲义" : "演示");
}

function citeText(c: LiveCitation): string {
  return c.title || [c.source, c.heading].filter(Boolean).join(" › ");
}

export const TeacherChat = forwardRef<TeacherChatHandle, Props>(function TeacherChat(
  { messages, busy, status, error, ready, activeArtifactId, onSend, onStop, onShowArtifact, variant = "aside" },
  ref,
) {
  const inConsole = variant === "console";
  const inputId = useId();
  const [text, setText] = useState("");
  const [demoMode, setDemoMode] = useState(false);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const listRef = useRef<HTMLDivElement>(null);

  const focusInput = (prefix?: string, opts?: { demo?: boolean }) => {
    if (prefix) setText((t) => (t.trim() ? t : prefix));
    if (opts?.demo) setDemoMode(true);
    window.setTimeout(() => {
      const el = inputRef.current;
      if (!el) return;
      el.focus();
      el.setSelectionRange(el.value.length, el.value.length);
    }, 0);
  };
  useImperativeHandle(ref, () => ({ focus: focusInput }));

  // 新内容滚到底
  const last = messages[messages.length - 1];
  useEffect(() => {
    const el = listRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [messages.length, last?.content, status]);

  const submit = () => {
    const t = text.trim();
    if (!t || busy || !ready) return;
    if (demoMode && !t.replace(/^演示[:：]?/, "").trim()) return; // 只有"演示："前缀，还没说演示什么
    onSend(t, demoMode ? { demo: true } : undefined);
    setText("");
    setDemoMode(false);
  };

  return (
    <aside
      aria-label="小灯"
      style={
        inConsole
          ? { flex: 1, minWidth: 0, minHeight: 0, display: "flex", flexDirection: "column", background: "var(--panel)" }
          : { flex: "0 0 360px", width: 360, minHeight: 0, display: "flex", flexDirection: "column", background: "var(--panel)", borderLeft: "1px solid var(--line)" }
      }
    >
      {!inConsole && (
        <div style={{ flex: "none", height: 52, display: "flex", alignItems: "center", gap: 10, padding: "0 16px", borderBottom: "1px solid var(--line-soft)" }}>
          <LiveMascot size={22} />
          <span style={{ fontSize: 15, fontWeight: 700 }}>小灯</span>
          <span style={{ fontSize: 12, color: "var(--ink-2)" }}>说一句，演示出现在左边</span>
        </div>
      )}

      <div ref={listRef} style={{ flex: 1, minHeight: 0, overflowY: "auto", padding: inConsole ? "10px 12px" : "14px 16px", display: "flex", flexDirection: "column", gap: inConsole ? 10 : 14, fontSize: inConsole ? 13.5 : 14.5, lineHeight: 1.7 }}>
        {messages.length === 0 && (
          <div style={{ color: "var(--ink-2)", fontSize: 13.5, lineHeight: 1.8 }}>
            {!ready
              ? "正在连接小灯…"
              : inConsole
                ? "随时问小灯，或者让它画一段演示：演示先在小窗里播，点“投到主屏”放大给全班看。"
                : "让小灯画一段演示、解释一个概念，或者帮你出一道随堂题的思路。演示会放在左边的大屏区域。"}
          </div>
        )}
        {messages.map((m) =>
          m.role === "user" ? (
            <div key={m.id} style={{ alignSelf: "flex-end", maxWidth: "85%", padding: "8px 12px", borderRadius: "10px 10px 2px 10px", background: "var(--chip)", whiteSpace: "pre-wrap", wordBreak: "break-word" }}>
              {m.content}
            </div>
          ) : (
            <div key={m.id} style={{ display: "flex", flexDirection: "column", gap: 8, minWidth: 0 }}>
              {m.content ? <Markdown content={m.content} /> : m.pending && !m.artifacts?.length ? <span style={{ color: "var(--ink-2)" }}>小灯在想…</span> : null}
              {(m.artifacts ?? []).map((a) => (
                <button
                  key={a.id}
                  type="button"
                  onClick={() => onShowArtifact(a)}
                  style={{
                    display: "flex",
                    alignItems: "center",
                    gap: 8,
                    minHeight: 36,
                    padding: "0 10px",
                    borderRadius: 6,
                    border: `1px solid ${activeArtifactId === a.id ? "var(--amber)" : "var(--line)"}`,
                    background: activeArtifactId === a.id ? "var(--amber-soft)" : "var(--panel)",
                    color: "var(--ink)",
                    fontFamily: "inherit",
                    fontSize: 13,
                    textAlign: "left",
                    cursor: "pointer",
                  }}
                >
                  <span style={{ flex: "none", color: "var(--ink-2)" }}>{artifactLabel(a)}</span>
                  <span style={{ flex: 1, minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", fontWeight: 500 }}>{a.title}</span>
                  <span style={{ flex: "none", color: "var(--ink-2)", fontSize: 12 }}>{activeArtifactId === a.id ? "正在放" : inConsole ? "在小窗播" : "放到大屏"}</span>
                </button>
              ))}
              {!!m.citations?.length && (
                <div style={{ fontSize: 12, color: "var(--ink-2)" }} title={m.citations.map(citeText).join("\n")}>
                  出处：{Array.from(new Set(m.citations.map(citeText))).slice(0, 2).join(" · ")}
                </div>
              )}
              {m.error && <div style={{ fontSize: 12.5, color: "var(--bad)" }}>{m.error}</div>}
            </div>
          ),
        )}
        {status && (
          <div style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 13, color: "var(--amber-deep)", background: "var(--amber-soft)", borderRadius: 6, padding: "6px 10px" }}>
            <span aria-hidden="true" style={{ width: 6, height: 6, borderRadius: 3, background: "var(--amber)" }} />
            {status}
          </div>
        )}
      </div>

      {error && <div style={{ flex: "none", padding: inConsole ? "4px 12px" : "6px 16px", fontSize: 12.5, color: "var(--bad)" }}>{error}</div>}

      {inConsole && !demoMode && (
        <div style={{ flex: "none", display: "flex", alignItems: "center", gap: 8, padding: "6px 12px 0", borderTop: "1px solid var(--line-soft)" }}>
          <button
            type="button"
            disabled={!ready}
            onClick={() => focusInput("演示：", { demo: true })}
            style={{ flex: "none", height: 26, padding: "0 10px", borderRadius: 13, border: "1px solid var(--btn-line)", background: "var(--panel)", color: "var(--ink)", fontFamily: "inherit", fontSize: 12, cursor: "pointer" }}
          >
            生成动画
          </button>
          <span style={{ fontSize: 12, color: "var(--ink-2)", minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>说“演示 / 画一棵…”也会直接出动画</span>
        </div>
      )}

      {demoMode && (
        <div style={{ flex: "none", display: "flex", alignItems: "center", gap: 8, padding: inConsole ? "6px 12px 0" : "8px 16px 0", fontSize: 12.5, color: "var(--amber-deep)", borderTop: inConsole ? "1px solid var(--line-soft)" : 0 }}>
          <span style={{ flex: "none", padding: "2px 8px", borderRadius: 4, background: "var(--amber-soft)" }}>生成动画</span>
          <span style={{ color: "var(--ink-2)", minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{inConsole ? "说要演示什么，先在小窗里播" : "说要演示什么，直接放到大屏"}</span>
          <button
            type="button"
            aria-label="取消生成动画"
            onClick={() => {
              setDemoMode(false);
              setText((t) => (t.replace(/^演示[:：]?/, "").trim() ? t : ""));
            }}
            style={{ marginLeft: "auto", border: 0, background: "transparent", color: "var(--ink-2)", cursor: "pointer", fontFamily: "inherit", fontSize: 12.5 }}
          >
            取消
          </button>
        </div>
      )}

      <form
        onSubmit={(e) => {
          e.preventDefault();
          submit();
        }}
        style={{ flex: "none", padding: inConsole ? "6px 12px 10px" : "10px 16px 14px", borderTop: inConsole ? 0 : "1px solid var(--line-soft)", display: "flex", gap: 8, alignItems: "flex-end" }}
      >
        <label htmlFor={inputId} style={{ position: "absolute", width: 1, height: 1, overflow: "hidden", clip: "rect(0 0 0 0)" }}>
          跟小灯说
        </label>
        <textarea
          id={inputId}
          ref={inputRef}
          rows={2}
          value={text}
          disabled={!ready}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault();
              submit();
            }
          }}
          placeholder={inConsole ? "问小灯，或说要演示什么（Enter 发送）" : "想演示什么、讲什么，直接说（Enter 发送）"}
          style={{ flex: 1, minWidth: 0, minHeight: inConsole ? 40 : 44, maxHeight: 160, boxSizing: "border-box", resize: "vertical", padding: "10px 12px", borderRadius: 8, border: "1px solid var(--btn-line)", background: "var(--panel)", fontFamily: "inherit", fontSize: 14, lineHeight: 1.5, color: "var(--ink)" }}
        />
        {busy ? (
          <button type="button" onClick={onStop} aria-label="停止" style={{ flex: "none", width: 44, height: 44, borderRadius: 22, border: "1px solid var(--btn-line)", background: "var(--panel)", cursor: "pointer", display: "inline-flex", alignItems: "center", justifyContent: "center" }}>
            <span aria-hidden="true" style={{ width: 12, height: 12, borderRadius: 2, background: "var(--ink)" }} />
          </button>
        ) : (
          <button type="submit" aria-label="发送" disabled={!text.trim() || !ready} style={{ flex: "none", width: 44, height: 44, borderRadius: 22, border: 0, background: "var(--amber)", cursor: "pointer", display: "inline-flex", alignItems: "center", justifyContent: "center", opacity: !text.trim() || !ready ? 0.6 : 1 }}>
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#16213B" strokeWidth="2.2" aria-hidden="true">
              <path d="M12 19V5" />
              <path d="M5 12l7-7 7 7" />
            </svg>
          </button>
        )}
      </form>
    </aside>
  );
});
