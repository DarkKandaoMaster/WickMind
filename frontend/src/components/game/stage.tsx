"use client";

// 游戏页的根与舞台（施工-游戏 §4.2）：
// - GameRoot：整屏固定容器，按画风挂 .g-kid / .g-teen（颜色与组件类在 app/game.css）。
// - Stage：插画按 cover 铺满屏幕（宽 = max(100vw, 100dvh × 宽高比)，居中），子元素用插画百分比定位（.g-hot / 入口 / 关卡），
//   所以热点始终对齐画面；没有插画时画通用风景（Scenery：CSS 渐变 + SVG 山丘云朵，kid 白天 / teen 黄昏）。
// - useGameStyle：当前学段的画风（profile.scene_style；没有 = 不用游戏形态，例如大学）。

import type { CSSProperties, ReactNode } from "react";
import type { SceneStyle } from "@/lib/game";
import { useLearning } from "@/store/learning";
import { cn } from "@/lib/utils";

/** 当前学段的场景画风；null = 走原来的方格纸页面 */
export function useGameStyle(): SceneStyle | null {
  return useLearning((s) => {
    const st = s.profile?.scene_style ?? null;
    return st === "kid" || st === "teen" ? st : null;
  });
}

export function GameRoot({ gameStyle, children, className }: { gameStyle: SceneStyle; children: ReactNode; className?: string }) {
  return <div className={cn("g-root", gameStyle === "teen" ? "g-teen" : "g-kid", className)}>{children}</div>;
}

export function Stage({
  image,
  aspect = 1.5,
  gameStyle,
  children,
  alt = "",
}: {
  image: string | null;
  aspect?: number;
  gameStyle: SceneStyle;
  children?: ReactNode;
  alt?: string;
}) {
  return (
    <div className="g-stage" style={{ "--g-aspect": aspect } as CSSProperties}>
      {image ? (
        // eslint-disable-next-line @next/next/no-img-element -- 插画来自课程包接口，原样铺满
        <img className="g-bg" src={image} alt={alt} draggable={false} />
      ) : (
        <Scenery gameStyle={gameStyle} />
      )}
      {children}
    </div>
  );
}

/** 没有插画时的通用风景：白天草地（kid）/ 黄昏山谷（teen） */
export function Scenery({ gameStyle }: { gameStyle: SceneStyle }) {
  const teen = gameStyle === "teen";
  return (
    <div className="g-scenery" aria-hidden>
      <svg viewBox="0 0 1500 1000" preserveAspectRatio="xMidYMid slice">
        <defs>
          <linearGradient id="g-sky" x1="0" y1="0" x2="0" y2="1">
            {teen ? (
              <>
                <stop offset="0" stopColor="#1b2a44" />
                <stop offset=".55" stopColor="#3d4f74" />
                <stop offset="1" stopColor="#c98a58" />
              </>
            ) : (
              <>
                <stop offset="0" stopColor="#7fd0ff" />
                <stop offset=".7" stopColor="#c9ecff" />
                <stop offset="1" stopColor="#fff6d8" />
              </>
            )}
          </linearGradient>
          <linearGradient id="g-hill1" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor={teen ? "#3e5a6b" : "#8ddc7a"} />
            <stop offset="1" stopColor={teen ? "#22343f" : "#5cc46b"} />
          </linearGradient>
          <linearGradient id="g-hill2" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor={teen ? "#2c4250" : "#6fcf6a"} />
            <stop offset="1" stopColor={teen ? "#15232c" : "#3fa953"} />
          </linearGradient>
        </defs>
        <rect width="1500" height="1000" fill="url(#g-sky)" />
        {teen ? (
          <>
            {[
              [120, 90], [300, 160], [520, 70], [760, 130], [980, 60], [1220, 150], [1400, 90], [660, 220], [1100, 240], [220, 260],
            ].map(([cx, cy], i) => (
              <circle key={i} cx={cx} cy={cy} r={i % 3 ? 2 : 3} fill="#fff" opacity={0.7} />
            ))}
            <circle cx="300" cy="170" r="46" fill="#ffd9a0" opacity=".8" />
            <path d="M0 560 L180 420 L330 520 L520 360 L700 500 L880 380 L1060 520 L1260 400 L1500 540 V1000 H0Z" fill="#2a3b52" opacity=".9" />
          </>
        ) : (
          <>
            <circle cx="1260" cy="150" r="80" fill="#ffd54a" />
            <circle cx="1260" cy="150" r="110" fill="#ffd54a" opacity=".25" />
            {[
              [220, 150, 1],
              [620, 110, 1.3],
              [980, 220, 0.9],
            ].map(([x, y, s], i) => (
              <g key={i} transform={`translate(${x} ${y}) scale(${s})`} fill="#fff" opacity=".95">
                <ellipse cx="0" cy="20" rx="90" ry="34" />
                <ellipse cx="-40" cy="6" rx="46" ry="38" />
                <ellipse cx="30" cy="-6" rx="56" ry="48" />
              </g>
            ))}
          </>
        )}
        <path d="M0 640 C 250 540 480 600 700 620 S 1150 520 1500 600 V1000 H0Z" fill="url(#g-hill1)" />
        <path d="M0 780 C 300 690 600 760 860 740 S 1300 680 1500 730 V1000 H0Z" fill="url(#g-hill2)" />
        {!teen &&
          [
            [140, 700], [380, 760], [1180, 700], [1380, 760], [760, 830],
          ].map(([x, y], i) => (
            <g key={i} transform={`translate(${x} ${y})`}>
              <rect x="-6" y="0" width="12" height="40" fill="#8a5a2b" />
              <circle cx="0" cy="-10" r="34" fill="#3fa953" />
              <circle cx="-14" cy="-20" r="12" fill="#6fcf6a" />
            </g>
          ))}
        {teen &&
          [
            [160, 720], [1300, 700], [700, 820],
          ].map(([x, y], i) => (
            <path key={i} d={`M${x} ${y - 90} L${x - 30} ${y} H${x + 30}Z`} fill="#13232c" />
          ))}
      </svg>
    </div>
  );
}
