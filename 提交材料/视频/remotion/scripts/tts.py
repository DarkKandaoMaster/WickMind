"""旁白批量配音：narration.json → MiniMax T2A v2 → mp3（响度归一化）→ Remotion 时长清单。

用法见同目录 README-tts.md。只用标准库 + python-dotenv + ffmpeg/ffprobe。

────────────────────────────────────────────────────────────────────────
MiniMax T2A v2 文档研究结论（2026-09-27 查阅）
参考：
  - https://platform.minimax.cn/docs/api-reference/speech-t2a-http
    （platform.minimaxi.com/docs/api-reference/speech-t2a-http 302 跳转到此，同步语音合成 HTTP 接口）
  - https://platform.minimax.cn/docs/guides/models-intro   （模型介绍）
  - https://www.minimax.cn/news/minimax-speech-28           （Speech 2.8 发布说明）

1. 水印：**有**参数 `aigc_watermark`（bool，默认 false），作用是"在合成音频的末尾添加
   音频节奏标识"，仅对非流式合成生效。本工具在请求体里显式写 `"aigc_watermark": false`。
2. 模型：可选 speech-2.8-hd / speech-2.8-turbo / speech-2.6-hd / speech-2.6-turbo /
   speech-02-hd / speech-02-turbo / speech-01-hd / speech-01-turbo，2.8 是最新一代。
   官方描述：2.8-hd"新一代语音 HD 模型，情绪渲染融合语气词，重塑自然听感"；
   2.8-turbo"新一代语音 Turbo 模型，极致生成速度，更自然逼真的音频效果"。
   即 hd 偏音质/情绪表现，turbo 偏生成速度与成本（第三方价目约 turbo $60 / hd $100 每百万字符）。
   旁白是离线批量合成、不在乎延迟，默认选 **speech-2.8-hd**。
3. emotion：`voice_setting.emotion` 支持，取值 happy / sad / angry / fearful / disgusted /
   surprised / calm / fluent / whisper；其中 fluent、whisper 仅 speech-2.6-turbo / 2.6-hd 支持，
   speech-2.8 系列不支持 whisper。不传则由模型自动判断（本工具不传就不写这个字段）。
4. pronunciation_dict：`{"tone": ["原文/替换内容", ...]}`，替换内容可以是纯文本、
   括号包裹的带声调数字拼音、括号包裹的 IPA；例 `"处理/(chu3)(li3)"`、`"郑栅洁/(zheng4)(shan1)杰"`；
   声调 1～4 为四声，5 为轻声。
5. text 长度：单次请求 < 10000 字符；> 3000 字符官方推荐改用流式。本工具对单条 > 3000 字符报错。
其它：language_boost 取 "Chinese"；output_format 取 "hex"（非流式默认）。
────────────────────────────────────────────────────────────────────────

安全：API key 与 voice_id 只从 config/.env 读入环境变量，任何日志、清单、缓存里都不出现原值
（缓存里只存包含它们的 sha1 签名）。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
REMOTION = SCRIPTS.parent
REPO = REMOTION.parents[2]            # D:\Release\WickMind
ENV_FILE = REPO / "config" / ".env"
DEFAULT_NARRATION = REMOTION.parent / "科普版" / "narration.json"
PUBLIC_AUDIO = REMOTION / "public" / "audio"
GENERATED_TS = REMOTION / "src" / "video" / "narration.generated.ts"

API_URL = "https://api.minimaxi.com/v1/t2a_v2"
DEFAULT_MODEL = "speech-2.8-hd"
EMOTIONS = ["happy", "sad", "angry", "fearful", "disgusted", "surprised", "calm", "fluent", "whisper"]
MAX_TEXT = 3000
MIN_SECONDS = 0.3
ATTEMPTS = 3
FPS = 30
PUNCT = set("，。！？、；：“”‘’（）《》〈〉【】…—·,.!?;:'\"()[]<>-~ \t\r\n\u3000")


class ToolError(Exception):
    """可预期的错误：打印一行说明后退出，不抛堆栈。"""


# ── 基础工具 ───────────────────────────────────────────────────────────
def load_secrets() -> tuple[str, str]:
    try:
        from dotenv import load_dotenv
    except ImportError as e:
        raise ToolError("缺少 python-dotenv，请用 myenv 的 Python 运行") from e
    if not ENV_FILE.exists():
        raise ToolError(f"找不到 {ENV_FILE}，请检查 config/.env")
    load_dotenv(ENV_FILE, override=False)
    key = os.environ.get("MINIMAX_API_KEY", "").strip()
    voice = os.environ.get("MINIMAX_VOICE_ID", "").strip()
    if not key or not voice:
        raise ToolError("config/.env 里缺少 MINIMAX_API_KEY 或 MINIMAX_VOICE_ID，请检查（本工具不会打印它们的值）")
    return key, voice


def ffprobe(path: Path) -> dict:
    cmd = ["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise ToolError(f"ffprobe 解析失败：{path.name}：{r.stderr.strip()[:200]}")
    info = json.loads(r.stdout)
    audio = next((s for s in info.get("streams", []) if s.get("codec_type") == "audio"), {})
    fmt = info.get("format", {})
    return {
        "seconds": float(fmt.get("duration") or audio.get("duration") or 0),
        "sample_rate": int(audio.get("sample_rate") or 0),
        "bit_rate": int(audio.get("bit_rate") or fmt.get("bit_rate") or 0),
        "channels": int(audio.get("channels") or 0),
        "codec": audio.get("codec_name", ""),
    }


def loudnorm(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.stem + ".tmp.mp3")
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(src),
           "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-ar", "44100", "-ac", "1",
           "-c:a", "libmp3lame", "-b:a", "128k", str(tmp)]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise ToolError(f"ffmpeg 响度归一化失败：{src.name}：{r.stderr.strip()[:200]}")
    os.replace(tmp, dst)


def signature(model: str, voice: str, speed: float, speak: str, emotion: str | None, pron: dict | None) -> str:
    parts = [model, voice, f"{speed:g}", speak, emotion or "", json.dumps(pron or {}, ensure_ascii=False, sort_keys=True)]
    return hashlib.sha1("\x1f".join(parts).encode("utf-8")).hexdigest()


def read_json(path: Path, what: str):
    if not path.exists():
        raise ToolError(f"找不到{what}：{path}")
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as e:
        raise ToolError(f"{what}不是合法 JSON：{path}：{e}") from e


def load_narration(path: Path) -> list[dict]:
    data = read_json(path, "旁白文件")
    if not isinstance(data, list) or not data:
        raise ToolError(f"旁白文件应为非空数组：{path}")
    seen = set()
    for i, item in enumerate(data):
        for k in ("id", "scene", "text", "speak"):
            if not isinstance(item.get(k), str) or not item[k].strip():
                raise ToolError(f"旁白第 {i + 1} 条缺少字段 {k!r}")
        if item["id"] in seen:
            raise ToolError(f"旁白 id 重复：{item['id']}")
        seen.add(item["id"])
        if len(item["speak"]) > MAX_TEXT:
            raise ToolError(f"{item['id']} 的 speak 超过 {MAX_TEXT} 字符，请拆分")
    return data


def load_pron(path: str | None) -> dict | None:
    if not path:
        return None
    data = read_json(Path(path), "发音词典")
    if isinstance(data, list):
        data = {"tone": data}
    if not isinstance(data, dict) or not isinstance(data.get("tone"), list):
        raise ToolError('发音词典格式应为 {"tone": ["原文/(pin1)(yin1)", ...]} 或字符串数组')
    return {"tone": [str(x) for x in data["tone"]]}


# ── 调用 API ──────────────────────────────────────────────────────────
def synthesize(key: str, voice: str, speak: str, model: str, speed: float,
               emotion: str | None, pron: dict | None) -> tuple[bytes, dict, float]:
    voice_setting = {"voice_id": voice, "speed": speed, "vol": 1, "pitch": 0}
    if emotion:
        voice_setting["emotion"] = emotion
    body = {
        "model": model,
        "text": speak,
        "stream": False,
        "language_boost": "Chinese",
        "output_format": "hex",
        "aigc_watermark": False,          # 显式关闭末尾音频节奏标识（水印）
        "voice_setting": voice_setting,
        "audio_setting": {"sample_rate": 32000, "bitrate": 128000, "format": "mp3", "channel": 1},
    }
    if pron:
        body["pronunciation_dict"] = pron
    req = urllib.request.Request(
        API_URL, data=json.dumps(body, ensure_ascii=False).encode("utf-8"), method="POST",
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
    )
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code}") from None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise RuntimeError(f"网络错误：{type(e).__name__}") from None
    elapsed = time.perf_counter() - t0
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        raise RuntimeError("响应不是 JSON") from None
    base = data.get("base_resp") or {}
    if base.get("status_code") != 0:
        raise RuntimeError(f"API 错误 {base.get('status_code')}：{base.get('status_msg')}")
    audio_hex = (data.get("data") or {}).get("audio") or ""
    if not audio_hex:
        raise RuntimeError("响应里没有 data.audio")
    extra = data.get("extra_info") or {}
    meta = {k: extra.get(k) for k in ("audio_length", "audio_size", "audio_sample_rate", "bitrate", "usage_characters")}
    meta["trace_id"] = data.get("trace_id")
    return bytes.fromhex(audio_hex), meta, elapsed


# ── 主流程 ────────────────────────────────────────────────────────────
def count_chars(s: str) -> int:
    return sum(1 for ch in s if ch not in PUNCT)


def ts_string(s: str) -> str:
    return json.dumps(s, ensure_ascii=False)


def ts_key(s: str) -> str:
    return s if re.fullmatch(r"[A-Za-z_$][A-Za-z0-9_$]*", s) else ts_string(s)


def write_generated_ts(rows: list[dict], path: Path) -> None:
    lines = [
        "// 由 scripts/tts.py 生成，勿手改",
        "export type NarrationClip = { id: string; scene: string; text: string; src: string; seconds: number; frames: number };",
        f"export const FPS = {FPS};",
        "export const NARRATION: Record<string, NarrationClip> = {",
    ]
    for r in rows:
        lines.append(
            f"  {ts_key(r['id'])}: {{ id: {ts_string(r['id'])}, scene: {ts_string(r['scene'])}, text: {ts_string(r['text'])}, "
            f"src: {ts_string(r['src'])}, seconds: {r['seconds']}, frames: {r['frames30']} }},"
        )
    lines.append("};")
    lines.append("export const NARRATION_ORDER: string[] = [" + ", ".join(ts_string(r["id"]) for r in rows) + "];")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="MiniMax T2A v2 旁白批量配音 → Remotion 清单")
    ap.add_argument("--narration", default=str(DEFAULT_NARRATION), help="旁白 JSON（数组，每项 id/scene/text/speak）")
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--speed", type=float, default=1.0, help="语速 [0.5, 2]")
    ap.add_argument("--emotion", choices=EMOTIONS, default=None, help="不传则不写该字段（模型自动判断）")
    ap.add_argument("--pron", default=None, help='发音词典 JSON：{"tone": ["处理/(chu3)(li3)"]}')
    ap.add_argument("--force", action="store_true", help="忽略缓存全部重新合成")
    ap.add_argument("--only", default=None, help="只处理这些 id，逗号分隔，如 n03,n07")
    ap.add_argument("--test-dir", default=None,
                    help="测试模式：原始 mp3 / 缓存 / 清单全部写到该目录，归一化成品写 scripts/raw/test-<id>.mp3，"
                         "不碰 public/audio、audio-durations.json、narration.generated.ts")
    args = ap.parse_args(argv)

    if not 0.5 <= args.speed <= 2:
        raise ToolError("--speed 取值范围 [0.5, 2]")
    if args.emotion == "whisper" and args.model.startswith("speech-2.8"):
        raise ToolError("speech-2.8 系列不支持 emotion=whisper")
    if args.emotion == "fluent" and not args.model.startswith("speech-2.6"):
        raise ToolError("emotion=fluent 只有 speech-2.6 系列支持")

    items = load_narration(Path(args.narration))
    pron = load_pron(args.pron)
    only = {s.strip() for s in args.only.split(",") if s.strip()} if args.only else None
    if only:
        unknown = only - {it["id"] for it in items}
        if unknown:
            raise ToolError(f"--only 里的 id 不在旁白文件中：{', '.join(sorted(unknown))}")

    test = Path(args.test_dir).resolve() if args.test_dir else None
    raw_dir = (test / "raw") if test else (SCRIPTS / "raw")
    cache_path = (test / "tts-cache.json") if test else (SCRIPTS / "tts-cache.json")
    durations_path = (test / "audio-durations.json") if test else (SCRIPTS / "audio-durations.json")
    ts_path = (test / "narration.generated.ts") if test else GENERATED_TS

    def final_path(item_id: str) -> Path:
        return (SCRIPTS / "raw" / f"test-{item_id}.mp3") if test else (PUBLIC_AUDIO / f"{item_id}.mp3")

    key, voice = load_secrets()
    print(f"模型 {args.model}，语速 {args.speed:g}，emotion {args.emotion or '（不传）'}，"
          f"发音词典 {len(pron['tone']) if pron else 0} 条{'，测试模式' if test else ''}")

    cache = read_json(cache_path, "缓存") if cache_path.exists() else {}
    raw_dir.mkdir(parents=True, exist_ok=True)
    report: list[dict] = []
    failures: list[str] = []

    for it in items:
        iid = it["id"]
        if only and iid not in only:
            continue
        sig = signature(args.model, voice, args.speed, it["speak"], args.emotion, pron)
        out = final_path(iid)
        cached = cache.get(iid)
        if not args.force and cached and cached.get("sig") == sig and out.exists():
            print(f"[{iid}] 缓存命中，跳过")
            report.append({"id": iid, "cached": True})
            continue

        raw_path = raw_dir / f"{iid}.mp3"
        ok = False
        for attempt in range(1, ATTEMPTS + 1):
            try:
                audio, meta, elapsed = synthesize(key, voice, it["speak"], args.model, args.speed, args.emotion, pron)
                raw_path.write_bytes(audio)
                probe = ffprobe(raw_path)
                if probe["seconds"] <= MIN_SECONDS:
                    raise RuntimeError(f"时长仅 {probe['seconds']:.3f}s")
            except (RuntimeError, ToolError) as e:
                print(f"[{iid}] 第 {attempt}/{ATTEMPTS} 次失败：{e}")
                if attempt < ATTEMPTS:
                    time.sleep(1.5 * attempt)
                continue
            print(f"[{iid}] 合成 {elapsed:.2f}s，audio_length={meta.get('audio_length')}ms "
                  f"audio_size={meta.get('audio_size')}B，原始 {probe['seconds']:.3f}s "
                  f"{probe['sample_rate']}Hz {probe['bit_rate'] // 1000}kbps {probe['channels']}ch")
            ok = True
            break
        if not ok:
            failures.append(iid)
            continue

        loudnorm(raw_path, out)
        final = ffprobe(out)
        cache[iid] = {"sig": sig, "model": args.model, "seconds": round(final["seconds"], 3)}
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
        report.append({"id": iid, "cached": False, "elapsed": elapsed, "meta": meta, "raw": probe, "final": final})

    # 清单：按旁白数组顺序、以最终 mp3 的实测时长为准
    rows: list[dict] = []
    missing: list[str] = []
    for it in items:
        out = final_path(it["id"])
        if not out.exists():
            missing.append(it["id"])
            continue
        sec = round(ffprobe(out)["seconds"], 3)
        rows.append({
            "id": it["id"], "scene": it["scene"], "text": it["text"], "speak": it["speak"],
            "src": f"audio/{it['id']}.mp3", "seconds": sec, "frames30": math.ceil(sec * FPS),
        })

    durations_path.parent.mkdir(parents=True, exist_ok=True)
    durations_path.write_text(json.dumps(
        [{k: r[k] for k in ("id", "text", "speak", "seconds", "frames30")} for r in rows],
        ensure_ascii=False, indent=1), encoding="utf-8")
    write_generated_ts(rows, ts_path)

    # 汇总表（字数 = speak 去掉空白与标点后的字符数）
    print()
    print(f"{'id':<10}{'字数(speak)':>12}{'秒数':>9}{'字/秒':>8}")
    total = 0.0
    total_chars = 0
    for r in rows:
        n = count_chars(r["speak"])
        total += r["seconds"]
        total_chars += n
        print(f"{r['id']:<10}{n:>12}{r['seconds']:>9.3f}{n / r['seconds']:>8.2f}")
    print(f"{'合计':<10}{total_chars:>12}{total:>9.3f}{(total_chars / total if total else 0):>8.2f}")
    print(f"\n清单：{durations_path}\nTS：{ts_path}")
    if missing:
        print(f"注意：以下条目还没有音频，未写入清单：{', '.join(missing)}")
    if failures:
        print(f"失败：{', '.join(failures)}")
        return 1
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ToolError as e:
        print(f"错误：{e}", file=sys.stderr)
        sys.exit(2)
    except KeyboardInterrupt:
        sys.exit(130)
