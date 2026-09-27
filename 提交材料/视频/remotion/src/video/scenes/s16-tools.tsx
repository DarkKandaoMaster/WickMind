// s16 每一轮只给"当前步骤"的工具：顶部与产品一致的步骤条（p2 绿）；左边一只墨线的手 = 模型，右边工具架上五张工具卡。
// 讲一讲：全部上锁、手是空的（tools = ∅）→ 看动画：只有"动画"解锁并滑进手里 → 闯关练习：动画回架、"练习"进手；
// 下方淡入一行公式：本轮工具 = { g ∣ 模态(g) = 当前步骤 }。
import React from "react";
import { AbsoluteFill, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { EASE_CAMERA, fadeIn, mix, progress, rise, stagger } from "../anim";
import { COLORS, FONT, PROFILES, SHADOW, hexA } from "../theme";
import { PaperBackground } from "../components/PaperBackground";
import { NarrationClip, clipFrames } from "../narration";

// ── 时间表 ────────────────────────────────────────────────
const VO1 = 15;
const T_BAR = 14;
const T_SHELF = 52;
const T_HAND = 76;
const T_STEP0 = 104; // 指示环停在"讲一讲"
const T_LOCK = 120; // 五把锁依次落下（间隔 4）
const T_EMPTY = 146; // tools = ∅
const VO2 = VO1 + clipFrames("n31") + 6;
const T_STEP1 = VO2 + Math.round(clipFrames("n32") * 0.42); // "看动画时……"
const T_GRAB1 = T_STEP1 + 18;
const T_STEP2 = VO2 + clipFrames("n32") - 30;
const T_GRAB2 = T_STEP2 + 20;
const T_FORMULA = T_GRAB2 + 16;
export const SCENE_16_DURATION = Math.max(VO2 + clipFrames("n32"), T_FORMULA + 40) + 20 + 15;

const P2 = PROFILES.p2;
const STEPS = [
  { label: "讲一讲", w: 108 },
  { label: "看动画", w: 108 },
  { label: "闯关练习", w: 144 },
  { label: "小结", w: 72 },
];
const BAR_Y = 170;
const STEP_X = [420, 800, 1200, 1620];

const TOOLS = ["动画", "练习", "编程", "绘本", "课件"];
const CARD = { w: 184, h: 214 };
const SHELF = { x: 700, y: 690, w: 1120 };
const cardHome = (i: number) => ({ x: SHELF.x + 30 + i * 218, y: SHELF.y - CARD.h });
const HAND_SLOT = { x: 220, y: 380 };

const LINE = { stroke: COLORS.ink, strokeWidth: 3, strokeLinecap: "round", strokeLinejoin: "round", fill: "none" } as const;

const ToolIcon: React.FC<{ i: number; color: string }> = ({ i, color }) => {
  const L = { ...LINE, stroke: color };
  if (i === 0)
    return (
      <svg width={80} height={70} viewBox="0 0 80 70">
        <rect x="8" y="26" width="64" height="38" rx="4" {...L} />
        <path d="M8 26 L66 10 L70 22 L10 36" {...L} />
        <path d="M22 22 L28 32 M38 17 L44 28 M54 13 L60 24" {...L} />
      </svg>
    );
  if (i === 1)
    return (
      <svg width={80} height={70} viewBox="0 0 80 70">
        <path d="M22 18 H58 C70 18 76 30 76 44 C76 58 66 62 58 54 L52 48 H28 L22 54 C14 62 4 58 4 44 C4 30 10 18 22 18Z" {...L} />
        <path d="M20 30 v16 M12 38 h16" {...L} />
        <circle cx="54" cy="34" r="3.5" fill={color} />
        <circle cx="62" cy="42" r="3.5" fill={color} />
      </svg>
    );
  if (i === 2)
    return (
      <div style={{ height: 70, display: "flex", alignItems: "center", fontFamily: FONT.mono, fontSize: 46, fontWeight: 700, color }}>
        {"</>"}
      </div>
    );
  if (i === 3)
    return (
      <svg width={80} height={70} viewBox="0 0 80 70">
        <path d="M40 16 C30 10 18 10 6 14 V60 C18 56 30 56 40 62 C50 56 62 56 74 60 V14 C62 10 50 10 40 16Z" {...L} />
        <path d="M40 16 V62" {...L} />
      </svg>
    );
  return (
    <svg width={80} height={70} viewBox="0 0 80 70">
      <rect x="6" y="8" width="68" height="44" rx="4" {...L} />
      <path d="M40 52 V64 M28 64 H52 M16 22 H48 M16 34 H40" {...L} />
    </svg>
  );
};

const Lock: React.FC<{ open: number }> = ({ open }) => (
  <svg width={46} height={54} viewBox="0 0 46 54" style={{ overflow: "visible" }}>
    <path d={`M13 24 V${16 - 8 * open} C13 ${2 - 8 * open} 33 ${2 - 8 * open} 33 ${16 - 8 * open} V${24 - 10 * open}`} {...LINE} strokeWidth={4} />
    <rect x="5" y="23" width="36" height="28" rx="6" fill={COLORS.ink} />
    <circle cx="23" cy="36" r="4" fill={COLORS.card} />
  </svg>
);

const Hand: React.FC = () => (
  <svg width={340} height={230} viewBox="0 0 340 230" style={{ overflow: "visible" }}>
    {/* 手背 → 手掌朝上，四指向右平伸，拇指上翘 */}
    <path
      d="M10 150 C50 146 80 138 110 130 C150 120 200 118 250 118 C270 118 274 138 256 142 L200 146 C240 148 280 148 300 150 C320 152 320 174 300 174 L205 172 C245 176 280 178 294 182 C312 186 308 206 290 204 L200 196 C230 202 256 206 266 210 C282 216 274 234 256 230 C210 222 170 216 130 214 C90 212 50 208 10 206"
      {...LINE}
      fill={COLORS.card}
      strokeWidth={3.5}
    />
    <path d="M118 130 C122 100 136 76 156 62 C170 52 184 66 172 80 C160 94 156 110 158 124" {...LINE} fill={COLORS.card} strokeWidth={3.5} />
    <path d="M10 150 L10 206" {...LINE} strokeWidth={3.5} />
  </svg>
);

export const Scene16: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  // 当前步骤：0 讲一讲 → 1 看动画 → 2 闯关练习
  const move1 = progress(frame, T_STEP1, 16, EASE_CAMERA);
  const move2 = progress(frame, T_STEP2, 16, EASE_CAMERA);
  const ringX = mix(mix(STEP_X[0], STEP_X[1], move1), STEP_X[2], move2);
  const current = frame >= T_STEP2 + 8 ? 2 : frame >= T_STEP1 + 8 ? 1 : 0;
  const ringIn = progress(frame, T_STEP0, 14);

  // 哪张卡在手里：动画 T_GRAB1 ～ T_STEP2+?，练习 T_GRAB2 起
  const inHand = (i: number): number => {
    if (i === 0) return progress(frame, T_GRAB1, 24, EASE_CAMERA) * (1 - progress(frame, T_STEP2 + 6, 22, EASE_CAMERA));
    if (i === 1) return progress(frame, T_GRAB2, 24, EASE_CAMERA);
    return 0;
  };
  const unlocked = (i: number): number => {
    if (i === 0) return progress(frame, T_STEP1 + 8, 10) * (1 - progress(frame, T_STEP2 + 6, 10));
    if (i === 1) return progress(frame, T_STEP2 + 10, 10);
    return 0;
  };
  const toolsText = frame >= T_GRAB2 + 14 ? "tools = { 练习 }" : frame >= T_GRAB1 + 14 && frame < T_STEP2 + 18 ? "tools = { 动画 }" : "tools = ∅";
  const toolsKey = toolsText;
  const toolsSince = frame >= T_GRAB2 + 14 ? frame - T_GRAB2 - 14 : frame >= T_GRAB1 + 14 && frame < T_STEP2 + 18 ? frame - T_GRAB1 - 14 : frame >= T_STEP2 + 18 ? frame - T_STEP2 - 18 : frame - T_EMPTY;

  return (
    <AbsoluteFill>
      <PaperBackground tint="p2" glowAt={{ x: 420, y: 440 }} />

      {/* ── 步骤条 ── */}
      <div style={{ position: "absolute", left: 180, top: BAR_Y - 22, fontFamily: FONT.sans, fontSize: 30, fontWeight: 600, color: COLORS.muted, letterSpacing: "0.04em", opacity: fadeIn(frame, T_BAR, 12) }}>本节</div>
      {STEPS.map((s, i) => {
        const at = stagger(i, T_BAR + 4, 6);
        const state = i < current ? "done" : i === current && frame >= T_STEP0 ? "current" : "todo";
        const op = fadeIn(frame, at, 12);
        const cx = STEP_X[i];
        return (
          <React.Fragment key={s.label}>
            {i < STEPS.length - 1 ? (
              <div style={{ position: "absolute", left: cx + 34 + s.w + 20, width: STEP_X[i + 1] - 34 - 18 - (cx + 34 + s.w + 20), top: BAR_Y - 1, height: 2, backgroundColor: COLORS.border, opacity: op }} />
            ) : null}
            <div style={{ position: "absolute", left: cx - 22, top: BAR_Y - 22, width: 44, height: 44, opacity: op, translate: `0px ${rise(frame, at, 18, 10)}px` }}>
              {state === "done" ? (
                <svg width={44} height={44} viewBox="0 0 44 44">
                  <circle cx="22" cy="22" r="22" fill={P2.primary} />
                  <path d="M13 22.5 L19.5 29 L31 16" fill="none" stroke={COLORS.card} strokeWidth={4.5} strokeLinecap="round" strokeLinejoin="round" />
                </svg>
              ) : state === "current" ? (
                <svg width={44} height={44} viewBox="0 0 44 44">
                  <circle cx="22" cy="22" r="19.5" fill={COLORS.card} stroke={P2.primary} strokeWidth={5} />
                  <circle cx="22" cy="22" r="9" fill={P2.primary} />
                </svg>
              ) : (
                <svg width={44} height={44} viewBox="0 0 44 44">
                  <circle cx="22" cy="22" r="20.5" fill="none" stroke={COLORS.border} strokeWidth={3} />
                </svg>
              )}
            </div>
            <div
              style={{
                position: "absolute",
                left: cx + 34,
                top: BAR_Y - 24,
                fontFamily: FONT.sans,
                fontSize: 36,
                fontWeight: state === "current" ? 700 : 500,
                color: state === "current" ? COLORS.ink : state === "done" ? COLORS.ink2 : COLORS.muted,
                whiteSpace: "nowrap",
                opacity: op,
              }}
            >
              {s.label}
            </div>
          </React.Fragment>
        );
      })}
      {/* 指示环（暖光）：沿连线滑动 */}
      <div
        style={{
          position: "absolute",
          left: ringX - 36,
          top: BAR_Y - 36,
          width: 72,
          height: 72,
          borderRadius: 36,
          border: `4px solid ${COLORS.glow}`,
          boxShadow: `0 0 18px ${hexA(COLORS.glow, 0.55)}`,
          opacity: ringIn,
          scale: String(0.6 + 0.4 * ringIn),
        }}
      />
      <div style={{ position: "absolute", left: 180, right: 180, top: BAR_Y + 62, height: 1, backgroundColor: COLORS.borderSoft, opacity: fadeIn(frame, T_BAR, 12) }} />

      {/* ── 模型：一只手 ── */}
      <div style={{ position: "absolute", left: 90, top: 470, opacity: fadeIn(frame, T_HAND, 14), translate: `0px ${rise(frame, T_HAND, 22, 18)}px` }}>
        <Hand />
      </div>
      <div style={{ position: "absolute", left: 90, width: 340, top: 720, textAlign: "center", fontFamily: FONT.sans, fontSize: 30, fontWeight: 600, color: COLORS.ink2, opacity: fadeIn(frame, T_HAND + 6, 12) }}>
        模型
      </div>
      <div
        key={toolsKey}
        style={{
          position: "absolute",
          left: 90,
          width: 520,
          top: 790,
          fontFamily: FONT.mono,
          fontSize: 38,
          fontWeight: 700,
          color: toolsText.includes("∅") ? COLORS.ink2 : P2.primaryDeep,
          opacity: frame >= T_EMPTY ? fadeIn(toolsSince, 0, 10) : 0,
          translate: `0px ${(1 - progress(toolsSince, 0, 12)) * 10}px`,
        }}
      >
        {toolsText}
      </div>

      {/* ── 工具架 ── */}
      <div
        style={{
          position: "absolute",
          left: SHELF.x,
          top: SHELF.y,
          width: SHELF.w,
          height: 24,
          borderRadius: 6,
          backgroundColor: "#C9A77A",
          border: `3px solid ${COLORS.ink}`,
          boxShadow: SHADOW.card,
          opacity: fadeIn(frame, T_SHELF, 12),
        }}
      />
      {[0.12, 0.88].map((p) => (
        <div key={p} style={{ position: "absolute", left: SHELF.x + SHELF.w * p - 8, top: SHELF.y + 24, width: 16, height: 60, backgroundColor: "#B08B5E", border: `3px solid ${COLORS.ink}`, borderTop: "none", opacity: fadeIn(frame, T_SHELF, 12) }} />
      ))}
      {TOOLS.map((t, i) => {
        const at = stagger(i, T_SHELF + 8, 6);
        const pop = spring({ frame: frame - at, fps, config: { damping: 13, stiffness: 140 } });
        const home = cardHome(i);
        const h = inHand(i);
        const x = mix(home.x, HAND_SLOT.x, h);
        const y = mix(home.y, HAND_SLOT.y, h) - Math.sin(h * Math.PI) * 120;
        const lockAt = stagger(i, T_LOCK, 4);
        const lockDrop = spring({ frame: frame - lockAt, fps, config: { damping: 10, stiffness: 160 } });
        const relock = i === 0 ? progress(frame, T_STEP2 + 20, 10) : 0;
        const un = unlocked(i);
        const locked = frame >= lockAt;
        const gray = locked ? Math.max(0, lockDrop - un) : 0;
        const col = un > 0.5 ? P2.primaryDeep : COLORS.ink;
        return (
          <div
            key={t}
            style={{
              position: "absolute",
              left: x,
              top: y + (1 - pop) * 40,
              width: CARD.w,
              height: CARD.h,
              opacity: Math.min(1, pop * 1.5),
              zIndex: h > 0 ? 5 : 1,
              rotate: `${-6 * Math.sin(h * Math.PI)}deg`,
            }}
          >
            <div
              style={{
                width: "100%",
                height: "100%",
                borderRadius: 12,
                backgroundColor: un > 0.5 ? P2.primarySoft : COLORS.card,
                border: `3px solid ${un > 0.5 ? P2.primary : COLORS.ink}`,
                boxShadow: un > 0.5 ? `0 0 0 6px ${hexA(P2.primary, 0.18)}, ${SHADOW.pop}` : SHADOW.card,
                display: "flex",
                flexDirection: "column",
                alignItems: "center",
                justifyContent: "center",
                gap: 16,
                filter: `grayscale(${gray}) opacity(${1 - 0.5 * gray})`,
              }}
            >
              <ToolIcon i={i} color={col} />
              <div style={{ fontFamily: FONT.sans, fontSize: 32, fontWeight: 600, color: col }}>{t}</div>
            </div>
            {locked ? (
              <div
                style={{
                  position: "absolute",
                  right: -14,
                  top: -22 + (1 - lockDrop) * -60,
                  opacity: Math.min(1, lockDrop * 2) * (1 - un * (1 - relock)) ,
                }}
              >
                <Lock open={un} />
              </div>
            ) : null}
          </div>
        );
      })}

      {/* ── 公式 ── */}
      <div
        style={{
          position: "absolute",
          left: SHELF.x,
          width: SHELF.w,
          top: 800,
          textAlign: "center",
          fontFamily: FONT.serif,
          fontSize: 44,
          color: COLORS.ink,
          whiteSpace: "nowrap",
          opacity: fadeIn(frame, T_FORMULA, 16),
          translate: `0px ${rise(frame, T_FORMULA, 22, 14)}px`,
        }}
      >
        本轮工具 = {"{ "}
        <span style={{ fontFamily: FONT.mono }}>g</span> ∣ 模态(<span style={{ fontFamily: FONT.mono }}>g</span>) = 当前步骤{" }"}
      </div>

      <NarrationClip id="n31" at={VO1} />
      <NarrationClip id="n32" at={VO2} />
    </AbsoluteFill>
  );
};
