// s17 两种生成方式，一个沙箱窗口。
// 上：笔尖在长纸条上飞快书写，代码行不断上卷，右侧字符计数 ≈13k，纸条折成一张网页卡 → "动画：整张网页"。
// 下：笔尖只在小卡片上写几行 JSON，卡片落进模具（quiz / codelab / storybook 三个模板），咔嗒合上，弹出完整练习小部件
//     → "练习 / 编程 / 绘本：只填配置"。
// 右：两条传送带汇到前端线框里唯一亮着的窗口（iframe sandbox），轮流显示四张真实截帧，最后描一圈暖光。
import React from "react";
import { AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { EASE_CAMERA, EASE_OUT, fadeIn, mix, progress, rise } from "../anim";
import { COLORS, FONT, PROFILES, SHADOW, hexA } from "../theme";
import { PaperBackground } from "../components/PaperBackground";
import { Still, STILL_CROPS } from "../components/Still";
import { NarrationClip, clipFrames } from "../narration";

// ── 时间表 ────────────────────────────────────────────────
const VO1 = 15;
const T_WRITE = 18; // 上：书写（78 帧）
const T_FOLD = 96;
const T_WEB = T_FOLD + 14;
const T_CARD = 112; // 下：JSON 卡
const T_JSON = T_CARD + 8;
const T_TO_MOLD = T_JSON + 44;
const T_CLICK = T_TO_MOLD + 22;
const T_WIDGET = T_CLICK + 8;
const VO2 = VO1 + clipFrames("n33") + 8;
const T_FRAME = VO2 - 24; // 右：线框
const T_BELT = VO2 + 2;
const T_THUMBS = VO2 + 26;
const THUMB_STEP = 22;
const T_GLOW = T_THUMBS + 4 * THUMB_STEP;
export const SCENE_17_DURATION = Math.max(VO2 + clipFrames("n34"), T_GLOW + 36) + 20 + 15;

const P2 = PROFILES.p2;
const CODE_LINES = [
  "<!doctype html>",
  '<svg viewBox="0 0 800 450">',
  '  <g id="cat">…</g>',
  '  <rect class="key" …/>',
  "</svg>",
  "<script>",
  "const steps = [",
  '  {t: 0, say: "认出：猫"},',
  '  {t: 1, say: "认出：键盘"},',
  '  {t: 2, say: "猜：在打字？"},',
  "];",
  "function render(k) {",
  "  cat.style.opacity = …",
  "  label.textContent = …",
  "}",
  "slider.oninput = …",
  "</script>",
];
const JSON_LINES = ['{"questions": [', '  {"q": "…", "a": 1},', '  {"q": "…", "a": 0},', "  …", "]}"];
const TEMPLATES = ["quiz.html", "codelab.html", "storybook.html"];
const THUMBS = [
  { t: 95, key: "95" },
  { t: 172, key: "172" },
  { t: 352, key: "352" },
  { t: 261, key: "261" },
];

// 右侧线框
const WF = { x: 1180, y: 250, w: 680, h: 470 };
const WIN = { x: WF.x + 290, y: WF.y + 58, w: WF.w - 310, h: WF.h - 78 };

const Pen: React.FC<{ x: number; y: number }> = ({ x, y }) => (
  <svg width={60} height={120} viewBox="0 0 60 120" style={{ position: "absolute", left: x - 8, top: y - 112, overflow: "visible" }}>
    <g transform="rotate(28 8 112)">
      <path d="M8 112 L2 90 L14 90 Z" fill={COLORS.ink} />
      <rect x="1" y="20" width="14" height="72" rx="4" fill={COLORS.ink} />
      <rect x="1" y="20" width="14" height="12" rx="3" fill={COLORS.glow} />
    </g>
  </svg>
);

export const Scene17: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  // ── 上：长纸条 ──
  const write = progress(frame, T_WRITE, T_FOLD - T_WRITE, (t) => t);
  const scroll = write * (CODE_LINES.length - 7) * 34;
  const chars = Math.round(interpolate(write, [0, 1], [0, 13000], { easing: EASE_OUT }));
  const fold = progress(frame, T_FOLD, 16, EASE_CAMERA);
  const web = spring({ frame: frame - T_WEB, fps, config: { damping: 13, stiffness: 140 } });
  const penTop = { x: 190 + (Math.sin(frame * 1.7) * 0.5 + 0.5) * 300, y: 392 };

  // ── 下：JSON 卡 + 模具 ──
  const cardIn = spring({ frame: frame - T_CARD, fps, config: { damping: 14 } });
  const jsonChars = Math.floor(interpolate(frame, [T_JSON, T_TO_MOLD - 8], [0, JSON_LINES.join("\n").length], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }));
  const toMold = progress(frame, T_TO_MOLD, 20, EASE_CAMERA);
  const click = progress(frame, T_CLICK - 6, 8, EASE_OUT);
  const clickShake = frame >= T_CLICK && frame < T_CLICK + 8 ? Math.sin((frame - T_CLICK) * 2.5) * 3 : 0;
  const widget = spring({ frame: frame - T_WIDGET, fps, config: { damping: 11, stiffness: 150 } });
  const penBottom = { x: 200 + (Math.sin(frame * 1.3 + 1) * 0.5 + 0.5) * 150, y: 700 };
  let typed = jsonChars;
  const jsonShown = JSON_LINES.map((l) => {
    const s = l.slice(0, Math.max(0, typed));
    typed -= l.length + 1;
    return s;
  });

  // ── 右 ──
  const wfIn = fadeIn(frame, T_FRAME, 16);
  const belt = progress(frame, T_BELT, 22, EASE_OUT);
  const thumbIdx = Math.min(3, Math.max(0, Math.floor((frame - T_THUMBS) / THUMB_STEP)));
  const glow = progress(frame, T_GLOW, 18);
  const otherDim = 1 - 0.55 * progress(frame, T_FRAME + 10, 16);

  const MOLD = { x: 560, y: 560, w: 300, h: 220 };
  const cardX = mix(150, MOLD.x + 40, toMold);
  const cardY = mix(560, MOLD.y + 30, toMold) - Math.sin(toMold * Math.PI) * 80;
  const cardScale = mix(1, 0.7, toMold);

  return (
    <AbsoluteFill>
      <PaperBackground tint="p2" glowAt={{ x: 1500, y: 480 }} />

      {/* ─────────── 上：动画 = 整张网页 ─────────── */}
      <div
        style={{
          position: "absolute",
          left: 150,
          top: 110,
          width: 380,
          height: 300,
          borderRadius: 6,
          backgroundColor: COLORS.card,
          border: `2px solid ${COLORS.border}`,
          boxShadow: SHADOW.card,
          overflow: "hidden",
          opacity: fadeIn(frame, 8, 12) * (1 - fold),
          transformOrigin: "50% 100%",
          scale: `${1 - 0.3 * fold} ${1 - 0.8 * fold}`,
        }}
      >
        <div style={{ position: "absolute", left: 22, top: 18 - scroll, fontFamily: FONT.mono, fontSize: 22, lineHeight: "34px", color: COLORS.ink2, whiteSpace: "pre" }}>
          {CODE_LINES.map((l, i) => (
            <div key={i} style={{ opacity: i * 34 - scroll < 300 - 34 ? 1 : 0.25 }}>
              {l}
            </div>
          ))}
        </div>
        {/* 纸条顶部的卷边 */}
        <div style={{ position: "absolute", left: 0, right: 0, top: 0, height: 40, background: `linear-gradient(${COLORS.card}, ${hexA(COLORS.card, 0)})` }} />
      </div>
      {frame >= T_WRITE && frame < T_FOLD ? <Pen x={penTop.x} y={penTop.y} /> : null}
      <div style={{ position: "absolute", left: 570, top: 200, opacity: fadeIn(frame, T_WRITE, 10) }}>
        <div style={{ fontFamily: FONT.mono, fontSize: 48, fontWeight: 700, color: COLORS.ink }}>≈{chars >= 1000 ? `${(chars / 1000).toFixed(chars >= 13000 ? 0 : 1)}k` : chars}</div>
        <div style={{ fontFamily: FONT.sans, fontSize: 26, color: COLORS.muted, marginTop: 4 }}>字符</div>
      </div>
      {/* 折成网页卡 */}
      {frame >= T_WEB ? (
        <div
          style={{
            position: "absolute",
            left: 190,
            top: 130,
            width: 300,
            height: 220,
            borderRadius: 10,
            backgroundColor: COLORS.card,
            border: `3px solid ${COLORS.ink}`,
            boxShadow: SHADOW.pop,
            overflow: "hidden",
            opacity: Math.min(1, web * 1.5),
            scale: String(0.6 + 0.4 * web),
            translate: `0px ${(1 - web) * 60}px`,
          }}
        >
          <div style={{ height: 28, backgroundColor: COLORS.sidebar, borderBottom: `2px solid ${COLORS.border}`, display: "flex", alignItems: "center", gap: 6, padding: "0 10px" }}>
            {[0, 1, 2].map((i) => (
              <span key={i} style={{ width: 9, height: 9, borderRadius: 5, backgroundColor: hexA(COLORS.ink, 0.25) }} />
            ))}
          </div>
          <Still t={95} crop={{ x: 1030, y: 300, w: 780, h: 400 }} width={294} />
        </div>
      ) : null}
      <div style={{ position: "absolute", left: 160, width: 360, top: 368, textAlign: "center", fontFamily: FONT.sans, fontSize: 30, fontWeight: 600, color: COLORS.ink, opacity: fadeIn(frame, T_WEB + 10, 12) }}>
        动画：整张网页
      </div>

      {/* ─────────── 下：只填配置 ─────────── */}
      <div style={{ position: "absolute", left: 90, right: 870, top: 468, height: 2, backgroundColor: COLORS.borderSoft, opacity: fadeIn(frame, T_CARD - 10, 12) }} />
      {/* 模具 */}
      <div style={{ position: "absolute", left: MOLD.x, top: MOLD.y, width: MOLD.w, height: MOLD.h, opacity: fadeIn(frame, T_CARD + 6, 12), translate: `${clickShake}px 0px` }}>
        <div style={{ position: "absolute", left: 0, right: 0, bottom: 0, height: MOLD.h * 0.62, borderRadius: "0 0 16px 16px", backgroundColor: hexA(COLORS.ink, 0.1), border: `3px solid ${COLORS.ink}`, borderTop: "none" }}>
          <div style={{ position: "absolute", left: 12, right: 12, bottom: 12, display: "flex", flexDirection: "column", gap: 6 }}>
            {TEMPLATES.map((t, i) => (
              <div key={t} style={{ fontFamily: FONT.mono, fontSize: 22, color: i === 0 && frame >= T_CLICK ? P2.primaryDeep : COLORS.ink2, fontWeight: i === 0 && frame >= T_CLICK ? 700 : 400, textAlign: "center" }}>
                {t}
              </div>
            ))}
          </div>
        </div>
        {/* 盖子：合上 */}
        <div
          style={{
            position: "absolute",
            left: -6,
            right: -6,
            top: MOLD.h * 0.38 - 26,
            height: 30,
            borderRadius: 8,
            backgroundColor: COLORS.ink2,
            border: `3px solid ${COLORS.ink}`,
            rotate: `${mix(-38, 0, click)}deg`,
            transformOrigin: "0% 100%",
          }}
        />
      </div>
      {/* JSON 卡片 */}
      {frame >= T_CARD && toMold < 1 ? (
        <div
          style={{
            position: "absolute",
            left: cardX,
            top: cardY,
            width: 330,
            height: 200,
            borderRadius: 10,
            backgroundColor: COLORS.card,
            border: `3px solid ${COLORS.ink}`,
            boxShadow: SHADOW.pop,
            padding: "16px 18px",
            fontFamily: FONT.mono,
            fontSize: 22,
            lineHeight: "32px",
            color: COLORS.ink,
            whiteSpace: "pre",
            opacity: Math.min(1, cardIn * 1.5) * (1 - progress(frame, T_TO_MOLD + 14, 6)),
            scale: String(cardScale * (0.9 + 0.1 * cardIn)),
            transformOrigin: "0 0",
          }}
        >
          {jsonShown.map((l, i) => (
            <div key={i}>{l || " "}</div>
          ))}
        </div>
      ) : null}
      {frame >= T_JSON && frame < T_TO_MOLD - 4 ? <Pen x={penBottom.x} y={penBottom.y} /> : null}
      {/* 弹出的练习小部件 */}
      {frame >= T_WIDGET ? (
        <div
          style={{
            position: "absolute",
            left: 900,
            top: 540,
            width: 230,
            height: 250,
            borderRadius: 12,
            backgroundColor: COLORS.card,
            border: `3px solid ${P2.primary}`,
            boxShadow: SHADOW.pop,
            padding: 16,
            display: "flex",
            flexDirection: "column",
            gap: 10,
            opacity: Math.min(1, widget * 1.5),
            scale: String(0.5 + 0.5 * widget),
            translate: `${(1 - widget) * -120}px 0px`,
          }}
        >
          <div style={{ fontFamily: FONT.serif, fontSize: 24, fontWeight: 700, color: COLORS.ink }}>闯关练习</div>
          <div style={{ height: 8, width: "80%", borderRadius: 4, backgroundColor: hexA(COLORS.ink, 0.3) }} />
          {[0, 1, 2].map((i) => (
            <div key={i} style={{ height: 30, borderRadius: 8, border: `2px solid ${i === 0 ? P2.primary : COLORS.border}`, backgroundColor: i === 0 ? P2.primarySoft : COLORS.card }} />
          ))}
          <div style={{ alignSelf: "flex-end", height: 28, width: 80, borderRadius: 14, backgroundColor: COLORS.ink }} />
        </div>
      ) : null}
      <div style={{ position: "absolute", left: 150, width: 1000, top: 830, fontFamily: FONT.sans, fontSize: 30, fontWeight: 600, color: COLORS.ink, textAlign: "center", opacity: fadeIn(frame, T_WIDGET + 10, 12) }}>
        练习 / 编程 / 绘本：只填配置
      </div>

      {/* ─────────── 传送带 ─────────── */}
      <svg width={1920} height={1080} style={{ position: "absolute", inset: 0, overflow: "visible", pointerEvents: "none", opacity: belt }}>
        {[
          `M 720 250 C 1150 250 1250 380 ${WIN.x - 6} ${WIN.y + 110}`,
          `M 1135 665 C 1330 665 1330 560 ${WIN.x - 6} ${WIN.y + 250}`,
        ].map((d, i) => (
          <React.Fragment key={i}>
            <path d={d} fill="none" stroke={hexA(COLORS.ink, 0.12)} strokeWidth={16} strokeLinecap="round" />
            <path d={d} fill="none" stroke={COLORS.ink} strokeWidth={3} strokeLinecap="round" strokeDasharray="6 18" strokeDashoffset={-frame * 2.2} />
          </React.Fragment>
        ))}
      </svg>

      {/* ─────────── 右：前端线框 + 沙箱窗口 ─────────── */}
      <div style={{ position: "absolute", left: WF.x, top: WF.y, width: WF.w, height: WF.h, borderRadius: 14, border: `3px solid ${COLORS.ink}`, backgroundColor: COLORS.background, boxShadow: SHADOW.paper, overflow: "hidden", opacity: wfIn, translate: `0px ${rise(frame, T_FRAME, 22, 16)}px` }}>
        <div style={{ position: "absolute", left: 0, top: 0, width: 110, bottom: 0, backgroundColor: COLORS.sidebar, opacity: otherDim }} />
        <div style={{ position: "absolute", left: 110, top: 0, width: 160, bottom: 0, opacity: otherDim }}>
          {[0, 1, 2, 3].map((i) => (
            <div key={i} style={{ margin: "22px 14px 0", height: 8, width: [120, 90, 110, 70][i], borderRadius: 4, backgroundColor: hexA(COLORS.ink, 0.18) }} />
          ))}
        </div>
        <div style={{ position: "absolute", left: 270, top: 0, right: 0, bottom: 0, backgroundColor: COLORS.desk }} />
      </div>
      <div style={{ position: "absolute", left: WIN.x, top: WIN.y - 46, display: "flex", alignItems: "center", gap: 10, opacity: wfIn }}>
        <svg width={22} height={26} viewBox="0 0 46 54">
          <path d="M13 24 V16 C13 2 33 2 33 16 V24" fill="none" stroke={COLORS.ink} strokeWidth={5} />
          <rect x="5" y="23" width="36" height="28" rx="6" fill={COLORS.ink} />
        </svg>
        <span style={{ fontFamily: FONT.mono, fontSize: 26, fontWeight: 700, color: COLORS.ink }}>iframe sandbox</span>
      </div>
      <div
        style={{
          position: "absolute",
          left: WIN.x,
          top: WIN.y,
          width: WIN.w,
          height: WIN.h,
          borderRadius: 6,
          backgroundColor: COLORS.card,
          border: `3px ${glow > 0 ? "solid" : "dashed"} ${glow > 0 ? COLORS.glow : COLORS.ink}`,
          boxShadow: `${SHADOW.card}${glow > 0 ? `, 0 0 0 ${8 * glow}px ${hexA(COLORS.glow, 0.3)}, 0 0 40px ${hexA(COLORS.glow, 0.5 * glow)}` : ""}`,
          overflow: "hidden",
          opacity: wfIn,
          translate: `0px ${rise(frame, T_FRAME, 22, 16)}px`,
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
        }}
      >
        {frame >= T_THUMBS ? (
          <div key={thumbIdx} style={{ opacity: fadeIn(frame - T_THUMBS - thumbIdx * THUMB_STEP, 0, 5) }}>
            <Still t={THUMBS[thumbIdx].t} crop={STILL_CROPS[THUMBS[thumbIdx].key]} width={WIN.w - 20} />
          </div>
        ) : null}
      </div>
      <div style={{ position: "absolute", left: WF.x, width: WF.w, top: WF.y + WF.h + 30, textAlign: "center", fontFamily: FONT.serif, fontSize: 40, fontWeight: 600, color: COLORS.ink, opacity: fadeIn(frame, T_GLOW + 4, 14) }}>
        一个沙箱窗口
      </div>

      <NarrationClip id="n33" at={VO1} />
      <NarrationClip id="n34" at={VO2} />
    </AbsoluteFill>
  );
};
