"use client";

// 一页学习报告（/report?days=）：A4 纵向纸面（自己留档或分享）。
// 游戏版：K12 学段（profile.scene_style 有值）换成游戏风"学习报告卡"（components/game/report-card.tsx，外壳整屏接管）；
// 下面的方格纸纸面是大学（隐藏学段的老账号）用的，原样保留。
// 屏幕上 = 桌面底 + 居中一张 210mm 宽的白纸（内边距 14mm，和打印时的 @page 边距一致，所见即所印）；
// 顶部工具条（7·30 天 / 导出 PDF）不打印。导出 PDF = window.print()，打印样式见文件末尾 PRINT_CSS。
// 数据来自 GET /api/learner/report（后端纯规则生成文案，不调模型；比赛版多了 interests 兴趣偏好）
// 与 GET /api/learner/achievements（徽章，累计；拿不到时那一小节写"暂无"）。

import { Suspense, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Award, Check, ChevronLeft, Printer } from "lucide-react";
import { api, errorText, type LearnerAchievements, type LearnerReport, type ReportTopic } from "@/lib/api";
import { interestCount, interestText, type InterestItem, type ReportExtras } from "@/components/ui-kit";
import { Mascot } from "@/components/mascot";
import { useLearning } from "@/store/learning";
import { cn } from "@/lib/utils";
import { useGameStyle } from "@/components/game/stage";
import { GameReport, REPORT_DAYS } from "@/components/game/report-card";

const MASTERED = 0.6; // 与后端 learner.service.MASTERED 一致
const MAX_ROWS = 8; // 知识点表最多几行（保证一页；比赛版多了兴趣与徽章两小节）
const DAY_OPTIONS = [7, 30] as const;

export default function ReportPage() {
  return (
    <Suspense fallback={null}>
      <ReportSwitch />
    </Suspense>
  );
}

/** K12（profile.scene_style 有值）= 游戏风报告卡；大学 = 原来的 A4 纸面 */
function ReportSwitch() {
  const gameStyle = useGameStyle();
  const router = useRouter();
  const params = useSearchParams();
  if (!gameStyle) return <ReportView />;
  const d = Number(params.get("days"));
  const days = (REPORT_DAYS as readonly number[]).includes(d) ? d : 7;
  return <GameReport gameStyle={gameStyle} days={days} onDays={(n) => router.replace(`/report?days=${n}`)} />;
}

function ReportView() {
  const router = useRouter();
  const params = useSearchParams();
  const pack = useLearning((s) => s.pack);
  const currentId = useLearning((s) => s.profileId);
  const [data, setData] = useState<(LearnerReport & ReportExtras) | null>(null);
  const [ach, setAch] = useState<LearnerAchievements | null>(null);
  const [error, setError] = useState<string | null>(null);

  const days = DAY_OPTIONS.includes(Number(params.get("days")) as 7 | 30) ? Number(params.get("days")) : 7;
  const view = pack?.profiles.find((p) => p.id === currentId) ?? null;
  const viewId = view?.id ?? null;

  useEffect(() => {
    if (!viewId) return;
    let alive = true;
    setData(null);
    setError(null);
    api
      .getReport(viewId, days)
      .then((r) => alive && setData(r))
      .catch((e) => alive && setError(errorText(e)));
    return () => {
      alive = false;
    };
  }, [viewId, days]);

  useEffect(() => {
    if (!viewId) return;
    let alive = true;
    api
      .achievements({ profileId: viewId })
      .then((r) => alive && setAch(r))
      .catch(() => alive && setAch(null));
    return () => {
      alive = false;
    };
  }, [viewId]);

  // 打印成 PDF 时浏览器用 document.title 当默认文件名
  useEffect(() => {
    if (!data) return;
    const prev = document.title;
    document.title = `学习报告-${data.student}-${data.range.to}`;
    return () => {
      document.title = prev;
    };
  }, [data]);

  const go = (d: number) => router.replace(`/report?days=${d}`);

  return (
    <main className="report-root flex min-h-0 flex-1 flex-col overflow-y-auto bg-transparent">
      <style>{PRINT_CSS}</style>

      {/* 工具条：不打印 */}
      <div className="sticky top-0 z-10 flex shrink-0 flex-wrap items-center gap-3 border-b border-line-soft bg-bg/95 px-8 py-3 backdrop-blur print:hidden">
        <Link
          href="/progress"
          className="flex h-[34px] items-center gap-1 rounded-md pl-1.5 pr-2.5 text-[13px] text-ink-2 no-underline transition-colors hover:bg-chip hover:text-ink"
        >
          <ChevronLeft className="size-4" aria-hidden />
          我的进度
        </Link>
        <span className="h-5 w-px bg-line" aria-hidden />
        <Segmented
          label="时间范围"
          options={DAY_OPTIONS.map((d) => ({ value: String(d), label: d === 7 ? "近 7 天" : "近 30 天" }))}
          value={String(days)}
          onChange={(v) => go(Number(v))}
        />
        <span className="flex-1" />
        <span className="hidden text-[12.5px] text-ink-2 md:inline">打印时目标选“另存为 PDF”</span>
        <button
          type="button"
          onClick={() => window.print()}
          disabled={!data}
          className="btn btn-ink"
        >
          <Printer className="size-4" aria-hidden />
          导出 PDF
        </button>
      </div>

      <div className="flex justify-center px-6 py-8 print:block print:p-0">
        <article className="report-paper flex min-h-[297mm] w-[210mm] max-w-full shrink-0 flex-col rounded-lg border border-line bg-panel p-[14mm] print:min-h-[268mm] print:w-auto print:rounded-none print:p-0 print:border-0">
          {data ? (
            <Report data={data} ach={ach} />
          ) : error ? (
            <p className="m-auto text-[15px] text-ink-2">报告生成失败：{error}</p>
          ) : (
            <div className="flex flex-col gap-5">
              {[56, 90, 260, 180].map((h, i) => (
                <div key={i} className="shimmer rounded-lg" style={{ height: h }} />
              ))}
            </div>
          )}
        </article>
      </div>
    </main>
  );
}

