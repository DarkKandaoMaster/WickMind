"use client";

// 游戏版：K12 学段（profile.scene_style 有值）首页换成"小灯的家"（components/game/home-view.tsx），下面是大学的首页。
// 首页（比赛版，11-18 精简）：三段，从上到下。
// 1 问小灯：小灯 + 问候 + 一行成就小芯片（连续天数 / 星星 / 最近徽章，点去"我的进度"）+ 大输入框 + 示例句（提交 = 新建自由会话并把这句话带过去发出）。
// 2 接着学：左"继续学习"（品牌蓝实心卡：最近上过的那一课 + 掌握度条；没有记录就"从第一课开始"），
//           右"推荐下一课"（/api/learner/recommend next[0]，有该复习的知识点时底部带一行"该复习"）。
// 3 本册单元：网格小卡（色块序号 + 单元名 + 课数 + 进度条），点去 /course?unit=。
// 推荐 / 成就接口拿不到时各自退回引导文案或不显示，不影响别的部分。
// 示例句、输入框提示来自课程包 profile（examples / composer_hint）。

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowRight, ArrowUp, Award, BookOpen, Code2, Flame, PenLine, Play, RotateCcw, Sparkles, Star } from "lucide-react";
import { api, errorText, type Chapter, type LearnerAchievements, type LearnerMap, type LearnerRecommend, type Textbook, type TextbookUnit } from "@/lib/api";
import { EmptyNote, ErrorLine, Skeleton } from "@/components/ui-kit";
import { Mascot, type MascotState } from "@/components/mascot";
import { displayName } from "@/components/shell/account-menu";
import { lessonHref, recentTime } from "@/lib/lesson";
import { cn } from "@/lib/utils";
import { useAuth } from "@/store/auth";
import { shortVolume } from "@/store/catalog";
import { MASTERED, findLesson, lessonProgress, mapTopic, useCourse } from "@/store/course";
import { learningKey, useLearning } from "@/store/learning";
import { useSessions } from "@/store/sessions";
import { useGameStyle } from "@/components/game/stage";
import { GameHome } from "@/components/game/home-view";

function greet(d = new Date()) {
  const h = d.getHours();
  return h < 5 ? "晚上好" : h < 11 ? "早上好" : h < 13 ? "中午好" : h < 18 ? "下午好" : "晚上好";
}

/** 按当前学习上下文拉一份学习数据；上下文变了重拉；失败记 failed（页面退回引导文案） */
function useLearnerData<T>(load: () => Promise<T>): { data: T | null; failed: boolean } {
  const key = useLearning((s) => (s.ready ? learningKey(s) : null));
  const [state, setState] = useState<{ key: string | null; data: T | null; failed: boolean }>({ key: null, data: null, failed: false });
  useEffect(() => {
    if (!key) return;
    let alive = true;
    load()
      .then((data) => alive && setState({ key, data, failed: false }))
      .catch(() => alive && setState({ key, data: null, failed: true }));
    return () => {
      alive = false;
    };
  }, [key, load]);
  return state.key === key ? state : { data: null, failed: false };
}

const loadRecommend = () => api.recommend();
const loadAchievements = () => api.achievements();

/** 点缀色（成对：浅底 + 深字 / 实心条）。单元色块按序号轮换，示例句图标按学习方式取。类名要写全，Tailwind 才扫得到。 */
const HUES = {
  blue: { tile: "bg-brand-soft text-brand-deep", bar: "bg-brand" },
  green: { tile: "bg-ok-soft text-ok", bar: "bg-ok" },
  amber: { tile: "bg-amber-soft text-amber-deep", bar: "bg-amber" },
  violet: { tile: "bg-violet-soft text-violet-deep", bar: "bg-violet-deep" },
  rose: { tile: "bg-rose-soft text-rose-deep", bar: "bg-rose-deep" },
  teal: { tile: "bg-teal-soft text-teal-deep", bar: "bg-teal-deep" },
} as const;
type Hue = keyof typeof HUES;
const HUE_ORDER: Hue[] = ["blue", "green", "amber", "violet", "rose", "teal"];

