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
import { modalityOf } from "@/lib/theme";
import { expectedSeconds, recordDuration } from "@/lib/waiting";
import { useSpeech } from "@/lib/speech";
import { useLearning } from "@/store/learning";
import { toSummary, useSessions } from "@/store/sessions";

/** 运行器事件名 → 学习记录 kind（后端据此更新掌握度） */
const EVENT_KIND: Record<string, string> = {
  quiz_result: "quiz_result",
  code_run: "code_run",
  hint_used: "hint_used",
  solution_viewed: "solution_viewed",
  // 演示看完：算法演示（algoviz / 舞台）发 demo_done（只记录）；K12 预制动画与模型兜底写的动画发 animation_finished
  // （后端按"观测 0.5、α 0.15、只升不降"更新掌握度）。两者原样上报，后端 learner/lesson.py 都算"演示"步骤完成。
  // animation_started 不记。
  animation_finished: "animation_finished",
  demo_done: "demo_done",
  // 绘本第一次翻到最后一页（generators/storybook.html），和 demo_done 同类：只记录、算"绘本"步骤完成
  story_done: "story_done",
  // 游戏版小游戏（"玩一玩"，后端 templates/generators/games/*.html）通关：{stars, mistakes, time_ms}，后端按星级小幅加掌握度
  play_done: "play_done",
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
  /** summary = 上课小结；demo_review = 演示第一次播完后小灯接一句点评（都是 text 为 null，上课会话才有） */
  intent?: "chat" | "summary" | "demo_review";
  /** 随这句话额外带给小灯的工作区信息（并进 workspace.detail；artifactId 缺省 = 当前正在看的产物） */
  workspaceExtra?: { artifactId?: string; detail: Record<string, string> };
}

/** 产物回推给 iframe 的状态（ArtifactFrame 转成 SET_WIDGET_STATE {state} 发回去） */
export type WidgetReply = (state: Record<string, unknown>) => void;

interface ChatState {
  pack: Pack | null;
  profile: Profile | null;
  session: SessionDetail | null;
  messages: Message[];
  /** 上课会话的本节进度（自由会话 / 旧后端为 null） */
  lesson: LessonState | null;
  /** 正在流式生成的助手消息 id（messages 里最后一条），null 表示空闲 */
  streamingId: string | null;
  /** 本页面里仍在读取回复流的会话 */
  readonly busySessions: string[];
  /** 生成器工作中的等待态；null 表示没有。收到 artifact 后 done=true，300 ms 后清除 */
  status: WaitingStatus | null;
  error: string | null;
  artifacts: Artifact[];
  activeArtifactId: string | null;
  /** 工作区纸面右上角的计数（iframe 发 WIDGET_PROGRESS {text}），按产物 id 存 */
  progress: Record<string, string>;
  /** 工作区产物的实时状态（iframe 发 WIDGET_STATE {summary, detail}），按产物 id 存；发消息时随请求带给小灯 */
  workspaceState: Record<string, WorkspaceState>;

  /** 场景课（游戏版）的会话：不自动开场、演示播完不点评、练习完不自动小结（小灯的话由场景配置的预合成台词说） */
  quiet: boolean;
  load: (sessionId: string, opts?: { quiet?: boolean; detach?: boolean }) => Promise<void>;
  send: (text: string | null, opts?: SendOptions) => Promise<void>;
  stop: () => void;
  /** 重新拉当前会话的消息（实时通话挂断后：通话转写已经由后端写进会话）；正在流式回答时不动 */
  reload: () => Promise<void>;
  /** 掐掉正在跑的流并清空当前会话（登录 / 退出后身份变了） */
  reset: () => void;
  setActiveArtifact: (id: string | null) => void;
  setProgress: (artifactId: string, text: string) => void;
  setWorkspaceState: (artifactId: string, state: WorkspaceState) => void;
  /** 工作区产物上报的事件 → 写学习记录（练习完成时插系统行、必要时触发小结）；reply 用来把真实掌握度回推给练习页 */
  reportWidgetEvent: (artifact: Artifact, ev: WidgetEvent, reply?: WidgetReply) => void;
  /** 编程题提交的回包（/api/code/submit）：本节进度写回本地，全部通过时插系统行、必要时触发小结 */
  reportCodeSubmit: (res: JudgeResult) => void;
}

