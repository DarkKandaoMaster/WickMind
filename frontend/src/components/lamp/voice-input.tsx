"use client";

// 问小灯的语音输入（从初赛版 components/chat/composer.tsx 抽出来的录音交互，样式按方格纸重做）。
// 只在 profile.modalities 含 voice 时由 lamp-panel 的输入区用上；后端走 lib/speech.ts（Recorder + POST /api/speech/asr）。
// - 两种手势：按住说话（松开结束）/ 点一下开始、再点一下结束（按压不到 300 ms 算"点一下"）；键盘 Enter / 空格 = 点按切换。
// - 两种模式：voice_first 的学段默认"按住说话"大按钮（墨色实心，录音中琥珀 + 脉冲），识别完直接发送、带 voice:true（回答完自动朗读）；
//   其它学段默认键盘 + 输入框旁的麦克风小按钮，识别结果只追加进输入框，由学生自己按发送。
//   voice_first 学段可以在两种模式间切换，选择按学段记在本机 localStorage `wickmind.talk.<profile>`（"1" / "0"）。
// - 录音要安全上下文（https 或 localhost）：不是安全上下文 / 浏览器不支持时按钮禁用，悬停提示原因，也不进"按住说话"模式。
// - 录音期间换了会话：取消录音；识别结果回来时会话已经变了就丢弃（不串台）。

import { useCallback, useEffect, useRef, useState, type MouseEvent, type PointerEvent, type ReactNode } from "react";
import { Keyboard, LoaderCircle, Mic } from "lucide-react";
import { api } from "@/lib/api";
import { Recorder, canRecord, useSpeech } from "@/lib/speech";
import { cn } from "@/lib/utils";

type VoiceState = "idle" | "starting" | "recording" | "transcribing";

/** 按住不到这么久就松开 = "点一下" */
const TAP_MS = 300;
/** 录音短于这个时长直接丢弃 */
const MIN_RECORD_MS = 500;
const MAX_RECORD_SECONDS = 60;

/** 把识别出来的话接到输入框已有文字末尾：已有文字且末尾不是空白 / 标点时补一个空格 */
export function appendTranscript(prev: string, spoken: string): string {
  if (!prev) return spoken;
  return /[\s\p{P}]$/u.test(prev) ? prev + spoken : `${prev} ${spoken}`;
}

/** 这个页面能不能录音：安全上下文 + 浏览器支持；返回不能录的原因（能录为 null）。SSR 阶段按"能"处理，挂载后再判 */
export function useMicBlocked(): string | null {
  const [reason, setReason] = useState<string | null>(null);
  useEffect(() => {
    if (!window.isSecureContext) setReason("录音需要 https 或 localhost 打开");
    else if (!canRecord()) setReason("这个浏览器不支持录音");
    else setReason(null);
  }, []);
  return reason;
}

/** "按住说话 / 键盘"模式：只对 voice_first 学段有意义；按学段记在本机 */
export function useTalkMode(profileId: string | null | undefined, voiceFirst: boolean): [boolean, (on: boolean) => void] {
  const key = `wickmind.talk.${profileId ?? ""}`;
  const [on, setOn] = useState(voiceFirst);
  useEffect(() => {
    let saved: string | null = null;
    try {
      saved = window.localStorage.getItem(key);
    } catch {
      /* 隐私模式 */
    }
    setOn(saved === "1" ? true : saved === "0" ? false : voiceFirst);
  }, [key, voiceFirst]);
  const set = useCallback(
    (v: boolean) => {
      setOn(v);
      try {
        window.localStorage.setItem(key, v ? "1" : "0");
      } catch {
        /* 隐私模式 */
      }
    },
    [key],
  );
  return [on, set];
}

