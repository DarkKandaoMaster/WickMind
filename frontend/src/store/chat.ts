import { create } from "zustand";
import {
  api,
  streamChat,
  type Artifact,
  type JudgeResult,
  type LessonState,
  type Message,
  type Pack,
  type Profile,
  type SessionDetail,
  type StatusEvent,
  type StatusPartial,
  type WidgetEvent,
  type WorkspaceContext,
  type WorkspaceState,
} from "@/lib/api";
import { expectedSeconds, recordDuration } from "@/lib/waiting";
import { useSpeech } from "@/lib/speech";
import { useAssignments } from "@/store/assignments";
import { useOverview } from "@/store/overview";
import { useProfile } from "@/store/profile";
import { toSummary, useSessions } from "@/store/sessions";

/** 运行器事件名 → 学习记录 kind（后端据此更新掌握度） */
const EVENT_KIND: Record<string, string> = {
  quiz_result: "quiz_result",
  code_run: "code_run",
  hint_used: "hint_used",
  solution_viewed: "solution_viewed",
  // 模型兜底写的演示动画（generators/animation.md 要求发这两个）
  animation_started: "animation_started",
  animation_finished: "animation_finished",
  demo_done: "demo_done",
  // 编程题提示用完后学生请小灯讲参考答案：记一条 solution_viewed，并替学生在对话里发一句请求
  ask_solution: "solution_viewed",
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
  /** 产物标题（工具参数里给的；产物还没到时纸面先写上） */
  title?: string;
  /** 流式生成器的真实进度（动画）；有它时进度按字符数算，不按时间 */
  partial?: StatusPartial | null;
  startedAt: number;
  /** 挂在哪条助手消息下面（流结束后 id 会换成后端的） */
  messageId: string;
  done?: boolean;
  failed?: boolean;
}

export interface SendOptions {
  /** 这句是语音输入的，回答完自动读出来 */
  voice?: boolean;
  /** summary = 上课小结（text 为 null） */
  intent?: "chat" | "summary";
}

interface ChatState {
  pack: Pack | null;
  profile: Profile | null;
  session: SessionDetail | null;
  messages: Message[];
  /** 上课会话的本节进度（自由会话 / 旧后端为 null） */
  lesson: LessonState | null;
  /** 正在流式生成的助手消息 id（messages 里最后一条），null 表示空闲 */
  streamingId: string | null;
  /** 生成器工作中的等待态；null 表示没有。收到 artifact 后 done=true，300 ms 后清除 */
  status: WaitingStatus | null;
  error: string | null;
  artifacts: Artifact[];
  activeArtifactId: string | null;
  /** 工作区纸面右上角的计数（iframe 发 WIDGET_PROGRESS {text}），按产物 id 存 */
  progress: Record<string, string>;
  /** 工作区产物的实时状态（iframe 发 WIDGET_STATE {summary, detail}），按产物 id 存；发消息时随请求带给小灯 */
  workspaceState: Record<string, WorkspaceState>;

  load: (sessionId: string) => Promise<void>;
  send: (text: string | null, opts?: SendOptions) => Promise<void>;
  stop: () => void;
  /** 掐掉正在跑的流并清空当前会话（登录 / 退出后身份变了） */
  reset: () => void;
  setActiveArtifact: (id: string | null) => void;
  setProgress: (artifactId: string, text: string) => void;
  setWorkspaceState: (artifactId: string, state: WorkspaceState) => void;
  /** 工作区产物上报的事件 → 写学习记录（练习完成时插系统行、必要时触发小结） */
  reportWidgetEvent: (artifact: Artifact, ev: WidgetEvent) => void;
  /** 编程题提交的回包（/api/code/submit）：本节进度写回本地，全部通过时插系统行、必要时触发小结 */
  reportCodeSubmit: (res: JudgeResult) => void;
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
    return {
      ...prev,
      text: ev.text,
      stages,
      stageIndex: idx,
      detail: ev.detail ?? prev.detail,
      title: ev.title ?? prev.title,
      partial: ev.partial ?? prev.partial,
    };
  }
  return {
    text: ev.text,
    modality: ev.modality,
    expected: expectedSeconds(ev.modality, ev.expected_seconds),
    stages,
    stageIndex: idx,
    detail: ev.detail,
    title: ev.title,
    partial: ev.partial ?? null,
    startedAt: Date.now(),
    messageId,
  };
}

/** 事件里的 LessonState（去掉 type 字段） */
function lessonOf(ev: { type: "lesson" } & LessonState): LessonState {
  const { type: _t, ...rest } = ev;
  void _t;
  return rest;
}

/** 练完了、下一步是小结 → 该让小灯做小结了 */
function needsSummary(lesson: LessonState | null | undefined): boolean {
  if (!lesson) return false;
  const gameDone = lesson.steps.some((s) => s.kind === "game" && s.state === "done");
  const cur = lesson.steps.find((s) => s.state === "current");
  return gameDone && cur?.kind === "summary";
}

