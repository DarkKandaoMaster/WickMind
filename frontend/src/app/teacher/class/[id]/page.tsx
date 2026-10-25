"use client";

// 班级掌握度（/teacher/class/[id]?chapter=ch5）：学生 × 知识点热力表。
// 章筛选（默认第 5 章，"全书"= 不传 chapter）；格子按掌握度 0～1 用 --primary 透明度渐变、写百分数，没学过（null）画空格；
// ≥60% 的格子加粗（已掌握）。最右列 = 本章已掌握节数；底部一行 = 各节平均（只平均学过的人）。点学生名进 /report?user=。
// 热力表上方是"学生邀请码"（components/teacher/invite-panel.tsx）：生成 / 复制 / 停用本班学生码。

import { Suspense, use, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { api, errorText, type ClassMastery, type TeacherSyllabus } from "@/lib/api";
import { TeacherEmpty, TeacherHeader, fullDateTime, gateError, studentName } from "@/components/teacher/common";
import { InvitePanel } from "@/components/teacher/invite-panel";
import { relativeDay } from "@/lib/lesson";
import { cn } from "@/lib/utils";

const MASTERED = 0.6; // 与后端 learner.service.MASTERED 一致
const ALL = "all";

export default function ClassMasteryPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  return (
    <Suspense fallback={null}>
      <ClassMasteryView id={id} />
    </Suspense>
  );
}

