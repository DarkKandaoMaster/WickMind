// s11 小学低年级：听故事、按住说话（真机录屏）。
// A ×3 账号菜单切"小学低年级"→ 地图换成 sunrise 橙色 → 点 6.2；A 段末右下角小灯从 meadow 换脸成 sunrise
// B 原速 开场 + "正在画绘本"（生成约 49 s，硬切略去）→ C 原速 绘本《图片侦探》第 1 页（推近纸面）
// → D 原速 按住说话 → 松开发送（推近左栏底部，"本机识别"）→ E ×3 小灯回答 → F 原速"正在朗读"胶囊（"自动朗读"）。
import React from "react";
import { AbsoluteFill, useCurrentFrame } from "remotion";
import { COLORS, FONT, PROFILES, SHADOW, hexA } from "../theme";
import { EASE_OUT, fadeIn, fadeOut, progress } from "../anim";
import { PaperBackground } from "../components/PaperBackground";
import { Footage } from "../components/Footage";
import { Mascot } from "../components/Mascot";
import { NarrationClip, clipFrames } from "../narration";
import { LiveTag, Mark, layoutSegs, snapZoom, speedChips } from "./footage-kit";

const Z_BOOK = { x: 1425, y: 600, scale: 1.25 };
const Z_TALK = { x: 660, y: 900, scale: 1.5 };
const Z_CHAT = { x: 640, y: 720, scale: 1.3 };
const Z_READ = { x: 500, y: 885, scale: 1.6 };
// 按住说话按钮贴着底片最下沿，满屏时会被字幕压住：D 段把底片收进一张居中的纸（下方留出字幕区）
const TALK_BOX = { x: 180, y: 24, width: 1560, height: 878 };

const SEGS = layoutSegs([
  { from: 202.7, to: 210.1, playbackRate: 3, name: "A 切学段 ×3" },
  { from: 239.0, to: 241.0, join: "cut", name: "B 开场 + 画绘本" },
  { from: 258.8, to: 263.8, zoom: [{ ...Z_BOOK, fromFrame: 4, toFrame: 36 }], name: "C 绘本第 1 页" },
  { from: 272.0, to: 278.6, zoom: [snapZoom(Z_BOOK.x, Z_BOOK.y, Z_BOOK.scale), { ...Z_TALK, fromFrame: 4, toFrame: 38 }], move: [{ ...TALK_BOX, fromFrame: 4, toFrame: 38 }], mat: 8, name: "D 按住说话" },
  { from: 279.6, to: 287.2, playbackRate: 3, zoom: [snapZoom(Z_TALK.x, Z_TALK.y, Z_TALK.scale), { ...Z_CHAT, fromFrame: 4, toFrame: 30 }], box: TALK_BOX, move: [{ x: 0, y: 0, width: 1920, height: 1080, fromFrame: 4, toFrame: 30 }], mat: 8, name: "E 回答 ×3" },
  { from: 289.0, to: 291.0, zoom: [snapZoom(Z_CHAT.x, Z_CHAT.y, Z_CHAT.scale), { ...Z_READ, fromFrame: 2, toFrame: 26 }], name: "F 自动朗读" },
]);
const [A, B, C, D, , F] = SEGS;

const N21 = 15;
const N22 = Math.max(C.at + 10, N21 + clipFrames("n21") + 2);
const N23 = Math.max(D.at + 60, N22 + clipFrames("n22") + 4);
export const SCENE_11_DURATION = Math.max(F.end, N23 + clipFrames("n23") + 15);

/** 右下角小灯：A 段末从 meadow（小学高年级）换脸到 sunrise（小学低年级），底座绿 → 橙，停到 B 段结束 */
const MascotSwap: React.FC = () => {
  const frame = useCurrentFrame();
  const t0 = A.end - 16;
  const o = Math.min(fadeIn(frame, A.at + 36, 12), fadeOut(frame, B.end, 10));
  if (o <= 0) return null;
  const k = progress(frame, t0, 18, EASE_OUT); // 0 = meadow, 1 = sunrise
  const pop = 1 + 0.08 * Math.sin(Math.PI * k);
  const size = 150;
  return (
    <div style={{ position: "absolute", right: 90, bottom: 180, width: 220, opacity: o, display: "flex", flexDirection: "column", alignItems: "center" }}>
      <div style={{ position: "relative", width: size, height: size, scale: String(pop) }}>
        <div style={{ position: "absolute", inset: 0, opacity: 1 - k }}>
          <Mascot profile="p2" size={size} />
        </div>
        <div style={{ position: "absolute", inset: 0, opacity: k }}>
          <Mascot profile="p1" size={size} />
        </div>
      </div>
      <div
        style={{
          marginTop: 14,
          padding: "6px 16px",
          borderRadius: 999,
          backgroundColor: COLORS.card,
          border: `1px solid ${hexA(k > 0.5 ? PROFILES.p1.primary : PROFILES.p2.primary, 0.5)}`,
          boxShadow: SHADOW.card,
          fontFamily: FONT.sans,
          fontSize: 24,
          fontWeight: 500,
          color: k > 0.5 ? PROFILES.p1.primaryDeep : PROFILES.p2.primaryDeep,
          whiteSpace: "nowrap",
        }}
      >
        {k > 0.5 ? PROFILES.p1.label : PROFILES.p2.label}
      </div>
    </div>
  );
};

export const Scene11: React.FC = () => (
  <AbsoluteFill>
    <PaperBackground tint="p1" />
    {SEGS.map((s) => (
      <Footage key={s.name} {...s} hold={s === F ? SCENE_11_DURATION - s.at : s.len} />
    ))}

    <MascotSwap />
    <Mark seg={D} rect={{ x: 447, y: 954, w: 440, h: 56 }} label="本机识别" side="top" from={D.at + 40} to={D.end} />
    <Mark seg={F} rect={{ x: 378, y: 866, w: 244, h: 44 }} label="自动朗读" side="right" from={F.at + 26} to={SCENE_11_DURATION} />

    <LiveTag chips={[{ text: "生成约 49 s · 已略去", from: B.at, to: B.end, tone: "plain" }, ...speedChips(SEGS)]} />
    <NarrationClip id="n21" at={N21} />
    <NarrationClip id="n22" at={N22} />
    <NarrationClip id="n23" at={N23} />
  </AbsoluteFill>
);
