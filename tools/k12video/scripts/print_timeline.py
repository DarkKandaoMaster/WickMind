"""打印某条视频的时间线（与 src/base/timeline.ts 同一算法），给抽帧挑时刻用。
    python scripts/print_timeline.py sorting-p2
输出每条旁白的起止帧与各分句的绝对帧。"""
import json, math, re, sys
from pathlib import Path

PROJ = Path(__file__).resolve().parents[1]
vid = sys.argv[1]
gen = (PROJ / "src" / vid / "narration.generated.ts").read_text(encoding="utf-8")
clips = {}
for m in re.finditer(r'\{ id: "([^"]+)".*?frames: (\d+), onset: ([\d.]+), end: ([\d.]+), segs: (\[.*?\]), subs', gen):
    clips[m.group(1)] = dict(frames=int(m.group(2)), onset=float(m.group(3)), end=float(m.group(4)), segs=json.loads(m.group(5)))
tl = (PROJ / "src" / vid / "timeline.ts").read_text(encoding="utf-8")
plan = [(i, int(g)) for i, g in re.findall(r'\["(\w+)", (\d+)\]', tl)]
tail = int(re.search(r"buildTimeline\(CLIPS, PLAN, (\d+)\)", tl).group(1))
cur = 0
rows = []
for cid, gap in plan:
    c = clips[cid]
    at = cur + gap
    segs = "  ".join(f"{at + round(s['t'] * 30)}:{s['text'][:8]}" for s in c["segs"])
    print(f"{cid:<5} at {at:>5} ({at/30:6.2f}s) end {at + math.ceil(c['end']*30):>5}  | {segs}")
    rows.append((cid, at, at + math.ceil(c['end'] * 30)))
    cur = at + c["frames"]
print(f"TOTAL {cur + tail} frames = {(cur + tail)/30:.2f}s")
