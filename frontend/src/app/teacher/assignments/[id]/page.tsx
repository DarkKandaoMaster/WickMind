"use client";

// 一份预习 / 作业的完成情况（/teacher/assignments/[id]）：页头（标题 + 节号 / 班级 / 截止 / 要求 + 导出 CSV）
// → 五色统计条 → 筛选（全部 / 五种状态）→ 完成情况表（--card 底、细线、等宽数字）：
//   姓名（点进 /report?user=）/ 用户名、状态、每个要求步骤 ✓ / ·、掌握度、练习 x/y、编程 x/y、完成时间、最近活动。
//   表头"姓名 / 状态 / 完成时间"可点排序。CSV 走同源 /api（rewrites 代理，带 Cookie），后端带 BOM，Excel 打开中文正常。

import { use, useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { ArrowDown, ArrowUp, Download } from "lucide-react";
import { api, errorText, type AssignmentProgress, type AssignmentRow, type AssignmentStatus } from "@/lib/api";
import { STATUS_ORDER, StatusTag, SummaryBar, TeacherEmpty, TeacherHeader, fullDateTime, gateError, pctInt, studentName } from "@/components/teacher/common";
import { KIND_LABEL, STATUS_LABEL, dueText } from "@/store/assignments";
import { relativeDay } from "@/lib/lesson";
import { cn } from "@/lib/utils";

type SortKey = "name" | "status" | "completed";

// 状态排序：先看要催的（已逾期 → 未开始 → 进行中），再看做完的
const STATUS_RANK: Record<AssignmentStatus, number> = { overdue: 0, not_started: 1, in_progress: 2, late: 3, done: 4 };

export default function AssignmentDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const [data, setData] = useState<AssignmentProgress | null>(null);
  const [gate, setGate] = useState<ReturnType<typeof gateError> | "error" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState<AssignmentStatus | "all">("all");
  const [sort, setSort] = useState<{ key: SortKey; asc: boolean }>({ key: "status", asc: true });

  const load = useCallback(async () => {
    try {
      setData(await api.teacher.assignments.progress(id));
    } catch (e) {
      setGate(gateError(e) ?? "error");
      setError(errorText(e));
    }
  }, [id]);

  useEffect(() => {
    void load();
  }, [load]);

  const rows = useMemo(() => {
    if (!data) return [];
    const list = data.rows.filter((r) => filter === "all" || r.status === filter);
    const name = (r: AssignmentRow) => studentName(r.student);
    const cmp: Record<SortKey, (a: AssignmentRow, b: AssignmentRow) => number> = {
      name: (a, b) => name(a).localeCompare(name(b), "zh-CN"),
      status: (a, b) => STATUS_RANK[a.status] - STATUS_RANK[b.status] || name(a).localeCompare(name(b), "zh-CN"),
      // 没完成的排最后（无论升降）
      completed: (a, b) => {
        if (!a.completed_at || !b.completed_at) return (a.completed_at ? 0 : 1) - (b.completed_at ? 0 : 1);
        return a.completed_at.localeCompare(b.completed_at);
      },
    };
    const sorted = [...list].sort(cmp[sort.key]);
    if (!sort.asc) {
      if (sort.key === "completed") {
        const done = sorted.filter((r) => r.completed_at).reverse();
        return [...done, ...sorted.filter((r) => !r.completed_at)];
      }
      sorted.reverse();
    }
    return sorted;
  }, [data, filter, sort]);

  if (gate) return <TeacherEmpty kind={gate} message={error ?? undefined} />;

  const a = data?.assignment;
  const backHref = a?.class ? `/teacher?class=${a.class.id}` : "/teacher";
  const toggleSort = (key: SortKey) => setSort((s) => (s.key === key ? { key, asc: !s.asc } : { key, asc: true }));

  return (
    <main className="flex min-h-0 flex-1 flex-col overflow-y-auto">
      <TeacherHeader
        back={{ href: backHref, label: "教学" }}
        title={a ? a.title : "正在加载…"}
        subtitle={
          a && (
            <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
              <span
                className={cn(
                  "rounded-[6px] px-1.5 py-px text-[12.5px] font-semibold",
                  a.kind === "preview" ? "bg-glow-soft text-glow-deep" : "bg-primary-soft text-primary-deep",
                )}
              >
                {KIND_LABEL[a.kind]}
              </span>
              {a.topic && (
                <span>
                  <span className="font-mono text-primary-deep">{a.topic.number}</span> {a.topic.title}
                </span>
              )}
              <span>{a.class ? a.class.name : "全部班级"}</span>
              <span className="font-mono">{a.due_at ? `截止 ${fullDateTime(a.due_at)}（${dueText(a.due_at)}）` : "不设截止"}</span>
              <span>
                要求：{a.required_steps.map((s) => s.label).join("、")}
                {a.require_code_pass ? "（编程全部通过）" : ""}
                {a.min_mastery != null ? ` · 掌握度 ≥ ${pctInt(a.min_mastery)}` : ""}
              </span>
              {a.archived && <span className="rounded-[5px] border px-1 text-[11.5px]">已归档</span>}
            </span>
          )
        }
      >
        {a && (
          <a
            href={api.teacher.assignments.csvUrl(a.id)}
            download
            className="flex h-[40px] items-center gap-2 rounded-xl border bg-card px-4 text-[14px] font-medium transition-colors hover:bg-muted"
          >
            <Download className="size-4" aria-hidden />
            导出 CSV
          </a>
        )}
      </TeacherHeader>

      <div className="flex flex-col gap-4 px-12 pb-10">
        {a?.note && (
          <p className="rounded-xl bg-glow-soft px-4 py-2.5 text-[13.5px] leading-[1.7] text-foreground-2">
            <span className="font-semibold text-foreground">留言：</span>
            {a.note}
          </p>
        )}

        {data ? (
          <>
            <div className="max-w-[720px]">
              <SummaryBar summary={data.summary} />
            </div>

            <div role="tablist" aria-label="按状态筛选" className="flex w-fit flex-wrap gap-0.5 rounded-full bg-desk p-1">
              {(["all", ...STATUS_ORDER] as const).map((k) => {
                const on = filter === k;
                const n = k === "all" ? data.summary.total : data.summary[k];
                return (
                  <button
                    key={k}
                    type="button"
                    role="tab"
                    aria-selected={on}
                    onClick={() => setFilter(k)}
                    className={cn(
                      "flex h-[30px] items-center gap-1.5 rounded-full px-3 text-[13px] transition-colors",
                      on ? "bg-card font-semibold text-foreground shadow-[0_1px_3px_rgba(80,55,20,0.12)]" : "text-foreground-2 hover:text-foreground",
                    )}
                  >
                    {k === "all" ? "全部" : STATUS_LABEL[k]}
                    <span className="font-mono text-[12px] text-muted-foreground">{n}</span>
                  </button>
                );
              })}
            </div>

            <div className="overflow-x-auto rounded-2xl border bg-card">
              <table className="w-full min-w-[900px] border-collapse text-[13.5px]">
                <thead>
                  <tr className="border-b text-left text-[12.5px] text-muted-foreground">
                    <Th onClick={() => toggleSort("name")} active={sort.key === "name"} asc={sort.asc} className="pl-5">
                      姓名
                    </Th>
                    <Th onClick={() => toggleSort("status")} active={sort.key === "status"} asc={sort.asc}>
                      状态
                    </Th>
                    {data.assignment.required_steps.map((s) => (
                      <th key={s.id} className="px-2 py-2.5 text-center font-normal whitespace-nowrap">
                        {s.label}
                      </th>
                    ))}
                    <th className="px-2 py-2.5 text-right font-normal">掌握度</th>
                    <th className="px-2 py-2.5 text-right font-normal">练习</th>
                    <th className="px-2 py-2.5 text-right font-normal">编程</th>
                    <Th onClick={() => toggleSort("completed")} active={sort.key === "completed"} asc={sort.asc}>
                      完成时间
                    </Th>
                    <th className="px-2 py-2.5 pr-5 font-normal">最近活动</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r) => (
                    <tr key={r.student.id} className="border-b border-border-soft last:border-b-0 hover:bg-background/60">
                      <td className="py-2.5 pl-5 pr-2">
                        <Link href={`/report?user=${r.student.id}`} className="flex flex-col hover:underline" title="看这个学生的学习报告">
                          <span className="font-medium">{studentName(r.student)}</span>
                          {r.student.display_name && <span className="font-mono text-[11.5px] text-muted-foreground">{r.student.username}</span>}
                        </Link>
                      </td>
                      <td className="px-2 py-2.5">
                        <StatusTag status={r.status} />
                      </td>
                      {data.assignment.required_steps.map((s) => (
                        <td
                          key={s.id}
                          className="px-2 py-2.5 text-center font-mono"
                          title={r.step_done_at[s.id] ? `完成于 ${fullDateTime(r.step_done_at[s.id])}` : "未完成"}
                        >
                          {r.steps[s.id] ? <span className="font-semibold text-success">✓</span> : <span className="text-muted-foreground">·</span>}
                        </td>
                      ))}
                      <td className="px-2 py-2.5 text-right font-mono">{pctInt(r.mastery)}</td>
                      <td className="px-2 py-2.5 text-right font-mono text-foreground-2">{r.quiz ? `${r.quiz.correct}/${r.quiz.total}` : "—"}</td>
                      <td className={cn("px-2 py-2.5 text-right font-mono", r.code && r.code.passed === r.code.total ? "text-success" : "text-foreground-2")}>
                        {r.code ? `${r.code.passed}/${r.code.total}` : "—"}
                      </td>
                      <td className="px-2 py-2.5 font-mono text-[12.5px] whitespace-nowrap">{fullDateTime(r.completed_at) || <span className="text-muted-foreground">—</span>}</td>
                      <td className="px-2 py-2.5 pr-5 font-mono text-[12.5px] whitespace-nowrap text-muted-foreground" title={fullDateTime(r.last_active_at)}>
                        {r.last_active_at ? relativeDay(r.last_active_at) : "—"}
                      </td>
                    </tr>
                  ))}
                  {rows.length === 0 && (
                    <tr>
                      <td colSpan={8 + data.assignment.required_steps.length} className="px-5 py-8 text-center text-muted-foreground">
                        {data.rows.length === 0 ? "班里还没有学生" : "没有这个状态的学生"}
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </>
        ) : (
          <div className="h-60 rounded-2xl shimmer" />
        )}
      </div>
    </main>
  );
}

function Th({
  children,
  onClick,
  active,
  asc,
  className,
}: {
  children: React.ReactNode;
  onClick: () => void;
  active: boolean;
  asc: boolean;
  className?: string;
}) {
  const Icon = asc ? ArrowUp : ArrowDown;
  return (
    <th className={cn("px-2 py-2.5 font-normal", className)} aria-sort={active ? (asc ? "ascending" : "descending") : "none"}>
      <button type="button" onClick={onClick} className={cn("flex items-center gap-1 whitespace-nowrap hover:text-foreground", active && "font-semibold text-foreground")}>
        {children}
        {active && <Icon className="size-3" aria-hidden />}
      </button>
    </th>
  );
}
