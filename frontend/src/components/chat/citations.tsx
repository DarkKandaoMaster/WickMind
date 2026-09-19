"use client";

import { BookOpen } from "lucide-react";
import type { Citation } from "@/lib/api";

/** 助手消息下方的引用条：显示命中的课程资料（标题 › 小节 / 页码），悬停看摘录。 */
export function Citations({ citations }: { citations: Citation[] }) {
  if (citations.length === 0) return null;
  return (
    <div className="mt-2 flex flex-wrap items-center gap-1.5 border-t pt-2 text-xs text-muted-foreground">
      <BookOpen className="size-3.5 shrink-0" aria-hidden />
      <span className="mr-1">参考</span>
      {citations.map((c, i) => {
        const loc = c.page ? `第 ${c.page} 页` : c.heading;
        return (
          <span
            key={`${c.source}-${c.heading}-${i}`}
            title={c.snippet}
            className="rounded-full border bg-muted/50 px-2 py-0.5"
          >
            {c.title ?? c.source}
            {loc && <span className="opacity-70"> › {loc}</span>}
          </span>
        );
      })}
    </div>
  );
}
