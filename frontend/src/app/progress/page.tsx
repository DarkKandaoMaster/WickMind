"use client";

// 我的进度（StudentProgress.dc.html，合并了旧的 /map 与 /report）：页头"我的进度" + "导出学习报告（PDF）"（→ /report）
// → 8 章小卡（章号 / 章名 / 学完 x/y 节 + 进度条；当前章墨色边框，点了切换下面的表）
// → 主栏：该章各节掌握度表（节 / 名称 / 掌握度 / 次数 / 最近；未开放的节灰显）；
//   右栏：作业列表（状态芯片）+ 本周（来自 /api/learner/report?days=7）+ 小灯的话（map.suggestions[0]）。

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { api, type LearnerReport, type StudentAssignment } from "@/lib/api";
import { CheckMark, LampCard, PageHead, ProgressBar, SectionHead, Skeleton } from "@/components/ui-kit";
import { openLesson } from "@/lib/lesson";
import { KIND_LABEL, STATUS_LABEL, shortDateTime, useAssignments } from "@/store/assignments";
import { useAuth } from "@/store/auth";
import { MASTERED, chapterNo, isOpen, mapTopic, useCourse } from "@/store/course";
import { useProfile } from "@/store/profile";
import { cn } from "@/lib/utils";

function md(iso: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return `${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

export default function ProgressPage() {
  const router = useRouter();
  const user = useAuth((s) => s.user);
  const profileId = useProfile((s) => s.profileId);
  const chapters = useCourse((s) => s.chapters);
  const map = useCourse((s) => s.map);
  const load = useCourse((s) => s.load);
  const loadMap = useCourse((s) => s.loadMap);
  const assignments = useAssignments((s) => s.list);
  const loadAssignments = useAssignments((s) => s.load);
  const [report, setReport] = useState<LearnerReport | null>(null);
  const [picked, setPicked] = useState<string | null>(null);

  useEffect(() => {
    void load();
    void loadMap(true);
    void loadAssignments(true);
  }, [load, loadMap, loadAssignments]);

  useEffect(() => {
    if (!profileId) return;
    let alive = true;
    api
      .getReport(profileId, 7)
      .then((r) => alive && setReport(r))
      .catch(() => alive && setReport(null));
    return () => {
      alive = false;
    };
  }, [profileId]);

  const stats = useMemo(
    () =>
      (chapters ?? []).map((ch, i) => {
        const learned = ch.topics.filter((t) => (mapTopic(map, t.id)?.mastery ?? 0) >= MASTERED).length;
        const touched = ch.topics.some((t) => (mapTopic(map, t.id)?.attempts ?? 0) > 0);
        return { ch, no: chapterNo(ch, i), learned, touched, total: ch.topics.length };
      }),
    [chapters, map],
  );
  // 当前章：最近学过、还没学完的章 → 第一章没学完的
  const currentId = useMemo(() => {
    const recentTopic = map?.recent.find((r) => r.topic)?.topic?.id;
    const byRecent = stats.find((s) => recentTopic && s.ch.topics.some((t) => t.id === recentTopic));
    if (byRecent && byRecent.learned < byRecent.total) return byRecent.ch.id;
    return (stats.find((s) => s.touched && s.learned < s.total) ?? stats.find((s) => s.learned < s.total) ?? stats[0])?.ch.id ?? null;
  }, [stats, map]);
  const selId = picked ?? currentId;
  const sel = stats.find((s) => s.ch.id === selId) ?? null;
  const suggestion = map?.suggestions[0] ?? null;

  return (
    <div className="flex flex-1 flex-col gap-4 p-4 md:p-6">
      <PageHead
        title="我的进度"
        sub={[map?.course_title, user?.class?.name, map ? `已掌握 ${map.totals.mastered} / ${map.totals.topics} 节` : null].filter(Boolean).join(" · ")}
        actions={
          <Link href="/report" className="btn no-underline">
            导出学习报告（PDF）
          </Link>
        }
      />

      {!chapters ? (
        <Skeleton className="h-24" />
      ) : (
        <section aria-label="各章进度" className="grid gap-3 [grid-template-columns:repeat(auto-fit,minmax(min(150px,100%),1fr))]">
          {stats.map((s) => {
            const on = s.ch.id === selId;
            return (
              <button
                key={s.ch.id}
                type="button"
                aria-current={on ? "true" : undefined}
                onClick={() => setPicked(s.ch.id)}
                className={cn(
                  "flex cursor-pointer flex-col gap-2 rounded-lg border bg-panel px-4 py-3.5 text-left font-[inherit]",
                  on ? "border-ink" : "border-line hover:border-btn-line",
                )}
              >
                <span className="font-mono text-[12px] text-ink-2">
                  第 {s.no} 章{s.ch.id === currentId ? " · 进行中" : ""}
                </span>
                <span className={cn("text-[14px] text-ink", on ? "font-bold" : "font-medium")}>{s.ch.title}</span>
                <span className="flex w-full items-center gap-2.5">
                  <ProgressBar value={s.total ? s.learned / s.total : 0} />
                  <span className="font-mono text-[12px] text-ink">
                    {s.learned}/{s.total} 节
                  </span>
                </span>
              </button>
            );
          })}
        </section>
      )}

      <div className="flex flex-wrap items-start gap-6">
        <main className="min-w-0 flex-[999_1_560px]">
          <section className="panel overflow-hidden">
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-line-soft px-4 py-3.5">
              <h2 className="m-0 text-[14px] font-bold">{sel ? `第 ${sel.no} 章 各节掌握度` : "各节掌握度"}</h2>
              <span className="text-[12px] text-ink-2">掌握度到 60% 算掌握 · 次数 = 练习 / 演示 / 编程记过几次</span>
            </div>
            {!sel ? (
              <Skeleton className="m-4 h-60" />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[520px] border-collapse text-[14px]">
                  <thead>
                    <tr className="text-left text-[12px] text-ink-2">
                      <th className="w-[64px] px-4 py-2.5 font-normal">节</th>
                      <th className="px-2 py-2.5 font-normal">名称</th>
                      <th className="w-[180px] px-2 py-2.5 font-normal">掌握度</th>
                      <th className="w-[56px] px-2 py-2.5 font-normal">次数</th>
                      <th className="w-[72px] px-4 py-2.5 text-right font-normal">最近</th>
                    </tr>
                  </thead>
                  <tbody>
                    {sel.ch.topics.map((t) => {
                      const m = mapTopic(map, t.id);
                      const open = isOpen(t);
                      const started = !!m && m.attempts > 0;
                      return (
                        <tr key={t.id} className={cn("border-t border-line-soft", !open && "text-ink-2")}>
                          <td className="px-4 py-[11px] font-mono text-ink-2">{t.number}</td>
                          <td className="px-2 py-[11px]">
                            {open ? (
                              <Link href={`/course/${t.id}`} className="font-medium no-underline">
                                {t.title}
                              </Link>
                            ) : (
                              <span>{t.title}</span>
                            )}
                            {t.optional && <span className="ml-1.5 text-[12px] text-ink-2">选学</span>}
                            {!open && <span className="ml-1.5 text-[12px]">未开放</span>}
                          </td>
                          <td className="px-2 py-[11px]">
                            {started ? (
                              <span className="flex items-center gap-2.5">
                                <ProgressBar value={m!.mastery} />
                                <span className="w-11 text-right font-mono text-[12px]">{Math.round(m!.mastery * 100)}%</span>
                                {m!.mastery >= MASTERED && <CheckMark label="已掌握" />}
                              </span>
                            ) : (
                              <span className="text-[13px] text-ink-2">未开始</span>
                            )}
                          </td>
                          <td className="px-2 py-[11px] font-mono text-[13px]">{started ? m!.attempts : "—"}</td>
                          <td className="px-4 py-[11px] text-right font-mono text-[12px] text-ink-2">{md(m?.last_seen_at ?? null)}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </main>

        <aside className="flex w-full flex-col gap-4 lg:w-[320px] lg:shrink-0">
          <section className="panel flex flex-col gap-3 p-4">
            <SectionHead title="作业" count={assignments ? assignments.length : undefined} />
            {!assignments ? (
              <p className="m-0 text-[13px] text-ink-2">还没有作业。</p>
            ) : assignments.length === 0 ? (
              <p className="m-0 text-[13px] text-ink-2">老师还没布置作业。</p>
            ) : (
              <ul className="m-0 flex list-none flex-col p-0">
                {assignments.map((a) => (
                  <AssignmentRow key={a.id} a={a} />
                ))}
              </ul>
            )}
          </section>

          {report && (
            <section className="panel flex flex-col gap-2.5 p-4">
              <SectionHead title="最近 7 天" />
              <dl className="m-0 grid grid-cols-3 gap-2 text-center">
                <Stat label="学过的节" value={report.totals.lessons_done} />
                <Stat label="练习答对" value={`${report.totals.correct}/${report.totals.total}`} />
                <Stat label="约（分钟）" value={report.totals.minutes_estimate} />
              </dl>
              {report.highlights[0] && <p className="m-0 text-[12px] leading-[1.6] text-ink-2">{report.highlights[0]}</p>}
            </section>
          )}

          {suggestion && (
            <LampCard
              title="小灯的话"
              actions={
                <>
                  <button
                    type="button"
                    className="btn btn-amber btn-sm"
                    onClick={() => void openLesson(router, { profileId, topicId: suggestion.topic.id })}
                  >
                    去 {suggestion.topic.number}
                  </button>
                </>
              }
            >
              <p className="m-0">
                {suggestion.title}
                {suggestion.detail ? `：${suggestion.detail}` : ""}
              </p>
            </LampCard>
          )}
        </aside>
      </div>
    </div>
  );
}

function Stat({ label, value }: { label: string; value: string | number }) {
  return (
    <div className="flex flex-col gap-0.5 rounded-md bg-bg py-2">
      <dd className="m-0 font-mono text-[18px] font-medium">{value}</dd>
      <dt className="text-[12px] text-ink-2">{label}</dt>
    </div>
  );
}

function AssignmentRow({ a }: { a: StudentAssignment }) {
  const done = a.required_steps.filter((s) => s.done).length;
  const finished = a.status === "done" || a.status === "late";
  const chip =
    a.status === "done" ? "chip" : a.status === "overdue" ? "chip bg-bad-soft text-bad" : a.status === "in_progress" ? "chip chip-amber" : "chip chip-line";
  const when = finished
    ? a.completed_at
      ? `完成于 ${shortDateTime(a.completed_at)}`
      : "已完成"
    : `${a.due_at ? `截止 ${shortDateTime(a.due_at)}` : "不设截止"}${done ? ` · ${done} / ${a.required_steps.length} 步` : ""}`;
  return (
    <li className="border-b border-line-soft py-2.5 first:pt-0 last:border-b-0 last:pb-0">
      <Link href={`/assignments/${a.id}`} className="flex items-center gap-3 no-underline">
        <span className="flex min-w-0 flex-1 flex-col gap-0.5">
          <span className="truncate text-[14px] font-medium">
            {KIND_LABEL[a.kind] ?? "作业"} · {a.topic.number} {a.topic.title}
          </span>
          <span className="font-mono text-[12px] text-ink-2">{when}</span>
        </span>
        <span className={chip}>{STATUS_LABEL[a.status] ?? a.status}</span>
      </Link>
    </li>
  );
}
