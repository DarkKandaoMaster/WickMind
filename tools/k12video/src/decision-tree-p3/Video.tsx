// 决策树：先问哪个问题（初中 / 高中，teen 画风）。8 天记录、分组计数、信息增益都来自 check.py 的 data.generated.ts。
import React from "react";
import { useCurrentFrame } from "remotion";
import { EASE_CAMERA, EASE_OUT, mix, progress } from "../base/anim";
import { FONT, TEEN, hexA } from "../base/theme";
import { VideoFrame } from "../components/Frame";
import { Card, Chip, Em, Show, Txt } from "../components/Kit";
import { Summary } from "../components/Summary";
import { ERR, GAIN, ROWS } from "./data.generated";
import { K, TL } from "./timeline";

export const TOTAL = TL.total;
const EMO: React.CSSProperties = { fontFamily: '"Apple Color Emoji", "Segoe UI Emoji", sans-serif', lineHeight: 1 };
const T = TEEN;
const ICON: Record<string, string> = { 晴: "☀️", 阴: "☁️", 雨: "🌧️" };

const CW = 170;
const CH = 178;
type Pos = { x: number; y: number };

/** 分组排布：每组一个区域，组内每行最多 3 张 */
const groupLayout = (keyOf: (r: (typeof ROWS)[number]) => string, order: string[], x0: number, colW: number, per: number): { pos: Pos[]; heads: { k: string; x: number; n: number }[] } => {
  const pos: Pos[] = new Array(ROWS.length);
  const heads = order.map((k, gi) => {
    const idx = ROWS.map((r, i) => (keyOf(r) === k ? i : -1)).filter((i) => i >= 0);
    const cx = x0 + gi * colW;
    idx.forEach((ri, j) => {
      const row = Math.floor(j / per);
      const inRow = Math.min(per, idx.length - row * per);
      const col = j % per;
      pos[ri] = { x: cx - (inRow * (CW + 16) - 16) / 2 + col * (CW + 16), y: 300 + row * (CH + 18) };
    });
    return { k, x: cx, n: idx.length };
  });
  return { pos, heads };
};

const TABLE: Pos[] = ROWS.map((_, i) => ({ x: 330 + (i % 4) * 330, y: 340 + Math.floor(i / 4) * 230 }));
const BYW = groupLayout((r) => r.w, ["晴", "阴", "雨"], 480, 480, 2);
const BYV = groupLayout((r) => r.v, ["小", "大"], 620, 700, 3);

const DayCard: React.FC<{ i: number; pos: Pos; f: number }> = ({ i, pos, f }) => {
  const r = ROWS[i];
  const app = progress(f, K.cards + i * 3, 12, EASE_OUT);
  const showW = f >= K.cardsW;
  const showV = f >= K.cardsV;
  const showGo = f >= K.cardsGo;
  return (
    <div
      style={{
        position: "absolute",
        left: pos.x,
        top: pos.y,
        width: CW,
        height: CH,
        borderRadius: 18,
        background: "rgba(22, 42, 60, 0.92)",
        border: `1.5px solid ${showGo ? hexA(r.go ? T.green : T.red, 0.7) : "rgba(255,255,255,0.16)"}`,
        boxShadow: "0 14px 30px rgba(0,0,0,0.35)",
        opacity: app,
        transform: `scale(${mix(0.6, 1, app)})`,
        fontFamily: FONT.sans,
        color: T.ink,
      }}
    >
      <div style={{ position: "absolute", left: 12, top: 8, fontSize: 24, color: T.ink2 }}>第 {i + 1} 天</div>
      <div style={{ ...EMO, position: "absolute", left: 14, top: 48, fontSize: 56, opacity: showW ? 1 : 0.15 }}>{ICON[r.w]}</div>
      <div style={{ position: "absolute", left: 84, top: 56, fontSize: 32, fontWeight: 600, opacity: showV ? 1 : 0.15, color: r.v === "大" ? T.blue : T.ink }}>{r.v}风</div>
      <div style={{ position: "absolute", left: 0, right: 0, bottom: 14, textAlign: "center", fontSize: 32, fontWeight: 700, color: r.go ? T.green : T.red, opacity: showGo ? 1 : 0 }}>
        {r.go ? "✓ 来了" : "✗ 没来"}
      </div>
    </div>
  );
};

