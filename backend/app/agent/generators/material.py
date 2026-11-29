"""讲义 / 习题 / 课件生成器（profile.modalities 开了 material 的学段都能用，见 generators.generators_for(profile)）。

三种输出（工具参数 kind）：
- handout   Word 讲义：教学目标 → 知识要点 → 例题（带解答）→ 易错点 → 要点回顾 → 课后练习建议，每节标教材出处；
- exercises Word 习题集：先从课程包题库（quiz_bank/<topic>.yaml）抽题，不够再让模型补；
            文件分"第一部分 题目"与"第二部分 答案与解析"两部分（答案、解析、评分要点、出处）；
- slides    PPT 课件提纲：每页标题 + 要点，讲者备注里放展开的讲稿。
模型只写内容结构（JSON），python-docx / python-pptx 排版，文件放 data/media/<artifact-id>/，产物为大纲预览 + 下载链接。
模型用 models.material（空 = models.generator）。讲义 / 课件分两半并行写（前半 目标 + 知识讲解，后半 例题 / 活动 → 易错 →
回顾 → 练习，_parts），习题各知识点的补题也并行；11-29 实测场景课现做一份 12～17 s（之前单次 gpt-6.2-astra 40～120 s）。
老参数 {title, format: pptx|docx, scope, sections} 仍然认：format=pptx → slides，否则 handout。
"""

from __future__ import annotations

import asyncio
import json
import logging
import random
import re
import time
import uuid

from ...config import DATA_DIR, get_settings
from .. import llm, prompts, quizbank
from .base import BRIEF_LIMIT, Artifact, GenContext, Generator, truncate

log = logging.getLogger("wickmind.material")

_FENCE = re.compile(r"^\s*```(?:json)?\s*\n(.*?)\n```\s*$", re.S)
MEDIA_DIR = DATA_DIR / "media"
MEDIA_URL = "/api/media"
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


def bank_exercises(
    pack_dir, topic_id: str | None, n: int, rng: random.Random | None = None,
    profile_id: str | None = None, lesson: str | None = None,
) -> list[dict]:
    """从课程包题库抽至多 n 道（概念 / 追踪 / 模拟 / 复杂度轮流混搭，按难度从易到难），转成纸面题。
    profile_id 给了只用本学段能用的题；lesson（"<教材>/<课>"）给了先抽本课的题，再通用题，再别的课的题。"""
    if not topic_id or n <= 0:
        return []
    try:
        bank = quizbank.for_profile(quizbank.load_bank(pack_dir, topic_id), profile_id)
    except quizbank.BankError as e:
        log.warning("题库 %s 不合法，习题集只用模型出题：%s", topic_id, e)
        return []
    if lesson:
        chosen = sorted(quizbank.pick_for_lesson(bank, n, lesson, rng=rng), key=lambda it: it.get("difficulty", 2))
    else:
        chosen = quizbank.pick(bank, n, difficulty_spread=True, rng=rng)
    out = []
    for it in chosen:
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


# ---------------------------------------------------------------- 排版（版式在 material_design.py，现场生成与预生成共用）
def build_pptx(cfg: dict, out_path, look: dict | None = None) -> int:
    from . import material_design

    return material_design.build_pptx(cfg, out_path, look)


def build_docx(cfg: dict, out_path, look: dict | None = None) -> None:
    from . import material_design

    material_design.build_docx(cfg, out_path, look)


def _exercise_stats(items: list[dict]) -> str:
    diff = {k: sum(1 for x in items if x["difficulty"] == k) for k in (1, 2, 3)}
    n_bank = sum(1 for x in items if x["origin"] == "bank")
    s = f"共 {len(items)} 题：" + " / ".join(f"{DIFF_CN[k]} {v}" for k, v in diff.items() if v)
    return s + f"；其中题库 {n_bank} 道，小灯补充 {len(items) - n_bank} 道。"


def build_exercises_docx(cfg: dict, out_path, look: dict | None = None) -> None:
    """习题集：第一部分 题目（不带答案，可直接发给学生）→ 分页 → 第二部分 答案与解析。"""
    from . import material_design

    material_design.build_exercises_docx({**cfg, "subtitle": cfg.get("subtitle") or _exercise_stats(cfg["items"])}, out_path, look)


