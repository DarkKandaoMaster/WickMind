// 冒泡排序：大的往后冒（小学高年级，kid 画风）。数据与每一步来自 check.py 生成的 data.generated.ts。
import React from "react";
import { useCurrentFrame } from "remotion";
import { EASE_CAMERA, EASE_OUT, mix, progress } from "../base/anim";
import { FONT } from "../base/theme";
import { VideoFrame } from "../components/Frame";
import { Card, Chip, Em, Show, Txt } from "../components/Kit";
import { Summary } from "../components/Summary";
import { BIG_COMPARES, EVENTS, START } from "./data.generated";
import { K, TL } from "./timeline";

export const TOTAL = TL.total;

const COLORS: Record<number, [string, string]> = {
  1: ["#B36BFF", "#8446CC"],
  2: ["#4FB3FF", "#1F7FCA"],
  4: ["#5CC46B", "#3A9A49"],
  5: ["#FF7A6B", "#D65A4C"],
};
const W = 180;
const GAP = 56;
const X0 = 960 - (4 * W + 3 * GAP) / 2;
const BASE = 790;
const slotX = (i: number) => X0 + i * (W + GAP);
const height = (v: number) => 150 + v * 64;
const SWAP = 20;

/** 第 f 帧每个号码牌的位置（可能在交换途中）、正在比较的一对 */
const layout = (f: number) => {
  const order = [...START];
  const pos: Record<number, { x: number; y: number }> = {};
  START.forEach((v, i) => (pos[v] = { x: slotX(i), y: 0 }));
  let active: { i: number; step: number } | null = null;
  EVENTS.forEach((e, k) => {
    const s = K.steps[k];
    if (f >= s.cmp && f < s.release) active = { i: e.i, step: k };
    if (!e.swap) return;
    const a = order[e.i];
    const b = order[e.i + 1];
    if (f >= s.act + SWAP) {
      order[e.i] = b;
      order[e.i + 1] = a;
      pos[a] = { x: slotX(e.i + 1), y: 0 };
      pos[b] = { x: slotX(e.i), y: 0 };
    } else if (f >= s.act) {
      const t = progress(f, s.act, SWAP, EASE_CAMERA);
      const arc = Math.sin(Math.PI * t);
      pos[a] = { x: mix(slotX(e.i), slotX(e.i + 1), t), y: -70 * arc };
      pos[b] = { x: mix(slotX(e.i + 1), slotX(e.i), t), y: 26 * arc };
    }
  });
  return { order, pos, active: active as { i: number; step: number } | null };
};

const NumberCard: React.FC<{ v: number; x: number; y: number; settled: number; jump: number; glow: boolean }> = ({ v, x, y, settled, jump, glow }) => {
  const [c, d] = COLORS[v];
  const h = height(v);
  return (
    <div style={{ position: "absolute", left: x, top: BASE - h + y - jump, width: W, height: h }}>
      {glow ? (
        <div style={{ position: "absolute", inset: -16, borderRadius: 46, border: "7px solid #FFC93C", boxShadow: "0 0 30px rgba(255, 201, 60, 0.8)" }} />
      ) : null}
      <div
        style={{
          position: "absolute",
          inset: 0,
          borderRadius: 36,
          background: `linear-gradient(180deg, ${c}, ${c} 70%, ${d})`,
          border: "6px solid #FFFFFF",
          boxShadow: `0 10px 0 ${d}, 0 22px 30px rgba(60, 40, 20, 0.18)`,
        }}
      >
        <svg width={W - 12} height={70} style={{ position: "absolute", left: 0, top: 22 }}>
          <circle cx={(W - 12) / 2 - 26} cy={22} r={14} fill="#FFFFFF" />
          <circle cx={(W - 12) / 2 + 26} cy={22} r={14} fill="#FFFFFF" />
          <circle cx={(W - 12) / 2 - 23} cy={24} r={7} fill="#2B2340" />
          <circle cx={(W - 12) / 2 + 29} cy={24} r={7} fill="#2B2340" />
          <path d={`M${(W - 12) / 2 - 14} 48 q14 12 28 0`} stroke="#2B2340" strokeWidth={5} fill="none" strokeLinecap="round" />
        </svg>
        <div
          style={{
            position: "absolute",
            left: 0,
            right: 0,
            top: 96,
            bottom: 10,
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            fontFamily: FONT.sans,
            fontSize: 112,
            fontWeight: 900,
            color: "#FFFFFF",
            textShadow: `0 5px 0 ${d}`,
          }}
        >
          {v}
        </div>
      </div>
      {settled > 0 ? (
        <div
          style={{
            position: "absolute",
            right: -22,
            top: -22,
            width: 64,
            height: 64,
            borderRadius: "50%",
            background: "#5CC46B",
            border: "5px solid #FFFFFF",
            boxShadow: "0 5px 0 #3A9A49",
            transform: `scale(${settled})`,
            display: "grid",
            placeItems: "center",
          }}
        >
          <svg width={34} height={34} viewBox="0 0 24 24">
            <path d="M5 12.5l4.2 4.2L19 7" stroke="#FFFFFF" strokeWidth={3.6} fill="none" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </div>
      ) : null}
    </div>
  );
};

