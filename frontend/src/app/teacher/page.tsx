"use client";

// 教学首页（/teacher，只给老师）：页头（班级名 · 人数 + 「班级掌握度」「布置作业」）→ 班级切换（胶囊 + 内联新建班级）
// → 作业列表（纸面卡片：预习 / 作业徽标、标题、节号、截止 + 相对时间、五色完成统计条、归档 / 取消归档）
// → 右栏本班学生（姓名、已掌握节数、最近活动；点进学生报告）。没有班级时只显示"新建班级"。
// 当前班级记在 localStorage（wickmind.teacher.class），也可用 ?class=<id> 指定。

import { Suspense, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Archive, ArchiveRestore, ChevronRight, Grid3x3, Plus } from "lucide-react";
import { api, errorText, type Assignment, type AssignmentSummary, type ClassInfo, type StudentRow } from "@/lib/api";
import { SummaryBar, TeacherEmpty, TeacherHeader, fullDateTime, gateError, studentName } from "@/components/teacher/common";
import { KIND_LABEL, dueText, shortDateTime } from "@/store/assignments";
import { relativeDay } from "@/lib/lesson";
import { cn } from "@/lib/utils";

const CLASS_KEY = "wickmind.teacher.class";

type Row = Assignment & { summary: AssignmentSummary };

export default function TeacherPage() {
  return (
    <Suspense fallback={null}>
      <TeacherHome />
    </Suspense>
  );
}

