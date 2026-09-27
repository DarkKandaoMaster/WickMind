// 真机录屏镜头（s05～s14）共用的小工具：只给这几个底片场景用，不是全片共享组件。
// - layoutSegs：把几段底片首尾相接排好（段间 6 帧交叉淡化 / 硬切），算出每段的 at 与长度；
// - LiveTag：左上角常驻"真机录屏 · 真实模型"小标签 + 追加胶囊（×4、未加速 …）；
// - Mark：暖光圆角框 + 黑体小标签，坐标用底片像素，跟着推拉走，出现 / 消失各 6 帧；
// - srcTime：场景帧 → 当前段里底片的秒数（叠加动画与真实画面同步用）。
import React from "react";
import { useCurrentFrame } from "remotion";
import { EASE_OUT, progress } from "../anim";
import { COLORS, FONT, SHADOW, hexA } from "../theme";
import { FootageProps, footageFrames, footagePointToCanvas } from "../components/Footage";

/** 段间交叉淡化帧数（脚本"底片内部各段之间 6 帧交叉淡化"） */
export const XF = 6;

export type Seg = Omit<FootageProps, "at" | "children"> & {
  /** 与上一段的衔接：fade（默认，6 帧交叉淡化）| cut（硬切） */
  join?: "fade" | "cut";
};
export type LaidSeg = Seg & { at: number; len: number; end: number };

/** 首尾相接排段：第 i 段从上一段结束前 XF 帧开始淡入（硬切则紧接） */
export const layoutSegs = (segs: Seg[], start = 0): LaidSeg[] => {
  const out: LaidSeg[] = [];
  let cur = start;
  segs.forEach((s, i) => {
    const join = i === 0 ? "cut" : (s.join ?? "fade");
    const at = i === 0 ? cur : join === "fade" ? cur - XF : cur;
    const len = s.hold ?? footageFrames(s.from, s.to, s.playbackRate ?? 1);
    out.push({ ...s, at, len, end: at + len, fadeInFrames: i === 0 ? s.fadeInFrames : join === "fade" ? XF : 0 });
    cur = at + len;
  });
  return out;
};

/** 场景帧 → 这一段底片当前播到的秒数（播完后停在 to） */
export const srcTime = (seg: LaidSeg, frame: number): number =>
  Math.min(seg.to, Math.max(seg.from, seg.from + ((frame - seg.at) * (seg.playbackRate ?? 1)) / 30));

/** 当前帧落在哪一段（交叉淡化时取后一段） */
export const segAt = (segs: LaidSeg[], frame: number): LaidSeg => {
  let hit = segs[0];
  for (const s of segs) if (frame >= s.at) hit = s;
  return hit;
};

/** 一个瞬时到位的推拉关键帧（段首直接从上一段结束时的构图开始） */
export const snapZoom = (x: number, y: number, scale: number) => ({ x, y, scale, fromFrame: -1, toFrame: 0 });

/** 出现 / 消失各 6 帧的不透明度 */
const blink = (frame: number, from: number, to: number, d = 6) =>
  Math.min(progress(frame, from, d, EASE_OUT), 1 - progress(frame, to - d, d, EASE_OUT));

// ── 左上角标签 ──────────────────────────────────────────────────────────────
export interface TagChip {
  text: string;
  from: number;
  to: number;
  tone?: "glow" | "ink" | "plain";
}

/** 快进段自动生成 "快进 ×N" 胶囊 */
export const speedChips = (segs: LaidSeg[]): TagChip[] =>
  segs
    .filter((s) => (s.playbackRate ?? 1) > 1.01)
    .map((s) => ({
      text: `快进 ×${Number.isInteger(s.playbackRate) ? s.playbackRate : (s.playbackRate ?? 1).toFixed(1)}`,
      from: s.at,
      to: s.at + s.len - (s.hold ? s.hold - footageFrames(s.from, s.to, s.playbackRate ?? 1) : 0),
      tone: "ink" as const,
    }));

