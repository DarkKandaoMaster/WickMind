// s04 差别写在课程包里；讲解之外还有一张纸。
// A：四个学段小灯跳进文件夹 packs/k12-ai/ → 展开成四张文件卡 → pack.yaml 放大，逐行写出四个学段的步骤；
//    光标在 p1 行闪两下、右侧 sunrise 小灯同步眨眼（"改配置就能换"），旁边一段"代码里写学段"被划掉。
// B：切到桌面色，中央滑入一张纸；五张真实产物截帧（动画 / 练习 / 编程 / 绘本 / 课件）像扑克牌一样依次落下，
//    纸左上角的模态名随之切换；最后错落成一摞，动画那张回到最上面。
import React from "react";
import { AbsoluteFill, interpolate, random, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { EASE_CAMERA, EASE_OUT, fadeIn, mix, progress, rise, stagger } from "../anim";
import { COLORS, FONT, PROFILES, ProfileId, SHADOW, hexA } from "../theme";
import { PaperBackground } from "../components/PaperBackground";
import { Mascot } from "../components/Mascot";
import { Still, STILL_CROPS } from "../components/Still";
import { NarrationClip, clipFrames } from "../narration";

// ── 时间表 ────────────────────────────────────────────────
const VO1 = 15;
const T_FOLDER = 4;
const T_JUMP = 12; // 小灯依次跳进文件夹（每只 5 帧错峰，34 帧）
const T_FAN = 58; // 文件夹展开成四张卡
const T_FOCUS = 92; // pack.yaml 放大
const T_ROWS = 114; // 逐行（每行 13 帧）
const T_CURSOR = T_ROWS + 4 * 13 + 4; // 光标闪两下
const T_STRIKE = T_CURSOR + 10;
const T_OUT = VO1 + clipFrames("n07") + 10; // A 段退场
const T_PAPER = T_OUT + 8;
const VO2 = T_OUT + 14;
const T_CARDS = VO2 + 36; // 第一张截帧落下
const CARD_STEP = 26;
const T_RESTACK = T_CARDS + 5 * CARD_STEP + 6; // 动画那张回到最上面
export const SCENE_04_DURATION = Math.max(VO2 + clipFrames("n08"), T_RESTACK + 40) + 20 + 15;

const FILES = ["pack.yaml", "syllabus.yaml", "docs/", "prompts/"];
const ROWS: { id: ProfileId; steps: string }[] = [
  { id: "p1", steps: "听故事 → 小练习 → 小结" },
  { id: "p2", steps: "讲一讲 → 看动画 → 闯关练习 → 小结" },
  { id: "p3", steps: "讲一讲 → 看动画 → 练习 → 小结" },
  { id: "p4", steps: "讲一讲 → 写代码 → 练习 → 小结" },
];
const THUMBS: { t: number; key: string; label: string }[] = [
  { t: 95, key: "95", label: "动画" },
  { t: 172, key: "172", label: "练习" },
  { t: 352, key: "352", label: "编程" },
  { t: 261, key: "261", label: "绘本" },
  { t: 398, key: "398", label: "课件" },
];

const LINE = { stroke: COLORS.ink, strokeWidth: 3, strokeLinecap: "round", strokeLinejoin: "round" } as const;

const FolderIcon: React.FC<{ w: number; open?: number }> = ({ w, open = 0 }) => (
  <svg width={w} height={w * 0.74} viewBox="0 0 200 148" style={{ overflow: "visible" }}>
    <path d="M8 22 Q8 10 20 10 H72 L88 26 H180 Q192 26 192 38 V134 Q192 144 182 144 H18 Q8 144 8 134 Z" fill={hexA(COLORS.glow, 0.55)} {...LINE} />
    <path
      d={`M8 ${50 + 20 * open} Q8 ${44 + 20 * open} 16 ${44 + 20 * open} H184 Q192 ${44 + 20 * open} 192 ${50 + 20 * open} V134 Q192 144 182 144 H18 Q8 144 8 134 Z`}
      fill={COLORS.glow}
      {...LINE}
    />
  </svg>
);

const FileCard: React.FC<{ name: string }> = ({ name }) => (
  <div
    style={{
      width: 250,
      height: 310,
      borderRadius: 10,
      backgroundColor: COLORS.card,
      border: `3px solid ${COLORS.ink}`,
      boxShadow: SHADOW.pop,
      padding: "26px 24px",
      display: "flex",
      flexDirection: "column",
      gap: 14,
    }}
  >
    <div style={{ fontFamily: FONT.mono, fontSize: 28, fontWeight: 700, color: COLORS.ink }}>{name}</div>
    {[0.9, 0.7, 0.85, 0.5, 0.75].map((w, i) => (
      <div key={i} style={{ height: 8, width: `${w * 100}%`, borderRadius: 4, backgroundColor: hexA(COLORS.ink, 0.14) }} />
    ))}
  </div>
);

export const Scene04: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const outA = 1 - progress(frame, T_OUT, 14, EASE_OUT);
  const desk = progress(frame, T_OUT, 16);

  // ── A 段 ──
  const folderIn = fadeIn(frame, T_FOLDER, 12);
  const folderOut = 1 - progress(frame, T_FAN, 16);
  const fan = spring({ frame: frame - T_FAN, fps, config: { damping: 14, stiffness: 120 } });
  const focus = progress(frame, T_FOCUS, 24, EASE_CAMERA);
  const FOLDER = { x: 960, y: 500 };

  const blink = (f: number) => (f >= T_CURSOR && f < T_CURSOR + 32 ? Math.floor((f - T_CURSOR) / 8) % 2 === 0 : false);
  const squash = interpolate((frame - T_CURSOR) % 16, [0, 4, 8], [1, 0.82, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  const eyeBlink = frame >= T_CURSOR && frame < T_CURSOR + 32 ? squash : 1;
  const strike = progress(frame, T_STRIKE, 14);

  // ── B 段 ──
  const paperIn = progress(frame, T_PAPER, 24, EASE_CAMERA);
  const PAPER = { x: 450, y: 110, w: 1020, h: 800 };
  const TW = 840;
  const TH = TW * (570 / 913);
  const landed = THUMBS.map((_, i) => frame >= T_CARDS + i * CARD_STEP + 16);
  const lastLanded = landed.lastIndexOf(true);
  const restack = progress(frame, T_RESTACK, 22, EASE_CAMERA);
  const headerLabel = frame >= T_RESTACK + 11 ? THUMBS[0].label : lastLanded >= 0 ? THUMBS[lastLanded].label : "";
  const headerKey = frame >= T_RESTACK + 11 ? "re" : String(lastLanded);
  const headerSince = frame >= T_RESTACK + 11 ? frame - T_RESTACK - 11 : T_CARDS + lastLanded * CARD_STEP + 16 > frame ? 0 : frame - (T_CARDS + lastLanded * CARD_STEP + 16);

  return (
    <AbsoluteFill>
      <PaperBackground glowAt={{ x: 960, y: 420 }} glowStrength={0.7} />
      <AbsoluteFill style={{ backgroundColor: COLORS.desk, opacity: desk }} />

      {/* ─────────── A 段：课程包 ─────────── */}
      {outA > 0 ? (
        <AbsoluteFill style={{ opacity: outA }}>
          {/* 文件夹 */}
          <div
            style={{
              position: "absolute",
              left: FOLDER.x - 150,
              top: FOLDER.y - 111,
              opacity: folderIn * folderOut,
              scale: String(1 + 0.06 * Math.sin(progress(frame, T_JUMP + 20, 20) * Math.PI)),
            }}
          >
            <FolderIcon w={300} open={progress(frame, T_FAN - 6, 10)} />
          </div>
          <div
            style={{
              position: "absolute",
              left: 0,
              right: 0,
              top: FOLDER.y + 140,
              textAlign: "center",
              fontFamily: FONT.mono,
              fontSize: 40,
              fontWeight: 700,
              color: COLORS.ink,
              opacity: folderIn * (1 - progress(frame, T_FOCUS, 14)),
            }}
          >
            packs/k12-ai/
          </div>

          {/* 四个小灯跳进文件夹 */}
          {(["p1", "p2", "p3", "p4"] as ProfileId[]).map((p, i) => {
            const t = progress(frame, stagger(i, T_JUMP, 5), 20, EASE_CAMERA);
            if (t >= 1) return null;
            const sx = 330 + i * 420;
            const x = mix(sx, FOLDER.x, t);
            const y = mix(610, FOLDER.y - 10, t) - Math.sin(t * Math.PI) * 180;
            const s = mix(0.8, 0.25, t);
            return (
              <div key={p} style={{ position: "absolute", left: x - 85, top: y - 85, scale: String(s), opacity: 1 - progress(frame, stagger(i, T_JUMP, 5) + 14, 6) }}>
                <Mascot profile={p} size={170} aura={false} />
              </div>
            );
          })}

          {/* 四张文件卡扇形展开 → pack.yaml 放大 */}
          {frame >= T_FAN
            ? FILES.map((name, i) => {
                const isPack = i === 0;
                const fx = FOLDER.x + (i - 1.5) * 290 * fan;
                const fy = FOLDER.y - 20 + Math.abs(i - 1.5) * 26 * fan;
                const rot = (i - 1.5) * 7 * fan;
                const op = Math.min(1, fan * 2) * (isPack ? 1 : 1 - focus);
                if (isPack && focus > 0) return null;
                return (
                  <div key={name} style={{ position: "absolute", left: fx - 125, top: fy - 155, rotate: `${rot}deg`, opacity: op, scale: String(0.6 + 0.4 * Math.min(1, fan)) }}>
                    <FileCard name={name} />
                  </div>
                );
              })
            : null}

          {/* pack.yaml 大卡 */}
          {focus > 0 ? (
            <div
              style={{
                position: "absolute",
                left: mix(FOLDER.x - 435 - 125, 170, focus),
                top: mix(FOLDER.y - 20 - 155 + 39, 180, focus),
                width: mix(250, 1230, focus),
                height: mix(310, 470, focus),
                rotate: `${mix(-10.5, 0, focus)}deg`,
                borderRadius: 12,
                backgroundColor: COLORS.card,
                border: `3px solid ${COLORS.ink}`,
                boxShadow: SHADOW.paper,
                padding: "30px 44px",
                overflow: "hidden",
              }}
            >
              <div style={{ display: "flex", alignItems: "baseline", gap: 18, marginBottom: 24 }}>
                <span style={{ fontFamily: FONT.mono, fontSize: 32, fontWeight: 700, color: COLORS.ink }}>pack.yaml</span>
                <span style={{ fontFamily: FONT.mono, fontSize: 24, color: COLORS.muted, opacity: fadeIn(frame, T_ROWS - 8, 12) }}>packs/k12-ai/</span>
              </div>
              {ROWS.map((r, i) => {
                const at = T_ROWS + i * 13;
                const prof = PROFILES[r.id];
                return (
                  <div
                    key={r.id}
                    style={{
                      display: "flex",
                      alignItems: "center",
                      gap: 18,
                      height: 76,
                      borderTop: i === 0 ? undefined : `1px solid ${COLORS.borderSoft}`,
                      opacity: fadeIn(frame, at, 10),
                      translate: `${(1 - progress(frame, at, 16)) * 20}px 0px`,
                      whiteSpace: "nowrap",
                    }}
                  >
                    <span style={{ width: 18, height: 18, borderRadius: 9, backgroundColor: prof.primary, flexShrink: 0 }} />
                    <span style={{ fontFamily: FONT.mono, fontSize: 30, fontWeight: 700, color: prof.primaryDeep, width: 44 }}>{r.id}</span>
                    <span style={{ fontFamily: FONT.sans, fontSize: 30, fontWeight: 600, color: COLORS.ink, width: 190 }}>{prof.label}</span>
                    <span style={{ fontFamily: FONT.sans, fontSize: 30, color: COLORS.ink2 }}>
                      {r.steps}
                      {i === 0 ? (
                        <span style={{ display: "inline-block", width: 4, height: 34, marginLeft: 6, translate: "0px 6px", backgroundColor: COLORS.glowDeep, opacity: blink(frame) ? 1 : 0 }} />
                      ) : null}
                    </span>
                  </div>
                );
              })}
            </div>
          ) : null}

          {/* 右侧：sunrise 小灯眨眼 + "改配置就能换" */}
          <div
            style={{
              position: "absolute",
              left: 1470,
              top: 210,
              width: 300,
              display: "flex",
              flexDirection: "column",
              alignItems: "center",
              gap: 18,
              opacity: fadeIn(frame, T_CURSOR - 10, 12),
              translate: `0px ${rise(frame, T_CURSOR - 10, 20, 16)}px`,
            }}
          >
            <div style={{ scale: `1 ${eyeBlink}`, transformOrigin: "50% 80%" }}>
              <Mascot profile="p1" size={150} />
            </div>
            <div style={{ fontFamily: FONT.serif, fontSize: 44, fontWeight: 600, color: COLORS.ink, whiteSpace: "nowrap" }}>改配置就能换</div>
          </div>

          {/* 被划掉的"代码里写学段" */}
          <div
            style={{
              position: "absolute",
              left: 170,
              top: 700,
              display: "flex",
              alignItems: "center",
              gap: 30,
              opacity: fadeIn(frame, T_STRIKE - 12, 10),
            }}
          >
            <div
              style={{
                position: "relative",
                padding: "14px 26px",
                borderRadius: 10,
                backgroundColor: hexA(COLORS.muted, 0.14),
                border: `2px solid ${hexA(COLORS.muted, 0.4)}`,
                fontFamily: FONT.mono,
                fontSize: 28,
                color: COLORS.muted,
                whiteSpace: "nowrap",
              }}
            >
              if grade == "小学": ...
              <div style={{ position: "absolute", left: 14, top: "50%", height: 4, borderRadius: 2, width: `calc(${strike} * (100% - 28px))`, backgroundColor: COLORS.danger }} />
            </div>
            <div style={{ fontFamily: FONT.sans, fontSize: 30, fontWeight: 600, color: COLORS.ink2, opacity: strike }}>代码里不写学段</div>
          </div>
        </AbsoluteFill>
      ) : null}

      {/* ─────────── B 段：桌上一张纸 ─────────── */}
      {frame >= T_PAPER ? (
        <>
          <div
            style={{
              position: "absolute",
              left: PAPER.x,
              top: PAPER.y + (1 - paperIn) * 900,
              width: PAPER.w,
              height: PAPER.h,
              borderRadius: 6,
              backgroundColor: COLORS.card,
              boxShadow: SHADOW.paper,
            }}
          >
            <div style={{ position: "absolute", left: 56, top: 40, height: 50, display: "flex", alignItems: "center", gap: 14 }}>
              <span
                key={headerKey}
                style={{
                  fontFamily: FONT.serif,
                  fontSize: 38,
                  fontWeight: 500,
                  color: COLORS.muted,
                  opacity: headerLabel ? fadeIn(headerSince, 0, 8) : 0,
                  translate: `0px ${headerLabel ? (1 - progress(headerSince, 0, 10)) * 10 : 0}px`,
                }}
              >
                {headerLabel}
              </span>
            </div>
            <div style={{ position: "absolute", left: 56, right: 56, top: 104, height: 1, backgroundColor: COLORS.borderSoft }} />
          </div>

          {/* 五张截帧 */}
          {THUMBS.map((th, i) => {
            const at = T_CARDS + i * CARD_STEP;
            if (frame < at) return null;
            const d = progress(frame, at, 18, EASE_OUT);
            const r0 = (random(`s04-rot-${i}`) - 0.5) * 16;
            const restRot = i === 0 ? -1.2 : (random(`s04-rest-${i}`) - 0.5) * 5;
            const restDx = i === 0 ? 0 : (random(`s04-dx-${i}`) - 0.5) * 50;
            const restDy = i === 0 ? 0 : (random(`s04-dy-${i}`) - 0.5) * 24;
            let lift = 0;
            if (i === 0) lift = -Math.sin(restack * Math.PI) * 70;
            const cx = PAPER.x + PAPER.w / 2 + restDx;
            const cy = PAPER.y + 138 + TH / 2 + 30 + restDy;
            return (
              <div
                key={th.key}
                style={{
                  position: "absolute",
                  left: cx - TW / 2 + (i === 0 ? Math.sin(restack * Math.PI) * 60 : 0),
                  top: cy - TH / 2 + (1 - d) * -760 + lift,
                  rotate: `${mix(r0, restRot, d)}deg`,
                  zIndex: i === 0 && restack > 0.5 ? 10 : i,
                  borderRadius: 6,
                  overflow: "hidden",
                  border: `1px solid ${COLORS.border}`,
                  boxShadow: SHADOW.pop,
                  opacity: Math.min(1, d * 3),
                }}
              >
                <Still t={th.t} crop={STILL_CROPS[th.key]} width={TW} />
              </div>
            );
          })}
        </>
      ) : null}

      <NarrationClip id="n07" at={VO1} />
      <NarrationClip id="n08" at={VO2} />
    </AbsoluteFill>
  );
};
