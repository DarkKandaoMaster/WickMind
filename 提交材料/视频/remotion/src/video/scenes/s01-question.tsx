// s01 一个孩子的问题：墨点滴下 → 描出气泡 → 逐字打出"AI 真的什么都会吗？" → 小孩点头；
// 镜头右移半屏，少年出现，气泡复制一份飞到少年头顶；中间竖虚线 + 年龄小牌 "7 岁""17 岁"。
import React from "react";
import { AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { EASE_CAMERA, fadeIn, mix, progress, rise } from "../anim";
import { COLORS, FONT, PROFILES, SHADOW } from "../theme";
import { PaperBackground } from "../components/PaperBackground";
import { Kid, SpeechBubble, Teen } from "../components/Sketch";
import { NarrationClip, clipFrames } from "../narration";

const QUESTION = Array.from("AI 真的什么都会吗？");

// ── 时间表 ────────────────────────────────────────────────
const T_DOT = 15; // 墨点滴下
const T_DRAW = T_DOT + 16; // 描气泡（30 帧）
const T_TYPE = T_DRAW + 16; // 逐字（每字 3 帧）
const T_Q = T_TYPE + (QUESTION.length - 1) * 3; // 问号落下
const T_KID = T_DRAW + 20;
const VO1 = 15;
const VO2 = VO1 + clipFrames("n01") + 10;
const T_PAN = VO2 - 4; // 镜头右移（与第二句旁白同起）
const T_TEEN = T_PAN + 16;
const T_COPY = T_PAN + 38; // 气泡复制
const T_FLY = T_COPY + 10;
const T_LINE = T_FLY + 34; // 竖虚线
const T_AGE = T_LINE + 18;
export const SCENE_01_DURATION = Math.max(VO2 + clipFrames("n02") + 30, T_AGE + 60) + 15;

// 世界坐标：小孩在 960，少年在 1600；镜头右移 320 后两人对称
const KID_X = 960;
const TEEN_X = 1600;
const GROUND = 830;
const BW = 580;
const BH = 140;
const KID_BUBBLE = { x: KID_X - BW / 2, y: 236 };
const TEEN_BUBBLE = { x: TEEN_X - BW / 2, y: 190 };

const QuestionText: React.FC<{ shown: number; qDrop: number; wobble: number }> = ({ shown, qDrop, wobble }) => (
  <div style={{ fontFamily: FONT.serif, fontSize: 50, fontWeight: 600, color: COLORS.ink, whiteSpace: "nowrap", display: "flex", paddingLeft: 22 }}>
    {QUESTION.map((ch, i) => {
      const last = i === QUESTION.length - 1;
      const vis = last ? (qDrop > 0 ? 1 : 0) : i < shown ? 1 : 0;
      return (
        <span
          key={i}
          style={{
            display: "inline-block",
            whiteSpace: "pre",
            opacity: vis,
            translate: last ? `0px ${(1 - qDrop) * -34}px` : undefined,
            rotate: last ? `${wobble}deg` : undefined,
            transformOrigin: "50% 90%",
            color: last ? COLORS.glowDeep : undefined,
          }}
        >
          {ch}
        </span>
      );
    })}
  </div>
);

const AgeTag: React.FC<{ x: number; text: string; color: string; t: number }> = ({ x, text, color, t }) => (
  <div
    style={{
      position: "absolute",
      left: x - 80,
      width: 160,
      top: GROUND + 22,
      display: "flex",
      justifyContent: "center",
      opacity: t,
      translate: `0px ${(1 - t) * 14}px`,
    }}
  >
    <div
      style={{
        display: "flex",
        alignItems: "center",
        gap: 10,
        padding: "6px 20px",
        borderRadius: 999,
        backgroundColor: COLORS.card,
        border: `2px solid ${COLORS.ink}`,
        boxShadow: SHADOW.card,
        fontFamily: FONT.sans,
        fontSize: 28,
        fontWeight: 600,
        color: COLORS.ink,
      }}
    >
      <span style={{ width: 12, height: 12, borderRadius: 6, backgroundColor: color }} />
      {text}
    </div>
  </div>
);

export const Scene01: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const dot = spring({ frame: frame - T_DOT, fps, config: { damping: 9, stiffness: 160 } });
  const draw = progress(frame, T_DRAW, 30);
  const fill = progress(frame, T_DRAW + 22, 14);
  const shown = Math.floor(interpolate(frame, [T_TYPE, T_TYPE + (QUESTION.length - 1) * 3], [0, QUESTION.length - 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }));
  const qDrop = frame < T_Q ? 0 : spring({ frame: frame - T_Q, fps, config: { damping: 8, stiffness: 180 } });
  const wobble = frame > T_LINE ? 9 * Math.sin(((frame - T_LINE) / fps) * Math.PI * 2 * 0.9) * progress(frame, T_LINE, 20) : 0;

  const kidNod = frame > T_KID + 20 && frame < T_KID + 80 ? 7 * Math.max(0, Math.sin(((frame - T_KID - 20) / 30) * Math.PI * 2)) : 0;
  const teenNod = frame > T_TEEN + 30 && frame < T_TEEN + 60 ? 5 * Math.max(0, Math.sin(((frame - T_TEEN - 30) / 30) * Math.PI * 2)) : 0;

  const pan = progress(frame, T_PAN, 50, EASE_CAMERA);
  const camX = -320 * pan;

  // 复制气泡：先在原气泡上错位 8 px 弹出，再沿弧线飞到少年头顶
  const pop = spring({ frame: frame - T_COPY, fps, config: { damping: 12 } });
  const fly = progress(frame, T_FLY, 30, EASE_CAMERA);
  const copyX = mix(KID_BUBBLE.x + 8, TEEN_BUBBLE.x, fly);
  const copyY = mix(KID_BUBBLE.y - 8, TEEN_BUBBLE.y, fly) - Math.sin(fly * Math.PI) * 90;

  const lineDraw = progress(frame, T_LINE, 26);

  return (
    <AbsoluteFill>
      <PaperBackground glowAt={{ x: 960, y: 380 }} />
      <AbsoluteFill style={{ translate: `${camX}px 0px` }}>
        {/* 墨点 */}
        <div
          style={{
            position: "absolute",
            left: KID_X - 18,
            top: KID_BUBBLE.y + BH / 2 - 18,
            width: 36,
            height: 36,
            borderRadius: 18,
            backgroundColor: COLORS.ink,
            scale: String(dot),
            opacity: 1 - progress(frame, T_DRAW + 4, 12),
          }}
        />
        <SpeechBubble x={KID_BUBBLE.x} y={KID_BUBBLE.y} w={BW} h={BH} draw={draw} fill={fill}>
          <QuestionText shown={shown} qDrop={qDrop} wobble={wobble} />
        </SpeechBubble>
        <Kid x={KID_X} y={GROUND - rise(frame, T_KID, 22, 20)} nod={kidNod} opacity={fadeIn(frame, T_KID, 16)} />

        {/* 少年 */}
        <Teen x={TEEN_X} y={GROUND - rise(frame, T_TEEN, 24, 24)} nod={teenNod} opacity={fadeIn(frame, T_TEEN, 18)} />
        {frame >= T_COPY ? (
          <SpeechBubble x={copyX} y={copyY} w={BW} h={BH} opacity={Math.min(1, pop * 1.4)} style={{ scale: String(0.9 + 0.1 * pop) }}>
            <QuestionText shown={QUESTION.length} qDrop={1} wobble={wobble} />
          </SpeechBubble>
        ) : null}

        {/* 中间竖虚线（世界 1280 = 镜头右移后的屏幕中线） */}
        <svg width={40} height={720} style={{ position: "absolute", left: 1280 - 20, top: 170 }}>
          <line x1={20} y1={0} x2={20} y2={700 * lineDraw} stroke={COLORS.muted} strokeWidth={3} strokeDasharray="4 14" strokeLinecap="round" />
        </svg>

        <AgeTag x={KID_X} text="7 岁" color={PROFILES.p1.primary} t={progress(frame, T_AGE, 18)} />
        <AgeTag x={TEEN_X} text="17 岁" color={PROFILES.p4.primary} t={progress(frame, T_AGE + 8, 18)} />
      </AbsoluteFill>

      <NarrationClip id="n01" at={VO1} />
      <NarrationClip id="n02" at={VO2} />
    </AbsoluteFill>
  );
};
