"""讲义 / 习题 / 课件生成器（profile.modalities 开了 material 的学段都能用，见 generators.generators_for(profile)）。

三种输出（工具参数 kind）：
- handout   Word 讲义：教学目标 → 知识要点 → 例题（带解答）→ 易错点 → 要点回顾 → 课后练习建议，每节标教材出处；
- exercises Word 习题集：先从课程包题库（quiz_bank/<topic>.yaml）抽题，不够再让模型补；
            文件分"第一部分 题目"与"第二部分 答案与解析"两部分（答案、解析、评分要点、出处）；
- slides    PPT 课件提纲：每页标题 + 要点，讲者备注里放展开的讲稿。
模型只写内容结构（JSON），python-docx / python-pptx 排版，文件放 data/media/<artifact-id>/，产物为大纲预览 + 下载链接。
老参数 {title, format: pptx|docx, scope, sections} 仍然认：format=pptx → slides，否则 handout。
"""

from __future__ import annotations

import asyncio
import json
import logging
import random
import re
import uuid

from ...config import DATA_DIR, get_settings
from .. import llm, prompts, quizbank
from .base import BRIEF_LIMIT, Artifact, GenContext, Generator, truncate

log = logging.getLogger("wickmind.material")

_FENCE = re.compile(r"^\s*```(?:json)?\s*\n(.*?)\n```\s*$", re.S)
MEDIA_DIR = DATA_DIR / "media"
MEDIA_URL = "/api/media"
FORMATS = {"pptx": "PPT 课件", "docx": "Word 讲义"}
# kind → (文件格式, 显示名)
KINDS: dict[str, tuple[str, str]] = {
    "handout": ("docx", "Word 讲义"),
    "exercises": ("docx", "Word 习题集"),
    "slides": ("pptx", "PPT 课件"),
}
DOC_LIMIT = 6000         # 本节讲义稿（packs/<id>/docs/<topic>.md）进模型输入的上限
DEFAULT_SECTIONS = 8
DEFAULT_EXERCISES = 10
MAX_EXERCISES = 30

DIFF_CN = {1: "基础", 2: "中等", 3: "提高"}
TYPE_CN = {"choice": "选择题", "truefalse": "判断题", "match": "连线题", "order": "排序题", "fill": "填空题",
           "tree_order": "遍历序列", "steps": "手工模拟"}
TAG_CN = {"concept": "概念题", "trace": "代码追踪", "simulate": "手工模拟", "complexity": "复杂度分析"}
ORDER_CN = {"pre": "先序", "in": "中序", "post": "后序", "level": "层次"}


# ---------------------------------------------------------------- 解析模型输出
def _load_json(raw: str) -> dict:
    text = raw.strip()
    m = _FENCE.match(text)
    if m:
        text = m.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < 0:
        raise ValueError("生成器没有返回 JSON")
    return json.loads(text[start : end + 1])


def parse_config(raw: str) -> dict:
    """讲义 / 课件：{title, subtitle, sections: [{heading, ref?, bullets, body?, example?, answer?, notes?}]}。"""
    cfg = _load_json(raw)
    sections = []
    for sec in cfg.get("sections") or []:
        if not isinstance(sec, dict) or not sec.get("heading"):
            continue
        sec["bullets"] = [str(b) for b in (sec.get("bullets") or []) if b]
        for k in ("body", "example", "answer", "notes", "ref"):
            sec[k] = str(sec.get(k) or "")
        sections.append(sec)
    if not sections:
        raise ValueError("资料没有内容")
    cfg["sections"] = sections
    cfg["title"] = str(cfg.get("title") or "教学资料")
    cfg["subtitle"] = str(cfg.get("subtitle") or "")
    return cfg


def _clamp_diff(v) -> int:
    try:
        return max(1, min(3, int(v)))
    except (TypeError, ValueError):
        return 2


