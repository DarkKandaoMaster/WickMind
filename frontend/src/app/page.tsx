"use client";

// 首页（比赛版）：对话智能体是主角。
// 第一行：左约 2/3 "问小灯"（小灯 + 问候 + 两行大输入框 + 4 条示例句，提交 = 新建自由会话并把这句话带过去发出），
//         右约 1/3 "继续学习"大卡（最近上过的那一课：课名 + 进度环 + 下一步；没有记录就"从第一课开始"）。
// 第二行三卡：推荐下一课（/api/learner/recommend next[0]）/ 该复习了（review[0]）/ 成就（/api/learner/achievements）。
// 第三行：本册单元横向卡片（store/course loadTextbook，单元号大字 + 单元名 + 课数 + 进度环，点去 /course）。
// 推荐 / 成就接口拿不到（404 等）时各自退回引导文案，不影响别的卡。手机下全部纵向堆叠。
// 示例句、输入框提示来自课程包 profile（examples / composer_hint）；学段 · 教材名来自 /api/catalog。

import { useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowRight, ArrowUp, Award, Flame, Mic, RotateCcw, Sparkles, Star } from "lucide-react";
import { api, errorText, type Chapter, type LearnerAchievements, type LearnerMap, type LearnerRecommend, type Textbook, type TextbookUnit } from "@/lib/api";
import { EmptyNote, ErrorLine, Ring, Skeleton } from "@/components/ui-kit";
import { Mascot, type MascotState } from "@/components/mascot";
import { displayName } from "@/components/shell/account-menu";
import { lessonHref, recentTime } from "@/lib/lesson";
import { cn } from "@/lib/utils";
import { useAuth } from "@/store/auth";
import { shortVolume, stageOf, textbookOf, useCatalog } from "@/store/catalog";
import { MASTERED, findLesson, lessonProgress, mapTopic, useCourse } from "@/store/course";
import { learningKey, useLearning } from "@/store/learning";
import { useSessions } from "@/store/sessions";

function greet(d = new Date()) {
  const h = d.getHours();
  return h < 5 ? "晚上好" : h < 11 ? "早上好" : h < 13 ? "中午好" : h < 18 ? "下午好" : "晚上好";
}

function today(d = new Date()) {
  return `${d.getMonth() + 1} 月 ${d.getDate()} 日 周${"日一二三四五六"[d.getDay()]}`;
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

export default function Home() {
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
    <div className="flex flex-1 justify-center p-4 md:p-6">
      <main className="flex min-w-0 max-w-[1180px] flex-1 flex-col gap-5 md:gap-6">
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-[minmax(0,2fr)_minmax(300px,1fr)]">
          <AskLamp />
          <ContinueCard map={map} textbook={textbook} chapters={chapters} />
        </div>

        <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
          <RecommendCard data={recommend.data} failed={recommend.failed} textbook={textbook} />
          <ReviewCard data={recommend.data} failed={recommend.failed} />
          <AchievementCard data={achievements.data} failed={achievements.failed} />
        </div>

        <UnitsRow textbook={textbook} />
      </main>
    </div>
  );
}

// ---------------------------------------------------------------- 问小灯

