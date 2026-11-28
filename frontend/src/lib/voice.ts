// 小灯配音（施工-游戏 §4.3）：场景课 / 闯关地图里小灯说的台词。
// 顺序：预合成 mp3（场景 JSON 里的 voice_url，/api/pack/{pack}/voice/{sha1}.mp3）→ /api/speech/tts（gpt-4o-mini-tts，学段语气）
// → 浏览器 speechSynthesis。同一时刻只播一段：新的一句先停掉旧的；开始播时停掉"读给我听"与演示朗读；实时通话开始前调 stopVoice()。
// 浏览器自动播放策略：没有用户手势时 play() 会被拒——这时只留字幕（不退到浏览器朗读，它同样会被拦）。
// useVoice().talking 给小灯张嘴动画用。

import { create } from "zustand";
import { api } from "@/lib/api";
import { onLampSpeak, speakInBrowser, useSpeech } from "@/lib/speech";
import { stopNarration } from "@/lib/narration";
import { plainLine } from "@/lib/game";

interface VoiceState {
  talking: boolean;
  /** 正在播的台词（字幕用） */
  text: string | null;
}

export const useVoice = create<VoiceState>(() => ({ talking: false, text: null }));

let audio: HTMLAudioElement | null = null;
let synth = false;
let token = 0;
let timer: ReturnType<typeof setTimeout> | null = null;
/** TTS URL 缓存（后端按文本落盘，URL 可复用一阵子） */
const ttsCache = new Map<string, { url: string; at: number }>();
const TTS_TTL = 5 * 60 * 1000;

function halt() {
  if (timer) clearTimeout(timer);
  timer = null;
  if (audio) {
    audio.onplaying = audio.onended = audio.onerror = null;
    audio.pause();
    audio.removeAttribute("src");
    audio.load();
    audio = null;
  }
  if (synth && typeof window !== "undefined" && "speechSynthesis" in window) window.speechSynthesis.cancel();
  synth = false;
}

export function stopVoice() {
  token++;
  halt();
  useVoice.setState({ talking: false, text: null });
}

// "读给我听"开始时停掉小灯台词
if (typeof window !== "undefined") onLampSpeak(() => stopVoice());

function playUrl(url: string, my: number, loadTimeoutMs: number): Promise<"ok" | "blocked" | "fail"> {
  return new Promise((resolve) => {
    if (my !== token) return resolve("ok");
    const el = new Audio();
    audio = el;
    el.preload = "auto";
    let started = false;
    timer = setTimeout(() => {
      if (!started && my === token) {
        halt();
        resolve("fail");
      }
    }, loadTimeoutMs);
    el.onplaying = () => {
      started = true;
      if (timer) clearTimeout(timer);
      timer = null;
      if (my === token) useVoice.setState({ talking: true });
    };
    el.onended = () => resolve("ok");
    el.onerror = () => {
      if (my === token) halt();
      resolve("fail");
    };
    el.src = url;
    el.play().catch((e: Error) => {
      if (my !== token) return resolve("ok");
      halt();
      resolve(e?.name === "NotAllowedError" ? "blocked" : "fail");
    });
  });
}

async function ttsUrl(text: string, profileId?: string | null): Promise<string | null> {
  const key = `${profileId ?? ""}|${text}`;
  const hit = ttsCache.get(key);
  if (hit && Date.now() - hit.at < TTS_TTL) return hit.url;
  try {
    const { url } = await api.tts(text, profileId ?? undefined);
    ttsCache.set(key, { url, at: Date.now() });
    return url;
  } catch {
    return null;
  }
}

/**
 * 小灯说一句：返回 Promise，读完（或被打断 / 失败）时 resolve。
 * voiceUrl 有就先播它；opts.tts=false 时不走后端合成（只预合成 → 浏览器）。
 */
export async function say(text: string, opts?: { voiceUrl?: string | null; profileId?: string | null; tts?: boolean }): Promise<void> {
  const clean = plainLine(text);
  stopVoice();
  if (!clean) return;
  const my = token;
  useSpeech.getState().stop();
  stopNarration(null, true);
  useVoice.setState({ text: clean });
  const done = () => {
    if (my === token) useVoice.setState({ talking: false });
  };
  if (opts?.voiceUrl) {
    const r = await playUrl(opts.voiceUrl, my, 4000);
    if (my !== token) return;
    if (r === "ok" || r === "blocked") return done();
  }
  if (opts?.tts !== false) {
    const url = await ttsUrl(clean, opts?.profileId);
    if (my !== token) return;
    if (url) {
      const r = await playUrl(url, my, 6000);
      if (my !== token) return;
      if (r === "ok" || r === "blocked") return done();
    }
  }
  if (my !== token) return;
  await new Promise<void>((resolve) => {
    synth = true;
    const ok = speakInBrowser(clean, () => resolve(), { rate: 1.05 });
    if (!ok) return resolve();
    useVoice.setState({ talking: true });
    // 无头浏览器里 speechSynthesis 可能永远不回调：按字数估一个上限
    timer = setTimeout(() => resolve(), (clean.length / 4.5) * 1000 + 3000);
  });
  if (my === token) {
    synth = false;
    done();
  }
}
