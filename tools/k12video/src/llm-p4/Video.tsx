// 大模型怎样一个字一个字地说话（高中，teen 画风）：预测下一个词 → 打分 → 接龙（自回归）→ 词元 → 训练 → 注意力 → 幻觉。
// 概率、编号、注意力权重都是示意值（画面上标注），来自 check.py 的 data.generated.ts。
import React from "react";
import { useCurrentFrame } from "remotion";
import { EASE_CAMERA, EASE_OUT, mix, progress } from "../base/anim";
import { FONT, TEEN, hexA } from "../base/theme";
import { VideoFrame } from "../components/Frame";
import { Card, Chip, Em, Show, Txt } from "../components/Kit";
import { Summary } from "../components/Summary";
import { ATT, ATT_W, CANDS, POEM, PROMPT, TOKENS, TRAIN } from "./data.generated";
import { K, TL } from "./timeline";

export const TOTAL = TL.total;
const T = TEEN;

const Chat: React.FC = () => {
  const f = useCurrentFrame();
  const reply = "月亮是地球唯一的天然卫星，它本身不发光，我们看到的月光是它反射的太阳光。";
  const n = Math.max(0, Math.min(reply.length, Math.floor((f - K.chat - 10) / 2.2)));
  return (
    <Show from={K.chat} to={K.chatOut}>
      <div style={{ position: "absolute", left: 1180, top: 150, padding: "18px 30px", borderRadius: "28px 28px 6px 28px", background: hexA("#8FCBF5", 0.2), border: `1.5px solid ${hexA("#8FCBF5", 0.5)}`, fontFamily: FONT.sans, fontSize: 40, color: T.ink }}>
        讲讲月亮吧
      </div>
      <div style={{ position: "absolute", left: 320, top: 280, width: 1000, padding: "24px 34px", borderRadius: "28px 28px 28px 6px", background: "rgba(22,42,60,0.92)", border: `1.5px solid ${T.cardLine}`, fontFamily: FONT.sans, fontSize: 42, lineHeight: 1.6, color: T.ink, minHeight: 160 }}>
        {reply.slice(0, n)}
        <span style={{ display: "inline-block", width: 18, height: 40, marginLeft: 4, verticalAlign: "middle", background: T.accent, opacity: Math.floor(f / 8) % 2 ? 1 : 0.2 }} />
      </div>
      <Show from={K.core} rise={8}>
        <Card x={420} y={620} w={1080} h={170} tone="accent">
          <Txt cx={510} y={44} size={50} weight={700} width={1020}>
            根据前面的内容，<Em>预测下一个词</Em>
          </Txt>
        </Card>
      </Show>
    </Show>
  );
};

const CH = 120; // 生成区一个字格宽
const Gen: React.FC = () => {
  const f = useCurrentFrame();
  // 句子里已经有几个字：先是"床前明月"，"接到后面"时加"光"，之后 s5 每 k 帧加一个
  const extra = POEM.length - PROMPT.length - 1;
  const step = Math.max(6, Math.floor((K.rollEnd - K.roll) / extra));
  let shown = PROMPT.length;
  if (f >= K.append) shown += 1;
  if (f >= K.roll) shown = Math.min(POEM.length, PROMPT.length + 1 + Math.floor((f - K.roll) / step) + 1);
  const x0 = 960 - (POEM.length * CH) / 2;
  const barsOn = f >= K.bars && f < K.loop - 2;
  const fly = progress(f, K.append, 18, EASE_CAMERA);
  return (
    <Show from={K.input - 4} to={K.genOut}>
      <div style={{ position: "absolute", left: 320, top: 70, fontFamily: FONT.sans, fontSize: 32, color: T.ink2 }}>输入</div>
      {Array.from(POEM).map((ch, i) => {
        if (i >= shown) return null;
        const isNew = i >= PROMPT.length;
        const born = i === PROMPT.length ? K.append : i > PROMPT.length ? K.roll + (i - PROMPT.length - 1) * step : K.input;
        const q = progress(f, born, 10, EASE_OUT);
        return (
          <div
            key={i}
            style={{
              position: "absolute",
              left: x0 + i * CH,
              top: 120,
              width: CH - 12,
              height: CH - 12,
              borderRadius: 18,
              background: isNew ? hexA("#FFC870", 0.16) : "rgba(22,42,60,0.92)",
              border: `2px solid ${isNew ? T.accent : T.cardLine}`,
              display: "grid",
              placeItems: "center",
              fontFamily: FONT.sans,
              fontSize: 64,
              fontWeight: 700,
              color: isNew ? T.accent : T.ink,
              opacity: i === PROMPT.length && f < K.roll ? fly : q,
              transform: i === PROMPT.length && f < K.roll ? `translateY(${mix(320, 0, fly)}px)` : `scale(${mix(0.6, 1, q)})`,
            }}
          >
            {ch}
          </div>
        );
      })}
      {/* 候选字打分 */}
      {barsOn ? (
        <div style={{ position: "absolute", left: 520, top: 330, width: 900 }}>
          <div style={{ fontFamily: FONT.sans, fontSize: 34, color: T.ink2, marginBottom: 16 }}>下一个字的可能性（示意）</div>
          {CANDS.map(([c, pr], i) => {
            const q = progress(f, K.bars + i * 5, 18, EASE_OUT);
            const best = i === 0 && f >= K.top;
            const gone = i === 0 && f >= K.append;
            return (
              <div key={c} style={{ display: "flex", alignItems: "center", gap: 20, height: 70, fontFamily: FONT.sans, opacity: gone ? 0.35 : 1 }}>
                <span style={{ width: 60, fontSize: 48, fontWeight: 700, color: best ? T.accent : T.ink }}>{c}</span>
                <div style={{ width: 620 * pr * q, height: 40, borderRadius: 10, background: best ? T.accent : hexA("#8FCBF5", f >= K.low && i > 0 ? 0.35 : 0.7) }} />
                <span style={{ fontSize: 34, color: best ? T.accent : T.ink2 }}>{Math.round(pr * 100 * q)}%</span>
              </div>
            );
          })}
        </div>
      ) : null}
      <Show from={K.loop} to={K.roll} rise={6}>
        <Card x={480} y={330} w={960} h={330}>
          <Txt cx={450} y={40} size={44} weight={700} width={900}>
            整句 → 当作<Em tone="blue">新的输入</Em>
          </Txt>
          <Txt cx={450} y={130} size={40} color={T.ink2} width={900} opacity={progress(f, K.next, 10)}>
            再预测下一个字……
          </Txt>
          <svg width={960} height={330} style={{ position: "absolute", left: 0, top: 0 }}>
            <path d="M780 250 C 900 250 900 90 780 60" stroke={T.accent} strokeWidth={5} fill="none" strokeDasharray="10 8" />
            <polygon points="780,60 800,48 800,72" fill={T.accent} />
          </svg>
        </Card>
      </Show>
      <Show from={K.roll} rise={6}>
        <Txt cx={960} y={330} size={40} color={T.ink2}>
          一轮预测一个字，接到后面，再预测下一个
        </Txt>
      </Show>
      <Show from={K.name} rise={8}>
        <Chip x={960} y={460} cx tone="accent" size={52}>
          自回归生成
        </Chip>
      </Show>
    </Show>
  );
};

