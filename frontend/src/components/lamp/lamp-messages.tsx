"use client";

// 问小灯浮窗里的对话流（StudentTopic.dc.html）：
// - 学生：右对齐浅灰气泡（chip 底，圆角 10 10 2 10）；
// - 小灯：正文 14 / 1.7（markdown，代码块走 shiki）→ 产物引用（"算法演示 · 标题 →"，点了切到主栏对应分段）
//   → 生成中的一行状态 → 小结的掌握度行 → 出处一行（12 灰字）→ 最新一条回复下方的动作胶囊（点了替学生发出对应的话）；
// - note：前端插入的居中系统行（"练习完成 · 答对 x / y · 已记入学习记录"）。

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import type { Artifact, LessonHint, LessonSummary, Message } from "@/lib/api";
import { MODALITY_META, modalityOf } from "@/lib/theme";
import { TIMEOUT_SECONDS } from "@/lib/waiting";
import type { WaitingStatus } from "@/store/chat";
import { Citations } from "@/components/chat/citations";
import { Markdown } from "@/components/chat/markdown";

export interface LampAction {
  label: string;
  /** 点了替学生发出的话（缺省 = label） */
  text?: string;
}

interface Props {
  messages: Message[];
  streamingId: string | null;
  status: WaitingStatus | null;
  actions?: LampAction[];
  onAction?: (text: string) => void;
  onOpenArtifact?: (a: Artifact) => void;
  onRetry?: () => void;
  /** 滚动容器：新消息到来时滚到底 */
  scrollRef?: React.RefObject<HTMLDivElement | null>;
  emptyText?: string;
}

export function LampMessages({ messages, streamingId, status, actions, onAction, onOpenArtifact, onRetry, scrollRef, emptyText }: Props) {
  const last = messages.at(-1);
  const lastAssistantId = [...messages].reverse().find((m) => m.role === "assistant")?.id;
  const tail = [messages.length, last?.content.length ?? 0, last?.artifacts?.length ?? 0, last?.citations?.length ?? 0, !!streamingId, status?.done].join("|");
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const box = scrollRef?.current;
    if (box) box.scrollTop = box.scrollHeight;
    else endRef.current?.scrollIntoView({ block: "end" });
  }, [tail, scrollRef]);

  if (messages.length === 0) {
    return <p className="m-0 py-6 text-center text-[13px] text-ink-2">{emptyText ?? "有不懂的地方就问我。"}</p>;
  }

  return (
    <div className="flex flex-col gap-3.5">
      {messages.map((m) => {
        if (m.role === "note") {
          return (
            <div key={m.id} className="self-center rounded-full bg-chip px-3 py-1 text-[12px] text-ink-2">
              {m.content}
            </div>
          );
        }
        if (m.role === "user") {
          return (
            <div key={m.id} className="max-w-[85%] self-end whitespace-pre-wrap break-words rounded-[10px_10px_2px_10px] bg-chip px-3.5 py-2.5">
              {m.content}
            </div>
          );
        }
        const streaming = m.id === streamingId;
        const st = status?.messageId === m.id ? status : null;
        const showActions = !!actions?.length && !streamingId && m.id === lastAssistantId && !!m.content;
        return (
          <div key={m.id} className="flex max-w-[95%] flex-col gap-2">
            {m.content ? (
              <div className="prose-chat break-words py-0.5">
                <Markdown content={m.content} />
              </div>
            ) : streaming && !st ? (
              <Thinking />
            ) : null}
            {m.artifacts?.map((a) => (
              <button
                key={a.id}
                type="button"
                onClick={() => onOpenArtifact?.(a)}
                className="flex max-w-full cursor-pointer items-center gap-2 self-start rounded-md border border-line bg-bg px-3 py-2 text-left text-[13px] text-ink hover:border-btn-line"
              >
                <span className="shrink-0 text-ink-2">{MODALITY_META[modalityOf(a)].label}</span>
                <span className="min-w-0 truncate font-medium">{a.title}</span>
                <span className="shrink-0 text-ink-2" aria-hidden>
                  ›
                </span>
              </button>
            ))}
            {st && <LampStatus status={st} onRetry={onRetry} />}
            {m.summary && <SummaryLine summary={m.summary} />}
            {!streaming && m.lessonHint && <HintCard hint={m.lessonHint} />}
            {!streaming && !!m.citations?.length && <Citations citations={m.citations} />}
            {showActions && (
              <div className="flex flex-wrap gap-1.5">
                {actions!.map((a) => (
                  <button key={a.label} type="button" className="pill" onClick={() => onAction?.(a.text ?? a.label)}>
                    {a.label}
                  </button>
                ))}
              </div>
            )}
          </div>
        );
      })}
      <div ref={endRef} />
    </div>
  );
}

