"use client";

// /report（K12，profile.scene_style 有值）：游戏风"学习报告卡"。数据与方格纸版报告同源，只换表现层：
// - GET /api/learner/report?days=7|30（后端纯规则生成文案，不调模型）+ GET /api/learner/achievements（徽章，累计）；
// - 顶栏用游戏版 Hud：回家、回成就墙、彩带"学习报告"、7 天 · 30 天切换、"打印 / 存 PDF"（window.print）；
// - 卡面：抬头（小灯 + "某某的学习报告卡" + 学段 / 教材 / 时间 + 印章）→ 四枚数字贴片 → 学过的知识点（糖果进度条）
//   → 每天学了多久 + 小灯说 → 我最喜欢 + 得到的徽章 → 页脚；kid 暖色童趣、teen 夜色沉稳；
// - 打印：去掉背景大图、顶栏与按钮，只留卡片，A4 一页（teen 打印时换成浅色墨水版，见 report-card.css 末尾）。
// 样式在 report-card.css（类名 rp- 开头），不改 app/game.css。各接口拿不到时只影响自己那块。

import { useEffect, useMemo, useState, type ReactNode } from "react";
import { useRouter } from "next/navigation";
import { api, errorText, type LearnerAchievements, type LearnerReport, type ReportTopic } from "@/lib/api";
import type { SceneStyle } from "@/lib/game";
import { stopVoice } from "@/lib/voice";
import { interestCount, interestText, type InterestItem, type ReportExtras } from "@/components/ui-kit";
import { hash01 } from "@/components/graph/star-layout";
import { shortVolume, stageOf, textbookOf, useCatalog } from "@/store/catalog";
import { useLearning } from "@/store/learning";
import { GameRoot } from "./stage";
import { Hud, Ribbon, RoundButton } from "./hud";
import { BackIcon, HomeIcon, LampFigure, StarIcon } from "./icons";
import { cn } from "@/lib/utils";
import "./report-card.css";

type Report = LearnerReport & ReportExtras;

const MASTERED = 0.6; // 与后端 learner.service.MASTERED 一致
const MAX_ROWS = 8; // 知识点最多列几行（保证打印一页）
export const REPORT_DAYS = [7, 30] as const;

const pct = (v: number) => Math.round(Math.max(0, Math.min(1, v)) * 100);

export function GameReport({ gameStyle, days, onDays }: { gameStyle: SceneStyle; days: number; onDays: (d: number) => void }) {
  const router = useRouter();
  const teen = gameStyle === "teen";
  const profileId = useLearning((s) => s.profileId);
  const stageId = useLearning((s) => s.stageId);
  const textbookId = useLearning((s) => s.textbookId);
  const catalog = useCatalog((s) => s.catalog);
  const [data, setData] = useState<{ key: string; report: Report } | null>(null);
  const [error, setError] = useState<{ key: string; text: string } | null>(null);
  const [ach, setAch] = useState<LearnerAchievements | null | undefined>(undefined);
  const [retry, setRetry] = useState(0);

  const key = `${profileId ?? ""}/${days}/${retry}`;
  useEffect(() => {
    if (!profileId) return;
    let alive = true;
    api
      .getReport(profileId, days)
      .then((r) => alive && setData({ key, report: r as Report }))
      .catch((e) => alive && setError({ key, text: errorText(e) }));
    return () => {
      alive = false;
    };
  }, [profileId, days, key]);

  useEffect(() => {
    if (!profileId) return;
    let alive = true;
    api
      .achievements({ profileId })
      .then((r) => alive && setAch(r))
      .catch(() => alive && setAch(null));
    return () => {
      alive = false;
    };
  }, [profileId]);

  const report = data?.key === key ? data.report : null;
  const failed = !report && error?.key === key ? error.text : null;

  // 打印成 PDF 时浏览器用 document.title 当默认文件名
  useEffect(() => {
    if (!report) return;
    const prev = document.title;
    document.title = `学习报告-${report.student}-${report.range.to}`;
    return () => {
      document.title = prev;
    };
  }, [report]);

  const go = (href: string) => {
    stopVoice();
    router.push(href);
  };
  const stage = stageOf(stageId, catalog);
  const tb = textbookOf(textbookId, catalog);
  const tbLabel = tb ? [tb.short, shortVolume(tb.volume)].filter(Boolean).join(" ") : "";
  const where = [stage?.name, tbLabel].filter(Boolean).join(" · ");

  return (
    <GameRoot gameStyle={gameStyle} className="rp-page">
      <style>{"@page { size: A4; margin: 10mm; }"}</style>
      <div className={cn("rp-bg", teen ? "teen" : "kid")} aria-hidden>
        {!teen && <Confetti />}
      </div>
      <div className="rp-scroll">
        <article className="rp-card" aria-label="学习报告">
          {!teen && <i className="rp-tape l" aria-hidden />}
          {!teen && <i className="rp-tape r" aria-hidden />}
          {report ? (
            <ReportBody report={report} ach={ach} teen={teen} where={where} />
          ) : failed ? (
            <div className="rp-state">
              <span className="rp-state-lamp" aria-hidden>
                <LampFigure />
              </span>
              <p>报告暂时生成不了：{failed}</p>
              <button type="button" className="g-btn alt" onClick={() => setRetry((n) => n + 1)}>
                再试一次
              </button>
            </div>
          ) : (
            <div className="rp-skel" aria-busy="true" aria-label="正在生成报告">
              {[96, 104, 220, 170].map((h, i) => (
                <i key={i} style={{ height: h }} />
              ))}
            </div>
          )}
        </article>
      </div>

      <Hud className="rp-hud">
        <RoundButton label="回到小灯的家" onClick={() => go("/")}>
          <HomeIcon />
        </RoundButton>
        <RoundButton label="回成就墙" onClick={() => go("/progress")}>
          <BackIcon />
        </RoundButton>
        <div className="g-hud-mid">
          <Ribbon title="学习报告" sub={where || null} />
        </div>
        <div className="rp-seg" role="group" aria-label="时间范围">
          {REPORT_DAYS.map((d) => (
            <button key={d} type="button" aria-pressed={d === days} className={cn(d === days && "on")} onClick={() => d !== days && onDays(d)}>
              {d} 天
            </button>
          ))}
        </div>
        <button type="button" className="g-pill rp-print" onClick={() => window.print()} disabled={!report} title="打印，或在打印窗口里选“另存为 PDF”">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
            <path d="M7 9V3h10v6M7 17H4v-6a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v6h-3" />
            <rect x="7" y="14" width="10" height="7" rx="1" />
          </svg>
          <span>打印 / 存 PDF</span>
        </button>
      </Hud>
    </GameRoot>
  );
}