def parse_exercises(raw: str) -> dict:
    """模型补的习题：{title?, subtitle?, items: [{type, difficulty, question, options?, code?, answer, explanation?, scoring?, ref?}]}。
    题干或答案为空的题丢掉。"""
    cfg = _load_json(raw)
    items = []
    for it in cfg.get("items") or []:
        if not isinstance(it, dict):
            continue
        q, a = str(it.get("question") or "").strip(), str(it.get("answer") or "").strip()
        if not q or not a:
            continue
        opts = [str(o).strip() for o in (it.get("options") or []) if str(o).strip()] if isinstance(it.get("options"), list) else []
        items.append({
            "origin": "model",
            "type_label": str(it.get("type") or "综合题").strip()[:10] or "综合题",
            "difficulty": _clamp_diff(it.get("difficulty")),
            "question": q,
            "lines": [f"{chr(65 + i)}. {o}" for i, o in enumerate(opts[:6])],
            "code": str(it.get("code") or "").rstrip(),
            "answer": a,
            "explanation": str(it.get("explanation") or "").strip(),
            "scoring": str(it.get("scoring") or "").strip(),
            "ref": (f"教材 {it['ref']}" if it.get("ref") and not str(it["ref"]).startswith("教材") else str(it.get("ref") or "")).strip(),
            "source": "小灯补充",
        })
    return {"title": str(cfg.get("title") or ""), "subtitle": str(cfg.get("subtitle") or ""), "items": items}


# ---------------------------------------------------------------- 题库题 → 纸面题
def _tree_line(tree: str) -> str:
    return f"二叉树（扩展先序序列，# 表示空树）：{tree}"


def bank_to_exercise(item: dict) -> dict:
    """题库题（已 quizbank.resolve）→ 习题集里的一道题：题干、附加行、代码、答案、解析、出处。"""
    t = item.get("type")
    lines: list[str] = []
    question = str(item.get("question") or item.get("prompt") or "")
    if t == "choice":
        lines = [f"{chr(65 + i)}. {o}" for i, o in enumerate(item.get("options") or [])]
    elif t == "truefalse":
        question = f"判断对错：{item.get('statement', '')}"
    elif t == "match":
        pairs = item.get("pairs") or []
        lines = ["左列：" + "；".join(str(a) for a, _ in pairs), "右列：" + "；".join(sorted(str(b) for _, b in pairs))]
        question = question or "把左右两列正确配对。"
    elif t == "order":
        steps = sorted(str(s) for s in item.get("steps") or [])
        lines = [f"（{k}）{s}" for k, s in enumerate(steps, start=1)]
        question = question or "把下列步骤排成正确的顺序。"
    elif t == "tree_order":
        question = f"写出下面二叉树的{ORDER_CN.get(item.get('order'), '')}遍历序列。"
    elif t == "steps":
        lines = [f"{r.get('label', '')}：________" for r in item.get("rows") or []]
    if item.get("tree"):
        lines.insert(0, _tree_line(item["tree"]))
    if item.get("array"):
        lines.insert(0, "数据：" + "，".join(str(x) for x in item["array"]))
    code = item.get("code") or {}
    tags = [TAG_CN[x] for x in item.get("tags") or [] if x in TAG_CN]
    src = str(item.get("source") or "题库")
    ref = f"教材第 {item['book_page']} 页" if item.get("book_page") else ""
    return {
        "origin": "bank",
        "id": item.get("id"),
        "type_label": tags[0] if tags else TYPE_CN.get(t, "练习"),
        "difficulty": _clamp_diff(item.get("difficulty", 2)),
        "question": question,
        "lines": lines,
        "code": str(code.get("text") or "").rstrip() if isinstance(code, dict) else "",
        "answer": quizbank.answer_text(item),
        "explanation": str(item.get("explanation") or ""),
        "scoring": "",
        "ref": ref,
        "source": f"题库 · {src}",
    }


