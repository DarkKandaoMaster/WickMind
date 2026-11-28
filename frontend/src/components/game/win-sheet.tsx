"use client";

// 过关页（原型 openWin）：大星星（得几颗亮几颗）+ "第 N 课 过关！" + 本课一句话小结 + 贴纸 + 再玩一会儿 / 去下一关。
// 小结、贴纸名来自场景配置（scene.summary / scene.sticker）。

import { StarIcon } from "./icons";

interface Props {
  title: string;
  stars: number;
  summary?: string | null;
  sticker?: string | null;
  nextLabel: string;
  onStay: () => void;
  onNext: () => void;
}

/** **重点** → <b> */
function boldify(s: string) {
  return s.split(/\*\*(.+?)\*\*/g).map((seg, j) => (j % 2 ? <b key={j}>{seg}</b> : seg));
}

export function WinContent({ title, stars, summary, sticker, nextLabel, onStay, onNext }: Props) {
  return (
    <div className="g-win">
      <h2>{title}</h2>
      <div className="g-bigstars" aria-label={`得到 ${stars} 颗星`}>
        {[0, 1, 2].map((k) => (
          <StarIcon key={k} on={k < stars} />
        ))}
      </div>
      {summary && <div className="sum">{boldify(summary)}</div>}
      {sticker && (
        <div>
          <span className="g-sticker">
            <i>★</i>获得贴纸「{sticker}」
          </span>
        </div>
      )}
      <div className="acts">
        <button type="button" className="g-btn lg alt" onClick={onStay}>
          再玩一会儿
        </button>
        <button type="button" className="g-btn lg" onClick={onNext}>
          {nextLabel}
        </button>
      </div>
    </div>
  );
}
