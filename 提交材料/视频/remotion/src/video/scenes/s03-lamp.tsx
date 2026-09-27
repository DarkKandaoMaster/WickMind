// s03 一盏小灯：底座里升起灯芯 → 火星 → 火苗长出、暖光扩散 → 睁眼（meadow 微笑）、底座染成暖色 →
// 右侧写出字标 WickMind，"Wick""Mind"分开各标"灯芯""心智"再合拢 → 小灯分身成四个学段（底座色 + 表情 + 学段名 + 人设关键词）。
import React from "react";
import { AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { EASE_CAMERA, fadeIn, mix, progress, rise, stagger } from "../anim";
import { COLORS, FONT, PROFILES, ProfileId, hexA } from "../theme";
import { PaperBackground } from "../components/PaperBackground";
import { Mascot } from "../components/Mascot";
import { NarrationClip, clipFrames } from "../narration";

// ── 时间表 ────────────────────────────────────────────────
const VO1 = 18;
const T_BASE = 8;
const T_WICK = 18; // 灯芯升起（20 帧）
const T_SPARK = 40;
const T_FLAME = 46; // 火苗长出
const T_EYES = 80; // 睁眼 + 底座染色
const T_SHIFT = 100; // 小灯左移，给字标让位
const T_WORD = 110;
const T_SPLIT = 146;
const T_MERGE = 196;
const VO2 = VO1 + clipFrames("n05") + 8;
const T_UP = VO2 - 4; // 字标组上移缩小
const T_FOUR = VO2 + 18; // 四个学段依次弹入（间隔 8 帧 ≈ 0.25 s）
export const SCENE_03_DURATION = VO2 + clipFrames("n06") + 24 + 15;

const S = 300; // 主小灯尺寸
const CY = 520;

const PERSONA: { id: ProfileId; word: string }[] = [
  { id: "p1", word: "讲故事" },
  { id: "p2", word: "爱动手" },
  { id: "p3", word: "鼓励探究" },
  { id: "p4", word: "严谨启发" },
];

export const Scene03: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  // 主小灯位置：中心 → 左移 → 随字标组上移缩小
  const shift = progress(frame, T_SHIFT, 26, EASE_CAMERA);
  const up = progress(frame, T_UP, 28, EASE_CAMERA);
  const groupScale = mix(1, 0.5, up);
  const groupDy = mix(0, 210 - CY, up);
  const mx = mix(960, 590, shift);

  const flame = frame < T_FLAME ? 0 : spring({ frame: frame - T_FLAME, fps, config: { damping: 9, stiffness: 110 } });
  const wick = progress(frame, T_WICK, 20);
  const spark = interpolate(frame, [T_SPARK, T_SPARK + 4, T_FLAME + 6], [0, 1, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  const glow = progress(frame, T_FLAME, 40);
  const eyes = frame >= T_EYES;
  const eyePop = eyes ? spring({ frame: frame - T_EYES, fps, config: { damping: 10, stiffness: 200 } }) : 0;
  const warm = progress(frame, T_EYES, 16);
  const baseColors: [string, string] = [
    `color-mix(in srgb, ${COLORS.glowDeep} ${Math.round(warm * 100)}%, ${COLORS.muted})`,
    `color-mix(in srgb, ${COLORS.ink2} ${Math.round(warm * 100)}%, ${COLORS.muted})`,
  ];

  // 字标：Wick / Mind 分开再合拢
  const split = progress(frame, T_SPLIT, 18) * (1 - progress(frame, T_MERGE, 18, EASE_CAMERA));
  const partLabel = fadeIn(frame, T_SPLIT + 8, 12) * (1 - progress(frame, T_MERGE - 4, 10));
  const joinLabel = fadeIn(frame, T_MERGE + 10, 14);
  const wordIn = fadeIn(frame, T_WORD, 16);

  const left = mx - S / 2;
  const top = CY - S / 2;

  return (
    <AbsoluteFill>
      <PaperBackground glowAt={{ x: 960, y: 420 }} glowStrength={0.6} />

      {/* 暖光径向扩散（跟着小灯走） */}
      <AbsoluteFill
        style={{
          background: `radial-gradient(${Math.round(mix(40, 760, glow))}px ${Math.round(mix(40, 600, glow))}px at ${960 + (mx - 960) * groupScale}px ${CY + groupDy}px, ${hexA(COLORS.glow, 0.35 * glow * (1 - 0.5 * up))} 0%, ${hexA(COLORS.glowSoft, 0.4 * glow)} 40%, rgba(255,241,214,0) 75%)`,
        }}
      />

      {/* 字标组：主小灯 + WickMind（后段整体上移缩小） */}
      <div
        style={{
          position: "absolute",
          inset: 0,
          transformOrigin: `960px ${CY}px`,
          translate: `0px ${groupDy}px`,
          scale: String(groupScale),
        }}
      >
        <div style={{ position: "absolute", left, top, scale: String(1 + 0.06 * Math.sin(eyePop * Math.PI)) }}>
          <Mascot
            size={S}
            aura={false}
            flame={flame}
            mood={eyes ? "meadow" : "none"}
            baseColors={frame < T_EYES + 16 ? baseColors : undefined}
            bob={frame > T_EYES + 10}
            style={{ opacity: fadeIn(frame, T_BASE, 10) }}
          />
          {/* 灯芯：火苗长大后被盖住 */}
          <svg width={S} height={S} viewBox="0 0 64 64" style={{ position: "absolute", left: 0, top: 0, overflow: "visible", opacity: 1 - progress(frame, T_FLAME + 10, 10) }}>
            <line x1="32" y1="53" x2="32" y2={53 - 12 * wick} stroke={COLORS.ink} strokeWidth={0.9} strokeLinecap="round" />
            <circle cx="32" cy="40.5" r={2.2 * spark} fill={COLORS.glow} />
            <circle cx="32" cy="40.5" r={5 * spark} fill={hexA(COLORS.glow, 0.35)} />
          </svg>
        </div>

        {/* 字标 */}
        <div
          style={{
            position: "absolute",
            left: 770,
            top: CY - 100,
            height: 200,
            display: "flex",
            alignItems: "center",
            opacity: wordIn,
            translate: `${(1 - wordIn) * 24}px 0px`,
            fontFamily: FONT.serif,
            fontSize: 150,
            fontWeight: 600,
            color: COLORS.ink,
            letterSpacing: "-0.01em",
          }}
        >
          {[
            { t: "Wick", zh: "灯芯", dx: -34 * split },
            { t: "Mind", zh: "心智", dx: 34 * split },
          ].map((w) => (
            <div key={w.t} style={{ position: "relative", translate: `${w.dx}px 0px` }}>
              {w.t}
              <div
                style={{
                  position: "absolute",
                  left: 0,
                  right: 0,
                  top: 196,
                  textAlign: "center",
                  fontFamily: FONT.serif,
                  fontSize: 48,
                  fontWeight: 500,
                  color: COLORS.glowDeep,
                  opacity: partLabel,
                  translate: `0px ${(1 - partLabel) * 10}px`,
                }}
              >
                {w.zh}
              </div>
            </div>
          ))}
          <div
            style={{
              position: "absolute",
              left: 0,
              right: 0,
              top: 196,
              textAlign: "center",
              fontFamily: FONT.serif,
              fontSize: 48,
              fontWeight: 500,
              color: COLORS.glowDeep,
              letterSpacing: "0.1em",
              opacity: joinLabel,
            }}
          >
            灯芯 + 心智
          </div>
        </div>
      </div>

      {/* 四个学段 */}
      {PERSONA.map((p, i) => {
        const at = stagger(i, T_FOUR, 8);
        if (frame < at) return null;
        const pop = spring({ frame: frame - at, fps, config: { damping: 11, stiffness: 150 } });
        const cx = 330 + i * 420;
        const prof = PROFILES[p.id];
        // 从主小灯位置"分身"飞出
        const fromX = 960 + (590 - 960) * 0.5;
        const fromY = 210;
        const x = mix(fromX, cx, Math.min(1, pop));
        const y = mix(fromY, 610, Math.min(1, pop));
        const txt = fadeIn(frame, at + 10, 14);
        return (
          <React.Fragment key={p.id}>
            <div style={{ position: "absolute", left: x - 85, top: y - 85, scale: String(0.4 + 0.6 * pop) }}>
              <Mascot profile={p.id} size={170} bob />
            </div>
            <div
              style={{
                position: "absolute",
                left: cx - 190,
                width: 380,
                top: 712,
                display: "flex",
                flexDirection: "column",
                alignItems: "center",
                gap: 10,
                opacity: txt,
                translate: `0px ${rise(frame, at + 10, 20, 14)}px`,
              }}
            >
              <div style={{ display: "flex", alignItems: "center", gap: 10, fontFamily: FONT.sans, fontSize: 30, fontWeight: 600, color: prof.primaryDeep }}>
                <span style={{ width: 14, height: 14, borderRadius: 7, backgroundColor: prof.primary }} />
                {prof.label}
              </div>
              <div style={{ fontFamily: FONT.serif, fontSize: 40, fontWeight: 600, color: COLORS.ink }}>“{p.word}”</div>
            </div>
          </React.Fragment>
        );
      })}

      <NarrationClip id="n05" at={VO1} />
      <NarrationClip id="n06" at={VO2} />
    </AbsoluteFill>
  );
};
