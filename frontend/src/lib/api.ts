// 与 FastAPI 的契约（对应 backend/app/api/schemas.py 与 v2 实施契约）。所有请求走同源 /api，由 next.config.ts 代理到 8000。
// 上课模式 / 地图 / 登录接口在旧后端上会 404：调用方负责降级（三卡不渲染、账号区显示未登录），这里只如实抛错。

export interface Profile {
  id: string;
  name: string;
  audience?: string;
  /** 开放的模态；不含 "voice" 时界面不出现麦克风与"读给我听" */
  modalities: string[];
  theme: string;
  /** 首页输入框的提示文字（课程包 pack.yaml 的 composer_hint；旧后端没有这个字段） */
  composer_hint?: string;
  /** 上课会话的步骤（课程包 pack.yaml 定义；旧后端没有这个字段） */
  lesson_steps?: LessonStepDef[];
}

export type LessonStepKind = "explain" | "animation" | "codelab" | "game" | "summary";

export interface LessonStepDef {
  id: string;
  label: string;
  kind: LessonStepKind | string;
}

/** 知识点引用：节号 number 由后端给（syllabus 的 number，如 "5.5"） */
export interface TopicRef {
  id: string;
  title: string;
  number: string;
  chapter_index?: number;
  /** 教材章号（syllabus 写死的 number；没有时用 chapter_index） */
  chapter_number?: number;
  chapter_title?: string;
  /** 选学节（syllabus 的 optional） */
  optional?: boolean;
}

export interface LessonSummary {
  before: number;
  after: number;
  mastered: boolean;
  correct: number;
  total: number;
}

/** 本节进度（后端 learner/lesson.py 的 lesson_state；SessionDetail.lesson / SSE lesson 事件 / 学习事件回包共用） */
export interface LessonState {
  topic: TopicRef;
  steps: (LessonStepDef & { state: "done" | "current" | "todo" })[];
  mastery: number;
  mastered: boolean;
  chapter_topics: (TopicRef & { mastery: number; mastered: boolean; current: boolean })[];
  next_topic: TopicRef | null;
  /** 旧字段：数据结构版不再硬锁，前端只用它决定"下一节"按钮是否强调 */
  next_unlocked?: boolean;
  summary: LessonSummary | null;
}

/** 自由提问里"去上这一节"的提示（SSE lesson_hint） */
export interface LessonHint {
  topic: TopicRef;
  mastery: number;
  steps_count: number;
  /** 已有的上课会话 id；没有为 null */
  session_id: string | null;
}

export interface Pack {
  id: string;
  name: string;
  description: string;
  default_profile: string;
  profiles: Profile[];
}

export interface Topic {
  id: string;
  title: string;
  summary: string;
  number?: string;
  optional?: boolean;
}

export interface Chapter {
  id: string;
  title: string;
  topics: Topic[];
  /** 教材页码区间 [起, 止]（印刷页码；后端没有就不显示） */
  book_pages?: [number, number] | number[] | null;
}

export interface Message {
  id: string;
  /** note = 前端本地插入的居中系统行（"练习完成 · 答对 x / y"），后端不会返回 */
  role: "user" | "assistant" | "note";
  content: string;
  artifacts?: Artifact[] | null;
  citations?: Citation[] | null;
  /** 这条消息是不是语音输入（只有 user 消息有意义） */
  voice?: boolean | null;
  created_at: string;
  /** 以下仅前端：挂在这条助手消息末尾的"去上这一节"卡 / 掌握度卡 */
  lessonHint?: LessonHint | null;
  summary?: LessonSummary | null;
}

export interface SessionSummary {
  id: string;
  pack_id: string;
  profile_id: string;
  title: string;
  created_at: string;
  updated_at: string;
  /** 非空 = 上课会话（绑定一个知识点）；旧后端没有这两个字段 */
  topic_id?: string | null;
  topic?: TopicRef | null;
}

export interface SessionDetail extends SessionSummary {
  messages: Message[];
  lesson?: LessonState | null;
}

