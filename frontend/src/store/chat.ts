import { create } from "zustand";
import {
  api,
  streamChat,
  type Artifact,
  type Message,
  type Pack,
  type Profile,
  type SessionDetail,
  type WidgetEvent,
} from "@/lib/api";

/** 运行器事件名 → 学习记录 kind（后端据此更新掌握度） */
const EVENT_KIND: Record<string, string> = {
  quiz_result: "quiz_result",
  check_passed: "code_check_passed",
  check_failed: "code_check_failed",
  code_run: "code_run",
  hint_used: "hint_used",
  solution_viewed: "solution_viewed",
  story_finished: "story_finished",
};

interface ChatState {
  pack: Pack | null;
  profile: Profile | null;
  session: SessionDetail | null;
  messages: Message[];
  /** 正在流式生成的助手消息 id（messages 里最后一条），null 表示空闲 */
  streamingId: string | null;
  /** 生成器工作中的提示（如"正在制作动画……"），空串/null 表示没有 */
  status: string | null;
  error: string | null;
  artifacts: Artifact[];
  activeArtifactId: string | null;

  load: (sessionId: string) => Promise<void>;
  send: (text: string | null) => Promise<void>;
  stop: () => void;
  setActiveArtifact: (id: string | null) => void;
  /** 工作区产物上报的事件 → 写学习记录 */
  reportWidgetEvent: (artifact: Artifact, ev: WidgetEvent) => void;
}

let abort: AbortController | null = null;
let tmpCounter = 0;

export const useChat = create<ChatState>((set, get) => ({
  pack: null,
  profile: null,
  session: null,
  messages: [],
  streamingId: null,
  status: null,
  error: null,
  artifacts: [],
  activeArtifactId: null,

  async load(sessionId) {
    const [pack, session] = await Promise.all([get().pack ?? api.pack(), api.getSession(sessionId)]);
    const profile = pack.profiles.find((p) => p.id === session.profile_id) ?? null;
    const artifacts = session.messages.flatMap((m) => m.artifacts ?? []);
    set({
      pack,
      profile,
      session,
      messages: session.messages,
      artifacts,
      activeArtifactId: artifacts.at(-1)?.id ?? null,
      error: null,
    });
    // 新会话（没有任何消息）→ 让智能体主动开场
    if (session.messages.length === 0) {
      await get().send(null);
    }
  },

  async send(text) {
    const { session, streamingId } = get();
    if (!session || streamingId) return;

    const now = new Date().toISOString();
    const pending: Message[] = [];
    if (text !== null) {
      pending.push({ id: `tmp-u-${++tmpCounter}`, role: "user", content: text, created_at: now });
    }
    const assistantId = `tmp-a-${++tmpCounter}`;
    pending.push({ id: assistantId, role: "assistant", content: "", created_at: now });
    set((s) => ({ messages: [...s.messages, ...pending], streamingId: assistantId, error: null }));

    abort = new AbortController();
    const patchAssistant = (fn: (m: Message) => Message) =>
      set((s) => ({ messages: s.messages.map((m) => (m.id === assistantId ? fn(m) : m)) }));

    try {
      for await (const ev of streamChat(session.id, text, abort.signal)) {
        switch (ev.type) {
          case "delta":
            patchAssistant((m) => ({ ...m, content: m.content + ev.text }));
            break;
          case "artifact":
            set((s) => ({ artifacts: [...s.artifacts, ev.artifact], activeArtifactId: ev.artifact.id }));
            patchAssistant((m) => ({ ...m, artifacts: [...(m.artifacts ?? []), ev.artifact] }));
            break;
          case "citation":
            patchAssistant((m) => ({ ...m, citations: [...(m.citations ?? []), ev.citation] }));
            break;
          case "status":
            set({ status: ev.text || null });
            break;
          case "done":
            patchAssistant((m) => ({ ...m, id: ev.message_id }));
            break;
          case "error":
            set({ error: ev.message });
            break;
        }
      }
    } catch (e) {
      if ((e as Error).name !== "AbortError") set({ error: (e as Error).message });
    } finally {
      abort = null;
      set({ streamingId: null, status: null });
    }
  },

  stop() {
    abort?.abort();
  },

  setActiveArtifact(id) {
    set({ activeArtifactId: id });
  },

  reportWidgetEvent(artifact, ev) {
    const { session } = get();
    const kind = EVENT_KIND[ev.event];
    if (!session || !kind) return;
    const { topicId, ...rest } = ev;
    const payload: Record<string, unknown> = { ...rest };
    delete payload.type;
    delete payload.widget;
    delete payload.event;
    api
      .learnerEvent({
        session_id: session.id,
        kind,
        topic_id: topicId ?? artifact.meta?.topic_id ?? null,
        payload: { widget: ev.widget, artifact_id: artifact.id, ...payload },
      })
      .catch(() => {
        /* 学习记录写失败不影响使用 */
      });
  },
}));
