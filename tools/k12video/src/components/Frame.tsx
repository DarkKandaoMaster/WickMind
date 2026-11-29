// 一条微视频的外框：背景 → 片头（场景插画 + 标题 + 大号小灯）→ 正文（children）→ 小灯讲解员 → 旁白与中文字幕 → 结尾淡出。
// 正文里的画面元素一律挂在时间线 p(旁白, 分句) 上；正文区 y < SAFE_BOTTOM，左下角 (0～260, 760～1080) 留给小灯。
import React from "react";
import { Audio } from "@remotion/media";
import { AbsoluteFill, Img, Sequence, getInputProps, staticFile, useCurrentFrame } from "remotion";
import { EASE_IN, EASE_OUT, mix, progress } from "../base/anim";
import type { Timeline } from "../base/timeline";
import { FONT, ThemeProvider, hexA, useTheme, type StyleName } from "../base/theme";
import { Backdrop } from "./Kit";
import { Lamp, talkAt, type LampMood } from "./Lamp";

// ───────────────────────── 字幕 ─────────────────────────
const Subtitle: React.FC<{ cues: { text: string; t: number }[]; speechFrames: number; tail: number }> = ({ cues, speechFrames, tail }) => {
  const f = useCurrentFrame();
  const t = useTheme();
  const kid = t.name === "kid";
  const end = speechFrames + tail;
  if (f < 0 || f >= end || cues.length === 0) return null;
  let idx = 0;
  cues.forEach((c, i) => {
    if (f >= Math.round(c.t * 30) - 2) idx = i;
  });
  const start = Math.max(0, Math.round(cues[idx].t * 30) - 2);
  const first = idx === 0;
  const last = idx === cues.length - 1;
  const a = Math.min(first ? progress(f, start, 4) : 1, last ? 1 - progress(f, end - 6, 6) : 1);
  const textA = first ? 1 : progress(f, start, 3);
  return (
    <div style={{ position: "absolute", left: 250, right: 250, bottom: 34, display: "flex", justifyContent: "center", opacity: a }}>
      <div
        style={{
          padding: kid ? "6px 30px 9px" : "6px 28px 9px",
          borderRadius: kid ? 26 : 16,
          background: kid ? "rgba(255, 255, 255, 0.96)" : "rgba(8, 16, 24, 0.84)",
          border: kid ? "4px solid #F1E6CC" : "1.5px solid rgba(255, 255, 255, 0.16)",
          boxShadow: kid ? "0 5px 0 #E3D7BB" : "0 10px 30px rgba(0,0,0,0.35)",
          fontFamily: FONT.sans,
          fontSize: 46,
          fontWeight: kid ? 800 : 500,
          lineHeight: 1.3,
          letterSpacing: "0.02em",
          color: kid ? "#2B2340" : "#F4F8FB",
          whiteSpace: "nowrap",
          fontVariantNumeric: "tabular-nums",
        }}
      >
        <span style={{ opacity: textA }}>{cues[idx].text}</span>
      </div>
    </div>
  );
};

const NarrationTrack: React.FC<{ tl: Timeline }> = ({ tl }) => (
  <>
    {tl.order.map((id) => {
      const c = tl.clips[id];
      return (
        <Sequence key={id} from={tl.at[id]} durationInFrames={c.frames + 12} name={`旁白 ${id}`}>
          <Audio src={staticFile(c.src)} />
          <Subtitle cues={c.subs} speechFrames={Math.ceil(c.end * 30)} tail={8} />
        </Sequence>
      );
    })}
  </>
);

// ───────────────────────── 片头 ─────────────────────────
export type TitleSpec = {
  /** public/img/ 下的场景插画（scripts/sync_assets.py 从课程包复制） */
  img: string;
  title: string;
  sub: string; // 例："小学高年级 · 排序算法"
  /** 片头结束帧（这一帧完全退干净） */
  until: number;
  /** 插画的推近焦点（0～1） */
  focus?: [number, number];
};

