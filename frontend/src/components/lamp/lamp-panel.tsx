"use client";

// 问小灯浮窗（StudentTopic.dc.html 右侧 360 / PhoneTopic.dc.html 底部抽屉）：
// 头（小灯 20 + "问小灯" + "正在看：…" + 收起）→ 对话流（chat store 的当前会话）→ 输入（两行 textarea + 发送）+ 一行提示。
// 会话的 profile 开了 voice：输入区多出语音（voice-input.tsx：voice_first 学段默认"按住说话"大按钮，其它学段麦克风小按钮），
// 每条小灯回复下面有"读给我听"。
// 浮窗里就是 chat store 加载的那个会话（节页 = 绑本节的上课会话）；动作胶囊 / 外部按钮都经 send() 替学生发话。
// variant：aside = 桌面右栏（自己滚动），sheet = 手机底部抽屉（420 高），page = 自由提问页的整栏。
// 开了 voice 的学段头部还有"通话"按钮：和小灯实时语音通话（call-overlay.tsx，通话层盖在面板上，挂断后文字对话接着用）。

import { useCallback, useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent } from "react";
import { ArrowUp, Mic } from "lucide-react";
import type { Artifact } from "@/lib/api";
import { Mascot } from "@/components/mascot";
import { useChat } from "@/store/chat";
import { useLearning } from "@/store/learning";
import { LampMessages, type LampAction } from "./lamp-messages";
import { HoldToTalk, MicButton, appendTranscript, useMicBlocked, useTalkMode, useVoiceInput } from "./voice-input";
import { CallButton, CallOverlay, useCallBlocked } from "./call-overlay";
import { RealtimeCall } from "@/lib/realtime";
import { useSpeech } from "@/lib/speech";
import { cn } from "@/lib/utils";

interface Props {
  /** "正在看：5.5 讲义要点" 里冒号后面那段 */
  context?: string | null;
  actions?: LampAction[];
  /** 输入框提示；不传 = 课程包 profile 的 composer_hint，再没有用通用的"继续问小灯…" */
  placeholder?: string;
  hint?: string;
  variant?: "aside" | "sheet" | "page";
  onCollapse?: () => void;
  onOpenArtifact?: (a: Artifact) => void;
  emptyText?: string;
  className?: string;
}

