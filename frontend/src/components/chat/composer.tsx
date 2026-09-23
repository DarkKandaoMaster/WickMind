"use client";

import { useEffect, useRef, useState, type KeyboardEvent, type MouseEvent, type PointerEvent } from "react";
import { ArrowUp, Keyboard, Loader2, Mic, Square } from "lucide-react";
import { cn } from "@/lib/utils";
import { api } from "@/lib/api";
import { Recorder, canRecord, useSpeech } from "@/lib/speech";
import { HOME_INPUT_ID } from "@/store/shell";

interface Props {
  disabled?: boolean;
  streaming?: boolean;
  /**
   * profile 的 voice_first：会话里默认"按住说话"模式（可切回键盘，选择按学段记在本机）。
   * 其它学段（包括开了 voice 但不是 voice_first 的）默认键盘，输入框里放一个麦克风直接录。
   */
  voiceFirst?: boolean;
  /** 当前学段 id：按住说话 / 键盘的选择按学段记 */
  profileId?: string | null;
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
 * 输入框（v2）：
 * - 会话里：单行 56 高（输入 + 麦克风 + 暖光发送），多行时自动长高；生成中发送位换成"停止"，输入框不禁用。
 * - voice_first 的学段：默认"键盘切换 + 按住说话（deep 底白字）"，下方提示"说完松开，小灯会把回答读给你听"。
 * - 首页（variant=home）：两行大输入框，工具行放麦克风 + 发送。
 * 麦克风手势两种：按住说话（松开识别并发送）/ 点一下开始、再点一下停止。
 */
export function Composer({ disabled, streaming, voiceFirst, profileId, placeholder, variant = "chat", autoFocus, sessionId, onSend, onStop }: Props) {
  const home = variant === "home";
  const [text, setText] = useState("");
  /** voice_first 学段在会话里默认"按住说话"，可以切到键盘；选择按学段记在本机（wickmind.talk.<学段> = "1" / "0"） */
  const talkKey = `wickmind.talk.${profileId ?? ""}`;
  const [talkMode, setTalkModeState] = useState(!!voiceFirst);
  useEffect(() => {
    let saved: string | null = null;
    try {
      saved = window.localStorage.getItem(talkKey);
    } catch {
      /* 隐私模式 */
    }
    setTalkModeState(saved === "1" ? true : saved === "0" ? false : !!voiceFirst);
  }, [talkKey, voiceFirst]);
  const setTalkMode = (on: boolean) => {
    setTalkModeState(on);
    try {
      window.localStorage.setItem(talkKey, on ? "1" : "0");
    } catch {
      /* 隐私模式 */
    }
  };
  const holdMode = !!voiceFirst && !home && talkMode;
  const ref = useRef<HTMLTextAreaElement>(null);
  const [voiceState, setVoiceState] = useState<VoiceState>("idle");
  const [seconds, setSeconds] = useState(0);
  const [voiceError, setVoiceError] = useState<string | null>(null);
  const recorder = useRef<Recorder | null>(null);
  const asrReady = useSpeech((s) => s.status?.ready ?? false);
  const fetchStatus = useSpeech((s) => s.fetchStatus);

  // 麦克风对所有学段都在：进来先问一次 ASR 模型是否加载好（没好就每 3 s 再问）
  useEffect(() => {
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
  }, [fetchStatus]);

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
  const recordingLike = voiceState === "recording" || voiceState === "starting";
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
  ) : holdMode ? (
    asrReady ? "说完松开，小灯会把回答读给你听" : "语音识别准备中…"
  ) : null;