// ---------------------------------------------------------------- 卡面

function ReportBody({ report, ach, teen, where }: { report: Report; ach: LearnerAchievements | null | undefined; teen: boolean; where: string }) {
  const t = report.totals;
  const period = report.range.days === 7 ? "这一周" : `近 ${report.range.days} 天`;
  const rows = report.topics.slice(0, MAX_ROWS);
  const rest = report.topics.length - rows.length;
  const now = useMemo(() => {
    const d = new Date();
    const p = (n: number) => String(n).padStart(2, "0");
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
  }, []);
  const rate = t.total ? Math.round((t.correct / t.total) * 100) : null;

  return (
    <>
      <header className="rp-head">
        <span className="rp-lamp" aria-hidden>
          <LampFigure />
        </span>
        <div className="rp-title">
          <small>WickMind · {report.course_title}</small>
          <h1>
            <span className="rp-name">{report.student}</span> 的学习报告卡
          </h1>
          <p>
            {where && <span>{where}</span>}
            <span>
              {report.range.from.slice(5)} 至 {report.range.to.slice(5)}（{report.range.days} 天）
            </span>
          </p>
        </div>
        <Stamp gain={report.mastered_gain} mastered={report.mastered_now} period={period} teen={teen} />
      </header>

      <section className="rp-stats" aria-label="概览">
        <StatTile tone="sky" icon={<PencilIcon />} value={String(t.quizzes)} unit="次" label="做练习" note={t.quizzes ? `一共 ${t.total} 题` : "还没有做练习"} />
        <StatTile tone="grass" icon={<CheckIcon />} value={rate === null ? "—" : String(rate)} unit={rate === null ? "" : "%"} label="答对率" note={t.total ? `答对 ${t.correct} / ${t.total}` : "还没有答题"} />
        <StatTile tone="sun" icon={<StarIcon />} value={String(report.mastered_now)} unit={`/ ${report.topics_total}`} label="已掌握知识点" note="掌握度 ≥ 60%" />
        <StatTile tone="coral" icon={<ClockIcon />} value={String(t.minutes_estimate)} unit="分钟" label="学习时长" note={`${t.sessions} 次和小灯聊天`} />
      </section>

      <section className="rp-sec rp-topics" aria-labelledby="rp-topics-h">
        <h2 id="rp-topics-h">
          {period}学过的知识点
          {report.topics.length > 0 && <small>{report.topics.length} 个</small>}
        </h2>
        {rows.length ? (
          <ol className="rp-rows">
            {rows.map((r, i) => (
              <TopicRow key={r.id} t={r} i={i} />
            ))}
          </ol>
        ) : (
          <p className="rp-empty">这段时间还没有学习记录。去闯一关、做一次练习，这里就会列出学过的知识点。</p>
        )}
        {rest > 0 && <p className="rp-note">另有 {rest} 个知识点没列出（只列前 {MAX_ROWS} 个）</p>}
        <p className="rp-legend" aria-hidden>
          <i className="lo" />
          开始时
          <i className="hi" />
          {period}进步
          <i className="mark" />
          60% 掌握线
        </p>
      </section>

      <div className="rp-two">
        <section className="rp-sec" aria-labelledby="rp-daily-h">
          <h2 id="rp-daily-h">
            每天学了多久
            <small>约 {t.minutes_estimate} 分钟</small>
          </h2>
          <DailyBars daily={report.daily} teen={teen} />
        </section>
        <section className="rp-sec rp-say" aria-labelledby="rp-say-h">
          <h2 id="rp-say-h">小灯说</h2>
          <div className="rp-bubble">
            <ul>
              {report.highlights.length ? (
                report.highlights.map((h, i) => <li key={i}>{h}。</li>)
              ) : (
                <li>{period}还没有学习记录，我们从下一关开始吧！</li>
              )}
            </ul>
            {report.suggestions.length > 0 && (
              <div className="rp-next">
                <b>接下来</b>
                <ol>
                  {report.suggestions.map((s, i) => (
                    <li key={i}>{s.text}</li>
                  ))}
                </ol>
              </div>
            )}
          </div>
        </section>
      </div>

      <div className="rp-two">
        <section className="rp-sec" aria-labelledby="rp-int-h">
          <h2 id="rp-int-h">我最喜欢</h2>
          <Interests report={report} />
        </section>
        <section className="rp-sec" aria-labelledby="rp-badge-h">
          <h2 id="rp-badge-h">
            得到的徽章
            {ach && (
              <small>
                {earned(ach).length} / {ach.badges.length}（累计）
              </small>
            )}
          </h2>
          <Badges ach={ach} />
        </section>
      </div>

      <footer className="rp-foot">
        <span>由 WickMind 生成 · {now}</span>
        <span>掌握度 ≥ 60% 记为已掌握；学习时长按活动估算</span>
      </footer>
    </>
  );
}

