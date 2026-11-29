"""讲解动画共享播放器（WMPlayer）的内联工具。

播放器 JS 在 `agent/templates/generators/_player/wm_player.js`（接口见该文件顶部注释）。
iframe 没有 same-origin、不能引外部脚本，所以各渲染器（algoviz / stage / 预制动画 / 兜底动画）
在出产物时把它内联进 HTML：

- HTML 里有占位 `<!--WM_PLAYER-->` → 原地替换成 `<script>…</script>`；
- 没有占位 → 插在第一个 `</head>` 前；再没有就插在最前面。
- 已经内联过（HTML 里已有 `data-wm-player="1"` 的脚本标签）不重复插。
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

PLAYER_JS = Path(__file__).resolve().parent.parent / "templates" / "generators" / "_player" / "wm_player.js"
PLACEHOLDER = "<!--WM_PLAYER-->"


@lru_cache(maxsize=1)
def _player_js_cached(mtime: float) -> str:  # noqa: ARG001 —— mtime 只当缓存键，文件改了自动重读
    js = PLAYER_JS.read_text(encoding="utf-8")
    return js.replace("</script", "<\\/script")


def player_js() -> str:
    """播放器 JS 源码（已转义 `</script`）。文件不存在时返回空串。"""
    if not PLAYER_JS.is_file():
        return ""
    return _player_js_cached(PLAYER_JS.stat().st_mtime)


def player_tag() -> str:
    js = player_js()
    return f'<script data-wm-player="1">\n{js}\n</script>' if js else ""


def inject_player(html: str) -> str:
    """把播放器内联进 HTML（见模块说明）。"""
    if 'data-wm-player="1"' in html:
        return html
    tag = player_tag()
    if PLACEHOLDER in html:
        return html.replace(PLACEHOLDER, tag, 1)
    if not tag:
        return html
    low = html.lower()
    i = low.find("</head>")
    if i >= 0:
        return html[:i] + tag + "\n" + html[i:]
    return tag + "\n" + html


_HTML_TAG = re.compile(r"<html\b[^>]*>", re.I)
_DATA_STYLE = re.compile(r"\sdata-style=(\"[^\"]*\"|'[^']*'|\S+)", re.I)
SCENE_STYLES = ("kid", "teen")


def with_scene_style(html: str, style: str | None) -> str:
    """把 `<html>` 标签上的 `data-style` 改成观看学段的游戏画风（kid / teen）。

    预制动画（packs/<pack>/prebuilt/）按两套画风写好了 CSS（`:root[data-style="kid|teen"]`），文件里带一个缺省值；
    同一段动画会给不同学段看，所以出产物时按学段的 `scene_style` 改写。style 不是 kid / teen（例如大学）时原样返回。
    """
    if style not in SCENE_STYLES:
        return html
    m = _HTML_TAG.search(html)
    if not m:
        return html
    tag = _DATA_STYLE.sub("", m.group(0))
    tag = tag[:-1].rstrip() + f' data-style="{style}">'
    return html[: m.start()] + tag + html[m.end():]
