"use client";

// 问小灯浮窗里的对话流（StudentTopic.dc.html）：
// - 学生：右对齐浅灰气泡（chip 底，圆角 10 10 2 10）；
// - 小灯：正文 14 / 1.7（markdown，代码块走 shiki）→ 产物引用（"算法演示 · 标题 →"，点了切到主栏对应分段）
//   → 生成中的一行状态 → 小结的掌握度行 → 操作行（开了 voice 的学段有"读给我听"；出处默认折叠成"出处 3 ›"，点开逐行列出，教材出处排第一）
//   → 最新一条回复下方的动作胶囊（点了替学生发出对应的话）；
// - note：前端插入的居中系统行（"练习完成 · 答对 x / y · 已记入学习记录"）。
// - 通话转写（source = "realtime"）不当气泡显示：连续的一段折成一行居中的"语音通话 · 小灯说了 N 句"（foldRealtime，
//   游戏版 ask-screen.tsx 共用）；只在渲染层折叠，store 里的 messages 不动。通话里小灯放过的演示（各消息的 artifacts）
//   收在 call 条目的 artifacts 里，在那一行下面照普通产物引用列出，点了一样打开。

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { LoaderCircle, Phone, Volume2 } from "lucide-react";
import type { Artifact, LessonHint, LessonSummary, Message } from "@/lib/api";
import { MODALITY_META, modalityOf } from "@/lib/theme";
import { TIMEOUT_SECONDS } from "@/lib/waiting";
import type { WaitingStatus } from "@/store/chat";
import { Citations } from "@/components/chat/citations";
import { Markdown } from "@/components/chat/markdown";
import { useSpeech } from "@/lib/speech";

export interface LampAction {
  label: string;
  /** 点了替学生发出的话（缺省 = label） */
  text?: string;
}

/** 渲染用的条目：普通消息，或一段连续的通话转写（ids = 其中各条消息 id，said = 小灯说了几句，artifacts = 通话里放过的演示） */
export type MessageItem =
  | { kind: "msg"; m: Message }
  | { kind: "call"; id: string; ids: string[]; said: number; artifacts: Artifact[] };

/** 把连续的 source = "realtime" 消息（user / assistant 都算）折成一条 call；中间隔着普通消息的各自一条 */
export function foldRealtime(messages: Message[]): MessageItem[] {
  const out: MessageItem[] = [];
  for (const m of messages) {
    if (m.source === "realtime" && m.role !== "note") {
      const prev = out.at(-1);
      const arts = m.artifacts ?? [];
      if (prev?.kind === "call") {
        prev.ids.push(m.id);
        if (m.role === "assistant") prev.said++;
        for (const a of arts) if (!prev.artifacts.some((x) => x.id === a.id)) prev.artifacts.push(a);
      } else {
        out.push({ kind: "call", id: `call-${m.id}`, ids: [m.id], said: m.role === "assistant" ? 1 : 0, artifacts: [...arts] });
      }
      continue;
    }
    out.push({ kind: "msg", m });
  }
  return out;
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
  /** profile 开了 voice：每条回复下有"读给我听" */
  voice?: boolean;
  /** 朗读用的学段（服务端按它挑音色） */
  profileId?: string | null;
}

