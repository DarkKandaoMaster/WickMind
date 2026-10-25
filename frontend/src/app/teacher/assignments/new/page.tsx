"use client";

// 布置作业（TeacherAssign.dc.html）：面包屑"作业 › 新建" + 标题 →
// ① 基本信息：作业类型（课前预习 / 课后作业）、关联小节（下拉，按章分组）、标题、截止日期 + 时间；
// ② 内容：本节有的步骤逐项勾选（讲义要点 / 算法演示 / 练习 / 编程 / 小结），编程可要求全部用例通过，可设掌握度门槛，给学生的留言；
// 底部发布条"发布给 <班级>（n 人）"；右栏 = 学生视角预览（步骤清单 + 截止）。
// 接口：GET /api/teacher/syllabus（每节可选步骤 + 默认步骤）、POST /api/teacher/assignments（一节一份）。成功后去这份作业的完成情况页。

import { Suspense, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { api, errorText, type AssignmentKind, type TeacherSyllabus } from "@/lib/api";
import { TeacherEmpty, gateError } from "@/components/teacher/common";
import { Skeleton } from "@/components/ui-kit";
import { useTeacher } from "@/store/teacher";
import { cn } from "@/lib/utils";

type SylTopic = TeacherSyllabus["chapters"][number]["topics"][number];

const STEP_TEXT: Record<string, { title: string; desc: string }> = {
  explain: { title: "看讲义要点", desc: "本节要点，带教材页码出处" },
  animation: { title: "看算法演示", desc: "追踪器一步步演示，学生可以自己换数据" },
  game: { title: "做练习", desc: "从本节题库抽题：概念 / 代码追踪 / 手工模拟 / 复杂度" },
  codelab: { title: "编程题", desc: "C / C++ / Python 任选，服务端编译、测试用例判题" },
  summary: { title: "小灯小结", desc: "做完后小灯收尾，掌握度记进学习记录" },
};

export default function NewAssignmentPage() {
  return (
    <Suspense fallback={null}>
      <NewAssignment />
    </Suspense>
  );
}

const p2 = (n: number) => String(n).padStart(2, "0");
function tomorrow(): string {
  const d = new Date();
  d.setDate(d.getDate() + 1);
  return `${d.getFullYear()}-${p2(d.getMonth() + 1)}-${p2(d.getDate())}`;
}
function weekday(date: string): string {
  const d = new Date(`${date}T00:00`);
  return Number.isNaN(d.getTime()) ? "" : `周${"日一二三四五六"[d.getDay()]}`;
}

function NewAssignment() {
  const router = useRouter();
  const params = useSearchParams();
  const classes = useTeacher((s) => s.classes);
  const currentId = useTeacher((s) => s.classId);
  const loadClasses = useTeacher((s) => s.load);
  const [syl, setSyl] = useState<TeacherSyllabus | null>(null);
  const [gate, setGate] = useState<ReturnType<typeof gateError> | "error" | null>(null);
  const [loadErr, setLoadErr] = useState<string | null>(null);

  const [classId, setClassId] = useState<string>("");
  const [kind, setKind] = useState<AssignmentKind>("homework");
  const [topicId, setTopicId] = useState<string>("");
  const [steps, setSteps] = useState<string[]>([]);
  const [requireCodePass, setRequireCodePass] = useState(false);
  const [minMastery, setMinMastery] = useState("");
  const [date, setDate] = useState(tomorrow);
  const [time, setTime] = useState("23:59");
  const [title, setTitle] = useState("");
  const [titleTouched, setTitleTouched] = useState(false);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    void loadClasses();
    api.teacher
      .syllabus()
      .then(setSyl)
      .catch((e) => {
        setGate(gateError(e) ?? "error");
        setLoadErr(errorText(e));
      });
  }, [loadClasses]);

  useEffect(() => {
    if (!classes || classId) return;
    const want = params.get("class");
    setClassId(want && classes.some((c) => c.id === want) ? want : (currentId ?? classes[0]?.id ?? ""));
  }, [classes, classId, currentId, params]);

  const all = useMemo(() => syl?.chapters.flatMap((c) => c.topics) ?? [], [syl]);
  const topic: SylTopic | null = all.find((t) => t.id === topicId) ?? null;

  // 初始小节：?topic= → 第一节
  useEffect(() => {
    if (!syl || topicId) return;
    const want = params.get("topic");
    setTopicId(want && all.some((t) => t.id === want) ? want : (all[0]?.id ?? ""));
  }, [syl, all, topicId, params]);

  // 换节 / 换类型：步骤回到默认（默认 ∩ 本节有的）
  useEffect(() => {
    if (!syl || !topic) return;
    const def = syl.default_steps[kind] ?? [];
    const mine = topic.steps.map((s) => s.id);
    const pick = def.filter((id) => mine.includes(id));
    setSteps(pick.length ? pick : mine);
    if (kind === "preview") setRequireCodePass(false);
  }, [syl, topic, kind]);

  const autoTitle = topic ? `${kind === "preview" ? "课前预习" : "作业"} · ${topic.number} ${topic.title}` : "";
  useEffect(() => {
    if (!titleTouched) setTitle(autoTitle);
  }, [autoTitle, titleTouched]);

  const chosen = topic ? topic.steps.filter((s) => steps.includes(s.id)) : [];
  const hasCode = chosen.some((s) => s.kind === "codelab");
  const mm = minMastery.trim() === "" ? null : Number(minMastery) / 100;
  const mmBad = mm != null && (Number.isNaN(mm) || mm < 0 || mm > 1);
  const dueIso = date ? new Date(`${date}T${time || "23:59"}`).toISOString() : null;
  const cls = classes?.find((c) => c.id === classId) ?? null;
  const canSubmit = !!topic && chosen.length > 0 && !mmBad && !busy && !!classId;

  const toggleStep = (id: string) => setSteps((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]));

  const submit = async () => {
    if (!canSubmit || !topic) return;
    setBusy(true);
    setError(null);
    try {
      const res = await api.teacher.assignments.create({
        class_id: classId || null,
        kind,
        topic_ids: [topic.id],
        title: title.trim() || null,
        required_steps: chosen.map((s) => s.id),
        require_code_pass: hasCode && requireCodePass,
        min_mastery: mm,
        note: note.trim(),
        due_at: dueIso,
      });
      const id = res.assignments[0]?.id;
      router.push(id ? `/teacher/assignments/${id}` : "/teacher/assignments");
    } catch (e) {
      setError(errorText(e));
      setBusy(false);
    }
  };

  if (gate) return <TeacherEmpty kind={gate} message={loadErr ?? undefined} />;

  return (
    <div className="flex flex-1 flex-wrap items-start gap-6 p-4 md:p-6">
      <main className="flex min-w-0 flex-[999_1_560px] flex-col gap-4">
        <nav aria-label="位置" className="flex items-center gap-1.5 text-[13px] text-ink-2">
          <Link href="/teacher/assignments" className="text-ink-2 no-underline">
            作业
          </Link>
          <span aria-hidden>›</span>
          <span>新建</span>
        </nav>
        <div className="flex flex-col gap-1.5">
          <h1 className="m-0 text-[24px] font-bold leading-tight tracking-[-0.01em] md:text-[30px]">布置作业</h1>
          <p className="m-0 text-[14px] text-ink-2">从一节里勾选要做的内容，学生按顺序完成；发布后学生首页会出现这份作业。</p>
        </div>

        {!syl ? (
          <Skeleton className="h-96" />
        ) : (
          <>
            <section className="panel flex flex-col gap-4 p-5">
              <h2 className="m-0 flex items-center gap-2 text-[15px] font-bold">
                <StepNo n={1} />
                基本信息
              </h2>
              <fieldset className="m-0 flex flex-wrap items-center gap-2 border-0 p-0">
                <legend className="mb-2 p-0 text-[13px] text-ink-2">作业类型</legend>
                {(["preview", "homework"] as AssignmentKind[]).map((k) => (
                  <label
                    key={k}
                    className={cn(
                      "inline-flex h-9 cursor-pointer items-center gap-2 rounded-md border px-3.5 text-[14px]",
                      kind === k ? "border-ink bg-ink text-white" : "border-btn-line bg-panel",
                    )}
                  >
                    <input type="radio" name="kind" value={k} checked={kind === k} onChange={() => setKind(k)} className="sr-only" />
                    {k === "preview" ? "课前预习" : "课后作业"}
                  </label>
                ))}
              </fieldset>
              <div className="grid gap-4 md:grid-cols-2">
                <Field label="关联小节">
                  <select value={topicId} onChange={(e) => setTopicId(e.target.value)} className="field w-full">
                    {syl.chapters.map((c) => (
                      <optgroup key={c.id} label={`第 ${c.number} 章 ${c.title}`}>
                        {c.topics.map((t) => (
                          <option key={t.id} value={t.id}>
                            {t.number} {t.title}
                            {t.optional ? "（选学）" : ""}
                          </option>
                        ))}
                      </optgroup>
                    ))}
                  </select>
                </Field>
                <Field label="发给">
                  <select value={classId} onChange={(e) => setClassId(e.target.value)} className="field w-full" disabled={!classes?.length}>
                    {(classes ?? []).map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.name}（{c.student_count} 人）
                      </option>
                    ))}
                  </select>
                </Field>
                <Field label="标题" className="md:col-span-2">
                  <input
                    value={title}
                    onChange={(e) => {
                      setTitle(e.target.value);
                      setTitleTouched(true);
                    }}
                    maxLength={100}
                    className="field w-full"
                  />
                </Field>
                <Field label="截止日期">
                  <input type="date" value={date} onChange={(e) => setDate(e.target.value)} className="field w-full font-mono" />
                </Field>
                <Field label="时间">
                  <input type="time" value={time} onChange={(e) => setTime(e.target.value)} className="field w-full font-mono" />
                </Field>
              </div>
              {!date && <p className="m-0 text-[12px] text-ink-2">不填截止日期 = 不设截止。</p>}
            </section>

            <section className="panel flex flex-col gap-3 p-5">
              <h2 className="m-0 flex items-center gap-2 text-[15px] font-bold">
                <StepNo n={2} />
                内容
              </h2>
              <p className="m-0 text-[13px] text-ink-2">{topic ? `从 ${topic.number} 勾选，学生按下面的顺序做` : "先选一节"}</p>
              <ul className="m-0 flex list-none flex-col gap-2 p-0">
                {topic?.steps.map((s) => {
                  const on = steps.includes(s.id);
                  const meta = STEP_TEXT[s.kind] ?? { title: s.label, desc: "" };
                  return (
                    <li key={s.id}>
                      <label className={cn("flex cursor-pointer items-start gap-3 rounded-md border px-3.5 py-3", on ? "border-ink" : "border-line")}>
                        <input type="checkbox" checked={on} onChange={() => toggleStep(s.id)} className="mt-0.5 size-4 accent-[#16213b]" />
                        <span className="flex min-w-0 flex-col gap-0.5">
                          <span className="text-[14px] font-medium">{meta.title}</span>
                          <span className="text-[12px] text-ink-2">{meta.desc}</span>
                        </span>
                      </label>
                    </li>
                  );
                })}
              </ul>
              {topic && chosen.length === 0 && <p className="m-0 text-[12px] text-bad">至少勾一项。</p>}
              <div className="flex flex-col gap-3 border-t border-line-soft pt-3">
                {hasCode && (
                  <label className="flex cursor-pointer items-center gap-2 text-[14px]">
                    <input type="checkbox" checked={requireCodePass} onChange={(e) => setRequireCodePass(e.target.checked)} className="size-4 accent-[#16213b]" />
                    编程题要全部测试用例通过才算完成（不勾 = 提交过就算）
                  </label>
                )}
                <label className="flex flex-wrap items-center gap-2 text-[14px]">
                  掌握度门槛
                  <input
                    value={minMastery}
                    onChange={(e) => setMinMastery(e.target.value.replace(/[^\d.]/g, ""))}
                    placeholder="不设"
                    inputMode="numeric"
                    className={cn("field h-9 w-20 text-center font-mono", mmBad && "border-bad")}
                  />
                  %<span className="text-[12px] text-ink-2">（本节掌握度到这个数才算完成，可空）</span>
                </label>
                <Field label="给学生的留言（可空）">
                  <textarea
                    value={note}
                    onChange={(e) => setNote(e.target.value)}
                    rows={2}
                    maxLength={500}
                    placeholder="比如：先看演示再做练习，第 3 题想不出来可以问小灯要提示。"
                    className="field h-auto w-full py-2 leading-[1.6]"
                  />
                </Field>
              </div>
            </section>

            <div className="panel flex flex-wrap items-center gap-3 px-5 py-3.5">
              <span className="text-[13px] text-ink-2">学生看到的内容在右侧预览；作业里小灯只给提示，不给答案。</span>
              {error && <span className="text-[13px] text-bad">{error}</span>}
              <button type="button" className="btn btn-ink ml-auto" disabled={!canSubmit} onClick={() => void submit()}>
                {busy ? "发布中…" : cls ? `发布给 ${cls.name}（${cls.student_count} 人）` : "发布"}
              </button>
            </div>
          </>
        )}
      </main>

      <aside className="flex w-full flex-col gap-2 lg:sticky lg:top-[72px] lg:w-[320px] lg:shrink-0">
        <section className="panel flex flex-col gap-3 p-4" aria-label="预览 · 学生视角">
          <div className="text-[12px] tracking-[0.04em] text-ink-2">预览 · 学生视角</div>
          {topic ? (
            <>
              <div className="flex items-center gap-2">
                <span className={kind === "preview" ? "chip chip-amber" : "chip"}>{kind === "preview" ? "课前预习" : "课后作业"}</span>
                <span className="font-mono text-[12px] text-ink-2">{topic.number}</span>
              </div>
              <div className="text-[16px] font-bold leading-snug">{title || autoTitle}</div>
              <div className="font-mono text-[12px] text-ink-2">
                {date ? `截止 ${date.slice(5)} ${weekday(date)} ${time}` : "不设截止"}
              </div>
              <ol className="m-0 flex list-none flex-col gap-2 p-0">
                {chosen.map((s, i) => (
                  <li key={s.id} className="flex items-start gap-2.5">
                    <span className="box-border inline-flex size-[22px] shrink-0 items-center justify-center rounded-full border border-btn-line font-mono text-[12px] text-ink-2">
                      {i + 1}
                    </span>
                    <span className="flex flex-col">
                      <span className="text-[14px] font-medium">{STEP_TEXT[s.kind]?.title ?? s.label}</span>
                      <span className="text-[12px] text-ink-2">{topic.number} {topic.title}</span>
                    </span>
                  </li>
                ))}
              </ol>
              {note.trim() && <p className="m-0 rounded-md bg-bg px-3 py-2 text-[12px] leading-[1.6] text-ink-2">老师留言：{note.trim()}</p>}
              <span className="btn btn-ink btn-sm pointer-events-none self-start" aria-hidden>
                开始做作业
              </span>
            </>
          ) : (
            <Skeleton className="h-40" />
          )}
        </section>
      </aside>
    </div>
  );
}

function StepNo({ n }: { n: number }) {
  return <span className="inline-flex size-[22px] items-center justify-center rounded-full bg-ink font-mono text-[12px] text-white">{n}</span>;
}

function Field({ label, children, className }: { label: string; children: React.ReactNode; className?: string }) {
  return (
    <label className={cn("flex flex-col gap-1.5", className)}>
      <span className="text-[13px] text-ink-2">{label}</span>
      {children}
    </label>
  );
}
