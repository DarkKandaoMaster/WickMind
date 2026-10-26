"use client";

// 老师课堂里的"小灯"：一个普通会话（topic_id 空），会话 id 按课堂记在 sessionStorage，刷新页面还是同一个会话。
// 发送走 /api/chat 的 SSE；artifact 事件 → 主区（onArtifact），status 事件 → 输入框上方的等待行。
// 演示类请求（looksLikeDemo）走快速通道 POST /api/live/{id}/demo：不经编排器的模型回合，规则命中 1 s 内上屏；
// 后端把原话 + "已放到大屏：标题"（带产物）写进同一个会话，刷新后历史一致，之后接着问编排器也看得到这段演示。

import { useCallback, useEffect, useRef, useState } from "react";
import { liveApi, liveErrorText, liveStreamChat, type LiveArtifact, type LiveCitation, type LiveMessage } from "@/lib/api-live";

// 明确要画 / 要演示的词：出现就走快速通道
const DEMO_STRONG = /演示|动画|画一棵|画一个|画出|换一棵|标出|标一下|建树|建立二叉链表/;
// 演示常见的内容词：只有不像提问 / 出题时才走快速通道（"为什么中序遍历要用栈？"仍交给小灯回答）
const DEMO_WEAK = /遍历|形态|顺序存储/;
const NOT_DEMO = /出题|出一道|出几道|随堂题|为什么|区别|是什么|什么是|怎么理解|讲讲|讲一下|解释|吗[？?]?$|[？?]\s*$/;

/** 老师这句话是不是"放一段演示"（是就走 /api/live/{id}/demo，不是照旧走 /api/chat） */
export function looksLikeDemo(text: string): boolean {
  const t = text.trim();
  if (!t) return false;
  if (DEMO_STRONG.test(t)) return !/出题|出一道|出几道|随堂题/.test(t);
  return DEMO_WEAK.test(t) && !NOT_DEMO.test(t);
}

/** 模型路径要 20～40 s：这么久还没回来就把等待行换成"小灯在写剧本" */
const SLOW_HINT_MS = 1500;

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

  /** 快速演示：POST /api/live/{id}/demo，同步等产物；成功后主区（或小窗）立刻显示、对话里一条"<placed>：标题"（只是本地显示，后端写进会话的话不变） */
  const sendDemo = useCallback(
    async (text: string, placed = "已放到大屏") => {
      const t = text.trim();
      if (!t || !liveId || !sessionId || busy) return;
      setBusy(true);
      setError(null);
      setStatus("小灯在准备演示…");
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
      const slow = window.setTimeout(() => setStatus("小灯在写剧本，大约半分钟…"), SLOW_HINT_MS);
      try {
        const res = await liveApi.demo(liveId, { request: t, session_id: sessionId }, ctl.signal);
        if (res.session_id && res.session_id !== sessionId) {
          store(liveId, res.session_id);
          setSessionId(res.session_id);
        }
        const art = res.artifact;
        patch((m) => ({ ...m, id: res.message_id || m.id, content: `${placed}：${art.title}`, artifacts: [art] }));
        onArtifactRef.current(art, false);
      } catch (e) {
        if (!ctl.signal.aborted) patch((m) => ({ ...m, error: liveErrorText(e) }));
      } finally {
        window.clearTimeout(slow);
        setStatus("");
        setBusy(false);
        setMessages((ms) => ms.map((m) => (m.pending ? { ...m, pending: false } : m)));
        abortRef.current = null;
      }
    },
    [liveId, sessionId, busy],
  );

  const stop = useCallback(() => abortRef.current?.abort(), []);

  return { sessionId, messages, busy, status, error, send, sendDemo, stop };
}