def bank_exercises(pack_dir, topic_id: str | None, n: int, rng: random.Random | None = None) -> list[dict]:
    """从课程包题库抽至多 n 道（概念 / 追踪 / 模拟 / 复杂度轮流混搭，按难度从易到难），转成纸面题。"""
    if not topic_id or n <= 0:
        return []
    try:
        bank = quizbank.load_bank(pack_dir, topic_id)
    except quizbank.BankError as e:
        log.warning("题库 %s 不合法，习题集只用模型出题：%s", topic_id, e)
        return []
    out = []
    for it in quizbank.pick(bank, n, difficulty_spread=True, rng=rng):
        try:
            out.append(bank_to_exercise(quizbank.resolve(it)))
        except Exception:  # noqa: BLE001 —— 坏题跳过
            log.warning("题库题 %s 无法转换，跳过", it.get("id"), exc_info=True)
    return out


# ---------------------------------------------------------------- 产物说明
def build_brief(data: dict, title: str = "") -> str:
    """给小灯看的资料说明：格式 + 大纲（每节标题与要点）。data = 产物的 data（或 parse_config 的结果）。"""
    sections = data.get("sections") or []
    head = f"{data.get('format_name') or '教学资料'}《{title or data.get('title', '')}》"
    if data.get("subtitle"):
        head += f"（{data['subtitle']}）"
    if data.get("filename"):
        head += f"，文件 {data['filename']}"
    lines = [head + f"，共 {len(sections)} 节，大纲："]
    for k, sec in enumerate(sections, start=1):
        bullets = "；".join(str(b) for b in sec.get("bullets") or [] if b)
        lines.append(f"{k}. {sec.get('heading', '')}" + (f"：{bullets}" if bullets else ""))
    return truncate("\n".join(lines), BRIEF_LIMIT)


def _safe_name(title: str) -> str:
    return re.sub(r'[\\/:*?"<>|\s：？！，、（）《》]+', "-", title).strip("-") or "material"


# ---------------------------------------------------------------- 排版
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
        if sec.get("ref"):
            p = body.paragraphs[0] if first else body.add_paragraph()
            first = False
            p.text = sec["ref"]
            p.font.size = Pt(14)
            p.font.color.rgb = RGBColor(0x80, 0x80, 0x80)
        notes = "\n\n".join(
            x for x in (
                sec.get("body"),
                sec.get("answer") and "解答：" + sec["answer"],
                sec.get("notes") and "学习提示：" + sec["notes"],
            ) if x
        )
        if notes:
            slide.notes_slide.notes_text_frame.text = notes
    prs.save(str(out_path))


def _code_paragraph(doc, text: str):
    from docx.shared import Pt

    p = doc.add_paragraph()
    lines = text.split("\n")
    for i, line in enumerate(lines):
        run = p.add_run(line)
        run.font.name = "Consolas"
        run.font.size = Pt(10)
        if i < len(lines) - 1:
            run.add_break()
    return p


def _gray(run) -> None:
    from docx.shared import Pt, RGBColor

    run.font.size = Pt(10)
    run.font.color.rgb = RGBColor(0x80, 0x80, 0x80)


def build_docx(cfg: dict, out_path) -> None:
    """讲义：每节 标题 → 教材出处 → 展开说明 → 要点 → 例题 / 解答 → 学习提示。"""
    from docx import Document
    from docx.shared import Pt

    doc = Document()
    doc.styles["Normal"].font.size = Pt(12)
    doc.add_heading(cfg["title"], level=0)
    if cfg.get("subtitle"):
        doc.add_paragraph().add_run(cfg["subtitle"]).italic = True
    for sec in cfg["sections"]:
        doc.add_heading(sec["heading"], level=1)
        if sec.get("ref"):
            _gray(doc.add_paragraph().add_run(sec["ref"]))
        if sec.get("body"):
            doc.add_paragraph(sec["body"])
        for b in sec["bullets"]:
            doc.add_paragraph(b, style="List Bullet")
        if sec.get("example"):
            p = doc.add_paragraph()
            p.add_run("例题：").bold = True
            p.add_run(sec["example"])
        if sec.get("answer"):
            p = doc.add_paragraph()
            p.add_run("解答：").bold = True
            p.add_run(sec["answer"])
        if sec.get("notes"):
            p = doc.add_paragraph()
            p.add_run("学习提示：").bold = True
            p.add_run(sec["notes"])
    doc.save(str(out_path))


