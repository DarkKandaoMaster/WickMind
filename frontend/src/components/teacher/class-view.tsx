"use client";

// 班级（TeacherClass.dc.html）：页头（"班级" + 班名 + "n 名学生 · 课程名"）→ 学生邀请码条（HTTPS 下有复制按钮）
// → 主栏：掌握度热力表（选章；只列老师已开放的节；琥珀深浅五档 + 每人平均；点名字看报告）+ 学生名单（搜索 / 用户名 / 加入时间 /
//   已掌握节数 / 最近活跃 / 看报告）；
// → 右栏：本周（7 天内活跃人数）/ 需要关注（从没来过、三天没来、本章平均 < 40%）/ 我的班级（切换 + 新建班级）。
// /teacher/class（当前班级）与 /teacher/class/[id] 共用。

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { api, errorText, type ClassMastery, type StudentRow, type TeacherSyllabus } from "@/lib/api";
import { InvitePanel } from "@/components/teacher/invite-panel";
import { ClassPicker, NewClassForm, TeacherEmpty, fullDateTime, gateError, heatColor, studentName } from "@/components/teacher/common";
import { EmptyNote, PageHead, Skeleton } from "@/components/ui-kit";
import { recentTime } from "@/lib/lesson";
import { useProfile } from "@/store/profile";
import { useTeacher } from "@/store/teacher";
import { cn } from "@/lib/utils";

const DAY = 86_400_000;

