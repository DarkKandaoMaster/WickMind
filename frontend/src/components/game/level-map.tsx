"use client";

// 单元闯关地图的舞台（原型 #v-map）：插画 cover 铺满，关卡落在插画里的台子上（level.x / level.y = 插画百分比）。
// 关卡四种样子：passed 已过（下面 0～3★）/ current 当前（闪烁 + "出发！"）/ locked 未解锁（灰 + 锁，只是视觉提示，点了照样能进）
// / unmapped 暂未收录（浅灰）。没有地图插画时（generic）画通用风景 + 一条连起各关的虚线小路。
// 单元宝箱：配置了 chest 就画在那儿，集齐星星变成打开的样子。

import { useEffect, useMemo, useRef } from "react";
import type { MapLevel, SceneStyle, UnitMap } from "@/lib/game";
import { Stage } from "./stage";
import { ChestIcon, StarIcon } from "./icons";
import { cn } from "@/lib/utils";

export type LevelState = "passed" | "current" | "locked" | "unmapped";

export interface LevelView {
  level: MapLevel;
  state: LevelState;
  stars: number;
}

interface Props {
  map: UnitMap;
  gameStyle: SceneStyle;
  levels: LevelView[];
  /** 锁着的关卡点过一次（再点就进），它的按钮显示"仍要进入" */
  confirmId?: string | null;
  starsGot: number;
  starsTotal: number;
  onLevel: (v: LevelView) => void;
}

/** 经过各点的平滑曲线（Catmull-Rom → 三次贝塞尔），坐标是百分比 */
function smoothPath(pts: { x: number; y: number }[]): string {
  if (pts.length < 2) return "";
  let d = `M${pts[0].x} ${pts[0].y}`;
  for (let i = 0; i < pts.length - 1; i++) {
    const p0 = pts[i - 1] ?? pts[i];
    const p1 = pts[i];
    const p2 = pts[i + 1];
    const p3 = pts[i + 2] ?? p2;
    const c1 = { x: p1.x + (p2.x - p0.x) / 6, y: p1.y + (p2.y - p0.y) / 6 };
    const c2 = { x: p2.x - (p3.x - p1.x) / 6, y: p2.y - (p3.y - p1.y) / 6 };
    d += ` C${c1.x} ${c1.y} ${c2.x} ${c2.y} ${p2.x} ${p2.y}`;
  }
  return d;
}

export function LevelMap({ map, gameStyle, levels, confirmId, starsGot, starsTotal, onLevel }: Props) {
  const teen = gameStyle === "teen";
  const path = useMemo(() => (map.generic ? smoothPath(levels.map((v) => ({ x: v.level.x, y: v.level.y + 2 }))) : ""), [map.generic, levels]);
  const chestOpen = starsTotal > 0 && starsGot >= starsTotal;
  // 宝箱提示别压在关卡名牌 / 圆盘上：离某一关太近（名牌在圆盘上方约 9%）就挪到那一关圆盘的下方
  const chestAt = useMemo(() => {
    if (!map.chest) return null;
    const x = map.chest.x;
    let y = map.chest.y;
    for (const v of levels) {
      const { x: lx, y: ly } = v.level;
      if (Math.abs(lx - x) < 13 && y > ly - 11 && y < ly + 7) {
        y = Math.min(90, ly + 10);
        break;
      }
    }
    return { x, y };
  }, [map.chest, levels]);

  // 竖屏（整幅横向滑动）：进场把当前关卡滚到屏幕中间
  const scroller = useRef<HTMLDivElement>(null);
  const focusX = (levels.find((v) => v.state === "current") ?? levels.find((v) => v.state !== "passed") ?? levels[0])?.level.x ?? 0;
  useEffect(() => {
    const el = scroller.current;
    if (!el || el.scrollWidth <= el.clientWidth) return;
    el.scrollLeft = (el.scrollWidth * focusX) / 100 - el.clientWidth / 2;
  }, [focusX, map]);

  return (
    <div className="g-map-scroll" ref={scroller}>
      <Stage image={map.image_url} aspect={map.aspect} gameStyle={gameStyle}>
        {path && (
          <svg viewBox="0 0 100 100" preserveAspectRatio="none" style={{ position: "absolute", inset: 0, width: "100%", height: "100%" }} aria-hidden>
            <path d={path} fill="none" stroke={teen ? "rgba(20,30,40,.55)" : "#e9c98a"} strokeWidth={34} strokeLinecap="round" vectorEffect="non-scaling-stroke" />
            <path d={path} fill="none" stroke={teen ? "rgba(255,200,112,.65)" : "#fff"} strokeWidth={5} strokeDasharray="14 14" strokeLinecap="round" vectorEffect="non-scaling-stroke" />
          </svg>
        )}
        {levels.map((v) => {
          const { level, state } = v;
          const label = `${level.number} ${level.title}`.trim();
          const confirm = confirmId === level.lesson_id;
          return (
            <div key={level.lesson_id} className={cn("g-level", state)} style={{ left: `${level.x}%`, top: `${level.y}%` }}>
              <div className="flag" title={label}>
                {state === "locked" ? "🔒 " : ""}
                {label}
                {state === "unmapped" ? " · 暂未收录" : ""}
              </div>
              <button type="button" className="disc" onClick={() => onLevel(v)} aria-label={`${label}${state === "passed" ? `，${v.stars} 颗星` : state === "current" ? "，当前关卡" : state === "locked" ? "，还没解锁" : "，暂未收录"}`}>
                {levelNo(level.number)}
              </button>
              {state === "current" ? (
                <button type="button" className="go" onClick={() => onLevel(v)}>
                  出发！
                </button>
              ) : confirm ? (
                <button type="button" className="go alt" onClick={() => onLevel(v)}>
                  仍要进入
                </button>
              ) : state === "passed" ? (
                <div className="stars" aria-hidden>
                  {[0, 1, 2].map((k) => (
                    <StarIcon key={k} on={k < v.stars} />
                  ))}
                </div>
              ) : null}
            </div>
          );
        })}
        {chestAt && starsTotal > 0 && (
          <div
            className={cn("g-mapchest", chestOpen && "open")}
            title={chestOpen ? "单元宝箱打开啦" : `单元宝箱：集齐 ${starsTotal}★ 就能打开`}
            aria-label={chestOpen ? "单元宝箱打开啦" : `单元宝箱：集齐 ${starsTotal} 颗星就能打开`}
            // 宝箱多半画在右边缘附近：靠右的标签往左展开、靠左的往右展开，免得字被裁出画面
            style={{
              left: `${chestAt.x}%`,
              top: `${chestAt.y}%`,
              transform: chestAt.x >= 70 ? "translate(calc(-100% + 22px), -50%)" : chestAt.x <= 30 ? "translate(-22px, -50%)" : undefined,
            }}
          >
            <ChestIcon />
            {chestOpen ? "宝箱打开啦！" : `集齐 ${starsTotal}★`}
          </div>
        )}
      </Stage>
    </div>
  );
}

/** 关卡圆盘上的字：课号里的数字（"第19课" → 19），没有数字就用原文前两个字 */
export function levelNo(number: string): string {
  const m = /\d+(?:\.\d+)?/.exec(number);
  return m ? m[0] : number.slice(0, 2) || "?";
}