def _exercise_stats(items: list[dict]) -> str:
    diff = {k: sum(1 for x in items if x["difficulty"] == k) for k in (1, 2, 3)}
    n_bank = sum(1 for x in items if x["origin"] == "bank")
    s = f"共 {len(items)} 题：" + " / ".join(f"{DIFF_CN[k]} {v}" for k, v in diff.items() if v)
    return s + f"；其中题库 {n_bank} 道，小灯补充 {len(items) - n_bank} 道。"


def build_exercises_docx(cfg: dict, out_path) -> None:
    """习题集：第一部分 题目（不带答案，可直接发给学生）→ 分页 → 第二部分 答案与解析。"""
    from docx import Document
    from docx.shared import Pt

    items = cfg["items"]
    doc = Document()
    doc.styles["Normal"].font.size = Pt(12)
    doc.add_heading(cfg["title"], level=0)
    if cfg.get("subtitle"):
        doc.add_paragraph().add_run(cfg["subtitle"]).italic = True
    _gray(doc.add_paragraph().add_run(_exercise_stats(items)))

    doc.add_heading("第一部分 题目", level=1)
    for k, it in enumerate(items, start=1):
        p = doc.add_paragraph()
        p.add_run(f"{k}. ").bold = True
        _gray(p.add_run(f"（{DIFF_CN[it['difficulty']]} · {it['type_label']}）"))
        p.add_run(it["question"])
        for line in it["lines"]:
            doc.add_paragraph("    " + line)
        if it.get("code"):
            _code_paragraph(doc, it["code"])

    doc.add_page_break()
    doc.add_heading("第二部分 答案与解析", level=1)
    for k, it in enumerate(items, start=1):
        p = doc.add_paragraph()
        p.add_run(f"{k}. 答案：").bold = True
        if "\n" in it["answer"]:
            _code_paragraph(doc, it["answer"])
        else:
            p.add_run(it["answer"])
        for label, key in (("解析", "explanation"), ("评分要点", "scoring")):
            if it.get(key):
                q = doc.add_paragraph()
                q.add_run(f"{label}：").bold = True
                q.add_run(it[key])
        src = "；".join(x for x in (it.get("ref"), it.get("source")) if x)
        if src:
            _gray(doc.add_paragraph().add_run(f"出处：{src}"))
    doc.save(str(out_path))


def build_file(cfg: dict, fmt: str, artifact_id: str, kind: str = "") -> tuple[str, str]:
    """返回 (url, filename)。kind=exercises 走习题集排版，其余按 fmt。"""
    folder = MEDIA_DIR / artifact_id
    folder.mkdir(parents=True, exist_ok=True)
    filename = f"{_safe_name(cfg['title'])}.{fmt}"
    path = folder / filename
    if kind == "exercises":
        build_exercises_docx(cfg, path)
    else:
        (build_pptx if fmt == "pptx" else build_docx)(cfg, path)
    return f"{MEDIA_URL}/{artifact_id}/{filename}", filename


def exercise_sections(items: list[dict]) -> list[dict]:
    """习题集的纸面预览 / brief：两节（题目、答案），每题一行。"""
    def short(s: str, n: int = 60) -> str:
        s = " ".join(s.split())
        return s if len(s) <= n else s[: n - 1] + "…"

    return [
        {"heading": f"第一部分 题目（{len(items)} 道）", "notes": "",
         "bullets": [f"{k}.（{DIFF_CN[x['difficulty']]} · {x['type_label']}）{short(x['question'])}" for k, x in enumerate(items, 1)]},
        {"heading": "第二部分 答案与解析", "notes": "",
         "bullets": [f"{k}. {short(x['answer'], 80)}" for k, x in enumerate(items, 1)]},
    ]


# ---------------------------------------------------------------- 生成器
def resolve_kind(args: dict) -> str:
    k = args.get("kind")
    if k in KINDS:
        return k
    return "slides" if args.get("format") == "pptx" else "handout"


