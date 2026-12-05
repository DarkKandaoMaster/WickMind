// 与 FastAPI 的契约（对应 backend/app/api/schemas.py 与 v2 实施契约）。所有请求走同源 /api，由 next.config.ts 代理到 8000。
// 阶段三起强制登录：除 /api/auth/*、/api/pack 等少数接口外，未登录一律 401 → 统一跳登录页（见下方 http()）。
// 其它错误（404 旧接口 …）这里只如实抛错，由调用方降级。
// 比赛版（多课程包 / 多学段 / 多教材，施工说明 §5）：课程包与学习记录接口都带 pack_id + profile_id（必要时 textbook_id）。
// 调用方不传时取 setApiContext() 设的当前学习上下文（store/learning.ts 维护），这样没改过的页面也自动带上。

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
  /** 会话输入框默认"按住说话"（小学低年级） */
  voice_first?: boolean;
  /** 首页示例问句（课程包 pack.yaml 的 examples；后端不一定返回） */
  examples?: string[];
  /** 游戏版画风（k12-ai p1/p2 = kid，p3/p4 = teen；缺省 = 不用场景形态，例如大学） */
  scene_style?: "kid" | "teen" | null;
}

export type LessonStepKind = "explain" | "animation" | "storybook" | "codelab" | "game" | "summary";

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
  prerequisites?: string[];
  /** 哪些学段（profile id）学它；空 / 没有 = 全部（syllabus 已按当前 profile 裁剪过，这里只做展示） */
  profiles?: string[];
  /** 各学段讲到什么程度的标签，如 {p2: "体验", p3: "原理"}；只用于展示 */
  depth?: Record<string, string>;
  /** 预制学习资料（节页"资料"分段先列它，再列"让小灯生成"） */
  resources?: TopicResource[];
}

/** 知识点的预制学习资料（syllabus 的 resources[]） */
export interface TopicResource {
  kind: "video" | "pdf" | "html" | "link" | "pptx" | string;
  title: string;
  url: string;
  note?: string | null;
}

export interface Chapter {
  id: string;
  index?: number;
  /** 教材章号 */
  number?: number | null;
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
  /** 消息来源："realtime" = 和小灯实时语音通话里的转写；空 = 文字对话 */
  source?: string | null;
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
  /** 从哪本教材哪一课进来的（只做面包屑；后端没有时缺省） */
  textbook_id?: string | null;
  lesson_id?: string | null;
}