const Tokens: React.FC = () => {
  const f = useCurrentFrame();
  const cut = progress(f, K.cut, 20, EASE_OUT);
  const text = TOKENS.map(([t]) => t).join("");
  return (
    <Show from={K.tok} to={K.tokOut}>
      <Txt cx={960} y={130} size={40} color={T.ink2}>
        模型读到的不是"字"，而是<Em>词元</Em>
      </Txt>
      <Txt cx={960} y={240} size={80} weight={700} opacity={1 - cut}>
        {text}
      </Txt>
      {TOKENS.map(([t, id], i) => {
        const x = 960 + (i - 1.5) * 300;
        const idq = progress(f, K.ids + i * 6, 12, EASE_OUT);
        return (
          <React.Fragment key={t}>
            <div
              style={{
                position: "absolute",
                left: x - 120,
                top: 240,
                width: 240,
                height: 120,
                borderRadius: 20,
                background: hexA("#FFC870", 0.14),
                border: `2px solid ${T.accent}`,
                display: "grid",
                placeItems: "center",
                fontFamily: FONT.sans,
                fontSize: 64,
                fontWeight: 700,
                color: T.ink,
                opacity: cut,
                transform: `translateY(${mix(-10, 0, cut)}px)`,
              }}
            >
              {t}
            </div>
            <div style={{ position: "absolute", left: x - 2, top: 380, width: 4, height: 70 * idq, background: hexA("#8FCBF5", 0.6) }} />
            <div style={{ position: "absolute", left: x - 120, width: 240, top: 470, textAlign: "center", fontFamily: FONT.sans, fontSize: 52, fontWeight: 700, color: T.blue, opacity: idq }}>
              {id}
            </div>
          </React.Fragment>
        );
      })}
      <Show from={K.ids + 30} rise={6}>
        <Txt cx={960} y={580} size={32} color={T.ink2}>
          （编号为示意；模型内部再把它变成一长串数字来计算）
        </Txt>
      </Show>
    </Show>
  );
};

const Training: React.FC = () => {
  const f = useCurrentFrame();
  const [ctx, right, wrong] = TRAIN;
  const showWrong = f >= K.guess && f < K.right;
  const showRight = f >= K.right;
  return (
    <Show from={K.train} to={K.trainOut}>
      <Chip x={960} y={70} cx tone="plain" size={40}>
        训练：海量文本 · 根据前文猜下一个词
      </Chip>
      <div style={{ position: "absolute", left: 0, right: 0, top: 240, textAlign: "center", fontFamily: FONT.sans, fontSize: 76, fontWeight: 700, color: T.ink, opacity: progress(f, K.text, 12) }}>
        {ctx}
        <span
          style={{
            display: "inline-block",
            minWidth: 100,
            marginLeft: 10,
            padding: "0 14px",
            borderRadius: 16,
            border: `3px dashed ${showRight ? T.green : showWrong ? T.red : T.accent}`,
            color: showRight ? T.green : T.red,
          }}
        >
          {showRight ? right : showWrong ? wrong : "？"}
        </span>
      </div>
      <Show from={K.wrong} to={K.right} rise={6}>
        <Txt cx={960} y={420} size={46} weight={700} color={T.red}>
          猜成"{wrong}" ✗ → 调整参数
        </Txt>
      </Show>
      <Show from={K.right} rise={6}>
        <Txt cx={960} y={420} size={46} weight={700} color={T.green}>
          练得足够多 → 猜对"{right}" ✓
        </Txt>
      </Show>
      <Show from={K.rule} rise={6}>
        <Chip x={960} y={560} cx tone="accent" size={44}>
          掌握了语言的规律
        </Chip>
      </Show>
    </Show>
  );
};