/** 示例句点名了哪种学习方式，就配哪种图标与颜色（与后端 requested_modalities 的关键词一致） */
function exampleLook(text: string): { hue: Hue; Icon: typeof Sparkles } {
  if (/故事|绘本/.test(text)) return { hue: "rose", Icon: BookOpen };
  if (/代码|编程|程序/.test(text)) return { hue: "violet", Icon: Code2 };
  if (/动画|演示/.test(text)) return { hue: "blue", Icon: Play };
  if (/考|练习|题/.test(text)) return { hue: "green", Icon: PenLine };
  return { hue: "amber", Icon: Sparkles };
}

/** K12（profile.scene_style 有值）= 小灯的家（游戏版首页）；大学 = 原来的首页 */
export default function HomeSwitch() {
  const gameStyle = useGameStyle();
  return gameStyle ? <GameHome gameStyle={gameStyle} /> : <Home />;
}

function Home() {
  const user = useAuth((s) => s.user);
  const map = useCourse((s) => s.map);
  const textbook = useCourse((s) => s.textbook);
  const chapters = useCourse((s) => s.chapters);
  const loadCourse = useCourse((s) => s.load);
  const loadMap = useCourse((s) => s.loadMap);
  const loadTextbook = useCourse((s) => s.loadTextbook);
  const recommend = useLearnerData<LearnerRecommend>(loadRecommend);
  const achievements = useLearnerData<LearnerAchievements>(loadAchievements);

  useEffect(() => {
    if (!user) return;
    void loadCourse();
    void loadMap(true);
    void loadTextbook(true);
  }, [user, loadCourse, loadMap, loadTextbook]);

  return (
    <div className="relative flex flex-1 justify-center px-4 pb-8 pt-6 md:px-6 md:pt-10">
      {/* 页顶一抹品牌蓝，往下淡出 */}
      <div
        aria-hidden
        className="pointer-events-none absolute inset-x-0 top-0 h-[360px]"
        style={{ background: "linear-gradient(to bottom, var(--brand-soft), transparent)" }}
      />
      <main className="relative flex min-w-0 max-w-[1040px] flex-1 flex-col gap-8 md:gap-10">
        <AskLamp achievements={achievements.data} />

        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          <ContinueCard map={map} textbook={textbook} chapters={chapters} />
          <RecommendCard data={recommend.data} failed={recommend.failed} textbook={textbook} />
        </div>

        <UnitsGrid textbook={textbook} />
      </main>
    </div>
  );
}

// ---------------------------------------------------------------- 问小灯

function AskLamp({ achievements }: { achievements: LearnerAchievements | null }) {
  const router = useRouter();
  const user = useAuth((s) => s.user);
  const profile = useLearning((s) => s.profile);
  const profileId = useLearning((s) => s.profileId);
  const [hello, setHello] = useState("你好");
  const [text, setText] = useState("");
  const [focused, setFocused] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setHello(greet());
  }, []);

  const examples = (profile?.examples ?? []).slice(0, 4);
  const name = displayName(user);
  const mood: MascotState = busy ? "thinking" : focused || text.trim() ? "listening" : "idle";

  const ask = async (raw: string) => {
    const q = raw.trim();
    if (!q || busy || !profileId) return;
    setBusy(true);
    setError(null);
    try {
      const s = await useSessions.getState().create(profileId);
      useSessions.getState().setPending(s.id, q);
      router.push(`/chat/${s.id}`);
    } catch (e) {
      setError(`没能开始对话：${errorText(e)}`);
      setBusy(false);
    }
  };

  const onKey = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      void ask(text);
    }
  };

  return (
    <section aria-labelledby="ask-title" className="mx-auto flex w-full max-w-[760px] min-w-0 flex-col items-center gap-5">
      <div className="flex flex-col items-center gap-3 text-center">
        <Mascot size={64} state={mood} />
        <h1 id="ask-title" className="fs-28 m-0 font-bold" suppressHydrationWarning>
          {hello}
          {name ? `，${name}` : ""}
        </h1>
        <StatChips data={achievements} />
      </div>

      <form
        className="m-0 flex w-full flex-col gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          void ask(text);
        }}
      >
        <label htmlFor="ask-input" className="sr-only">
          问小灯
        </label>
        <div
          className={cn(
            "flex items-end gap-3 rounded-2xl border bg-panel py-3 pl-5 pr-3 shadow-[0_8px_28px_rgba(37,99,235,0.10)] transition-[border-color,box-shadow]",
            focused ? "border-brand shadow-[0_8px_28px_rgba(37,99,235,0.18)]" : "border-line",
          )}
        >
          <textarea
            id="ask-input"
            rows={2}
            value={text}
            disabled={busy}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={onKey}
            onFocus={() => setFocused(true)}
            onBlur={() => setFocused(false)}
            placeholder={profile?.composer_hint || "想学什么、哪里没懂，直接问小灯"}
            className="fs-16 m-0 min-h-[56px] w-full flex-1 resize-none border-0 bg-transparent p-0 py-1 text-ink outline-none placeholder:text-ink-2 disabled:opacity-60"
          />
          <button
            type="submit"
            disabled={!text.trim() || busy || !profileId}
            className="btn btn-ink size-10 shrink-0 rounded-full p-0 disabled:border-line disabled:bg-chip disabled:text-ink-2 disabled:opacity-100"
            aria-label={busy ? "正在打开" : "发送"}
            title="发送"
          >
            <ArrowUp className="size-[18px]" aria-hidden />
          </button>
        </div>
        {error && <ErrorLine>{error}</ErrorLine>}
      </form>

      {examples.length > 0 && (
        <div className="flex flex-wrap justify-center gap-2">
          {examples.map((ex) => {
            const { hue, Icon } = exampleLook(ex);
            return (
              <button key={ex} type="button" className="prompt-pill" disabled={busy || !profileId} onClick={() => void ask(ex)}>
                <span className={cn("flex size-5 shrink-0 items-center justify-center rounded-full", HUES[hue].tile)} aria-hidden>
                  <Icon className="size-3" />
                </span>
                {ex}
              </button>
            );
          })}
        </div>
      )}
    </section>
  );
}

