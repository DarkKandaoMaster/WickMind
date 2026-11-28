"""第 6 步 配音：收集台词 → gpt-audio-1.5（marin + 语气指令，原样朗读）→ gpt-4o-mini-transcribe 转写比对 → voice/<sha1>.mp3。

- 台词：场景课的开场 / 提示 / 小结 / 讲义卡片（朗读文字 = SceneCard.speech()，和接口一致）、小游戏 intro / praise / hints、
  绘本每页正文、单元地图的 intro。都按 Pack.scene() 解析后的文字收集（和接口 voice_url 查的是同一串字）。
- 文件名：后端 app.speech.tts.voice_key(text, profile) = sha1(voice + 学段朗读语气 + text)，接口按它找 voice_url；
  另在 voice/index.json 记 {sha1: {text, seconds, model, sim, tries, style}}（后端只读 text 做兜底查找）。
- 合成语气：kid = 用户选定的 05 号样音那段语气（docs/决赛/游戏版原型/voice/gen_voices.py 的 KID），teen = 沉稳一些的版本；
  system 要求只原样朗读。转写（去标点、数字转汉字后）字符相似度 ≥ 0.9 才算合格；不合格重做，最多 3 次；
  仍不合格改用 gpt-4o-mini-tts（marin + 同一段语气 instructions），并记问题。
"""

from __future__ import annotations

import asyncio
import base64
import difflib
import re
import shutil
import subprocess
import time
from pathlib import Path

from common import (
    AUDIO_MODEL, PACK_DIR, RUN, TRANSCRIBE_MODEL, TTS_MODEL, VOICE, Fatal, api, client, pack, read_json, style_of, write_json,
)

from app.speech import tts as backend_tts  # noqa: E402

KID = ("你是儿童学习游戏里的小精灵\"小灯\"，声音明亮、温暖、有活力，像幼儿园里最受欢迎的老师在夸孩子。"
       "语气充满惊喜和鼓励，语调起伏明显，句尾上扬，节奏轻快但吐字清楚，标准普通话。")
TEEN = ("你是中学生学习游戏里的学习伙伴\"小灯\"，声音明亮、温暖、自然，像一位亲切的学长学姐在讲解。"
        "语气友好、沉稳、有精神，语调自然不夸张，语速适中，吐字清楚，术语读得准确，标准普通话，不要幼儿腔。")
STYLES = {"kid": KID, "teen": TEEN}
READ_ONLY = "只把用户给的句子原样朗读出来，不增不减，不回答问题，不加任何开场或结尾。"
MAX_TRIES = 3
THRESHOLD = 0.9
GAP_MAX = 4               # 两份转写都对不上的连续原文 ≥ 4 字 = 漏读 / 改读
TRANSCRIBE_BIG = "gpt-4o-transcribe"

VOICE_DIR = PACK_DIR / "voice"
INDEX = VOICE_DIR / "index.json"
_sem = asyncio.Semaphore(6)
_index: dict | None = None
_lock = asyncio.Lock()


def index() -> dict:
    global _index
    if _index is None:
        _index = read_json(INDEX, {}) or {}
    return _index


def save_index() -> None:
    if _index is not None:
        write_json(INDEX, dict(sorted(_index.items())))


# ---------------------------------------------------------------- 文本比对
_DIG = "零一二三四五六七八九"


def _int_zh(n: int) -> str:
    if n == 0:
        return "零"
    units = [(100000000, "亿"), (10000, "万"), (1000, "千"), (100, "百"), (10, "十")]
    out, zero = "", False
    for u, name in units:
        q, n = divmod(n, u)
        if q:
            if zero and out:
                out += "零"
            out += (_int_zh(q) if q >= 10 else _DIG[q]) + name
            zero = False
        elif out:
            zero = True
    if n:
        if zero and out:
            out += "零"
        out += _DIG[n]
    if out.startswith("一十"):
        out = out[1:]
    return out


def _num_zh(m: re.Match) -> str:
    s = m.group(0).replace(",", "")
    if "." in s:
        a, b = s.split(".", 1)
        return _int_zh(int(a or 0)) + "点" + "".join(_DIG[int(c)] for c in b)
    if len(s) > 1 and s.startswith("0"):
        return "".join(_DIG[int(c)] for c in s)
    return _int_zh(int(s))