/** 工作区正显示的产物：选中的那个，否则最后一个（WorkspacePanel 与发消息时共用这条规则） */
export function activeArtifactOf(artifacts: Artifact[], activeId: string | null): Artifact | null {
  return artifacts.find((a) => a.id === activeId) ?? artifacts.at(-1) ?? null;
}

/** 随这句话带给小灯的工作区上下文；工作区没有产物时为 null。没收到过 WIDGET_STATE 的产物（资料、老动画）只带 id */
function workspaceContext(s: Pick<ChatState, "artifacts" | "activeArtifactId" | "workspaceState">): WorkspaceContext | null {
  const active = activeArtifactOf(s.artifacts, s.activeArtifactId);
  if (!active) return null;
  const st = s.workspaceState[active.id];
  return { artifact_id: active.id, ...(st?.summary ? { summary: st.summary } : {}), ...(st?.detail ? { detail: st.detail } : {}) };
}

const noteText = (correct: number, total: number) => `练习完成 · 答对 ${correct} / ${total} · 已记入学习记录`;
const codeNoteText = (passed: number, total: number) => `编程题通过 ${passed} / ${total} · 已记入学习记录`;

/** 历史回放：小结已完成但消息里没有掌握度卡 → 挂到最后一条助手消息上，前面补上系统行 */
function withSummaryCard(messages: Message[], lesson: LessonState | null | undefined): Message[] {
  const sum = lesson?.summary;
  if (!sum || messages.some((m) => m.summary)) return messages;
  const at = messages.map((m) => m.role).lastIndexOf("assistant");
  if (at < 0) return messages;
  const note: Message = { id: `note-hist`, role: "note", content: noteText(sum.correct, sum.total), created_at: messages[at].created_at };
  return [...messages.slice(0, at), note, { ...messages[at], summary: sum }, ...messages.slice(at + 1)];
}

