// 和小灯实时语音通话：浏览器 ↔ 后端 /api/realtime/ws（后端再中转到 OpenAI Realtime，浏览器不直连 OpenAI）。
// 协议见 backend/app/realtime/bridge.py 顶部：上行二进制帧 = PCM16 小端 24 kHz 单声道；下行 JSON 事件，audio.delta 是同格式的 base64。
//
// 采集：getUserMedia（回声消除 / 降噪 / 自动增益）→ AudioWorklet（不用已废弃的 ScriptProcessor）在音频线程里
//       把设备采样率（多为 48 kHz）线性插值降到 24 kHz、转 Int16，每 100 ms 发一帧。
// 播放：每个 audio 增量做成 24 kHz 的 AudioBuffer，按时间轴首尾相接排队（AudioContext 自己重采样到设备采样率），
//       不会有缝；记下每段回答（item_id）开始播放的时刻，插话时算出"已经播了多少毫秒"。
// 打断：上游 VAD 报 speech_started（学生开口）→ 立刻停掉本地所有排队的音频 + 告诉后端
//       {type: "interrupt", item_id, audio_end_ms}，后端发 response.cancel / conversation.item.truncate（文档的打断流程）。
// 演示：小灯调 show_demo 时后端发 artifact {artifact}（课程包现成演示），快照的 artifact 换成它（新的替换旧的），
//       artifactKey 每次 +1（同一个演示再放一次也从头播）；学生点"收起演示" → dismissArtifact()（只是藏起来），"展开演示" → restoreArtifact()。

import type { Artifact, Citation } from "@/lib/api";

export const REALTIME_RATE = 24000;
const FRAME_SAMPLES = 2400; // 100 ms

export type CallPhase = "connecting" | "listening" | "user" | "thinking" | "searching" | "speaking" | "ended" | "error";

export interface CallLine {
  id: string;
  role: "user" | "assistant";
  text: string;
  done: boolean;
  interrupted?: boolean;
  citations?: Citation[];
}

export interface CallSnapshot {
  phase: CallPhase;
  lines: CallLine[];
  muted: boolean;
  startedAt: number | null;
  maxSeconds: number;
  error: string | null;
  notice: string | null;
  endMessage: string | null;
  saved: number;
  /** 小灯在通话里放的演示（当前显示的那个）；null = 没有 / 已收起 */
  artifact: Artifact | null;
  /** 学生点了"收起演示"：演示还留着，可以再展开（新演示来了自动展开） */
  artifactHidden: boolean;
  /** 每收到一次 artifact 事件 +1：渲染时当 key，同一个演示再放也重新从头播 */
  artifactKey: number;
}

// 采集 worklet：设备采样率 → 24 kHz Int16，攒满 100 ms 发给主线程（转移 ArrayBuffer，不拷贝）
const WORKLET = `
class WmMicProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.ratio = sampleRate / ${REALTIME_RATE};
    this.pos = 0;
    this.prev = 0;
    this.out = new Int16Array(${FRAME_SAMPLES});
    this.n = 0;
  }
  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (!ch) return true;
    // 线性插值：虚拟序列 y[0] = 上一块最后一个样本，y[k] = ch[k-1]；pos 是 y 上的位置
    const r = this.ratio;
    const len = ch.length;
    let pos = this.pos;
    while (pos < len) {
      const i = Math.floor(pos);
      const frac = pos - i;
      const a = i === 0 ? this.prev : ch[i - 1];
      const v = a + (ch[i] - a) * frac;
      const s = v > 1 ? 1 : v < -1 ? -1 : v;
      this.out[this.n++] = s < 0 ? s * 0x8000 : s * 0x7fff;
      if (this.n === this.out.length) {
        this.port.postMessage(this.out.buffer, [this.out.buffer]);
        this.out = new Int16Array(${FRAME_SAMPLES});
        this.n = 0;
      }
      pos += r;
    }
    this.pos = pos - len;
    this.prev = ch[len - 1];
    return true;
  }
}
registerProcessor("wm-mic", WmMicProcessor);
`;

function b64ToInt16(b64: string): Int16Array {
  const bin = atob(b64);
  const n = bin.length >> 1;
  const out = new Int16Array(n);
  for (let i = 0; i < n; i++) {
    const lo = bin.charCodeAt(i * 2);
    const hi = bin.charCodeAt(i * 2 + 1);
    out[i] = (hi << 8) | lo;
  }
  return out;
}

