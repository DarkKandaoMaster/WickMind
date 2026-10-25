// 课堂（live）接口：契约见 docs/课堂版方案-20261025.md §B（后端 backend/app/api/live.py）。
// 这个文件刻意不依赖 lib/api.ts（外壳与 api.ts 正在重写）：自带 fetch 封装、401 跳登录、SSE 解析与最小的会话接口。
// 所有请求同源 /api/*，由 next.config.ts 代理到 8000，Cookie wm_session 自动带上。
//
// 方案没写死、这里按约定假定的地方（后端如果不同，只改本文件的归一化函数即可）：
// 字段名已与 backend/app/live/schemas.py 对齐：
// - 选择题 options 是字符串数组（不带 "A." 前缀），学生提交字母 "A" / "B" …；answer 是字母（也兼容选项原文）。
// - 判断题答案 "对" / "错"（也认 true / false / √ / ×）；填空题标准答案多个用 | 分隔。
// - 时间 ISO UTC 带 Z（不带时区也按 UTC）；LiveOut / CurrentOut 带 server_time，用来校正倒计时。correct_rate 0～1。
// - 老师在题目 open 期间也能 GET results（实时分布）；学生只在 closed 后能拿。

// ---------------------------------------------------------------- 类型

export type LiveKind = "choice" | "truefalse" | "fill";
export type LiveQuestionStatus = "draft" | "open" | "closed";

/** QuestionOut：老师端看得到答案与解析 */
export interface LiveQuestion {
  id: string;
  live_id?: string;
  ord?: number;
  kind: LiveKind | string;
  stem: string;
  options?: string[] | null;
  answer?: string | null;
  explanation?: string | null;
  source?: "teacher" | "ai" | string;
  status: LiveQuestionStatus | string;
  opened_at?: string | null;
  closes_at?: string | null;
  created_at?: string | null;
  book_page?: number | null;
  /** 已作答人数 */
  answered?: number;
  /** closed 后小灯的一句分析 */
  analysis?: string | null;
}

/** GET /api/live/{id}（POST /api/live 回包同形；questions 可能是摘要） */
export interface LiveOut {
  id: string;
  class_id: string;
  class_name?: string;
  title: string;
  status: "open" | "closed" | string;
  /** 最近 60 s 内拉过 current 的学生数 */
  online?: number;
  question?: LiveQuestion | null;
  questions?: LiveQuestion[];
  created_at?: string | null;
  closed_at?: string | null;
  /** 服务端此刻（校正倒计时的时钟差） */
  server_time?: string;
}

/** GET /api/live/{id}/questions/{qid}/results 与学生端 results */
export interface LiveResults {
  question_id?: string;
  total_online?: number;
  answered: number;
  /** 选择题 {A: 12, B: 41}；判断题 {对: n, 错: n}；填空题 = 出现最多的几个答案 */
  counts: Record<string, number>;
  correct_rate?: number | null;
  answer?: string | null;
  explanation?: string | null;
  /** 小灯一句分析；closed 后才生成（可能晚到） */
  analysis?: string | null;
  // 以下方案没写，后端给了就用（学生端结果页想显示题干与自己的答案）
  kind?: LiveKind | string;
  stem?: string;
  options?: string[] | null;
  my_answer?: string | null;
  my_correct?: boolean | null;
  status?: string;
}

/** 学生端看到的当前题（不带答案） */
export interface StudentQuestion {
  id: string;
  kind: LiveKind | string;
  stem: string;
  options?: string[] | null;
  closes_at?: string | null;
  my_answer?: string | null;
}

/** GET /api/live/current */
export interface LiveCurrent {
  live: { id: string; title: string } | null;
  question: StudentQuestion | null;
  results: LiveResults | null;
  server_time?: string;
}

export interface QuestionDraftBody {
  kind: LiveKind;
  stem: string;
  options?: string[] | null;
  answer: string;
  explanation?: string | null;
  source?: "teacher" | "ai";
}

export interface ClassBrief {
  id: string;
  name: string;
  student_count?: number;
}

export interface MeUser {
  id: string;
  username: string;
  display_name?: string | null;
  role?: string | null;
  class?: { id: string; name: string } | null;
}

// 小灯会话（只用到老师课堂需要的字段）
export interface LiveCitation {
  source?: string;
  title?: string;
  heading?: string;
  page?: number | null;
}

