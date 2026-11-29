// 人工神经元：加权求和再激活（高中，teen 画风）。权重、偏置、两种情况的结果来自 check.py 的 data.generated.ts。
import React from "react";
import { useCurrentFrame } from "remotion";
import { EASE_OUT, mix, progress } from "../base/anim";
import { FONT, TEEN, hexA } from "../base/theme";
import { VideoFrame } from "../components/Frame";
import { Card, Chip, Em, Show, Txt } from "../components/Kit";
import { Summary } from "../components/Summary";
import { B, CASES, W } from "./data.generated";
import { K, TL } from "./timeline";

export const TOTAL = TL.total;
const T = TEEN;
const EMO: React.CSSProperties = { fontFamily: '"Apple Color Emoji", "Segoe UI Emoji", sans-serif', lineHeight: 1 };
const fmt = (n: number) => (n < 0 ? `−${-n}` : `${n}`);

// ── 生物神经元 ──
const DEND = [
  "M830 450 C 760 420 700 360 620 330",
  "M700 360 C 660 320 640 280 600 250",
  "M830 450 C 740 450 680 460 590 450",
  "M830 450 C 760 490 700 550 620 590",
  "M700 540 C 660 590 640 620 600 660",
];
const AXON = "M970 450 C 1100 450 1250 450 1440 450";

const Bio: React.FC = () => {
  const f = useCurrentFrame();
  const draw = progress(f, K.bio, 30, EASE_OUT);
  const pulse = (from: number, i: number, dur: number) => {
    const t = (f - from - i * 6) / dur;
    return t >= 0 && t <= 1 ? t : -1;
  };
  return (
    <Show from={K.bio} to={K.bioOut}>
      <svg width={1920} height={1080} style={{ position: "absolute", inset: 0 }}>
        <defs>
          <radialGradient id="soma" cx="40%" cy="40%">
            <stop offset="0" stopColor="#FFE2A8" />
            <stop offset="1" stopColor="#D9962B" />
          </radialGradient>
        </defs>
        {DEND.map((d, i) => (
          <path key={i} d={d} stroke={hexA("#FFD392", 0.85)} strokeWidth={9 - (i % 2) * 3} fill="none" strokeLinecap="round" pathLength={1} strokeDasharray={1} strokeDashoffset={1 - draw} />
        ))}
        <path d={AXON} stroke={hexA("#FFD392", 0.85)} strokeWidth={10} fill="none" pathLength={1} strokeDasharray={1} strokeDashoffset={1 - draw} />
        {[1040, 1160, 1280].map((x) => (
          <rect key={x} x={x} y={438} width={80} height={24} rx={12} fill="#8FCBF5" opacity={0.75 * draw} />
        ))}
        {["M1440 450 l60 -50", "M1440 450 l70 0", "M1440 450 l60 50"].map((d, i) => (
          <path key={i} d={d} stroke={hexA("#FFD392", 0.85)} strokeWidth={7} strokeLinecap="round" opacity={draw} />
        ))}
        <circle cx={900} cy={450} r={74 * draw} fill="url(#soma)" />
        {/* 信号：树突 → 细胞体 → 轴突 */}
        {DEND.map((d, i) => {
          const t = pulse(K.dend, i, 30);
          if (t < 0) return null;
          const len = 1;
          return <path key={`p${i}`} d={d} stroke="#FFFFFF" strokeWidth={14} strokeLinecap="round" fill="none" pathLength={len} strokeDasharray="0.06 1" strokeDashoffset={-(1 - t)} opacity={0.95} />;
        })}
        {f >= K.strong ? <circle cx={900} cy={450} r={74 + 30 * progress(f, K.strong, 16)} fill="none" stroke="#FFC870" strokeWidth={6} opacity={1 - progress(f, K.strong, 16)} /> : null}
        {(() => {
          const t = pulse(K.axon, 0, 40);
          if (t < 0) return null;
          return <circle cx={mix(980, 1440, t)} cy={450} r={16} fill="#FFFFFF" style={{ filter: "drop-shadow(0 0 10px #FFC870)" }} />;
        })()}
      </svg>
      <Show from={K.dend} rise={6}>
        <Txt x={520} y={190} size={40} weight={700} color={T.accent}>
          树突：接收信号
        </Txt>
      </Show>
      <Show from={K.soma} rise={6}>
        <Txt cx={900} y={560} size={40} weight={700} color={T.accent} width={500}>
          细胞体：汇总
        </Txt>
      </Show>
      <Show from={K.strong} rise={6}>
        <Txt x={1100} y={340} size={40} weight={700} color={T.accent}>
          够强 → 轴突传出去
        </Txt>
      </Show>
      <Chip x={960} y={60} cx tone="plain" size={36}>
        灵感：大脑里的神经细胞
      </Chip>
    </Show>
  );
};

