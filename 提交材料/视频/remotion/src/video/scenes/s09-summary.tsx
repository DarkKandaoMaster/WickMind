// s09 自动小结与解锁（真机录屏，一段原速 173.9–186.8 s）。
// 推近左栏小结正文，给"语音转文字正是 AI 擅长的任务之一"画下划线 → 推近掌握度卡，旁边滚动数字 8% → 68%
// → 推近右上"下一节 2.1 信息与数据"墨色按钮，按钮旁一把锁打开，标签"已解锁"。
import React from "react";
import { AbsoluteFill, interpolate, useCurrentFrame } from "remotion";
import { COLORS, FONT, PROFILES, SHADOW, hexA } from "../theme";
import { EASE_OUT, fadeIn, fadeOut, progress } from "../anim";
import { PaperBackground } from "../components/PaperBackground";
import { Footage, footagePointToCanvas } from "../components/Footage";
import { NarrationClip, clipFrames } from "../narration";
import { LiveTag, Mark, layoutSegs } from "./footage-kit";

const Z_SUM = { x: 640, y: 560, scale: 1.4 };
const Z_CARD = { x: 635, y: 800, scale: 1.8 };
const Z_BTN = { x: 1770, y: 47, scale: 1.6 };

const SEGS = layoutSegs([
  {
    from: 173.9,
    to: 186.8,
    zoom: [
      { ...Z_SUM, fromFrame: 16, toFrame: 50 },
      { ...Z_CARD, fromFrame: 165, toFrame: 200 },
      { ...Z_BTN, fromFrame: 272, toFrame: 306 },
    ],
    name: "小结与解锁",
  },
]);
const [A] = SEGS;

const N18 = 15;
const N19 = N18 + clipFrames("n18") + 2;
export const SCENE_09_DURATION = Math.max(A.end, N19 + clipFrames("n19") + 15);

const P2 = PROFILES.p2;

/** 小结里"语音转文字正是 / AI 擅长的任务之一"的下划线（两行，底片像素） */
const UNDER = [
  { x0: 740, x1: 887, y: 562 },
  { x0: 378, x1: 560, y: 602 },
];
const Underline: React.FC = () => {
  const frame = useCurrentFrame();
  const start = A.at + 132;
  const o = Math.min(fadeIn(frame, start, 6), fadeOut(frame, A.at + 172, 8));
  if (o <= 0) return null;
  return (
    <div style={{ position: "absolute", inset: 0, opacity: o }}>
      {UNDER.map((u, i) => {
        const p = progress(frame, start + i * 10, 10, EASE_OUT);
        const a = footagePointToCanvas(A, frame - A.at, { x: u.x0, y: u.y });
        const b = footagePointToCanvas(A, frame - A.at, { x: u.x1, y: u.y });
        return (
          <div
            key={i}
            style={{
              position: "absolute",
              left: a.x,
              top: a.y - 3,
              width: (b.x - a.x) * p,
              height: 6,
              borderRadius: 3,
              backgroundColor: COLORS.glow,
              boxShadow: `0 0 10px ${hexA(COLORS.glow, 0.6)}`,
            }}
          />
        );
      })}
    </div>
  );
};

