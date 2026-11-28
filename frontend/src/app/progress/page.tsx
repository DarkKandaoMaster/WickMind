"use client";

// 我的进度（比赛版）：页头"我的进度" + "导出学习报告（PDF）"（→ /report）
// → 4 张数据卡：已掌握知识点、近 30 天练习正确率、累计星星、连续学习天数
// → 三卡：掌握度分布环形图（已掌握琥珀 / 学习中墨色 / 未开始浅灰）、近 30 天学习日历热力（5 档墨色深浅）、兴趣偏好
// → 徽章墙（已得实心、未得描边灰 + 条件）| 知识图谱入口 + 小灯的话
// → 各章掌握度（章卡 + 节表）；一条学习记录都没有时换成引导卡。
// 数据：store/course（syllabus + learner map）、GET /api/learner/report?days=30（totals / interests / calendar）、
// /api/learner/achievements、/api/learner/graph。各接口拿不到时只影响自己那张卡。

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowRight, Award, CalendarDays, Flame, Network, Star, Target } from "lucide-react";
import { api, type LearnerAchievements, type LearnerGraph, type LearnerReport } from "@/lib/api";
import {
  CheckMark,
  EmptyNote,
  HEAT_LEVELS,
  HeatCalendar,
  LampCard,
  PageHead,
  ProgressBar,
  Skeleton,
  StatCard,
  calendarDays,
  interestCount,
  interestText,
  type ReportExtras,
} from "@/components/ui-kit";
import { openLesson } from "@/lib/lesson";
import { cn } from "@/lib/utils";
import { stageOf, useCatalog } from "@/store/catalog";
import { MASTERED, chapterNo, mapTopic, useCourse } from "@/store/course";
import { learningKey, useLearning } from "@/store/learning";
import { useGameStyle } from "@/components/game/stage";
import { AchievementWall } from "@/components/game/achievement-wall";

