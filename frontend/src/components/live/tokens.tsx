// 课堂页的方格纸 token 兜底：名字与值同 docs/课堂版方案 §C（globals.css 换完之后它们本来就在 :root 上，
// 这里在页面根上再声明一遍，课堂页能独立预览，也能原样带进 Document PiP 窗口）。

import type { CSSProperties } from "react";

export const LIVE_TOKENS = {
  "--bg": "#F4F6F9",
  "--grid": "#D3D9E3",
  "--panel": "#FFFFFF",
  "--line": "#D9DEE7",
  "--line-soft": "#EEF1F5",
  "--ink": "#16213B",
  "--ink-2": "#5A6478",
  "--btn-line": "#C7CED9",
  "--chip": "#F0F3F8",
  "--track": "#E6EAF1",
  "--amber": "#D9962B",
  "--amber-soft": "#FBEFD6",
  "--amber-deep": "#7A4F0A",
  "--ok": "#2F7D4F",
  "--ok-soft": "#E6F4EA",
  "--bad": "#B4453B",
  "--bad-soft": "#FBE9E7",
} as CSSProperties;

export const SANS = "'Noto Sans SC', 'PingFang SC', 'Microsoft YaHei', sans-serif";
export const MONO = "ui-monospace, 'IBM Plex Mono', Consolas, monospace";

/** 页面根：底色 + 24px 点阵 + 字体 */
export const PAGE_ROOT: CSSProperties = {
  ...LIVE_TOKENS,
  fontFamily: SANS,
  color: "var(--ink)",
  backgroundColor: "var(--bg)",
  backgroundImage: "radial-gradient(var(--grid) 1px, transparent 1px)",
  backgroundSize: "24px 24px",
};

/** 小灯（照抄设计稿的 SVG；火苗固定暖色，底座墨色） */
export function LiveMascot({ size = 24 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" aria-hidden="true" style={{ flex: "none" }}>
      <path d="M32 6C43 19 50 27 50 38a18 18 0 0 1-36 0C14 27 21 19 32 6Z" fill="#F5AE39" />
      <path d="M32 18c6 8 10 13 10 20a10 10 0 0 1-20 0c0-7 4-12 10-20Z" fill="#FFE196" />
      <circle cx="25.5" cy="37" r="2.5" fill="#392A1E" />
      <circle cx="38.5" cy="37" r="2.5" fill="#392A1E" />
      <path d="M26 43q6 5 12 0" stroke="#392A1E" strokeWidth="2.4" fill="none" strokeLinecap="round" />
      <rect x="25" y="53" width="14" height="5" rx="2.5" fill="#16213B" />
      <rect x="20" y="57" width="24" height="4" rx="2" fill="#3B4760" />
    </svg>
  );
}
