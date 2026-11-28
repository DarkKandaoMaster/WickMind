"""用真实题库生成独立 HTML，并在沙箱 iframe 内用无头 Chrome 作答及截图。

python tools/quiz_preview.py
python tools/quiz_preview.py --baseline _待删除/quiz-theme-baseline/quiz.html
依赖 websocket-client（复用 shot_cdp.py）、Pillow（仅逐像素比对时）及本机 Chrome。
"""

import argparse
import base64
import io
import json
import subprocess
import sys
import tempfile
import time
import urllib.request
from html import escape
from pathlib import Path

from shot_cdp import CDP

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "preview" / "quiz"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
SIZES = ((1000, 600), (390, 844))
sys.path.insert(0, str(ROOT / "backend"))

from app.agent import quizbank
from app.agent.generators import quiz
from app.agent.generators.base import theme_css
from app.packs.loader import load_pack

ANSWER = r"""
((index, wrong) => {
  const item = JSON.parse(document.querySelector('#widget-config').textContent).items[index];
  const all = selector => Array.from(document.querySelectorAll(selector));
  const byText = (selector, text) => all(selector).find(el =>
    (el.querySelector('.txt, .lb') || el).textContent === text);
  const fill = (el, value) => {
    el.value = value;
    el.dispatchEvent(new Event('input', {bubbles: true}));
  };
  const opts = all('#body > .opts > .opt');
  switch (item.type) {
    case 'choice': opts[(item.answer + Number(wrong)) % opts.length].click(); break;
    case 'truefalse': opts[item.answer ? 0 : 1].click(); break;
    case 'match':
      item.pairs.forEach(([left, right]) => {
        byText('.cols > :first-child .opt', left).click();
        byText('.cols > :last-child .opt', right).click();
      });
      break;
    case 'order':
      item.steps.forEach(step => byText('#body > .opts > .opt', step).click());
      break;
    case 'fill': fill(document.querySelector('#fill-input'), item.answers[0]); break;
    case 'tree_order':
      item.answer.forEach(label => byText('.tree .nd:not(.on)', label)
        .dispatchEvent(new MouseEvent('click', {bubbles: true})));
      break;
    case 'steps':
      all('#steps-table input').forEach((el, i) => fill(el, item.rows[i].answer));
      break;
    default: throw new Error(item.type);
  }
  const submit = document.querySelector('#submit-btn');
  if (submit.style.display !== 'none') submit.click();
  return document.querySelector('#fb').classList.contains(wrong ? 'no' : 'ok');
})
"""


def preview_configs():
    def bank(pack, topic):
        return quizbank.load_bank(ROOT / "packs" / pack, topic)

    sorting = bank("k12-ai", "sorting")
    trees = bank("data-structures", "traversal-recursive")
    steps = bank("data-structures", "traversal-iterative")

    def first(items, kind):
        return next(item for item in items if item["type"] == kind)

    def round_items(choices, main):
        return [*choices[:2], *(first(main, kind) for kind in ("truefalse", "match", "order", "fill")),
                first(trees, "tree_order"), first(steps, "steps")]

    k12 = load_pack("k12-ai")
    university = load_pack("data-structures").profile()
    for style, profile, main, topic in (
        ("kid", k12.profile("p2"), sorting, "sorting"),
        ("teen", k12.profile("p4"), sorting, "sorting"),
        ("paper", university, trees, "traversal-recursive"),
    ):
        # 两套游戏皮肤用同一组排序题，方便直接比较。
        choices = [item for item in main if item["type"] == "choice"]
        items = [quizbank.resolve(item) for item in round_items(choices, main)]
        yield style, profile, {"title": "排序练习" if style != "paper" else "二叉树遍历练习",
                               "topicId": topic, "items": items, "mastery_before": .35, "mastery_alpha": .5}


def wait_for(check, description):
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        try:
            if result := check():
                return result
        except (OSError, RuntimeError, IndexError, ValueError):
            pass
        time.sleep(.04)
    raise RuntimeError(description)


