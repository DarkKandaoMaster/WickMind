"use client";

import type { Citation } from "@/lib/api";

/**
 * 出处：一行弱色文字 `出处：A › B · C`（替代 v1 的引用胶囊）。同一出处只列一次；
 * 摘录放在 title 里，悬停可见；数据结构版这里显示教材页码。
 */
export function Citations({ citations }: { citations: Citation[] }) {
  const seen = new Set<string>();
  const items: { label: string; snippet?: string }[] = [];
  for (const c of citations) {
    const loc = c.page ? `第 ${c.page} 页` : c.heading;
    const label = [c.title ?? c.source, loc].filter(Boolean).join(" › ");
    if (seen.has(label)) continue;
    seen.add(label);
    items.push({ label, snippet: c.snippet });
  }
  if (items.length === 0) return null;
  return (
    <p className="m-0 font-sans text-[13.5px] leading-[1.6] text-muted-foreground">
      出处：
      {items.map((it, i) => (
        <span key={it.label} title={it.snippet ? `“${it.snippet}”` : undefined}>
          {i > 0 && <span aria-hidden>　·　</span>}
          {it.label}
        </span>
      ))}
    </p>
  );
}
