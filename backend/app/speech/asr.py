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
# 设备只算一次：`torch.cuda.is_available()` 要 import torch（几秒），status 接口轮询时绝不能触发
_device_cache: str | None = None
# 预加载线程是否已启动（status 里区分"正在加载"和"根本没在加载"）
_loading_started = False


def ffmpeg_path() -> str:
    """ffmpeg 在 conda 环境的 Library/bin 里；PATH 里没有就按解释器位置推算。"""
    found = shutil.which("ffmpeg")
    if found:
        return found
    cand = Path(sys.executable).parent / "Library" / "bin" / "ffmpeg.exe"
    return str(cand) if cand.exists() else "ffmpeg"


def _device() -> str:
    """真正要用的设备；`auto` 时首次 import torch 判断 CUDA，结果缓存在模块变量里复用。"""
    global _device_cache
    if _device_cache is not None:
        return _device_cache
    dev = get_settings().speech.asr_device
    if dev != "auto":
        _device_cache = dev
        return dev
    try:
        import torch

        _device_cache = "cuda:0" if torch.cuda.is_available() else "cpu"
    except Exception:  # noqa: BLE001
        _device_cache = "cpu"
    return _device_cache


def _device_known() -> str | None:
    """不触发 torch 导入的设备名：已算出来就给缓存值；配置写死的直接给；auto 且没算过给 None。"""
    if _device_cache is not None:
        return _device_cache
    dev = get_settings().speech.asr_device
    return None if dev == "auto" else dev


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
    global _loading_started

    def run() -> None:
        try:
            _load()
        except Exception:  # noqa: BLE001
            pass

    _loading_started = True
    threading.Thread(target=run, name="asr-preload", daemon=True).start()


def is_ready() -> bool:
    return _model is not None


def status() -> dict:
    """给 /api/speech/status 用；不能触发 torch 导入（前端会轮询）。

    - ready：模型已加载；
    - loading：预加载线程已启动、还没加载完、也没失败；
    - device：已知设备（auto 且还没算出来时为 None）。
    """
    ready = _model is not None
    return {
        "ready": ready,
        "loading": _loading_started and not ready and _load_error is None,
        "error": _load_error,
        "device": _device_known(),
    }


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
