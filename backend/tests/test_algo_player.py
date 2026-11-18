"""算法演示接共享播放器 WMPlayer：播放器内联、合并节拍（AV.beats）的步数与结构。"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from app.agent.generators import algo_demo as ad
from app.agent.generators import player

ROOT = Path(__file__).resolve().parents[2]
JS_DIR = ROOT / "backend" / "app" / "agent" / "templates" / "generators" / "algoviz"
EIGHT = [49, 38, 65, 97, 76, 13, 27, 49]


def test_player_js_exists_and_is_inline_safe():
    js = player.PLAYER_JS.read_text(encoding="utf-8")
    assert "</script" not in js.lower()
    assert "window.WMPlayer = W" in js
    # 接口文档：消息协议、时长公式、兜底、地址钩子都写在顶部
    head = js[: js.index("(function ()")]
    for word in ("WIDGET_VISIBILITY", "NARRATE_DONE", "NARRATE_STOP", "NARRATE_PREFETCH", "5.5", "800 ms", "#step=N", "#autoplay=0",
                 "prefers-reduced-motion", "animation_finished", "demo_done", "WMPlayer.tween", "WMPlayer.morph"):
        assert word in head, word


def test_algoviz_inlines_player_before_tracers():
    html = ad.render_html(ad.build_config("bubble_sort", {"arr": EIGHT}))
    assert player.PLACEHOLDER not in html and html.count('data-wm-player="1"') == 1
    i_player, i_core, i_render = html.index("window.WMPlayer = W"), html.index("AV.tracers = AV.tracers"), html.index("AV.beats = function")
    assert i_player < i_core < i_render
    # 旧的播放控件（开始按钮 / 进度滑条 / 速度下拉）都交给播放器了
    for old in ('id="play"', 'id="seek"', 'id="speed"', 'id="reset"'):
        assert old not in html
    assert 'id="say"' in html and html.index('id="say"') < html.index('id="stage"')   # 字幕在舞台上方
    assert "src=" not in html and "https://" not in html


def _beats(cases: list[tuple[str, dict]]) -> dict:
    """在 node 里加载追踪器 + _render.js（没有 document 时只定义 AV.beats），返回每组的步数与拍。"""
    script = r"""
const fs = require('fs'), path = require('path'), vm = require('vm');
const dir = process.argv[1], cases = JSON.parse(process.argv[2]);
const ctx = { console }; vm.createContext(ctx);
const rank = (f) => (f === '_core.js' ? 0 : f === '_render.js' ? 3 : f.startsWith('_') ? 1 : 2);
for (const f of fs.readdirSync(dir).filter((f) => f.endsWith('.js')).sort((a, b) => rank(a) - rank(b) || a.localeCompare(b)))
  vm.runInContext(fs.readFileSync(path.join(dir, f), 'utf8'), ctx, { filename: f });
const AV = vm.runInContext('AV', ctx), out = {};
for (const [algo, p] of cases) {
  const t = AV.tracers[algo], np = t.normalize(p), steps = t.run(np).steps;
  const beats = AV.beats(steps, algo, t.panels(np));
  out[algo] = { steps: steps.map((s) => String(s.say || '').length), beats, captions: beats.map((b) => AV.beatCaption(steps, b, algo)) };
}
// 播放器的读时估计（没有 document 也能加载：只用到 estimateMs）
const w = { console, window: {} }; w.window.parent = w.window; vm.createContext(w);
vm.runInContext(fs.readFileSync(path.join(dir, '..', '_player', 'wm_player.js'), 'utf8'), w);
for (const a of Object.keys(out)) out[a].est = out[a].captions.map((c) => w.window.WMPlayer.estimateMs(c));
console.log(JSON.stringify(out));
"""
    r = subprocess.run(["node", "-e", script, str(JS_DIR), json.dumps(cases)], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


@pytest.mark.skipif(shutil.which("node") is None, reason="没有 node")
def test_beats_merge_sorting_steps():
    tree = "ABD##E##C#F##"
    cases = [("bubble_sort", {"arr": EIGHT}), ("selection_sort", {"arr": EIGHT}), ("insertion_sort", {"arr": EIGHT}),
             ("graph_bfs", {}), ("seq_stack", {}), ("traverse", {"order": "pre", "tree": tree}), ("kmp_match", {}),
             ("huffman_build", {"weights": [5, 29, 7, 8, 14, 23, 3, 11]})]
    out = _beats(cases)
    # 8 个数的冒泡 / 选择 / 插入：原来 56 / 44 / 49 步，合并成 30 步左右
    assert (len(out["bubble_sort"]["steps"]), len(out["bubble_sort"]["beats"])) == (56, 30)
    assert 18 <= len(out["selection_sort"]["beats"]) <= 32 and len(out["selection_sort"]["steps"]) == 44
    assert 24 <= len(out["insertion_sort"]["beats"]) <= 34 and len(out["insertion_sort"]["steps"]) == 49
    for algo, o in out.items():
        n, beats = len(o["steps"]), o["beats"]
        flat = [k for b in beats for k in b]
        assert flat == list(range(n)), algo                      # 按顺序不重不漏地分拍
        assert beats[0] == [0] and beats[-1] == [n - 1], algo     # 介绍、总结单独成拍
        for b in beats:
            assert 1 <= len(b) <= 3, algo
            if len(b) > 1:
                assert sum(o["steps"][k] for k in b) <= 110, algo   # 合并后的字幕不超过 110 字


@pytest.mark.skipif(shutil.which("node") is None, reason="没有 node")
def test_captions_short_after_first_and_total_time():
    out = _beats([("bubble_sort", {"arr": EIGHT}), ("selection_sort", {"arr": EIGHT}), ("insertion_sort", {"arr": EIGHT}),
                  ("graph_bfs", {}), ("seq_stack", {})])
    bub = out["bubble_sort"]["captions"]
    assert "比较 r[1]=49 和 r[2]=38" in bub[1]                 # 第一次讲全
    assert bub[3] == "97 比 76 大，交换。"                     # 之后说短（交换那一小步并进"交换"里）
    assert any("稳定" in c for c in bub)                      # 关键概念不精简
    # 没有配音时的拍长：clamp(max(默读 + 600, 动效 + 400), 1800, 15000)，默读 7 音节/秒，动效每小步 460 + 间隔 180
    for algo in ("bubble_sort", "selection_sort", "insertion_sort"):
        o, total = out[algo], 0.0
        for i, b in enumerate(o["beats"]):
            mot = len(b) * 460 + (len(b) - 1) * 180 if i else 0
            total += min(15000, max(1800, o["est"][i] * 5.5 / 7 + 600, mot + 400))
        assert total <= 125_000, (algo, total)
