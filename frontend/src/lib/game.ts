// 游戏版（施工-游戏 §1、§4、§5）：闯关地图 / 场景课的数据契约、接口与几个纯函数。
// 课程内容（课名、台词、坐标、讲义卡片）只来自课程包接口：
//   GET  /api/pack/{pack}/textbooks/{tb}/units/{unit}/map           单元地图（没有配置 → 前端通用地图 genericMap）
//   GET  /api/pack/{pack}/textbooks/{tb}/lessons/{lesson}/scene     场景课（后端没有专属场景时给 _defaults 通用场景）
//   POST /api/lesson/activity {session_id, activity_id}             活动入口 → {artifact}（预制产物写进会话；notes 只记事件）
//   GET  /api/pack/{pack}/asset/{path}、/api/pack/{pack}/voice/{sha1}.mp3   插画与预合成配音（场景 JSON 里直接给 URL）
// 台词字段两种写法都认：`intro: "…", intro_voice_url: "…"` 或 `intro: {text, voice_url}`（normalizeScene 统一成 SceneLine）。

import { httpStatus, type Artifact, type LessonState, type TextbookLesson } from "@/lib/api";

export type SceneStyle = "kid" | "teen";

/** 一句台词：文字 + 预合成配音（没有就走 /api/speech/tts → 浏览器朗读） */
export interface SceneLine {
  text: string;
  voice_url?: string | null;
}

export interface MapLevel {
  lesson_id: string;
  number: string;
  title: string;
  /** 关卡台子中心，占插画宽高的百分比 */
  x: number;
  y: number;
  mapped: boolean;
  /** 本课星星 0～3（接口给了就用，否则由 /api/learner/textbook 的课补） */
  stars?: number | null;
}

export interface UnitMap {
  /** 插画 URL；null = 通用地图（CSS 风景） */
  image_url: string | null;
  style: SceneStyle;
  levels: MapLevel[];
  chest?: { x: number; y: number } | null;
  /** 可选：小灯在地图上说的话 */
  intro?: SceneLine | null;
  /** 插画宽高比（默认 3:2） */
  aspect?: number;
  /** 前端拼的通用地图（没有地图配置） */
  generic?: boolean;
}

export type EntrySkin = "wood" | "chalk" | "glass" | "paper" | "screen";

export interface SceneEntry {
  /** dock = 不在插画上，画在顶栏右侧（学习资料） */
  type: "object" | "bubble" | "dock";
  x: number;
  y: number;
  w?: number;
  h?: number;
  skin?: EntrySkin | string;
  icon?: string;
  label: string;
  sub?: string | null;
}

export interface NotesVisual {
  kind: "chips" | "bubble-demo" | "image" | string;
  values?: number[];
  src?: string;
  url?: string;
  alt?: string;
  caption?: string;
}

export interface NotesCard {
  title: string;
  /** 正文；**加粗** 渲染成荧光笔重点 */
  text: string;
  /** 朗读用的纯文本（缺省 = 标题 + 正文去记号） */
  say?: string | null;
  voice_url?: string | null;
  visual?: NotesVisual | null;
}

export type ActivityKind = "notes" | "animation" | "story" | "play" | "quiz" | "code" | "material" | string;

export interface SceneActivity {
  id: string;
  kind: ActivityKind;
  topic?: string | null;
  core: boolean;
  entry: SceneEntry;
  cards?: NotesCard[];
  count?: number;
  game?: string;
  /** 面板标题（缺省 = entry.label） */
  title?: string;
  /** 点开即得（预制内容）；false = 可能要等模型 */
  instant?: boolean;
  /** 通用场景的 notes 没有 cards：渲染这个讲义接口的 markdown */
  notes_url?: string | null;
  /** material（学习资料面板）：文案、讲义 / 课件 / 习题三张卡、教学视频、现做大约要几秒 */
  panel?: MaterialPanelText | null;
  materials?: MaterialCard[];
  videos?: LessonVideo[];
  expected_seconds?: number | null;
}

export type MaterialKind = "handout" | "slides" | "exercises";

export interface MaterialPanelText {
  title?: string;
  intro?: string;
  items?: Partial<Record<MaterialKind | "video", { label?: string; sub?: string }>>;
  make?: { label?: string; sub?: string; wait?: string };
}