class MaterialGenerator(Generator):
    name = "create_material"
    modality = "material"
    status_text = "正在整理讲义 / 习题……"
    description = (
        "按学生所在学段生成一份可下载的学习资料，在工作区显示大纲预览与下载按钮。kind：handout = Word 讲义"
        "（知识要点 / 例题与解答 / 复习提纲，标教材出处）；exercises = Word 习题集（题库抽题 + 补题，"
        "题目与答案解析分两部分）；slides = PPT 课件。学生要讲义、学习单、习题、试卷、课件、PPT、Word 文档时调用。"
        "调用前用一句话说要整理什么；调用后只说工作区里可以预览、点下载，不要把内容念一遍。"
    )
    parameters = {
        "type": "object",
        "properties": {
            "topic_id": {"type": "string", "description": "知识点清单里对应的 id"},
            "kind": {"type": "string", "enum": list(KINDS), "description": "handout 讲义 / exercises 习题集 / slides 课件提纲"},
            "count": {"type": "integer", "description": "习题集的题数（默认 10，最多 30）；讲义 / 课件的小节数或页数（5～12，默认 8）"},
            "focus": {"type": "string", "description": "可选：侧重点、题型或难度要求，如“只要手工模拟和算法设计题”“偏基础”"},
            "title": {"type": "string", "description": "可选：资料标题，中文，20 字以内"},
        },
        "required": ["topic_id", "kind"],
    }

    async def run(self, args: dict, ctx: GenContext) -> Artifact:
        kind = resolve_kind(args)
        fmt, format_name = KINDS[kind]
        topic_id = args.get("topic_id") or (ctx.topic.id if ctx.topic else None)
        topic = ctx.pack.topic(topic_id) if topic_id else None
        topic = topic or ctx.topic
        if topic is not None:
            topic_id = topic.id
        if kind == "exercises":
            cfg = await self._exercises(args, ctx, topic, format_name)
        else:
            cfg = await self._outline(args, ctx, topic, kind, format_name)

        artifact_id = uuid.uuid4().hex[:12]
        url, filename = await asyncio.to_thread(build_file, cfg, fmt, artifact_id, kind)
        if kind == "exercises":
            sections = exercise_sections(cfg["items"])
            pages = None
        else:
            sections = [{"heading": x["heading"], "bullets": x["bullets"], "notes": x.get("notes", "")} for x in cfg["sections"]]
            pages = len(cfg["sections"]) + (1 if fmt == "pptx" else 0)
        data = {
            "kind": kind,
            "format": fmt,
            "format_name": format_name,
            "url": url,
            "filename": filename,
            "subtitle": cfg.get("subtitle", ""),
            "pages": pages,
            "size_bytes": (MEDIA_DIR / artifact_id / filename).stat().st_size,
            "sections": sections,
        }
        meta = {
            "generator": self.name, "topic_id": topic_id, "format": fmt, "kind": kind, "sections": len(sections),
        }
        if kind == "exercises":
            items = cfg["items"]
            data["subtitle"] = data["subtitle"] or _exercise_stats(items)
            meta.update(count=len(items), bank_count=sum(1 for x in items if x["origin"] == "bank"))
        meta["brief"] = build_brief(data, cfg["title"])
        return Artifact(id=artifact_id, kind="material", title=cfg["title"], data=data, meta=meta)

    # ------------------------------------------------------------ 输入
    def _topic_block(self, ctx: GenContext, topic) -> str:
        if topic is None:
            return ""
        ref = ctx.pack.topic_ref(ctx.profile.id, topic.id) or {}
        num = ref.get("number") or topic.number
        lines = [f"## 本节\n{num} {topic.title}".strip()]
        if topic.summary:
            lines.append(f"要点：{topic.summary}")
        if ref.get("chapter_title"):
            lines.append(f"所在章：{ref['chapter_title']}")
        book = topic.book
        if book is not None:
            parts = []
            if book.sections:
                parts.append("小节 " + "、".join(book.sections))
            if book.pages:
                parts.append(f"第 {book.pages[0]}～{book.pages[-1]} 页" if len(book.pages) > 1 else f"第 {book.pages[0]} 页")
            if book.algorithms:
                parts.append("算法 " + "、".join(book.algorithms))
            if parts:
                lines.append("教材位置：" + "，".join(parts))
        return "\n".join(lines)

    def _sources(self, ctx: GenContext, topic) -> str:
        out = ""
        if topic is not None:
            p = ctx.pack.dir / "docs" / f"{topic.id}.md"
            if p.is_file():
                out += f"\n\n## 本节讲义稿（课程包，内容依据）\n{truncate(p.read_text(encoding='utf-8'), DOC_LIMIT)}"
        if ctx.references:
            out += f"\n\n## 检索到的教材 / 课件片段（页码以这里为准）\n{ctx.references}"
        return out

    def _focus(self, args: dict) -> str:
        focus = str(args.get("focus") or args.get("scope") or "").strip()
        return f"\n\n## 学生的要求\n{focus}" if focus else ""

    async def _call(self, instructions: str, brief: str) -> str:
        s = get_settings()
        return await llm.generate_text(
            model=s.models.generator,
            instructions=instructions,
            input=brief,
            reasoning_effort=s.models.generator_reasoning_effort,
            max_output_tokens=8000,
        )

    def _instructions(self, ctx: GenContext, kind: str, format_name: str, count: int) -> str:
        return prompts.build(
            "generators/material",
            {
                "pack": ctx.pack, "profile": ctx.profile, "format_name": format_name, "count": count,
                "kind_handout": kind == "handout", "kind_slides": kind == "slides", "kind_exercises": kind == "exercises",
                "notes": ctx.pack.generator_notes("material", ctx.profile.id),
            },
        )

    # ------------------------------------------------------------ 讲义 / 课件
    async def _outline(self, args: dict, ctx: GenContext, topic, kind: str, format_name: str) -> dict:
        n = max(5, min(12, int(args.get("count") or args.get("sections") or DEFAULT_SECTIONS)))
        what = "讲义" if kind == "handout" else "课件提纲"
        title = str(args.get("title") or "").strip()
        brief = f"请写{what}{('「' + title + '」') if title else ''}，共 {n} 个{'小节' if kind == 'handout' else '页面'}左右。"
        brief += "\n\n" + self._topic_block(ctx, topic) + self._focus(args) + self._sources(ctx, topic)
        raw = await self._call(self._instructions(ctx, kind, format_name, n), brief)
        return parse_config(raw)

    # ------------------------------------------------------------ 习题集
    async def _exercises(self, args: dict, ctx: GenContext, topic, format_name: str) -> dict:
        n = max(1, min(MAX_EXERCISES, int(args.get("count") or DEFAULT_EXERCISES)))
        items = bank_exercises(ctx.pack.dir, topic.id if topic else None, n)
        need = n - len(items)
        model_cfg: dict = {"title": "", "subtitle": "", "items": []}
        if need > 0:
            brief = f"请补 {need} 道习题。\n\n" + self._topic_block(ctx, topic) + self._focus(args)
            if items:
                brief += "\n\n## 已有题目（题库里抽的，不要重复）\n" + "\n".join(
                    f"- {x['type_label']}：{' '.join(x['question'].split())[:80]}" for x in items
                )
            brief += self._sources(ctx, topic)
            try:
                raw = await self._call(self._instructions(ctx, "exercises", format_name, need), brief)
                model_cfg = parse_exercises(raw)
                model_cfg["items"] = model_cfg["items"][:need]
            except Exception:
                if not items:
                    raise
                log.warning("模型补题失败，习题集只用题库的 %d 道", len(items), exc_info=True)
        all_items = sorted(items + model_cfg["items"], key=lambda x: x["difficulty"])  # 稳定排序：同难度题库题在前
        if not all_items:
            raise ValueError("习题集没有题目")
        num = ""
        if topic is not None:
            num = (ctx.pack.topic_ref(ctx.profile.id, topic.id) or {}).get("number") or topic.number
        default_title = f"{num} {topic.title} 习题".strip() if topic is not None else "习题集"
        title = str(args.get("title") or "").strip() or model_cfg["title"] or default_title
        return {"title": title, "subtitle": model_cfg["subtitle"], "items": all_items}