def open_frame(cdp, host, html, size, style):
    width, height = size
    cdp.send("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=1, mobile=False)
    media = [
        {"name": "prefers-reduced-motion", "value": "reduce" if style == "paper" else "no-preference"},
    ]
    cdp.send("Emulation.setEmulatedMedia", features=media)
    # 只在截图 iframe 中固定用时和打乱顺序，独立 HTML 正常计时、随机排序。
    clock = "<script>Date.now = () => 1000; Math.random = () => .37;</script>"
    html = html.replace("<head>", "<head>" + clock, 1)
    host.write_text(
        '<!doctype html><meta charset="utf-8"><style>body{margin:0}'
        'iframe{display:block;width:100vw;height:100vh;border:0}</style>'
        '<script>window.events=[];window.onmessage=e=>{'
        'if(e.source===document.querySelector("iframe").contentWindow) events.push(e.data)'
        '}</script><iframe sandbox="allow-scripts" srcdoc="' + escape(html, quote=True) + '"></iframe>',
        encoding="utf-8",
    )
    cdp.evaluate("window.events = []")
    cdp.send("Page.navigate", url=host.as_uri())
    wait_for(lambda: cdp.evaluate("window.events?.some(e => e.type === 'WIDGET_STATE')"), "练习 iframe 未就绪")
    if cdp.iframe_sessions:
        cdp.send("Emulation.setEmulatedMedia", session=cdp.iframe_sessions[-1], features=media)
    assert cdp.frame_eval("document.documentElement.dataset.style || 'paper'") == style
    assert cdp.frame_eval("matchMedia('(prefers-reduced-motion: reduce)').matches") == (style == "paper")


def check_layout(cdp, style, size):
    assert cdp.frame_eval("""(() => {
      const visible = [...document.querySelectorAll('.foot .btn')]
        .filter(el => el.getClientRects().length);
      return document.documentElement.scrollWidth <= innerWidth && visible.every(el => {
        const r = el.getBoundingClientRect();
        return r.left >= 0 && r.right <= innerWidth && r.top >= 0 && r.bottom <= innerHeight;
      });
    })()"""), (style, size, "横向溢出或底栏按钮被裁")


def check_long_options(cdp, host, cfg, theme, style, size):
    long_option = "比完相邻的两张卡片，就把较大的卡片向后换一格，直到这一轮比较结束。"
    item = {**cfg["items"][0], "options": [f"{i}、{long_option * 9}" for i in range(1, 7)], "answer": 5}
    html = quiz.render_html({**cfg, "items": [item]}, theme)
    open_frame(cdp, host, html, size, style)
    check_layout(cdp, style, size)
    assert cdp.frame_eval("""(() => {
      const last = document.querySelector('#body .opt:last-child');
      if (last.getBoundingClientRect().bottom <= innerHeight) return false;
      last.scrollIntoView({block: 'end', behavior: 'instant'});
      const r = last.getBoundingClientRect();
      return scrollY > 0 && r.top >= 0 && r.bottom <= document.querySelector('.foot').getBoundingClientRect().top;
    })()"""), (style, size, "长选项未能滚动到底栏上方")
    check_layout(cdp, style, size)
    assert cdp.frame_eval(f"{ANSWER}(0, false)"), (style, size, "长选项提交失败")


def snapshot(cdp, confetti=False):
    # 保留答对彩纸的峰值帧。其余 CSS 动画停在结束位置，避免截到下一题切换时的抖动。
    cdp.frame_eval(f"""(async () => {{
      await document.fonts.ready;
      for (const animation of document.getAnimations()) {{
        if ({str(confetti).lower()} && animation.animationName === 'sceneConfetti') {{
          animation.pause();
          animation.currentTime = 230;
        }} else {{
          animation.finish();
        }}
      }}
      await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
      return true;
    }})()""")
    cdp.evaluate("new Promise(resolve => setTimeout(resolve, 100))")
    return base64.b64decode(cdp.send("Page.captureScreenshot", format="png")["data"])


def play(cdp, host, html, cfg, size, style, capture=True, baseline_css=None):
    open_frame(cdp, host, html, size, style)
    images = {}

    def take(state, confetti=False):
        if baseline_css is not None:
            cdp.frame_eval("window.scrollTo({top: 0, left: 0, behavior: 'instant'})")
        images[state] = snapshot(cdp, confetti)
        if baseline_css is not None:
            # 同一作答状态换回旧模板的样式，固定滚动和反馈计时造成的截图差异。
            saved = cdp.frame_eval("document.querySelector('style').textContent")
            cdp.frame_eval(f"document.querySelector('style').textContent = {json.dumps(baseline_css)}")
            try:
                compare(snapshot(cdp), images[state], state)
            finally:
                cdp.frame_eval(f"document.querySelector('style').textContent = {json.dumps(saved)}")

    check_layout(cdp, style, size)
    if style == "kid":
        assert cdp.frame_eval("getComputedStyle(document.querySelector('.tag')).display") == "none"
        assert cdp.frame_eval("""(() => {
          const button = document.querySelector('#submit-btn');
          if (!button.disabled) return false;
          document.querySelector('#body .opt').click();
          const css = getComputedStyle(button);
          return !button.disabled && css.backgroundImage.startsWith('linear-gradient')
            && css.boxShadow !== 'none' && button.getBoundingClientRect().height >= 52;
        })()"""), (style, size, "选中后提交按钮未进入立体高亮状态")
    if capture:
        take("question")
    for index, item in enumerate(cfg["items"]):
        assert cdp.frame_eval(f"{ANSWER}({index}, {str(index == 1).lower()})"), (style, item["id"])
        check_layout(cdp, style, size)
        if capture and index < 2:
            take("wrong" if index else "correct", confetti=style == "kid" and index == 0)
        cdp.frame_eval("document.querySelector('#next-btn').click()")
    assert cdp.frame_eval("document.querySelectorAll('.star.on').length") == 2
    result = wait_for(lambda: cdp.evaluate("events.find(e => e.event === 'quiz_result')"), "缺少 quiz_result")
    assert result["total"] == len(cfg["items"]) and result["correct"] == result["total"] - 1
    assert [item["type"] for item in result["items"]] == [item["type"] for item in cfg["items"]]
    assert result["retry"] is False and result["stars"] == 2
    check_layout(cdp, style, size)
    if capture:
        before = cfg["mastery_before"]
        after = before + cfg["mastery_alpha"] * (result["correct"] / result["total"] - before)
        percent = f"{int(after * 100 + .5)}%"
        wait_for(lambda: cdp.frame_eval(f"document.querySelector('.pct').textContent === {percent!r}"), "掌握度环未更新")
        take("result")
    cdp.frame_eval("document.querySelector('#more-btn').click(), document.querySelector('#retry-btn').click()")
    wait_for(lambda: cdp.evaluate("events.find(e => e.event === 'quiz_more')"), "缺少 quiz_more")
    assert cdp.frame_eval("document.querySelector('.hud .mode').textContent") == "错题再练"
    return images


def compare(before, after, state):
    from PIL import Image, ImageChops

    def pixels(data):
        with Image.open(io.BytesIO(data)) as image:
            return image.convert("RGB")

    difference = ImageChops.difference(pixels(before), pixels(after)).getbbox()
    assert difference is None, (state, difference)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, help="改动前的方格纸 quiz.html 模板，用于逐像素比对")
    args = parser.parse_args()

    staging = ROOT / "_待删除"
    staging.mkdir(exist_ok=True)
    profile_dir = Path(tempfile.mkdtemp(prefix="quiz-preview-chrome-", dir=staging))
    OUT.mkdir(parents=True, exist_ok=True)
    with (profile_dir / "chrome.log").open("w") as log:
        process = subprocess.Popen(
            [CHROME, "--headless=new", "--disable-gpu", "--disable-partial-raster", "--hide-scrollbars", "--no-first-run", "--no-default-browser-check",
             "--disable-background-networking", "--remote-allow-origins=*", "--remote-debugging-port=0",
             f"--user-data-dir={profile_dir}", "about:blank"],
            stdout=subprocess.DEVNULL, stderr=log,
        )
    host = profile_dir / "frame.html"
    cdp = None
    try:
        port = wait_for(lambda: (profile_dir / "DevToolsActivePort").read_text().splitlines()[0], "Chrome 未启动")
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(f"http://127.0.0.1:{port}/json/list", timeout=5) as response:
            tab = next(tab for tab in json.load(response) if tab["url"] == "about:blank")
        cdp = CDP(tab["webSocketDebuggerUrl"])
        cdp.send("Page.enable")
        cdp.send("Target.setAutoAttach", autoAttach=True, waitForDebuggerOnStart=False, flatten=True)
        for style, profile, cfg in preview_configs():
            theme = theme_css(profile)
            html = quiz.render_html(cfg, theme)
            (OUT / f"{style}.html").write_text(html, encoding="utf-8")
            baseline_css = None
            if style == "paper" and args.baseline:
                before = args.baseline.read_text(encoding="utf-8")
                baseline_css = before.split("<style>", 1)[1].split("</style>", 1)[0].replace("__THEME__", theme)
                widget_cfg = '<script type="application/json"'
                before = before.replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False).replace("</", "<\\/"))
                assert before.split(widget_cfg, 1)[1] == html.split(widget_cfg, 1)[1]
            for size in SIZES:
                images = play(cdp, host, html, cfg, size, style, baseline_css=baseline_css)
                key = f"{style}-{size[0]}x{size[1]}"
                for state, png in images.items():
                    (OUT / f"{key}-{state}.png").write_bytes(png)
                if baseline_css is not None:
                    print(f"{key}：与改动前 4 张截图逐像素一致", flush=True)
                print(f"{key}：{len(cfg['items'])} 题通关，4 张截图", flush=True)
                if style != "paper":
                    check_long_options(cdp, host, cfg, theme, style, size)
                    print(f"{key}：6 个长选项可滚动提交，底栏可见", flush=True)
            if style != "paper":
                play(cdp, host, html, cfg, (600, 520), style, capture=False)
                print(f"{style}-600x520：{len(cfg['items'])} 题通关，底栏可见", flush=True)
    finally:
        if cdp is not None:
            cdp.ws.close()
        process.terminate()
        process.wait(timeout=5)


if __name__ == "__main__":
    main()