const Cards: React.FC = () => {
  const f = useCurrentFrame();
  if (f < K.cards || f >= K.cardsOut) return null;
  const { order, pos, active } = layout(f);
  const out = 1 - progress(f, K.cardsOut - 12, 12);
  // 已经站好的位置：第 1 遍后 3 号位，第 2 遍后 2 号位，第 3 遍后全部
  const settledSlots: number[] = [];
  if (f >= K.settle[0]) settledSlots.push(3);
  if (f >= K.settle[1]) settledSlots.push(2);
  if (f >= K.settle[2]) settledSlots.push(1, 0);
  const settleAt = (slot: number) => (slot === 3 ? K.settle[0] : slot === 2 ? K.settle[1] : K.settle[2]);
  const doneJump = (i: number) => (f >= K.done ? Math.abs(Math.sin(((f - K.done - i * 4) / 9) * Math.PI)) * 30 * (1 - progress(f, K.done + 30, 20)) * (f - K.done - i * 4 > 0 ? 1 : 0) : 0);
  const a = active;
  const step = a ? K.steps[a.step] : null;
  const ev = a ? EVENTS[a.step] : null;
  return (
    <div style={{ position: "absolute", inset: 0, opacity: out }}>
      {/* 地面上的槽位 */}
      {[0, 1, 2, 3].map((i) => {
        const on = settledSlots.includes(i);
        return (
          <div
            key={i}
            style={{
              position: "absolute",
              left: slotX(i) - 6,
              top: BASE + 16,
              width: W + 12,
              height: 16,
              borderRadius: 8,
              background: on ? "#5CC46B" : "rgba(43, 35, 64, 0.12)",
              transition: "none",
            }}
          />
        );
      })}
      {START.map((v, k) => {
        const appear = progress(f, K.cards + k * 6, 16, EASE_OUT);
        const slot = order.indexOf(v);
        const settled = settledSlots.includes(slot) ? progress(f, settleAt(slot), 12, EASE_OUT) : 0;
        const glow = !!a && (slot === a.i || slot === a.i + 1) && f >= (step?.cmp ?? 0);
        return (
          <div key={v} style={{ opacity: appear, transform: `translateY(${mix(60, 0, appear)}px)` }}>
            <NumberCard v={v} x={pos[v].x} y={pos[v].y} settled={settled} jump={doneJump(slot)} glow={glow} />
          </div>
        );
      })}
      {/* 比较气泡 */}
      {a && step && ev ? (() => {
        const cx = slotX(a.i) + W + GAP / 2;
        const top = BASE - Math.max(height(ev.a), height(ev.b)) - 150;
        const pin = progress(f, step.cmp, 10, EASE_OUT);
        const said = f >= step.verdict;
        const acted = f >= step.act;
        return (
          <>
            <div
              style={{
                position: "absolute",
                left: cx - 150,
                top: top,
                width: 300,
                height: 100,
                borderRadius: 50,
                background: "#FFFFFF",
                border: "5px solid #FFC93C",
                boxShadow: "0 6px 0 #E9A100",
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                gap: 22,
                fontFamily: FONT.sans,
                fontSize: 66,
                fontWeight: 900,
                color: "#2B2340",
                opacity: pin,
                transform: `scale(${mix(0.7, 1, pin)})`,
              }}
            >
              <span>{ev.a}</span>
              <span style={{ color: said ? (ev.a > ev.b ? "#D65A4C" : "#3A9A49") : "#B3AABF" }}>{said ? (ev.a > ev.b ? ">" : "<") : "?"}</span>
              <span>{ev.b}</span>
            </div>
            {acted ? (
              <Chip x={cx} y={BASE + 50} cx tone={ev.swap ? "accent" : "green"} size={40}>
                {ev.swap ? "交换！" : "不用换"}
              </Chip>
            ) : null}
          </>
        );
      })() : null}
    </div>
  );
};

/** 第一遍走完：泡泡从 5 那里冒上去 */
const Bubbles: React.FC = () => {
  const f = useCurrentFrame();
  const k = f - K.bubbles;
  if (k < 0 || k > 80) return null;
  const x0 = slotX(3) + W / 2;
  return (
    <svg width={1920} height={1080} style={{ position: "absolute", inset: 0 }}>
      {Array.from({ length: 14 }, (_, i) => {
        const t = k - i * 3;
        if (t < 0) return null;
        const y = BASE - 60 - t * (5 + (i % 4));
        const x = x0 + Math.sin((t + i * 13) / 8) * 40 + ((i % 5) - 2) * 26;
        const r = 10 + (i % 4) * 6;
        const op = Math.max(0, 1 - t / 60);
        return <circle key={i} cx={x} cy={y} r={r} fill="rgba(160, 215, 255, 0.35)" stroke="rgba(79, 179, 255, 0.9)" strokeWidth={3} opacity={op} />;
      })}
    </svg>
  );
};

