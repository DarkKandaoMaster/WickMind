// 掌握度环：灰轨道（--border）+ 学段主色弧线，从 12 点方向顺时针。
// 尺寸约定：16 顶栏本章各节 / 18 地图节行 / 40 首页三卡 / 52 掌握度卡。0 且 dashedWhenEmpty 时画虚线圈（"未开始"）。

import { cn } from "@/lib/utils";

interface Props {
  value: number;
  size?: number;
  stroke?: number;
  /** 0 时画 2px 虚线圈（首页"下一节 · 未开始"） */
  dashedWhenEmpty?: boolean;
  className?: string;
  title?: string;
}

export function Ring({ value, size = 18, stroke = 3, dashedWhenEmpty, className, title }: Props) {
  const v = Math.max(0, Math.min(1, value || 0));
  if (dashedWhenEmpty && v === 0) {
    return (
      <span
        className={cn("block shrink-0 rounded-full border-2 border-dashed border-border", className)}
        style={{ width: size, height: size }}
        aria-hidden={!title}
        title={title}
      />
    );
  }
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  return (
    <svg
      width={size}
      height={size}
      viewBox={`0 0 ${size} ${size}`}
      className={cn("block shrink-0 -rotate-90", className)}
      role={title ? "img" : undefined}
      aria-hidden={!title}
    >
      {title && <title>{title}</title>}
      <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="var(--border)" strokeWidth={stroke} />
      {v > 0 && (
        <circle
          cx={size / 2}
          cy={size / 2}
          r={r}
          fill="none"
          stroke="var(--primary)"
          strokeWidth={stroke}
          strokeLinecap="round"
          strokeDasharray={`${(c * v).toFixed(2)} ${c.toFixed(2)}`}
        />
      )}
    </svg>
  );
}

/** 0.42 → "42%" */
export const pct = (v: number | null | undefined) => `${Math.round(Math.max(0, Math.min(1, v ?? 0)) * 100)}%`;