function AskLamp() {
  const router = useRouter();
  const user = useAuth((s) => s.user);
  const profile = useLearning((s) => s.profile);
  const profileId = useLearning((s) => s.profileId);
  const stageId = useLearning((s) => s.stageId);
  const textbookId = useLearning((s) => s.textbookId);
  const catalog = useCatalog((s) => s.catalog);
  const [hello, setHello] = useState("你好");
  const [date, setDate] = useState("");
  const [text, setText] = useState("");
  const [focused, setFocused] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const noteTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    setHello(greet());
    setDate(today());
    return () => {
      if (noteTimer.current) clearTimeout(noteTimer.current);
    };
  }, []);

  const stage = stageOf(stageId, catalog);
  const tb = textbookOf(textbookId, catalog);
  const where = [tb?.short, tb ? shortVolume(tb.volume) : null, tb?.title].filter(Boolean).join(" ");
  const examples = (profile?.examples ?? []).slice(0, 4);
  const voice = !!profile && (profile.modalities.includes("voice") || !!profile.voice_first);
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

  const micHint = () => {
    setNote("语音提问在节页右栏：按住麦克风说话，松开就发出");
    if (noteTimer.current) clearTimeout(noteTimer.current);
    noteTimer.current = setTimeout(() => setNote(null), 3500);
  };

  return (
    <section aria-labelledby="ask-title" className="panel flex min-w-0 flex-col gap-5 p-5 md:p-7">
      <div className="flex items-center gap-4">
        <Mascot size={52} state={mood} />
        <div className="flex min-w-0 flex-col gap-1">
          <h1 id="ask-title" className="fs-20 md:fs-28 m-0 font-bold" suppressHydrationWarning>
            {hello}
            {name ? `，${name}` : ""}
          </h1>
          <p className="fs-14 m-0 text-ink-2">我是小灯。想学什么、哪里没听懂，直接问我；也可以让我做动画、出练习、写代码。</p>
        </div>
      </div>

      <form
        className="m-0 flex flex-col gap-2"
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
            "flex flex-col gap-2 rounded-lg border bg-panel px-4 pb-3 pt-3.5 transition-[border-color,box-shadow]",
            focused ? "border-ink shadow-[0_0_0_3px_var(--amber-soft)]" : "border-btn-line",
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
            className="fs-16 m-0 min-h-[76px] w-full resize-none sm:min-h-[56px] border-0 bg-transparent p-0 text-ink outline-none placeholder:text-ink-2 disabled:opacity-60"
          />
          <div className="flex items-center gap-2">
            <span className="hidden min-w-0 flex-1 truncate text-[12px] text-ink-2 sm:block" suppressHydrationWarning>
              {[date, stage?.name, where].filter(Boolean).join(" · ")}
            </span>
            <span className="flex-1 sm:hidden" />
            {voice && (
              <button type="button" className="btn size-9 rounded-full p-0" aria-label="语音提问" title="语音提问" onClick={micHint}>
                <Mic className="size-[18px]" aria-hidden />
              </button>
            )}
            <button
              type="submit"
              disabled={!text.trim() || busy || !profileId}
              className="btn btn-amber h-9 gap-1.5 rounded-full px-4"
              aria-label="发送"
            >
              {busy ? "正在打开…" : "发送"}
              {!busy && <ArrowUp className="size-4" aria-hidden />}
            </button>
          </div>
        </div>
        {note && (
          <p role="status" className="fade-in m-0 text-[12px] text-ink-2">
            {note}
          </p>
        )}
        {error && <ErrorLine>{error}</ErrorLine>}
      </form>

      {examples.length > 0 && (
        <div className="flex flex-col gap-2">
          <span className="text-[12px] text-ink-2">试试这样问</span>
          <div className="flex flex-wrap gap-2">
            {examples.map((ex) => (
              <button key={ex} type="button" className="prompt-pill" disabled={busy || !profileId} onClick={() => void ask(ex)}>
                <Sparkles className="size-3.5 shrink-0 text-amber" aria-hidden />
                {ex}
              </button>
            ))}
          </div>
        </div>
      )}
    </section>
  );
}

// ---------------------------------------------------------------- 继续学习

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
    return <Skeleton className="min-h-[260px]" />;
  }

  if (!recent?.topic) {
    return (
      <section aria-labelledby="continue-title" className="panel flex flex-col gap-4 p-5 md:p-6">
        <h2 id="continue-title" className="m-0 text-[14px] font-bold">
          继续学习
        </h2>
        <EmptyNote mascot="cheer" mascotSize={52} title="从第一课开始" className="flex-1 px-2 py-3">
          {first ? (
            <>
              {first.unit && <span className="block text-[12px]">{first.unit}</span>}
              <span className="font-medium text-ink">{first.title}</span>
            </>
          ) : (
            "课程目录加载好以后，这里会出现第一课。"
          )}
        </EmptyNote>
        {first && (
          <Link href={lessonHref(first.topicId, { lessonId: first.lessonId })} className="btn btn-ink btn-lg w-full no-underline hover:text-white">
            开始第一课
            <ArrowRight className="size-4" aria-hidden />
          </Link>
        )}
      </section>
    );
  }

  const topic = recent.topic;
  const m = mapTopic(map, topic.id);
  const mastery = m?.mastery ?? 0;
  const mastered = mastery >= MASTERED;
  const hit = findLesson(textbook, { topicId: topic.id });
  const title = hit ? `${hit.lesson.number} ${hit.lesson.title}`.trim() : `${topic.number} ${topic.title}`.trim();
  const sub = hit ? [hit.unit.number, hit.unit.title].filter(Boolean).join(" ") : topic.chapter_title;
  const showTopic = hit && hit.lesson.title !== topic.title;

  return (
    <section aria-labelledby="continue-title" className="panel flex flex-col gap-4 p-5 md:p-6">
      <div className="flex items-center gap-2">
        <h2 id="continue-title" className="m-0 text-[14px] font-bold">
          继续学习
        </h2>
        <span className="ml-auto font-mono text-[12px] text-ink-2">{recentTime(recent.at)}</span>
      </div>
      <div className="flex flex-1 items-center gap-4">
        <Ring value={mastery} size={92} stroke={7} label={`掌握度 ${Math.round(mastery * 100)}%`}>
          <span className="fs-20 font-mono font-bold text-ink">{Math.round(mastery * 100)}</span>
          <span className="mt-0.5 text-[11px] text-ink-2">掌握度 %</span>
        </Ring>
        <div className="flex min-w-0 flex-1 flex-col gap-1">
          {sub && <span className="truncate text-[12px] text-ink-2">{sub}</span>}
          <span className="fs-20 line-clamp-2 font-bold text-ink">{title}</span>
          {showTopic && <span className="truncate text-[12px] text-ink-2">知识点：{topic.title}</span>}
          <span className="truncate text-[12px] text-ink-2">
            上次：{recent.label}
            {recent.detail ? ` · ${recent.detail}` : ""}
          </span>
        </div>
      </div>
      <Link
        href={lessonHref(topic.id, { lessonId: hit?.lesson.id ?? null })}
        className="btn btn-ink btn-lg w-full no-underline hover:text-white"
      >
        {mastered ? "再巩固一下" : "继续上课"}
        <ArrowRight className="size-4" aria-hidden />
      </Link>
    </section>
  );
}