function Segmented({
  label,
  options,
  value,
  onChange,
}: {
  label: string;
  options: { value: string; label: string }[];
  value: string | null;
  onChange: (v: string) => void;
}) {
  return (
    <div role="group" aria-label={label} className="flex gap-0.5 rounded-md border border-line bg-panel p-0.5">
      {options.map((o) => {
        const on = o.value === value;
        return (
          <button
            key={o.value}
            type="button"
            aria-pressed={on}
            onClick={() => !on && onChange(o.value)}
            className={cn(
              "h-[30px] cursor-pointer rounded-[5px] border-0 px-3 text-[13px] transition-colors",
              on ? "bg-ink font-medium text-white" : "bg-transparent text-ink-2 hover:text-ink",
            )}
          >
            {o.label}
          </button>
        );
      })}
    </div>
  );
}

// ---------------------------------------------------------------- 纸面内容

const pctText = (v: number) => `${Math.round(Math.max(0, Math.min(1, v)) * 100)}%`;
const shortDate = (iso: string) => iso.slice(5);

function Report({ data, ach }: { data: LearnerReport & ReportExtras; ach: LearnerAchievements | null }) {
  const period = data.range.days === 7 ? "本周" : `近 ${data.range.days} 天`;
  const t = data.totals;
  const rows = data.topics.slice(0, MAX_ROWS);
  const rest = data.topics.length - rows.length;
  const today = useMemo(() => {
    const d = new Date();
    const p = (n: number) => String(n).padStart(2, "0");
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
  }, []);

  return (
    <div className="flex flex-1 flex-col gap-[22px] text-ink">
      {/* 抬头 */}
      <header className="flex items-end gap-6 border-b-[1.5px] border-ink pb-3.5">
        <div className="flex min-w-0 flex-1 flex-col gap-1">
          <span className="text-[12px] tracking-[0.08em] text-ink-2">WickMind · {data.course_title}</span>
          <h1 className="flex items-baseline gap-3 text-[34px] font-bold leading-tight">
            学习报告
          </h1>
        </div>
        <dl className="grid shrink-0 grid-cols-[auto_auto] gap-x-3 gap-y-0.5 text-[13px] leading-[1.6]">
          <dt className="text-ink-2">学生</dt>
          <dd className="font-medium">{data.student}</dd>
          <dt className="text-ink-2">时间</dt>
          <dd className="font-mono text-[12.5px]">
            {data.range.from} 至 {shortDate(data.range.to)}（{data.range.days} 天）
          </dd>
        </dl>
      </header>

      {/* 四个数字 */}
      <section aria-label="概览" className="grid grid-cols-4 divide-x divide-line rounded-lg border">
        <Stat label="练习次数" value={String(t.quizzes)} unit="次" note={t.quizzes ? `共 ${t.total} 题` : "还没有做练习"} />
        <Stat
          label="答对率"
          value={t.total ? String(Math.round((t.correct / t.total) * 100)) : "—"}
          unit={t.total ? "%" : ""}
          note={t.total ? `答对 ${t.correct} / ${t.total}` : "还没有答题"}
        />
        <Stat label="已掌握" value={String(data.mastered_now)} unit={`/ ${data.topics_total} 节`} note="掌握度 ≥ 60%" />
        <Stat
          label={`${period}新掌握`}
          value={data.mastered_gain ? `+${data.mastered_gain}` : "0"}
          unit="节"
          note={`约 ${t.minutes_estimate} 分钟 · ${t.sessions} 次对话`}
        />
      </section>

      {/* 知识点表 */}
      <section className="flex flex-col gap-2">
        <SectionTitle title={`${period}碰过的知识点`} aside={data.topics.length ? `${data.topics.length} 节` : undefined} />
        {rows.length ? (
          <table className="w-full border-collapse text-[13.5px]">
            <thead>
              <tr className="border-b text-left text-[12px] text-ink-2">
                <th className="w-[46px] py-1.5 font-normal">节号</th>
                <th className="py-1.5 font-normal">知识点</th>
                <th className="w-[236px] py-1.5 font-normal">掌握度（开始 → 现在）</th>
                <th className="w-[46px] py-1.5 text-right font-normal">次数</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <TopicRow key={r.id} t={r} />
              ))}
            </tbody>
          </table>
        ) : (
          <p className="rounded-lg bg-bg px-4 py-5 text-center text-[13.5px] text-ink-2">
            这段时间还没有学习记录。开始一节课、做一次练习后，这里会列出学过的知识点。
          </p>
        )}
        {rest > 0 && <p className="text-[12px] text-ink-2">另有 {rest} 节未列出（按节号只列前 {MAX_ROWS} 节）</p>}
      </section>

      {/* 每日活动 + 小灯的话 */}
      <section className="grid grid-cols-[1fr_1fr] gap-6">
        <div className="flex min-w-0 flex-col gap-2">
          <SectionTitle title="每日活动" aside={`约 ${t.minutes_estimate} 分钟`} />
          <DailyBars daily={data.daily} />
        </div>
        <div className="flex min-w-0 flex-col gap-2">
          <SectionTitle title="小灯的话" />
          <div className="flex flex-col gap-3 rounded-lg bg-chip px-4 py-3.5">
            <div className="flex gap-2.5">
              <Mascot size={22} />
              <ul className="flex min-w-0 flex-1 flex-col gap-1.5 text-[13.5px] leading-[1.7]">
                {data.highlights.length ? (
                  data.highlights.map((h, i) => <li key={i}>{h}。</li>)
                ) : (
                  <li>{period}还没有学习记录，从下面这一节开始吧。</li>
                )}
              </ul>
            </div>
            {data.suggestions.length > 0 && (
              <div className="flex flex-col gap-1 border-t border-line pt-2.5">
                <span className="text-[12px] font-semibold text-ink">接下来</span>
                <ol className="flex flex-col gap-1 text-[13px] leading-[1.6]">
                  {data.suggestions.map((s, i) => (
                    <li key={i} className="flex gap-2">
                      <span className="font-mono text-[12px] text-ink">{i + 1}.</span>
                      <span className="min-w-0">{s.text}</span>
                    </li>
                  ))}
                </ol>
              </div>
            )}
          </div>
        </div>
      </section>

      {/* 兴趣偏好 + 徽章 */}
      <section className="grid grid-cols-[1fr_1fr] gap-6">
        <div className="flex min-w-0 flex-col gap-2">
          <SectionTitle title="兴趣偏好" />
          <Interests data={data} />
        </div>
        <div className="flex min-w-0 flex-col gap-2">
          <SectionTitle title="徽章" aside={ach ? `已得 ${earnedBadges(ach).length} / ${ach.badges.length}（累计）` : undefined} />
          <Badges ach={ach} />
        </div>
      </section>

      <div className="flex-1" />
      <footer className="flex items-center gap-4 border-t pt-2.5 text-[11.5px] text-ink-2">
        <span>由 WickMind 生成 · {today}</span>
        <span className="flex-1" />
        <span>掌握度 ≥ 60% 记为已掌握；学习时长按活动估算</span>
      </footer>
    </div>
  );
}

