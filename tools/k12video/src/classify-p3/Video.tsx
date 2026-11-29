// 机器怎么学会分类：k 近邻（初中，teen 画风）。点的坐标、最近邻都来自 check.py 的 data.generated.ts。
import React from "react";
import { useCurrentFrame } from "remotion";
import { EASE_OUT, mix, progress } from "../base/anim";
import { FONT, TEEN, hexA } from "../base/theme";
import { VideoFrame } from "../components/Frame";
import { Card, Chip, Em, Show, Txt } from "../components/Kit";
import { Summary } from "../components/Summary";
import { NEAR, NEW, POINTS } from "./data.generated";
import { K, TL } from "./timeline";

export const TOTAL = TL.total;
const EMO: React.CSSProperties = { fontFamily: '"Apple Color Emoji", "Segoe UI Emoji", sans-serif', lineHeight: 1 };
const T = TEEN;

// ── 坐标系 ──
const PX = 380;
const PY = 150;
const PW = 680;
const PH = 640;
const sx = (x: number) => PX + x * PW;
const sy = (y: number) => PY + PH - y * PH;

const ScaleHook: React.FC = () => {
  const f = useCurrentFrame();
  const fruit = progress(f, K.scaleFruit, 14, EASE_OUT);
  const say = progress(f, K.scaleSay, 12, EASE_OUT);
  return (
    <Show from={K.scale} to={K.scaleOut}>
      <svg width={1920} height={1080} style={{ position: "absolute", inset: 0 }}>
        <rect x={700} y={560} width={520} height={190} rx={26} fill="#22384D" stroke={hexA("#FFFFFF", 0.2)} strokeWidth={2} />
        <rect x={660} y={520} width={600} height={50} rx={16} fill="#2E4A63" />
        <rect x={980} y={600} width={200} height={110} rx={14} fill="#0B1720" stroke={T.blue} strokeWidth={3} />
      </svg>
      <div style={{ ...EMO, position: "absolute", left: 820, top: mix(300, 410, fruit), fontSize: 120, opacity: fruit }}>🍎</div>
      <div style={{ position: "absolute", left: 980, top: 615, width: 200, textAlign: "center", fontFamily: FONT.sans, fontSize: 44, fontWeight: 700, color: T.green, opacity: say }}>
        苹果 ✓
      </div>
      <Show from={K.scaleQ} rise={8}>
        <Txt cx={960} y={180} size={64} weight={700} color={T.accent}>
          它是怎么认出来的？
        </Txt>
      </Show>
    </Show>
  );
};

const Flow: React.FC = () => {
  const f = useCurrentFrame();
  const box = (label: string, c: string) => (
    <span style={{ padding: "10px 26px", borderRadius: 14, background: hexA(c, 0.16), border: `1.5px solid ${hexA(c, 0.6)}`, color: c }}>{label}</span>
  );
  const row = (title: string, a: string, b: string, out: string, y: number, from: number, hi: boolean) => (
    <div style={{ position: "absolute", left: 300, top: y, opacity: progress(f, from, 14), display: "flex", alignItems: "center", gap: 22, fontFamily: FONT.sans, fontSize: 48, fontWeight: 600, color: T.ink }}>
      <span style={{ width: 300, color: hi ? T.accent : T.ink2 }}>{title}</span>
      {box(a, T.blue)} <span>+</span> {box(b, T.blue)} <span style={{ color: T.ink2 }}>→</span> {box(out, hi ? T.accent : T.green)}
    </div>
  );
  return (
    <Show from={K.flowA} to={K.flowOut}>
      {row("传统编程", "规则", "数据", "答案", 270, K.flowA, false)}
      {row("机器学习", "数据", "答案", "规则（模型）", 480, K.flowB, true)}
      <Show from={K.flowB2} rise={8}>
        <Txt cx={960} y={680} size={44} color={T.ink2}>
          规律不是人写的，是机器<Em>从数据里自己找</Em>出来的
        </Txt>
      </Show>
    </Show>
  );
};

