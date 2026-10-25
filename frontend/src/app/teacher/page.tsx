"use client";

// 老师 · 课程目录（Main.dc.html）：左 236 章列表（章号 / 章名 / 开放 x/y；当前章墨色）
// → 主栏：章号小标 + 章名 + "n 节 · 已开放 m 节 · 本章进行中的作业 k 份" + 「全部开放」「布置作业」
//   + 节表格（节 / 名称 / 内容芯片 / 班级完成（掌握 ≥60% 的人数）/ 作业芯片 / 开放开关 → PATCH /api/teacher/topics/{id}）
// → 右栏 272：进行中的作业 / 本章资料（教材页码）/ 小灯（按班级掌握度给一句建议，纯规则）。
// 节开放接口没有（404）时当作全部开放、开关不可点。

import { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { api, errorText, type Assignment, type AssignmentSummary, type ClassMastery, type TeacherSyllabus } from "@/lib/api";
import { ClassPicker, NewClassForm, TeacherEmpty, gateError } from "@/components/teacher/common";
import { LampCard, ProgressBar, Skeleton, Toggle } from "@/components/ui-kit";
import { KIND_LABEL, shortDateTime } from "@/store/assignments";
import { useCourse } from "@/store/course";
import { useTeacher } from "@/store/teacher";
import { cn } from "@/lib/utils";

type Row = Assignment & { summary: AssignmentSummary };
const MASTERED = 0.6;
const CONTENT_LABEL: Record<string, string> = { explain: "讲义", animation: "演示", game: "练习", codelab: "编程" };

export default function TeacherCoursePage() {
  return (
    <Suspense fallback={null}>
      <CourseDirectory />
    </Suspense>
  );
}

function CourseDirectory() {
  const router = useRouter();
  const params = useSearchParams();
  const classes = useTeacher((s) => s.classes);
  const classId = useTeacher((s) => s.classId);
  const classErr = useTeacher((s) => s.error);
  const loadClasses = useTeacher((s) => s.load);
  const pick = useTeacher((s) => s.pick);
  const pubChapters = useCourse((s) => s.chapters);
  const loadCourse = useCourse((s) => s.load);

  const [syl, setSyl] = useState<TeacherSyllabus | null>(null);
  const [open, setOpen] = useState<Record<string, boolean> | null>(null);
  const [openApi, setOpenApi] = useState(true);
  const [mastery, setMastery] = useState<ClassMastery | null>(null);
  const [rows, setRows] = useState<Row[] | null>(null);
  const [chapterId, setChapterId] = useState<string | null>(params.get("chapter"));
  const [gate, setGate] = useState<ReturnType<typeof gateError> | "error" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<Set<string>>(new Set());

  useEffect(() => {
    void loadClasses();
    void loadCourse();
    api.teacher
      .syllabus()
      .then(setSyl)
      .catch((e) => {
        setGate(gateError(e) ?? "error");
        setError(errorText(e));
      });
    api.teacher.topics
      .list()
      .then((list) => setOpen(Object.fromEntries(list.map((t) => [t.topic_id, t.open]))))
      .catch(() => {
        setOpen({});
        setOpenApi(false);
      });
  }, [loadClasses, loadCourse]);

  useEffect(() => {
    if (classErr) setGate(gateError(classErr) ?? "error");
  }, [classErr]);

  const loadAssignments = useCallback(async () => {
    if (!classId) return;
    try {
      setRows(await api.teacher.assignments.list({ classId }));
    } catch (e) {
      setError(errorText(e));
    }
  }, [classId]);
  useEffect(() => {
    setRows(null);
    void loadAssignments();
  }, [loadAssignments]);

  // 默认章：最近一份作业所在的章 → 第一章
  const chapters = useMemo(() => syl?.chapters ?? [], [syl]);
  const curId = useMemo(() => {
    if (chapterId && chapters.some((c) => c.id === chapterId)) return chapterId;
    const t = rows?.find((r) => !r.archived && r.topic)?.topic?.id;
    return chapters.find((c) => t && c.topics.some((x) => x.id === t))?.id ?? chapters[0]?.id ?? null;
  }, [chapterId, chapters, rows]);
  const chapter = chapters.find((c) => c.id === curId) ?? null;

  useEffect(() => {
    if (!classId || !curId) return;
    let alive = true;
    setMastery(null);
    api.teacher.classes
      .mastery(classId, curId)
      .then((m) => alive && setMastery(m))
      .catch(() => alive && setMastery(null));
    return () => {
      alive = false;
    };
  }, [classId, curId]);

  const isOpen = useCallback((id: string) => open?.[id] !== false, [open]);
  const setTopicOpen = async (ids: string[], value: boolean) => {
    if (!openApi || !ids.length) return;
    setBusy((b) => new Set([...b, ...ids]));
    setOpen((o) => ({ ...(o ?? {}), ...Object.fromEntries(ids.map((id) => [id, value])) }));
    try {
      await Promise.all(ids.map((id) => api.teacher.topics.setOpen(id, value)));
      void loadCourse(true);
    } catch (e) {
      setError(errorText(e));
      setOpen((o) => ({ ...(o ?? {}), ...Object.fromEntries(ids.map((id) => [id, !value])) }));
    } finally {
      setBusy((b) => new Set([...b].filter((x) => !ids.includes(x))));
    }
  };

  if (gate) return <TeacherEmpty kind={gate} message={error ?? undefined} />;

  const current = classes?.find((c) => c.id === classId) ?? null;
  const students = mastery?.students ?? [];
  const nStudents = current?.student_count ?? students.length;
  const done = (topicId: string) => students.filter((s) => (s.mastery[topicId] ?? 0) >= MASTERED).length;
  const active = (rows ?? []).filter((r) => !r.archived);
  const chapterActive = chapter ? active.filter((r) => r.topic && chapter.topics.some((t) => t.id === r.topic!.id)) : [];
  const openCount = chapter ? chapter.topics.filter((t) => isOpen(t.id)).length : 0;
  const closedIds = chapter ? chapter.topics.filter((t) => !isOpen(t.id)).map((t) => t.id) : [];
  const pubChapter = pubChapters?.find((c) => c.id === curId) ?? null;
  const newHref = (topic?: string) => `/teacher/assignments/new?${new URLSearchParams({ ...(classId ? { class: classId } : {}), ...(topic ? { topic } : {}) })}`;

  // 小灯：本章已开放、有人学过、平均掌握度最低的一节
  const weak = chapter
    ?.topics.filter((t) => isOpen(t.id))
    .map((t) => ({ t, avg: mastery?.topic_avg[t.id] ?? null, below: students.filter((s) => s.mastery[t.id] != null && (s.mastery[t.id] ?? 0) < MASTERED).length }))
    .filter((x) => x.avg != null && x.below > 0)
    .sort((a, b) => (a.avg ?? 0) - (b.avg ?? 0))[0];

  return (
    <div className="flex flex-1 flex-wrap items-start gap-6 p-4 md:p-6">
      <aside aria-label="章节" className="panel flex w-full flex-col gap-0.5 p-2 md:sticky md:top-[72px] md:w-[236px] md:shrink-0">
        <div className="px-3 pb-2.5 pt-2 text-[12px] tracking-[0.08em] text-ink-2">
          教材 {chapters.length || "–"} 章 · {chapters.reduce((n, c) => n + c.topics.length, 0) || "–"} 节
        </div>
        {!syl ? (
          <Skeleton className="m-2 h-60" />
        ) : (
          chapters.map((c) => {
            const on = c.id === curId;
            return (
              <button
                key={c.id}
                type="button"
                aria-current={on ? "true" : undefined}
                onClick={() => setChapterId(c.id)}
                className={cn(
                  "flex cursor-pointer items-center gap-2.5 rounded-md border-0 px-3 py-[9px] text-left text-[14px] font-[inherit]",
                  on ? "bg-ink text-white" : "bg-transparent text-ink hover:bg-chip",
                )}
              >
                <span className={cn("w-[18px] font-mono", on ? "text-amber" : "text-ink-2")}>{c.number}</span>
                <span className={cn("min-w-0 flex-1 truncate", on && "font-medium")}>{c.title}</span>
                <span className={cn("font-mono text-[12px]", on ? "text-on-ink-2" : "text-ink-2")}>
                  {c.topics.filter((t) => isOpen(t.id)).length}/{c.topics.length}
                </span>
              </button>
            );
          })
        )}
      </aside>

      <main className="flex min-w-0 flex-[999_1_560px] flex-col gap-4">
        <div className="flex flex-wrap items-end gap-4">
          <div className="flex min-w-0 flex-col gap-1.5">
            <div className="font-mono text-[13px] text-ink-2">{chapter ? `第 ${chapter.number} 章` : " "}</div>
            <h1 className="m-0 text-[24px] font-bold leading-tight tracking-[-0.01em] md:text-[30px]">{chapter?.title ?? "课程目录"}</h1>
            <div className="text-[14px] text-ink-2">
              {chapter
                ? `${chapter.topics.length} 节 · 已开放 ${openCount} 节 · 本章进行中的作业 ${chapterActive.length} 份`
                : "正在加载…"}
            </div>
          </div>
          <div className="ml-auto flex flex-wrap gap-2">
            <button
              type="button"
              className="btn"
              disabled={!openApi || !closedIds.length}
              title={!openApi ? "节开放接口不可用" : closedIds.length ? `开放本章其余 ${closedIds.length} 节` : "本章已全部开放"}
              onClick={() => void setTopicOpen(closedIds, true)}
            >
              全部开放
            </button>
            <button type="button" className="btn btn-ink" disabled={!classId} onClick={() => router.push(newHref())}>
              布置作业
            </button>
          </div>
        </div>

        {classes && classes.length > 1 && <ClassPicker classes={classes} value={classId} onPick={pick} />}
        {classes && classes.length === 0 && (
          <section className="panel flex flex-col gap-2 p-4">
            <p className="m-0 text-[14px] font-bold">还没有班级</p>
            <p className="m-0 text-[13px] text-ink-2">先建一个班，再到“班级”页生成学生邀请码发给学生。</p>
            <NewClassForm autoFocus onCreated={(c) => void loadClasses(true).then(() => pick(c.id))} />
          </section>
        )}
        {error && <p className="m-0 rounded-md bg-bad-soft px-3 py-2 text-[13px] text-bad">{error}</p>}

        <div className="panel overflow-x-auto">
          {!chapter ? (
            <Skeleton className="m-4 h-72" />
          ) : (
            <table className="w-full min-w-[760px] border-collapse text-[14px]">
              <thead>
                <tr className="text-left text-[12px] text-ink-2">
                  <th scope="col" className="w-14 border-b border-line px-4 py-3 font-medium">
                    节
                  </th>
                  <th scope="col" className="border-b border-line px-2 py-3 font-medium">
                    名称
                  </th>
                  <th scope="col" className="w-[220px] border-b border-line px-2 py-3 font-medium">
                    内容
                  </th>
                  <th scope="col" className="w-[170px] border-b border-line px-2 py-3 font-medium">
                    班级完成
                  </th>
                  <th scope="col" className="w-[120px] border-b border-line px-2 py-3 font-medium">
                    作业
                  </th>
                  <th scope="col" className="w-[72px] border-b border-line px-4 py-3 text-right font-medium">
                    开放
                  </th>
                </tr>
              </thead>
              <tbody>
                {chapter.topics.map((t, i) => {
                  const last = i === chapter.topics.length - 1;
                  const on = isOpen(t.id);
                  const n = done(t.id);
                  const as = active.filter((r) => r.topic?.id === t.id);
                  const td = cn("px-2 py-3", !last && "border-b border-line-soft");
                  return (
                    <tr key={t.id} className={cn(!on && "text-ink-2")}>
                      <td className={cn(td, "px-4 font-mono text-ink-2")}>{t.number}</td>
                      <td className={td}>
                        <Link href={`/course/${t.id}`} className={cn("no-underline", on ? "font-medium" : "font-normal text-ink-2")}>
                          {t.title}
                        </Link>
                        {t.optional && <span className="ml-1.5 text-[12px] text-ink-2">选学</span>}
                      </td>
                      <td className={td}>
                        <div className="flex flex-wrap gap-1.5">
                          {t.steps
                            .filter((s) => CONTENT_LABEL[s.kind])
                            .map((s) => (
                              <span key={s.id} className="chip">
                                {CONTENT_LABEL[s.kind]}
                              </span>
                            ))}
                        </div>
                      </td>
                      <td className={td}>
                        {mastery && nStudents > 0 ? (
                          <div className="flex items-center gap-2.5">
                            <ProgressBar value={n / nStudents} label={`${n} / ${nStudents} 人掌握`} />
                            <span className="w-11 font-mono text-[12px] text-ink-2">
                              {n}/{nStudents}
                            </span>
                          </div>
                        ) : (
                          <span className="text-ink-2">—</span>
                        )}
                      </td>
                      <td className={td}>
                        {as.length ? (
                          <div className="flex flex-wrap gap-1">
                            {as.map((a) => (
                              <Link key={a.id} href={`/teacher/assignments/${a.id}`} className="chip chip-line no-underline">
                                {KIND_LABEL[a.kind] ?? "作业"}
                                {a.due_at ? ` · ${shortDateTime(a.due_at).slice(0, 5)}` : ""}
                              </Link>
                            ))}
                          </div>
                        ) : on ? (
                          <Link href={newHref(t.id)} className="text-[12px] text-ink-2 no-underline">
                            布置 ›
                          </Link>
                        ) : (
                          <span className="text-ink-2">—</span>
                        )}
                      </td>
                      <td className={cn(td, "px-4 text-right")}>
                        <Toggle
                          on={on}
                          label={`${t.number} ${on ? "已开放" : "未开放"}`}
                          disabled={!openApi || busy.has(t.id)}
                          onChange={(v) => void setTopicOpen([t.id], v)}
                        />
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}
          {chapter && (
            <div className="border-t border-line-soft px-4 py-2.5 text-[12px] text-ink-2">
              关掉的节学生在课程里看得到但点不开；{openApi ? "改动立即生效。" : "节开放接口暂不可用，当前按全部开放显示。"}
            </div>
          )}
        </div>
      </main>

      <aside aria-label="班级概况" className="flex w-full flex-col gap-4 lg:w-[272px] lg:shrink-0">
        <section className="panel flex flex-col gap-3 p-4">
          <h2 className="m-0 text-[14px] font-bold">进行中的作业</h2>
          {rows === null ? (
            <Skeleton className="h-16" />
          ) : active.length === 0 ? (
            <p className="m-0 text-[13px] text-ink-2">还没有。点“布置作业”从某一节勾内容发给全班。</p>
          ) : (
            active.slice(0, 4).map((a) => (
              <Link key={a.id} href={`/teacher/assignments/${a.id}`} className="flex flex-col gap-1 rounded-md bg-bg px-3 py-2.5 no-underline">
                <span className="text-[14px] font-medium">
                  {KIND_LABEL[a.kind] ?? "作业"} · {a.topic ? `${a.topic.number} ${a.topic.title}` : a.title}
                </span>
                <span className="font-mono text-[12px] text-ink-2">
                  {a.due_at ? `截止 ${shortDateTime(a.due_at)}` : "不设截止"} · 已完成 {a.summary.done + a.summary.late} / {a.summary.total}
                </span>
              </Link>
            ))
          )}
          {active.length > 4 && (
            <Link href="/teacher/assignments" className="text-[13px] text-ink-2 no-underline">
              全部 {active.length} 份 ›
            </Link>
          )}
        </section>

        {chapter && (
          <section className="panel flex flex-col gap-2.5 p-4">
            <h2 className="m-0 text-[14px] font-bold">本章资料</h2>
            <div className="flex items-center gap-2.5 text-[14px]">
              <BookIcon />
              <span className="flex-1">教材第 {chapter.number} 章</span>
              <span className="font-mono text-[12px] text-ink-2">
                {pubChapter?.book_pages && pubChapter.book_pages.length >= 2 ? `第 ${pubChapter.book_pages[0]}～${pubChapter.book_pages[1]} 页` : "教材"}
              </span>
            </div>
            <p className="m-0 text-[12px] leading-[1.6] text-ink-2">小灯回答学生问题时按教材与课件给出处（页码）。</p>
          </section>
        )}

        {chapter && (
          <LampCard
            actions={
              weak ? (
                <button type="button" className="btn btn-amber btn-sm" onClick={() => router.push(newHref(weak.t.id))}>
                  给 {weak.t.number} 布置练习
                </button>
              ) : closedIds.length && openApi ? (
                <button type="button" className="btn btn-amber btn-sm" onClick={() => void setTopicOpen([closedIds[0]], true)}>
                  开放 {chapter.topics.find((t) => t.id === closedIds[0])?.number}
                </button>
              ) : undefined
            }
          >
            {weak
              ? `${weak.below} 位学生在 ${weak.t.number}「${weak.t.title}」还没到 60%（班级平均 ${Math.round((weak.avg ?? 0) * 100)}%）。要不要给这一节布置一次练习？`
              : closedIds.length
                ? `本章还有 ${closedIds.length} 节没开放。讲到哪一节就打开哪一节，学生课前就能预习。`
                : mastery && students.length
                  ? "本章学过的节，班里大多数同学都过了 60%。"
                  : "学生开始学这一章后，这里会提示哪一节掌握得最差。"}
          </LampCard>
        )}
      </aside>
    </div>
  );
}

function BookIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="var(--ink-2)" strokeWidth="1.8" aria-hidden>
      <path d="M4 5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2V5Z" />
      <path d="M4 19a2 2 0 0 1 2-2h13" />
    </svg>
  );
}