// ---------------------------------------------------------------- 推荐 / 复习 / 成就

function MiniCard({ title, icon, children, footer }: { title: string; icon: React.ReactNode; children: React.ReactNode; footer?: React.ReactNode }) {
  return (
    <section aria-label={title} className="panel flex min-w-0 flex-col gap-3 p-4 md:p-5">
      <div className="flex items-center gap-2 text-[14px] font-bold">
        <span className="flex size-7 items-center justify-center rounded-md bg-amber-soft text-amber-deep" aria-hidden>
          {icon}
        </span>
        {title}
      </div>
      <div className="flex min-w-0 flex-1 flex-col gap-1.5">{children}</div>
      {footer}
    </section>
  );
}

function RecommendCard({ data, failed, textbook }: { data: LearnerRecommend | null; failed: boolean; textbook: Textbook | null }) {
  const item = data?.next[0] ?? null;
  const hit = item ? findLesson(textbook, { topicId: item.topic_id }) : null;
  return (
    <MiniCard
      title="推荐下一课"
      icon={<Sparkles className="size-4" />}
      footer={
        item && (
          <Link href={lessonHref(item.topic_id, { lessonId: hit?.lesson.id ?? null })} className="btn btn-sm self-start no-underline">
            去学这一课
            <ArrowRight className="size-3.5" aria-hidden />
          </Link>
        )
      }
    >
      {!data && !failed ? (
        <Skeleton className="h-14" />
      ) : item ? (
        <>
          <span className="fs-16 font-bold text-ink">{item.title}</span>
          {hit && <span className="truncate text-[12px] text-ink-2">教材 {`${hit.lesson.number} ${hit.lesson.title}`.trim()}</span>}
          <p className="m-0 line-clamp-2 text-[13px] leading-[1.6] text-ink-2">{item.reason}</p>
        </>
      ) : (
        <p className="m-0 text-[13px] leading-[1.6] text-ink-2">学过一课、做过练习以后，小灯会按先修关系推荐下一课。</p>
      )}
    </MiniCard>
  );
}

function ReviewCard({ data, failed }: { data: LearnerRecommend | null; failed: boolean }) {
  const item = data?.review[0] ?? null;
  return (
    <MiniCard
      title="该复习了"
      icon={<RotateCcw className="size-4" />}
      footer={
        item && (
          <Link href={lessonHref(item.topic_id)} className="btn btn-sm self-start no-underline">
            去复习
            <ArrowRight className="size-3.5" aria-hidden />
          </Link>
        )
      }
    >
      {!data && !failed ? (
        <Skeleton className="h-14" />
      ) : item ? (
        <>
          <span className="fs-16 font-bold text-ink">{item.title}</span>
          <p className="m-0 line-clamp-2 text-[13px] leading-[1.6] text-ink-2">{item.reason}</p>
        </>
      ) : (
        <>
          <span className="fs-16 font-bold text-ink-2">暂时没有</span>
          <p className="m-0 text-[13px] leading-[1.6] text-ink-2">学过的知识点都还记得牢，需要复习时小灯会提醒你。</p>
        </>
      )}
    </MiniCard>
  );
}