function TeacherHome() {
  const router = useRouter();
  const params = useSearchParams();
  const [classes, setClasses] = useState<ClassInfo[] | null>(null);
  const [classId, setClassId] = useState<string | null>(null);
  const [rows, setRows] = useState<Row[] | null>(null);
  const [students, setStudents] = useState<StudentRow[] | null>(null);
  const [showArchived, setShowArchived] = useState(false);
  const [gate, setGate] = useState<ReturnType<typeof gateError> | "error" | null>(null);
  const [error, setError] = useState<string | null>(null);

  // 班级列表
  const loadClasses = useCallback(async (prefer?: string | null) => {
    try {
      const list = await api.teacher.classes.list();
      setClasses(list);
      let saved: string | null = null;
      try {
        saved = localStorage.getItem(CLASS_KEY);
      } catch {
        /* 无痕模式 */
      }
      const want = [prefer, params.get("class"), saved].find((id) => id && list.some((c) => c.id === id));
      setClassId(want ?? list[0]?.id ?? null);
    } catch (e) {
      const g = gateError(e);
      setGate(g ?? "error");
      setError(errorText(e));
    }
  }, [params]);

  useEffect(() => {
    void loadClasses();
  }, [loadClasses]);

  // 本班作业 + 学生
  const loadClass = useCallback(async () => {
    if (!classId) return;
    setError(null);
    try {
      const [a, s] = await Promise.all([
        api.teacher.assignments.list({ classId, includeArchived: showArchived }),
        api.teacher.classes.students(classId),
      ]);
      setRows(a);
      setStudents(s);
    } catch (e) {
      setError(errorText(e));
    }
  }, [classId, showArchived]);

  useEffect(() => {
    setRows(null);
    setStudents(null);
    void loadClass();
  }, [loadClass]);

  const pick = (id: string) => {
    setClassId(id);
    try {
      localStorage.setItem(CLASS_KEY, id);
    } catch {
      /* ignore */
    }
  };

  const toggleArchive = async (a: Row) => {
    try {
      if (a.archived) await api.teacher.assignments.patch(a.id, { archived: false });
      else await api.teacher.assignments.archive(a.id);
      await loadClass();
    } catch (e) {
      setError(errorText(e));
    }
  };

  if (gate) return <TeacherEmpty kind={gate} message={error ?? undefined} />;

  const current = classes?.find((c) => c.id === classId) ?? null;
  const active = rows?.filter((r) => !r.archived) ?? [];
  const archived = rows?.filter((r) => r.archived) ?? [];

  return (
    <main className="flex min-h-0 flex-1 flex-col overflow-y-auto">
      <TeacherHeader
        title="教学"
        subtitle={
          classes === null
            ? "正在加载班级…"
            : current
              ? `${current.name} · ${current.student_count} 名学生 · ${active.length} 项进行中的预习 / 作业`
              : "还没有班级：先建一个班，再用命令行把学生加进来"
        }
      >
        {current && (
          <>
            <Link
              href={`/teacher/class/${current.id}`}
              className="flex h-[40px] items-center gap-2 rounded-xl border bg-card px-4 text-[14px] font-medium transition-colors hover:bg-muted"
            >
              <Grid3x3 className="size-4" aria-hidden />
              班级掌握度
            </Link>
            <button
              type="button"
              onClick={() => router.push(`/teacher/assignments/new?class=${current.id}`)}
              className="ink-button flex h-[40px] items-center gap-2 rounded-xl px-4 text-[14px] font-semibold hover:opacity-90"
            >
              <Plus className="size-4" aria-hidden />
              布置作业
            </button>
          </>
        )}
      </TeacherHeader>

      <div className="flex flex-col gap-5 px-12 pb-10">
        {classes && (
          <ClassTabs
            classes={classes}
            value={classId}
            onPick={pick}
            onCreated={(c) => {
              void loadClasses(c.id);
              pick(c.id);
            }}
          />
        )}

        {error && <p className="rounded-xl border border-danger/30 bg-danger-soft px-4 py-3 text-sm text-danger">{error}</p>}

        {current && (
          <div className="flex flex-col gap-7 lg:flex-row">
            <section className="flex min-w-0 flex-1 flex-col gap-3" aria-label="预习与作业">
              <div className="flex items-baseline gap-2.5">
                <h2 className="font-serif text-[18px] font-semibold">预习与作业</h2>
                <span className="text-[13px] text-muted-foreground">完成情况实时统计，点进去看每个学生</span>
                <span className="flex-1" />
                <label className="flex cursor-pointer items-center gap-1.5 text-[13px] text-foreground-2">
                  <input type="checkbox" checked={showArchived} onChange={(e) => setShowArchived(e.target.checked)} className="accent-[var(--primary)]" />
                  显示已归档
                </label>
              </div>
              {rows === null ? (
                <div className="h-40 rounded-2xl shimmer" />
              ) : rows.length === 0 ? (
                <div className="flex flex-col items-center gap-3 rounded-2xl border border-dashed bg-card px-6 py-10 text-center">
                  <p className="font-serif text-[17px] font-semibold">还没有布置预习或作业</p>
                  <p className="text-[13.5px] text-muted-foreground">选几节、勾上要求的步骤、定个截止时间，学生首页就会出现待做卡片。</p>
                  <button
                    type="button"
                    onClick={() => router.push(`/teacher/assignments/new?class=${current.id}`)}
                    className="ink-button mt-1 flex h-[38px] items-center gap-2 rounded-lg px-4 text-[14px] font-semibold"
                  >
                    <Plus className="size-4" aria-hidden />
                    布置作业
                  </button>
                </div>
              ) : (
                <div className="overflow-hidden rounded-2xl border bg-card">
                  {[...active, ...archived].map((a, i) => (
                    <AssignmentRowView key={a.id} a={a} first={i === 0} onToggleArchive={() => void toggleArchive(a)} />
                  ))}
                </div>
              )}
            </section>

            <aside className="flex w-full shrink-0 flex-col gap-3 lg:w-[290px]" aria-label="本班学生">
              <div className="flex items-baseline gap-2">
                <h2 className="font-serif text-[18px] font-semibold">本班学生</h2>
                <span className="font-mono text-[12.5px] text-muted-foreground">{students?.length ?? ""}</span>
              </div>
              <div className="flex flex-col rounded-2xl border bg-card py-1.5">
                {students === null ? (
                  <div className="m-3 h-24 rounded-lg shimmer" />
                ) : students.length === 0 ? (
                  <p className="px-4 py-4 text-[13px] leading-[1.7] text-muted-foreground">
                    班里还没有学生。在服务器上运行
                    <code className="mx-1 break-all rounded bg-muted px-1 font-mono text-[12px]">
                      python -m scripts.invite join-class 用户名 &quot;{current.name}&quot;
                    </code>
                    把已注册的学生加进来。
                  </p>
                ) : (
                  students.map((s) => (
                    <Link
                      key={s.id}
                      href={`/report?user=${s.id}`}
                      className="flex items-center gap-2.5 px-4 py-2 transition-colors hover:bg-muted"
                      title={`${s.username}${s.last_active_at ? ` · 最近活动 ${fullDateTime(s.last_active_at)}` : ""}`}
                    >
                      <span className="min-w-0 flex-1 truncate text-[14px]">{studentName(s)}</span>
                      <span className="shrink-0 font-mono text-[12px] text-muted-foreground">
                        {s.last_active_at ? relativeDay(s.last_active_at) : "未活动"}
                      </span>
                      <span className="w-[54px] shrink-0 text-right font-mono text-[12px] text-foreground-2" title="已掌握节数">
                        掌握 {s.mastered}
                      </span>
                    </Link>
                  ))
                )}
              </div>
            </aside>
          </div>
        )}
      </div>
    </main>
  );
}

