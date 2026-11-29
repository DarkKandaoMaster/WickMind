// 图片是由小格子拼成的（小学低年级，kid 画风）：照片一路放大变成像素 → 电脑只认数字 → 黑白笑脸 ↔ 0/1 串 → 彩色要几个数字 → 总结。
import React from "react";
import { Img, staticFile, useCurrentFrame } from "remotion";
import { EASE_CAMERA, EASE_OUT, mix, progress } from "../base/anim";
import { FONT } from "../base/theme";
import { VideoFrame } from "../components/Frame";
import { Arrow, Card, Chip, Em, Show, Txt } from "../components/Kit";
import { Summary } from "../components/Summary";
import { PINK, SMILE } from "./data.generated";
import { K, TL } from "./timeline";

export const TOTAL = TL.total;
const EMO: React.CSSProperties = { fontFamily: '"Apple Color Emoji", "Segoe UI Emoji", sans-serif', lineHeight: 1 };

// ── 放大的照片 ──
const FW = 1140;
const FH = 760;
const FX = 390;
const FY = 100;
const OX = 0.589 * FW; // 放大中心：花
const OY = 0.625 * FH;
const CW = FW / 96; // 低分辨率图一格在原尺寸下的宽

const zoomAt = (f: number) => {
  let s = 1;
  s = mix(s, 2.6, progress(f, K.zoom1, 40, EASE_CAMERA));
  s = mix(s, 6, progress(f, K.zoom2, 34, EASE_CAMERA));
  s = mix(s, 9, progress(f, K.zoom3, 30, EASE_CAMERA));
  s = mix(s, 15, progress(f, K.squares, 40, EASE_CAMERA));
  return s;
};

const Photo: React.FC = () => {
  const f = useCurrentFrame();
  const S = zoomAt(f);
  const pix = progress(f, K.zoom3 + 6, 30); // 清晰图 → 像素图
  const grid = progress(f, K.squares + 10, 20);
  const cell = CW * S;
  const off = (o: number) => (((o - o * S) % cell) + cell) % cell;
  // 花所在的那一格（高亮"一种颜色"）
  const kx = Math.floor(OX / CW);
  const ky = Math.floor(OY / CW);
  const hx = OX + (kx * CW - OX) * S;
  const hy = OY + (ky * CW - OY) * S;
  const hl = progress(f, K.one, 12, EASE_OUT);
  const img: React.CSSProperties = { position: "absolute", inset: 0, width: FW, height: FH, transform: `scale(${S})`, transformOrigin: `${OX}px ${OY}px` };
  return (
    <Show from={K.photo} to={K.photoOut}>
      <div
        style={{
          position: "absolute",
          left: FX - 10,
          top: FY - 10,
          width: FW + 20,
          height: FH + 20,
          borderRadius: 30,
          background: "#FFFFFF",
          boxShadow: "0 10px 0 #E3D7BB, 0 24px 40px rgba(60,40,20,0.15)",
        }}
      />
      <div style={{ position: "absolute", left: FX, top: FY, width: FW, height: FH, overflow: "hidden", borderRadius: 22 }}>
        <Img src={staticFile("img/pixels-p1-photo.jpg")} style={{ ...img, objectFit: "cover" }} />
        <Img src={staticFile("img/pixels-p1-low.png")} style={{ ...img, imageRendering: "pixelated", opacity: pix }} />
        <div
          style={{
            position: "absolute",
            inset: 0,
            opacity: grid * 0.9,
            backgroundImage: "linear-gradient(90deg, rgba(255,255,255,0.85) 3px, transparent 3px), linear-gradient(0deg, rgba(255,255,255,0.85) 3px, transparent 3px)",
            backgroundSize: `${cell}px ${cell}px`,
            backgroundPosition: `${off(OX) - 1.5}px 0px, 0px ${off(OY) + 1.5}px`,
          }}
        />
        {f >= K.one ? (
          <div
            style={{
              position: "absolute",
              left: hx - 4,
              top: hy - 4,
              width: cell + 8,
              height: cell + 8,
              border: "9px solid #FFFFFF",
              borderRadius: 10,
              boxShadow: "0 0 0 5px #D65A4C, 0 0 30px rgba(0, 0, 0, 0.35)",
              opacity: hl,
              transform: `scale(${mix(1.4, 1, hl)})`,
            }}
          />
        ) : null}
        {f >= K.name ? (
          <div style={{ position: "absolute", left: hx + cell / 2, top: hy - 110, opacity: progress(f, K.name, 10) }}>
            <Chip x={0} y={0} cx tone="plain" size={58}>
              像素
            </Chip>
          </div>
        ) : null}
      </div>
      <Show from={K.zoom1} to={K.squares} rise={8}>
        <Chip x={960} y={40} cx tone="plain" size={44}>
          🔍 放大 × {Math.round(S * 10) / 10}
        </Chip>
      </Show>
      <Show from={K.one} to={K.photoOut} rise={8}>
        <Chip x={960} y={40} cx tone="plain" size={44}>
          每个小方格：只有一种颜色
        </Chip>
      </Show>
      <Show from={K.many} to={K.photoOut} rise={8}>
        <Chip x={960} y={790} cx tone="accent" size={46}>
          一张照片：上百万个像素
        </Chip>
      </Show>
    </Show>
  );
};

