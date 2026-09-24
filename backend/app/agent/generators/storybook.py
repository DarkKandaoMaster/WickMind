"""绘本生成器：模型写分页故事（JSON）→ 并行生图 + 并行配音 → 固定翻页模板。

图片与音频落在 data/media/<artifact-id>/，由 main.py 以 /api/media 静态挂载；HTML 里只放相对 URL，
srcdoc iframe 会按父页面（localhost:3000）解析，再由 Next rewrites 代理到后端。
"""

from __future__ import annotations

import asyncio
import base64
import html
import io
import json
import logging
import re
import uuid

from ...config import DATA_DIR, TEMPLATES_DIR, get_settings
from .. import llm, prompts
from .base import BRIEF_LIMIT, Artifact, GenContext, Generator, theme_css, topic_brief, truncate

log = logging.getLogger("wickmind.storybook")

_TEMPLATE = TEMPLATES_DIR / "generators" / "storybook.html"
_BR = re.compile(r"\s*</?br\s*/?>\s*", re.I)
# 只删常见的行内/块标签；泛匹配 <字母...> 会把 "a<b，所以 b>a" 这类比较式吞掉；标签名后只允许“空白+属性”或直接 >，否则 <b，所以 b> 也会命中
_TAG = re.compile(r"</?(?:b|i|u|em|strong|span|p|div|font|small|mark)(?:\s[^<>\n]*)?/?>", re.I)
_FENCE = re.compile(r"^\s*```(?:json)?\s*\n(.*?)\n```\s*$", re.S)
MEDIA_DIR = DATA_DIR / "media"
MEDIA_URL = "/api/media"


def _plain(text: str) -> str:
    """模板用 textContent + pre-wrap 显示、配音也读它：模型偶尔写 <br> 换行，换成真换行并去掉其它标签。"""
    return html.unescape(_TAG.sub("", _BR.sub("\n", text))).strip()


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
        p.setdefault("scene", "")
        p["text"] = _plain(p["text"])
    if isinstance(cfg.get("takeaway"), str):
        cfg["takeaway"] = _plain(cfg["takeaway"])
    cfg["pages"] = pages
    cfg.setdefault("title", "小绘本")
    cfg.setdefault("characters", "")
    cfg.setdefault("style", "soft watercolor children's book illustration, warm pastel colors, no text")
    cfg.setdefault("takeaway", "")
    return cfg


def image_prompt(cfg: dict, page: dict) -> str:
    return (
        f"{cfg['style']}. Characters: {cfg['characters']}. Scene: {page['scene']}. "
        "Children's picture book page, friendly, safe for young kids, no text, no letters, no numbers, no watermark."
    )


async def _gen_image(prompt: str, out_path, *, model: str, quality: str) -> bool:
    client = llm.get_client()
    try:
        resp = await client.images.generate(model=model, prompt=prompt, size="1024x1024", quality=quality, n=1)
        b64 = resp.data[0].b64_json
        raw = base64.b64decode(b64)
    except Exception as e:  # noqa: BLE001
        log.warning("生图失败：%s", e)
        return False
    try:
        from PIL import Image

        im = Image.open(io.BytesIO(raw)).convert("RGB")
        im.thumbnail((768, 768))
        im.save(out_path, "JPEG", quality=85, optimize=True)
    except Exception as e:  # noqa: BLE001 —— PIL 不可用就存原图
        log.warning("压缩失败，存原图：%s", e)
        out_path.write_bytes(raw)
    return True


async def _gen_tts(text: str, out_path, *, model: str) -> bool:
    client = llm.get_client()
    try:
        resp = await client.audio.speech.create(
            model=model,
            voice="nova",
            input=text,
            instructions="用温柔、慢一点的讲故事语气给小朋友朗读，普通话。",
            response_format="mp3",
        )
        out_path.write_bytes(resp.content)
        return True
    except Exception as e:  # noqa: BLE001
        log.warning("配音失败：%s", e)
        return False


