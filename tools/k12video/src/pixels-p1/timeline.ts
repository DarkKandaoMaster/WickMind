// 图片是由小格子拼成的 · 时间线
import { buildTimeline, type Plan } from "../base/timeline";
import { CLIPS } from "./narration.generated";

export const PLAN: Plan = [
  ["s1", 20],
  ["s2", 30],
  ["s3", 16],
  ["s4", 16],
  ["s5", 26],
  ["s6", 20],
  ["s7", 16],
  ["s8", 16],
  ["s9", 30],
  ["s10", 30],
  ["s11", 26],
];

export const TL = buildTimeline(CLIPS, PLAN, 70);
const { p, end: END, at: AT } = TL;

export const K = {
  titleUntil: END.s1 + 16,
  photo: AT.s2 - 8,
  zoom1: p("s2") + 6,
  zoom2: p("s2", "再放大，"),
  zoom3: p("s2", "再放大……"),
  squares: p("s3", "它变成了"),
  one: p("s3", "每个小方格"),
  name: p("s4", "叫做像素"),
  many: p("s4", "一张照片"),
  photoOut: AT.s5 - 2,
  numOnly: p("s5") + 4,
  numHow: p("s5", "怎么办"),
  numOut: AT.s6 - 2,
  grids: p("s6") + 4,
  black: p("s7"),
  white: p("s7", "留白"),
  fill: p("s8") + 4, // 一格一格画、一格一格写
  string: p("s8", "就变成了"),
  rev: p("s9") + 2, // 左边清空
  read: p("s9", "电脑读到"),
  paint1: p("s9", "把一涂黑"),
  paint0: p("s9", "把零留白"),
  smile: p("s9", "笑脸又出现"),
  gridsOut: AT.s10 - 2,
  color: p("s10") + 4,
  colorNums: p("s10", "只是每个格子"),
  colorOut: AT.s11 - 2,
  summary: AT.s11 + 2,
  sumLines: [p("s11", "图片是由"), p("s11", "电脑用数字")],
};
