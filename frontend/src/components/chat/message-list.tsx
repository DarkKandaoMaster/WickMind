"use client";

// 对话流（v2 灯下书页）：
// - 小灯：一行"头像 24 + 小灯"，下面衬线正文 17 / 1.9 占满对话栏宽度（没有左侧头像列）；
//   末尾依次是 产物引用细卡片 → 等待态 → "去上这一节"卡（自由提问）→ 掌握度卡（上课小结）→ 出处 → 读给我听。
// - 学生：--bubble 底气泡 15 / 1.6，右对齐；语音输入下方标"语音"。
// - note：前端插入的居中系统行（练习完成 · 答对 x / y · 已记入学习记录）。

import { useEffect, useRef, useState } from "react";
import { ArrowRight, Check, Loader2, Mic, Square, Volume2 } from "lucide-react";
import { cn } from "@/lib/utils";
import type { Artifact, LessonHint, LessonState, LessonSummary, Message } from "@/lib/api";
import type { WaitingStatus } from "@/store/chat";
import { MODALITY_META, modalityOf } from "@/lib/theme";
import { AssistantAvatar } from "@/components/mascot";
import { Ring, pct } from "@/components/ring";
import { useSpeech } from "@/lib/speech";
import { Citations } from "./citations";
import { Markdown } from "./markdown";
import { StatusCard } from "./status-card";

interface Props {
  messages: Message[];
  streamingId: string | null;
  status: WaitingStatus | null;
  theme?: string | null;
  profileId?: string | null;
  /** 学段名（"去上这一节"卡的副标题用） */
  profileName?: string | null;
  /** 上课会话的本节进度：掌握度卡要用 next_topic / next_unlocked */
  lesson?: LessonState | null;
  activeArtifactId?: string | null;
  onOpenArtifact?: (id: string) => void;
  onRetry?: () => void;
  onAlternative?: () => void;
  /** "去上这一节" / "开始下一节"：进入某节的上课会话 */
  onOpenLesson?: (topicId: string, sessionId?: string | null) => void;
  /** "再练一次" */
  onPracticeAgain?: () => void;
}

export function MessageList(props: Props) {
  const { messages, streamingId, status } = props;
  const bottomRef = useRef<HTMLDivElement>(null);
  const last = messages.at(-1);
  const lastContent = last?.content;
  // 文字之外，最后一条消息末尾还会陆续挂上产物引用 / 出处 / "去上这一节"卡 / 小结的掌握度卡，
  // 流结束时还会冒出"读给我听"一行——这些都要跟着滚到底，否则小结卡会被压在输入框下面
  const tail = [last?.artifacts?.length ?? 0, last?.citations?.length ?? 0, !!last?.lessonHint, !!last?.summary, !!streamingId].join("|");

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ block: "end" });
  }, [messages.length, lastContent, tail, status?.stageIndex, status?.done]);

  return (
    <div className="flex min-h-full w-full flex-col justify-end gap-6 pb-4 pt-6">
      {messages.map((m) =>
        m.role === "note" ? (
          <div
            key={m.id}
            className="flex items-center gap-1.5 self-center rounded-full bg-muted px-3 py-[5px] text-[13px] text-muted-foreground"
          >
            <Check className="size-3.5" aria-hidden />
            {m.content}
          </div>
        ) : m.role === "user" ? (
          <UserBubble key={m.id} message={m} />
        ) : (
          <AssistantMessage
            key={m.id}
            {...props}
            message={m}
            streaming={m.id === streamingId}
            status={status?.messageId === m.id ? status : null}
          />
        ),
      )}
      <div ref={bottomRef} />
    </div>
  );
}

function UserBubble({ message }: { message: Message }) {
  return (
    <div className="flex flex-col items-end gap-1.5">
      <div className="max-w-[78%] whitespace-pre-wrap rounded-[16px_16px_4px_16px] bg-bubble px-4 py-2.5 text-[15px] leading-[1.6] text-foreground">
        {message.content}
      </div>
      {message.voice && (
        <span className="inline-flex items-center gap-1.5 text-[12px] text-muted-foreground">
          <Mic className="size-3" aria-hidden />
          语音
        </span>
      )}
    </div>
  );
}

