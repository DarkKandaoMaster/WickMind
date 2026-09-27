// 暖光光标提示：一个暖光圆点沿路径点移动，在 clicks 帧上泛起一圈涟漪。
// 录屏里本来就有鼠标，这个只在需要"指给观众看"时用；一般放进 <Footage> 的 children（底片像素坐标）。
import React from "react";
import { useCurrentFrame } from "remotion";
import { EASE_CAMERA, fadeIn, progress } from "../anim";
import { COLORS, hexA } from "../theme";

export interface CursorPoint {
  x: number;
  y: number;
  /** 到达该点的帧（相对父级） */
  frame: number;
}

export interface CursorProps {
  /** 路径点，按 frame 升序；第一个点的 frame 是出现时刻 */
  points: CursorPoint[];
  /** 点击帧（相对父级） */
  clicks?: number[];
  size?: number;
  color?: string;
  /** 消失帧（相对父级），不传则一直在 */
  until?: number;
}

export const Cursor: React.FC<CursorProps> = ({ points, clicks = [], size = 30, color = COLORS.glow, until }) => {
  const frame = useCurrentFrame();
  if (points.length === 0 || frame < points[0].frame) return null;
  let x = points[0].x;
  let y = points[0].y;
  for (let i = 1; i < points.length; i++) {
    const a = points[i - 1];
    const b = points[i];
    const t = progress(frame, a.frame, b.frame - a.frame, EASE_CAMERA);
    if (frame >= a.frame) {
      x = a.x + (b.x - a.x) * t;
      y = a.y + (b.y - a.y) * t;
    }
  }
  const appear = fadeIn(frame, points[0].frame, 10);
  const vanish = until !== undefined ? 1 - progress(frame, until - 10, 10) : 1;
  // 最近一次点击
  const last = clicks.filter((c) => c <= frame).pop();
  const since = last === undefined ? Infinity : frame - last;
  const press = since < 8 ? 1 - 0.25 * Math.sin((since / 8) * Math.PI) : 1;
  const ripple = since < 20 ? since / 20 : -1;

  return (
    <div style={{ position: "absolute", left: x, top: y, width: 0, height: 0, opacity: Math.min(appear, vanish), pointerEvents: "none" }}>
      {ripple >= 0 ? (
        <div
          style={{
            position: "absolute",
            left: -size * (0.5 + 1.4 * ripple),
            top: -size * (0.5 + 1.4 * ripple),
            width: size * (1 + 2.8 * ripple),
            height: size * (1 + 2.8 * ripple),
            borderRadius: "50%",
            border: `3px solid ${hexA(color, 0.7 * (1 - ripple))}`,
          }}
        />
      ) : null}
      <div
        style={{
          position: "absolute",
          left: -size,
          top: -size,
          width: size * 2,
          height: size * 2,
          borderRadius: "50%",
          background: `radial-gradient(circle, ${hexA(color, 0.35)} 0%, ${hexA(color, 0)} 70%)`,
        }}
      />
      <div
        style={{
          position: "absolute",
          left: -size / 2,
          top: -size / 2,
          width: size,
          height: size,
          borderRadius: "50%",
          backgroundColor: hexA(color, 0.9),
          border: `3px solid ${COLORS.card}`,
          boxShadow: `0 2px 10px ${hexA(COLORS.glowDeep, 0.35)}`,
          scale: String(press),
        }}
      />
    </div>
  );
};
