// 画面注释：在某点（或某个矩形区域）放一个带引线的短注释。
// 顺序：目标（呼吸光点 / 描边高亮框）→ 引线从目标画向标签 → 标签淡入上浮；可选 dim 压暗框外。
// 坐标是**画布像素**；要对齐推拉中的底片内容，用 footagePointToCanvas() 换算，
// 或者把 Callout 放进 <Footage> 的 children（坐标变成底片像素，但会跟着放大）。
import React from "react";
import { useCurrentFrame, useVideoConfig } from "remotion";
import { fadeIn, fadeOut, progress, rise } from "../anim";
import { COLORS, FONT, SHADOW, hexA } from "../theme";

export interface CalloutProps {
  /** 目标点（画布像素）；给了 box 时可省略，默认取 box 中心 */
  x?: number;
  y?: number;
  /** 高亮矩形（画布像素）；给了就画描边框而不是光点 */
  box?: { x: number; y: number; width: number; height: number };
  /** 标签文字（短！≤ 12 字最好）；不传就只有目标 */
  label?: string;
  /** 标签相对目标点的偏移，默认右上 (160, -96) */
  dx?: number;
  dy?: number;
  /** 起始帧（相对父级），默认 0 */
  at?: number;
  /** 可见帧数（到点淡出）；不传则一直显示到父级结束 */
  duration?: number;
  /** 强调色，默认暖光 */
  color?: string;
  /** 压暗框外（只对 box 生效） */
  dim?: boolean;
  /** 标签字号，默认 28 */
  fontSize?: number;
}

export const Callout: React.FC<CalloutProps> = ({
  x,
  y,
  box,
  label,
  dx = 160,
  dy = -96,
  at = 0,
  duration,
  color = COLORS.glow,
  dim = false,
  fontSize = 28,
}) => {
  const frame = useCurrentFrame();
  const { width, height, fps } = useVideoConfig();
  const f = frame - at;
  if (f < 0) return null;
  const tx = x ?? (box ? box.x + box.width / 2 : 0);
  const ty = y ?? (box ? box.y + box.height / 2 : 0);
  const out = duration ? fadeOut(f, duration, 12) : 1;
  if (out <= 0) return null;

  // 标签锚点；引线起点：光点边缘 / 高亮框边上离标签最近的点
  const lx = tx + dx;
  const ly = ty + dy;
  const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));
  const sx = box ? clamp(lx, box.x, box.x + box.width) : tx;
  const sy = box ? clamp(ly, box.y, box.y + box.height) : ty;
  const lineP = progress(f, 8, 16);
  const ex = sx + (lx - sx) * lineP;
  const ey = sy + (ly - sy) * lineP;
  const pulse = (f / fps) % 1.6; // 光点外圈的扩散周期
  const ringR = 10 + 26 * (pulse / 1.6);
  const ringO = 0.55 * (1 - pulse / 1.6);
  const boxDraw = progress(f, 0, 18);
  const perim = box ? 2 * (box.width + box.height) : 0;
  const right = dx >= 0;

  return (
    <div style={{ position: "absolute", inset: 0, opacity: out, pointerEvents: "none" }}>
      <svg width={width} height={height} style={{ position: "absolute", inset: 0, overflow: "visible" }}>
        {box && dim ? (
          <>
            <defs>
              <mask id={`wm-dim-${at}-${box.x}-${box.y}`}>
                <rect width={width} height={height} fill="white" />
                <rect x={box.x} y={box.y} width={box.width} height={box.height} rx={12} fill="black" />
              </mask>
            </defs>
            <rect
              width={width}
              height={height}
              fill={hexA(COLORS.ink, 0.3)}
              opacity={fadeIn(f, 0, 14)}
              mask={`url(#wm-dim-${at}-${box.x}-${box.y})`}
            />
          </>
        ) : null}
        {box ? (
          <>
            <rect
              x={box.x}
              y={box.y}
              width={box.width}
              height={box.height}
              rx={12}
              fill={hexA(color, 0.08 * boxDraw)}
              stroke={color}
              strokeWidth={3}
              pathLength={perim}
              strokeDasharray={perim}
              strokeDashoffset={perim * (1 - boxDraw)}
            />
            <rect
              x={box.x - 5}
              y={box.y - 5}
              width={box.width + 10}
              height={box.height + 10}
              rx={16}
              fill="none"
              stroke={hexA(color, 0.28)}
              strokeWidth={6}
              opacity={boxDraw}
            />
          </>
        ) : (
          <>
            <circle cx={tx} cy={ty} r={ringR} fill="none" stroke={color} strokeWidth={2.5} opacity={ringO * fadeIn(f, 0, 8)} />
            <circle cx={tx} cy={ty} r={9 * progress(f, 0, 12)} fill={color} stroke={COLORS.card} strokeWidth={3} />
          </>
        )}
        {label && lineP > 0 ? (
          <>
            <line x1={sx} y1={sy} x2={ex} y2={ey} stroke={COLORS.ink2} strokeWidth={2} strokeLinecap="round" />
            <circle cx={ex} cy={ey} r={4} fill={COLORS.ink2} opacity={progress(f, 20, 6)} />
          </>
        ) : null}
      </svg>
      {label ? (
        <div
          style={{
            position: "absolute",
            left: right ? lx + 10 : undefined,
            right: right ? undefined : width - lx + 10,
            top: ly,
            translate: `0px calc(-50% + ${rise(f, 18, 20, 12)}px)`,
            opacity: fadeIn(f, 18, 14),
            display: "flex",
            alignItems: "center",
            gap: 12,
            padding: "10px 20px 10px 16px",
            borderRadius: 10,
            backgroundColor: COLORS.card,
            border: `1px solid ${COLORS.border}`,
            boxShadow: SHADOW.pop,
            fontFamily: FONT.sans,
            fontSize,
            fontWeight: 500,
            color: COLORS.ink,
            whiteSpace: "nowrap",
            maxWidth: height, // 防止写成长句
          }}
        >
          <span style={{ width: 4, alignSelf: "stretch", borderRadius: 2, backgroundColor: color }} />
          {label}
        </div>
      ) : null}
    </div>
  );
};

