"use client";

import type { Citation } from "@/lib/api";

/**
 * 出处：一行弱色文字 `出处：A · B · C`（替代 v1 的引用胶囊）。摘录放在 title 里，悬停可见。
 * 数据结构版按资料类型写：
 *   教材 / 课件：同一小节合并页码 → "教材 5.5.1 遍历二叉树 · 第 147、148 页"
 *   源代码：只列一次 → "算法 5.15 路径压缩的递归算法 · 源代码"
 *   自写讲义：标题很长（"5.5 遍历二叉树：先序、中序、后序（递归）"），只留节号 → "讲义 5.5 › 要点：…（教材 p147–148）"
 * 旧消息没有 kind：有页码当教材处理，否则按 "标题 › 小节" 显示。
 */
export function Citations({ citations }: { citations: Citation[] }) {
  const groups = new Map<string, { label: string; pages: number[]; snippet?: string }>();
  for (const c of citations) {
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
  const items = [...groups.values()].map((g) => ({
    label: g.pages.length ? `${g.label} · 第 ${[...g.pages].sort((a, b) => a - b).join("、")} 页` : g.label,
    snippet: g.snippet,
  }));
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
