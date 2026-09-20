// 吉祥物「小灯」：一个 SVG，火苗 = 暖光（品牌色，不随学段变），底座 = 学段主色，表情随学段。
// 尺寸约定：24 列表 / 28 顶栏 / 32 气泡头像 / 52 学段卡 / 64～72 首页。

import { cn } from "@/lib/utils";

const FLAME = "var(--glow)";
const INNER = "oklch(0.92 0.1 88)";
const INK = "oklch(0.3 0.03 60)";
const CHEEK = "oklch(0.8 0.12 25)";

const FACES: Record<string, React.ReactNode> = {
  // 眯眼大笑 + 腮红
  sunrise: (
    <>
      <path d="M21 37q4-4 8 0" stroke={INK} strokeWidth="2.4" fill="none" strokeLinecap="round" />
      <path d="M35 37q4-4 8 0" stroke={INK} strokeWidth="2.4" fill="none" strokeLinecap="round" />
      <circle cx="19" cy="42" r="2.6" fill={CHEEK} opacity=".7" />
      <circle cx="45" cy="42" r="2.6" fill={CHEEK} opacity=".7" />
      <path d="M25 43q7 7 14 0" stroke={INK} strokeWidth="2.4" fill="none" strokeLinecap="round" />
    </>
  ),
  // 圆眼睛 + 微笑
  meadow: (
    <>
      <circle cx="25.5" cy="37" r="2.5" fill={INK} />
      <circle cx="38.5" cy="37" r="2.5" fill={INK} />
      <path d="M26 43q6 5 12 0" stroke={INK} strokeWidth="2.4" fill="none" strokeLinecap="round" />
    </>
  ),
  // 一边挑眉，好奇
  ocean: (
    <>
      <circle cx="25.5" cy="37" r="2.3" fill={INK} />
      <circle cx="38.5" cy="37" r="2.3" fill={INK} />
      <path d="M35 31q4-2.5 8 0" stroke={INK} strokeWidth="2" fill="none" strokeLinecap="round" />
      <path d="M27 43q5 3.5 10 0" stroke={INK} strokeWidth="2.4" fill="none" strokeLinecap="round" />
    </>
  ),
  // 圆框眼镜，平和
  graphite: (
    <>
      <circle cx="25.5" cy="37" r="5" fill="none" stroke={INK} strokeWidth="1.8" />
      <circle cx="38.5" cy="37" r="5" fill="none" stroke={INK} strokeWidth="1.8" />
      <path d="M30.5 37h3" stroke={INK} strokeWidth="1.8" />
      <circle cx="25.5" cy="37" r="2" fill={INK} />
      <circle cx="38.5" cy="37" r="2" fill={INK} />
      <path d="M28 44q4 2 8 0" stroke={INK} strokeWidth="2.2" fill="none" strokeLinecap="round" />
    </>
  ),
};

interface Props {
  /** profile.theme；未知或未选学段时用中性表情（meadow 脸 + 暖光底座） */
  theme?: string | null;
  size?: number;
  /** 背后垫一圈 glow-soft 圆（首页 / 学段卡 / 空态用） */
  halo?: boolean;
  className?: string;
}

export function Mascot({ theme, size = 32, halo = false, className }: Props) {
  const known = !!theme && theme in FACES;
  const face = FACES[known ? theme! : "meadow"];
  // 底座：学段主色；首页中性态用暖光深色
  const base = known ? "var(--primary)" : "var(--glow-deep)";
  const base2 = known ? "var(--primary-deep)" : "var(--foreground-2)";
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 64 64"
      role="img"
      aria-label="小灯"
      className={cn("shrink-0", className)}
      data-theme={known ? theme! : undefined}
    >
      {halo && <circle cx="32" cy="32" r="31" fill="var(--glow-soft)" />}
      <path d="M32 6C43 19 50 27 50 38a18 18 0 0 1-36 0C14 27 21 19 32 6Z" fill={FLAME} />
      <path d="M32 18c6 8 10 13 10 20a10 10 0 0 1-20 0c0-7 4-12 10-20Z" fill={INNER} />
      {face}
      <rect x="25" y="53" width="14" height="5" rx="2.5" fill={base} />
      <rect x="20" y="57" width="24" height="4" rx="2" fill={base2} />
    </svg>
  );
}

/** 助手头像：surface 圆 + 暖光光环；生成中光环脉动（1.6 s，与骨架 shimmer 同步）。 */
export function AssistantAvatar({ theme, size = 32, pulsing, className }: Props & { pulsing?: boolean }) {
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
      <Mascot theme={theme} size={Math.round(size * 0.78)} />
    </span>
  );
}
