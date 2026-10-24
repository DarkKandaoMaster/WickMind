"use client";

// 布置作业（/teacher/assignments/new?class=<id>）：一张纸面表单。
// 左：章节树勾选知识点（可多选 = 每节建一份；每节右侧列出它有的步骤）。
// 右：发给哪个班 → 预习 / 作业 → 要求步骤（默认：预习 = 预习讲解 + 算法演示，作业 = 练习 + 编程 + 小结；
//     只能勾所选节里有的步骤，每节实际要求 = 勾选 ∩ 该节步骤，交集为空的节会提示）→ 编程要全部通过 → 掌握度门槛（可空）
//     → 截止时间（datetime-local，提交时转成带时区的 ISO）→ 标题（只选一节时可改）→ 留言。成功后回 /teacher。

import { Suspense, useEffect, useMemo, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Check, ChevronDown, ChevronRight } from "lucide-react";
import { api, errorText, type AssignmentKind, type ClassInfo, type TeacherSyllabus } from "@/lib/api";
import { TeacherEmpty, TeacherHeader, gateError } from "@/components/teacher/common";
import { cn } from "@/lib/utils";

export default function NewAssignmentPage() {
  return (
    <Suspense fallback={null}>
      <NewAssignment />
    </Suspense>
  );
}

/** 明天 08:00（本地时间），datetime-local 的值格式 */
function tomorrowMorning(): string {
  const d = new Date();
  d.setDate(d.getDate() + 1);
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T08:00`;
}

function NewAssignment() {
  const router = useRouter();
  const params = useSearchParams();
  const [syllabus, setSyllabus] = useState<TeacherSyllabus | null>(null);
  const [classes, setClasses] = useState<ClassInfo[] | null>(null);
  const [gate, setGate] = useState<ReturnType<typeof gateError> | "error" | null>(null);
  const [loadErr, setLoadErr] = useState<string | null>(null);

  const [classId, setClassId] = useState<string>("");
  const [kind, setKind] = useState<AssignmentKind>("preview");
  const [picked, setPicked] = useState<string[]>([]);
  const [steps, setSteps] = useState<string[]>([]);
  const [requireCodePass, setRequireCodePass] = useState(false);
  const [minMastery, setMinMastery] = useState("");
  const [due, setDue] = useState(tomorrowMorning);
  const [title, setTitle] = useState("");
  const [note, setNote] = useState("");
  const [open, setOpen] = useState<Record<string, boolean>>({ ch5: true });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([api.teacher.syllabus(), api.teacher.classes.list()])
      .then(([s, c]) => {
        setSyllabus(s);
        setClasses(c);
        const want = params.get("class");
        setClassId(want && c.some((x) => x.id === want) ? want : (c[0]?.id ?? ""));
        setSteps(s.default_steps.preview);
      })
      .catch((e) => {
        setGate(gateError(e) ?? "error");
        setLoadErr(errorText(e));
      });
  }, [params]);

  const topicById = useMemo(() => {
    const m = new Map<string, TeacherSyllabus["chapters"][number]["topics"][number]>();
    syllabus?.chapters.forEach((ch) => ch.topics.forEach((t) => m.set(t.id, t)));
    return m;
  }, [syllabus]);

  // 所选各节步骤的并集（只能勾这些）
  const available = useMemo(() => {
    const ids = new Set<string>();
    picked.forEach((id) => topicById.get(id)?.steps.forEach((s) => ids.add(s.id)));
    return ids;
  }, [picked, topicById]);

  const switchKind = (k: AssignmentKind) => {
    setKind(k);
    if (syllabus) setSteps(syllabus.default_steps[k]);
    if (k === "preview") setRequireCodePass(false);
  };

  const togglePick = (id: string) => setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id]));
  const toggleStep = (id: string) => setSteps((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]));

  // 每节实际要求的步骤（与后端 resolve_steps 一致：勾选 ∩ 该节步骤）
  const perTopic = picked.map((id) => {
    const t = topicById.get(id)!;
    return { t, steps: t.steps.filter((s) => steps.includes(s.id)) };
  });
  const emptyTopics = perTopic.filter((x) => x.steps.length === 0);
  const codeChosen = perTopic.some((x) => x.steps.some((s) => s.kind === "codelab"));

  const mm = minMastery.trim() === "" ? null : Number(minMastery) / 100;
  const mmBad = mm != null && (Number.isNaN(mm) || mm < 0 || mm > 1);
  const canSubmit = picked.length > 0 && emptyTopics.length === 0 && !mmBad && !busy;

  const submit = async () => {
    if (!canSubmit) return;
    setBusy(true);
    setError(null);
    try {
      await api.teacher.assignments.create({
        class_id: classId || null,
        kind,
        topic_ids: picked,
        title: picked.length === 1 && title.trim() ? title.trim() : null,
        required_steps: steps,
        require_code_pass: codeChosen && requireCodePass,
        min_mastery: mm,
        note: note.trim(),
        due_at: due ? new Date(due).toISOString() : null,
      });
      router.push(classId ? `/teacher?class=${classId}` : "/teacher");
    } catch (e) {
      setError(errorText(e));
      setBusy(false);
    }
  };

  if (gate) return <TeacherEmpty kind={gate} message={loadErr ?? undefined} />;

  const defaultTitle = picked.length === 1 ? `${kind === "preview" ? "预习" : "作业"}：${topicById.get(picked[0])?.number ?? ""} ${topicById.get(picked[0])?.title ?? ""}` : "";

  return (
    <main className="flex min-h-0 flex-1 flex-col overflow-y-auto">
      <TeacherHeader back={{ href: classId ? `/teacher?class=${classId}` : "/teacher", label: "教学" }} title="布置预习 / 作业" subtitle="勾选知识点：选几节就建几份，学生首页会出现对应的待做卡片" />

      {!syllabus || !classes ? (
        <div className="mx-12 h-80 rounded-2xl shimmer" />
      ) : (
        <div className="flex flex-col gap-6 px-12 pb-10 lg:flex-row lg:items-start">
          {/* 章节树 */}
          <section className="flex min-w-0 flex-1 flex-col gap-2" aria-label="选择知识点">
            <div className="flex items-baseline gap-2">
              <h2 className="font-serif text-[18px] font-semibold">知识点</h2>
              <span className="text-[13px] text-muted-foreground">{picked.length ? `已选 ${picked.length} 节` : "可多选"}</span>
              <span className="flex-1" />
              {picked.length > 0 && (
                <button type="button" onClick={() => setPicked([])} className="text-[13px] text-muted-foreground hover:text-foreground">
                  清空
                </button>
              )}
            </div>
            <div className="flex flex-col rounded-2xl border bg-card py-1.5">
              {syllabus.chapters.map((ch, ci) => {
                const isOpen = !!open[ch.id];
                const n = ch.topics.filter((t) => picked.includes(t.id)).length;
                return (
                  <div key={ch.id} className={cn(ci > 0 && "border-t border-border-soft")}>
                    <button
                      type="button"
                      onClick={() => setOpen((o) => ({ ...o, [ch.id]: !isOpen }))}
                      aria-expanded={isOpen}
                      className="flex h-[44px] w-full items-center gap-2.5 px-4 text-left transition-colors hover:bg-muted"
                    >
                      {isOpen ? <ChevronDown className="size-4 text-muted-foreground" aria-hidden /> : <ChevronRight className="size-4 text-muted-foreground" aria-hidden />}
                      <span className="font-mono text-[12.5px] text-muted-foreground">第 {ch.number} 章</span>
                      <span className="font-serif text-[16px] font-semibold">{ch.title}</span>
                      <span className="flex-1" />
                      {n > 0 && <span className="font-mono text-[12.5px] text-primary-deep">已选 {n}</span>}
                    </button>
                    {isOpen && (
                      <div className="flex flex-col pb-1.5">
                        {ch.topics.map((t) => {
                          const on = picked.includes(t.id);
                          return (
                            <label
                              key={t.id}
                              className={cn("flex min-h-[40px] cursor-pointer items-center gap-2.5 py-1.5 pl-10 pr-4 transition-colors hover:bg-muted", on && "bg-primary-soft/60")}
                            >
                              <input type="checkbox" checked={on} onChange={() => togglePick(t.id)} className="size-4 accent-[var(--primary)]" />
                              <span className="w-[38px] shrink-0 font-mono text-[12.5px] text-muted-foreground">{t.number}</span>
                              <span className="min-w-0 flex-1 truncate text-[14.5px]">
                                {t.title}
                                {t.optional && <span className="ml-1.5 rounded-[5px] border px-1 text-[11px] text-muted-foreground">选学</span>}
                              </span>
                              <span className="hidden shrink-0 gap-1 md:flex">
                                {t.steps.map((s) => (
                                  <span
                                    key={s.id}
                                    className={cn(
                                      "rounded-[5px] px-1.5 text-[11.5px] leading-[1.6]",
                                      on && steps.includes(s.id) ? "bg-primary text-white" : "bg-muted text-muted-foreground",
                                    )}
                                  >
                                    {s.label}
                                  </span>
                                ))}
                              </span>
                            </label>
                          );
                        })}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </section>

          {/* 表单 */}
          <form
            className="flex w-full shrink-0 flex-col gap-5 rounded-md bg-card p-6 shadow-paper lg:sticky lg:top-6 lg:w-[400px]"
            onSubmit={(e) => {
              e.preventDefault();
              void submit();
            }}
          >
            <Field label="发给">
              <select value={classId} onChange={(e) => setClassId(e.target.value)} className="h-[38px] w-full rounded-lg border bg-card px-2.5 text-[14px] outline-none focus:border-primary">
                {classes.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}（{c.student_count} 人）
                  </option>
                ))}
                <option value="">我的全部班级</option>
              </select>
            </Field>

            <Field label="类型">
              <div role="radiogroup" className="flex gap-0.5 rounded-full bg-desk p-1">
                {(["preview", "homework"] as const).map((k) => (
                  <button
                    key={k}
                    type="button"
                    role="radio"
                    aria-checked={kind === k}
                    onClick={() => switchKind(k)}
                    className={cn(
                      "h-[30px] flex-1 rounded-full text-[13.5px] transition-colors",
                      kind === k ? "bg-card font-semibold shadow-[0_1px_3px_rgba(80,55,20,0.12)]" : "text-foreground-2 hover:text-foreground",
                    )}
                  >
                    {k === "preview" ? "课前预习" : "课后作业"}
                  </button>
                ))}
              </div>
            </Field>

            <Field label="要求完成的步骤" hint={picked.length ? "只能勾所选节里有的步骤" : "先在左边选知识点"}>
              <div className="flex flex-wrap gap-1.5">
                {syllabus.steps.map((s) => {
                  const enabled = available.has(s.id);
                  const on = steps.includes(s.id);
                  return (
                    <button
                      key={s.id}
                      type="button"
                      disabled={!enabled}
                      aria-pressed={on && enabled}
                      onClick={() => toggleStep(s.id)}
                      className={cn(
                        "flex h-[32px] items-center gap-1.5 rounded-lg border px-2.5 text-[13.5px] transition-colors disabled:cursor-not-allowed disabled:opacity-40",
                        on && enabled ? "border-primary bg-primary-soft font-semibold text-primary-deep" : "bg-card text-foreground-2 hover:bg-muted",
                      )}
                    >
                      <span className={cn("flex size-4 items-center justify-center rounded-[4px] border", on && enabled && "border-primary bg-primary text-white")}>
                        {on && enabled && <Check className="size-3" strokeWidth={3} aria-hidden />}
                      </span>
                      {s.label}
                    </button>
                  );
                })}
              </div>
              {perTopic.length > 1 && (
                <ul className="mt-2 flex flex-col gap-0.5 text-[12.5px] text-muted-foreground">
                  {perTopic.map(({ t, steps: st }) => (
                    <li key={t.id} className={cn(st.length === 0 && "text-danger")}>
                      <span className="font-mono">{t.number}</span> {st.length ? st.map((s) => s.label).join("、") : "没有所选的步骤"}
                    </li>
                  ))}
                </ul>
              )}
              {perTopic.length === 1 && emptyTopics.length === 1 && <p className="mt-1.5 text-[12.5px] text-danger">这一节没有所选的步骤</p>}
            </Field>

            <label className={cn("flex items-center gap-2 text-[14px]", !codeChosen && "opacity-45")}>
              <input
                type="checkbox"
                disabled={!codeChosen}
                checked={codeChosen && requireCodePass}
                onChange={(e) => setRequireCodePass(e.target.checked)}
                className="size-4 accent-[var(--primary)]"
              />
              编程题要全部测试用例通过才算完成
            </label>

            <Field label="掌握度门槛" hint="可空；填了就要求该节掌握度曾达到这个值">
              <div className="flex items-center gap-2">
                <input
                  type="number"
                  min={0}
                  max={100}
                  step={5}
                  value={minMastery}
                  onChange={(e) => setMinMastery(e.target.value)}
                  placeholder="不要求"
                  className={cn("h-[38px] w-[120px] rounded-lg border bg-card px-2.5 font-mono text-[14px] outline-none focus:border-primary", mmBad && "border-danger")}
                />
                <span className="text-[14px] text-foreground-2">%</span>
              </div>
            </Field>

            <Field label="截止时间" hint="清空 = 不设截止">
              <input
                type="datetime-local"
                value={due}
                onChange={(e) => setDue(e.target.value)}
                className="h-[38px] w-full rounded-lg border bg-card px-2.5 font-mono text-[14px] outline-none focus:border-primary"
              />
            </Field>

            {picked.length === 1 && (
              <Field label="标题" hint="可空，默认按类型 + 节号生成">
                <input
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder={defaultTitle}
                  maxLength={200}
                  className="h-[38px] w-full rounded-lg border bg-card px-2.5 text-[14px] outline-none focus:border-primary"
                />
              </Field>
            )}

            <Field label="留言" hint="学生在上课顶栏的作业胶囊上能看到">
              <textarea
                value={note}
                onChange={(e) => setNote(e.target.value)}
                rows={3}
                placeholder="例如：周三上课前看完演示，带着问题来"
                className="w-full resize-y rounded-lg border bg-card px-2.5 py-2 text-[14px] leading-[1.6] outline-none focus:border-primary"
              />
            </Field>

            {error && <p className="rounded-lg border border-danger/30 bg-danger-soft px-3 py-2 text-[13px] text-danger">{error}</p>}

            <button type="submit" disabled={!canSubmit} className="ink-button h-[42px] rounded-xl text-[15px] font-semibold disabled:opacity-50">
              {busy ? "正在布置…" : picked.length > 1 ? `布置 ${picked.length} 份` : "布置"}
            </button>
          </form>
        </div>
      )}
    </main>
  );
}

function Field({ label, hint, children }: { label: string; hint?: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex items-baseline gap-2">
        <span className="text-[13px] font-semibold text-foreground-2">{label}</span>
        {hint && <span className="text-[12px] text-muted-foreground">{hint}</span>}
      </div>
      {children}
    </div>
  );
}
