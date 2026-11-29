// 共用画面件（kid / teen 两种画风同一套接口，颜色从 useTheme() 取）：
//   Backdrop 背景、Show 按帧区间显隐、Card 卡片、Txt 文字、Chip 小标签、Pill 强调块、Arrow 箭头、Confetti 彩纸
import React from "react";
import { AbsoluteFill, useCurrentFrame } from "remotion";
import { EASE_IN, EASE_OUT, mix, progress } from "../base/anim";
import { FONT, hexA, useTheme } from "../base/theme";

// ───────────────────────── 背景 ─────────────────────────
/** kid：天空渐变 + 两朵慢飘的云 + 底部草坡；teen：深色径向渐变 + 淡点阵 + 两团暖 / 冷光晕 */
export const Backdrop: React.FC = () => {
  const t = useTheme();
  const f = useCurrentFrame();
  if (t.name === "kid") {
    const cx = (f * 0.35) % 2400;
    return (
      <AbsoluteFill style={{ background: `linear-gradient(180deg, ${t.bg2} 0%, #EAF6FF 38%, ${t.bg} 72%)` }}>
        <svg width={1920} height={1080} style={{ position: "absolute", inset: 0 }}>
          {[
            [260 + cx, 120, 1],
            [1300 + cx * 0.7, 80, 0.8],
          ].map(([x, y, s], i) => (
            <g key={i} transform={`translate(${(((x as number) + 300) % 2400) - 300} ${y}) scale(${s})`} opacity={0.9}>
              <ellipse cx={0} cy={30} rx={90} ry={34} fill="#FFFFFF" />
              <ellipse cx={-50} cy={36} rx={52} ry={26} fill="#FFFFFF" />
              <ellipse cx={46} cy={20} rx={58} ry={40} fill="#FFFFFF" />
            </g>
          ))}
          <path d="M0 1000 C 300 950 600 975 960 985 C 1320 995 1600 955 1920 975 L1920 1080 L0 1080 Z" fill="#BFE7B5" />
          <path d="M0 1040 C 420 1005 900 1030 1300 1028 C 1600 1026 1780 1012 1920 1020 L1920 1080 L0 1080 Z" fill="#9FD993" />
        </svg>
      </AbsoluteFill>
    );
  }
  const drift = Math.sin(f / 90) * 30;
  return (
    <AbsoluteFill
      style={{
        background: `radial-gradient(ellipse 70% 60% at ${20 + drift / 10}% 0%, ${hexA("#2C5A7E", 0.55)}, transparent 60%),
          radial-gradient(ellipse 55% 50% at 92% 100%, ${hexA("#D9962B", 0.16)}, transparent 70%),
          linear-gradient(160deg, ${t.bg2} 0%, ${t.bg} 55%, #0A141C 100%)`,
      }}
    >
      <AbsoluteFill
        style={{
          backgroundImage: `radial-gradient(${hexA("#FFFFFF", 0.07)} 1.4px, transparent 1.6px)`,
          backgroundSize: "36px 36px",
          backgroundPosition: `${drift * 0.2}px 0px`,
        }}
      />
    </AbsoluteFill>
  );
};

// ───────────────────────── 显隐 ─────────────────────────
/** [from, to) 之间挂载；入场 inDur 帧淡入 + 上浮，离场在 to 时恰好退干净。render 拿到 0～1 的入场进度 */
export const Show: React.FC<{
  from: number;
  to?: number;
  inDur?: number;
  outDur?: number;
  rise?: number;
  children: React.ReactNode | ((p: number) => React.ReactNode);
  style?: React.CSSProperties;
}> = ({ from, to = 1e9, inDur = 14, outDur = 10, rise = 18, children, style }) => {
  const f = useCurrentFrame();
  if (f < from || f >= to) return null;
  const pin = progress(f, from, inDur, EASE_OUT);
  const pout = to >= 1e8 ? 1 : 1 - progress(f, to - outDur, outDur, EASE_IN);
  return (
    <AbsoluteFill style={{ opacity: Math.min(pin, pout), transform: `translateY(${mix(rise, 0, pin)}px)`, ...style }}>
      {typeof children === "function" ? children(pin) : children}
    </AbsoluteFill>
  );
};