/** GET /api/sessions 的游标分页结果；next_cursor 为 null 表示没有更多 */
export interface SessionPage {
  items: SessionSummary[];
  next_cursor: string | null;
}

/** 后端 SSE 事件 */
export type ChatEvent =
  | { type: "delta"; text: string }
  | { type: "done"; message_id: string | null; usage?: unknown }
  | { type: "error"; message: string }
  | { type: "artifact"; artifact: Artifact }
  | { type: "citation"; citation: Citation }
  | ({ type: "lesson" } & LessonState)
  | ({ type: "lesson_hint" } & LessonHint)
  | StatusEvent;

/** 生成器工作中的提示。text 为空串表示清除；有 stages 的生成器会陆续发 stage / index / detail。 */
export interface StatusEvent {
  type: "status";
  text: string;
  modality?: string;
  expected_seconds?: number | null;
  stages?: string[];
  /** 工具参数里的产物标题（产物做好之前纸面就能先写上） */
  title?: string;
  stage?: string;
  index?: number;
  detail?: string | null;
  /** 流式生成器（目前只有动画）的真实进度；没有就按时间估算 */
  partial?: StatusPartial;
  failed?: boolean;
}

/** 动画边写边报的进度：已写字符数 / 估计总量 / 正在写哪一段 */
export interface StatusPartial {
  chars: number;
  estimated_total: number;
  /** plan = 还在构思（一个字没出）；layout / style / script = 搭画面 / 上色 / 写动作 */
  phase: string;
  phase_label?: string;
  /** 写作阶段（顺序即步骤条顺序） */
  phases?: { id: string; label: string }[];
  /** 已经动笔的阶段 id */
  seen?: string[];
  /** 最近写完的标题 / 说明条文案 */
  headline?: string;
}

export interface MaterialData {
  format: "pptx" | "docx";
  format_name: string;
  url: string;
  filename: string;
  subtitle?: string;
  pages?: number;
  size_bytes?: number;
  sections: { heading: string; bullets: string[]; notes?: string }[];
}

export interface Artifact {
  id: string;
  kind: "html" | "quiz" | "material" | string;
  title: string;
  html?: string;
  data?: MaterialData | unknown;
  /** brief = 后端生成器写的纯文本产物说明（给模型看；老产物没有） */
  meta?: { generator?: string; topic_id?: string | null; brief?: string } & Record<string, unknown>;
}

/**
 * 工作区产物的实时状态：iframe 运行器每次状态变化时 postMessage `WIDGET_STATE {summary, detail}`。
 * summary 一句话（输入框上方小标签与模型共用）；detail 的键是中文标签、值是字符串，模型按"- 标签：值"读。
 */
export interface WorkspaceState {
  summary?: string;
  detail?: Record<string, string>;
}

/** POST /api/chat 的 workspace 字段：学生右侧正在看的产物 + 它的实时状态（没收到过状态的产物只带 id） */
export interface WorkspaceContext extends WorkspaceState {
  artifact_id: string;
}

/** 对应 backend/app/rag/retriever.py 的 to_citation */
export interface Citation {
  source: string;
  topic_id?: string;
  title?: string;
  heading?: string;
  page?: number | null;
  /** 资料类型：自写讲义 / 教材 / 课件 / 源代码（旧消息里没有） */
  kind?: "notes" | "textbook" | "slides" | "code";
  snippet?: string;
  score?: number;
}

// ---------------------------------------------------------------- 学习地图 / 首页三卡

/** blocked 是旧状态值：数据结构版不硬锁，前端把它当 ready 渲染 + "建议先学"弱提示 */
export type TopicStatus = "mastered" | "current" | "next" | "learning" | "ready" | "blocked";

export interface MapTopic {
  id: string;
  number: string;
  title: string;
  mastery: number;
  attempts: number;
  status: TopicStatus;
  prereq_hint: string | null;
  session_id: string | null;
  last_seen_at: string | null;
  /** 选学节 */
  optional?: boolean;
}

