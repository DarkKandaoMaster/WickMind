"use client";

// /progress（K12，profile.scene_style 有值）："成就墙"。数据和方格纸版"我的进度"同源，只换表现层：
// - 星星：只认闯关星星 = /api/learner/textbook 每单元的 stars / stars_max 合计（与首页、星图顶栏同一口径，不拿练习星星兜底）；
// - 连续学习天数：achievements.streak_days（火苗越烧越大）；已掌握知识点：/api/learner/map 的 totals；
// - 闯关贴纸册：/api/learner/stickers（每课一张，过关即得：彩色歪贴 + 课号；没得到 = 灰色剪影；按单元分组、横向滚动）；
// - 成就徽章：achievements.badges（得到的 = 彩色、歪着贴；没得到 = 灰色剪影 + 获得条件，可计数的带进度 "2 / 5"）；
// - 各单元闯关：教材每单元一条（星星条 + 每课一个小圆点：过关金色 / 当前闪 / 没过灰 / 暂未收录虚线），点了去该单元地图；
// - 知识能量瓶：/api/learner/map 每章的平均掌握度（颜色同知识星图的模块色）；
// - 打卡日历：/api/learner/report?days=30 的 calendar（学过的日子放星星 / 火苗，次数越多越亮）；兴趣气泡：report.interests（大小 = 次数）；
// - 顶栏：回家、彩带"我的成就"、"学习报告"（去 /report）、星星计数。
// 各接口拿不到时只影响自己那块。

import { Children, cloneElement, isValidElement, useEffect, useMemo, useState, type ReactElement, type ReactNode } from "react";
import { useRouter } from "next/navigation";
import { api, type Badge, type LearnerAchievements, type LearnerReport, type LearnerStickers, type LessonSticker, type Textbook } from "@/lib/api";
import { lessonPassed, type SceneStyle } from "@/lib/game";
import { stopVoice } from "@/lib/voice";
import { interestCount, interestText, type ReportExtras } from "@/components/ui-kit";
import { moduleColor, hash01 } from "@/components/graph/star-layout";
import { useCourse } from "@/store/course";
import { shortVolume, stageOf, useCatalog } from "@/store/catalog";
import { learningKey, useLearning } from "@/store/learning";
import { GameRoot } from "./stage";
import { Hud, Ribbon, RoundButton, StarPill } from "./hud";
import { HomeIcon, LampFigure, StarIcon } from "./icons";
import { cn } from "@/lib/utils";

type Report30 = LearnerReport & ReportExtras;

function useLearnerData<T>(load: () => Promise<T>): T | null | undefined {
  const key = useLearning((s) => (s.ready ? learningKey(s) : null));
  const [state, setState] = useState<{ key: string | null; data: T | null | undefined }>({ key: null, data: undefined });
  useEffect(() => {
    if (!key) return;
    let alive = true;
    load()
      .then((data) => alive && setState({ key, data }))
      .catch(() => alive && setState({ key, data: null }));
    return () => {
      alive = false;
    };
  }, [key, load]);
  return state.key === key ? state.data : undefined;
}

const loadAch = () => api.achievements();
const loadReport = () => api.getReport(undefined, 30) as Promise<Report30>;
const loadStickers = () => api.stickers();

