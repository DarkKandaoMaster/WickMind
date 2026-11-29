"""朗读：把助手回答喂给 gpt-4o-mini-tts，边生成边流给浏览器，完成后缓存到 data/media/tts/<hash>.mp3。

实测（2026-09-21）TTS 大约按 1× 实时速度出音频（13 s 的话要 13 s），首字节 6～9 s。所以：
1. 回答先按句号切成 ≤ tts_chunk_chars 的小段，各段并行请求（最多 3 路），首段短 → 首个声音约 3～4 s；
2. 按顺序把各段 mp3 字节拼进一个任务缓冲，`GET /api/speech/tts/{job}` 用 chunked 响应边拼边发，
   浏览器 <audio> 像听网络电台一样直接播；
3. 全部完成后落盘，同样文本下次直接给静态 URL。

回答是 markdown，先洗成口语文本（去标题符号、加粗、代码块、链接），再按 tts_max_chars 截断。
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import time
import uuid
from collections.abc import AsyncIterator

from ..agent import llm
from ..config import DATA_DIR, get_settings
from ..packs.loader import Profile

log = logging.getLogger("wickmind.speech")

TTS_DIR = DATA_DIR / "media" / "tts"
TTS_URL = "/api/media/tts"
JOB_URL = "/api/speech/tts"

_FENCE = re.compile(r"```.*?```", re.S)
_INLINE_CODE = re.compile(r"`([^`]*)`")
_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_HEADING = re.compile(r"^\s{0,3}#{1,6}\s*", re.M)
_EMPH = re.compile(r"(\*\*|__|\*|_|~~)")
_BULLET = re.compile(r"^\s*(?:[-*+]|\d+[.、)])\s+", re.M)
_TABLE_SEP = re.compile(r"^\s*\|?\s*:?-{2,}.*$", re.M)
_MATH = re.compile(r"\$\$.*?\$\$|\$[^$\n]*\$|\\\(.*?\\\)|\\\[.*?\\\]", re.S)
_WORKSPACE_NOTE = re.compile(r"（已在工作区展示：[^）]*）")
_SENTENCE_END = re.compile(r"(?<=[。！？；!?\n])")


def to_speech_text(md: str) -> str:
    s = _FENCE.sub("（这里有一段代码，看屏幕。）", md)
    s = _IMAGE.sub("", s)
    s = _LINK.sub(r"\1", s)
    s = _INLINE_CODE.sub(r"\1", s)
    s = _MATH.sub("", s)
    s = _WORKSPACE_NOTE.sub("", s)
    s = _TABLE_SEP.sub("", s)
    s = _HEADING.sub("", s)
    s = _BULLET.sub("", s)
    s = _EMPH.sub("", s)
    s = s.replace("|", "，")
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\n{2,}", "\n", s).strip()
    return s


def split_segments(text: str, max_chars: int) -> list[str]:
    """按句末标点切句，再把相邻短句合并到不超过 max_chars；首段尽量短（≤ max_chars/2）让声音早点出来。"""
    sents = [p.strip() for p in _SENTENCE_END.split(text) if p.strip()]
    if not sents:
        return []
    out: list[str] = []
    cur = ""
    for s in sents:
        limit = max_chars // 2 if not out else max_chars
        if cur and len(cur) + len(s) > limit:
            out.append(cur)
            cur = s
        else:
            cur = f"{cur}{s}" if cur else s
    if cur:
        out.append(cur)
    return out


def cache_key(text: str, voice: str, instructions: str, model: str) -> str:
    return hashlib.sha1("\x1f".join([model, voice, instructions, text]).encode("utf-8")).hexdigest()


def instructions_for(profile: Profile | None) -> str:
    """朗读语气：profile.voice_style → [speech.tts_style_instructions] 里该学段画风（kid / teen）的 → tts_instructions。"""
    sp = get_settings().speech
    if profile is not None:
        if (profile.voice_style or "").strip():
            return " ".join(profile.voice_style.split())
        style = getattr(profile, "scene_style", None)
        if style and (sp.tts_style_instructions or {}).get(style):
            return sp.tts_style_instructions[style]
    return sp.tts_instructions


def voice_key(text: str, profile: Profile | None = None, voice: str | None = None) -> str:
    """预合成配音的文件名（施工-游戏 §2 / §6）：sha1(voice + instructions + text)，voice 缺省 = [speech] tts_voice。
    课程包 voice/<sha1>.mp3 按它取；内容流水线合成时用同一个函数算名字。"""
    v = voice or get_settings().speech.tts_voice
    return hashlib.sha1((v + instructions_for(profile) + (text or "").strip()).encode("utf-8")).hexdigest()


def prepare(md: str) -> str:
    s = get_settings()
    text = to_speech_text(md)
    if not text:
        raise ValueError("没有可朗读的文字")
    if len(text) > s.speech.tts_max_chars:
        text = text[: s.speech.tts_max_chars].rstrip() + "……后面的内容看屏幕吧。"
    return text


class _Seg:
    def __init__(self) -> None:
        self.chunks: list[bytes] = []
        self.done = False
        self.error: str | None = None
        self.cond = asyncio.Condition()


class Job:
    def __init__(self, job_id: str, key: str, segments: list[str], instructions: str = "") -> None:
        self.id = job_id
        self.key = key
        self.segments = segments
        self.instructions = instructions
        self.bufs = [_Seg() for _ in segments]
        self.created = time.time()
        self.task: asyncio.Task | None = None


_jobs: dict[str, Job] = {}
_JOB_TTL = 600


def _gc() -> None:
    now = time.time()
    for jid in [j for j, job in _jobs.items() if now - job.created > _JOB_TTL]:
        _jobs.pop(jid, None)


async def _fetch_segment(seg: _Seg, text: str, sem: asyncio.Semaphore, instructions: str | None = None) -> None:
    """一段的合成。本机网络偶发 APIConnectionError（SDK 自己已重试 2 次），这里在还没收到任何字节时再整段重试一次。"""
    s = get_settings()
    client = llm.get_client()
    try:
        async with sem:
            for attempt in range(2):
                try:
                    async with client.audio.speech.with_streaming_response.create(
                        model=s.models.tts,
                        voice=s.speech.tts_voice,
                        input=text,
                        instructions=instructions or s.speech.tts_instructions,
                        response_format="mp3",
                    ) as resp:
                        async for chunk in resp.iter_bytes(8192):
                            async with seg.cond:
                                seg.chunks.append(chunk)
                                seg.cond.notify_all()
                    break
                except Exception as e:  # noqa: BLE001
                    if attempt == 0 and not seg.chunks:
                        log.warning("TTS 段失败，重试一次：%s", e)
                        continue
                    raise
    except Exception as e:  # noqa: BLE001
        seg.error = f"{type(e).__name__}: {e}"
        log.warning("TTS 段失败：%s", seg.error)
    finally:
        async with seg.cond:
            seg.done = True
            seg.cond.notify_all()


async def _run(job: Job) -> None:
    sem = asyncio.Semaphore(3)
    t0 = time.time()
    await asyncio.gather(*(_fetch_segment(b, t, sem, job.instructions) for b, t in zip(job.bufs, job.segments)))
    if all(not b.error for b in job.bufs):
        TTS_DIR.mkdir(parents=True, exist_ok=True)
        path = TTS_DIR / f"{job.key}.mp3"
        path.write_bytes(b"".join(c for b in job.bufs for c in b.chunks))
        log.info("TTS %d 段 %d 字 → %s（%d KB，%.1f s）", len(job.segments), sum(map(len, job.segments)), path.name, path.stat().st_size // 1024, time.time() - t0)


def start(md: str, profile: Profile | None = None) -> dict:
    """缓存命中给静态 URL；否则起后台任务并给流式 URL。返回 {url, cached, chars, segments}。"""
    s = get_settings()
    text = prepare(md)
    instructions = instructions_for(profile)
    key = cache_key(text, s.speech.tts_voice, instructions, s.models.tts)
    path = TTS_DIR / f"{key}.mp3"
    if path.exists() and path.stat().st_size > 0:
        return {"url": f"{TTS_URL}/{key}.mp3", "cached": True, "chars": len(text), "segments": 0}
    _gc()
    segments = split_segments(text, s.speech.tts_chunk_chars)
    job = Job(uuid.uuid4().hex, key, segments, instructions)
    _jobs[job.id] = job
    job.task = asyncio.create_task(_run(job))
    return {"url": f"{JOB_URL}/{job.id}.mp3", "cached": False, "chars": len(text), "segments": len(segments)}


def get_job(job_id: str) -> Job | None:
    return _jobs.get(job_id)


async def stream(job: Job) -> AsyncIterator[bytes]:
    """按段顺序把已生成的字节发出去，段内边生成边发。"""
    for seg in job.bufs:
        i = 0
        while True:
            async with seg.cond:
                while len(seg.chunks) <= i and not seg.done:
                    await seg.cond.wait()
                pending = seg.chunks[i:]
                i = len(seg.chunks)
                finished = seg.done
            for c in pending:
                yield c
            if finished and i >= len(seg.chunks):
                break
        # 某段失败：跳过它继续后面的段（缓存不会写，下次重新合成）


async def synthesize(md: str, profile: Profile | None = None) -> dict:
    """非流式版本（绘本之外的一次性用途 / 测试）：等全部生成完，返回 {url, path, cached, chars}。"""
    info = start(md, profile)
    if info["cached"]:
        key = info["url"].rsplit("/", 1)[-1][:-4]
        return {"url": info["url"], "path": TTS_DIR / f"{key}.mp3", "cached": True, "chars": info["chars"]}
    job = get_job(info["url"].rsplit("/", 1)[-1][:-4])
    assert job and job.task
    await job.task
    if any(b.error for b in job.bufs):
        raise RuntimeError(next(b.error for b in job.bufs if b.error))
    return {"url": f"{TTS_URL}/{job.key}.mp3", "path": TTS_DIR / f"{job.key}.mp3", "cached": False, "chars": info["chars"]}