function Interests({ data }: { data: LearnerReport & ReportExtras }) {
  const topics = (data.interests?.topics ?? []).filter((x) => interestText(x)).slice(0, 3);
  const modes = (data.interests?.modalities ?? []).filter((x) => interestText(x)).slice(0, 3);
  if (!topics.length && !modes.length) {
    return <p className="rounded-lg bg-bg px-4 py-3 text-[13px] text-ink-2">还没有足够的提问记录。多问小灯几个问题，这里会写出最常问的方向和最喜欢的学习方式。</p>;
  }
  const join = (xs: InterestItem[]) =>
    xs.map((x) => `${interestText(x)}${interestCount(x) !== null ? `（${interestCount(x)} 次）` : ""}`).join("、") || "暂无";
  return (
    <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1.5 rounded-lg bg-chip px-4 py-3 text-[13px] leading-[1.6]">
      <dt className="text-ink-2">最常问的方向</dt>
      <dd className="min-w-0 font-medium">{join(topics)}</dd>
      <dt className="text-ink-2">最喜欢的学习方式</dt>
      <dd className="min-w-0 font-medium">{join(modes)}</dd>
    </dl>
  );
}

const earnedBadges = (ach: LearnerAchievements) => ach.badges.filter((b) => b.earned_at || (b as { earned?: boolean }).earned);

