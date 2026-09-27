// s12 高中：浏览器里的编程题（真机录屏）。
// A ×4 切"高中"→ 新对话 → 输入题目 → B ×13 等待 → C ×2 纸面《计算加权求和》（推近，"代码在浏览器里运行"）
// → D 原速 运行 → 1 / 4 通过，"期望 -3.5，实际 0.5"红框 → E ×4 补循环 → F 原速 再运行 → 4 / 4 通过（绿框）
// → G 原速 拉回全景，左栏"去上这一节"卡加框"从问题回到课程"。
import React from "react";
import { AbsoluteFill } from "remotion";
import { COLORS } from "../theme";
import { PaperBackground } from "../components/PaperBackground";
import { Footage } from "../components/Footage";
import { NarrationClip, clipFrames } from "../narration";
import { LiveTag, Mark, layoutSegs, snapZoom, speedChips } from "./footage-kit";

const Z_PAPER = { x: 1425, y: 540, scale: 1.25 };
const Z_RES = { x: 1440, y: 880, scale: 1.6 };

const SEGS = layoutSegs([
  { from: 294.4, to: 307.3, playbackRate: 4, name: "A 切高中 + 提问 ×4" },
  { from: 307.3, to: 326.8, playbackRate: 13, name: "B 等待 ×13" },
  { from: 326.8, to: 334.9, playbackRate: 2, zoom: [{ ...Z_PAPER, fromFrame: 6, toFrame: 40 }], name: "C 编程题 ×2" },
  { from: 334.9, to: 338.3, zoom: [snapZoom(Z_PAPER.x, Z_PAPER.y, Z_PAPER.scale), { ...Z_RES, fromFrame: 10, toFrame: 40 }], name: "D 运行 1/4" },
  { from: 338.3, to: 349.9, playbackRate: 4, zoom: [snapZoom(Z_RES.x, Z_RES.y, Z_RES.scale), { ...Z_PAPER, fromFrame: 2, toFrame: 26 }], name: "E 补循环 ×4" },
  { from: 349.9, to: 353.6, zoom: [snapZoom(Z_PAPER.x, Z_PAPER.y, Z_PAPER.scale), { ...Z_RES, fromFrame: 10, toFrame: 38 }], name: "F 运行 4/4" },
  { from: 353.6, to: 354.9, zoom: [snapZoom(Z_RES.x, Z_RES.y, Z_RES.scale), { x: 960, y: 540, scale: 1, fromFrame: 0, toFrame: 28 }], name: "G 去上这一节" },
]);
const [, , C, D, , F, G] = SEGS;

const N24 = 15;
const N25 = Math.max(C.at + 80, N24 + clipFrames("n24") + 4);
const N26 = Math.max(F.at - 10, N25 + clipFrames("n25") + 2);
export const SCENE_12_DURATION = Math.max(G.end + 45, N26 + clipFrames("n26") + 15);

export const Scene12: React.FC = () => (
  <AbsoluteFill>
    <PaperBackground tint="p4" />
    {SEGS.map((s) => (
      <Footage key={s.name} {...s} hold={s === G ? SCENE_12_DURATION - s.at : s.len} />
    ))}

    <Mark seg={D} rect={{ x: 1045, y: 838, w: 372, h: 26 }} label="期望 vs 实际" side="top" color={COLORS.danger} from={D.at + 44} to={D.end} />
    <Mark seg={F} rect={{ x: 1756, y: 762, w: 88, h: 28 }} label="全部通过" side="left" color={COLORS.success} from={F.at + 40} to={F.end} />
    <Mark seg={G} rect={{ x: 380, y: 680, w: 500, h: 90 }} label="从问题回到课程" side="right" from={G.at + 30} to={SCENE_12_DURATION} />

    <LiveTag chips={[{ text: "代码在浏览器里运行", from: C.at + 20, to: F.end, tone: "plain" }, ...speedChips(SEGS)]} />
    <NarrationClip id="n24" at={N24} />
    <NarrationClip id="n25" at={N25} />
    <NarrationClip id="n26" at={N26} />
  </AbsoluteFill>
);