function Stamp({ gain, mastered, period, teen }: { gain: number; mastered: number; period: string; teen: boolean }) {
  return (
    <div className={cn("rp-stamp", gain > 0 && "hot")} aria-label={gain > 0 ? `${period}新掌握 ${gain} 个知识点` : `已掌握 ${mastered} 个知识点`}>
      <svg viewBox="0 0 100 100" aria-hidden>
        <circle cx="50" cy="50" r="46" fill="none" stroke="currentColor" strokeWidth={teen ? 1.5 : 3} />
        <circle cx="50" cy="50" r="39" fill="none" stroke="currentColor" strokeWidth={teen ? 1 : 1.6} strokeDasharray={teen ? "2 3" : "4 3"} />
      </svg>
      <small>{gain > 0 ? "新掌握" : "已掌握"}</small>
      <b>{gain > 0 ? `+${gain}` : mastered}</b>
      <small>{gain > 0 ? period : "个知识点"}</small>
    </div>
  );
}

function StatTile({ tone, icon, value, unit, label, note }: { tone: string; icon: ReactNode; value: string; unit: string; label: string; note: string }) {
  return (
    <div className={cn("rp-stat", tone)}>
      <span className="rp-stat-ic" aria-hidden>
        {icon}
      </span>
      <div>
        <b>
          {value}
          {unit && <small>{unit}</small>}
        </b>
        <span>{label}</span>
        <em>{note}</em>
      </div>
    </div>
  );
}

