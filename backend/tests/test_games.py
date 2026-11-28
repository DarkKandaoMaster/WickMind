"""验证所有小游戏示例的配置和产物契约。"""

import json
import re
from pathlib import Path

import pytest

from app.agent.games import GAMES, render_game, validate_config

_PREVIEWS = Path(__file__).resolve().parents[2] / "docs" / "决赛" / "游戏版原型" / "games"

_REQUIRED = {
    "sort-swap": ("items",),
    "classify": ("baskets", "cards"),
    "sequence": ("steps",),
    "pixel-paint": ("pixels",),
    "path-pick": ("nodes", "edges", "start", "goal"),
    "pair-match": ("pairs",),
    "split-pick": ("samples", "candidates"),
}


@pytest.mark.parametrize("name", GAMES)
@pytest.mark.parametrize("style", ("kid", "teen"))
def test_game_example(name, style):
    cfg = json.loads((_PREVIEWS / f"{name}.{style}.json").read_text(encoding="utf-8"))
    assert validate_config(name, cfg) == []
    for field in _REQUIRED[name]:
        incomplete = {key: value for key, value in cfg.items() if key != field}
        assert any(field in problem for problem in validate_config(name, incomplete))

    theme = ":root { --accent: #abc123; }"
    output = render_game(name, cfg, theme)
    assert "__CONFIG__" not in output
    assert "__THEME__" not in output
    assert f"<style>{theme}</style>" in output
    config = re.search(r'<script type="application/json" id="widget-config">(.*?)</script>', output, re.S)
    assert config and json.loads(config[1]) == cfg


def test_game_config_escapes_script():
    cfg = {"title": "</script><script>__THEME__</script>", "items": [
        {"name": "小鹿", "value": 7}, {"name": "小兔", "value": 3},
    ]}
    output = render_game("sort-swap", cfg)
    config = re.search(r'<script type="application/json" id="widget-config">(.*?)</script>', output, re.S)
    assert config and json.loads(config[1]) == cfg
    assert "</script><script>__THEME__</script>" not in output