export function LampPanel({
  context,
  actions,
  placeholder: placeholderProp,
  hint = "小灯只给思路和提示，不替你写作业。",
  variant = "aside",
  onCollapse,
  onOpenArtifact,
  emptyText,
  className,
}: Props) {
  const session = useChat((s) => s.session);
  const messages = useChat((s) => s.messages);
  const streamingId = useChat((s) => s.streamingId);
  const status = useChat((s) => s.status);
  const error = useChat((s) => s.error);
  const send = useChat((s) => s.send);
  const stop = useChat((s) => s.stop);
  // 语音开关跟着会话的 profile 走（会话没加载好时用当前学段的）
  const chatProfile = useChat((s) => s.profile);
  const learningProfile = useLearning((s) => s.profile);
  const profile = chatProfile ?? learningProfile;
  const voiceOn = !!profile?.modalities.includes("voice");
  const placeholder = placeholderProp || profile?.composer_hint || "继续问小灯…";
  const scrollRef = useRef<HTMLDivElement>(null);
  const ready = !!session;
  const sheet = variant === "sheet";

  // 实时通话：实例在点击时创建（iOS 只认用户手势里建的 AudioContext）；面板卸载 / 换会话时挂断
  const callBlocked = useCallBlocked();
  const [call, setCall] = useState<RealtimeCall | null>(null);
  const [callHint, setCallHint] = useState<string | null>(null);
  useEffect(() => () => call?.hangup(), [call]);
  useEffect(() => setCall(null), [session?.id]);
  useEffect(() => {
    if (!callHint) return;
    const t = window.setTimeout(() => setCallHint(null), 4000);
    return () => window.clearTimeout(t);
  }, [callHint]);
  const startCall = () => {
    if (!session || call) return;
    stop();
    useSpeech.getState().stop();
    const c = new RealtimeCall(session.id);
    void c.start();
    setCall(c);
  };
  const closeCall = useCallback(() => setCall(null), []);

  const lastUser = [...messages].reverse().find((m) => m.role === "user")?.content ?? null;
  const retry = useCallback(() => {
    if (!lastUser) return;
    stop();
    const t0 = Date.now();
    const tick = () => {
      if (!useChat.getState().streamingId || Date.now() - t0 > 1500) void useChat.getState().send(lastUser);
      else setTimeout(tick, 30);
    };
    setTimeout(tick, 30);
  }, [lastUser, stop]);

  return (
    <aside
      aria-label="问小灯"
      className={cn(
        "relative flex min-h-0 flex-col bg-panel",
        variant === "aside" && "panel",
        sheet && "rounded-t-2xl shadow-[0_-8px_24px_rgba(22,33,59,0.12)]",
        variant === "page" && "panel",
        className,
      )}
    >
      {sheet && (
        <div className="flex shrink-0 justify-center pb-0.5 pt-2" aria-hidden>
          <span className="h-1 w-9 rounded-sm bg-btn-line" />
        </div>
      )}
      <div className={cn("flex shrink-0 items-center gap-2.5 border-b border-line-soft", sheet ? "px-4 pb-2.5 pt-1" : "px-4 py-3.5")}>
        <Mascot size={20} state={streamingId ? "thinking" : "idle"} />
        <div className="flex min-w-0 flex-col gap-px">
          <span className="text-[14px] font-bold">问小灯</span>
          {context && <span className="truncate text-[12px] text-ink-2">正在看：{context}</span>}
        </div>
        {voiceOn && (
          <div className="ml-auto shrink-0">
            <CallButton blocked={callBlocked} disabled={!ready || !!call} onStart={startCall} onBlocked={setCallHint} />
          </div>
        )}
        {onCollapse && (
          <button
            type="button"
            aria-label="收起"
            title="收起"
            onClick={onCollapse}
            className={cn(!voiceOn && "ml-auto", "inline-flex size-8 shrink-0 cursor-pointer items-center justify-center rounded-md border-0 bg-transparent hover:bg-chip")}
          >
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="var(--ink-2)" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
              {sheet ? <path d="M6 9l6 6 6-6" /> : <path d="M9 6l6 6-6 6" />}
            </svg>
          </button>
        )}
      </div>

      {callHint && (
        <p role="status" className="m-0 shrink-0 border-b border-line-soft bg-amber-soft px-4 py-1.5 text-[12px] text-ink">
          {callHint}
        </p>
      )}

      <div ref={scrollRef} className="min-h-0 flex-1 overflow-y-auto px-4 py-4 text-[14px] leading-[1.7]">
        {ready ? (
          <LampMessages
            messages={messages}
            streamingId={streamingId}
            status={status}
            actions={actions}
            onAction={(t) => void send(t)}
            onOpenArtifact={onOpenArtifact}
            onRetry={retry}
            scrollRef={scrollRef}
            voice={voiceOn}
            profileId={profile?.id ?? null}
            emptyText={emptyText}
          />
        ) : (
          <div className="flex flex-col gap-3" aria-hidden>
            <div className="h-14 w-4/5 rounded-lg shimmer" />
            <div className="h-9 w-1/2 self-end rounded-lg shimmer" />
          </div>
        )}
      </div>

      {error && (
        <p title={error} className="m-0 shrink-0 px-4 pb-1 text-center text-[12px] text-bad">
          出错了，请再试一次。
        </p>
      )}

      <LampComposer
        disabled={!ready}
        streaming={!!streamingId}
        placeholder={placeholder}
        hint={hint}
        compact={sheet}
        voice={voiceOn}
        voiceFirst={!!profile?.voice_first}
        profileId={profile?.id ?? null}
        sessionId={session?.id ?? null}
        onSend={(t, o) => void send(t, o)}
        onStop={stop}
      />

      {call && <CallOverlay call={call} onClose={closeCall} compact={sheet} />}
    </aside>
  );
}

/**
 * 输入：两行 textarea（Enter 发送，Shift+Enter 换行，输入法组合中不发）+ 发送圆钮（有内容时实心琥珀，空时描边灰）；生成中换成"停止"。
 * voice：开了语音的学段多一个麦克风小按钮（识别结果追加进输入框）；voice_first 学段默认"按住说话"大按钮（松开即发、回答自动朗读），可切回键盘。
 */
