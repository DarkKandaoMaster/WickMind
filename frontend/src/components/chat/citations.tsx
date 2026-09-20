"use client";

import { useEffect, useRef, useState } from "react";
import { BookOpen } from "lucide-react";
import type { Citation } from "@/lib/api";
import { cn } from "@/lib/utils";

/**
 * 助手气泡底部的引用条：虚线分隔 + "参考" + 胶囊（标题 › 小节 / 页码）。
 * hover 300 ms 后浮出摘录（≤3 行）；数据结构版这里显示教材页码。
 */
export function Citations({ citations }: { citations: Citation[] }) {
  if (citations.length === 0) return null;
  return (
    <div className="mt-3 flex flex-wrap items-center gap-1.5 border-t border-dashed pt-2.5 text-[12.5px] text-muted-foreground">
      <BookOpen className="size-3.5 shrink-0" aria-hidden />
      <span className="mr-1">参考</span>
      {citations.map((c, i) => (
        <Chip key={`${c.source}-${c.heading}-${i}`} citation={c} />
      ))}
    </div>
  );
}

function Chip({ citation: c }: { citation: Citation }) {
  const [open, setOpen] = useState(false);
  const timer = useRef<number | null>(null);
  const loc = c.page ? `第 ${c.page} 页` : c.heading;

  const enter = () => {
    timer.current = window.setTimeout(() => setOpen(true), 300);
  };
  const leave = () => {
    if (timer.current) window.clearTimeout(timer.current);
    timer.current = null;
    setOpen(false);
  };
  useEffect(() => () => leave(), []);

  return (
    <span className="relative" onMouseEnter={enter} onMouseLeave={leave} onFocus={enter} onBlur={leave} tabIndex={0}>
      <span
        className={cn(
          "inline-flex items-center gap-1 whitespace-nowrap rounded-full border bg-muted px-2.5 py-[3px] leading-[1.4] text-foreground transition-colors",
          "hover:border-primary hover:bg-primary-soft hover:text-primary-deep",
        )}
      >
        <span className={cn("text-muted-foreground", open && "text-primary-deep/70")}>{c.title ?? c.source}</span>
        {loc && (
          <>
            <span className={cn("text-muted-foreground", open && "text-primary-deep/70")}>›</span>
            <span>{loc}</span>
          </>
        )}
      </span>
      {open && c.snippet && (
        <span
          role="tooltip"
          className="absolute left-0 top-full z-20 mt-1.5 w-[360px] max-w-[80vw] rounded-[calc(var(--radius)*0.8)] border bg-card px-3.5 py-3 text-[12.5px] leading-[1.6] text-foreground shadow-card"
        >
          <span className="mb-1 block text-muted-foreground">
            {c.title ?? c.source}
            {loc && ` › ${loc}`}
            <span className="ml-1 font-mono text-[11.5px]">· {c.source}</span>
          </span>
          <span className="line-clamp-3 block">“{c.snippet}”</span>
        </span>
      )}
    </span>
  );
}
