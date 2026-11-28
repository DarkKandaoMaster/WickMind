"""把两套小游戏示例渲染为可直接用浏览器打开的预览。"""

import json
import sys
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PREVIEWS = ROOT / "docs" / "决赛" / "游戏版原型" / "games"
sys.path.insert(0, str(ROOT / "backend"))

from app.agent.games import GAMES, render_game


def main():
    frames = []
    for game in GAMES:
        for style, label in (("kid", "小学"), ("teen", "初高中")):
            stem = f"{game}.{style}"
            config = json.loads((PREVIEWS / f"{stem}.json").read_text(encoding="utf-8"))
            page = f"{stem}.html"
            (PREVIEWS / page).write_text(render_game(game, config), encoding="utf-8")
            title = escape(config["title"] + " · " + label)
            frames.append(
                f'<article><a href="{page}" target="_blank" rel="noopener">{title} ↗</a>'
                f'<iframe src="{page}" title="{title}" sandbox="allow-scripts" loading="lazy"></iframe></article>'
            )
    index = """<!doctype html>
<html lang="zh-CN">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>WickMind · 小游戏预览</title>
<style>
*{box-sizing:border-box}
body{margin:0;padding:clamp(14px,2vw,30px);background:#152333;color:#edf3ff;font:16px/1.4 system-ui,sans-serif}
h1{margin:0 0 20px;font-size:clamp(24px,4vw,40px)}
main{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,576px),1fr));gap:22px}
article{min-width:0;background:#263a50;border:1px solid #4b6680;border-radius:18px;overflow:hidden}
a{display:block;color:#ffcf86;padding:12px 16px;font-weight:700}
iframe{display:block;width:100%;height:520px;border:0;background:#1d2b3b}
</style>
<h1>WickMind · 小游戏预览</h1>
<main>
""" + "\n".join(frames) + "\n</main>\n</html>\n"
    (PREVIEWS / "index.html").write_text(index, encoding="utf-8")
    print(f"已生成 {len(frames)} 份小游戏和预览目录")


if __name__ == "__main__":
    main()
