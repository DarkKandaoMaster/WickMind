"""可交互的无头截图：shot.ps1 只能截静态 URL，需要 hover / 点击（抽屉、侧边栏悬浮按钮、
iframe 里的组件）时用这个。做法是起一个带 --remote-debugging-port 的无头 Edge，用 CDP
(websocket) 驱动，最后 Page.captureScreenshot。

用法：
  python tools/shot_cdp.py --url http://localhost:3000/ --out x.png \
      --steps "wait:2000;hover:text=学习记录;click:text=学习记录;wait:800"

步骤（分号分隔，按顺序执行）：
  wait:<ms>                 等待毫秒
  hover:<sel>               鼠标移到元素中心（触发 CSS :hover，不点击）
  click:<sel>               在元素中心按下并抬起左键（hover 状态保留）
  xy:<x>,<y>                鼠标移到绝对坐标（用于 iframe 内部）
  clickxy:<x>,<y>           在绝对坐标点击（sandbox iframe 跨域，只能按坐标点）
  frameclick:<sel>,<dx>,<dy>  在某元素（通常是 iframe）左上角偏移 (dx,dy) 处点击
  eval:<js>                 在页面里执行 JS（比如写 localStorage）
  scroll:<sel>,<dy>         在元素上滚轮

<sel> 支持两种写法：`text=某段文字`（按可见文本找最内层元素）或普通 CSS 选择器。

依赖：websocket-client（myenv 已装）。
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

import websocket  # type: ignore

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"


class CDP:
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

    def evaluate(self, expr: str):
        r = self.send("Runtime.evaluate", expression=expr, returnByValue=True,
                      awaitPromise=True)
        if r.get("exceptionDetails"):
            raise RuntimeError(str(r["exceptionDetails"]))
        return r["result"].get("value")


FIND_JS = r"""
(function(sel){
  if (sel.startsWith('text=')) {
    const t = sel.slice(5);
    const hits = [...document.querySelectorAll('body *')].filter(
      e => e.textContent && e.textContent.trim().includes(t) && e.offsetParent !== null);
    // 取最内层（没有同样命中的子元素）的那个
    const el = hits.filter(e => !hits.some(o => o !== e && e.contains(o))).pop();
    if (!el) return null;
    const r = el.getBoundingClientRect();
    return {x: r.x, y: r.y, w: r.width, h: r.height};
  }
  const el = document.querySelector(sel);
  if (!el) return null;
  const r = el.getBoundingClientRect();
  return {x: r.x, y: r.y, w: r.width, h: r.height};
})(%s)
"""


def rect(cdp: CDP, sel: str):
    r = cdp.evaluate(FIND_JS % json.dumps(sel))
    if not r:
        raise RuntimeError(f"找不到元素: {sel}")
    return r


def mouse(cdp: CDP, kind: str, x: float, y: float) -> None:
    kw = {"type": kind, "x": x, "y": y, "button": "left", "clickCount": 1,
          "buttons": 1 if kind == "mouseReleased" else 0}
    if kind == "mouseMoved":
        kw["button"] = "none"
        kw["clickCount"] = 0
        kw["buttons"] = 0
    cdp.send("Input.dispatchMouseEvent", **kw)


def click_at(cdp: CDP, x: float, y: float) -> None:
    mouse(cdp, "mouseMoved", x, y)
    time.sleep(0.1)
    mouse(cdp, "mousePressed", x, y)
    time.sleep(0.05)
    mouse(cdp, "mouseReleased", x, y)


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def run_steps(cdp: CDP, steps: str) -> None:
    for raw in [s for s in steps.split(";") if s.strip()]:
        op, _, arg = raw.strip().partition(":")
        if op == "wait":
            time.sleep(int(arg) / 1000)
        elif op == "hover":
            r = rect(cdp, arg)
            mouse(cdp, "mouseMoved", r["x"] + r["w"] / 2, r["y"] + r["h"] / 2)
        elif op == "click":
            r = rect(cdp, arg)
            click_at(cdp, r["x"] + r["w"] / 2, r["y"] + r["h"] / 2)
        elif op == "xy":
            x, y = (float(v) for v in arg.split(","))
            mouse(cdp, "mouseMoved", x, y)
        elif op == "clickxy":
            x, y = (float(v) for v in arg.split(","))
            click_at(cdp, x, y)
        elif op == "frameclick":
            sel, dx, dy = arg.rsplit(",", 2)
            r = rect(cdp, sel)
            click_at(cdp, r["x"] + float(dx), r["y"] + float(dy))
        elif op == "scroll":
            sel, dy = arg.rsplit(",", 1)
            r = rect(cdp, sel)
            cdp.send("Input.dispatchMouseEvent", type="mouseWheel",
                     x=r["x"] + r["w"] / 2, y=r["y"] + r["h"] / 2,
                     deltaX=0, deltaY=float(dy))
        elif op == "eval":
            print("  eval ->", json.dumps(cdp.evaluate(arg), ensure_ascii=False))
            continue
        else:
            raise SystemExit(f"未知步骤: {raw}")
        print(f"  step {op}:{arg[:40]}", flush=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--steps", default="wait:2000")
    ap.add_argument("--width", type=int, default=1440)
    ap.add_argument("--height", type=int, default=900)
    ap.add_argument("--settle", type=int, default=2500, help="导航后先等多少毫秒再执行步骤")
    a = ap.parse_args()

    port = free_port()
    prof = tempfile.mkdtemp(prefix="edge-cdp-")
    proc = subprocess.Popen(
        [EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
         "--no-default-browser-check", f"--user-data-dir={prof}",
         f"--remote-debugging-port={port}", "--remote-allow-origins=*",
         f"--window-size={a.width},{a.height}",
         "about:blank"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        ws_url = None
        for _ in range(60):
            time.sleep(0.5)
            try:
                tabs = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json"))
                # 新版 Edge 无头启动时会先挂一个 edge://sync-confirmation 页，要挑我们自己的 about:blank
                page = [t for t in tabs if t["type"] == "page" and t.get("url", "").startswith("about:blank")]
                if page:
                    ws_url = page[0]["webSocketDebuggerUrl"]
                    break
            except Exception:  # noqa: BLE001
                pass
        if not ws_url:
            print("NOSHOT 连不上 CDP")
            return 1
        cdp = CDP(ws_url)
        cdp.send("Page.enable")
        cdp.send("Runtime.enable")
        # 不调 Emulation.setDeviceMetricsOverride：那会让 vh 单位按覆盖前的窗口算，
        # 底部输入框被挤出视口。改成量一次 innerWidth/Height，把窗口放大到浏览器
        # 边框那点差值，让视口正好是 --width × --height（缩放随系统 DPI，本机 1.5）。
        win = cdp.send("Browser.getWindowForTarget")["windowId"]
        iw, ih = cdp.evaluate("[innerWidth, innerHeight]")
        if (iw, ih) != (a.width, a.height):
            cdp.send("Browser.setWindowBounds", windowId=win,
                     bounds={"width": a.width + (a.width - iw),
                             "height": a.height + (a.height - ih)})
        cdp.send("Page.navigate", url=a.url)
        time.sleep(a.settle / 1000)
        run_steps(cdp, a.steps)
        shot = cdp.send("Page.captureScreenshot", format="png")
        with open(a.out, "wb") as f:
            f.write(base64.b64decode(shot["data"]))
        print(f"SHOT {a.out} {os.path.getsize(a.out)} bytes")
        return 0
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except Exception:  # noqa: BLE001
            proc.kill()
        shutil.rmtree(prof, ignore_errors=True)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