export function AchievementWall({ gameStyle }: { gameStyle: SceneStyle }) {
  const router = useRouter();
  const teen = gameStyle === "teen";
  const textbook = useCourse((s) => s.textbook);
  const map = useCourse((s) => s.map);
  const loadTextbook = useCourse((s) => s.loadTextbook);
  const loadMap = useCourse((s) => s.loadMap);
  const stageId = useLearning((s) => s.stageId);
  const catalog = useCatalog((s) => s.catalog);
  const ach = useLearnerData<LearnerAchievements>(loadAch);
  const report = useLearnerData<Report30>(loadReport);
  const album = useLearnerData<LearnerStickers>(loadStickers);

  useEffect(() => {
    void loadTextbook(true);
    void loadMap(true);
  }, [loadTextbook, loadMap]);

  const stars = useMemo(() => {
    if (!textbook) return null;
    let got = 0;
    let max = 0;
    let passed = 0;
    for (const u of textbook.units) {
      got += u.stars ?? 0;
      max += u.stars_max ?? u.lessons.filter((l) => l.topics.length).length * 3;
      passed += u.lessons.filter((l) => l.topics.length && lessonPassed(l)).length;
    }
    return { got, max, passed };
  }, [textbook]);

  const go = (href: string) => {
    stopVoice();
    router.push(href);
  };
  const stage = stageOf(stageId, catalog);
  const tbLabel = textbook ? [textbook.short, shortVolume(textbook.volume)].filter(Boolean).join(" ") : "";

  return (
    <GameRoot gameStyle={gameStyle} className="aw-page">
      <div className={cn("aw-bg", teen ? "teen" : "kid")} aria-hidden>
        {!teen && <Confetti />}
      </div>
      <div className="aw-scroll">
        <div className="aw-grid">
          <section className="aw-card aw-medals" aria-label="我的数字">
            <Medal
              tone="sun"
              teen={teen}
              icon={<StarIcon />}
              value={stars ? stars.got : "…"}
              unit={stars && stars.max ? `/ ${stars.max}` : undefined}
              label="闯关星星"
              note={stars ? (stars.passed ? `已经过了 ${stars.passed} 关` : "闯过一关就有星星") : undefined}
            />
            <Medal
              tone="coral"
              teen={teen}
              icon={<Flame days={ach?.streak_days ?? 0} />}
              value={ach ? ach.streak_days : ach === null ? "—" : "…"}
              unit="天"
              label="连续学习"
              note={ach ? (ach.streak_days ? (ach.streak_days >= 7 ? "火越烧越旺！" : "明天也来添把柴") : "今天学一点就点着") : undefined}
            />
            <Medal
              tone="grass"
              teen={teen}
              icon={<PlanetIcon />}
              value={map ? map.totals.mastered : "…"}
              unit={map ? `/ ${map.totals.topics}` : undefined}
              label="点亮的知识点"
              note={map && map.totals.learning ? `还有 ${map.totals.learning} 个正在点亮` : undefined}
            />
          </section>

          <BadgeBook ach={ach} teen={teen} />

          <StickerAlbum album={album} teen={teen} onGo={go} />

          <UnitTrack textbook={textbook} tbLabel={tbLabel} onGo={go} />

          <PunchCalendar report={report} teen={teen} />

          <EnergyBottles map={map} teen={teen} />

          <InterestBubbles report={report} />
        </div>
      </div>

      <Hud>
        <RoundButton label="回到小灯的家" onClick={() => go("/")}>
          <HomeIcon />
        </RoundButton>
        <div className="g-hud-mid">
          <Ribbon title="我的成就" sub={[stage?.name, tbLabel].filter(Boolean).join(" · ") || null} />
        </div>
        <button type="button" className="g-pill aw-report" onClick={() => go("/report")} title="打印学习报告">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
            <path d="M7 9V3h10v6M7 17H4v-6a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v6h-3" />
            <rect x="7" y="14" width="10" height="7" rx="1" />
          </svg>
          <span>学习报告</span>
        </button>
        <StarPill value={stars?.got ?? 0} />
      </Hud>
    </GameRoot>
  );
}

// ---------------------------------------------------------------- 三枚大数字徽章

function Medal({
  tone,
  teen,
  icon,
  value,
  unit,
  label,
  note,
}: {
  tone: "sun" | "coral" | "grass";
  teen: boolean;
  icon: ReactNode;
  value: number | string;
  unit?: string;
  label: string;
  note?: string;
}) {
  const fill = { sun: "#FFC93C", coral: "#FF7A6B", grass: "#5CC46B" }[tone];
  const deep = { sun: "#E9A100", coral: "#D65A4C", grass: "#3A9A49" }[tone];
  const pts: string[] = [];
  for (let i = 0; i < 32; i++) {
    const a = (Math.PI / 16) * i;
    const r = i % 2 ? 41 : 46;
    pts.push(`${(50 + Math.cos(a) * r).toFixed(1)},${(48 + Math.sin(a) * r).toFixed(1)}`);
  }
  return (
    <div className={cn("aw-medal", tone)}>
      <span className="aw-rosette" aria-hidden>
      <svg viewBox="0 0 100 100">
        {!teen && (
          <g>
            <path d="M34 78 L26 99 L36 94 L41 103 L48 82Z" fill={deep} />
            <path d="M66 78 L74 99 L64 94 L59 103 L52 82Z" fill={deep} />
          </g>
        )}
        {teen ? (
          <>
            <circle cx="50" cy="48" r="44" fill="rgba(255,255,255,.04)" stroke="rgba(255,200,112,.45)" strokeWidth="1.5" />
            <circle cx="50" cy="48" r="37" fill="rgba(255,200,112,.1)" />
          </>
        ) : (
          <>
            <polygon points={pts.join(" ")} fill={fill} stroke={deep} strokeWidth="2.5" strokeLinejoin="round" />
            <circle cx="50" cy="48" r="34" fill="#fff" />
            <circle cx="50" cy="48" r="34" fill="none" stroke={fill} strokeWidth="3" strokeDasharray="3 4" opacity=".6" />
          </>
        )}
      </svg>
        <span className="aw-medal-ic">{icon}</span>
      </span>
      <div className="aw-medal-txt">
        <b>
          {value}
          {unit && <small>{unit}</small>}
        </b>
        <span>{label}</span>
        {note && <em>{note}</em>}
      </div>
    </div>
  );
}

