// s02 同一门课，两头的讲法：分屏（左 sunrise 浅 / 右 graphite 浅）；左边绘本翻三页（猫、键盘、问号），
// 右边深色代码卡逐字出现 + 上方公式；然后一张灰色"课件"卡和一个聊天框落在正中，试图左右伸开盖住两边又弹回，
// 两边头顶的问号变成"……"。
import React from "react";
import { AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { EASE_CAMERA, EASE_OUT, fadeIn, mix, progress, rise } from "../anim";
import { COLORS, FONT, PROFILES, SHADOW, hexA } from "../theme";
import { PaperBackground } from "../components/PaperBackground";
import { Kid, SpeechBubble, Teen } from "../components/Sketch";
import { NarrationClip, clipFrames } from "../narration";

// ── 时间表 ────────────────────────────────────────────────
const VO1 = 20;
const T_BOOK = 26;
const FLIPS = [58, 92, 126]; // 三次翻页的开始帧（每次 16 帧）
const T_CODE = 96;
const CODE = "z = sum(w[i]*x[i]) + b";
const VO2 = VO1 + clipFrames("n03") + 8;
const T_DROP = VO2 + 4;
const T_STRETCH_L = T_DROP + 40;
const T_STRETCH_R = T_STRETCH_L + 30;
const T_DOTS = T_STRETCH_L + 22;
const T_SHAKE = T_STRETCH_R + 30;
export const SCENE_02_DURATION = Math.max(VO2 + clipFrames("n04") + 30, T_SHAKE + 45) + 15;

const GROUND = 830;
const LINE = { stroke: COLORS.ink, strokeWidth: 3, strokeLinecap: "round", strokeLinejoin: "round", fill: "none" } as const;

/** 绘本插画：0 猫 / 1 键盘 / 2 问号 */
const Illustration: React.FC<{ k: number }> = ({ k }) => {
  if (k === 0)
    return (
      <svg width={150} height={150} viewBox="0 0 150 150">
        <path d="M35 60 L42 22 L66 46 Q75 44 84 46 L108 22 L115 60" {...LINE} fill={hexA(PROFILES.p1.primary, 0.25)} />
        <circle cx="75" cy="82" r="44" {...LINE} fill={hexA(PROFILES.p1.primary, 0.25)} />
        <circle cx="60" cy="78" r="4" fill={COLORS.ink} />
        <circle cx="90" cy="78" r="4" fill={COLORS.ink} />
        <path d="M70 92 q5 5 10 0" {...LINE} />
        <path d="M30 88 h18 M102 88 h18" {...LINE} strokeWidth={2} />
      </svg>
    );
  if (k === 1)
    return (
      <svg width={150} height={150} viewBox="0 0 150 150">
        <rect x="14" y="44" width="122" height="66" rx="10" {...LINE} fill={COLORS.card} />
        {[0, 1, 2].map((r) =>
          [0, 1, 2, 3, 4].map((c) => (
            <rect key={`${r}-${c}`} x={26 + c * 21} y={54 + r * 16} width={14} height={10} rx={2} fill={hexA(COLORS.ink, 0.55)} />
          )),
        )}
      </svg>
    );
  return (
    <svg width={150} height={150} viewBox="0 0 150 150">
      <text x="75" y="118" textAnchor="middle" fontFamily={FONT.serif} fontSize={120} fontWeight={700} fill={PROFILES.p1.primary}>
        ?
      </text>
    </svg>
  );
};

/** 翻开的绘本：左页插画、右页几行"字"；flip 0～1 = 右页翻到左边 */
const PictureBook: React.FC<{ x: number; y: number; page: number; flip: number; opacity: number; lift: number }> = ({
  x,
  y,
  page,
  flip,
  opacity,
  lift,
}) => {
  const W = 180;
  const H = 230;
  const pageStyle: React.CSSProperties = {
    position: "absolute",
    top: 0,
    width: W,
    height: H,
    backgroundColor: COLORS.card,
    border: `3px solid ${COLORS.ink}`,
    display: "flex",
    alignItems: "center",
    justifyContent: "center",
  };
  const textLines = (
    <div style={{ display: "flex", flexDirection: "column", gap: 16, width: 110 }}>
      {[1, 0.8, 0.95, 0.6].map((w, i) => (
        <div key={i} style={{ height: 8, width: `${w * 100}%`, borderRadius: 4, backgroundColor: hexA(COLORS.ink, 0.18) }} />
      ))}
    </div>
  );
  // 翻页的那一张：前半程是右页（绕书脊压扁），后半程是新左页（展开）
  const sx = flip < 0.5 ? 1 - flip * 2 : (flip - 0.5) * 2;
  const flipping = flip > 0 && flip < 1;
  return (
    <div style={{ position: "absolute", left: x - W, top: y, width: W * 2, height: H, opacity, translate: `0px ${lift}px` }}>
      <div style={{ ...pageStyle, left: 0, borderRadius: "12px 0 0 12px", boxShadow: SHADOW.card }}>
        <Illustration k={flip >= 0.5 ? Math.min(page + 1, 2) : page} />
      </div>
      <div style={{ ...pageStyle, left: W - 3, borderRadius: "0 12px 12px 0", boxShadow: SHADOW.card }}>{textLines}</div>
      {flipping ? (
        <div
          style={{
            ...pageStyle,
            left: flip < 0.5 ? W - 3 : 0,
            borderRadius: flip < 0.5 ? "0 12px 12px 0" : "12px 0 0 12px",
            transformOrigin: flip < 0.5 ? "left center" : "right center",
            scale: `${Math.max(0.02, sx)} 1`,
            backgroundColor: flip < 0.5 ? COLORS.card : COLORS.background,
          }}
        >
          {flip < 0.5 ? textLines : null}
        </div>
      ) : null}
    </div>
  );
};

const HeadBubble: React.FC<{ x: number; y: number; dots: boolean; opacity: number; tint: string }> = ({ x, y, dots, opacity, tint }) => (
  <SpeechBubble x={x - 60} y={y} w={120} h={76} opacity={opacity}>
    <div style={{ fontFamily: FONT.serif, fontSize: dots ? 34 : 46, fontWeight: 700, color: tint, letterSpacing: dots ? "0.05em" : undefined, translate: dots ? "0px -6px" : undefined }}>
      {dots ? "……" : "？"}
    </div>
  </SpeechBubble>
);

export const Scene02: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const split = progress(frame, 0, 20, EASE_CAMERA);
  const titleIn = fadeIn(frame, 12, 16);

  // 绘本：当前页 = 已完成的翻页数
  let page = 0;
  let flip = 0;
  FLIPS.forEach((f, i) => {
    if (frame >= f + 16) page = Math.min(i + 1, 2);
    else if (frame >= f) {
      page = Math.min(i, 2);
      flip = progress(frame, f, 16, EASE_CAMERA);
    }
  });
  // 第三次翻页后停在问号：只有两张新插画（猫 → 键盘 → 问号），第三次翻回问号本身即可
  const bookIn = fadeIn(frame, T_BOOK, 14);

  const typed = Math.floor(interpolate(frame, [T_CODE + 14, T_CODE + 14 + CODE.length * 1.6], [0, CODE.length], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }));
  const codeIn = fadeIn(frame, T_CODE, 14);
  const formulaIn = progress(frame, T_CODE + 40, 18);

  // 课件卡 + 聊天框：从顶部落下
  const drop = spring({ frame: frame - T_DROP, fps, config: { damping: 14, stiffness: 120 } });
  const dropChat = spring({ frame: frame - T_DROP - 6, fps, config: { damping: 14, stiffness: 120 } });
  const stretch = (start: number) =>
    interpolate(frame, [start, start + 12, start + 26], [1, 1.42, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: EASE_OUT });
  const sL = stretch(T_STRETCH_L);
  const sR = stretch(T_STRETCH_R);
  const origin = frame < T_STRETCH_R ? "right center" : "left center";
  const scaleX = frame < T_STRETCH_R ? sL : sR;
  const shake = frame >= T_SHAKE && frame < T_SHAKE + 14 ? 5 * Math.sin((frame - T_SHAKE) * 2.2) * (1 - (frame - T_SHAKE) / 14) : 0;
  const dots = frame >= T_DOTS;

  const CARD_W = 480;
  const CARD_X = 960 - CARD_W / 2;

  return (
    <AbsoluteFill>
      <PaperBackground glowAt={{ x: 960, y: 300 }} />
      {/* 分屏底色：从中线向两边铺开 */}
      <div style={{ position: "absolute", top: 0, bottom: 0, right: 960, width: 960 * split, backgroundColor: hexA(PROFILES.p1.primarySoft, 0.75) }} />
      <div style={{ position: "absolute", top: 0, bottom: 0, left: 960, width: 960 * split, backgroundColor: hexA(PROFILES.p4.primarySoft, 0.85) }} />
      <div style={{ position: "absolute", left: 958, top: 0, bottom: 0, width: 4, backgroundColor: hexA(COLORS.muted, 0.5), opacity: split }} />

      {/* 标题 */}
      <div
        style={{
          position: "absolute",
          left: 0,
          right: 0,
          top: 64,
          textAlign: "center",
          fontFamily: FONT.serif,
          fontSize: 54,
          fontWeight: 600,
          color: COLORS.ink,
          opacity: titleIn,
          translate: `0px ${rise(frame, 12, 22, 16)}px`,
        }}
      >
        <span style={{ backgroundColor: COLORS.background, padding: "4px 28px", borderRadius: 14 }}>同一门 AI 通识课</span>
      </div>

      {/* 左：小孩 + 绘本 */}
      <Kid x={150} y={GROUND} scale={0.82} />
      <HeadBubble x={170} y={GROUND - 320 * 0.82 - 120} dots={dots} opacity={fadeIn(frame, 8, 12)} tint={PROFILES.p1.primaryDeep} />
      <PictureBook x={450} y={440} page={page} flip={flip} opacity={bookIn} lift={rise(frame, T_BOOK, 22, 20)} />
      <div style={{ position: "absolute", left: 270, width: 360, top: 692, textAlign: "center", fontFamily: FONT.sans, fontSize: 28, fontWeight: 600, color: PROFILES.p1.primaryDeep, opacity: bookIn }}>
        讲故事
      </div>

      {/* 右：公式 + 代码卡 + 少年 */}
      <div
        style={{
          position: "absolute",
          left: 1300,
          width: 390,
          top: 372,
          textAlign: "center",
          fontFamily: FONT.serif,
          fontSize: 50,
          color: COLORS.ink,
          opacity: formulaIn,
          translate: `0px ${(1 - formulaIn) * 16}px`,
          whiteSpace: "nowrap",
        }}
      >
        <i>z</i> = Σ <i>w</i>
        <sub style={{ fontSize: 28 }}>
          <i>i</i>
        </sub>
        <i>x</i>
        <sub style={{ fontSize: 28 }}>
          <i>i</i>
        </sub>{" "}
        + <i>b</i>
      </div>
      <div
        style={{
          position: "absolute",
          left: 1300,
          width: 390,
          top: 470,
          height: 176,
          borderRadius: 14,
          backgroundColor: "#1E1B17",
          boxShadow: SHADOW.pop,
          opacity: codeIn,
          translate: `0px ${rise(frame, T_CODE, 22, 20)}px`,
          padding: "22px 24px",
          fontFamily: FONT.mono,
          fontSize: 25,
          lineHeight: 1.7,
          color: "#EDE6DA",
          whiteSpace: "pre",
        }}
      >
        <div style={{ color: hexA("#EDE6DA", 0.45) }}># 神经元</div>
        <div>
          {CODE.slice(0, typed)}
          <span style={{ opacity: typed < CODE.length || Math.floor(frame / 15) % 2 === 0 ? 1 : 0, color: COLORS.glow }}>▍</span>
        </div>
        <div style={{ color: hexA("#EDE6DA", 0.45) }}>print(z)</div>
      </div>
      <div style={{ position: "absolute", left: 1300, width: 390, top: 692, textAlign: "center", fontFamily: FONT.sans, fontSize: 28, fontWeight: 600, color: PROFILES.p4.primaryDeep, opacity: codeIn }}>
        讲原理、写代码
      </div>
      <Teen x={1800} y={GROUND} scale={0.72} />
      <HeadBubble x={1790} y={GROUND - 440 * 0.72 - 110} dots={dots} opacity={fadeIn(frame, 8, 12)} tint={PROFILES.p4.primary} />

      {/* 中间：一套课件 + 一个聊天框 */}
      {frame >= T_DROP ? (
        <div style={{ position: "absolute", left: CARD_X, top: 0, width: CARD_W, translate: `${shake}px 0px` }}>
          <div
            style={{
              position: "absolute",
              left: 0,
              width: CARD_W,
              top: mix(-420, 330, drop),
              height: 270,
              borderRadius: 14,
              backgroundColor: "#D9D3C9",
              border: `3px solid ${COLORS.ink}`,
              boxShadow: SHADOW.paper,
              transformOrigin: origin,
              scale: `${scaleX} 1`,
              display: "flex",
              flexDirection: "column",
              alignItems: "center",
              justifyContent: "center",
              gap: 20,
            }}
          >
            <div style={{ width: 300, display: "flex", flexDirection: "column", gap: 14, opacity: 0.6 }}>
              {[1, 0.75, 0.9].map((w, i) => (
                <div key={i} style={{ height: 10, width: `${w * 100}%`, borderRadius: 5, backgroundColor: COLORS.muted }} />
              ))}
            </div>
            <div style={{ fontFamily: FONT.sans, fontSize: 32, fontWeight: 600, color: COLORS.ink2, scale: `${1 / scaleX} 1` }}>
              一套课件 · 一个聊天框
            </div>
          </div>
          <div
            style={{
              position: "absolute",
              left: 0,
              width: CARD_W,
              top: mix(-120, 628, dropChat),
              height: 66,
              borderRadius: 33,
              backgroundColor: "#E4DED4",
              border: `3px solid ${COLORS.ink}`,
              boxShadow: SHADOW.card,
              transformOrigin: origin,
              scale: `${scaleX} 1`,
              display: "flex",
              alignItems: "center",
              padding: "0 10px 0 28px",
            }}
          >
            <div style={{ flex: 1, fontFamily: FONT.sans, fontSize: 24, color: COLORS.muted, scale: `${1 / scaleX} 1`, transformOrigin: "left center" }}>输入问题…</div>
            <div style={{ width: 44, height: 44, borderRadius: 22, backgroundColor: COLORS.muted }} />
          </div>
        </div>
      ) : null}

      <NarrationClip id="n03" at={VO1} />
      <NarrationClip id="n04" at={VO2} />
    </AbsoluteFill>
  );
};
