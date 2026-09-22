import { create } from "zustand";
import {
  api,
  streamChat,
  type Artifact,
  type Message,
  type Pack,
  type Profile,
  type SessionDetail,
  type StatusEvent,
  type WidgetEvent,
} from "@/lib/api";
import { expectedSeconds, recordDuration } from "@/lib/waiting";
import { useSpeech } from "@/lib/speech";
import { useProfile } from "@/store/profile";
import { useSessions } from "@/store/sessions";

/** 运行器事件名 → 学习记录 kind（后端据此更新掌握度） */
const EVENT_KIND: Record<string, string> = {
  quiz_result: "quiz_result",
  check_passed: "code_check_passed",
  check_failed: "code_check_failed",
  code_run: "code_run",
  hint_used: "hint_used",
  solution_viewed: "solution_viewed",
  story_finished: "story_finished",
  animation_started: "animation_started",
  animation_finished: "animation_finished",
};

export interface WaitingStatus {
  text: string;
  modality?: string;
  /** 预计秒数（本机最近 5 次中位数，否则后端配置值） */
  expected: number | null;
  stages: string[];
  /** 当前阶段下标（无阶段信息时 -1） */
  stageIndex: number;
  detail?: string | null;
  startedAt: number;
  /** 挂在哪条助手消息下面（流结束后 id 会换成后端的） */
  messageId: string;
  done?: boolean;
  failed?: boolean;
}

interface ChatState {
  pack: Pack | null;
  profile: Profile | null;
  session: SessionDetail | null;
  messages: Message[];
  /** 正在流式生成的助手消息 id（messages 里最后一条），null 表示空闲 */
  streamingId: string | null;
  /** 生成器工作中的等待态；null 表示没有。收到 artifact 后 done=true，300 ms 后清除 */
  status: WaitingStatus | null;
  error: string | null;
  artifacts: Artifact[];
  activeArtifactId: string | null;

  load: (sessionId: string) => Promise<void>;
  /** opts.voice：这句是语音输入的，回答完自动读出来 */
  send: (text: string | null, opts?: { voice?: boolean }) => Promise<void>;
  stop: () => void;
  setActiveArtifact: (id: string | null) => void;
  /** 工作区产物上报的事件 → 写学习记录 */
  reportWidgetEvent: (artifact: Artifact, ev: WidgetEvent) => void;
}

let abort: AbortController | null = null;
let tmpCounter = 0;
/** 正在 load 的会话 id：effect 被 StrictMode 调两次时，第二次不能把刚发出的消息覆盖掉 */
let loadingId: string | null = null;

