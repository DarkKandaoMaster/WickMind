// s14 一页学习报告（真机录屏，原速 420.9–428.3 s）。
// 账号菜单"导出学习报告"→ /report A4 纸面：前 3 s 推近四个数字，之后缓慢拉远到整张纸；
// 结尾报告纸缩成一张卡片，向右上飞出（下一镜头 s15 接住，本镜头只做飞出）。
import React from "react";
import { AbsoluteFill } from "remotion";
import { EASE_IN } from "../anim";
import { PaperBackground } from "../components/PaperBackground";
import { Footage } from "../components/Footage";
import { NarrationClip, clipFrames } from "../narration";
import { LiveTag, layoutSegs } from "./footage-kit";

const FLY = 24; // 飞出 + 淡出 0.8 s，结束时正好到场景末尾（最后 15 帧与 s15 交叉淡化，不留空屏）

const [A0] = layoutSegs([{ from: 420.9, to: 428.3, name: "学习报告" }]);
const N28 = 15;
// n28 读完（音频结束）后停 1.0 s 就开始飞；底片不必播完
const FLY_AT = Math.min(A0.len, N28 + clipFrames("n28") - 12 + 30);
export const SCENE_14_DURATION = FLY_AT + FLY;

const SEGS = layoutSegs([
  {
    from: 420.9,
    to: 428.3,
    hold: SCENE_14_DURATION,
    zoom: [
      { x: 1130, y: 365, scale: 1.3, fromFrame: 34, toFrame: 64 }, // 四个数字
      { x: 1103, y: 540, scale: 1, fromFrame: 96, toFrame: FLY_AT - 12 }, // 缓慢拉远到整张纸
      { x: 1103, y: 330, scale: 1.75, fromFrame: FLY_AT - 10, toFrame: FLY_AT + 14 }, // 取报告抬头 + 四个数字当卡面
    ],
    move: [
      { x: 1400, y: 330, width: 448, height: 252, fromFrame: FLY_AT - 4, toFrame: FLY_AT + 12 },
      { x: 1780, y: 150, width: 224, height: 126, fromFrame: FLY_AT + 12, toFrame: FLY_AT + FLY, easing: EASE_IN },
    ],
    paper: true,
    mat: 8,
    fadeOutFrames: 10,
    name: "学习报告",
  },
]);
const [A] = SEGS;

export const Scene14: React.FC = () => (
  <AbsoluteFill>
    <PaperBackground tint="p2" />
    <Footage {...A} />
    <LiveTag to={FLY_AT} />
    <NarrationClip id="n28" at={N28} />
  </AbsoluteFill>
);
