// 吉祥物「小灯」：一个 SVG，火苗暖光 + 墨色底座，表情只有一种（圆眼睛 + 微笑）。
// 方格纸设计稿照抄：浅底上底座墨色（#16213B / #3B4760），深色（墨色）卡片上底座换成白 / 浅灰（onDark）。
// 尺寸约定：18～22 顶栏 / 卡片标题，20 浮窗头，40 登录页。

import { cn } from "@/lib/utils";

const FLAME = "#F5AE39";
const INNER = "#FFE196";
const FACE = "#392A1E";

interface Props {
  size?: number;
  /** 放在墨色底上（小灯卡片）：底座用白 / 浅灰 */
  onDark?: boolean;
  /** 装饰用（旁边已经写了"小灯"）时设 true，读屏跳过 */
  decorative?: boolean;
  className?: string;
}

export function Mascot({ size = 22, onDark = false, decorative = true, className }: Props) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 64 64"
      className={cn("shrink-0", className)}
      {...(decorative ? { "aria-hidden": true } : { role: "img", "aria-label": "小灯" })}
    >
      <path d="M32 6C43 19 50 27 50 38a18 18 0 0 1-36 0C14 27 21 19 32 6Z" fill={FLAME} />
      <path d="M32 18c6 8 10 13 10 20a10 10 0 0 1-20 0c0-7 4-12 10-20Z" fill={INNER} />
      <circle cx="25.5" cy="37" r="2.5" fill={FACE} />
      <circle cx="38.5" cy="37" r="2.5" fill={FACE} />
      <path d="M26 43q6 5 12 0" stroke={FACE} strokeWidth="2.4" fill="none" strokeLinecap="round" />
      <rect x="25" y="53" width="14" height="5" rx="2.5" fill={onDark ? "#FFFFFF" : "#16213B"} />
      <rect x="20" y="57" width="24" height="4" rx="2" fill={onDark ? "#C9D1E0" : "#3B4760"} />
    </svg>
  );
}

/** 兼容旧调用：助手头像 = 小灯本身（方格纸里不再画光环） */
export function AssistantAvatar({ size = 22, className }: { size?: number; pulsing?: boolean; className?: string }) {
  return <Mascot size={size} className={className} />;
}
