"use client";

// 做作业（StudentAssignment.dc.html）：顶栏下 44 高的作业条（标题 · 截止 · "退出，进度会保存"）→
// 左 260 步骤（做完 = 墨色圆 + 对勾，正在做 = 琥珀圆 + 粗体，没做 = 描边圆）+ 老师的要求 / 留言；
// 中 = 当前步骤的内容（讲义要点 / 本节演示 / 练习 / 编程题，产物 iframe 直接在这里；小结 = 请小灯做小结）；
// 右 320 = 问小灯（本节的上课会话，和节页同一个）。完成情况以后端 GET /api/assignments 为准，本节进度一变就重新拉。

import { use, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import type { Artifact, StudentAssignment } from "@/lib/api";
import { LampPanel } from "@/components/lamp/lamp-panel";
import { ModalitySection, TopicNotes, type SectionCta } from "@/components/course/topic-content";
import { EmptyNote, Skeleton } from "@/components/ui-kit";
import { Mascot } from "@/components/mascot";
import { useLessonSession } from "@/lib/lesson";
import { modalityOf } from "@/lib/theme";
import { STATUS_LABEL, shortDateTime, useAssignments } from "@/store/assignments";
import { useChat } from "@/store/chat";
import { flatTopics, useCourse } from "@/store/course";
import { cn } from "@/lib/utils";

/** 作业步骤 kind → 内容 */
const CTA: Record<string, SectionCta> = {
  animation: { label: "开始演示", text: "开始演示", againLabel: "再演示一遍", again: "再演示一遍这一节的算法" },
  game: { label: "开始练习", text: "出几道练习题考考我", againLabel: "再出一组", again: "再出几道练习题考考我" },
  codelab: { label: "开始编程题", text: "给我一道编程题", againLabel: "换一道", again: "再给我一道编程题" },
};

export default function AssignmentPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const list = useAssignments((s) => s.list);
  const load = useAssignments((s) => s.load);
  const loading = useAssignments((s) => s.loading);
  const chapters = useCourse((s) => s.chapters);
  const loadCourse = useCourse((s) => s.load);

  useEffect(() => {
    void load(true);
    void loadCourse();
  }, [load, loadCourse]);

  const a: StudentAssignment | null = list?.find((x) => x.id === id) ?? null;
  const topic = useMemo(() => flatTopics(chapters).find((x) => x.topic.id === a?.topic.id)?.topic ?? null, [chapters, a?.topic.id]);
  const { sessionId, error } = useLessonSession(a?.topic.id ?? null);
  const session = useChat((s) => s.session);
  const lesson = useChat((s) => s.lesson);
  const artifacts = useChat((s) => s.artifacts);
  const send = useChat((s) => s.send);
  const streaming = useChat((s) => !!s.streamingId);
  const setActiveArtifact = useChat((s) => s.setActiveArtifact);
  const workspaceState = useChat((s) => s.workspaceState);
  const ready = !!sessionId && session?.id === sessionId;

  const steps = useMemo(() => a?.required_steps ?? [], [a]);
  const firstTodo = steps.findIndex((s) => !s.done);
  const [picked, setPicked] = useState<number | null>(null);
  const cur = picked ?? (firstTodo >= 0 ? firstTodo : Math.max(0, steps.length - 1));
  const step = steps[cur] ?? null;
  const [selected, setSelected] = useState<Record<string, string>>({});

  // 本节进度变了（演示看完 / 练习交卷 / 编程提交 / 小结）→ 重新拉作业完成情况
  const sig = lesson?.steps.map((s) => s.state).join(",");
  useEffect(() => {
    if (sig) void load(true);
  }, [sig, load]);

  // 新产物：切到对应步骤
  const seen = useRef<Set<string> | null>(null);
  useEffect(() => {
    if (!ready) {
      seen.current = null;
      return;
    }
    if (seen.current === null) {
      seen.current = new Set(artifacts.map((x) => x.id));
      return;
    }
    const fresh = artifacts.filter((x) => !seen.current!.has(x.id));
    if (!fresh.length) return;
    fresh.forEach((x) => seen.current!.add(x.id));
    const art = fresh.at(-1)!;
    const m = modalityOf(art);
    const at = steps.findIndex((s) => s.kind === m);
    if (at >= 0) setPicked(at);
    setSelected((s) => ({ ...s, [m]: art.id }));
  }, [artifacts, ready, steps]);

  const shown: Artifact | null = useMemo(() => {
    if (!step || !(step.kind in CTA)) return null;
    const mine = artifacts.filter((x) => modalityOf(x) === step.kind);
    return mine.find((x) => x.id === selected[step.kind]) ?? mine.at(-1) ?? null;
  }, [step, artifacts, selected]);
  useEffect(() => {
    if (shown) setActiveArtifact(shown.id);
  }, [shown, setActiveArtifact]);

  if (list === null) {
    return (
      <main className="flex flex-1 flex-col gap-4 p-6">
        {loading ? <Skeleton className="h-96" /> : <EmptyNote className="panel">作业没加载出来，刷新再试一次。</EmptyNote>}
      </main>
    );
  }
  if (!a) {
    return (
      <main className="flex flex-1 items-start justify-center p-6">
        <EmptyNote className="panel w-[480px] max-w-full">
          没有找到这份作业（可能已经被老师收回）。<Link href="/">回首页</Link>
        </EmptyNote>
      </main>
    );
  }

  const doneCount = steps.filter((s) => s.done).length;
  const st = shown ? workspaceState[shown.id] : null;
  const context = step ? (shown ? `作业 · 《${shown.title}》${st?.summary ? ` · ${st.summary}` : ""}` : `作业 ${a.topic.number} · ${step.label}`) : `作业 ${a.topic.number}`;
  const requirement = [
    a.require_code_pass ? "编程题要全部测试用例通过" : steps.some((s) => s.kind === "codelab") ? "编程提交过就算" : null,
    a.min_mastery != null ? `本节掌握度要到 ${Math.round(a.min_mastery * 100)}%` : null,
  ].filter(Boolean);

  return (
    <>
      <div className="flex min-h-11 shrink-0 flex-wrap items-center gap-x-4 gap-y-1 border-b border-line bg-panel px-4 py-2 text-[13px] md:px-6">
        <span className="min-w-0 flex-1 truncate text-[14px] font-bold">{a.title}</span>
        <span className="font-mono text-ink-2">{a.due_at ? `截止 ${shortDateTime(a.due_at)}` : "不设截止"}</span>
        <span className="flex flex-1 justify-end">
          <Link href="/" className="text-ink-2 no-underline">
            退出，进度会保存
          </Link>
        </span>
      </div>

      <div className="flex flex-1 flex-wrap items-start gap-6 p-4 md:p-6">
        <aside aria-label="作业步骤" className="flex w-full flex-col gap-3 md:w-[260px] md:shrink-0">
          <section className="panel flex flex-col gap-3 p-4">
            <div className="flex items-center gap-2.5">
              <h2 className="m-0 text-[14px] font-bold">步骤</h2>
              <span className="ml-auto font-mono text-[12px] text-ink-2">
                {doneCount} / {steps.length}
              </span>
            </div>
            <ol className="m-0 flex list-none flex-col gap-1 p-0">
              {steps.map((s, i) => {
                const on = i === cur;
                return (
                  <li key={s.id}>
                    <button
                      type="button"
                      aria-current={on ? "step" : undefined}
                      onClick={() => setPicked(i)}
                      className={cn(
                        "flex w-full cursor-pointer items-start gap-3 rounded-md border-0 p-2 text-left",
                        on ? "bg-bg" : "bg-transparent hover:bg-bg",
                      )}
                    >
                      {s.done ? (
                        <span className="inline-flex size-[26px] shrink-0 items-center justify-center rounded-full bg-ink">
                          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="#fff" strokeWidth="3" aria-hidden>
                            <path d="M5 12.5l4.5 4.5L19 7" />
                          </svg>
                        </span>
                      ) : on ? (
                        <span className="inline-flex size-[26px] shrink-0 items-center justify-center rounded-full bg-amber font-mono text-[13px] font-medium text-ink">
                          {i + 1}
                        </span>
                      ) : (
                        <span className="box-border inline-flex size-[26px] shrink-0 items-center justify-center rounded-full border border-btn-line bg-panel font-mono text-[13px] text-ink-2">
                          {i + 1}
                        </span>
                      )}
                      <span className="flex min-w-0 flex-col gap-0.5">
                        <span className={cn("text-[14px] text-ink", on ? "font-bold" : "font-medium")}>{stepTitle(s.kind, s.label)}</span>
                        <span className={cn("text-[12px]", on && !s.done ? "text-amber-deep" : "text-ink-2")}>
                          {s.done ? "已完成" : on ? "正在做" : "未开始"}
                        </span>
                      </span>
                    </button>
                  </li>
                );
              })}
            </ol>
          </section>
          <p className="m-0 px-1 text-[12px] leading-[1.6] text-ink-2">
            {requirement.length ? `老师要求：${requirement.join("；")}。` : "老师要求：按顺序把每一步做完。"}
            {a.note && (
              <>
                {" "}
                留言：{a.note}
              </>
            )}
          </p>
          <p className="m-0 px-1 font-mono text-[12px] text-ink-2">状态：{STATUS_LABEL[a.status] ?? a.status}</p>
        </aside>

        <main className="flex min-w-0 flex-[999_1_480px] flex-col gap-4">
          {error && <p className="m-0 rounded-md bg-bad-soft px-3 py-2 text-[13px] text-bad">小灯没连上：{error}</p>}
          {!step ? (
            <EmptyNote className="panel">这份作业没有要做的步骤。</EmptyNote>
          ) : step.kind === "explain" ? (
            topic ? (
              <TopicNotes topic={topic} />
            ) : (
              <Skeleton className="h-80" />
            )
          ) : step.kind in CTA ? (
            <ModalitySection
              modality={step.kind as "animation" | "game" | "codelab"}
              artifacts={artifacts}
              selectedId={selected[step.kind] ?? null}
              onSelect={(x) => setSelected((s) => ({ ...s, [step.kind]: x }))}
              cta={CTA[step.kind]}
            />
          ) : step.kind === "summary" ? (
            <section className="panel flex flex-col gap-3 px-5 py-5">
              <h2 className="m-0 text-[14px] font-bold">小结</h2>
              <p className="m-0 text-[13px] leading-[1.6] text-ink-2">前面几步做完后，请小灯把这一节收个尾：哪里掌握了、哪里还要再看，结果记进学习记录。</p>
              <button
                type="button"
                className="btn btn-ink btn-sm self-start"
                disabled={!ready || streaming}
                onClick={() => void send(null, { intent: "summary" })}
              >
                <Mascot size={16} onDark />
                请小灯做小结
              </button>
            </section>
          ) : (
            <EmptyNote className="panel">这一步：{step.label}</EmptyNote>
          )}
        </main>

        <div className="w-full shrink-0 lg:sticky lg:top-[72px] lg:h-[calc(100dvh-96px)] lg:min-h-[560px] lg:w-[320px]">
          <LampPanel
            context={context}
            placeholder="这道题卡在哪一步？"
            hint="作业里小灯只给提示，不给答案。"
            className="h-[480px] lg:h-full"
            actions={[
              ...(steps.some((s) => s.kind === "animation") ? [{ label: "在演示里走一遍", text: "在演示里把这一步一步步走一遍" }] : []),
              { label: "给我一点提示", text: "这一步给我一点提示，先别告诉我答案" },
            ]}
            onOpenArtifact={(art) => {
              const at = steps.findIndex((s) => s.kind === modalityOf(art));
              if (at >= 0) setPicked(at);
              setSelected((s) => ({ ...s, [modalityOf(art)]: art.id }));
            }}
          />
        </div>
      </div>
    </>
  );
}

function stepTitle(kind: string, label: string): string {
  return kind === "explain" ? "看讲义要点" : kind === "animation" ? "看算法演示" : kind === "game" ? "做练习" : kind === "codelab" ? "编程题" : label;
}
