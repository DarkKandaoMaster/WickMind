"use client";

// 课程（学生）：左侧章列表（教材 8 章，点了跳到该章）+ 主栏每章一块面板（章号 + 章名 + "开放 x / y 节 · 学完 z 节" + 进度条，
// 下面节行：节号 / 名称（选学小字）/ 掌握度 / 状态）。老师没开放的节灰显、带锁、不能点。

import { useEffect } from "react";
import Link from "next/link";
import type { Chapter, MapTopic } from "@/lib/api";
import { CheckMark, LockIcon, PageHead, ProgressBar, Skeleton } from "@/components/ui-kit";
import { MASTERED, chapterNo, isOpen, mapTopic, useCourse } from "@/store/course";

export default function CoursePage() {
  const chapters = useCourse((s) => s.chapters);
  const map = useCourse((s) => s.map);
  const load = useCourse((s) => s.load);
  const loadMap = useCourse((s) => s.loadMap);
  const error = useCourse((s) => s.error);

  useEffect(() => {
    void load();
    void loadMap(true);
  }, [load, loadMap]);

  const total = chapters?.reduce((n, c) => n + c.topics.length, 0) ?? 0;
  const opened = chapters?.reduce((n, c) => n + c.topics.filter(isOpen).length, 0) ?? 0;

  return (
    <div className="flex flex-1 flex-wrap items-start gap-6 p-4 md:p-6">
      <aside aria-label="章节" className="panel sticky top-[72px] hidden w-[236px] shrink-0 flex-col gap-0.5 p-2 md:flex">
        <div className="px-3 pb-2.5 pt-2 text-[12px] tracking-[0.08em] text-ink-2">
          教材 {chapters?.length ?? "–"} 章 · {total || "–"} 节
        </div>
        {chapters?.map((ch, i) => (
          <a key={ch.id} href={`#${ch.id}`} className="flex items-center gap-2.5 rounded-md px-3 py-2 text-[14px] no-underline hover:bg-chip">
            <span className="w-[18px] font-mono text-ink-2">{chapterNo(ch, i)}</span>
            <span className="min-w-0 flex-1 truncate">{ch.title}</span>
            <span className="font-mono text-[12px] text-ink-2">
              {ch.topics.filter(isOpen).length}/{ch.topics.length}
            </span>
          </a>
        ))}
      </aside>

      <main className="flex min-w-0 flex-[999_1_560px] flex-col gap-4">
        <PageHead title="课程" sub={chapters ? `${chapters.length} 章 ${total} 节 · 老师已开放 ${opened} 节` : "正在加载…"} />
        {error && !chapters && <p className="m-0 text-[13px] text-bad">课程目录没加载出来：{error}</p>}
        {!chapters ? (
          <Skeleton className="h-96" />
        ) : (
          chapters.map((ch, i) => <ChapterPanel key={ch.id} chapter={ch} no={chapterNo(ch, i)} topicsMap={(id) => mapTopic(map, id)} />)
        )}
      </main>
    </div>
  );
}

function ChapterPanel({ chapter, no, topicsMap }: { chapter: Chapter; no: number; topicsMap: (id: string) => MapTopic | null }) {
  const open = chapter.topics.filter(isOpen);
  const learned = chapter.topics.filter((t) => (topicsMap(t.id)?.mastery ?? 0) >= MASTERED).length;
  return (
    <section id={chapter.id} aria-labelledby={`${chapter.id}-title`} className="panel scroll-mt-[72px] overflow-hidden">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-line-soft px-4 py-3.5">
        <span className="font-mono text-[12px] text-ink-2">第 {no} 章</span>
        <h2 id={`${chapter.id}-title`} className="m-0 text-[16px] font-bold">
          {chapter.title}
        </h2>
        <span className="font-mono text-[12px] text-ink-2">
          开放 {open.length} / {chapter.topics.length} 节 · 学完 {learned} 节
        </span>
        <div className="ml-auto flex w-[160px] items-center">
          <ProgressBar value={chapter.topics.length ? learned / chapter.topics.length : 0} label={`学完 ${learned} / ${chapter.topics.length} 节`} />
        </div>
      </div>
      <ul className="m-0 list-none p-0 text-[14px]">
        {chapter.topics.map((t) => {
          const m = topicsMap(t.id);
          const ok = isOpen(t);
          const mastered = (m?.mastery ?? 0) >= MASTERED;
          return (
            <li key={t.id} className="border-b border-line-soft last:border-b-0">
              {ok ? (
                <Link
                  href={`/course/${t.id}`}
                  className="grid min-h-[46px] grid-cols-[48px_1fr_auto] items-center gap-2 px-4 py-2 no-underline hover:bg-[#fbfcfd] md:grid-cols-[56px_1fr_160px_96px]"
                >
                  <span className="font-mono text-ink-2">{t.number}</span>
                  <span className="min-w-0 font-medium">
                    {t.title}
                    {t.optional && <span className="ml-1.5 text-[12px] font-normal text-ink-2">选学</span>}
                  </span>
                  <span className="hidden items-center gap-2 md:flex">
                    {m && m.attempts > 0 ? (
                      <>
                        <ProgressBar value={m.mastery} />
                        <span className="w-9 text-right font-mono text-[12px] text-ink-2">{Math.round(m.mastery * 100)}%</span>
                      </>
                    ) : null}
                  </span>
                  <span className="flex items-center justify-end gap-1.5 text-[13px] text-ink-2">
                    {mastered ? (
                      <>
                        <CheckMark />
                        已学完
                      </>
                    ) : m && m.attempts > 0 ? (
                      "继续"
                    ) : (
                      "开始"
                    )}
                  </span>
                </Link>
              ) : (
                <div className="grid min-h-[46px] grid-cols-[48px_1fr_auto] items-center gap-2 px-4 py-2 text-ink-2 md:grid-cols-[56px_1fr_160px_96px]" aria-disabled>
                  <span className="font-mono">{t.number}</span>
                  <span className="min-w-0">{t.title}</span>
                  <span className="hidden md:block" />
                  <span className="flex items-center justify-end gap-1.5 text-[12px]">
                    <LockIcon />
                    未开放
                  </span>
                </div>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}
