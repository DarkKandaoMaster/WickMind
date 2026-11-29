// 什么是人工智能（小学低年级，kid 画风）：音箱听懂"放一首儿歌" → 定义 → 听 / 看 / 判断三张卡 → 看过很多例子才认得出 → 提醒 → 总结。
import React from "react";
import { useCurrentFrame } from "remotion";
import { EASE_CAMERA, EASE_OUT, mix, progress } from "../base/anim";
import { FONT } from "../base/theme";
import { VideoFrame } from "../components/Frame";
import { Card, Chip, Em, Show, Txt } from "../components/Kit";
import { Summary } from "../components/Summary";
import { K, TL } from "./timeline";

export const TOTAL = TL.total;

const EMO: React.CSSProperties = { fontFamily: '"Apple Color Emoji", "Segoe UI Emoji", sans-serif', lineHeight: 1 };

/** 智能音箱：圆柱 + 顶部光环（talking 时光环亮） */
const Speaker: React.FC<{ x: number; y: number; s?: number; glow?: number }> = ({ x, y, s = 1, glow = 0 }) => (
  <svg width={220 * s} height={300 * s} viewBox="0 0 220 300" style={{ position: "absolute", left: x, top: y, overflow: "visible" }}>
    <ellipse cx={110} cy={290} rx={96} ry={12} fill="rgba(60,40,20,0.15)" />
    <rect x={20} y={40} width={180} height={240} rx={40} fill="#3B4760" />
    <rect x={20} y={40} width={180} height={240} rx={40} fill="url(#spk)" />
    <defs>
      <linearGradient id="spk" x1="0" x2="1">
        <stop offset="0" stopColor="#FFFFFF" stopOpacity={0.12} />
        <stop offset="0.5" stopColor="#FFFFFF" stopOpacity={0} />
      </linearGradient>
    </defs>
    {Array.from({ length: 5 }, (_, r) =>
      Array.from({ length: 6 }, (_, c) => <circle key={`${r}-${c}`} cx={50 + c * 24} cy={120 + r * 28} r={5} fill="#556283" />),
    )}
    <ellipse cx={110} cy={44} rx={90} ry={22} fill="#4A5675" />
    <ellipse cx={110} cy={44} rx={70} ry={14} fill="none" stroke="#4FB3FF" strokeWidth={8} opacity={0.35 + glow * 0.65} />
    {glow > 0 ? <ellipse cx={110} cy={44} rx={80} ry={20} fill="none" stroke="#9FD6FF" strokeWidth={4} opacity={glow * 0.6} /> : null}
  </svg>
);

const Intro: React.FC = () => {
  const f = useCurrentFrame();
  const notes = f >= K.music ? f - K.music : -1;
  const aiP = progress(f, K.ai, 14, EASE_OUT);
  return (
    <Show from={K.speaker} to={K.introOut}>
      <Speaker x={784} y={290} s={1.6} glow={f >= K.music && f < K.why ? 0.6 + 0.4 * Math.sin(f / 4) : aiP} />
      <Show from={K.ask} rise={10}>
        <div
          style={{
            position: "absolute",
            left: 230,
            top: 250,
            padding: "24px 40px",
            borderRadius: 40,
            background: "#FFFFFF",
            border: "5px solid #F1E6CC",
            boxShadow: "0 7px 0 #E3D7BB",
            fontFamily: FONT.sans,
            fontSize: 56,
            fontWeight: 900,
            color: "#2B2340",
          }}
        >
          “放一首儿歌～”
          <div style={{ position: "absolute", right: 60, bottom: -34, width: 0, height: 0, borderLeft: "26px solid transparent", borderRight: "8px solid transparent", borderTop: "34px solid #FFFFFF" }} />
        </div>
      </Show>
      {notes >= 0 && f < K.why + 20
        ? [0, 1, 2, 3, 4].map((i) => {
            const t = notes - i * 8;
            if (t < 0) return null;
            const y = 360 - t * 3.2;
            const x = 1170 + i * 56 + Math.sin((t + i * 20) / 9) * 26;
            return (
              <div key={i} style={{ position: "absolute", left: x, top: y, fontSize: 70, color: ["#FF7A6B", "#4FB3FF", "#5CC46B", "#B36BFF", "#E9A100"][i], fontWeight: 900, opacity: Math.max(0, 1 - t / 70) }}>
                {i % 2 ? "♫" : "♪"}
              </div>
            );
          })
        : null}
      <Show from={K.why} to={K.ai} rise={6} outDur={6}>
        <div style={{ position: "absolute", left: 1170, top: 200, fontSize: 170, fontWeight: 900, color: "#FF7A6B", fontFamily: FONT.sans }}>?</div>
      </Show>
      {f >= K.ai ? (
        <div style={{ opacity: aiP, transform: `scale(${mix(0.6, 1, aiP)})`, transformOrigin: "1180px 360px", position: "absolute", inset: 0 }}>
          <Chip x={1180} y={330} tone="accent" size={64}>
            ✨ 人工智能
          </Chip>
        </div>
      ) : null}
    </Show>
  );
};