/** 资料卡：ready = 有预生成文件（点开即得）；否则点开 = 小灯现做 */
export interface MaterialCard {
  kind: MaterialKind;
  label: string;
  sub: string;
  format: "docx" | "pptx";
  format_name: string;
  ready: boolean;
  title?: string | null;
  pages?: number | null;
  /** 习题题数 */
  count?: number | null;
  size_bytes?: number | null;
  url?: string | null;
}

export interface LessonVideo {
  id: string;
  title: string;
  summary?: string;
  duration_s?: number | null;
  url: string;
  poster_url?: string | null;
}

export interface Scene {
  image_url: string | null;
  style: SceneStyle;
  title: string;
  intro: SceneLine | null;
  why_hint: SceneLine | null;
  summary: SceneLine | null;
  sticker: { id: string; title: string } | null;
  activities: SceneActivity[];
  /** 已完成的活动 id（后端按本会话的事件 / 产物推出；可能没有） */
  done: string[];
  aspect?: number;
  /** 后端的通用场景（_defaults）或前端兜底 */
  generic?: boolean;
  /** "问问小灯"物件入口（场景接口的 ask_entry：已收录的课只在右边黑板 / 平板空着时才有） */
  ask_entry?: SceneEntry | null;
}

// ---------------------------------------------------------------- 接口

async function getJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  if (res.status === 401 && typeof window !== "undefined") {
    const { pathname, search } = window.location;
    window.location.assign(`/login?next=${encodeURIComponent(pathname + search)}`);
  }
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const b = await res.json();
      detail = typeof b.detail === "string" ? b.detail : JSON.stringify(b.detail ?? b);
    } catch {
      /* 非 JSON */
    }
    throw new Error(`${res.status} ${detail}`);
  }
  return res.json() as Promise<T>;
}

const enc = encodeURIComponent;

function num(v: unknown, d = 0): number {
  const n = typeof v === "number" ? v : typeof v === "string" ? Number(v) : NaN;
  return Number.isFinite(n) ? n : d;
}

function str(v: unknown): string {
  return typeof v === "string" ? v : v == null ? "" : String(v);
}

/** 台词：字符串 / {text, voice_url} / 缺省（取 `<key>_voice_url`） */
export function toLine(v: unknown, voiceUrl?: unknown): SceneLine | null {
  if (!v) return null;
  if (typeof v === "string") return v.trim() ? { text: v, voice_url: typeof voiceUrl === "string" ? voiceUrl : null } : null;
  if (typeof v === "object") {
    const o = v as Record<string, unknown>;
    const text = str(o.text);
    if (!text) return null;
    const url = o.voice_url ?? o.voice ?? voiceUrl;
    return { text, voice_url: typeof url === "string" ? url : null };
  }
  return null;
}

function style(v: unknown, fallback: SceneStyle): SceneStyle {
  return v === "teen" || v === "kid" ? v : fallback;
}

export function normalizeMap(raw: Record<string, unknown>, fallbackStyle: SceneStyle): UnitMap {
  const levels = Array.isArray(raw.levels) ? (raw.levels as Record<string, unknown>[]) : [];
  const chest = raw.chest as Record<string, unknown> | null | undefined;
  return {
    image_url: typeof raw.image_url === "string" && raw.image_url ? raw.image_url : null,
    style: style(raw.style, fallbackStyle),
    levels: levels.map((l) => ({
      lesson_id: str(l.lesson_id ?? l.lesson),
      number: str(l.number),
      title: str(l.title),
      x: num(l.x, 50),
      y: num(l.y, 50),
      mapped: l.mapped !== false,
      stars: typeof l.stars === "number" ? l.stars : null,
    })),
    chest: chest && typeof chest === "object" ? { x: num(chest.x, 80), y: num(chest.y, 20) } : null,
    intro: toLine(raw.intro, raw.intro_voice_url),
    aspect: num(raw.aspect, 0) || undefined,
    generic: raw.auto === true || !raw.image_url,
  };
}

