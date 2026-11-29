// 吉祥物「小灯」（形象照 frontend/src/components/mascot.tsx：火苗暖光 + 墨色底座，64×64 视框）。
// 视频版加了：上下轻浮、火苗微晃、眨眼、按旁白语音包络张嘴（talk 0～1）、cheer 眯眼笑。
// 全部是 frame 的纯函数。
import React from "react";
import { useCurrentFrame } from "remotion";
import type { Timeline } from "../base/timeline";

const FLAME = "#F5AE39";
const INNER = "#FFE196";
const FACE = "#392A1E";

export type LampMood = "idle" | "cheer" | "think";

export const Lamp: React.FC<{
  size: number;
  talk?: number; // 0～1，张嘴程度
  mood?: LampMood;
  onDark?: boolean;
  frame?: number; // 不传就用当前帧
  glow?: number; // 背后暖光 0～1
}> = ({ size, talk = 0, mood = "idle", onDark = false, frame, glow = 0 }) => {
  const cur = useCurrentFrame();
  const f = frame ?? cur;
  const bob = Math.sin(f / 22) * 1.2;
  const sx = 1 + Math.sin(f / 7.3) * 0.018 + Math.sin(f / 3.1) * 0.008;
  const sy = 1 + Math.cos(f / 6.1) * 0.022;
  // 眨眼：每 110 帧眨一次，持续 5 帧
  const ph = f % 110;
  const blink = ph < 5 ? Math.abs(ph - 2.5) / 2.5 : 1;
  const eyeR = 2.6;
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" overflow="visible" style={{ display: "block" }}>
      <defs>
        <radialGradient id="lampGlow" cx="50%" cy="55%" r="50%">
          <stop offset="0%" stopColor="#FFC870" stopOpacity={0.55} />
          <stop offset="100%" stopColor="#FFC870" stopOpacity={0} />
        </radialGradient>
      </defs>
      {glow > 0 ? <circle cx="32" cy="36" r="34" fill="url(#lampGlow)" opacity={glow} /> : null}
      <g transform={`translate(0 ${bob})`}>
        <g transform={`translate(32 56) scale(${sx} ${sy}) translate(-32 -56)`}>
          <path d="M32 6C43 19 50 27 50 38a18 18 0 0 1-36 0C14 27 21 19 32 6Z" fill={FLAME} />
          <path d="M32 18c6 8 10 13 10 20a10 10 0 0 1-20 0c0-7 4-12 10-20Z" fill={INNER} />
          {mood === "cheer" ? (
            <>
              <path d="M22.5 38q3-4.5 6 0" stroke={FACE} strokeWidth="2.4" fill="none" strokeLinecap="round" />
              <path d="M35.5 38q3-4.5 6 0" stroke={FACE} strokeWidth="2.4" fill="none" strokeLinecap="round" />
            </>
          ) : (
            <>
              <ellipse cx={mood === "think" ? 27.5 : 25.5} cy={mood === "think" ? 35 : 36.8} rx={eyeR} ry={eyeR * blink} fill={FACE} />
              <ellipse cx={mood === "think" ? 40 : 38.5} cy={mood === "think" ? 35 : 36.8} rx={eyeR} ry={eyeR * blink} fill={FACE} />
            </>
          )}
          {talk > 0.04 ? (
            <ellipse cx="32" cy="44.6" rx={2.6 + talk * 1.4} ry={0.8 + talk * 2.6} fill={FACE} />
          ) : mood === "cheer" ? (
            <path d="M25.5 42.5q6.5 7.5 13 0Z" fill={FACE} />
          ) : (
            <path d="M26 43q6 5 12 0" stroke={FACE} strokeWidth="2.4" fill="none" strokeLinecap="round" />
          )}
        </g>
        <rect x="25" y="53" width="14" height="5" rx="2.5" fill={onDark ? "#FFFFFF" : "#16213B"} />
        <rect x="20" y="57" width="24" height="4" rx="2" fill={onDark ? "#C9D1E0" : "#3B4760"} />
      </g>
    </svg>
  );
};

/** 当前帧小灯张嘴程度：按 tts.py 写进清单的逐帧发声掩码（vad），说话时 0.35～1 抖动 */
export const talkAt = (tl: Timeline, f: number): number => {
  for (const id of tl.order) {
    const c = tl.clips[id];
    const at = tl.at[id];
    if (f < at || f >= at + c.frames) continue;
    const k = f - at;
    const v = c.vad ? c.vad.charCodeAt(Math.min(k, c.vad.length - 1)) - 48 : 0;
    if (!v) return 0;
    return 0.35 + 0.65 * Math.abs(Math.sin(f * 0.9) * Math.cos(f * 0.37));
  }
  return 0;
};