function Flame({ days }: { days: number }) {
  const k = 0.62 + Math.min(days, 14) / 14 * 0.38;
  const hot = days >= 7;
  return (
    <svg viewBox="0 0 48 48" className="aw-flame" aria-hidden>
      <g transform={`translate(24 44) scale(${k}) translate(-24 -44)`}>
        <path d="M24 3c3 8 13 13 13 25a13 13 0 0 1-26 0c0-6 3-10 6-13 0 4 2 7 5 8-2-7 0-14 2-20z" fill={hot ? "#ff5a3c" : "#ff8a3c"} />
        <path d="M24 20c2 5 7 8 7 14a7 7 0 0 1-14 0c0-4 2-6 4-8 0 2 1 4 3 4-1-4 0-7 0-10z" fill="#ffd23f" />
        <path d="M24 31c1 2 3 3 3 6a3 3 0 0 1-6 0c0-2 1-3 3-6z" fill="#fff6c8" />
      </g>
      {hot && (
        <g fill="#ffb13c">
          <circle cx="9" cy="14" r="2" />
          <circle cx="40" cy="10" r="1.6" />
          <circle cx="42" cy="22" r="1.2" />
        </g>
      )}
    </svg>
  );
}

function PlanetIcon() {
  return (
    <svg viewBox="0 0 48 48" aria-hidden>
      <ellipse cx="24" cy="25" rx="21" ry="6" fill="none" stroke="#8ee07a" strokeWidth="3" transform="rotate(-18 24 25)" />
      <circle cx="24" cy="24" r="13" fill="#5CC46B" stroke="#3A9A49" strokeWidth="2" />
      <ellipse cx="19" cy="19" rx="4.5" ry="2.6" fill="#fff" opacity=".6" transform="rotate(-30 19 19)" />
      <path d="M8 29 A21 6 0 0 0 40 21" fill="none" stroke="#8ee07a" strokeWidth="3" transform="rotate(-18 24 25)" />
    </svg>
  );
}

// ---------------------------------------------------------------- 徽章贴纸册

const BADGE_LOOK: Record<string, { c: string; d: string; icon: ReactNode }> = {
  "first-quiz": {
    c: "#4FB3FF",
    d: "#1F7FCA",
    icon: <path d="M14 34l3-9 15-15 6 6-15 15zM29 13l6 6" fill="none" stroke="#fff" strokeWidth="3.4" strokeLinejoin="round" strokeLinecap="round" />,
  },
  "perfect-quiz": {
    c: "#FFC93C",
    d: "#E9A100",
    icon: <path d="M10 32l3-16 7 7 4-11 4 11 7-7 3 16z" fill="#fff" stroke="#fff" strokeWidth="2" strokeLinejoin="round" />,
  },
  "streak-3": {
    c: "#FF7A6B",
    d: "#D65A4C",
    icon: <path d="M24 8c2 6 10 9 10 18a10 10 0 0 1-20 0c0-5 3-8 5-10 0 3 1 5 3 6-1-5 0-10 2-14z" fill="#fff" />,
  },
  "streak-7": {
    c: "#FF8A3C",
    d: "#D9651A",
    icon: (
      <>
        <path d="M24 6c3 7 12 10 12 20a12 12 0 0 1-24 0c0-6 3-9 6-12 0 3 1 6 4 7-2-6 0-11 2-15z" fill="#fff" />
        <text x="24" y="34" textAnchor="middle" fontSize="12" fontWeight="900" fill="#D9651A">
          7
        </text>
      </>
    ),
  },
  "five-mastered": {
    c: "#5CC46B",
    d: "#3A9A49",
    icon: (
      <>
        <circle cx="24" cy="24" r="9" fill="#fff" />
        <ellipse cx="24" cy="24" rx="16" ry="5" fill="none" stroke="#fff" strokeWidth="3" transform="rotate(-20 24 24)" />
      </>
    ),
  },
  explorer: {
    c: "#B36BFF",
    d: "#8446CC",
    icon: (
      <>
        <circle cx="24" cy="24" r="13" fill="none" stroke="#fff" strokeWidth="3" />
        <path d="M24 13l4 11-4 11-4-11z" fill="#fff" />
      </>
    ),
  },
  "story-lover": {
    c: "#FF6FB5",
    d: "#D2468C",
    icon: <path d="M24 15c-4-3-9-3-13-1v19c4-2 9-2 13 1 4-3 9-3 13-1V14c-4-2-9-2-13 1zM24 15v19" fill="none" stroke="#fff" strokeWidth="3" strokeLinejoin="round" />,
  },
  coder: {
    c: "#2EC4B6",
    d: "#16867c",
    icon: <path d="M18 16l-8 8 8 8M30 16l8 8-8 8M27 12l-6 24" fill="none" stroke="#fff" strokeWidth="3.4" strokeLinecap="round" strokeLinejoin="round" />,
  },
};
const BADGE_DEFAULT = { c: "#FFC93C", d: "#E9A100", icon: <path d="M24 8l4.6 9.4 10.4 1.5-7.5 7.3 1.8 10.3L24 31.6l-9.3 4.9 1.8-10.3-7.5-7.3 10.4-1.5z" fill="#fff" /> };