// ───────────────────────── 卡片 / 文字 ─────────────────────────
export const Card: React.FC<{
  x: number;
  y: number;
  w: number;
  h?: number;
  opacity?: number;
  scale?: number;
  dy?: number;
  pad?: number;
  tone?: "plain" | "accent" | "blue" | "green" | "red";
  children?: React.ReactNode;
  style?: React.CSSProperties;
}> = ({ x, y, w, h, opacity = 1, scale = 1, dy = 0, pad = 28, tone = "plain", children, style }) => {
  const t = useTheme();
  const kid = t.name === "kid";
  const edge = { plain: t.cardLine, accent: t.accent, blue: t.blue, green: t.green, red: t.red }[tone];
  const fill =
    tone === "plain" || !kid
      ? t.card
      : { accent: t.accentSoft, blue: t.blueSoft, green: t.greenSoft, red: t.redSoft, plain: t.card }[tone];
  return (
    <div
      style={{
        position: "absolute",
        left: x,
        top: y + dy,
        width: w,
        height: h,
        padding: pad,
        boxSizing: "border-box",
        borderRadius: t.radius,
        background: fill,
        border: kid ? `5px solid ${edge}` : `1.5px solid ${tone === "plain" ? t.cardLine : edge}`,
        boxShadow: kid ? `0 8px 0 ${t.cardShadow}, 0 18px 30px rgba(80, 60, 20, 0.10)` : `0 20px 50px ${t.cardShadow}`,
        backdropFilter: kid ? undefined : "blur(14px)",
        opacity,
        transform: scale !== 1 ? `scale(${scale})` : undefined,
        transformOrigin: "center",
        color: t.ink,
        fontFamily: FONT.sans,
        ...style,
      }}
    >
      {children}
    </div>
  );
};

/** 文字：cx 给了就以 cx 水平居中，否则左上角对齐 (x, y) */
export const Txt: React.FC<{
  x?: number;
  cx?: number;
  y: number;
  size: number;
  weight?: number;
  color?: string;
  opacity?: number;
  width?: number;
  align?: "left" | "center" | "right";
  children: React.ReactNode;
  style?: React.CSSProperties;
}> = ({ x, cx, y, size, weight, color, opacity = 1, width, align, children, style }) => {
  const t = useTheme();
  const centered = cx !== undefined;
  return (
    <div
      style={{
        position: "absolute",
        left: centered ? cx - (width ?? 1600) / 2 : x,
        top: y,
        width: centered ? (width ?? 1600) : width,
        textAlign: align ?? (centered ? "center" : "left"),
        fontFamily: FONT.sans,
        fontSize: size,
        fontWeight: weight ?? t.weight,
        color: color ?? t.ink,
        lineHeight: 1.3,
        opacity,
        fontVariantNumeric: "tabular-nums",
        ...style,
      }}
    >
      {children}
    </div>
  );
};

/** 行内强调：kid 黄底圆角，teen 琥珀字 */
export const Em: React.FC<{ children: React.ReactNode; tone?: "accent" | "blue" | "green" | "red" }> = ({ children, tone = "accent" }) => {
  const t = useTheme();
  const kid = t.name === "kid";
  const c = { accent: [t.accentSoft, t.accentDeep, t.accent], blue: [t.blueSoft, t.blue, t.blue], green: [t.greenSoft, t.green, t.green], red: [t.redSoft, t.red, t.red] }[tone];
  return kid ? (
    <span style={{ background: c[0], color: c[1], padding: "0 0.25em", borderRadius: "0.3em", fontWeight: t.heavy }}>{children}</span>
  ) : (
    <span style={{ color: tone === "accent" ? t.accent : c[1], fontWeight: t.heavy }}>{children}</span>
  );
};