function AssistantMessage({
  message,
  streaming,
  status,
  theme,
  profileId,
  profileName,
  lesson,
  activeArtifactId,
  onOpenArtifact,
  onRetry,
  onAlternative,
  onOpenLesson,
  onPracticeAgain,
}: Props & { message: Message; streaming: boolean; status: WaitingStatus | null }) {
  const generating = streaming && !!status && !status.done;
  const thinking = streaming && !message.content && !status;
  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-center gap-2 text-[12.5px] leading-none text-muted-foreground">
        <AssistantAvatar theme={theme} size={24} pulsing={generating || thinking} />
        小灯
      </div>
      {(message.content || thinking) && (
        <div className="font-serif text-[17px] leading-[1.9] text-foreground">
          {message.content ? <Markdown content={message.content} /> : <Thinking />}
        </div>
      )}
      {message.artifacts?.map((a) => (
        <ArtifactRef key={a.id} artifact={a} active={a.id === activeArtifactId} onOpen={onOpenArtifact} />
      ))}
      {status && (
        <StatusCard
          status={status}
          onRetry={() => onRetry?.()}
          onAlternative={() => onAlternative?.()}
          onOpenWorkspace={message.artifacts?.length ? () => onOpenArtifact?.(message.artifacts!.at(-1)!.id) : undefined}
        />
      )}
      {!streaming && message.lessonHint && (
        <LessonHintCard hint={message.lessonHint} profileName={profileName} onOpen={() => onOpenLesson?.(message.lessonHint!.topic.id, message.lessonHint!.session_id)} />
      )}
      {message.summary && (
        <MasteryCard summary={message.summary} lesson={lesson} onNext={(id) => onOpenLesson?.(id)} onAgain={onPracticeAgain} />
      )}
      {!streaming && message.citations && message.citations.length > 0 && <Citations citations={message.citations} />}
      {!streaming && !!message.content && <SpeakButton id={message.id} text={message.content} profileId={profileId} />}
    </div>
  );
}

/** 产物引用：一行细卡片（图标 + 模态名 + 产物名 + "在右边 →"），点击切换工作区当前产物 */
function ArtifactRef({ artifact, active, onOpen }: { artifact: Artifact; active: boolean; onOpen?: (id: string) => void }) {
  const meta = MODALITY_META[modalityOf(artifact)];
  const Icon = meta.icon;
  return (
    <button
      type="button"
      onClick={() => onOpen?.(artifact.id)}
      aria-current={active || undefined}
      className={cn(
        "flex h-[42px] max-w-full items-center gap-2.5 self-start rounded-xl border bg-card pl-3 pr-3.5 text-[14px] leading-none transition-colors hover:border-primary/50",
        active && "border-primary/40",
      )}
    >
      <Icon className="size-[18px] shrink-0 text-primary-deep" aria-hidden />
      <span className="shrink-0 text-muted-foreground">{meta.label}</span>
      <span className="min-w-0 truncate font-semibold">{artifact.title}</span>
      <span className="flex shrink-0 items-center gap-1 pl-2 text-[13px] text-primary-deep">
        在右边
        <ArrowRight className="size-3.5" aria-hidden />
      </span>
    </button>
  );
}

/** 去上这一节（只在自由提问里）：主色浅底 + 节号 + 衬线知识点名 + "学段 · 掌握度 · 共 N 步" + 墨色按钮 */
function LessonHintCard({ hint, profileName, onOpen }: { hint: LessonHint; profileName?: string | null; onOpen: () => void }) {
  const [busy, setBusy] = useState(false);
  const progress = hint.mastery > 0 ? `掌握度 ${pct(hint.mastery)}` : "还没开始";
  return (
    <div className="flex items-center gap-3.5 rounded-[14px] bg-primary-soft py-3.5 pl-4 pr-3.5 font-sans">
      <div className="flex min-w-0 flex-1 flex-col gap-[3px]">
        <span className="text-[12.5px] font-semibold text-primary-deep">想系统地学一下？</span>
        <span className="flex min-w-0 items-baseline gap-2">
          <span className="shrink-0 font-mono text-[13px] text-primary-deep">{hint.topic.number}</span>
          <span className="truncate font-serif text-[16.5px] font-semibold">{hint.topic.title}</span>
        </span>
        <span className="text-[12.5px] text-foreground-2">
          {[profileName, progress, hint.steps_count ? `共 ${hint.steps_count} 步` : null].filter(Boolean).join(" · ")}
        </span>
      </div>
      <button
        type="button"
        disabled={busy}
        onClick={() => {
          setBusy(true);
          onOpen();
        }}
        className="ink-button flex h-10 shrink-0 items-center gap-1.5 rounded-[11px] px-3.5 text-[14px] font-semibold transition-opacity hover:opacity-90 disabled:opacity-60"
      >
        {hint.session_id ? "回到这一节" : "去上这一节"}
        <ArrowRight className="size-4" aria-hidden />
      </button>
    </div>
  );
}

