"use client";

// 老师课堂里的"小灯"：一个普通会话（topic_id 空），会话 id 按课堂记在 sessionStorage，刷新页面还是同一个会话。
// 发送走 /api/chat 的 SSE；artifact 事件 → 主区（onArtifact），status 事件 → 输入框上方的等待行。

import { useCallback, useEffect, useRef, useState } from "react";
import { liveApi, liveErrorText, liveStreamChat, type LiveArtifact, type LiveCitation, type LiveMessage } from "@/lib/api-live";

export interface ChatLine extends LiveMessage {
  pending?: boolean;
  error?: string | null;
}

const key = (liveId: string) => `wm-live-chat:${liveId}`;

function readStored(liveId: string): string | null {
  try {
    return sessionStorage.getItem(key(liveId));
  } catch {
    return null;
  }
}

function store(liveId: string, sid: string) {
  try {
    sessionStorage.setItem(key(liveId), sid);
  } catch {
    /* 无痕模式 */
  }
}

export function useLiveChat(liveId: string | null, onArtifact: (a: LiveArtifact, fromHistory: boolean) => void) {
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatLine[]>([]);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState<string>("");
  const [error, setError] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const onArtifactRef = useRef(onArtifact);
  useEffect(() => {
    onArtifactRef.current = onArtifact;
  });

  // 恢复或新建会话
  useEffect(() => {
    if (!liveId) return;
    let alive = true;
    (async () => {
      const stored = readStored(liveId);
      if (stored) {
        try {
          const s = await liveApi.getSession(stored);
          if (!alive) return;
          setSessionId(s.id);
          const msgs = (s.messages ?? []).filter((m) => m.role === "user" || m.role === "assistant");
          setMessages(msgs);
          for (const m of msgs) for (const a of m.artifacts ?? []) onArtifactRef.current(a, true);
          return;
        } catch {
          /* 会话没了：新建 */
        }
      }
      try {
        const s = await liveApi.createSession();
        if (!alive) return;
        store(liveId, s.id);
        setSessionId(s.id);
      } catch (e) {
        if (alive) setError(`小灯没连上：${liveErrorText(e)}`);
      }
    })();
    return () => {
      alive = false;
    };
  }, [liveId]);

  useEffect(() => () => abortRef.current?.abort(), []);

  const send = useCallback(
    async (text: string, workspace?: { artifact_id: string; summary?: string; detail?: Record<string, string> } | null) => {
      const t = text.trim();
      if (!t || !sessionId || busy) return;
      setBusy(true);
      setError(null);
      const uid = `u-${Date.now()}`;
      const aid = `a-${Date.now()}`;
      setMessages((ms) => [
        ...ms,
        { id: uid, role: "user", content: t },
        { id: aid, role: "assistant", content: "", pending: true, artifacts: [], citations: [] },
      ]);
      const patch = (fn: (m: ChatLine) => ChatLine) => setMessages((ms) => ms.map((m) => (m.id === aid ? fn(m) : m)));
      const ctl = new AbortController();
      abortRef.current = ctl;
      try {
        for await (const ev of liveStreamChat(sessionId, t, ctl.signal, workspace)) {
          if (ev.type === "delta" && typeof ev.text === "string") {
            const piece = ev.text;
            patch((m) => ({ ...m, content: m.content + piece }));
          } else if (ev.type === "artifact" && ev.artifact) {
            const art = ev.artifact as LiveArtifact;
            patch((m) => ({ ...m, artifacts: [...(m.artifacts ?? []), art] }));
            onArtifactRef.current(art, false);
          } else if (ev.type === "citation" && ev.citation) {
            const c = ev.citation as LiveCitation;
            patch((m) => ({ ...m, citations: [...(m.citations ?? []), c] }));
          } else if (ev.type === "status") {
            const s = ev as { text?: string; failed?: boolean };
            setStatus(s.failed ? "" : (s.text ?? ""));
          } else if (ev.type === "error") {
            const msg = String((ev as { message?: unknown }).message ?? "出错了");
            patch((m) => ({ ...m, error: msg }));
          } else if (ev.type === "done") {
            const mid = (ev as { message_id?: string | null }).message_id;
            if (mid) patch((m) => ({ ...m, id: mid }));
          }
        }
      } catch (e) {
        if (!ctl.signal.aborted) patch((m) => ({ ...m, error: liveErrorText(e) }));
      } finally {
        setStatus("");
        setBusy(false);
        setMessages((ms) => ms.map((m) => (m.pending ? { ...m, pending: false } : m)));
        abortRef.current = null;
      }
    },
    [sessionId, busy],
  );

  const stop = useCallback(() => abortRef.current?.abort(), []);

  return { sessionId, messages, busy, status, error, send, stop };
}