const NumbersOnly: React.FC = () => (
  <Show from={K.numOnly} to={K.numOut}>
    <Card x={360} y={200} w={560} h={440} tone="red" pad={0}>
      <div style={{ ...EMO, position: "absolute", left: 0, right: 0, top: 60, textAlign: "center", fontSize: 150 }}>🎨</div>
      <Txt cx={262} y={260} size={56} weight={900} width={524}>
        颜色？不认识 ✗
      </Txt>
    </Card>
    <Card x={1000} y={200} w={560} h={440} tone="green" pad={0}>
      <div style={{ position: "absolute", left: 0, right: 0, top: 50, textAlign: "center", fontSize: 140, fontWeight: 900, color: "#3A9A49", letterSpacing: "0.1em" }}>
        0 1 2
      </div>
      <Txt cx={262} y={260} size={56} weight={900} width={524}>
        数字！认识 ✓
      </Txt>
    </Card>
    <Show from={K.numHow} rise={8}>
      <Chip x={960} y={700} cx tone="accent" size={50}>
        怎么办？
      </Chip>
    </Show>
  </Show>
);

// ── 笑脸 ↔ 0 / 1 ──
const C = 72;
const GL = 300; // 左格子
const GR = 1050; // 右数字
const GY = 150;
const FILL_STEP = 2;

const Grids: React.FC = () => {
  const f = useCurrentFrame();
  const appear = progress(f, K.grids, 16, EASE_OUT);
  const bounce = f >= K.smile ? Math.abs(Math.sin(((f - K.smile) / 10) * Math.PI)) * 16 * (1 - progress(f, K.smile + 26, 14)) : 0;
  const cells: React.ReactNode[] = [];
  const nums: React.ReactNode[] = [];
  for (let r = 0; r < 8; r++)
    for (let c = 0; c < 8; c++) {
      const k = r * 8 + c;
      const bit = SMILE[r][c] === "1";
      const t = K.fill + k * FILL_STEP;
      const written = f >= t;
      // 左格子：第一次一格一格画；"反过来"时清空；"把一涂黑"时 1 的格子重新涂黑
      let black = bit && written;
      if (f >= K.rev) black = bit && f >= K.paint1 + Math.floor((k * 40) / 64);
      const flash = f >= t && f < t + 6;
      const zeroFlash = !bit && f >= K.paint0 && f < K.paint0 + 22;
      cells.push(
        <div
          key={`c${k}`}
          style={{
            position: "absolute",
            left: GL + c * C,
            top: GY + r * C - bounce,
            width: C,
            height: C,
            boxSizing: "border-box",
            border: "2px solid #D9CDB3",
            background: black ? "#2B2340" : zeroFlash ? "#FFF1C7" : flash && f < K.rev ? "#FFE48A" : "#FFFFFF",
          }}
        />,
      );
      const fresh = progress(f, t, 6, EASE_OUT);
      const readHi = f >= K.read && f < K.smile && ((bit && f >= K.paint1) || (!bit && f >= K.paint0));
      nums.push(
        <div
          key={`n${k}`}
          style={{
            position: "absolute",
            left: GR + c * C,
            top: GY + r * C,
            width: C,
            height: C,
            boxSizing: "border-box",
            border: "2px solid #D9CDB3",
            background: readHi ? (bit ? "#FFE3DF" : "#F7F3EA") : "#FFFFFF",
            display: "grid",
            placeItems: "center",
            fontFamily: FONT.sans,
            fontSize: 44,
            fontWeight: 900,
            color: bit ? "#D65A4C" : "#B3AABF",
            opacity: written ? 1 : 0,
            transform: `scale(${mix(1.5, 1, fresh)})`,
          }}
        >
          {bit ? 1 : 0}
        </div>,
      );
    }
  const strP = progress(f, K.string, 16);
  return (
    <Show from={K.grids} to={K.gridsOut}>
      <div style={{ position: "absolute", inset: 0, opacity: appear }}>
        <div style={{ position: "absolute", left: GL - 14, top: GY - 14 - bounce, width: 8 * C + 28, height: 8 * C + 28, borderRadius: 24, background: "#FFFFFF", boxShadow: "0 7px 0 #E3D7BB" }} />
        <div style={{ position: "absolute", left: GR - 14, top: GY - 14, width: 8 * C + 28, height: 8 * C + 28, borderRadius: 24, background: "#FFFFFF", boxShadow: "0 7px 0 #E3D7BB" }} />
        {cells}
        {nums}
      </div>
      <Show from={K.black} to={K.rev} rise={8}>
        <div style={{ position: "absolute", left: 0, right: 0, top: 40, display: "flex", justifyContent: "center", gap: 40, fontFamily: FONT.sans, fontSize: 44, fontWeight: 900, color: "#2B2340" }}>
          <span style={{ display: "flex", alignItems: "center", gap: 14 }}>
            <span style={{ width: 50, height: 50, background: "#2B2340", borderRadius: 8, display: "inline-block" }} /> 涂黑 = <span style={{ color: "#D65A4C" }}>1</span>
          </span>
          {f >= K.white ? (
            <span style={{ display: "flex", alignItems: "center", gap: 14, opacity: progress(f, K.white, 10) }}>
              <span style={{ width: 46, height: 46, background: "#FFFFFF", border: "3px solid #D9CDB3", borderRadius: 8, display: "inline-block" }} /> 留白 = 0
            </span>
          ) : null}
        </div>
      </Show>
      {/* 一格一格写：左 → 右的箭头 */}
      <Show from={K.fill} to={K.rev} rise={0}>
        <Arrow x1={GL + 8 * C + 30} y1={GY + 4 * C} x2={GR - 30} y2={GY + 4 * C} color="#E9A100" width={10} head={30} p={progress(f, K.fill, 14)} />
      </Show>
      <Show from={K.read} to={K.gridsOut} rise={0}>
        <Arrow x1={GR - 30} y1={GY + 4 * C} x2={GL + 8 * C + 30} y2={GY + 4 * C} color="#1F84D6" width={10} head={30} p={progress(f, K.read, 14)} />
      </Show>
      <Show from={K.string} to={K.gridsOut} rise={10}>
        <div
          style={{
            position: "absolute",
            left: 0,
            right: 0,
            top: 770,
            textAlign: "center",
            fontFamily: FONT.sans,
            fontSize: 36,
            fontWeight: 800,
            letterSpacing: "0.06em",
            color: "#6B6480",
            fontVariantNumeric: "tabular-nums",
          }}
        >
          {SMILE.map((r, i) => (
            <span key={i} style={{ opacity: progress(f, K.string + i * 3, 8), marginRight: i < 7 ? 22 : 0 }}>
              {r}
            </span>
          ))}
          <span style={{ opacity: strP }} />
        </div>
      </Show>
    </Show>
  );
};