/** 这个页面能不能打实时电话：安全上下文 + getUserMedia + AudioWorklet + WebSocket；能打返回 null */
export function callBlockedReason(): string | null {
  if (typeof window === "undefined") return null;
  if (!window.isSecureContext) return "通话要用 https 或 localhost 打开（需要麦克风）";
  if (!navigator.mediaDevices?.getUserMedia) return "这个浏览器不能使用麦克风";
  if (typeof AudioWorkletNode === "undefined" || !("WebSocket" in window)) return "这个浏览器不支持实时通话";
  return null;
}

type Listener = (s: CallSnapshot) => void;

export class RealtimeCall {
  private ws: WebSocket | null = null;
  private ctx: AudioContext | null = null;
  private stream: MediaStream | null = null;
  private mic: AudioWorkletNode | null = null;
  private source: MediaStreamAudioSourceNode | null = null;
  private out: GainNode | null = null;
  private playing = new Set<AudioBufferSourceNode>();
  private playEnd = 0; // 排队音频的结束时刻（ctx 时间）
  private itemStart = new Map<string, number>(); // item_id → 开始播放的 ctx 时间
  private itemDur = new Map<string, number>(); // item_id → 已排队的总秒数
  private currentItem: string | null = null;
  private pendingCitations: Citation[] = [];
  private responseActive = false;
  private searching = false;
  private userSpeaking = false;
  private timer: number | null = null;
  private closed = false;
  private listeners = new Set<Listener>();
  private snap: CallSnapshot = {
    phase: "connecting",
    lines: [],
    muted: false,
    startedAt: null,
    maxSeconds: 0,
    error: null,
    notice: null,
    endMessage: null,
    saved: 0,
    artifact: null,
    artifactHidden: false,
    artifactKey: 0,
  };

  constructor(private sessionId: string, private onSessionMissing?: (id: string) => void) {}

  subscribe(fn: Listener): () => void {
    this.listeners.add(fn);
    fn(this.snap);
    return () => this.listeners.delete(fn);
  }

  get snapshot() {
    return this.snap;
  }

  private set(patch: Partial<CallSnapshot>) {
    this.snap = { ...this.snap, ...patch };
    for (const fn of this.listeners) fn(this.snap);
  }

  private upsertLine(id: string, role: CallLine["role"], f: (l: CallLine) => CallLine) {
    const lines = this.snap.lines.slice();
    const i = lines.findIndex((l) => l.id === id);
    const base: CallLine = i >= 0 ? lines[i] : { id, role, text: "", done: false };
    const next = f(base);
    if (i >= 0) lines[i] = next;
    else lines.push(next);
    this.set({ lines: lines.slice(-30) });
  }

  // ---------------------------------------------------------------- 开始 / 结束
  async start(): Promise<void> {
    const blocked = callBlockedReason();
    if (blocked) return this.fail(blocked);
    // AudioContext 在点击的同一轮里同步创建（iOS Safari 只有用户手势里建的才能出声），再去要麦克风
    try {
      const Ctx = window.AudioContext ?? (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
      this.ctx = new Ctx({ latencyHint: "interactive" });
      void this.ctx.resume().catch(() => undefined);
    } catch {
      return this.fail("浏览器的音频功能启动失败");
    }
    try {
      this.stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
      });
    } catch {
      return this.fail("没有拿到麦克风权限，请在浏览器里允许使用麦克风");
    }
    if (this.closed) return this.cleanup();
    try {
      const ctx = this.ctx;
      if (!ctx) return this.cleanup();
      if (ctx.state === "suspended") await ctx.resume();
      const url = URL.createObjectURL(new Blob([WORKLET], { type: "application/javascript" }));
      try {
        await ctx.audioWorklet.addModule(url);
      } finally {
        URL.revokeObjectURL(url);
      }
      this.out = ctx.createGain();
      this.out.connect(ctx.destination);
    } catch {
      return this.fail("浏览器的音频功能启动失败");
    }
    if (this.closed) return this.cleanup();

