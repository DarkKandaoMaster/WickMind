"use client";

// 方格纸共用件（照 docs/归档/界面重设计-dc源文件/Main.dc.html 的写法）：进度条、环形进度、开关、页头、小灯卡片、对勾、步骤方块、
// 头像、数据卡、空态（可带小灯插画）。
// 按钮 / 芯片 / 面板 / 输入框是 globals.css 里的 .btn(.btn-lg) / .chip / .panel / .field(.field-lg) 类，这里不再包一层；
// 可点卡片加 .card-hover，新出现的块加 .fade-in，字号用 fs-12 / 14 / 16 / 20 / 28 / 36。

import type { ReactNode } from "react";
import type { LearnerReport } from "@/lib/api";
import { Mascot, type MascotState } from "@/components/mascot";
import { cn } from "@/lib/utils";

/** 进度条：高 6、圆角 3，底 track、填充琥珀；value 0～1 */
export function ProgressBar({ value, className, label }: { value: number; className?: string; label?: string }) {
  const v = Math.max(0, Math.min(1, Number.isFinite(value) ? value : 0));
  return (
    <div
      className={cn("h-1.5 min-w-0 flex-1 overflow-hidden rounded-[3px] bg-track", className)}
      role={label ? "img" : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
    >
      <div className="h-full bg-amber transition-[width] duration-500" style={{ width: `${Math.round(v * 100)}%` }} />
    </div>
  );
}

/** 开关 38×22：开 = 琥珀底白钮在右；关 = btn-line 底白钮在左 */
export function Toggle({
  on,
  onChange,
  label,
  disabled,
}: {
  on: boolean;
  onChange: (next: boolean) => void;
  label: string;
  disabled?: boolean;
}) {
  return (
    <button
      type="button"
      aria-pressed={on}
      aria-label={label}
      title={label}
      disabled={disabled}
      onClick={() => onChange(!on)}
      className={cn(
        "relative inline-block h-[22px] w-[38px] shrink-0 cursor-pointer rounded-[11px] border-0 p-0 transition-colors disabled:cursor-default disabled:opacity-60",
        on ? "bg-amber" : "bg-btn-line",
      )}
    >
      <span
        className="absolute top-[2px] size-[18px] rounded-full bg-white transition-[left] duration-150"
        style={{ left: on ? 18 : 2 }}
        aria-hidden
      />
    </button>
  );
}

/** 页头：等宽小标（"第 5 章"）+ 28/700 标题（手机 20）+ 14 次文字 + 右侧按钮 */
export function PageHead({
  kicker,
  title,
  sub,
  actions,
  className,
}: {
  kicker?: ReactNode;
  title: ReactNode;
  sub?: ReactNode;
  actions?: ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("flex flex-wrap items-end gap-4", className)}>
      <div className="flex min-w-0 flex-col gap-1.5">
        {kicker && <div className="font-mono text-[13px] text-ink-2">{kicker}</div>}
        <h1 className="fs-20 md:fs-28 m-0 font-bold">{title}</h1>
        {sub && <div className="text-[14px] text-ink-2">{sub}</div>}
      </div>
      {actions && <div className="ml-auto flex flex-wrap gap-2">{actions}</div>}
    </div>
  );
}

/** 区块标题：14/700 + 右侧等宽计数 */
export function SectionHead({ title, count, aside, id }: { title: ReactNode; count?: ReactNode; aside?: ReactNode; id?: string }) {
  return (
    <div className="flex flex-wrap items-center gap-2.5">
      <h2 id={id} className="m-0 text-[14px] font-bold">
        {title}
      </h2>
      {count !== undefined && count !== null && <span className="font-mono text-[12px] text-ink-2">{count}</span>}
      {aside && <span className="ml-auto">{aside}</span>}
    </div>
  );
}

/** 小灯卡片：墨色底白字（"小灯" + 一段话 + 琥珀主按钮 / 透明描边次按钮） */
export function LampCard({ title = "小灯", children, actions, className }: { title?: string; children: ReactNode; actions?: ReactNode; className?: string }) {
  return (
    <section aria-label={title} className={cn("flex flex-col gap-2 rounded-lg bg-ink p-4 text-white", className)}>
      <div className="flex items-center gap-2 text-[14px] font-bold">
        <Mascot size={18} onDark />
        {title}
      </div>
      <div className="m-0 text-[13px] leading-[1.6] text-on-ink-2">{children}</div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </section>
  );
}

/** 琥珀对勾（已完成 / 已学完） */
export function CheckMark({ size = 14, className, label }: { size?: number; className?: string; label?: string }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="var(--amber)"
      strokeWidth="3"
      className={cn("shrink-0", className)}
      {...(label ? { role: "img", "aria-label": label } : { "aria-hidden": true })}
    >
      <path d="M5 12.5l4.5 4.5L19 7" />
    </svg>
  );
}

