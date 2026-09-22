// 与 FastAPI 的契约（对应 backend/app/api/schemas.py）。所有请求走同源 /api，由 next.config.ts 代理到 8000。

export interface Profile {
  id: string;
  name: string;
  audience: string;
  modalities: string[];
  theme: string;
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
}

export interface Chapter {
  id: string;
  title: string;
  topics: Topic[];
}

export interface Message {
  id: string;
  role: "user" | "assistant";
  content: string;
  artifacts?: Artifact[] | null;
  citations?: Citation[] | null;
  /** 这条消息是不是语音输入（只有 user 消息有意义） */
  voice?: boolean | null;
  created_at: string;
}

export interface SessionSummary {
  id: string;
  pack_id: string;
  profile_id: string;
  title: string;
  created_at: string;
  updated_at: string;
}

export interface SessionDetail extends SessionSummary {
  messages: Message[];
}

/** GET /api/sessions 的游标分页结果；next_cursor 为 null 表示没有更多 */
export interface SessionPage {
  items: SessionSummary[];
  next_cursor: string | null;
}

/** 后端 SSE 事件。artifact / citation 是后续步骤要加的，先把形状定下来。 */
export type ChatEvent =
  | { type: "delta"; text: string }
  | { type: "done"; message_id: string; usage?: unknown }
  | { type: "error"; message: string }
  | { type: "artifact"; artifact: Artifact }
  | { type: "citation"; citation: Citation }
  | StatusEvent;

/** 生成器工作中的提示。text 为空串表示清除；有 stages 的生成器会陆续发 stage / index / detail。 */
export interface StatusEvent {
  type: "status";
  text: string;
  modality?: string;
  expected_seconds?: number | null;
  stages?: string[];
  stage?: string;
  index?: number;
  detail?: string | null;
  failed?: boolean;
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
  kind: "html" | "quiz" | "storybook" | "material";
  title: string;
  html?: string;
  data?: MaterialData | unknown;
  meta?: { generator?: string; topic_id?: string | null } & Record<string, unknown>;
}

/** 对应 backend/app/rag/retriever.py 的 to_citation */
export interface Citation {
  source: string;
  topic_id?: string;
  title?: string;
  heading?: string;
  page?: number | null;
  snippet?: string;
  score?: number;
}

async function json<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = body.detail ?? JSON.stringify(body);
    } catch {
      /* 非 JSON 错误体 */
    }
    throw new Error(`${res.status} ${detail}`);
  }
  return res.json() as Promise<T>;
}

export interface Mastery {
  title?: string;
  topic_id: string;
  /** 掌握度按学段隔离 */
  profile_id: string;
  score: number;
  attempts: number;
  updated_at: string;
}

/** 工作区 iframe 里的产物通过 postMessage 上报的事件（codelab / quiz / storybook 运行器与动画 HTML 约定；topicId 缺失时用 artifact.meta.topic_id） */
export interface WidgetEvent {
  type: "WIDGET_EVENT";
  /** 动画是模型写的 HTML，不带 widget 字段 */
  widget?: "codelab" | "quiz" | "storybook" | string;
  event: string;
  topicId?: string | null;
  [k: string]: unknown;
}

/** GET /api/speech/status */
export interface SpeechStatus {
  ready: boolean;
  error: string | null;
  device: string;
  tts_engine: "openai" | "browser" | string;
  tts_fallback_seconds: number;
}

export const api = {
  pack: () => fetch("/api/pack").then(json<Pack>),
  syllabus: (profileId: string) => fetch(`/api/pack/syllabus/${profileId}`).then(json<Chapter[]>),
  /** 按 updated_at 倒序分页；只含发过用户消息的会话 */
  listSessions: async (opts?: { cursor?: string | null; limit?: number }): Promise<SessionPage> => {
    const q = new URLSearchParams({ limit: String(opts?.limit ?? 30) });
    if (opts?.cursor) q.set("cursor", opts.cursor);
    const data = await fetch(`/api/sessions?${q}`).then(json<SessionPage | SessionSummary[]>);
    // 过渡期兼容：旧后端 / 旧 mock 直接返回数组，后端上线后可删
    return Array.isArray(data) ? { items: data, next_cursor: null } : data;
  },
  getSession: (id: string) => fetch(`/api/sessions/${id}`).then(json<SessionDetail>),
  renameSession: (id: string, title: string) =>
    fetch(`/api/sessions/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title }),
    }).then(json<SessionSummary>),
  createSession: (profileId: string) =>
    fetch("/api/sessions", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ profile_id: profileId }),
    }).then(json<SessionSummary>),
  deleteSession: (id: string) => fetch(`/api/sessions/${id}`, { method: "DELETE" }).then(json<{ ok: boolean }>),
  learnerEvent: (body: { session_id: string; kind: string; topic_id?: string | null; payload?: unknown }) =>
    fetch("/api/learner/events", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }).then(json<{ ok: boolean; mastery: Mastery | null }>),
  /** 不传 profileId 返回全部学段的记录（每条带 profile_id） */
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
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text, profile_id: profileId ?? null }),
    }).then(json<{ url: string; cached: boolean; chars: number; segments: number }>),
  mastery: (profileId?: string) =>
    fetch(`/api/learner/mastery${profileId ? `?profile_id=${encodeURIComponent(profileId)}` : ""}`).then(json<Mastery[]>),
  resetMastery: (profileId?: string) =>
    fetch(`/api/learner/mastery${profileId ? `?profile_id=${encodeURIComponent(profileId)}` : ""}`, { method: "DELETE" }).then(
      json<{ ok: boolean; deleted: number }>,
    ),
};

/**
 * 发一条消息（text 为 null 表示让智能体主动开场），逐个 yield 后端 SSE 事件。
 * 后端格式固定为 `data: {json}\n\n`，用 fetch + ReadableStream 手工解析，不用 EventSource（它不支持 POST）。
 */
export async function* streamChat(
  sessionId: string,
  text: string | null,
  signal?: AbortSignal,
  voice?: boolean,
): AsyncGenerator<ChatEvent> {
  const res = await fetch("/api/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ session_id: sessionId, text, voice: !!voice }),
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