export interface MapChapter {
  id: string;
  index: number;
  title: string;
  progress: number;
  topics: MapTopic[];
  /** 教材页码区间 [起, 止]（印刷页码；后端没有就不显示） */
  book_pages?: [number, number] | number[] | null;
}

export interface MapSuggestion {
  kind: "continue" | "next" | "review" | string;
  topic: TopicRef;
  title: string;
  detail: string;
  session_id: string | null;
}

export interface MapRecent {
  at: string;
  topic: TopicRef | null;
  kind: string;
  label: string;
  detail: string;
}

export interface LearnerMap {
  profile_id: string;
  course_title: string;
  totals: { chapters: number; topics: number; mastered: number; learning: number };
  chapters: MapChapter[];
  suggestions: MapSuggestion[];
  recent: MapRecent[];
}

export interface OverviewCard {
  topic: TopicRef;
  mastery: number;
  session_id: string | null;
  detail: string;
}

export interface Overview {
  mastered: number;
  total: number;
  cards: { continue: OverviewCard | null; next: OverviewCard | null; review: OverviewCard | null };
}

// ---------------------------------------------------------------- 学习报告（GET /api/learner/report，纯规则生成）

export interface ReportTopic {
  id: string;
  number: string;
  title: string;
  /** 本期第一条改过掌握度的事件之前的掌握度（本期没变化 = after） */
  before: number;
  /** 现在的掌握度 */
  after: number;
  /** 本期改过掌握度的次数（练习 / 看完动画 / 编程通过…） */
  attempts: number;
  events: { at: string; kind: string; label: string; detail: string }[];
}

export interface LearnerReport {
  profile: { id: string; name: string };
  course_title: string;
  /** 本机本地日期 YYYY-MM-DD，含首尾 */
  range: { from: string; to: string; days: number };
  /** 用户名；未登录为"本地学习者" */
  student: string;
  totals: { sessions: number; lessons_done: number; quizzes: number; correct: number; total: number; minutes_estimate: number };
  mastered_now: number;
  mastered_gain: number;
  topics_total: number;
  topics: ReportTopic[];
  highlights: string[];
  suggestions: { kind: string; topic: TopicRef | null; text: string }[];
  daily: { date: string; events: number; minutes: number }[];
}

// ---------------------------------------------------------------- 登录

export interface AuthUser {
  id: string;
  username: string;
  /** 姓名（阶段二起后端给；没有就显示用户名） */
  display_name?: string | null;
  /** teacher / student（阶段二起后端给；缺省按学生显示） */
  role?: string | null;
  /** 所在班级（老师用命令行把学生加进班级；没有为 null） */
  class?: { id: string; name: string } | null;
  /** 旧字段，前端不再使用 */
  profile_id?: string | null;
}

// ---------------------------------------------------------------- 作业 / 班级（backend/app/assignments/service.py）

export type AssignmentKind = "preview" | "homework";
/** done 按时完成 / late 截止后完成 / overdue 已过截止未完成 / in_progress 做了一部分 / not_started 没开始 */
export type AssignmentStatus = "done" | "late" | "overdue" | "in_progress" | "not_started";

/** 学生端作业（GET /api/assignments、/api/assignments/for-topic/{topic}） */
export interface StudentAssignment {
  id: string;
  kind: AssignmentKind;
  title: string;
  topic: TopicRef;
  required_steps: (LessonStepDef & { done: boolean })[];
  require_code_pass: boolean;
  min_mastery: number | null;
  note: string;
  /** ISO（UTC，带 Z）；null = 立即开放 / 不设截止 */
  opens_at: string | null;
  due_at: string | null;
  status: AssignmentStatus;
  completed_at: string | null;
  mastery: number;
  session_id: string | null;
}

/** 老师端作业（assignment_out） */
export interface Assignment {
  id: string;
  kind: AssignmentKind;
  title: string;
  topic: TopicRef | null;
  /** null = 发给该老师的全部班级 */
  class: { id: string; name: string } | null;
  required_steps: LessonStepDef[];
  require_code_pass: boolean;
  min_mastery: number | null;
  note: string;
  opens_at: string | null;
  due_at: string | null;
  archived: boolean;
  created_at: string | null;
  updated_at: string | null;
}