async def produce_media(cfg: dict, artifact_id: str, *, with_audio: bool = True, ctx: GenContext | None = None) -> dict:
    """为每页生图（和配音），把 URL 写回 cfg['pages'][i]['image'/'audio']。

    图与音频并行；每完成一张图就通过 ctx.report 汇报"画插图 k / n"，图全部完成后进入"配音"阶段。
    """
    s = get_settings()
    folder = MEDIA_DIR / artifact_id
    folder.mkdir(parents=True, exist_ok=True)
    n = len(cfg["pages"])
    done_images = 0

    async def image_task(prompt: str, out_path) -> bool:
        nonlocal done_images
        ok = await _gen_image(prompt, out_path, model=s.models.image, quality=s.models.image_quality)
        done_images += 1
        if ctx:
            if done_images < n:
                ctx.report("画插图", 1, f"{done_images} / {n}")
            elif with_audio:
                ctx.report("配音", 2, f"{n} 段")
        return ok

    tasks = []
    for i, p in enumerate(cfg["pages"], start=1):
        tasks.append(image_task(image_prompt(cfg, p), folder / f"page-{i}.jpg"))
        if with_audio:
            tasks.append(_gen_tts(p["text"], folder / f"page-{i}.mp3", model=s.models.tts))
    if ctx:
        ctx.report("画插图", 1, f"0 / {n}")
    results = await asyncio.gather(*tasks)
    if ctx:
        ctx.report("装订", 3)
    step = 2 if with_audio else 1
    for i, p in enumerate(cfg["pages"], start=1):
        ok_img = results[(i - 1) * step]
        p["image"] = f"{MEDIA_URL}/{artifact_id}/page-{i}.jpg" if ok_img else None
        if with_audio:
            p["audio"] = f"{MEDIA_URL}/{artifact_id}/page-{i}.mp3" if results[(i - 1) * step + 1] else None
    return cfg


def build_brief(cfg: dict) -> str:
    """给小灯看的绘本说明：逐页正文（页内 takeaway 如有也带上）+ 全书点题的一句话。"""
    pages = cfg.get("pages") or []
    lines = [f"绘本《{cfg.get('title', '')}》，共 {len(pages)} 页："]
    for k, p in enumerate(pages, start=1):
        text = " ".join(str(p.get("text", "")).split())
        lines.append(f"第 {k} 页：{text}")
        if p.get("takeaway"):
            lines.append(f"（这一页想让学生明白：{p['takeaway']}）")
    if cfg.get("takeaway"):
        lines.append(f"读完点题：{cfg['takeaway']}")
    return truncate("\n".join(lines), BRIEF_LIMIT)


def render_html(cfg: dict, theme: str = "") -> str:
    public = {k: v for k, v in cfg.items() if k not in ("characters", "style")}
    payload = json.dumps(public, ensure_ascii=False).replace("</", "<\\/")
    return _TEMPLATE.read_text(encoding="utf-8").replace("__CONFIG__", payload).replace("__TITLE__", cfg["title"]).replace("__THEME__", theme or theme_css())


class StorybookGenerator(Generator):
    name = "create_storybook"
    modality = "storybook"
    status_text = "正在画绘本（配图和朗读要一点时间）……"
    stages = ["写故事", "画插图", "配音", "装订"]
    description = (
        "生成一本带插图和朗读的小绘本（4～6 页），用故事讲一个概念，显示在学生右侧的工作区。"
        "适用于：年龄小的学生、抽象概念需要故事化、学生说'讲个故事'。"
        "调用前先用一句话说要讲什么故事；调用后只说'翻页看、可以点读给我听'，不要复述故事。"
    )
    parameters = {
        "type": "object",
        "properties": {
            "topic_id": {"type": "string", "description": "知识点清单里对应的 id"},
            "title": {"type": "string", "description": "绘本标题，中文，8 字以内"},
            "lesson": {"type": "string", "description": "这本绘本要讲明白的概念（1～2 句），以及适合的生活情境"},
            "pages": {"type": "integer", "description": "页数，4～6，默认 5"},
        },
        "required": ["title", "lesson"],
    }

    async def run(self, args: dict, ctx: GenContext) -> Artifact:
        s = get_settings()
        instructions = prompts.build("generators/storybook", {"pack": ctx.pack, "profile": ctx.profile})
        n = max(4, min(6, int(args.get("pages") or 5)))
        brief = f"请写绘本「{args['title']}」，共 {n} 页。\n\n{topic_brief(ctx)}\n\n## 要讲明白的\n{args['lesson']}\n"
        if ctx.references:
            brief += f"\n## 课程资料（知识以此为准）\n{ctx.references}\n"
        ctx.report("写故事", 0)
        raw = await llm.generate_text(
            model=s.models.generator,
            instructions=instructions,
            input=brief,
            reasoning_effort=s.models.generator_reasoning_effort,
            max_output_tokens=3000,
        )
        cfg = parse_config(raw)
        artifact_id = uuid.uuid4().hex[:12]
        cfg = await produce_media(cfg, artifact_id, with_audio="voice" in ctx.profile.modalities, ctx=ctx)
        topic_id = args.get("topic_id") or (ctx.topic.id if ctx.topic else None)
        cfg["topicId"] = topic_id
        return Artifact(
            id=artifact_id,
            kind="html",
            title=cfg["title"],
            html=render_html(cfg, theme_css(ctx.profile)),
            meta={
                "generator": self.name,
                "topic_id": topic_id,
                "pages": len(cfg["pages"]),
                "images": sum(1 for p in cfg["pages"] if p.get("image")),
                "brief": build_brief(cfg),
            },
        )
