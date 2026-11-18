"""舞台动画接共享播放器 WMPlayer：播放器内联、旧控件移除、地址约定、合并节拍（STR.beats）。"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from app.agent import stage_scripts as ss
from app.agent.generators import player
from app.agent.generators import stage_demo as sd

JS_DIR = Path(sd.__file__).resolve().parent.parent / "templates" / "generators" / "stage"


def _html(kind: str = "traverse", params: dict | None = None) -> str:
    script = ss.build(kind, params or {})
    return sd.render_html(sd.build_config(script, kind=kind, source="rule", topic_id="t"))


def test_stage_inlines_player_before_renderer():
    html = _html()
    assert player.PLACEHOLDER not in html and html.count('data-wm-player="1"') == 1
    i_player, i_core, i_render = html.index("window.WMPlayer = W"), html.index("ST.run = function"), html.index("STR.beats = function")
    assert i_player < i_core < i_render
    # 旧的播放控件（开始 / 播放按钮、进度滑条、速度下拉、重置）都交给播放器了；「投影」保留，挂到播放器控件条上
    for old in ('id="play"', 'id="seek"', 'id="speed"', 'id="reset"', 'id="count"', 'id="prev"', 'id="next"'):
        assert old not in html, old
    assert 'id="proj"' in html and "extraControls: [$('proj')]" in html
    assert 'id="say"' in html and html.index('id="say"') < html.index('id="stage"') < html.index('id="bar"')   # 字幕在舞台上方、控件条在最后
    assert "doneEvent: 'demo_done'" in html and "algo: 'stage'" in html and "widget: 'stage'" in html
    assert "src=" not in html and "https://" not in html


def test_stage_hash_and_motion_contract():
    html = _html("level_order")
    # #proj 由渲染器处理，#step=N / #autoplay=0 由播放器处理（可组合 #proj&step=7）
    assert "/(^|&)proj(ector)?(=1)?($|&)/" in html
    assert "(^|&)step=(\\d+)" in html and "autoplay=0" in html
    # 补间走播放器（虚拟时钟），不再自己 setTimeout / requestAnimationFrame 计时；静态快照与动效两条路
    render = (JS_DIR / "_render.js").read_text(encoding="utf-8")
    assert "WM.morph(" in render and "WM.snap(" in render and "WM.tween(" in render and "motionMs: beatMotion" in render
    assert "setTimeout(" not in render and "requestAnimationFrame(" not in render
    assert "</script" not in render.lower()


def _beats(scripts: dict[str, dict]) -> dict:
    """在 node 里加载 _core.js + _render.js（没有 document 时只定义 STR.beats），返回每个剧本的步数与拍。"""
    code = r"""
const fs = require('fs'), path = require('path'), vm = require('vm');
const dir = process.argv[1], scripts = JSON.parse(fs.readFileSync(0, 'utf8'));
const ctx = { console }; vm.createContext(ctx);
for (const f of ['_core.js', '_render.js']) vm.runInContext(fs.readFileSync(path.join(dir, f), 'utf8'), ctx, { filename: f });
const ST = vm.runInContext('ST', ctx), STR = vm.runInContext('STR', ctx), out = {};
for (const [name, s] of Object.entries(scripts)) {
  const n = ST.run(s).steps.length;
  out[name] = { n, says: s.steps.map((x) => String(x.say || '').length), beats: STR.beats(s, n) };
}
console.log(JSON.stringify(out));
"""
    r = subprocess.run(["node", "-e", code, str(JS_DIR)], input=json.dumps(scripts, ensure_ascii=False), capture_output=True,
                       text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


@pytest.mark.skipif(shutil.which("node") is None, reason="没有 node")
def test_beats_only_merge_pure_say_steps():
    scripts = {kind: ss.build(kind, {}) for kind in ss.KINDS}
    base = ss.build("level_order", {})
    pure = json.loads(json.dumps(base))
    # 第 3 步前插一个纯说明步（没有 ops）：并进紧跟的下一步；第 1 步前插的不并（介绍单独成拍）
    pure["steps"].insert(2, {"say": "接下来看 A 的两个孩子。", "ops": []})
    pure["steps"].insert(0, {"say": "先看看这棵树。", "ops": []})
    scripts["pure"] = pure
    out = _beats(scripts)
    for name, o in out.items():
        n, beats = o["n"], o["beats"]
        assert [k for b in beats for k in b] == list(range(n)), name   # 按顺序不重不漏
        assert beats[0] == [0] and beats[-1] == [n - 1], name
        for b in beats:
            assert 1 <= len(b) <= 2, name
            if len(b) == 2:
                assert not scripts[name]["steps"][b[0]]["ops"] and sum(o["says"][k] for k in b) <= 110, name
    # 确定性剧本：traverse / level_order 没有纯说明步，一步一拍
    assert len(out["traverse"]["beats"]) == out["traverse"]["n"] == 26
    assert len(out["level_order"]["beats"]) == 11
    assert out["pure"]["beats"][:3] == [[0], [1], [2]] and [3, 4] in out["pure"]["beats"]