    const proto = window.location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${proto}://${window.location.host}/api/realtime/ws?session_id=${encodeURIComponent(this.sessionId)}`);
    ws.binaryType = "arraybuffer";
    this.ws = ws;
    ws.onmessage = (e) => {
      if (typeof e.data !== "string") return;
      try {
        this.onEvent(JSON.parse(e.data));
      } catch {
        /* 忽略坏消息 */
      }
    };
    ws.onclose = () => {
      if (this.snap.phase !== "ended" && this.snap.phase !== "error") this.fail("连接断开了");
      this.cleanup();
    };
    ws.onerror = () => {
      /* onclose 会接着来 */
    };
  }

  /** 挂断：通知后端（它会落库、回 ended 再关连接）；后端没回就 3 s 后自己关 */
  hangup() {
    if (this.closed) return;
    this.stopPlayback();
    if (this.ws?.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({ type: "hangup" }));
      window.setTimeout(() => this.cleanup(), 3000);
    } else {
      this.set({ phase: "ended", endMessage: "通话已结束" });
      this.cleanup();
    }
  }

  setMuted(muted: boolean) {
    this.set({ muted });
    this.stream?.getAudioTracks().forEach((t) => (t.enabled = !muted));
    if (this.ws?.readyState === WebSocket.OPEN) this.ws.send(JSON.stringify({ type: "mute", muted }));
  }

  /** 收起通话里的演示（只是不显示，通话照常） */
  /** 展开刚才收起的演示（重新从头播） */
  restoreArtifact() {
    if (this.snap.artifact && this.snap.artifactHidden) this.set({ artifactHidden: false });
  }

  dismissArtifact() {
    if (this.snap.artifact && !this.snap.artifactHidden) this.set({ artifactHidden: true });
  }

  /** 学生点"打断"：停掉本地播放并让后端取消 / 截断当前回答 */
  interrupt() {
    const wasPlaying = this.isPlaying();
    this.cutPlayback(); // 正在播：发带 item_id / audio_end_ms 的 interrupt
    if (!wasPlaying && this.responseActive && this.ws?.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({ type: "interrupt" })); // 还没出声（在想 / 在查）：只取消回答
    }
  }

  private fail(message: string) {
    this.set({ phase: "error", error: message });
    this.cleanup();
  }

  private cleanup() {
    if (this.closed && !this.ws && !this.ctx) return;
    this.closed = true;
    if (this.timer !== null) window.clearInterval(this.timer);
    this.timer = null;
    try {
      this.mic?.port.close();
      this.mic?.disconnect();
      this.source?.disconnect();
    } catch {
      /* 已经断开 */
    }
    this.stream?.getTracks().forEach((t) => t.stop());
    this.stream = null;
    this.stopPlayback();
    const ws = this.ws;
    this.ws = null;
    if (ws && ws.readyState <= WebSocket.OPEN) {
      try {
        ws.close(1000);
      } catch {
        /* 忽略 */
      }
    }
    void this.ctx?.close().catch(() => undefined);
    this.ctx = null;
  }

  // ---------------------------------------------------------------- 采集
  private startMic() {
    if (!this.ctx || !this.stream || this.mic) return;
    this.source = this.ctx.createMediaStreamSource(this.stream);
    this.mic = new AudioWorkletNode(this.ctx, "wm-mic", { numberOfInputs: 1, numberOfOutputs: 0, channelCount: 1 });
    this.mic.port.onmessage = (e: MessageEvent<ArrayBuffer>) => {
      if (this.snap.muted || this.ws?.readyState !== WebSocket.OPEN) return;
      this.ws.send(e.data);
    };
    this.source.connect(this.mic);
  }

  // ---------------------------------------------------------------- 播放
  private enqueue(itemId: string, b64: string) {
    const ctx = this.ctx;
    if (!ctx || !this.out || !b64) return;
    const pcm = b64ToInt16(b64);
    if (pcm.length === 0) return;
    const buf = ctx.createBuffer(1, pcm.length, REALTIME_RATE);
    const ch = buf.getChannelData(0);
    for (let i = 0; i < pcm.length; i++) ch[i] = pcm[i] / 0x8000;
    const src = ctx.createBufferSource();
    src.buffer = buf;
    src.connect(this.out);
    const at = Math.max(this.playEnd, ctx.currentTime + 0.06);
    if (!this.itemStart.has(itemId)) this.itemStart.set(itemId, at);
    this.itemDur.set(itemId, (this.itemDur.get(itemId) ?? 0) + buf.duration);
    this.currentItem = itemId;
    src.start(at);
    this.playEnd = at + buf.duration;
    this.playing.add(src);
    src.onended = () => this.playing.delete(src);
  }

  private isPlaying() {
    return !!this.ctx && this.ctx.currentTime < this.playEnd - 0.02;
  }

  private stopPlayback() {
    for (const s of this.playing) {
      try {
        s.stop();
      } catch {
        /* 已经停了 */
      }
    }
    this.playing.clear();
    this.playEnd = this.ctx?.currentTime ?? 0;
  }

  /** 停播并把"这段回答实际播了多少毫秒"告诉后端（conversation.item.truncate 用） */
  private cutPlayback() {
    const ctx = this.ctx;
    const item = this.currentItem;
    if (ctx && item && this.isPlaying()) {
      const start = this.itemStart.get(item) ?? ctx.currentTime;
      const dur = this.itemDur.get(item) ?? 0;
      const ms = Math.round(Math.min(Math.max(0, ctx.currentTime - start), dur) * 1000);
      if (this.ws?.readyState === WebSocket.OPEN) this.ws.send(JSON.stringify({ type: "interrupt", item_id: item, audio_end_ms: ms }));
      this.upsertLine(item, "assistant", (l) => ({ ...l, interrupted: true }));
    }
    this.stopPlayback();
    this.currentItem = null;
  }

  // ---------------------------------------------------------------- 状态
  private tick = () => {
    if (this.closed) return;
    const p = this.snap.phase;
    if (p === "ended" || p === "error" || p === "connecting") return;
    let next: CallPhase;
    if (this.userSpeaking) next = "user";
    else if (this.isPlaying()) next = "speaking";
    else if (this.searching) next = "searching";
    else if (this.responseActive) next = "thinking";
    else next = "listening";
    if (next !== p) this.set({ phase: next });
  };

  private onEvent(ev: Record<string, unknown>) {
    const t = ev.type as string;
    const id = (ev.item_id as string) ?? "";
    switch (t) {
      case "ready":
        this.set({ phase: "listening", startedAt: Date.now(), maxSeconds: Number(ev.max_seconds) || 0 });
        this.startMic();
        this.timer = window.setInterval(this.tick, 100);
        break;
      case "speech_started":
        this.userSpeaking = true;
        this.cutPlayback(); // 学生插话：先停本地播放
        this.upsertLine(id, "user", (l) => l);
        this.tick();
        break;
      case "speech_stopped":
        this.userSpeaking = false;
        this.tick();
        break;
      case "user_transcript_delta":
        this.upsertLine(id, "user", (l) => ({ ...l, text: l.text + String(ev.delta ?? "") }));
        break;
      case "user_transcript":
        if (ev.failed || !ev.text) {
          this.upsertLine(id, "user", (l) => ({ ...l, text: l.text || "（没听清）", done: true }));
        } else {
          this.upsertLine(id, "user", (l) => ({ ...l, text: String(ev.text), done: true }));
        }
        break;
      case "response_started":
        this.responseActive = true;
        break;
      case "assistant_item": {
        const cites = this.pendingCitations;
        this.pendingCitations = [];
        this.upsertLine(id, "assistant", (l) => ({ ...l, citations: cites.length ? cites : l.citations }));
        break;
      }
      case "audio":
        this.enqueue(id, String(ev.delta ?? ""));
        break;
      case "assistant_transcript_delta":
        this.upsertLine(id, "assistant", (l) => ({ ...l, text: l.text + String(ev.delta ?? "") }));
        break;
      case "assistant_transcript":
        this.upsertLine(id, "assistant", (l) => ({ ...l, text: String(ev.text ?? l.text), done: true }));
        break;
      case "response_done":
        this.responseActive = false;
        break;
      case "tool":
        this.searching = ev.status === "start";
        this.tick();
        break;
      case "citation":
        if (ev.citation) this.pendingCitations.push(ev.citation as Citation);
        break;
      case "artifact": {
        const a = ev.artifact as Artifact | undefined;
        if (a && typeof a === "object" && typeof a.id === "string" && a.kind === "html" && a.html) {
          this.set({ artifact: a, artifactHidden: false, artifactKey: this.snap.artifactKey + 1 });
        }
        break;
      }
      case "notice":
        this.set({ notice: String(ev.text ?? "") });
        break;
      case "error":
        if (ev.fatal) {
          // 后端在课程包加载失败时也用 not_found / 4404，需区分具体原因
          if (ev.code === "not_found" && ev.message === "会话不存在") this.onSessionMissing?.(this.sessionId);
          this.set({ phase: "error", error: String(ev.message ?? "出错了") });
        } else this.set({ notice: String(ev.message ?? "") });
        break;
      case "ended":
        this.set({
          phase: this.snap.phase === "error" ? "error" : "ended",
          endMessage: String(ev.message ?? "通话已结束"),
          saved: Number(ev.saved) || 0,
        });
        this.cleanup();
        break;
    }
  }
}