export interface AssignmentSummary {
  total: number;
  done: number;
  late: number;
  in_progress: number;
  not_started: number;
  overdue: number;
}

export interface StudentRef {
  id: string;
  username: string;
  display_name: string | null;
}

export interface AssignmentRow {
  student: StudentRef;
  status: AssignmentStatus;
  /** step_id → 是否完成 */
  steps: Record<string, boolean>;
  step_done_at: Record<string, string | null>;
  mastery: number;
  quiz: { correct: number; total: number } | null;
  code: { passed: number; total: number } | null;
  completed_at: string | null;
  last_active_at: string | null;
  session_id: string | null;
}

export interface AssignmentProgress {
  assignment: Assignment;
  summary: AssignmentSummary;
  rows: AssignmentRow[];
}

export interface ClassInfo {
  id: string;
  name: string;
  pack_id: string;
  created_at: string | null;
  student_count: number;
}

export interface StudentRow extends StudentRef {
  created_at: string | null;
  /** 已掌握节数 */
  mastered: number;
  last_active_at: string | null;
}

export interface ClassMastery {
  class: { id: string; name: string } | null;
  topics: TopicRef[];
  students: { student: StudentRef; mastery: Record<string, number | null>; mastered: number; last_active_at: string | null }[];
  topic_avg: Record<string, number | null>;
}

/** GET /api/teacher/syllabus：布置作业页的章节树（每节可选的步骤）+ 默认步骤 */
export interface TeacherSyllabus {
  steps: LessonStepDef[];
  default_steps: Record<AssignmentKind, string[]>;
  chapters: {
    id: string;
    number: number;
    title: string;
    topics: { id: string; number: string; title: string; optional: boolean; steps: LessonStepDef[] }[];
  }[];
}

export interface AssignmentCreateBody {
  class_id?: string | null;
  kind: AssignmentKind;
  topic_ids: string[];
  title?: string | null;
  required_steps?: string[] | null;
  require_code_pass?: boolean;
  min_mastery?: number | null;
  note?: string;
  opens_at?: string | null;
  due_at?: string | null;
}

export type AssignmentPatchBody = Partial<Omit<AssignmentCreateBody, "topic_ids">> & { archived?: boolean };

async function json<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail ?? body);
    } catch {
      /* 非 JSON 错误体 */
    }
    throw new Error(`${res.status} ${detail}`);
  }
  return res.json() as Promise<T>;
}

/** 请求失败时从错误信息里取回 HTTP 状态码（json() 抛出的是 "404 Not Found" 这种格式） */
export function httpStatus(e: unknown): number | null {
  const m = /^(\d{3}) /.exec((e as Error)?.message ?? "");
  return m ? Number(m[1]) : null;
}

/** 去掉 "409 " 这样的状态码前缀，给界面显示 */
export function errorText(e: unknown): string {
  return ((e as Error)?.message ?? String(e)).replace(/^\d{3} /, "");
}

export interface Mastery {
  title?: string;
  topic_id: string;
  profile_id: string;
  score: number;
  attempts: number;
  updated_at: string;
}

/** 工作区 iframe 里的产物通过 postMessage 上报的事件（codelab / quiz 运行器与演示 HTML 约定；topicId 缺失时用 artifact.meta.topic_id） */
export interface WidgetEvent {
  type: "WIDGET_EVENT";
  /** 动画是模型写的 HTML，不带 widget 字段 */
  widget?: "codelab" | "quiz" | string;
  event: string;
  topicId?: string | null;
  [k: string]: unknown;
}

/** GET /api/speech/status */
export interface SpeechStatus {
  ready: boolean;
  /** 预加载线程已启动、还没完成、也没失败 */
  loading?: boolean;
  error: string | null;
  /** auto 且模型还没开始加载时为 null（后端不为查设备去导入 torch） */
  device: string | null;
  tts_engine: "openai" | "browser" | string;
  tts_fallback_seconds: number;
}

