"use client";

import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { Loader2, Mic, SendHorizontal, Square } from "lucide-react";
import { cn } from "@/lib/utils";
import { api } from "@/lib/api";
import { Recorder, canRecord, useSpeech } from "@/lib/speech";

interface Props {
  disabled?: boolean;
  streaming: boolean;
  /** profile 开了 voice 才显示语音按钮 */
  voice?: boolean;
  placeholder?: string;
  onSend: (text: string, opts?: { voice?: boolean }) => void;
  onStop: () => void;
}

type VoiceState = "idle" | "recording" | "transcribing";

/**
 * 输入框：surface + border，两行结构（文字 / 工具行）；focus 边框 primary + 3px soft 环；
 * 发送按钮 38px 圆、暖光底，空输入时熄灭；生成中右侧换成"停止"，输入框不禁用（可以先打字）。
 */
export function Composer({ disabled, streaming, voice, placeholder, onSend, onStop }: Props) {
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

  return (
    <div className="mx-auto w-full max-w-[860px] px-4 pb-5 pt-2">
      <div
        className={cn(
          "rounded-[calc(var(--radius)*1.4)] border bg-card py-3 pl-4 pr-3 shadow-card transition-[border-color,box-shadow]",
          "focus-within:border-primary focus-within:ring-[3px] focus-within:ring-primary-soft",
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
          placeholder={placeholder ?? "问我任何关于人工智能的问题……"}
          rows={1}
          disabled={disabled}
          aria-label="输入消息"
          className="block max-h-[200px] min-h-[26px] w-full resize-none bg-transparent text-base-theme text-foreground outline-none placeholder:text-muted-foreground disabled:opacity-60"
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
                "inline-flex h-8 items-center gap-1.5 rounded-full px-2.5 text-[12.5px] transition-colors",
                voiceState === "recording"
                  ? "bg-danger/10 text-danger"
                  : voiceState === "transcribing"
                    ? "text-muted-foreground"
                    : "text-muted-foreground hover:bg-muted hover:text-foreground disabled:opacity-50",
              )}
            >
              {voiceState === "transcribing" ? (
                <Loader2 className="size-[18px] animate-spin" aria-hidden />
              ) : (
                <Mic className={cn("size-[18px]", voiceState === "recording" && "animate-pulse")} aria-hidden />
              )}
              {voiceState === "recording" && (
                <span className="font-mono tabular-nums">
                  {Math.floor(seconds / 60)}:{String(seconds % 60).padStart(2, "0")}
                </span>
              )}
              {voiceState === "transcribing" && <span>识别中…</span>}
            </button>
          )}
          <span className="text-[12.5px] text-muted-foreground">
            {voiceError ? (
              <span className="text-danger">{voiceError}</span>
            ) : voiceState === "recording" ? (
              "我在听……说完再点一下麦克风"
            ) : voice && !asrReady ? (
              "语音识别准备中…"
            ) : (
              "Enter 发送 · Shift+Enter 换行"
            )}
          </span>
          <span className="flex-1" />
          {streaming ? (
            <button
              type="button"
              onClick={onStop}
              className="inline-flex h-[30px] items-center gap-1.5 rounded-[calc(var(--radius)*0.8)] border bg-card px-3 text-[13px] font-medium text-foreground transition-colors hover:bg-muted"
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
                "inline-flex size-[38px] items-center justify-center rounded-full transition-all",
                ready ? "glow-button hover:brightness-105 active:translate-y-px" : "bg-muted text-muted-foreground",
              )}
            >
              <SendHorizontal className="size-[18px]" />
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