function normalizeEntry(raw: unknown, i: number): SceneEntry {
  const e = (raw && typeof raw === "object" ? raw : {}) as Record<string, unknown>;
  return {
    type: e.type === "object" ? "object" : e.type === "dock" ? "dock" : "bubble",
    x: num(e.x, 20 + 15 * i),
    y: num(e.y, 30),
    w: e.w == null ? undefined : num(e.w),
    h: e.h == null ? undefined : num(e.h),
    skin: typeof e.skin === "string" ? e.skin : undefined,
    icon: typeof e.icon === "string" ? e.icon : undefined,
    label: str(e.label),
    sub: typeof e.sub === "string" ? e.sub : null,
  };
}

export function normalizeScene(raw: Record<string, unknown>, fallbackStyle: SceneStyle): Scene {
  const acts = Array.isArray(raw.activities) ? (raw.activities as Record<string, unknown>[]) : [];
  const sticker = raw.sticker as Record<string, unknown> | null | undefined;
  const done = raw.done ?? raw.done_activities ?? (raw.progress as Record<string, unknown> | undefined)?.done;
  return {
    image_url: typeof raw.image_url === "string" && raw.image_url ? raw.image_url : null,
    style: style(raw.style, fallbackStyle),
    title: str(raw.title),
    intro: toLine(raw.intro, raw.intro_voice_url),
    why_hint: toLine(raw.why_hint, raw.why_hint_voice_url),
    summary: toLine(raw.summary, raw.summary_voice_url),
    sticker: sticker && typeof sticker === "object" && sticker.title ? { id: str(sticker.id), title: str(sticker.title) } : null,
    activities: acts.map((a, i) => ({
      id: str(a.id) || `a${i}`,
      kind: str(a.kind) || "notes",
      topic: typeof a.topic_id === "string" ? a.topic_id : typeof a.topic === "string" ? a.topic : null,
      core: a.core === true,
      entry: normalizeEntry(a.entry, i),
      cards: Array.isArray(a.cards)
        ? (a.cards as Record<string, unknown>[]).map((c) => ({
            title: str(c.title),
            text: str(c.text),
            say: typeof c.say === "string" ? c.say : null,
            voice_url: typeof c.voice_url === "string" ? c.voice_url : null,
            visual: c.visual && typeof c.visual === "object" ? (c.visual as NotesVisual) : null,
          }))
        : undefined,
      count: a.count == null ? undefined : num(a.count),
      game: typeof a.game === "string" ? a.game : undefined,
      title: typeof a.title === "string" ? a.title : undefined,
      instant: a.instant !== false,
      notes_url: typeof a.notes_url === "string" ? a.notes_url : null,
      panel: a.panel && typeof a.panel === "object" ? (a.panel as MaterialPanelText) : null,
      materials: Array.isArray(a.materials) ? (a.materials as MaterialCard[]) : undefined,
      videos: Array.isArray(a.videos) ? (a.videos as LessonVideo[]) : undefined,
      expected_seconds: typeof a.expected_seconds === "number" ? a.expected_seconds : null,
    })),
    done: Array.isArray(done) ? done.filter((x): x is string => typeof x === "string") : [],
    aspect: num(raw.aspect, 0) || undefined,
    generic: raw.default === true || raw.generic === true,
    ask_entry:
      raw.ask_entry && typeof raw.ask_entry === "object" && str((raw.ask_entry as Record<string, unknown>).label)
        ? { ...normalizeEntry(raw.ask_entry, 0), icon: str((raw.ask_entry as Record<string, unknown>).icon) || "question" }
        : null,
  };
}

/** 本课进度（POST /api/lesson/activity、POST /api/learner/events 的 scene_progress、GET /api/lesson/progress） */
export interface SceneProgress {
  textbook_id?: string;
  lesson_id?: string;
  done: string[];
  core_done: number;
  core_total: number;
  /** core 全部完成 = 过关（出宝箱） */
  passed: boolean;
  /** 0～3：没过关 0 */
  stars: number;
  best?: Record<string, number>;
}

export interface ActivityResult {
  activity_id?: string;
  kind?: string;
  artifact: Artifact | null;
  reused?: boolean;
  /** no_prebuilt 可转到对话；material_unavailable 提示用户从资料面板发起现做 */
  fallback?: { reason: string; ask: string | null } | null;
  lesson?: LessonState | null;
  progress?: SceneProgress | null;
}

