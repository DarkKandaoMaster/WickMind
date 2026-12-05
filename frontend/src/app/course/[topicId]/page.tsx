"use client";

// 游戏版：K12 学段（profile.scene_style 有值）这个路由换成场景课（components/game/scene-view.tsx），下面是大学的节页。
// 节页（StudentTopic.dc.html）：顶栏下 44 高的面包屑条（教材短名 · 册 › 单元 › 课号 课名 › 知识点；地址带 ?tb=&lesson=，
// 没带课时按当前教材里第一节映射到本知识点的课；教材里找不到就退回"模块 › 知识点"）+ 上一个 / 下一个知识点 →
// 主栏：标题区约 120 高 = 一行（节号 + 28 px 标题 + 深度 / 选学 / 先修芯片 | 右侧"本节进度 第 k / n 步"+ 步骤方块）
// + 一行步骤卡（讲义要点 + 按 profile.lesson_steps / modalities 动态的 演示 / 绘本 / 练习 / 编程 + 资料；带图标，做完的换琥珀对勾）
// → 分段内容（讲义 = 课程包讲义 markdown；演示 / 绘本 / 练习 / 编程 = 本会话里小灯出的产物，iframe 高度随窗口、最小 520；
// 资料 = 预制资料 + 教材出处 + 让小灯生成讲义 / 习题 / 课件）；
// 右栏 360 = "问小灯"浮窗 = 绑本知识点的上课会话（chat store），小灯出了新产物，主栏自动切到对应分段（讲义 / 习题文件切到"资料"）。
// 窄屏（< 1024）：浮窗变成底部抽屉，右下角一个"问小灯"按钮打开；桌面右栏收起后，"问小灯"按钮放在步骤卡一行右端。
// 各分段内容都挂着、用 hidden 切换，看过的产物 iframe 不卸载（见 ModalitySection / useKeptFrames）。

