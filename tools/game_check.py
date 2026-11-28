"""用本机无头 Chrome 验收自动通关，并保留三种尺寸的首屏截图。"""

import re
import struct
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from game_preview import GAMES, PREVIEWS

CHROME = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
SHOTS = PREVIEWS / "shots"
SIZES = ((600, 520), (1000, 640), (1200, 720))
SCREENSHOT_RETRIES = 2


def chrome(size, *args):
    width, height = size
    return subprocess.run(
        [str(CHROME), "--headless=new", "--disable-background-networking",
         "--no-first-run", "--no-default-browser-check", "--force-device-scale-factor=1",
         f"--window-size={width},{height}", *args],
        capture_output=True, text=True, timeout=30, check=False,
    )


def autosolve(url):
    try:
        dom = chrome((1000, 640), "--virtual-time-budget=20000", "--dump-dom", url + "#autosolve")
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"失败（{type(exc).__name__}）"
    if dom.returncode != 0:
        return f"失败（Chrome 退出码 {dom.returncode}）"
    body = re.search(r"<body\b([^>]*)>", dom.stdout, re.IGNORECASE)
    attributes = body[1] if body else ""
    if not re.search(r'\bdata-done="1"', attributes):
        return "失败（缺少完成标记）"
    if not re.search(r'\bdata-stars="3"', attributes):
        return "失败（未获 3 星）"
    return "3 星"


def screenshot(url, stem, size):
    width, height = size
    shot = SHOTS / f"{stem}.{width}x{height}.png"
    for attempt in range(1, SCREENSHOT_RETRIES + 2):
        try:
            before = shot.stat().st_mtime_ns if shot.exists() else None
            result = chrome(size, "--virtual-time-budget=500", f"--screenshot={shot}", url)
            if result.returncode != 0 or not shot.is_file() or shot.stat().st_mtime_ns == before:
                continue
            # 核对新文件的 PNG 格式和尺寸，避免把旧图误判为本次产物。
            with shot.open("rb") as file:
                header = file.read(24)
        except (OSError, subprocess.TimeoutExpired):
            continue
        if len(header) == 24 and header.startswith(b"\x89PNG\r\n\x1a\n") and struct.unpack(">II", header[16:24]) == size:
            return "通过" if attempt == 1 else f"通过（重试 {attempt - 1} 次）"
    return "失败"


def check(stem):
    page = PREVIEWS / f"{stem}.html"
    if not page.is_file():
        return "失败（未生成 HTML）", ["—"] * len(SIZES)
    url = page.as_uri()
    return autosolve(url), [screenshot(url, stem, size) for size in SIZES]


def main():
    if not CHROME.is_file():
        print(f"找不到 Chrome：{CHROME}")
        return 1
    SHOTS.mkdir(exist_ok=True)
    stems = [f"{game}.{style}" for game in GAMES for style in ("kid", "teen")]
    columns = ["示例", "自动通关", *(f"{w}×{h}" for w, h in SIZES)]
    print("| " + " | ".join(columns) + " |", flush=True)
    print("|" + "---|" * len(columns), flush=True)
    passed = 0
    screenshots_passed = 0
    with ThreadPoolExecutor(max_workers=3) as pool:
        for stem, (solve, shots) in zip(stems, pool.map(check, stems)):
            print("| " + " | ".join([stem, solve, *shots]) + " |", flush=True)
            captured = sum(result.startswith("通过") for result in shots)
            screenshots_passed += captured
            passed += solve == "3 星" and captured == len(SIZES)
    print(f"通过 {passed} / {len(stems)}，截图 {screenshots_passed} / {len(stems) * len(SIZES)}")
    return 0 if passed == len(stems) else 1


if __name__ == "__main__":
    raise SystemExit(main())
