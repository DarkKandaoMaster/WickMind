"""旁白配音：src/<视频>/narration.json → OpenAI gpt-4o-mini-tts（voice marin，语气 = 课程包 profile.voice_style）
→ mp3（裁首尾静音 + 响度归一化）→ src/<视频>/narration.generated.ts（时长、分句时刻、字幕时刻、逐帧发声掩码）。

做法照 DarkKandaoMaster_Video/_tools/tts.py（分句时刻按能量包络找低谷），引擎换成 OpenAI，和产品里小灯的声音一致。
密钥由后端 app.config.get_settings() 从 config/.env 读，本脚本不读、不打印密钥。

用法（在 tools/k12video 下，python = myenv）：
    python scripts/tts.py sorting-p2               # 只合成签名变了的条目，然后重算清单
    python scripts/tts.py sorting-p2 --only s3,s4  # 只重做某几条
    python scripts/tts.py sorting-p2 --force       # 全部重做
    python scripts/tts.py sorting-p2 --no-api      # 不调接口，只按现有 mp3 重算清单

narration.json：{"profile": "p2", "items": [{id, scene, speak, subs:[{at, text}]}]}
  - speak：送 TTS 的读法版；subs[].at 必须是 speak 的子串（这条字幕从这段文字开始），text = 屏幕上的字幕。
  - 可选 "voice_note"：追加在语气指令后面的一句话（比如"这一条读得更慢"）。
  - 可选 "tempo"：后期变速倍数（ffmpeg atempo，不变调），只改它时从 scripts/raw/ 的原始音频重做、不调接口。
产物：public/audio/<视频>/<id>.mp3（gitignore）、scripts/cache/<视频>-tts.json（签名与时长）、src/<视频>/narration.generated.ts。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJ = HERE.parent
ROOT = PROJ.parents[1]
sys.path.insert(0, str(ROOT / "backend"))

MODEL = "gpt-4o-mini-tts"
VOICE = "marin"
FPS = 30
SPLIT_PUNCT = "，。；：？！、"
PUNCT = set("，。！？、；：“”‘’（）《》〈〉【】…—·,.!?;:'\"()[]<>-~ \t\r\n　")
# 视频旁白专用的补充语气（接在 profile.voice_style 后面）
VIDEO_NOTE = "这是一段教学微视频的旁白：一字不差地朗读给定文字，不增不减；逗号处稍停，句号和问号处停顿稍长；数字按中文读法读。"


def run(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")


def duration(path: Path) -> float:
    r = run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(path)])
    return float(r.stdout.strip())


TRIM_AF = ("silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.05,"
           "areverse,silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.12,areverse")


def loudnorm(src: Path, dst: Path, tempo: float = 1.0) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.stem + ".tmp.mp3")
    r = run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(src),
             "-af", TRIM_AF + (f",atempo={tempo:g}" if abs(tempo - 1) > 1e-6 else "") + ",loudnorm=I=-16:TP=-1.5:LRA=11", "-ar", "44100", "-ac", "1",
             "-c:a", "libmp3lame", "-b:a", "128k", str(tmp)])
    if r.returncode != 0:
        raise SystemExit(f"ffmpeg 失败：{src.name}：{r.stderr[-300:]}")
    os.replace(tmp, dst)


def instructions(profile_id: str, note: str = "") -> str:
    from app.packs.loader import get_pack
    pack = get_pack("k12-ai")
    style = " ".join((pack.profile(profile_id).voice_style or "").split())
    return " ".join(x for x in [style, VIDEO_NOTE, note] if x)


def signature(instr: str, speak: str) -> str:
    return hashlib.sha1("\x1f".join([MODEL, VOICE, instr, speak]).encode("utf-8")).hexdigest()


_client = None


def synth(text: str, instr: str) -> bytes:
    global _client
    if _client is None:
        from openai import OpenAI
        from app.config import get_settings
        s = get_settings()
        if not s.openai_api_key:
            raise SystemExit("没有 OPENAI_API_KEY（config/.env）")
        _client = OpenAI(api_key=s.openai_api_key, base_url=s.openai_base_url, timeout=120, max_retries=3)
    r = _client.audio.speech.create(model=MODEL, voice=VOICE, input=text, instructions=instr, response_format="mp3")
    return r.content


# ── 分句时刻（同 DarkKandaoMaster_Video/_tools/tts.py） ──
def envelope(path: Path):
    import numpy as np
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "s16le", "-ac", "1", "-ar", "16000", "-"], capture_output=True)
    x = np.frombuffer(r.stdout, dtype="<i2").astype(np.float64) / 32768.0
    hop = 320
    n = len(x) // hop
    rms = np.sqrt(np.mean(x[: n * hop].reshape(n, hop) ** 2, axis=1) + 1e-12)
    return 20 * np.log10(rms), hop / 16000


def split_segments(speak: str) -> list[str]:
    segs, cur = [], ""
    for ch in speak:
        cur += ch
        if ch in SPLIT_PUNCT:
            segs.append(cur)
            cur = ""
    if cur.strip():
        segs.append(cur)
    return segs


def count_chars(s: str) -> int:
    return sum(1 for ch in s if ch not in PUNCT)


def analyse(path: Path, speak: str) -> dict:
    import numpy as np
    total = duration(path)
    db, hop = envelope(path)
    peak = float(np.percentile(db, 95))
    voiced = np.where(db > peak - 30)[0]
    onset = float(voiced[0] * hop) if len(voiced) else 0.0
    end = float((voiced[-1] + 1) * hop) if len(voiced) else total
    smooth = np.convolve(db, np.ones(5) / 5, mode="same")
    segs = split_segments(speak)
    weights = [max(1, count_chars(s)) for s in segs]
    tot = sum(weights)
    # 按"发声时间"而不是"总时间"分配字数：停顿不占字数，期望点落在停顿附近（gpt-4o-mini-tts 标点处基本都会停）
    vmask = smooth > peak - 30
    cum = np.cumsum(vmask)
    V = max(1, int(cum[-1]))
    # 静音段（≥ 60 ms）列表 [起, 止)（帧号）
    runs = []
    i = 0
    n = len(vmask)
    while i < n:
        if not vmask[i]:
            j = i
            while j < n and not vmask[j]:
                j += 1
            if j - i >= 3 and i > 0 and j < n:
                runs.append((i, j))
            i = j
        else:
            i += 1
    times = [onset]
    acc = 0
    for k in range(1, len(segs)):
        acc += weights[k - 1]
        target = acc / tot * V
        idx = int(np.searchsorted(cum, target))
        best = None
        for (a0, a1) in runs:
            if a1 * hop <= times[-1] + 0.25:
                continue
            c = (a0 + a1) / 2
            dist = abs(c - idx) * hop
            if dist > 0.8:
                continue
            score = dist - min(a1 - a0, 15) * hop * 0.8   # 越近越好，越长的停顿越像标点
            if best is None or score < best[0]:
                best = (score, a1)
        if best is not None:
            times.append(round(best[1] * hop, 3))
            continue
        # 没有明显停顿：退回在期望点附近找能量最低的地方
        expect = idx * hop
        lo = max(times[-1] + 0.3, expect - 0.5)
        hi = min(end - 0.2, expect + 0.5)
        i0, i1 = int(lo / hop), int(hi / hop)
        if i1 <= i0:
            times.append(round(max(times[-1] + 0.1, expect), 3))
            continue
        m = i0 + int(np.argmin(smooth[i0:i1]))
        times.append(round(m * hop, 3))
    # 逐帧发声掩码：每 1/30 s 一格，能量高于 峰值−26 dB 记 1；补掉 ≤3 帧的小缝
    nf = math.ceil(total * FPS)
    mask = []
    for k in range(nf):
        a, b = int(k / FPS / hop), int((k + 1) / FPS / hop) + 1
        seg = db[a:b]
        mask.append(1 if len(seg) and float(seg.max()) > peak - 26 else 0)
    for k in range(1, nf - 1):
        if mask[k] == 0:
            l = k
            while l > 0 and mask[l - 1] == 0:
                l -= 1
            r = k
            while r + 1 < nf and mask[r + 1] == 0:
                r += 1
            if r - l + 1 <= 3 and l > 0 and r < nf - 1:
                for q in range(l, r + 1):
                    mask[q] = 1
    return {"total": total, "onset": onset, "end": end,
            "segs": [{"text": s, "t": round(t, 3)} for s, t in zip(segs, times)], "vad": "".join(map(str, mask))}


def ts(s) -> str:
    return json.dumps(s, ensure_ascii=False)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("video")
    ap.add_argument("--only", default=None)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--no-api", action="store_true")
    a = ap.parse_args()
    src_dir = PROJ / "src" / a.video
    nar = json.loads((src_dir / "narration.json").read_text(encoding="utf-8"))
    items = nar["items"]
    ids = [it["id"] for it in items]
    if len(set(ids)) != len(ids):
        raise SystemExit("旁白 id 重复")
    for it in items:
        for sub in it.get("subs", []):
            if sub["at"] not in it["speak"]:
                raise SystemExit(f"{it['id']} 的字幕起点 {sub['at']!r} 不在 speak 里")
    instr = instructions(nar["profile"], nar.get("voice_note", ""))
    only = {s.strip() for s in a.only.split(",")} if a.only else None
    tempo = float(nar.get("tempo", 1.0))   # 后期变速（atempo，不变调）；初高中旁白略快一点
    audio_dir = PROJ / "public" / "audio" / a.video
    raw_dir = HERE / "raw" / a.video
    cache_path = HERE / "cache" / f"{a.video}-tts.json"
    cache = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {}
    if not a.no_api:
        raw_dir.mkdir(parents=True, exist_ok=True)
        print(f"{a.video}：{MODEL} / {VOICE}，学段 {nar['profile']}")
        for it in items:
            iid = it["id"]
            if only and iid not in only:
                continue
            sig = signature(instr, it["speak"])
            out = audio_dir / f"{iid}.mp3"
            raw = raw_dir / f"{iid}.mp3"
            if not a.force and cache.get(iid, {}).get("sig") == sig and raw.exists():
                if out.exists() and cache[iid].get("tempo", 1.0) == tempo:
                    continue
                loudnorm(raw, out, tempo)          # 只改了语速：从接口原始音频重做，不调接口
                cache[iid].update(tempo=tempo, seconds=round(duration(out), 3))
                cache_path.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
                print(f"[{iid}] 语速 ×{tempo:g} → {cache[iid]['seconds']:.2f}s")
                continue
            for attempt in range(1, 4):
                try:
                    t0 = time.time()
                    data = synth(it["speak"], instr)
                    (raw_dir / f"{iid}.mp3").write_bytes(data)
                    break
                except Exception as e:  # noqa: BLE001
                    print(f"[{iid}] 第 {attempt} 次失败：{type(e).__name__}")
                    time.sleep(2 * attempt)
            else:
                raise SystemExit(f"[{iid}] 合成失败")
            loudnorm(raw_dir / f"{iid}.mp3", out, tempo)
            cache[iid] = {"sig": sig, "tempo": tempo, "seconds": round(duration(out), 3), "chars": count_chars(it["speak"])}
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            cache_path.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
            print(f"[{iid}] {cache[iid]['seconds']:.2f}s（{time.time() - t0:.1f}s）")
    lines = [
        "// 由 scripts/tts.py 生成，勿手改。时刻单位：秒（相对该条旁白开始）；vad = 逐帧发声掩码",
        'import type { Clip } from "../base/timeline";',
        "export const CLIPS: Clip[] = [",
    ]
    total = 0.0
    chars = 0
    for it in items:
        out = audio_dir / f"{it['id']}.mp3"
        if not out.exists():
            raise SystemExit(f"缺音频：{it['id']}")
        info = analyse(out, it["speak"])
        subs = []
        for sub in it.get("subs", []):
            pos = it["speak"].index(sub["at"])
            acc, t = 0, info["segs"][0]["t"]
            for seg in info["segs"]:
                if acc <= pos:
                    t = seg["t"]
                acc += len(seg["text"])
            subs.append({"text": sub["text"], "t": t})
        sec = round(info["total"], 3)
        total += sec
        chars += count_chars(it["speak"])
        lines.append(
            f"  {{ id: {ts(it['id'])}, scene: {ts(it['scene'])}, speak: {ts(it['speak'])}, "
            f"src: {ts('audio/' + a.video + '/' + it['id'] + '.mp3')}, seconds: {sec}, frames: {math.ceil(sec * FPS)}, "
            f"onset: {round(info['onset'], 3)}, end: {round(info['end'], 3)}, segs: {ts(info['segs'])}, subs: {ts(subs)}, vad: {ts(info['vad'])} }},"
        )
        print(f"{it['id']:<6}{sec:>7.2f}  " + " ".join(f"{s['t']:.2f}" for s in info["segs"]))
    lines.append("];")
    (src_dir / "narration.generated.ts").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"合计 {total:.1f}s，{chars} 字（{chars / max(total, 1):.2f} 字/秒），{len(items)} 条 → src/{a.video}/narration.generated.ts")
    return 0


if __name__ == "__main__":
    sys.exit(main())