// ── 人工神经元 ──
const IX = 520;
const IY = [270, 450, 630];
const SX = 980;
const SY = 450;
const AX = 1290;
const OX = 1600;
const NAMES = ["天气好？", "作业写完？", "朋友一起？"];

const Artificial: React.FC = () => {
  const f = useCurrentFrame();
  const app = progress(f, K.art, 20, EASE_OUT);
  const inCase = f >= K.caseB ? 1 : f >= K.caseA ? 0 : -1;
  const xs = (i: number): string => {
    if (inCase === 0 && f >= K.aX[i]) return String(CASES[0].x[i]);
    if (inCase === 1 && f >= K.bX[i]) return String(CASES[1].x[i]);
    return f >= K.bits ? "1/0" : `x${"₁₂₃"[i]}`;
  };
  const tw = (i: number) => (f >= [K.w1, K.w2, K.w3][i] ? 1 : 0);
  // 训练：权重轻轻晃一晃
  const jiggle = f >= K.tune && f < K.trainName + 30 ? Math.sin(f / 3) * 6 : 0;
  const z = inCase === 1 ? (f >= K.termB[2] ? CASES[1].z : null) : inCase === 0 ? (f >= K.termA[4] ? CASES[0].z : null) : null;
  const y = inCase === 1 ? (f >= K.outB ? CASES[1].y : null) : inCase === 0 ? (f >= K.outA ? CASES[0].y : null) : null;
  return (
    <Show from={K.art} to={K.artOut}>
      <div style={{ position: "absolute", inset: 0, opacity: app }}>
        <svg width={1920} height={1080} style={{ position: "absolute", inset: 0 }}>
          {IY.map((iy, i) => (
            <line key={i} x1={IX + 58} y1={iy} x2={SX - 80} y2={SY} stroke={tw(i) ? T.accent : hexA("#FFFFFF", 0.35)} strokeWidth={3 + W[i] * 2 * tw(i)} />
          ))}
          <line x1={SX + 80} y1={SY} x2={AX - 90} y2={SY} stroke={hexA("#FFFFFF", 0.45)} strokeWidth={5} />
          <line x1={AX + 90} y1={SY} x2={OX - 62} y2={SY} stroke={hexA("#FFFFFF", 0.45)} strokeWidth={5} />
          {f >= K.bias ? <line x1={SX} y1={690} x2={SX} y2={SY + 82} stroke={T.red} strokeWidth={5} opacity={progress(f, K.bias, 10)} /> : null}
        </svg>
        {IY.map((iy, i) => (
          <React.Fragment key={i}>
            <div
              style={{
                position: "absolute",
                left: IX - 58,
                top: iy - 58,
                width: 116,
                height: 116,
                borderRadius: "50%",
                background: "rgba(22,42,60,0.95)",
                border: `3px solid ${T.blue}`,
                display: "grid",
                placeItems: "center",
                fontFamily: FONT.sans,
                fontSize: xs(i).length > 2 ? 38 : 54,
                fontWeight: 700,
                color: T.ink,
              }}
            >
              {xs(i)}
            </div>
            <div style={{ position: "absolute", left: 140, width: 300, top: iy - 26, textAlign: "right", fontFamily: FONT.sans, fontSize: 40, fontWeight: 600, color: T.ink, opacity: progress(f, [K.in1, K.in2, K.in3][i], 10) }}>
              {NAMES[i]}
            </div>
            {tw(i) ? (
              <div
                style={{
                  position: "absolute",
                  left: mix(IX + 58, SX - 80, 0.42) - 40,
                  top: mix(iy, SY, 0.42) - 34 - (i === 1 ? 34 : 0) + jiggle * (i === 1 ? -1 : 1),
                  padding: "2px 16px",
                  borderRadius: 12,
                  background: "rgba(14,26,36,0.95)",
                  border: `1.5px solid ${T.accent}`,
                  fontFamily: FONT.sans,
                  fontSize: 40,
                  fontWeight: 700,
                  color: T.accent,
                  opacity: progress(f, [K.w1, K.w2, K.w3][i], 10),
                }}
              >
                ×{W[i]}
              </div>
            ) : null}
          </React.Fragment>
        ))}
        {/* Σ */}
        <div style={{ position: "absolute", left: SX - 80, top: SY - 80, width: 160, height: 160, borderRadius: "50%", background: hexA("#FFC870", 0.14), border: `3px solid ${T.accent}`, display: "grid", placeItems: "center", fontFamily: FONT.sans, fontSize: z === null ? 80 : 64, fontWeight: 700, color: T.accent }}>
          {z === null ? "Σ" : fmt(z)}
        </div>
        {f >= K.bias ? (
          <div style={{ position: "absolute", left: SX - 120, top: 690, width: 240, padding: "10px 0", borderRadius: 16, background: hexA("#FF8F80", 0.14), border: `2px solid ${T.red}`, textAlign: "center", fontFamily: FONT.sans, fontSize: 36, fontWeight: 700, color: T.red, opacity: progress(f, K.bias, 10) }}>
            偏置 {fmt(B)}
            {f >= K.gate ? <div style={{ fontSize: 26, fontWeight: 500, color: T.ink2 }}>（一道门槛）</div> : null}
          </div>
        ) : null}
        {/* 激活：阶跃函数 */}
        <div style={{ position: "absolute", left: AX - 90, top: SY - 80, width: 180, height: 160, borderRadius: 18, background: "rgba(22,42,60,0.95)", border: `3px solid ${T.blue}` }}>
          <svg width={180} height={160}>
            <line x1={20} y1={120} x2={160} y2={120} stroke={hexA("#FFFFFF", 0.4)} strokeWidth={2} />
            <line x1={90} y1={30} x2={90} y2={135} stroke={hexA("#FFFFFF", 0.25)} strokeWidth={2} />
            <path d="M24 118 L90 118 L90 46 L156 46" stroke={T.blue} strokeWidth={6} fill="none" />
            {z !== null && f >= K.rule1 ? <circle cx={z > 0 ? 120 : 60} cy={z > 0 ? 46 : 118} r={10} fill={T.accent} /> : null}
          </svg>
        </div>
        <div style={{ position: "absolute", left: AX - 120, width: 240, top: SY + 96, textAlign: "center", fontFamily: FONT.sans, fontSize: 30, color: T.ink2 }}>激活函数</div>
        {/* 输出 */}
        <div style={{ position: "absolute", left: OX - 62, top: SY - 62, width: 124, height: 124, borderRadius: "50%", background: y === null ? "rgba(22,42,60,0.95)" : hexA(y ? "#7BD8A0" : "#FF8F80", 0.2), border: `3px solid ${y === null ? T.blue : y ? T.green : T.red}`, display: "grid", placeItems: "center", fontFamily: FONT.sans, fontSize: 60, fontWeight: 700, color: y === null ? T.ink2 : y ? T.green : T.red }}>
          {y === null ? "?" : y}
        </div>
        {y !== null ? (
          <div style={{ position: "absolute", left: OX - 150, width: 300, top: SY + 80, textAlign: "center", fontFamily: FONT.sans, fontSize: 40, fontWeight: 700, color: y ? T.green : T.red }}>
            {y ? <>去爬山 <span style={EMO}>⛰️</span></> : "不去"}
          </div>
        ) : null}
        {/* ① ② ③ */}
        {[
          ["① 接收输入", IX, K.st1],
          ["② 加权求和", SX, K.st2],
          ["③ 决定输出", (AX + OX) / 2, K.st3],
        ].map(([t, x, at]) => (
          <div key={t as string} style={{ position: "absolute", left: (x as number) - 160, width: 320, top: 140, textAlign: "center", fontFamily: FONT.sans, fontSize: 36, fontWeight: 700, color: T.blue, opacity: f < K.ex ? progress(f, at as number, 10) : 0 }}>
            {t as string}
          </div>
        ))}
      </div>
      {/* 顶部算式 / 说明 */}
      <Show from={K.ex} to={K.caseA - 2} rise={6}>
        <Chip x={960} y={50} cx tone="accent" size={42}>
          例子：周末去不去爬山？
        </Chip>
      </Show>
      <Show from={K.caseA} to={K.caseB - 2} rise={6}>
        <Formula
          f={f}
          parts={[`z = ${W[0]}×${CASES[0].x[0]}`, ` + ${W[1]}×${CASES[0].x[1]}`, ` + ${W[2]}×${CASES[0].x[2]}`, ` + (${fmt(B)})`, ` = ${fmt(CASES[0].z)}`]}
          at={K.termA}
        />
      </Show>
      <Show from={K.caseB} to={K.train - 2} rise={6}>
        <Formula f={f} parts={[`z = ${CASES[1].x[0] * W[0]} + ${CASES[1].x[1] * W[1]} + ${CASES[1].x[2] * W[2]}`, ` − ${-B}`, ` = ${fmt(CASES[1].z)}`]} at={K.termB} />
      </Show>
      <Show from={K.rule1} to={K.caseB - 2} rise={6}>
        <Card x={1170} y={640} w={620} h={190}>
          <Txt x={30} y={24} size={34} color={T.green} weight={700}>
            z ＞ 0 → 输出 1（去）
          </Txt>
          <Txt x={30} y={96} size={34} color={T.red} weight={700} opacity={progress(f, K.rule0, 10)}>
            z ≤ 0 → 输出 0（不去）
          </Txt>
        </Card>
      </Show>
      <Show from={K.train} to={K.artOut} rise={6}>
        <Chip x={960} y={50} cx tone="plain" size={40}>
          权重和偏置：<Em>从数据里学出来</Em>
        </Chip>
      </Show>
      <Show from={K.wrong} to={K.artOut} rise={6}>
        <Card x={1170} y={640} w={620} h={190} tone="accent">
          <Txt x={30} y={24} size={34} color={T.ink} weight={600}>
            判断错了 → 调一调权重和偏置
          </Txt>
          <Txt x={30} y={100} size={40} color={T.accent} weight={700} opacity={progress(f, K.trainName, 10)}>
            这就是"训练"
          </Txt>
        </Card>
      </Show>
    </Show>
  );
};