export const LiveTag: React.FC<{ chips?: TagChip[]; from?: number; to?: number }> = ({ chips = [], from = 0, to = 1e9 }) => {
  const frame = useCurrentFrame();
  const o = blink(frame, from, to, 10);
  if (o <= 0) return null;
  const pill: React.CSSProperties = {
    display: "flex",
    alignItems: "center",
    height: 40,
    padding: "0 16px",
    borderRadius: 999,
    fontFamily: FONT.sans,
    fontSize: 22,
    fontWeight: 500,
    whiteSpace: "nowrap",
    boxShadow: SHADOW.card,
  };
  return (
    <div style={{ position: "absolute", left: 28, top: 24, display: "flex", gap: 10, opacity: o }}>
      <div style={{ ...pill, gap: 10, backgroundColor: hexA(COLORS.card, 0.94), border: `1px solid ${COLORS.border}`, color: COLORS.ink }}>
        <span style={{ width: 10, height: 10, borderRadius: 5, backgroundColor: COLORS.danger }} />
        真机录屏 · 真实模型
      </div>
      {chips.map((c, i) => {
        const co = blink(frame, c.from, c.to);
        if (co <= 0) return null;
        const tone = c.tone ?? "plain";
        return (
          <div
            key={`${c.text}-${i}`}
            style={{
              ...pill,
              opacity: co,
              translate: `${(1 - co) * -8}px 0px`,
              backgroundColor: tone === "ink" ? COLORS.ink : tone === "glow" ? COLORS.glow : hexA(COLORS.card, 0.94),
              color: tone === "ink" ? COLORS.card : COLORS.ink,
              border: tone === "plain" ? `1px solid ${COLORS.border}` : "none",
              fontFamily: tone === "ink" ? FONT.mono : FONT.sans,
              fontWeight: tone === "plain" ? 500 : 700,
            }}
          >
            {c.text}
          </div>
        );
      })}
    </div>
  );
};

// ── 标注框 ─────────────────────────────────────────────────────────────────
export interface Rect {
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface MarkProps {
  /** 标注所在那段底片（用它的推拉换算坐标）；给数组时按当前帧取正在播的那段（跨段标注） */
  seg: LaidSeg | LaidSeg[];
  /** 目标区域（底片像素） */
  rect: Rect;
  label?: string;
  /** 场景帧 */
  from: number;
  to: number;
  side?: "top" | "bottom" | "left" | "right";
  color?: string;
  /** 标签相对框边的额外偏移 */
  gap?: number;
}

export const Mark: React.FC<MarkProps> = ({ seg, rect, label, from, to, side = "bottom", color = COLORS.glow, gap = 14 }) => {
  const frame = useCurrentFrame();
  const o = blink(frame, from, to);
  if (o <= 0) return null;
  const cur = Array.isArray(seg) ? segAt(seg, frame) : seg;
  const local = frame - cur.at;
  const a = footagePointToCanvas(cur, local, { x: rect.x, y: rect.y });
  const b = footagePointToCanvas(cur, local, { x: rect.x + rect.w, y: rect.y + rect.h });
  const pad = 6;
  const box = { x: a.x - pad, y: a.y - pad, w: b.x - a.x + 2 * pad, h: b.y - a.y + 2 * pad };
  const s = 0.96 + 0.04 * o;
  const labelStyle: React.CSSProperties = {
    position: "absolute",
    display: "flex",
    alignItems: "center",
    gap: 10,
    padding: "8px 16px 8px 12px",
    borderRadius: 10,
    backgroundColor: COLORS.card,
    border: `1px solid ${COLORS.border}`,
    boxShadow: SHADOW.pop,
    fontFamily: FONT.sans,
    fontSize: 26,
    fontWeight: 500,
    color: COLORS.ink,
    whiteSpace: "nowrap",
  };
  const pos: React.CSSProperties =
    side === "bottom"
      ? { left: box.x + box.w / 2, top: box.y + box.h + gap, translate: "-50% 0" }
      : side === "top"
        ? { left: box.x + box.w / 2, top: box.y - gap, translate: "-50% -100%" }
        : side === "left"
          ? { left: box.x - gap, top: box.y + box.h / 2, translate: "-100% -50%" }
          : { left: box.x + box.w + gap, top: box.y + box.h / 2, translate: "0 -50%" };
  return (
    <div style={{ position: "absolute", inset: 0, opacity: o, pointerEvents: "none" }}>
      <div
        style={{
          position: "absolute",
          left: box.x,
          top: box.y,
          width: box.w,
          height: box.h,
          borderRadius: 10,
          border: `3px solid ${color}`,
          boxShadow: `0 0 0 5px ${hexA(color, 0.22)}, 0 0 24px ${hexA(color, 0.35)}`,
          scale: String(s),
        }}
      />
      {label ? (
        <div style={{ ...labelStyle, ...pos }}>
          <span style={{ width: 4, alignSelf: "stretch", borderRadius: 2, backgroundColor: color }} />
          {label}
        </div>
      ) : null}
    </div>
  );
};