  const micHandlers = {
    onPointerDown: onMicPointerDown,
    onPointerUp: onMicRelease,
    onPointerCancel: onMicRelease,
    onPointerLeave: onMicRelease,
    onClick: onMicClick,
    onContextMenu: (e: MouseEvent) => e.preventDefault(),
    disabled: disabled || voiceState === "transcribing" || (voiceState === "idle" && (streaming || !asrReady)),
    title: micLabel,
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
      placeholder={placeholder ?? "继续问小灯…"}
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
          <button
            type="button"
            {...micHandlers}
            className={cn(
              "flex h-10 shrink-0 touch-none select-none items-center justify-center gap-1.5 rounded-xl border transition-colors [-webkit-touch-callout:none]",
              holdToTalk ? "px-3" : "w-10",
              recordingLike ? "border-danger/40 bg-danger-soft text-danger" : "bg-background text-foreground-2 hover:text-foreground disabled:opacity-50",
            )}
          >
            <MicIcon state={voiceState} />
            {holdToTalk && (
              <span className="text-[13px] font-medium">
                松开发送 <span className="font-mono tabular-nums">{voiceState === "recording" ? clock : "0:00"}</span>
              </span>
            )}
          </button>
          {hint && <span className="text-[12.5px] text-muted-foreground">{hint}</span>}
          <span className="flex-1" />
          {sendOrStop}
        </div>
      </div>
    );
  }

  // ---- 会话里、voice_first 学段：键盘切换 + 按住说话
  if (holdMode) {
    const talkLabel = holdToTalk
      ? `松开发送 ${voiceState === "recording" ? clock : "0:00"}`
      : voiceState === "recording"
        ? `点一下停止 ${clock}`
        : voiceState === "starting"
          ? "正在打开麦克风…"
          : voiceState === "transcribing"
            ? "识别中…"
            : asrReady
              ? "按住说话"
              : "语音识别准备中…";
    return (
      <div className="shrink-0 px-[22px] pb-[18px]">
        <div className="flex items-center gap-2.5 rounded-[18px] border bg-card p-2">
          <button
            type="button"
            onClick={() => {
              recorder.current?.cancel();
              recorder.current = null;
              setVoiceState("idle");
              setTalkMode(false);
            }}
            aria-label="改用键盘输入"
            title="改用键盘输入"
            className="flex size-11 shrink-0 items-center justify-center rounded-xl border bg-background text-foreground-2 transition-colors hover:text-foreground"
          >
            <Keyboard className="size-[19px]" aria-hidden />
          </button>
          <button
            type="button"
            {...micHandlers}
            className={cn(
              "flex h-12 min-w-0 flex-1 touch-none select-none items-center justify-center gap-2.5 rounded-[13px] text-[16px] font-bold tracking-[0.08em] text-white transition-colors [-webkit-touch-callout:none] disabled:opacity-60",
              recordingLike ? "bg-danger" : "bg-primary-deep hover:brightness-110",
            )}
          >
            <MicIcon state={voiceState} />
            <span className="truncate tabular-nums">{talkLabel}</span>
          </button>
          {streaming && sendOrStop}
        </div>
        <div className="pt-2 text-center text-[12.5px] text-muted-foreground">{hint}</div>
      </div>
    );
  }

  // ---- 会话里：单行输入 + 麦克风 + 发送
  return (
    <div className="shrink-0 px-[22px] pb-5">
      <div className="flex min-h-14 items-end gap-2 rounded-[18px] border bg-card py-2 pl-[18px] pr-2 transition-[border-color,box-shadow] focus-within:border-primary/60">
        <div className="min-w-0 flex-1 self-center">{textarea}</div>
        {voiceFirst ? (
          <button
            type="button"
            onClick={() => setTalkMode(true)}
            aria-label="改用按住说话"
            title="改用按住说话"
            className="flex size-10 shrink-0 items-center justify-center rounded-[10px] text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
          >
            <Mic className="size-[19px]" aria-hidden />
          </button>
        ) : (
          <button
            type="button"
            {...micHandlers}
            className={cn(
              "flex h-10 shrink-0 touch-none select-none items-center justify-center gap-1.5 rounded-[10px] transition-colors [-webkit-touch-callout:none]",
              holdToTalk ? "px-2.5" : "w-10",
              recordingLike ? "bg-danger-soft text-danger" : "text-muted-foreground hover:bg-muted hover:text-foreground disabled:opacity-50",
            )}
          >
            <MicIcon state={voiceState} />
            {holdToTalk && <span className="font-mono text-[12.5px] tabular-nums">{voiceState === "recording" ? clock : "0:00"}</span>}
          </button>
        )}
        {sendOrStop}
      </div>
      {hint && <div className="pt-1.5 text-center text-[12.5px] text-muted-foreground">{hint}</div>}
    </div>
  );
}

function MicIcon({ state }: { state: VoiceState }) {
  return state === "transcribing" ? (
    <Loader2 className="size-[19px] animate-spin" aria-hidden />
  ) : (
    <Mic className={cn("size-[19px]", state === "recording" && "animate-pulse")} aria-hidden />
  );
}