export interface LiveArtifact {
  id: string;
  kind: string;
  title: string;
  html?: string;
  data?: unknown;
  meta?: { modality?: string; generator?: string; brief?: string } & Record<string, unknown>;
}

export interface LiveMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  artifacts?: LiveArtifact[] | null;
  citations?: LiveCitation[] | null;
}

/** POST /api/live/{id}/demo：课堂快速演示（不经编排器，直接 create_stage_demo） */
export interface LiveDemoBody {
  request: string;
  /** 可选：扩展先序串 / 括号表示（不合法的后端丢掉） */
  tree?: string;
  /** 可选：pre / in / post / level */
  order?: string;
  /** 老师右栏正在用的会话；没有就由后端新建，回包里给 session_id */
  session_id?: string | null;
}

export interface LiveDemoOut {
  artifact: LiveArtifact;
  session_id: string;
  message_id: string;
  /** rule = 规则命中的确定性剧本（1 s 内）；model = 小灯现写的剧本（20～40 s） */
  path: "rule" | "model";
  /** 服务端生成耗时（秒） */
  seconds: number;
}

export type LiveChatEvent =
  | { type: "delta"; text: string }
  | { type: "done"; message_id?: string | null }
  | { type: "error"; message: string }
  | { type: "artifact"; artifact: LiveArtifact }
  | { type: "citation"; citation: LiveCitation }
  | { type: "status"; text: string; expected_seconds?: number | null; failed?: boolean; title?: string }
  | { type: string; [k: string]: unknown };

// ---------------------------------------------------------------- fetch 封装

export class LiveHttpError extends Error {
  status: number;
  constructor(status: number, detail: string) {
    super(detail);
    this.status = status;
  }
}

export function liveStatus(e: unknown): number | null {
  return e instanceof LiveHttpError ? e.status : null;
}

/** 给界面显示的一句话 */
export function liveErrorText(e: unknown): string {
  if (e instanceof LiveHttpError) {
    if (e.status === 403) return "没有权限做这件事。";
    if (e.status === 404) return "找不到这个课堂或这道题。";
    if (e.status === 409) return e.message || "状态已经变了，请稍后再试。";
    if (e.status >= 500) return `服务器出错了（${e.status}）。`;
    return e.message || `请求失败（${e.status}）。`;
  }
  return "连不上服务器，正在重试。";
}

let redirecting = false;
function toLogin() {
  if (typeof window === "undefined" || redirecting) return;
  const { pathname, search } = window.location;
  if (pathname === "/login" || pathname === "/register") return;
  redirecting = true;
  window.location.assign(`/login?next=${encodeURIComponent(pathname + search)}`);
}

// 服务器时钟偏移：closes_at 是服务器时间，学生手机的时钟可能差几十秒。用响应头 Date 估计（秒级精度够用）。
let clockOffset = 0;
let clockSamples = 0;
let serverTimeSeen = false;
function sampleClock(res: Response, sentAt: number) {
  if (serverTimeSeen) return;
  const d = res.headers.get("date");
  if (!d) return;
  const server = Date.parse(d);
  if (Number.isNaN(server)) return;
  // Date 头截断到秒，取往返中点 + 0.5 s
  const local = (sentAt + Date.now()) / 2;
  const off = server + 500 - local;
  clockOffset = clockSamples === 0 ? off : clockOffset * 0.8 + off * 0.2;
  clockSamples += 1;
}

/** 用回包里的 server_time 校正（比 Date 头精确）；sentAt = 发请求的本地时刻 */
function sampleServerTime(serverTime: string | undefined, sentAt: number) {
  const t = parseServerTime(serverTime);
  if (t === null) return;
  if (!serverTimeSeen) clockSamples = 0;
  serverTimeSeen = true;
  const off = t - (sentAt + Date.now()) / 2;
  clockOffset = clockSamples === 0 ? off : clockOffset * 0.7 + off * 0.3;
  clockSamples += 1;
}

async function timed<T extends { server_time?: string }>(p: (sentAt: number) => Promise<T>): Promise<T> {
  const sentAt = Date.now();
  const r = await p(sentAt);
  sampleServerTime(r.server_time, sentAt);
  return r;
}

/** 按服务器时钟的"现在"（毫秒） */
export function serverNow(): number {
  return Date.now() + clockOffset;
}

/** ISO 时间 → 毫秒；不带时区按 UTC */
export function parseServerTime(s: string | null | undefined): number | null {
  if (!s) return null;
  const hasTz = /[zZ]$|[+-]\d{2}:?\d{2}$/.test(s);
  const t = Date.parse(hasTz ? s : `${s}Z`);
  return Number.isNaN(t) ? null : t;
}