function TopicRow({ t, i }: { t: ReportTopic; i: number }) {
  const lo = Math.min(t.before, t.after);
  const hi = Math.max(t.before, t.after);
  const up = t.after > t.before;
  const down = t.after < t.before;
  const done = t.after >= MASTERED;
  const tip = t.events.map((e) => `${e.label} · ${e.detail}`).join("\n");
  return (
    <li className={cn("rp-row", done && "done")} title={tip || undefined} style={{ ["--tilt" as string]: `${((hash01(t.id, 4) - 0.5) * 6).toFixed(1)}deg` }}>
      <span className={cn("rp-no", `t${i % 5}`)}>{t.number || i + 1}</span>
      <span className="rp-row-title">{t.title}</span>
      <span className="rp-bar" aria-hidden>
        <i className="lo" style={{ width: `${lo * 100}%` }} />
        {up && <i className="hi" style={{ left: `${lo * 100}%`, width: `${(hi - lo) * 100}%` }} />}
        {down && <i className="down" style={{ left: `${lo * 100}%`, width: `${(hi - lo) * 100}%` }} />}
        <i className="mark" style={{ left: `${MASTERED * 100}%` }} />
      </span>
      <span className="rp-pct">
        {up || down ? (
          <>
            <s>{pct(t.before)}%</s>
            <span aria-hidden>→</span>
            <b>{pct(t.after)}%</b>
          </>
        ) : (
          <b>{pct(t.after)}%</b>
        )}
      </span>
      <span className="rp-done">{done ? <StarIcon aria-label="已掌握" /> : <StarIcon on={false} />}</span>
      <span className="rp-times" title="这段时间改过掌握度的次数">×{t.attempts}</span>
    </li>
  );
}

/** 每天学习分钟数：圆头糖果柱，最高那天标数；悬停看当天明细 */
function DailyBars({ daily, teen }: { daily: LearnerReport["daily"]; teen: boolean }) {
  const W = 340;
  const H = 150;
  const top = 18;
  const base = H - 22;
  const n = Math.max(1, daily.length);
  const slot = W / n;
  const bw = Math.max(3, slot - (n > 14 ? 3 : 12));
  const max = Math.max(1, ...daily.map((d) => d.minutes));
  const maxIdx = daily.reduce((m, d, i) => (d.minutes > daily[m].minutes ? i : m), 0);
  const every = n > 14 ? 5 : 1;
  const weekday = (iso: string) => "日一二三四五六"[new Date(`${iso}T00:00:00`).getDay()];
  const empty = daily.every((d) => d.minutes === 0);
  const tones = teen ? ["var(--rp-bar)"] : ["#4FB3FF", "#FFC93C", "#FF7A6B", "#5CC46B", "#B36BFF"];
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="rp-daily" role="img" aria-label="每天学习分钟数">
      <line x1={0} x2={W} y1={base + 1} y2={base + 1} stroke="var(--rp-line)" strokeWidth={2} strokeLinecap="round" />
      {daily.map((d, i) => {
        const h = d.minutes > 0 ? Math.max(bw, ((base - top) * d.minutes) / max) : 0;
        const x = i * slot + (slot - bw) / 2;
        const fill = tones[i % tones.length];
        return (
          <g key={d.date}>
            <title>{`${d.date}：约 ${d.minutes} 分钟 · ${d.events} 条学习记录`}</title>
            <rect x={i * slot} y={top} width={slot} height={base - top} fill="transparent" />
            {h > 0 ? (
              <>
                <rect x={x} y={base - h} width={bw} height={h} rx={Math.min(bw / 2, 8)} fill={fill} />
                {!teen && bw > 10 && <rect x={x + bw * 0.22} y={base - h + 4} width={Math.max(2, bw * 0.18)} height={Math.max(0, h - 10)} rx={2} fill="#fff" opacity={0.35} />}
              </>
            ) : (
              <circle cx={x + bw / 2} cy={base - 3} r={Math.min(3, bw / 2)} fill="var(--rp-line)" />
            )}
            {i === maxIdx && d.minutes > 0 && (
              <text x={x + bw / 2} y={base - h - 5} textAnchor="middle" fontSize={11} fontWeight={800} fill="var(--rp-ink-2)">
                {d.minutes} 分
              </text>
            )}
            {(i % every === 0 || i === n - 1) && (
              <text x={Math.min(W - 9, Math.max(9, i * slot + slot / 2))} y={H - 5} textAnchor="middle" fontSize={10.5} fontWeight={700} fill="var(--rp-ink-2)">
                {n > 14 ? Number(d.date.slice(8)) : `周${weekday(d.date)}`}
              </text>
            )}
          </g>
        );
      })}
      {empty && (
        <text x={W / 2} y={(top + base) / 2} textAnchor="middle" fontSize={12.5} fontWeight={700} fill="var(--rp-ink-2)">
          这段时间还没有学习
        </text>
      )}
    </svg>
  );
}

const BUBBLE_TONES = ["#FFC93C", "#4FB3FF", "#FF7A6B", "#5CC46B", "#B36BFF", "#FF9F43"];

