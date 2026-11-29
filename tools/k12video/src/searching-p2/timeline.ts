// 猜数游戏：二分查找 · 时间线
import { buildTimeline, type Plan } from "../base/timeline";
import { CLIPS } from "./narration.generated";

export const PLAN: Plan = [
  ["s1", 20],
  ["s2", 30],
  ["s3", 16],
  ["s4", 22],
  ["s5", 18],
  ["s6", 18],
  ["s7", 18],
  ["s8", 30],
  ["s9", 14],
  ["s10", 30],
  ["s11", 26],
];

export const TL = buildTimeline(CLIPS, PLAN, 70);
const { p, end: END, at: AT } = TL;

export const K = {
  titleUntil: END.s1 + 16,
  grid: AT.s2 - 8,
  squirrel: p("s2") + 6,
  replies: p("s2", "它只回答"),
  seqFrom: p("s3", "是一、"),
  seqName: p("s3", "这叫顺序查找"),
  seqBad: p("s3", "运气不好"),
  seqOut: AT.s4 - 2,
  mid: p("s4", "每次都猜中间"),
  g: [
    { guess: p("s5") + 4, reply: p("s5", "小了"), cut: p("s5", "那答案"), cross: p("s5", "左边这一半") },
    { guess: p("s6", "七十五"), reply: p("s6", "大了"), cut: p("s6", "答案就在"), cross: p("s6", "答案就在") + 20 },
    { guess: p("s7", "六十二"), reply: p("s7", "猜对啦"), cut: 1e9, cross: 1e9 },
  ],
  three: p("s7", "只用了"),
  gridOut: AT.s8 - 2,
  halfTitle: p("s8") + 4,
  half: p("s8", "每猜一次"),
  bars: p("s9") + 2,
  barAt: [p("s8", "每猜一次"), p("s8", "剩下的数"), p("s9", "再砍一半"), p("s9", "就这样") + 4, p("s9", "就这样") + 16, p("s9", "就这样") + 28, p("s9", "就这样") + 40],
  seven: p("s9", "最多"),
  halfOut: AT.s10 - 2,
  pre: p("s10", "二分查找有个前提"),
  sorted: p("s10", "这些数得"),
  preOut: AT.s11 - 2,
  summary: AT.s11 + 2,
  sumLines: [p("s11", "二分查找，"), p("s11", "就是每次"), p("s11", "一次砍掉")],
};
