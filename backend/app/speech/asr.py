"""本地语音识别：funasr SenseVoiceSmall（中英混合、带 VAD、带标点）。

- 模型首次使用时从 ModelScope 下载到 ~/.cache/modelscope（约 900 MB），之后加载约 10 s；
  `preload()` 在服务启动时用后台线程提前加载，免得第一句话等太久。
- 浏览器录的是 webm/ogg（Opus），先用 ffmpeg 转成 16 kHz 单声道 wav 再识别。
- 识别在线程池里跑（模型不是异步的），一把锁保证同一时间只有一次推理。
"""

from __future__ import annotations

import asyncio
import logging
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

from ..config import get_settings

log = logging.getLogger("wickmind.speech")

_model: Any = None
_lock = threading.Lock()
_load_error: str | None = None


def ffmpeg_path() -> str:
    """ffmpeg 在 conda 环境的 Library/bin 里；PATH 里没有就按解释器位置推算。"""
    found = shutil.which("ffmpeg")
    if found:
        return found
    cand = Path(sys.executable).parent / "Library" / "bin" / "ffmpeg.exe"
    return str(cand) if cand.exists() else "ffmpeg"


def _device() -> str:
    dev = get_settings().speech.asr_device
    if dev != "auto":
        return dev
    try:
        import torch

        return "cuda:0" if torch.cuda.is_available() else "cpu"
    except Exception:  # noqa: BLE001
        return "cpu"


def _load() -> Any:
    global _model, _load_error
    if _model is not None:
        return _model
    with _lock:
        if _model is not None:
            return _model
        t0 = time.time()
        try:
            from funasr import AutoModel

            _model = AutoModel(
                model=get_settings().speech.asr_model,
                vad_model="fsmn-vad",
                vad_kwargs={"max_single_segment_time": 30000},
                device=_device(),
                disable_update=True,
                disable_pbar=True,
                log_level="ERROR",
            )
            _load_error = None
            log.info("ASR 模型已加载（%s，%.1f s）", _device(), time.time() - t0)
        except Exception as e:  # noqa: BLE001
            _load_error = f"{type(e).__name__}: {e}"
            log.exception("ASR 模型加载失败")
            raise
    return _model


def preload() -> None:
    """后台线程预加载；失败只记日志，识别接口会再报错。"""

    def run() -> None:
        try:
            _load()
        except Exception:  # noqa: BLE001
            pass

    threading.Thread(target=run, name="asr-preload", daemon=True).start()


def is_ready() -> bool:
    return _model is not None


def status() -> dict:
    return {"ready": _model is not None, "error": _load_error, "device": _device()}


_TAG = re.compile(r"<\|[^|]*\|>")


def clean_text(raw: str) -> str:
    """去掉 SenseVoice 的 <|zh|><|HAPPY|> 之类标记，合并空白。"""
    return re.sub(r"\s+", " ", _TAG.sub("", raw)).strip()


def to_wav(src: Path, dst: Path) -> None:
    cmd = [ffmpeg_path(), "-y", "-loglevel", "error", "-i", str(src), "-ac", "1", "-ar", "16000", "-f", "wav", str(dst)]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg 转码失败：{proc.stderr.strip()[:300]}")


def _transcribe_sync(audio: bytes, suffix: str) -> dict:
    model = _load()
    with tempfile.TemporaryDirectory(prefix="wickmind-asr-") as tmp:
        src = Path(tmp) / f"in{suffix or '.webm'}"
        wav = Path(tmp) / "out16k.wav"
        src.write_bytes(audio)
        to_wav(src, wav)
        import soundfile as sf

        info = sf.info(str(wav))
        duration = info.frames / info.samplerate if info.samplerate else 0.0
        if duration < 0.3:
            return {"text": "", "duration": duration, "language": None}
        t0 = time.time()
        with _lock:
            res = model.generate(
                input=str(wav),
                cache={},
                language=get_settings().speech.asr_language,
                use_itn=True,
                batch_size_s=60,
                merge_vad=True,
                merge_length_s=15,
            )
        raw = "".join(r.get("text", "") for r in res) if res else ""
        lang = None
        m = re.search(r"<\|(zh|en|yue|ja|ko)\|>", raw)
        if m:
            lang = m.group(1)
        text = clean_text(raw)
        log.info("ASR %.1f s 音频 → %d 字，耗时 %.2f s", duration, len(text), time.time() - t0)
        return {"text": text, "duration": round(duration, 2), "language": lang}


async def transcribe(audio: bytes, suffix: str = ".webm") -> dict:
    return await asyncio.to_thread(_transcribe_sync, audio, suffix)
