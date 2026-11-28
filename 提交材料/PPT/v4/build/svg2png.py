"""SVG / 自包含 HTML → PNG（示意图、吉祥物用）。

做法：起一个无头 Chrome（Mac）/ Edge（Windows）（--remote-debugging-port），用 CDP：
  Emulation.setDeviceMetricsOverride(deviceScaleFactor=dpr) → 打开 file:// 页面
  → 等 document.fonts.ready → 量目标元素（[data-shot] > body 第一个子元素）的包围盒
  → Page.captureScreenshot(clip=包围盒, captureBeyondViewport) 。
transparent=True 时把默认底色设为全透明（页面自己别画 body 背景）。

用法：
  python build/svg2png.py diagrams/sample_architecture.html [-o out.png] [--dpr 3] [--transparent]
  python build/svg2png.py assets/mascot_p1.svg --dpr 1 --transparent
  可以一次给多个输入（共用一个浏览器），此时 -o 不可用，输出与输入同名 .png。

注意（坑）：
- 不要引外部 CDN / Google Fonts：示意图字体用系统黑体（diagrams/style.css 的 --font：Mac 苹方 / Windows 微软雅黑），
  不用 @font-face 引字体文件。
- 截图前必须 await document.fonts.ready，否则第一张图可能还是回退字体。
- 新版 Edge 无头启动会先挂一个 edge://sync-confirmation 页，要挑我们自己的 about:blank 标签。
"""
from __future__ import annotations

import argparse
import base64
import json
import re
import shutil
import socket
import os
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path

import websocket  # type: ignore

_CANDIDATES = ([os.path.join(os.environ.get("ProgramFiles(x86)", ""), "Microsoft", "Edge", "Application", "msedge.exe")]
               if os.name == "nt" else
               ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"])
EDGE = next((c for c in _CANDIDATES if os.path.exists(c)), _CANDIDATES[0])
CACHE = Path(__file__).resolve().parent / "_cache"


class _CDP:
    def __init__(self, ws_url: str) -> None:
        self.ws = websocket.create_connection(ws_url, timeout=60)
        self.seq = 0

    def send(self, method: str, **params):
        self.seq += 1
        mid = self.seq
        self.ws.send(json.dumps({"id": mid, "method": method, "params": params}))
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get("id") == mid:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg.get("result", {})

    def eval(self, expr: str):
        r = self.send("Runtime.evaluate", expression=expr, awaitPromise=True, returnByValue=True)
        if "exceptionDetails" in r:
            raise RuntimeError(f"JS 出错：{r['exceptionDetails']}")
        return r["result"].get("value")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Browser:
    """一个无头 Edge；with Browser() as b: b.shot(...)"""

    def __enter__(self) -> "Browser":
        self.port = _free_port()
        self.prof = str(CACHE / "browser-profile")   # 固定目录反复用（本项目不删文件）
        Path(self.prof).mkdir(parents=True, exist_ok=True)
        self.proc = subprocess.Popen(
            [EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
             "--no-default-browser-check", "--allow-file-access-from-files",
             f"--user-data-dir={self.prof}", f"--remote-debugging-port={self.port}",
             "--remote-allow-origins=*", "--window-size=1600,1000", "about:blank"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        ws_url = None
        for _ in range(60):
            time.sleep(0.5)
            try:
                tabs = json.load(urllib.request.urlopen(f"http://127.0.0.1:{self.port}/json"))
                page = [t for t in tabs if t["type"] == "page" and t.get("url", "").startswith("about:blank")]
                if page:
                    ws_url = page[0]["webSocketDebuggerUrl"]
                    break
            except Exception:  # noqa: BLE001
                pass
        if not ws_url:
            self.__exit__()
            raise RuntimeError("连不上无头 Edge 的 CDP")
        self.cdp = _CDP(ws_url)
        self.cdp.send("Page.enable")
        self.cdp.send("Runtime.enable")
        return self

    def __exit__(self, *exc) -> None:
        try:
            self.proc.terminate()
            self.proc.wait(timeout=10)
        except Exception:  # noqa: BLE001
            self.proc.kill()

    def shot(self, src: Path, out: Path, dpr: float = 2, transparent: bool = False,
             width: int | None = None, height: int | None = None) -> Path:
        src, out = Path(src).resolve(), Path(out).resolve()
        url = src.as_uri()
        if src.suffix.lower() == ".svg":
            # 包一层 HTML，按 svg 的 width/height（没有就 viewBox）定视口
            text = src.read_text(encoding="utf-8")
            m_w = re.search(r'<svg[^>]*\swidth="([\d.]+)', text)
            m_h = re.search(r'<svg[^>]*\sheight="([\d.]+)', text)
            vb = re.search(r'viewBox="[\d.\-]+ [\d.\-]+ ([\d.]+) ([\d.]+)"', text)
            width = width or int(float(m_w.group(1) if m_w else vb.group(1)))
            height = height or int(float(m_h.group(1) if m_h else vb.group(2)))
            wrap = CACHE / f"svg2png-{src.stem}.html"
            wrap.write_text(
                "<!doctype html><meta charset=utf-8><style>html,body{margin:0;background:transparent}"
                f"img{{display:block;width:{width}px;height:{height}px}}</style>"
                f'<img data-shot src="{url}">', encoding="utf-8")
            url = wrap.as_uri()
        width, height = width or 1600, height or 1000
        c = self.cdp
        c.send("Emulation.setDeviceMetricsOverride", width=width, height=height,
               deviceScaleFactor=dpr, mobile=False)
        if transparent:
            c.send("Emulation.setDefaultBackgroundColorOverride", color={"r": 0, "g": 0, "b": 0, "a": 0})
        else:
            c.send("Emulation.setDefaultBackgroundColorOverride")
        c.send("Page.navigate", url=url)
        # 等加载完成 + 字体 + 图片
        c.eval("""new Promise(r => { const ok = () => document.fonts.ready.then(() =>
                 Promise.all([...document.images].map(i => i.complete ? 0 : new Promise(z => { i.onload = i.onerror = z; })))
               ).then(() => setTimeout(r, 150));
               document.readyState === 'complete' ? ok() : addEventListener('load', ok); })""")
        rect = c.eval("""(() => { const el = document.querySelector('[data-shot]') || document.body.firstElementChild;
                 const b = el.getBoundingClientRect(); return [b.x, b.y, b.width, b.height]; })()""")
        x, y, w, h = rect
        shot = c.send("Page.captureScreenshot", format="png", captureBeyondViewport=True, fromSurface=True,
                      clip={"x": x, "y": y, "width": w, "height": h, "scale": 1})
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(base64.b64decode(shot["data"]))
        return out


def render(src, out=None, dpr: float = 2, transparent: bool = False, **kw) -> Path:
    src = Path(src)
    out = Path(out) if out else src.with_suffix(".png")
    with Browser() as b:
        return b.shot(src, out, dpr=dpr, transparent=transparent, **kw)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("src", nargs="+")
    ap.add_argument("-o", "--out")
    ap.add_argument("--dpr", type=float, default=2)
    ap.add_argument("--transparent", action="store_true")
    ap.add_argument("--width", type=int)
    ap.add_argument("--height", type=int)
    a = ap.parse_args()
    if a.out and len(a.src) > 1:
        ap.error("多个输入时不能用 -o")
    with Browser() as b:
        for s in a.src:
            out = Path(a.out) if a.out else Path(s).with_suffix(".png")
            p = b.shot(Path(s), out, dpr=a.dpr, transparent=a.transparent, width=a.width, height=a.height)
            from PIL import Image
            print("PNG", p, Image.open(p).size)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
