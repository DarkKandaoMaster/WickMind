// s18 掌握度怎么算，课程怎么换。
// ① 三枚胶囊（账号 / 学段 / 知识点）拼成一把钥匙，插进环形掌握度表（产品 Ring 样式，52 → 240 px）；
//    上方写出公式 m ← m + α ( o − m )（α：上课练习 0.8），下方数轴 0～100%，60% 处暖光虚线"解锁线"。
// ② 8% 墨点（看完动画后）、83% 小旗（本次答对 5/6），括号标出差距；墨点走完八成停在 68%，过 60% 时虚线一闪、
//    右侧锁弹开"2.1 信息与数据"；环同步从 8% 填到 68%。
// ③ 画面收起：中间引擎（小灯 + 齿轮）不动，文件夹 packs/k12-ai/ 像卡带一样被抽出，
//    虚线新文件夹 packs/data-structures/（大学本科 · 赛后计划）换入，小灯底座变色一下。
import React from "react";
import { AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { EASE_CAMERA, EASE_OUT, fadeIn, mix, progress, rise, stagger } from "../anim";
import { COLORS, FONT, PROFILES, SHADOW, hexA } from "../theme";
import { PaperBackground } from "../components/PaperBackground";
import { Mascot } from "../components/Mascot";
import { NarrationClip, clipFrames } from "../narration";

// ── 时间表 ────────────────────────────────────────────────
const VO1 = 15;
const T_CAPS = 14; // 三枚胶囊飞入（错峰 6）
const T_KEY = 50; // 拼成钥匙
const T_RING = 64; // 环 52 → 240
const T_INSERT = 92; // 钥匙插进环
const T_FORMULA = 128;
const T_ALPHA = T_FORMULA + 24;
const T_AXIS = 160;
const T_UNLOCKLINE = T_AXIS + 26;
const VO2 = VO1 + clipFrames("n35") + 6;
const T_DOT = VO2 + 6;
const T_FLAG = VO2 + 36;
const T_GAP = VO2 + 64;
const T_SLIDE = VO2 + 96; // 墨点滑行 48 帧
const SLIDE = 48;
const VO3 = VO2 + clipFrames("n36") + 8;
const T_OUT = VO3 - 10; // ①② 收起
const T_ENGINE = VO3 + 2;
const T_K12 = VO3 + 12;
const T_DS = VO3 + 34;
const T_PULL = VO3 + Math.round(clipFrames("n37") * 0.45);
const T_SWAP = T_PULL + 22;
const T_FLASH = T_SWAP + 26;
export const SCENE_18_DURATION = VO3 + clipFrames("n37") + 20 + 15;

const P2 = PROFILES.p2;
const RING = { x: 360, y: 470, size: 240, stroke: 22 };
const AX = { x0: 760, x1: 1620, y: 670 };
const ax = (p: number) => mix(AX.x0, AX.x1, p);
const M0 = 0.08;
const O = 5 / 6;
const M1 = M0 + 0.8 * (O - M0); // 0.68

const Ring: React.FC<{ value: number; size: number; stroke: number }> = ({ value, size, stroke }) => {
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  return (
    <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} style={{ rotate: "-90deg" }}>
      <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke={COLORS.border} strokeWidth={stroke} />
      {value > 0 ? (
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke={P2.primary} strokeWidth={stroke} strokeLinecap="round" strokeDasharray={`${(c * value).toFixed(2)} ${c.toFixed(2)}`} />
      ) : null}
    </svg>
  );
};