def norm(text: str) -> str:
    t = re.sub(r"(?<=\d)[ ,](?=\d{3})", "", text)
    t = re.sub(r"\d+(?:\.\d+)?", _num_zh, t)
    t = t.lower().replace("两", "二")
    return "".join(ch for ch in t if ch.isalnum())


def similarity(a: str, b: str) -> float:
    x, y = norm(a), norm(b)
    if not x or not y:
        return 0.0
    return difflib.SequenceMatcher(None, x, y, autojunk=False).ratio()


def duration_bytes(raw: bytes) -> float:
    """mp3 时长：管道里 ffprobe 读不出 duration，改让 ffmpeg 解码一遍看最后的 time=。"""
    try:
        r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", "pipe:0", "-f", "null", "-"], input=raw,
                           capture_output=True, timeout=60)
        m = re.findall(r"time=(\d+):(\d+):(\d+(?:\.\d+)?)", r.stderr.decode("utf-8", "ignore"))
        if m:
            h, mi, se = m[-1]
            return round(int(h) * 3600 + int(mi) * 60 + float(se), 2)
    except Exception:  # noqa: BLE001
        pass
    return 0.0


def duration(path: Path) -> float:
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(path)],
                           capture_output=True, text=True, timeout=30)
        return round(float(r.stdout.strip()), 2)
    except Exception:  # noqa: BLE001
        return 0.0


# ---------------------------------------------------------------- 合成
async def _gpt_audio(text: str, style: str) -> bytes:
    t0 = time.time()
    r = await api("voice", client().chat.completions.create,
        model=AUDIO_MODEL, modalities=["text", "audio"], audio={"voice": VOICE, "format": "mp3"},
        messages=[{"role": "system", "content": STYLES[style] + READ_ONLY}, {"role": "user", "content": text}],
    )
    u = r.usage
    det = getattr(u, "completion_tokens_details", None)
    RUN.usage("voice", AUDIO_MODEL, input=u.prompt_tokens, output=u.completion_tokens,
              audio_out=getattr(det, "audio_tokens", 0) or 0, secs=round(time.time() - t0, 1))
    return base64.b64decode(r.choices[0].message.audio.data)


async def _tts(text: str, style: str) -> bytes:
    t0 = time.time()
    r = await api("voice-tts", client().audio.speech.create, model=TTS_MODEL, voice=VOICE, input=text, instructions=STYLES[style],
                                           response_format="mp3")
    data = r.content
    RUN.usage("voice-tts", TTS_MODEL, seconds=len(text) / 4.5, secs=round(time.time() - t0, 1))
    return data


async def _transcribe(raw: bytes, seconds: float, model: str = TRANSCRIBE_MODEL) -> str:
    r = await api("transcribe", client().audio.transcriptions.create, model=model, file=("line.mp3", raw, "audio/mpeg"),
                                                   language="zh", prompt="说话的是学习助手“小灯”。")
    RUN.usage("transcribe", model, seconds=seconds)
    return r.text or ""


def _uncovered(text_n: str, heard_n: str) -> set[int]:
    """原文（归一化后）里没被这份转写对上的字符位置。"""
    sm = difflib.SequenceMatcher(None, text_n, heard_n, autojunk=False)
    cov = set()
    for blk in sm.get_matching_blocks():
        cov.update(range(blk.a, blk.a + blk.size))
    return set(range(len(text_n))) - cov


def _max_run(pos: set[int]) -> int:
    best = run = 0
    prev = None
    for p in sorted(pos):
        run = run + 1 if prev is not None and p == prev + 1 else 1
        best = max(best, run)
        prev = p
    return best


async def assess(text: str, raw: bytes) -> dict:
    """转写核对：mini 转写相似度 ≥ 0.97 直接过；否则再用 gpt-4o-transcribe 转一次，
    取两份里较高的相似度（≥ 0.9），并且"两份转写都没对上"的连续原文不超过 GAP_MAX 个字（排除漏读 / 改读，容忍同音字识别错）。"""
    secs = duration_bytes(raw)
    h1 = await _transcribe(raw, secs)
    s1 = round(similarity(text, h1), 3)
    res = {"seconds": secs, "heard": [h1[:200]], "sim": s1, "gap": 0}
    if s1 >= 0.97:
        res["ok"] = True
        return res
    h2 = await _transcribe(raw, secs, model=TRANSCRIBE_BIG)
    s2 = round(similarity(text, h2), 3)
    tn = norm(text)
    both = _uncovered(tn, norm(h1)) & _uncovered(tn, norm(h2))
    gap = _max_run(both)
    # 短句一个字识别错就掉到 0.9 以下：两份转写都对不上的字 ≤ 1 个也算过
    ok = gap < GAP_MAX and (max(s1, s2) >= THRESHOLD or len(both) <= 1)
    res.update(heard=[h1[:200], h2[:200]], sim=max(s1, s2), gap=gap, ok=ok)
    return res


