// 画面规格与两套画风 token（对齐游戏版 frontend/src/app/game.css 的 --g-*）：
//   kid  = p1 / p2：明亮暖色、奶油底、白卡片粗边、3D 按压阴影、粗字重
//   teen = p3 / p4：深色底、玻璃面板、琥珀重点色、克制
// 组件用 useTheme() 取当前画风，视频根组件用 <ThemeProvider style="kid|teen"> 包住。
import React, { createContext, useContext } from "react";

export const VIDEO = { width: 1920, height: 1080, fps: 30 } as const;

/** 字幕区：画面元素不要进 y ≥ SAFE_BOTTOM（字幕在 950～1045） */
export const SAFE_BOTTOM = 900;

export const FONT = {
  sans: '"WM Sans", "PingFang SC", "Microsoft YaHei", sans-serif',
} as const;

export type StyleName = "kid" | "teen";

export type Theme = {
  name: StyleName;
  bg: string; // 底色
  bg2: string; // 底色渐变的另一端
  ink: string; // 主文字
  ink2: string; // 次文字
  card: string; // 卡片 / 面板
  cardLine: string; // 卡片边
  cardShadow: string; // 卡片下沿阴影
  accent: string; // 重点色（kid 阳光黄 / teen 琥珀）
  accentDeep: string; // 重点色深（文字）
  accentSoft: string; // 重点色浅底
  blue: string;
  blueSoft: string;
  green: string;
  greenSoft: string;
  red: string;
  redSoft: string;
  berry: string;
  weight: number; // 正文字重
  heavy: number; // 标题字重
  radius: number;
};

export const KID: Theme = {
  name: "kid",
  bg: "#FFF8EA",
  bg2: "#CFEBFF",
  ink: "#2B2340",
  ink2: "#6B6480",
  card: "#FFFFFF",
  cardLine: "#F1E6CC",
  cardShadow: "#E3D7BB",
  accent: "#FFC93C",
  accentDeep: "#A45F00",
  accentSoft: "#FFF1C7",
  blue: "#1F84D6",
  blueSoft: "#DDF0FF",
  green: "#3A9A49",
  greenSoft: "#DDF5E0",
  red: "#D65A4C",
  redSoft: "#FFE3DF",
  berry: "#8446CC",
  weight: 700,
  heavy: 900,
  radius: 32,
};

export const TEEN: Theme = {
  name: "teen",
  bg: "#0E1A24",
  bg2: "#173048",
  ink: "#EAF2F7",
  ink2: "#9DB3C2",
  card: "rgba(20, 38, 54, 0.82)",
  cardLine: "rgba(255, 255, 255, 0.16)",
  cardShadow: "rgba(0, 0, 0, 0.35)",
  accent: "#FFC870",
  accentDeep: "#FFD392",
  accentSoft: "rgba(255, 200, 112, 0.16)",
  blue: "#8FCBF5",
  blueSoft: "rgba(143, 203, 245, 0.16)",
  green: "#7BD8A0",
  greenSoft: "rgba(123, 216, 160, 0.16)",
  red: "#FF8F80",
  redSoft: "rgba(255, 143, 128, 0.16)",
  berry: "#C9A2FF",
  weight: 500,
  heavy: 700,
  radius: 22,
};

const Ctx = createContext<Theme>(KID);

export const ThemeProvider: React.FC<{ style: StyleName; children: React.ReactNode }> = ({ style, children }) =>
  React.createElement(Ctx.Provider, { value: style === "kid" ? KID : TEEN }, children);

export const useTheme = (): Theme => useContext(Ctx);

/** 带透明度的颜色：hexA("#D9962B", 0.3) */
export const hexA = (hex: string, alpha: number): string => {
  const h = hex.replace("#", "");
  const n = parseInt(h.length === 3 ? h.split("").map((c) => c + c).join("") : h, 16);
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${alpha})`;
};
