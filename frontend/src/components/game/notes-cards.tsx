"use client";

// 讲一讲 / 原理板（kind: notes）：一页页图文卡片，翻到哪页小灯念哪页（预合成 voice_url → TTS → 浏览器）。
// 卡片数据来自场景配置 activities[].cards（课程包里从讲义压缩、人审过的）：{title, text, voice_url?, visual?}。
// text 里的 **重点** 画成荧光笔；visual：
//   chips        一排高矮不同的数字条（values）
//   bubble-demo  可单步的冒泡比较演示（values；"下一步"一次比较一对，大的往后冒）
//   image        图片（src / url）
// 场景配置没给卡片时（通用场景），由讲义 markdown 按 ### 切成卡片（markdownCards）。

import { useEffect, useMemo, useState, type ReactNode } from "react";
import type { NotesCard, NotesVisual } from "@/lib/game";
import { Markdown } from "@/components/chat/markdown";
import { cn } from "@/lib/utils";

const COLORS = ["#FF7A6B", "#FFB443", "#5CC46B", "#4FB3FF", "#B36BFF"];

/** "**重点**" → <em>；空行分段 */
function rich(text: string): ReactNode {
  return text
    .split(/\n{2,}|\n/)
    .filter((p) => p.trim())
    .map((p, i) => (
      <p key={i}>
        {p.split(/\*\*(.+?)\*\*/g).map((seg, j) => (j % 2 ? <em key={j}>{seg}</em> : seg))}
      </p>
    ));
}

function Chips({ values, cmp, lockFrom }: { values: number[]; cmp?: number[] | null; lockFrom?: number | null }) {
  const max = Math.max(1, ...values.map((v) => Math.abs(v)));
  return (
    <div className="g-chips">
      {values.map((v, i) => (
        <div
          key={i}
          className={cn("g-chip", cmp?.includes(i) && "cmp", lockFrom != null && i >= lockFrom && "lock")}
          style={{ height: `${46 + (Math.abs(v) / max) * 150}px`, background: COLORS[((v % 5) + 5) % 5] }}
        >
          {v}
        </div>
      ))}
    </div>
  );
}

function BubbleDemo({ values, onSay }: { values: number[]; onSay: (s: string) => void }) {
  const init = () => ({ a: values.slice(), i: 0, end: values.length - 1, msg: values.length > 1 ? `${values[0]} 和 ${values[1]} 比一比` : "" });
  const [s, setS] = useState(init);
  const step = () => {
    if (s.end <= 0) {
      setS(init());
      return;
    }
    const a = s.a.slice();
    const i = s.i;
    let m: string;
    if (a[i] > a[i + 1]) {
      [a[i], a[i + 1]] = [a[i + 1], a[i]];
      m = `${a[i + 1]} 比 ${a[i]} 大，交换！`;
    } else m = `${a[i]} 不比 ${a[i + 1]} 大，不换。`;
    let ni = i + 1;
    let end = s.end;
    if (ni >= end) {
      m += ` 这一遍走完，${a[end]} 到了最后。`;
      end -= 1;
      ni = 0;
    }
    if (end <= 0) m = `排好了：${a.join("、")}！再点一次重来。`;
    setS({ a, i: ni, end, msg: m });
    onSay(m);
  };
  return (
    <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 18 }}>
      <Chips values={s.a} cmp={s.end > 0 ? [s.i, s.i + 1] : null} lockFrom={s.end + 1} />
      <div style={{ fontWeight: 800, fontSize: 18, minHeight: 26, textAlign: "center" }}>{s.msg}</div>
      <button type="button" className="g-btn sm" onClick={step}>
        {s.end <= 0 ? "重来" : "下一步"}
      </button>
    </div>
  );
}

function Visual({ v, onSay }: { v: NotesVisual; onSay: (s: string) => void }) {
  const values = Array.isArray(v.values) ? v.values.filter((x) => typeof x === "number") : [];
  if (v.kind === "chips" && values.length) return <Chips values={values} />;
  if (v.kind === "bubble-demo" && values.length > 1) return <BubbleDemo values={values} onSay={onSay} />;
  const src = v.src || v.url;
  if (v.kind === "image" && src) {
    return (
      <figure style={{ margin: 0, textAlign: "center" }}>
        {/* eslint-disable-next-line @next/next/no-img-element -- 课程包插图 */}
        <img src={src} alt={v.alt ?? ""} />
        {v.caption && <figcaption className="g-note">{v.caption}</figcaption>}
      </figure>
    );
  }
  return null;
}

/** 讲义 markdown（## 学段小节已由后端过滤）按 ### 切卡片：标题 = ### 那行，正文 = 下面的段落 */
export function markdownCards(md: string, max = 8): NotesCard[] {
  const body = md.replace(/^\s*#\s[^\n]*\n+/, "");
  const parts = body.split(/\n(?=#{2,3}\s)/);
  const cards: NotesCard[] = [];
  for (const p of parts) {
    const m = /^#{2,3}\s+(.+)\n?([\s\S]*)$/.exec(p.trim());
    const title = m ? m[1].trim() : "";
    const text = (m ? m[2] : p).trim();
    if (!text && !title) continue;
    cards.push({ title, text, visual: null });
  }
  return cards.slice(0, max);
}

interface Props {
  cards: NotesCard[];
  teen: boolean;
  /** 渲染成 markdown（讲义切出来的卡片）而不是简单的 **重点** 文本 */
  markdown?: boolean;
  /** 念一页：标题 + 正文 */
  onSpeak: (text: string, voiceUrl?: string | null) => void;
  onFinish: () => void;
  /** 面板关着时不念 */
  active: boolean;
}

export function NotesCards({ cards, teen, markdown, onSpeak, onFinish, active }: Props) {
  const [i, setI] = useState(0);
  const card = cards[Math.min(i, cards.length - 1)];
  const last = i >= cards.length - 1;

  const speakText = useMemo(() => (card ? card.say || `${card.title}。${card.text}`.replace(/^。/, "") : ""), [card]);
  useEffect(() => {
    if (active && card) onSpeak(speakText, card.voice_url);
    // 只在翻页 / 打开时念
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [i, active]);

  if (!card) return <div className="g-loading">这一课的讲义还没准备好</div>;
  return (
    <>
      <div className="g-cards">
        <div key={i} className={cn("g-card", !card.visual && "solo")}>
          <div className="txt">
            {card.title && <h3>{card.title}</h3>}
            {markdown ? <div className="prose-chat">{<Markdown content={card.text} />}</div> : rich(card.text)}
          </div>
          {card.visual && (
            <div className="pic">
              <Visual v={card.visual} onSay={(s) => onSpeak(s)} />
            </div>
          )}
        </div>
      </div>
      <div className="g-navrow">
        <button type="button" className="g-btn alt" onClick={() => setI((x) => Math.max(0, x - 1))} disabled={i === 0}>
          上一页
        </button>
        <div className="g-dots" aria-label={`第 ${i + 1} / ${cards.length} 页`}>
          {cards.map((_, k) => (
            <i key={k} className={k === i ? "on" : undefined} />
          ))}
        </div>
        <button type="button" className="g-btn" onClick={() => (last ? onFinish() : setI((x) => x + 1))}>
          {last ? (teen ? "完成" : "我学会了！") : "下一页"}
        </button>
      </div>
    </>
  );
}