/** 小标签（"第 1 遍"之类） */
export const Chip: React.FC<{ x: number; y: number; children: React.ReactNode; tone?: "accent" | "blue" | "green" | "plain"; size?: number; opacity?: number; cx?: boolean }> = ({
  x,
  y,
  children,
  tone = "accent",
  size = 34,
  opacity = 1,
  cx = false,
}) => {
  const t = useTheme();
  const kid = t.name === "kid";
  const bg = { accent: kid ? t.accent : t.accentSoft, blue: kid ? t.blue : t.blueSoft, green: kid ? t.green : t.greenSoft, plain: t.card }[tone];
  const fg = kid ? (tone === "accent" ? "#3C290B" : tone === "plain" ? t.ink : "#FFFFFF") : { accent: t.accent, blue: t.blue, green: t.green, plain: t.ink }[tone];
  return (
    <div
      style={{
        position: "absolute",
        left: x,
        top: y,
        transform: cx ? "translateX(-50%)" : undefined,
        padding: `${size * 0.22}px ${size * 0.7}px`,
        borderRadius: 999,
        background: bg,
        color: fg,
        fontFamily: FONT.sans,
        fontSize: size,
        fontWeight: t.heavy,
        whiteSpace: "nowrap",
        boxShadow: kid ? `0 5px 0 ${hexA("#000000", 0.14)}` : `inset 0 0 0 1.5px ${tone === "plain" ? t.cardLine : hexA(fg, 0.5)}`,
        opacity,
      }}
    >
      {children}
    </div>
  );
};

/** 直线箭头（SVG，全屏坐标） */
export const Arrow: React.FC<{ x1: number; y1: number; x2: number; y2: number; color: string; width?: number; p?: number; head?: number; dash?: string }> = ({
  x1,
  y1,
  x2,
  y2,
  color,
  width = 6,
  p = 1,
  head = 18,
  dash,
}) => {
  const ex = x1 + (x2 - x1) * p;
  const ey = y1 + (y2 - y1) * p;
  const a = Math.atan2(y2 - y1, x2 - x1);
  return (
    <svg width={1920} height={1080} style={{ position: "absolute", inset: 0, overflow: "visible", pointerEvents: "none" }}>
      <line x1={x1} y1={y1} x2={ex - Math.cos(a) * head * 0.6} y2={ey - Math.sin(a) * head * 0.6} stroke={color} strokeWidth={width} strokeLinecap="round" strokeDasharray={dash} />
      {p > 0.05 ? (
        <polygon
          points={`${ex},${ey} ${ex - Math.cos(a - 0.45) * head},${ey - Math.sin(a - 0.45) * head} ${ex - Math.cos(a + 0.45) * head},${ey - Math.sin(a + 0.45) * head}`}
          fill={color}
        />
      ) : null}
    </svg>
  );
};

// ───────────────────────── 彩纸（kid 结尾用，确定性） ─────────────────────────
const rnd = (i: number) => {
  const x = Math.sin(i * 127.1 + 311.7) * 43758.5453;
  return x - Math.floor(x);
};

export const Confetti: React.FC<{ from: number; n?: number; colors?: string[] }> = ({ from, n = 70, colors = ["#FFC93C", "#4FB3FF", "#5CC46B", "#FF7A6B", "#B36BFF"] }) => {
  const f = useCurrentFrame();
  const k = f - from;
  if (k < 0 || k > 150) return null;
  return (
    <svg width={1920} height={1080} style={{ position: "absolute", inset: 0, pointerEvents: "none" }}>
      {Array.from({ length: n }, (_, i) => {
        const left = i % 2 === 0;
        const x0 = (left ? 230 : 1690) + (rnd(i) - 0.5) * 80;
        const vx = (left ? 1 : -1) * (4 + rnd(i + 50) * 16);
        const vy = -18 - rnd(i + 100) * 22;
        const g = 0.55;
        const x = x0 + vx * k;
        const y = 620 + vy * k + 0.5 * g * k * k;
        const rot = (rnd(i + 7) * 360 + k * (rnd(i + 9) * 20 - 10)) % 360;
        const op = 1 - progress(f, from + 100, 50);
        return <rect key={i} x={x} y={y} width={16} height={9} rx={2} fill={colors[i % colors.length]} transform={`rotate(${rot} ${x + 8} ${y + 4})`} opacity={op} />;
      })}
    </svg>
  );
};
