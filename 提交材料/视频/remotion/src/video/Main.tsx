// 正片：按 SCENES 顺序拼接，相邻场景之间用 @remotion/transitions 过渡（默认淡化 15 帧）。
// 场景作者只需要在 SCENES 里加一行（见 SCENES.md），正片总长与单独预览的 Composition 都自动跟着变。
import React from "react";
import { TransitionSeries, linearTiming } from "@remotion/transitions";
import { fade } from "@remotion/transitions/fade";
import { slide } from "@remotion/transitions/slide";
import { SceneSmoke, SCENE_SMOKE_DURATION } from "./scenes/s00-smoke";
import { Scene01, SCENE_01_DURATION } from "./scenes/s01-question";
import { Scene02, SCENE_02_DURATION } from "./scenes/s02-two-ends";
import { Scene03, SCENE_03_DURATION } from "./scenes/s03-lamp";
import { Scene04, SCENE_04_DURATION } from "./scenes/s04-pack-paper";
import { Scene05, SCENE_05_DURATION } from "./scenes/s05-home";
import { Scene06, SCENE_06_DURATION } from "./scenes/s06-lesson";
import { Scene07, SCENE_07_DURATION } from "./scenes/s07-animation";
import { Scene08, SCENE_08_DURATION } from "./scenes/s08-quiz";
import { Scene09, SCENE_09_DURATION } from "./scenes/s09-summary";
import { Scene10, SCENE_10_DURATION } from "./scenes/s10-map";
import { Scene11, SCENE_11_DURATION } from "./scenes/s11-junior";
import { Scene12, SCENE_12_DURATION } from "./scenes/s12-coding";
import { Scene13, SCENE_13_DURATION } from "./scenes/s13-slides";
import { Scene14, SCENE_14_DURATION } from "./scenes/s14-report";
import { Scene15, SCENE_15_DURATION } from "./scenes/s15-brain";
import { Scene16, SCENE_16_DURATION } from "./scenes/s16-tools";
import { Scene17, SCENE_17_DURATION } from "./scenes/s17-sandbox";
import { Scene18, SCENE_18_DURATION } from "./scenes/s18-mastery";
import { Scene19, SCENE_19_DURATION } from "./scenes/s19-loop";

/** 场景之间的过渡帧数（两个场景在这段时间里叠在一起） */
export const TRANSITION_FRAMES = 15;

export interface SceneDef {
  /** Composition id（字母 / 数字 / 连字符），也是 render:scene 的参数 */
  id: string;
  component: React.FC;
  durationInFrames: number;
  /** 与上一个场景之间的过渡，默认 fade；none = 硬切 */
  transitionIn?: "fade" | "slide" | "none";
  /** 是否进正片，默认 true；冒烟测试等只做单独预览 */
  inMain?: boolean;
}

// ── 场景清单：按片中顺序，一个场景一行 ─────────────────────────────────────
export const SCENES: SceneDef[] = [
  { id: "Smoke", component: SceneSmoke, durationInFrames: SCENE_SMOKE_DURATION, inMain: false },
  // { id: "S01-Opening", component: Scene01, durationInFrames: SCENE_01_DURATION },
  { id: "S01", component: Scene01, durationInFrames: SCENE_01_DURATION },
  { id: "S02", component: Scene02, durationInFrames: SCENE_02_DURATION },
  { id: "S03", component: Scene03, durationInFrames: SCENE_03_DURATION },
  { id: "S04", component: Scene04, durationInFrames: SCENE_04_DURATION },
  { id: "S05", component: Scene05, durationInFrames: SCENE_05_DURATION },
  { id: "S06", component: Scene06, durationInFrames: SCENE_06_DURATION },
  { id: "S07", component: Scene07, durationInFrames: SCENE_07_DURATION },
  { id: "S08", component: Scene08, durationInFrames: SCENE_08_DURATION },
  { id: "S09", component: Scene09, durationInFrames: SCENE_09_DURATION },
  { id: "S10", component: Scene10, durationInFrames: SCENE_10_DURATION },
  { id: "S11", component: Scene11, durationInFrames: SCENE_11_DURATION },
  { id: "S12", component: Scene12, durationInFrames: SCENE_12_DURATION },
  { id: "S13", component: Scene13, durationInFrames: SCENE_13_DURATION },
  { id: "S14", component: Scene14, durationInFrames: SCENE_14_DURATION },
  { id: "S15", component: Scene15, durationInFrames: SCENE_15_DURATION },
  { id: "S16", component: Scene16, durationInFrames: SCENE_16_DURATION },
  { id: "S17", component: Scene17, durationInFrames: SCENE_17_DURATION },
  { id: "S18", component: Scene18, durationInFrames: SCENE_18_DURATION },
  { id: "S19", component: Scene19, durationInFrames: SCENE_19_DURATION },
];

/** 正片用到的场景；还没有任何正片场景时先用全部（保证 WickMind 能渲染） */
export const MAIN_SCENES: SceneDef[] = (() => {
  const main = SCENES.filter((s) => s.inMain !== false);
  return main.length > 0 ? main : SCENES;
})();

const transitionOf = (s: SceneDef, i: number) => (i > 0 && s.transitionIn !== "none" ? (s.transitionIn ?? "fade") : null);

/** 正片总帧数 = Σ 场景时长 − Σ 过渡帧数 */
export const MAIN_DURATION = MAIN_SCENES.reduce(
  (sum, s, i) => sum + s.durationInFrames - (transitionOf(s, i) ? TRANSITION_FRAMES : 0),
  0,
);

export const Main: React.FC = () => {
  const children: React.ReactNode[] = [];
  MAIN_SCENES.forEach((s, i) => {
    const t = transitionOf(s, i);
    if (t) {
      children.push(
        <TransitionSeries.Transition
          key={`t-${s.id}`}
          presentation={t === "slide" ? slide({ direction: "from-right" }) : fade()}
          timing={linearTiming({ durationInFrames: TRANSITION_FRAMES })}
        />,
      );
    }
    const C = s.component;
    children.push(
      <TransitionSeries.Sequence key={s.id} name={s.id} durationInFrames={s.durationInFrames} premountFor={30}>
        <C />
      </TransitionSeries.Sequence>,
    );
  });
  return <TransitionSeries>{children}</TransitionSeries>;
};
