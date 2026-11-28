"""绘本生成器：模型写分页故事（JSON）→ 并行生图（+ 可选配音）→ 固定翻页模板 storybook.html。

流程与等待态（ctx.report 的 stage / index）：写故事 0 → 画插图 1（detail "k / n"）→ 配音 2（学段开了 voice 才有）→ 装订 3。

- 插图：`models.image`（默认 gpt-image-2.6-sunburst，quality = `models.image_quality`），每页一张，并行；
  成功的落到 data/media/<artifact-id>/page-<k>.jpg，HTML 里放相对 URL `/api/media/...`
  （srcdoc iframe 按父页面解析，经 Next rewrites 到后端静态目录，免登录）。
  **某页失败 / 没有 OPENAI_API_KEY → 这一页换成占位图**（PIL 画墨色底 + 白字页标题的 PNG，base64 内嵌），整本照常出。
- 配音：学段 profile 开了 `voice` 才做，走 speech/tts.synthesize（缓存在 data/media/tts/）；失败就无声，
  页面上"读给我听"退回浏览器 speechSynthesis（readAloud = "browser"）；学段没开 voice 时按钮隐藏。
- 没有 OPENAI_API_KEY 时故事也不调模型：按知识点摘要 + 工具参数拼一本"离线占位绘本"（meta.offline = true）。

离线 mock / 测试的替换点（模块级函数，monkeypatch 即可）：
  _write_story(instructions, brief) -> str          模型写的 JSON 原文（mock 换成固定剧本）
  _gen_image(prompt, *, model, quality) -> bytes|None  一页插图的原始字节；返回 None = 用占位图
  _gen_tts(text, profile) -> str|None                一页朗读的 URL；返回 None = 无服务端音频
翻到最后一页：iframe 发 WIDGET_EVENT {widget: 'storybook', event: 'story_done', topicId, pages}。
"""

from __future__ import annotations

import asyncio
import base64
import html
import io
import json
import logging
import os
import re
import uuid
from functools import lru_cache
from pathlib import Path

from ...config import DATA_DIR, TEMPLATES_DIR, get_settings
from ...packs.loader import Profile
from .. import llm, prompts
from .base import BRIEF_LIMIT, GLOW, PAPER, Artifact, GenContext, Generator, theme_colors, theme_css, topic_brief, truncate

log = logging.getLogger("wickmind.storybook")

# 绘本的模态中文名 / 生成器 → 模态对照已登记在 base.py（MODALITY_LABELS / GENERATOR_MODALITY）。

_TEMPLATE = TEMPLATES_DIR / "generators" / "storybook.html"
_BR = re.compile(r"\s*</?br\s*/?>\s*", re.I)
# 只删常见的行内 / 块标签；泛匹配 <字母...> 会把 "a<b，所以 b>a" 这类比较式吞掉
_TAG = re.compile(r"</?(?:b|i|u|em|strong|span|p|div|font|small|mark)(?:\s[^<>\n]*)?/?>", re.I)
_FENCE = re.compile(r"^\s*```(?:json)?\s*\n(.*?)\n```\s*$", re.S)
_SENT = re.compile(r"(?<=[。！？!?；])")
MEDIA_DIR = DATA_DIR / "media"
MEDIA_URL = "/api/media"
MIN_PAGES, MAX_PAGES, DEFAULT_PAGES = 4, 6, 5
IMAGE_SIZE = "1536x1024"          # 3:2，与模板插图框同比例
IMAGE_MAX = (960, 640)            # 落盘前缩到这么大（JPEG）
PLACEHOLDER_SIZE = (768, 512)
DEFAULT_STYLE = "soft watercolor children's book illustration, gentle muted colors, simple shapes, no text"
# 占位图用的中文字体（Windows 自带）；都没有就只画页码
_FONT_DIR = Path(os.environ["WINDIR"]) / "Fonts" if os.name == "nt" else Path.home() / "Library/Fonts"
_FONT_CANDIDATES = tuple(_FONT_DIR / name for name in ("msyhbd.ttc", "msyh.ttc", "simhei.ttf", "Deng.ttf"))


class OfflineError(RuntimeError):
    """没有可用的模型（没配 OPENAI_API_KEY）：run() 改出离线占位绘本。"""


def _plain(text: str) -> str:
    """模板用 textContent + pre-wrap 显示、配音也读它：模型偶尔写 <br> 换行，换成真换行并去掉其它标签。"""
    return html.unescape(_TAG.sub("", _BR.sub("\n", str(text)))).strip()


