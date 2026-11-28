"""生成 v4 PPT 的静态素材（assets/）：赛事模板里抠出的封面底图与 logo、小灯（游戏版同款 SVG，几种表情）、星星贴纸。

运行：python build/make_assets.py
小灯 / 星星 PNG 由 svg2png.py（无头 Chrome）渲染。小灯形状与颜色照 frontend/src/components/mascot.tsx。
"""
from __future__ import annotations

import sys
from pathlib import Path

from pptx import Presentation

V4 = Path(__file__).resolve().parents[1]
ROOT = V4.parents[2]
ASSETS = V4 / "assets"
TEMPLATE = ROOT / "通知" / "附件1：各赛题PPT模版.pptx"

FLAME, INNER, FACE = "#F5AE39", "#FFE196", "#392A1E"
BASE, BASE2 = "#16213B", "#3B4760"

FACES = {
    "idle": f'''<circle cx="25.5" cy="37" r="2.5" fill="{FACE}"/><circle cx="38.5" cy="37" r="2.5" fill="{FACE}"/>
  <path d="M26 43q6 5 12 0" stroke="{FACE}" stroke-width="2.4" fill="none" stroke-linecap="round"/>''',
    "cheer": f'''<path d="M22.5 38q3-4.5 6 0" stroke="{FACE}" stroke-width="2.4" fill="none" stroke-linecap="round"/>
  <path d="M35.5 38q3-4.5 6 0" stroke="{FACE}" stroke-width="2.4" fill="none" stroke-linecap="round"/>
  <path d="M25.5 42.5q6.5 7.5 13 0Z" fill="{FACE}"/>''',
    "speaking": f'''<circle cx="25.5" cy="36.5" r="2.6" fill="{FACE}"/><circle cx="38.5" cy="36.5" r="2.6" fill="{FACE}"/>
  <ellipse cx="32" cy="44.5" rx="3.6" ry="2.6" fill="{FACE}"/>''',
    "listening": f'''<circle cx="25.5" cy="36.5" r="2.9" fill="{FACE}"/><circle cx="38.5" cy="36.5" r="2.9" fill="{FACE}"/>
  <circle cx="24.5" cy="35.5" r="0.9" fill="#FFFFFF"/><circle cx="37.5" cy="35.5" r="0.9" fill="#FFFFFF"/>
  <ellipse cx="32" cy="44.5" rx="2.4" ry="2.1" fill="{FACE}"/>''',
}


def mascot_svg(state: str, size: int = 512) -> str:
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 64 64">
  <!-- 小灯 · {state}：照 frontend/src/components/mascot.tsx -->
  <path d="M32 6C43 19 50 27 50 38a18 18 0 0 1-36 0C14 27 21 19 32 6Z" fill="{FLAME}"/>
  <path d="M32 18c6 8 10 13 10 20a10 10 0 0 1-20 0c0-7 4-12 10-20Z" fill="{INNER}"/>
  {FACES[state]}
  <rect x="25" y="53" width="14" height="5" rx="2.5" fill="{BASE}"/>
  <rect x="20" y="57" width="24" height="4" rx="2" fill="{BASE2}"/>
</svg>
'''


STAR_SVG = '''<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256" viewBox="0 0 64 64">
  <!-- 星星贴纸：阳光黄 + 深黄描边 + 白边（游戏版 --g-sun / --g-sun-d） -->
  <path d="M32 5l8.2 16.6 18.3 2.7-13.2 12.9 3.1 18.2L32 46.8 15.6 55.4l3.1-18.2L5.5 24.3l18.3-2.7z"
        fill="#ffc93c" stroke="#ffffff" stroke-width="5" stroke-linejoin="round"/>
  <path d="M32 5l8.2 16.6 18.3 2.7-13.2 12.9 3.1 18.2L32 46.8 15.6 55.4l3.1-18.2L5.5 24.3l18.3-2.7z"
        fill="#ffc93c" stroke="#e9a100" stroke-width="2.2" stroke-linejoin="round"/>
  <path d="M24 22q3-4 7-5" stroke="#fff6cf" stroke-width="3" fill="none" stroke-linecap="round"/>
</svg>
'''


def extract_template() -> None:
    prs = Presentation(str(TEMPLATE))
    slide = prs.slides[1]  # 第 2 页 = 揭榜挂帅赛报告（决赛群答复：PPT 封面用附件里的）
    for sh in slide.shapes:
        if sh.shape_type == 13:
            name = "cover_bg.png" if sh.width > 9_000_000 else "logo.png"
            (ASSETS / name).write_bytes(sh.image.blob)


def main() -> None:
    ASSETS.mkdir(exist_ok=True)
    extract_template()
    for st in FACES:
        (ASSETS / f"mascot_{st}.svg").write_text(mascot_svg(st), encoding="utf-8")
    (ASSETS / "star.svg").write_text(STAR_SVG, encoding="utf-8")
    sys.path.insert(0, str(Path(__file__).parent))
    from svg2png import Browser  # noqa: E402
    with Browser() as b:
        for st in FACES:
            b.shot(ASSETS / f"mascot_{st}.svg", ASSETS / f"mascot_{st}.png", dpr=1, transparent=True)
        b.shot(ASSETS / "star.svg", ASSETS / "star.png", dpr=1, transparent=True)
    print("assets ok:", sorted(p.name for p in ASSETS.iterdir()))


if __name__ == "__main__":
    main()