function Badges({ ach }: { ach: LearnerAchievements | null }) {
  if (!ach) return <p className="rounded-lg bg-bg px-4 py-3 text-[13px] text-ink-2">暂无徽章数据。</p>;
  const got = earnedBadges(ach);
  if (!got.length) {
    return <p className="rounded-lg bg-bg px-4 py-3 text-[13px] text-ink-2">还没有徽章。连续学习 {ach.streak_days} 天 · 累计 {ach.stars_total} 颗星。</p>;
  }
  return (
    <div className="flex flex-col gap-2 rounded-lg bg-chip px-4 py-3">
      <ul className="flex flex-wrap gap-1.5">
        {got.slice(0, 8).map((b) => (
          <li key={b.id} className="inline-flex items-center gap-1 rounded-[4px] bg-panel px-2 py-0.5 text-[12px]">
            <Award className="size-3.5 text-amber" aria-hidden />
            {b.title}
          </li>
        ))}
      </ul>
      <span className="text-[12px] text-ink-2">
        连续学习 {ach.streak_days} 天 · 累计 {ach.stars_total} 颗星 · 练习 {ach.quizzes_done} 次
      </span>
    </div>
  );
}

function SectionTitle({ title, aside }: { title: string; aside?: string }) {
  return (
    <div className="flex items-baseline gap-2">
      <h2 className=" text-[16px] font-semibold">{title}</h2>
      {aside && <span className="text-[12px] text-ink-2">{aside}</span>}
    </div>
  );
}

function Stat({ label, value, unit, note }: { label: string; value: string; unit: string; note: string }) {
  return (
    <div className="flex min-w-0 flex-col gap-0.5 px-4 py-3">
      <span className="text-[12px] text-ink-2">{label}</span>
      <span className="flex items-baseline gap-1">
        <span className=" text-[30px] font-bold leading-none">{value}</span>
        {unit && <span className="text-[12.5px] text-ink-2">{unit}</span>}
      </span>
      <span className="truncate text-[11.5px] text-ink-2">{note}</span>
    </div>
  );
}

function TopicRow({ t }: { t: ReportTopic }) {
  const lo = Math.min(t.before, t.after);
  const hi = Math.max(t.before, t.after);
  const up = t.after > t.before;
  const down = t.after < t.before;
  const tip = t.events.map((e) => `${e.label} · ${e.detail}`).join("\n");
  return (
    <tr className="border-b border-line-soft" title={tip || undefined}>
      <td className="py-[7px] font-mono text-[12.5px] text-ink">{t.number}</td>
      <td className="max-w-0 truncate py-[7px] pr-3">{t.title}</td>
      <td className="py-[7px]">
        <div className="flex items-center gap-2.5">
          {/* 细进度条：底轨 = 边线色；本期开始前已有的部分 = 浅主色；本期提升的一段 = 主色；下降的一段 = 浅灰（红绿只在练习结算用）；竖线 = 60% 掌握线 */}
          <span className="relative h-1.5 w-[104px] shrink-0 overflow-hidden rounded-full bg-track" aria-hidden>
            <span className="absolute inset-y-0 left-0 rounded-full bg-amber/45" style={{ width: `${lo * 100}%` }} />
            {up && <span className="absolute inset-y-0 rounded-r-full bg-amber" style={{ left: `${lo * 100}%`, width: `${(hi - lo) * 100}%` }} />}
            {down && <span className="absolute inset-y-0 rounded-r-full bg-ink-2/35" style={{ left: `${lo * 100}%`, width: `${(hi - lo) * 100}%` }} />}
            <span className="absolute inset-y-[-2px] w-px bg-ink/50" style={{ left: `${MASTERED * 100}%` }} />
          </span>
          <span className="whitespace-nowrap font-mono text-[12px]">
            {up || down ? (
              <>
                <span className="text-ink-2">{pctText(t.before)}</span> → <span className="font-semibold">{pctText(t.after)}</span>
              </>
            ) : (
              <span className="text-ink-2">{pctText(t.after)}</span>
            )}
          </span>
          {t.after >= MASTERED && <Check className="size-3.5 shrink-0 text-amber" aria-label="已掌握" />}
        </div>
      </td>
      <td className="py-[7px] text-right font-mono text-[12.5px] text-ink-2">{t.attempts}</td>
    </tr>
  );
}