export interface SessionDetail extends SessionSummary {
  messages: Message[];
  lesson?: LessonState | null;
  /** 已经自动点评过的演示产物 id（intent=demo_review；前端据此不再发起） */
  demo_reviews?: string[];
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

/** 游戏版小游戏（meta.modality = "play"）产物的 data：voice_lines = {台词原文（去首尾空白）: 预合成配音 URL}，
 *  只收课程包里真有 mp3 的台词；朗读桥（lib/narration.ts）收到 NARRATE 时先查它 */
export interface PlayData {
  voice_lines?: Record<string, string>;
}

export interface Artifact {
  id: string;
  kind: "html" | "quiz" | "material" | string;
  title: string;
  html?: string;
  data?: MaterialData | PlayData | unknown;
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

/** POST /api/chat 的 workspace 字段：学生在节页主栏正在看的产物 + 它的实时状态（没收到过状态的产物只带 id） */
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
  /** 教材出处（会话带 textbook_id 时由后端追加，kind = "textbook"）：如 "浙教版 选必4" */
  textbook?: string;
  /** 教材出处的课："2.4 决策树" */
  lesson?: string;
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
  /** 学生姓名（没有姓名时为用户名） */
  student: string;
  totals: { sessions: number; lessons_done: number; quizzes: number; correct: number; total: number; minutes_estimate: number };
  mastered_now: number;
  mastered_gain: number;
  topics_total: number;
  topics: ReportTopic[];
  highlights: string[];
  suggestions: { kind: string; topic: TopicRef | null; text: string }[];
  daily: { date: string; events: number; minutes: number }[];
  /** 兴趣偏好（同 LearnerGraph.interests） */
  interests?: LearnerInterests;
  /** 近 30 天（含今天）每天的学习次数，画日历热力 */
  calendar?: { date: string; count: number }[];
}

// ---------------------------------------------------------------- 学段与教材（GET /api/catalog，免登录）

/** 选择面板与胶囊用的教材摘要（catalog.stages[].textbooks[]） */
export interface CatalogTextbook {
  id: string;
  /** 版本短名：浙教版 / 人教版 …；义务教育指南是"教学指南" */
  short: string;
  series: string;
  publisher: string;
  /** 册：选择性必修 4 / 五年级 … */
  volume: string;
  title: string;
  grades: number[];
  /** 单元数 / 课数 / 已映射到知识点的课数 */
  units: number;
  lessons: number;
  mapped_lessons: number;
  /** 字封面底色（契约外的可选字段；只认 token 名，其余一律墨色） */
  cover_color?: string | null;
}

export interface CatalogStage {
  /** packs/catalog.yaml 的 stages[].id */
  id: string;
  name: string;
  grades: string;
  pack: string;
  profile: string;
  textbooks: CatalogTextbook[];
}

export interface Catalog {
  stages: CatalogStage[];
  default: { stage: string; textbook: string };
}

/** 教材目录（GET /api/pack/{pack_id}/textbooks/{textbook_id}）：册 → 单元 → 课 → 知识点 */
export interface TextbookSection {
  number: string;
  title: string;
  page?: number | null;
}

export interface TextbookLesson {
  id: string;
  number: string;
  title: string;
  /** 印刷页码（起） */
  page?: number | null;
  pages?: [number, number] | number[] | null;
  /** 映射到的知识点（已按本学段过滤）；空 = 暂未收录 */
  topics: { id: string; title: string }[];
  mapped: boolean;
  sections?: TextbookSection[] | null;
  /** 只有 /api/learner/textbook 带：所含知识点平均掌握度与状态 */
  mastery?: number;
  status?: LessonStatus;
  /** 游戏版（/api/learner/textbook）：本课星星 0～3、是否过关（core 活动全完成）、core 完成数 */
  stars?: number;
  passed?: boolean;
  core_done?: number;
  core_total?: number;
}

export type LessonStatus = "new" | "learning" | "mastered" | "unmapped";

export interface TextbookUnit {
  id: string;
  number: string;
  title: string;
  page?: number | null;
  lessons: TextbookLesson[];
  /** 只有 /api/learner/textbook 可能带（没有就由前端按课平均） */
  mastery?: number;
  /** 游戏版：单元星星合计 / 上限（= 3 × 有活动的课数） */
  stars?: number;
  stars_max?: number;
}

export interface Textbook {
  id: string;
  stage?: string;
  series: string;
  publisher: string;
  short: string;
  volume: string;
  title: string;
  grades?: number[];
  cover_color?: string | null;
  units: TextbookUnit[];
}

/** GET /api/learner/textbook：教材目录 + 每课掌握度 / 状态（形状同 Textbook，课多 mastery / status） */
export type LearnerTextbook = Textbook;
/** /api/learner/textbook 的原始形状（册信息嵌在 textbook 里） */
interface LearnerTextbookRaw {
  textbook: Omit<Textbook, "units">;
  units: TextbookUnit[];
}

/** GET /api/learner/graph：知识图谱 */
export interface GraphNode {
  id: string;
  title: string;
  module: string;
  module_title: string;
  mastery: number;
  /** new / learning / mastered …（与 LessonStatus 同口径） */
  status: string;
  /** 是否出现在当前教材里 */
  in_textbook: boolean;
  /** 本学段的深度标签（depth[profile]） */
  depth?: string | null;
  /** 拓扑分层（0 起，左到右） */
  layer: number;
  /** 本学段裁剪后的编号，如 "2.3" */
  number?: string;
  /** 选学 */
  optional?: boolean;
}

/** 兴趣偏好：最常问的知识点 / 最常点名的学习方式（按次数降序） */
export interface LearnerInterests {
  topics: { id: string; title: string; count: number }[];
  modalities: { id: string; label: string; count: number }[];
}

export interface LearnerGraph {
  nodes: GraphNode[];
  edges: { from: string; to: string }[];
  /** 推荐学习路径（知识点 id 顺序） */
  path: string[];
  /** 推荐理由：topic_id → 一句话 */
  reasons: Record<string, string>;
  /** 兴趣偏好：最常问的知识点 / 最常用的学习方式 */
  interests: LearnerInterests;
}

/** GET /api/learner/achievements */
export interface Badge {
  id: string;
  title: string;
  desc: string;
  earned: boolean;
  earned_at?: string | null;
  /** 可计数的徽章（连续天数 / 掌握数 / 学习方式数）给进度；其余 null */
  progress?: { current: number; target: number } | null;
}

/** GET /api/learner/stickers：每课一张贴纸（只列有专属场景且写了 sticker 的课） */
export interface LessonSticker {
  id: string;
  title: string;
  lesson_id: string;
  lesson_number: string;
  lesson_title: string;
  unit_id: string;
  unit_number?: string;
  unit_title?: string;
  earned: boolean;
  earned_at: string | null;
  stars: number;
}

export interface LearnerStickers {
  textbook_id: string;
  earned: number;
  total: number;
  stickers: LessonSticker[];
}

export interface LearnerAchievements {
  streak_days: number;
  stars_total: number;
  quizzes_done: number;
  badges: Badge[];
  recent_badge?: Badge | null;
}

/** GET /api/learner/recommend */
export interface RecommendItem {
  topic_id: string;
  title: string;
  reason: string;
}

export interface LearnerRecommend {
  next: RecommendItem[];
  review: RecommendItem[];
  resources: { topic_id: string; kind: string; title: string; url: string; reason: string }[];
}

// ---------------------------------------------------------------- 登录（比赛版：不要邀请码；账号带学段 / 课程包 / 教材）

export interface AuthUser {
  id: string;
  username: string;
  /** 姓名（没有就显示用户名） */
  display_name?: string | null;
  /** 学段 id（packs/catalog.yaml 的 stages[].id；没选过为 null） */
  stage_id?: string | null;
  /** 学段对应的课程包与 profile（后端按 catalog 推出） */
  pack_id?: string | null;
  profile_id?: string | null;
  /** 当前教材 id（textbooks/<id>.yaml） */
  textbook_id?: string | null;
}

/** POST /api/auth/register：用户名 / 密码 / 姓名必填，学段与教材可选（不填由后端取 catalog 默认） */
export interface RegisterBody {
  username: string;
  password: string;
  display_name: string;
  stage_id?: string | null;
  textbook_id?: string | null;
}

/** PATCH /api/auth/me：后端按 catalog 推出 pack / profile 一起写（不要发 profile_id） */
export interface UpdateMeBody {
  display_name?: string;
  stage_id?: string;
  textbook_id?: string;
}

/** 讲义要点（GET /api/pack/topics/{topic_id}/notes：课程包 docs/<topic>.md 原文；后端没有这个接口时页面退回本节摘要） */
export interface TopicNotes {
  topic_id: string;
  markdown: string;
}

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
  /** 这次新得的徽章（可能为空） */
  new_badges?: Badge[];
}

