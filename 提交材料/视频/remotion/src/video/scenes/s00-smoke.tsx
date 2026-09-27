// s00 冒烟测试：把全部共享组件用一遍，同时是场景作者的写法范例（见 SCENES.md）。
// 纸背景 + 整屏章节卡 → 底片全屏入场 → 收到右侧纸面区域 → 推近对话栏 → 角标章节卡 + 小灯 + 关键词 + Callout；
// 两条真实旁白（n10、n11，恰好讲的就是这段底片）带字幕；底片 4 s 播完后定格到场景结束。
import React from "react";
import { AbsoluteFill, Sequence, useCurrentFrame } from "remotion";
import { fadeIn, rise } from "../anim";
import { COLORS, FONT } from "../theme";
import { PaperBackground } from "../components/PaperBackground";
import { ChapterCard } from "../components/ChapterCard";
import { Mascot } from "../components/Mascot";
import { Footage, FootageProps, footagePointToCanvas } from "../components/Footage";
import { Callout } from "../components/Callout";
import { Cursor } from "../components/Cursor";
import { KeyPoint } from "../components/KeyPoint";
import { NarrationClip, lineUp } from "../narration";

// ── 时间表（全部由常量推导，改一个数后面自动顺延）───────────────────────────
const CARD = 75; // 整屏章节卡
const FOOT_AT = CARD - 10; // 底片在章节卡退场前 10 帧入场（淡入盖过去）
const VO = lineUp(["n10", "n11"], { start: FOOT_AT + 20, gap: 8 });
const MIN_VISUAL = 330; // 画面本身至少要这么久
export const SCENE_SMOKE_DURATION = Math.max(MIN_VISUAL, VO.end + 15); // +15 = 与下一场景的过渡重叠

// 底片：1.3 节上课会话，小灯讲完、学生说"继续"
const FOOTAGE: Omit<FootageProps, "at"> = {
  from: 30.7,
  to: 34.7,
  // 先全屏，15～45 帧收进右侧纸面区域
  move: [{ x: 820, y: 170, width: 1000, height: 562, fromFrame: 15, toFrame: 45 }],
  // 60～100 帧推近对话栏，150～185 帧拉回
  zoom: [
    { x: 700, y: 420, scale: 1.7, fromFrame: 60, toFrame: 100 },
    { x: 960, y: 540, scale: 1, fromFrame: 150, toFrame: 185 },
  ],
  paper: true,
  mat: 10,
  fadeInFrames: 10,
};

export const SceneSmoke: React.FC = () => {
  const frame = useCurrentFrame();
  const local = frame - FOOT_AT;
  // 步骤条上"看动画"在底片里的位置 → 画布坐标（跟着推拉走）
  const stepPt = footagePointToCanvas(FOOTAGE, local, { x: 578, y: 122 });

  return (
    <AbsoluteFill>
      <PaperBackground tint="p2" />

      {/* 整屏章节卡（在底片下层：底片淡入时盖过它） */}
      <Sequence durationInFrames={CARD} layout="none" name="章节卡">
        <ChapterCard index={0} title="冒烟测试" subtitle="共享组件逐一亮相，检查字体、字幕与底片" mascot profile="p2" />
      </Sequence>

      {/* 左侧：小灯 + 衬线标题 + 关键词（底片收进右侧之后出现） */}
      <div
        style={{
          position: "absolute",
          left: 120,
          top: 230,
          width: 620,
          opacity: fadeIn(frame, FOOT_AT + 40, 16),
          translate: `0px ${rise(frame, FOOT_AT + 40)}px`,
        }}
      >
        <Mascot profile="p2" size={112} />
        <div style={{ marginTop: 30, fontFamily: FONT.serif, fontSize: 56, fontWeight: 600, color: COLORS.ink, lineHeight: 1.25 }}>
          一张桌子，一张纸
        </div>
        <div style={{ marginTop: 16, fontFamily: FONT.sans, fontSize: 28, color: COLORS.muted, lineHeight: 1.6 }}>
          对话在左，纸面在右，数字用等宽：<span style={{ fontFamily: FONT.mono, color: COLORS.ink2 }}>1.3 · 60%</span>
        </div>
      </div>
      <KeyPoint
        items={[{ text: "动画讲解", tag: "01" }, { text: "闯关练习", tag: "02" }, { text: "代码沙盒", tag: "03" }]}
        direction="column"
        x={120}
        y={560}
        at={FOOT_AT + 60}
        step={6}
        profile="p2"
      />

      <Footage at={FOOT_AT} hold={SCENE_SMOKE_DURATION - FOOT_AT} {...FOOTAGE} name="1.3 上课会话">
        {/* 叠加层用底片像素坐标：输入框处的暖光光标，点一下"发送" */}
        <Cursor
          points={[
            { x: 700, y: 1018, frame: 110 },
            { x: 860, y: 1018, frame: 130 },
          ]}
          clicks={[136]}
          until={175}
        />
      </Footage>

      {/* 画布层注释：对齐底片里的"看动画"步骤 */}
      <Callout x={stepPt.x} y={stepPt.y} label="本节步骤条" dx={150} dy={-80} at={FOOT_AT + 105} duration={70} />
      <Callout
        box={{ x: 830, y: 180, width: 980, height: 542 }}
        label="右侧纸面 = 工作区"
        dx={-420}
        dy={330}
        at={FOOT_AT + 195}
      />

      {/* 章节卡变成左上角标 */}
      <Sequence from={FOOT_AT + 40} layout="none" name="角标">
        <ChapterCard variant="corner" index={0} title="组件全家福" durationInFrames={SCENE_SMOKE_DURATION - FOOT_AT - 40} />
      </Sequence>

      {/* 旁白 + 字幕放在最上层 */}
      <NarrationClip id="n10" at={VO.n10} />
      <NarrationClip id="n11" at={VO.n11} />
    </AbsoluteFill>
  );
};