def parse_config(raw: str) -> dict:
    text = raw.strip()
    m = _FENCE.match(text)
    if m:
        text = m.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < 0:
        raise ValueError("生成器没有返回 JSON")
    cfg = json.loads(text[start : end + 1])
    pages = [p for p in cfg.get("pages") or [] if isinstance(p, dict) and p.get("text")]
    if not pages:
        raise ValueError("绘本没有页面")
    for p in pages:
        p["text"] = _plain(p["text"])
        p["scene"] = str(p.get("scene") or p.get("image_prompt") or "")
        p.pop("image_prompt", None)
        p["heading"] = _plain(p.get("heading") or "")[:12]
    cfg["pages"] = pages[:MAX_PAGES + 2]
    cfg["title"] = _plain(cfg.get("title") or "") or "小绘本"
    cfg["characters"] = str(cfg.get("characters") or "")
    cfg["style"] = str(cfg.get("style") or DEFAULT_STYLE)
    cfg["takeaway"] = _plain(cfg.get("takeaway") or "")
    return cfg


def image_prompt(cfg: dict, page: dict) -> str:
    return (
        f"{cfg['style']}. Characters: {cfg['characters']}. Scene: {page['scene']}. "
        "Picture book page for students, friendly and safe, no text, no letters, no numbers, no watermark."
    )


# ---------------------------------------------------------------- 可替换的三个外部调用

async def _write_story(instructions: str, brief: str) -> str:
    s = get_settings()
    if not s.openai_api_key:
        raise OfflineError("没有配置 OPENAI_API_KEY")
    return await llm.generate_text(
        model=s.models.generator,
        instructions=instructions,
        input=brief,
        reasoning_effort=s.models.generator_reasoning_effort,
        max_output_tokens=3000,
    )


async def _gen_image(prompt: str, *, model: str, quality: str) -> bytes | None:
    if not get_settings().openai_api_key:
        return None
    try:
        resp = await llm.get_client().images.generate(model=model, prompt=prompt, size=IMAGE_SIZE, quality=quality, n=1)
        return base64.b64decode(resp.data[0].b64_json)
    except Exception as e:  # noqa: BLE001 —— 单页失败用占位图，不影响整本
        log.warning("生图失败：%s", e)
        return None


async def _gen_tts(text: str, profile: Profile | None) -> str | None:
    if not get_settings().openai_api_key:
        return None
    try:
        from ...speech import tts

        info = await tts.synthesize(text, profile)
        return info["url"]
    except Exception as e:  # noqa: BLE001 —— 配音失败就无声（前端退回浏览器朗读）
        log.warning("配音失败：%s", e)
        return None


# ---------------------------------------------------------------- 图片落盘与占位图

def _save_image(raw: bytes, out_path: Path) -> None:
    try:
        from PIL import Image

        im = Image.open(io.BytesIO(raw)).convert("RGB")
        im.thumbnail(IMAGE_MAX)
        im.save(out_path, "JPEG", quality=85, optimize=True)
    except Exception as e:  # noqa: BLE001 —— PIL 打不开就存原图
        log.warning("压缩插图失败，存原图：%s", e)
        out_path.write_bytes(raw)


@lru_cache(maxsize=8)
def _font(size: int):
    from PIL import ImageFont

    for path in _FONT_CANDIDATES:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size), True
            except OSError:
                continue
    if os.name != "nt":
        log.warning("绘本占位图缺少可用的原中文字体（%s），按原有规则只绘制页码", _FONT_DIR)
    try:
        return ImageFont.load_default(size=size), False
    except TypeError:  # 老 Pillow 的 load_default 不收 size
        return ImageFont.load_default(), False


def _wrap(draw, text: str, font, width: int, max_lines: int = 2) -> list[str]:
    lines, cur = [], ""
    for ch in text:
        if draw.textlength(cur + ch, font=font) > width and cur:
            lines.append(cur)
            cur = ch
            if len(lines) == max_lines:
                break
        else:
            cur += ch
    if cur and len(lines) < max_lines:
        lines.append(cur)
    return lines


