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
        # SDK 自己只快速重试 2 次（0.5～8 s）；长时间无人值守靠下面 api() 的指数退避（5 s 起，最长 2 分钟，共 6 次）
        _client = AsyncOpenAI(
            api_key=s.openai_api_key, base_url=s.openai_base_url,
            timeout=httpx.Timeout(600.0, connect=20.0), max_retries=2,
        )
    return _client


class Fatal(RuntimeError):
    """继续跑也没用的错误（key 无效 / 没额度 / 没权限）：整次运行停下（已完成的照常落盘、写日志）。"""


RETRY_TRIES = 6
RETRY_BASE = 5.0
RETRY_MAX = 120.0


def _retryable(e: BaseException) -> tuple[bool, str]:
    """(可重试?, 说明)。超时 / 连接错误 / 429（限速）/ 5xx 重试；没额度 / 401 / 403 → Fatal；其它（400 之类）不重试。"""
    import openai

    if isinstance(e, (openai.APITimeoutError, openai.APIConnectionError)):
        return True, type(e).__name__
    if isinstance(e, openai.APIStatusError):
        code = e.status_code
        body = str(getattr(e, "body", "") or e)
        if code == 429 and ("insufficient_quota" in body or "billing" in body.lower()):
            raise Fatal(f"OpenAI 额度用完：{body[:200]}") from e
        if code in (401, 403) and "model" not in body.lower():
            raise Fatal(f"OpenAI 鉴权失败（{code}）：{body[:200]}") from e
        if code in (408, 409, 429) or code >= 500:
            return True, f"HTTP {code}"
        return False, f"HTTP {code}"
    if isinstance(e, (asyncio.TimeoutError, TimeoutError, ConnectionError)):
        return True, type(e).__name__
    return False, type(e).__name__


async def api(kind: str, fn, *args, **kw):
    """调一次 OpenAI 接口（fn = client().xxx.create 之类的协程函数），超时 / 429 / 5xx 指数退避重试。"""
    import random as _r

    if RUN.fatal:
        raise Fatal(RUN.fatal)
    for k in range(RETRY_TRIES):
        try:
            return await fn(*args, **kw)
        except Fatal:
            raise
        except Exception as e:  # noqa: BLE001
            try:
                ok, why = _retryable(e)
            except Fatal as f:
                RUN.fatal = str(f)
                RUN.problem("api", f"致命错误，停止后续调用：{f}")
                raise
            if not ok or k == RETRY_TRIES - 1:
                raise
            wait = min(RETRY_MAX, RETRY_BASE * (2.5 ** k)) * (0.8 + 0.4 * _r.random())
            RUN.note("api", f"{kind} 调用失败（{why}），{wait:.0f} s 后第 {k + 2} 次", err=str(e)[:160])
            await asyncio.sleep(wait)
    raise RuntimeError("unreachable")


# ---------------------------------------------------------------- 运行记录
@dataclass
class Run:
    started: float = field(default_factory=time.time)
    calls: list[dict] = field(default_factory=list)
    events: list[dict] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    steps: dict[str, dict] = field(default_factory=dict)
    args: dict = field(default_factory=dict)
    # 每课各步结果：{"<tb>/<lesson>": {"plan": "ok" | "cached" | "skip：…" | "FAIL：…", ...}}
    lessons: dict[str, dict[str, str]] = field(default_factory=dict)
    fatal: str = ""
    _saved: float = 0.0

    def usage(self, kind: str, model: str, **kw: Any) -> None:
        row = {"t": round(time.time() - self.started, 1), "kind": kind, "model": model, **kw}
        row["usd"] = round(estimate_usd(model, kw), 5)
        self.calls.append(row)

    def note(self, step: str, msg: str, **kw: Any) -> None:
        row = {"t": round(time.time() - self.started, 1), "step": step, "msg": msg, **kw}
        self.events.append(row)
        extra = " ".join(f"{k}={v}" for k, v in kw.items() if not isinstance(v, (dict, list)))
        print(f"[{row['t']:>7.1f}s] {step}: {msg} {extra}".rstrip(), flush=True)
        if time.time() - self._saved > 30:      # 被 kill 时最多丢 30 s 的日志
            self.save()

    def problem(self, step: str, msg: str) -> None:
        self.problems.append(f"{step}: {msg}")
        self.note(step, "⚠ " + msg)

    def mark(self, tb_id: str, lesson_id: str, step: str, status: str) -> None:
        """记一课某一步的结果（汇总表用）。status：ok / cached / skip：原因 / FAIL：原因。"""
        self.lessons.setdefault(f"{tb_id}/{lesson_id}", {})[step] = status[:160]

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

    def log_path(self) -> Path:
        ts = time.strftime("%Y%m%d-%H%M%S", time.localtime(self.started))
        return LOG_DIR / f"scenegen-{ts}.json"

    def save(self) -> Path:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        self._saved = time.time()
        p = self.log_path()
        data = {
            "started": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(self.started)),
            "seconds": round(time.time() - self.started, 1),
            "args": self.args, "totals": self.totals(), "steps": self.steps, "fatal": self.fatal,
            "problems": self.problems, "lessons": self.lessons, "events": self.events, "calls": self.calls,
        }
        tmp = p.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(p)
        return p

    def report(self) -> str:
        """人看的汇总：每课各步结果表 + 问题清单 + 花费（本次 / 历次 scenegen 日志累计）。"""
        lines = []
        steps = ["plan", "images", "quiz", "games", "stories", "write", "voice"]
        if self.lessons:
            lines.append("每课各步结果（ok 新做 / cached 缓存 / skip 跳过 / FAIL 失败）：")
            for key, st in self.lessons.items():
                cells = [f"{s}={st[s]}" for s in steps if s in st] + [f"{s}={v}" for s, v in st.items() if s not in steps]
                lines.append(f"  {key}: " + "  ".join(cells))
        fails = [(k, s, v) for k, st in self.lessons.items() for s, v in st.items() if v.startswith("FAIL")]
        lines.append(f"\n失败 {len(fails)} 项；问题 {len(self.problems)} 条" + ("：" if self.problems else ""))
        for x in self.problems:
            lines.append("  - " + x)
        t = self.totals()
        cum = cumulative_usd(exclude=self.log_path())
        lines.append(f"\n花费估计：本次 ≈ {t['usd']} 美元；历次 scenegen 日志累计（含本次）≈ {round(cum + t['usd'], 2)} 美元；"
                     f"用时 {time.time() - self.started:.0f} s")
        for m, v in t["by_model"].items():
            lines.append(f"  {m}: {v}")
        if self.fatal:
            lines.append(f"\n!! 致命错误，运行提前停止：{self.fatal}")
        return "\n".join(lines)


def cumulative_usd(exclude: Path | None = None) -> float:
    tot = 0.0
    for f in LOG_DIR.glob("scenegen-*.json"):
        if exclude is not None and f == exclude:
            continue
        try:
            tot += float(json.loads(f.read_text(encoding="utf-8"))["totals"]["usd"])
        except Exception:  # noqa: BLE001
            continue
    return tot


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
        r = await api(kind, client().responses.create, **kw)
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
    """[(unit, lesson)]：按单元 / 课筛选（都不给 / units = ["all"] = 全书）。"""
    if units and "all" in units:
        units = None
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


# 学段细分（同一画风里低年级更简单）：p1 = 小学低年级（字更少、句子更短、多比喻、小游戏更小）
LOW_PROFILES = {"p1"}


def is_low(profile_id: str) -> bool:
    return profile_id in LOW_PROFILES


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