/** C 运行器的结果状态（backend/app/coderun/runner.py） */
export type CodeStatus =
  | "ok"
  | "compile_error"
  | "runtime_error"
  | "timeout"
  | "memory_limit"
  | "output_limit"
  | "rejected"
  | "busy"
  | "unavailable";

/** POST /api/code/run 的回包：编译 + 运行一次（自定义 stdin） */
export interface RunResult {
  status: CodeStatus | string;
  exit_code: number | null;
  stdout: string;
  stderr: string;
  time_ms: number;
  truncated: boolean;
  /** 中文说明（段错误 / 超时 / 编译出错摘要…） */
  message: string;
  compile_output: string;
  compile_ms: number;
  /** 编译错误所在行号（学生代码的行号，从 1 起） */
  error_lines: number[];
}

/** 判题的单个用例；隐藏用例不带 stdin / expected / got */
export interface CaseResult {
  name: string;
  ok: boolean;
  status: CodeStatus | string;
  time_ms: number;
  hidden: boolean;
  message: string;
  stdin?: string | null;
  expected?: string | null;
  got?: string | null;
}

/** POST /api/code/submit 的回包：跑全部用例；编译通过才记 code_result 学习事件（event_id / mastery） */
export interface JudgeResult {
  passed: number;
  total: number;
  cases: CaseResult[];
  compile_output: string;
  /** ok = 编译通过、已逐个判；其余为编译出错 / 被拒 / 排队超时 / 编译器不可用 */
  status: CodeStatus | string;
  message: string;
  error_lines: number[];
  event_id?: string;
  mastery?: { topic_id: string; before: number; after: number } | null;
  lesson?: LessonState | null;
}

const JSON_HEADERS = { "Content-Type": "application/json" };
const q = (profileId: string) => `profile_id=${encodeURIComponent(profileId)}`;