const PackFolder: React.FC<{ name: string; dots: string[]; dashed?: boolean; tag?: string; sub?: string }> = ({ name, dots, dashed, tag, sub }) => (
  <div style={{ position: "relative", width: 400, height: 210 }}>
    <svg width={400} height={210} viewBox="0 0 400 210" style={{ position: "absolute", inset: 0, overflow: "visible" }}>
      <path
        d="M6 30 Q6 12 24 12 H130 L154 34 H376 Q394 34 394 52 V192 Q394 204 380 204 H20 Q6 204 6 190 Z"
        fill={dashed ? hexA(COLORS.card, 0.7) : hexA(COLORS.glow, 0.5)}
        stroke={COLORS.ink}
        strokeWidth={3}
        strokeDasharray={dashed ? "12 10" : undefined}
        strokeLinejoin="round"
      />
    </svg>
    <div style={{ position: "absolute", left: 0, right: 0, top: 62, textAlign: "center", fontFamily: FONT.mono, fontSize: 30, fontWeight: 700, color: COLORS.ink }}>{name}</div>
    <div style={{ position: "absolute", left: 0, right: 0, top: 118, display: "flex", justifyContent: "center", alignItems: "center", gap: 14 }}>
      {dots.map((c, i) => (
        <span key={i} style={{ width: 22, height: 22, borderRadius: 11, backgroundColor: c, border: `2px solid ${COLORS.card}` }} />
      ))}
      {sub ? <span style={{ fontFamily: FONT.sans, fontSize: 26, fontWeight: 600, color: COLORS.ink2 }}>{sub}</span> : null}
    </div>
    {tag ? (
      <div style={{ position: "absolute", right: -14, top: -20, rotate: "6deg", padding: "4px 14px", borderRadius: 6, backgroundColor: COLORS.glowSoft, border: `2px solid ${COLORS.glowDeep}`, fontFamily: FONT.sans, fontSize: 24, fontWeight: 600, color: COLORS.glowDeep }}>
        {tag}
      </div>
    ) : null}
  </div>
);

const Gear: React.FC<{ size: number; angle: number }> = ({ size, angle }) => {
  const teeth = 10;
  const R = 50;
  const pts: string[] = [];
  for (let i = 0; i < teeth * 2; i++) {
    const a0 = (i / (teeth * 2)) * Math.PI * 2;
    const a1 = ((i + 1) / (teeth * 2)) * Math.PI * 2;
    const rr = i % 2 === 0 ? R : R - 8;
    pts.push(`${60 + rr * Math.cos(a0)},${60 + rr * Math.sin(a0)}`, `${60 + rr * Math.cos(a1)},${60 + rr * Math.sin(a1)}`);
  }
  return (
    <svg width={size} height={size} viewBox="0 0 120 120" style={{ rotate: `${angle}deg` }}>
      <polygon points={pts.join(" ")} fill={hexA(COLORS.ink, 0.08)} stroke={COLORS.ink2} strokeWidth={2.5} strokeLinejoin="round" />
      <circle cx="60" cy="60" r="16" fill="none" stroke={COLORS.ink2} strokeWidth={2.5} />
    </svg>
  );
};

