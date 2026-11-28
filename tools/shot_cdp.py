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
  frameeval:<js>            在产物 iframe（带 #widget-config 的那个，sandbox 跨域 / 独立进程也行）里执行 JS
  scroll:<sel>,<dy>         在元素上滚轮
  goto:<url>                在同一个浏览器里跳到另一个地址（cookie / localStorage 保留）
  type:<text>               往当前焦点输入文字（先 click 输入框）
  key:<Enter|Escape|...>    按一个键
  shot:<path>               中途截一张图（最后仍会按 --out 截一张）
  until:<js>                反复求值直到为真（最多 30 s），比固定 wait 稳
  media:<print|screen|>     模拟 CSS 媒体类型（print = 按打印样式渲染后再截屏；空 = 恢复）
  pdf:<path>                Page.printToPDF 打印成 PDF（用页面的 @page 尺寸，带背景色）

--steps-file <file>：步骤一行一个（JS 里可以有分号，# 开头的行是注释）。
--profile <dir>：用固定的浏览器用户目录（不删），多次运行之间保留登录 cookie 与 localStorage。
--width 375（手机）：窗口缩不到这么窄时改用 Emulation.setDeviceMetricsOverride 模拟设备尺寸。
结束时把页面的 console.error / warning 与未捕获异常打印成 "!! ..." 行（联调查错用）；步骤出错时也先截一张图再退出。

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

EDGE = (os.path.join(os.environ["ProgramFiles(x86)"], "Microsoft", "Edge", "Application", "msedge.exe")
        if os.name == "nt" else "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge")
# Mac 上没装 Edge 时用 Chrome（CDP 一样）
if not os.path.exists(EDGE) and os.path.exists("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"):
    EDGE = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"


class CDP:
    def __init__(self, ws_url: str) -> None:
        self.ws = websocket.create_connection(ws_url, timeout=60)
        self.seq = 0
        # sandbox iframe 在新版 Edge 里是独立进程（OOPIF）：Target.setAutoAttach 后记下它们的 sessionId
        self.iframe_sessions: list[str] = []
        # 页面 console.error / 未捕获异常（结束时打印，便于联调查错）
        self.errors: list[str] = []

    def _event(self, msg: dict) -> None:
        m = msg.get("method")
        if m == "Runtime.exceptionThrown":
            d = msg.get("params", {}).get("exceptionDetails", {})
            ex = d.get("exception", {}) or {}
            self.errors.append("EXCEPTION " + (ex.get("description") or d.get("text") or "")[:600])
        elif m == "Runtime.consoleAPICalled" and msg.get("params", {}).get("type") in ("error", "warning"):
            args = msg["params"].get("args", [])
            text = " ".join(str(a.get("value", a.get("description", ""))) for a in args)
            self.errors.append(f"CONSOLE.{msg['params']['type']} " + text[:600])
        if msg.get("method") == "Target.attachedToTarget":
            p = msg.get("params", {})
            if p.get("targetInfo", {}).get("type") == "iframe":
                self.iframe_sessions.append(p["sessionId"])
        elif msg.get("method") == "Target.detachedFromTarget":
            sid = msg.get("params", {}).get("sessionId")
            if sid in self.iframe_sessions:
                self.iframe_sessions.remove(sid)

    def send(self, method: str, session: str | None = None, **params):
        self.seq += 1
        mid = self.seq
        body = {"id": mid, "method": method, "params": params}
        if session:
            body["sessionId"] = session
        self.ws.send(json.dumps(body))
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get("id") == mid:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg.get("result", {})
            if "method" in msg:
                self._event(msg)

    def evaluate(self, expr: str, session: str | None = None, context_id: int | None = None):
        kw = {"contextId": context_id} if context_id else {}
        r = self.send("Runtime.evaluate", session=session, expression=expr, returnByValue=True,
                      awaitPromise=True, **kw)
        if r.get("exceptionDetails"):
            raise RuntimeError(str(r["exceptionDetails"]))
        return r["result"].get("value")

    def frame_eval(self, expr: str):
        """在带 #widget-config 的产物 iframe 里求值（先试独立进程的 iframe 会话，再试同进程子 frame）。"""
        wrapped = f"(document.getElementById('widget-config') ? {{ok: 1, v: ({expr})}} : null)"
        last_err = None
        for sid in reversed(list(self.iframe_sessions)):
            try:
                r = self.evaluate(wrapped, session=sid)
            except Exception as e:  # noqa: BLE001
                last_err = e
                continue
            if r:
                return r.get("v")
        tree = self.send("Page.getFrameTree")["frameTree"]
        for child in reversed(tree.get("childFrames", [])):
            try:
                ctx = self.send("Page.createIsolatedWorld", frameId=child["frame"]["id"], worldName="shot",
                                grantUniveralAccess=True)["executionContextId"]
                r = self.evaluate(wrapped, context_id=ctx)
            except Exception as e:  # noqa: BLE001
                last_err = e
                continue
            if r:
                return r.get("v")
        raise RuntimeError(f"找不到产物 iframe（#widget-config）或求值出错：{last_err}")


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


