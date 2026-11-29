// 语音：录音（MediaRecorder → /api/speech/asr）与朗读（服务端流式 mp3，超时/失败退回浏览器 speechSynthesis）。
// 只在 profile 开了 voice 模态时使用；状态用 zustand 存，供输入框的麦克风与消息里的"读给我听"共用。

import { create } from "zustand";
import { api, type SpeechStatus } from "@/lib/api";

// ---------------------------------------------------------------- 录音

export const canRecord = () => typeof window !== "undefined" && !!navigator.mediaDevices?.getUserMedia && "MediaRecorder" in window;

function pickMime(): string | undefined {
  for (const m of ["audio/webm;codecs=opus", "audio/webm", "audio/ogg;codecs=opus", "audio/mp4"]) {
    if (MediaRecorder.isTypeSupported(m)) return m;
  }
  return undefined;
}

const stopTracks = (stream: MediaStream | null) => stream?.getTracks().forEach((t) => t.stop());

/**
 * 一次性录音器：start → stop / cancel，用完即弃。
 * 快速 start/stop 也不会漏掉麦克风：getUserMedia 还没回来就被 cancel/stop 时，拿到的流立刻 stop；
 * stop / cancel / 出错后所有 track 都会 stop()。
 */
export class Recorder {
  private rec: MediaRecorder | null = null;
  private chunks: Blob[] = [];
  private stream: MediaStream | null = null;
  private disposed = false;
  private startedAt = 0;

  async start(): Promise<void> {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
    if (this.disposed) {
      stopTracks(stream);
      throw new Error("录音已取消");
    }
    this.stream = stream;
    try {
      const mimeType = pickMime();
      this.rec = new MediaRecorder(stream, mimeType ? { mimeType } : undefined);
      this.chunks = [];
      this.rec.ondataavailable = (e) => e.data.size > 0 && this.chunks.push(e.data);
      this.rec.start(250);
      this.startedAt = performance.now();
    } catch (e) {
      this.release();
      throw e;
    }
  }

  /** 真正开始录音后经过的毫秒数；还没开始为 0 */
  get elapsed(): number {
    return this.startedAt && this.rec ? performance.now() - this.startedAt : 0;
  }

  /** 停止并返回录音文件（扩展名跟 mime 走，后端按它转码） */
  stop(): Promise<File> {
    this.disposed = true;
    const rec = this.rec;
    if (!rec) {
      this.release();
      return Promise.reject(new Error("没有在录音"));
    }
    return new Promise((resolve) => {
      const finish = () => {
        rec.onstop = null;
        this.release();
        const type = rec.mimeType || "audio/webm";
        const ext = type.includes("ogg") ? "ogg" : type.includes("mp4") ? "m4a" : "webm";
        resolve(new File(this.chunks, `voice.${ext}`, { type }));
      };
      if (rec.state === "inactive") return finish();
      rec.onstop = finish;
      rec.stop();
    });
  }

  /** 丢弃录音（也可以在 start 还没完成时调用） */
  cancel() {
    this.disposed = true;
    const rec = this.rec;
    if (rec) {
      rec.onstop = rec.ondataavailable = null;
      if (rec.state !== "inactive") rec.stop();
    }
    this.release();
  }

  private release() {
    stopTracks(this.stream);
    this.stream = null;
    this.rec = null;
  }
}

// ---------------------------------------------------------------- 朗读

interface SpeechState {
  status: SpeechStatus | null;
  /** 正在朗读的消息 id（加载中也算） */
  speakingId: string | null;
  loading: boolean;
  /** 用了浏览器朗读兜底 */
  fallback: boolean;
  fetchStatus: () => Promise<SpeechStatus | null>;
  speak: (id: string, text: string, profileId?: string | null) => Promise<void>;
  stop: () => void;
}

let audio: HTMLAudioElement | null = null;
let fallbackTimer: ReturnType<typeof setTimeout> | null = null;
let token = 0;
/** "读给我听"此刻在用浏览器 speechSynthesis（停的时候才去 cancel，免得把演示朗读（lib/narration.ts）一起掐掉） */
let lampSynth = false;
/** "读给我听"开始时要先停掉的其它朗读（演示朗读桥在这里登记），保证全页同一时刻只有一路声音 */
const interruptHooks = new Set<() => void>();
export function onLampSpeak(fn: () => void): () => void {
  interruptHooks.add(fn);
  return () => interruptHooks.delete(fn);
}

function stopAll() {
  token++;
  if (fallbackTimer) clearTimeout(fallbackTimer);
  fallbackTimer = null;
  if (audio) {
    audio.onplaying = audio.onended = audio.onerror = null;
    audio.pause();
    audio.removeAttribute("src");
    audio.load();
    audio = null;
  }
  if (lampSynth && typeof window !== "undefined" && "speechSynthesis" in window) window.speechSynthesis.cancel();
  lampSynth = false;
}

