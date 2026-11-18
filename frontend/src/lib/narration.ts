// 演示朗读桥：讲解动画（iframe 里的共享播放器 WMPlayer）要朗读字幕时发 NARRATE，由父页面代读。
// 产物 iframe 是 srcDoc + sandbox（没有 allow-same-origin），自己请求 /api/speech/tts 带不上 Cookie，所以朗读在父页面做。
//
// 协议（artifact-frame.tsx 转进来）：
//   iframe → 父  {type:"NARRATE", seq, text, rate?}      读 text；读完回 {type:"NARRATE_DONE", seq, ok:true}，失败 / 超时 / 被打断回 ok:false
//                {type:"NARRATE_STOP"}                   立即停读（不回 DONE）
//                {type:"NARRATE_PREFETCH", texts:[…]}    预热后端 TTS（只 POST 拿 URL、不播；后端按文本落盘缓存），最多 2 路并发、去重
//   父 → iframe  {type:"WIDGET_VISIBILITY", visible, narration:{voice}}（artifact-frame 在 onLoad 与可见性变化时发）
//
// 规则：
// - 全页同一时刻只有一路演示朗读：新的 NARRATE（不管哪个 iframe）先停掉当前的（被打断的回 ok:false）；
//   开始朗读时停掉问小灯的"读给我听"，"读给我听"开始时也停掉演示朗读（speech.ts 的 onLampSpeak）。
// - 引擎：后端 TTS（[speech] tts_engine = browser 时直接浏览器朗读）；拿 URL 失败、音频出错、LOAD_TIMEOUT_MS 内没开始出声
//   都退回浏览器 speechSynthesis。audio.playbackRate = rate（默认 1）。
// - 超时保护：开始出声后 估计时长（字数 / 5.5 字每秒 ÷ rate）× 1.6 + 2.5 s 内没读完就停掉、回 ok:false
//   （无头浏览器的 speechSynthesis 可能永远不触发 onend）；加载阶段另有 LOAD_TIMEOUT_MS，所以最坏也有上限。

import { api } from "@/lib/api";
import { onLampSpeak, speakInBrowser, useSpeech } from "@/lib/speech";
import { useLearning } from "@/store/learning";

const CHARS_PER_SECOND = 5.5;
/** 后端 TTS 多久没开始出声就改用浏览器朗读（演示一句字幕等不起"读给我听"那么久） */
const LOAD_TIMEOUT_MS = 4000;
/** 拿到的 TTS URL 缓存多久（后端流式任务 10 分钟过期；过期后重新 POST 会直接拿到落盘的静态文件） */
const URL_TTL_MS = 5 * 60 * 1000;
const MAX_TEXT = 400;
const PREFETCH_CONCURRENCY = 2;

interface Job {
  owner: Window;
  seq: unknown;
}

let cur: Job | null = null;
let audio: HTMLAudioElement | null = null;
let usingSynth = false;
let timers: ReturnType<typeof setTimeout>[] = [];

function reply(job: Job, ok: boolean, reason?: string) {
  try {
    job.owner.postMessage({ type: "NARRATE_DONE", seq: job.seq, ok, ...(reason ? { reason } : {}) }, "*");
  } catch {
    /* iframe 已经没了 */
  }
}

/** 停掉声音与计时器（不改 cur、不回消息） */
function halt() {
  timers.forEach(clearTimeout);
  timers = [];
  if (audio) {
    audio.onplaying = audio.onended = audio.onerror = null;
    audio.pause();
    audio.removeAttribute("src");
    audio.load();
    audio = null;
  }
  if (usingSynth && typeof window !== "undefined" && "speechSynthesis" in window) window.speechSynthesis.cancel();
  usingSynth = false;
}

/** 停掉演示朗读。owner 给了就只停这个 iframe 的；notify = 给被停的那句回 NARRATE_DONE ok:false */
export function stopNarration(owner?: Window | null, notify = false) {
  if (!cur || (owner && cur.owner !== owner)) return;
  const job = cur;
  cur = null;
  halt();
  if (notify) reply(job, false, "stopped");
}

// "读给我听"开始时停掉演示朗读（被打断的那句回 ok:false，播放器按自己的节奏往下走）
if (typeof window !== "undefined") onLampSpeak(() => stopNarration(null, true));

// ---------------------------------------------------------------- TTS URL（朗读与预热共用，同一句不重复合成）
const urlCache = new Map<string, { p: Promise<string>; at: number }>();

/** 当前学段 profile id（后端 TTS 按学段选语气）；拿不到让后端用默认 */
const profileId = (): string | undefined => useLearning.getState().profile?.id ?? undefined;

function ttsUrl(text: string): Promise<string> {
  const pid = profileId();
  const key = `${pid ?? ""}|${text}`;
  const hit = urlCache.get(key);
  if (hit && Date.now() - hit.at < URL_TTL_MS) return hit.p;
  const p = api.tts(text, pid).then((r) => r.url);
  const entry = { p, at: Date.now() };
  urlCache.set(key, entry);
  p.catch(() => {
    if (urlCache.get(key) === entry) urlCache.delete(key);
  });
  if (urlCache.size > 300) {
    const first = urlCache.keys().next().value;
    if (first !== undefined) urlCache.delete(first);
  }
  return p;
}

