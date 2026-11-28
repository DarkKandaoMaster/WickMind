# -*- coding: utf-8 -*-
"""海报 v2 截图用：一个常驻的无头 Edge（固定调试端口），每次命令连上去跑几步再断开，
这样可以一步一步地交互（登录 → 进节页 → 让小灯出产物 → 截图），并且按 DPR 2～3 截高清图。

  python cdp_drive.py start [--port 9333]
  python cdp_drive.py run [--w 1440 --h 900 --dpr 2.5] --steps "goto:http://…;wait:2000;shot:x.png"
  python cdp_drive.py run --steps-file steps.txt
  python cdp_drive.py stop

步骤沿用 tools/shot_cdp.py 的写法，另加：
  clip:<css 选择器或 text=…>|<路径>     只截这个元素（按 DPR 的高清像素）
  cliprect:<x>,<y>,<w>,<h>|<路径>       截视口里一块矩形（CSS 像素）
  vp:<w>,<h>[,<dpr>]                    改视口尺寸
"""
from __future__ import annotations

import argparse
import base64
import json
import tempfile
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import shot_cdp  # noqa: E402

STATE = HERE / "_edge_state.json"
SCRATCH_PROFILE = Path(tempfile.gettempdir()) / "wm-poster-edge"


def start(port: int) -> None:
    SCRATCH_PROFILE.mkdir(parents=True, exist_ok=True)
    proc = subprocess.Popen(
        [shot_cdp.EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
         "--no-default-browser-check", f"--user-data-dir={SCRATCH_PROFILE}",
         f"--remote-debugging-port={port}", "--remote-allow-origins=*", "--window-size=1440,900",
         "--autoplay-policy=no-user-gesture-required", "about:blank"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
    STATE.write_text(json.dumps({"pid": proc.pid, "port": port}), encoding="utf-8")
    for _ in range(40):
        time.sleep(0.5)
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/json").read()
            print("edge up pid", proc.pid, "port", port)
            return
        except Exception:  # noqa: BLE001
            pass
    print("edge not reachable")


def connect() -> shot_cdp.CDP:
    st = json.loads(STATE.read_text(encoding="utf-8"))
    tabs = json.load(urllib.request.urlopen(f"http://127.0.0.1:{st['port']}/json"))
    pages = [t for t in tabs if t["type"] == "page" and not t.get("url", "").startswith("edge://")]
    cdp = shot_cdp.CDP(pages[0]["webSocketDebuggerUrl"])
    cdp.send("Page.enable")
    cdp.send("Runtime.enable")
    cdp.send("Target.setAutoAttach", autoAttach=True, waitForDebuggerOnStart=False, flatten=True)
    return cdp


def viewport(cdp, w, h, dpr):
    cdp.send("Emulation.setDeviceMetricsOverride", width=w, height=h, deviceScaleFactor=dpr, mobile=w < 768)


def capture(cdp, x, y, w, h, path):
    shot = cdp.send("Page.captureScreenshot", format="png",
                    clip={"x": x, "y": y, "width": w, "height": h, "scale": 1})
    Path(path).write_bytes(base64.b64decode(shot["data"]))
    print(f"  CLIP {path} ({w:.0f}x{h:.0f} css)", flush=True)


def run(cdp, steps: list[str], w, h, dpr) -> None:
    viewport(cdp, w, h, dpr)
    for raw in [s for s in steps if s.strip() and not s.lstrip().startswith("#")]:
        op, _, arg = raw.strip().partition(":")
        if op == "clip":
            sel, path = arg.rsplit("|", 1)
            r = shot_cdp.rect(cdp, sel)
            capture(cdp, r["x"], r["y"], r["w"], r["h"], path)
        elif op == "cliprect":
            box, path = arg.rsplit("|", 1)
            x, y, cw, ch = (float(v) for v in box.split(","))
            capture(cdp, x, y, cw, ch, path)
        elif op == "framesall":   # 在每个独立进程 iframe 里求值，打印各自结果
            for sid in list(cdp.iframe_sessions):
                try:
                    print("  frame", sid[:8], "->", json.dumps(cdp.evaluate(arg, session=sid), ensure_ascii=False)[:800])
                except Exception as e:  # noqa: BLE001
                    print("  frame", sid[:8], "err", str(e)[:200])
        elif op == "vp":
            v = [float(x) for x in arg.split(",")]
            viewport(cdp, int(v[0]), int(v[1]), v[2] if len(v) > 2 else dpr)
            print(f"  vp {arg}")
        else:
            shot_cdp.run_steps(cdp, [raw])


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["start", "run", "stop"])
    ap.add_argument("--port", type=int, default=9333)
    ap.add_argument("--w", type=int, default=1440)
    ap.add_argument("--h", type=int, default=900)
    ap.add_argument("--dpr", type=float, default=2.5)
    ap.add_argument("--steps", default="")
    ap.add_argument("--steps-file", default="")
    a = ap.parse_args()
    if a.cmd == "start":
        start(a.port)
        return
    if a.cmd == "stop":
        st = json.loads(STATE.read_text(encoding="utf-8"))
        subprocess.run(["taskkill", "/PID", str(st["pid"]), "/T", "/F"])
        return
    cdp = connect()
    steps = (Path(a.steps_file).read_text(encoding="utf-8").splitlines() if a.steps_file
             else a.steps.split(";"))
    try:
        run(cdp, steps, a.w, a.h, a.dpr)
    finally:
        for e in cdp.errors[-8:]:
            print("!!", e[:300])


if __name__ == "__main__":
    main()
