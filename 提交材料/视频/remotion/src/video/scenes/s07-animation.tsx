// s07 动画：先看到草稿，再看到成品（卖点镜头，真机录屏）。
// A ×2 输入"继续" → B ×6 状态卡"构思画面"，同时推近右侧纸面 → C 原速 10 s：灰色骨架 → 柱子上色，
//   左上"真实生成 · 未加速"，左下画中画 = 左侧状态卡（真实字数），纸面标题下暖光细线按真实字数生长
// → D ×2 说明条与按钮骨架 → E ×6 字数 4k → 9k → F 原速 成品替换草稿 → G ×3 点"开始"，
//   最后推近"AI 的回答"，"猜：在练习打字?"红框"猜错了"。
import React from "react";
import { AbsoluteFill, useCurrentFrame } from "remotion";
import { COLORS, FONT, hexA } from "../theme";
import { fadeIn, fadeOut } from "../anim";
import { PaperBackground } from "../components/PaperBackground";
import { Footage, footagePointToCanvas } from "../components/Footage";
import { NarrationClip, clipFrames } from "../narration";
import { LaidSeg, LiveTag, Mark, layoutSegs, segAt, snapZoom, speedChips, srcTime } from "./footage-kit";

const Z_PAPER = { x: 1425, y: 520, scale: 1.35 }; // 右侧纸面上半（标题、已写、柱子、说明条、按钮）
const Z_WHOLE = { x: 1425, y: 590, scale: 1.15 }; // 整张纸（成品）
const Z_ANS = { x: 1600, y: 585, scale: 1.5 }; // "AI 的回答"框

const SEGS = layoutSegs([
  { from: 30.7, to: 33.9, playbackRate: 2, name: "A 输入继续 ×2" },
  { from: 33.9, to: 41.9, playbackRate: 6, zoom: [{ ...Z_PAPER, fromFrame: 10, toFrame: 40 }], name: "B 构思画面 ×6" },
  { from: 44.0, to: 54.0, zoom: [snapZoom(Z_PAPER.x, Z_PAPER.y, Z_PAPER.scale)], name: "C 草稿 原速" },
  { from: 54.0, to: 60.0, playbackRate: 2, zoom: [snapZoom(Z_PAPER.x, Z_PAPER.y, Z_PAPER.scale)], name: "D 说明条 ×2" },
  { from: 60.0, to: 80.5, playbackRate: 6, zoom: [snapZoom(Z_PAPER.x, Z_PAPER.y, Z_PAPER.scale)], name: "E 写动作 ×6" },
  {
    from: 80.5,
    to: 82.5,
    zoom: [snapZoom(Z_PAPER.x, Z_PAPER.y, Z_PAPER.scale), { ...Z_WHOLE, fromFrame: 8, toFrame: 40 }],
    name: "F 成品 原速",
  },
  {
    from: 84.4,
    to: 96.4,
    playbackRate: 3,
    zoom: [snapZoom(Z_WHOLE.x, Z_WHOLE.y, Z_WHOLE.scale), { ...Z_ANS, fromFrame: 80, toFrame: 108 }],
    name: "G 开始 ×3",
  },
]);
const [, , C, D, E, F, G] = SEGS;
const DRAFT = [C, D, E];

const N12 = 15;
const N13 = N12 + clipFrames("n12") + 4;
const N14 = F.at + 6;
export const SCENE_07_DURATION = Math.max(G.end, N14 + clipFrames("n14") + 15);

// 左侧状态卡"已写 x / ≈13k"的真实读数（逐秒抽帧读出，底片秒 → 字符数）
const CHARS: [number, number][] = [
  [44, 0], [48.6, 0], [49, 2], [50, 575], [52, 1100], [54, 1600], [56, 2000], [58, 2900], [60, 3500],
  [64, 4600], [68, 5500], [72, 7300], [76, 8200], [78, 8500], [80, 8900], [80.5, 8900],
];
const EXPECTED = 13000;
/** 某一底片时刻状态卡上显示的读数（阶梯值，不插值） */
const shownChars = (t: number) => {
  let n = 0;
  for (const [ct, cn] of CHARS) if (ct <= t) n = cn;
  return n;
};

// 纸面标题下那条线（底片像素）：x 1022 → 1825，y 236
const LINE = { x0: 1022, x1: 1825, y: 236 };

