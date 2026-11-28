// 首页"小灯的家"整屏插画的物件热区（插画百分比，左上角 + 宽高；插画 3:2，cover 铺满）。
// 插画由 tools/scenegen/home_art.py 生成（kid = 白天树屋小院，teen = 夜晚山顶小天文台），坐标是看图模型检测到的
// "写字面"实际框（data/scenegen/home/<style>-try<k>.json），人看过叠加图后抄到这里；换图要重新检测、重抄。
// sign = 继续闯关大告示牌 / 发光屏；map = 闯关地图；telescope = 知识星图；cabinet / plaque = 我的成就（整个柜子 / 写字的铭牌）；
// cork = 布告栏（推荐下一课 / 该复习了）；lamp = 小灯站的位置（x = 小灯左边缘、y = 脚底），字幕气泡在它右边。

import type { SceneStyle } from "@/lib/game";

export interface HomeBox {
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface HomeLayout {
  image: string;
  /** 宽 / 高 */
  aspect: number;
  sign: HomeBox;
  map: HomeBox;
  telescope: HomeBox;
  cabinet: HomeBox;
  plaque: HomeBox;
  cork: HomeBox;
  lamp: { x: number; y: number };
  /** 手机竖屏只露出图的一段：object-position 的横向百分比 */
  mobileFocus: number;
}

const box = (x: number, y: number, w: number, h: number): HomeBox => ({ x, y, w, h });

export const HOME_LAYOUT: Record<SceneStyle, HomeLayout> = {
  // home-kid.webp：kid-try1（2026-11-28）
  kid: {
    image: "/game/home-kid.webp",
    aspect: 1.5,
    sign: box(27.1, 18.6, 32.7, 26.0),
    map: box(3.1, 22.4, 17.9, 29.1),
    telescope: box(62.5, 16.1, 16.6, 34.0),
    cabinet: box(79.4, 14.8, 20.1, 42.8),
    plaque: box(80.6, 16.5, 17.7, 7.0),
    cork: box(55.0, 61.5, 40.4, 25.3),
    lamp: { x: 7, y: 90 },
    mobileFocus: 42,
  },
  // home-teen.webp：teen-try2（2026-11-28）
  teen: {
    image: "/game/home-teen.webp",
    aspect: 1.5,
    sign: box(24.9, 21.0, 36.1, 27.7),
    map: box(2.0, 21.7, 20.8, 32.0),
    telescope: box(62.4, 18.9, 18.4, 38.6),
    cabinet: box(80.9, 24.4, 18.6, 34.8),
    plaque: box(82.9, 18.6, 14.3, 7.2),
    cork: box(56.5, 59.9, 40.4, 23.4),
    lamp: { x: 7, y: 89 },
    mobileFocus: 40,
  },
};

export const boxStyle = (b: HomeBox) => ({ left: `${b.x}%`, top: `${b.y}%`, width: `${b.w}%`, height: `${b.h}%` });

/** 两个框的外接框（奖杯柜热区连上铭牌） */
export function unionBox(a: HomeBox, b: HomeBox): HomeBox {
  const x = Math.min(a.x, b.x);
  const y = Math.min(a.y, b.y);
  return { x, y, w: Math.max(a.x + a.w, b.x + b.w) - x, h: Math.max(a.y + a.h, b.y + b.h) - y };
}
