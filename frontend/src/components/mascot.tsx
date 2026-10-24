// 吉祥物「小灯」：一个 SVG，火苗 = 暖光（品牌色），底座 = 主色，表情只有一种（圆眼睛 + 微笑）。
// 尺寸约定：24 列表 / 28 顶栏 / 32 气泡头像 / 64～72 首页。

import { cn } from "@/lib/utils";

const FLAME = "var(--glow)";
const INNER = "#FFE196";
const INK = "#392A1E";

interface Props {
  size?: number;
  /** 背后垫一圈 glow-soft 圆（首页 / 空态用） */
  halo?: boolean;
  className?: string;
}

export function Mascot({ size = 32, halo = false, className }: Props) {
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" role="img" aria-label="小灯" className={cn("shrink-0", className)}>
      {halo && <circle cx="32" cy="32" r="31" fill="var(--glow-soft)" />}
      <path d="M32 6C43 19 50 27 50 38a18 18 0 0 1-36 0C14 27 21 19 32 6Z" fill={FLAME} />
      <path d="M32 18c6 8 10 13 10 20a10 10 0 0 1-20 0c0-7 4-12 10-20Z" fill={INNER} />
      <circle cx="25.5" cy="37" r="2.5" fill={INK} />
      <circle cx="38.5" cy="37" r="2.5" fill={INK} />
      <path d="M26 43q6 5 12 0" stroke={INK} strokeWidth="2.4" fill="none" strokeLinecap="round" />
      <rect x="25" y="53" width="14" height="5" rx="2.5" fill="var(--primary)" />
      <rect x="20" y="57" width="24" height="4" rx="2" fill="var(--primary-deep)" />
    </svg>
  );
}

/** 助手头像：surface 圆 + 暖光光环；生成中光环脉动（1.6 s，与骨架 shimmer 同步）。 */
export function AssistantAvatar({ size = 32, pulsing, className }: Props & { pulsing?: boolean }) {
  return (
    <span
      className={cn(
        "flex shrink-0 items-center justify-center rounded-full bg-card",
        pulsing ? "glow-ring-pulse" : "glow-ring",
        className,
      )}
      style={{ width: size, height: size }}
      aria-hidden
    >
      <Mascot size={Math.round(size * 0.78)} />
    </span>
  );
}
