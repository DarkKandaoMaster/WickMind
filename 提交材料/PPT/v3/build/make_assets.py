"""生成 v3 PPT 的静态素材：赛事模板里抠出的封面背景与 logo、小灯四学段 SVG、暖纸底。

运行：python build/make_assets.py（在 提交材料/PPT/v3/ 下或任意目录均可）
小灯 PNG 由 svg2png.py 渲染（本脚本最后会调用它）。
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from PIL import Image
from pptx import Presentation

V3 = Path(__file__).resolve().parents[1]
ROOT = V3.parents[2]
ASSETS = V3 / "assets"
TEMPLATE = ROOT / "通知" / "附件1：各赛题PPT模版.pptx"

# 与 frontend/src/app/globals.css 同步
PAPER = (0xF7, 0xF3, 0xEC)
FLAME, INNER, INK, CHEEK = "#F5AE39", "#FFE196", "#392A1E", "#F0A08A"
THEMES = {  # 学段: (primary, primary-deep)
    "p1": ("sunrise", "#EB7C33", "#943600"),
    "p2": ("meadow", "#399D57", "#0B5D2A"),
    "p3": ("ocean", "#0079B5", "#004D77"),
    "p4": ("graphite", "#3C4253", "#232838"),
}
FACES = {
    "sunrise": f'''<path d="M21 37q4-4 8 0" stroke="{INK}" stroke-width="2.4" fill="none" stroke-linecap="round"/>
  <path d="M35 37q4-4 8 0" stroke="{INK}" stroke-width="2.4" fill="none" stroke-linecap="round"/>
  <circle cx="19" cy="42" r="2.6" fill="{CHEEK}" opacity=".7"/>
  <circle cx="45" cy="42" r="2.6" fill="{CHEEK}" opacity=".7"/>
  <path d="M25 43q7 7 14 0" stroke="{INK}" stroke-width="2.4" fill="none" stroke-linecap="round"/>''',
    "meadow": f'''<circle cx="25.5" cy="37" r="2.5" fill="{INK}"/>
  <circle cx="38.5" cy="37" r="2.5" fill="{INK}"/>
  <path d="M26 43q6 5 12 0" stroke="{INK}" stroke-width="2.4" fill="none" stroke-linecap="round"/>''',
    "ocean": f'''<circle cx="25.5" cy="37" r="2.3" fill="{INK}"/>
  <circle cx="38.5" cy="37" r="2.3" fill="{INK}"/>
  <path d="M35 31q4-2.5 8 0" stroke="{INK}" stroke-width="2" fill="none" stroke-linecap="round"/>
  <path d="M27 43q5 3.5 10 0" stroke="{INK}" stroke-width="2.4" fill="none" stroke-linecap="round"/>''',
    "graphite": f'''<circle cx="25.5" cy="37" r="5" fill="none" stroke="{INK}" stroke-width="1.8"/>
  <circle cx="38.5" cy="37" r="5" fill="none" stroke="{INK}" stroke-width="1.8"/>
  <path d="M30.5 37h3" stroke="{INK}" stroke-width="1.8"/>
  <circle cx="25.5" cy="37" r="2" fill="{INK}"/>
  <circle cx="38.5" cy="37" r="2" fill="{INK}"/>
  <path d="M28 44q4 2 8 0" stroke="{INK}" stroke-width="2.2" fill="none" stroke-linecap="round"/>''',
}


def mascot_svg(pid: str, size: int = 512) -> str:
    theme, base, base2 = THEMES[pid]
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 64 64">
  <!-- 小灯 · {pid} {theme}：火苗 = 暖光（不随学段变），底座 = 学段主色；照 frontend/src/components/mascot.tsx -->
  <path d="M32 6C43 19 50 27 50 38a18 18 0 0 1-36 0C14 27 21 19 32 6Z" fill="{FLAME}"/>
  <path d="M32 18c6 8 10 13 10 20a10 10 0 0 1-20 0c0-7 4-12 10-20Z" fill="{INNER}"/>
  {FACES[theme]}
  <rect x="25" y="53" width="14" height="5" rx="2.5" fill="{base}"/>
  <rect x="20" y="57" width="24" height="4" rx="2" fill="{base2}"/>
</svg>
'''


FLAME_SVG = f'''<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256" viewBox="10 4 44 54">
  <!-- 只有火苗（无脸无底座）：内页标题前的小装饰 -->
  <path d="M32 6C43 19 50 27 50 38a18 18 0 0 1-36 0C14 27 21 19 32 6Z" fill="{FLAME}"/>
  <path d="M32 18c6 8 10 13 10 20a10 10 0 0 1-20 0c0-7 4-12 10-20Z" fill="{INNER}"/>
</svg>
'''


def extract_template() -> None:
    prs = Presentation(str(TEMPLATE))
    slide = prs.slides[1]  # 第 2 页 = 揭榜挂帅赛报告
    for sh in slide.shapes:
        if sh.shape_type == 13:
            name = "cover_bg.png" if sh.width > 9_000_000 else "logo.png"
            (ASSETS / name).write_bytes(sh.image.blob)


def paper_bg(w_in=13.333, h_in=7.5, dpi=200, amount=0.03, seed=7) -> None:
    """暖纸色 + 约 3% 的细颗粒（高频噪点 + 极淡的低频云纹），很克制。"""
    w, h = round(w_in * dpi), round(h_in * dpi)
    rng = np.random.default_rng(seed)
    fine = rng.normal(0, 1, (h, w))
    small = rng.normal(0, 1, (h // 40 + 2, w // 40 + 2))
    cloud = np.asarray(Image.fromarray(((small - small.min()) / np.ptp(small) * 255).astype(np.uint8))
                       .resize((w, h), Image.BICUBIC), dtype=np.float32) / 255 - 0.5
    noise = fine * 0.6 + cloud * 1.2          # 振幅约 ±1
    base = np.array(PAPER, dtype=np.float32)
    img = base[None, None, :] * (1 + amount * 0.5 * noise[..., None])
    img = np.clip(img, 0, 255).astype(np.uint8)
    Image.fromarray(img, "RGB").save(ASSETS / "paper_bg.png", optimize=True)


def main() -> None:
    ASSETS.mkdir(exist_ok=True)
    extract_template()
    paper_bg()
    for pid in THEMES:
        (ASSETS / f"mascot_{pid}.svg").write_text(mascot_svg(pid), encoding="utf-8")
    (ASSETS / "flame.svg").write_text(FLAME_SVG, encoding="utf-8")
    sys.path.insert(0, str(Path(__file__).parent))
    from svg2png import render  # noqa: E402
    for pid in THEMES:
        render(ASSETS / f"mascot_{pid}.svg", ASSETS / f"mascot_{pid}.png", dpr=1, transparent=True)
    render(ASSETS / "flame.svg", ASSETS / "flame.png", dpr=1, transparent=True)
    print("assets ok:", sorted(p.name for p in ASSETS.iterdir()))


if __name__ == "__main__":
    main()
