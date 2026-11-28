"""截图登记表：PPT 用到的每张截图 = shots/NN-xxx.png（文件名是唯一约定，换图只换文件，不改版式）。

- 主会话把重截的图按文件名放进 ../shots/ 即可；没放的用 fallback（现有截图）占位，构建时打印"[占位]"。
- crop = 用到页面上时从原图裁哪一块（0～1 比例 l, t, r, b），按"最终截图"的构图写；
  fallback_crop = 占位图构图不同时用的裁切（只在用占位图时生效）。
- resolve() 把实际用的图（裁好）复制到 build/_cache/shots/NN-xxx.png，示意图 HTML 与 pptx 都从这里取。
截图规格与状态说明见 ../截图清单.md（两边条目一一对应，改一边要同步另一边）。
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PIL import Image

V4 = Path(__file__).resolve().parents[1]
ROOT = V4.parents[2]
SHOT_DIR = V4 / "shots"
OUT_DIR = V4 / "build" / "_cache" / "shots"
G = ROOT / "docs" / "决赛" / "截图-游戏版"
B = ROOT / "docs" / "决赛" / "截图-比赛版"
GAMES = ROOT / "docs" / "决赛" / "游戏版原型" / "games" / "shots"
PACK = ROOT / "packs" / "k12-ai"


@dataclass
class Shot:
    name: str                 # shots/ 下的文件名
    fallback: Path            # 占位图
    crop: tuple | None = None           # 最终截图的裁切
    fallback_crop: tuple | None = None  # 占位图的裁切（None = 同 crop）
    pages: str = ""           # 用在哪几页（只作说明）


SHEET = (0.15, 0.035, 0.85, 0.965)   # 场景课弹出面板（1600×900 下约 x 240～1360，y 30～870）
GAME = (0.18, 0.155, 0.82, 0.765)      # 弹出面板里的小游戏 iframe（标题 + 棋盘 + 按钮，不含底部提示条）

# 2026-11-29 重截：全部 1600×900 @2x（3200×1800），mock 后端 8020 + 开发前端 3020，演示账号；13 是真后端真实通话。
SHOTS: dict[str, Shot] = {s.name: s for s in [
    Shot("01-选学段.png", B / "小学高年级" / "03-选择学段教材.png", (0.12, 0.15, 0.87, 0.92), (0.0, 0.0, 1.0, 0.9), "3"),
    Shot("02-闯关地图-小学.png", G / "02-小学-闯关地图-1600.png", None, None, "3"),
    Shot("03-场景课-小学.png", G / "03-小学-场景课-1600.png", None, None, "3, 4, 5"),
    Shot("04-场景课-高中.png", G / "11-高中-场景课-1600.png", None, None, "4"),
    Shot("05-过关-小学.png", G / "07-小学-过关-1600.png", None, None, "3"),
    Shot("06-知识星图.png", B / "高中" / "13-知识图谱.png", None, (0.0, 0.05, 1.0, 1.0), "3, 11"),
    Shot("07-讲一讲.png", G / "04-小学-讲一讲卡片-1600.png", SHEET, None, "6"),
    Shot("08-看动画.png", G / "06-小学-看动画-1600.png", SHEET, None, "6"),
    Shot("09-听故事.png", PACK / "stories" / "sorting.p2.ys-xxkj-g5-u5-1" / "p2.webp", SHEET, (0, 0, 1, 1), "6"),
    Shot("10-考考你.png", G / "13-高中-测一测-1366.png", (0.18, 0.27, 0.82, 0.70), (0.095, 0.035, 0.905, 0.965), "7"),
    Shot("11-编程判题.png", B / "大学" / "08-编程.png", (0.155, 0.6, 0.745, 0.995), (0.015, 0.265, 0.72, 0.96), "7"),
    Shot("12-讲义课件.png", B / "大学" / "11-资料.png", (0.155, 0.47, 0.745, 0.865), (0.015, 0.265, 0.72, 0.96), "7"),
    Shot("13-实时通话.png", B / "实时通话" / "通话中-小学高年级.png", (0.35, 0.1, 0.65, 0.9), (0.29, 0.025, 0.886, 0.975), "8"),
    Shot("14-成就墙.png", G / "53-小学-成就墙-贴纸册-1366.png", None, None, "11"),
    Shot("15-小灯的家.png", G / "19-小学-首页-1600.png", None, None, "3"),
    # 玩一玩：场景课里真打开的小游戏（114 个小游戏、7 种模板里挑 3 个：两个 kid、一个 teen）
    Shot("20-游戏-排序交换.png", GAMES / "sort-swap.kid.png", GAME, (0, 0, 1, 1), "7"),
    Shot("21-游戏-像素涂格.png", GAMES / "pixel-paint.kid.png", GAME, (0, 0, 1, 1), "7"),
    Shot("22-游戏-找划分.png", GAMES / "split-pick.teen.png", (0.18, 0.12, 0.82, 0.735), (0, 0, 1, 1), "7"),
]}


def resolve(verbose: bool = True) -> dict[str, tuple[Path, bool]]:
    """返回 {name: (裁好的图, 是否占位)}，图写在 build/_cache/shots/。"""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out: dict[str, tuple[Path, bool]] = {}
    for s in SHOTS.values():
        real = SHOT_DIR / s.name
        placeholder = not real.exists()
        src = s.fallback if placeholder else real
        crop = (s.fallback_crop if s.fallback_crop is not None else s.crop) if placeholder else s.crop
        im = Image.open(src).convert("RGB")
        if crop:
            l, t, r, b = crop
            im = im.crop((round(l * im.width), round(t * im.height), round(r * im.width), round(b * im.height)))
        dst = OUT_DIR / s.name
        im.save(dst, optimize=True)
        out[s.name] = (dst, placeholder)
    if verbose:
        ph = [n for n, (_, p) in out.items() if p]
        print(f"[shots] {len(out) - len(ph)} 张已换新，{len(ph)} 张占位：{', '.join(n.split('-')[0] for n in ph)}")
    return out


if __name__ == "__main__":
    for n, (p, ph) in resolve().items():
        print(("[占位] " if ph else "[新]   ") + n, Image.open(p).size)