function Interests({ report }: { report: Report }) {
  const pick = (xs: InterestItem[] | undefined) => (xs ?? []).filter((x) => interestText(x)).slice(0, 3);
  const topics = pick(report.interests?.topics);
  const modes = pick(report.interests?.modalities);
  if (!topics.length && !modes.length) {
    return <p className="rp-empty">多问问小灯、点名想玩的方式（看动画、考考我），这里会写出你最常问的和最喜欢的。</p>;
  }
  const chips = (xs: InterestItem[], off: number) =>
    xs.map((x, i) => {
      const n = interestCount(x);
      return (
        <li key={`${interestText(x)}-${i}`} style={{ ["--tone" as string]: BUBBLE_TONES[(i + off) % BUBBLE_TONES.length] }}>
          {interestText(x)}
          {n !== null && <small>×{n}</small>}
        </li>
      );
    });
  return (
    <dl className="rp-int">
      <dt>最常问</dt>
      <dd>{topics.length ? <ul>{chips(topics, 0)}</ul> : <span className="rp-dim">还没有</span>}</dd>
      <dt>最爱的学法</dt>
      <dd>{modes.length ? <ul>{chips(modes, 3)}</ul> : <span className="rp-dim">还没有</span>}</dd>
    </dl>
  );
}

const earned = (ach: LearnerAchievements) => ach.badges.filter((b) => b.earned || b.earned_at);
const BADGE_TONES = ["#4FB3FF", "#FFC93C", "#FF7A6B", "#5CC46B", "#B36BFF", "#FF6FB5", "#2EC4B6", "#FF8A3C"];

function Badges({ ach }: { ach: LearnerAchievements | null | undefined }) {
  if (ach === undefined) return <p className="rp-empty">正在翻贴纸册…</p>;
  if (!ach) return <p className="rp-empty">徽章暂时拿不到。</p>;
  const got = earned(ach);
  return (
    <div className="rp-badges">
      {got.length ? (
        <ul>
          {got.slice(0, 8).map((b) => (
            <li key={b.id} style={{ ["--tone" as string]: BADGE_TONES[Math.floor(hash01(b.id, 2) * BADGE_TONES.length)] }} title={b.desc}>
              <span aria-hidden>
                <StarIcon />
              </span>
              {b.title}
            </li>
          ))}
        </ul>
      ) : (
        <p className="rp-empty">还没有徽章，做完第一组练习就能拿到第一枚。</p>
      )}
      <p className="rp-streak">
        连续学习 <b>{ach.streak_days}</b> 天 · 做过 <b>{ach.quizzes_done}</b> 次练习
      </p>
    </div>
  );
}

// ---------------------------------------------------------------- 小图标

function PencilIcon() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden>
      <path d="M4 20l1.2-4.6L16.6 4a2 2 0 0 1 2.8 0l.6.6a2 2 0 0 1 0 2.8L8.6 18.8z" fill="#fff" />
      <path d="M14.5 6.1l3.4 3.4" stroke="currentColor" strokeWidth="1.8" />
    </svg>
  );
}

function CheckIcon() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden>
      <path d="M5 12.5l4.5 4.5L19 7.5" fill="none" stroke="#fff" strokeWidth="3.2" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

function ClockIcon() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden>
      <circle cx="12" cy="12" r="8.5" fill="none" stroke="#fff" strokeWidth="2.6" />
      <path d="M12 7.5V12l3 2" fill="none" stroke="#fff" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

/** kid 背景上的彩纸屑 */
function Confetti() {
  const bits = Array.from({ length: 40 }, (_, i) => ({
    x: hash01(`rp${i}`, 1) * 100,
    y: hash01(`rp${i}`, 2) * 100,
    r: Math.round(hash01(`rp${i}`, 3) * 180),
    c: ["#FFC93C", "#4FB3FF", "#FF7A6B", "#5CC46B", "#B36BFF"][i % 5],
    kind: i % 3,
  }));
  return (
    <svg className="rp-confetti" viewBox="0 0 100 100" preserveAspectRatio="none">
      {bits.map((b, i) =>
        b.kind === 0 ? (
          <rect key={i} x={b.x} y={b.y} width="1.1" height="0.5" fill={b.c} transform={`rotate(${b.r} ${b.x} ${b.y})`} opacity=".5" />
        ) : b.kind === 1 ? (
          <ellipse key={i} cx={b.x} cy={b.y} rx=".35" ry=".6" fill={b.c} opacity=".4" />
        ) : (
          <path key={i} d={`M${b.x} ${b.y} q.4 -.6 .8 0 t.8 0`} stroke={b.c} strokeWidth=".18" fill="none" opacity=".45" transform={`rotate(${b.r} ${b.x} ${b.y})`} />
        ),
      )}
    </svg>
  );
}