/** 步骤方块：做完的墨色实心，没做的白底细边（节页"第 2 / 5 步"） */
export function StepSquares({ done, total, size = 14 }: { done: number; total: number; size?: number }) {
  return (
    <div role="img" aria-label={`已完成 ${done} 步，共 ${total} 步`} className="flex gap-1">
      {Array.from({ length: total }, (_, i) => (
        <span
          key={i}
          className={cn("box-border rounded-[3px]", i < done ? "bg-ink" : "border border-line bg-panel")}
          style={{ width: size, height: size }}
        />
      ))}
    </div>
  );
}

/** 手机上的步骤短条（琥珀 = 完成） */
export function StepBars({ done, total }: { done: number; total: number }) {
  return (
    <div role="img" aria-label={`已完成 ${done} 步，共 ${total} 步`} className="flex gap-1">
      {Array.from({ length: total }, (_, i) => (
        <span key={i} className={cn("h-1.5 w-[18px] rounded-[2px]", i < done ? "bg-amber" : "bg-track")} />
      ))}
    </div>
  );
}

/** 头像圆：墨色底白字，取名字第一个字 */
export function Avatar({ name, size = 28 }: { name: string; size?: number }) {
  return (
    <span
      className="inline-flex shrink-0 items-center justify-center rounded-full bg-ink font-bold text-white"
      style={{ width: size, height: size, fontSize: Math.round(size * 0.46) }}
      aria-hidden
    >
      {(name || "?").trim().slice(0, 1)}
    </span>
  );
}

/**
 * 空态 / 提示。默认是浅灰块里一段灰字；传 mascot（小灯状态）就变成"小灯插画 + 标题 + 一句引导 + 按钮"的引导卡。
 * 引导卡不自带边框，放进 .panel 里或给 className="panel"。
 */
export function EmptyNote({
  children,
  className,
  mascot,
  title,
  actions,
  mascotSize = 56,
}: {
  children?: ReactNode;
  className?: string;
  mascot?: MascotState | true;
  title?: ReactNode;
  actions?: ReactNode;
  mascotSize?: number;
}) {
  if (!mascot) {
    return <div className={cn("rounded-md bg-bg px-4 py-6 text-center text-[13px] leading-[1.7] text-ink-2", className)}>{children}</div>;
  }
  return (
    <div className={cn("flex flex-col items-center gap-3 rounded-lg px-5 py-7 text-center", className)}>
      <Mascot size={mascotSize} state={mascot === true ? "idle" : mascot} />
      {title && <div className="fs-16 font-bold text-ink">{title}</div>}
      {children && <div className="max-w-[420px] text-[13px] leading-[1.7] text-ink-2">{children}</div>}
      {actions && <div className="mt-1 flex flex-wrap justify-center gap-2">{actions}</div>}
    </div>
  );
}

/** 环形进度：底 track、填充琥珀；中间放任意内容（默认百分比）。value 0～1 */
export function Ring({
  value,
  size = 44,
  stroke = 4,
  label,
  children,
  className,
}: {
  value: number;
  size?: number;
  stroke?: number;
  label?: string;
  children?: ReactNode;
  className?: string;
}) {
  const v = Math.max(0, Math.min(1, Number.isFinite(value) ? value : 0));
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  const pct = Math.round(v * 100);
  return (
    <span
      className={cn("relative inline-flex shrink-0 items-center justify-center", className)}
      style={{ width: size, height: size }}
      role="img"
      aria-label={label ?? `掌握度 ${pct}%`}
    >
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} aria-hidden className="-rotate-90">
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="var(--track)" strokeWidth={stroke} />
        {v > 0 && (
          <circle
            cx={size / 2}
            cy={size / 2}
            r={r}
            fill="none"
            stroke="var(--amber)"
            strokeWidth={stroke}
            strokeLinecap="round"
            strokeDasharray={`${c * v} ${c}`}
            className="transition-[stroke-dasharray] duration-500"
          />
        )}
      </svg>
      <span className="absolute flex flex-col items-center leading-none" aria-hidden>
        {children ?? <span className="font-mono text-[11px] text-ink-2">{pct}%</span>}
      </span>
    </span>
  );
}

/** 数据卡：小标签 + 大数字（等宽 28）+ 单位 + 一行备注；icon 放右上角 */
export function StatCard({
  label,
  value,
  unit,
  note,
  icon,
  className,
}: {
  label: ReactNode;
  value: ReactNode;
  unit?: ReactNode;
  note?: ReactNode;
  icon?: ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("panel flex min-w-0 flex-col gap-1.5 px-4 py-3.5 md:px-5 md:py-4", className)}>
      <div className="flex items-center gap-2 text-[12px] text-ink-2">
        <span className="min-w-0 flex-1 truncate">{label}</span>
        {icon && <span className="flex shrink-0 items-center text-ink-2" aria-hidden>{icon}</span>}
      </div>
      <div className="flex items-baseline gap-1">
        <span className="fs-28 font-mono font-bold text-ink">{value}</span>
        {unit && <span className="text-[13px] text-ink-2">{unit}</span>}
      </div>
      {note && <div className="truncate text-[12px] text-ink-2">{note}</div>}
    </div>
  );
}