const Cards: React.FC = () => {
  const f = useCurrentFrame();
  const toW = progress(f, K.byW, 24, EASE_CAMERA);
  const toV = progress(f, K.byV, 24, EASE_CAMERA);
  const hdr = (layout: typeof BYW, from: number, to: number, label: (k: string) => string, verdict: (k: string) => [string, string, number]) => (
    <Show from={from} to={to} rise={8}>
      {layout.heads.map((h) => {
        const [txt, col, at] = verdict(h.k);
        return (
          <div key={h.k} style={{ position: "absolute", left: h.x - 220, width: 440, top: 170, textAlign: "center", fontFamily: FONT.sans }}>
            <div style={{ fontSize: 44, fontWeight: 700, color: T.ink }}>
              {label(h.k)}
              <span style={{ color: T.ink2, fontWeight: 500, fontSize: 34 }}> · {h.n} 天</span>
            </div>
            {f >= at ? (
              <div style={{ marginTop: 6, display: "inline-block", padding: "2px 18px", borderRadius: 999, fontSize: 30, fontWeight: 700, color: col, background: hexA(col, 0.16), opacity: progress(f, at, 10) }}>{txt}</div>
            ) : null}
          </div>
        );
      })}
    </Show>
  );
  return (
    <Show from={K.cards} to={K.cardsOut}>
      {ROWS.map((_, i) => {
        let pos = TABLE[i];
        if (f >= K.byW) pos = { x: mix(TABLE[i].x, BYW.pos[i].x, toW), y: mix(TABLE[i].y, BYW.pos[i].y, toW) };
        if (f >= K.byV) pos = { x: mix(BYW.pos[i].x, BYV.pos[i].x, toV), y: mix(BYW.pos[i].y, BYV.pos[i].y, toV) };
        return <DayCard key={i} i={i} pos={pos} f={f} />;
      })}
      {hdr(
        BYW,
        K.byW,
        K.byV - 2,
        (k) => `${ICON[k]} ${k}天`,
        (k) => (k === "阴" ? ["都来了 · 分干净", T.green, K.wOvercast] : k === "雨" ? ["都没来 · 分干净", T.green, K.wRain] : ["还混在一起", T.accent, K.wSun]),
      )}
      {hdr(
        BYV,
        K.byV,
        K.cardsOut,
        (k) => (k === "小" ? "🍃 小风" : "💨 大风"),
        (k) => (k === "小" ? ["1 天没来 · 混着", T.accent, K.vSmall] : ["1 天来了 · 混着", T.accent, K.vBig]),
      )}
      <Show from={K.byW} to={K.byV - 2} rise={6}>
        <Chip x={960} y={60} cx tone="plain" size={38}>
          试一试：先按<span style={{ color: T.accent }}>天气</span>分
        </Chip>
      </Show>
      <Show from={K.byV} to={K.cardsOut} rise={6}>
        <Chip x={960} y={60} cx tone="plain" size={38}>
          再试试：先按<span style={{ color: T.accent }}>风</span>分
        </Chip>
      </Show>
      <Show from={K.q} to={K.ask - 2} rise={6}>
        <Chip x={960} y={60} cx tone="accent" size={42}>
          游客明天会不会来？
        </Chip>
      </Show>
    </Show>
  );
};

// ── 树 ──
type Node = { x: number; y: number; label: string; kind: "q" | "yes" | "no"; at: number };
const N: Record<string, Node> = {
  root: { x: 960, y: 190, label: "天气？", kind: "q", at: K.root },
  sun: { x: 560, y: 430, label: "风大吗？", kind: "q", at: K.root + 6 },
  cloud: { x: 960, y: 430, label: "来 ✓", kind: "yes", at: K.root + 14 },
  rain: { x: 1360, y: 430, label: "不来 ✗", kind: "no", at: K.root + 22 },
  small: { x: 370, y: 680, label: "来 ✓", kind: "yes", at: K.leafS },
  big: { x: 750, y: 680, label: "不来 ✗", kind: "no", at: K.leafB },
};
const E: [string, string, string, number][] = [
  ["root", "sun", "☀️ 晴", K.root + 6],
  ["root", "cloud", "☁️ 阴", K.root + 14],
  ["root", "rain", "🌧️ 雨", K.root + 22],
  ["sun", "small", "🍃 小风", K.leafS],
  ["sun", "big", "💨 大风", K.leafB],
];
const PATH = new Set(["root-sun", "sun-small"]);