export interface VoiceController {
  state: VoiceState;
  /** 界面上正按着麦克风（按住说话中） */
  holding: boolean;
  clock: string;
  error: string | null;
  asrReady: boolean;
  /** 录音中 / 正在打开麦克风 */
  live: boolean;
  /** 按钮上要挂的指针 / 键盘事件与 aria */
  handlers: {
    onPointerDown: (e: PointerEvent<HTMLButtonElement>) => void;
    onPointerUp: () => void;
    onPointerCancel: () => void;
    onPointerLeave: () => void;
    onClick: (e: MouseEvent<HTMLButtonElement>) => void;
    onContextMenu: (e: MouseEvent) => void;
    disabled: boolean;
    "aria-label": string;
    "aria-pressed": boolean;
  };
  /** 输入区下方的一行提示（null = 不显示） */
  hint: string | null;
  cancel: () => void;
}

/**
 * 录音控制：direct = 识别完直接发送（按住说话模式），否则把文字交给 onTranscript 追加进输入框。
 * blocked 非空时（不是安全上下文等）按钮禁用。
 */
export function useVoiceInput({
  sessionId,
  disabled,
  streaming,
  direct,
  blocked,
  onTranscript,
  onSendVoice,
}: {
  sessionId?: string | null;
  disabled?: boolean;
  streaming?: boolean;
  direct: boolean;
  blocked: string | null;
  onTranscript: (text: string) => void;
  onSendVoice: (text: string) => void;
}): VoiceController {
  const [state, setState] = useState<VoiceState>("idle");
  const [seconds, setSeconds] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [holding, setHolding] = useState(false);
  const recorder = useRef<Recorder | null>(null);
  const hold = useRef<{ at: number } | null>(null);
  const live = useRef(false);
  const asrReady = useSpeech((s) => s.status?.ready ?? false);
  const fetchStatus = useSpeech((s) => s.fetchStatus);
  const stopSpeech = useSpeech((s) => s.stop);

  // 回调放进 ref：识别要几秒，期间父组件重渲染不影响
  const cb = useRef({ onTranscript, onSendVoice });
  useEffect(() => {
    cb.current = { onTranscript, onSendVoice };
  }, [onTranscript, onSendVoice]);

  // 进来先问一次 ASR 模型好了没有；没好就继续问（前 30 s 每 1 s，之后每 3 s），出错或好了就停
  useEffect(() => {
    if (blocked) return;
    let timer: ReturnType<typeof setTimeout> | null = null;
    let alive = true;
    const t0 = Date.now();
    const poll = async () => {
      const s = await fetchStatus();
      if (!alive || s?.ready || s?.error) return;
      timer = setTimeout(poll, Date.now() - t0 < 30_000 ? 1000 : 3000);
    };
    void poll();
    return () => {
      alive = false;
      if (timer) clearTimeout(timer);
    };
  }, [fetchStatus, blocked]);

  useEffect(() => {
    if (state !== "recording") return;
    setSeconds(0);
    const t = setInterval(() => setSeconds((n) => n + 1), 1000);
    return () => clearInterval(t);
  }, [state]);

  // 会话 id：发起录音时记一份，识别结果回来时对一下
  const sessionRef = useRef(sessionId);
  const originRef = useRef(sessionId);
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      recorder.current?.cancel();
    };
  }, []);

  const cancel = useCallback(() => {
    recorder.current?.cancel();
    recorder.current = null;
    live.current = false;
    hold.current = null;
    setHolding(false);
    setState("idle");
  }, []);

  // 换会话：正在录的音跟新会话没关系了，一律取消并清零
  useEffect(() => {
    sessionRef.current = sessionId;
    cancel();
    setError(null);
  }, [sessionId, cancel]);

  const begin = async () => {
    setError(null);
    if (blocked) {
      setError(blocked);
      hold.current = null;
      setHolding(false);
      return;
    }
    stopSpeech();
    originRef.current = sessionRef.current;
    const r = new Recorder();
    recorder.current = r;
    live.current = false;
    setState("starting");
    try {
      await r.start();
      if (recorder.current !== r) return;
      live.current = true;
      setState("recording");
    } catch {
      if (recorder.current !== r) return;
      recorder.current = null;
      hold.current = null;
      setHolding(false);
      setState("idle");
      setError("打不开麦克风，检查一下权限");
    }
  };

  const finish = async () => {
    const r = recorder.current;
    if (!r || !live.current) return;
    const origin = originRef.current;
    const sendDirectly = direct;
    recorder.current = null;
    live.current = false;
    hold.current = null;
    setHolding(false);
    if (r.elapsed < MIN_RECORD_MS) {
      r.cancel();
      setState("idle");
      setError("说话时间太短");
      return;
    }
    setState("transcribing");
    try {
      const file = await r.stop();
      const res = await api.asr(file);
      const t = res.text.trim();
      if (!mounted.current || sessionRef.current !== origin) return;
      if (!t) setError("没听清，再说一次？");
      else if (sendDirectly) cb.current.onSendVoice(t);
      else cb.current.onTranscript(t);
    } catch (e) {
      if (mounted.current) setError((e as Error).message.includes("Permission") ? "没有麦克风权限" : "识别失败，再试一次");
    } finally {
      if (mounted.current && recorder.current === null) setState("idle");
    }
  };

  // 录音超过 60 s 自动结束
  useEffect(() => {
    if (state === "recording" && seconds >= MAX_RECORD_SECONDS) void finish();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [seconds, state]);

  // 小灯生成中：按住说话会直接发送，所以不让开始；键盘模式录完只是填输入框，照常允许
  const canStart = state === "idle" && !disabled && !blocked && !(direct && streaming);

  const onPointerDown = (e: PointerEvent<HTMLButtonElement>) => {
    if (e.button !== 0) return;
    e.preventDefault();
    if (state === "recording" && !hold.current) {
      void finish();
      return;
    }
    if (!canStart) return;
    try {
      e.currentTarget.setPointerCapture(e.pointerId);
    } catch {
      /* 不支持也没关系，pointerleave 兜底 */
    }
    hold.current = { at: performance.now() };
    setHolding(true);
    void begin();
  };
  const onRelease = () => {
    const h = hold.current;
    if (!h) return;
    hold.current = null;
    setHolding(false);
    // 按得很短，或者麦克风还没打开（比如正弹权限框）→ 当作"点一下"，继续录，等下一次点击停止
    if (performance.now() - h.at < TAP_MS || !live.current) return;
    void finish();
  };
  const onClick = (e: MouseEvent<HTMLButtonElement>) => {
    if (e.detail !== 0) return; // 指针点击已在 pointerdown / up 里处理
    if (state === "recording") void finish();
    else if (canStart) void begin();
  };

  const clock = `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
  const holdingNow = holding && (state === "starting" || state === "recording");
  const transcribing = asrReady ? "识别中…" : "识别中…（语音识别模型还在加载，稍等一下）";
  const label = blocked
    ? blocked
    : holdingNow
      ? direct
        ? "松开发送"
        : "松开结束，文字会填进输入框"
      : state === "recording"
        ? "点一下停止"
        : state === "starting"
          ? "正在打开麦克风…"
          : state === "transcribing"
            ? transcribing
            : "按住说话，或点一下开始录音";
  const hint = error
    ? error
    : holdingNow
      ? direct
        ? "我在听……松开就发送"
        : "我在听……松开后文字会填进输入框"
      : state === "recording"
        ? `我在听……说完再点一下 ${clock}`
        : state === "starting"
          ? "正在打开麦克风…"
          : state === "transcribing"
            ? transcribing
            : direct && !blocked
              ? asrReady
                ? "说完松开，小灯会把回答读给你听"
                : "语音识别准备中，可以先按住说话"
              : null;

  return {
    state,
    holding: holdingNow,
    clock,
    error,
    asrReady,
    live: state === "recording" || state === "starting",
    handlers: {
      onPointerDown,
      onPointerUp: onRelease,
      onPointerCancel: onRelease,
      onPointerLeave: onRelease,
      onClick,
      onContextMenu: (e) => e.preventDefault(),
      disabled: !!blocked || !!disabled || state === "transcribing" || (state === "idle" && !!streaming && direct),
      "aria-label": label,
      "aria-pressed": state === "recording" || state === "starting",
    },
    hint,
    cancel,
  };
}

/** 琥珀脉冲圈（录音中）：叠在按钮底下 */
function Pulse({ className }: { className?: string }) {
  return <span aria-hidden className={cn("pointer-events-none absolute inset-0 animate-ping rounded-[inherit] bg-amber opacity-40 motion-reduce:hidden", className)} />;
}

function MicGlyph({ state, size = 18 }: { state: VoiceState; size?: number }) {
  return state === "transcribing" ? (
    <LoaderCircle className="animate-spin" style={{ width: size, height: size }} aria-hidden />
  ) : (
    <Mic style={{ width: size, height: size }} aria-hidden />
  );
}

/** 输入框旁的麦克风小按钮（40×40）：空闲白底描边，录音中琥珀实心墨色图标 + 脉冲；按住时右侧显示计时 */
export function MicButton({ voice, blocked }: { voice: VoiceController; blocked: string | null }) {
  const rec = voice.live;
  return (
    <span className="relative inline-flex shrink-0" title={blocked ?? (voice.state === "idle" ? "按住说话，或点一下开始录音" : undefined)}>
      <button
        type="button"
        {...voice.handlers}
        className={cn(
          "relative inline-flex h-10 shrink-0 cursor-pointer touch-none select-none items-center justify-center gap-1.5 rounded-full border transition-colors [-webkit-touch-callout:none] disabled:pointer-events-none disabled:cursor-default disabled:opacity-45",
          voice.holding ? "px-3" : "w-10",
          rec ? "border-amber bg-amber text-ink" : "border-btn-line bg-panel text-ink-2 hover:bg-chip hover:text-ink",
        )}
      >
        {voice.state === "recording" && <Pulse />}
        <span className="relative inline-flex items-center gap-1.5">
          <MicGlyph state={voice.state} />
          {voice.holding && <span className="font-mono text-[12px] tabular-nums">{voice.state === "recording" ? voice.clock : "0:00"}</span>}
        </span>
      </button>
    </span>
  );
}

/** voice_first 学段的"按住说话"条：左键盘切换 + 右大按钮（墨色实心白字，录音中琥珀墨字 + 脉冲） */
export function HoldToTalk({ voice, onKeyboard, trailing }: { voice: VoiceController; onKeyboard: () => void; trailing?: ReactNode }) {
  const rec = voice.live;
  const text = voice.holding
    ? `松开发送 ${voice.state === "recording" ? voice.clock : "0:00"}`
    : voice.state === "recording"
      ? `点一下停止 ${voice.clock}`
      : voice.state === "starting"
        ? "正在打开麦克风…"
        : voice.state === "transcribing"
          ? "识别中…"
          : voice.asrReady
            ? "按住说话"
            : "语音识别准备中，可以先说";
  return (
    <div className="flex items-center gap-2">
      <button
        type="button"
        aria-label="改用键盘输入"
        title="改用键盘输入"
        onClick={() => {
          voice.cancel();
          onKeyboard();
        }}
        className="inline-flex size-11 shrink-0 cursor-pointer items-center justify-center rounded-lg border border-btn-line bg-panel text-ink-2 hover:bg-chip hover:text-ink"
      >
        <Keyboard className="size-[18px]" aria-hidden />
      </button>
      <button
        type="button"
        {...voice.handlers}
        className={cn(
          "relative flex h-11 min-w-0 flex-1 cursor-pointer touch-none select-none items-center justify-center gap-2 rounded-lg border-0 text-[15px] font-bold tracking-[0.06em] transition-colors [-webkit-touch-callout:none] disabled:pointer-events-none disabled:opacity-50",
          rec ? "bg-amber text-ink" : "bg-ink text-white hover:bg-[#0e1628]",
        )}
      >
        {voice.state === "recording" && <Pulse className="opacity-30" />}
        <span className="relative inline-flex min-w-0 items-center gap-2">
          <MicGlyph state={voice.state} />
          <span className="truncate tabular-nums">{text}</span>
        </span>
      </button>
      {trailing}
    </div>
  );
}