def build_file(cfg: dict, fmt: str, artifact_id: str, kind: str = "", look: dict | None = None) -> tuple[str, str]:
    """返回 (url, filename)。kind=exercises 走习题集排版，其余按 fmt。look = 版式（material_design：style / cover / meta / tag）。"""
    folder = MEDIA_DIR / artifact_id
    folder.mkdir(parents=True, exist_ok=True)
    filename = f"{_safe_name(cfg['title'])}.{fmt}"
    path = folder / filename
    if kind == "exercises":
        build_exercises_docx(cfg, path, look)
    elif fmt == "pptx":
        build_pptx(cfg, path, look)
    else:
        build_docx(cfg, path, look)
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
        topics = [ctx.pack.topic(t) for t in dict.fromkeys(args.get("_topic_ids") or [])]
        topics = [t for t in topics if t is not None] or [topic]
        if kind == "exercises":
            cfg = await self._exercises(args, ctx, topics, format_name)
        else:
            cfg = await self._outline(args, ctx, topics, kind, format_name)

        artifact_id = uuid.uuid4().hex[:12]
        look = dict(args.get("_look") or {})   # 场景课现做时 activity.py 给：画风 / 封面插画 / 教材位置
        look.setdefault("style", getattr(ctx.profile, "scene_style", None) or "teen")
        if (args.get("_labels") or {}).get(kind):
            look.setdefault("tag", args["_labels"][kind])
        url, filename = await asyncio.to_thread(build_file, cfg, fmt, artifact_id, kind, look)
        if kind == "exercises":
            sections = exercise_sections(cfg["items"])
            pages = None
        else:
            sections = [{"heading": x["heading"], "bullets": x["bullets"], "notes": x.get("notes", "")} for x in cfg["sections"]]
            pages = len(cfg["sections"]) + (2 if fmt == "pptx" else 0)   # 课件：封面 + 每节一页 + 结束页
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
    def _topic_block(self, ctx: GenContext, topic, numbered: bool = True) -> str:
        """numbered=False（场景课现做，给了教材位置）：不写课程包里的知识点编号，免得模型把它当教材小节号写进出处。"""
        if topic is None:
            return ""
        ref = ctx.pack.topic_ref(ctx.profile.id, topic.id) or {}
        num = (ref.get("number") or topic.number) if numbered else ""
        lines = [f"## {'本节' if numbered else '本课知识点'}\n" + f"{num} {topic.title}".strip()]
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
            # 只给本学段的小节（`## <profile>`）：整篇讲义稿四个学段都在，截到 6000 字时高学段小节常被截掉，还白占输入
            doc = ctx.pack.notes_markdown(topic.id, ctx.profile.id)
            if doc:
                out += f"\n\n## 本节讲义稿（课程包，内容依据）\n{truncate(doc, DOC_LIMIT)}"
        if ctx.references:
            out += f"\n\n## 检索到的教材 / 课件片段（页码以这里为准）\n{ctx.references}"
        return out

    def _focus(self, args: dict) -> str:
        focus = str(args.get("focus") or args.get("scope") or "").strip()
        out = f"\n\n## 学生的要求\n{focus}" if focus else ""
        if args.get("_lesson"):   # 场景课现做：本课在教材里的位置（activity.py 给）
            out += (f"\n\n## 本课在教材里的位置（资料标题与出处按这一课写）\n{args['_lesson']}\n"
                    "出处（ref）只写这一课的课号与页码，不要另编小节号。")
        return out

    async def _call(self, instructions: str, brief: str) -> str:
        """资料是结构化 JSON，用 models.material（空 = models.generator）；11-29 实测 generator（gpt-6.2-astra）
        只有约 40 token/s，一份高中讲义 5000 token 要 2 分钟。"""
        s = get_settings()
        t0 = time.monotonic()
        out = await llm.generate_text(
            model=s.models.material or s.models.generator,
            instructions=instructions,
            input=brief,
            reasoning_effort=s.models.material_reasoning_effort or s.models.generator_reasoning_effort,
            max_output_tokens=8000,
        )
        log.debug("资料模型调用 %.1f s，输入 %d 字，输出 %d 字", time.monotonic() - t0, len(instructions) + len(brief), len(out))
        return out

    def _instructions(self, ctx: GenContext, kind: str, format_name: str, count: int, part: str = "") -> str:
        return prompts.build(
            "generators/material",
            {
                "pack": ctx.pack, "profile": ctx.profile, "format_name": format_name, "count": count,
                "kind_handout": kind == "handout", "kind_slides": kind == "slides", "kind_exercises": kind == "exercises",
                "notes": ctx.pack.generator_notes("material", ctx.profile.id), "part": part,
            },
        )

    # ------------------------------------------------------------ 讲义 / 课件
    @staticmethod
    def _parts(kind: str, n: int) -> list[str]:
        """讲义 / 课件分两半并行写（耗时约减半）：前半 = 目标 / 导入 + 知识讲解，后半 = 例题 / 活动 → 易错 → 回顾 → 练习。"""
        unit = "个小节" if kind == "handout" else "页"
        n1 = (n + 1) // 2
        return [
            f"你只写**第一部分**：从开头到知识讲解结束，{n1} {unit}左右（学习目标 / 导入，再每个知识要点一{unit[-1]}）。"
            "例题 / 动手试一试 / 活动、易错点、回顾小结、练习这些后面的小节由另一次调用写，你不要写；"
            "title、subtitle 写整份资料的。",
            f"你只写**第二部分**：从第一个例题 / 动手试一试 / 活动小节开始写到结尾，{n - n1} {unit}左右"
            "（例题或活动要带完整解答，然后是易错点、回顾小结、练习等收尾小节，具体按上面的顺序和本课程约定）。"
            "学习目标、导入和逐个知识要点的讲解由另一次调用写，你不要写，也不要在 body 里把概念从头再讲一遍："
            "例题 / 活动小节的 body 只用两三句点明考查什么、怎么想，题目写进 example、解答写进 answer；"
            "例题、回顾要覆盖下面资料里的全部知识要点。",
        ]

    async def _outline(self, args: dict, ctx: GenContext, topics, kind: str, format_name: str) -> dict:
        n = max(5, min(12, int(args.get("count") or args.get("sections") or DEFAULT_SECTIONS)))
        what = "讲义" if kind == "handout" else "课件提纲"
        title = str(args.get("title") or "").strip()
        brief = f"请写{what}{('「' + title + '」') if title else ''}，共 {n} 个{'小节' if kind == 'handout' else '页面'}左右。"
        if len(topics) > 1:
            brief += "请覆盖下面列出的全部知识点。"
        brief += self._focus(args)
        for topic in topics:
            brief += "\n\n" + self._topic_block(ctx, topic, not args.get("_lesson")) + self._sources(ctx, topic)
        results = await asyncio.gather(
            *(self._call(self._instructions(ctx, kind, format_name, n, part), brief) for part in self._parts(kind, n)),
            return_exceptions=True,
        )
        cfgs, errors = [], []
        for k, raw in enumerate(results):
            try:
                if isinstance(raw, BaseException):
                    raise raw
                cfgs.append(parse_config(raw))
            except Exception as exc:  # noqa: BLE001 —— 一半失败时用另一半，都失败才报错
                errors.append(exc)
                log.warning("资料第 %d 部分没写出来", k + 1, exc_info=exc)
        if not cfgs:
            raise errors[0]
        cfg = cfgs[0]
        cfg["sections"] = [sec for c in cfgs for sec in c["sections"]]
        return cfg

    # ------------------------------------------------------------ 习题集
    async def _exercises(self, args: dict, ctx: GenContext, topics, format_name: str) -> dict:
        n = max(len(topics), min(MAX_EXERCISES, int(args.get("count") or DEFAULT_EXERCISES)))
        per_topic, extra = divmod(n, len(topics))
        bank_items, model_items = [], []
        model_title, subtitle = "", ""
        error = None
        jobs = []   # (知识点, 要补几道, brief)：各知识点的补题并行调用
        for i, topic in enumerate(topics):
            target = per_topic + (i < extra)
            items = bank_exercises(ctx.pack.dir, topic.id if topic else None, target, profile_id=ctx.profile.id,
                                   lesson=args.get("_lesson_key"))
            bank_items.extend(items)
            need = target - len(items)
            if need <= 0:
                continue
            brief = f"请补 {need} 道习题。\n\n" + self._topic_block(ctx, topic, not args.get("_lesson")) + self._focus(args)
            if items:
                brief += "\n\n## 已有题目（题库里抽的，不要重复）\n" + "\n".join(
                    f"- {x['type_label']}：{' '.join(x['question'].split())[:80]}" for x in items
                )
            brief += self._sources(ctx, topic)
            jobs.append((topic, need, brief))
        results = await asyncio.gather(
            *(self._call(self._instructions(ctx, "exercises", format_name, need), brief) for _t, need, brief in jobs),
            return_exceptions=True,
        )
        for (topic, need, _b), raw in zip(jobs, results):
            try:
                if isinstance(raw, BaseException):
                    raise raw
                model_cfg = parse_exercises(raw)
                model_items.extend(model_cfg["items"][:need])
                model_title = model_title or model_cfg["title"]
                subtitle = subtitle or model_cfg["subtitle"]
            except Exception as exc:  # noqa: BLE001
                error = exc
                log.warning("知识点 %s 模型补题失败", topic.id if topic else None, exc_info=exc)
        all_items = sorted(bank_items + model_items, key=lambda x: x["difficulty"])  # 稳定排序：同难度题库题在前
        if not all_items:
            if error is not None:
                raise error
            raise ValueError("习题集没有题目")
        topic = topics[0]
        num = ""
        if topic is not None:
            num = (ctx.pack.topic_ref(ctx.profile.id, topic.id) or {}).get("number") or topic.number
        default_title = f"{num} {topic.title} 习题".strip() if topic is not None else "习题集"
        title = str(args.get("title") or "").strip() or model_title or default_title
        return {"title": title, "subtitle": subtitle, "items": all_items}