function ClassMasteryView({ id }: { id: string }) {
  const router = useRouter();
  const search = useSearchParams();
  const chapter = search.get("chapter") || "ch5";
  const [chapters, setChapters] = useState<TeacherSyllabus["chapters"] | null>(null);
  const [data, setData] = useState<ClassMastery | null>(null);
  const [gate, setGate] = useState<ReturnType<typeof gateError> | "error" | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.teacher
      .syllabus()
      .then((s) => setChapters(s.chapters))
      .catch(() => setChapters([]));
  }, []);

  const load = useCallback(async () => {
    setData(null);
    try {
      setData(await api.teacher.classes.mastery(id, chapter === ALL ? null : chapter));
    } catch (e) {
      setGate(gateError(e) ?? "error");
      setError(errorText(e));
    }
  }, [id, chapter]);

  useEffect(() => {
    void load();
  }, [load]);

  if (gate) return <TeacherEmpty kind={gate} message={error ?? undefined} />;

  const pick = (c: string) => router.replace(`/teacher/class/${id}?chapter=${c}`);
  const chTitle = chapter === ALL ? "全书" : (chapters?.find((c) => c.id === chapter)?.title ?? "");
  const chNum = chapters?.find((c) => c.id === chapter)?.number;

  return (
    <main className="flex min-h-0 flex-1 flex-col overflow-y-auto">
      <TeacherHeader
        back={{ href: `/teacher?class=${id}`, label: "教学" }}
        title="班级掌握度"
        subtitle={
          data
            ? `${data.class?.name ?? ""} · ${data.students.length} 名学生 · ${chapter === ALL ? "全书" : `第 ${chNum ?? ""} 章 ${chTitle}`} ${data.topics.length} 节`
            : "正在加载…"
        }
      />

      <div className="flex flex-col gap-4 px-12 pb-10">
        <InvitePanel classId={id} />

        {chapters && chapters.length > 0 && (
          <div role="tablist" aria-label="章" className="flex w-fit flex-wrap gap-0.5 rounded-full bg-desk p-1">
            {[...chapters.map((c) => ({ id: c.id, label: `第 ${c.number} 章`, title: c.title })), { id: ALL, label: "全书", title: "全部章节" }].map((c) => {
              const on = c.id === chapter;
              return (
                <button
                  key={c.id}
                  type="button"
                  role="tab"
                  aria-selected={on}
                  title={c.title}
                  onClick={() => !on && pick(c.id)}
                  className={cn(
                    "h-[30px] rounded-full px-3 text-[13px] transition-colors",
                    on ? "bg-card font-semibold text-foreground shadow-[0_1px_3px_rgba(80,55,20,0.12)]" : "text-foreground-2 hover:text-foreground",
                  )}
                >
                  {c.label}
                </button>
              );
            })}
          </div>
        )}

        {data ? (
          data.students.length === 0 ? (
            <p className="rounded-2xl border border-dashed bg-card px-6 py-10 text-center text-[14px] text-muted-foreground">班里还没有学生。生成邀请码发给学生，他们注册后就会出现在这里。</p>
          ) : (
            <>
              <div className="overflow-x-auto rounded-2xl border bg-card">
                <table className="border-collapse text-[13px]">
                  <thead>
                    <tr className="border-b">
                      <th className="sticky left-0 z-10 min-w-[150px] bg-card py-2 pl-5 pr-3 text-left align-bottom text-[12.5px] font-normal text-muted-foreground">
                        学生
                      </th>
                      {data.topics.map((t) => (
                        <th key={t.id} className="w-[58px] min-w-[58px] px-0.5 py-2 align-bottom font-normal" title={`${t.number} ${t.title}`}>
                          <span className="flex flex-col items-center gap-0.5">
                            <span className="font-mono text-[12px] text-primary-deep">{t.number}</span>
                            <span className="line-clamp-2 h-[30px] text-center text-[11px] leading-[1.35] text-muted-foreground">{t.title}</span>
                          </span>
                        </th>
                      ))}
                      <th className="px-3 py-2 text-right align-bottom text-[12.5px] font-normal whitespace-nowrap text-muted-foreground">已掌握</th>
                      <th className="py-2 pl-2 pr-5 text-left align-bottom text-[12.5px] font-normal whitespace-nowrap text-muted-foreground">最近活动</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.students.map((row) => (
                      <tr key={row.student.id} className="border-b border-border-soft">
                        <td className="sticky left-0 z-10 bg-card py-1 pl-5 pr-3">
                          <Link href={`/report?user=${row.student.id}`} className="flex flex-col leading-[1.35] hover:underline" title="看这个学生的学习报告">
                            <span className="font-medium whitespace-nowrap">{studentName(row.student)}</span>
                            {row.student.display_name && <span className="font-mono text-[11px] text-muted-foreground">{row.student.username}</span>}
                          </Link>
                        </td>
                        {data.topics.map((t) => (
                          <Cell key={t.id} v={row.mastery[t.id]} label={`${studentName(row.student)} · ${t.number} ${t.title}`} />
                        ))}
                        <td className="px-3 py-1 text-right font-mono whitespace-nowrap">
                          {row.mastered}
                          <span className="text-muted-foreground"> / {data.topics.length}</span>
                        </td>
                        <td className="py-1 pl-2 pr-5 font-mono text-[12px] whitespace-nowrap text-muted-foreground" title={fullDateTime(row.last_active_at)}>
                          {row.last_active_at ? relativeDay(row.last_active_at) : "—"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                  <tfoot>
                    <tr className="border-t-[1.5px] border-foreground/30">
                      <td className="sticky left-0 z-10 bg-card py-1 pl-5 pr-3 text-[12.5px] font-semibold text-foreground-2">各节平均</td>
                      {data.topics.map((t) => (
                        <Cell key={t.id} v={data.topic_avg[t.id]} label={`${t.number} ${t.title} · 学过的人的平均`} />
                      ))}
                      <td colSpan={2} />
                    </tr>
                  </tfoot>
                </table>
              </div>
              <Legend />
            </>
          )
        ) : (
          <div className="h-60 rounded-2xl shimmer" />
        )}
      </div>
    </main>
  );
}

function Cell({ v, label }: { v: number | null | undefined; label: string }) {
  if (v == null) {
    return (
      <td className="p-[3px]" title={`${label}：没学过`}>
        <span className="block h-[34px] rounded-[5px] border border-dashed border-border" />
      </td>
    );
  }
  const x = Math.max(0, Math.min(1, v));
  const strong = x >= 0.55;
  return (
    <td className="p-[3px]" title={`${label}：${Math.round(x * 100)}%`}>
      <span
        className={cn(
          "flex h-[34px] items-center justify-center rounded-[5px] font-mono text-[11.5px]",
          strong ? "text-white" : "text-foreground-2",
          x >= MASTERED && "font-semibold",
        )}
        // 透明度 0.08～1：学过但 0% 也能看出"碰过"
        style={{ background: `color-mix(in srgb, var(--primary) ${Math.round((0.08 + 0.92 * x) * 100)}%, transparent)` }}
      >
        {Math.round(x * 100)}
      </span>
    </td>
  );
}

function Legend() {
  const stops = [0, 0.2, 0.4, 0.6, 0.8, 1];
  return (
    <div className="flex flex-wrap items-center gap-3 text-[12px] text-muted-foreground">
      <span>掌握度</span>
      <span className="flex items-center gap-0.5">
        {stops.map((x) => (
          <span
            key={x}
            className="flex h-[18px] w-[34px] items-center justify-center rounded-[3px] font-mono text-[10.5px]"
            style={{ background: `color-mix(in srgb, var(--primary) ${Math.round((0.08 + 0.92 * x) * 100)}%, transparent)`, color: x >= 0.55 ? "#fff" : undefined }}
          >
            {Math.round(x * 100)}
          </span>
        ))}
      </span>
      <span className="flex items-center gap-1">
        <span className="inline-block h-[18px] w-[34px] rounded-[3px] border border-dashed border-border" /> 没学过
      </span>
      <span>≥ 60% 记为已掌握（数字加粗）；平均只算学过的人</span>
    </div>
  );
}
