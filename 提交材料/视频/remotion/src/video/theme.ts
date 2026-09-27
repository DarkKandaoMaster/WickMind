// WickMind 视频的视觉身份：与前端「灯下书页」同一套 token。
// 事实来源是 frontend/src/app/globals.css，这里是 hex 副本；前端改色时两边一起改。

export const VIDEO = {
  width: 1920,
  height: 1080,
  fps: 30,
} as const;

/** 暖纸色中性色 + 暖光 + 状态色 */
export const COLORS = {
  background: "#F7F3EC", // 页面底色（暖纸）
  sidebar: "#F1EBE1", // 侧栏
  desk: "#ECE5D8", // 桌面（工作区底）
  card: "#FFFDF8", // 纸面
  bubble: "#E9E1D3", // 学生气泡
  border: "#E3DACB", // 边线
  borderSoft: "#EAE3D6",
  ink: "#221E19", // 墨色（正文、行动按钮）
  ink2: "#554C42", // 次墨
  muted: "#6B6258", // 弱字
  glow: "#F5AE39", // 暖光（小灯火苗、发送钮）
  glowDeep: "#B86E0A",
  glowSoft: "#FFF1D6",
  success: "#2F8A4C",
  successSoft: "#E8F5EC",
  danger: "#B3372B",
  dangerSoft: "#FBEAE7",
  warn: "#C98A1B",
} as const;

/** 纸面阴影：与前端 shadow-paper / shadow-pop / shadow-card 一致 */
export const SHADOW = {
  paper: "0 1px 0 #E3DACB, 0 24px 60px rgba(80, 55, 20, 0.12)",
  pop: "0 10px 30px rgba(80, 55, 20, 0.12)",
  card: "0 2px 10px rgba(80, 55, 20, 0.05)",
} as const;

/**
 * 字体族名（由 fonts.ts 用 @remotion/fonts 从 public/fonts 加载）。
 * 用专门的族名而不是 "Noto Sans SC"，保证渲染时一定用的是我们加载的文件，
 * 不会被系统同名字体或回退字体悄悄替换。
 * - serif：标题 / 讲述性文字（小灯的话、章节标题）
 * - sans：字幕 / 界面性文字（标签、注释）
 * - mono：数字 / 节号 / 代码
 */
export const FONT = {
  serif: '"WM Serif", "Noto Serif SC", SimSun, serif',
  sans: '"WM Sans", "Noto Sans SC", "Microsoft YaHei", sans-serif',
  mono: '"WM Mono", Consolas, ui-monospace, monospace',
} as const;

export type ThemeName = "sunrise" | "meadow" | "ocean" | "graphite";

export interface ProfileStyle {
  id: "p1" | "p2" | "p3" | "p4";
  /** 学段名（只用于画面文字；代码逻辑一律按 id） */
  label: string;
  theme: ThemeName;
  primary: string;
  primaryDeep: string;
  primarySoft: string;
}

/** 四个学段：只换主色 / 吉祥物表情，其它 token 不变 */
export const PROFILES: Record<ProfileStyle["id"], ProfileStyle> = {
  p1: { id: "p1", label: "小学低年级", theme: "sunrise", primary: "#EB7C33", primaryDeep: "#943600", primarySoft: "#FFEFE0" },
  p2: { id: "p2", label: "小学高年级", theme: "meadow", primary: "#399D57", primaryDeep: "#0B5D2A", primarySoft: "#E6FAE9" },
  p3: { id: "p3", label: "初中", theme: "ocean", primary: "#0079B5", primaryDeep: "#004D77", primarySoft: "#E5F6FF" },
  p4: { id: "p4", label: "高中", theme: "graphite", primary: "#3C4253", primaryDeep: "#232838", primarySoft: "#EEF0F6" },
};

export type ProfileId = keyof typeof PROFILES;

/** 带透明度的颜色：hexA("#F5AE39", 0.3) → "rgba(245,174,57,0.3)" */
export const hexA = (hex: string, alpha: number): string => {
  const h = hex.replace("#", "");
  const n = parseInt(h.length === 3 ? h.split("").map((c) => c + c).join("") : h, 16);
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${alpha})`;
};
