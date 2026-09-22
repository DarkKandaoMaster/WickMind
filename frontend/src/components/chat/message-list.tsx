"use client";

import { useEffect, useRef } from "react";
import { ArrowRight, Loader2, Mic, Square, Volume2 } from "lucide-react";
import { cn } from "@/lib/utils";
import type { Artifact, Message } from "@/lib/api";
import type { WaitingStatus } from "@/store/chat";
import { MODALITY_META, modalityOf } from "@/lib/theme";
import { AssistantAvatar } from "@/components/mascot";
import { useSpeech } from "@/lib/speech";
import { Citations } from "./citations";
import { Markdown } from "./markdown";
import { StatusCard } from "./status-card";

interface Props {
  messages: Message[];
  streamingId: string | null;
  status: WaitingStatus | null;
  theme?: string | null;
  /** profile 开了 voice：助手消息带"读给我听" */
  voice?: boolean;
  profileId?: string | null;
  activeArtifactId?: string | null;
  onOpenArtifact?: (id: string) => void;
  onRetry?: () => void;
  onAlternative?: () => void;
}

export function MessageList({ messages, streamingId, status, theme, voice, profileId, activeArtifactId, onOpenArtifact, onRetry, onAlternative }: Props) {
  const bottomRef = useRef<HTMLDivElement>(null);
  const lastContent = messages.at(-1)?.content;

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ block: "end" });
  }, [messages.length, lastContent, status?.stageIndex, status?.done]);

  return (
    <div className="mx-auto flex w-full max-w-[860px] flex-col gap-5 px-6 pb-2 pt-[22px]">
      {messages.map((m) => (
        <MessageBubble
          key={m.id}
          message={m}
          streaming={m.id === streamingId}
          status={status?.messageId === m.id ? status : null}
          theme={theme}
          voice={voice}
          profileId={profileId}
          activeArtifactId={activeArtifactId}
          onOpenArtifact={onOpenArtifact}
          onRetry={onRetry}
          onAlternative={onAlternative}
        />
      ))}
      <div ref={bottomRef} />
    </div>
  );
}

/**
 * 用户消息：muted 底的气泡，右对齐，最大宽 78%，不放用户头像；
 * 助手消息：只有头像 + 正文，不套卡片（画板如此，正文直接落在纸白底上）。
 */
function MessageBubble({
  message,
  streaming,
  status,
  theme,
  voice,
  profileId,
  activeArtifactId,
  onOpenArtifact,
  onRetry,
  onAlternative,
}: {
  message: Message;
  streaming: boolean;
  status: WaitingStatus | null;
  theme?: string | null;
  voice?: boolean;
  profileId?: string | null;
  activeArtifactId?: string | null;
  onOpenArtifact?: (id: string) => void;
  onRetry?: () => void;
  onAlternative?: () => void;
}) {
  if (message.role === "user") {
    return (
      <div className="flex flex-col items-end gap-1">
        <div className="max-w-[78%] whitespace-pre-wrap rounded-2xl bg-muted px-3.5 py-2.5 text-[15px] leading-[1.6] text-foreground">
          {message.content}
        </div>
        {message.voice && (
          <span className="inline-flex items-center gap-1 pr-1 text-[12px] text-muted-foreground">
            <Mic className="size-3" aria-hidden />
            语音
          </span>
        )}
      </div>
    );
  }

  const generating = streaming && !!status && !status.done;
  const thinking = streaming && !message.content && !status;
  return (
    <div className="flex items-start gap-3">
      <AssistantAvatar theme={theme} size={32} pulsing={generating || thinking} />
      <div className="min-w-0 flex-1 pt-[3px] text-base-theme">
        {message.content ? <Markdown content={message.content} /> : thinking ? <Thinking /> : null}
        {message.artifacts?.map((a) => (
          <ArtifactCard key={a.id} artifact={a} active={a.id === activeArtifactId} onOpen={onOpenArtifact} />
        ))}
        {status && (
          <StatusCard
            status={status}
            onRetry={() => onRetry?.()}
            onAlternative={() => onAlternative?.()}
            onOpenWorkspace={message.artifacts?.length ? () => onOpenArtifact?.(message.artifacts!.at(-1)!.id) : undefined}
          />
        )}
        {!streaming && message.citations && <Citations citations={message.citations} />}
        {voice && !streaming && !!message.content && <SpeakButton id={message.id} text={message.content} profileId={profileId} />}
      </div>
    </div>
  );
}

/** 读给我听：加载中转圈、朗读中变"停止"；用了浏览器兜底会标一下 */
function SpeakButton({ id, text, profileId }: { id: string; text: string; profileId?: string | null }) {
  const speakingId = useSpeech((s) => s.speakingId);
  const loading = useSpeech((s) => s.loading);
  const fallback = useSpeech((s) => s.fallback);
  const speak = useSpeech((s) => s.speak);
  const stop = useSpeech((s) => s.stop);
  const active = speakingId === id;
  return (
    <button
      type="button"
      onClick={() => (active ? stop() : void speak(id, text, profileId))}
      aria-label={active ? "停止朗读" : "读给我听"}
      className={cn(
        "mt-2 inline-flex h-7 items-center gap-1.5 rounded-full border px-2.5 text-[12.5px] transition-colors",
        active ? "border-glow/60 bg-glow-soft text-glow-deep" : "text-muted-foreground hover:bg-muted hover:text-foreground",
      )}
    >
      {active && loading ? (
        <Loader2 className="size-3.5 animate-spin" aria-hidden />
      ) : active ? (
        <Square className="size-3" aria-hidden />
      ) : (
        <Volume2 className="size-3.5" aria-hidden />
      )}
      {active ? (loading ? "准备声音…" : fallback ? "停止（浏览器朗读）" : "停止") : "读给我听"}
    </button>
  );
}

/** 气泡里的产物卡：图标 soft 底 + 标题 + "已在工作区打开"，点击切到该产物 */
function ArtifactCard({ artifact, active, onOpen }: { artifact: Artifact; active: boolean; onOpen?: (id: string) => void }) {
  const meta = MODALITY_META[modalityOf(artifact)];
  const Icon = meta.icon;
  return (
    <button
      onClick={() => onOpen?.(artifact.id)}
      className={cn(
        "mt-2.5 flex w-fit max-w-full items-center gap-2.5 rounded-lg border bg-card py-2 pl-2.5 pr-3 text-left text-[13.5px] leading-tight transition-colors",
        "hover:border-glow hover:bg-glow-soft/50",
        active && "border-glow/60",
      )}
    >
      <span className="flex size-7 shrink-0 items-center justify-center rounded-[8px] bg-glow-soft text-glow-deep">
        <Icon className="size-4" aria-hidden />
      </span>
      <span className="min-w-0 truncate">
        <b className="font-semibold">{artifact.title}</b>
        <span className="ml-2 text-muted-foreground">{active ? "已在工作区打开" : `${meta.label} · 点击查看`}</span>
      </span>
      <ArrowRight className="size-[15px] shrink-0 text-glow-deep" aria-hidden />
    </button>
  );
}

function Thinking() {
  return (
    <span className="glow-dots inline-flex py-1.5" aria-label="正在思考">
      <span />
      <span />
      <span />
    </span>
  );
}