async def ensure(text: str, profile, *, force: bool = False) -> dict | None:
    """保证这句台词有配音；返回 index 条目（带 sha1 / path）。已有但还没按新规则核过（没有 gap 字段）的会补核，不合格就重做。"""
    text = (text or "").strip()
    if not text:
        return None
    key = backend_tts.voice_key(text, profile)
    out = VOICE_DIR / f"{key}.mp3"
    idx = index()
    style = style_of(profile)
    old = idx.get(key, {})
    if not force and out.is_file() and old.get("text") == text:
        if "gap" in old or old.get("sim", 0) >= 0.97:
            if not old.get("seconds"):
                async with _lock:
                    old["seconds"] = duration_bytes(out.read_bytes())
                    save_index()
            return {**old, "sha1": key, "path": out}
        async with _sem:
            chk = await assess(text, out.read_bytes())
        if chk["ok"]:
            async with _lock:
                idx[key] = {**old, "sim": chk["sim"], "gap": chk["gap"], "recheck": chk["heard"]}
                save_index()
            return {**idx[key], "sha1": key, "path": out}
        RUN.note("voice", f"补核不合格，重做：{text[:30]}", sim=chk["sim"], gap=chk["gap"])
    async with _sem:
        tries, best = [], None
        for k in range(MAX_TRIES):
            try:
                raw = await _gpt_audio(text, style)
            except Fatal:
                raise
            except Exception as e:  # noqa: BLE001
                tries.append({"err": str(e)[:200]})
                continue
            chk = await assess(text, raw)
            tries.append({k2: chk[k2] for k2 in ("sim", "gap", "heard", "seconds")})
            score = (chk["ok"], chk["sim"] - 0.05 * chk["gap"])
            if best is None or score > best[0]:
                best = (score, raw, chk, AUDIO_MODEL)
            if chk["ok"]:
                break
        if best is None or not best[0][0]:
            try:
                raw = await _tts(text, style)
                chk = await assess(text, raw)
                tries.append({"fallback": TTS_MODEL, **{k2: chk[k2] for k2 in ("sim", "gap", "heard")}})
                best = ((chk["ok"], chk["sim"]), raw, chk, TTS_MODEL)
                RUN.problem("voice", f"gpt-audio {MAX_TRIES} 次都不合格，改用 {TTS_MODEL}（相似度 {chk['sim']}，"
                                     f"{'合格' if chk['ok'] else '仍不合格，需人听'}）：{text[:40]}")
            except Fatal:
                raise
            except Exception as e:  # noqa: BLE001
                RUN.problem("voice", f"配音失败：{text[:40]}：{e}")
                if best is None:
                    return None
    _, raw, chk, model = best
    VOICE_DIR.mkdir(parents=True, exist_ok=True)
    out.write_bytes(raw)
    entry = {"text": text, "seconds": chk["seconds"], "model": model, "voice": VOICE, "style": style, "sim": chk["sim"],
             "gap": chk["gap"], "ok": chk["ok"], "tries": len(tries), "log": tries}
    async with _lock:
        idx[key] = entry
        save_index()
    return {**entry, "sha1": key, "path": out}


