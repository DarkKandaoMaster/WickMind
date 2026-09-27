// s19 闭环与片尾：学 / 练 / 测 / 评 / 荐 五个节点排成一圈依次点亮（环心闪过对应的真实截帧），暖光弧线首尾相接；
// 环收成一粒火星，落到灯芯上，小灯重新点亮、暖光铺满；衬线大字 WickMind + "点亮每一次提问"。最后 1.5 s 静止无旁白。
import React from "react";
import { AbsoluteFill, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { EASE_CAMERA, fadeIn, mix, progress, rise } from "../anim";
import { COLORS, FONT, SHADOW, hexA } from "../theme";
import { PaperBackground } from "../components/PaperBackground";
import { Mascot } from "../components/Mascot";
import { Still, STILL_CROPS } from "../components/Still";
import { NarrationClip, clipFrames } from "../narration";

// ── 时间表 ────────────────────────────────────────────────
const VO1 = 15;
const T_NODES = 22; // 第 i 个节点点亮 = T_NODES + i × STEP
const STEP = 22;
const T_CLOSE = T_NODES + 5 * STEP; // 最后一段弧线（荐 → 学）
const T_SHRINK = VO1 + clipFrames("n38") - 10; // 环收成火星
const T_SPARK_FALL = T_SHRINK + 22;
const T_IGNITE = T_SPARK_FALL + 16;
const VO2 = T_IGNITE + 6;
const T_WORD = T_IGNITE + 14;
const T_TAG = T_WORD + 18;
const END_HOLD = 45; // 最后 1.5 s 静止
export const SCENE_19_DURATION = VO2 + clipFrames("n39") + END_HOLD;

const C = { x: 960, y: 440 };
const R = 290;
const NODES = [
  { ch: "学", t: 29, key: "29" },
  { ch: "练", t: 128, key: "128" },
  { ch: "测", t: 172, key: "172s" },
  { ch: "评", t: 181, key: "181" },
  { ch: "荐", t: 190, key: "190" },
];
const nodePos = (i: number, r: number) => {
  const a = (-90 + i * 72) * (Math.PI / 180);
  return { x: C.x + r * Math.cos(a), y: C.y + r * Math.sin(a) };
};

// 小灯最终位置（字标左侧）
const MS = 230;
const MASCOT = { x: 590, y: 470 };
const WICK_TOP = { x: MASCOT.x, y: MASCOT.y - MS / 2 + (41 / 64) * MS };

export const Scene19: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const shrink = progress(frame, T_SHRINK, 22, EASE_CAMERA);
  const ringR = mix(R, 0, shrink);
  const ringOp = 1 - progress(frame, T_SHRINK + 14, 8);
  const fall = progress(frame, T_SPARK_FALL, 16, EASE_CAMERA);
  const flame = frame < T_IGNITE ? 0 : spring({ frame: frame - T_IGNITE, fps, config: { damping: 10, stiffness: 110 } });
  const warm = progress(frame, T_IGNITE, 40);
  const lit = (i: number) => progress(frame, T_NODES + i * STEP, 10);
  const current = Math.min(4, Math.floor((frame - T_NODES) / STEP));
  const thumbOp = frame >= T_NODES ? 1 - progress(frame, T_SHRINK - 6, 10) : 0;

  // 弧：节点 i → i+1（i = 4 为荐 → 学，闭环）
  const arc = (i: number) => {
    const a0 = -90 + i * 72 + 13;
    const a1 = -90 + (i + 1) * 72 - 13;
    const p0 = { x: C.x + ringR * Math.cos((a0 * Math.PI) / 180), y: C.y + ringR * Math.sin((a0 * Math.PI) / 180) };
    const p1 = { x: C.x + ringR * Math.cos((a1 * Math.PI) / 180), y: C.y + ringR * Math.sin((a1 * Math.PI) / 180) };
    return `M ${p0.x} ${p0.y} A ${ringR} ${ringR} 0 0 1 ${p1.x} ${p1.y}`;
  };
  const arcAt = (i: number) => (i < 4 ? T_NODES + (i + 1) * STEP - 8 : T_CLOSE);

  return (
    <AbsoluteFill>
      <PaperBackground glowAt={{ x: 960, y: 440 }} />
      {/* 暖光铺满 */}
      <AbsoluteFill
        style={{
          background: `radial-gradient(${Math.round(mix(60, 1500, warm))}px ${Math.round(mix(60, 1000, warm))}px at ${MASCOT.x}px ${MASCOT.y}px, ${hexA(COLORS.glow, 0.32 * warm)} 0%, ${hexA(COLORS.glowSoft, 0.55 * warm)} 45%, rgba(255,241,214,0) 80%)`,
        }}
      />

      {/* ─────────── 闭环 ─────────── */}
      {ringOp > 0 ? (
        <AbsoluteFill style={{ opacity: ringOp }}>
          {/* 环心截帧 */}
          {frame >= T_NODES && current >= 0 ? (
            <div
              key={current}
              style={{
                position: "absolute",
                left: C.x - 170,
                top: C.y - 128,
                borderRadius: 8,
                overflow: "hidden",
                border: `1px solid ${COLORS.border}`,
                boxShadow: SHADOW.pop,
                opacity: thumbOp * fadeIn(frame - T_NODES - current * STEP, 0, 6),
                scale: String((0.94 + 0.06 * progress(frame - T_NODES - current * STEP, 0, 10)) * (1 - shrink)),
              }}
            >
              <Still t={NODES[current].t} crop={STILL_CROPS[NODES[current].key]} width={340} />
            </div>
          ) : null}
          <svg width={1920} height={1080} style={{ position: "absolute", inset: 0, overflow: "visible" }}>
            {/* 底圈 */}
            <circle cx={C.x} cy={C.y} r={ringR} fill="none" stroke={hexA(COLORS.ink, 0.12)} strokeWidth={3} strokeDasharray="4 12" strokeLinecap="round" opacity={fadeIn(frame, 6, 12)} />
            {[0, 1, 2, 3, 4].map((i) =>
              frame >= arcAt(i) ? (
                <path
                  key={i}
                  d={arc(i)}
                  fill="none"
                  stroke={COLORS.glow}
                  strokeWidth={6}
                  strokeLinecap="round"
                  pathLength={1}
                  strokeDasharray="1 1"
                  strokeDashoffset={1 - progress(frame, arcAt(i), 14)}
                  style={{ filter: `drop-shadow(0 0 6px ${hexA(COLORS.glow, 0.6)})` }}
                />
              ) : null,
            )}
          </svg>
          {NODES.map((n, i) => {
            const p = nodePos(i, ringR);
            const on = lit(i);
            const pop = frame >= T_NODES + i * STEP ? spring({ frame: frame - T_NODES - i * STEP, fps, config: { damping: 9, stiffness: 180 } }) : 0;
            return (
              <div
                key={n.ch}
                style={{
                  position: "absolute",
                  left: p.x - 62,
                  top: p.y - 62,
                  width: 124,
                  height: 124,
                  borderRadius: 62,
                  backgroundColor: on > 0 ? COLORS.card : hexA(COLORS.card, 0.7),
                  border: `4px solid ${on > 0 ? COLORS.glow : COLORS.border}`,
                  boxShadow: on > 0 ? `0 0 0 ${8 * on}px ${hexA(COLORS.glow, 0.22)}, 0 0 30px ${hexA(COLORS.glow, 0.45 * on)}` : SHADOW.card,
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                  fontFamily: FONT.serif,
                  fontSize: 58,
                  fontWeight: 700,
                  color: on > 0 ? COLORS.ink : COLORS.muted,
                  opacity: fadeIn(frame, 4 + i * 3, 10),
                  scale: String((1 + 0.08 * Math.sin(Math.min(1, pop) * Math.PI)) * (1 - 0.7 * shrink)),
                }}
              >
                {n.ch}
              </div>
            );
          })}
        </AbsoluteFill>
      ) : null}

      {/* ─────────── 火星 → 灯芯 → 小灯 ─────────── */}
      {frame >= T_SHRINK + 10 && frame < T_IGNITE + 6 ? (
        <div
          style={{
            position: "absolute",
            left: mix(C.x, WICK_TOP.x, fall) - 14,
            top: mix(C.y, WICK_TOP.y, fall) - 14 - Math.sin(fall * Math.PI) * 80,
            width: 28,
            height: 28,
            borderRadius: 14,
            backgroundColor: COLORS.glow,
            boxShadow: `0 0 24px 10px ${hexA(COLORS.glow, 0.6)}`,
            opacity: fadeIn(frame, T_SHRINK + 10, 6),
          }}
        />
      ) : null}
      <div style={{ position: "absolute", left: MASCOT.x - MS / 2, top: MASCOT.y - MS / 2, opacity: fadeIn(frame, T_SHRINK + 12, 12) }}>
        <Mascot size={MS} aura={frame >= T_IGNITE} flame={flame} mood={flame > 0.6 ? undefined : "none"} sway={0.5} />
        {frame < T_IGNITE + 8 ? (
          <svg width={MS} height={MS} viewBox="0 0 64 64" style={{ position: "absolute", left: 0, top: 0, overflow: "visible" }}>
            <line x1="32" y1="53" x2="32" y2="41" stroke={COLORS.ink} strokeWidth={0.9} strokeLinecap="round" />
          </svg>
        ) : null}
      </div>

      {/* ─────────── 字标 ─────────── */}
      <div
        style={{
          position: "absolute",
          left: MASCOT.x + 150,
          top: MASCOT.y - 118,
          fontFamily: FONT.serif,
          fontSize: 150,
          fontWeight: 600,
          color: COLORS.ink,
          letterSpacing: "-0.01em",
          opacity: fadeIn(frame, T_WORD, 16),
          translate: `${(1 - progress(frame, T_WORD, 22)) * 24}px 0px`,
        }}
      >
        WickMind
      </div>
      <div
        style={{
          position: "absolute",
          left: MASCOT.x + 158,
          top: MASCOT.y + 104,
          fontFamily: FONT.serif,
          fontSize: 56,
          fontWeight: 500,
          color: COLORS.ink2,
          letterSpacing: "0.12em",
          opacity: fadeIn(frame, T_TAG, 16),
          translate: `0px ${rise(frame, T_TAG, 22, 14)}px`,
        }}
      >
        点亮每一次提问
      </div>

      <NarrationClip id="n38" at={VO1} />
      {/* n39 与画面大字相同，不再出字幕 */}
      <NarrationClip id="n39" at={VO2} subtitle={false} />
    </AbsoluteFill>
  );
};