function Thinking() {
  return (
    <span className="lamp-dots inline-flex py-2" aria-label="小灯正在想">
      <span />
      <span />
      <span />
    </span>
  );
}

/** 生成器工作中：一行"三点 + 文案 + 约 n s"；做好了"已放在左边"；失败 / 超时给"再试一次" */
function LampStatus({ status, onRetry }: { status: WaitingStatus; onRetry?: () => void }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (status.done) return;
    const t = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(t);
  }, [status.done]);
  const elapsed = Math.max(0, Math.round((now - status.startedAt) / 1000));
  const label = status.text.replace(/[…\.]+$/u, "");
  if (status.failed || (!status.done && elapsed >= TIMEOUT_SECONDS)) {
    return (
      <div className="flex flex-wrap items-center gap-2 rounded-md bg-bg px-3 py-2 text-[13px]">
        <span className="flex-1">{status.failed ? "这次没做出来。" : `等了 ${TIMEOUT_SECONDS} s 还没有结果。`}</span>
        {onRetry && (
          <button type="button" className="btn btn-sm" onClick={onRetry}>
            再试一次
          </button>
        )}
      </div>
    );
  }
  if (status.done) {
    return <div className="text-[12px] text-ink-2">做好了，已经放在左边。</div>;
  }
  return (
    <div className="flex items-center gap-2 rounded-md bg-bg px-3 py-2 text-[13px]">
      <span className="lamp-dots inline-flex" aria-hidden>
        <span />
        <span />
        <span />
      </span>
      <span className="min-w-0 flex-1 truncate">
        {label}
        {status.stageIndex >= 0 && status.stages[status.stageIndex] ? ` · ${status.stages[status.stageIndex]}` : ""}
      </span>
      <span className="shrink-0 font-mono text-[12px] text-ink-2">
        {status.expected ? `约 ${status.expected} s · ` : ""}
        {elapsed} s
      </span>
    </div>
  );
}

/** 小结的掌握度：一行"本节掌握度 42% → 78% · 已掌握" */
/** 自由提问的回答末尾："这个问题在 5.5 …里系统讲过 · 去上这一节 ›" */
function HintCard({ hint }: { hint: LessonHint }) {
  return (
    <Link
      href={`/course/${hint.topic.id}`}
      className="flex max-w-full items-center gap-2 self-start rounded-md border border-line bg-panel px-3 py-2 text-[13px] no-underline hover:border-btn-line"
    >
      <span className="shrink-0 font-mono text-ink-2">{hint.topic.number}</span>
      <span className="min-w-0 truncate font-medium">{hint.topic.title}</span>
      <span className="shrink-0 text-ink-2">· 去上这一节 ›</span>
    </Link>
  );
}

function SummaryLine({ summary }: { summary: LessonSummary }) {
  const p = (v: number) => `${Math.round(Math.max(0, Math.min(1, v)) * 100)}%`;
  return (
    <div className="flex flex-wrap items-center gap-2 rounded-md bg-bg px-3 py-2 text-[13px]">
      <span className="text-ink-2">本节掌握度</span>
      <span className="font-mono">
        {p(summary.before)} → <strong>{p(summary.after)}</strong>
      </span>
      {summary.total > 0 && (
        <span className="font-mono text-[12px] text-ink-2">
          练习 {summary.correct} / {summary.total}
        </span>
      )}
      {summary.mastered && <span className="chip chip-amber ml-auto">已掌握</span>}
    </div>
  );
}