function AchievementCard({ data, failed }: { data: LearnerAchievements | null; failed: boolean }) {
  const badge = data?.recent_badge ?? data?.badges.find((b) => b.earned_at) ?? null;
  return (
    <MiniCard
      title="成就"
      icon={<Award className="size-4" />}
      footer={
        <Link href="/progress#badges" className="self-start text-[13px] text-ink-2 no-underline">
          全部徽章在“我的进度” ›
        </Link>
      }
    >
      {!data && !failed ? (
        <Skeleton className="h-14" />
      ) : !data ? (
        <p className="m-0 text-[13px] leading-[1.6] text-ink-2">做完第一次练习，这里会记下你的星星、连续学习天数和徽章。</p>
      ) : (
        <>
          <div className="grid grid-cols-3 gap-2">
            <MiniStat icon={<Flame className="size-3.5" />} value={data.streak_days} label="连续天数" />
            <MiniStat icon={<Star className="size-3.5 fill-amber text-amber" />} value={data.stars_total} label="累计星星" />
            <MiniStat value={data.quizzes_done} label="练习次数" />
          </div>
          {badge ? (
            <span className="chip chip-amber mt-1 self-start">
              <Award className="size-3.5" aria-hidden />
              {data.recent_badge ? "新徽章：" : "最近徽章："}
              {badge.title}
            </span>
          ) : (
            <span className="mt-1 text-[12px] text-ink-2">还没有徽章，做完一次练习就能拿到第一枚。</span>
          )}
        </>
      )}
    </MiniCard>
  );
}

function MiniStat({ value, label, icon }: { value: number; label: string; icon?: React.ReactNode }) {
  return (
    <div className="flex min-w-0 flex-col gap-0.5 rounded-md bg-bg px-2.5 py-2">
      <span className="flex items-center gap-1 font-mono text-[20px] font-bold leading-tight text-ink">
        {value}
        {icon && (
          <span className="text-ink-2" aria-hidden>
            {icon}
          </span>
        )}
      </span>
      <span className="truncate text-[12px] text-ink-2">{label}</span>
    </div>
  );
}

// ---------------------------------------------------------------- 本册单元

function UnitsRow({ textbook }: { textbook: Textbook | null }) {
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
        <Link href="/course" className="ml-auto text-[13px] font-medium no-underline">
          查看完整目录 ›
        </Link>
      </div>
      {!textbook ? (
        err ? (
          <EmptyNote className="panel">教材目录没加载出来，可以去“目录”页再试一次。</EmptyNote>
        ) : (
          <div className="flex gap-3 overflow-hidden">
            {Array.from({ length: 4 }, (_, i) => (
              <Skeleton key={i} className="h-[148px] w-[224px] shrink-0" />
            ))}
          </div>
        )
      ) : units.length === 0 ? (
        <EmptyNote className="panel">这本教材还没有目录。</EmptyNote>
      ) : (
        <div className="-mx-4 flex snap-x gap-3 overflow-x-auto px-4 pb-2 md:-mx-1 md:px-1">
          {units.map((u, i) => (
            <UnitCard key={u.unit.id} index={i} unit={u.unit} lessons={u.lessons} mastered={u.mastered} mastery={u.mastery} />
          ))}
        </div>
      )}
    </section>
  );
}

function UnitCard({ index, unit, lessons, mastered, mastery }: { index: number; unit: TextbookUnit; lessons: number; mastered: number; mastery: number }) {
  return (
    <Link
      href={`/course?unit=${encodeURIComponent(unit.id)}`}
      className="panel card-hover flex w-[224px] shrink-0 snap-start flex-col gap-2 p-4 no-underline hover:text-ink"
    >
      <div className="flex items-start gap-2">
        <span className="fs-20 min-w-0 flex-1 truncate font-bold text-ink">{unit.number || `第 ${index + 1} 单元`}</span>
        <Ring value={mastery} size={40} stroke={4} />
      </div>
      <span className="line-clamp-2 min-h-[44px] text-[14px] font-medium leading-[1.55] text-ink">{unit.title}</span>
      <span className="mt-auto font-mono text-[12px] text-ink-2">
        {lessons} 课{mastered > 0 ? ` · 学完 ${mastered}` : ""}
      </span>
    </Link>
  );
}
