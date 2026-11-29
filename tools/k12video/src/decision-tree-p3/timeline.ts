// 决策树 · 时间线
import { buildTimeline, type Plan } from "../base/timeline";
import { CLIPS } from "./narration.generated";

export const PLAN: Plan = [
  ["s1", 20],
  ["s2", 26],
  ["s3", 14],
  ["s4", 18],
  ["s5", 18],
  ["s6", 18],
  ["s7", 16],
  ["s8", 16],
  ["s9", 22],
  ["s10", 22],
];

export const TL = buildTimeline(CLIPS, PLAN, 60);
const { p, end: END, at: AT } = TL;

export const K = {
  titleUntil: END.s1 + 14,
  q: p("s2") + 4,
  cards: p("s2", "手上有八天"),
  cardsW: p("s2", "天气、"),
  cardsV: p("s2", "风大不大"),
  cardsGo: p("s2", "还有那天"),
  chain: p("s3") + 4,
  ask: p("s3", "先问哪个"),
  chainOut: AT.s4 - 2,
  byW: p("s4") + 6,
  wOvercast: p("s4", "阴天三次"),
  wRain: p("s4", "雨天两次"),
  wSun: p("s4", "只有晴天"),
  byV: p("s5") + 6,
  vSmall: p("s5", "小风的五天"),
  vBig: p("s5", "大风的三天"),
  vMixed: p("s5", "两边都还"),
  cardsOut: AT.s6 - 2,
  cmp: AT.s6 + 2,
  root: p("s6", "所以天气"),
  gain: p("s6", "实际的算法"),
  cmpOut: p("s6", "所以天气") - 2, // 比较卡退场，树根进场
  grow: p("s7", "就接着问"),
  leafS: p("s7", "小风，"),
  leafB: p("s7", "大风，"),
  pure: p("s7", "现在每片"),
  done: p("s8") + 4,
  tomorrow: p("s8", "明天晴天"),
  walk1: p("s8", "先看天气"),
  walk2: p("s8", "再看风"),
  predict: p("s8", "预测"),
  treeOut: AT.s9 - 2,
  pro: p("s9") + 4,
  con: p("s9", "但树要是"),
  overfit: p("s9", "这叫过拟合"),
  proOut: AT.s10 - 2,
  summary: AT.s10 + 2,
  sumLines: [p("s10", "决策树，"), p("s10", "就是从数据里"), p("s10", "每次挑")],
};
