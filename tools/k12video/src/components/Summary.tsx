// 结尾"一句话记住"卡片：标签 + 大字总结（lines 每行一句），kid 加彩纸，teen 加一圈暖光。
import React from "react";
import { useCurrentFrame } from "remotion";
import { EASE_OUT, mix, progress } from "../base/anim";
import { FONT, hexA, useTheme } from "../base/theme";
import { Confetti } from "./Kit";

export const Summary: React.FC<{ from: number; lines: React.ReactNode[]; label?: string; lineStarts?: number[]; y?: number }> = ({
  from,
  lines,
  label = "一句话记住",
  lineStarts,
  y = 250,
}) => {
  const f = useCurrentFrame();
  const t = useTheme();
  const kid = t.name === "kid";
  if (f < from) return null;
  const p = progress(f, from, 18, EASE_OUT);
  return (
    <>
      <div
        style={{
          position: "absolute",
          left: 260,
          width: 1400,
          top: y,
          opacity: p,
          transform: `translateY(${mix(30, 0, p)}px) scale(${mix(0.94, 1, p)})`,
          borderRadius: kid ? 40 : 26,
          background: kid ? "#FFFFFF" : "rgba(20, 38, 54, 0.86)",
          border: kid ? "6px solid #FFC93C" : `1.5px solid ${hexA("#FFC870", 0.55)}`,
          boxShadow: kid ? "0 10px 0 #E9A100, 0 26px 40px rgba(80,60,20,0.14)" : `0 0 60px ${hexA("#FFC870", 0.18)}, 0 24px 60px rgba(0,0,0,0.4)`,
          padding: "70px 80px 64px",
          boxSizing: "border-box",
          fontFamily: FONT.sans,
          textAlign: "center",
        }}
      >
        <div
          style={{
            position: "absolute",
            left: "50%",
            top: -34,
            transform: "translateX(-50%)",
            padding: "8px 36px 10px",
            borderRadius: 999,
            background: kid ? "#FF7A6B" : t.accent,
            color: kid ? "#FFFFFF" : "#1E160E",
            fontSize: 40,
            fontWeight: kid ? 900 : 700,
            letterSpacing: "0.08em",
            boxShadow: kid ? "0 6px 0 #D65A4C" : "none",
            whiteSpace: "nowrap",
          }}
        >
          {label}
        </div>
        {lines.map((ln, i) => {
          const st = lineStarts?.[i] ?? from + 6 + i * 8;
          const q = progress(f, st, 14, EASE_OUT);
          return (
            <div
              key={i}
              style={{
                fontSize: kid ? 62 : 58,
                fontWeight: kid ? 900 : 600,
                lineHeight: 1.45,
                color: t.ink,
                opacity: q,
                transform: `translateY(${mix(14, 0, q)}px)`,
                whiteSpace: "nowrap",
              }}
            >
              {ln}
            </div>
          );
        })}
      </div>
      {kid ? <Confetti from={from + 4} /> : null}
    </>
  );
};
