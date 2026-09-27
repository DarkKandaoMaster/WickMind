// 关键词标签：一组胶囊标签错峰入场（淡入 + 上浮 + 前导光点亮起），可在 until 帧一起退场。
// 用于"这一段说了哪几件事"的屏幕提要，每个标签 2～8 个字为宜。
import React from "react";
import { useCurrentFrame } from "remotion";
import { fadeIn, progress, rise, stagger } from "../anim";
import { COLORS, FONT, PROFILES, ProfileId, SHADOW } from "../theme";

export interface KeyPointItem {
  text: string;
  /** 胶囊左侧的小字（如序号 "01"），等宽字体 */
  tag?: string;
}

export interface KeyPointProps {
  items: (string | KeyPointItem)[];
  /** 第一个标签入场帧（相对父级），默认 0 */
  at?: number;
  /** 相邻标签的错峰帧数，默认 6 */
  step?: number;
  /** 一起退场的帧（相对父级），不传则不退场 */
  until?: number;
  direction?: "row" | "column";
  /** 容器位置（画布像素，左上角） */
  x?: number;
  y?: number;
  /** 学段色（前导光点颜色），默认暖光 */
  profile?: ProfileId;
  /** 字号，默认 30 */
  fontSize?: number;
  /** 当前强调第几个（其它变淡），不传则全亮 */
  focus?: number;
  style?: React.CSSProperties;
}

export const KeyPoint: React.FC<KeyPointProps> = ({
  items,
  at = 0,
  step = 6,
  until,
  direction = "row",
  x,
  y,
  profile,
  fontSize = 30,
  focus,
  style,
}) => {
  const frame = useCurrentFrame();
  const dot = profile ? PROFILES[profile].primary : COLORS.glow;
  const exit = until !== undefined ? progress(frame, until - 12, 12) : 0;
  if (frame < at) return null;

  return (
    <div
      style={{
        position: x !== undefined || y !== undefined ? "absolute" : "relative",
        left: x,
        top: y,
        display: "flex",
        flexDirection: direction,
        alignItems: direction === "row" ? "center" : "flex-start",
        gap: direction === "row" ? 18 : 16,
        opacity: 1 - exit,
        translate: `0px ${-10 * exit}px`,
        ...style,
      }}
    >
      {items.map((raw, i) => {
        const item = typeof raw === "string" ? { text: raw } : raw;
        const s = stagger(i, at, step);
        const lit = progress(frame, s + 6, 12);
        const dimmed = focus !== undefined && focus !== i ? 0.45 : 1;
        return (
          <div
            key={i}
            style={{
              display: "flex",
              alignItems: "center",
              gap: 14,
              padding: `${Math.round(fontSize * 0.42)}px ${Math.round(fontSize * 0.9)}px ${Math.round(fontSize * 0.42)}px ${Math.round(fontSize * 0.6)}px`,
              borderRadius: 999,
              backgroundColor: COLORS.card,
              border: `1px solid ${COLORS.border}`,
              boxShadow: SHADOW.card,
              opacity: fadeIn(frame, s, 14) * dimmed,
              translate: `0px ${rise(frame, s, 22, 18)}px`,
            }}
          >
            <span
              style={{
                width: 12,
                height: 12,
                borderRadius: "50%",
                backgroundColor: dot,
                boxShadow: `0 0 ${12 * lit}px ${dot}`,
                opacity: 0.35 + 0.65 * lit,
              }}
            />
            {item.tag ? (
              <span style={{ fontFamily: FONT.mono, fontSize: fontSize * 0.72, fontWeight: 700, color: COLORS.muted }}>
                {item.tag}
              </span>
            ) : null}
            <span style={{ fontFamily: FONT.sans, fontSize, fontWeight: 500, color: COLORS.ink, whiteSpace: "nowrap" }}>
              {item.text}
            </span>
          </div>
        );
      })}
    </div>
  );
};