function md(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "" : `${d.getMonth() + 1} 月 ${d.getDate()} 日`;
}

function BadgeBook({ ach, teen }: { ach: LearnerAchievements | null | undefined; teen: boolean }) {
  const badges = ach?.badges ?? [];
  const earned = badges.filter((b) => b.earned || b.earned_at).length;
  return (
    <section className="aw-card aw-badges" aria-labelledby="aw-badges-title">
      {!teen && <i className="aw-tape" aria-hidden />}
      <h2 id="aw-badges-title">
        成就徽章
        {ach && (
          <small>
            已收集 <b>{earned}</b> / {badges.length}
          </small>
        )}
      </h2>
      {ach === undefined ? (
        <p className="aw-empty">正在翻贴纸册…</p>
      ) : ach === null ? (
        <p className="aw-empty">贴纸册暂时打不开，等一下再来看。</p>
      ) : badges.length === 0 ? (
        <p className="aw-empty">还没有可以收集的徽章。</p>
      ) : (
        <ul className="aw-stickers">
          {badges.map((b) => (
            <Sticker key={b.id} b={b} teen={teen} />
          ))}
        </ul>
      )}
    </section>
  );
}

function Sticker({ b, teen }: { b: Badge; teen: boolean }) {
  const on = !!(b.earned || b.earned_at);
  const look = BADGE_LOOK[b.id] ?? BADGE_DEFAULT;
  const tilt = on ? Math.round((hash01(b.id, 7) - 0.5) * 16) : 0;
  const prog = !on && b.progress && b.progress.target > 0 ? b.progress : null;
  const frac = prog ? Math.max(0, Math.min(1, prog.current / prog.target)) : 0;
  return (
    <li className={cn("aw-sticker", on ? "on" : "off")}>
      <span className="aw-sticker-pic" style={{ transform: `rotate(${tilt}deg)` }} aria-hidden>
        {prog && (
          <span className="aw-prog">
            {prog.current} / {prog.target}
          </span>
        )}
        <svg viewBox="0 0 48 48">
          {teen ? (
            <>
              <circle cx="24" cy="24" r="22" fill={on ? "rgba(255,200,112,.14)" : "none"} stroke={on ? look.c : "rgba(255,255,255,.25)"} strokeWidth={on ? 2 : 1.5} strokeDasharray={on ? undefined : "3 3"} />
              <g transform="translate(9.6 9.6) scale(.6)" opacity={on ? 1 : 0.25} style={{ filter: on ? `drop-shadow(0 0 4px ${look.c})` : undefined }}>
                {recolor(look.icon, on ? look.c : "#fff", "#0e1a24")}
              </g>
            </>
          ) : (
            <>
              <circle cx="24" cy="24" r="22" fill={on ? look.c : "#e9e1cd"} />
              <circle cx="24" cy="24" r="22" fill="none" stroke={on ? look.d : "#cfc5ad"} strokeWidth="2" strokeDasharray={on ? undefined : "3 3"} />
              <circle cx="24" cy="24" r="17" fill="none" stroke="#fff" strokeOpacity={on ? 0.45 : 0} strokeWidth="1.5" strokeDasharray="2 3" />
              <g opacity={on ? 1 : 0.55}>{on ? look.icon : recolor(look.icon, "#d4c9ae")}</g>
              {on && <ellipse cx="16" cy="13" rx="6" ry="3" fill="#fff" opacity=".45" transform="rotate(-30 16 13)" />}
            </>
          )}
          {prog && frac > 0 && (
            <circle
              cx="24"
              cy="24"
              r="22"
              fill="none"
              stroke={teen ? "var(--g-amber-l)" : look.c}
              strokeWidth={teen ? 2 : 3}
              strokeLinecap="round"
              pathLength={100}
              strokeDasharray={`${(frac * 100).toFixed(1)} 100`}
              transform="rotate(-90 24 24)"
              className="aw-prog-arc"
            />
          )}
        </svg>
      </span>
      <b>{b.title}</b>
      <small>{on ? (b.earned_at ? `${md(b.earned_at)} 得到` : "已得到") : b.desc}</small>
      {!on && <span className="sr-only">{prog ? `还没得到，进度 ${prog.current} / ${prog.target}` : "还没得到"}</span>}
    </li>
  );
}

