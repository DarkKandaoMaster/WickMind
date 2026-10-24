"use client";

import { useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent, type MouseEvent, type PointerEvent, type ReactNode } from "react";
import { ArrowUp, Loader2, Mic, Square } from "lucide-react";
import { cn } from "@/lib/utils";
import { api } from "@/lib/api";
import { Recorder, canRecord, useSpeech } from "@/lib/speech";
import { HOME_INPUT_ID } from "@/store/shell";

interface Props {
  disabled?: boolean;
  streaming?: boolean;
  /** 课程包开了 voice（profile.modalities 含 "voice"）才渲染麦克风；数据结构版默认不开 */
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

/** 把识别出来的话接到输入框已有文字末尾：已有文字且末尾不是空白 / 标点时补一个空格 */
export function appendTranscript(prev: string, spoken: string): string {
  if (!prev) return spoken;
  return /[\s\p{P}]$/u.test(prev) ? prev + spoken : `${prev} ${spoken}`;
}

/**
 * 输入框（v2）：
 * - 会话里：单行 56 高（输入 +（开了 voice 时）麦克风 + 暖光发送），多行时自动长高；生成中发送位换成"停止"，输入框不禁用。
 * - 首页（variant=home）：两行大输入框，工具行放（麦克风 +）发送。
 * 麦克风（只在开了 voice 时出现）手势两种：按住录音 / 点一下开始、再点一下停止；识别结果只追加进输入框，由用户自己按发送。
 */
export function Composer({ disabled, streaming, voice = false, placeholder, variant = "chat", autoFocus, sessionId, onSend, onStop }: Props) {
  const home = variant === "home";
  const [text, setText] = useState("");
  const ref = useRef<HTMLTextAreaElement>(null);
  /** 识别结果刚追加进输入框：下一次布局时把光标放到末尾、聚焦并重新算高度 */
  const caretToEndRef = useRef(false);
  useLayoutEffect(() => {
    if (!caretToEndRef.current) return;
    caretToEndRef.current = false;
    const el = ref.current;
    if (!el) return;
    el.focus();
    const end = el.value.length;
    el.setSelectionRange(end, end);
    el.style.height = "";
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`;
  }, [text]);
  const [voiceState, setVoiceState] = useState<VoiceState>("idle");
  const [seconds, setSeconds] = useState(0);
  const [voiceError, setVoiceError] = useState<string | null>(null);
  const recorder = useRef<Recorder | null>(null);
  const asrReady = useSpeech((s) => s.status?.ready ?? false);
  const fetchStatus = useSpeech((s) => s.fetchStatus);

  // 开了 voice 才问 ASR 模型是否加载好；没好就继续问——前 30 s 每 1 s 一次，之后每 3 s
  useEffect(() => {
    if (!voice) return;
    let timer: ReturnType<typeof setTimeout> | null = null;
    let alive = true;
    const started = Date.now();
    const poll = async () => {
      const s = await fetchStatus();
      if (!alive || s?.ready || s?.error) return;
      timer = setTimeout(poll, Date.now() - started < 30_000 ? 1000 : 3000);
    };
    void poll();
    return () => {
      alive = false;
      if (timer) clearTimeout(timer);
    };
  }, [fetchStatus, voice]);

  useEffect(() => {
    if (voiceState !== "recording") return;
    setSeconds(0);
    const t = setInterval(() => setSeconds((n) => n + 1), 1000);
    return () => clearInterval(t);
  }, [voiceState]);

  // 麦克风两种手势：按住录音（松开就识别）/ 点一下开始、再点一下停止。
  // hold = 当前这次按压；holding = 界面上显示"松开结束"；live = 录音真的开始了（getUserMedia 已返回）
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

  // 卸载时别把麦克风留着；mountedRef 让识别中途卸载（如首页已跳走）的那次结果不再写回
  const mountedRef = useRef(true);
  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      recorder.current?.cancel();
    };
  }, []);

  // Composer 切会话时不会卸载（同一个组件实例被复用），录音相关状态必须靠这个 effect 兜底清理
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

  // 结束录音 → 识别 → 把文字追加进输入框（不自动发送）
  const finishRecording = async () => {
    const r = recorder.current;
    if (!r || !live.current) return;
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
      if (!mountedRef.current) return;
      if (sessionIdRef.current !== originSessionId) {
        console.warn("[Composer] 会话已切换，丢弃本次录音识别结果", { originSessionId, currentSessionId: sessionIdRef.current, text: t });
        return;
      }
      if (!t) setVoiceError("没听清，再说一次？");
      else {
        // 追加到输入框末尾（函数式更新，识别期间用户敲进去的字不会被冲掉），不自动发送
        caretToEndRef.current = true;
        setText((prev) => appendTranscript(prev, t));
      }
    } catch (e) {
      if (mountedRef.current) setVoiceError((e as Error).message.includes("Permission") ? "没有麦克风权限" : "识别失败，再试一次");
    } finally {
      if (mountedRef.current && recorder.current === null) setVoiceState("idle");
    }
  };

  const canStart = voiceState === "idle" && !disabled;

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
  }, [seconds, voiceState]);

  const clock = `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
  const holdToTalk = holding && (voiceState === "starting" || voiceState === "recording");
  const transcribeLabel = asrReady ? "识别中…" : "识别中…（语音识别模型还在加载，稍等一下）";
  const micLabel = holdToTalk
    ? "松开结束，文字会填进输入框"
    : voiceState === "recording"
      ? "点一下停止"
      : voiceState === "starting"
        ? "正在打开麦克风…"
        : voiceState === "transcribing"
          ? transcribeLabel
          : asrReady
            ? "按住录音，或点一下开始录音"
            : "语音识别准备中，可以先说，识别会稍等一下";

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
  const recordingLike = voiceState === "recording" || voiceState === "starting";
  const hint = !voice ? null : voiceError ? (
    <span className="text-danger">{voiceError}</span>
  ) : holdToTalk ? (
    "我在听……松开后文字会填进输入框"
  ) : voiceState === "recording" ? (
    <>
      我在听……说完再点一下麦克风
      <span className="ml-1.5 font-mono tabular-nums">{clock}</span>
    </>
  ) : voiceState === "starting" ? (
    "正在打开麦克风…"
  ) : voiceState === "transcribing" ? (
    transcribeLabel
  ) : null;

  // 麦克风悬停只在空闲、就绪、且下方没有语音错误提示时给一个气泡（MicWrap 自绘，不用原生 title）
  const micTip = voiceState === "idle" && asrReady && !voiceError ? "按住录音，或点一下开始录音" : null;
  const micHandlers = {
    onPointerDown: onMicPointerDown,
    onPointerUp: onMicRelease,
    onPointerCancel: onMicRelease,
    onPointerLeave: onMicRelease,
    onClick: onMicClick,
    onContextMenu: (e: MouseEvent) => e.preventDefault(),
    disabled: disabled || voiceState === "transcribing",
    "aria-label": micLabel,
    "aria-pressed": recordingLike,
    "data-voice-state": voiceState,
  } as const;

  const sendOrStop = streaming ? (
    <button
      type="button"
      onClick={onStop}
      aria-label="停止生成"
      title="停止生成"
      className="flex size-10 shrink-0 items-center justify-center rounded-full border bg-card text-foreground transition-colors hover:bg-muted"
    >
      <Square className="size-3.5 fill-current" aria-hidden />
    </button>
  ) : (
    <button
      type="button"
      onClick={submit}
      disabled={!ready}
      aria-label="发送"
      className={cn(
        "flex shrink-0 items-center justify-center rounded-full glow-button transition-all",
        home ? "size-[42px]" : "size-10",
        ready ? "hover:brightness-105 active:translate-y-px" : "opacity-45",
      )}
    >
      <ArrowUp className="size-[19px]" strokeWidth={2.4} aria-hidden />
    </button>
  );

  const textarea = (
    <textarea
      ref={ref}
      id={home ? HOME_INPUT_ID : undefined}
      value={text}
      onChange={(e) => {
        setText(e.target.value);
        autosize(e.target);
      }}
      onKeyDown={onKeyDown}
      // 识别中：占位提示"识别中…"（输入框照常可编辑，识别结果回来时按末尾追加、不覆盖）
      placeholder={voiceState === "transcribing" ? transcribeLabel : (placeholder ?? "继续问小灯…")}
      rows={home ? 2 : 1}
      disabled={disabled}
      autoFocus={autoFocus}
      aria-label="输入消息"
      className={cn(
        "block max-h-[200px] w-full resize-none bg-transparent text-foreground outline-none placeholder:text-muted-foreground disabled:opacity-60",
        home ? "min-h-[54px] text-[17px] leading-[1.6]" : "min-h-[24px] py-[7px] text-[15px] leading-[1.6]",
      )}
    />
  );

  // ---- 首页：两行大输入框
  if (home) {
    return (
      <div className="flex flex-col gap-3 rounded-[22px] border bg-card pb-3 pl-[22px] pr-4 pt-[18px] shadow-[0_10px_30px_rgba(80,55,20,0.07)] transition-[border-color,box-shadow] focus-within:border-primary/60">
        {textarea}
        <div className="flex items-center gap-2">
          {voice && (
            <MicWrap label={micTip} className="shrink-0">
              <button
                type="button"
                {...micHandlers}
                className={cn(
                  "flex h-10 shrink-0 touch-none select-none items-center justify-center gap-1.5 rounded-xl border transition-colors [-webkit-touch-callout:none] disabled:pointer-events-none",
                  holdToTalk ? "px-3" : "w-10",
                  recordingLike ? "border-danger/40 bg-danger-soft text-danger" : "bg-background text-foreground-2 hover:text-foreground disabled:opacity-50",
                )}
              >
                <MicIcon state={voiceState} />
                {holdToTalk && (
                  <span className="text-[13px] font-medium">
                    松开结束 <span className="font-mono tabular-nums">{voiceState === "recording" ? clock : "0:00"}</span>
                  </span>
                )}
              </button>
            </MicWrap>
          )}
          {hint && <span className="text-[12.5px] text-muted-foreground">{hint}</span>}
          <span className="flex-1" />
          {sendOrStop}
        </div>
      </div>
    );
  }

  // ---- 会话里：单行输入 +（麦克风）+ 发送
  return (
    <div className="shrink-0 px-[22px] pb-5">
      <div className="flex min-h-14 items-end gap-2 rounded-[18px] border bg-card py-2 pl-[18px] pr-2 transition-[border-color,box-shadow] focus-within:border-primary/60">
        <div className="min-w-0 flex-1 self-center">{textarea}</div>
        {voice && (
          <MicWrap label={micTip} className="shrink-0">
            <button
              type="button"
              {...micHandlers}
              className={cn(
                "flex h-10 shrink-0 touch-none select-none items-center justify-center gap-1.5 rounded-[10px] transition-colors [-webkit-touch-callout:none] disabled:pointer-events-none",
                holdToTalk ? "px-2.5" : "w-10",
                recordingLike ? "bg-danger-soft text-danger" : "text-muted-foreground hover:bg-muted hover:text-foreground disabled:opacity-50",
              )}
            >
              <MicIcon state={voiceState} />
              {holdToTalk && <span className="font-mono text-[12.5px] tabular-nums">{voiceState === "recording" ? clock : "0:00"}</span>}
            </button>
          </MicWrap>
        )}
        {sendOrStop}
      </div>
      {hint && <div className="pt-1.5 text-center text-[12.5px] text-muted-foreground">{hint}</div>}
    </div>
  );
}

/**
 * 麦克风按钮的外壳：承载提示气泡（按钮 disabled 时浏览器不一定显示按钮自己的 title，
 * 配合按钮的 disabled:pointer-events-none，悬停落在这层 span 上照样出提示）。
 */
function MicWrap({ label, className, children }: { label: string | null; className?: string; children: ReactNode }) {
  return (
    <span className={cn("group relative inline-flex", className)}>
      {children}
      {label && (
        <span
          role="tooltip"
          className="pointer-events-none absolute bottom-full left-1/2 z-20 mb-2 -translate-x-1/2 whitespace-nowrap rounded border bg-card px-2 py-1 text-xs text-foreground-2 opacity-0 shadow-paper transition-opacity group-hover:opacity-100"
        >
          {label}
        </span>
      )}
    </span>
  );
}

function MicIcon({ state }: { state: VoiceState }) {
  return state === "transcribing" ? (
    <Loader2 className="size-[19px] animate-spin" aria-hidden />
  ) : (
    <Mic className={cn("size-[19px]", state === "recording" && "animate-pulse")} aria-hidden />
  );
}
