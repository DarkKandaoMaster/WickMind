// 暖纸背景：底色 + 极淡纸纹（静态 feTurbulence）+ 一圈极缓慢呼吸的暖光晕 + 四角压暗。
// 放在每个场景最底层。tint 传学段 id 时，右下角带一抹极淡的学段主色。
import React from "react";
import { AbsoluteFill, useCurrentFrame, useVideoConfig } from "remotion";
import { COLORS, PROFILES, ProfileId, hexA } from "../theme";

export interface PaperBackgroundProps {
  /** 学段色调（只影响右下角一抹极淡的主色） */
  tint?: ProfileId;
  /** 暖光晕中心（画布像素），默认左上偏中 */
  glowAt?: { x: number; y: number };
  /** 暖光强度 0～1，默认 1 */
  glowStrength?: number;
  /** 底色：background（默认）/ desk（桌面，偏深）/ card（纸面，偏白） */
  base?: "background" | "desk" | "card";
  /** 纸纹，默认开 */
  grain?: boolean;
  /** 网点，默认关（图解类场景可以开） */
  dots?: boolean;
}

export const PaperBackground: React.FC<PaperBackgroundProps> = ({
  tint,
  glowAt = { x: 560, y: 300 },
  glowStrength = 1,
  base = "background",
  grain = true,
  dots = false,
}) => {
  const frame = useCurrentFrame();
  const { width, height, fps } = useVideoConfig();
  // 光晕极缓慢地呼吸（周期约 8 s，半径 ±3%）：画面"活着"但不抢戏
  const breathe = 1 + 0.03 * Math.sin((frame / fps) * ((2 * Math.PI) / 8));
  const r = Math.round(900 * breathe);
  const p = tint ? PROFILES[tint] : null;

  return (
    <AbsoluteFill style={{ backgroundColor: COLORS[base] }}>
      {/* 暖光晕 */}
      <AbsoluteFill
        style={{
          background: `radial-gradient(${r}px ${Math.round(r * 0.72)}px at ${glowAt.x}px ${glowAt.y}px, ${hexA(COLORS.glow, 0.16 * glowStrength)} 0%, ${hexA(COLORS.glowSoft, 0.35 * glowStrength)} 38%, rgba(255,241,214,0) 72%)`,
        }}
      />
      {/* 学段色调：右下角一抹 */}
      {p ? (
        <AbsoluteFill
          style={{
            background: `radial-gradient(1100px 700px at ${width - 120}px ${height + 80}px, ${hexA(p.primary, 0.09)} 0%, ${hexA(p.primarySoft, 0.25)} 45%, rgba(0,0,0,0) 75%)`,
          }}
        />
      ) : null}
      {/* 网点 */}
      {dots ? (
        <svg width={width} height={height} style={{ position: "absolute", inset: 0 }}>
          <defs>
            <pattern id="wm-dots" width="36" height="36" patternUnits="userSpaceOnUse">
              <circle cx="2" cy="2" r="1.4" fill={COLORS.ink2} opacity={0.07} />
            </pattern>
          </defs>
          <rect width={width} height={height} fill="url(#wm-dots)" />
        </svg>
      ) : null}
      {/* 纸纹：静态噪声，seed 固定，所以每帧一样 */}
      {grain ? (
        <svg
          width={width}
          height={height}
          style={{ position: "absolute", inset: 0, opacity: 0.1, mixBlendMode: "multiply" }}
        >
          <filter id="wm-grain" x="0" y="0" width="100%" height="100%">
            <feTurbulence type="fractalNoise" baseFrequency="0.85" numOctaves={2} seed={7} stitchTiles="stitch" />
            <feColorMatrix type="matrix" values="0 0 0 0 0.45  0 0 0 0 0.36  0 0 0 0 0.24  0 0 0 0.55 0" />
          </filter>
          <rect width={width} height={height} filter="url(#wm-grain)" />
        </svg>
      ) : null}
      {/* 四角压暗：让视线收在画面中部 */}
      <AbsoluteFill
        style={{
          background: `radial-gradient(ellipse 75% 70% at 50% 48%, rgba(0,0,0,0) 60%, ${hexA("#6B5334", 0.07)} 100%)`,
        }}
      />
    </AbsoluteFill>
  );
};
