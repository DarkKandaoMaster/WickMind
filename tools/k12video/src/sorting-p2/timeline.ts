// 冒泡排序 · 时间线。动画一律挂在 p(旁白 id, 分句开头文字) 上（文字用 speak 的写法："五和二比"）。
import { buildTimeline, type Plan } from "../base/timeline";
import { CLIPS } from "./narration.generated";

export const PLAN: Plan = [
  ["s1", 20],
  ["s2", 30], // 片头退场、号码牌入场
  ["s3", 10],
  ["s4", 22],
  ["s5", 24],
  ["s6", 14],
  ["s7", 14],
  ["s8", 16],
  ["s9", 24],
  ["s10", 24],
  ["s11", 30],
  ["s12", 26],
];

export const TL = buildTimeline(CLIPS, PLAN, 70);
const { p, end: END, at: AT } = TL;

/** 一次比较：亮起 → 说结论 → 交换（或"不换"）→ 收起 */
export type Step = { cmp: number; verdict: number; act: number; release: number };

export const K = {
  titleUntil: END.s1 + 16,
  photo: p("s2") + 4,
  cards: p("s2", "可是") + 4,
  ask: p("s3") + 2,
  askOut: END.s3 + 14,
  rule: p("s4") + 2,
  ruleA: p("s4", "从头开始"),
  ruleB: p("s4", "前面的"),
  ruleDock: AT.s5 - 4, // 规则卡缩成顶部小条
  pass1: p("s5") + 2,
  steps: [
    { cmp: p("s5", "五和二比"), verdict: p("s5", "五大"), act: p("s5", "交换"), release: END.s5 + 6 },
    { cmp: p("s6"), verdict: p("s6", "五大"), act: p("s6", "再交换"), release: END.s6 + 6 },
    { cmp: p("s7"), verdict: p("s7", "还是"), act: p("s7", "换！"), release: END.s7 + 4 },
    { cmp: p("s9", "二和四比"), verdict: p("s9", "二小"), act: p("s9", "不用换"), release: p("s9", "四和一比") - 2 },
    { cmp: p("s9", "四和一比"), verdict: p("s9", "四大"), act: p("s9", "交换"), release: p("s9", "四也") + 6 },
    { cmp: p("s10", "二和一比"), verdict: p("s10", "二和一比") + 14, act: p("s10", "交换"), release: p("s10", "一，二") - 2 },
  ] as Step[],
  settle: [p("s8", "最大的") + 4, p("s9", "四也"), p("s10", "一，二")],
  bubbles: p("s8", "最大的"),
  pass2: p("s9") + 2,
  pass3: p("s10") + 2,
  done: p("s10", "一，二"),
  cardsOut: AT.s11 - 2, // 号码牌退场
  stat1: p("s11") + 4,
  stat2: p("s11", "可要是"),
  stat2n: p("s11", "冒泡排序要"),
  faster: p("s11", "所以"),
  statsOut: AT.s12 - 2,
  summary: AT.s12 + 2,
  sumLines: [p("s12", "冒泡排序，"), p("s12", "大的往后冒"), p("s12", "一遍一遍")],
};