export const gameApi = {
  unitMap: (packId: string, textbookId: string, unitId: string) =>
    getJson<Record<string, unknown>>(`/api/pack/${enc(packId)}/textbooks/${enc(textbookId)}/units/${enc(unitId)}/map`),
  scene: (packId: string, textbookId: string, lessonId: string, profileId: string | null) =>
    getJson<Record<string, unknown>>(
      `/api/pack/${enc(packId)}/textbooks/${enc(textbookId)}/lessons/${enc(lessonId)}/scene${profileId ? `?profile_id=${enc(profileId)}` : ""}`,
    ),
  /** material 活动另可带 material（handout / slides / exercises）与 live（现场生成，可能要半分钟以上：走 app/api/lesson/activity 透传，不受 rewrites 代理超时限制） */
  activity: (body: {
    session_id: string;
    activity_id: string;
    textbook_id?: string | null;
    lesson_id?: string | null;
    new?: boolean;
    material?: MaterialKind;
    live?: boolean;
  }) =>
    getJson<ActivityResult>("/api/lesson/activity", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  progress: (textbookId: string, lessonId: string) =>
    getJson<SceneProgress>(`/api/lesson/progress?textbook_id=${enc(textbookId)}&lesson_id=${enc(lessonId)}`),
  /** 通用场景的讲义（activities[].notes_url） */
  notes: (url: string) => getJson<{ markdown: string }>(url),
};

export const isNotFound = (e: unknown) => httpStatus(e) === 404;

// ---------------------------------------------------------------- 通用地图 / 通用场景（没有配置时前端兜底）

/** 关卡沿一条默认的 S 形小路排布：左下 → 右上，y 落在 22%～84%（避开顶栏与底边） */
export function genericLevelPositions(n: number): { x: number; y: number }[] {
  if (n <= 0) return [];
  if (n === 1) return [{ x: 50, y: 58 }];
  const out: { x: number; y: number }[] = [];
  for (let i = 0; i < n; i++) {
    const t = i / (n - 1);
    const x = 13 + 74 * t;
    const y = 80 - 50 * t + 9 * Math.sin(t * Math.PI * Math.max(2, Math.min(5, n - 1)));
    out.push({ x: Math.round(x * 10) / 10, y: Math.round(Math.min(84, Math.max(24, y)) * 10) / 10 });
  }
  return out;
}

export function genericMap(lessons: TextbookLesson[], st: SceneStyle): UnitMap {
  const pos = genericLevelPositions(lessons.length);
  return {
    image_url: null,
    style: st,
    generic: true,
    levels: lessons.map((l, i) => ({ lesson_id: l.id, number: l.number, title: l.title, x: pos[i].x, y: pos[i].y, mapped: l.topics.length > 0 })),
    chest: lessons.length ? { x: 88, y: 24 } : null,
  };
}

/** 课的星星：接口给了 stars 就用；否则按掌握度状态粗估（已掌握 3、学习中 1） */
export function lessonStars(lesson: TextbookLesson | undefined | null): number {
  if (!lesson) return 0;
  const s = lesson.stars;
  if (typeof s === "number") return Math.max(0, Math.min(3, Math.round(s)));
  if (lesson.status === "mastered") return 3;
  return 0;
}

/** 这一关过了没有：后端给了 passed 就用（core 活动全做完），否则按星星 / 掌握度 */
export function lessonPassed(lesson: TextbookLesson | undefined | null): boolean {
  if (!lesson || !lesson.topics.length) return false;
  if (typeof lesson.passed === "boolean") return lesson.passed;
  return lessonStars(lesson) > 0;
}

/** 活动 kind → 默认气泡图标 */
export const KIND_ICON: Record<string, string> = {
  notes: "board",
  animation: "play",
  story: "book",
  play: "puzzle",
  quiz: "question",
  code: "code",
  material: "file",
};

/** 去掉 **加粗** 等记号给朗读用 */
export function plainLine(s: string): string {
  return s.replace(/\*\*|__|`/g, "").replace(/<[^>]+>/g, "").trim();
}