const Plot: React.FC = () => {
  const f = useCurrentFrame();
  const ax = progress(f, K.axes, 16, EASE_OUT);
  const third = NEAR[2].r;
  const first = NEAR[0].r;
  // 圈：先圈 3 个，"只看最近的一个"时缩到 1 个
  const r3 = progress(f, K.ring3, 18, EASE_OUT);
  const shrink = progress(f, K.ring1, 18, EASE_OUT);
  const rr = mix(third + 0.012, first + 0.012, shrink) * PW;
  const nx = sx(NEW[0]);
  const ny = sy(NEW[1]);
  const lines = progress(f, K.lines, 20, EASE_OUT);
  return (
    <Show from={K.step1} to={K.plotOut}>
      <Chip x={300} y={50} tone="plain" size={36}>
        第一步：把水果变成数字（特征）
      </Chip>
      <div style={{ opacity: ax }}>
        <svg width={1920} height={1080} style={{ position: "absolute", inset: 0 }}>
          <rect x={PX - 30} y={PY - 30} width={PW + 60} height={PH + 60} rx={22} fill={hexA("#14263A", 0.85)} stroke={hexA("#FFFFFF", 0.14)} />
          {[0.25, 0.5, 0.75].map((g) => (
            <g key={g}>
              <line x1={sx(g)} y1={PY} x2={sx(g)} y2={PY + PH} stroke={hexA("#FFFFFF", 0.06)} />
              <line x1={PX} y1={sy(g)} x2={PX + PW} y2={sy(g)} stroke={hexA("#FFFFFF", 0.06)} />
            </g>
          ))}
          <line x1={PX} y1={PY + PH} x2={PX + PW + 10} y2={PY + PH} stroke={T.ink2} strokeWidth={3} />
          <line x1={PX} y1={PY + PH} x2={PX} y2={PY - 10} stroke={T.ink2} strokeWidth={3} />
        </svg>
        <div style={{ position: "absolute", left: PX, top: PY + PH + 30, width: PW, display: "flex", justifyContent: "space-between", fontFamily: FONT.sans, fontSize: 32, color: T.ink2, opacity: progress(f, K.axX, 12) }}>
          <span>偏红</span>
          <span style={{ color: T.ink, fontWeight: 700 }}>颜色 →</span>
          <span>偏橙</span>
        </div>
        <div
          style={{
            position: "absolute",
            left: PX - 120,
            top: PY,
            height: PH,
            width: 80,
            display: "flex",
            flexDirection: "column",
            justifyContent: "space-between",
            alignItems: "center",
            fontFamily: FONT.sans,
            fontSize: 32,
            color: T.ink2,
            opacity: progress(f, K.axY, 12),
          }}
        >
          <span>粗糙</span>
          <span style={{ color: T.ink, fontWeight: 700, writingMode: "vertical-rl" }}>表皮 ↑</span>
          <span>光滑</span>
        </div>
      </div>
      {/* 邻居连线与圈 */}
      <svg width={1920} height={1080} style={{ position: "absolute", inset: 0 }}>
        {f >= K.lines
          ? NEAR.slice(0, 3).map((n, i) => (
              <line key={i} x1={nx} y1={ny} x2={mix(nx, sx(n.x), lines)} y2={mix(ny, sy(n.y), lines)} stroke={T.blue} strokeWidth={4} strokeDasharray="10 8" opacity={f >= K.ring1 && i > 0 ? 1 - shrink * 0.8 : 1} />
            ))
          : null}
        {f >= K.ring3 ? <circle cx={nx} cy={ny} r={rr * r3} fill={hexA("#8FCBF5", 0.08)} stroke={T.blue} strokeWidth={3} /> : null}
      </svg>
      {POINTS.map((pt, i) => {
        const from = pt.c === "apple" ? K.apples : K.oranges;
        const q = progress(f, from + i * 2 - (pt.c === "apple" ? 0 : 18), 10, EASE_OUT);
        const hot = pt.odd && f >= K.odd;
        return (
          <div
            key={i}
            style={{
              ...EMO,
              position: "absolute",
              left: sx(pt.x) - 24,
              top: sy(pt.y) - 24,
              fontSize: 48,
              opacity: q,
              transform: `scale(${mix(0.3, 1, q) * (hot ? 1.25 : 1)})`,
              filter: hot ? `drop-shadow(0 0 12px ${T.red})` : undefined,
            }}
          >
            {pt.c === "apple" ? "🍎" : "🍊"}
          </div>
        );
      })}
      {f >= K.newFruit ? (
        <div
          style={{
            position: "absolute",
            left: nx - 26,
            top: ny - 26,
            width: 52,
            height: 52,
            borderRadius: "50%",
            background: "#FFFFFF",
            border: `4px dashed ${T.accent}`,
            boxShadow: `0 0 24px ${hexA("#FFC870", 0.7)}`,
            display: "grid",
            placeItems: "center",
            fontFamily: FONT.sans,
            fontSize: 38,
            fontWeight: 800,
            color: "#1E160E",
            transform: `scale(${mix(0.3, 1, progress(f, K.newFruit, 12, EASE_OUT))})`,
          }}
        >
          ?
        </div>
      ) : null}
      {/* 右栏 */}
      <Show from={K.apples} to={K.train} rise={8}>
        <div style={{ position: "absolute", left: 1170, top: 260, fontFamily: FONT.sans, fontSize: 42, lineHeight: 1.8, color: T.ink }}>
          <div>🍎 苹果：偏红、光滑 → 左下</div>
          {f >= K.oranges ? <div style={{ opacity: progress(f, K.oranges, 10) }}>🍊 橘子：偏橙、粗糙 → 右上</div> : null}
        </div>
      </Show>
      <Show from={K.train} to={K.newFruit} rise={8}>
        <Card x={1160} y={260} w={640} h={240}>
          <Txt x={36} y={30} size={46} weight={700} color={T.accent}>
            训练数据
          </Txt>
          <Txt x={36} y={110} size={38} color={T.ink2} width={580}>
            每个点都带着答案（标签）：是苹果还是橘子
          </Txt>
        </Card>
      </Show>
      <Show from={K.newFruit} to={K.vote} rise={8}>
        <Txt x={1170} y={260} size={46} weight={700} color={T.accent}>
          新水果：是什么？
        </Txt>
        <Show from={K.lines} rise={6}>
          <Txt x={1170} y={350} size={40} color={T.ink2} width={640}>
            看看离它<Em tone="blue">最近的邻居</Em>
          </Txt>
        </Show>
        <Show from={K.ring3} rise={6}>
          <Txt x={1170} y={430} size={40} color={T.ink2} width={640}>
            取最近的 <Em>3</Em> 个
          </Txt>
        </Show>
      </Show>
      <Show from={K.vote} to={K.knn} rise={8}>
        <Card x={1160} y={230} w={640} h={420}>
          <Txt x={36} y={30} size={44} weight={700}>
            最近的 3 个邻居投票
          </Txt>
          <div style={{ ...EMO, position: "absolute", left: 40, top: 150, fontSize: 90, display: "flex", gap: 30 }}>
            <span style={{ opacity: progress(f, K.voteA, 10) }}>🍎</span>
            <span style={{ opacity: progress(f, K.voteA + 6, 10) }}>🍎</span>
            <span style={{ opacity: progress(f, K.voteO, 10) }}>🍊</span>
          </div>
          <Txt x={36} y={280} size={42} color={T.ink2} opacity={progress(f, K.voteO, 10)}>
            苹果 2 ： 橘子 1
          </Txt>
          <Txt x={36} y={350} size={48} weight={700} color={T.green} opacity={progress(f, K.verdict, 10)}>
            判断：苹果 ✓
          </Txt>
        </Card>
      </Show>
      <Show from={K.knn} to={K.plotOut} rise={8}>
        <Card x={1160} y={200} w={640} h={560}>
          <Txt x={36} y={30} size={48} weight={700} color={T.accent}>
            k 近邻（kNN）
          </Txt>
          <Txt x={36} y={110} size={38} color={T.ink2} opacity={progress(f, K.kmean, 10)} width={580}>
            k = 看几个邻居
          </Txt>
          <Txt x={36} y={200} size={40} color={T.ink} opacity={progress(f, K.knn, 10)}>
            k = 3 → 🍎 苹果
          </Txt>
          <Txt x={36} y={280} size={40} color={T.red} opacity={progress(f, K.ring1, 10)}>
            k = 1 → 🍊 橘子？
          </Txt>
          <Txt x={36} y={370} size={36} color={T.ink2} opacity={progress(f, K.bad, 10)} width={580}>
            最近的那个恰好是个特殊的橘子，只看它就被带偏了
          </Txt>
        </Card>
      </Show>
    </Show>
  );
};