def placeholder_png(heading: str, index: int, total: int, profile: Profile | None = None) -> str:
    """占位插图：墨色底 + 白字页标题 + 琥珀页码，返回 data:image/png;base64 URI。PIL 不可用时返回空串（模板显示文字占位）。"""
    try:
        from PIL import Image, ImageDraw
    except Exception:  # noqa: BLE001
        return ""
    ink, white, amber = theme_colors(profile)["primary"], PAPER["paper"], GLOW["glow"]
    w, h = PLACEHOLDER_SIZE
    im = Image.new("RGB", (w, h), ink)
    d = ImageDraw.Draw(im)
    big, cjk = _font(52)
    small, _ = _font(26)
    num = f"{index} / {total}"
    lines = _wrap(d, heading, big, w - 160) if cjk and heading else []
    line_h = 72
    block = len(lines) * line_h + (24 if lines else 0) + 34
    y = (h - block) // 2
    for line in lines:
        d.text(((w - d.textlength(line, font=big)) / 2, y), line, font=big, fill=white)
        y += line_h
    if lines:
        y += 24
    bar_w = 48
    d.rectangle([(w - bar_w) / 2, y - 14, (w + bar_w) / 2, y - 10], fill=amber)
    d.text(((w - d.textlength(num, font=small)) / 2, y), num, font=small, fill=amber)
    buf = io.BytesIO()
    im.save(buf, "PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


# ---------------------------------------------------------------- 生图 + 配音

async def produce_media(
    cfg: dict, artifact_id: str, *, with_audio: bool = False, ctx: GenContext | None = None,
) -> dict:
    """为每页生图（和配音），写回 cfg['pages'][i]['image' / 'audio' / 'placeholder']。

    图与音频并行；每完成一张图就 ctx.report("画插图", 1, "k / n")，图全部完成后（要配音时）报"配音"，最后"装订"。
    """
    s = get_settings()
    profile = ctx.profile if ctx else None
    folder = MEDIA_DIR / artifact_id
    pages = cfg["pages"]
    n = len(pages)
    done_images = 0

    async def image_task(k: int, page: dict) -> str | None:
        nonlocal done_images
        raw = await _gen_image(image_prompt(cfg, page), model=s.models.image, quality=s.models.image_quality)
        url = None
        if raw:
            try:
                folder.mkdir(parents=True, exist_ok=True)
                _save_image(raw, folder / f"page-{k}.jpg")
                url = f"{MEDIA_URL}/{artifact_id}/page-{k}.jpg"
            except Exception as e:  # noqa: BLE001
                log.warning("插图落盘失败：%s", e)
        done_images += 1
        if ctx:
            if done_images < n:
                ctx.report("画插图", 1, f"{done_images} / {n}")
            elif with_audio:
                ctx.report("配音", 2, f"{n} 段")
        return url

    if ctx:
        ctx.report("画插图", 1, f"0 / {n}")
    img_tasks = [image_task(k, p) for k, p in enumerate(pages, start=1)]
    tts_tasks = [_gen_tts(p["text"], profile) for p in pages] if with_audio else []
    results = await asyncio.gather(*img_tasks, *tts_tasks)
    if ctx:
        ctx.report("装订", 3)
    images, audios = results[:n], results[n:]
    for k, p in enumerate(pages, start=1):
        url = images[k - 1]
        p["placeholder"] = not url
        p["image"] = url or placeholder_png(p.get("heading") or cfg["title"], k, n, profile) or None
        p["audio"] = audios[k - 1] if with_audio else None
    return cfg


# ---------------------------------------------------------------- 离线占位故事

def offline_story(args: dict, ctx: GenContext, n: int) -> dict:
    """没有模型时的占位绘本：文字取自工具参数与知识点摘要（都来自课程包 / 对话），不编内容。"""
    topic = ctx.topic
    title = (args.get("title") or (topic.title if topic else "") or "小绘本")[:12]
    # 各段之间补句号再切句：工具参数 topic 常常只是知识点名，直接拼会粘成"信息与数据数据是……"；与知识点名相同就不要了
    head = args.get("topic") if args.get("topic") not in (title, topic.title if topic else None) else ""
    source = "。".join(x for x in (head, topic.summary if topic else "", args.get("request")) if x)
    sents = [x.strip() for x in _SENT.split(source) if x.strip()] or [title]
    pages = [{"text": t, "scene": "", "heading": title if k == 0 else ""} for k, t in enumerate(sents[:n])]
    return {
        "title": title, "characters": "", "style": DEFAULT_STYLE, "pages": pages,
        "takeaway": topic.summary if topic else "",
    }


# ---------------------------------------------------------------- 产物

def build_brief(cfg: dict) -> str:
    """给小灯看的绘本说明：逐页正文 + 全书点题的一句话（纯文本，≤ BRIEF_LIMIT）。"""
    pages = cfg.get("pages") or []
    lines = [f"绘本《{cfg.get('title', '')}》，共 {len(pages)} 页："]
    for k, p in enumerate(pages, start=1):
        text = " ".join(str(p.get("text", "")).split())
        lines.append(f"第 {k} 页：{text}")
    if cfg.get("takeaway"):
        lines.append(f"读完点题：{cfg['takeaway']}")
    return truncate("\n".join(lines), BRIEF_LIMIT)


def render_html(cfg: dict, theme: str = "") -> str:
    public = {k: v for k, v in cfg.items() if k not in ("characters", "style")}
    public["pages"] = [{k: v for k, v in p.items() if k != "scene"} for p in cfg["pages"]]
    payload = json.dumps(public, ensure_ascii=False).replace("</", "<\\/")
    return (
        _TEMPLATE.read_text(encoding="utf-8")
        .replace("__CONFIG__", payload)
        .replace("__TITLE__", html.escape(cfg["title"]))
        .replace("__THEME__", theme or theme_css())
    )


class StorybookGenerator(Generator):
    name = "create_storybook"
    modality = "storybook"
    status_text = "正在画绘本（插图要一点时间）……"
    stages = ["写故事", "画插图", "配音", "装订"]
    description = (
        "生成一本带插图的小绘本（4～6 页，学段开了语音时每页带朗读），用一个有主角、有情节的小故事讲明白一个概念，"
        "显示在学生的工作区。适用于：年龄小的学生、抽象概念需要故事化、学生说'讲个故事 / 看绘本'。"
        "调用前先用一句话说要讲什么故事；调用后只说'左右翻页看'（有朗读就加'可以点读给我听'），不要复述故事。"
    )
    parameters = {
        "type": "object",
        "properties": {
            "topic": {"type": "string", "description": "这本绘本要讲明白的概念（1～2 句），可带适合的生活情境"},
            "request": {"type": "string", "description": "学生对故事的要求（主角、情境、页数等），没有就不填"},
            "topic_id": {"type": "string", "description": "知识点清单里对应的 id（用于记录学习记录）"},
            "title": {"type": "string", "description": "绘本标题，中文，8 字以内；不填由故事作者起"},
            "pages": {"type": "integer", "description": "页数，4～6，默认 5"},
        },
        "required": ["topic"],
    }

    async def run(self, args: dict, ctx: GenContext) -> Artifact:
        concept = str(args.get("topic") or args.get("lesson") or (ctx.topic.title if ctx.topic else "")).strip()
        args = {**args, "topic": concept}
        try:
            n = max(MIN_PAGES, min(MAX_PAGES, int(args.get("pages") or DEFAULT_PAGES)))
        except (TypeError, ValueError):
            n = DEFAULT_PAGES
        instructions = prompts.build(
            "generators/storybook",
            {"pack": ctx.pack, "profile": ctx.profile, "has_voice": "voice" in ctx.profile.modalities},
        )
        brief = f"请写一本绘本，共 {n} 页。\n"
        if args.get("title"):
            brief += f"标题：{args['title']}\n"
        brief += f"\n{topic_brief(ctx)}\n\n## 要讲明白的\n{concept}\n"
        if args.get("request"):
            brief += f"\n## 学生的要求\n{args['request']}\n"
        if ctx.references:
            brief += f"\n## 课程资料（知识以此为准）\n{ctx.references}\n"

        ctx.report("写故事", 0)
        offline = False
        try:
            cfg = parse_config(await _write_story(instructions, brief))
        except OfflineError:
            log.info("没有模型，出离线占位绘本")
            cfg, offline = offline_story(args, ctx, n), True
        if args.get("title") and cfg["title"] == "小绘本":
            cfg["title"] = str(args["title"])[:12]

        artifact_id = uuid.uuid4().hex[:12]
        with_audio = "voice" in ctx.profile.modalities and get_settings().speech.tts_engine != "browser"
        cfg = await produce_media(cfg, artifact_id, with_audio=with_audio and not offline, ctx=ctx)
        topic_id = args.get("topic_id") or (ctx.topic.id if ctx.topic else None)
        cfg["topicId"] = topic_id
        # 有服务端音频就播；学段开了语音但没音频 → 浏览器朗读；都没有 → 模板隐藏"读给我听"
        cfg["readAloud"] = "browser" if "voice" in ctx.profile.modalities else ""
        return Artifact(
            id=artifact_id,
            kind="html",
            title=cfg["title"],
            html=render_html(cfg, theme_css(ctx.profile)),
            meta={
                "generator": self.name,
                "modality": self.modality,
                "topic_id": topic_id,
                "pages": len(cfg["pages"]),
                "images": sum(1 for p in cfg["pages"] if not p.get("placeholder")),
                "audio": sum(1 for p in cfg["pages"] if p.get("audio")),
                "offline": offline,
                "brief": build_brief(cfg),
            },
        )
