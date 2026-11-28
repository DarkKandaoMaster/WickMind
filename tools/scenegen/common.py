"""scenegen 公用部分：路径、OpenAI 客户端、用量与花费记录、缓存、YAML 写法、教材页文字。

密钥由后端 config（app.config.get_settings）从 config/.env 读，这里不打印、不落盘。
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import io
import json
import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.config import get_settings  # noqa: E402
from app.packs import loader  # noqa: E402

PACK_ID = "k12-ai"
PACK_DIR = ROOT / "packs" / PACK_ID
WORK = ROOT / "data" / "scenegen"            # 中间产物与缓存（gitignore）
LOG_DIR = ROOT / "data" / "logs"

PLANNER_MODEL = "gpt-6.2-astra"
CHECK_MODEL = "gpt-6-luna"                     # 看图校验热区 / 交叉作答
IMAGE_MODEL = "gpt-image-2.6-sunburst"
IMAGE_QUALITY = "medium"
AUDIO_MODEL = "gpt-audio-1.5"
TTS_MODEL = "gpt-4o-mini-tts"
TRANSCRIBE_MODEL = "gpt-4o-mini-transcribe"
VOICE = "marin"

GEN_MARK = "# scenegen 生成"   # 流水线写的 yaml 第一行；没有这个标记的（手写样板）一律不覆盖

# 单价（美元，估算，未逐项核实；用于日志里的花费估计。原始 token / 张数 / 秒数也都记在日志里，可以按实价重算）
PRICES = {
    # 每百万 token：输入 / 输出
    "gpt-6.2-astra": {"in": 5.0, "out": 40.0},
    "gpt-6-luna": {"in": 2.5, "out": 10.0},
    # gpt-audio-1.5：文字输入 / 文字输出 / 音频输出（每百万 token）
    "gpt-audio-1.5": {"in": 2.5, "out": 10.0, "audio_out": 64.0},
    # 每张图（1536×1024 medium）
    "gpt-image-2.6-sunburst": {"image": 0.10},
    # 每分钟音频
    "gpt-4o-mini-transcribe": {"minute": 0.003},
    "gpt-4o-transcribe": {"minute": 0.006},
    "gpt-4o-mini-tts": {"minute": 0.015},
}


# ---------------------------------------------------------------- 客户端
_client = None


def client():
    global _client
    if _client is None:
        import httpx
        from openai import AsyncOpenAI

        s = get_settings()
        if not s.openai_api_key:
            raise SystemExit("没有 OPENAI_API_KEY（config/.env）")
        _client = AsyncOpenAI(
            api_key=s.openai_api_key, base_url=s.openai_base_url,
            timeout=httpx.Timeout(600.0, connect=20.0), max_retries=4,
        )
    return _client


# ---------------------------------------------------------------- 运行记录
@dataclass
class Run:
    started: float = field(default_factory=time.time)
    calls: list[dict] = field(default_factory=list)
    events: list[dict] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    steps: dict[str, dict] = field(default_factory=dict)
    args: dict = field(default_factory=dict)

    def usage(self, kind: str, model: str, **kw: Any) -> None:
        row = {"t": round(time.time() - self.started, 1), "kind": kind, "model": model, **kw}
        row["usd"] = round(estimate_usd(model, kw), 5)
        self.calls.append(row)

    def note(self, step: str, msg: str, **kw: Any) -> None:
        row = {"t": round(time.time() - self.started, 1), "step": step, "msg": msg, **kw}
        self.events.append(row)
        extra = " ".join(f"{k}={v}" for k, v in kw.items() if not isinstance(v, (dict, list)))
        print(f"[{row['t']:>7.1f}s] {step}: {msg} {extra}".rstrip(), flush=True)

    def problem(self, step: str, msg: str) -> None:
        self.problems.append(f"{step}: {msg}")
        self.note(step, "⚠ " + msg)

    def totals(self) -> dict:
        by_model: dict[str, dict] = {}
        for c in self.calls:
            m = by_model.setdefault(c["model"], {"calls": 0, "usd": 0.0})
            m["calls"] += 1
            m["usd"] = round(m["usd"] + c["usd"], 4)
            for k in ("input", "output", "audio_out", "images", "seconds"):
                if c.get(k):
                    m[k] = round(m.get(k, 0) + c[k], 1)
        return {"usd": round(sum(c["usd"] for c in self.calls), 3), "by_model": by_model}

    def save(self) -> Path:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        ts = time.strftime("%Y%m%d-%H%M%S", time.localtime(self.started))
        p = LOG_DIR / f"scenegen-{ts}.json"
        data = {
            "started": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(self.started)),
            "seconds": round(time.time() - self.started, 1),
            "args": self.args, "totals": self.totals(), "steps": self.steps,
            "problems": self.problems, "events": self.events, "calls": self.calls,
        }
        p.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        return p


RUN = Run()


def estimate_usd(model: str, kw: dict) -> float:
    p = PRICES.get(model) or {}
    usd = 0.0
    usd += kw.get("input", 0) / 1e6 * p.get("in", 0)
    text_out = kw.get("output", 0) - kw.get("audio_out", 0)
    usd += max(0, text_out) / 1e6 * p.get("out", 0)
    usd += kw.get("audio_out", 0) / 1e6 * p.get("audio_out", 0)
    usd += kw.get("images", 0) * p.get("image", 0)
    usd += kw.get("seconds", 0) / 60 * p.get("minute", 0)
    return usd


# ---------------------------------------------------------------- 模型调用
_llm_sem = asyncio.Semaphore(6)


async def respond(
    model: str, instructions: str, content: str | list, *, kind: str, effort: str | None = "low",
    max_output_tokens: int | None = 16000,
) -> str:
    """Responses API 一次调用，返回 output_text。content 可以是字符串或 input 列表。"""
    kw: dict[str, Any] = {"model": model, "instructions": instructions, "input": content}
    if effort:
        kw["reasoning"] = {"effort": effort}
    if max_output_tokens:
        kw["max_output_tokens"] = max_output_tokens
    async with _llm_sem:
        t0 = time.time()
        r = await client().responses.create(**kw)
    u = getattr(r, "usage", None)
    RUN.usage(kind, model, input=getattr(u, "input_tokens", 0) or 0, output=getattr(u, "output_tokens", 0) or 0,
              secs=round(time.time() - t0, 1))
    return r.output_text or ""


def parse_json(text: str) -> Any:
    t = text.strip()
    m = re.match(r"^```(?:json)?\s*\n(.*?)\n```\s*$", t, re.S)
    if m:
        t = m.group(1)
    starts = [i for i in (t.find("{"), t.find("[")) if i >= 0]
    if not starts:
        raise ValueError("没有 JSON")
    s = min(starts)
    e = max(t.rfind("}"), t.rfind("]"))
    return json.loads(t[s : e + 1])


async def respond_json(model: str, instructions: str, content: str | list, *, kind: str, effort: str | None = "low",
                       check=None, tries: int = 3) -> Any:
    """要 JSON：解析失败或 check(obj) 返回问题列表时，把问题贴回去重试。"""
    msgs = content if isinstance(content, list) else [{"role": "user", "content": content}]
    last = ""
    for k in range(tries):
        text = await respond(model, instructions, msgs, kind=kind, effort=effort)
        try:
            obj = parse_json(text)
            errs = check(obj) if check else []
        except Exception as e:  # noqa: BLE001
            obj, errs = None, [f"JSON 解析失败：{e}"]
        if not errs:
            return obj
        last = "；".join(errs)[:3000]
        msgs = msgs + [
            {"role": "assistant", "content": text[:20000]},
            {"role": "user", "content": f"上面的输出有问题，请改正后重新输出完整 JSON（只输出 JSON）：\n- " + "\n- ".join(errs)},
        ]
        RUN.note(kind, f"第 {k + 1} 次输出不合格，重试", why=last[:200])
    raise ValueError(f"{kind} 多次输出不合格：{last}")


def image_input(raw: bytes, max_side: int = 1536) -> dict:
    from PIL import Image

    im = Image.open(io.BytesIO(raw)).convert("RGB")
    im.thumbnail((max_side, max_side))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=88)
    return {"type": "input_image", "image_url": "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()}


# ---------------------------------------------------------------- 缓存 / 哈希
def sha(*parts: Any) -> str:
    h = hashlib.sha1()
    for p in parts:
        h.update(json.dumps(p, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8"))
        h.update(b"\x1f")
    return h.hexdigest()


def read_json(p: Path, default: Any = None) -> Any:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def write_json(p: Path, data: Any) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


def lesson_work(tb: str, lesson: str) -> Path:
    return WORK / tb / lesson


# ---------------------------------------------------------------- YAML 写法
class Flow(dict):
    """写成一行 {a: 1, b: 2} 的映射（入口、visual、小对象）。"""


class FlowList(list):
    pass


class _Dumper(yaml.SafeDumper):
    pass


_Dumper.add_representer(Flow, lambda d, v: d.represent_mapping("tag:yaml.org,2002:map", v.items(), flow_style=True))
_Dumper.add_representer(FlowList, lambda d, v: d.represent_sequence("tag:yaml.org,2002:seq", v, flow_style=True))


def _str_rep(d, v: str):
    if "\n" in v:
        return d.represent_scalar("tag:yaml.org,2002:str", v, style="|")
    return d.represent_scalar("tag:yaml.org,2002:str", v)


_Dumper.add_representer(str, _str_rep)


def dump_yaml(data: Any, header: str = "") -> str:
    body = yaml.dump(data, Dumper=_Dumper, allow_unicode=True, sort_keys=False, width=4096, default_flow_style=False)
    return (header.rstrip("\n") + "\n" if header else "") + body


def write_text(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(p)


def is_generated(p: Path) -> bool:
    """文件不存在，或第一行是 GEN_MARK（流水线自己写的）→ 可以写。"""
    if not p.exists():
        return True
    try:
        with p.open(encoding="utf-8") as f:
            return f.readline().startswith(GEN_MARK)
    except OSError:
        return False


# ---------------------------------------------------------------- 课程包
def pack(fresh: bool = True) -> loader.Pack:
    """读课程包（fresh = 不走缓存，流水线写完文件后重新校验用）。"""
    if fresh:
        return loader.load_pack(PACK_ID, PACK_DIR.parent)
    return loader.get_pack(PACK_ID)


def load_pack_raw() -> tuple[dict, dict, dict[str, loader.Textbook]]:
    """不走 Pack 校验的读法（场景 yaml 半成品时 load_pack 可能报错，策划 / 出题只需要大纲、profile、教材）。"""
    meta = yaml.safe_load((PACK_DIR / "pack.yaml").read_text(encoding="utf-8"))
    chapters = yaml.safe_load((PACK_DIR / "syllabus.yaml").read_text(encoding="utf-8")) or []
    profile_ids = [str(p.get("id")) for p in meta.get("profiles") or []]
    tbs = loader._load_textbooks(PACK_ID, PACK_DIR, PACK_DIR.parent, profile_ids)  # noqa: SLF001
    return meta, {"chapters": chapters}, tbs


_light_pack: loader.Pack | None = None


def light_pack() -> loader.Pack:
    """不读 scenes/ 的 Pack（大纲、profile、讲义、教材都能用；场景 yaml 有错也不影响策划）。"""
    global _light_pack
    if _light_pack is None:
        meta, syl, tbs = load_pack_raw()
        _light_pack = loader.Pack(**meta, chapters=syl["chapters"], dir=PACK_DIR, textbooks=tbs)
    return _light_pack


_pages_cache: dict[str, list[str]] = {}


def textbook_pages_text(tb: loader.Textbook, start: int | None, end: int | None, limit: int = 9000) -> str:
    """教材印刷页 start～end 的文字（pdftotext；横版两栏自动裁切）。没有 PDF 返回空串。"""
    if not tb.pdf or start is None:
        return ""
    pdf = ROOT / tb.pdf
    if not pdf.is_file():
        return ""
    from app.rag.textbooks import clean_page, extract_pages

    key = str(pdf)
    if key not in _pages_cache:
        two = None if tb.layout is None else tb.layout == "two-column"
        try:
            _pages_cache[key] = extract_pages(pdf, two)
        except Exception as e:  # noqa: BLE001
            RUN.problem("textbook", f"{tb.id} 抽文字失败：{e}")
            _pages_cache[key] = []
    pages = _pages_cache[key]
    end = end or start
    out = []
    for p in range(start, end + 1):
        i = p + (tb.page_offset or 0) - 1
        if 0 <= i < len(pages):
            t = clean_page(pages[i])
            if t:
                out.append(f"【第 {p} 页】\n{t}")
    text = "\n\n".join(out)
    return text[:limit]


def lesson_pages(lesson: loader.Lesson, unit: loader.Unit) -> tuple[int | None, int | None]:
    if lesson.pages:
        return lesson.pages[0], lesson.pages[1]
    if lesson.page:
        nxt = None
        found = False
        for ls in unit.lessons:
            if found and ls.page:
                nxt = ls.page - 1
                break
            if ls.id == lesson.id:
                found = True
        return lesson.page, nxt or lesson.page + 3
    return None, None


def select_lessons(tb: loader.Textbook, units: list[str] | None, lessons: list[str] | None):
    """[(unit, lesson)]：按单元 / 课筛选（都不给 = 全书）。"""
    out = []
    for u in tb.units:
        if units and u.id not in units:
            continue
        for ls in u.lessons:
            if lessons and ls.id not in lessons:
                continue
            out.append((u, ls))
    return out


def style_of(profile: loader.Profile) -> str:
    return profile.scene_style or "kid"


def to_webp(raw: bytes, out: Path, long_side: int = 1920, max_kb: int = 400) -> tuple[int, int]:
    """转 webp：长边缩到 long_side（不放大），质量从 82 往下调直到 ≤ max_kb。返回 (宽, 高)。"""
    from PIL import Image

    im = Image.open(io.BytesIO(raw)).convert("RGB")
    w, h = im.size
    scale = min(1.0, long_side / max(w, h))
    if scale < 1:
        im = im.resize((round(w * scale), round(h * scale)), Image.LANCZOS)
    out.parent.mkdir(parents=True, exist_ok=True)
    for q in (82, 76, 70, 64, 58, 50, 42):
        buf = io.BytesIO()
        im.save(buf, "WEBP", quality=q, method=6)
        if buf.tell() <= max_kb * 1024 or q == 42:
            out.write_bytes(buf.getvalue())
            break
    return im.size