/** 浏览器自带朗读：挑一个中文声音（优先在线的自然音），说完回调 onEnd，出错回调 onError（缺省同 onEnd）。
 *  会先 cancel 掉 speechSynthesis 里正在读的（全页只有一路）。浏览器不支持返回 false。 */
export function speakInBrowser(text: string, onEnd: () => void, opts?: { rate?: number; onError?: () => void }): boolean {
  if (typeof window === "undefined" || !("speechSynthesis" in window)) return false;
  const synth = window.speechSynthesis;
  synth.cancel();
  const voices = synth.getVoices().filter((v) => v.lang.replace("_", "-").toLowerCase().startsWith("zh-cn"));
  const local = voices.find((v) => v.localService && /xiaoxiao|huihui|yaoyao|tingting/i.test(v.name)) ?? voices.find((v) => v.localService);
  // 在线自然音（Chrome 的 Google 普通话等）断网时读不出来：离线直接用本机声音；在线音报网络 / 合成错误时换本机声音重读一次
  const online = navigator.onLine ? voices.find((v) => !v.localService && /natural|online|xiaoxiao|google/i.test(v.name)) : undefined;
  const pick = online ?? voices.find((v) => /xiaoxiao|huihui|yaoyao/i.test(v.name)) ?? local ?? voices[0];
  const say = (voice: SpeechSynthesisVoice | undefined, retry: boolean) => {
    const u = new SpeechSynthesisUtterance(text);
    u.lang = "zh-CN";
    u.rate = opts?.rate ?? 0.95;
    if (voice) u.voice = voice;
    u.onend = onEnd;
    u.onerror = (e) => {
      if (retry && local && local !== voice && !["interrupted", "canceled"].includes(e.error)) {
        say(local, false);
        return;
      }
      (opts?.onError ?? onEnd)();
    };
    synth.speak(u);
  };
  say(pick, Boolean(pick && !pick.localService));
  return true;
}

/** 洗掉 markdown 记号给 speechSynthesis 用（服务端有同样一份 to_speech_text） */
export function plainForSpeech(md: string): string {
  return md
    .replace(/```[\s\S]*?```/g, "（这里有一段代码，看屏幕。）")
    .replace(/!\[[^\]]*\]\([^)]*\)/g, "")
    .replace(/\[([^\]]*)\]\([^)]*\)/g, "$1")
    .replace(/`([^`]*)`/g, "$1")
    .replace(/\$\$[\s\S]*?\$\$|\$[^$\n]*\$|\\\([\s\S]*?\\\)|\\\[[\s\S]*?\\\]/g, "")
    .replace(/（已在工作区展示：[^）]*）/g, "")
    .replace(/^\s{0,3}#{1,6}\s*/gm, "")
    .replace(/^\s*(?:[-*+]|\d+[.、)])\s+/gm, "")
    .replace(/(\*\*|__|\*|_|~~)/g, "")
    .replace(/\|/g, "，")
    .replace(/[ \t]+/g, " ")
    .replace(/\n{2,}/g, "\n")
    .trim();
}

export const useSpeech = create<SpeechState>((set, get) => ({
  status: null,
  speakingId: null,
  loading: false,
  fallback: false,

  async fetchStatus() {
    try {
      const s = await api.speechStatus();
      set({ status: s });
      return s;
    } catch {
      return null;
    }
  },

  async speak(id, text, profileId) {
    stopAll();
    interruptHooks.forEach((fn) => fn());
    const my = ++token;
    const status = get().status ?? (await get().fetchStatus());
    if (my !== token) return;
    set({ speakingId: id, loading: true, fallback: false });
    const finish = () => {
      if (my === token) set({ speakingId: null, loading: false });
    };
    const fallbackToBrowser = () => {
      if (my !== token) return;
      if (audio) {
        audio.onplaying = audio.onended = audio.onerror = null;
        audio.pause();
        audio = null;
      }
      set({ fallback: true, loading: false });
      const plain = plainForSpeech(text);
      lampSynth = Boolean(plain) && speakInBrowser(plain, finish);
      if (!lampSynth) finish();
    };

    if (status?.tts_engine === "browser") {
      fallbackToBrowser();
      return;
    }
    try {
      const { url } = await api.tts(text, profileId ?? undefined);
      if (my !== token) return;
      const el = new Audio();
      audio = el;
      el.preload = "auto";
      el.onplaying = () => {
        if (fallbackTimer) clearTimeout(fallbackTimer);
        fallbackTimer = null;
        if (my === token) set({ loading: false });
      };
      el.onended = finish;
      el.onerror = fallbackToBrowser;
      // 服务端合成太慢（本机网络首字节可能 6～19 s）就改用浏览器朗读
      fallbackTimer = setTimeout(fallbackToBrowser, (status?.tts_fallback_seconds ?? 10) * 1000);
      el.src = url;
      await el.play();
    } catch {
      fallbackToBrowser();
    }
  },

  stop() {
    stopAll();
    set({ speakingId: null, loading: false });
  },
}));
