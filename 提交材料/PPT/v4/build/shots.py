"""截图登记表：PPT 用到的每张截图 = shots/NN-xxx.png（可直接登记仓库已有截图）。

- 主会话把重截的图按文件名放进 ../shots/ 即可；或用 source 直接登记现有截图。两者都没有时用 fallback 占位。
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
    fallback: Path | None     # 占位图
    crop: tuple | None = None           # 最终截图的裁切
    fallback_crop: tuple | None = None  # 占位图的裁切（None = 同 crop）
    pages: str = ""           # 用在哪几页（只作说明）
    source: Path | None = None          # 直接复用的正式截图


SHEET = (0.15, 0.035, 0.85, 0.965)   # 场景课弹出面板（1600×900 下约 x 240～1360，y 30～870）
GAME = (0.155, 0.05, 0.845, 0.95)     # 完整小游戏面板（含标题、按钮和小灯提示）

# 2026-11-29 重截：全部 1600×900 @2x（3200×1800），mock 后端 8020 + 开发前端 3020，演示账号；13 是真后端真实通话。
SHOTS: dict[str, Shot] = {s.name: s for s in [
    Shot("01-选学段.png", None, pages="3", source=G / "离线演示" / "01-登录-演示账号一键进入.png"),
    Shot("02-闯关地图-小学.png", G / "02-小学-闯关地图-1600.png", None, None, "3"),
    Shot("03-场景课-小学.png", G / "03-小学-场景课-1600.png", None, None, "3, 4, 5"),
    Shot("04-场景课-高中.png", G / "11-高中-场景课-1600.png", None, None, "4"),
    Shot("05-过关-小学.png", G / "07-小学-过关-1600.png", None, None, "3"),
    Shot("06-知识星图.png", B / "高中" / "13-知识图谱.png", None, (0.0, 0.05, 1.0, 1.0), "3, 11"),
    Shot("08-看动画-小学新版.png", None, pages="6"),
    Shot("09-听故事.png", PACK / "stories" / "sorting.p2.ys-xxkj-g5-u5-1" / "p2.webp", SHEET, (0, 0, 1, 1), "6"),
    Shot("10-考考你-完整题面.png", None, pages="7"),
    Shot("11-编程判题.png", None, (0.107, 0.0, 0.883, 1.0), pages="7",
         source=G / "写代码" / "高中-决策树-3-提交通过.png"),
    Shot("12-学习资料.png", None, SHEET, pages="6",
         source=G / "学习资料" / "02-小学高年级-资料面板-讲义预览.png"),
    Shot("13-实时通话.png", B / "实时通话" / "通话中-小学高年级.png", (0.35, 0.1, 0.65, 0.9), (0.29, 0.025, 0.886, 0.975), "8"),
    Shot("14-成就墙.png", G / "53-小学-成就墙-贴纸册-1366.png", None, None, "11"),
    Shot("15-小灯的家.png", G / "19-小学-首页-1600.png", None, None, "3"),
    # 玩一玩：场景课里真打开的排序小游戏
    Shot("20-游戏-排序交换.png", GAMES / "sort-swap.kid.png", GAME, (0, 0, 1, 1), "7"),
]}


def resolve(verbose: bool = True) -> dict[str, tuple[Path, bool]]:
    """返回 {name: (裁好的图, 是否占位)}，图写在 build/_cache/shots/。"""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out: dict[str, tuple[Path, bool]] = {}
    for s in SHOTS.values():
        real = s.source or SHOT_DIR / s.name
        placeholder = not real.exists()
        src = s.fallback if placeholder else real
        if src is None:
            raise FileNotFoundError(real)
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