/** 每日学习分钟数：单一主色竖条，弱色基线，只给最大值直接标数；悬停看当天明细 */
function DailyBars({ daily }: { daily: LearnerReport["daily"] }) {
  const W = 320;
  const H = 128;
  const top = 16;
  const base = H - 20;
  const n = daily.length;
  const slot = W / n;
  const gap = n > 14 ? 2 : 6;
  const bw = Math.max(2, slot - gap);
  const max = Math.max(1, ...daily.map((d) => d.minutes));
  const maxIdx = daily.reduce((m, d, i) => (d.minutes > daily[m].minutes ? i : m), 0);
  const every = n > 14 ? 5 : 1;
  const weekday = (iso: string) => "日一二三四五六"[new Date(`${iso}T00:00:00`).getDay()];
  const empty = daily.every((d) => d.minutes === 0);

  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label="每日学习分钟数">
      <line x1={0} x2={W} y1={base + 0.5} y2={base + 0.5} stroke="var(--line)" />
      {daily.map((d, i) => {
        const h = d.minutes > 0 ? Math.max(3, ((base - top) * d.minutes) / max) : 0;
        const x = i * slot + (slot - bw) / 2;
        const r = Math.min(4, bw / 2, h);
        return (
          <g key={d.date}>
            <title>{`${d.date}：约 ${d.minutes} 分钟 · ${d.events} 条学习记录`}</title>
            <rect x={i * slot} y={top} width={slot} height={base - top} fill="transparent" />
            {h > 0 && (
              <path
                d={`M${x},${base} v${-(h - r)} q0,${-r} ${r},${-r} h${bw - 2 * r} q${r},0 ${r},${r} v${h - r} z`}
                fill="var(--amber)"
              />
            )}
            {i === maxIdx && d.minutes > 0 && (
              <text x={x + bw / 2} y={base - h - 4} textAnchor="middle" fontSize={10.5} fill="var(--ink-2)" className="font-mono">
                {d.minutes} 分
              </text>
            )}
            {(i % every === 0 || i === n - 1) && (
              <text x={i * slot + slot / 2} y={H - 5} textAnchor="middle" fontSize={10} fill="var(--ink-2)" className="font-mono">
                {n > 14 ? d.date.slice(8) : `${weekday(d.date)} ${Number(d.date.slice(8))}`}
              </text>
            )}
          </g>
        );
      })}
      {empty && (
        <text x={W / 2} y={(top + base) / 2} textAnchor="middle" fontSize={12} fill="var(--ink-2)">
          这段时间没有活动
        </text>
      )}
    </svg>
  );
}

// 打印：A4 纵向、14mm 边距；隐藏侧边栏与工具条（外壳上的 print:hidden），去掉桌面底色与纸面阴影，
// 解除外壳 h-dvh / overflow-hidden，否则只会打出一屏高；主色进度条与条形图保留颜色。
// 纸面打印时最小高 268mm（A4 297 − 上下边距 28，留 1mm 余量），页脚压到页底又不溢出到第二页。
const PRINT_CSS = `
@page { size: A4; margin: 14mm; }
@media print {
  html, body { background: #fff !important; height: auto !important; overflow: visible !important; }
  .report-root { overflow: visible !important; background: #fff !important; display: block !important; }
  .report-paper { background: #fff !important; }
  .report-paper, .report-paper * { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
}
`;