const Definition: React.FC = () => {
  const f = useCurrentFrame();
  return (
    <Show from={K.def} to={K.defOut}>
      <Card x={310} y={170} w={1300} h={520} tone="accent">
        <div style={{ ...EMO, position: "absolute", left: 0, right: 0, top: 50, textAlign: "center", fontSize: 130 }}>🤖 💡</div>
        <Txt cx={622} y={220} size={88} weight={900} width={1244} color="#D65A4C">
          人工智能
        </Txt>
        <Txt cx={622} y={340} size={56} width={1244} opacity={progress(f, K.defLine, 12)}>
          让机器学会做 <Em>原本要人动脑筋</Em> 才能做的事
        </Txt>
      </Card>
    </Show>
  );
};

/** 三张卡：听 / 看 / 判断 */
const SkillCard: React.FC<{ x: number; from: number; say: number; title: string; emoji: string; tone: "blue" | "green" | "accent"; children: React.ReactNode }> = ({
  x,
  from,
  say,
  title,
  emoji,
  tone,
  children,
}) => {
  const f = useCurrentFrame();
  if (f < from) return null;
  const p = progress(f, from, 16, EASE_OUT);
  const hit = progress(f, say, 10, EASE_OUT);
  return (
    <Card x={x} y={150} w={430} h={590} pad={0} tone={tone} opacity={p} dy={mix(40, 0, p)} scale={1 + 0.04 * hit * (1 - progress(f, say + 10, 12))}>
      <div style={{ position: "absolute", left: 0, right: 0, top: 26, textAlign: "center", fontSize: 60, fontWeight: 900 }}>
        <span style={EMO}>{emoji}</span> 机器在<span style={{ color: { blue: "#1F84D6", green: "#3A9A49", accent: "#A45F00" }[tone] }}>{title}</span>
      </div>
      <div style={{ position: "absolute", left: 20, right: 20, top: 120, bottom: 20 }}>{children}</div>
    </Card>
  );
};

const Skills: React.FC = () => {
  const f = useCurrentFrame();
  // 扫地机器人：先往右走到桌腿前，"拐个弯"时转向往下
  const go = progress(f, K.c3 + 10, 50, (x) => x);
  const turn = progress(f, K.c3turn, 40, EASE_CAMERA);
  const rx = mix(60, 180, go);
  const ry = mix(140, 330, turn);
  const box = progress(f, K.c2hit, 12, EASE_OUT);
  return (
    <Show from={K.c1} to={K.cardsOut}>
      <SkillCard x={300} from={K.c1} say={K.c1hit} title="听" emoji="👂" tone="blue">
        <Speaker x={95} y={150} s={0.9} glow={0.5 + 0.5 * Math.sin(f / 5)} />
        <div style={{ position: "absolute", left: 30, top: 40, padding: "12px 24px", borderRadius: 26, background: "#FFFFFF", border: "4px solid #DDF0FF", fontSize: 40, fontWeight: 800 }}>
          “放一首儿歌”
        </div>
      </SkillCard>
      <SkillCard x={745} from={K.c2} say={K.c2say} title="看" emoji="👀" tone="green">
        <div style={{ position: "absolute", left: 70, top: 20, width: 250, height: 400, borderRadius: 36, background: "#2B2340", padding: 14, boxSizing: "border-box" }}>
          <div style={{ width: "100%", height: "100%", borderRadius: 24, background: "#FFF1D6", position: "relative", overflow: "hidden" }}>
            <div style={{ ...EMO, position: "absolute", left: 0, right: 0, top: 120, textAlign: "center", fontSize: 140 }}>🐱</div>
            <div
              style={{
                position: "absolute",
                left: 30,
                top: 100,
                width: 162,
                height: 175,
                border: "6px solid #5CC46B",
                borderRadius: 14,
                opacity: box,
                transform: `scale(${mix(1.3, 1, box)})`,
              }}
            />
            <div style={{ position: "absolute", left: 30, top: 58, padding: "2px 14px", borderRadius: 10, background: "#5CC46B", color: "#FFFFFF", fontSize: 32, fontWeight: 900, opacity: box }}>
              小猫
            </div>
          </div>
        </div>
      </SkillCard>
      <SkillCard x={1190} from={K.c3} say={K.c3say} title="判断" emoji="🤔" tone="accent">
        <svg width={390} height={440} style={{ position: "absolute", left: 0, top: 0 }}>
          <rect x={10} y={10} width={370} height={420} rx={24} fill="#FFF1D6" />
          {/* 桌腿 */}
          <rect x={250} y={110} width={56} height={56} rx={10} fill="#8A5A2B" />
          <text x={278} y={96} textAnchor="middle" fontSize={30} fontWeight={800} fill="#5E3A17" fontFamily={FONT.sans}>
            桌腿
          </text>
          {/* 走过的路 */}
          <path d={`M60 140 L${rx} 140 ${turn > 0 ? `L180 ${ry}` : ""}`} stroke="#E9A100" strokeWidth={6} strokeDasharray="4 12" strokeLinecap="round" fill="none" />
          <g transform={`translate(${rx} ${ry}) rotate(${turn * 90})`}>
            <circle r={46} fill="#FFFFFF" stroke="#3B4760" strokeWidth={6} />
            <circle r={20} fill="#3B4760" />
            <circle cx={30} r={7} fill="#4FB3FF" />
          </g>
          {f >= K.c3turn && f < K.c3turn + 30 ? (
            <text x={230} y={230} fontSize={50} fontWeight={900} fill="#D65A4C" fontFamily={FONT.sans}>
              !
            </text>
          ) : null}
        </svg>
      </SkillCard>
    </Show>
  );
};