/** 掌握度卡旁的滚动数字 8% → 68%（环跟着长） */
const Rolling: React.FC = () => {
  const frame = useCurrentFrame();
  const t0 = A.at + 196;
  const o = Math.min(fadeIn(frame, t0, 10), fadeOut(frame, A.at + 276, 10));
  if (o <= 0) return null;
  const v = interpolate(frame, [t0 + 8, t0 + 50], [8, 68], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: EASE_OUT });
  const anchor = footagePointToCanvas(A, frame - A.at, { x: 900, y: 806 });
  const R = 54;
  const C = 2 * Math.PI * R;
  const passed = v >= 60;
  return (
    <div
      style={{
        position: "absolute",
        right: 48,
        top: anchor.y,
        translate: `0 -50%`,
        opacity: o,
        display: "flex",
        alignItems: "center",
        gap: 24,
        padding: "22px 30px",
        borderRadius: 16,
        backgroundColor: COLORS.card,
        border: `1px solid ${COLORS.border}`,
        boxShadow: SHADOW.pop,
      }}
    >
      <svg width={2 * R + 16} height={2 * R + 16}>
        <circle cx={R + 8} cy={R + 8} r={R} fill="none" stroke={COLORS.borderSoft} strokeWidth={12} />
        <circle
          cx={R + 8}
          cy={R + 8}
          r={R}
          fill="none"
          stroke={P2.primary}
          strokeWidth={12}
          strokeLinecap="round"
          strokeDasharray={`${(C * v) / 100} ${C}`}
          transform={`rotate(-90 ${R + 8} ${R + 8})`}
        />
        {/* 60% 及格线 */}
        <line
          x1={R + 8 + (R - 12) * Math.sin(0.6 * 2 * Math.PI)}
          y1={R + 8 - (R - 12) * Math.cos(0.6 * 2 * Math.PI)}
          x2={R + 8 + (R + 12) * Math.sin(0.6 * 2 * Math.PI)}
          y2={R + 8 - (R + 12) * Math.cos(0.6 * 2 * Math.PI)}
          stroke={COLORS.ink2}
          strokeWidth={3}
        />
      </svg>
      <div>
        <div style={{ fontFamily: FONT.sans, fontSize: 26, color: COLORS.muted }}>本节掌握度</div>
        <div style={{ fontFamily: FONT.mono, fontSize: 76, fontWeight: 700, color: passed ? P2.primaryDeep : COLORS.ink, lineHeight: 1.1 }}>
          {Math.round(v)}%
        </div>
        <div style={{ fontFamily: FONT.sans, fontSize: 24, color: passed ? P2.primaryDeep : COLORS.muted, opacity: passed ? 1 : 0.6 }}>
          {passed ? "过了 60%，已掌握" : "及格线 60%"}
        </div>
      </div>
    </div>
  );
};

/** 按钮左侧一把锁打开：锁扣上抬、转开 → 淡出 */
const Unlock: React.FC = () => {
  const frame = useCurrentFrame();
  const t0 = A.at + 308;
  const o = Math.min(fadeIn(frame, t0, 8), fadeOut(frame, t0 + 62, 12));
  if (o <= 0) return null;
  const lift = progress(frame, t0 + 12, 16, EASE_OUT);
  const pt = footagePointToCanvas(A, frame - A.at, { x: 1640, y: 47 });
  return (
    <svg
      width={80}
      height={96}
      viewBox="0 0 80 96"
      style={{ position: "absolute", left: pt.x - 100, top: pt.y - 52, opacity: o, overflow: "visible" }}
    >
      <g transform={`translate(0 ${-14 * lift}) rotate(${-24 * lift} 58 44)`}>
        <path d="M22 44 V30 a18 18 0 0 1 36 0 V44" fill="none" stroke={COLORS.ink} strokeWidth={7} strokeLinecap="round" />
      </g>
      <rect x={10} y={42} width={60} height={46} rx={10} fill={COLORS.glow} stroke={COLORS.ink} strokeWidth={4} />
      <circle cx={40} cy={62} r={6} fill={COLORS.ink} />
      <rect x={37} y={62} width={6} height={14} rx={3} fill={COLORS.ink} />
    </svg>
  );
};

export const Scene09: React.FC = () => (
  <AbsoluteFill>
    <PaperBackground tint="p2" />
    {SEGS.map((s) => (
      <Footage key={s.name} {...s} hold={SCENE_09_DURATION - s.at} />
    ))}

    <Underline />
    <Mark seg={A} rect={{ x: 378, y: 713, w: 510, h: 188 }} from={A.at + 200} to={A.at + 276} />
    <Rolling />
    <Unlock />
    <Mark seg={A} rect={{ x: 1640, y: 24, w: 255, h: 46 }} label="已解锁" side="bottom" from={A.at + 306} to={SCENE_09_DURATION} />

    <LiveTag />
    <NarrationClip id="n18" at={N18} />
    <NarrationClip id="n19" at={N19} />
  </AbsoluteFill>
);