export const api = {
  pack: () => fetch("/api/pack").then(json<Pack>),
  syllabus: (profileId: string) => fetch(`/api/pack/syllabus/${profileId}`).then(json<Chapter[]>),
  /** 按 updated_at 倒序分页；只含发过用户消息的会话 */
  listSessions: async (opts?: { cursor?: string | null; limit?: number }): Promise<SessionPage> => {
    const p = new URLSearchParams({ limit: String(opts?.limit ?? 30) });
    if (opts?.cursor) p.set("cursor", opts.cursor);
    const data = await fetch(`/api/sessions?${p}`).then(json<SessionPage | SessionSummary[]>);
    // 过渡期兼容：旧后端 / 旧 mock 直接返回数组，后端上线后可删
    return Array.isArray(data) ? { items: data, next_cursor: null } : data;
  },
  getSession: (id: string) => fetch(`/api/sessions/${id}`).then(json<SessionDetail>),
  renameSession: (id: string, title: string) =>
    fetch(`/api/sessions/${id}`, { method: "PATCH", headers: JSON_HEADERS, body: JSON.stringify({ title }) }).then(json<SessionSummary>),
  /** 带 topic_id = 上课会话：同一知识点只有一个，已存在就直接返回它（幂等） */
  createSession: (body: { profile_id: string; topic_id?: string | null }) =>
    fetch("/api/sessions", {
      method: "POST",
      headers: JSON_HEADERS,
      body: JSON.stringify({ profile_id: body.profile_id, topic_id: body.topic_id ?? null }),
    }).then(json<SessionSummary>),
  deleteSession: (id: string) => fetch(`/api/sessions/${id}`, { method: "DELETE" }).then(json<{ ok: boolean }>),
  /** 写一条学习事件；上课会话里回包带 lesson（本节进度可能推进了） */
  postLearnerEvent: (body: { session_id: string; kind: string; topic_id?: string | null; payload?: unknown }) =>
    fetch("/api/learner/events", { method: "POST", headers: JSON_HEADERS, body: JSON.stringify(body) }).then(
      json<{ ok: boolean; mastery?: { topic_id: string; before: number; after: number } | null; lesson?: LessonState | null }>,
    ),
  /** 学习地图（接口未就绪时抛 404，由页面降级） */
  getLessonMap: (profileId: string) => fetch(`/api/learner/map?${q(profileId)}`).then(json<LearnerMap>),
  /** 首页三卡 + 侧边栏"已掌握 / 总节数" */
  getOverview: (profileId: string) => fetch(`/api/learner/overview?${q(profileId)}`).then(json<Overview>),
  /** 一页学习报告：最近 days 天（7 / 30） */
  getReport: (profileId: string, days = 7) => fetch(`/api/learner/report?${q(profileId)}&days=${days}`).then(json<LearnerReport>),
  speechStatus: () => fetch("/api/speech/status").then(json<SpeechStatus>),
  /** 录音 → 文字（本地 funasr） */
  asr: (file: File) => {
    const fd = new FormData();
    fd.append("file", file, file.name);
    return fetch("/api/speech/asr", { method: "POST", body: fd }).then(json<{ text: string; duration: number; language: string | null }>);
  },
  /** 开始朗读：返回 mp3 URL（缓存命中是静态文件，否则是边合成边发的流） */
  tts: (text: string, profileId?: string) =>
    fetch("/api/speech/tts", {
      method: "POST",
      headers: JSON_HEADERS,
      body: JSON.stringify({ text, profile_id: profileId ?? null }),
    }).then(json<{ url: string; cached: boolean; chars: number; segments: number }>),
  /** 不传 profileId 返回全部记录（每条带 profile_id） */
  mastery: (profileId?: string) => fetch(`/api/learner/mastery${profileId ? `?${q(profileId)}` : ""}`).then(json<Mastery[]>),
  resetMastery: (profileId?: string) =>
    fetch(`/api/learner/mastery${profileId ? `?${q(profileId)}` : ""}`, { method: "DELETE" }).then(json<{ ok: boolean; deleted: number }>),

  // C / C++ / Python 编程沙盒：工作区 iframe 发 CODE_RUN / CODE_SUBMIT，由 workspace-panel 代发（iframe 没有同源，带不上 Cookie）
  code: {
    run: (body: { code: string; lang: "c" | "cpp" | "py"; stdin: string }) =>
      fetch("/api/code/run", { method: "POST", headers: JSON_HEADERS, body: JSON.stringify(body) }).then(json<RunResult>),
    submit: (body: { session_id: string; artifact_id: string; code: string; lang?: "c" | "cpp" | "py" | null }) =>
      fetch("/api/code/submit", { method: "POST", headers: JSON_HEADERS, body: JSON.stringify(body) }).then(json<JudgeResult>),
  },

  // 学生端作业（必须登录，未登录 401）
  assignments: {
    list: () => fetch("/api/assignments").then(json<StudentAssignment[]>),
    /** 该节相关的未完成作业（上课顶栏的作业胶囊） */
    forTopic: (topicId: string) => fetch(`/api/assignments/for-topic/${encodeURIComponent(topicId)}`).then(json<StudentAssignment[]>),
  },

  // 老师端（未登录 401，非老师 403）
  teacher: {
    syllabus: () => fetch("/api/teacher/syllabus").then(json<TeacherSyllabus>),
    classes: {
      list: () => fetch("/api/teacher/classes").then(json<ClassInfo[]>),
      create: (name: string) =>
        fetch("/api/teacher/classes", { method: "POST", headers: JSON_HEADERS, body: JSON.stringify({ name }) }).then(json<ClassInfo>),
      students: (classId: string) => fetch(`/api/teacher/classes/${classId}/students`).then(json<StudentRow[]>),
      /** chapter = 章 id（ch5）或章号；不传 = 全书 */
      mastery: (classId: string, chapter?: string | null) =>
        fetch(`/api/teacher/classes/${classId}/mastery${chapter ? `?chapter=${encodeURIComponent(chapter)}` : ""}`).then(json<ClassMastery>),
    },
    assignments: {
      list: (opts?: { classId?: string | null; includeArchived?: boolean }) => {
        const p = new URLSearchParams();
        if (opts?.classId) p.set("class_id", opts.classId);
        if (opts?.includeArchived) p.set("include_archived", "true");
        return fetch(`/api/teacher/assignments${p.size ? `?${p}` : ""}`).then(json<(Assignment & { summary: AssignmentSummary })[]>);
      },
      create: (body: AssignmentCreateBody) =>
        fetch("/api/teacher/assignments", { method: "POST", headers: JSON_HEADERS, body: JSON.stringify(body) }).then(
          json<{ assignments: Assignment[] }>,
        ),
      get: (id: string) => fetch(`/api/teacher/assignments/${id}`).then(json<Assignment>),
      patch: (id: string, body: AssignmentPatchBody) =>
        fetch(`/api/teacher/assignments/${id}`, { method: "PATCH", headers: JSON_HEADERS, body: JSON.stringify(body) }).then(json<Assignment>),
      archive: (id: string) => fetch(`/api/teacher/assignments/${id}/archive`, { method: "POST" }).then(json<Assignment>),
      progress: (id: string) => fetch(`/api/teacher/assignments/${id}/progress`).then(json<AssignmentProgress>),
      /** 同源下载地址（rewrites 代理，带 Cookie）：<a href download> 直接用 */
      csvUrl: (id: string) => `/api/teacher/assignments/${id}/progress.csv`,
    },
    studentReport: (userId: string, days = 7) => fetch(`/api/teacher/students/${userId}/report?days=${days}`).then(json<LearnerReport>),
  },

  // 登录：cookie wm_session 由后端设置（HttpOnly），同源 fetch 默认带 cookie
  auth: {
    me: () => fetch("/api/auth/me").then(json<{ user: AuthUser | null }>),
    login: (username: string, password: string) =>
      fetch("/api/auth/login", { method: "POST", headers: JSON_HEADERS, body: JSON.stringify({ username, password }) }).then(
        json<{ user: AuthUser }>,
      ),
    register: (username: string, password: string) =>
      fetch("/api/auth/register", { method: "POST", headers: JSON_HEADERS, body: JSON.stringify({ username, password }) }).then(
        json<{ user: AuthUser }>,
      ),
    logout: () => fetch("/api/auth/logout", { method: "POST" }).then(json<{ ok: boolean }>),
  },
};

