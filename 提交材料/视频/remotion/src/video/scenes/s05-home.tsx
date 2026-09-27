// s05 首页：下一节已经排好（真机录屏）。
// 开头一张"真机演示"整屏章节卡（第三段开场，≤ 2 s）→ 底片 A 首页全貌（账号区淡框点明学段）
// → 底片 B 推近"按路线上课"三卡，中间卡片"下一节 1.3"加暖光框。
import React from "react";
import { AbsoluteFill, Sequence } from "remotion";
import { PaperBackground } from "../components/PaperBackground";
import { ChapterCard } from "../components/ChapterCard";
import { Footage } from "../components/Footage";
import { NarrationClip } from "../narration";
import { LiveTag, Mark, layoutSegs } from "./footage-kit";

const CARD = 56; // 章节卡整屏时长（含入场过渡 15 帧）
const FOOT_AT = CARD - 10;

const SEGS = layoutSegs(
  [
    // A 首页问候、大输入框、四条示例；鼠标从标题移到输入框
    { from: 2.0, to: 5.6, fadeInFrames: 10, name: "A 首页" },
    // B 鼠标移到"按路线上课"，停在中间卡片；推近 1.4× 到三卡区域
    {
      from: 11.9,
      to: 16.0,
      zoom: [{ x: 1130, y: 800, scale: 1.4, fromFrame: 4, toFrame: 40 }],
      name: "B 按路线上课",
    },
  ],
  FOOT_AT,
);
const [A, B] = SEGS;

export const SCENE_05_DURATION = B.end;

export const Scene05: React.FC = () => (
  <AbsoluteFill>
    <PaperBackground tint="p2" />
    <Sequence durationInFrames={CARD} layout="none" name="章节卡">
      <ChapterCard index={3} title="真机演示" subtitle="小明同学的一节课 · 真实录屏" mascot profile="p2" />
    </Sequence>

    {SEGS.map((s) => (
      <Footage key={s.name} {...s} hold={s === B ? SCENE_05_DURATION - s.at : s.len} />
    ))}

    <Mark seg={A} rect={{ x: 18, y: 1012, w: 312, h: 56 }} label="学段：小学高年级" side="top" from={A.at + 50} to={A.at + 86} />
    <Mark seg={B} rect={{ x: 972, y: 672, w: 234, h: 252 }} label="下一节" side="top" from={B.at + 44} to={SCENE_05_DURATION} />

    <LiveTag from={FOOT_AT + 4} />
    <NarrationClip id="n09" at={FOOT_AT + 4} />
  </AbsoluteFill>
);