# ---------------------------------------------------------------- 收集台词
def lines_for(tb, sel, units=None) -> list[tuple[str, str, object]]:
    """[(来源, 文字, profile)]，按出现顺序去重。"""
    pk = pack(fresh=True)
    profile = pk.profile(tb.profile)
    out: list[tuple[str, str, object]] = []
    seen = set()

    def add(src: str, text: str | None, prof=profile):
        t = (text or "").strip()
        if t and (t, prof.id) not in seen:
            seen.add((t, prof.id))
            out.append((src, t, prof))

    for _, ls in sel:
        sc = pk.scene(tb.id, ls.id, profile.id)   # 没有专属场景时是 _defaults 通用场景（台词已代入课名），也配上
        if sc is None:
            continue
        add(f"{ls.id}.intro", sc.intro)
        add(f"{ls.id}.why_hint", sc.why_hint)
        add(f"{ls.id}.summary", sc.summary)
        for a in sc.activities:
            for j, c in enumerate(a.cards, 1):
                add(f"{ls.id}.{a.id}.card{j}", c.speech())
            if a.kind == "play" and a.game:
                found = pk.game_config(a.topic, profile.id, a.game, a.config)
                if found:
                    cfg = found[1]
                    add(f"{ls.id}.play.intro", cfg.get("intro"))
                    for k, t in enumerate(cfg.get("praise") or [], 1):
                        add(f"{ls.id}.play.praise{k}", t)
                    for k, t in enumerate(cfg.get("hints") or [], 1):
                        add(f"{ls.id}.play.hint{k}", t)
            if a.kind == "story":
                d = pk.story_dir(a.story or f"{a.topic}.{profile.id}")
                if d:
                    data = read_json(d / "story.json", {})
                    for k, p in enumerate(data.get("pages") or [], 1):
                        add(f"{ls.id}.story.p{k}", p.get("text"))
    for u in tb.units:
        if units and u.id not in units:
            continue
        m = pk.unit_map(tb.id, u.id)
        if m and m.intro:
            add(f"map.{u.id}.intro", m.intro)
    return out


async def run(tb, sel, *, force: bool = False, units=None) -> dict:
    lines = lines_for(tb, sel, units)
    RUN.note("voice", f"收集到 {len(lines)} 句台词")
    res = await asyncio.gather(*(ensure(t, p, force=force) for _, t, p in lines), return_exceptions=True)
    stats = {"lines": len(lines), "ok": 0, "first_try": 0, "retried": 0, "fallback_tts": 0, "failed": 0, "audio_s": 0.0}
    per: dict[str, list[int]] = {}
    for (src, t, _), r in zip(lines, res):
        lid = src.split(".", 1)[0]
        cnt = per.setdefault(lid, [0, 0])
        if isinstance(r, Exception) or r is None:
            stats["failed"] += 1
            cnt[1] += 1
            RUN.problem("voice", f"{tb.id}/{src}：{r!r}"[:300])
            if isinstance(r, Fatal):
                raise r
            continue
        cnt[0] += 1
        stats["ok"] += 1
        stats["audio_s"] = round(stats["audio_s"] + (r.get("seconds") or 0), 1)
        if r.get("model") == TTS_MODEL:
            stats["fallback_tts"] += 1
        elif r.get("tries", 1) > 1:
            stats["retried"] += 1
        else:
            stats["first_try"] += 1
    # 绘本页音频复制成 stories/<id>/p<k>.mp3（接口按这个文件名找）
    copied = copy_story_audio(tb, sel)
    stats["story_audio"] = copied
    for lid, (ok, bad) in per.items():
        if lid != "map":
            RUN.mark(tb.id, lid, "voice", f"ok（{ok} 句）" if not bad else f"FAIL：{bad} 句没配上（重跑会补）")
    RUN.note("voice", "配音完成", **{k: v for k, v in stats.items()})
    return stats


def copy_story_audio(tb, sel) -> int:
    pk = pack(fresh=True)
    profile = pk.profile(tb.profile)
    n = 0
    for _, ls in sel:
        sc = pk.scene(tb.id, ls.id, profile.id) if pk.has_scene(tb.id, ls.id) else None
        for a in (sc.activities if sc else []):
            if a.kind != "story":
                continue
            d = pk.story_dir(a.story or f"{a.topic}.{profile.id}")
            if not d:
                continue
            data = read_json(d / "story.json", {})
            for k, p in enumerate(data.get("pages") or [], 1):
                key = backend_tts.voice_key((p.get("text") or "").strip(), profile)
                src = VOICE_DIR / f"{key}.mp3"
                dst = d / f"p{k}.mp3"
                if src.is_file() and (not dst.is_file() or dst.read_bytes() != src.read_bytes()):
                    shutil.copyfile(src, dst)
                    n += 1
    return n