export function LampMessages({ messages, streamingId, status, actions, onAction, onOpenArtifact, onRetry, scrollRef, emptyText, voice, profileId }: Props) {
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
      {foldRealtime(messages).map((it) => {
        if (it.kind === "call") {
          const showActions = !!actions?.length && !streamingId && !!lastAssistantId && it.ids.includes(lastAssistantId);
          return (
            <div key={it.id} className="flex flex-col gap-2">
              <div className="inline-flex items-center gap-1.5 self-center rounded-full bg-chip px-3 py-1 text-[12px] text-ink-2">
                <Phone className="size-3" aria-hidden />
                {it.said > 0 ? `语音通话 · 小灯说了 ${it.said} 句` : "语音通话"}
              </div>
              {it.artifacts.map((a) => (
                <ArtifactRef key={a.id} a={a} onOpen={() => onOpenArtifact?.(a)} />
              ))}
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
        }
        const m = it.m;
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
              <ArtifactRef key={a.id} a={a} onOpen={() => onOpenArtifact?.(a)} />
            ))}
            {st && <LampStatus status={st} onRetry={onRetry} />}
            {m.summary && <SummaryLine summary={m.summary} />}
            {!streaming && m.lessonHint && <HintCard hint={m.lessonHint} />}
            {!streaming && (!!m.citations?.length || (voice && !!m.content)) && (
              <Citations
                citations={m.citations ?? []}
                before={voice && m.content ? <SpeakButton id={m.id} text={m.content} profileId={profileId} /> : null}
              />
            )}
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

/** 产物引用："算法演示 · 标题 ›"，点了打开 */
function ArtifactRef({ a, onOpen }: { a: Artifact; onOpen: () => void }) {
  return (
    <button
      type="button"
      onClick={onOpen}
      className="flex max-w-full cursor-pointer items-center gap-2 self-start rounded-md border border-line bg-bg px-3 py-2 text-left text-[13px] text-ink hover:border-btn-line"
    >
      <span className="shrink-0 text-ink-2">{MODALITY_META[modalityOf(a)].label}</span>
      <span className="min-w-0 truncate font-medium">{a.title}</span>
      <span className="shrink-0 text-ink-2" aria-hidden>
        ›
      </span>
    </button>
  );
}

/** 读给我听：弱色小按钮；朗读中换成琥珀浅底胶囊（声波 + "正在朗读 0:04" + 停止） */
function SpeakButton({ id, text, profileId }: { id: string; text: string; profileId?: string | null }) {
  const speakingId = useSpeech((s) => s.speakingId);
  const loading = useSpeech((s) => s.loading);
  const speak = useSpeech((s) => s.speak);
  const stop = useSpeech((s) => s.stop);
  const active = speakingId === id;
  const [startedAt, setStartedAt] = useState(0);
  const [now, setNow] = useState(0);

  useEffect(() => {
    if (!active || loading) return;
    const t0 = Date.now();
    setStartedAt(t0);
    setNow(t0);
    const t = window.setInterval(() => setNow(Date.now()), 500);
    return () => window.clearInterval(t);
  }, [active, loading]);

  if (!active) {
    return (
      <button
        type="button"
        onClick={() => void speak(id, text, profileId)}
        className="-ml-1 inline-flex h-6 cursor-pointer items-center gap-1 rounded-[4px] border-0 bg-transparent px-1 text-[12px] text-ink-2 hover:bg-chip hover:text-ink"
      >
        <Volume2 className="size-3.5" aria-hidden />
        读给我听
      </button>
    );
  }
  const secs = Math.max(0, Math.floor((now - startedAt) / 1000));
  return (
    <span className="inline-flex h-7 items-center gap-2 rounded-full bg-amber-soft pl-2.5 pr-1 text-amber-deep" role="status">
      {loading ? (
        <LoaderCircle className="size-3.5 animate-spin" aria-hidden />
      ) : (
        <span className="flex items-center gap-[2px]" aria-hidden>
          {[5, 10, 13, 7, 11, 6].map((h, i) => (
            <span key={i} className="w-[2px] animate-pulse rounded-sm bg-amber" style={{ height: h, animationDelay: `${i * 110}ms` }} />
          ))}
        </span>
      )}
      <span className="text-[12px] font-medium">
        {loading ? "准备声音…" : `正在朗读 ${Math.floor(secs / 60)}:${String(secs % 60).padStart(2, "0")}`}
      </span>
      <button
        type="button"
        onClick={stop}
        aria-label="停止朗读"
        title="停止朗读"
        className="inline-flex size-5 cursor-pointer items-center justify-center rounded-full border-0 bg-panel hover:bg-chip"
      >
        <span className="size-2 rounded-[1px] bg-amber-deep" aria-hidden />
      </button>
    </span>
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
