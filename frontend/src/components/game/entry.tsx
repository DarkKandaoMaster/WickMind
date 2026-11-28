"use client";

// 场景课的入口（施工-游戏 §1、§2）：两类，坐标都是插画百分比。
// - object：画面里的物件热区（告示牌 / 黑板 / 玻璃板 / 书本 / 平板…），文字按 skin 直接"写"在物件上，角上一只点按小手；
// - bubble：漂浮入口，kid = 肥皂泡（彩色图标 + 粗字），teen = 玻璃药丸（琥珀线条图标）。
// 完成的入口右上角打勾；hint = 推荐下一个（发光）。手机上所有入口挪到底部横排（tray），物件也画成气泡。

import type { CSSProperties, KeyboardEvent } from "react";
import type { SceneActivity } from "@/lib/game";
import { KIND_ICON } from "@/lib/game";
import { EntryIcon, HandIcon, TickIcon } from "./icons";
import { cn } from "@/lib/utils";

interface Props {
  activity: SceneActivity;
  teen: boolean;
  done: boolean;
  hint: boolean;
  /** 手机底部横排：不按坐标放 */
  tray?: boolean;
  /** 漂浮动画错开 */
  delay?: number;
  onOpen: () => void;
}

const SKINS = new Set(["wood", "chalk", "glass", "paper", "screen"]);

export function Entry({ activity, teen, done, hint, tray, delay = 0, onOpen }: Props) {
  const e = activity.entry;
  const icon = e.icon || KIND_ICON[activity.kind] || "star";
  const aria = `${e.label}${e.sub ? `：${e.sub}` : ""}${done ? "（已完成）" : ""}`;

  if (e.type === "object" && !tray) {
    const skin = e.skin && SKINS.has(e.skin) ? e.skin : teen ? "glass" : "wood";
    const style: CSSProperties = { left: `${e.x}%`, top: `${e.y}%`, width: `${e.w ?? 18}%`, height: `${e.h ?? 18}%` };
    const onKey = (ev: KeyboardEvent) => {
      if (ev.key === "Enter" || ev.key === " ") {
        ev.preventDefault();
        onOpen();
      }
    };
    return (
      <div role="button" tabIndex={0} aria-label={aria} className={cn("g-obj g-hot", `skin-${skin}`, done && "is-done", hint && !done && "hint")} style={style} onClick={onOpen} onKeyDown={onKey}>
        <b>{e.label}</b>
        {e.sub && <span>{e.sub}</span>}
        {!teen && <HandIcon className="tap" />}
        {done && <TickIcon className="g-done" />}
      </div>
    );
  }

  const pos: CSSProperties | undefined = tray ? undefined : { left: `${e.x}%`, top: `${e.y}%`, animationDelay: `${-delay}s` };
  if (teen) {
    return (
      <button type="button" aria-label={aria} className={cn("g-gpill", done && "is-done", hint && !done && "hint")} style={pos} onClick={onOpen}>
        <span className="gi">{done ? <TickIcon style={{ width: 26, height: 26 }} /> : <EntryIcon name={icon} teen />}</span>
        <span>
          <b>{e.label}</b>
          {e.sub && <small>{e.sub}</small>}
        </span>
      </button>
    );
  }
  return (
    <button type="button" aria-label={aria} className={cn("g-bubble", hint && !done && "hint")} style={pos} onClick={onOpen}>
      <EntryIcon name={icon} className="b-ic" />
      <span className="b-t">{e.label}</span>
      {e.sub && <span className="b-s">{e.sub}</span>}
      {done && <TickIcon className="g-done" />}
    </button>
  );
}
