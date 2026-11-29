// 猜数游戏：二分查找（小学高年级，kid 画风）。1～100 的数字格 + 松鼠回答 + 猜测记录；数字来自 check.py 的 data.generated.ts。
import React from "react";
import { useCurrentFrame } from "remotion";
import { EASE_OUT, mix, progress } from "../base/anim";
import { FONT } from "../base/theme";
import { VideoFrame } from "../components/Frame";
import { Card, Chip, Em, Show } from "../components/Kit";
import { Summary } from "../components/Summary";
import { LOG, SIZES, WORST } from "./data.generated";
import { K, TL } from "./timeline";

export const TOTAL = TL.total;
const EMO: React.CSSProperties = { fontFamily: '"Apple Color Emoji", "Segoe UI Emoji", sans-serif', lineHeight: 1 };

const CELL = 66;
const GX = 290;
const GY = 120;
const SEQ_N = 12; // 顺序查找演示到第几个
const SEQ_STEP = 5;

const NumberGrid: React.FC = () => {
  const f = useCurrentFrame();
  const appear = progress(f, K.grid, 16, EASE_OUT);
  // 每个数此刻的状态
  const seqLast = f >= K.seqFrom && f < K.seqOut ? Math.min(SEQ_N, Math.floor((f - K.seqFrom) / SEQ_STEP) + 1) : 0;
  let lo = 1;
  let hi = 100;
  let guess = 0;
  let found = false;
  LOG.forEach((g, i) => {
    const k = K.g[i];
    if (f >= k.guess) guess = g.guess;
    if (f >= k.cut) {
      if (g.reply === "小了") lo = g.guess + 1;
      if (g.reply === "大了") hi = g.guess - 1;
    }
    if (g.reply === "对" && f >= k.reply) found = true;
  });
  const cells = [];
  for (let n = 1; n <= 100; n++) {
    const r = Math.floor((n - 1) / 10);
    const c = (n - 1) % 10;
    const out = n < lo || n > hi;
    const isGuess = n === guess;
    const seq = seqLast > 0 && n <= seqLast;
    const seqNow = seq && n === seqLast;
    let bg = "#FFFFFF";
    let fg = "#2B2340";
    if (out) {
      bg = "#ECE6D8";
      fg = "#C2B9A8";
    }
    if (seq) bg = seqNow ? "#FFC93C" : "#FFF1C7";
    if (isGuess) {
      bg = found ? "#5CC46B" : "#FFC93C";
      fg = found ? "#FFFFFF" : "#3C290B";
    }
    const pop = isGuess ? 1 + 0.18 * (1 - progress(f, K.g[LOG.findIndex((g) => g.guess === n)]?.guess ?? 0, 12)) : 1;
    cells.push(
      <div
        key={n}
        style={{
          position: "absolute",
          left: GX + c * CELL + 3,
          top: GY + r * CELL + 3,
          width: CELL - 6,
          height: CELL - 6,
          borderRadius: 12,
          background: bg,
          boxShadow: out ? "none" : "0 3px 0 rgba(0,0,0,0.10)",
          display: "grid",
          placeItems: "center",
          fontFamily: FONT.sans,
          fontSize: 28,
          fontWeight: 800,
          color: fg,
          transform: `scale(${pop})`,
          zIndex: isGuess ? 2 : 1,
          transition: "none",
        }}
      >
        {n}
      </div>,
    );
  }
  return (
    <Show from={K.grid} to={K.gridOut}>
      <div style={{ position: "absolute", inset: 0, opacity: appear }}>
        <div style={{ position: "absolute", left: GX - 16, top: GY - 16, width: 10 * CELL + 32, height: 10 * CELL + 32, borderRadius: 28, background: "#FFF8EA", border: "5px solid #F1E6CC", boxShadow: "0 8px 0 #E3D7BB" }} />
        {cells}
        {/* 砍掉一半：大叉 */}
        {LOG.map((g, i) => {
          const k = K.g[i];
          if (f < k.cross || g.reply === "对") return null;
          const q = progress(f, k.cross, 12, EASE_OUT);
          const out = 1 - progress(f, k.cross + 40, 12);
          const a = g.reply === "小了" ? 1 : g.guess;
          const b = g.reply === "小了" ? g.guess : (i === 1 ? 100 : 100);
          const r0 = Math.floor((a - 1) / 10);
          const r1 = Math.floor((b - 1) / 10);
          const cy = GY + ((r0 + r1 + 1) / 2) * CELL;
          return (
            <div key={i} style={{ position: "absolute", left: GX, width: 10 * CELL, top: cy - 90, textAlign: "center", fontSize: 180, fontWeight: 900, color: "#D65A4C", opacity: q * out, transform: `scale(${mix(1.5, 1, q)})` }}>
              ✕
            </div>
          );
        })}
      </div>
    </Show>
  );
};

