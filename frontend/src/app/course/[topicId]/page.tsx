"use client";

// 节页（StudentTopic.dc.html）：顶栏下 44 高的路径条（第 N 章 › 节号 + 上一节 / 下一节）→
// 主栏：节号 + 30/700 标题 + 一行说明 + 右侧作业胶囊 → 五个分段（讲义要点 / 算法演示 / 练习 / 编程 / 资料，做完的带琥珀对勾）
// → 分段内容（讲义 = 课程包讲义 markdown；演示 / 练习 / 编程 = 本会话里小灯出的产物，iframe 直接渲染在分段里）；
// 右栏 360 = "问小灯"浮窗 = 绑本节的上课会话（chat store），回复下方动作胶囊替学生发话；小灯出了新产物，主栏自动切到对应分段。
// 窄屏（< 1024）：浮窗变成底部抽屉，右下角一个"问小灯"按钮打开。

import { use, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import type { Artifact } from "@/lib/api";
import { LampPanel } from "@/components/lamp/lamp-panel";
import type { LampAction } from "@/components/lamp/lamp-messages";
import { ModalitySection, TopicNotes, type SectionCta } from "@/components/course/topic-content";
import { CheckMark, EmptyNote, Skeleton } from "@/components/ui-kit";
import { Mascot } from "@/components/mascot";
import { useLessonSession } from "@/lib/lesson";
import { modalityOf, type WorkspaceModality } from "@/lib/theme";
import { shortDateTime, useAssignments } from "@/store/assignments";
import { useAuth } from "@/store/auth";
import { useChat } from "@/store/chat";
import { flatTopics, isOpen, useCourse } from "@/store/course";
import { cn } from "@/lib/utils";

type Tab = "notes" | "animation" | "game" | "codelab" | "files";

const TAB_LABEL: Record<Tab, string> = { notes: "讲义要点", animation: "算法演示", game: "练习", codelab: "编程", files: "资料" };
/** 上课步骤 kind → 分段 */
const KIND_TAB: Record<string, Tab> = { explain: "notes", animation: "animation", game: "game", codelab: "codelab" };

const CTA: Record<"animation" | "game" | "codelab", SectionCta> = {
  animation: { label: "开始演示", text: "开始演示", againLabel: "让小灯再演示一遍", again: "再演示一遍这一节的算法" },
  game: { label: "出一组练习", text: "出几道练习题考考我", againLabel: "再出一组", again: "再出几道练习题考考我" },
  codelab: { label: "来一道编程题", text: "给我一道编程题", againLabel: "换一道编程题", again: "再给我一道编程题" },
};

export default function TopicPage({ params }: { params: Promise<{ topicId: string }> }) {
  const { topicId: raw } = use(params);
  const topicId = decodeURIComponent(raw);
  const chapters = useCourse((s) => s.chapters);
  const loadCourse = useCourse((s) => s.load);
  const loadMap = useCourse((s) => s.loadMap);
  const role = useAuth((s) => s.user?.role);
  const teacher = role === "teacher";

  useEffect(() => {
    void loadCourse();
  }, [loadCourse]);

  const all = useMemo(() => flatTopics(chapters), [chapters]);
  const here = all.find((x) => x.topic.id === topicId) ?? null;
  const locked = !!here && !isOpen(here.topic) && !teacher;
  const { sessionId, error: sessionError } = useLessonSession(here && !locked ? topicId : null);

  const session = useChat((s) => s.session);
  const lesson = useChat((s) => s.lesson);
  const artifacts = useChat((s) => s.artifacts);
  const workspaceState = useChat((s) => s.workspaceState);
  const setActiveArtifact = useChat((s) => s.setActiveArtifact);
  const ready = !!sessionId && session?.id === sessionId;

  const forTopic = useAssignments((s) => s.byTopic[topicId]);
  const loadTopicAssignments = useAssignments((s) => s.loadTopic);
  useEffect(() => {
    if (!teacher) void loadTopicAssignments(topicId);
  }, [topicId, teacher, loadTopicAssignments]);

  const [tab, setTab] = useState<Tab>("notes");
  const [selected, setSelected] = useState<Record<string, string>>({});
  const [lampOpen, setLampOpen] = useState(true); // 桌面右栏
  const [sheetOpen, setSheetOpen] = useState(false); // 窄屏抽屉

  // 换节：回到讲义
  useEffect(() => {
    setTab("notes");
    setSelected({});
  }, [topicId]);

  // 小灯出了新产物：主栏切到对应分段并选中它（第一次加载会话时已有的产物不算）
  const seen = useRef<Set<string> | null>(null);
  useEffect(() => {
    if (!ready) {
      seen.current = null;
      return;
    }
    if (seen.current === null) {
      seen.current = new Set(artifacts.map((a) => a.id));
      return;
    }
    const fresh = artifacts.filter((a) => !seen.current!.has(a.id));
    if (!fresh.length) return;
    fresh.forEach((a) => seen.current!.add(a.id));
    const a = fresh.at(-1)!;
    const m = modalityOf(a);
    if (m === "animation" || m === "game" || m === "codelab") {
      setTab(m);
      setSelected((s) => ({ ...s, [m]: a.id }));
    }
  }, [artifacts, ready]);

  // 练习 / 编程结果写进学习记录后刷新进度（首页、进度页的掌握度）
  const stepSig = lesson?.steps.map((s) => s.state).join(",");
  useEffect(() => {
    if (stepSig) {
      void loadMap(true);
      if (!teacher) void loadTopicAssignments(topicId);
    }
  }, [stepSig, loadMap, loadTopicAssignments, topicId, teacher]);

  // 本节有哪些分段：按本节步骤；小灯另外出过的产物也给它开分段
  const kinds = new Set(lesson?.steps.map((s) => s.kind) ?? []);
  const has = (m: WorkspaceModality) => kinds.has(m) || artifacts.some((a) => modalityOf(a) === m);
  const tabs: Tab[] = ["notes", ...(["animation", "game", "codelab"] as const).filter((m) => !lesson || has(m)), "files"];
  const done = (t: Tab) => !!lesson?.steps.some((s) => KIND_TAB[s.kind] === t && s.state === "done");
  const count = (t: Tab) => artifacts.filter((a) => modalityOf(a) === t).length;
  const activeTab: Tab = tabs.includes(tab) ? tab : "notes";

  // 主栏正在显示的产物 → chat store 的 activeArtifact（发消息时随请求带给小灯）
  const shown: Artifact | null = useMemo(() => {
    if (activeTab === "notes" || activeTab === "files") return null;
    const mine = artifacts.filter((a) => modalityOf(a) === activeTab);
    return mine.find((a) => a.id === selected[activeTab]) ?? mine.at(-1) ?? null;
  }, [activeTab, artifacts, selected]);
  useEffect(() => {
    if (shown) setActiveArtifact(shown.id);
  }, [shown, setActiveArtifact]);

  if (!chapters) {
    return (
      <main className="flex flex-1 flex-col gap-4 p-6">
        <Skeleton className="h-10 w-2/3" />
        <Skeleton className="h-80" />
      </main>
    );
  }
  if (!here) {
    return (
      <main className="flex flex-1 items-start justify-center p-6">
        <EmptyNote className="panel w-[480px] max-w-full">
          没有找到这一节。<Link href="/course">回到课程目录</Link>
        </EmptyNote>
      </main>
    );
  }

  const { topic, chapter, chapterNo } = here;
  const openList = all.filter((x) => isOpen(x.topic) || teacher || x.topic.id === topicId);
  const idx = openList.findIndex((x) => x.topic.id === topicId);
  const prev = idx > 0 ? openList[idx - 1].topic : null;
  const next = idx >= 0 && idx < openList.length - 1 ? openList[idx + 1].topic : null;
  const assignment = (forTopic ?? [])[0] ?? null;
  const prereqs = (topic.prerequisites ?? [])
    .map((id) => all.find((x) => x.topic.id === id)?.topic.number)
    .filter(Boolean)
    .join("、");

  const st = shown ? workspaceState[shown.id] : null;
  const context =
    activeTab === "notes"
      ? `${topic.number ?? ""} ${TAB_LABEL.notes}`
      : shown
        ? `《${shown.title}》${st?.summary ? ` · ${st.summary}` : ""}`
        : `${topic.number ?? ""} ${TAB_LABEL[activeTab]}`;

  const actions: LampAction[] = [
    ...(has("animation") ? [{ label: "在演示里各走一遍", text: "在演示里把这一节的算法一步步走一遍" }] : []),
    ...(has("game") ? [{ label: "出 2 道题考我", text: "出 2 道题考考我" }] : []),
    { label: "展开讲", text: "展开讲讲，详细一点" },
  ];

  const openArtifact = (a: Artifact) => {
    const m = modalityOf(a);
    if (m === "animation" || m === "game" || m === "codelab") {
      setTab(m);
      setSelected((s) => ({ ...s, [m]: a.id }));
      setSheetOpen(false);
    }
  };

  const lamp = (variant: "aside" | "sheet") => (
    <LampPanel
      variant={variant}
      context={context}
      actions={actions}
      onOpenArtifact={openArtifact}
      onCollapse={variant === "aside" ? () => setLampOpen(false) : () => setSheetOpen(false)}
      emptyText="小灯马上来讲这一节。"
      className={variant === "aside" ? "h-full" : "h-full"}
    />
  );

  return (
    <>
      {/* 路径条 */}
      <div className="flex h-11 shrink-0 items-center gap-4 border-b border-line bg-panel px-4 text-[13px] md:px-6">
        <Link href={`/course#${chapter.id}`} className="truncate text-ink-2 no-underline">
          第 {chapterNo} 章 {chapter.title}
        </Link>
        <span className="text-btn-line" aria-hidden>
          ›
        </span>
        <span className="font-mono">{topic.number}</span>
        <span className="ml-auto flex shrink-0 gap-4">
          {prev && (
            <Link href={`/course/${prev.id}`} className="hidden text-ink-2 no-underline sm:inline">
              ‹ {prev.number} {short(prev.title)}
            </Link>
          )}
          {next && (
            <Link href={`/course/${next.id}`} className="font-medium no-underline">
              {next.number} {short(next.title)} ›
            </Link>
          )}
        </span>
      </div>

      <div className="flex flex-1 items-start gap-6 p-4 md:p-6">
        <main className="flex min-w-0 flex-[999_1_560px] flex-col gap-4">
          <div className="flex flex-wrap items-end gap-4">
            <div className="flex min-w-0 flex-col gap-1.5">
              <div className="font-mono text-[13px] text-ink-2">{topic.number}</div>
              <h1 className="m-0 text-[22px] font-bold leading-snug tracking-[-0.01em] md:text-[30px]">{topic.title}</h1>
              <div className="text-[14px] text-ink-2">
                第 {chapterNo} 章 {chapter.title}
                {topic.optional ? " · 选学" : ""}
                {prereqs ? ` · 建议先学 ${prereqs}` : ""}
              </div>
            </div>
            {assignment && (
              <Link
                href={`/assignments/${assignment.id}`}
                className="ml-auto flex flex-wrap items-center gap-x-2.5 gap-y-1 rounded-lg bg-amber-soft px-3.5 py-2.5 text-[13px] text-amber-deep no-underline"
              >
                <span className="font-bold">{assignment.title}</span>
                <span className="font-mono">
                  {assignment.due_at ? `截止 ${shortDateTime(assignment.due_at)} · ` : ""}已完成 {assignment.required_steps.filter((s) => s.done).length} /{" "}
                  {assignment.required_steps.length} 步
                </span>
              </Link>
            )}
          </div>

          {locked ? (
            <EmptyNote className="panel">
              老师还没开放这一节。<Link href="/course">看看已经开放的节</Link>
            </EmptyNote>
          ) : (
            <>
              {teacher && !isOpen(topic) && (
                <p className="m-0 rounded-md bg-amber-soft px-3 py-2 text-[13px] text-amber-deep">这一节还没对学生开放（老师预览）。</p>
              )}
              <nav aria-label="本节内容" className="flex gap-1 overflow-x-auto border-b border-line">
                {tabs.map((t) => {
                  const on = t === activeTab;
                  const n = count(t);
                  return (
                    <button
                      key={t}
                      type="button"
                      aria-current={on ? "page" : undefined}
                      onClick={() => setTab(t)}
                      className={cn(
                        "-mb-px flex shrink-0 cursor-pointer items-center gap-2 border-0 border-b-2 bg-transparent px-3.5 py-2.5 text-[14px]",
                        on ? "border-ink font-medium text-ink" : "border-transparent text-ink-2 hover:text-ink",
                      )}
                    >
                      {done(t) && <CheckMark label="已完成" />}
                      {TAB_LABEL[t]}
                      {n > 0 && <span className="font-mono text-[12px]">{n}</span>}
                    </button>
                  );
                })}
              </nav>

              {sessionError && <p className="m-0 rounded-md bg-bad-soft px-3 py-2 text-[13px] text-bad">小灯没连上：{sessionError}</p>}

              {activeTab === "notes" && <TopicNotes topic={topic} />}
              {(activeTab === "animation" || activeTab === "game" || activeTab === "codelab") && (
                <ModalitySection
                  modality={activeTab}
                  artifacts={artifacts}
                  selectedId={selected[activeTab] ?? null}
                  onSelect={(id) => setSelected((s) => ({ ...s, [activeTab]: id }))}
                  cta={CTA[activeTab]}
                />
              )}
              {activeTab === "files" && <FilesSection chapterNo={chapterNo} chapterTitle={chapter.title} />}
            </>
          )}
        </main>

        {!locked && lampOpen && (
          <div className="sticky top-[72px] hidden h-[calc(100dvh-96px)] min-h-[560px] w-[360px] shrink-0 lg:block">{lamp("aside")}</div>
        )}
      </div>

      {!locked && (
        <>
          {/* 浮窗收起后 / 窄屏：右下角的"问小灯" */}
          <button
            type="button"
            onClick={() => (window.matchMedia("(min-width: 1024px)").matches ? setLampOpen(true) : setSheetOpen(true))}
            className={cn(
              "btn fixed bottom-20 right-4 z-30 h-11 shadow-[0_4px_16px_rgba(22,33,59,0.14)] md:bottom-6 lg:right-6",
              lampOpen ? "lg:hidden" : "",
              sheetOpen && "hidden",
            )}
          >
            <Mascot size={18} />
            问小灯
          </button>
          {sheetOpen && (
            <div className="fixed inset-x-0 bottom-0 z-50 h-[min(420px,80dvh)] lg:hidden">{lamp("sheet")}</div>
          )}
        </>
      )}
    </>
  );
}

/** 路径条上的节名太长就截短 */
function short(title: string): string {
  const head = title.split(/[：:（(]/, 1)[0];
  return head.length > 12 ? `${head.slice(0, 12)}…` : head;
}

/** 资料：教材本章（内置）+ 老师上传的资料（还没有上传接口，只说明） */
function FilesSection({ chapterNo, chapterTitle }: { chapterNo: number; chapterTitle: string }) {
  return (
    <section className="panel flex flex-col gap-3 px-5 py-5">
      <h2 className="m-0 text-[14px] font-bold">本节资料</h2>
      <div className="flex items-center gap-2.5 text-[14px]">
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="var(--ink-2)" strokeWidth="1.8" aria-hidden>
          <path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20" />
          <path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z" />
        </svg>
        <span className="flex-1">
          教材第 {chapterNo} 章 {chapterTitle}
        </span>
        <span className="font-mono text-[12px] text-ink-2">内置</span>
      </div>
      <p className="m-0 text-[12px] text-ink-2">小灯回答里的“出处”会写到教材的小节和页码。老师上传的课件、作业附件也会放在这里。</p>
    </section>
  );
}