const Tree: React.FC = () => {
  const f = useCurrentFrame();
  const walk = (a: string, b: string) => (a === "root" ? K.walk1 : K.walk2);
  return (
    <Show from={K.root - 2} to={K.treeOut}>
      <svg width={1920} height={1080} style={{ position: "absolute", inset: 0 }}>
        {E.map(([a, b, , at]) => {
          if (f < at) return null;
          const q = progress(f, at, 14, EASE_OUT);
          const on = PATH.has(`${a}-${b}`) && f >= walk(a, b);
          const A = N[a];
          const B = N[b];
          return (
            <line
              key={b}
              x1={A.x}
              y1={A.y + 40}
              x2={mix(A.x, B.x, q)}
              y2={mix(A.y + 40, B.y - 40, q)}
              stroke={on ? T.accent : hexA("#FFFFFF", 0.35)}
              strokeWidth={on ? 8 : 4}
            />
          );
        })}
      </svg>
      {E.map(([a, b, label, at]) => {
        if (f < at) return null;
        const A = N[a];
        const B = N[b];
        const on = PATH.has(`${a}-${b}`) && f >= walk(a, b);
        return (
          <div
            key={`l${b}`}
            style={{
              position: "absolute",
              left: (A.x + B.x) / 2 - 90,
              top: (A.y + B.y) / 2 - 22,
              width: 180,
              textAlign: "center",
              fontFamily: FONT.sans,
              fontSize: 30,
              fontWeight: 600,
              color: on ? T.accent : T.ink,
              opacity: progress(f, at + 6, 10),
            }}
          >
            <span style={{ padding: "2px 14px", borderRadius: 999, background: "rgba(14,26,36,0.92)" }}>{label}</span>
          </div>
        );
      })}
      {Object.entries(N).map(([id, n]) => {
        if (f < n.at) return null;
        const q = progress(f, n.at, 14, EASE_OUT);
        const c = n.kind === "q" ? T.blue : n.kind === "yes" ? T.green : T.red;
        const lit = (id === "root" && f >= K.walk1) || (id === "sun" && f >= K.walk2) || (id === "small" && f >= K.predict);
        return (
          <div
            key={id}
            style={{
              position: "absolute",
              left: n.x - 130,
              top: n.y - 42,
              width: 260,
              height: 84,
              borderRadius: n.kind === "q" ? 18 : 42,
              background: lit ? hexA("#FFC870", 0.22) : "rgba(22, 42, 60, 0.95)",
              border: `2.5px solid ${lit ? T.accent : hexA(c, 0.8)}`,
              boxShadow: lit ? `0 0 30px ${hexA("#FFC870", 0.45)}` : "0 12px 28px rgba(0,0,0,0.35)",
              display: "grid",
              placeItems: "center",
              fontFamily: FONT.sans,
              fontSize: 40,
              fontWeight: 700,
              color: n.kind === "q" ? T.ink : c,
              opacity: q,
              transform: `scale(${mix(0.6, 1, q)})`,
            }}
          >
            {id === "sun" && f < K.grow ? <span style={{ color: T.accent }}>还混着…</span> : n.label}
          </div>
        );
      })}
      <Show from={K.root + 4} to={K.done} rise={6}>
        <Txt x={1210} y={150} size={32} color={T.ink2} width={600}>
          树根 = 分得最干净的问题
        </Txt>
      </Show>
      <Show from={K.gain} to={K.grow} rise={6}>
        <Card x={1180} y={560} w={600} h={230}>
          <Txt x={32} y={24} size={34} weight={700} color={T.accent}>
            信息增益（越大分得越干净）
          </Txt>
          <Txt x={32} y={90} size={36} color={T.ink}>
            天气 {GAIN["天气"].toFixed(2)} ＞ 风 {GAIN["风"].toFixed(2)}
          </Txt>
          <Txt x={32} y={146} size={28} color={T.ink2}>
            （ID3 算法用的指标，按这 8 天记录算）
          </Txt>
        </Card>
      </Show>
      <Show from={K.pure} to={K.done + 30} rise={6}>
        <Chip x={1180} y={640} tone="green" size={36}>
          每片叶子只剩一种结论
        </Chip>
      </Show>
      <Show from={K.tomorrow} to={K.treeOut} rise={6}>
        <Card x={1180} y={560} w={600} h={250} tone="accent">
          <Txt x={32} y={24} size={36} weight={700} color={T.accent}>
            明天：☀️ 晴天 · 🍃 小风
          </Txt>
          <Txt x={32} y={100} size={34} color={T.ink2} opacity={progress(f, K.walk1, 10)}>
            天气 → 晴　风 → 小风
          </Txt>
          <Txt x={32} y={164} size={44} weight={700} color={T.green} opacity={progress(f, K.predict, 10)}>
            预测：游客会来 ✓
          </Txt>
        </Card>
      </Show>
    </Show>
  );
};