const Squirrel: React.FC = () => {
  const f = useCurrentFrame();
  // 当前这次猜测的回答
  let reply = null as string | null;
  for (let i = 0; i < LOG.length; i++) {
    if (f >= K.g[i].reply) reply = LOG[i].reply;
    if (i < LOG.length - 1 && f >= K.g[i + 1].guess) reply = null;
  }
  const replyAt = Math.max(...K.g.map((k) => (f >= k.reply ? k.reply : -1)));
  const rq = progress(f, replyAt, 10, EASE_OUT);
  return (
    <Show from={K.squirrel} to={K.gridOut}>
      <Card x={1060} y={110} w={720} h={300} pad={0}>
        <div style={{ ...EMO, position: "absolute", left: 40, top: 60, fontSize: 170 }}>🐿️</div>
        <div style={{ position: "absolute", left: 250, top: 54, fontSize: 44, fontWeight: 900, color: "#2B2340" }}>我想好了一个数：</div>
        <div style={{ position: "absolute", left: 250, top: 120, fontSize: 64, fontWeight: 900, color: "#A45F00" }}>1 ～ 100</div>
        {f >= K.replies && f < K.g[0].guess ? (
          <div style={{ position: "absolute", left: 250, top: 210, display: "flex", gap: 18, opacity: progress(f, K.replies, 10) }}>
            <span style={{ padding: "4px 22px", borderRadius: 999, background: "#DDF0FF", color: "#1F84D6", fontSize: 38, fontWeight: 900 }}>大了</span>
            <span style={{ padding: "4px 22px", borderRadius: 999, background: "#DDF0FF", color: "#1F84D6", fontSize: 38, fontWeight: 900 }}>小了</span>
          </div>
        ) : null}
        {reply ? (
          <div
            style={{
              position: "absolute",
              left: 250,
              top: 206,
              padding: "6px 30px",
              borderRadius: 999,
              background: reply === "对" ? "#5CC46B" : "#4FB3FF",
              color: "#FFFFFF",
              fontSize: 46,
              fontWeight: 900,
              boxShadow: `0 5px 0 ${reply === "对" ? "#3A9A49" : "#1F7FCA"}`,
              transform: `scale(${mix(0.6, 1, rq)})`,
              transformOrigin: "left center",
            }}
          >
            {reply === "对" ? "猜对啦！" : `${reply}！`}
          </div>
        ) : null}
      </Card>
      {/* 猜测记录 */}
      {LOG.map((g, i) => {
        const k = K.g[i];
        if (f < k.guess) return null;
        const q = progress(f, k.guess, 12, EASE_OUT);
        const said = f >= k.reply;
        return (
          <div
            key={i}
            style={{
              position: "absolute",
              left: 1080,
              top: 460 + i * 100,
              opacity: q,
              transform: `translateX(${mix(30, 0, q)}px)`,
              display: "flex",
              alignItems: "center",
              gap: 20,
              fontFamily: FONT.sans,
              fontSize: 46,
              fontWeight: 900,
              color: "#2B2340",
            }}
          >
            <span style={{ width: 64, height: 64, borderRadius: "50%", background: "#FF7A6B", color: "#FFFFFF", display: "grid", placeItems: "center", fontSize: 36 }}>{i + 1}</span>
            猜 <span style={{ color: "#A45F00" }}>{g.guess}</span>
            {said ? <span style={{ color: g.reply === "对" ? "#3A9A49" : "#1F84D6" }}>→ {g.reply === "对" ? "猜对啦！" : g.reply}</span> : null}
            {said && g.reply !== "对" ? (
              <span style={{ fontSize: 34, color: "#6B6480", fontWeight: 800 }}>
                还剩 {g.reply === "小了" ? `${g.guess + 1}～${g.hi}` : `${g.lo}～${g.guess - 1}`}
              </span>
            ) : null}
          </div>
        );
      })}
      <Show from={K.three} rise={8}>
        <Chip x={1080} y={770} tone="green" size={46}>
          只用了 3 次！
        </Chip>
      </Show>
    </Show>
  );
};