const Scene: React.FC = () => {
  const f = useCurrentFrame();
  const passChip = (n: number, from: number, to: number) => (
    <Show from={from} to={to} rise={10}>
      <Chip x={110} y={150} tone="blue" size={42}>
        第 {n} 遍
      </Chip>
    </Show>
  );
  return (
    <>
      {/* 引入 */}
      <Show from={K.photo} to={K.askOut}>
        <Chip x={960} y={120} cx tone="plain" size={46}>
          📷 小动物们要拍集体照啦
        </Chip>
      </Show>
      <Show from={K.ask} to={K.askOut}>
        <Chip x={960} y={232} cx tone="accent" size={46}>
          怎样从小到大排好队？
        </Chip>
      </Show>
      {/* 规则卡 → 顶部小条 */}
      <Show from={K.rule} to={K.ruleDock} outDur={8}>
        <Card x={410} y={60} w={1100} h={232} pad={0} tone="accent">
          <Txt cx={550} y={24} size={50} weight={900} width={1100}>
            冒泡排序的规则
          </Txt>
          <Txt cx={550} y={100} size={46} width={1100} opacity={progress(f, K.ruleA, 12)}>
            ① 从头开始，<Em>两个两个比</Em>
          </Txt>
          <Txt cx={550} y={160} size={46} width={1100} opacity={progress(f, K.ruleB, 12)}>
            ② 前面的比后面的大，就<Em tone="red">交换</Em>
          </Txt>
        </Card>
      </Show>
      <Show from={K.ruleDock} to={K.cardsOut} rise={-10}>
        <Chip x={960} y={46} cx tone="plain" size={38}>
          规则：两两比较，前面大就交换
        </Chip>
      </Show>
      {passChip(1, K.pass1, K.pass2 - 2)}
      {passChip(2, K.pass2, K.pass3 - 2)}
      {passChip(3, K.pass3, K.cardsOut)}
      <Cards />
      <Bubbles />
      <Show from={K.bubbles + 6} to={K.pass2 - 2}>
        <Chip x={960} y={150} cx tone="accent" size={46}>
          最大的冒到了最后！
        </Chip>
      </Show>
      <Show from={K.done + 4} to={K.cardsOut}>
        <Chip x={960} y={150} cx tone="green" size={52}>
          排好啦！1 &lt; 2 &lt; 4 &lt; 5
        </Chip>
      </Show>
      {/* 快慢 */}
      <Show from={K.stat1} to={K.statsOut}>
        <Card x={300} y={150} w={600} h={380} tone="green">
          <Txt cx={272} y={40} size={52} weight={900} width={544}>
            4 个数
          </Txt>
          <Txt cx={272} y={150} size={96} weight={900} width={544} color="#3A9A49">
            3 遍
          </Txt>
          <Txt cx={272} y={280} size={40} width={544} color="#6B6480">
            就排好了
          </Txt>
        </Card>
      </Show>
      <Show from={K.stat2} to={K.statsOut}>
        <Card x={1020} y={150} w={600} h={380} tone="red">
          <Txt cx={272} y={40} size={52} weight={900} width={544}>
            10000 个数
          </Txt>
          <Txt cx={272} y={150} size={84} weight={900} width={544} color="#D65A4C" opacity={progress(f, K.stat2n, 8)}>
            {Math.round(mix(0, BIG_COMPARES, progress(f, K.stat2n, 50, EASE_OUT))).toLocaleString("en-US")}
          </Txt>
          <Txt cx={272} y={280} size={40} width={544} color="#6B6480" opacity={progress(f, K.stat2n, 8)}>
            次比较，差不多 5000 万次
          </Txt>
        </Card>
      </Show>
      <Show from={K.faster} to={K.statsOut}>
        <Chip x={960} y={640} cx tone="accent" size={46}>
          更快的排序方法：归并排序、快速排序……
        </Chip>
      </Show>
      <Summary
        from={K.summary}
        y={230}
        lineStarts={K.sumLines}
        lines={[
          <>
            冒泡排序：<Em>两两比较</Em>，
          </>,
          <>
            <Em tone="red">大的往后冒</Em>，
          </>,
          <>一遍一遍，直到排好。</>,
        ]}
      />
    </>
  );
};

export const SortingP2: React.FC = () => (
  <VideoFrame
    style="kid"
    tl={TL}
    title={{ img: "sorting-p2.webp", title: "冒泡排序", sub: "小学高年级 · 大的往后冒", until: K.titleUntil, focus: [0.5, 0.55] }}
    moods={[
      { from: K.done, mood: "cheer" },
      { from: K.cardsOut, mood: "idle" },
      { from: K.summary, mood: "cheer" },
    ]}
  >
    <Scene />
  </VideoFrame>
);