def run_steps(cdp: CDP, steps: str | list[str]) -> None:
    items = steps if isinstance(steps, list) else steps.split(";")
    for raw in [s for s in items if s.strip() and not s.lstrip().startswith("#")]:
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
        elif op == "frameeval":
            print("  frameeval ->", json.dumps(cdp.frame_eval(arg), ensure_ascii=False))
            continue
        elif op == "goto":
            cdp.send("Page.navigate", url=arg)
            time.sleep(2.5)
        elif op == "type":
            cdp.send("Input.insertText", text=arg)
        elif op == "key":
            codes = {"Enter": 13, "Escape": 27, "Tab": 9, "Backspace": 8}
            vk = codes.get(arg, 0)
            extra = {"text": chr(13)} if arg == "Enter" else {}
            cdp.send("Input.dispatchKeyEvent", type="keyDown", key=arg, code=arg,
                     windowsVirtualKeyCode=vk, **extra)
            cdp.send("Input.dispatchKeyEvent", type="keyUp", key=arg, code=arg, windowsVirtualKeyCode=vk)
        elif op == "shot":
            shot = cdp.send("Page.captureScreenshot", format="png")
            with open(arg, "wb") as f:
                f.write(base64.b64decode(shot["data"]))
            print(f"  SHOT {arg}", flush=True)
            continue
        elif op == "media":
            cdp.send("Emulation.setEmulatedMedia", media=arg)
        elif op == "pdf":
            res = cdp.send("Page.printToPDF", printBackground=True, preferCSSPageSize=True)
            with open(arg, "wb") as f:
                f.write(base64.b64decode(res["data"]))
            print(f"  PDF {arg}", flush=True)
            continue
        elif op == "until":
            t0 = time.time()
            while not cdp.evaluate(arg):
                if time.time() - t0 > 30:
                    raise RuntimeError(f"等不到: {arg}")
                time.sleep(0.3)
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
    ap.add_argument("--steps-file", default="", help="步骤写在文件里，一行一步（JS 里可以有分号；# 开头是注释）")
    ap.add_argument("--profile", default="", help="固定的浏览器用户目录（保留 cookie / localStorage，不删）")
    ap.add_argument("--browser-arg", action="append", default=[],
                    help="额外的浏览器启动参数，可重复（如实时通话截图用 --use-fake-ui-for-media-stream --use-fake-device-for-media-stream）")
    a = ap.parse_args()

    port = free_port()
    prof = a.profile or tempfile.mkdtemp(prefix="edge-cdp-")
    if a.profile:
        os.makedirs(prof, exist_ok=True)
    proc = subprocess.Popen(
        [EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
         "--no-default-browser-check", f"--user-data-dir={prof}",
         f"--remote-debugging-port={port}", "--remote-allow-origins=*",
         f"--window-size={a.width},{a.height}", *a.browser_arg,
         "about:blank"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    cdp = None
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
        cdp.send("Target.setAutoAttach", autoAttach=True, waitForDebuggerOnStart=False, flatten=True)
        # 不调 Emulation.setDeviceMetricsOverride：那会让 vh 单位按覆盖前的窗口算，
        # 底部输入框被挤出视口。改成量一次 innerWidth/Height，把窗口放大到浏览器
        # 边框那点差值，让视口正好是 --width × --height（缩放随系统 DPI，本机 1.5）。
        win = cdp.send("Browser.getWindowForTarget")["windowId"]
        iw, ih = cdp.evaluate("[innerWidth, innerHeight]")
        if (iw, ih) != (a.width, a.height):
            cdp.send("Browser.setWindowBounds", windowId=win,
                     bounds={"width": a.width + (a.width - iw),
                             "height": a.height + (a.height - ih)})
        iw, ih = cdp.evaluate("[innerWidth, innerHeight]")
        if (iw, ih) != (a.width, a.height):
            # 无头 Edge 的窗口有最小宽度（约 480），手机宽度只能用设备尺寸模拟
            cdp.send("Emulation.setDeviceMetricsOverride", width=a.width, height=a.height,
                     deviceScaleFactor=2, mobile=a.width < 768)
        cdp.send("Page.navigate", url=a.url)
        time.sleep(a.settle / 1000)
        if a.steps_file:
            with open(a.steps_file, encoding="utf-8") as f:
                run_steps(cdp, f.read().splitlines())
        else:
            run_steps(cdp, a.steps)
        shot = cdp.send("Page.captureScreenshot", format="png")
        with open(a.out, "wb") as f:
            f.write(base64.b64decode(shot["data"]))
        print(f"SHOT {a.out} {os.path.getsize(a.out)} bytes")
        return 0
    except Exception:
        if cdp is not None:
            shot = cdp.send("Page.captureScreenshot", format="png")
            with open(a.out, "wb") as f:
                f.write(base64.b64decode(shot["data"]))
            print(f"SHOT(出错时) {a.out}")
        raise
    finally:
        if cdp is not None:
            try:
                cdp.ws.settimeout(0.3)
                while True:
                    cdp._event(json.loads(cdp.ws.recv()))
            except Exception:  # noqa: BLE001
                pass
            for e in cdp.errors:
                print("  !!", e)
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except Exception:  # noqa: BLE001
            proc.kill()
        if not a.profile:
            shutil.rmtree(prof, ignore_errors=True)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