export const useChat = create<ChatState>((set, get) => ({
  pack: null,
  profile: null,
  session: null,
  messages: [],
  lesson: null,
  streamingId: null,
  status: null,
  error: null,
  artifacts: [],
  activeArtifactId: null,
  progress: {},
  workspaceState: {},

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
      // 课程包只有一个 profile：旧会话的 profile_id 不在包里时退回唯一 profile
      const profile = pack.profiles.find((p) => p.id === session.profile_id) ?? pack.profiles.find((p) => p.id === pack.default_profile) ?? null;
      const artifacts = session.messages.flatMap((m) => m.artifacts ?? []);
      set({
        pack,
        profile,
        session,
        lesson: session.lesson ?? null,
        messages: withSummaryCard(session.messages, session.lesson),
        artifacts,
        activeArtifactId: artifacts.at(-1)?.id ?? null,
        progress: {},
        workspaceState: {},
        error: null,
      });
      // 上课会话在开场阶段还没有用户消息，后端列表里可能查不到——先放进侧边栏
      if (session.topic_id) useSessions.getState().touch(toSummary(session));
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

    // 学生右侧此刻正在看的产物（发出这句话时的快照）
    const workspace = workspaceContext(get());

    const ctl = new AbortController();
    abort = ctl;
    /** 这轮流还属于当前会话吗？切走了就不能再往 store 里写 */
    const mine = () => get().session?.id === session.id;
    const patchAssistant = (fn: (m: Message) => Message) =>
      set((s) => (s.session?.id === session.id ? { messages: s.messages.map((m) => (m.id === assistantId ? fn(m) : m)) } : {}));

    try {
      for await (const ev of streamChat(session.id, text, ctl.signal, { voice: opts?.voice, intent: opts?.intent, workspace })) {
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
          case "lesson_hint": {
            // 只在自由提问里出现；已经在上这节课的会话不挂
            if (session.topic_id) break;
            const { type: _t, ...hint } = ev;
            void _t;
            patchAssistant((m) => ({ ...m, lessonHint: hint }));
            break;
          }
          case "lesson": {
            const lesson = lessonOf(ev);
            set({ lesson });
            // 小结做完：掌握度卡挂在这条小结消息末尾
            if (lesson.summary && opts?.intent === "summary") patchAssistant((m) => ({ ...m, summary: lesson.summary }));
            break;
          }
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
            // 后端判定这轮什么都不用做（比如重复发起的小结）：没有落库的助手消息，把占位的空消息收掉
            const mid = ev.message_id;
            if (!mid) {
              set((s) =>
                s.session?.id === session.id ? { messages: s.messages.filter((m) => m.id !== assistantId || m.content) } : {},
              );
              break;
            }
            patchAssistant((m) => ({ ...m, id: mid }));
            set((s) => (s.status?.messageId === assistantId ? { status: { ...s.status, messageId: mid } } : {}));
            // 语音提问 → 语音回答（只在课程包开了 voice 时会走到这里）
            const reply = get().messages.find((m) => m.id === mid);
            if (opts?.voice && reply?.content && get().profile?.modalities.includes("voice")) {
              void useSpeech.getState().speak(mid, reply.content, get().profile?.id);
            }
            // 标题由后端按首条用户消息生成 → 回读摘要，顶栏与侧边栏一起同步
            if (text !== null || session.topic_id) {
              void useSessions
                .getState()
                .refresh(session.id)
                .then((s) => {
                  if (s) set((st) => (st.session?.id === s.id ? { session: { ...st.session, ...s } } : {}));
                });
            }
            if (opts?.intent === "summary") void useOverview.getState().load(session.profile_id, true);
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

  reset() {
    abort?.abort();
    loadingId = null;
    set({
      session: null,
      messages: [],
      lesson: null,
      streamingId: null,
      status: null,
      error: null,
      artifacts: [],
      activeArtifactId: null,
      progress: {},
      workspaceState: {},
    });
  },

  setActiveArtifact(id) {
    set({ activeArtifactId: id });
  },

  setProgress(artifactId, text) {
    set((s) => (s.progress[artifactId] === text ? {} : { progress: { ...s.progress, [artifactId]: text } }));
  },

  setWorkspaceState(artifactId, state) {
    set((s) => {
      const prev = s.workspaceState[artifactId];
      // 运行器已经去重过，这里再挡一次同样的内容，免得无谓重渲染
      if (prev && prev.summary === state.summary && JSON.stringify(prev.detail) === JSON.stringify(state.detail)) return {};
      return { workspaceState: { ...s.workspaceState, [artifactId]: state } };
    });
  },

  reportWidgetEvent(artifact, ev) {
    const { session } = get();
    const kind = EVENT_KIND[ev.event];
    if (!session || !kind) return;
    if (ev.event === "ask_solution") {
      void sendWhenIdle(session.id, () => get().send("提示都看完了，请给我讲讲这道编程题的参考答案。"));
    }
    const { topicId, ...rest } = ev;
    const payload: Record<string, unknown> = { ...rest };
    delete payload.type;
    delete payload.widget;
    delete payload.event;
    // 模型写的动画可能给出空串 topicId，一律回退到生成器记在 meta 里的 topic_id
    const eventTopic = (typeof topicId === "string" && topicId) || artifact.meta?.topic_id || null;
    api
      .postLearnerEvent({
        session_id: session.id,
        kind,
        topic_id: eventTopic,
        payload: { widget: ev.widget ?? (kind.startsWith("animation_") ? "animation" : undefined), artifact_id: artifact.id, ...payload },
      })
      .then((res) => {
        if (get().session?.id !== session.id) return;
        if (res.lesson) set({ lesson: res.lesson });
        // 作业的"算法演示"只认 demo_done 事件（不认演示产物）：步骤条早已打勾、lesson 签名不变，顶栏作业胶囊不会自己刷新，这里主动拉一次
        if (kind === "demo_done") {
          const t = res.lesson?.topic.id ?? eventTopic;
          if (t) void useAssignments.getState().loadTopic(t);
          void useAssignments.getState().load(true);
        }
        if (kind !== "quiz_result") return;
        // 练习完成：居中系统行 + 刷新首页三卡 / 侧边栏计数
        const correct = Number(ev.correct ?? 0);
        const total = Number(ev.total ?? 0);
        if (total > 0) {
          const note: Message = { id: `note-${++tmpCounter}`, role: "note", content: noteText(correct, total), created_at: new Date().toISOString() };
          set((s) => ({ messages: [...s.messages, note] }));
        }
        void useOverview.getState().load(session.profile_id, true);
        if (needsSummary(res.lesson)) void sendWhenIdle(session.id, () => get().send(null, { intent: "summary" }));
      })
      .catch(() => {
        /* 学习记录写失败不影响使用 */
      });
  },

  reportCodeSubmit(res) {
    const { session } = get();
    if (!session) return;
    // 与 reportWidgetEvent 同一条路：回包的 lesson 覆盖本地进度（步骤条"编程"变完成）
    if (res.lesson) set({ lesson: res.lesson });
    // 编译不过不记学习事件（event_id 为空），也就不插系统行
    if (res.status !== "ok" || res.event_id == null) return;
    void useOverview.getState().load(session.profile_id, true);
    if (res.total > 0 && res.passed === res.total) {
      const note: Message = {
        id: `note-${++tmpCounter}`,
        role: "note",
        content: codeNoteText(res.passed, res.total),
        created_at: new Date().toISOString(),
      };
      set((s) => ({ messages: [...s.messages, note] }));
      if (needsSummary(res.lesson)) void sendWhenIdle(session.id, () => get().send(null, { intent: "summary" }));
    }
  },
}));

/** 等当前这轮流结束再发（最多等 60 s），会话变了就放弃 */
async function sendWhenIdle(sessionId: string, fn: () => Promise<void>) {
  const t0 = Date.now();
  while (useChat.getState().streamingId && Date.now() - t0 < 60_000) {
    await new Promise((r) => setTimeout(r, 300));
  }
  if (useChat.getState().session?.id === sessionId && !useChat.getState().streamingId) await fn();
}