/** 加载占位 */
export function Skeleton({ className }: { className?: string }) {
  return <div className={cn("rounded-lg shimmer", className)} aria-hidden />;
}

/** 错误条（不用红色大块：浅错底 + 错色字只用于"出错"） */
export function ErrorLine({ children }: { children: ReactNode }) {
  return <p className="m-0 rounded-md bg-bad-soft px-3 py-2 text-[13px] text-bad">{children}</p>;
}

/** 未开放的节：小锁 */
export function LockIcon() {
  return (
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="var(--ink-2)" strokeWidth="1.8" aria-hidden>
      <rect x="5" y="11" width="14" height="10" rx="2" />
      <path d="M8 11V7a4 4 0 0 1 8 0v4" />
    </svg>
  );
}

// ---------------------------------------------------------------- 学习数据小部件（进度页 / 报告页共用）

// 报告接口比赛版新加的两个字段（lib/api.ts 的 LearnerReport 还没声明，按可选读；进度页与报告页共用）
export type InterestItem = string | { id?: string; title?: string; label?: string; count?: number };
export interface ReportExtras {
  interests?: { topics?: InterestItem[]; modalities?: InterestItem[] } | null;
  calendar?: { date: string; count: number }[] | null;
}

/** 学习方式 id → 展示名（后端给了 label 就用后端的） */
const MODE_LABEL: Record<string, string> = {
  chat: "对话问答",
  voice: "语音",
  animation: "动画演示",
  storybook: "绘本",
  game: "练习",
  codelab: "编程",
  material: "讲义",
};

export function interestText(x: InterestItem): string {
  if (typeof x === "string") return MODE_LABEL[x] ?? x;
  return x.title ?? x.label ?? (x.id ? (MODE_LABEL[x.id] ?? x.id) : "");
}

export function interestCount(x: InterestItem): number | null {
  return typeof x === "string" ? null : typeof x.count === "number" ? x.count : null;
}

/** 学习日历：GitHub 式一列一周、周一在上；格子颜色按学习次数分五档 */

/** 学习次数 → 0～4 档（0 = 没学；1～4 按当期最大值的四分位） */
function heatLevel(n: number, max: number): number {
  if (n <= 0 || max <= 0) return 0;
  return Math.min(4, Math.max(1, Math.ceil((n / max) * 4)));
}
/** 日历热力五档：0 = 轨道浅灰，1～4 = 墨色由浅到深 */
export const HEAT_LEVELS = [
  "var(--track)",
  "color-mix(in srgb, var(--ink) 22%, transparent)",
  "color-mix(in srgb, var(--ink) 42%, transparent)",
  "color-mix(in srgb, var(--ink) 66%, transparent)",
  "color-mix(in srgb, var(--ink) 92%, transparent)",
];

export function calendarDays(report: (LearnerReport & ReportExtras) | null): { date: string; count: number }[] {
  if (!report) return [];
  if (report.calendar?.length) return report.calendar;
  return report.daily.map((d) => ({ date: d.date, count: d.events }));
}

export function HeatCalendar({ days, cell = 18 }: { days: { date: string; count: number }[]; cell?: number }) {
  const max = Math.max(0, ...days.map((d) => d.count));
  // 周一在第一行：首日前面补空格
  const first = days[0] ? new Date(`${days[0].date}T00:00:00`) : null;
  const lead = first ? (first.getDay() + 6) % 7 : 0;
  const cells: ({ date: string; count: number } | null)[] = [...Array.from({ length: lead }, () => null), ...days];
  const gap = 4;
  return (
    <div className="flex gap-2">
      <div className="flex flex-col text-[11px] text-ink-2" style={{ gap, paddingTop: 0 }} aria-hidden>
        {["一", "", "三", "", "五", "", "日"].map((w, i) => (
          <span key={i} className="flex items-center" style={{ height: cell }}>
            {w}
          </span>
        ))}
      </div>
      <div className="grid grid-flow-col" style={{ gridTemplateRows: `repeat(7, ${cell}px)`, gap }} role="img" aria-label={`近 ${days.length} 天学习日历，有学习的 ${days.filter((d) => d.count > 0).length} 天`}>
        {cells.map((d, i) =>
          d ? (
            <span
              key={d.date}
              title={`${d.date.slice(5)}：${d.count ? `${d.count} 次学习` : "没有学习"}`}
              className="rounded-[3px]"
              style={{ width: cell, height: cell, background: HEAT_LEVELS[heatLevel(d.count, max)] }}
            />
          ) : (
            <span key={`pad-${i}`} style={{ width: cell, height: cell }} />
          ),
        )}
      </div>
    </div>
  );
}