export function ClassView({ classId }: { classId: string | null }) {
  const router = useRouter();
  const classes = useTeacher((s) => s.classes);
  const classErr = useTeacher((s) => s.error);
  const loadClasses = useTeacher((s) => s.load);
  const pick = useTeacher((s) => s.pick);
  const courseName = useProfile((s) => s.pack?.name ?? null);
  const [syl, setSyl] = useState<TeacherSyllabus | null>(null);
  const [open, setOpen] = useState<Record<string, boolean>>({});
  const [chapterId, setChapterId] = useState<string | null>(null);
  const [students, setStudents] = useState<StudentRow[] | null>(null);
  const [mastery, setMastery] = useState<ClassMastery | null>(null);
  const [q, setQ] = useState("");
  const [gate, setGate] = useState<ReturnType<typeof gateError> | "error" | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    void loadClasses();
    api.teacher
      .syllabus()
      .then(setSyl)
      .catch(() => setSyl(null));
    api.teacher.topics
      .list()
      .then((l) => setOpen(Object.fromEntries(l.map((t) => [t.topic_id, t.open]))))
      .catch(() => setOpen({}));
  }, [loadClasses]);

  // 进页面就把这个班记为当前班级（顶栏、课程目录跟着变）
  useEffect(() => {
    if (classId && classes?.some((c) => c.id === classId)) pick(classId);
  }, [classId, classes, pick]);

  useEffect(() => {
    if (!classId) return;
    setStudents(null);
    api.teacher.classes
      .students(classId)
      .then(setStudents)
      .catch((e) => {
        setGate(gateError(e) ?? "error");
        setError(errorText(e));
      });
  }, [classId]);

  // 默认章：本班最近一份作业所在章 → 有开放节的第一章
  useEffect(() => {
    if (!syl || chapterId || !classId) return;
    const first = syl.chapters[0]?.id ?? null;
    api.teacher.assignments
      .list({ classId })
      .then((rows) => {
        const t = rows.find((r) => !r.archived && r.topic)?.topic?.id;
        setChapterId(syl.chapters.find((c) => t && c.topics.some((x) => x.id === t))?.id ?? first);
      })
      .catch(() => setChapterId(first));
  }, [syl, chapterId, classId]);

  useEffect(() => {
    if (!classId || !chapterId) return;
    let alive = true;
    setMastery(null);
    api.teacher.classes
      .mastery(classId, chapterId)
      .then((m) => alive && setMastery(m))
      .catch(() => alive && setMastery(null));
    return () => {
      alive = false;
    };
  }, [classId, chapterId]);

  const topics = useMemo(() => (mastery?.topics ?? []).filter((t) => open[t.id] !== false), [mastery, open]);
  const now = Date.now();
  const filtered = useMemo(() => {
    const k = q.trim().toLowerCase();
    if (!students) return [];
    return k ? students.filter((s) => studentName(s).toLowerCase().includes(k) || s.username.toLowerCase().includes(k)) : students;
  }, [students, q]);

  if (classErr) return <TeacherEmpty kind={gateError(classErr) ?? "error"} message={errorText(classErr)} />;
  if (gate) return <TeacherEmpty kind={gate} message={error ?? undefined} />;

  const cls = classes?.find((c) => c.id === classId) ?? null;
  if (classes && classes.length === 0) {
    return (
      <div className="flex flex-1 flex-col gap-4 p-4 md:p-6">
        <PageHead kicker="班级" title="还没有班级" sub="先建一个班，再生成学生邀请码发给学生。" />
        <div className="panel max-w-[480px] p-4">
          <NewClassForm autoFocus onCreated={(c) => void loadClasses(true).then(() => router.push(`/teacher/class/${c.id}`))} />
        </div>
      </div>
    );
  }
  if (classes && classId && !cls) return <TeacherEmpty kind="missing" />;

  const chapter = syl?.chapters.find((c) => c.id === chapterId) ?? null;
  const avgOf = (m: Record<string, number | null>) => {
    const v = topics.map((t) => m[t.id]).filter((x): x is number => x != null);
    return v.length ? v.reduce((a, b) => a + b, 0) / v.length : null;
  };
  const active7 = (students ?? []).filter((s) => s.last_active_at && now - new Date(s.last_active_at).getTime() < 7 * DAY).length;
  const watch = [
    ...(students ?? []).filter((s) => !s.last_active_at).map((s) => ({ s, why: "注册后还没来学过" })),
    ...(students ?? [])
      .filter((s) => s.last_active_at && now - new Date(s.last_active_at).getTime() > 3 * DAY)
      .map((s) => ({ s, why: `${Math.floor((now - new Date(s.last_active_at!).getTime()) / DAY)} 天没来` })),
    ...(mastery?.students ?? [])
      .filter((r) => {
        const a = avgOf(r.mastery);
        return a != null && a < 0.4;
      })
      .map((r) => ({ s: { ...r.student } as { id: string; username: string; display_name: string | null }, why: `本章平均 ${Math.round((avgOf(r.mastery) ?? 0) * 100)}%` })),
  ].slice(0, 6);

  return (
    <div className="flex flex-1 flex-col gap-4 p-4 md:p-6">
      <PageHead
        kicker="班级"
        title={cls?.name ?? "正在加载…"}
        sub={cls ? [`${cls.student_count} 名学生`, courseName].filter(Boolean).join(" · ") : undefined}
      />
      {classId && <InvitePanel classId={classId} />}

      <div className="flex flex-wrap items-start gap-6">
        <main className="flex min-w-0 flex-[999_1_600px] flex-col gap-4">
          <section className="panel overflow-hidden" aria-labelledby="heat-title">
            <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-line-soft px-4 py-3.5">
              <h2 id="heat-title" className="m-0 text-[14px] font-bold">
                掌握度热力表
              </h2>
              <span className="text-[12px] text-ink-2">{chapter ? `第 ${chapter.number} 章 · 已开放的 ${topics.length} 节` : ""}</span>
              <span className="ml-auto flex flex-wrap items-center gap-2 text-[12px] text-ink-2">
                {[
                  [null, "未开始"],
                  [0.2, "<40%"],
                  [0.5, "40–60%"],
                  [0.7, "60–80%"],
                  [0.9, "≥80%"],
                ].map(([v, label]) => (
                  <span key={String(label)} className="flex items-center gap-1">
                    <span className="inline-block size-3 rounded-[3px]" style={{ background: heatColor(v as number | null) }} />
                    {label}
                  </span>
                ))}
              </span>
            </div>
            {syl && (
              <div role="tablist" aria-label="章" className="flex flex-wrap gap-1 border-b border-line-soft px-4 py-2.5">
                {syl.chapters.map((c) => {
                  const on = c.id === chapterId;
                  return (
                    <button
                      key={c.id}
                      type="button"
                      role="tab"
                      aria-selected={on}
                      title={c.title}
                      onClick={() => setChapterId(c.id)}
                      className={cn(
                        "h-7 cursor-pointer rounded-md border-0 px-2.5 text-[12px] font-[inherit]",
                        on ? "bg-ink text-white" : "bg-transparent text-ink-2 hover:bg-chip hover:text-ink",
                      )}
                    >
                      第 {c.number} 章
                    </button>
                  );
                })}
              </div>
            )}
            {!mastery ? (
              <Skeleton className="m-4 h-48" />
            ) : mastery.students.length === 0 ? (
              <EmptyNote className="m-4">班里还没有学生。把上面的邀请码发给学生，他们注册后就会出现在这里。</EmptyNote>
            ) : topics.length === 0 ? (
              <EmptyNote className="m-4">这一章还没有开放的节。</EmptyNote>
            ) : (
              <div className="overflow-x-auto">
                <table className="border-collapse text-[13px]">
                  <thead>
                    <tr className="text-[12px] text-ink-2">
                      <th scope="col" className="sticky left-0 z-10 min-w-[120px] bg-panel px-4 py-2.5 text-left font-medium">
                        学生
                      </th>
                      {topics.map((t) => (
                        <th key={t.id} scope="col" className="w-[56px] min-w-[56px] px-0.5 py-2.5 font-mono font-medium" title={`${t.number} ${t.title}`}>
                          {t.number}
                        </th>
                      ))}
                      <th scope="col" className="px-4 py-2.5 text-right font-medium">
                        平均
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {mastery.students.map((row) => {
                      const avg = avgOf(row.mastery);
                      return (
                        <tr key={row.student.id}>
                          <th scope="row" className="sticky left-0 z-10 bg-panel px-4 py-[3px] text-left font-medium">
                            <Link href={`/report?user=${row.student.id}`} className="whitespace-nowrap no-underline" title="看学习报告">
                              {studentName(row.student)}
                            </Link>
                          </th>
                          {topics.map((t) => {
                            const v = row.mastery[t.id];
                            return (
                              <td key={t.id} className="p-[3px]" title={`${studentName(row.student)} · ${t.number}：${v == null ? "未开始" : `${Math.round(v * 100)}%`}`}>
                                <span className="block h-7 rounded-[4px]" style={{ background: heatColor(v) }} />
                              </td>
                            );
                          })}
                          <td className="px-4 py-[3px] text-right font-mono text-[12px]">{avg == null ? "—" : `${Math.round(avg * 100)}%`}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <section className="panel overflow-hidden" aria-labelledby="roster-title">
            <div className="flex flex-wrap items-center gap-3 border-b border-line-soft px-4 py-3">
              <h2 id="roster-title" className="m-0 text-[14px] font-bold">
                学生名单
              </h2>
              <span className="font-mono text-[12px] text-ink-2">{students ? `${students.length} 人` : ""}</span>
              <input
                value={q}
                onChange={(e) => setQ(e.target.value)}
                placeholder="搜姓名或用户名"
                aria-label="搜索学生"
                className="field ml-auto h-8 w-[200px] text-[13px]"
              />
            </div>
            {!students ? (
              <Skeleton className="m-4 h-32" />
            ) : students.length === 0 ? (
              <EmptyNote className="m-4">还没有学生。</EmptyNote>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[600px] border-collapse text-[14px]">
                  <thead>
                    <tr className="text-left text-[12px] text-ink-2">
                      <th className="px-4 py-2.5 font-medium">姓名</th>
                      <th className="px-2 py-2.5 font-medium">用户名</th>
                      <th className="px-2 py-2.5 font-medium">加入时间</th>
                      <th className="px-2 py-2.5 font-medium">已掌握</th>
                      <th className="px-2 py-2.5 font-medium">最近活跃</th>
                      <th className="px-4 py-2.5 text-right font-medium">操作</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filtered.map((s) => (
                      <tr key={s.id} className="border-t border-line-soft">
                        <td className="px-4 py-2.5 font-medium">{studentName(s)}</td>
                        <td className="px-2 py-2.5 font-mono text-[13px] text-ink-2">{s.username}</td>
                        <td className="px-2 py-2.5 font-mono text-[12px] text-ink-2">{fullDateTime(s.created_at).slice(0, 10) || "—"}</td>
                        <td className="px-2 py-2.5 font-mono text-[13px]">{s.mastered} 节</td>
                        <td className="px-2 py-2.5 font-mono text-[12px] text-ink-2" title={fullDateTime(s.last_active_at)}>
                          {s.last_active_at ? recentTime(s.last_active_at) : "—"}
                        </td>
                        <td className="px-4 py-2.5 text-right">
                          <Link href={`/report?user=${s.id}`} className="text-[13px] no-underline">
                            看报告
                          </Link>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </main>

        <aside className="flex w-full flex-col gap-4 lg:w-[272px] lg:shrink-0">
          <section className="panel flex flex-col gap-2 p-4">
            <h2 className="m-0 text-[14px] font-bold">本周</h2>
            <div className="flex items-baseline justify-between text-[13px]">
              <span className="text-ink-2">7 天内来过的学生</span>
              <span className="font-mono text-[16px] font-medium">
                {students ? `${active7} / ${students.length}` : "—"}
              </span>
            </div>
          </section>
          <section className="panel flex flex-col gap-2.5 p-4">
            <h2 className="m-0 text-[14px] font-bold">需要关注</h2>
            {!students ? (
              <Skeleton className="h-12" />
            ) : watch.length === 0 ? (
              <p className="m-0 text-[13px] text-ink-2">暂时没有。</p>
            ) : (
              watch.map(({ s, why }, i) => (
                <div key={s.id + i} className="flex items-center gap-2 text-[14px]">
                  <span className="font-medium">{studentName(s)}</span>
                  <span className="min-w-0 flex-1 truncate text-[12px] text-ink-2">{why}</span>
                  <Link href={`/report?user=${s.id}`} className="shrink-0 text-[12px] text-ink-2 no-underline">
                    看报告
                  </Link>
                </div>
              ))
            )}
          </section>
          <section className="panel flex flex-col gap-3 p-4">
            <h2 className="m-0 text-[14px] font-bold">我的班级</h2>
            {classes && <ClassPicker classes={classes} value={classId} onPick={(id) => router.push(`/teacher/class/${id}`)} />}
            <NewClassForm onCreated={(c) => void loadClasses(true).then(() => router.push(`/teacher/class/${c.id}`))} />
          </section>
        </aside>
      </div>
    </div>
  );
}