async function engine(): Promise<"server" | "browser"> {
  const sp = useSpeech.getState();
  const status = sp.status ?? (await sp.fetchStatus());
  return status && status.tts_engine !== "browser" ? "server" : "browser";
}

// ---------------------------------------------------------------- 朗读
/** 朗读一句（iframe 发来的 NARRATE）。voice = 当前学段开了语音；没开 / 空文本直接回 ok:false */
export function narrate(owner: Window, seq: unknown, rawText: unknown, rawRate: unknown, voice: boolean) {
  const text = typeof rawText === "string" ? rawText.trim().slice(0, MAX_TEXT) : "";
  const rate = typeof rawRate === "number" && Number.isFinite(rawRate) ? Math.min(2, Math.max(0.5, rawRate)) : 1;
  // 先停掉正在读的（不管是哪个 iframe 的）
  if (cur) {
    const prev = cur;
    cur = null;
    halt();
    reply(prev, false, "preempted");
  }
  const job: Job = { owner, seq };
  if (!voice || !text) {
    reply(job, false, voice ? "empty" : "voice_off");
    return;
  }
  // 和"读给我听"互斥：演示开始朗读时停掉小灯的朗读
  if (useSpeech.getState().speakingId) useSpeech.getState().stop();
  cur = job;
  void run(job, text, rate);
}

async function run(job: Job, text: string, rate: number) {
  const alive = () => cur === job;
  let phase: "load" | "audio" | "browser" = "load";
  let guarded = false;
  const finish = (ok: boolean, reason?: string) => {
    if (!alive()) return;
    cur = null;
    halt();
    reply(job, ok, reason);
  };
  // 开始出声后的超时保护：估计时长 × 1.6 + 2.5 s
  const guard = () => {
    if (guarded || !alive()) return;
    guarded = true;
    const ms = ((text.length / CHARS_PER_SECOND / rate) * 1.6 + 2.5) * 1000;
    timers.push(setTimeout(() => finish(false, "timeout"), ms));
  };
  const browser = () => {
    if (!alive() || phase === "browser") return;
    phase = "browser";
    timers.forEach(clearTimeout);
    timers = [];
    guarded = false;
    if (audio) {
      audio.onplaying = audio.onended = audio.onerror = null;
      audio.pause();
      audio.removeAttribute("src");
      audio.load();
      audio = null;
    }
    usingSynth = true;
    const ok = speakInBrowser(text, () => finish(true), { rate: 0.95 * rate, onError: () => finish(false, "browser_error") });
    if (!ok) return finish(false, "unsupported");
    guard();
  };

  if ((await engine()) === "browser") return browser();
  if (!alive()) return;
  timers.push(setTimeout(browser, LOAD_TIMEOUT_MS));
  let url: string;
  try {
    url = await ttsUrl(text);
  } catch {
    return browser();
  }
  if (!alive() || phase !== "load") return;
  phase = "audio";
  const el = new Audio();
  audio = el;
  el.preload = "auto";
  el.defaultPlaybackRate = rate;
  el.playbackRate = rate;
  el.onplaying = () => {
    if (!alive() || audio !== el) return;
    // 开始出声：撤掉加载超时，换成朗读超时
    if (!guarded) {
      timers.forEach(clearTimeout);
      timers = [];
    }
    guard();
  };
  el.onended = () => {
    if (audio === el) finish(true);
  };
  el.onerror = () => {
    if (audio === el) browser();
  };
  el.src = url;
  el.playbackRate = rate; // 换 src 后部分浏览器会把 playbackRate 重置成 defaultPlaybackRate，再设一次
  try {
    await el.play();
  } catch {
    if (audio === el) browser();
  }
}

// ---------------------------------------------------------------- 预热
const prefetched = new Set<string>();
const queue: string[] = [];
let inflight = 0;

/** 预热一批字幕的后端 TTS（不播）：去重、最多 2 路并发、失败忽略；浏览器朗读模式 / 没开语音时什么都不做 */
export function prefetchNarration(texts: unknown, voice: boolean) {
  if (!voice || !Array.isArray(texts)) return;
  for (const t of texts.slice(0, 80)) {
    const text = typeof t === "string" ? t.trim().slice(0, MAX_TEXT) : "";
    const key = `${profileId() ?? ""}|${text}`;
    if (!text || prefetched.has(key)) continue;
    prefetched.add(key);
    queue.push(text);
  }
  void pump();
}

async function pump() {
  if (!queue.length || inflight >= PREFETCH_CONCURRENCY) return;
  if ((await engine()) === "browser") {
    queue.length = 0;
    return;
  }
  while (queue.length && inflight < PREFETCH_CONCURRENCY) {
    const text = queue.shift()!;
    inflight++;
    ttsUrl(text)
      .catch(() => undefined)
      .finally(() => {
        inflight--;
        void pump();
      });
  }
}
