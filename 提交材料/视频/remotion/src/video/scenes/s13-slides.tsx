// s13 初中：给老师的课件（真机录屏）。
// A ×5 切"初中"→ 新对话 → 输入"把神经网络是怎么工作的整理成 PPT" → B ×26 等待
// → C 原速 纸面"资料 · PPT 课件 · 9 页"：推近文件卡（9 页 · 下载）→ 下移到底部"讲者备注"条。
import React from "react";
import { AbsoluteFill } from "remotion";
import { PaperBackground } from "../components/PaperBackground";
import { Footage } from "../components/Footage";
import { NarrationClip, clipFrames } from "../narration";
import { LiveTag, Mark, layoutSegs, speedChips } from "./footage-kit";

const Z_TOP = { x: 1425, y: 420, scale: 1.3 };
const Z_NOTE = { x: 1425, y: 760, scale: 1.3 };

const SEGS = layoutSegs([
  { from: 356.2, to: 367.2, playbackRate: 5, name: "A 切初中 + 提问 ×5" },
  { from: 367.2, to: 393.1, playbackRate: 26, name: "B 等待 ×26" },
  {
    from: 393.1,
    to: 398.4,
    zoom: [
      { ...Z_TOP, fromFrame: 0, toFrame: 30 },
      { ...Z_NOTE, fromFrame: 92, toFrame: 124 },
    ],
    // "讲者备注"条贴着底片最下沿：下移时把底片收进一张纸，别被字幕压住
    move: [{ x: 180, y: 24, width: 1560, height: 878, fromFrame: 92, toFrame: 124 }],
    mat: 8,
    name: "C 课件",
  },
]);
const [, , C] = SEGS;

const N27 = 15;
export const SCENE_13_DURATION = Math.max(C.end, N27 + clipFrames("n27") + 15);

export const Scene13: React.FC = () => (
  <AbsoluteFill>
    <PaperBackground tint="p3" />
    {SEGS.map((s) => (
      <Footage key={s.name} {...s} hold={s === C ? SCENE_13_DURATION - s.at : s.len} />
    ))}

    <Mark seg={C} rect={{ x: 1020, y: 262, w: 810, h: 100 }} label="9 页 · 直接下载" side="bottom" from={C.at + 30} to={C.at + 92} />
    <Mark seg={C} rect={{ x: 1070, y: 1002, w: 752, h: 38 }} label="讲者备注" side="top" from={C.at + 124} to={SCENE_13_DURATION} />

    <LiveTag chips={speedChips(SEGS)} />
    <NarrationClip id="n27" at={N27} />
  </AbsoluteFill>
);