/** 纸面上方的暖光进度线：长度 = 已写字符 ÷ 预计字符，与真实字数同步 */
const ProgressLine: React.FC = () => {
  const frame = useCurrentFrame();
  if (frame < C.at || frame >= E.end) return null;
  const seg: LaidSeg = segAt(DRAFT, frame);
  const t = srcTime(seg, frame);
  // 线长跟状态卡上显示的读数走（阶梯值在 0.4 s 内平滑过渡），百分比与状态卡同一口径
  const smooth = [0, 0.1, 0.2, 0.3, 0.4].reduce((acc, d) => acc + shownChars(t - d), 0) / 5;
  const p = smooth / EXPECTED;
  const pct = Math.floor((shownChars(t) / EXPECTED) * 100);
  const a = footagePointToCanvas(seg, frame - seg.at, { x: LINE.x0, y: LINE.y });
  const b = footagePointToCanvas(seg, frame - seg.at, { x: LINE.x1, y: LINE.y });
  const o = Math.min(fadeIn(frame, C.at + 6, 12), fadeOut(frame, E.end, 8));
  const w = (b.x - a.x) * p;
  return (
    <div style={{ position: "absolute", inset: 0, opacity: o }}>
      <div style={{ position: "absolute", left: a.x, top: a.y - 3, width: b.x - a.x, height: 6, borderRadius: 3, backgroundColor: hexA(COLORS.glow, 0.16) }} />
      <div
        style={{
          position: "absolute",
          left: a.x,
          top: a.y - 3,
          width: Math.max(6, w),
          height: 6,
          borderRadius: 3,
          backgroundColor: COLORS.glow,
          boxShadow: `0 0 14px ${hexA(COLORS.glow, 0.8)}`,
        }}
      />
      <div
        style={{
          position: "absolute",
          left: a.x + Math.max(6, w),
          top: a.y + 14,
          translate: "-50% 0",
          fontFamily: FONT.mono,
          fontSize: 22,
          fontWeight: 700,
          color: COLORS.glowDeep,
          whiteSpace: "nowrap",
        }}
      >
        {pct}%
      </div>
    </div>
  );
};

// 画中画：左侧状态卡（底片 x 378–888、y 750–950）。C～E 段左侧垫一块纸色侧板盖住放大后的对话栏，
// 侧板上 = 状态卡画中画 + 当前真实字数（取状态卡上最近一次显示的读数，不插值）。
const PANEL_W = 616;
const PIP_BOX = { x: 28, y: 372, width: 560, height: 225 };
const PIP_ZOOM = snapZoom(633, 850, 3.765);

const fmtK = (n: number) => (n < 1000 ? String(n) : `${(n / 1000).toFixed(1)}k`);

const Pip: React.FC = () => {
  const frame = useCurrentFrame();
  const o = Math.min(fadeIn(frame, C.at + 4, 10), fadeOut(frame, E.end, 8));
  if (o <= 0) return null;
  const seg = segAt(DRAFT, Math.max(C.at, frame));
  const n = shownChars(srcTime(seg, frame));
  return (
    <>
      <div
        style={{
          position: "absolute",
          left: 0,
          top: 0,
          width: PANEL_W,
          height: "100%",
          opacity: o,
          backgroundColor: COLORS.background,
          borderRight: `1px solid ${COLORS.border}`,
          boxShadow: "12px 0 40px rgba(80, 55, 20, 0.08)",
        }}
      />
      <div
        style={{
          position: "absolute",
          left: PIP_BOX.x + 2,
          top: PIP_BOX.y - 58,
          opacity: o,
          fontFamily: FONT.sans,
          fontSize: 26,
          fontWeight: 500,
          color: COLORS.ink2,
        }}
      >
        同一时刻 · 左侧状态卡
      </div>
      {DRAFT.map((s) => (
        <Footage
          key={`pip-${s.name}`}
          from={s.from}
          to={s.to}
          playbackRate={s.playbackRate}
          at={s.at}
          hold={s.len}
          box={PIP_BOX}
          zoom={[PIP_ZOOM]}
          paper
          mat={6}
          fadeInFrames={s === C ? 10 : 6}
          name={`画中画 ${s.name}`}
        />
      ))}
      <div style={{ position: "absolute", left: PIP_BOX.x + 2, top: PIP_BOX.y + PIP_BOX.height + 34, opacity: o }}>
        <div style={{ fontFamily: FONT.sans, fontSize: 26, color: COLORS.muted }}>模型已写出的字符</div>
        <div style={{ marginTop: 6, display: "flex", alignItems: "baseline", gap: 14, fontFamily: FONT.mono, color: COLORS.ink }}>
          <span style={{ fontSize: 72, fontWeight: 700, color: COLORS.glowDeep }}>{fmtK(n)}</span>
          <span style={{ fontSize: 34, color: COLORS.muted }}>/ ≈13k</span>
        </div>
      </div>
    </>
  );
};

export const Scene07: React.FC = () => (
  <AbsoluteFill>
    <PaperBackground tint="p2" />
    {SEGS.map((s) => (
      <Footage key={s.name} {...s} hold={s === G ? SCENE_07_DURATION - s.at : s.len} />
    ))}

    <ProgressLine />
    <Mark seg={DRAFT} rect={{ x: 1672, y: 186, w: 160, h: 30 }} label="真实字数" side="left" from={C.at + 40} to={E.end} />
    <Pip />
    <Mark
      seg={G}
      rect={{ x: 1512, y: 600, w: 180, h: 40 }}
      label="猜错了"
      side="bottom"
      color={COLORS.danger}
      from={G.at + 108}
      to={SCENE_07_DURATION}
    />

    <LiveTag
      chips={[
        { text: "真实生成 · 未加速", from: C.at, to: C.end, tone: "glow" },
        ...speedChips(SEGS),
      ]}
    />
    <NarrationClip id="n12" at={N12} />
    <NarrationClip id="n13" at={N13} />
    <NarrationClip id="n14" at={N14} />
  </AbsoluteFill>
);
