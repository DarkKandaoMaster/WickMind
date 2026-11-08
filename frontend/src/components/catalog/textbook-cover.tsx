"use client";

// 教材"字封面"：没有封面图，用墨色底 + 白字书名 + 琥珀册名条画一张（作业帮式选择面板、目录页信息条共用）。
// cover_color 只认 token 名（ink / ink-2 / amber-deep），其余一律墨色——不发明新色。琥珀条上用墨色字（对比度）。

import { cn } from "@/lib/utils";

const COVER_BG: Record<string, string> = {
  ink: "var(--ink)",
  "ink-2": "var(--ink-2)",
  "amber-deep": "var(--amber-deep)",
};

export function coverBg(color?: string | null): string {
  return (color && COVER_BG[color]) || "var(--ink)";
}

export function TextbookCover({
  title,
  volume,
  short,
  color,
  size = "md",
  className,
}: {
  title: string;
  volume: string;
  short: string;
  color?: string | null;
  /** sm = 目录页信息条（56×76）；md = 选择面板（宽随卡片） */
  size?: "sm" | "md";
  className?: string;
}) {
  const sm = size === "sm";
  return (
    <div
      aria-hidden
      className={cn(
        "relative flex shrink-0 flex-col overflow-hidden rounded-[6px] text-white shadow-[0_2px_6px_rgba(22,33,59,0.18)]",
        sm ? "h-[76px] w-[56px]" : "aspect-[3/4] w-full",
        className,
      )}
      style={{ background: coverBg(color) }}
    >
      {/* 书脊 */}
      <span className="absolute inset-y-0 left-0 w-[4px] bg-on-ink-line" />
      <span className={cn("truncate text-on-ink-2", sm ? "px-2 pt-1.5 text-[8px]" : "px-3.5 pt-3 text-[11px]")}>{short}</span>
      <span
        className={cn(
          "line-clamp-3 font-bold leading-snug",
          sm ? "px-2 pt-1 text-[10px]" : "px-3.5 pt-2 text-[15px]",
        )}
      >
        {title || volume}
      </span>
      {volume && (
        <span className={cn("mt-auto truncate bg-amber font-medium text-ink", sm ? "px-2 py-[3px] text-[8px]" : "px-3.5 py-1.5 text-[12px]")}>
          {volume}
        </span>
      )}
    </div>
  );
}
