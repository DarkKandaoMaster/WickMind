"use client";

// 会话页顶栏（76，两种）与上课会话的"本节"步骤条（46）。都没有"已连接"状态点。
// - 自由提问：小字"[对话图标] 自由提问 · 课程名" + 衬线标题。
// - 上课：左 = 小字"第 5 章 · 章名" + 等宽 deep 节号（后端给的 number）+ 衬线知识点名；竖线后 = 本章各节掌握度小环（当前节 deep 加粗，点进地图）；
//   最右 = 下一节（不硬锁，始终可点）：本节已掌握 / 后端说已解锁 → 墨色实心"下一节 5.6 … →"；否则描边按钮，悬停提示建议先掌握本节。

import Link from "next/link";
import { ArrowRight, Check, MessageSquare } from "lucide-react";
import type { LessonState, LessonStepDef, TopicRef } from "@/lib/api";
import { Ring } from "@/components/ring";
import { cn } from "@/lib/utils";

const HEADER = "flex h-[76px] shrink-0 items-center border-b bg-background pl-7 pr-5";

export function FreeHeader({ title, courseName, indent }: { title: string; courseName?: string | null; indent?: boolean }) {
  return (
    <header className={cn(HEADER, "gap-4", indent && "pl-14")}>
      <div className="flex min-w-0 flex-col gap-0.5">
        <span className="flex items-center gap-1.5 text-[12.5px] text-muted-foreground">
          <MessageSquare className="size-3.5" aria-hidden />
          自由提问{courseName ? ` · ${courseName}` : ""}
        </span>
        <h1 className="truncate font-serif text-[21px] font-bold">{title}</h1>
      </div>
    </header>
  );
}

export function LessonHeader({
  topic,
  lesson,
  indent,
  onNext,
}: {
  topic: TopicRef;
  lesson: LessonState | null;
  indent?: boolean;
  onNext: (topicId: string) => void;
}) {
  const next = lesson?.next_topic ?? null;
  // 只影响强调样式，不再锁按钮
  const emphasized = !!lesson?.next_unlocked || !!lesson?.mastered;
  return (
    <header className={cn(HEADER, "gap-[22px]", indent && "pl-14")}>
      <div className="flex min-w-0 shrink-0 flex-col gap-0.5">
        <span className="font-mono text-[12.5px] text-muted-foreground">
          {(topic.chapter_number ?? topic.chapter_index) ? `第 ${topic.chapter_number ?? topic.chapter_index} 章` : ""}
          {topic.chapter_title ? ` · ${topic.chapter_title}` : ""}
        </span>
        <h1 className="flex items-baseline gap-2.5 whitespace-nowrap font-serif text-[21px] font-bold">
          <span className="font-mono text-[15px] font-medium text-primary-deep">{topic.number}</span>
          <span className="truncate">{topic.title}</span>
          {topic.optional && (
            <span className="shrink-0 self-center rounded-[5px] border px-1 py-px font-sans text-[11px] font-normal leading-[1.4] text-muted-foreground" title="选学内容">
              选学
            </span>
          )}
        </h1>
      </div>

      {lesson && lesson.chapter_topics.length > 0 && (
        <nav aria-label="本章各节" className="hidden h-9 min-w-0 items-center gap-4 overflow-hidden border-l pl-[22px] xl:flex">
          {lesson.chapter_topics.map((t) => (
            <Link
              key={t.id}
              href="/map"
              title={`${t.number} ${t.title} · 掌握度 ${Math.round(t.mastery * 100)}%`}
              className={cn(
                "flex shrink-0 items-center gap-1.5 whitespace-nowrap text-[13px] transition-colors hover:text-foreground",
                t.current || t.id === topic.id ? "font-semibold text-primary-deep" : "text-muted-foreground",
              )}
            >
              <Ring value={t.mastery} size={16} stroke={3} />
              {t.title}
            </Link>
          ))}
        </nav>
      )}

      <span className="flex-1" />
      {next && (
        <button
          type="button"
          onClick={() => onNext(next.id)}
          title={emphasized ? undefined : "建议先把本节练熟再往下学"}
          className={cn(
            "flex h-10 shrink-0 items-center gap-2 whitespace-nowrap rounded-xl px-4 text-[14px] font-semibold transition-opacity",
            emphasized ? "ink-button hover:opacity-90" : "border bg-card text-foreground-2 hover:bg-muted hover:text-foreground",
          )}
        >
          下一节
          <span className="font-mono text-[12.5px] opacity-80">{next.number}</span>
          {next.title}
          <ArrowRight className="size-4" aria-hidden />
        </button>
      )}
    </header>
  );
}

/** 对话栏顶部"本节"步骤条：完成 = 主色实心勾、进行中 = 主色圈点、未开始 = 灰圈，之间细连线 */
export function StepBar({ steps }: { steps: (LessonStepDef & { state?: "done" | "current" | "todo" | string })[] }) {
  return (
    // 五步（预习讲解 / 算法演示 / 练习 / 编程 / 小结）在 470 宽的对话栏里放不下"本节"字样与宽间距：步数多时收紧
    <div
      aria-label="本节步骤"
      className={cn(
        "flex h-[46px] shrink-0 items-center overflow-x-auto border-b border-border-soft",
        steps.length >= 5 ? "gap-1.5 px-[22px]" : "gap-2.5 px-[30px]",
      )}
    >
      {steps.length < 5 && <span className="shrink-0 pr-1 text-[12.5px] font-semibold tracking-[0.04em] text-muted-foreground">本节</span>}
      {steps.map((s, i) => (
        <StepItem key={s.id} step={s} last={i === steps.length - 1} />
      ))}
    </div>
  );
}

function StepItem({ step, last }: { step: LessonStepDef & { state?: string }; last: boolean }) {
  const state = step.state ?? "todo";
  return (
    <>
      <span
        className={cn(
          "flex shrink-0 items-center gap-1.5 whitespace-nowrap text-[13px]",
          state === "done" && "text-foreground-2",
          state === "current" && "font-semibold text-foreground",
          state === "todo" && "text-muted-foreground",
        )}
        aria-current={state === "current" ? "step" : undefined}
      >
        {state === "done" ? (
          <span className="flex size-[18px] items-center justify-center rounded-full bg-primary text-white">
            <Check className="size-3" strokeWidth={3} aria-hidden />
          </span>
        ) : state === "current" ? (
          <span className="flex size-[18px] items-center justify-center rounded-full border-2 border-primary">
            <span className="size-2 rounded-full bg-primary" />
          </span>
        ) : (
          <span className="size-[18px] rounded-full border-[1.5px] border-border" />
        )}
        {step.label}
      </span>
      {!last && <span className="h-px min-w-2 flex-1 bg-border" aria-hidden />}
    </>
  );
}
