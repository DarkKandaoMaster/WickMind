"use client";

import { useRef, useState, type KeyboardEvent } from "react";
import { Mic, SendHorizontal, Square } from "lucide-react";
import { cn } from "@/lib/utils";

interface Props {
  disabled?: boolean;
  streaming: boolean;
  /** profile 开了 voice 才显示语音按钮 */
  voice?: boolean;
  placeholder?: string;
  onSend: (text: string) => void;
  onStop: () => void;
}

/**
 * 输入框：surface + border，两行结构（文字 / 工具行）；focus 边框 primary + 3px soft 环；
 * 发送按钮 38px 圆、暖光底，空输入时熄灭；生成中右侧换成"停止"，输入框不禁用（可以先打字）。
 */
export function Composer({ disabled, streaming, voice, placeholder, onSend, onStop }: Props) {
  const [text, setText] = useState("");
  const ref = useRef<HTMLTextAreaElement>(null);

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
              title="语音输入（即将支持）"
              aria-label="语音输入"
              disabled
              className="inline-flex size-8 items-center justify-center rounded-[calc(var(--radius)*0.6)] text-muted-foreground opacity-70"
            >
              <Mic className="size-[18px]" />
            </button>
          )}
          <span className="text-[12.5px] text-muted-foreground">Enter 发送 · Shift+Enter 换行</span>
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