const JSON_HEADERS = { "Content-Type": "application/json" };

// ---------------------------------------------------------------- 401 统一处理（阶段三强制登录）
// 所有接口（下面 api.* 与 streamChat）都经 http() 发出：回 401 = 没登录或登录失效 →
// 调 onUnauthorized 钩子（store/auth.ts 注册：清登录态）并整页跳到 /login?next=<当前路径>。
// 例外：/api/auth/me（401 就是"未登录"，由 store 自己处理）与 login / register（401 / 403 是表单错误）。

const AUTH_EXEMPT = new Set(["/api/auth/me", "/api/auth/login", "/api/auth/register", "/api/auth/demo"]);
const AUTH_PAGES = new Set(["/login", "/register"]);

let unauthorizedHook: (() => void) | null = null;
let redirecting = false;

/** store/auth.ts 在模块加载时注册：清掉登录态（避免 api.ts 反向依赖 store） */
export function setUnauthorizedHook(fn: (() => void) | null) {
  unauthorizedHook = fn;
}

/** 整页跳登录页并带上当前路径；已经在登录 / 注册页就不跳（防循环） */
export function redirectToLogin() {
  if (typeof window === "undefined") return;
  const { pathname, search } = window.location;
  if (AUTH_PAGES.has(pathname) || redirecting) return;
  redirecting = true;
  window.location.assign(`/login?next=${encodeURIComponent(pathname + search)}`);
}