const Keys: React.FC = () => {
  const items: [string, string, number][] = [
    ["① 选好特征", "用哪些数字描述东西", K.key1],
    ["② 足够多的数据", "例子越多越可靠", K.key2],
    ["③ 用新数据检验", "没见过的数据也要判断得准", K.key3],
  ];
  return (
    <Show from={K.key1 - 4} to={K.keysOut}>
      <Chip x={960} y={120} cx tone="plain" size={40}>
        机器学习的关键
      </Chip>
      {items.map(([t, s, at], i) => (
        <Show key={i} from={at}>
          <Card x={260 + i * 480} y={260} w={440} h={340}>
            <Txt x={36} y={50} size={46} weight={700} color={T.accent}>
              {t}
            </Txt>
            <Txt x={36} y={150} size={36} color={T.ink2} width={380}>
              {s}
            </Txt>
          </Card>
        </Show>
      ))}
    </Show>
  );
};

export const ClassifyP3: React.FC = () => (
  <VideoFrame
    style="teen"
    tl={TL}
    title={{ img: "classify-p3.webp", title: "机器怎么学会分类", sub: "初中 · 特征与 k 近邻", until: K.titleUntil, focus: [0.5, 0.45] }}
    moods={[{ from: K.summary, mood: "cheer" }]}
  >
    <ScaleHook />
    <Flow />
    <Plot />
    <Keys />
    <Summary
      from={K.summary}
      lineStarts={K.sumLines}
      lines={[
        <>机器学习：</>,
        <>
          从<Em>带答案的数据</Em>里找出规律，
        </>,
        <>再用规律判断新的东西。</>,
      ]}
    />
  </VideoFrame>
);