/**
 * 发一条消息（text 为 null：普通会话 = 让智能体主动开场；intent="summary" = 上课小结），逐个 yield 后端 SSE 事件。
 * 后端格式固定为 `data: {json}\n\n`，用 fetch + ReadableStream 手工解析，不用 EventSource（它不支持 POST）。
 */
export async function* streamChat(
  sessionId: string,
  text: string | null,
  signal?: AbortSignal,
  opts?: { voice?: boolean; intent?: "chat" | "summary"; workspace?: WorkspaceContext | null },
): AsyncGenerator<ChatEvent> {
  const res = await fetch("/api/chat", {
    method: "POST",
    headers: JSON_HEADERS,
    body: JSON.stringify({
      session_id: sessionId,
      text,
      voice: !!opts?.voice,
      intent: opts?.intent ?? "chat",
      ...(opts?.workspace ? { workspace: opts.workspace } : {}),
    }),
    signal,
  });
  if (!res.ok || !res.body) {
    let detail = res.statusText;
    try {
      detail = (await res.json()).detail ?? detail;
    } catch {
      /* ignore */
    }
    throw new Error(`${res.status} ${detail}`);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buf = "";
  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += decoder.decode(value, { stream: true });
    // 事件之间以空行分隔
    let idx: number;
    while ((idx = buf.indexOf("\n\n")) >= 0) {
      const chunk = buf.slice(0, idx);
      buf = buf.slice(idx + 2);
      for (const line of chunk.split("\n")) {
        if (!line.startsWith("data:")) continue;
        const payload = line.slice(5).trim();
        if (!payload) continue;
        yield JSON.parse(payload) as ChatEvent;
      }
    }
  }
}