function md(iso: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return `${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

/** 按当前学习上下文拉一份学习数据；上下文变了重拉；失败记 failed */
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

type Report30 = LearnerReport & ReportExtras;

const loadReport = () => api.getReport(undefined, 30) as Promise<Report30>;
const loadAchievements = () => api.achievements();
const loadGraph = () => api.graph();

/** 游戏版：K12 学段（profile.scene_style 有值）换成"成就墙"（components/game/achievement-wall.tsx）；大学照旧 */
export default function ProgressPage() {
  const gameStyle = useGameStyle();
  return gameStyle ? <AchievementWall gameStyle={gameStyle} /> : <ClassicProgressPage />;
}

function ClassicProgressPage() {
  const router = useRouter();
  const profileId = useLearning((s) => s.profileId);
  const stageId = useLearning((s) => s.stageId);
  const catalog = useCatalog((s) => s.catalog);
  const map = useCourse((s) => s.map);
  const load = useCourse((s) => s.load);
  const loadMap = useCourse((s) => s.loadMap);
  const report = useLearnerData<Report30>(loadReport);
  const ach = useLearnerData<LearnerAchievements>(loadAchievements);
  const graph = useLearnerData<LearnerGraph>(loadGraph);

  useEffect(() => {
    void load();
    void loadMap(true);
  }, [load, loadMap]);

  const suggestion = map?.suggestions[0] ?? null;
  const stage = stageOf(stageId, catalog);
  const t = report.data?.totals;
  const empty = !!map && map.recent.length === 0 && map.totals.mastered === 0 && map.totals.learning === 0;

  return (
    <div className="flex flex-1 justify-center p-4 md:p-6">
      <div className="flex min-w-0 max-w-[1180px] flex-1 flex-col gap-5">
        <PageHead
          title="我的进度"
          sub={[stage?.name, map?.course_title].filter(Boolean).join(" · ") || undefined}
          actions={
            <Link href="/report" className="btn no-underline">
              导出学习报告（PDF）
            </Link>
          }
        />

        <section aria-label="数据概览" className="grid grid-cols-2 gap-3 md:gap-4 lg:grid-cols-4">
          {map ? (
            <StatCard
              label="已掌握知识点"
              icon={<Target className="size-4" />}
              value={map.totals.mastered}
              unit={`/ ${map.totals.topics} 个`}
              note={map.totals.learning ? `另有 ${map.totals.learning} 个正在学` : "掌握度到 60% 算掌握"}
            />
          ) : (
            <Skeleton className="h-[108px]" />
          )}
          {t ? (
            <StatCard
              label="练习正确率 · 近 30 天"
              icon={<CheckMark size={16} />}
              value={t.total ? Math.round((t.correct / t.total) * 100) : "—"}
              unit={t.total ? "%" : undefined}
              note={t.total ? `答对 ${t.correct} / ${t.total} 题` : "还没有做练习"}
            />
          ) : report.failed ? (
            <StatCard label="练习正确率 · 近 30 天" value="—" note="暂时拿不到数据" />
          ) : (
            <Skeleton className="h-[108px]" />
          )}
          {ach.data ? (
            <StatCard
              label="累计星星"
              icon={<Star className="size-4 fill-amber text-amber" />}
              value={ach.data.stars_total}
              unit="颗"
              note={ach.data.quizzes_done ? `做过 ${ach.data.quizzes_done} 次练习` : "每次练习按表现得 1～3 颗"}
            />
          ) : ach.failed ? (
            <StatCard label="累计星星" value="—" note="暂时拿不到数据" />
          ) : (
            <Skeleton className="h-[108px]" />
          )}
          {ach.data ? (
            <StatCard
              label="连续学习"
              icon={<Flame className="size-4" />}
              value={ach.data.streak_days}
              unit="天"
              note={t ? `近 30 天约 ${t.minutes_estimate} 分钟` : ach.data.streak_days ? "明天也来学一点" : "今天学一点就开始计数"}
            />
          ) : ach.failed ? (
            <StatCard label="连续学习" value="—" note="暂时拿不到数据" />
          ) : (
            <Skeleton className="h-[108px]" />
          )}
        </section>

        <div className="grid gap-4 lg:grid-cols-3">
          <MasteryDonut totals={map?.totals ?? null} />
          <CalendarCard report={report.data} failed={report.failed} />
          <InterestCard report={report.data} graph={graph.data} failed={report.failed && graph.failed} />
        </div>

        <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,2fr)_minmax(280px,1fr)]">
          <BadgeWall data={ach.data} failed={ach.failed} />
          <div className="flex flex-col gap-4">
            <GraphEntry graph={graph.data} />
            {suggestion && (
              <LampCard
                title="小灯的话"
                actions={
                  <button
                    type="button"
                    className="btn btn-amber btn-sm"
                    onClick={() => void openLesson(router, { profileId, topicId: suggestion.topic.id })}
                  >
                    去学 {suggestion.topic.number || suggestion.topic.title}
                  </button>
                }
              >
                <p className="m-0">
                  {suggestion.title}
                  {suggestion.detail ? `：${suggestion.detail}` : ""}
                </p>
              </LampCard>
            )}
          </div>
        </div>

        {empty ? (
          <section aria-label="各章掌握度" className="panel">
            <EmptyNote
              mascot="idle"
              title="还没有学习记录"
              actions={
                <>
                  <Link href="/course" className="btn btn-ink no-underline hover:text-white">
                    去目录选一课
                  </Link>
                  <Link href="/" className="btn no-underline">
                    先问问小灯
                  </Link>
                </>
              }
            >
              上一节课、做一次练习，这里就会按章列出每个知识点的掌握度。
            </EmptyNote>
          </section>
        ) : (
          <ChapterTable />
        )}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- 掌握度分布

function MasteryDonut({ totals }: { totals: { topics: number; mastered: number; learning: number } | null }) {
  if (!totals) return <Skeleton className="h-[248px]" />;
  const total = Math.max(0, totals.topics);
  const mastered = Math.min(totals.mastered, total);
  const learning = Math.min(totals.learning, total - mastered);
  const rest = Math.max(0, total - mastered - learning);
  const segs = [
    { label: "已掌握", value: mastered, color: "var(--amber)" },
    { label: "学习中", value: learning, color: "var(--ink)" },
    { label: "未开始", value: rest, color: "var(--track)" },
  ];
  const size = 148;
  const stroke = 18;
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  let acc = 0;

  return (
    <section aria-labelledby="donut-title" className="panel flex flex-col gap-4 p-4 md:p-5">
      <h2 id="donut-title" className="m-0 text-[14px] font-bold">
        掌握度分布
      </h2>
      <div className="flex flex-1 flex-wrap items-center justify-center gap-6">
        <span className="relative inline-flex" style={{ width: size, height: size }}>
          <svg
            width={size}
            height={size}
            viewBox={`0 0 ${size} ${size}`}
            className="-rotate-90"
            role="img"
            aria-label={`共 ${total} 个知识点：已掌握 ${mastered}，学习中 ${learning}，未开始 ${rest}`}
          >
            <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="var(--track)" strokeWidth={stroke} />
            {total > 0 &&
              segs.slice(0, 2).map((s) => {
                const len = (s.value / total) * c;
                const el =
                  len > 0 ? (
                    <circle
                      key={s.label}
                      cx={size / 2}
                      cy={size / 2}
                      r={r}
                      fill="none"
                      stroke={s.color}
                      strokeWidth={stroke}
                      strokeDasharray={`${len} ${c - len}`}
                      strokeDashoffset={-acc}
                      className="transition-[stroke-dasharray] duration-500"
                    />
                  ) : null;
                acc += len;
                return el;
              })}
          </svg>
          <span className="absolute inset-0 flex flex-col items-center justify-center" aria-hidden>
            <span className="fs-28 font-mono font-bold text-ink">{mastered}</span>
            <span className="text-[12px] text-ink-2">/ {total} 已掌握</span>
          </span>
        </span>
        <ul className="m-0 flex list-none flex-col gap-2.5 p-0 text-[13px]">
          {segs.map((s) => (
            <li key={s.label} className="flex items-center gap-2.5">
              <span className="size-3 shrink-0 rounded-[3px]" style={{ background: s.color }} aria-hidden />
              <span className="w-12 text-ink">{s.label}</span>
              <span className="w-8 text-right font-mono font-medium text-ink">{s.value}</span>
              <span className="w-10 text-right font-mono text-[12px] text-ink-2">{total ? Math.round((s.value / total) * 100) : 0}%</span>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}

// ---------------------------------------------------------------- 学习日历

function CalendarCard({ report, failed }: { report: Report30 | null; failed: boolean }) {
  const days = calendarDays(report);
  const active = days.filter((d) => d.count > 0).length;
  return (
    <section aria-labelledby="cal-title" className="panel flex flex-col gap-4 p-4 md:p-5">
      <div className="flex items-center gap-2">
        <h2 id="cal-title" className="m-0 text-[14px] font-bold">
          近 30 天学习日历
        </h2>
        <CalendarDays className="ml-auto size-4 text-ink-2" aria-hidden />
      </div>
      {!report ? (
        failed ? (
          <EmptyNote>学习日历暂时拿不到。</EmptyNote>
        ) : (
          <Skeleton className="h-[170px]" />
        )
      ) : (
        <>
          <div className="flex flex-1 items-center justify-center overflow-x-auto">
            <HeatCalendar days={days} />
          </div>
          <div className="flex flex-wrap items-center gap-3 text-[12px] text-ink-2">
            <span>
              学了 <span className="font-mono font-medium text-ink">{active}</span> 天
            </span>
            <span className="ml-auto flex items-center gap-1" aria-hidden>
              少
              {HEAT_LEVELS.map((bg, i) => (
                <span key={i} className="size-3 rounded-[2px]" style={{ background: bg }} />
              ))}
              多
            </span>
          </div>
        </>
      )}
    </section>
  );
}

// ---------------------------------------------------------------- 兴趣偏好

function InterestCard({ report, graph, failed }: { report: Report30 | null; graph: LearnerGraph | null; failed: boolean }) {
  const src = (report?.interests ?? (graph?.interests as ReportExtras["interests"]) ?? null) as ReportExtras["interests"];
  const topics = (src?.topics ?? []).filter((x) => interestText(x)).slice(0, 4);
  const modes = (src?.modalities ?? []).filter((x) => interestText(x)).slice(0, 3);
  const loading = !report && !graph && !failed;
  return (
    <section aria-labelledby="interest-title" className="panel flex flex-col gap-4 p-4 md:p-5">
      <h2 id="interest-title" className="m-0 text-[14px] font-bold">
        兴趣偏好
      </h2>
      {loading ? (
        <Skeleton className="h-[170px]" />
      ) : topics.length === 0 && modes.length === 0 ? (
        <EmptyNote mascot="listening" mascotSize={44} className="flex-1 py-3">
          多问小灯几个问题、点名想要的学习方式（“做个动画”“考考我”），这里会记下你最感兴趣的方向。
        </EmptyNote>
      ) : (
        <div className="flex flex-col gap-4">
          <div className="flex flex-col gap-2">
            <span className="text-[12px] text-ink-2">最常问的方向</span>
            {topics.length ? (
              <ol className="m-0 flex list-none flex-col gap-1.5 p-0">
                {topics.map((x, i) => {
                  const n = interestCount(x);
                  return (
                    <li key={i} className="flex items-center gap-2.5 text-[14px]">
                      <span className={cn("w-4 font-mono text-[12px]", i === 0 ? "font-bold text-amber-deep" : "text-ink-2")}>{i + 1}</span>
                      <span className="min-w-0 flex-1 truncate font-medium">{interestText(x)}</span>
                      {n !== null && <span className="font-mono text-[12px] text-ink-2">{n} 次</span>}
                    </li>
                  );
                })}
              </ol>
            ) : (
              <span className="text-[13px] text-ink-2">还没有</span>
            )}
          </div>
          <div className="flex flex-col gap-2 border-t border-line-soft pt-3">
            <span className="text-[12px] text-ink-2">最喜欢的学习方式</span>
            {modes.length ? (
              <div className="flex flex-wrap gap-1.5">
                {modes.map((x, i) => (
                  <span key={i} className={cn("chip", i === 0 && "chip-amber")}>
                    {interestText(x)}
                    {interestCount(x) !== null && <span className="font-mono opacity-80">×{interestCount(x)}</span>}
                  </span>
                ))}
              </div>
            ) : (
              <span className="text-[13px] text-ink-2">还没有</span>
            )}
          </div>
        </div>
      )}
    </section>
  );
}

// ---------------------------------------------------------------- 徽章墙

function BadgeWall({ data, failed }: { data: LearnerAchievements | null; failed: boolean }) {
  const badges = data?.badges ?? [];
  const earned = badges.filter((b) => b.earned_at || (b as { earned?: boolean }).earned).length;
  return (
    <section id="badges" aria-labelledby="badges-title" className="panel flex scroll-mt-20 flex-col gap-4 p-4 md:p-5">
      <div className="flex items-center gap-2.5">
        <h2 id="badges-title" className="m-0 text-[14px] font-bold">
          徽章
        </h2>
        {data && (
          <span className="font-mono text-[12px] text-ink-2">
            已得 {earned} / {badges.length}
          </span>
        )}
      </div>
      {!data ? (
        failed ? (
          <EmptyNote>徽章暂时拿不到。</EmptyNote>
        ) : (
          <Skeleton className="h-[180px]" />
        )
      ) : badges.length === 0 ? (
        <EmptyNote>还没有可以获得的徽章。</EmptyNote>
      ) : (
        <ul className="m-0 grid list-none gap-3 p-0 [grid-template-columns:repeat(auto-fill,minmax(min(150px,100%),1fr))]">
          {badges.map((b) => {
            const on = !!(b.earned_at || (b as { earned?: boolean }).earned);
            return (
              <li
                key={b.id}
                className={cn(
                  "flex flex-col items-center gap-2 rounded-lg border px-3 py-4 text-center",
                  on ? "border-line bg-panel" : "border-dashed border-btn-line bg-bg",
                )}
              >
                <span
                  className={cn(
                    "flex size-12 items-center justify-center rounded-full",
                    on ? "bg-ink text-amber" : "border-[1.5px] border-btn-line bg-panel text-btn-line",
                  )}
                  aria-hidden
                >
                  <Award className="size-6" strokeWidth={on ? 2 : 1.6} />
                </span>
                <span className={cn("text-[14px] font-bold", on ? "text-ink" : "text-ink-2")}>{b.title}</span>
                <span className="text-[12px] leading-[1.5] text-ink-2">{on && b.earned_at ? `${md(b.earned_at)} 获得` : b.desc}</span>
                {!on && <span className="sr-only">未获得</span>}
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}

// ---------------------------------------------------------------- 知识图谱入口

function GraphEntry({ graph }: { graph: LearnerGraph | null }) {
  return (
    <Link href="/graph" className="panel card-hover flex flex-col gap-3 p-4 no-underline hover:text-ink md:p-5">
      <div className="flex items-center gap-2">
        <span className="text-[14px] font-bold">知识图谱</span>
        <Network className="ml-auto size-4 text-ink-2" aria-hidden />
      </div>
      <GraphThumb />
      <p className="m-0 text-[13px] leading-[1.6] text-ink-2">看清知识点之间的先修关系，按小灯推荐的路径一步步学。</p>
      <span className="flex items-center gap-1 text-[13px] font-medium text-ink">
        {graph ? `${graph.nodes.length} 个知识点 · 推荐路径 ${graph.path.length} 步` : "打开知识图谱"}
        <ArrowRight className="ml-auto size-4" aria-hidden />
      </span>
    </Link>
  );
}

/** 入口卡上的示意小图（装饰）：三层结点 + 一条琥珀推荐路径 */
function GraphThumb() {
  const nodes = [
    [20, 40, 1],
    [20, 84, 0.3],
    [104, 24, 1],
    [104, 62, 0.5],
    [104, 100, 0],
    [188, 44, 0.2],
    [188, 88, 0],
    [252, 64, 0],
  ] as const;
  const edges = [
    [0, 2],
    [0, 3],
    [1, 3],
    [1, 4],
    [2, 5],
    [3, 5],
    [3, 6],
    [4, 6],
    [5, 7],
    [6, 7],
  ];
  const path = new Set(["0-3", "3-5", "5-7"]);
  return (
    <svg viewBox="0 0 272 124" className="h-auto w-full rounded-md bg-bg" aria-hidden>
      {edges.map(([a, b]) => {
        const on = path.has(`${a}-${b}`);
        return (
          <line
            key={`${a}-${b}`}
            x1={nodes[a][0]}
            y1={nodes[a][1]}
            x2={nodes[b][0]}
            y2={nodes[b][1]}
            stroke={on ? "var(--amber)" : "var(--btn-line)"}
            strokeWidth={on ? 3 : 1.4}
            strokeLinecap="round"
          />
        );
      })}
      {nodes.map(([x, y, m], i) => (
        <g key={i}>
          <circle cx={x} cy={y} r={9} fill="var(--panel)" stroke="var(--ink)" strokeWidth={1.6} />
          {m > 0 && <circle cx={x} cy={y} r={9 * Math.sqrt(m) - 1} fill="var(--amber)" />}
        </g>
      ))}
    </svg>
  );
}

// ---------------------------------------------------------------- 各章掌握度

function ChapterTable() {
  const chapters = useCourse((s) => s.chapters);
  const map = useCourse((s) => s.map);
  const [picked, setPicked] = useState<string | null>(null);

  const stats = useMemo(
    () =>
      (chapters ?? []).map((ch, i) => {
        const learned = ch.topics.filter((t) => (mapTopic(map, t.id)?.mastery ?? 0) >= MASTERED).length;
        const touched = ch.topics.some((t) => (mapTopic(map, t.id)?.attempts ?? 0) > 0);
        return { ch, no: chapterNo(ch, i), learned, touched, total: ch.topics.length };
      }),
    [chapters, map],
  );
  // 当前章：最近学过、还没学完的章 → 第一章没学完的
  const currentId = useMemo(() => {
    const recentTopic = map?.recent.find((r) => r.topic)?.topic?.id;
    const byRecent = stats.find((s) => recentTopic && s.ch.topics.some((t) => t.id === recentTopic));
    if (byRecent && byRecent.learned < byRecent.total) return byRecent.ch.id;
    return (stats.find((s) => s.touched && s.learned < s.total) ?? stats.find((s) => s.learned < s.total) ?? stats[0])?.ch.id ?? null;
  }, [stats, map]);
  const selId = picked ?? currentId;
  const sel = stats.find((s) => s.ch.id === selId) ?? null;

  return (
    <section aria-labelledby="chapters-title" className="flex flex-col gap-3">
      <h2 id="chapters-title" className="fs-16 m-0 font-bold">
        各章掌握度
      </h2>
      {!chapters ? (
        <Skeleton className="h-24" />
      ) : (
        <div className="grid gap-3 [grid-template-columns:repeat(auto-fit,minmax(min(160px,100%),1fr))]">
          {stats.map((s) => {
            const on = s.ch.id === selId;
            return (
              <button
                key={s.ch.id}
                type="button"
                aria-current={on ? "true" : undefined}
                onClick={() => setPicked(s.ch.id)}
                className={cn(
                  "card-hover flex cursor-pointer flex-col gap-2 rounded-lg border bg-panel px-4 py-3.5 text-left font-[inherit]",
                  on ? "border-ink" : "border-line",
                )}
              >
                <span className="font-mono text-[12px] text-ink-2">
                  第 {s.no} 章{s.ch.id === currentId ? " · 进行中" : ""}
                </span>
                <span className={cn("text-[14px] text-ink", on ? "font-bold" : "font-medium")}>{s.ch.title}</span>
                <span className="flex w-full items-center gap-2.5">
                  <ProgressBar value={s.total ? s.learned / s.total : 0} />
                  <span className="font-mono text-[12px] text-ink">
                    {s.learned}/{s.total}
                  </span>
                </span>
              </button>
            );
          })}
        </div>
      )}

      <section className="panel overflow-hidden">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-line-soft px-4 py-3.5">
          <h3 className="m-0 text-[14px] font-bold">{sel ? `第 ${sel.no} 章 ${sel.ch.title}` : "各知识点"}</h3>
          <span className="text-[12px] text-ink-2">掌握度到 60% 算掌握 · 次数 = 练习 / 演示 / 编程记过几次</span>
        </div>
        {!sel ? (
          <Skeleton className="m-4 h-60" />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[520px] border-collapse text-[14px]">
              <thead>
                <tr className="text-left text-[12px] text-ink-2">
                  <th className="w-[64px] px-4 py-2.5 font-normal">编号</th>
                  <th className="px-2 py-2.5 font-normal">知识点</th>
                  <th className="w-[180px] px-2 py-2.5 font-normal">掌握度</th>
                  <th className="w-[56px] px-2 py-2.5 font-normal">次数</th>
                  <th className="w-[72px] px-4 py-2.5 text-right font-normal">最近</th>
                </tr>
              </thead>
              <tbody>
                {sel.ch.topics.map((tp) => {
                  const m = mapTopic(map, tp.id);
                  const started = !!m && m.attempts > 0;
                  return (
                    <tr key={tp.id} className="border-t border-line-soft">
                      <td className="px-4 py-[11px] font-mono text-ink-2">{tp.number}</td>
                      <td className="px-2 py-[11px]">
                        <Link href={`/course/${tp.id}`} className="font-medium no-underline">
                          {tp.title}
                        </Link>
                        {tp.optional && <span className="ml-1.5 text-[12px] text-ink-2">选学</span>}
                      </td>
                      <td className="px-2 py-[11px]">
                        {started ? (
                          <span className="flex items-center gap-2.5">
                            <ProgressBar value={m!.mastery} />
                            <span className="w-11 text-right font-mono text-[12px]">{Math.round(m!.mastery * 100)}%</span>
                            {m!.mastery >= MASTERED && <CheckMark label="已掌握" />}
                          </span>
                        ) : (
                          <span className="text-[13px] text-ink-2">未开始</span>
                        )}
                      </td>
                      <td className="px-2 py-[11px] font-mono text-[13px]">{started ? m!.attempts : "—"}</td>
                      <td className="px-4 py-[11px] text-right font-mono text-[12px] text-ink-2">{md(m?.last_seen_at ?? null)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </section>
  );
}
