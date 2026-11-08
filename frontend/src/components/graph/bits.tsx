// 知识图谱的小零件：状态小点、路径步号、图例。只用方格纸 token：已掌握 = 琥珀实心，学习中 = 琥珀描边半填，未开始 = 灰描边空心。

import type { NodeStatus } from "./model";
import { STATUS_LABEL } from "./model";
import { cn } from "@/lib/utils";

export function StatusDot({ status, className }: { status: NodeStatus; className?: string }) {
  return (
    <span
      aria-hidden
      className={cn(
        "relative inline-block size-2 shrink-0 overflow-hidden rounded-full",
        status === "mastered" ? "bg-amber" : status === "learning" ? "border-[1.5px] border-amber bg-panel" : "border-[1.5px] border-btn-line bg-panel",
        className,
      )}
    >
      {status === "learning" && <span className="absolute inset-y-0 left-0 w-1/2 bg-amber" />}
    </span>
  );
}

/** 推荐路径步号：琥珀底墨字（琥珀上不放白字） */
export function StepBadge({ n, className }: { n: number; className?: string }) {
  return (
    <span
      aria-hidden
      className={cn("inline-flex size-[18px] shrink-0 items-center justify-center rounded-full bg-amber font-mono text-[11px] font-bold text-ink", className)}
    >
      {n}
    </span>
  );
}

export function Legend({ className }: { className?: string }) {
  const items: NodeStatus[] = ["mastered", "learning", "new"];
  return (
    <ul aria-label="图例" className={cn("m-0 flex list-none flex-wrap items-center gap-x-4 gap-y-1 p-0 text-[12px] text-ink-2", className)}>
      {items.map((s) => (
        <li key={s} className="flex items-center gap-1.5">
          <StatusDot status={s} />
          {STATUS_LABEL[s]}
        </li>
      ))}
      <li className="flex items-center gap-1.5">
        <svg width="22" height="8" viewBox="0 0 22 8" aria-hidden>
          <path d="M1 4H21" stroke="var(--amber)" strokeWidth="4" strokeLinecap="round" />
        </svg>
        推荐路径
      </li>
      <li className="flex items-center gap-1.5">
        <svg width="22" height="8" viewBox="0 0 22 8" aria-hidden>
          <path d="M1 4H21" stroke="var(--btn-line)" strokeWidth="1.5" />
        </svg>
        先修关系
      </li>
    </ul>
  );
}
