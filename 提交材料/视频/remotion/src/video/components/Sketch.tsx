// 科普动画镜头（s01 / s02）共用的扁平纸片 + 细墨线小人与对话气泡。纯 SVG，无内部动画（动作由调用方按帧传参）。
import React from "react";
import { COLORS, PROFILES } from "../theme";

const LINE = { stroke: COLORS.ink, strokeWidth: 3, strokeLinecap: "round", strokeLinejoin: "round" } as const;

/** 小孩：圆头 + 圆角身体 + sunrise 小书包 + 头顶一撮翘发。锚点 = 脚底中心；宽 240、高 320（scale=1） */
export const Kid: React.FC<{ x: number; y: number; scale?: number; nod?: number; opacity?: number }> = ({
  x,
  y,
  scale = 1,
  nod = 0,
  opacity = 1,
}) => (
  <svg
    width={240 * scale}
    height={320 * scale}
    viewBox="0 0 240 320"
    style={{ position: "absolute", left: x - 120 * scale, top: y - 320 * scale, overflow: "visible", opacity }}
  >
    {/* 书包（身后） */}
    <rect x="140" y="178" width="58" height="96" rx="20" fill={PROFILES.p1.primary} {...LINE} />
    <path d="M150 196h40" {...LINE} stroke={PROFILES.p1.primaryDeep} />
    {/* 身体 */}
    <rect x="68" y="168" width="104" height="138" rx="44" fill={COLORS.card} {...LINE} />
    <path d="M146 178 C140 206 140 232 148 258" fill="none" {...LINE} stroke={PROFILES.p1.primaryDeep} strokeWidth={5} />
    {/* 头（绕脖子点头） */}
    <g transform={`rotate(${nod} 120 168)`}>
      <circle cx="120" cy="108" r="58" fill={COLORS.card} {...LINE} />
      <path d="M114 52 C112 36 122 28 132 30 C126 36 126 44 130 52" fill="none" {...LINE} />
      <circle cx="100" cy="112" r="5" fill={COLORS.ink} />
      <circle cx="140" cy="112" r="5" fill={COLORS.ink} />
      <path d="M106 132 q14 12 28 0" fill="none" {...LINE} />
      <circle cx="86" cy="128" r="7" fill={PROFILES.p1.primary} opacity={0.35} />
      <circle cx="154" cy="128" r="7" fill={PROFILES.p1.primary} opacity={0.35} />
    </g>
  </svg>
);

/** 少年：更高，graphite 深灰连帽衫，手里一台笔记本电脑。锚点 = 脚底中心；宽 260、高 440 */
export const Teen: React.FC<{ x: number; y: number; scale?: number; nod?: number; opacity?: number }> = ({
  x,
  y,
  scale = 1,
  nod = 0,
  opacity = 1,
}) => {
  const g = PROFILES.p4;
  return (
    <svg
      width={260 * scale}
      height={440 * scale}
      viewBox="0 0 260 440"
      style={{ position: "absolute", left: x - 130 * scale, top: y - 440 * scale, overflow: "visible", opacity }}
    >
      {/* 身体（连帽衫） */}
      <rect x="62" y="172" width="136" height="262" rx="46" fill={g.primary} {...LINE} />
      {/* 帽子 */}
      <path d="M72 188 C66 150 84 118 130 118 C176 118 194 150 188 188" fill={g.primary} {...LINE} />
      <path d="M118 200 v44 M142 200 v44" {...LINE} stroke={g.primarySoft} strokeWidth={3} />
      {/* 头 */}
      <g transform={`rotate(${nod} 130 170)`}>
        <circle cx="130" cy="112" r="54" fill={COLORS.card} {...LINE} />
        <path d="M84 96 C92 62 120 54 150 60 C168 64 178 78 180 96 C164 84 140 80 116 86 C104 88 92 92 84 96Z" fill={COLORS.ink} {...LINE} />
        <circle cx="112" cy="118" r="4.5" fill={COLORS.ink} />
        <circle cx="148" cy="118" r="4.5" fill={COLORS.ink} />
        <path d="M120 138 q10 6 20 0" fill="none" {...LINE} />
      </g>
      {/* 笔记本电脑（抱在胸前） */}
      <g transform="translate(130 300) rotate(-8)">
        <rect x="-78" y="-56" width="156" height="100" rx="8" fill={COLORS.border} {...LINE} />
        <circle cx="0" cy="-6" r="8" fill={COLORS.card} />
        <rect x="-90" y="44" width="180" height="14" rx="5" fill={COLORS.muted} {...LINE} />
      </g>
      {/* 手 */}
      <circle cx="58" cy="330" r="14" fill={COLORS.card} {...LINE} />
      <circle cx="200" cy="316" r="14" fill={COLORS.card} {...LINE} />
    </svg>
  );
};

/** 对话气泡外框路径（左上角原点，尾巴在底边中间偏左、指向下方）；配合 pathLength=1 做描边动画 */
export const bubblePath = (w: number, h: number, r = 36, tail = 34): string => {
  const cx = w / 2;
  return [
    `M ${cx - 22} ${h}`,
    `L ${r} ${h}`,
    `Q 0 ${h} 0 ${h - r}`,
    `L 0 ${r}`,
    `Q 0 0 ${r} 0`,
    `L ${w - r} 0`,
    `Q ${w} 0 ${w} ${r}`,
    `L ${w} ${h - r}`,
    `Q ${w} ${h} ${w - r} ${h}`,
    `L ${cx + 18} ${h}`,
    `L ${cx - 8} ${h + tail}`,
    "Z",
  ].join(" ");
};

/** 对话气泡：draw 0～1 = 描边进度，fill 0～1 = 纸色填充；children 放在气泡内居中 */
export const SpeechBubble: React.FC<{
  x: number;
  y: number;
  w: number;
  h: number;
  draw?: number;
  fill?: number;
  opacity?: number;
  children?: React.ReactNode;
  style?: React.CSSProperties;
}> = ({ x, y, w, h, draw = 1, fill = 1, opacity = 1, children, style }) => (
  <div style={{ position: "absolute", left: x, top: y, width: w, height: h, opacity, ...style }}>
    <svg width={w} height={h + 40} style={{ position: "absolute", left: 0, top: 0, overflow: "visible" }}>
      <path
        d={bubblePath(w, h)}
        fill={COLORS.card}
        fillOpacity={fill}
        stroke={COLORS.ink}
        strokeWidth={3}
        strokeLinejoin="round"
        strokeLinecap="round"
        pathLength={1}
        strokeDasharray="1 1"
        strokeDashoffset={1 - draw}
        style={{ filter: fill > 0 ? `drop-shadow(0 8px 18px rgba(80,55,20,${0.1 * fill}))` : undefined }}
      />
    </svg>
    <div style={{ position: "absolute", inset: 0, display: "flex", alignItems: "center", justifyContent: "center" }}>
      {children}
    </div>
  </div>
);