/** 问候下面的一行成就小芯片；没有数据（或还什么都没学）就不显示 */
function StatChips({ data }: { data: LearnerAchievements | null }) {
  if (!data) return null;
  const badge = data.recent_badge ?? null;
  if (!data.streak_days && !data.stars_total && !badge) return null;
  return (
    <Link href="/progress" className="flex flex-wrap items-center justify-center gap-2 no-underline" aria-label="查看我的进度">
      {data.streak_days > 0 && (
        <span className="chip bg-rose-soft text-rose-deep">
          <Flame className="size-3.5" aria-hidden />
          连续学习 {data.streak_days} 天
        </span>
      )}
      {data.stars_total > 0 && (
        <span className="chip chip-amber">
          <Star className="size-3.5 fill-amber text-amber" aria-hidden />
          {data.stars_total} 颗星星
        </span>
      )}
      {badge && (
        <span className="chip bg-violet-soft text-violet-deep">
          <Award className="size-3.5" aria-hidden />
          新徽章：{badge.title}
        </span>
      )}
    </Link>
  );
}

// ---------------------------------------------------------------- 继续学习

const BLUE_CARD = "flex min-h-[176px] flex-col gap-3 rounded-xl bg-brand p-5 text-white shadow-[0_10px_28px_rgba(37,99,235,0.22)] md:p-6";
const BLUE_CARD_BTN = "btn btn-lg mt-auto self-start border-white bg-white font-medium text-brand-deep no-underline hover:bg-brand-soft hover:text-brand-deep";

