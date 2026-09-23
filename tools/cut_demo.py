"""按 timeline.json 剪辑：>阈值的 wait 段保留前 KEEP_A 秒与后 KEEP_B 秒；指定 op（quiz/code_fix）按倍速快进。"""
import json, os, re, shutil, subprocess, sys
from pathlib import Path
# 与 record_demo.py 同一套：WICKMIND_FFMPEG 环境变量 → myenv 的 Library/bin → PATH
_MYENV_FFMPEG = r"D:\Programs\DevEnvironments\Anaconda\anaconda3\envs\myenv\Library\bin\ffmpeg.exe"
FF = os.environ.get("WICKMIND_FFMPEG") or (_MYENV_FFMPEG if os.path.exists(_MYENV_FFMPEG) else (shutil.which("ffmpeg") or "ffmpeg"))
tl = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
src, dst = Path(sys.argv[2]), Path(sys.argv[3])
KEEP_A, KEEP_B, FAST = float(sys.argv[4]), float(sys.argv[5]), float(sys.argv[6])
FAST_OPS = set(sys.argv[7].split(",")) if len(sys.argv) > 7 and sys.argv[7] else set()
dur = tl["duration"]
waits = [s for s in tl["steps"] if s["op"] == "wait" and "t1" in s]
merged = []
for s in waits:
    if merged and s["t0"] - merged[-1][1] < 0.5:
        merged[-1][1] = s["t1"]; merged[-1][2].append(s["i"])
    else:
        merged.append([s["t0"], s["t1"], [s["i"]]])
# 区段表：(a, b, 倍速)，倍速 0 = 剪掉
segs = []
for a, b, ids in merged:
    if b - a > KEEP_A + KEEP_B + 1:
        segs.append((a + KEEP_A, b - KEEP_B, 0.0, f"等待 步骤{ids}"))
for s in tl["steps"]:
    if s["op"] in FAST_OPS and "t1" in s:
        segs.append((s["t0"], s["t1"], FAST, f"{s['op']} ×{FAST}"))
segs.sort()
pieces, cur = [], 0.0
for a, b, sp, why in segs:
    # 等待段与快进段可能重叠：已被前一段覆盖的部分裁掉，整段被覆盖就丢弃，保证 pieces 单调不重叠
    if b <= cur: continue
    if a < cur: a = cur
    if a > cur: pieces.append((cur, a, 1.0))
    pieces.append((a, b, sp)); cur = b
    print(f"{why:18s} {a:7.1f} – {b:7.1f}（{b - a:5.1f}s）")
pieces.append((cur, dur, 1.0))
def newlen(a, b, sp): return 0.0 if sp == 0 else (b - a) / sp
total = sum(newlen(*p) for p in pieces)
print(f"原 {dur:.1f}s → 剪后 {total:.1f}s（{int(total // 60)}:{total % 60:04.1f}）")
def remap(t):
    out = 0.0
    for a, b, sp in pieces:
        if t >= b: out += newlen(a, b, sp)
        elif t > a: out += 0 if sp == 0 else (t - a) / sp; break
        else: break
    return out
kept = [p for p in pieces if p[2] != 0 and p[1] - p[0] > 0.02]
fc = []
for k, (a, b, sp) in enumerate(kept):
    fc.append(f"[0:v]trim=start={a:.3f}:end={b:.3f},setpts=(PTS-STARTPTS)/{sp}[v{k}]")
fc.append("".join(f"[v{k}]" for k in range(len(kept))) + f"concat=n={len(kept)}:v=1:a=0,fps=30[out]")
fcfile = dst.with_suffix(".filter.txt"); fcfile.write_text(";\n".join(fc), encoding="utf-8")
subprocess.run([FF, "-y", "-loglevel", "error", "-i", str(src), "-filter_complex_script", str(fcfile), "-map", "[out]",
                "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-profile:v", "high", "-pix_fmt", "yuv420p",
                "-color_range", "tv", "-movflags", "+faststart", "-an", str(dst)], check=True)
fcfile.unlink()
srt = src.with_suffix(".srt").read_text(encoding="utf-8-sig")
def p(s): h, m, rest = s.split(":"); sec, ms = rest.split(","); return int(h) * 3600 + int(m) * 60 + int(sec) + int(ms) / 1000
def f(t): ms = int(round(t * 1000)); return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"
out = re.sub(r"(\d\d:\d\d:\d\d,\d\d\d) --> (\d\d:\d\d:\d\d,\d\d\d)", lambda m: f"{f(remap(p(m[1])))} --> {f(remap(p(m[2])))}", srt)
dst.with_suffix(".srt").write_text(out, encoding="utf-8-sig")
print("各幕在剪辑版中的时间：")
for s in tl["scenes"]:
    t = remap(s["t"]); print(f"  {int(t // 60)}:{t % 60:04.1f}  {s['id']} {s['title']}")
