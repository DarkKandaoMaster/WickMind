"use client";

import { useEffect, useRef, useState, type KeyboardEvent } from "react";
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
  onSend: (text: string, opts?: { voice?: boolean }) => void;
  onStop?: () => void;
}

type VoiceState = "idle" | "recording" | "transcribing";

/**
 * 输入框：surface + border，两行结构（文字 / 工具行）；focus 边框 primary + 3px soft 环；
 * 发送按钮 38px 圆、暖光底，空输入时熄灭；生成中右侧换成"停止"，输入框不禁用（可以先打字）。
 */
export function Composer({ disabled, streaming, voice, placeholder, variant = "chat", autoFocus, onSend, onStop }: Props) {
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

  // 点一下开始录，再点一下结束 → 识别 → 直接发送（对话式语音，不用再按发送）
  const toggleVoice = async () => {
    setVoiceError(null);
    if (voiceState === "recording") {
      setVoiceState("transcribing");
      try {
        const file = await recorder.current!.stop();
        const r = await api.asr(file);
        const t = r.text.trim();
        if (t) onSend(t, { voice: true });
        else setVoiceError("没听清，再说一次？");
      } catch (e) {
        setVoiceError((e as Error).message.includes("Permission") ? "没有麦克风权限" : "识别失败，再试一次");
      } finally {
        setVoiceState("idle");
      }
      return;
    }
    if (voiceState !== "idle" || streaming || disabled) return;
    if (!canRecord()) {
      setVoiceError("这个浏览器不支持录音");
      return;
    }
    try {
      recorder.current = new Recorder();
      await recorder.current.start();
      setVoiceState("recording");
    } catch {
      setVoiceError("打不开麦克风，检查一下权限");
      recorder.current = null;
    }
  };

  // 录音超过 60 s 自动结束
  useEffect(() => {
    if (voiceState === "recording" && seconds >= 60) void toggleVoice();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [seconds, voiceState]);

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
  ) : voiceState === "recording" ? (
    <>
      我在听……说完再点一下麦克风
      <span className="ml-1.5 font-mono tabular-nums">
        {Math.floor(seconds / 60)}:{String(seconds % 60).padStart(2, "0")}
      </span>
    </>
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
            onClick={toggleVoice}
            disabled={disabled || voiceState === "transcribing" || (voiceState === "idle" && (streaming || !asrReady))}
            title={voiceState === "recording" ? "点击结束并发送" : asrReady ? "语音输入：点一下开始说话" : "语音识别准备中…"}
            aria-label={voiceState === "recording" ? "结束录音" : "语音输入"}
            aria-pressed={voiceState === "recording"}
            className={cn(
              "flex size-9 shrink-0 items-center justify-center rounded-lg border transition-colors",
              voiceState === "recording"
                ? "border-danger/40 bg-danger/10 text-danger"
                : "bg-card text-foreground-2 hover:bg-muted hover:text-foreground disabled:opacity-50",
            )}
          >
            {voiceState === "transcribing" ? (
              <Loader2 className="size-[17px] animate-spin" aria-hidden />
            ) : (
              <Mic className={cn("size-[17px]", voiceState === "recording" && "animate-pulse")} aria-hidden />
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
