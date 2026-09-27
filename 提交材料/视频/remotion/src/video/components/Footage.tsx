// 底片片段：从真实录屏 public/footage/demo-real.mp4 里取 [from, to] 秒，放进一个画框，支持
// - playbackRate 变速（片段在时间线上占 (to - from) × fps / playbackRate 帧）；
// - hold：显示时长长于片段时定格最后一帧（旁白比画面长时用）；
// - zoom：关键帧式平滑推拉（焦点 x/y 用**底片像素坐标** 1920×1080，scale ≥ 1），自动夹紧，不会露黑边；
// - box / move：画框位置与大小（画布像素），可关键帧移动，例如从全屏收到右侧纸面区域；
// - paper：纸面画框（圆角 + 细边 + 纸面阴影 + 可选白边 mat），画框铺满全屏时圆角 / 阴影自动退为 0；
// - children：叠加层，坐标系 = 底片像素，跟着推拉一起缩放（适合高亮框、Cursor）。
// 所有关键帧的帧号都相对 Footage 自己的起点（at）。
import React from "react";
import { Video } from "@remotion/media";
import { Freeze, Sequence, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { EASE_CAMERA, Keyframe, fadeIn, fadeOut, keyframes } from "../anim";
import { COLORS, SHADOW, VIDEO } from "../theme";

/** 底片原始尺寸 */
export const SOURCE = { width: 1920, height: 1080 } as const;
export const DEFAULT_FOOTAGE = "footage/demo-real.mp4";

export interface FootageBox {
  x: number;
  y: number;
  width: number;
  height: number;
}
export type FootageZoomKey = Keyframe<{ x: number; y: number; scale: number }>;
export type FootageMoveKey = Keyframe<Partial<FootageBox>>;

export interface FootageProps {
  /** 底片起点（秒） */
  from: number;
  /** 底片终点（秒） */
  to: number;
  playbackRate?: number;
  /** 在父时间线上的起始帧，默认 0 */
  at?: number;
  /** 总显示帧数；大于片段长度时定格最后一帧。默认 = 片段长度 */
  hold?: number;
  /** 推拉关键帧（一个或多个，按时间顺序）。初始状态 = 不放大、看全画面 */
  zoom?: FootageZoomKey | FootageZoomKey[];
  /** 初始画框（画布像素），默认全屏 */
  box?: FootageBox;
  /** 画框关键帧 */
  move?: FootageMoveKey[];
  /** 纸面画框样式，默认 true */
  paper?: boolean;
  /** 圆角（画框不满屏时），默认 14 */
  radius?: number;
  /** 纸色白边宽度（px），默认 0 */
  mat?: number;
  /** 入场 / 出场淡化帧数，默认 0（硬切，由场景过渡负责） */
  fadeInFrames?: number;
  fadeOutFrames?: number;
  /** public/ 下的底片路径，默认 footage/demo-real.mp4 */
  src?: string;
  name?: string;
  /** 叠加层（底片像素坐标系） */
  children?: React.ReactNode;
}

/** 片段在时间线上占多少帧 */
export const footageFrames = (from: number, to: number, playbackRate = 1, fps: number = VIDEO.fps): number =>
  // 先各自取整到源帧再相减：直接 (to - from) × fps 会有浮点误差（34.7 − 30.7 = 4.0000000000000036 → 多出 1 帧空白）
  Math.max(1, Math.floor((Math.round(to * fps) - Math.round(from * fps)) / playbackRate));

export interface FootageGeometry {
  box: FootageBox; // 画框（画布像素，含 mat）
  inner: FootageBox; // 视频可见区（画布像素）
  scale: number; // 底片像素 → 画布像素的总缩放
  left: number; // 底片左上角相对 inner 的偏移
  top: number;
  fullness: number; // 0 = 满屏，1 = 明显小于满屏
}

/** 纯函数：某个本地帧上画框与推拉的几何状态（Callout 等在画布层对齐底片内容时用） */
export const footageGeometry = (
  props: Pick<FootageProps, "zoom" | "box" | "move" | "mat">,
  localFrame: number,
  canvas: { width: number; height: number } = VIDEO,
): FootageGeometry => {
  const initialBox: FootageBox = props.box ?? { x: 0, y: 0, width: canvas.width, height: canvas.height };
  const box = keyframes<FootageBox>(localFrame, initialBox, props.move);
  const mat = props.mat ?? 0;
  const inner = { x: box.x + mat, y: box.y + mat, width: box.width - 2 * mat, height: box.height - 2 * mat };
  const zoomKeys = props.zoom ? (Array.isArray(props.zoom) ? props.zoom : [props.zoom]) : undefined;
  const z = keyframes(localFrame, { x: SOURCE.width / 2, y: SOURCE.height / 2, scale: 1 }, zoomKeys, EASE_CAMERA);
  const cover = Math.max(inner.width / SOURCE.width, inner.height / SOURCE.height);
  const scale = cover * Math.max(1, z.scale);
  const cw = SOURCE.width * scale;
  const ch = SOURCE.height * scale;
  const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));
  const left = clamp(inner.width / 2 - z.x * scale, inner.width - cw, 0);
  const top = clamp(inner.height / 2 - z.y * scale, inner.height - ch, 0);
  const fullness = clamp((canvas.width - box.width) / 160, 0, 1);
  return { box, inner, scale, left, top, fullness };
};

