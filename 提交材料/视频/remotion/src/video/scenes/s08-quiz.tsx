// s08 闯关练习：故意答错一题（真机录屏）。
// A ×4 输入"看完了，继续" → B ×18 正在出题（推近纸面）→ C ×2 第 1 题选择 → 答对，纸面四角依次闪现四种题型
// → D 原速 第 2 题判断，选"错" → 红色解析（定格到旁白讲完）→ E ×8 连线 / 选择 / 判断 / 排序快速做完
// → F 原速 成绩单 5 / 6 · 650 分。
import React from "react";
import { AbsoluteFill, useCurrentFrame } from "remotion";
import { COLORS, FONT, SHADOW } from "../theme";
import { EASE_OUT, fadeOut, progress } from "../anim";
import { PaperBackground } from "../components/PaperBackground";
import { Footage } from "../components/Footage";
import { NarrationClip, clipFrames } from "../narration";
import { LiveTag, Mark, layoutSegs, snapZoom, speedChips } from "./footage-kit";

const Z_PAPER = { x: 1425, y: 520, scale: 1.35 };
const Z_Q2 = { x: 1420, y: 400, scale: 1.4 };
const Z_SCORE = { x: 1400, y: 440, scale: 1.3 };

const N15 = 15;
const N16 = N15 + clipFrames("n15") + 2;

const base = layoutSegs([
  { from: 98.2, to: 102.6, playbackRate: 4, name: "A 输入 ×4" },
  { from: 102.6, to: 120.9, playbackRate: 18, zoom: [{ ...Z_PAPER, fromFrame: 4, toFrame: 28 }], name: "B 出题 ×18" },
  { from: 120.9, to: 131.0, playbackRate: 2, zoom: [snapZoom(Z_PAPER.x, Z_PAPER.y, Z_PAPER.scale)], name: "C 第 1 题 ×2" },
]);
const D_AT = base[2].end - 6;
// D 定格到 n16 讲完（红色解析一直在画面上）
const D_HOLD = N16 + clipFrames("n16") - 6 - D_AT;

const SEGS = layoutSegs([
  ...base,
  {
    from: 131.0,
    to: 135.5,
    hold: D_HOLD,
    zoom: [snapZoom(Z_PAPER.x, Z_PAPER.y, Z_PAPER.scale), { ...Z_Q2, fromFrame: 6, toFrame: 36 }],
    name: "D 第 2 题 原速",
  },
  { from: 136.5, to: 171.4, playbackRate: 8, zoom: [snapZoom(Z_PAPER.x, Z_PAPER.y, Z_PAPER.scale)], name: "E 其余四题 ×8" },
  {
    from: 171.4,
    to: 173.9,
    zoom: [snapZoom(Z_PAPER.x, Z_PAPER.y, Z_PAPER.scale), { ...Z_SCORE, fromFrame: 6, toFrame: 36 }],
    name: "F 成绩单",
  },
]);
const [, , C, D, E, F] = SEGS;

const N17 = E.end - 30;
export const SCENE_08_DURATION = Math.max(F.end, N17 + clipFrames("n17") + 15);

/** 纸面四角依次闪现四种题型 */
const TYPES: { text: string; x: number; y: number; right?: boolean }[] = [
  { text: "选择", x: 656, y: 30 },
  { text: "判断", x: 1846, y: 30, right: true },
  { text: "连线", x: 656, y: 872 },
  { text: "排序", x: 1846, y: 872, right: true },
];
const TypeTags: React.FC = () => {
  const frame = useCurrentFrame();
  const end = C.at + 92; // 第 1 题答完、"答对了"解析条出来之前收掉
  return (
    <>
      {TYPES.map((t, i) => {
        const at = C.at + 10 + i * 14;
        const p = progress(frame, at, 8, EASE_OUT);
        const o = Math.min(p, fadeOut(frame, end, 8));
        if (o <= 0) return null;
        return (
          <div
            key={t.text}
            style={{
              position: "absolute",
              left: t.right ? undefined : t.x,
              right: t.right ? 1920 - t.x : undefined,
              top: t.y,
              opacity: o,
              scale: String(0.85 + 0.15 * p),
              padding: "8px 20px",
              borderRadius: 999,
              backgroundColor: COLORS.glow,
              color: COLORS.ink,
              fontFamily: FONT.sans,
              fontSize: 28,
              fontWeight: 700,
              boxShadow: SHADOW.pop,
            }}
          >
            {t.text}
          </div>
        );
      })}
    </>
  );
};

export const Scene08: React.FC = () => (
  <AbsoluteFill>
    <PaperBackground tint="p2" />
    {SEGS.map((s) => (
      <Footage key={s.name} {...s} hold={s === F ? SCENE_08_DURATION - s.at : s.len} />
    ))}

    <TypeTags />
    <Mark seg={D} rect={{ x: 1012, y: 482, w: 823, h: 56 }} label="故意答错" side="bottom" from={D.at + 44} to={D.end} />
    <Mark seg={F} rect={{ x: 1005, y: 262, w: 280, h: 84 }} label="6 题对 5 题" side="right" from={F.at + 36} to={SCENE_08_DURATION} />

    <LiveTag chips={speedChips(SEGS)} />
    <NarrationClip id="n15" at={N15} />
    <NarrationClip id="n16" at={N16} />
    <NarrationClip id="n17" at={N17} />
  </AbsoluteFill>
);
