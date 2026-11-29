"""从成片里抽帧逐张看（照 DarkKandaoMaster_Video/_tools/grab_frames.py）。默认按时间线自动挑：
每条旁白开头 +12 帧、中间、语音结束前 3 帧；也可以追加 名字=帧号。
    python scripts/grab_frames.py sorting-p2 [名字=帧号 ...]   # → 抽帧/sorting-p2/*.png，另拼一张 _总览.jpg
"""
import json, math, re, subprocess, sys
from pathlib import Path

PROJ = Path(__file__).resolve().parents[1]
vid = sys.argv[1]
video = PROJ.parents[1] / "packs" / "k12-ai" / "videos" / f"{vid}.mp4"
out = PROJ / "抽帧" / vid
out.mkdir(parents=True, exist_ok=True)
gen = (PROJ / "src" / vid / "narration.generated.ts").read_text(encoding="utf-8")
clips = {m.group(1): (int(m.group(2)), float(m.group(3))) for m in re.finditer(r'\{ id: "([^"]+)".*?frames: (\d+), onset: [\d.]+, end: ([\d.]+)', gen)}
tl = (PROJ / "src" / vid / "timeline.ts").read_text(encoding="utf-8")
plan = [(i, int(g)) for i, g in re.findall(r'\["(\w+)", (\d+)\]', tl)]
picks = []
cur = 0
for cid, gap in plan:
    fr, end = clips[cid]
    at = cur + gap
    e = at + math.ceil(end * 30)
    picks += [(f"{cid}-a", at + 12), (f"{cid}-m", (at + e) // 2), (f"{cid}-z", e - 3)]
    cur = at + fr
for arg in sys.argv[2:]:
    n, f = arg.split("=")
    picks.append((n, int(f)))
files = []
for name, frame in picks:
    dst = out / f"{frame:05d}-{name}.png"
    r = subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-ss", f"{frame / 30 + 0.001:.3f}", "-i", str(video),
                        "-frames:v", "1", str(dst)], capture_output=True, text=True)
    if r.returncode == 0:
        files.append(dst)
    else:
        print("ERR", dst.name, r.stderr[-200:])
# 总览：每张缩到 640×360，4 列
from PIL import Image, ImageDraw
files.sort()
cols = 4
W, H = 640, 360
rows = math.ceil(len(files) / cols)
sheet = Image.new("RGB", (W * cols, H * rows), "white")
d = ImageDraw.Draw(sheet)
for k, p in enumerate(files):
    im = Image.open(p).convert("RGB").resize((W, H))
    x, y = (k % cols) * W, (k // cols) * H
    sheet.paste(im, (x, y))
    d.rectangle([x, y, x + 150, y + 22], fill="black")
    d.text((x + 4, y + 4), p.stem, fill="white")
sheet.save(out / "_总览.jpg", quality=80)
print(f"{len(files)} 张 → {out.relative_to(PROJ)}/（总览 _总览.jpg）")