const streams = new Map<string, AbortController>();
const detached = new WeakSet<AbortController>();
const waitingId = (sessionId: string) => `waiting-${sessionId}`;
let tmpCounter = 0;
/** 已经（或正在）自动点评过的演示产物 id：同一个产物只点评一次，重播再播完不再点评。
 *  刷新页面后由会话详情的 demo_reviews 补回（后端也按产物判重，重复发起是无操作） */
const reviewedDemos = new Set<string>();
let loadSeq = 0;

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

/** 随这句话带给小灯的工作区上下文；工作区没有产物时为 null。没收到过 WIDGET_STATE 的产物（资料、老动画）只带 id。
 *  extra：额外并进 detail 的字段（如"再来一组"带上刚做过的题与错题 id），可以指定别的产物 */
function workspaceContext(
  s: Pick<ChatState, "artifacts" | "activeArtifactId" | "workspaceState">,
  extra?: SendOptions["workspaceExtra"],
): WorkspaceContext | null {
  const active = (extra?.artifactId && s.artifacts.find((a) => a.id === extra.artifactId)) || activeArtifactOf(s.artifacts, s.activeArtifactId);
  if (!active) return null;
  const st = s.workspaceState[active.id];
  const detail = { ...(st?.detail ?? {}), ...(extra?.detail ?? {}) };
  return { artifact_id: active.id, ...(st?.summary ? { summary: st.summary } : {}), ...(Object.keys(detail).length ? { detail } : {}) };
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
  busySessions: [],
  status: null,
  error: null,
  artifacts: [],
  activeArtifactId: null,
  progress: {},
  workspaceState: {},
  quiet: false,

  async load(sessionId, opts) {
    const seq = ++loadSeq;
    const quiet = !!opts?.quiet;
    const current = get();
    const switching = current.session?.id !== sessionId;
    const currentStream = current.session && streams.get(current.session.id);
    // 已加载的会话保留乐观插入的消息，同时让尚未完成的切换失效
    // 切换尚未完成就切回来时，重新加载并恢复后台流的占位
    if (!switching && (current.streamingId || !currentStream || !detached.has(currentStream))) {
      if (current.quiet !== quiet) set({ quiet });
      return;
    }
    if (switching && (current.session || current.streamingId)) {
      if (opts?.detach && currentStream) detached.add(currentStream);
      else current.stop();
      set({ streamingId: null, status: null, error: null });
    }
    const loadingStream = streams.get(sessionId);
    try {
      // 比赛版多课程包：按会话自己的 pack_id 取课程包（store/learning.ts 按 id 缓存）
      let session = await api.getSession(sessionId);
      if (seq !== loadSeq) return;
      const pack = (await useLearning.getState().getPack(session.pack_id)) ?? (await api.pack(session.pack_id));
      if (seq !== loadSeq) return;
      // 流可能在详情请求期间结束，第一次取到的消息还没有最终回复
      if (loadingStream && streams.get(sessionId) !== loadingStream) {
        session = await api.getSession(sessionId);
        if (seq !== loadSeq) return;
      }
      // 旧会话的 profile_id 不在包里时退回默认 profile
      const profile = pack.profiles.find((p) => p.id === session.profile_id) ?? pack.profiles.find((p) => p.id === pack.default_profile) ?? null;
      const artifacts = session.messages.flatMap((m) => m.artifacts ?? []);
      const stream = streams.get(sessionId);
      const messageId = stream && !stream.signal.aborted ? waitingId(sessionId) : null;
      const messages = withSummaryCard(session.messages, session.lesson);
      const status: WaitingStatus | null = messageId ? {
        text: "小灯还在整理…",
        expected: null,
        stages: [],
        stageIndex: -1,
        startedAt: Date.now(),
        messageId,
      } : null;
      const placeholder: Message | null = messageId
        ? { id: messageId, role: "assistant", content: "", created_at: new Date().toISOString() }
        : null;
      for (const id of session.demo_reviews ?? []) reviewedDemos.add(id);
      set({
        pack,
        profile,
        session,
        lesson: session.lesson ?? null,
        messages: placeholder ? [...messages, placeholder] : messages,
        streamingId: messageId,
        status,
        artifacts,
        activeArtifactId: artifacts.at(-1)?.id ?? null,
        progress: {},
        workspaceState: {},
        error: null,
        quiet,
      });
      // 上课会话在开场阶段还没有用户消息，后端列表里可能查不到——先放进侧边栏
      if (session.topic_id) useSessions.getState().touch(toSummary(session));
      // 空会话：首页带过来的首条消息优先（消费掉 pending），否则让智能体主动开场。
      // pending 必须是给这个会话的，不然是上一次没用掉的残留，丢弃
      if (session.messages.length === 0 && !quiet && !messageId) {
        const p = useSessions.getState().pending;
        const mine = p?.sessionId === sessionId ? p : null;
        if (p) useSessions.getState().setPending(null);
        await get().send(mine ? mine.text : null, mine?.voice ? { voice: true } : undefined);
      }
    } catch (e) {
      if (seq === loadSeq) throw e;
    }
  },

  async reload() {
    const cur = get().session;
    if (!cur || get().streamingId) return;
    const session = await api.getSession(cur.id);
    if (get().session?.id !== cur.id || get().streamingId) return;
    const artifacts = session.messages.flatMap((m) => m.artifacts ?? []);
    set({
      session,
      lesson: session.lesson ?? get().lesson,
      messages: withSummaryCard(session.messages, session.lesson),
      artifacts,
      activeArtifactId: get().activeArtifactId ?? artifacts.at(-1)?.id ?? null,
    });
  },

  async send(text, opts) {
    const { session, streamingId } = get();
    if (!session || streamingId || streams.has(session.id)) return;
    useSpeech.getState().stop();

    const now = new Date().toISOString();
    const pending: Message[] = [];
    if (text !== null) {
      pending.push({ id: `tmp-u-${++tmpCounter}`, role: "user", content: text, voice: !!opts?.voice, created_at: now });
    }
    const assistantId = `tmp-a-${++tmpCounter}`;
    pending.push({ id: assistantId, role: "assistant", content: "", created_at: now });
    // 学生右侧此刻正在看的产物（发出这句话时的快照）
    const workspace = workspaceContext(get(), opts?.workspaceExtra);

    const ctl = new AbortController();
    streams.set(session.id, ctl);
    set((s) => ({
      messages: [...s.messages, ...pending],
      streamingId: assistantId,
      busySessions: [...streams.keys()],
      error: null,
      status: null,
    }));
    /** 这轮流还属于当前会话吗？切走了就不能再往 store 里写 */
    const mine = () => get().session?.id === session.id;
    const patchAssistant = (fn: (m: Message) => Message) =>
      set((s) => (s.session?.id === session.id ? { messages: s.messages.map((m) => (m.id === assistantId ? fn(m) : m)) } : {}));

    try {
      for await (const ev of streamChat(session.id, text, ctl.signal, { voice: opts?.voice, intent: opts?.intent, workspace })) {
        // 后台流继续读到底，切回来也等落库后统一加载
        if (detached.has(ctl)) continue;
        if (!mine() || streams.get(session.id) !== ctl) {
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
            break;
          }
          case "error":
            if (mine()) set({ error: ev.message });
            break;
        }
      }
    } catch (e) {
      if ((e as Error).name !== "AbortError" && !detached.has(ctl) && mine() && streams.get(session.id) === ctl) {
        set({ error: (e as Error).message });
      }
    } finally {
      if (streams.get(session.id) === ctl) {
        streams.delete(session.id);
        const busySessions = [...streams.keys()];
        if (mine() && detached.has(ctl)) {
          set((s) => ({
            busySessions,
            messages: s.messages.filter((m) => m.id !== waitingId(session.id) && m.id !== assistantId),
            streamingId: null,
            status: null,
          }));
          void get().reload().catch(() => {
            if (mine() && !get().streamingId) set({ error: "没取到最新回复，等一下再试" });
          });
        } else {
          set((s) => ({
            busySessions,
            // 失败的等待卡留着，下次发送时清
            ...(mine() && s.streamingId === assistantId
              ? { streamingId: null, status: s.status?.failed ? s.status : null }
              : {}),
          }));
        }
      }
    }
  },

  stop() {
    const session = get().session;
    if (session) streams.get(session.id)?.abort();
  },

  reset() {
    for (const ctl of streams.values()) ctl.abort();
    streams.clear();
    ++loadSeq;
    set({
      session: null,
      messages: [],
      lesson: null,
      streamingId: null,
      busySessions: [],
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

  reportWidgetEvent(artifact, ev, reply) {
    const { session } = get();
    if (!session) return;
    if (ev.event === "quiz_more") {
      // 练习结算页点了"再来一组"：替学生说一句，刚做过的题与错题 id 随工作区一起带给小灯（不单独记学习事件）
      const ids = (v: unknown) => (Array.isArray(v) ? v.filter((x) => typeof x === "string" && x).slice(0, 50).join(", ") : "");
      const done = ids(ev.item_ids);
      const wrong = ids(ev.wrong_item_ids);
      const detail: Record<string, string> = {};
      if (done) detail["刚做过的题"] = done;
      if (wrong) detail["错题"] = wrong;
      void sendWhenIdle(session.id, () =>
        get().send("再来一组练习，避开刚做过的题，多练错题", { workspaceExtra: { artifactId: artifact.id, detail } }),
      );
      return;
    }
    const kind = EVENT_KIND[ev.event];
    if (!kind) return;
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
        payload: {
          widget: ev.widget ?? (ev.event.startsWith("animation_") ? "animation" : undefined),
          artifact_id: artifact.id,
          source_event: ev.event,
          ...payload,
        },
      })
      .then((res) => {
        if (get().session?.id !== session.id) return;
        if (res.lesson) set({ lesson: res.lesson });
        if (kind === "demo_done" || kind === "animation_finished") {
          // 上课会话里演示第一次播完：让小灯接一句点评、引到下一步（等小灯说完当前这句再发，不打断）
          if (session.topic_id && !get().quiet && modalityOf(artifact) === "animation" && !reviewedDemos.has(artifact.id)) {
            reviewedDemos.add(artifact.id);
            void sendWhenIdle(session.id, () =>
              get().send(null, { intent: "demo_review", workspaceExtra: { artifactId: artifact.id, detail: {} } }),
            );
          }
          return;
        }
        if (kind !== "quiz_result") return;
        // 错题再练（retry）：事件照常上报（后端只记事件、不改掌握度），不插"练习完成"行、不触发小结、不回推掌握度
        if (ev.retry === true) return;
        // 把后端算出的真实掌握度回推给练习页，结算环换成真值
        if (res.mastery && reply) reply({ mastery_before: res.mastery.before, mastery_after: res.mastery.after });
        // 练习完成：居中系统行
        const correct = Number(ev.correct ?? 0);
        const total = Number(ev.total ?? 0);
        if (total > 0) {
          const note: Message = { id: `note-${++tmpCounter}`, role: "note", content: noteText(correct, total), created_at: new Date().toISOString() };
          set((s) => ({ messages: [...s.messages, note] }));
        }
        if (!get().quiet && needsSummary(res.lesson)) void sendWhenIdle(session.id, () => get().send(null, { intent: "summary" }));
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
    if (res.total > 0 && res.passed === res.total) {
      const note: Message = {
        id: `note-${++tmpCounter}`,
        role: "note",
        content: codeNoteText(res.passed, res.total),
        created_at: new Date().toISOString(),
      };
      set((s) => ({ messages: [...s.messages, note] }));
      if (!get().quiet && needsSummary(res.lesson)) void sendWhenIdle(session.id, () => get().send(null, { intent: "summary" }));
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