/** 把图标里的颜色统一换成一种（剪影 / teen 线条）；图标里的文字（如"7"）换成 textColor */
function recolor(node: ReactNode, color: string, textColor = color): ReactNode {
  return Children.map(node, (child) => {
    if (!isValidElement(child)) return child;
    const el = child as ReactElement<{ fill?: string; stroke?: string; children?: ReactNode }>;
    if (el.type === "text") return cloneElement(el, { fill: textColor });
    const patch: { fill?: string; stroke?: string; children?: ReactNode } = {};
    if (typeof el.props.fill === "string" && el.props.fill !== "none") patch.fill = color;
    if (typeof el.props.stroke === "string" && el.props.stroke !== "none") patch.stroke = color;
    if (el.props.children !== undefined && typeof el.props.children !== "string") patch.children = recolor(el.props.children, color, textColor);
    return cloneElement(el, patch);
  });
}

// ---------------------------------------------------------------- 闯关贴纸册（每课一张）

const STICKER_TONES: [string, string][] = [
  ["#FFC93C", "#D99400"],
  ["#4FB3FF", "#1F7FCA"],
  ["#FF7A6B", "#D65A4C"],
  ["#5CC46B", "#3A9A49"],
  ["#B36BFF", "#8446CC"],
  ["#FF9F43", "#D9701A"],
  ["#2EC4B6", "#16867c"],
  ["#FF6FB5", "#D2468C"],
];

/** 贴纸外形（48×48）：圆、花边、星芒、盾、六边形，按贴纸 id 固定挑一种 */
function stickerShape(id: string): string {
  const k = Math.floor(hash01(id, 3) * 5);
  if (k === 0) return "M24 2a22 22 0 1 1 0 44a22 22 0 1 1 0-44z";
  if (k === 3) return "M24 2l19 6v14c0 12-8 20-19 24C13 42 5 34 5 22V8z";
  if (k === 4) return "M24 2l19.5 11v22L24 46 4.5 35V13z";
  const n = k === 1 ? 12 : 10;
  const [ro, ri] = k === 1 ? [23, 19.5] : [23.5, 16.5];
  const pts: string[] = [];
  for (let i = 0; i < n * 2; i++) {
    const a = (Math.PI / n) * i - Math.PI / 2;
    const r = i % 2 ? ri : ro;
    pts.push(`${(24 + Math.cos(a) * r).toFixed(2)} ${(24 + Math.sin(a) * r).toFixed(2)}`);
  }
  return `M${pts.join("L")}z`;
}

/** 课号压成贴纸上的短号："第16课" → "16"、"2.3" → "2.3"、其它取前 3 个字 */
function shortNo(num: string): string {
  const m = num.match(/\d+(?:\.\d+)?/);
  return m ? m[0] : num.slice(0, 3);
}

