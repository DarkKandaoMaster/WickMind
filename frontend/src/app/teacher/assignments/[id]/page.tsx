"use client";

// 作业完成情况（TeacherResults.dc.html）：面包屑"作业 › 第 N 章" + 标题 + 一行概况（截止 · 班级 · 已完成 / 进行中 / 未开始）
// + 「导出 CSV」「归档」→ 四张统计卡（完成率 / 练习平均正确率 / 编程通过 / 平均掌握度）
// → 主栏：按状态筛选 + 表格（学生 / 每个要求步骤 ✓ / 练习 x/y / 编程 x/y / 完成时间 / 状态；表头可排序）
// → 右栏：需要关注（逾期 / 没开始 / 练习正确率低）+ 小灯（规则生成一句）。
// CSV 走同源 /api（rewrites 代理，带 Cookie），后端带 BOM。

import { use, useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { api, errorText, type AssignmentProgress, type AssignmentRow, type AssignmentStatus } from "@/lib/api";
import { STATUS_ORDER, StatusTag, SummaryBar, TeacherEmpty, gateError, pctInt, studentName } from "@/components/teacher/common";
import { CheckMark, LampCard, Skeleton } from "@/components/ui-kit";
import { KIND_LABEL, STATUS_LABEL, dueText, shortDateTime } from "@/store/assignments";
import { cn } from "@/lib/utils";

type SortKey = "name" | "status" | "completed";
const STATUS_RANK: Record<AssignmentStatus, number> = { overdue: 0, not_started: 1, in_progress: 2, late: 3, done: 4 };

export default function AssignmentResultsPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const router = useRouter();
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
  const s = data?.summary;
  const all = data?.rows ?? [];
  const finished = s ? s.done + s.late : 0;
  const quizRows = all.filter((r) => r.quiz && r.quiz.total > 0);
  const quizRate = quizRows.length ? quizRows.reduce((n, r) => n + r.quiz!.correct, 0) / quizRows.reduce((n, r) => n + r.quiz!.total, 0) : null;
  const codeRows = all.filter((r) => r.code && r.code.total > 0);
  const codePassed = codeRows.filter((r) => r.code!.passed === r.code!.total).length;
  const avgMastery = all.length ? all.reduce((n, r) => n + r.mastery, 0) / all.length : null;
  const hasQuiz = !!a?.required_steps.some((x) => x.kind === "game");
  const hasCode = !!a?.required_steps.some((x) => x.kind === "codelab");

  // 需要关注：逾期 > 没开始 > 练习正确率 < 50%
  const watch = [
    ...all.filter((r) => r.status === "overdue").map((r) => ({ r, why: "已过截止，还没做完" })),
    ...all.filter((r) => r.status === "not_started").map((r) => ({ r, why: "还没开始" })),
    ...quizRows.filter((r) => r.quiz!.correct / r.quiz!.total < 0.5 && r.status !== "overdue" && r.status !== "not_started").map((r) => ({ r, why: `练习正确率 ${pctInt(r.quiz!.correct / r.quiz!.total)}` })),
  ].slice(0, 5);

  const toggleSort = (key: SortKey) => setSort((x) => (x.key === key ? { key, asc: !x.asc } : { key, asc: true }));
  const archive = async () => {
    if (!a) return;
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
      <nav aria-label="位置" className="flex items-center gap-1.5 text-[13px] text-ink-2">
        <Link href="/teacher/assignments" className="text-ink-2 no-underline">
          作业
        </Link>
        <span aria-hidden>›</span>
        <span>{a?.topic ? `${a.topic.number} ${a.topic.title}` : "完成情况"}</span>
      </nav>
      <div className="flex flex-wrap items-end gap-4">
        <div className="flex min-w-0 flex-col gap-1.5">
          <h1 className="m-0 flex flex-wrap items-center gap-2 text-[24px] font-bold leading-tight tracking-[-0.01em] md:text-[30px]">
            {a?.title ?? "正在加载…"}
            {a?.archived && <span className="chip chip-line text-ink-2">已归档</span>}
          </h1>
          {a && s && (
            <div className="text-[14px] text-ink-2">
              <span className={a.kind === "preview" ? "chip chip-amber mr-2" : "chip mr-2"}>{KIND_LABEL[a.kind]}</span>
              {a.due_at ? (
                <>
                  截止 <span className="font-mono text-ink">{shortDateTime(a.due_at)}</span>（{dueText(a.due_at)}）
                </>
              ) : (
                "不设截止"
              )}
              {" · "}
              {a.class ? a.class.name : "全部班级"} · 已完成 <span className="font-mono text-ink">{finished} / {s.total}</span> · 进行中{" "}
              <span className="font-mono text-ink">{s.in_progress}</span> · 未开始 <span className="font-mono text-ink">{s.not_started + s.overdue}</span>
            </div>
          )}
        </div>
        {a && (
          <div className="ml-auto flex flex-wrap gap-2">
            <a href={api.teacher.assignments.csvUrl(a.id)} download className="btn no-underline">
              导出 CSV
            </a>
            <button type="button" className="btn" onClick={() => void archive()} title={a.archived ? "学生重新看到这份作业" : "学生不再看到这份作业"}>
              {a.archived ? "取消归档" : "归档"}
            </button>
            {a.topic && (
              <button
                type="button"
                className="btn btn-ink"
                onClick={() => router.push(`/teacher/assignments/new?${new URLSearchParams({ topic: a.topic!.id, ...(a.class ? { class: a.class.id } : {}) })}`)}
              >
                再布置一份
              </button>
            )}
          </div>
        )}
      </div>
      {error && <p className="m-0 rounded-md bg-bad-soft px-3 py-2 text-[13px] text-bad">{error}</p>}

      {!data || !a || !s ? (
        <Skeleton className="h-96" />
      ) : (
        <>
          <section aria-label="统计" className="grid gap-3 [grid-template-columns:repeat(auto-fit,minmax(min(180px,100%),1fr))]">
            <StatCard big={pctInt(s.total ? finished / s.total : 0)} label={`完成率 · ${finished} / ${s.total} 人`} />
            <StatCard big={hasQuiz ? pctInt(quizRate) : "—"} label={hasQuiz ? `练习平均正确率 · ${quizRows.length} 人作答` : "这份作业没有练习"} />
            <StatCard big={hasCode ? `${codePassed} / ${codeRows.length}` : "—"} label={hasCode ? `编程全部通过 · 已提交 ${codeRows.length} 人` : "这份作业没有编程"} />
            <StatCard big={pctInt(avgMastery)} label={`本节平均掌握度${a.min_mastery != null ? ` · 门槛 ${pctInt(a.min_mastery)}` : ""}`} />
          </section>

          <div className="flex flex-wrap items-start gap-6">
            <main className="flex min-w-0 flex-[999_1_600px] flex-col gap-3">
              <div className="flex flex-wrap items-center gap-3">
                <div role="tablist" aria-label="按状态筛选" className="flex flex-wrap gap-1.5">
                  {(["all", ...STATUS_ORDER] as const).map((k) => {
                    const on = filter === k;
                    const n = k === "all" ? s.total : s[k];
                    return (
                      <button
                        key={k}
                        type="button"
                        role="tab"
                        aria-selected={on}
                        onClick={() => setFilter(k)}
                        className={cn(
                          "inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-md border px-3 text-[13px] font-[inherit]",
                          on ? "border-ink bg-ink text-white" : "border-btn-line bg-panel text-ink",
                        )}
                      >
                        {k === "all" ? "全部" : STATUS_LABEL[k]}
                        <span className={cn("font-mono text-[12px]", on ? "text-on-ink-2" : "text-ink-2")}>{n}</span>
                      </button>
                    );
                  })}
                </div>
                <div className="ml-auto w-full max-w-[420px]">
                  <SummaryBar summary={s} compact />
                </div>
              </div>

              <div className="panel overflow-x-auto">
                <table className="w-full min-w-[720px] border-collapse text-[14px]">
                  <thead>
                    <tr className="text-left text-[12px] text-ink-2">
                      <Th onClick={() => toggleSort("name")} active={sort.key === "name"} asc={sort.asc} className="pl-4">
                        学生
                      </Th>
                      {a.required_steps
                        .filter((x) => x.kind !== "game" && x.kind !== "codelab")
                        .map((x) => (
                          <th key={x.id} className="border-b border-line px-2 py-3 font-medium">
                            {x.label}
                          </th>
                        ))}
                      {hasQuiz && <th className="border-b border-line px-2 py-3 font-medium">练习</th>}
                      {hasCode && <th className="border-b border-line px-2 py-3 font-medium">编程</th>}
                      <th className="border-b border-line px-2 py-3 font-medium">掌握度</th>
                      <Th onClick={() => toggleSort("completed")} active={sort.key === "completed"} asc={sort.asc}>
                        完成时间
                      </Th>
                      <Th onClick={() => toggleSort("status")} active={sort.key === "status"} asc={sort.asc} className="pr-4">
                        状态
                      </Th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.length === 0 ? (
                      <tr>
                        <td colSpan={9} className="px-4 py-8 text-center text-[13px] text-ink-2">
                          {s.total ? "这个状态下没有学生" : "班里还没有学生"}
                        </td>
                      </tr>
                    ) : (
                      rows.map((r) => {
                        const quizStep = a.required_steps.find((x) => x.kind === "game");
                        const codeStep = a.required_steps.find((x) => x.kind === "codelab");
                        return (
                          <tr key={r.student.id} className="border-b border-line-soft last:border-b-0">
                            <td className="px-4 py-[11px]">
                              <Link href={`/report?user=${r.student.id}`} className="font-medium no-underline" title={`${r.student.username} · 看学习报告`}>
                                {studentName(r.student)}
                              </Link>
                            </td>
                            {a.required_steps
                              .filter((x) => x.kind !== "game" && x.kind !== "codelab")
                              .map((x) => (
                                <td key={x.id} className="px-2 py-[11px]">
                                  {r.steps[x.id] ? <CheckMark label="已完成" /> : <span className="text-ink-2">—</span>}
                                </td>
                              ))}
                            {hasQuiz && (
                              <td className="px-2 py-[11px] font-mono text-[13px]">
                                {r.quiz && r.quiz.total ? `${r.quiz.correct}/${r.quiz.total}` : <span className="text-ink-2">—</span>}
                                {quizStep && r.steps[quizStep.id] && <span className="sr-only">（已完成）</span>}
                              </td>
                            )}
                            {hasCode && (
                              <td className="px-2 py-[11px] text-[13px]">
                                {r.code && r.code.total ? (
                                  r.code.passed === r.code.total ? (
                                    "通过"
                                  ) : (
                                    <span className="font-mono">
                                      {r.code.passed} / {r.code.total} <span className="font-sans text-[12px] text-ink-2">用例</span>
                                    </span>
                                  )
                                ) : (
                                  <span className="text-ink-2">—</span>
                                )}
                                {codeStep && r.steps[codeStep.id] && <span className="sr-only">（已完成）</span>}
                              </td>
                            )}
                            <td className="px-2 py-[11px] font-mono text-[13px]">{pctInt(r.mastery)}</td>
                            <td className="px-2 py-[11px] font-mono text-[12px] text-ink-2">{r.completed_at ? shortDateTime(r.completed_at) : "—"}</td>
                            <td className="px-2 py-[11px] pr-4">
                              <StatusTag status={r.status} />
                            </td>
                          </tr>
                        );
                      })
                    )}
                  </tbody>
                </table>
              </div>
              {a.note && <p className="m-0 text-[12px] leading-[1.6] text-ink-2">给学生的留言：{a.note}</p>}
            </main>

            <aside className="flex w-full flex-col gap-4 lg:w-[300px] lg:shrink-0">
              <section className="panel flex flex-col gap-2.5 p-4">
                <h2 className="m-0 text-[14px] font-bold">需要关注</h2>
                {watch.length === 0 ? (
                  <p className="m-0 text-[13px] text-ink-2">暂时没有：大家都在做或已经做完。</p>
                ) : (
                  watch.map(({ r, why }) => (
                    <div key={r.student.id + why} className="flex items-center gap-2 text-[14px]">
                      <span className="font-medium">{studentName(r.student)}</span>
                      <span className="min-w-0 flex-1 truncate text-[12px] text-ink-2">{why}</span>
                      <Link href={`/report?user=${r.student.id}`} className="shrink-0 text-[12px] text-ink-2 no-underline">
                        看报告
                      </Link>
                    </div>
                  ))
                )}
              </section>
              <LampCard>
                {s.total === 0
                  ? "班里还没有学生。到“班级”页生成邀请码发给学生。"
                  : finished === s.total
                    ? `全班 ${s.total} 人都做完了${quizRate != null ? `，练习平均正确率 ${pctInt(quizRate)}` : ""}。`
                    : quizRate != null && quizRate < 0.6
                      ? `练习平均正确率只有 ${pctInt(quizRate)}。下次课可以花两分钟把这一节的易错点再过一遍。`
                      : `还有 ${s.not_started + s.overdue} 人没开始、${s.in_progress} 人做到一半。${a.due_at ? `离截止${dueText(a.due_at) === "已逾期" ? "已经过了" : "：" + dueText(a.due_at)}。` : ""}`}
              </LampCard>
            </aside>
          </div>
        </>
      )}
    </div>
  );
}

function StatCard({ big, label }: { big: string; label: string }) {
  return (
    <div className="panel flex flex-col gap-1 px-4 py-3.5">
      <span className="font-mono text-[26px] font-medium leading-tight">{big}</span>
      <span className="text-[12px] text-ink-2">{label}</span>
    </div>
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
  return (
    <th className={cn("border-b border-line px-2 py-3 font-medium", className)} aria-sort={active ? (asc ? "ascending" : "descending") : "none"}>
      <button type="button" onClick={onClick} className="inline-flex cursor-pointer items-center gap-1 border-0 bg-transparent p-0 text-[12px] font-medium text-ink-2 hover:text-ink">
        {children}
        <span aria-hidden className={cn(!active && "opacity-0")}>
          {asc ? "↑" : "↓"}
        </span>
      </button>
    </th>
  );
}
