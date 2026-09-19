"use client";

import { useEffect, useRef } from "react";
import { Bot, User } from "lucide-react";
import { cn } from "@/lib/utils";
import type { Message } from "@/lib/api";
import { Citations } from "./citations";
import { Markdown } from "./markdown";

interface Props {
  messages: Message[];
  streamingId: string | null;
  mascot?: string;
}

export function MessageList({ messages, streamingId, mascot }: Props) {
  const bottomRef = useRef<HTMLDivElement>(null);
  const lastContent = messages.at(-1)?.content;

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ block: "end" });
  }, [messages.length, lastContent]);

  return (
    <div className="mx-auto flex w-full max-w-3xl flex-col gap-6 px-4 py-6">
      {messages.map((m) => (
        <MessageBubble key={m.id} message={m} streaming={m.id === streamingId} mascot={mascot} />
      ))}
      <div ref={bottomRef} />
    </div>
  );
}

function MessageBubble({ message, streaming, mascot }: { message: Message; streaming: boolean; mascot?: string }) {
  const isUser = message.role === "user";
  return (
    <div className={cn("flex gap-3", isUser && "flex-row-reverse")}>
      <div
        className={cn(
          "flex size-8 shrink-0 items-center justify-center rounded-full text-sm",
          isUser ? "bg-muted text-muted-foreground" : "bg-primary/10 text-primary",
        )}
        aria-hidden
      >
        {isUser ? <User className="size-4" /> : mascot ?? <Bot className="size-4" />}
      </div>
      <div
        className={cn(
          "min-w-0 max-w-[85%] rounded-2xl px-4 py-2.5 text-[15px] leading-7",
          isUser ? "bg-primary text-primary-foreground whitespace-pre-wrap" : "bg-card border",
        )}
      >
        {isUser ? (
          message.content
        ) : message.content ? (
          <>
            <Markdown content={message.content} />
            {!streaming && message.citations && <Citations citations={message.citations} />}
          </>
        ) : streaming ? (
          <span className="inline-flex gap-1 py-2" aria-label="正在思考">
            <Dot delay="0ms" />
            <Dot delay="150ms" />
            <Dot delay="300ms" />
          </span>
        ) : null}
      </div>
    </div>
  );
}

function Dot({ delay }: { delay: string }) {
  return <span className="size-1.5 animate-bounce rounded-full bg-muted-foreground" style={{ animationDelay: delay }} />;
}