/** 上课小结的掌握度卡：52px 环 + "42% → 78%" + 已掌握 + 墨色"开始下一节"（未解锁灰）+ "再练一次" */
function MasteryCard({
  summary,
  lesson,
  onNext,
  onAgain,
}: {
  summary: LessonSummary;
  lesson?: LessonState | null;
  onNext: (topicId: string) => void;
  onAgain?: () => void;
}) {
  const next = lesson?.next_topic ?? null;
  const unlocked = lesson ? lesson.next_unlocked : summary.mastered;
  return (
    <div className="flex flex-col gap-3.5 rounded-2xl border bg-card p-[18px] font-sans">
      <div className="flex items-center gap-3.5">
        <Ring value={summary.after} size={52} stroke={5} title={`本节掌握度 ${pct(summary.after)}`} />
        <div className="flex flex-col gap-0.5">
          <span className="text-[12.5px] text-muted-foreground">本节掌握度</span>
          <span className="flex items-center gap-2 font-serif text-[22px] font-bold">
            <span className="font-medium text-muted-foreground">{pct(summary.before)}</span>
            <ArrowRight className="size-4 text-foreground-2" aria-hidden />
            {pct(summary.after)}
          </span>
        </div>
        <span className="flex-1" />
        {summary.mastered && (
          <span className="flex items-center gap-1 text-[13px] font-semibold text-success">
            <Check className="size-4" aria-hidden />
            已掌握
          </span>
        )}
      </div>
      <div className="flex gap-2">
        {next ? (
          <button
            type="button"
            disabled={!unlocked}
            title={unlocked ? undefined : "本节掌握度到 60% 后解锁"}
            onClick={() => onNext(next.id)}
            className={cn(
              "flex h-11 min-w-0 flex-1 items-center justify-center gap-2 rounded-xl px-3 text-[14.5px] font-semibold transition-opacity",
              unlocked ? "ink-button hover:opacity-90" : "border border-dashed text-muted-foreground",
            )}
          >
            <span className="shrink-0">{unlocked ? "开始下一节" : "下一节"}</span>
            <span className="shrink-0 font-mono text-[12.5px] opacity-80">{next.number}</span>
            <span className="truncate">{unlocked ? next.title : "掌握后解锁"}</span>
          </button>
        ) : (
          <span className="flex h-11 flex-1 items-center justify-center rounded-xl bg-muted text-[14px] text-foreground-2">这是最后一节了</span>
        )}
        {onAgain && (
          <button
            type="button"
            onClick={onAgain}
            className="h-11 shrink-0 rounded-xl border bg-background px-4 text-[14px] text-foreground-2 transition-colors hover:text-foreground"
          >
            再练一次
          </button>
        )}
      </div>
    </div>
  );
}

/** 读给我听：弱色文字按钮；朗读中换成主色浅底胶囊（声波 + "正在朗读 0:04" + 停止） */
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
      <div className="flex">
        <button
          type="button"
          onClick={() => void speak(id, text, profileId)}
          className="-ml-2 flex h-[30px] items-center gap-1.5 rounded-lg px-2 font-sans text-[13px] text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
        >
          <Volume2 className="size-4" aria-hidden />
          读给我听
        </button>
      </div>
    );
  }
  const secs = Math.max(0, Math.floor((now - startedAt) / 1000));
  return (
    <div className="flex h-9 items-center gap-2.5 self-start rounded-full bg-primary-soft pl-3 pr-1.5 font-sans">
      {loading ? (
        <Loader2 className="size-4 animate-spin text-primary" aria-hidden />
      ) : (
        <span className="flex items-center gap-[3px]" aria-hidden>
          {[6, 12, 16, 9, 14, 7, 11, 5].map((h, i) => (
            <span
              key={i}
              className="w-[3px] origin-center animate-pulse rounded-sm bg-primary"
              style={{ height: h, animationDelay: `${i * 90}ms` }}
            />
          ))}
        </span>
      )}
      <span className="text-[13px] font-semibold text-primary-deep">
        {loading ? "准备声音…" : `正在朗读 ${Math.floor(secs / 60)}:${String(secs % 60).padStart(2, "0")}`}
      </span>
      <button
        type="button"
        onClick={stop}
        aria-label="停止朗读"
        className="flex size-7 items-center justify-center rounded-full bg-card text-primary-deep transition-opacity hover:opacity-80"
      >
        <Square className="size-3 fill-current" aria-hidden />
      </button>
    </div>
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
