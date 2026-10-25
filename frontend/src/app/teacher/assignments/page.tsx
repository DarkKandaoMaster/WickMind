"use client";

// 老师 · 作业列表：页头"作业"（班级 · 进行中 n 份）+ 「布置作业」→ 班级切换 → 表格
// （类型芯片 / 标题 + 节号 / 截止 + 相对时间 / 完成统计条 / 归档）+ "显示已归档"。点一行进完成情况。

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { api, errorText, type Assignment, type AssignmentSummary } from "@/lib/api";
import { ClassPicker, SummaryBar, TeacherEmpty, TeacherHeader, fullDateTime, gateError } from "@/components/teacher/common";
import { EmptyNote, Skeleton } from "@/components/ui-kit";
import { KIND_LABEL, dueText, shortDateTime } from "@/store/assignments";
import { useTeacher } from "@/store/teacher";
import { cn } from "@/lib/utils";

type Row = Assignment & { summary: AssignmentSummary };

export default function TeacherAssignmentsPage() {
  const router = useRouter();
  const classes = useTeacher((s) => s.classes);
  const classId = useTeacher((s) => s.classId);
  const classErr = useTeacher((s) => s.error);
  const loadClasses = useTeacher((s) => s.load);
  const pick = useTeacher((s) => s.pick);
  const [rows, setRows] = useState<Row[] | null>(null);
  const [showArchived, setShowArchived] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    void loadClasses();
  }, [loadClasses]);

  const load = useCallback(async () => {
    if (!classId) return;
    setError(null);
    try {
      setRows(await api.teacher.assignments.list({ classId, includeArchived: showArchived }));
    } catch (e) {
      setError(errorText(e));
    }
  }, [classId, showArchived]);
  useEffect(() => {
    setRows(null);
    void load();
  }, [load]);

  const gate = classErr ? (gateError(classErr) ?? "error") : null;
  if (gate) return <TeacherEmpty kind={gate} message={errorText(classErr)} />;

  const current = classes?.find((c) => c.id === classId) ?? null;
  const active = rows?.filter((r) => !r.archived) ?? [];
  const archived = rows?.filter((r) => r.archived) ?? [];

  const toggleArchive = async (a: Row) => {
    try {
      if (a.archived) await api.teacher.assignments.patch(a.id, { archived: false });
      else await api.teacher.assignments.archive(a.id);
      await load();
    } catch (e) {
      setError(errorText(e));
    }
  };

  return (
    <div className="flex flex-1 flex-col gap-4 p-4 md:p-6">
      <TeacherHeader
        title="作业"
        subtitle={current ? `${current.name} · ${current.student_count} 名学生 · 进行中 ${active.length} 份` : classes ? "还没有班级" : "正在加载…"}
      >
        <button type="button" className="btn btn-ink" disabled={!current} onClick={() => router.push(`/teacher/assignments/new?class=${current?.id ?? ""}`)}>
          布置作业
        </button>
      </TeacherHeader>

      <div className="flex flex-wrap items-center gap-3">
        {classes && <ClassPicker classes={classes} value={classId} onPick={pick} />}
        <label className="ml-auto flex cursor-pointer items-center gap-1.5 text-[13px] text-ink-2">
          <input type="checkbox" checked={showArchived} onChange={(e) => setShowArchived(e.target.checked)} className="size-4 accent-[#16213b]" />
          显示已归档
        </label>
      </div>
      {error && <p className="m-0 rounded-md bg-bad-soft px-3 py-2 text-[13px] text-bad">{error}</p>}

      {classes && classes.length === 0 ? (
        <EmptyNote className="panel">
          还没有班级。到 <Link href="/teacher/class">班级</Link> 页新建一个班，再生成学生邀请码。
        </EmptyNote>
      ) : rows === null ? (
        <Skeleton className="h-64" />
      ) : rows.length === 0 ? (
        <EmptyNote className="panel">
          还没有布置作业。从“课程”里选一节，或者点右上角“布置作业”：勾上要做的内容、定个截止时间，学生首页就会出现待做卡片。
        </EmptyNote>
      ) : (
        <div className="panel overflow-x-auto">
          <table className="w-full min-w-[820px] border-collapse text-[14px]">
            <thead>
              <tr className="text-left text-[12px] text-ink-2">
                <th className="w-[84px] border-b border-line px-4 py-3 font-medium">类型</th>
                <th className="border-b border-line px-2 py-3 font-medium">作业</th>
                <th className="w-[150px] border-b border-line px-2 py-3 font-medium">截止</th>
                <th className="w-[320px] border-b border-line px-2 py-3 font-medium">完成情况</th>
                <th className="w-[84px] border-b border-line px-4 py-3 text-right font-medium">操作</th>
              </tr>
            </thead>
            <tbody>
              {[...active, ...archived].map((a) => {
                const due = dueText(a.due_at);
                const done = a.summary.total > 0 && a.summary.done + a.summary.late === a.summary.total;
                return (
                  <tr key={a.id} className={cn("border-b border-line-soft last:border-b-0", a.archived && "text-ink-2")}>
                    <td className="px-4 py-3">
                      <span className={a.kind === "preview" ? "chip chip-amber" : "chip"}>{KIND_LABEL[a.kind] ?? "作业"}</span>
                    </td>
                    <td className="px-2 py-3">
                      <Link href={`/teacher/assignments/${a.id}`} className="font-medium no-underline">
                        {a.title}
                      </Link>
                      {a.archived && <span className="chip chip-line ml-2 text-ink-2">已归档</span>}
                      <div className="mt-0.5 text-[12px] text-ink-2">
                        {a.topic && <span className="font-mono">{a.topic.number} </span>}
                        {a.required_steps.map((s) => s.label).join(" · ")}
                        {!a.class && " · 发给全部班级"}
                      </div>
                    </td>
                    <td className="px-2 py-3" title={a.due_at ? fullDateTime(a.due_at) : undefined}>
                      <div className="font-mono text-[13px]">{a.due_at ? shortDateTime(a.due_at) : "不设截止"}</div>
                      {a.due_at && !done && <div className={cn("text-[12px]", due === "已逾期" ? "text-bad" : "text-ink-2")}>{due}</div>}
                    </td>
                    <td className="px-2 py-3">
                      <SummaryBar summary={a.summary} compact />
                    </td>
                    <td className="px-4 py-3 text-right">
                      <button type="button" className="btn btn-sm" onClick={() => void toggleArchive(a)}>
                        {a.archived ? "取消归档" : "归档"}
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