/** 登录后回跳的地址：只接受站内相对路径（以单个 / 开头），登录 / 注册页本身不算；否则回首页 */
export function safeNext(next: string | null | undefined): string {
  if (!next || !next.startsWith("/") || next.startsWith("//") || next.startsWith("/\\")) return "/";
  const path = next.split(/[?#]/, 1)[0];
  return AUTH_PAGES.has(path) ? "/" : next;
}

function onUnauthorized(url: string) {
  const path = url.split("?", 1)[0];
  if (AUTH_EXEMPT.has(path)) return;
  unauthorizedHook?.();
  redirectToLogin();
}

/** 统一 fetch：同源 /api/*（默认带 Cookie），遇 401 走上面的钩子；响应原样返回给调用方 */
async function http(url: string, init?: RequestInit): Promise<Response> {
  const res = await fetch(url, init);
  if (res.status === 401) onUnauthorized(url);
  return res;
}
// ---------------------------------------------------------------- 当前学习上下文（store/learning.ts 设置）

export interface ApiContext {
  packId: string | null;
  profileId: string | null;
  textbookId: string | null;
}

let ctx: ApiContext = { packId: null, profileId: null, textbookId: null };

/** store/learning.ts 每次学段 / 教材变了就调一次；api.* 没传 pack / profile / textbook 时用它 */
export function setApiContext(next: ApiContext) {
  ctx = { ...next };
}

/** 拼查询串：值为空的键不写 */
function qs(params: Record<string, string | number | null | undefined>): string {
  const parts = Object.entries(params)
    .filter(([, v]) => v !== null && v !== undefined && v !== "")
    .map(([k, v]) => `${k}=${encodeURIComponent(String(v))}`);
  return parts.length ? `?${parts.join("&")}` : "";
}

/** 学习接口的 pack / profile / textbook 选择：显式传入优先，其次当前上下文 */
export interface LearnerScope {
  packId?: string | null;
  profileId?: string | null;
  textbookId?: string | null;
}

const scope = (o?: LearnerScope, withTextbook = false) => ({
  pack_id: o?.packId ?? ctx.packId,
  profile_id: o?.profileId ?? ctx.profileId,
  ...(withTextbook ? { textbook_id: o?.textbookId ?? ctx.textbookId } : {}),
});

/** POST /api/sessions 的 body */
export interface SessionCreateBody {
  topic_id?: string | null;
  pack_id?: string | null;
  profile_id?: string | null;
  textbook_id?: string | null;
  lesson_id?: string | null;
}

export const api = {
  /** 学段与教材总表（免登录；选择面板 / 注册页 / 演示账号按钮共用） */
  catalog: () => http("/api/catalog").then(json<Catalog>),
  /** 课程包与它的 profiles（免登录）；packId 缺省 = 当前上下文，再缺省 = 后端 default_pack */
  pack: (packId?: string | null) => http(`/api/pack${qs({ pack_id: packId ?? ctx.packId })}`).then(json<Pack>),
  /** 知识点树（已按 profile 裁剪；节带 profiles / depth / resources / optional） */
  syllabus: (profileId?: string | null, packId?: string | null) => {
    const pid = profileId ?? ctx.profileId ?? "";
    return http(`/api/pack/syllabus/${encodeURIComponent(pid)}${qs({ pack_id: packId ?? ctx.packId })}`).then(json<Chapter[]>);
  },
  /** 教材目录（免登录）：册 → 单元 → 课 → topics[] */
  textbook: (packId: string, textbookId: string) =>
    http(`/api/pack/${encodeURIComponent(packId)}/textbooks/${encodeURIComponent(textbookId)}`).then(json<Textbook>),
  /** 本节讲义要点（markdown，按学段小节过滤）；接口没有时抛 404，由页面退回 summary */
  notes: (topicId: string, o?: LearnerScope) =>
    http(`/api/pack/topics/${encodeURIComponent(topicId)}/notes${qs(scope(o))}`).then(json<TopicNotes>),
  getSession: (id: string) => http(`/api/sessions/${id}`).then(json<SessionDetail>),
  /**
   * 会话列表（新到旧，游标分页）。kind = "free" 只要自由提问会话；profile_id 传了才按学段过滤；
   * pack_id 缺省 = 当前上下文。自由会话要有真实用户消息（含通话转写）才在列表里。
   */
  listSessions: (o?: { kind?: "free"; pack_id?: string | null; profile_id?: string | null; limit?: number; cursor?: string | null }) =>
    http(
      `/api/sessions${qs({
        pack_id: o?.pack_id ?? ctx.packId,
        profile_id: o?.profile_id,
        kind: o?.kind,
        limit: o?.limit,
        cursor: o?.cursor,
      })}`,
    ).then(json<{ items: SessionSummary[]; next_cursor: string | null }>),
  /**
   * 带 topic_id = 上课会话：按 (user, pack, profile, topic) 幂等，已存在就直接返回它；
   * textbook_id / lesson_id 只做面包屑。没传的 pack / profile / textbook 取当前上下文。
   */
  createSession: (body: SessionCreateBody) =>
    http("/api/sessions", {
      method: "POST",
      headers: JSON_HEADERS,
      body: JSON.stringify({
        topic_id: body.topic_id ?? null,
        pack_id: body.pack_id ?? ctx.packId,
        profile_id: body.profile_id ?? ctx.profileId,
        textbook_id: body.textbook_id ?? ctx.textbookId,
        lesson_id: body.lesson_id ?? null,
      }),
    }).then(json<SessionSummary>),
  /** 写一条学习事件；上课会话里回包带 lesson（本节进度可能推进了） */
  postLearnerEvent: (body: { session_id: string; kind: string; topic_id?: string | null; payload?: unknown }) =>
    http("/api/learner/events", { method: "POST", headers: JSON_HEADERS, body: JSON.stringify(body) }).then(
      json<{
        ok: boolean;
        mastery?: { topic_id: string; before: number; after: number } | null;
        lesson?: LessonState | null;
        /** 这次新得的徽章（可能为空） */
        new_badges?: Badge[];
      }>,
    ),
  /** 学习地图（接口未就绪时抛 404，由页面降级） */
  getLessonMap: (profileId?: string | null, packId?: string | null) =>
    http(`/api/learner/map${qs(scope({ profileId, packId }))}`).then(json<LearnerMap>),
  /** 一页学习报告：最近 days 天（7 / 30） */
  getReport: (profileId?: string | null, days = 7, packId?: string | null) =>
    http(`/api/learner/report${qs({ ...scope({ profileId, packId }), days })}`).then(json<LearnerReport>),
  /** 当前教材目录 + 每课掌握度 / 状态 */
  learnerTextbook: (o?: LearnerScope) =>
    http(`/api/learner/textbook${qs(scope(o, true))}`)
      .then(json<LearnerTextbook | LearnerTextbookRaw>)
      // 后端返回 {textbook: {册信息}, units, totals}：摊平成与 Textbook 同形
      .then((r): LearnerTextbook => ("textbook" in r && r.textbook ? { ...r.textbook, units: r.units } : (r as LearnerTextbook))),
  /** 知识图谱（带 textbook_id 时节点标 in_textbook） */
  graph: (o?: LearnerScope) => http(`/api/learner/graph${qs(scope(o, true))}`).then(json<LearnerGraph>),
  /** 连续学习天数 / 星星 / 徽章 */
  achievements: (o?: LearnerScope) => http(`/api/learner/achievements${qs(scope(o))}`).then(json<LearnerAchievements>),
  /** 贴纸册：本册每课一张，过关即得 */
  stickers: (o?: LearnerScope) => http(`/api/learner/stickers${qs(scope(o, true))}`).then(json<LearnerStickers>),
  /** 推荐下一课 / 该复习 / 资料 */
  recommend: (o?: LearnerScope) => http(`/api/learner/recommend${qs(scope(o, true))}`).then(json<LearnerRecommend>),
  speechStatus: () => http("/api/speech/status").then(json<SpeechStatus>),
  /** 录音 → 文字（本地 funasr） */
  asr: (file: File) => {
    const fd = new FormData();
    fd.append("file", file, file.name);
    return http("/api/speech/asr", { method: "POST", body: fd }).then(json<{ text: string; duration: number; language: string | null }>);
  },
  /** 开始朗读：返回 mp3 URL（缓存命中是静态文件，否则是边合成边发的流） */
  tts: (text: string, profileId?: string) =>
    http("/api/speech/tts", {
      method: "POST",
      headers: JSON_HEADERS,
      body: JSON.stringify({ text, profile_id: profileId ?? null }),
    }).then(json<{ url: string; cached: boolean; chars: number; segments: number }>),

  // C / C++ / Python 编程沙盒：工作区 iframe 发 CODE_RUN / CODE_SUBMIT，由 artifact-frame 经 code-bridge 代发（iframe 没有同源，带不上 Cookie）
  code: {
    run: (body: { code: string; lang: "c" | "cpp" | "py"; stdin: string }) =>
      http("/api/code/run", { method: "POST", headers: JSON_HEADERS, body: JSON.stringify(body) }).then(json<RunResult>),
    submit: (body: { session_id: string; artifact_id: string; code: string; lang?: "c" | "cpp" | "py" | null }) =>
      http("/api/code/submit", { method: "POST", headers: JSON_HEADERS, body: JSON.stringify(body) }).then(json<JudgeResult>),
  },

  // 登录：cookie wm_session 由后端设置（HttpOnly），同源 fetch 默认带 cookie
  auth: {
    /** 未登录 401（不经过 401 钩子）；回包 { user }（兼容直接返回用户对象） */
    me: () =>
      http("/api/auth/me")
        .then(json<{ user: AuthUser | null } | AuthUser>)
        .then((r) => ("user" in r ? r : { user: r && "id" in r ? r : null })),
    login: (username: string, password: string) =>
      http("/api/auth/login", { method: "POST", headers: JSON_HEADERS, body: JSON.stringify({ username, password }) }).then(
        json<{ user: AuthUser }>,
      ),
    /** 用户名重复 409，格式 422；成功即登录（种 Cookie） */
    register: (body: RegisterBody) =>
      http("/api/auth/register", { method: "POST", headers: JSON_HEADERS, body: JSON.stringify(body) }).then(json<{ user: AuthUser }>),
    /** 演示账号一键进入：建（或复用）demo-<stage_id> 并登录；回包兼容 { user } 与直接返回用户对象 */
    demo: (stageId: string) =>
      http("/api/auth/demo", { method: "POST", headers: JSON_HEADERS, body: JSON.stringify({ stage_id: stageId }) })
        .then(json<{ user: AuthUser } | AuthUser>)
        .then((r) => ("user" in r ? r : { user: r })),
    logout: () => http("/api/auth/logout", { method: "POST" }).then(json<{ ok: boolean }>),
    /** 改姓名 / 学段 / 教材（后端按 catalog 推 pack / profile）；回包兼容 { user } 与直接返回用户对象 */
    updateMe: (body: UpdateMeBody) =>
      http("/api/auth/me", { method: "PATCH", headers: JSON_HEADERS, body: JSON.stringify(body) })
        .then(json<{ user: AuthUser } | AuthUser>)
        .then((r) => ("user" in r ? r : { user: r })),
  },
};

/**
 * 发一条消息（text 为 null：普通会话 = 让智能体主动开场；intent="summary" = 上课小结；intent="demo_review" = 演示播完后的点评），逐个 yield 后端 SSE 事件。
 * 后端格式固定为 `data: {json}\n\n`，用 fetch + ReadableStream 手工解析，不用 EventSource（它不支持 POST）。
 */
export async function* streamChat(
  sessionId: string,
  text: string | null,
  signal?: AbortSignal,
  opts?: { voice?: boolean; intent?: "chat" | "summary" | "demo_review"; workspace?: WorkspaceContext | null },
): AsyncGenerator<ChatEvent> {
  // 未登录后端直接回 401（不在流里发 error），http() 会跳登录页
  const res = await http("/api/chat", {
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
