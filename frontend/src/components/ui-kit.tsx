"use client";

// 方格纸共用件（照 docs/归档/界面重设计-dc源文件/Main.dc.html 的写法）：进度条、开关、页头、小灯卡片、对勾、步骤方块、头像、空态。
// 按钮 / 芯片 / 面板 / 输入框是 globals.css 里的 .btn / .chip / .panel / .field 类，这里不再包一层。

import type { ReactNode } from "react";
import { Mascot } from "@/components/mascot";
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

/** 进度条 + 右侧等宽计数（"22/32"、"46%"） */
export function ProgressRow({ value, text, className, textClass }: { value: number; text: string; className?: string; textClass?: string }) {
  return (
    <div className={cn("flex items-center gap-2.5", className)}>
      <ProgressBar value={value} />
      <span className={cn("shrink-0 font-mono text-[12px] text-ink-2", textClass)}>{text}</span>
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

/** 页头：等宽小标（"第 5 章"）+ 30/700 标题 + 14 次文字 + 右侧按钮 */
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
        <h1 className="m-0 text-[24px] font-bold leading-tight tracking-[-0.01em] md:text-[30px]">{title}</h1>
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

/** 作业步骤方块：做完的墨色实心，没做的白底细边（首页作业卡） */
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

/** 面板里的空态 / 提示 */
export function EmptyNote({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={cn("rounded-md bg-bg px-4 py-6 text-center text-[13px] leading-[1.7] text-ink-2", className)}>{children}</div>;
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