const Attention: React.FC = () => {
  const f = useCurrentFrame();
  const n = ATT.length;
  const xs = ATT.map((_, i) => 960 + (i - (n - 1) / 2) * 190);
  const lines = progress(f, K.attLines, 30, EASE_OUT);
  const top = f >= K.attTop;
  return (
    <Show from={K.att} to={K.attOut}>
      <Chip x={960} y={70} cx tone="plain" size={40}>
        注意力：回头看前面的每一个词
      </Chip>
      <svg width={1920} height={1080} style={{ position: "absolute", inset: 0 }}>
        {ATT_W.map((w, i) => {
          const x1 = xs[n - 1];
          const x2 = xs[i];
          const h = 120 + (n - 1 - i) * 30;
          return (
            <path
              key={i}
              d={`M${x1} 430 C ${x1} ${430 - h}, ${x2} ${430 - h}, ${x2} 430`}
              stroke={i === 0 && top ? T.accent : T.blue}
              strokeWidth={2 + w * 30}
              fill="none"
              opacity={lines * (0.25 + w * 1.3)}
              pathLength={1}
              strokeDasharray={1}
              strokeDashoffset={1 - lines}
            />
          );
        })}
      </svg>
      {ATT.map((t, i) => (
        <div
          key={i}
          style={{
            position: "absolute",
            left: xs[i] - 80,
            top: 440,
            width: 160,
            height: 96,
            borderRadius: 18,
            background: i === n - 1 ? hexA("#FFC870", 0.16) : i === 0 && top ? hexA("#FFC870", 0.2) : "rgba(22,42,60,0.92)",
            border: `2px solid ${i === n - 1 || (i === 0 && top) ? T.accent : T.cardLine}`,
            display: "grid",
            placeItems: "center",
            fontFamily: FONT.sans,
            fontSize: 50,
            fontWeight: 700,
            color: T.ink,
          }}
        >
          {t}
        </div>
      ))}
      <Show from={K.attTop} rise={6}>
        <Txt cx={960} y={600} size={42} color={T.ink2}>
          "它"指的是谁？线越粗 = 越相关 → <Em>小猫</Em>
        </Txt>
        <Txt cx={960} y={670} size={30} color={T.ink2}>
          （权重为示意）
        </Txt>
      </Show>
    </Show>
  );
};

const Hallucination: React.FC = () => {
  const f = useCurrentFrame();
  return (
    <Show from={K.hal} to={K.halOut}>
      <Card x={300} y={180} w={620} h={360} tone="green">
        <Txt x={36} y={36} size={46} weight={700} color={T.green}>
          它追求：说得通顺
        </Txt>
        <Txt x={36} y={130} size={36} color={T.ink2} width={560}>
          挑"最像人话"的下一个词
        </Txt>
      </Card>
      <Show from={K.hal2}>
        <Card x={1000} y={180} w={620} h={360} tone="red">
          <Txt x={36} y={36} size={46} weight={700} color={T.red}>
            不保证：说得对
          </Txt>
          <Txt x={36} y={130} size={36} color={T.ink2} width={560} opacity={progress(f, K.hal3, 10)}>
            一本正经地编造 = <Em tone="red">幻觉</Em>
          </Txt>
        </Card>
      </Show>
      <Show from={K.check} rise={8}>
        <Chip x={960} y={640} cx tone="accent" size={46}>
          ⚠ 重要信息要查证：数字、日期、人名、出处
        </Chip>
      </Show>
    </Show>
  );
};

export const LlmP4: React.FC = () => (
  <VideoFrame
    style="teen"
    tl={TL}
    title={{ img: "llm-p4.webp", title: "大模型怎样说话", sub: "高中 · 一个词元接一个词元", until: K.titleUntil, focus: [0.5, 0.6] }}
    moods={[{ from: K.summary, mood: "cheer" }]}
  >
    <Chat />
    <Gen />
    <Tokens />
    <Training />
    <Attention />
    <Hallucination />
    <Summary
      from={K.summary}
      lineStarts={K.sumLines}
      lines={[
        <>
          大模型：不停地<Em>预测下一个词元</Em>，
        </>,
        <>一个接一个，</>,
        <>生成整段回答。</>,
      ]}
    />
  </VideoFrame>
);
