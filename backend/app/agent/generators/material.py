"""教学资料生成器：模型写内容结构（JSON）→ python-pptx / python-docx 排版 → 文件放 data/media，产物为大纲 + 下载链接。"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import uuid

from ...config import DATA_DIR, get_settings
from .. import llm, prompts
from .base import BRIEF_LIMIT, Artifact, GenContext, Generator, topic_brief, truncate

log = logging.getLogger("wickmind.material")

_FENCE = re.compile(r"^\s*```(?:json)?\s*\n(.*?)\n```\s*$", re.S)
MEDIA_DIR = DATA_DIR / "media"
MEDIA_URL = "/api/media"
FORMATS = {"pptx": "PPT 课件", "docx": "Word 讲义"}


def parse_config(raw: str) -> dict:
    text = raw.strip()
    m = _FENCE.match(text)
    if m:
        text = m.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < 0:
        raise ValueError("生成器没有返回 JSON")
    cfg = json.loads(text[start : end + 1])
    sections = []
    for sec in cfg.get("sections") or []:
        if not isinstance(sec, dict) or not sec.get("heading"):
            continue
        sec["bullets"] = [str(b) for b in (sec.get("bullets") or []) if b]
        for k in ("body", "example", "notes"):
            sec[k] = str(sec.get(k) or "")
        sections.append(sec)
    if not sections:
        raise ValueError("资料没有内容")
    cfg["sections"] = sections
    cfg.setdefault("title", "教学资料")
    cfg.setdefault("subtitle", "")
    return cfg


def build_brief(data: dict, title: str = "") -> str:
    """给小灯看的资料说明：格式 + 大纲（每节标题与要点）。data = 产物的 data（或 parse_config 的结果）。"""
    sections = data.get("sections") or []
    head = f"{data.get('format_name') or '教学资料'}《{title or data.get('title', '')}》"
    if data.get("subtitle"):
        head += f"（{data['subtitle']}）"
    lines = [head + f"，共 {len(sections)} 节，大纲："]
    for k, sec in enumerate(sections, start=1):
        bullets = "；".join(str(b) for b in sec.get("bullets") or [] if b)
        lines.append(f"{k}. {sec.get('heading', '')}" + (f"：{bullets}" if bullets else ""))
    return truncate("\n".join(lines), BRIEF_LIMIT)


def _safe_name(title: str) -> str:
    return re.sub(r'[\\/:*?"<>|\s：？！，、（）《》]+', "-", title).strip("-") or "material"


def build_pptx(cfg: dict, out_path) -> None:
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.util import Pt

    prs = Presentation()
    prs.slide_width, prs.slide_height = 12192000, 6858000  # 16:9
    accent = RGBColor(0x4F, 0x46, 0xE5)

    cover = prs.slides.add_slide(prs.slide_layouts[0])
    cover.shapes.title.text = cfg["title"]
    cover.shapes.title.text_frame.paragraphs[0].runs[0].font.color.rgb = accent
    if cfg.get("subtitle"):
        cover.placeholders[1].text = cfg["subtitle"]

    for sec in cfg["sections"]:
        slide = prs.slides.add_slide(prs.slide_layouts[1])
        slide.shapes.title.text = sec["heading"]
        slide.shapes.title.text_frame.paragraphs[0].runs[0].font.color.rgb = accent
        body = slide.placeholders[1].text_frame
        body.clear()
        first = True
        for b in sec["bullets"]:
            p = body.paragraphs[0] if first else body.add_paragraph()
            first = False
            p.text = b
            p.font.size = Pt(24)
        if sec.get("example"):
            p = body.paragraphs[0] if first else body.add_paragraph()
            first = False
            p.text = "例：" + sec["example"]
            p.font.size = Pt(20)
            p.font.italic = True
        notes = "\n\n".join(x for x in (sec.get("body"), sec.get("notes") and "教学提示：" + sec["notes"]) if x)
        if notes:
            slide.notes_slide.notes_text_frame.text = notes
    prs.save(str(out_path))


def build_docx(cfg: dict, out_path) -> None:
    from docx import Document
    from docx.shared import Pt

    doc = Document()
    doc.styles["Normal"].font.size = Pt(12)
    doc.add_heading(cfg["title"], level=0)
    if cfg.get("subtitle"):
        doc.add_paragraph(cfg["subtitle"]).italic = True
    for sec in cfg["sections"]:
        doc.add_heading(sec["heading"], level=1)
        if sec.get("body"):
            doc.add_paragraph(sec["body"])
        for b in sec["bullets"]:
            doc.add_paragraph(b, style="List Bullet")
        if sec.get("example"):
            p = doc.add_paragraph()
            p.add_run("例：").bold = True
            p.add_run(sec["example"])
        if sec.get("notes"):
            p = doc.add_paragraph()
            p.add_run("教学提示：").bold = True
            p.add_run(sec["notes"])
    doc.save(str(out_path))


def build_file(cfg: dict, fmt: str, artifact_id: str) -> tuple[str, str]:
    """返回 (url, filename)。"""
    folder = MEDIA_DIR / artifact_id
    folder.mkdir(parents=True, exist_ok=True)
    filename = f"{_safe_name(cfg['title'])}.{fmt}"
    path = folder / filename
    (build_pptx if fmt == "pptx" else build_docx)(cfg, path)
    return f"{MEDIA_URL}/{artifact_id}/{filename}", filename


class MaterialGenerator(Generator):
    name = "create_material"
    modality = "material"
    status_text = "正在整理教学资料……"
    description = (
        "生成一份可下载的教学资料：PPT 课件（pptx）或 Word 讲义（docx），并在工作区显示大纲预览与下载按钮。"
        "适用于：学生/老师要课件、讲义、复习提纲、把学过的内容整理成资料。"
        "调用前先用一句话说要整理什么；调用后只说'右侧可以预览大纲、点下载'，不要把内容念一遍。"
    )
    parameters = {
        "type": "object",
        "properties": {
            "topic_id": {"type": "string", "description": "知识点清单里对应的 id"},
            "title": {"type": "string", "description": "资料标题，中文，15 字以内"},
            "format": {"type": "string", "enum": ["pptx", "docx"], "description": "pptx = PPT 课件，docx = Word 讲义"},
            "scope": {"type": "string", "description": "要覆盖的内容范围与侧重（1～3 句）"},
            "sections": {"type": "integer", "description": "小节/页数，5～12，默认 8"},
        },
        "required": ["title", "format", "scope"],
    }

    async def run(self, args: dict, ctx: GenContext) -> Artifact:
        s = get_settings()
        fmt = args.get("format") if args.get("format") in FORMATS else "pptx"
        n = max(5, min(12, int(args.get("sections") or 8)))
        instructions = prompts.build(
            "generators/material", {"pack": ctx.pack, "profile": ctx.profile, "format_name": FORMATS[fmt]}
        )
        brief = f"请写「{args['title']}」的内容，共 {n} 个小节。\n\n{topic_brief(ctx)}\n\n## 范围与侧重\n{args['scope']}\n"
        if ctx.references:
            brief += f"\n## 课程资料（内容依据）\n{ctx.references}\n"
        raw = await llm.generate_text(
            model=s.models.generator,
            instructions=instructions,
            input=brief,
            reasoning_effort=s.models.generator_reasoning_effort,
            max_output_tokens=5000,
        )
        cfg = parse_config(raw)
        artifact_id = uuid.uuid4().hex[:12]
        url, filename = await asyncio.to_thread(build_file, cfg, fmt, artifact_id)
        topic_id = args.get("topic_id") or (ctx.topic.id if ctx.topic else None)
        data = {
            "format": fmt,
            "format_name": FORMATS[fmt],
            "url": url,
            "filename": filename,
            "subtitle": cfg.get("subtitle", ""),
            "pages": len(cfg["sections"]) + (1 if fmt == "pptx" else 0),
            "size_bytes": (MEDIA_DIR / artifact_id / filename).stat().st_size,
            "sections": [{"heading": x["heading"], "bullets": x["bullets"], "notes": x.get("notes", "")} for x in cfg["sections"]],
        }
        return Artifact(
            id=artifact_id,
            kind="material",
            title=cfg["title"],
            data=data,
            meta={
                "generator": self.name, "topic_id": topic_id, "format": fmt, "sections": len(cfg["sections"]),
                "brief": build_brief(data, cfg["title"]),
            },
        )
