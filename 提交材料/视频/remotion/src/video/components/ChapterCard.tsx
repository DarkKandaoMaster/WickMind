// 章节卡。两种：
// - variant="full"：整屏居中的章节开场（序号 + 细线 + 衬线大标题 + 一句副标，身后一个极淡的大号序号水印），
//   放在 PaperBackground 上，通常 2～3 s；
// - variant="corner"：场景进行中挂在左上角的小标签（"02 · 按路线上课"），压在录屏上也能读。
// 两种都自带入场（错峰）与出场（在 durationInFrames 末尾），时长默认取所在 Sequence 的长度。
import React from "react";
import { useCurrentFrame, useVideoConfig } from "remotion";
import { EASE_OUT, fadeIn, progress, rise, stagger } from "../anim";
import { COLORS, FONT, PROFILES, ProfileId, SHADOW, hexA } from "../theme";
import { Mascot } from "./Mascot";

export interface ChapterCardProps {
  /** 序号，数字会补成两位："2" → "02" */
  index: number | string;
  title: string;
  subtitle?: string;
  variant?: "full" | "corner";
  /** 学段：序号与细线用该学段主色（默认暖光深色） */
  profile?: ProfileId;
  /** 卡片可见总帧数，默认 = 所在 Sequence / Composition 的时长 */
  durationInFrames?: number;
  /** 入场延迟帧 */
  delay?: number;
  /** full 变体里在标题左侧放小灯 */
  mascot?: boolean;
}

const pad2 = (v: number | string) => (typeof v === "number" ? String(v).padStart(2, "0") : v);

export const ChapterCard: React.FC<ChapterCardProps> = ({
  index,
  title,
  subtitle,
  variant = "full",
  profile,
  durationInFrames,
  delay = 0,
  mascot = false,
}) => {
  const frame = useCurrentFrame();
  const cfg = useVideoConfig();
  const total = durationInFrames ?? cfg.durationInFrames;
  const accent = profile ? PROFILES[profile].primary : COLORS.glowDeep;
  const exitStart = total - 14;
  const exit = progress(frame, exitStart, 14, EASE_OUT); // 0→1
  const exitOpacity = 1 - exit;
  const exitLift = -12 * exit;
  const num = pad2(index);

  if (variant === "corner") {
    const o = Math.min(fadeIn(frame, delay, 12), exitOpacity);
    return (
      <div
        style={{
          position: "absolute",
          left: 64,
          top: 52,
          display: "flex",
          alignItems: "center",
          gap: 14,
          padding: "10px 20px 10px 16px",
          borderRadius: 999,
          backgroundColor: hexA(COLORS.card, 0.9),
          border: `1px solid ${hexA(COLORS.border, 0.9)}`,
          boxShadow: SHADOW.card,
          backdropFilter: "blur(6px)",
          opacity: o,
          translate: `${-(1 - progress(frame, delay, 18)) * 16}px 0px`,
        }}
      >
        <span style={{ fontFamily: FONT.mono, fontSize: 22, fontWeight: 700, color: accent, letterSpacing: "0.08em" }}>
          {num}
        </span>
        <span style={{ width: 1, height: 20, backgroundColor: COLORS.border }} />
        <span style={{ fontFamily: FONT.serif, fontSize: 26, fontWeight: 600, color: COLORS.ink }}>{title}</span>
      </div>
    );
  }

  const t0 = delay;
  return (
    <div
      style={{
        position: "absolute",
        inset: 0,
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        opacity: exitOpacity,
        translate: `0px ${exitLift}px`,
      }}
    >
      {/* 大号序号水印 */}
      <div
        style={{
          position: "absolute",
          fontFamily: FONT.serif,
          fontWeight: 700,
          fontSize: 560,
          lineHeight: 1,
          color: hexA(COLORS.glow, 0.09),
          letterSpacing: "-0.04em",
          opacity: fadeIn(frame, t0, 30),
          scale: String(1.06 - 0.06 * progress(frame, t0, 60)),
          userSelect: "none",
        }}
      >
        {num}
      </div>

      <div style={{ position: "relative", display: "flex", alignItems: "center", gap: 44 }}>
        {mascot ? (
          <div style={{ opacity: fadeIn(frame, stagger(0, t0), 16), translate: `0px ${rise(frame, stagger(0, t0))}px` }}>
            <Mascot profile={profile} size={132} />
          </div>
        ) : null}
        <div style={{ display: "flex", flexDirection: "column", alignItems: mascot ? "flex-start" : "center" }}>
          <div
            style={{
              display: "flex",
              alignItems: "center",
              gap: 18,
              opacity: fadeIn(frame, stagger(1, t0), 14),
              translate: `0px ${rise(frame, stagger(1, t0), 20, 14)}px`,
            }}
          >
            <span style={{ fontFamily: FONT.mono, fontSize: 30, fontWeight: 700, color: accent, letterSpacing: "0.18em" }}>
              {num}
            </span>
            <span
              style={{
                height: 2,
                width: 72 * progress(frame, stagger(2, t0), 22),
                backgroundColor: accent,
                borderRadius: 1,
              }}
            />
          </div>
          <div
            style={{
              marginTop: 22,
              fontFamily: FONT.serif,
              fontSize: 88,
              fontWeight: 600,
              lineHeight: 1.15,
              letterSpacing: "0.02em",
              color: COLORS.ink,
              opacity: fadeIn(frame, stagger(3, t0), 18),
              translate: `0px ${rise(frame, stagger(3, t0), 26, 30)}px`,
            }}
          >
            {title}
          </div>
          {subtitle ? (
            <div
              style={{
                marginTop: 22,
                fontFamily: FONT.sans,
                fontSize: 32,
                fontWeight: 400,
                letterSpacing: "0.04em",
                color: COLORS.muted,
                opacity: fadeIn(frame, stagger(5, t0), 18),
                translate: `0px ${rise(frame, stagger(5, t0), 24, 18)}px`,
              }}
            >
              {subtitle}
            </div>
          ) : null}
        </div>
      </div>
    </div>
  );
};
