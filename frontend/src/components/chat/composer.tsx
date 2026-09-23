"use client";

import { useEffect, useRef, useState, type KeyboardEvent, type MouseEvent, type PointerEvent } from "react";
import { Loader2, Mic, SendHorizontal, Square } from "lucide-react";
import { cn } from "@/lib/utils";
import { api } from "@/lib/api";
import { Recorder, canRecord, useSpeech } from "@/lib/speech";

interface Props {
  disabled?: boolean;
  streaming?: boolean;
  /** profile 开了 voice 才显示语音按钮 */
  voice?: boolean;
  placeholder?: string;
  /** home = 首页空态里那只大输入框（自己不带外边距、两行高、进来就聚焦） */
  variant?: "chat" | "home";
  autoFocus?: boolean;
  /**
   * 当前所属会话 id；首页（还没有会话）传 null/undefined。
   * 录音跨越会话切换时用来判断"这段录音还是不是发起时那个会话的"，
   * 组件本身在切会话时不会卸载，状态要靠这个 prop 变化来兜底清理。
   */
  sessionId?: string | null;
  onSend: (text: string, opts?: { voice?: boolean }) => void;
  onStop?: () => void;
}

type VoiceState = "idle" | "starting" | "recording" | "transcribing";

/** 按住不到这么久就松开 = "点一下"（切换模式：点一下开始，再点一下停止） */
const TAP_MS = 300;
/** 录音短于这个时长直接丢弃，不发 ASR */
const MIN_RECORD_MS = 500;
const MAX_RECORD_SECONDS = 60;

/**
 * 输入框：surface + border，两行结构（文字 / 工具行）；focus 边框 primary + 3px soft 环；
 * 发送按钮 38px 圆、暖光底，空输入时熄灭；生成中右侧换成"停止"，输入框不禁用（可以先打字）。
 */