import { Fragment, Suspense, use, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { FolderOpen, NotebookText, type LucideIcon } from "lucide-react";
import { api, type Artifact, type Textbook } from "@/lib/api";
import { LampPanel } from "@/components/lamp/lamp-panel";
import type { LampAction } from "@/components/lamp/lamp-messages";
import { ModalitySection, TopicNotes, TopicResources, type SectionCta } from "@/components/course/topic-content";
import { CheckMark, EmptyNote, Skeleton, StepSquares } from "@/components/ui-kit";
import { Mascot } from "@/components/mascot";
import { lessonHref, useLessonSession } from "@/lib/lesson";
import { MODALITY_META, WORKSPACE_MODALITIES, isWorkspaceModality, modalityOf, type WorkspaceModality } from "@/lib/theme";
import { useChat } from "@/store/chat";
import { findLesson, flatTopics, useCourse } from "@/store/course";
import { shortVolume } from "@/store/catalog";
import { useLearning } from "@/store/learning";
import { cn } from "@/lib/utils";
import { useGameStyle } from "@/components/game/stage";
import { SceneLessonView } from "@/components/game/scene-view";

/** 分段 id：notes = 讲义要点，files = 资料，其余 = 模态 kind（animation / storybook / game / codelab …） */
type Tab = string;

/** 会出现在分段里的生成器模态（ModalitySection 渲染产物；material 归"资料"分段） */
const STEP_MODALITIES = ["animation", "storybook", "game", "codelab"];
/** 上课步骤 kind → 分段 */
const kindTab = (kind: string): Tab | null => (kind === "explain" ? "notes" : STEP_MODALITIES.includes(kind) ? kind : null);

const SECTION_META: Record<string, { label: string; icon: LucideIcon }> = {
  notes: { label: "讲义要点", icon: NotebookText },
  files: { label: "资料", icon: FolderOpen },
};

function tabMeta(t: Tab): { label: string; icon: LucideIcon | null } {
  if (SECTION_META[t]) return SECTION_META[t];
  if (isWorkspaceModality(t)) return MODALITY_META[t];
  return { label: t, icon: null };
}
const tabLabel = (t: Tab) => tabMeta(t).label;

/** 产物 → 分段：演示 / 绘本 / 练习 / 编程各自一段，讲义 / 习题文件归"资料" */
function artifactTab(a: Artifact): Tab {
  const m = modalityOf(a);
  return m === "material" ? "files" : m;
}

/** 演示 / 练习 / 编程 / 绘本 iframe 的高度：随窗口，最小 520（扣掉顶栏、面包屑、标题区、产物面板头） */
const FRAME_HEIGHT = "max(520px, calc(100dvh - 330px))";

function sectionCta(t: Tab, title: string): SectionCta | null {
  switch (t) {
    case "animation":
      return { label: "开始演示", text: "开始演示", againLabel: "让小灯再演示一遍", again: "再演示一遍这一节的内容" };
    case "storybook":
      return { label: "让小灯讲个故事", text: `给我讲个关于「${title}」的绘本故事`, againLabel: "再讲一个故事", again: `再讲一个关于「${title}」的绘本故事` };
    case "game":
      return { label: "出一组练习", text: "出几道练习题考考我", againLabel: "再出一组", again: "再出几道练习题考考我" };
    case "codelab":
      return { label: "来一道编程题", text: "给我一道编程题", againLabel: "换一道编程题", again: "再给我一道编程题" };
    default:
      return null;
  }
}

export default function TopicPage({ params }: { params: Promise<{ topicId: string }> }) {
  const { topicId: raw } = use(params);
  return (
    <Suspense fallback={<PageSkeleton />}>
      <TopicSwitch topicId={decodeURIComponent(raw)} />
    </Suspense>
  );
}

/** K12（profile.scene_style 有值）= 场景课；大学 = 原来的节页 */
function TopicSwitch({ topicId }: { topicId: string }) {
  const gameStyle = useGameStyle();
  const search = useSearchParams();
  // 换课（去下一关）整个场景重挂：面板、完成状态、开场白都从头来
  const sceneKey = `${topicId}|${search.get("tb") ?? ""}|${search.get("lesson") ?? ""}`;
  return gameStyle ? <SceneLessonView key={sceneKey} topicId={topicId} gameStyle={gameStyle} /> : <TopicView topicId={topicId} />;
}

function PageSkeleton() {
  return (
    <main className="flex flex-1 flex-col gap-4 p-6">
      <Skeleton className="h-10 w-2/3" />
      <Skeleton className="h-80" />
    </main>
  );
}

function TopicView({ topicId }: { topicId: string }) {
  const search = useSearchParams();
  const tbParam = search.get("tb");
  const lessonParam = search.get("lesson");

  const chapters = useCourse((s) => s.chapters);
  const loadCourse = useCourse((s) => s.load);
  const loadMap = useCourse((s) => s.loadMap);
  const currentTextbook = useCourse((s) => s.textbook);
  const loadTextbook = useCourse((s) => s.loadTextbook);
  const packId = useLearning((s) => s.packId);
  const profileId = useLearning((s) => s.profileId);
  const currentTbId = useLearning((s) => s.textbookId);
  const profile = useLearning((s) => s.profile);

  useEffect(() => {
    void loadCourse();
    void loadTextbook();
  }, [loadCourse, loadTextbook]);

  // 面包屑用的教材：地址里的 tb 是当前教材就用缓存，不是就单独拉一次（拉不到就不显示教材那段）
  const otherTb = tbParam && tbParam !== currentTbId ? tbParam : null;
  const [extraTextbook, setExtraTextbook] = useState<Textbook | null>(null);
  useEffect(() => {
    setExtraTextbook(null);
    if (!otherTb || !packId) return;
    let alive = true;
    api
      .textbook(packId, otherTb)
      .then((t) => alive && setExtraTextbook(t))
      .catch(() => alive && setExtraTextbook(null));
    return () => {
      alive = false;
    };
  }, [otherTb, packId]);
  const textbook = otherTb ? extraTextbook : currentTextbook;
  const place = useMemo(() => findLesson(textbook, { lessonId: lessonParam, topicId }), [textbook, lessonParam, topicId]);

  const all = useMemo(() => flatTopics(chapters), [chapters]);
  const here = all.find((x) => x.topic.id === topicId) ?? null;
  const { sessionId, error: sessionError } = useLessonSession(here ? topicId : null, true, {
    textbookId: tbParam ?? currentTbId,
    lessonId: place?.lesson.id ?? lessonParam,
  });

  const session = useChat((s) => s.session);
  const lesson = useChat((s) => s.lesson);
  const artifacts = useChat((s) => s.artifacts);
  const workspaceState = useChat((s) => s.workspaceState);
  const setActiveArtifact = useChat((s) => s.setActiveArtifact);
  const ready = !!sessionId && session?.id === sessionId;

  const [tab, setTab] = useState<Tab>("notes");
  const [selected, setSelected] = useState<Record<string, string>>({});
  const [lampOpen, setLampOpen] = useState(true); // 桌面右栏
  const [sheetOpen, setSheetOpen] = useState(false); // 窄屏抽屉

  // 换知识点：回到讲义
  useEffect(() => {
    setTab("notes");
    setSelected({});
  }, [topicId]);

  // 本节有哪些分段：讲义 → 按 profile.lesson_steps 的顺序 → profile.modalities 里其余的生成器模态 → 小灯另外出过的产物 → 资料
  const tabs: Tab[] = useMemo(() => {
    const out: Tab[] = ["notes"];
    const add = (t: Tab | null) => {
      if (t && !out.includes(t)) out.push(t);
    };
    const steps = profile?.lesson_steps ?? lesson?.steps ?? [];
    steps.forEach((s) => add(kindTab(s.kind)));
    (profile?.modalities ?? []).forEach((m) => add(kindTab(m)));
    if (!profile && !lesson) (WORKSPACE_MODALITIES as readonly string[]).forEach((m) => add(kindTab(m)));
    artifacts.forEach((a) => add(kindTab(artifactTab(a))));
    out.push("files");
    return out;
  }, [profile, lesson, artifacts]);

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
    // 通话里小灯放过的演示（meta.call）挂断后 reload 进来：通话里已经看过，不自动切过去
    const a = fresh.filter((x) => !x.meta?.call).at(-1);
    if (!a) return;
    const t = artifactTab(a);
    setTab(t);
    setSelected((s) => ({ ...s, [t]: a.id }));
  }, [artifacts, ready]);

  // 练习 / 编程结果写进学习记录后刷新进度（首页、目录、进度页的掌握度）
  const stepSig = lesson?.steps.map((s) => s.state).join(",");
  useEffect(() => {
    if (stepSig) {
      void loadMap(true);
      void loadTextbook(true);
    }
  }, [stepSig, loadMap, loadTextbook]);

  const done = (t: Tab) => !!lesson?.steps.some((s) => kindTab(s.kind) === t && s.state === "done");
  const count = (t: Tab) => artifacts.filter((a) => artifactTab(a) === t).length;
  const activeTab: Tab = tabs.includes(tab) ? tab : "notes";

  // 主栏正在显示的产物 → chat store 的 activeArtifact（发消息时随请求带给小灯）
  const shown: Artifact | null = useMemo(() => {
    if (activeTab === "notes") return null;
    const mine = artifacts.filter((a) => artifactTab(a) === activeTab);
    return mine.find((a) => a.id === selected[activeTab]) ?? mine.at(-1) ?? null;
  }, [activeTab, artifacts, selected]);
  useEffect(() => {
    if (shown) setActiveArtifact(shown.id);
  }, [shown, setActiveArtifact]);

  if (!chapters) return <PageSkeleton />;
  if (!here) {
    return (
      <main className="flex flex-1 items-start justify-center p-6">
        <EmptyNote className="panel w-[480px] max-w-full">
          当前学段没有这个知识点。<Link href="/course">回到目录</Link>
        </EmptyNote>
      </main>
    );
  }

  const { topic, chapter } = here;
  const idx = all.findIndex((x) => x.topic.id === topicId);
  const prev = idx > 0 ? all[idx - 1].topic : null;
  const next = idx >= 0 && idx < all.length - 1 ? all[idx + 1].topic : null;
  const prereqs = (topic.prerequisites ?? [])
    .map((id) => all.find((x) => x.topic.id === id)?.topic.title)
    .filter(Boolean)
    .join("、");
  const depth = profileId ? topic.depth?.[profileId] : undefined;
  const resources = topic.resources ?? [];
  const nav = { textbookId: tbParam ?? currentTbId, lessonId: null };
  // 当前教材里映射到本知识点的课："版本 · 册 · 课号 课名 · 第 x 页"
  const tbHead = textbook ? [textbook.short, textbook.volume].filter(Boolean).join(" · ") : "";
  const textbookLessons = textbook
    ? textbook.units
        .flatMap((u) => u.lessons)
        .filter((l) => l.topics.some((t) => t.id === topicId))
        .map((l) => [tbHead, `${l.number} ${l.title}`.trim(), l.page ? `第 ${l.page} 页` : null].filter(Boolean).join(" · "))
    : [];
  // 本节进度：第 k / n 步（k = 当前步骤序号；全部做完 = n）
  const steps = lesson?.steps ?? [];
  const doneSteps = steps.filter((s) => s.state === "done").length;
  const curIdx = steps.findIndex((s) => s.state === "current");
  const stepNo = curIdx >= 0 ? curIdx + 1 : steps.length;

  const st = shown ? workspaceState[shown.id] : null;
  const context =
    activeTab === "notes"
      ? `${topic.title} · ${tabLabel("notes")}`
      : shown && activeTab !== "files"
        ? `《${shown.title}》${st?.summary ? ` · ${st.summary}` : ""}`
        : `${topic.title} · ${tabLabel(activeTab)}`;

  const actions: LampAction[] = [
    ...(tabs.includes("animation") ? [{ label: "在演示里走一遍", text: "在演示里把这一节一步步走一遍" }] : []),
    ...(tabs.includes("game") ? [{ label: "出 2 道题考我", text: "出 2 道题考考我" }] : []),
    { label: "展开讲", text: "展开讲讲，详细一点" },
  ];

  const openArtifact = (a: Artifact) => {
    const t = artifactTab(a);
    setTab(t);
    setSelected((s) => ({ ...s, [t]: a.id }));
    setSheetOpen(false);
  };

  const lamp = (variant: "aside" | "sheet") => (
    <LampPanel
      variant={variant}
      context={context}
      actions={actions}
      onOpenArtifact={openArtifact}
      onCollapse={variant === "aside" ? () => setLampOpen(false) : () => setSheetOpen(false)}
      emptyText="小灯马上来讲这一节。"
      className="h-full"
    />
  );

  return (
    <>
      {/* 面包屑：教材短名 · 册 › 单元 › 课号 课名 › 知识点 */}
      <div className="flex h-11 shrink-0 items-center gap-4 border-b border-line bg-panel px-4 text-[13px] md:px-6">
        <nav aria-label="位置" className="flex min-w-0 flex-1 items-center gap-2 overflow-hidden whitespace-nowrap">
          {place && textbook ? (
            <>
              <Link href="/course" className="hidden shrink-0 text-ink-2 no-underline sm:inline">
                {[textbook.short, shortVolume(textbook.volume)].filter(Boolean).join(" · ") || "目录"}
              </Link>
              <Sep className="hidden sm:inline" />
              <Link href={`/course#unit-${place.unit.id}`} className="hidden min-w-0 truncate text-ink-2 no-underline md:inline">
                {place.unit.number} {place.unit.title}
              </Link>
              <Sep className="hidden md:inline" />
              <span className="min-w-0 truncate text-ink-2">
                <span className="font-mono">{place.lesson.number}</span> {place.lesson.title}
              </span>
              <Sep />
            </>
          ) : (
            <>
              <Link href="/course" className="min-w-0 truncate text-ink-2 no-underline">
                {chapter.title}
              </Link>
              <Sep />
            </>
          )}
          <span className="min-w-0 shrink-0 truncate font-medium text-ink">{topic.title}</span>
        </nav>
        <span className="flex shrink-0 gap-4">
          {prev && (
            <Link href={lessonHref(prev.id, nav)} className="hidden text-ink-2 no-underline lg:inline">
              ‹ {short(prev.title)}
            </Link>
          )}
          {next && (
            <Link href={lessonHref(next.id, nav)} className="font-medium no-underline">
              <span className="hidden sm:inline">{short(next.title)} </span>›
            </Link>
          )}
        </span>
      </div>

      <div className="flex flex-1 items-start gap-6 p-4 md:p-6">
        <main className="flex min-w-0 flex-[999_1_560px] flex-col gap-4 pb-16 lg:pb-0">
          {/* 标题区（约 120 高）：节号 + 标题 + 芯片 | 本节进度；下面一行步骤卡 */}
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
            <div className="flex min-w-0 flex-[1_1_260px] flex-wrap items-center gap-x-3 gap-y-1">
              <h1 className="m-0 flex min-w-0 items-baseline gap-2.5 text-[22px] font-bold leading-tight tracking-[-0.01em] md:text-[28px]">
                {topic.number && <span className="shrink-0 font-mono text-[15px] font-normal text-ink-2 md:text-[16px]">{topic.number}</span>}
                <span className="min-w-0">{topic.title}</span>
              </h1>
              <span className="flex flex-wrap items-center gap-1.5">
                {depth && <span className="chip chip-amber">{depth}</span>}
                {topic.optional && <span className="chip">选学</span>}
                {prereqs && (
                  <span className="chip max-w-[260px] truncate" title={`建议先学 ${prereqs}`}>
                    建议先学 {prereqs}
                  </span>
                )}
              </span>
            </div>
            {steps.length > 0 && (
              <div className="flex shrink-0 items-center gap-2.5">
                <span className="text-[12px] text-ink-2">本节进度</span>
                <span className="font-mono text-[13px]">
                  第 {stepNo} / {steps.length} 步
                </span>
                <StepSquares done={doneSteps} total={steps.length} size={12} />
              </div>
            )}
          </div>

          <div className="flex items-start gap-3">
            <nav aria-label="本节内容" className="-mx-1 flex min-w-0 flex-1 gap-2 overflow-x-auto px-1 pb-1">
              {tabs.map((t) => {
                const on = t === activeTab;
                const n = t === "files" ? resources.length + count("files") : count(t);
                const ok = done(t);
                const { label, icon: Icon } = tabMeta(t);
                return (
                  <button
                    key={t}
                    type="button"
                    aria-current={on ? "page" : undefined}
                    onClick={() => setTab(t)}
                    className={cn(
                      "flex h-11 shrink-0 cursor-pointer items-center gap-2 rounded-lg border bg-panel pl-1.5 pr-3 text-[14px] transition-colors",
                      on ? "border-ink font-medium text-ink shadow-[inset_0_-2px_0_var(--ink)]" : "border-line text-ink-2 hover:border-btn-line hover:text-ink",
                    )}
                  >
                    <span
                      className={cn(
                        "inline-flex size-8 shrink-0 items-center justify-center rounded-md",
                        ok ? "bg-amber-soft" : on ? "bg-ink text-white" : "bg-chip text-ink-2",
                      )}
                    >
                      {ok ? <CheckMark size={16} label="已完成" /> : Icon ? <Icon className="size-4" aria-hidden /> : null}
                    </span>
                    {label}
                    {n > 0 && <span className="font-mono text-[12px] text-ink-2">{n}</span>}
                  </button>
                );
              })}
            </nav>
            {/* 桌面右栏收起后：在步骤卡这一行右端放"问小灯"（不浮在产物上，免得盖住 iframe 底部的提交 / 下一页按钮） */}
            {!lampOpen && (
              <button type="button" onClick={() => setLampOpen(true)} className="btn hidden h-11 shrink-0 lg:inline-flex">
                <Mascot size={18} />
                问小灯
              </button>
            )}
          </div>

          {sessionError && <p className="m-0 rounded-md bg-bad-soft px-3 py-2 text-[13px] text-bad">小灯没连上：{sessionError}</p>}

          {/* 分段内容全部挂着、非当前的 hidden：切分段不卸载产物 iframe（写了一半的代码、做到一半的练习、播放位置都保留）；
              换知识点时整组重挂 */}
          <Fragment key={topicId}>
            {tabs.map((t) => (
              <div key={t} hidden={t !== activeTab}>
                {t === "notes" ? (
                  <TopicNotes topic={topic} />
                ) : t === "files" ? (
                  <TopicResources
                    topicTitle={topic.title}
                    resources={resources}
                    textbookLessons={textbookLessons}
                    materialOn={!!profile?.modalities.includes("material")}
                    artifacts={artifacts}
                  />
                ) : isWorkspaceModality(t) && t !== "material" ? (
                  <ModalitySection
                    modality={t as WorkspaceModality}
                    artifacts={artifacts}
                    selectedId={selected[t] ?? null}
                    onSelect={(id) => setSelected((s) => ({ ...s, [t]: id }))}
                    cta={sectionCta(t, topic.title)}
                    frameHeight={FRAME_HEIGHT}
                    visible={t === activeTab}
                  />
                ) : null}
              </div>
            ))}
          </Fragment>
        </main>

        {lampOpen && (
          <div className="sticky top-4 hidden h-[calc(100dvh-32px)] min-h-[560px] w-[360px] shrink-0 lg:block">{lamp("aside")}</div>
        )}
      </div>

      {/* 窄屏（< 1024）：右下角的"问小灯"打开底部抽屉；主栏底部留了 pb-16，滚到底时它不压产物 */}
      <button
        type="button"
        onClick={() => setSheetOpen(true)}
        className={cn(
          "btn fixed bottom-20 right-4 z-30 h-11 shadow-[0_4px_16px_rgba(22,33,59,0.14)] md:bottom-6 lg:hidden",
          sheetOpen && "hidden",
        )}
      >
        <Mascot size={18} />
        问小灯
      </button>
      {sheetOpen && <div className="fixed inset-x-0 bottom-0 z-50 h-[min(420px,80dvh)] lg:hidden">{lamp("sheet")}</div>}
    </>
  );
}

function Sep({ className }: { className?: string }) {
  return (
    <span className={cn("shrink-0 text-btn-line", className)} aria-hidden>
      ›
    </span>
  );
}

/** 面包屑 / 上下一个的名字太长就截短 */
function short(title: string): string {
  const head = title.split(/[：:（(]/, 1)[0];
  return head.length > 12 ? `${head.slice(0, 12)}…` : head;
}
