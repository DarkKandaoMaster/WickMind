"use client";

import { useState, type ReactNode } from "react";
import type { Citation } from "@/lib/api";
import { cn } from "@/lib/utils";

/** 数字前补空格："浙教版 选必4" → "浙教版 选必 4" */
const spaced = (s: string) => s.replace(/([一-龥])(\d)/g, "$1 $2").replace(/(\d)([一-龥])/g, "$1 $2");

/**
 * 出处 → 一组去重后的展示行，教材出处（会话带 textbook_id 时后端追加，带 textbook / lesson 字段）排第一条：
 *   教材出处：  "浙教版 选必 4 · 2.4 决策树 · 第 56 页"
 *   教材 / 课件块：同一小节合并页码 → "教材 5.5.1 遍历二叉树 · 第 147、148 页"
 *   源代码：只列一次 → "算法 5.15 路径压缩的递归算法 · 源代码"
 *   自写讲义：只留节号 → "讲义 5.5 › 要点：…"
 * 旧消息没有 kind：有页码当教材处理，否则按 "标题 › 小节" 显示。摘录放在 title 里，悬停可见。
 */
export function citationLines(citations: Citation[]): { label: string; snippet?: string; book: boolean }[] {
  const books: { label: string; snippet?: string; book: boolean }[] = [];
  const groups = new Map<string, { label: string; pages: number[]; snippet?: string }>();
  for (const c of citations) {
    if (c.textbook) {
      const label = [spaced(c.textbook), c.lesson, c.page ? `第 ${c.page} 页` : null].filter(Boolean).join(" · ");
      if (!books.some((b) => b.label === label)) books.push({ label, snippet: c.snippet, book: true });
      continue;
    }
    const title = c.title ?? c.source;
    const kind = c.kind ?? (c.page ? "textbook" : "notes");
    let key: string;
    let label: string;
    if (kind === "textbook" || kind === "slides") {
      key = `${kind}|${title}`;
      label = title;
    } else if (kind === "code") {
      key = `code|${title}`;
      label = `${title} · 源代码`;
    } else {
      const num = /^(\d+(?:\.\d+)*)\s/.exec(title ?? "")?.[1];
      const head = num ? `讲义 ${num}` : title;
      label = [head, c.heading].filter(Boolean).join(" › ");
      key = `notes|${label}`;
    }
    const g = groups.get(key) ?? { label, pages: [], snippet: c.snippet };
    if ((kind === "textbook" || kind === "slides") && c.page && !g.pages.includes(c.page)) g.pages.push(c.page);
    groups.set(key, g);
  }
  const rest = [...groups.values()].map((g) => ({
    label: g.pages.length ? `${g.label} · 第 ${[...g.pages].sort((a, b) => a - b).join("、")} 页` : g.label,
    snippet: g.snippet,
    book: false,
  }));
  return [...books, ...rest];
}

/** 出处：默认折叠成一行"出处 3 ›"，点开逐行列出（教材出处在第一行、墨色）；collapsible=false 时直接展开 */
export function Citations({ citations, collapsible = true, before }: { citations: Citation[]; collapsible?: boolean; before?: ReactNode }) {
  const [open, setOpen] = useState(!collapsible);
  const items = citationLines(citations);
  if (items.length === 0) return before ? <div className="flex flex-wrap items-center gap-2">{before}</div> : null;
  return (
    <div className="flex flex-col gap-1 text-[12px] leading-[1.6] text-ink-2">
      {(collapsible || before) && (
        <div className="flex flex-wrap items-center gap-2">
          {before}
          {collapsible && (
            <button
              type="button"
              aria-expanded={open}
              onClick={() => setOpen((v) => !v)}
              className={cn(
                "inline-flex h-6 cursor-pointer items-center gap-1 rounded-[4px] border-0 bg-transparent px-1 text-[12px] text-ink-2 hover:bg-chip hover:text-ink",
                !before && "-ml-1",
              )}
            >
              出处 <span className="font-mono">{items.length}</span>
              <span aria-hidden className={cn("inline-block transition-transform", open && "rotate-90")}>
                ›
              </span>
            </button>
          )}
        </div>
      )}
      {open && (
        <ul className="m-0 flex list-none flex-col gap-0.5 p-0">
          {items.map((it) => (
            <li key={it.label} title={it.snippet ? `“${it.snippet}”` : undefined} className={cn("flex gap-1.5", it.book && "text-ink")}>
              <span aria-hidden className="shrink-0 text-btn-line">
                ·
              </span>
              <span className="min-w-0">{it.label}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
