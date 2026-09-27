// 旁白绑定：把 narration.generated.ts（tts.py 生成）里的每条旁白变成"在某帧开始播放音频 + 同步字幕"。
// 场景时长由旁白长度推导：场景时长 = Σ 各 beat 的 max(画面最短时长, 旁白帧数 + 留白)。
import React from "react";
import { Audio } from "@remotion/media";
import { Sequence, staticFile, useVideoConfig } from "remotion";
import { Subtitle, SubtitleProps } from "./components/Subtitle";
import { NARRATION as GENERATED, NARRATION_ORDER } from "./narration.generated";

/** 一条旁白（字段与 tts.py 的输出一致；这里单独声明，不依赖生成文件里的类型名） */
export interface NarrationEntry {
  id: string;
  scene: string;
  text: string;
  src: string;
  seconds: number;
  /** ceil(seconds × FPS)，不含尾部留白 */
  frames: number;
}

export const NARRATION: Record<string, NarrationEntry> = GENERATED;
export { NARRATION_ORDER };

/** 每条旁白尾部留白（帧）：字幕在语音结束后多停这么久再淡出，也是两条旁白之间的最小呼吸 */
export const TAIL_PAD = 12;

/** 缺失的旁白：给 3 秒占位并在字幕里显眼地标出来，渲染时一眼能看到 */
const missing = (id: string): NarrationEntry => ({
  id,
  scene: "?",
  text: `[缺旁白 ${id}]`,
  src: "audio/placeholder.mp3",
  seconds: 3,
  frames: 90,
});

const warned = new Set<string>();

/** 取一条旁白（不存在时返回占位并在控制台警告一次） */
export const narration = (id: string): NarrationEntry => {
  const e = NARRATION[id];
  if (e) return e;
  if (!warned.has(id)) {
    warned.add(id);
    console.warn(`[narration] 找不到旁白 "${id}"，用 3 秒占位。先跑 tts.py 生成 narration.generated.ts。`);
  }
  return missing(id);
};

/** 这条旁白在时间线上要占的帧数 = 音频帧数 + TAIL_PAD */
export const clipFrames = (id: string): number => narration(id).frames + TAIL_PAD;

/** 一个 beat 的时长：max(画面最短时长, 这些旁白首尾相接所需帧数)；gap = 旁白之间额外间隔 */
export const beatFrames = (minFrames: number, ids: string[] = [], gap = 0): number => {
  const need = ids.reduce((s, id) => s + clipFrames(id), 0) + Math.max(0, ids.length - 1) * gap;
  return Math.max(minFrames, need);
};

/**
 * 把几条旁白首尾相接排好：返回每条的起始帧与结束帧。
 * const t = lineUp(["n03", "n04"], { start: 20, gap: 6 });
 * <NarrationClip id="n03" at={t.n03} /> ... 场景时长至少 t.end
 */
export const lineUp = (
  ids: string[],
  { start = 0, gap = 0 }: { start?: number; gap?: number } = {},
): Record<string, number> & { end: number } => {
  const out: Record<string, number> = {};
  let cur = start;
  ids.forEach((id, i) => {
    out[id] = cur;
    cur += clipFrames(id) + (i < ids.length - 1 ? gap : 0);
  });
  return Object.assign(out, { end: cur });
};

/** hook 形式：{ entry, frames（含留白）, audioFrames（纯音频） } */
export const useNarration = (id: string) => {
  const entry = narration(id);
  return { entry, frames: entry.frames + TAIL_PAD, audioFrames: entry.frames };
};

export interface NarrationClipProps {
  id: string;
  /** 在父时间线上的开始帧 */
  at: number;
  /** 关掉字幕（例如画面上已有同样的大字） */
  subtitle?: boolean;
  /** 字幕样式透传 */
  subtitleVariant?: SubtitleProps["variant"];
  subtitleBottom?: number;
  volume?: number;
}

/** 在 at 帧开始播放一条旁白，并同步显示字幕（字幕时长 = 音频帧数 + TAIL_PAD） */
export const NarrationClip: React.FC<NarrationClipProps> = ({
  id,
  at,
  subtitle = true,
  subtitleVariant,
  subtitleBottom,
  volume = 1,
}) => {
  const { fps } = useVideoConfig();
  const entry = narration(id);
  const total = entry.frames + TAIL_PAD;
  return (
    <Sequence from={at} durationInFrames={total} premountFor={fps} name={`旁白 ${id}`}>
      <Audio src={staticFile(entry.src)} volume={volume} />
      {subtitle ? (
        <Subtitle
          text={entry.text}
          endFrame={total}
          speechEndFrame={entry.frames}
          variant={subtitleVariant}
          bottom={subtitleBottom}
        />
      ) : null}
    </Sequence>
  );
};