/** 距截止还有几秒（≥0；没有截止时间返回 null） */
export function secondsLeft(closesAt: string | null | undefined): number | null {
  const t = parseServerTime(closesAt);
  if (t === null) return null;
  return Math.max(0, (t - serverNow()) / 1000);
}

const JSON_HEADERS = { "Content-Type": "application/json" };

async function req<T>(url: string, init?: RequestInit): Promise<T> {
  const sentAt = Date.now();
  const res = await fetch(url, { cache: "no-store", ...init });
  sampleClock(res, sentAt);
  if (res.status === 401 && !url.startsWith("/api/auth/me")) toLogin();
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail ?? body);
    } catch {
      /* 非 JSON 错误体 */
    }
    throw new LiveHttpError(res.status, detail);
  }
  return res.json() as Promise<T>;
}

const post = <T>(url: string, body?: unknown) =>
  req<T>(url, { method: "POST", headers: JSON_HEADERS, body: body === undefined ? undefined : JSON.stringify(body) });

const enc = encodeURIComponent;

export const liveApi = {
  me: () =>
    req<{ user: MeUser | null } | MeUser>("/api/auth/me").then((r) => ("user" in r ? r.user : (r as MeUser))),
  classes: () => req<ClassBrief[]>("/api/teacher/classes"),

  // 老师
  start: (classId: string, title?: string) => post<LiveOut>("/api/live", { class_id: classId, ...(title ? { title } : {}) }),
  get: (id: string) => timed(() => req<LiveOut>(`/api/live/${enc(id)}`)),
  close: (id: string) => post<LiveOut | { ok: boolean }>(`/api/live/${enc(id)}/close`),
  createQuestion: (id: string, body: QuestionDraftBody) => post<LiveQuestion>(`/api/live/${enc(id)}/questions`, body),
  generate: (id: string, body: { prompt?: string; context?: string }) =>
    post<LiveQuestion>(`/api/live/${enc(id)}/questions/generate`, body),
  /** 只能改 draft 的题；只改出现的字段 */
  patchQuestion: (id: string, qid: string, body: Partial<QuestionDraftBody> & { book_page?: number | null }) =>
    req<LiveQuestion>(`/api/live/${enc(id)}/questions/${enc(qid)}`, { method: "PATCH", headers: JSON_HEADERS, body: JSON.stringify(body) }),
  openQuestion: (id: string, qid: string, seconds: number) =>
    post<LiveQuestion>(`/api/live/${enc(id)}/questions/${enc(qid)}/open`, { seconds }),
  closeQuestion: (id: string, qid: string) => post<LiveQuestion>(`/api/live/${enc(id)}/questions/${enc(qid)}/close`),
  /** 课堂快速演示：同步等产物（规则命中 1 s 内；模型路径 20～40 s）；signal 只停止前端等待 */
  demo: (id: string, body: LiveDemoBody, signal?: AbortSignal) =>
    req<LiveDemoOut>(`/api/live/${enc(id)}/demo`, { method: "POST", headers: JSON_HEADERS, body: JSON.stringify(body), signal }),
  results: (id: string, qid: string) => req<LiveResults>(`/api/live/${enc(id)}/questions/${enc(qid)}/results`),

  // 学生
  current: () => timed(() => req<LiveCurrent>("/api/live/current")),
  answer: (qid: string, answer: string) => post<{ ok: boolean; answer?: string }>(`/api/live/questions/${enc(qid)}/answer`, { answer }),
  studentResults: (qid: string) => req<LiveResults>(`/api/live/questions/${enc(qid)}/results`),

  // 小灯会话（老师课堂里一个普通会话，topic_id 为空）
  createSession: () => post<{ id: string; title?: string }>("/api/sessions", { topic_id: null }),
  getSession: (id: string) => req<{ id: string; messages: LiveMessage[] }>(`/api/sessions/${enc(id)}`),
  codeRun: (body: { code: string; lang: string; stdin: string }) => post<unknown>("/api/code/run", body),
  codeSubmit: (body: { session_id: string; artifact_id: string; code: string; lang: string }) =>
    post<Record<string, unknown>>("/api/code/submit", body),
};