const Sequential: React.FC = () => {
  const f = useCurrentFrame();
  const n = Math.min(SEQ_N, Math.max(0, Math.floor((f - K.seqFrom) / SEQ_STEP) + 1));
  return (
    <Show from={K.seqFrom} to={K.seqOut}>
      <div style={{ position: "absolute", left: 1080, top: 470, fontFamily: FONT.sans }}>
        <div style={{ fontSize: 46, fontWeight: 900, color: "#2B2340" }}>
          一个一个猜：第 <span style={{ color: "#A45F00" }}>{n}</span> 次……
        </div>
      </div>
      <Show from={K.seqName} rise={8}>
        <Chip x={1080} y={570} tone="plain" size={46}>
          这叫：顺序查找
        </Chip>
      </Show>
      <Show from={K.seqBad} rise={8}>
        <Chip x={1080} y={680} tone="accent" size={46}>
          运气不好：要猜 100 次 😵
        </Chip>
      </Show>
    </Show>
  );
};

const Halving: React.FC = () => {
  const f = useCurrentFrame();
  const MAXW = 980;
  return (
    <Show from={K.halfTitle} to={K.halfOut}>
      <Chip x={960} y={60} cx tone="plain" size={46}>
        每猜一次，剩下的数就<span style={{ color: "#D65A4C" }}>少一半</span>
      </Chip>
      {SIZES.map((n, i) => {
        const at = K.barAt[i];
        if (f < at) return null;
        const q = progress(f, at, 14, EASE_OUT);
        const w = Math.max(18, (n / 100) * MAXW);
        const y = 170 + i * 92;
        return (
          <div key={i} style={{ position: "absolute", left: 300, top: y, display: "flex", alignItems: "center", gap: 22, opacity: q, fontFamily: FONT.sans }}>
            <span style={{ width: 180, fontSize: 36, fontWeight: 900, color: "#6B6480", textAlign: "right" }}>第 {i + 1} 次猜</span>
            <div style={{ width: w * q, height: 62, borderRadius: 16, background: i === SIZES.length - 1 ? "#5CC46B" : "#4FB3FF", boxShadow: "0 5px 0 rgba(0,0,0,0.12)" }} />
            <span style={{ fontSize: 44, fontWeight: 900, color: "#2B2340" }}>{n === 1 ? "只剩 1 个，猜中！" : `在 ${n} 个数里猜`}</span>
          </div>
        );
      })}
      <Show from={K.seven} rise={8}>
        <Chip x={1380} y={560} tone="accent" size={58}>
          最多 {WORST} 次！
        </Chip>
      </Show>
    </Show>
  );
};

const Precondition: React.FC = () => {
  const f = useCurrentFrame();
  const row = (nums: number[], y: number, ok: boolean, from: number) => (
    <div style={{ position: "absolute", left: 420, top: y, display: "flex", gap: 22, alignItems: "center", opacity: progress(f, from, 12) }}>
      {nums.map((n, i) => (
        <div key={i} style={{ width: 130, height: 130, borderRadius: 26, background: "#FFFFFF", border: `5px solid ${ok ? "#5CC46B" : "#FF7A6B"}`, display: "grid", placeItems: "center", fontSize: 56, fontWeight: 900, color: "#2B2340", boxShadow: "0 6px 0 #E3D7BB" }}>
          {n}
        </div>
      ))}
      <span style={{ marginLeft: 30, fontSize: 60, fontWeight: 900, color: ok ? "#3A9A49" : "#D65A4C" }}>{ok ? "✓ 排好了" : "✗ 乱糟糟"}</span>
    </div>
  );
  return (
    <Show from={K.pre} to={K.preOut}>
      <Chip x={960} y={80} cx tone="accent" size={48}>
        前提：数要先排好顺序
      </Chip>
      {row([37, 5, 88, 12, 61], 250, false, K.pre + 6)}
      {row([5, 12, 37, 61, 88], 470, true, K.sorted)}
    </Show>
  );
};

export const SearchingP2: React.FC = () => (
  <VideoFrame
    style="kid"
    tl={TL}
    title={{ img: "searching-p2.webp", title: "猜数游戏：二分查找", sub: "小学高年级 · 每次砍掉一半", until: K.titleUntil, focus: [0.5, 0.6] }}
    moods={[
      { from: K.g[2].reply, mood: "cheer" },
      { from: K.gridOut, mood: "idle" },
      { from: K.summary, mood: "cheer" },
    ]}
  >
    <NumberGrid />
    <Squirrel />
    <Sequential />
    <Show from={K.mid} to={K.g[0].guess} rise={8}>
      <Chip x={1080} y={470} tone="accent" size={50}>
        聪明办法：每次猜中间！
      </Chip>
    </Show>
    <Halving />
    <Precondition />
    <Summary
      from={K.summary}
      lineStarts={K.sumLines}
      lines={[
        <>二分查找：</>,
        <>
          每次看<Em>中间</Em>，
        </>,
        <>
          一次<Em tone="red">砍掉一半</Em>。
        </>,
      ]}
    />
  </VideoFrame>
);