function ContinueCard({
  map,
  textbook,
  chapters,
}: {
  map: LearnerMap | null;
  textbook: Textbook | null;
  chapters: Chapter[] | null;
}) {
  const recent = map?.recent.find((r) => r.topic) ?? null;

  const first = useMemo(() => {
    if (textbook) {
      for (const u of textbook.units) {
        const ls = u.lessons.find((l) => l.topics.length > 0);
        if (ls) return { topicId: ls.topics[0].id, title: `${ls.number} ${ls.title}`.trim(), lessonId: ls.id, unit: `${u.number} ${u.title}`.trim() };
      }
    }
    const t = chapters?.[0]?.topics[0];
    return t ? { topicId: t.id, title: `${t.number ?? ""} ${t.title}`.trim(), lessonId: null, unit: chapters?.[0]?.title ?? "" } : null;
  }, [textbook, chapters]);

  if (!map && !textbook && !chapters) {
    return <Skeleton className="min-h-[176px]" />;
  }

  if (!recent?.topic) {
    return (
      <section aria-labelledby="continue-title" className={BLUE_CARD}>
        <h2 id="continue-title" className="m-0 text-[13px] font-medium text-white/80">
          从第一课开始
        </h2>
        <div className="flex min-w-0 flex-col gap-1">
          <span className="fs-20 line-clamp-2 font-bold">{first ? first.title : "课程目录加载好以后，这里会出现第一课"}</span>
          {first?.unit && <span className="truncate text-[13px] text-white/80">{first.unit}</span>}
        </div>
        {first && (
          <Link href={lessonHref(first.topicId, { lessonId: first.lessonId })} className={BLUE_CARD_BTN}>
            开始第一课
            <ArrowRight className="size-4" aria-hidden />
          </Link>
        )}
      </section>
    );
  }

  const topic = recent.topic;
  const mastery = mapTopic(map, topic.id)?.mastery ?? 0;
  const pct = Math.round(mastery * 100);
  const hit = findLesson(textbook, { topicId: topic.id });
  const title = hit ? `${hit.lesson.number} ${hit.lesson.title}`.trim() : `${topic.number} ${topic.title}`.trim();
  const sub = hit ? [hit.unit.number, hit.unit.title].filter(Boolean).join(" ") : topic.chapter_title;

  return (
    <section aria-labelledby="continue-title" className={BLUE_CARD}>
      <div className="flex items-center gap-2 text-[13px] text-white/80">
        <h2 id="continue-title" className="m-0 text-[13px] font-medium">
          继续学习
        </h2>
        <span className="ml-auto font-mono text-[12px]">{recentTime(recent.at)}</span>
      </div>
      <div className="flex min-w-0 flex-col gap-1">
        <span className="fs-20 line-clamp-2 font-bold">{title}</span>
        {sub && <span className="truncate text-[13px] text-white/80">{sub}</span>}
      </div>
      <div className="flex items-center gap-3" role="img" aria-label={`掌握度 ${pct}%`}>
        <span className="h-1.5 flex-1 overflow-hidden rounded-full bg-white/25">
          <span className="block h-full rounded-full bg-white" style={{ width: `${pct}%` }} />
        </span>
        <span className="font-mono text-[12px] text-white/90">掌握度 {pct}%</span>
      </div>
      <Link href={lessonHref(topic.id, { lessonId: hit?.lesson.id ?? null })} className={BLUE_CARD_BTN}>
        {mastery >= MASTERED ? "再巩固一下" : "继续上课"}
        <ArrowRight className="size-4" aria-hidden />
      </Link>
    </section>
  );
}

// ---------------------------------------------------------------- 推荐下一课（带一行"该复习"）

function RecommendCard({ data, failed, textbook }: { data: LearnerRecommend | null; failed: boolean; textbook: Textbook | null }) {
  const item = data?.next[0] ?? null;
  const review = data?.review[0] ?? null;
  const hit = item ? findLesson(textbook, { topicId: item.topic_id }) : null;
  return (
    <section aria-labelledby="recommend-title" className="panel flex min-h-[176px] min-w-0 flex-col gap-3 rounded-xl p-5 md:p-6">
      <h2 id="recommend-title" className="m-0 flex items-center gap-2 text-[13px] font-medium text-ink-2">
        <span className={cn("flex size-6 items-center justify-center rounded-md", HUES.amber.tile)} aria-hidden>
          <Sparkles className="size-3.5" />
        </span>
        小灯推荐下一课
      </h2>
      {!data && !failed ? (
        <Skeleton className="h-16" />
      ) : item ? (
        <>
          <div className="flex min-w-0 flex-col gap-1">
            <span className="fs-20 line-clamp-2 font-bold text-ink">{item.title}</span>
            <p className="m-0 line-clamp-2 text-[13px] leading-[1.6] text-ink-2">{item.reason}</p>
          </div>
          <div className="mt-auto flex flex-wrap items-center gap-x-4 gap-y-2">
            <Link href={lessonHref(item.topic_id, { lessonId: hit?.lesson.id ?? null })} className="btn btn-lg no-underline">
              去学这一课
              <ArrowRight className="size-4" aria-hidden />
            </Link>
            {review && (
              <Link href={lessonHref(review.topic_id)} className="flex min-w-0 items-center gap-1.5 text-[13px] text-ok no-underline" title={review.reason}>
                <RotateCcw className="size-3.5 shrink-0" aria-hidden />
                <span className="truncate">该复习：{review.title}</span>
              </Link>
            )}
          </div>
        </>
      ) : (
        <p className="m-0 text-[14px] leading-[1.7] text-ink-2">学过一课、做过练习以后，小灯会按先修关系给你推荐下一课。</p>
      )}
    </section>
  );
}

