// 大模型怎样一个字一个字地说话 · 时间线
import { buildTimeline, type Plan } from "../base/timeline";
import { CLIPS } from "./narration.generated";

export const PLAN: Plan = [
  ["s1", 20],
  ["s2", 24],
  ["s3", 16],
  ["s4", 12],
  ["s5", 12],
  ["s6", 22],
  ["s7", 22],
  ["s8", 22],
  ["s9", 22],
  ["s10", 22],
];

export const TL = buildTimeline(CLIPS, PLAN, 60);
const { p, end: END, at: AT } = TL;

export const K = {
  titleUntil: END.s1 + 14,
  chat: AT.s2 - 6,
  core: p("s2", "根据前面"),
  chatOut: AT.s3 - 2,
  input: p("s3", "床前明月"),
  bars: p("s3", "模型会给"),
  top: p("s3", "光的可能性"),
  low: p("s3", "别的字"),
  pick: p("s4") + 2,
  append: p("s4", "接到后面"),
  joined: p("s4", "变成"),
  loop: p("s4", "再把整句"),
  next: p("s4", "继续预测"),
  roll: p("s5") + 2,
  rollEnd: p("s5", "这种做法") - 4,
  name: p("s5", "叫自回归"),
  genOut: AT.s6 - 2,
  tok: p("s6") + 4,
  cut: p("s6", "它先把文字"),
  ids: p("s6", "再把每个"),
  tokOut: AT.s7 - 2,
  train: p("s7", "训练时"),
  text: p("s7", "拿海量"),
  guess: p("s7", "让模型"),
  wrong: p("s7", "猜错了"),
  right: p("s7", "练得足够多"),
  rule: p("s7", "它就掌握"),
  trainOut: AT.s8 - 2,
  att: AT.s8 + 2,
  attLines: p("s8", "回头看"),
  attTop: p("s8", "找出哪些"),
  attOut: AT.s9 - 2,
  hal: AT.s9 + 2,
  hal2: p("s9", "不保证"),
  hal3: p("s9", "有时会"),
  check: p("s9", "重要的信息"),
  halOut: AT.s10 - 2,
  summary: AT.s10 + 2,
  sumLines: [p("s10", "大模型就是"), p("s10", "一个接一个"), p("s10", "生成整段")],
};