export function LampComposer({
  disabled,
  streaming,
  placeholder,
  hint,
  compact,
  voice = false,
  voiceFirst = false,
  profileId,
  sessionId,
  onSend,
  onStop,
}: {
  disabled?: boolean;
  streaming?: boolean;
  placeholder?: string;
  hint?: string;
  compact?: boolean;
  /** profile.modalities 含 voice */
  voice?: boolean;
  /** profile.voice_first：默认"按住说话" */
  voiceFirst?: boolean;
  profileId?: string | null;
  /** 当前会话 id：录音跨会话时丢弃结果 */
  sessionId?: string | null;
  onSend: (text: string, opts?: { voice?: boolean }) => void;
  onStop?: () => void;
}) {
  const [text, setText] = useState("");
  const ref = useRef<HTMLTextAreaElement>(null);
  const blocked = useMicBlocked();
  const [talkMode, setTalkMode] = useTalkMode(profileId, voiceFirst);
  // 不能录音（非安全上下文等）时不进"按住说话"模式
  const holdMode = voice && voiceFirst && talkMode && !blocked;
  /** 识别结果刚追加进输入框：下一次布局时聚焦并把光标放到末尾 */
  const caretToEnd = useRef(false);
  useLayoutEffect(() => {
    if (!caretToEnd.current) return;
    caretToEnd.current = false;
    const el = ref.current;
    if (!el) return;
    el.focus();
    el.setSelectionRange(el.value.length, el.value.length);
  }, [text]);
  const v = useVoiceInput({
    sessionId,
    disabled,
    streaming,
    direct: holdMode,
    blocked: voice ? blocked : "没有开语音",
    onTranscript: (t) => {
      caretToEnd.current = true;
      setText((prev) => appendTranscript(prev, t));
    },
    onSendVoice: (t) => onSend(t, { voice: true }),
  });

  const hasText = !!text.trim();
  const ready = hasText && !disabled && !streaming;
  const submit = () => {
    const t = text.trim();
    if (!t || disabled || streaming) return;
    onSend(t);
    setText("");
  };
  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      submit();
    }
  };
  const stopBtn = (
    <button
      type="button"
      aria-label="停止"
      title="停止"
      onClick={onStop}
      className="inline-flex size-10 shrink-0 cursor-pointer items-center justify-center rounded-full border border-btn-line bg-panel hover:bg-chip"
    >
      <span className="size-3 rounded-[2px] bg-ink" aria-hidden />
    </button>
  );
  const voiceHint = voice ? v.hint : null;
  const pad = cn("flex shrink-0 flex-col gap-2 border-t border-line-soft px-4", compact ? "pb-3 pt-2.5" : "pb-3.5 pt-3");

  if (holdMode) {
    return (
      <div className={pad}>
        <HoldToTalk voice={v} onKeyboard={() => setTalkMode(false)} trailing={streaming ? stopBtn : null} />
        {(voiceHint ?? hint) && <div className={cn("text-center text-[12px]", v.error ? "text-bad" : "text-ink-2")}>{voiceHint ?? hint}</div>}
      </div>
    );
  }

  return (
    <div className={pad}>
      <div className="flex items-end gap-2">
        <label className="sr-only" htmlFor="lamp-ask">
          问小灯
        </label>
        <textarea
          ref={ref}
          id="lamp-ask"
          rows={compact ? 1 : 2}
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={onKeyDown}
          placeholder={v.state === "transcribing" ? "识别中…" : placeholder}
          disabled={disabled}
          className="box-border min-h-11 min-w-0 flex-1 resize-none rounded-lg border border-btn-line bg-panel px-3 py-2.5 text-[14px] leading-[1.5] text-ink outline-none placeholder:text-ink-2 focus:border-ink disabled:opacity-60"
        />
        {voice &&
          (voiceFirst && !blocked ? (
            <button
              type="button"
              aria-label="改用按住说话"
              title="改用按住说话"
              onClick={() => setTalkMode(true)}
              className="inline-flex size-10 shrink-0 cursor-pointer items-center justify-center rounded-full border border-btn-line bg-panel text-ink-2 hover:bg-chip hover:text-ink"
            >
              <Mic className="size-[18px]" aria-hidden />
            </button>
          ) : (
            <MicButton voice={v} blocked={blocked} />
          ))}
        {streaming ? (
          stopBtn
        ) : (
          <button
            type="button"
            aria-label="发送"
            onClick={submit}
            disabled={!ready}
            className={cn(
              "inline-flex size-10 shrink-0 items-center justify-center rounded-full border transition-colors",
              hasText && !disabled
                ? "cursor-pointer border-amber bg-amber text-ink hover:bg-[#c98a22]"
                : "cursor-default border-btn-line bg-panel text-ink-2",
            )}
          >
            <ArrowUp className="size-[18px]" strokeWidth={2.4} aria-hidden />
          </button>
        )}
      </div>
      {voiceHint ? (
        <div className={cn("text-[12px]", v.error ? "text-bad" : "text-ink-2")}>{voiceHint}</div>
      ) : (
        hint && <div className="text-[12px] text-ink-2">{hint}</div>
      )}
    </div>
  );
}