export function Composer({ disabled, streaming, voice, placeholder, variant = "chat", autoFocus, sessionId, onSend, onStop }: Props) {
  const home = variant === "home";
  const [text, setText] = useState("");
  const ref = useRef<HTMLTextAreaElement>(null);
  const [voiceState, setVoiceState] = useState<VoiceState>("idle");
  const [seconds, setSeconds] = useState(0);
  const [voiceError, setVoiceError] = useState<string | null>(null);
  const recorder = useRef<Recorder | null>(null);
  const asrReady = useSpeech((s) => s.status?.ready ?? false);
  const fetchStatus = useSpeech((s) => s.fetchStatus);

  // 开了 voice 的学段：进来先问一次 ASR 模型是否加载好（没好就每 3 s 再问）
  useEffect(() => {
    if (!voice) return;
    let timer: ReturnType<typeof setTimeout> | null = null;
    let alive = true;
    const poll = async () => {
      const s = await fetchStatus();
      if (alive && !s?.ready && !s?.error) timer = setTimeout(poll, 3000);
    };
    void poll();
    return () => {
      alive = false;
      if (timer) clearTimeout(timer);
    };
  }, [voice, fetchStatus]);

  useEffect(() => {
    if (voiceState !== "recording") return;
    setSeconds(0);
    const t = setInterval(() => setSeconds((n) => n + 1), 1000);
    return () => clearInterval(t);
  }, [voiceState]);

  // 麦克风两种手势：按住说话（松开就识别发送）/ 点一下开始、再点一下停止。
  // hold = 当前这次按压；holding = 界面上显示"松开发送"；live = 录音真的开始了（getUserMedia 已返回）
  const hold = useRef<{ at: number } | null>(null);
  const live = useRef(false);
  const [holding, setHolding] = useState(false);

  // 录音期间会话可能被切走：sessionIdRef 始终追踪"现在"的会话 id，
  // originSessionIdRef 记录"发起这次录音时"的会话 id，finishRecording 靠两者对比判断录音是不是发错了会话。
  const sessionIdRef = useRef(sessionId);
  useEffect(() => {
    sessionIdRef.current = sessionId;
  }, [sessionId]);
  const originSessionIdRef = useRef(sessionId);

  // 卸载时别把麦克风留着；mountedRef 让识别中途卸载（如首页已跳走）的那次结果不再发送
  const mountedRef = useRef(true);
  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      recorder.current?.cancel();
    };
  }, []);

  // Composer 切会话时不会卸载（同一个组件实例被复用），录音相关状态必须靠这个 effect 兜底清理：
  // 一旦 sessionId 变了，正在录的音跟新会话已经没关系，强制取消并把交互状态清零——
  // 哪怕此刻正处于"按住说话"的中途（麦克风按钮的 disabled 可能在切会话瞬间跟着变化，
  // 导致 pointerup 被吞掉、hold/holding 卡死悬空），这里也要把它们归零，不能有例外分支。
  useEffect(() => {
    recorder.current?.cancel();
    recorder.current = null;
    live.current = false;
    hold.current = null;
    setHolding(false);
    setVoiceState("idle");
    setVoiceError(null);
  }, [sessionId]);

  const beginRecording = async () => {
    setVoiceError(null);
    if (!canRecord()) {
      setVoiceError("这个浏览器不支持录音");
      hold.current = null;
      setHolding(false);
      return;
    }
    // 记下这次录音发起时所在的会话；结束时若会话已经变了，识别结果要整段丢弃
    originSessionIdRef.current = sessionId;
    const r = new Recorder();
    recorder.current = r;
    live.current = false;
    setVoiceState("starting");
    try {
      await r.start();
      if (recorder.current !== r) return; // 期间被取消了
      live.current = true;
      setVoiceState("recording");
    } catch {
      if (recorder.current !== r) return;
      recorder.current = null;
      hold.current = null;
      setHolding(false);
      setVoiceState("idle");
      setVoiceError("打不开麦克风，检查一下权限");
    }
  };

  // 结束录音 → 识别 → 直接发送（对话式语音，不用再按发送）
  const finishRecording = async () => {
    const r = recorder.current;
    if (!r || !live.current) return;
    // 发起录音时所在的会话；识别结果出来时要跟"现在"的会话对一下，对不上就不能发
    const originSessionId = originSessionIdRef.current;
    recorder.current = null;
    live.current = false;
    hold.current = null;
    setHolding(false);
    if (r.elapsed < MIN_RECORD_MS) {
      r.cancel();
      setVoiceState("idle");
      setVoiceError("说话时间太短");
      return;
    }
    setVoiceState("transcribing");
    try {
      const file = await r.stop();
      const res = await api.asr(file);
      const t = res.text.trim();
      // 识别这几百毫秒到几秒里，用户可能已经切到别的会话了：这条语音是发给发起时那个会话的，
      // 会话变了就只能丢掉，不能顺着 store 当前的 session 发到新会话里去（"录音跨会话串台"）
      if (!mountedRef.current) return; // 识别期间组件已卸载：不发、也不再 setState
      if (sessionIdRef.current !== originSessionId) {
        console.warn("[Composer] 会话已切换，丢弃本次录音识别结果", { originSessionId, currentSessionId: sessionIdRef.current, text: t });
        return;
      }
      if (t) onSend(t, { voice: true });
      else setVoiceError("没听清，再说一次？");
    } catch (e) {
      if (mountedRef.current) setVoiceError((e as Error).message.includes("Permission") ? "没有麦克风权限" : "识别失败，再试一次");
    } finally {
      // 识别期间用户可能已经开始了新一轮录音（recorder.current 已有值），这时别把它的状态冲回 idle
      if (mountedRef.current && recorder.current === null) setVoiceState("idle");
    }
  };

  const canStart = voiceState === "idle" && !streaming && !disabled && asrReady;

  const onMicPointerDown = (e: PointerEvent<HTMLButtonElement>) => {
    if (e.button !== 0) return;
    e.preventDefault();
    // 点按模式录音中：再点一下 = 停止
    if (voiceState === "recording" && !hold.current) {
      void finishRecording();
      return;
    }
    if (!canStart) return;
    try {
      e.currentTarget.setPointerCapture(e.pointerId); // 拖出按钮也能收到 pointerup
    } catch {
      /* 个别环境不支持也没关系，pointerleave 兜底 */
    }
    hold.current = { at: performance.now() };
    setHolding(true);
    void beginRecording();
  };

  // pointerup / pointercancel / 指针离开按钮都走这里；只处理一次
  const onMicRelease = () => {
    const h = hold.current;
    if (!h) return;
    hold.current = null;
    setHolding(false);
    // 按得很短，或者麦克风还没打开（比如正弹权限框）→ 当作"点一下"，继续录，等下一次点击停止
    if (performance.now() - h.at < TAP_MS || !live.current) return;
    void finishRecording();
  };

  // 键盘（Enter / 空格触发的 click，detail = 0）保持点按切换；指针的 click 已经在 pointerdown/up 里处理过
  const onMicClick = (e: MouseEvent<HTMLButtonElement>) => {
    if (e.detail !== 0) return;
    if (voiceState === "recording") void finishRecording();
    else if (canStart) void beginRecording();
  };

  // 录音超过 60 s 自动结束
  useEffect(() => {
    if (voiceState === "recording" && seconds >= MAX_RECORD_SECONDS) void finishRecording();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [seconds, voiceState]);

  const clock = `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
  const holdToTalk = holding && (voiceState === "starting" || voiceState === "recording");
  const micLabel = holdToTalk
    ? "松开发送"
    : voiceState === "recording"
      ? "点一下停止"
      : voiceState === "starting"
        ? "正在打开麦克风…"
        : voiceState === "transcribing"
          ? "识别中…"
          : asrReady
            ? "按住说话，或点一下开始录音"
            : "语音识别准备中…";

  const submit = () => {
    const t = text.trim();
    if (!t || streaming || disabled) return;
    onSend(t);
    setText("");
    if (ref.current) ref.current.style.height = "";
  };

  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    // Enter 发送，Shift+Enter 换行；中文输入法组合中不触发
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      submit();
    }
  };

  const autosize = (el: HTMLTextAreaElement) => {
    el.style.height = "";
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`;
  };

  const ready = !!text.trim() && !disabled;
  const hint = voiceError ? (
    <span className="text-danger">{voiceError}</span>
  ) : holdToTalk ? (
    "我在听……松开就发送"
  ) : voiceState === "recording" ? (
    <>
      我在听……说完再点一下麦克风
      <span className="ml-1.5 font-mono tabular-nums">{clock}</span>
    </>
  ) : voiceState === "starting" ? (
    "正在打开麦克风…"
  ) : voiceState === "transcribing" ? (
    "识别中…"
  ) : voice && !asrReady ? (
    "语音识别准备中…"
  ) : home ? null : (
    "Enter 发送 · Shift+Enter 换行"
  );

  const box = (
    <div
      className={cn(
        "rounded-2xl border bg-card shadow-card transition-[border-color,box-shadow]",
        "focus-within:border-primary focus-within:ring-[3px] focus-within:ring-primary-soft",
        home ? "px-4 pb-3 pt-3.5" : "py-3 pl-4 pr-3",
      )}
    >
      <textarea
        ref={ref}
        value={text}
        onChange={(e) => {
          setText(e.target.value);
          autosize(e.target);
        }}
        onKeyDown={onKeyDown}
        placeholder={placeholder ?? "问我任何关于人工智能的问题…"}
        rows={home ? 2 : 1}
        disabled={disabled}
        autoFocus={autoFocus}
        aria-label="输入消息"
        className={cn(
          "block max-h-[200px] w-full resize-none bg-transparent text-base-theme text-foreground outline-none placeholder:text-muted-foreground disabled:opacity-60",
          home ? "min-h-[56px]" : "min-h-[26px]",
        )}
      />
      <div className="mt-2 flex items-center gap-2">
        {voice && (
          <button
            type="button"
            onPointerDown={onMicPointerDown}
            onPointerUp={onMicRelease}
            onPointerCancel={onMicRelease}
            onPointerLeave={onMicRelease}
            onClick={onMicClick}
            onContextMenu={(e) => e.preventDefault()}
            disabled={disabled || voiceState === "transcribing" || (voiceState === "idle" && (streaming || !asrReady))}
            title={micLabel}
            aria-label={micLabel}
            aria-pressed={voiceState === "recording" || voiceState === "starting"}
            data-voice-state={voiceState}
            className={cn(
              "flex h-9 shrink-0 touch-none select-none items-center justify-center gap-1.5 rounded-lg border transition-colors [-webkit-touch-callout:none]",
              holdToTalk ? "px-3" : "w-9",
              voiceState === "recording" || voiceState === "starting"
                ? "border-danger/40 bg-danger/10 text-danger"
                : "bg-card text-foreground-2 hover:bg-muted hover:text-foreground disabled:opacity-50",
            )}
          >
            {voiceState === "transcribing" ? (
              <Loader2 className="size-[17px] animate-spin" aria-hidden />
            ) : (
              <Mic className={cn("size-[17px]", voiceState === "recording" && "animate-pulse")} aria-hidden />
            )}
            {holdToTalk && (
              <span className="text-[13px] font-medium" aria-hidden>
                松开发送
                <span className="ml-1.5 font-mono tabular-nums">{voiceState === "recording" ? clock : "0:00"}</span>
              </span>
            )}
          </button>
        )}
        {hint && <span className="text-[12.5px] text-muted-foreground">{hint}</span>}
        <span className="flex-1" />
        {streaming ? (
          <button
            type="button"
            onClick={onStop}
            className="inline-flex h-[30px] items-center gap-1.5 rounded-lg border bg-card px-3 text-[13px] font-medium text-foreground transition-colors hover:bg-muted"
          >
            <Square className="size-3.5" aria-hidden />
            停止
          </button>
        ) : (
          <button
            type="button"
            onClick={submit}
            disabled={!ready}
            aria-label="发送"
            className={cn(
              "flex size-9 shrink-0 items-center justify-center rounded-full transition-all",
              ready ? "glow-button hover:brightness-105 active:translate-y-px" : "bg-muted text-muted-foreground",
            )}
          >
            <SendHorizontal className="size-[18px]" />
          </button>
        )}
      </div>
    </div>
  );

  return home ? box : <div className="mx-auto w-full max-w-[860px] px-4 pb-5 pt-2">{box}</div>;
}
