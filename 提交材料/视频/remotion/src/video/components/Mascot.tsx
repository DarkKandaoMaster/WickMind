// 吉祥物「小灯」：移植自 frontend/src/components/mascot.tsx。
// 火苗 = 暖光（品牌色，不随学段变），底座 = 学段主色，表情随学段。
// 火苗摇曳完全由 useCurrentFrame 驱动（几个不可公约的正弦叠加，看不出循环）。
import React from "react";
import { useCurrentFrame, useVideoConfig } from "remotion";
import { COLORS, PROFILES, ProfileId, ThemeName } from "../theme";

const INNER = "#FFE196";
const INK = "#392A1E";
const CHEEK = "#F0A08A";

const FACES: Record<ThemeName, React.ReactNode> = {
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

export interface MascotProps {
  /** 学段；不传 = 中性（meadow 脸 + 暖光深色底座） */
  profile?: ProfileId;
  size?: number;
  /** 背后垫一圈 glow-soft 圆 */
  halo?: boolean;
  /** 身后的暖光光晕（呼吸），默认开 */
  aura?: boolean;
  /** 火苗摇曳幅度倍数，0 = 静止，默认 1 */
  sway?: number;
  /** 上下轻浮，默认关 */
  bob?: boolean;
  /** 表情覆盖：不传 = 按 profile；"none" = 无脸（火苗还没"睁眼"） */
  mood?: ThemeName | "none";
  /** 火苗大小 0～1（绕根部缩放，点火动画用），默认 1 */
  flame?: number;
  /** 底座两层颜色覆盖 [上, 下]，不传 = 按 profile */
  baseColors?: [string, string];
  style?: React.CSSProperties;
}

export const Mascot: React.FC<MascotProps> = ({
  profile,
  size = 120,
  halo = false,
  aura = true,
  sway = 1,
  bob = false,
  mood,
  flame = 1,
  baseColors,
  style,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const t = frame / fps;
  const TAU = 2 * Math.PI;
  const p = profile ? PROFILES[profile] : null;
  const face = mood === "none" ? null : FACES[mood ?? (p ? p.theme : "meadow")];
  const base = baseColors ? baseColors[0] : p ? p.primary : COLORS.glowDeep;
  const base2 = baseColors ? baseColors[1] : p ? p.primaryDeep : COLORS.ink2;

  // 外焰：绕根部 (32, 52) 小角度摆动 + 纵向微伸缩
  const rot = sway * (2.2 * Math.sin(t * TAU * 0.55) + 0.9 * Math.sin(t * TAU * 1.37 + 1.1));
  const sy = 1 + sway * (0.025 * Math.sin(t * TAU * 0.8 + 0.4) + 0.012 * Math.sin(t * TAU * 2.1));
  // 内焰：相位错开、幅度更大一点，像在"跳"
  const rotIn = sway * (3.2 * Math.sin(t * TAU * 0.72 + 2.0) + 1.2 * Math.sin(t * TAU * 1.9));
  const syIn = 1 + sway * 0.05 * Math.sin(t * TAU * 1.1 + 0.7);
  const auraScale = 1 + 0.05 * Math.sin(t * TAU * 0.45);
  const dy = bob ? -size * 0.03 * Math.sin(t * TAU * 0.4) : 0;

  return (
    <div style={{ position: "relative", width: size, height: size, translate: `0px ${dy}px`, ...style }}>
      {aura ? (
        <div
          style={{
            position: "absolute",
            left: size / 2 - size * 0.95,
            top: size * 0.46 - size * 0.95,
            width: size * 1.9,
            height: size * 1.9,
            borderRadius: "50%",
            background:
              "radial-gradient(circle, rgba(245,174,57,0.30) 0%, rgba(255,241,214,0.35) 35%, rgba(255,241,214,0) 70%)",
            scale: String(auraScale),
          }}
        />
      ) : null}
      <svg width={size} height={size} viewBox="0 0 64 64" style={{ position: "relative", overflow: "visible" }}>
        {halo ? <circle cx="32" cy="32" r="31" fill={COLORS.glowSoft} /> : null}
        <g transform={`translate(32 52) scale(${flame}) translate(-32 -52) rotate(${rot} 32 52) translate(32 52) scale(1 ${sy}) translate(-32 -52)`}>
          <path d="M32 6C43 19 50 27 50 38a18 18 0 0 1-36 0C14 27 21 19 32 6Z" fill={COLORS.glow} />
          <g transform={`rotate(${rotIn} 32 48) translate(32 48) scale(1 ${syIn}) translate(-32 -48)`}>
            <path d="M32 18c6 8 10 13 10 20a10 10 0 0 1-20 0c0-7 4-12 10-20Z" fill={INNER} />
          </g>
          {/* 脸跟着外焰一起摆，不然像贴在火苗外面 */}
          {face}
        </g>
        <rect x="25" y="53" width="14" height="5" rx="2.5" fill={base} />
        <rect x="20" y="57" width="24" height="4" rx="2" fill={base2} />
      </svg>
    </div>
  );
};