function ClassTabs({
  classes,
  value,
  onPick,
  onCreated,
}: {
  classes: ClassInfo[];
  value: string | null;
  onPick: (id: string) => void;
  onCreated: (c: ClassInfo) => void;
}) {
  const [adding, setAdding] = useState(classes.length === 0);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const submit = async () => {
    const n = name.trim();
    if (!n || busy) return;
    setBusy(true);
    setErr(null);
    try {
      const c = await api.teacher.classes.create(n);
      setName("");
      setAdding(false);
      onCreated(c);
    } catch (e) {
      setErr(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex flex-wrap items-center gap-2">
      {classes.length > 0 && (
        <div role="tablist" aria-label="班级" className="flex flex-wrap gap-0.5 rounded-full bg-desk p-1">
          {classes.map((c) => {
            const on = c.id === value;
            return (
              <button
                key={c.id}
                type="button"
                role="tab"
                aria-selected={on}
                onClick={() => !on && onPick(c.id)}
                className={cn(
                  "flex h-[32px] items-center gap-1.5 rounded-full px-3.5 text-[13.5px] transition-colors",
                  on ? "bg-card font-semibold text-foreground shadow-[0_1px_3px_rgba(80,55,20,0.12)]" : "text-foreground-2 hover:text-foreground",
                )}
              >
                {c.name}
                <span className="font-mono text-[12px] text-muted-foreground">{c.student_count}</span>
              </button>
            );
          })}
        </div>
      )}
      {adding ? (
        <form
          className="flex items-center gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            void submit();
          }}
        >
          <input
            autoFocus
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="班级名，如：数据结构 1 班"
            maxLength={50}
            className="h-[36px] w-[240px] rounded-lg border bg-card px-3 text-[14px] outline-none focus:border-primary"
          />
          <button type="submit" disabled={!name.trim() || busy} className="ink-button h-[36px] rounded-lg px-3.5 text-[13.5px] font-semibold disabled:opacity-50">
            新建班级
          </button>
          {classes.length > 0 && (
            <button type="button" onClick={() => setAdding(false)} className="h-[36px] rounded-lg px-2.5 text-[13.5px] text-muted-foreground hover:bg-muted">
              取消
            </button>
          )}
          {err && <span className="text-[13px] text-danger">{err}</span>}
        </form>
      ) : (
        <button
          type="button"
          onClick={() => setAdding(true)}
          className="flex h-[32px] items-center gap-1 rounded-full px-3 text-[13px] text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
        >
          <Plus className="size-3.5" aria-hidden />
          新建班级
        </button>
      )}
    </div>
  );
}

function AssignmentRowView({ a, first, onToggleArchive }: { a: Row; first: boolean; onToggleArchive: () => void }) {
  const due = dueText(a.due_at);
  const finished = a.summary.total > 0 && a.summary.done + a.summary.late === a.summary.total;
  return (
    <div className={cn("flex items-center gap-5 px-5 py-4", !first && "border-t border-border-soft", a.archived && "opacity-60")}>
      <Link href={`/teacher/assignments/${a.id}`} className="group flex min-w-0 flex-1 flex-col gap-2">
        <div className="flex min-w-0 items-center gap-2">
          <span
            className={cn(
              "shrink-0 rounded-[6px] px-1.5 py-px text-[12.5px] font-semibold",
              a.kind === "preview" ? "bg-glow-soft text-glow-deep" : "bg-primary-soft text-primary-deep",
            )}
          >
            {KIND_LABEL[a.kind] ?? "作业"}
          </span>
          <span className="min-w-0 truncate font-serif text-[16.5px] font-semibold group-hover:underline">{a.title}</span>
          {a.archived && <span className="shrink-0 rounded-[5px] border px-1 text-[11.5px] text-muted-foreground">已归档</span>}
        </div>
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[12.5px] text-muted-foreground">
          {a.topic && (
            <span>
              <span className="font-mono text-primary-deep">{a.topic.number}</span> {a.topic.title}
            </span>
          )}
          <span>{a.required_steps.map((s) => s.label).join(" · ")}</span>
          <span className="font-mono" title={a.due_at ? fullDateTime(a.due_at) : undefined}>
            {a.due_at ? `截止 ${shortDateTime(a.due_at)}` : "不设截止"}
          </span>
          {a.due_at && !finished && (
            <span className={cn(due === "已逾期" ? "text-danger" : due === "今天截止" ? "text-glow-deep" : "")}>{due}</span>
          )}
          {!a.class && <span>发给全部班级</span>}
        </div>
      </Link>
      <div className="w-[300px] shrink-0">
        <SummaryBar summary={a.summary} compact />
      </div>
      <div className="flex shrink-0 items-center gap-1">
        <button
          type="button"
          onClick={onToggleArchive}
          title={a.archived ? "取消归档（学生重新看到）" : "归档（学生不再看到）"}
          aria-label={a.archived ? "取消归档" : "归档"}
          className="flex size-[34px] items-center justify-center rounded-[9px] text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
        >
          {a.archived ? <ArchiveRestore className="size-4" aria-hidden /> : <Archive className="size-4" aria-hidden />}
        </button>
        <Link
          href={`/teacher/assignments/${a.id}`}
          aria-label="完成情况"
          className="flex size-[34px] items-center justify-center rounded-[9px] text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
        >
          <ChevronRight className="size-4" aria-hidden />
        </Link>
      </div>
    </div>
  );
}