const Compare: React.FC = () => (
  <Show from={K.cmp} to={K.cmpOut}>
    <Card x={330} y={230} w={580} h={400} tone="green">
      <Txt x={36} y={30} size={46} weight={700}>
        先问天气
      </Txt>
      <Txt x={36} y={120} size={36} color={T.ink2}>
        只有晴天一组混着
      </Txt>
      <Txt x={36} y={200} size={40} color={T.green} weight={700}>
        按多数猜：错 {ERR["天气"]} 个
      </Txt>
    </Card>
    <Card x={1010} y={230} w={580} h={400}>
      <Txt x={36} y={30} size={46} weight={700}>
        先问风
      </Txt>
      <Txt x={36} y={120} size={36} color={T.ink2}>
        两组都混着
      </Txt>
      <Txt x={36} y={200} size={40} color={T.accent} weight={700}>
        按多数猜：错 {ERR["风"]} 个
      </Txt>
    </Card>
  </Show>
);

const Chain: React.FC = () => (
  <Show from={K.chain} to={K.chainOut}>
    <Card x={1270} y={120} w={520} h={180}>
      <Txt x={32} y={26} size={38} weight={700} color={T.accent}>
        决策树
      </Txt>
      <Txt x={32} y={90} size={32} color={T.ink2} width={460}>
        一连串问题，从上往下问到结论
      </Txt>
    </Card>
    <Show from={K.ask} rise={8}>
      <Chip x={960} y={60} cx tone="accent" size={42}>
        关键：先问哪个问题？
      </Chip>
    </Show>
  </Show>
);

const ProsCons: React.FC = () => {
  const f = useCurrentFrame();
  return (
    <Show from={K.pro} to={K.proOut}>
      <Card x={300} y={200} w={600} h={440} tone="green">
        <Txt x={36} y={30} size={48} weight={700} color={T.green}>
          ✓ 看得懂
        </Txt>
        <Txt x={36} y={130} size={36} color={T.ink} width={520}>
          每一步都是一个问题，说得出"为什么这样判断"
        </Txt>
      </Card>
      <Show from={K.con}>
        <Card x={1020} y={200} w={600} h={440} tone="red">
          <Txt x={36} y={30} size={48} weight={700} color={T.red}>
            ⚠ 树太深
          </Txt>
          <Txt x={36} y={130} size={36} color={T.ink} width={520}>
            把数据里的偶然情况也背下来，换了新数据反而不准
          </Txt>
          <Txt x={36} y={300} size={46} weight={700} color={T.accent} opacity={progress(f, K.overfit, 10)}>
            = 过拟合
          </Txt>
        </Card>
      </Show>
    </Show>
  );
};

export const DecisionTreeP3: React.FC = () => (
  <VideoFrame
    style="teen"
    tl={TL}
    title={{ img: "decision-tree-p3.webp", title: "决策树", sub: "初中 · 先问哪个问题", until: K.titleUntil, focus: [0.6, 0.4] }}
    moods={[
      { from: K.predict, mood: "cheer" },
      { from: K.treeOut, mood: "idle" },
      { from: K.summary, mood: "cheer" },
    ]}
  >
    <Chain />
    <Cards />
    <Compare />
    <Tree />
    <ProsCons />
    <Summary
      from={K.summary}
      lineStarts={K.sumLines}
      lines={[
        <>决策树：</>,
        <>
          从数据里学出<Em>一连串问题</Em>，
        </>,
        <>
          每次挑<Em tone="green">分得最干净</Em>的先问。
        </>,
      ]}
    />
  </VideoFrame>
);