/** 把后端 status 事件折叠进等待态：首个事件开始计时；阶段事件只更新阶段；空串 = 收起（成功时 300 ms 后） */
function nextStatus(prev: WaitingStatus | null, ev: StatusEvent, messageId: string): WaitingStatus | null {
  if (!ev.text) {
    if (ev.failed) return prev ? { ...prev, done: true, failed: true } : null;
    // 成功：artifact 已经把它标成 done（100%），卡片 300 ms 后由 send() 收起
    return prev?.done ? prev : null;
  }
  const stages = ev.stages ?? prev?.stages ?? [];
  const idx = typeof ev.index === "number" ? ev.index : prev?.stageIndex ?? -1;
  if (prev && prev.modality === ev.modality && !prev.done) {
    return { ...prev, text: ev.text, stages, stageIndex: idx, detail: ev.detail ?? prev.detail };
  }
  return {
    text: ev.text,
    modality: ev.modality,
    expected: expectedSeconds(ev.modality, ev.expected_seconds),
    stages,
    stageIndex: idx,
    detail: ev.detail,
    startedAt: Date.now(),
    messageId,
  };
}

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
    // 已经加载过 / 正在加载同一个会话就别重来（重来会把乐观插入的消息冲掉）
    if (loadingId === sessionId || get().session?.id === sessionId) return;
    // 换会话：先把上一个会话还在跑的流掐掉并清掉它的流式状态，
    // 否则旧流的 artifact / delta 会写到新会话头上，新会话也会因 streamingId 非空而不开场
    if (get().session || get().streamingId) {
      get().stop();
      set({ streamingId: null, status: null, error: null });
    }
    loadingId = sessionId;
    try {
      // 课程包全局只拉一次（外壳已经在拉了）
      const [pack, session] = await Promise.all([
        get().pack ?? useProfile.getState().pack ?? useProfile.getState().load().then((p) => p ?? api.pack()),
        api.getSession(sessionId),
      ]);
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
      // 空会话：首页带过来的首条消息优先（消费掉 pending），否则让智能体主动开场。
      // pending 必须是给这个会话的，不然是上一次没用掉的残留，丢弃
      if (session.messages.length === 0) {
        const p = useSessions.getState().pending;
        const mine = p?.sessionId === sessionId ? p : null;
        if (p) useSessions.getState().setPending(null);
        await get().send(mine ? mine.text : null, mine?.voice ? { voice: true } : undefined);
      }
    } finally {
      if (loadingId === sessionId) loadingId = null;
    }
  },

  async send(text, opts) {
    const { session, streamingId } = get();
    if (!session || streamingId) return;
    useSpeech.getState().stop();

    const now = new Date().toISOString();
    const pending: Message[] = [];
    if (text !== null) {
      pending.push({ id: `tmp-u-${++tmpCounter}`, role: "user", content: text, voice: !!opts?.voice, created_at: now });
    }
    const assistantId = `tmp-a-${++tmpCounter}`;
    pending.push({ id: assistantId, role: "assistant", content: "", created_at: now });
    set((s) => ({ messages: [...s.messages, ...pending], streamingId: assistantId, error: null, status: null }));

    const ctl = new AbortController();
    abort = ctl;
    /** 这轮流还属于当前会话吗？切走了就不能再往 store 里写 */
    const mine = () => get().session?.id === session.id;
    const patchAssistant = (fn: (m: Message) => Message) =>
      set((s) => (s.session?.id === session.id ? { messages: s.messages.map((m) => (m.id === assistantId ? fn(m) : m)) } : {}));

    try {
      for await (const ev of streamChat(session.id, text, ctl.signal, opts?.voice)) {
        // 用户已经切到别的会话：停掉这轮，别把产物 / 文字写到新会话上
        if (!mine()) {
          ctl.abort();
          break;
        }
        switch (ev.type) {
          case "delta":
            patchAssistant((m) => ({ ...m, content: m.content + ev.text }));
            break;
          case "artifact": {
            const st = get().status;
            if (st && !st.done) {
              if (st.modality) recordDuration(st.modality, (Date.now() - st.startedAt) / 1000);
              set({ status: { ...st, done: true } });
            }
            set((s) => ({ artifacts: [...s.artifacts, ev.artifact], activeArtifactId: ev.artifact.id }));
            patchAssistant((m) => ({ ...m, artifacts: [...(m.artifacts ?? []), ev.artifact] }));
            break;
          }
          case "citation":
            patchAssistant((m) => ({ ...m, citations: [...(m.citations ?? []), ev.citation] }));
            break;
          case "status": {
            const st = nextStatus(get().status, ev, assistantId);
            set({ status: st });
            if (st?.done && !st.failed && !ev.text) {
              setTimeout(() => {
                if (get().status === st) set({ status: null });
              }, 300);
            }
            break;
          }
          case "done": {
            patchAssistant((m) => ({ ...m, id: ev.message_id }));
            set((s) => (s.status?.messageId === assistantId ? { status: { ...s.status, messageId: ev.message_id } } : {}));
            // 语音提问 → 语音回答（只在开了 voice 的学段会走到这里）
            const reply = get().messages.find((m) => m.id === ev.message_id);
            if (opts?.voice && reply?.content && get().profile?.modalities.includes("voice")) {
              void useSpeech.getState().speak(ev.message_id, reply.content, get().profile?.id);
            }
            // 标题由后端按首条用户消息生成 → 回读摘要，顶栏与侧边栏一起同步
            if (text !== null) {
              void useSessions
                .getState()
                .refresh(session.id)
                .then((s) => {
                  if (s) set((st) => (st.session?.id === s.id ? { session: { ...st.session, ...s } } : {}));
                });
            }
            break;
          }
          case "error":
            if (mine()) set({ error: ev.message });
            break;
        }
      }
    } catch (e) {
      if ((e as Error).name !== "AbortError" && mine()) set({ error: (e as Error).message });
    } finally {
      if (abort === ctl) abort = null;
      // 清理也要按会话守卫：切走之后这些状态已经属于新会话，别顺手清掉
      set((s) =>
        s.session?.id === session.id && s.streamingId === assistantId
          ? // 失败 / 超时的等待卡留着（上面有"再试一次"），下次发送时清
            { streamingId: null, status: s.status?.failed ? s.status : null }
          : {},
      );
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
        // 模型写的动画可能给出空串 topicId，一律回退到生成器记在 meta 里的 topic_id
        topic_id: (typeof topicId === "string" && topicId) || artifact.meta?.topic_id || null,
        payload: { widget: ev.widget ?? (kind.startsWith("animation_") ? "animation" : undefined), artifact_id: artifact.id, ...payload },
      })
      .catch(() => {
        /* 学习记录写失败不影响使用 */
      });
  },
}));
