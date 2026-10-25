"use client";

// 纯 div 柱状图：琥珀 = 正确项，墨色 = 其它（答题中还没公布答案时一律墨色）。
// vertical = 投影用的竖柱（老师课堂主区）；horizontal = 横条（学生手机、填空题的长答案）。

import { MONO } from "./tokens";

export interface HistItem {
  key: string;
  /** 柱下 / 条左的标签；默认 = key */
  label?: string;
  count: number;
  /** 正确项（琥珀） */
  correct?: boolean;
  /** 我选的（学生端加一个"我"标记） */
  mine?: boolean;
}

interface Props {
  items: HistItem[];
  /** 百分比的分母（已答人数）；不给就用各项之和 */
  total?: number;
  layout?: "vertical" | "horizontal";
  size?: "xl" | "md";
  /** 竖柱区的高度（px） */
  height?: number;
}

function pctOf(n: number, total: number) {
  return total > 0 ? Math.round((n / total) * 100) : 0;
}

export function Histogram({ items, total, layout = "vertical", size = "md", height }: Props) {
  const sum = total ?? items.reduce((s, i) => s + i.count, 0);
  const max = Math.max(1, ...items.map((i) => i.count));

  if (layout === "horizontal") {
    const fs = size === "xl" ? 22 : 14;
    return (
      <ul style={{ listStyle: "none", margin: 0, padding: 0, display: "flex", flexDirection: "column", gap: size === "xl" ? 14 : 8 }}>
        {items.map((it) => (
          <li key={it.key} style={{ display: "flex", alignItems: "center", gap: 10, fontSize: fs }}>
            <span
              title={it.label ?? it.key}
              style={{
                flex: "none",
                width: size === "xl" ? 180 : 64,
                overflow: "hidden",
                textOverflow: "ellipsis",
                whiteSpace: "nowrap",
                fontFamily: it.label ? undefined : MONO,
                fontWeight: it.correct ? 700 : 500,
              }}
            >
              {it.label ?? it.key}
              {it.mine && <span style={{ marginLeft: 6, fontSize: "0.75em", color: "var(--ink-2)", fontWeight: 400 }}>我</span>}
            </span>
            <span style={{ flex: 1, minWidth: 0, height: size === "xl" ? 28 : 14, borderRadius: 3, background: "var(--track)", overflow: "hidden" }}>
              <span
                style={{
                  display: "block",
                  height: "100%",
                  width: `${(it.count / max) * 100}%`,
                  minWidth: it.count > 0 ? 3 : 0,
                  background: it.correct ? "var(--amber)" : "var(--ink)",
                  borderRadius: 3,
                  transition: "width 400ms ease",
                }}
              />
            </span>
            <span style={{ flex: "none", width: size === "xl" ? 120 : 72, textAlign: "right", fontFamily: MONO, fontVariantNumeric: "tabular-nums" }}>
              {it.count}
              <span style={{ color: "var(--ink-2)", fontSize: "0.8em" }}> · {pctOf(it.count, sum)}%</span>
            </span>
          </li>
        ))}
      </ul>
    );
  }

  const h = height ?? (size === "xl" ? 300 : 160);
  const labelFs = size === "xl" ? 34 : 16;
  const countFs = size === "xl" ? 26 : 13;
  return (
    <div role="img" aria-label={items.map((i) => `${i.label ?? i.key} ${i.count} 人`).join("，")} style={{ display: "flex", alignItems: "flex-end", justifyContent: "center", gap: size === "xl" ? 48 : 16 }}>
      {items.map((it) => (
        <div key={it.key} style={{ flex: "0 1 140px", minWidth: 0, display: "flex", flexDirection: "column", alignItems: "center", gap: 10 }}>
          <span style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 2, fontFamily: MONO, fontVariantNumeric: "tabular-nums", whiteSpace: "nowrap" }}>
            <span style={{ fontSize: countFs, fontWeight: 700, color: "var(--ink)", lineHeight: 1.1 }}>{it.count}</span>
            <span style={{ fontSize: Math.round(countFs * 0.62), color: "var(--ink-2)" }}>{pctOf(it.count, sum)}%</span>
          </span>
          <div style={{ width: "100%", height: h, display: "flex", alignItems: "flex-end", borderBottom: "2px solid var(--line)" }}>
            <div
              style={{
                width: "100%",
                height: `${(it.count / max) * 100}%`,
                minHeight: it.count > 0 ? 4 : 0,
                background: it.correct ? "var(--amber)" : "var(--ink)",
                borderRadius: "4px 4px 0 0",
                transition: "height 400ms ease",
              }}
            />
          </div>
          <span
            title={it.label ?? it.key}
            style={{
              maxWidth: "100%",
              overflow: "hidden",
              textOverflow: "ellipsis",
              whiteSpace: "nowrap",
              fontFamily: MONO,
              fontSize: labelFs,
              fontWeight: 700,
              color: it.correct ? "var(--amber-deep)" : "var(--ink)",
            }}
          >
            {it.label ?? it.key}
          </span>
        </div>
      ))}
    </div>
  );
}