const Formula: React.FC<{ f: number; parts: string[]; at: number[] }> = ({ f, parts, at }) => (
  <div style={{ position: "absolute", left: 0, right: 0, top: 40, textAlign: "center", fontFamily: FONT.sans, fontSize: 56, fontWeight: 700, color: T.ink, fontVariantNumeric: "tabular-nums", whiteSpace: "pre" }}>
    {parts.map((s, i) => (
      <span key={i} style={{ opacity: progress(f, at[i], 8), color: i === parts.length - 1 ? T.accent : T.ink }}>
        {s}
      </span>
    ))}
  </div>
);

// ── 神经网络 ──
const LAYERS = [4, 6, 6, 2];
const Net: React.FC = () => {
  const f = useCurrentFrame();
  const app = progress(f, K.net, 24, EASE_OUT);
  const pos = LAYERS.map((n, l) => Array.from({ length: n }, (_, i) => ({ x: 520 + l * 300, y: 450 + (i - (n - 1) / 2) * 96 })));
  const flow = ((f - K.net) % 60) / 60;
  return (
    <Show from={K.net} to={K.netOut}>
      <svg width={1920} height={1080} style={{ position: "absolute", inset: 0, opacity: app }}>
        {pos.slice(0, -1).map((layer, l) =>
          layer.map((a, i) =>
            pos[l + 1].map((b, j) => (
              <line key={`${l}-${i}-${j}`} x1={a.x} y1={a.y} x2={b.x} y2={b.y} stroke={hexA("#8FCBF5", 0.22 + 0.25 * Math.max(0, Math.sin((flow * 4 - l) * Math.PI)))} strokeWidth={2} />
            )),
          ),
        )}
        {pos.flat().map((p, k) => (
          <circle key={k} cx={p.x} cy={p.y} r={26} fill="rgba(22,42,60,1)" stroke={T.accent} strokeWidth={3} />
        ))}
      </svg>
      <Show from={K.netName} rise={6}>
        <Chip x={960} y={60} cx tone="accent" size={44}>
          很多神经元一层层连起来 = 神经网络
        </Chip>
      </Show>
      <Show from={K.params} rise={6}>
        <Card x={1440} y={700} w={420} h={150} tone="accent">
          <Txt x={28} y={22} size={32} color={T.ink2}>
            大模型的参数
          </Txt>
          <Txt x={28} y={70} size={44} weight={700} color={T.accent}>
            上千亿个
          </Txt>
        </Card>
      </Show>
    </Show>
  );
};

export const NeuronP4: React.FC = () => (
  <VideoFrame
    style="teen"
    tl={TL}
    title={{ img: "neuron-p4.webp", title: "人工神经元", sub: "高中 · 加权求和再激活", until: K.titleUntil, focus: [0.4, 0.55] }}
    moods={[
      { from: K.outA, mood: "cheer" },
      { from: K.caseB, mood: "idle" },
      { from: K.summary, mood: "cheer" },
    ]}
  >
    <Bio />
    <Artificial />
    <Net />
    <Summary
      from={K.summary}
      lineStarts={K.sumLines}
      lines={[
        <>
          神经元：<Em>加权求和</Em>，
        </>,
        <>再过激活函数；</>,
        <>
          学习 = 调整<Em tone="blue">权重和偏置</Em>。
        </>,
      ]}
    />
  </VideoFrame>
);
