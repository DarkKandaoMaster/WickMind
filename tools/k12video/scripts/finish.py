"""成片后处理（照 DarkKandaoMaster_Video/_tools/finish.py）：音轨两遍 loudnorm（-16 LUFS / 真峰值 ≤ -1.5 dBTP）+ 限幅，
视频流原样复制；成片超过体积上限（默认 15 MB）时视频改用 libx264 按码率预算重编码。最后 ffprobe 自检。
    python scripts/finish.py sorting-p2            # out/sorting-p2.mp4 → packs/k12-ai/videos/sorting-p2.mp4
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

PROJ = Path(__file__).resolve().parents[1]
DEST = PROJ.parents[1] / "packs" / "k12-ai" / "videos"
TARGET = {"I": -16.0, "TP": -1.5, "LRA": 11.0}
MAX_MB = 15.0


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")


def measure(path: Path) -> dict:
    r = run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-vn", "-af",
             f"loudnorm=I={TARGET['I']}:TP={TARGET['TP']}:LRA={TARGET['LRA']}:print_format=json", "-f", "null", "-"])
    t = r.stderr
    return json.loads(t[t.rindex("{"): t.rindex("}") + 1])


def probe(path: Path) -> dict:
    return json.loads(run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)]).stdout)


def main() -> int:
    vid = sys.argv[1]
    src = PROJ / "out" / f"{vid}.mp4"
    dst = DEST / f"{vid}.mp4"
    DEST.mkdir(parents=True, exist_ok=True)
    m = measure(src)
    print(f"原始：{float(m['input_i']):.1f} LUFS，TP {float(m['input_tp']):.1f} dBTP")
    af = (f"loudnorm=I={TARGET['I']}:TP={TARGET['TP']}:LRA={TARGET['LRA']}"
          f":measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}"
          f":measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true,"
          "alimiter=limit=0.84:attack=5:release=60:level=disabled,aresample=48000")
    dur = float(probe(src)["format"]["duration"])
    audio_kbps = 160
    tmp = dst.with_name(dst.stem + ".tmp.mp4")
    r = run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(src), "-c:v", "copy",
             "-af", af, "-c:a", "aac", "-b:a", f"{audio_kbps}k", "-movflags", "+faststart", str(tmp)])
    if r.returncode != 0:
        print(r.stderr[-800:])
        return 1
    if tmp.stat().st_size > MAX_MB * 1e6:
        vk = int((MAX_MB * 0.95 * 8e6 / dur - audio_kbps * 1000) / 1000)
        print(f"体积 {tmp.stat().st_size / 1e6:.1f} MB 超过 {MAX_MB} MB，视频按 {vk} kbps 重编码")
        r = run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(src), "-c:v", "libx264", "-preset", "slow",
                 "-b:v", f"{vk}k", "-maxrate", f"{int(vk * 1.5)}k", "-bufsize", f"{vk * 3}k", "-pix_fmt", "yuv420p",
                 "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                 "-af", af, "-c:a", "aac", "-b:a", f"{audio_kbps}k", "-movflags", "+faststart", str(tmp)])
        if r.returncode != 0:
            print(r.stderr[-800:])
            return 1
    tmp.replace(dst)
    m2 = measure(dst)
    info = probe(dst)
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    a = next(s for s in info["streams"] if s["codec_type"] == "audio")
    print(f"成片：{dst.relative_to(PROJ.parents[1])}")
    print(f"  时长 {float(info['format']['duration']):.2f} s，{v['width']}×{v['height']}，{v['r_frame_rate']} fps，{v['codec_name']} {v.get('pix_fmt')}，"
          f"{dst.stat().st_size / 1e6:.2f} MB")
    print(f"  音轨 {a['codec_name']} {a.get('sample_rate')} Hz，响度 {float(m2['input_i']):.1f} LUFS，真峰值 {float(m2['input_tp']):.1f} dBTP")
    return 0


if __name__ == "__main__":
    sys.exit(main())