function StickerAlbum({ album, teen, onGo }: { album: LearnerStickers | null | undefined; teen: boolean; onGo: (h: string) => void }) {
  const groups = useMemo(() => {
    const out: { unit: string; label: string; items: LessonSticker[] }[] = [];
    for (const s of album?.stickers ?? []) {
      const last = out[out.length - 1];
      if (last && last.unit === s.unit_id) last.items.push(s);
      else out.push({ unit: s.unit_id, label: s.unit_number || s.unit_title || "", items: [s] });
    }
    return out;
  }, [album]);
  // 这本书还没有专属场景课（没有贴纸）或接口拿不到：整块不显示
  if (album === null || (album && album.total === 0)) return null;
  return (
    <section className="aw-card aw-album" aria-labelledby="aw-album-title">
      <h2 id="aw-album-title">
        闯关贴纸册
        {album && (
          <small>
            已贴上 <b>{album.earned}</b> / {album.total}
          </small>
        )}
      </h2>
      {!album ? (
        <p className="aw-empty">正在翻贴纸册…</p>
      ) : (
        <ol className="aw-album-strip">
          {groups.map((g) => (
            <li key={g.unit} className="aw-album-unit">
              {groups.length > 1 && g.label && <span className="aw-album-ulabel">{g.label}</span>}
              <ul>
                {g.items.map((s) => (
                  <LessonStickerItem key={`${s.lesson_id}-${s.id}`} s={s} teen={teen} onGo={onGo} />
                ))}
              </ul>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}

function LessonStickerItem({ s, teen, onGo }: { s: LessonSticker; teen: boolean; onGo: (h: string) => void }) {
  const on = s.earned;
  const [c, d] = STICKER_TONES[Math.floor(hash01(s.id, 5) * STICKER_TONES.length)];
  const tilt = on ? Math.round((hash01(s.id, 9) - 0.5) * 18) : 0;
  const shape = stickerShape(s.id);
  const no = shortNo(s.lesson_number);
  const fs = no.length >= 3 ? 14 : 17;
  return (
    <li className={cn("aw-lsticker", on ? "on" : "off")}>
      <button
        type="button"
        onClick={() => onGo(`/course?unit=${encodeURIComponent(s.unit_id)}`)}
        title={`${s.lesson_number} ${s.lesson_title}：${on ? `已得到「${s.title}」${s.earned_at ? `（${md(s.earned_at)}）` : ""}` : "过了这一关就能得到"}`}
        aria-label={`${s.title}，${s.lesson_number} ${s.lesson_title}，${on ? `已得到，${s.stars} 颗星` : "还没得到"}`}
      >
        <span className="aw-lsticker-pic" style={{ transform: `rotate(${tilt}deg)` }} aria-hidden>
          <svg viewBox="-3 -3 54 54">
            {teen ? (
              <>
                <path d={shape} fill={on ? "rgba(255,200,112,.12)" : "rgba(255,255,255,.03)"} stroke={on ? c : "rgba(255,255,255,.22)"} strokeWidth={on ? 2 : 1.4} strokeDasharray={on ? undefined : "3 3"} strokeLinejoin="round" style={{ filter: on ? `drop-shadow(0 0 4px ${c})` : undefined }} />
                <text x="24" y="24" dy=".36em" textAnchor="middle" fontSize={fs - 1} fontWeight="700" fill={on ? "#fff" : "rgba(255,255,255,.3)"}>
                  {no}
                </text>
              </>
            ) : (
              <>
                {on && <path d={shape} fill="#fff" stroke="#fff" strokeWidth="6" strokeLinejoin="round" />}
                <path d={shape} fill={on ? c : "#e9e1cd"} stroke={on ? d : "#cfc5ad"} strokeWidth="2" strokeDasharray={on ? undefined : "3 3"} strokeLinejoin="round" />
                {on && <ellipse cx="16" cy="12" rx="7" ry="3.2" fill="#fff" opacity=".45" transform="rotate(-30 16 12)" />}
                <text x="24" y="24" dy=".36em" textAnchor="middle" fontSize={fs} fontWeight="900" fill={on ? "#fff" : "#c9bea4"} stroke={on ? d : "none"} strokeWidth={on ? 3 : 0} paintOrder="stroke" strokeLinejoin="round">
                  {no}
                </text>
              </>
            )}
          </svg>
        </span>
        <b>{s.title}</b>
        {on ? (
          <span className="aw-lsticker-stars" aria-hidden>
            {[0, 1, 2].map((i) => (
              <StarIcon key={i} on={i < s.stars} />
            ))}
          </span>
        ) : (
          <small>{s.lesson_number}</small>
        )}
      </button>
    </li>
  );
}

// ---------------------------------------------------------------- 各单元闯关

function UnitTrack({ textbook, tbLabel, onGo }: { textbook: Textbook | null; tbLabel: string; onGo: (h: string) => void }) {
  // 当前关：整本书第一个没过关的已收录课
  const currentId = useMemo(() => {
    for (const u of textbook?.units ?? []) for (const l of u.lessons) if (l.topics.length && !lessonPassed(l)) return l.id;
    return null;
  }, [textbook]);
  return (
    <section className="aw-card aw-units" aria-labelledby="aw-units-title">
      <h2 id="aw-units-title">
        各单元闯关
        {tbLabel && <small>{tbLabel}</small>}
      </h2>
      {!textbook ? (
        <p className="aw-empty">正在打开教材…</p>
      ) : (
        <ul className="aw-unit-list">
          {textbook.units.map((u) => {
            const mapped = u.lessons.filter((l) => l.topics.length);
            const max = u.stars_max ?? mapped.length * 3;
            const got = u.stars ?? 0;
            const passed = mapped.filter((l) => lessonPassed(l)).length;
            return (
              <li key={u.id}>
                <button type="button" onClick={() => onGo(`/course?unit=${encodeURIComponent(u.id)}`)} aria-label={`${u.number} ${u.title}：星星 ${got}/${max}，过关 ${passed}/${mapped.length}，去闯关地图`}>
                  <span className="aw-unit-no">{u.number}</span>
                  <span className="aw-unit-name">{u.title}</span>
                  <span className="aw-unit-bar" aria-hidden>
                    <i style={{ width: `${max ? (got / max) * 100 : 0}%` }} />
                  </span>
                  <span className="aw-unit-stars" aria-hidden>
                    <StarIcon on={got > 0} />
                    {max ? `${got}/${max}` : "—"}
                  </span>
                  <span className="aw-dots" aria-hidden>
                    {u.lessons.map((l) => {
                      const st = !l.topics.length ? "na" : lessonPassed(l) ? "pass" : l.id === currentId ? "cur" : "todo";
                      return <i key={l.id} className={st} title={`${l.number} ${l.title}`} />;
                    })}
                  </span>
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}

// ---------------------------------------------------------------- 知识能量瓶

function EnergyBottles({ map, teen }: { map: ReturnType<typeof useCourse.getState>["map"]; teen: boolean }) {
  return (
    <section className="aw-card aw-bottles" aria-labelledby="aw-bottles-title">
      <h2 id="aw-bottles-title">
        知识能量瓶
        <small>{teen ? "各模块平均掌握度" : "学得越多，瓶子越满"}</small>
      </h2>
      {!map ? (
        <p className="aw-empty">正在装能量…</p>
      ) : (
        <ul className="aw-bottle-row">
          {map.chapters.map((ch, i) => {
            const n = ch.topics.length;
            const avg = n ? ch.topics.reduce((s, t) => s + (t.mastery || 0), 0) / n : 0;
            const lit = ch.topics.filter((t) => t.mastery >= 0.6).length;
            const c = moduleColor(i, teen ? "teen" : "kid");
            const level = 8 + 52 * Math.min(1, avg); // 液面高度（瓶身 60）
            const pct = Math.round(avg * 100);
            return (
              <li key={ch.id} title={`${ch.title}：平均掌握度 ${pct}%，已掌握 ${lit}/${n}`}>
                <svg viewBox="0 0 48 84" className="aw-bottle" role="img" aria-label={`${ch.title} 平均掌握度 ${pct}%`}>
                  <defs>
                    <clipPath id={`aw-bt-${i}`}>
                      <path d="M17 14h14v8c8 3 13 9 13 18v32a8 8 0 0 1-8 8H12a8 8 0 0 1-8-8V40c0-9 5-15 13-18z" />
                    </clipPath>
                  </defs>
                  <rect x="15" y="4" width="18" height="10" rx="3" fill={teen ? "#6b5a44" : "#c9935a"} />
                  <path d="M17 14h14v8c8 3 13 9 13 18v32a8 8 0 0 1-8 8H12a8 8 0 0 1-8-8V40c0-9 5-15 13-18z" fill={teen ? "rgba(255,255,255,.05)" : "#fff"} />
                  <g clipPath={`url(#aw-bt-${i})`}>
                    <path className="aw-liquid" d={`M-8 ${80 - level} q7 -4 14 0 t14 0 t14 0 t14 0 t14 0 V90 H-8z`} fill={c.base} opacity={teen ? 0.85 : 1} />
                    {avg > 0.05 && (
                      <g fill="#fff" opacity=".55">
                        <circle cx="14" cy={Math.min(74, 86 - level)} r="2" />
                        <circle cx="30" cy={Math.min(70, 90 - level)} r="1.4" />
                      </g>
                    )}
                  </g>
                  <path d="M17 14h14v8c8 3 13 9 13 18v32a8 8 0 0 1-8 8H12a8 8 0 0 1-8-8V40c0-9 5-15 13-18z" fill="none" stroke={teen ? "rgba(255,255,255,.35)" : c.dark} strokeWidth={teen ? 1.4 : 2.6} />
                  <path d="M9 42v26" stroke="#fff" strokeWidth="3" strokeLinecap="round" opacity={teen ? 0.18 : 0.6} />
                </svg>
                <b>
                  {ch.title}
                  <small>
                    {lit}/{n}
                  </small>
                </b>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}

// ---------------------------------------------------------------- 打卡日历

function PunchCalendar({ report, teen }: { report: Report30 | null | undefined; teen: boolean }) {
  const days = useMemo(() => {
    if (!report) return [];
    if (report.calendar?.length) return report.calendar;
    return report.daily.map((d) => ({ date: d.date, count: d.events }));
  }, [report]);
  const max = Math.max(1, ...days.map((d) => d.count));
  const active = days.filter((d) => d.count > 0).length;
  const today = days.length ? days[days.length - 1].date : "";
  return (
    <section className="aw-card aw-cal" aria-labelledby="aw-cal-title">
      <h2 id="aw-cal-title">
        打卡日历
        {report && (
          <small>
            近 30 天学了 <b>{active}</b> 天
          </small>
        )}
      </h2>
      {report === undefined ? (
        <p className="aw-empty">正在翻日历…</p>
      ) : !days.length ? (
        <p className="aw-empty">日历暂时拿不到。</p>
      ) : (
        <ol className="aw-days" role="img" aria-label={`近 ${days.length} 天学了 ${active} 天`}>
          {days.map((d) => {
            const lv = d.count > 0 ? Math.min(4, Math.max(1, Math.ceil((d.count / max) * 4))) : 0;
            const day = Number(d.date.slice(8, 10));
            return (
              <li key={d.date} className={cn(`lv${lv}`, d.date === today && "today")} title={`${d.date.slice(5)}：${d.count ? `学了 ${d.count} 次` : "没有学习"}`}>
                {lv > 0 ? teen ? <MiniFlame /> : <StarIcon /> : <span>{day}</span>}
              </li>
            );
          })}
        </ol>
      )}
    </section>
  );
}

function MiniFlame() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden>
      <path d="M12 2c1.5 4 6.5 6.5 6.5 12.5a6.5 6.5 0 0 1-13 0c0-3 1.5-5 3-6.5 0 2 1 3.5 2.5 4-1-3.5 0-7 1-10z" fill="#ffb13c" />
      <path d="M12 11c1 2.5 3.5 4 3.5 7a3.5 3.5 0 0 1-7 0c0-2 1-3 2-4 0 1 .5 2 1.5 2-.5-2 0-3.5 0-5z" fill="#ffe08a" />
    </svg>
  );
}

// ---------------------------------------------------------------- 兴趣气泡

function InterestBubbles({ report }: { report: Report30 | null | undefined }) {
  const items = useMemo(() => {
    const src = report?.interests ?? null;
    const list = [...(src?.topics ?? []).map((x) => ({ x, mode: false })), ...(src?.modalities ?? []).map((x) => ({ x, mode: true }))]
      .map(({ x, mode }) => ({ label: interestText(x), n: interestCount(x) ?? 1, mode }))
      .filter((x) => x.label)
      .sort((a, b) => b.n - a.n)
      .slice(0, 7);
    return list;
  }, [report]);
  const max = Math.max(1, ...items.map((i) => i.n));
  const tones = ["#FFC93C", "#4FB3FF", "#FF7A6B", "#5CC46B", "#B36BFF", "#FF9F43", "#2EC4B6"];
  return (
    <section className="aw-card aw-int" aria-labelledby="aw-int-title">
      <h2 id="aw-int-title">我最喜欢</h2>
      {report === undefined ? (
        <p className="aw-empty">…</p>
      ) : items.length === 0 ? (
        <div className="aw-int-empty">
          <span aria-hidden>
            <LampFigure />
          </span>
          <p>多问问小灯、点名想玩的方式（看动画、考考我），这里会冒出你最喜欢的泡泡。</p>
        </div>
      ) : (
        <div className="aw-bubbles">
          {items.map((it, i) => {
            const size = 54 + 46 * Math.sqrt(it.n / max);
            return (
              <span
                key={`${it.label}-${i}`}
                className={cn("aw-bubble", it.mode && "mode")}
                style={{ width: size, height: size, ["--tone" as string]: tones[i % tones.length], fontSize: Math.max(12, Math.min(16, size / 6)) }}
                title={`${it.label} · ${it.n} 次`}
              >
                {it.label}
                <small>×{it.n}</small>
              </span>
            );
          })}
        </div>
      )}
    </section>
  );
}

// ---------------------------------------------------------------- 彩纸（kid 背景装饰）

function Confetti() {
  const bits = Array.from({ length: 46 }, (_, i) => {
    const x = hash01(`cf${i}`, 1) * 100;
    const y = hash01(`cf${i}`, 2) * 100;
    const r = Math.round(hash01(`cf${i}`, 3) * 180);
    const c = ["#FFC93C", "#4FB3FF", "#FF7A6B", "#5CC46B", "#B36BFF"][i % 5];
    const kind = i % 3;
    return { x, y, r, c, kind };
  });
  return (
    <svg className="aw-confetti" viewBox="0 0 100 100" preserveAspectRatio="none">
      {bits.map((b, i) =>
        b.kind === 0 ? (
          <rect key={i} x={b.x} y={b.y} width="1.1" height="0.5" fill={b.c} transform={`rotate(${b.r} ${b.x} ${b.y})`} opacity=".55" />
        ) : b.kind === 1 ? (
          <ellipse key={i} cx={b.x} cy={b.y} rx=".35" ry=".6" fill={b.c} opacity=".45" />
        ) : (
          <path key={i} d={`M${b.x} ${b.y} q.4 -.6 .8 0 t.8 0`} stroke={b.c} strokeWidth=".18" fill="none" opacity=".5" transform={`rotate(${b.r} ${b.x} ${b.y})`} />
        ),
      )}
    </svg>
  );
}
