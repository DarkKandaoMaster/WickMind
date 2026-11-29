// 什么是人工智能 · 时间线（动画挂在 p(旁白, 分句开头文字) 上）
import { buildTimeline, type Plan } from "../base/timeline";
import { CLIPS } from "./narration.generated";

export const PLAN: Plan = [
  ["s1", 20],
  ["s2", 30],
  ["s3", 14],
  ["s4", 26],
  ["s5", 26],
  ["s6", 18],
  ["s7", 18],
  ["s8", 30],
  ["s9", 16],
  ["s10", 30],
  ["s11", 26],
];

export const TL = buildTimeline(CLIPS, PLAN, 70);
const { p, end: END, at: AT } = TL;

export const K = {
  titleUntil: END.s1 + 16,
  speaker: AT.s2 - 6,
  ask: p("s2", "放一首儿歌"),
  music: p("s2", "它真的"),
  why: p("s3"),
  ai: p("s3", "因为"),
  introOut: AT.s4 - 2,
  def: AT.s4 + 2,
  defLine: p("s4", "就是让机器"),
  defOut: AT.s5 - 2,
  c1: AT.s5,
  c1hit: p("s5", "这是机器在听"),
  c2: AT.s6 - 4,
  c2hit: p("s6") + 30,
  c2say: p("s6", "这是机器在看"),
  c3: AT.s7 - 4,
  c3turn: p("s7", "会自己拐个弯"),
  c3say: p("s7", "这是机器在判断"),
  cardsOut: AT.s8 - 2,
  examples: p("s8") + 4,
  many: p("s8", "它看过"),
  newPic: p("s9", "下次再看见"),
  known: p("s9", "这是小狗"),
  dogOut: AT.s10 - 2,
  note1: p("s10", "机器并不是"),
  note2: p("s10", "它是从很多"),
  noteOut: AT.s11 - 2,
  summary: AT.s11 + 2,
  sumLines: [p("s11", "人工智能，"), p("s11", "就是让机器学会听"), p("s11", "判断这些")],
};