export const Scene18: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  // ── ①② ──
  const out = 1 - progress(frame, T_OUT, 18, EASE_OUT);
  const ringGrow = spring({ frame: frame - T_RING, fps, config: { damping: 14, stiffness: 110 } });
  const ringSize = mix(52, RING.size, ringGrow);
  const slide = progress(frame, T_SLIDE, SLIDE, EASE_CAMERA);
  const m = mix(M0, M1, slide);
  const dotX = ax(m);
  const crossed = m >= 0.6;
  const crossAt = T_SLIDE + SLIDE * 0.72; // 约在 60% 处（仅用于闪光）
  const lineFlash = crossed ? Math.max(0, 1 - (frame - crossAt) / 20) : 0;
  const lockOpen = crossed ? spring({ frame: frame - crossAt, fps, config: { damping: 10, stiffness: 160 } }) : 0;
  const keyIn = progress(frame, T_KEY, 16);
  const insert = progress(frame, T_INSERT, 22, EASE_CAMERA);

  // 钥匙：拼在 (900, 380)，再插向环心
  const KEY = { x: mix(960, RING.x + 30, insert), y: mix(430, RING.y, insert), s: mix(1, 0.3, insert) };
  const caps = [
    { text: "账号", from: { x: -200, y: 380 } },
    { text: "学段", from: { x: 960, y: -120 } },
    { text: "知识点", from: { x: 960, y: 1200 } },
  ];

  // ── ③ ──
  const engineIn = spring({ frame: frame - T_ENGINE, fps, config: { damping: 14 } });
  const k12In = progress(frame, T_K12, 24, EASE_CAMERA);
  const pull = progress(frame, T_PULL, 22, EASE_CAMERA);
  const swap = progress(frame, T_SWAP, 26, EASE_CAMERA);
  const flash = frame >= T_FLASH ? Math.max(0, 1 - (frame - T_FLASH) / 24) : 0;
  const SLOT = { x: 960, y: 580 };
  const k12X = frame < T_PULL ? mix(-300, SLOT.x, k12In) : mix(SLOT.x, 470, pull);
  const dsX = mix(1450, SLOT.x, swap);
  const dsY = SLOT.y;
  const baseAfter: [string, string] = [COLORS.ink2, COLORS.ink];

  return (
    <AbsoluteFill>
      <PaperBackground tint="p2" glowAt={{ x: 400, y: 400 }} />

      {/* ─────────── ①② 掌握度 ─────────── */}
      {out > 0 ? (
        <AbsoluteFill style={{ opacity: out, scale: String(mix(0.92, 1, out)) }}>
          {/* 钥匙 */}
          {insert < 1 ? (
            <div style={{ position: "absolute", left: KEY.x, top: KEY.y, scale: String(KEY.s), opacity: 1 - progress(frame, T_INSERT + 16, 6) }}>
              {/* 钥匙头 */}
              <div style={{ position: "absolute", left: 250, top: -44, width: 88, height: 88, borderRadius: 44, border: `10px solid ${COLORS.glowDeep}`, backgroundColor: hexA(COLORS.glow, 0.25), opacity: keyIn }} />
              {/* 钥匙杆 */}
              <div style={{ position: "absolute", left: -330, top: -7, width: 590, height: 14, borderRadius: 7, backgroundColor: COLORS.glowDeep, opacity: keyIn }} />
              {/* 钥匙齿 */}
              <div style={{ position: "absolute", left: -330, top: 18, width: 30, height: 30, backgroundColor: COLORS.glowDeep, opacity: keyIn, borderRadius: 4 }} />
              <div style={{ position: "absolute", left: -270, top: 18, width: 22, height: 22, backgroundColor: COLORS.glowDeep, opacity: keyIn, borderRadius: 4 }} />
              {caps.map((c, i) => {
                const t = progress(frame, stagger(i, T_CAPS, 6), 30, EASE_CAMERA);
                const tx = [-330, -170, 0][i];
                const x = mix(c.from.x - KEY.x, tx, t);
                const y = mix(c.from.y - KEY.y, -24, t);
                return (
                  <div
                    key={c.text}
                    style={{
                      position: "absolute",
                      left: x,
                      top: y,
                      width: i === 2 ? 250 : 160,
                      height: 48,
                      borderRadius: 24,
                      backgroundColor: COLORS.card,
                      border: `3px solid ${COLORS.glowDeep}`,
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "center",
                      fontFamily: FONT.sans,
                      fontSize: 28,
                      fontWeight: 600,
                      color: COLORS.ink,
                      boxShadow: SHADOW.card,
                    }}
                  >
                    {c.text}
                  </div>
                );
              })}
            </div>
          ) : null}

          {/* 环形掌握度表 */}
          <div style={{ position: "absolute", left: RING.x - ringSize / 2, top: RING.y - ringSize / 2, opacity: fadeIn(frame, T_RING, 8) }}>
            <Ring value={frame >= T_INSERT + 10 ? m : 0} size={ringSize} stroke={Math.max(5, (RING.stroke * ringSize) / RING.size)} />
          </div>
          <div style={{ position: "absolute", left: RING.x - 120, width: 240, top: RING.y - 34, textAlign: "center", fontFamily: FONT.mono, fontSize: 56, fontWeight: 700, color: COLORS.ink, opacity: fadeIn(frame, T_INSERT + 12, 10) }}>
            {Math.round(m * 100)}%
          </div>
          <div style={{ position: "absolute", left: RING.x - 200, width: 400, top: RING.y + 150, textAlign: "center", fontFamily: FONT.sans, fontSize: 28, color: COLORS.muted, opacity: fadeIn(frame, T_INSERT + 16, 12) }}>
            本节掌握度
          </div>
          <div style={{ position: "absolute", left: RING.x - 200, width: 400, top: RING.y + 196, textAlign: "center", fontFamily: FONT.mono, fontSize: 40, fontWeight: 700, color: P2.primaryDeep, opacity: fadeIn(frame, T_SLIDE + SLIDE, 12) }}>
            8% → 68%
          </div>

          {/* 公式 */}
          <div style={{ position: "absolute", left: AX.x0, width: AX.x1 - AX.x0, top: 220, textAlign: "center", fontFamily: FONT.serif, fontSize: 76, color: COLORS.ink, whiteSpace: "nowrap", opacity: fadeIn(frame, T_FORMULA, 16), translate: `0px ${rise(frame, T_FORMULA, 22, 16)}px` }}>
            <span style={{ fontFamily: FONT.mono }}>m</span> ← <span style={{ fontFamily: FONT.mono }}>m</span> + <span style={{ color: COLORS.glowDeep, fontStyle: "italic" }}>α</span> ( <span style={{ fontFamily: FONT.mono }}>o</span> − <span style={{ fontFamily: FONT.mono }}>m</span> )
          </div>
          <div style={{ position: "absolute", left: AX.x0, width: AX.x1 - AX.x0, top: 340, display: "flex", justifyContent: "center", gap: 36, fontFamily: FONT.sans, fontSize: 26, color: COLORS.ink2, opacity: fadeIn(frame, T_ALPHA, 14) }}>
            <span>
              <b style={{ fontFamily: FONT.mono }}>m</b> 掌握度
            </span>
            <span>
              <b style={{ fontFamily: FONT.mono }}>o</b> 本次答对率
            </span>
            <span style={{ color: COLORS.glowDeep }}>
              <b style={{ fontFamily: FONT.serif, fontStyle: "italic" }}>α</b> 上课练习 0.8
            </span>
          </div>

          {/* 数轴 */}
          <svg width={1920} height={1080} style={{ position: "absolute", inset: 0, overflow: "visible", pointerEvents: "none" }}>
            <line x1={AX.x0} y1={AX.y} x2={mix(AX.x0, AX.x1, progress(frame, T_AXIS, 22))} y2={AX.y} stroke={COLORS.ink} strokeWidth={3} strokeLinecap="round" opacity={frame > T_AXIS ? 1 : 0} />
            {[0, 0.6, 1].map((p) => (
              <line key={p} x1={ax(p)} y1={AX.y - 10} x2={ax(p)} y2={AX.y + 10} stroke={COLORS.ink} strokeWidth={3} strokeLinecap="round" opacity={fadeIn(frame, T_AXIS + 16, 8)} />
            ))}
            {/* 解锁线 */}
            <line
              x1={ax(0.6)}
              y1={AX.y - 150}
              x2={ax(0.6)}
              y2={AX.y + 20}
              stroke={COLORS.glow}
              strokeWidth={4 + 4 * lineFlash}
              strokeDasharray="10 10"
              strokeLinecap="round"
              opacity={fadeIn(frame, T_UNLOCKLINE, 12)}
              style={{ filter: lineFlash > 0 ? `drop-shadow(0 0 ${10 * lineFlash}px ${COLORS.glow})` : undefined }}
            />
            {/* 差距括号（墨点 → 小旗） */}
            {frame >= T_GAP ? (
              <path
                d={`M ${ax(M0)} ${AX.y - 44} v -14 H ${ax(O)} v 14`}
                fill="none"
                stroke={COLORS.ink2}
                strokeWidth={2.5}
                strokeLinecap="round"
                strokeLinejoin="round"
                pathLength={1}
                strokeDasharray="1 1"
                strokeDashoffset={1 - progress(frame, T_GAP, 16)}
                opacity={1 - progress(frame, T_SLIDE + SLIDE + 30, 14)}
              />
            ) : null}
            {/* 走完八成（墨点下方） */}
            {frame >= T_SLIDE + SLIDE ? (
              <path
                d={`M ${ax(M0)} ${AX.y + 44} v 14 H ${ax(M1)} v -14`}
                fill="none"
                stroke={P2.primary}
                strokeWidth={3}
                strokeLinecap="round"
                strokeLinejoin="round"
                pathLength={1}
                strokeDasharray="1 1"
                strokeDashoffset={1 - progress(frame, T_SLIDE + SLIDE, 14)}
              />
            ) : null}
          </svg>
          {[
            { p: 0, t: "0%" },
            { p: 0.6, t: "60%" },
            { p: 1, t: "100%" },
          ].map((k) => (
            <div key={k.t} style={{ position: "absolute", left: ax(k.p) - 60, width: 120, top: AX.y + 72, textAlign: "center", fontFamily: FONT.mono, fontSize: 26, color: COLORS.muted, opacity: fadeIn(frame, T_AXIS + 16, 10) }}>
              {k.t}
            </div>
          ))}
          <div style={{ position: "absolute", left: ax(0.6) - 110, width: 220, top: AX.y - 196, textAlign: "center", fontFamily: FONT.sans, fontSize: 28, fontWeight: 600, color: COLORS.glowDeep, opacity: fadeIn(frame, T_UNLOCKLINE + 6, 12) }}>
            解锁线 60%
          </div>
          {/* 差距 / 八成 标签 */}
          <div style={{ position: "absolute", left: ax((M0 + O) / 2) - 80, width: 160, top: AX.y - 102, textAlign: "center", fontFamily: FONT.sans, fontSize: 26, color: COLORS.ink2, opacity: fadeIn(frame, T_GAP + 10, 10) * (1 - progress(frame, T_SLIDE + SLIDE + 30, 14)) }}>
            差距
          </div>
          <div style={{ position: "absolute", left: ax((M0 + M1) / 2) - 120, width: 240, top: AX.y + 64, textAlign: "center", fontFamily: FONT.sans, fontSize: 26, fontWeight: 600, color: P2.primaryDeep, opacity: fadeIn(frame, T_SLIDE + SLIDE + 8, 10) }}>
            走完八成
          </div>

          {/* 小旗 83% */}
          {frame >= T_FLAG ? (
            <div style={{ position: "absolute", left: ax(O) - 2, top: AX.y - 96, opacity: fadeIn(frame, T_FLAG, 10), translate: `0px ${(1 - progress(frame, T_FLAG, 16)) * -24}px` }}>
              <svg width={60} height={100} viewBox="0 0 60 100" style={{ overflow: "visible" }}>
                <line x1={2} y1={4} x2={2} y2={96} stroke={COLORS.ink} strokeWidth={3} strokeLinecap="round" />
                <path d="M3 6 L46 18 L3 32 Z" fill={P2.primary} stroke={P2.primaryDeep} strokeWidth={2} strokeLinejoin="round" />
              </svg>
              <div style={{ position: "absolute", left: -90, width: 190, top: -44, textAlign: "center", fontFamily: FONT.sans, fontSize: 26, fontWeight: 600, color: P2.primaryDeep, whiteSpace: "nowrap" }}>本次答对 5/6</div>
            </div>
          ) : null}
          {/* 墨点 */}
          {frame >= T_DOT ? (
            <>
              <div style={{ position: "absolute", left: dotX - 15, top: AX.y - 15, width: 30, height: 30, borderRadius: 15, backgroundColor: COLORS.ink, boxShadow: `0 0 0 6px ${hexA(COLORS.ink, 0.12)}`, scale: String(spring({ frame: frame - T_DOT, fps, config: { damping: 9 } })) }} />
              <div style={{ position: "absolute", left: ax(M0) - 100, width: 200, top: AX.y + 110, textAlign: "center", fontFamily: FONT.sans, fontSize: 26, color: COLORS.ink2, opacity: fadeIn(frame, T_DOT + 6, 10) * (1 - progress(frame, T_SLIDE, 10)) }}>
                看完动画后
              </div>
            </>
          ) : null}

          {/* 锁：2.1 信息与数据 */}
          <div style={{ position: "absolute", left: AX.x1 + 50, top: AX.y - 70, width: 200, display: "flex", flexDirection: "column", alignItems: "center", gap: 10, opacity: fadeIn(frame, T_FLAG + 10, 12) }}>
            <svg width={64} height={76} viewBox="0 0 46 54" style={{ overflow: "visible" }}>
              <path d={`M13 24 V${16 - 9 * lockOpen} C13 ${2 - 9 * lockOpen} 33 ${2 - 9 * lockOpen} 33 ${16 - 9 * lockOpen} V${24 - 12 * lockOpen}`} fill="none" stroke={lockOpen > 0.5 ? P2.primary : COLORS.ink} strokeWidth={4} strokeLinecap="round" />
              <rect x="5" y="23" width="36" height="28" rx="6" fill={lockOpen > 0.5 ? P2.primary : COLORS.ink} />
              <circle cx="23" cy="36" r="4" fill={COLORS.card} />
            </svg>
            <div style={{ fontFamily: FONT.sans, fontSize: 26, fontWeight: 600, color: lockOpen > 0.5 ? P2.primaryDeep : COLORS.muted, whiteSpace: "nowrap" }}>
              <span style={{ fontFamily: FONT.mono }}>2.1</span> 信息与数据
            </div>
          </div>
        </AbsoluteFill>
      ) : null}

      {/* ─────────── ③ 课程包可替换 ─────────── */}
      {frame >= T_ENGINE ? (
        <AbsoluteFill>
          {/* 引擎：齿轮 + 小灯 + 卡槽 */}
          <div style={{ position: "absolute", left: 960 - 170, top: 110, width: 340, height: 340, opacity: Math.min(1, engineIn * 1.5), scale: String(0.8 + 0.2 * engineIn) }}>
            <div style={{ position: "absolute", left: 20, top: 20 }}>
              <Gear size={300} angle={frame * 0.6} />
            </div>
            <div style={{ position: "absolute", left: 80, top: 60 }}>
              <Mascot size={180} baseColors={frame >= T_FLASH ? [interpolate(flash, [0, 1], [0, 1]) > 0.3 ? COLORS.glow : baseAfter[0], baseAfter[1]] : undefined} />
            </div>
          </div>
          <div style={{ position: "absolute", left: 0, right: 0, top: 462, textAlign: "center", fontFamily: FONT.serif, fontSize: 40, fontWeight: 600, color: COLORS.ink, opacity: fadeIn(frame, T_ENGINE + 6, 12) }}>
            WickMind 引擎
          </div>
          <div style={{ position: "absolute", left: SLOT.x - 230, top: SLOT.y - 10, width: 460, height: 236, borderRadius: 20, border: `3px dashed ${hexA(COLORS.ink, 0.35)}`, opacity: fadeIn(frame, T_ENGINE + 6, 12) }} />
          <div style={{ position: "absolute", left: SLOT.x - 230, width: 460, top: SLOT.y + 234, textAlign: "center", fontFamily: FONT.sans, fontSize: 24, color: COLORS.muted, opacity: fadeIn(frame, T_ENGINE + 6, 12) }}>
            课程包
          </div>

          {/* 旧：packs/k12-ai/ */}
          <div style={{ position: "absolute", left: k12X - 200, top: SLOT.y + 6, opacity: frame < T_PULL ? 1 : 1 - 0.45 * pull }}>
            <PackFolder name="packs/k12-ai/" dots={[PROFILES.p1.primary, PROFILES.p2.primary, PROFILES.p3.primary, PROFILES.p4.primary]} />
          </div>
          {/* 新：packs/data-structures/ */}
          <div style={{ position: "absolute", left: dsX - 200, top: dsY + 6, opacity: fadeIn(frame, T_DS, 14), translate: `${(1 - progress(frame, T_DS, 20)) * 60}px 0px` }}>
            <PackFolder name="packs/data-structures/" dots={[COLORS.ink2]} sub="大学本科" dashed tag="赛后计划" />
          </div>
          {/* 换入的一瞬：卡槽描一圈暖光 */}
          {flash > 0 ? (
            <div style={{ position: "absolute", left: SLOT.x - 230, top: SLOT.y - 10, width: 460, height: 240, borderRadius: 20, boxShadow: `0 0 0 ${6 * flash}px ${hexA(COLORS.glow, 0.5)}, 0 0 40px ${hexA(COLORS.glow, 0.6 * flash)}` }} />
          ) : null}
        </AbsoluteFill>
      ) : null}

      <NarrationClip id="n35" at={VO1} />
      <NarrationClip id="n36" at={VO2} />
      <NarrationClip id="n37" at={VO3} />
    </AbsoluteFill>
  );
};