const TitleCard: React.FC<{ spec: TitleSpec }> = ({ spec }) => {
  const f = useCurrentFrame();
  const t = useTheme();
  const kid = t.name === "kid";
  if (f >= spec.until) return null;
  const out = 1 - progress(f, spec.until - 14, 14, EASE_IN);
  const zoom = mix(1.0, 1.07, progress(f, 0, spec.until, (x) => x));
  const [fx, fy] = spec.focus ?? [0.5, 0.5];
  const tin = progress(f, 8, 20, EASE_OUT);
  const sin = progress(f, 22, 18, EASE_OUT);
  return (
    <AbsoluteFill style={{ opacity: out }}>
      <AbsoluteFill style={{ overflow: "hidden" }}>
        <Img
          src={staticFile(`img/${spec.img}`)}
          style={{ width: "100%", height: "100%", objectFit: "cover", transform: `scale(${zoom})`, transformOrigin: `${fx * 100}% ${fy * 100}%` }}
        />
      </AbsoluteFill>
      <AbsoluteFill
        style={{
          background: kid
            ? "radial-gradient(ellipse 60% 42% at 50% 40%, rgba(255,248,234,0.78), rgba(255,248,234,0.0) 100%)"
            : "linear-gradient(180deg, rgba(8,16,24,0.35) 0%, rgba(8,16,24,0.72) 60%, rgba(8,16,24,0.88) 100%)",
        }}
      />
      <div style={{ position: "absolute", left: 0, right: 0, top: kid ? 300 : 340, display: "flex", flexDirection: "column", alignItems: "center", fontFamily: FONT.sans }}>
        {kid ? (
          <div
            style={{
              opacity: tin,
              transform: `translateY(${mix(30, 0, tin)}px) scale(${mix(0.9, 1, tin)})`,
              background: "#FF7A6B",
              color: "#FFFFFF",
              padding: "22px 70px 28px",
              borderRadius: 30,
              fontSize: 104,
              fontWeight: 900,
              letterSpacing: "0.04em",
              boxShadow: "0 12px 0 #D65A4C, 0 26px 40px rgba(0,0,0,0.18)",
              textShadow: "0 4px 0 rgba(160, 50, 40, 0.35)",
              whiteSpace: "nowrap",
            }}
          >
            {spec.title}
          </div>
        ) : (
          <div style={{ opacity: tin, transform: `translateY(${mix(24, 0, tin)}px)`, textAlign: "center" }}>
            <div style={{ fontSize: 100, fontWeight: 700, color: "#F4F8FB", letterSpacing: "0.03em", whiteSpace: "nowrap", textShadow: "0 6px 30px rgba(0,0,0,0.5)" }}>
              {spec.title}
            </div>
            <div style={{ margin: "22px auto 0", width: mix(0, 220, tin), height: 6, borderRadius: 3, background: t.accent, boxShadow: `0 0 24px ${hexA("#FFC870", 0.7)}` }} />
          </div>
        )}
        <div
          style={{
            marginTop: kid ? 44 : 30,
            opacity: sin,
            transform: `translateY(${mix(16, 0, sin)}px)`,
            padding: "10px 34px 12px",
            borderRadius: 999,
            background: kid ? "#FFFFFF" : "rgba(255,255,255,0.08)",
            border: kid ? "4px solid #F1E6CC" : "1.5px solid rgba(255,255,255,0.22)",
            color: kid ? "#6B6480" : "#C9DAE6",
            fontSize: 38,
            fontWeight: kid ? 800 : 500,
            letterSpacing: "0.06em",
            whiteSpace: "nowrap",
          }}
        >
          {spec.sub}
        </div>
      </div>
    </AbsoluteFill>
  );
};

// ───────────────────────── 小灯讲解员 ─────────────────────────
export type LampCue = { from: number; mood: LampMood };

const LampDock: React.FC<{ tl: Timeline; titleUntil: number; moods: LampCue[] }> = ({ tl, titleUntil, moods }) => {
  const f = useCurrentFrame();
  const t = useTheme();
  const kid = t.name === "kid";
  // 片头里小灯大一点、靠左下；片头退场时缩到讲解位
  const k = progress(f, titleUntil - 16, 22);
  const size = mix(250, 190, k);
  const x = mix(70, 40, k);
  const bottom = mix(70, 22, k);
  let mood: LampMood = "idle";
  for (const m of moods) if (f >= m.from) mood = m.mood;
  const talk = talkAt(tl, f);
  const appear = progress(f, 4, 16, EASE_OUT);
  return (
    <div style={{ position: "absolute", left: x, bottom, width: size, height: size, opacity: appear, transform: `translateY(${mix(30, 0, appear)}px)` }}>
      <div
        style={{
          position: "absolute",
          left: size * 0.16,
          right: size * 0.16,
          bottom: -size * 0.02,
          height: size * 0.09,
          borderRadius: "50%",
          background: kid ? "rgba(70, 60, 30, 0.22)" : "rgba(0,0,0,0.45)",
          filter: "blur(4px)",
        }}
      />
      <Lamp size={size} talk={talk} mood={talk > 0 ? "idle" : mood} onDark={!kid} glow={kid ? 0 : 0.8} />
    </div>
  );
};

// ───────────────────────── 外框 ─────────────────────────
/** 出封面时（remotion still --props='{"poster":true}'）不画字幕 */
const POSTER = Boolean((getInputProps() as { poster?: boolean }).poster);

export const VideoFrame: React.FC<{
  style: StyleName;
  tl: Timeline;
  title: TitleSpec;
  moods?: LampCue[];
  children: React.ReactNode;
}> = ({ style, tl, title, moods = [], children }) => {
  const f = useCurrentFrame();
  const fade = 1 - progress(f, tl.total - 24, 22, EASE_IN);
  return (
    <ThemeProvider style={style}>
      <AbsoluteFill style={{ background: style === "kid" ? "#FFF8EA" : "#0E1A24", overflow: "hidden", fontFamily: FONT.sans }}>
        <AbsoluteFill style={{ opacity: fade }}>
          <Backdrop />
          {children}
          <TitleCard spec={title} />
          <LampDock tl={tl} titleUntil={title.until} moods={moods} />
        </AbsoluteFill>
        {POSTER ? null : <NarrationTrack tl={tl} />}
      </AbsoluteFill>
    </ThemeProvider>
  );
};