// ---------------------------------------------------------------- 本册单元

function UnitsGrid({ textbook }: { textbook: Textbook | null }) {
  const map = useCourse((s) => s.map);
  const err = useCourse((s) => s.textbookError);
  const units = useMemo(
    () =>
      (textbook?.units ?? []).map((unit) => {
        const rows = unit.lessons.map((l) => lessonProgress(l, map));
        const mapped = rows.filter((r) => r.status !== "unmapped");
        const mastery = typeof unit.mastery === "number" ? unit.mastery : mapped.length ? mapped.reduce((n, r) => n + r.mastery, 0) / mapped.length : 0;
        return { unit, lessons: unit.lessons.length, mastered: mapped.filter((r) => r.status === "mastered").length, mastery };
      }),
    [textbook, map],
  );
  const name = textbook ? [textbook.short, shortVolume(textbook.volume), textbook.title].filter(Boolean).join(" ") : "";

  return (
    <section aria-labelledby="units-title" className="flex min-w-0 flex-col gap-3">
      <div className="flex flex-wrap items-baseline gap-2.5">
        <h2 id="units-title" className="fs-16 m-0 font-bold">
          本册单元
        </h2>
        {name && <span className="truncate text-[12px] text-ink-2">{name}</span>}
        <Link href="/course" className="ml-auto text-[13px] font-medium text-brand-deep no-underline">
          完整目录 ›
        </Link>
      </div>
      {!textbook ? (
        err ? (
          <EmptyNote className="panel">教材目录没加载出来，可以去“目录”页再试一次。</EmptyNote>
        ) : (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {Array.from({ length: 3 }, (_, i) => (
              <Skeleton key={i} className="h-[84px]" />
            ))}
          </div>
        )
      ) : units.length === 0 ? (
        <EmptyNote className="panel">这本教材还没有目录。</EmptyNote>
      ) : (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {units.map((u, i) => (
            <UnitCard key={u.unit.id} index={i} unit={u.unit} lessons={u.lessons} mastered={u.mastered} mastery={u.mastery} />
          ))}
        </div>
      )}
    </section>
  );
}

function UnitCard({ index, unit, lessons, mastered, mastery }: { index: number; unit: TextbookUnit; lessons: number; mastered: number; mastery: number }) {
  const hue = HUES[HUE_ORDER[index % HUE_ORDER.length]];
  const pct = Math.round(Math.max(0, Math.min(1, mastery)) * 100);
  return (
    <Link href={`/course?unit=${encodeURIComponent(unit.id)}`} className="panel card-hover flex min-w-0 items-center gap-3.5 rounded-xl p-3.5 no-underline hover:text-ink">
      <span className={cn("flex size-12 shrink-0 items-center justify-center rounded-lg font-mono text-[20px] font-bold", hue.tile)} aria-hidden>
        {index + 1}
      </span>
      <span className="flex min-w-0 flex-1 flex-col gap-1.5">
        <span className="truncate text-[15px] font-bold text-ink">{unit.title || unit.number || `第 ${index + 1} 单元`}</span>
        <span className="flex items-center gap-2.5">
          <span className="h-1.5 flex-1 overflow-hidden rounded-full bg-track" role="img" aria-label={`掌握度 ${pct}%`}>
            <span className={cn("block h-full rounded-full", hue.bar)} style={{ width: `${pct}%` }} />
          </span>
          <span className="shrink-0 font-mono text-[12px] text-ink-2">
            {mastered > 0 ? `${mastered} / ${lessons} 课` : `${lessons} 课`}
          </span>
        </span>
      </span>
    </Link>
  );
}
