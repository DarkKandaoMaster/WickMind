// 底部字幕：一段旁白文字 → 按标点切成若干条"单行字幕"，按字数比例在语音时长内依次出现。
// 规格：Noto Sans SC 500、36 px、墨色、距底 72 px，半透明纸色底条 + 细边，录屏画面上也能读。
// 一条旁白 ≤ maxChars（默认 36，汉字 / 标点计 1，英文数字按半个字算）就整条一行；超过才分段，且只在最靠近中点的标点处切，
// 绝不在词中间切。分段切换：前一段在切点前 2 帧淡出，后一段在切点后 2 帧淡入，不重叠。条尾的逗号句号去掉（字幕惯例）。
import React from "react";
import { useCurrentFrame } from "remotion";
import { EASE_OUT, fadeIn, progress } from "../anim";
import { COLORS, FONT, hexA } from "../theme";

/** 显示宽度：汉字 / 全角 = 1，ASCII = 0.55 */
export const visualLength = (s: string): number => {
  let n = 0;
  for (const ch of s) n += ch.charCodeAt(0) < 0x2e80 ? 0.55 : 1;
  return n;
};

/** 可作分段点的标点（切在标点之后） */
const SPLIT_AT = /[。，；：！？、,;:!?]/;
const TRAILING = /[，。；：、,.;:\s]+$/;

/** 把一段文字切成字幕条（纯函数，可在场景里预先调用看切法） */
export const splitCues = (text: string, maxChars = 36): string[] => {
  const clean = text.replace(/\s+/g, " ").trim();
  if (!clean) return [];
  const out: string[] = [];
  // 递归二分：整段放得下就一行；放不下只在标点处切，取最靠近中点的那个标点（绝不在词中间切）
  const split = (seg: string) => {
    const chars = Array.from(seg);
    if (visualLength(seg) <= maxChars) {
      out.push(seg);
      return;
    }
    const total = visualLength(seg);
    let best = -1;
    let bestDist = Infinity;
    let acc = 0;
    chars.forEach((ch, i) => {
      acc += visualLength(ch);
      const next = chars[i + 1];
      // 连续标点（如 "……"、"。」"）不拆开；最后一个字符之后不算切点
      if (i < chars.length - 1 && SPLIT_AT.test(ch) && !(next && SPLIT_AT.test(next))) {
        const d = Math.abs(acc - total / 2);
        if (d < bestDist) {
          bestDist = d;
          best = i + 1;
        }
      }
    });
    if (best <= 0) {
      out.push(seg); // 没有标点可切：宁可超长一点也不在词中间切
      return;
    }
    split(chars.slice(0, best).join(""));
    split(chars.slice(best).join(""));
  };
  split(clean);
  return out.map((c) => c.replace(TRAILING, "").trim()).filter(Boolean);
};

export interface SubtitleProps {
  text: string;
  /** 相对父级（Sequence）的起始帧，默认 0 */
  startFrame?: number;
  /** 结束帧（不含）：字幕在此前淡出完毕 */
  endFrame: number;
  /** 语音实际结束帧：字幕条按字数在 [startFrame, speechEndFrame] 内分配；默认 = endFrame */
  speechEndFrame?: number;
  maxChars?: number;
  /** plate = 纸色底条（默认，适合压在录屏上）；bare = 只有字 + 纸色描边光晕（纯纸面场景） */
  variant?: "plate" | "bare";
  /** 距底边 px，默认 72 */
  bottom?: number;
  fontSize?: number;
}

const CUE_FADE = 2; // 分段切换：前一段最后 2 帧淡出、后一段头 2 帧淡入（不叠影）

export const Subtitle: React.FC<SubtitleProps> = ({
  text,
  startFrame = 0,
  endFrame,
  speechEndFrame,
  maxChars = 36,
  variant = "plate",
  bottom = 72,
  fontSize = 36,
}) => {
  const frame = useCurrentFrame();
  const cues = React.useMemo(() => splitCues(text, maxChars), [text, maxChars]);
  if (cues.length === 0 || frame < startFrame || frame >= endFrame) return null;

  // 各条起点：按显示宽度比例分配语音时长（每条至少按 4 个字算，避免闪现）
  const speechEnd = Math.min(speechEndFrame ?? endFrame, endFrame);
  const weights = cues.map((c) => Math.max(4, visualLength(c)));
  const total = weights.reduce((a, b) => a + b, 0);
  const starts: number[] = [];
  let acc = 0;
  for (const w of weights) {
    starts.push(startFrame + Math.round((acc / total) * (speechEnd - startFrame)));
    acc += w;
  }
  let idx = 0;
  for (let i = 0; i < starts.length; i++) if (frame >= starts[i]) idx = i;

  // 整段：首条淡入 + 轻微上浮；末尾 10 帧淡出
  const outer = Math.min(fadeIn(frame, startFrame, 8), 1 - progress(frame, endFrame - 10, 10, EASE_OUT));
  const lift = (1 - progress(frame, startFrame, 12)) * 8;

  const layer = (i: number, opacity: number) => (
    <div
      key={i}
      style={{
        position: "absolute",
        left: 0,
        right: 0,
        bottom,
        display: "flex",
        justifyContent: "center",
        opacity: opacity * outer,
        translate: `0px ${lift}px`,
      }}
    >
      <div
        style={
          variant === "plate"
            ? {
                fontFamily: FONT.sans,
                fontSize,
                fontWeight: 500,
                lineHeight: 1.4,
                letterSpacing: "0.04em",
                color: COLORS.ink,
                whiteSpace: "nowrap",
                padding: `${Math.round(fontSize * 0.26)}px ${Math.round(fontSize * 0.72)}px`,
                borderRadius: 12,
                backgroundColor: hexA(COLORS.card, 0.88),
                border: `1px solid ${hexA(COLORS.border, 0.9)}`,
                boxShadow: "0 8px 28px rgba(80, 55, 20, 0.10)",
                backdropFilter: "blur(6px)",
              }
            : {
                fontFamily: FONT.sans,
                fontSize,
                fontWeight: 500,
                lineHeight: 1.4,
                letterSpacing: "0.04em",
                color: COLORS.ink,
                whiteSpace: "nowrap",
                textShadow: `0 0 2px ${COLORS.background}, 0 0 10px ${COLORS.background}, 0 0 18px ${COLORS.background}`,
              }
        }
      >
        {cues[i]}
      </div>
    </div>
  );

  const since = frame - starts[idx];
  const untilNext = idx < starts.length - 1 ? starts[idx + 1] - frame : Infinity;
  const inOp = idx === 0 ? 1 : Math.min(1, (since + 1) / CUE_FADE);
  const outOp = Math.min(1, untilNext / CUE_FADE);
  return <>{layer(idx, Math.max(0, Math.min(inOp, outOp)))}</>;
};
