// s15 分工：界面与大脑。左：Next.js 浏览器纸卡（WickMind 线框：侧栏 / 对话栏 / 右侧一张纸）；右：墨色 FastAPI 大脑
// （小灯 + 编排器 / 生成器 / 检索 / 学习记录）。问题纸条沿 /api/* 飞进大脑；大脑 → 界面的 SSE 管道里依次流过
// 出处 / 文字 / 进度 / 成品 / 结束五枚胶囊，到达时线框对应位置亮一下。
import React from "react";
import { AbsoluteFill, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { EASE_CAMERA, fadeIn, mix, progress, rise, stagger } from "../anim";
import { COLORS, FONT, PROFILES, SHADOW, hexA } from "../theme";
import { PaperBackground } from "../components/PaperBackground";
import { Mascot } from "../components/Mascot";
import { NarrationClip, clipFrames } from "../narration";

// ── 时间表 ────────────────────────────────────────────────
const VO1 = 15;
const T_UI = 12;
const T_BRAIN = 50;
const T_CELLS = 84; // 四格依次亮（间隔 10）
const T_ARROW = 132;
const T_SLIP = T_ARROW + 18;
const VO2 = VO1 + clipFrames("n29") + 10;
const T_CAPS = VO2 + 16; // 第一枚胶囊出发
const CAP_STEP = 28;
const CAP_TRAVEL = 30;
export const SCENE_15_DURATION = Math.max(VO2 + clipFrames("n30"), T_CAPS + 4 * CAP_STEP + CAP_TRAVEL + 30) + 20 + 15;

const P2 = PROFILES.p2;
// 界面卡与线框（画布像素）
const UI = { x: 90, y: 320, w: 720, h: 440 };
const BAR = 46;
const SB = { x: UI.x, w: 130 }; // 侧栏
const CHAT = { x: UI.x + 130, w: 218 }; // 对话栏
const DESK = { x: UI.x + 348, w: UI.w - 348 };
const PAPER = { x: DESK.x + 20, y: UI.y + BAR + 20, w: DESK.w - 40, h: UI.h - BAR - 40 };
const INPUT = { x: CHAT.x + 12, y: UI.y + UI.h - 50, w: CHAT.w - 24, h: 34 };
const BRAIN = { x: 1190, y: 260, w: 640, h: 540 };
const ARROW_Y = 400;
const PIPE_Y = 630;

const CAPSULES = [
  { text: "出处", bg: COLORS.muted, fg: COLORS.card, border: COLORS.muted },
  { text: "文字", bg: COLORS.ink, fg: COLORS.card, border: COLORS.ink },
  { text: "进度", bg: COLORS.glow, fg: COLORS.ink, border: COLORS.glowDeep },
  { text: "成品", bg: P2.primary, fg: COLORS.card, border: P2.primaryDeep },
  { text: "结束", bg: COLORS.card, fg: COLORS.ink2, border: COLORS.ink2 },
];

const flash = (frame: number, at: number) => (frame < at ? 0 : Math.max(0, 1 - (frame - at) / 24));

export const Scene15: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const uiPop = spring({ frame: frame - T_UI, fps, config: { damping: 14, stiffness: 120 } });
  const brainPop = spring({ frame: frame - T_BRAIN, fps, config: { damping: 14, stiffness: 120 } });
  const arrow = progress(frame, T_ARROW, 18);
  const arrive = (i: number) => stagger(i, T_CAPS, CAP_STEP) + CAP_TRAVEL;

  // 各胶囊到达后的效果
  const citeFlash = flash(frame, arrive(0));
  const textGrow = progress(frame, arrive(1), 40);
  const progressFill = progress(frame, arrive(2), 26);
  const doneFill = progress(frame, arrive(3), 16);
  const endFlash = flash(frame, arrive(4));
  const inputFlash = flash(frame, T_SLIP - 6);

  // 问题纸条：从输入框出发，先上到箭头起点，再沿箭头进大脑
  const s = progress(frame, T_SLIP, 40, EASE_CAMERA);
  const start = { x: INPUT.x + INPUT.w / 2, y: INPUT.y };
  const mid = { x: UI.x + UI.w + 10, y: ARROW_Y };
  const end = { x: BRAIN.x + 60, y: ARROW_Y };
  const slip =
    s < 0.45
      ? { x: mix(start.x, mid.x, s / 0.45), y: mix(start.y, mid.y, s / 0.45) - Math.sin((s / 0.45) * Math.PI) * 60 }
      : { x: mix(mid.x, end.x, (s - 0.45) / 0.55), y: ARROW_Y };

  return (
    <AbsoluteFill>
      <PaperBackground tint="p2" glowAt={{ x: 1500, y: 400 }} />

      {/* ── 左：Next.js 界面 ── */}
      <div style={{ position: "absolute", left: UI.x, top: UI.y - 96, opacity: fadeIn(frame, T_UI, 14), translate: `0px ${rise(frame, T_UI, 22, 16)}px`, display: "flex", alignItems: "baseline", gap: 16 }}>
        <span style={{ fontFamily: FONT.serif, fontSize: 52, fontWeight: 600, color: COLORS.ink }}>Next.js</span>
        <span style={{ fontFamily: FONT.sans, fontSize: 32, color: COLORS.muted }}>界面</span>
      </div>
      <div
        style={{
          position: "absolute",
          left: UI.x,
          top: UI.y,
          width: UI.w,
          height: UI.h,
          borderRadius: 14,
          backgroundColor: COLORS.background,
          border: `3px solid ${endFlash > 0 ? COLORS.glow : COLORS.ink}`,
          boxShadow: `${SHADOW.paper}${endFlash > 0 ? `, 0 0 0 ${8 * endFlash}px ${hexA(COLORS.glow, 0.35 * endFlash)}` : ""}`,
          overflow: "hidden",
          opacity: Math.min(1, uiPop * 1.5),
          scale: String(0.9 + 0.1 * uiPop),
        }}
      >
        {/* 地址栏 */}
        <div style={{ height: BAR, display: "flex", alignItems: "center", gap: 10, padding: "0 16px", borderBottom: `2px solid ${COLORS.border}`, backgroundColor: COLORS.card }}>
          {[COLORS.danger, COLORS.warn, COLORS.success].map((c) => (
            <span key={c} style={{ width: 12, height: 12, borderRadius: 6, backgroundColor: hexA(c, 0.7) }} />
          ))}
          <span style={{ marginLeft: 12, flex: 1, height: 22, borderRadius: 11, backgroundColor: COLORS.sidebar }} />
        </div>
      </div>
      {/* 线框内容（画布坐标，便于和胶囊对齐） */}
      <div style={{ position: "absolute", inset: 0, opacity: Math.min(1, uiPop * 1.5) }}>
        {/* 侧栏 */}
        <div style={{ position: "absolute", left: SB.x + 3, top: UI.y + BAR + 1, width: SB.w - 3, height: UI.h - BAR - 4, backgroundColor: COLORS.sidebar, borderRight: `1px solid ${COLORS.border}`, borderBottomLeftRadius: 12 }}>
          <div style={{ position: "absolute", left: 14, top: 14, width: 18, height: 22 }}>
            <Mascot size={22} aura={false} sway={0.5} />
          </div>
          {[0, 1, 2, 3, 4, 5].map((i) => (
            <div key={i} style={{ position: "absolute", left: 14, top: 56 + i * 30, height: 8, width: [90, 70, 96, 64, 84, 72][i], borderRadius: 4, backgroundColor: hexA(COLORS.ink, i === 1 ? 0.3 : 0.12) }} />
          ))}
        </div>
        {/* 对话栏：文字行 */}
        {[0, 1, 2, 3, 4].map((i) => {
          const w = [180, 150, 170, 120, 160][i];
          const base = i < 2 ? 1 : 0;
          const grow = i < 2 ? 1 : Math.min(1, Math.max(0, textGrow * 3 - (i - 2)));
          return (
            <div key={i} style={{ position: "absolute", left: CHAT.x + 16, top: UI.y + BAR + 24 + i * 34, height: 10, width: w * (base || grow), borderRadius: 5, backgroundColor: hexA(COLORS.ink, i < 2 ? 0.16 : 0.45) }} />
          );
        })}
        {/* 出处一行 */}
        <div
          style={{
            position: "absolute",
            left: CHAT.x + 12,
            top: UI.y + BAR + 200,
            width: CHAT.w - 24,
            height: 26,
            borderRadius: 6,
            border: `2px solid ${citeFlash > 0 ? COLORS.glow : "transparent"}`,
            backgroundColor: hexA(COLORS.glow, 0.25 * citeFlash),
            display: "flex",
            alignItems: "center",
            gap: 6,
            padding: "0 6px",
            opacity: frame >= arrive(0) ? 1 : 0.35,
          }}
        >
          <div style={{ height: 6, width: 40, borderRadius: 3, backgroundColor: COLORS.muted }} />
          <div style={{ height: 6, width: 70, borderRadius: 3, backgroundColor: hexA(COLORS.muted, 0.6) }} />
          <div style={{ height: 6, width: 40, borderRadius: 3, backgroundColor: hexA(COLORS.muted, 0.6) }} />
        </div>
        {/* 输入框 */}
        <div
          style={{
            position: "absolute",
            left: INPUT.x,
            top: INPUT.y,
            width: INPUT.w,
            height: INPUT.h,
            borderRadius: 17,
            backgroundColor: COLORS.card,
            border: `2px solid ${inputFlash > 0 ? COLORS.glow : COLORS.border}`,
            boxShadow: inputFlash > 0 ? `0 0 0 ${6 * inputFlash}px ${hexA(COLORS.glow, 0.3)}` : undefined,
          }}
        >
          <span style={{ position: "absolute", right: 4, top: 4, width: 22, height: 22, borderRadius: 11, backgroundColor: COLORS.glow }} />
        </div>
        {/* 桌面 + 纸 */}
        <div style={{ position: "absolute", left: DESK.x, top: UI.y + BAR + 1, width: DESK.w - 3, height: UI.h - BAR - 4, backgroundColor: COLORS.desk, borderBottomRightRadius: 12 }} />
        <div style={{ position: "absolute", left: PAPER.x, top: PAPER.y, width: PAPER.w, height: PAPER.h, borderRadius: 5, backgroundColor: COLORS.card, boxShadow: SHADOW.card, overflow: "hidden" }}>
          {/* 草稿进度线 */}
          <div style={{ position: "absolute", left: 18, right: 18, top: 18, height: 8, borderRadius: 4, backgroundColor: COLORS.borderSoft, opacity: 1 - doneFill }}>
            <div style={{ width: `${progressFill * 100}%`, height: "100%", borderRadius: 4, backgroundColor: COLORS.glow }} />
          </div>
          {[0, 1, 2].map((i) => (
            <div key={i} style={{ position: "absolute", left: 18, top: 48 + i * 26, height: 8, width: [200, 150, 180][i], borderRadius: 4, border: `1.5px dashed ${hexA(COLORS.muted, 0.5)}`, opacity: 1 - doneFill }} />
          ))}
          {/* 成品：纸被填满 */}
          <div style={{ position: "absolute", inset: 0, opacity: doneFill, padding: 16, display: "flex", flexDirection: "column", gap: 10 }}>
            <div style={{ height: 12, width: 130, borderRadius: 6, backgroundColor: COLORS.ink }} />
            <div style={{ flex: 1, borderRadius: 8, backgroundColor: P2.primarySoft, border: `2px solid ${P2.primary}`, display: "flex", alignItems: "center", justifyContent: "center", gap: 14 }}>
              {[0, 1, 2].map((i) => (
                <div key={i} style={{ width: 52, height: 52, borderRadius: i === 1 ? 26 : 10, backgroundColor: hexA(P2.primary, 0.35 + i * 0.2) }} />
              ))}
            </div>
            <div style={{ display: "flex", gap: 8 }}>
              <div style={{ height: 22, width: 70, borderRadius: 11, backgroundColor: COLORS.ink }} />
              <div style={{ height: 22, width: 56, borderRadius: 11, border: `2px solid ${COLORS.border}` }} />
            </div>
          </div>
        </div>
      </div>

      {/* ── 右：FastAPI 大脑 ── */}
      <div
        style={{
          position: "absolute",
          left: BRAIN.x,
          top: BRAIN.y,
          width: BRAIN.w,
          height: BRAIN.h,
          borderRadius: 20,
          backgroundColor: COLORS.ink,
          boxShadow: SHADOW.paper,
          opacity: Math.min(1, brainPop * 1.5),
          scale: String(0.9 + 0.1 * brainPop),
        }}
      >
        <div style={{ position: "absolute", left: 36, top: 26, display: "flex", alignItems: "baseline", gap: 16 }}>
          <span style={{ fontFamily: FONT.serif, fontSize: 52, fontWeight: 600, color: COLORS.card }}>FastAPI</span>
          <span style={{ fontFamily: FONT.sans, fontSize: 32, color: hexA(COLORS.card, 0.6) }}>大脑</span>
        </div>
        <div style={{ position: "absolute", left: BRAIN.w / 2 - 65, top: 110 }}>
          <Mascot size={130} />
        </div>
        {["编排器", "生成器", "检索", "学习记录"].map((t, i) => {
          const at = stagger(i, T_CELLS, 10);
          const on = progress(frame, at, 10);
          const col = i % 2;
          const row = Math.floor(i / 2);
          return (
            <div
              key={t}
              style={{
                position: "absolute",
                left: 36 + col * 292,
                top: 290 + row * 112,
                width: 276,
                height: 92,
                borderRadius: 12,
                border: `2px solid ${on > 0 ? hexA(COLORS.glow, 0.4 + 0.6 * on) : hexA(COLORS.card, 0.2)}`,
                backgroundColor: hexA(COLORS.glow, 0.16 * on),
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                fontFamily: FONT.sans,
                fontSize: 32,
                fontWeight: 600,
                color: on > 0 ? COLORS.card : hexA(COLORS.card, 0.35),
              }}
            >
              {t}
            </div>
          );
        })}
      </div>

      {/* ── /api/* 箭头（左 → 右，虚线流动） ── */}
      <svg width={1920} height={1080} style={{ position: "absolute", inset: 0, overflow: "visible", pointerEvents: "none" }}>
        <line
          x1={UI.x + UI.w + 16}
          y1={ARROW_Y}
          x2={mix(UI.x + UI.w + 16, BRAIN.x - 18, arrow)}
          y2={ARROW_Y}
          stroke={COLORS.ink}
          strokeWidth={3}
          strokeLinecap="round"
          strokeDasharray="10 12"
          strokeDashoffset={-frame * 1.5}
        />
        {arrow > 0.95 ? <path d={`M ${BRAIN.x - 32} ${ARROW_Y - 12} L ${BRAIN.x - 14} ${ARROW_Y} L ${BRAIN.x - 32} ${ARROW_Y + 12}`} fill="none" stroke={COLORS.ink} strokeWidth={3} strokeLinecap="round" strokeLinejoin="round" /> : null}
      </svg>
      <div style={{ position: "absolute", left: UI.x + UI.w, width: BRAIN.x - UI.x - UI.w, top: ARROW_Y - 58, textAlign: "center", fontFamily: FONT.mono, fontSize: 32, fontWeight: 700, color: COLORS.ink2, opacity: fadeIn(frame, T_ARROW + 6, 12) }}>
        /api/*
      </div>
      {frame >= T_SLIP && s < 1 ? (
        <div
          style={{
            position: "absolute",
            left: slip.x - 50,
            top: slip.y - 22,
            width: 100,
            height: 44,
            borderRadius: 6,
            backgroundColor: COLORS.card,
            border: `2px solid ${COLORS.ink}`,
            boxShadow: SHADOW.pop,
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            fontFamily: FONT.sans,
            fontSize: 24,
            fontWeight: 600,
            color: COLORS.ink,
            rotate: `${-6 + 6 * s}deg`,
            opacity: 1 - progress(frame, T_SLIP + 34, 6),
          }}
        >
          问题
        </div>
      ) : null}

      {/* ── SSE 管道（右 → 左） ── */}
      <div
        style={{
          position: "absolute",
          left: UI.x + UI.w - 6,
          top: PIPE_Y - 34,
          width: BRAIN.x - UI.x - UI.w + 12,
          height: 68,
          borderRadius: 34,
          backgroundColor: hexA(COLORS.ink, 0.06),
          border: `3px solid ${COLORS.ink}`,
          opacity: fadeIn(frame, T_CAPS - 20, 14),
          overflow: "hidden",
        }}
      >
        {CAPSULES.map((c, i) => {
          const at = stagger(i, T_CAPS, CAP_STEP);
          const t = progress(frame, at, CAP_TRAVEL, EASE_CAMERA);
          if (frame < at || t >= 1) return null;
          const W = BRAIN.x - UI.x - UI.w + 12;
          return (
            <div
              key={c.text}
              style={{
                position: "absolute",
                top: 9,
                left: mix(W, -110, t),
                width: 104,
                height: 44,
                borderRadius: 22,
                backgroundColor: c.bg,
                border: `2px solid ${c.border}`,
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                fontFamily: FONT.sans,
                fontSize: 26,
                fontWeight: 600,
                color: c.fg,
              }}
            >
              {c.text}
            </div>
          );
        })}
      </div>
      <div style={{ position: "absolute", left: UI.x + UI.w, width: BRAIN.x - UI.x - UI.w, top: PIPE_Y + 50, textAlign: "center", fontFamily: FONT.sans, fontSize: 30, fontWeight: 600, color: COLORS.ink2, opacity: fadeIn(frame, T_CAPS - 14, 12) }}>
        SSE 事件流
      </div>
      {/* 胶囊图例：已流过的依次留在管道下方 */}
      <div style={{ position: "absolute", left: UI.x + UI.w, width: BRAIN.x - UI.x - UI.w, top: PIPE_Y + 104, display: "flex", justifyContent: "center", gap: 6 }}>
        {CAPSULES.map((c, i) => {
          const on = progress(frame, arrive(i), 10);
          return (
            <div key={c.text} style={{ padding: "2px 8px", borderRadius: 14, backgroundColor: c.bg, border: `2px solid ${c.border}`, fontFamily: FONT.sans, fontSize: 22, fontWeight: 600, color: c.fg, opacity: on, translate: `0px ${(1 - on) * 8}px` }}>
              {c.text}
            </div>
          );
        })}
      </div>

      <NarrationClip id="n29" at={VO1} />
      <NarrationClip id="n30" at={VO2} />
    </AbsoluteFill>
  );
};
