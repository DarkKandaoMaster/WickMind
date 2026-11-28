"use client";

// 目录：顶部当前教材信息条（字封面小卡 + 书名 + 版本 + "切换"）→ 单元卡片网格（大号单元序号 + 单元名 + 课数 + 进度环，
// 进度 = 该单元课的平均掌握度）→ 点开单元，卡片展开成整行的课列表（课号、课名、知识点胶囊（点了去节页）、状态胶囊
// 新 / 学习中 / 已掌握；topics 为空的课灰显"暂未收录"，点了开一个自由提问会话，把课名作为第一句话）。
// 数据：store/course.ts 的 textbook（/api/learner/textbook，退回教材目录或知识点树拼的默认目录）+ map（掌握度兜底）。
// 大学数据结构走自动生成的默认教材，同一套界面。
// 游戏版：K12 学段（profile.scene_style 有值）这个路由换成单元闯关地图（components/game/unit-map-view.tsx），下面是大学的目录。
// ?unit=<单元 id>（首页单元卡链过来）：教材加载好后自动展开该单元并滚动过去。

import { Suspense, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import type { LessonStatus, TextbookLesson, TextbookUnit } from "@/lib/api";
import { EmptyNote, ErrorLine, Skeleton } from "@/components/ui-kit";
import { ProgressRing } from "@/components/catalog/progress-ring";
import { TextbookCover } from "@/components/catalog/textbook-cover";
import { lessonHref, openFreeLesson } from "@/lib/lesson";
import { lessonProgress, useCourse } from "@/store/course";
import { useCatalog } from "@/store/catalog";
import { useLearning } from "@/store/learning";
import { cn } from "@/lib/utils";
import { useGameStyle } from "@/components/game/stage";
import { UnitMapView } from "@/components/game/unit-map-view";

const STATUS_LABEL: Record<LessonStatus, string> = { new: "新", learning: "学习中", mastered: "已掌握", unmapped: "暂未收录" };

export default function CoursePage() {
  return (
    <Suspense fallback={null}>
      <CourseSwitch />
    </Suspense>
  );
}

/** K12（profile.scene_style 有值）= 单元闯关地图；大学 = 原来的目录 */
function CourseSwitch() {
  const gameStyle = useGameStyle();
  return gameStyle ? <UnitMapView gameStyle={gameStyle} /> : <CourseView />;
}

function CourseView() {
  const unitParam = useSearchParams().get("unit");
  const textbook = useCourse((s) => s.textbook);
  const map = useCourse((s) => s.map);
  const loadTextbook = useCourse((s) => s.loadTextbook);
  const loadMap = useCourse((s) => s.loadMap);
  const error = useCourse((s) => s.textbookError);
  const stageId = useLearning((s) => (s.ready ? s.stageId : null));
  const catalog = useCatalog((s) => s.catalog);
  const openPanel = useCatalog((s) => s.openPanel);
  const [openUnit, setOpenUnit] = useState<string | null>(null);

  useEffect(() => {
    void loadTextbook(true);
    void loadMap(true);
  }, [loadTextbook, loadMap]);

  // 换教材：收起展开的单元
  useEffect(() => setOpenUnit(null), [textbook?.id]);

  // ?unit=：同一本教材 + 同一参数只自动展开一次（之后学生自己收起不再被撑开）
  const appliedUnit = useRef<string | null>(null);
  useEffect(() => {
    if (!unitParam || !textbook) return;
    const key = `${textbook.id}:${unitParam}`;
    if (appliedUnit.current === key || !textbook.units.some((u) => u.id === unitParam)) return;
    appliedUnit.current = key;
    setOpenUnit(unitParam);
    // 等展开后的这一帧画出来再滚（教材可能先给缓存再给新数据，所以不在清理函数里取消）
    requestAnimationFrame(() =>
      document.getElementById(`unit-${unitParam}`)?.scrollIntoView({ behavior: "smooth", block: "start" }),
    );
  }, [unitParam, textbook]);

  const stage = catalog?.stages.find((s) => s.id === stageId) ?? null;

  const units = useMemo(
    () =>
      (textbook?.units ?? []).map((unit) => {
        const lessons = unit.lessons.map((lesson) => ({ lesson, ...lessonProgress(lesson, map) }));
        const mapped = lessons.filter((x) => x.status !== "unmapped");
        const mastery = typeof unit.mastery === "number" ? unit.mastery : mapped.length ? mapped.reduce((n, x) => n + x.mastery, 0) / mapped.length : 0;
        return { unit, lessons, mastery, mapped: mapped.length, mastered: mapped.filter((x) => x.status === "mastered").length };
      }),
    [textbook, map],
  );
  const totalLessons = units.reduce((n, u) => n + u.lessons.length, 0);
  const totalMapped = units.reduce((n, u) => n + u.mapped, 0);

  return (
    <div className="flex flex-1 justify-center p-4 md:p-6">
      <main className="flex min-w-0 max-w-[1120px] flex-1 flex-col gap-5">
        {/* 当前教材信息条 */}
        {!textbook ? (
          <Skeleton className="h-[104px]" />
        ) : (
          <section aria-label="当前教材" className="panel flex flex-wrap items-center gap-4 px-4 py-3.5 md:px-5">
            <TextbookCover size="sm" title={textbook.title} volume={textbook.volume} short={textbook.short} color={textbook.cover_color} />
            <div className="flex min-w-0 flex-1 flex-col gap-1">
              <div className="flex flex-wrap items-center gap-2 text-[12px] text-ink-2">
                {stage && <span className="chip chip-amber">{stage.name}</span>}
                <span className="truncate">{[textbook.short, textbook.publisher].filter(Boolean).join(" · ")}</span>
              </div>
              <h1 className="m-0 truncate text-[20px] font-bold leading-snug md:text-[24px]">
                {textbook.title}
                {textbook.volume && <span className="ml-2 text-[14px] font-medium text-ink-2">{textbook.volume}</span>}
              </h1>
              <div className="font-mono text-[12px] text-ink-2">
                {units.length} 单元 · {totalLessons} 课{totalMapped < totalLessons ? ` · 已收录 ${totalMapped} 课` : ""}
              </div>
            </div>
            <button type="button" className="btn" onClick={() => openPanel("popover")}>
              切换教材
            </button>
          </section>
        )}

        {error && !textbook && <ErrorLine>教材目录没加载出来：{error}</ErrorLine>}

        {!textbook ? (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {Array.from({ length: 6 }, (_, i) => (
              <Skeleton key={i} className="h-[132px]" />
            ))}
          </div>
        ) : units.length === 0 ? (
          <EmptyNote className="panel">这本教材还没有目录。</EmptyNote>
        ) : (
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {units.map((u, i) => (
              <UnitCard
                key={u.unit.id}
                index={i}
                unit={u.unit}
                lessons={u.lessons}
                mastery={u.mastery}
                mapped={u.mapped}
                mastered={u.mastered}
                textbookId={textbook.id || null}
                open={openUnit === u.unit.id}
                onToggle={() => setOpenUnit((cur) => (cur === u.unit.id ? null : u.unit.id))}
              />
            ))}
          </div>
        )}
      </main>
    </div>
  );
}

type LessonRow = { lesson: TextbookLesson; mastery: number; status: LessonStatus };

function UnitCard({
  index,
  unit,
  lessons,
  mastery,
  mapped,
  mastered,
  textbookId,
  open,
  onToggle,
}: {
  index: number;
  unit: TextbookUnit;
  lessons: LessonRow[];
  mastery: number;
  mapped: number;
  mastered: number;
  textbookId: string | null;
  open: boolean;
  onToggle: () => void;
}) {
  const id = `unit-${unit.id}`;
  return (
    <section
      id={id}
      aria-labelledby={`${id}-title`}
      className={cn("panel flex scroll-mt-[72px] flex-col overflow-hidden transition-shadow", open ? "col-span-full border-ink" : "hover:shadow-[0_4px_12px_rgba(22,33,59,0.10)]")}
    >
      <button
        type="button"
        aria-expanded={open}
        aria-controls={`${id}-lessons`}
        onClick={onToggle}
        className="flex w-full cursor-pointer items-center gap-4 border-0 bg-transparent px-4 py-4 text-left text-ink md:px-5"
      >
        <span className="w-[52px] shrink-0 font-mono text-[34px] font-bold leading-none text-ink">{String(index + 1).padStart(2, "0")}</span>
        <span className="flex min-w-0 flex-1 flex-col gap-1">
          <span className="truncate text-[12px] text-ink-2">{unit.number}</span>
          <span id={`${id}-title`} className="line-clamp-2 text-[16px] font-bold leading-snug">
            {unit.title}
          </span>
          <span className="font-mono text-[12px] text-ink-2">
            {lessons.length} 课{mapped > 0 ? ` · 掌握 ${mastered} 课` : " · 暂未收录"}
          </span>
        </span>
        <ProgressRing value={mastery} label={`单元掌握度 ${Math.round(mastery * 100)}%`} />
        <svg
          width="16"
          height="16"
          viewBox="0 0 24 24"
          fill="none"
          stroke="var(--ink-2)"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden
          className={cn("shrink-0 transition-transform", open && "rotate-180")}
        >
          <path d="M6 9l6 6 6-6" />
        </svg>
      </button>
      {open && <LessonList id={`${id}-lessons`} lessons={lessons} textbookId={textbookId} />}
    </section>
  );
}

function LessonList({ id, lessons, textbookId }: { id: string; lessons: LessonRow[]; textbookId: string | null }) {
  const router = useRouter();
  const [busy, setBusy] = useState<string | null>(null);

  const freeAsk = async (lesson: TextbookLesson) => {
    if (busy) return;
    setBusy(lesson.id);
    try {
      await openFreeLesson(router, { textbookId, lessonId: lesson.id, title: `${lesson.number} ${lesson.title}`.trim() });
    } catch {
      setBusy(null);
    }
  };

  return (
    <ul id={id} className="m-0 list-none border-t border-line-soft p-0 text-[14px]">
      {lessons.map(({ lesson, mastery, status }) => {
        const unmapped = status === "unmapped";
        const first = lesson.topics[0];
        const href = first ? lessonHref(first.id, { textbookId, lessonId: lesson.id }) : null;
        return (
          <li key={lesson.id} className={cn("flex flex-wrap items-center gap-x-3 gap-y-2 border-b border-line-soft px-4 py-3 last:border-b-0 md:px-5", unmapped && "bg-bg/60")}>
            <span className={cn("w-[64px] shrink-0 font-mono text-[13px]", "text-ink-2")}>{lesson.number}</span>
            {href ? (
              <Link href={href} className="min-w-0 flex-[1_1_220px] font-medium no-underline">
                {lesson.title}
                {lesson.page ? <span className="ml-2 font-mono text-[12px] font-normal text-ink-2">p.{lesson.page}</span> : null}
              </Link>
            ) : (
              <button
                type="button"
                onClick={() => void freeAsk(lesson)}
                disabled={busy !== null}
                className="min-w-0 flex-[1_1_220px] cursor-pointer border-0 bg-transparent p-0 text-left text-[14px] text-ink-2 hover:text-ink disabled:cursor-default"
                title="这一课还没有对应的知识点，点了直接问小灯"
              >
                {busy === lesson.id ? "正在叫小灯…" : lesson.title}
                {lesson.page ? <span className="ml-2 font-mono text-[12px]">p.{lesson.page}</span> : null}
              </button>
            )}
            <span className="flex min-w-0 flex-wrap items-center gap-1.5">
              {lesson.topics.map((t) => (
                <Link key={t.id} href={lessonHref(t.id, { textbookId, lessonId: lesson.id })} className="chip chip-line no-underline hover:bg-chip">
                  {t.title}
                </Link>
              ))}
            </span>
            <span className="ml-auto flex shrink-0 items-center gap-2">
              {!unmapped && mastery > 0 && <span className="font-mono text-[12px] text-ink-2">{Math.round(mastery * 100)}%</span>}
              <StatusChip status={status} />
            </span>
          </li>
        );
      })}
    </ul>
  );
}

function StatusChip({ status }: { status: LessonStatus }) {
  const cls = status === "mastered" ? "chip chip-amber" : status === "learning" ? "chip bg-ink text-white" : status === "unmapped" ? "chip text-ink-2" : "chip chip-line";
  return <span className={cls}>{STATUS_LABEL[status]}</span>;
}