/** 底片像素坐标 → 画布像素坐标（localFrame = 场景帧 - Footage 的 at） */
export const footagePointToCanvas = (
  props: Pick<FootageProps, "zoom" | "box" | "move" | "mat">,
  localFrame: number,
  pt: { x: number; y: number },
): { x: number; y: number } => {
  const g = footageGeometry(props, localFrame);
  return { x: g.inner.x + g.left + pt.x * g.scale, y: g.inner.y + g.top + pt.y * g.scale };
};

const FootageInner: React.FC<FootageProps & { clipFrames: number; total: number }> = (props) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const { from, to, playbackRate = 1, paper = true, radius = 14, mat = 0, clipFrames, total } = props;
  const g = footageGeometry(props, frame);
  const r = paper ? radius * g.fullness : 0;
  const opacity = Math.min(
    props.fadeInFrames ? fadeIn(frame, 0, props.fadeInFrames) : 1,
    props.fadeOutFrames ? fadeOut(frame, total, props.fadeOutFrames) : 1,
  );
  const frozen = frame >= clipFrames;

  return (
    <div
      style={{
        position: "absolute",
        left: g.box.x,
        top: g.box.y,
        width: g.box.width,
        height: g.box.height,
        borderRadius: r + (mat ? 4 : 0),
        backgroundColor: mat ? COLORS.card : undefined,
        boxShadow: paper && g.fullness > 0 ? SHADOW.paper : undefined,
        border: paper && g.fullness > 0 ? `1px solid rgba(227, 218, 203, ${g.fullness})` : undefined,
        opacity,
        overflow: "hidden",
      }}
    >
      <div
        style={{
          position: "absolute",
          left: mat,
          top: mat,
          width: g.inner.width,
          height: g.inner.height,
          borderRadius: mat ? Math.max(0, r - 2) : r,
          overflow: "hidden",
          backgroundColor: COLORS.card,
        }}
      >
        <div
          style={{
            position: "absolute",
            left: g.left,
            top: g.top,
            width: SOURCE.width,
            height: SOURCE.height,
            transformOrigin: "0 0",
            scale: String(g.scale),
          }}
        >
          {/* 片段播完后用 <Freeze> 定格在最后一帧（hold 大于片段长度时） */}
          <Freeze frame={clipFrames - 1} active={frozen}>
            <Video
              src={staticFile(props.src ?? DEFAULT_FOOTAGE)}
              trimBefore={Math.round(from * fps)}
              trimAfter={Math.round(to * fps)}
              playbackRate={playbackRate}
              muted
              style={{ width: SOURCE.width, height: SOURCE.height, display: "block" }}
            />
          </Freeze>
          {props.children ? <div style={{ position: "absolute", inset: 0 }}>{props.children}</div> : null}
        </div>
      </div>
    </div>
  );
};

export const Footage: React.FC<FootageProps> = (props) => {
  const { fps } = useVideoConfig();
  const clipFrames = footageFrames(props.from, props.to, props.playbackRate ?? 1, fps);
  const total = Math.max(1, props.hold ?? clipFrames);
  return (
    <Sequence
      from={props.at ?? 0}
      durationInFrames={total}
      premountFor={fps}
      name={props.name ?? `Footage ${props.from}–${props.to}s`}
    >
      <FootageInner {...props} clipFrames={clipFrames} total={total} />
    </Sequence>
  );
};
