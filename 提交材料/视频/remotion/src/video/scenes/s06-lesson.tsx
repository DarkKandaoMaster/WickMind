// s06 进入 1.3 节：步骤条与出处（真机录屏）。
// A 点"开始这一节"进入上课会话 → 推近顶栏步骤条（本节四步）→ 平移到右上"掌握后解锁"灰按钮（还没解锁）
// B ×2 小灯开场讲解流式出字（从 A 的构图拉回对话栏）→ C 讲解结束、鼠标移到"出处"一行，推近加框。
import React from "react";
import { AbsoluteFill } from "remotion";
import { PaperBackground } from "../components/PaperBackground";
import { Footage } from "../components/Footage";
import { NarrationClip, clipFrames } from "../narration";
import { LiveTag, Mark, layoutSegs, snapZoom, speedChips } from "./footage-kit";

const Z_STEPS = { x: 835, y: 120, scale: 1.6 }; // 顶栏 + 步骤条
const Z_BTN = { x: 1420, y: 120, scale: 1.6 }; // 右上"下一节 · 掌握后解锁"
const Z_CHAT = { x: 640, y: 600, scale: 1.3 }; // 对话栏
const Z_CITE = { x: 630, y: 800, scale: 1.5 }; // 出处

const SEGS = layoutSegs([
  {
    from: 16.3,
    to: 21.7,
    zoom: [
      { ...Z_STEPS, fromFrame: 30, toFrame: 62 },
      { ...Z_BTN, fromFrame: 102, toFrame: 130 },
    ],
    name: "A 进入 1.3",
  },
  {
    from: 21.7,
    to: 25.6,
    playbackRate: 2,
    zoom: [snapZoom(Z_BTN.x, Z_BTN.y, Z_BTN.scale), { ...Z_CHAT, fromFrame: 8, toFrame: 44 }],
    name: "B 开场讲解 ×2",
  },
  {
    from: 25.6,
    to: 30.7,
    zoom: [snapZoom(Z_CHAT.x, Z_CHAT.y, Z_CHAT.scale), { ...Z_CITE, fromFrame: 22, toFrame: 58 }],
    name: "C 出处",
  },
]);
const [A, B, C] = SEGS;

const N10 = 15;
const N11 = Math.max(B.at + 26, N10 + clipFrames("n10") + 4);
export const SCENE_06_DURATION = Math.max(C.end, N11 + clipFrames("n11") + 15);

export const Scene06: React.FC = () => (
  <AbsoluteFill>
    <PaperBackground tint="p2" />
    {SEGS.map((s) => (
      <Footage key={s.name} {...s} hold={s === C ? SCENE_06_DURATION - s.at : s.len} />
    ))}

    <Mark seg={A} rect={{ x: 372, y: 104, w: 524, h: 38 }} label="本节四步" from={A.at + 62} to={A.at + 106} />
    <Mark seg={SEGS} rect={{ x: 1668, y: 22, w: 228, h: 50 }} label="还没解锁" from={A.at + 128} to={B.at + 14} />
    <Mark seg={C} rect={{ x: 372, y: 826, w: 516, h: 70 }} label="出处" side="right" from={C.at + 60} to={SCENE_06_DURATION} />

    <LiveTag
      chips={[{ text: "1.3 AI 能做什么、不能做什么", from: A.at + 20, to: SCENE_06_DURATION }, ...speedChips(SEGS)]}
    />
    <NarrationClip id="n10" at={N10} />
    <NarrationClip id="n11" at={N11} />
  </AbsoluteFill>
);