const ColorPixel: React.FC = () => {
  const f = useCurrentFrame();
  const hex = `rgb(${PINK[0]}, ${PINK[1]}, ${PINK[2]})`;
  const rows: [string, number, string][] = [
    ["红", PINK[0], "#D65A4C"],
    ["绿", PINK[1], "#3A9A49"],
    ["蓝", PINK[2], "#1F84D6"],
  ];
  return (
    <Show from={K.color} to={K.colorOut}>
      <Chip x={960} y={70} cx tone="plain" size={46}>
        彩色的格子
      </Chip>
      <div style={{ position: "absolute", left: 470, top: 220, width: 380, height: 380, borderRadius: 30, background: hex, border: "8px solid #FFFFFF", boxShadow: "0 10px 0 #E3D7BB" }} />
      {rows.map(([n, v, c], i) => {
        const q = progress(f, K.colorNums + i * 10, 12, EASE_OUT);
        return (
          <div
            key={n}
            style={{
              position: "absolute",
              left: 1000,
              top: 230 + i * 125,
              opacity: q,
              transform: `translateX(${mix(30, 0, q)}px)`,
              display: "flex",
              alignItems: "center",
              gap: 26,
              fontFamily: FONT.sans,
              fontSize: 60,
              fontWeight: 900,
              color: "#2B2340",
            }}
          >
            <span style={{ width: 96, height: 96, borderRadius: 24, background: c, color: "#FFFFFF", display: "grid", placeItems: "center" }}>{n}</span>
            <span style={{ fontVariantNumeric: "tabular-nums" }}>{v}</span>
          </div>
        );
      })}
      <Show from={K.colorNums + 34} rise={8}>
        <Chip x={960} y={680} cx tone="accent" size={46}>
          一个格子 = 好几个数字
        </Chip>
      </Show>
    </Show>
  );
};

export const PixelsP1: React.FC = () => (
  <VideoFrame
    style="kid"
    tl={TL}
    title={{ img: "pixels-p1.webp", title: "图片里的小格子", sub: "小学低年级 · 像素与数字", until: K.titleUntil, focus: [0.59, 0.62] }}
    moods={[
      { from: K.smile, mood: "cheer" },
      { from: K.gridsOut, mood: "idle" },
      { from: K.summary, mood: "cheer" },
    ]}
  >
    <Photo />
    <NumbersOnly />
    <Grids />
    <ColorPixel />
    <Summary
      from={K.summary}
      lineStarts={K.sumLines}
      lines={[
        <>
          图片由一个个<Em>像素</Em>拼成，
        </>,
        <>
          电脑用<Em tone="blue">数字</Em>记住每个像素。
        </>,
      ]}
    />
  </VideoFrame>
);
