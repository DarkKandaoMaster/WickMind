// s10 学习地图（真机录屏，原速 188.4–196.9 s）。
// 地图全貌缓慢推近；依次给第 1 章三节"已掌握"、2.1"下一节 · 开始"、右栏"2.2 该复习了"加暖光框（各 ≈1.5 s）。
import React from "react";
import { AbsoluteFill } from "remotion";
import { PaperBackground } from "../components/PaperBackground";
import { Footage } from "../components/Footage";
import { NarrationClip, clipFrames } from "../narration";
import { LiveTag, Mark, layoutSegs } from "./footage-kit";

const SEGS = layoutSegs([
  {
    from: 188.4,
    to: 196.9,
    zoom: [{ x: 1040, y: 420, scale: 1.12, fromFrame: 10, toFrame: 200 }],
    name: "学习地图",
  },
]);
const [A] = SEGS;

const N20 = 15;
export const SCENE_10_DURATION = Math.max(A.end, N20 + clipFrames("n20") + 15);

export const Scene10: React.FC = () => (
  <AbsoluteFill>
    <PaperBackground tint="p2" />
    <Footage {...A} hold={SCENE_10_DURATION - A.at} />

    <Mark seg={A} rect={{ x: 805, y: 232, w: 100, h: 150 }} label="已掌握" side="right" from={A.at + 84} to={A.at + 130} />
    <Mark seg={A} rect={{ x: 755, y: 496, w: 136, h: 32 }} label="该开始" side="right" from={A.at + 128} to={A.at + 174} />
    <Mark seg={A} rect={{ x: 1510, y: 424, w: 326, h: 76 }} label="该复习" side="bottom" from={A.at + 172} to={SCENE_10_DURATION} />

    <LiveTag />
    <NarrationClip id="n20" at={N20} />
  </AbsoluteFill>
);