const DOGS = ["🐶", "🐕", "🐩", "🦮", "🐶", "🐕", "🐩", "🐶", "🐕", "🦮", "🐶", "🐩", "🐕", "🐶", "🦮", "🐕", "🐩", "🐶"];

const Examples: React.FC = () => {
  const f = useCurrentFrame();
  const known = progress(f, K.known, 12, EASE_OUT);
  return (
    <Show from={K.examples} to={K.dogOut}>
      {DOGS.map((d, i) => {
        const col = i % 6;
        const row = Math.floor(i / 6);
        const p = progress(f, K.examples + i * 3, 12, EASE_OUT);
        const shrink = progress(f, K.newPic - 6, 20, EASE_CAMERA);
        const x = mix(300 + col * 175, 250 + col * 105, shrink);
        const y = mix(170 + row * 175, 230 + row * 105, shrink);
        const s = mix(150, 90, shrink);
        return (
          <div
            key={i}
            style={{
              position: "absolute",
              left: x,
              top: y,
              width: s,
              height: s,
              borderRadius: 22,
              background: "#FFFFFF",
              border: "4px solid #F1E6CC",
              boxShadow: "0 5px 0 #E3D7BB",
              display: "grid",
              placeItems: "center",
              opacity: p,
              transform: `scale(${mix(0.5, 1, p)}) rotate(${((i * 37) % 9) - 4}deg)`,
            }}
          >
            <span style={{ ...EMO, fontSize: s * 0.62 }}>{d}</span>
          </div>
        );
      })}
      <Show from={K.many} to={K.newPic - 4}>
        <Chip x={1440} y={340} tone="accent" size={48}>
          很多很多例子
        </Chip>
      </Show>
      <Show from={K.newPic} rise={20}>
        <Card x={1120} y={200} w={520} h={520} pad={0} tone={f >= K.known ? "green" : "plain"}>
          <div style={{ ...EMO, position: "absolute", left: 0, right: 0, top: 90, textAlign: "center", fontSize: 230 }}>🐕‍🦺</div>
          <div
            style={{
              position: "absolute",
              left: 0,
              right: 0,
              top: 380,
              textAlign: "center",
              fontSize: 64,
              fontWeight: 900,
              color: f >= K.known ? "#3A9A49" : "#B3AABF",
              transform: `scale(${mix(1, 1.12, known * (1 - progress(f, K.known + 10, 10)))})`,
            }}
          >
            {f >= K.known ? "这是小狗！✓" : "这是……？"}
          </div>
        </Card>
      </Show>
    </Show>
  );
};

const Note: React.FC = () => (
  <Show from={K.note1} to={K.noteOut}>
    <Card x={300} y={220} w={620} h={420} tone="red" pad={0}>
      <div style={{ ...EMO, position: "absolute", left: 0, right: 0, top: 50, textAlign: "center", fontSize: 120 }}>🙅</div>
      <Txt cx={286} y={220} size={52} weight={900} width={572}>
        不是真的
      </Txt>
      <Txt cx={286} y={296} size={52} weight={900} width={572}>
        像人一样“懂”
      </Txt>
    </Card>
    <Show from={K.note2}>
      <Card x={1000} y={220} w={620} h={420} tone="green" pad={0}>
        <div style={{ ...EMO, position: "absolute", left: 0, right: 0, top: 50, textAlign: "center", fontSize: 120 }}>🔍</div>
        <Txt cx={286} y={220} size={52} weight={900} width={572}>
          从很多例子里
        </Txt>
        <Txt cx={286} y={296} size={52} weight={900} width={572}>
          找到了<Em tone="green">规律</Em>
        </Txt>
      </Card>
    </Show>
  </Show>
);

export const WhatIsAiP1: React.FC = () => (
  <VideoFrame
    style="kid"
    tl={TL}
    title={{ img: "what-is-ai-p1.webp", title: "什么是人工智能", sub: "小学低年级 · 会动脑筋的机器", until: K.titleUntil, focus: [0.4, 0.6] }}
    moods={[
      { from: K.known, mood: "cheer" },
      { from: K.dogOut, mood: "idle" },
      { from: K.summary, mood: "cheer" },
    ]}
  >
    <Intro />
    <Definition />
    <Skills />
    <Examples />
    <Note />
    <Summary
      from={K.summary}
      lineStarts={K.sumLines}
      lines={[
        <>人工智能：让机器学会</>,
        <>
          <Em tone="blue">听</Em> · <Em tone="green">看</Em> · <Em>判断</Em>
        </>,
        <>这些要动脑筋的事。</>,
      ]}
    />
  </VideoFrame>
);