/** POST /api/chat 的 SSE：`data: {json}\n\n` */
export async function* liveStreamChat(
  sessionId: string,
  text: string,
  signal?: AbortSignal,
  workspace?: { artifact_id: string; summary?: string; detail?: Record<string, string> } | null,
): AsyncGenerator<LiveChatEvent> {
  const res = await fetch("/api/chat", {
    method: "POST",
    headers: JSON_HEADERS,
    body: JSON.stringify({ session_id: sessionId, text, voice: false, intent: "chat", ...(workspace ? { workspace } : {}) }),
    signal,
  });
  if (res.status === 401) toLogin();
  if (!res.ok || !res.body) {
    let detail = res.statusText;
    try {
      detail = (await res.json()).detail ?? detail;
    } catch {
      /* ignore */
    }
    throw new LiveHttpError(res.status, String(detail));
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buf = "";
  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += decoder.decode(value, { stream: true });
    let idx: number;
    while ((idx = buf.indexOf("\n\n")) >= 0) {
      const chunk = buf.slice(0, idx);
      buf = buf.slice(idx + 2);
      for (const line of chunk.split("\n")) {
        if (!line.startsWith("data:")) continue;
        const payload = line.slice(5).trim();
        if (!payload) continue;
        try {
          yield JSON.parse(payload) as LiveChatEvent;
        } catch {
          /* 坏事件跳过 */
        }
      }
    }
  }
}

// ---------------------------------------------------------------- 题目归一化（答案格式集中在这里）

export const LETTERS = "ABCDEFGH";

/** 选项去掉模型常带的 "A." / "A、" / "(A)" 前缀 */
export function optionText(opt: string): string {
  return opt.replace(/^\s*[(（]?[A-Ha-h][)）]?\s*[.．、:：)]\s*/, "").trim() || opt;
}

/** 判断题的两个取值（显示与提交都用这两个字） */
export const TF_VALUES = ["对", "错"] as const;

function normTF(v: string): string | null {
  const s = v.trim().toLowerCase();
  if (["对", "正确", "true", "t", "√", "✓", "yes", "1"].includes(s)) return "对";
  if (["错", "错误", "false", "f", "×", "✗", "no", "0"].includes(s)) return "错";
  return null;
}

/** 题目的"选项键"列表：选择题 = A/B/C…，判断题 = 对/错，填空题 = [] */
export function choiceKeys(q: { kind: string; options?: string[] | null }): string[] {
  if (q.kind === "truefalse") return [...TF_VALUES];
  if (q.kind === "choice") return (q.options ?? []).map((_, i) => LETTERS[i] ?? String(i + 1));
  return [];
}

/** 把一个答案（字母 / 选项原文 / true…）归一成选项键；填空题原样 trim；认不出返回 null */
export function answerKey(q: { kind: string; options?: string[] | null }, ans: string | null | undefined): string | null {
  if (ans === null || ans === undefined) return null;
  const a = String(ans).trim();
  if (!a) return null;
  if (q.kind === "truefalse") return normTF(a);
  if (q.kind === "choice") {
    const opts = q.options ?? [];
    const up = a.toUpperCase();
    const li = LETTERS.indexOf(up);
    if (up.length === 1 && li >= 0 && li < Math.max(opts.length, 1)) return up;
    const i = opts.findIndex((o) => o.trim() === a || optionText(o) === optionText(a));
    return i >= 0 ? LETTERS[i] : null;
  }
  return a;
}

/** 学生提交的值（与 answerKey 同一套：选择题提交字母，判断题提交 对 / 错） */
export function submitValue(key: string): string {
  return key;
}

/** counts 的键也可能是选项原文：按 answerKey 归并 */
export function normalizeCounts(q: { kind: string; options?: string[] | null }, counts: Record<string, number> | null | undefined) {
  const out: Record<string, number> = {};
  for (const k of choiceKeys(q)) out[k] = 0;
  for (const [k, v] of Object.entries(counts ?? {})) {
    const key = q.kind === "fill" ? k : (answerKey(q, k) ?? k);
    out[key] = (out[key] ?? 0) + (Number(v) || 0);
  }
  return out;
}

/** correct_rate → 0～100 的整数；没有返回 null */
export function ratePct(rate: number | null | undefined): number | null {
  if (rate === null || rate === undefined || Number.isNaN(rate)) return null;
  return Math.round(rate > 1 ? rate : rate * 100);
}

export function kindLabel(kind: string): string {
  return kind === "choice" ? "选择题" : kind === "truefalse" ? "判断题" : kind === "fill" ? "填空题" : "题目";
}
