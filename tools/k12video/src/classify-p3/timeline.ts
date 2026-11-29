// 机器怎么学会分类（k 近邻）· 时间线
import { buildTimeline, type Plan } from "../base/timeline";
import { CLIPS } from "./narration.generated";

export const PLAN: Plan = [
  ["s1", 20],
  ["s2", 26],
  ["s3", 16],
  ["s4", 24],
  ["s5", 12],
  ["s6", 10],
  ["s7", 18],
  ["s8", 12],
  ["s9", 12],
  ["s10", 18],
  ["s11", 22],
  ["s12", 22],
];

export const TL = buildTimeline(CLIPS, PLAN, 60);
const { p, end: END, at: AT } = TL;

export const K = {
  titleUntil: END.s1 + 14,
  scale: AT.s2 - 6,
  scaleFruit: p("s2", "把水果放上去"),
  scaleSay: p("s2", "它能认出"),
  scaleQ: p("s2", "它是怎么做到"),
  scaleOut: AT.s3 - 2,
  flowA: p("s3") + 2,
  flowB: p("s3", "机器学习反过来"),
  flowB2: p("s3", "让它自己"),
  flowOut: AT.s4 - 2,
  step1: p("s4") + 2,
  axes: p("s4", "我们挑两个特征"),
  axX: p("s4", "颜色，"),
  axY: p("s4", "表皮，"),
  dots: p("s5") + 4,
  apples: p("s5", "苹果偏红"),
  oranges: p("s5", "橘子偏橙"),
  train: p("s6") + 2,
  newFruit: p("s7") + 2,
  newQ: p("s7", "怎么判断"),
  lines: p("s8", "看看离它"),
  ring3: p("s8", "我们取最近"),
  vote: p("s9") + 2,
  voteA: p("s9", "两个是苹果"),
  voteO: p("s9", "一个是橘子"),
  verdict: p("s9", "判断它是苹果"),
  knn: p("s10") + 2,
  kmean: p("s10", "k就是"),
  ring1: p("s10", "要是只看"),
  odd: p("s10", "它恰好"),
  bad: p("s10", "就会被带偏"),
  plotOut: AT.s11 - 2,
  key1: p("s11", "选好特征"),
  key2: p("s11", "准备足够多"),
  key3: p("s11", "再用没见过"),
  keysOut: AT.s12 - 2,
  summary: AT.s12 + 2,
  sumLines: [p("s12", "机器学习，"), p("s12", "就是从带答案"), p("s12", "再用规律")],
};
