"""游戏化练习生成器：模型出题（JSON），运行器是固定模板 quiz.html（四种保底题型 + 分数/连击/星级）。"""

from __future__ import annotations

import json
import logging
import re

from ...config import TEMPLATES_DIR, get_settings
from .. import llm, prompts
from .base import BRIEF_LIMIT, Artifact, GenContext, Generator, theme_css, topic_brief, truncate

log = logging.getLogger("wickmind.quiz")

_TEMPLATE = TEMPLATES_DIR / "generators" / "quiz.html"
_FENCE = re.compile(r"^\s*```(?:json)?\s*\n(.*?)\n```\s*$", re.S)
TYPES = {"choice", "truefalse", "match", "order"}


def parse_config(raw: str) -> dict:
    text = raw.strip()
    m = _FENCE.match(text)
    if m:
        text = m.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < 0:
        raise ValueError("生成器没有返回 JSON")
    cfg = json.loads(text[start : end + 1])
    items = []
    for it in cfg.get("items") or []:
        t = it.get("type")
        if t not in TYPES:
            continue
        if t == "choice":
            opts = it.get("options") or []
            ans = it.get("answer")
            if not it.get("question") or len(opts) < 2 or not isinstance(ans, int) or not 0 <= ans < len(opts):
                continue
        elif t == "truefalse":
            if not it.get("statement") or not isinstance(it.get("answer"), bool):
                continue
        elif t == "match":
            pairs = [p for p in it.get("pairs") or [] if isinstance(p, list) and len(p) == 2 and p[0] and p[1]]
            if len(pairs) < 2:
                continue
            it["pairs"] = pairs
        elif t == "order":
            steps = [s for s in it.get("steps") or [] if s]
            if len(steps) < 3:
                continue
            it["steps"] = steps
        it.setdefault("explanation", "")
        items.append(it)
    if not items:
        raise ValueError("没有有效的题目")
    cfg["items"] = items
    cfg.setdefault("title", "闯关练习")
    cfg.setdefault("intro", "")
    cfg.setdefault("praise", "")
    return cfg


_TYPE_CN = {"choice": "单选", "truefalse": "判断", "match": "连线", "order": "排序"}


def build_brief(cfg: dict) -> str:
    """给小灯看的练习说明：逐题题干 / 选项（字母与学生界面一致）/ 正确答案 / 解析。"""
    items = cfg.get("items") or []
    lines = [f"练习《{cfg.get('title', '')}》，共 {len(items)} 题（选项字母与学生看到的一致）："]
    for k, it in enumerate(items, start=1):
        t = it.get("type")
        head = f"第 {k} 题（{_TYPE_CN.get(t, t)}）："
        if t == "choice":
            opts = it.get("options") or []
            ans = it.get("answer")
            lines.append(head + str(it.get("question", "")))
            lines.append("选项：" + " / ".join(f"{chr(65 + i)}. {o}" for i, o in enumerate(opts)))
            if isinstance(ans, int) and 0 <= ans < len(opts):
                lines.append(f"正确答案：{chr(65 + ans)}（{opts[ans]}）")
        elif t == "truefalse":
            lines.append(head + str(it.get("statement", "")))
            lines.append("正确答案：" + ("对" if it.get("answer") else "错"))
        elif t == "match":
            lines.append(head + str(it.get("prompt") or "把左右两边对应的连起来"))
            lines.append("正确配对：" + "；".join(f"{a} — {b}" for a, b in it.get("pairs") or []))
        elif t == "order":
            lines.append(head + str(it.get("prompt") or "按正确顺序排好"))
            lines.append("正确顺序：" + " → ".join(str(x) for x in it.get("steps") or []))
        else:
            continue
        if it.get("explanation"):
            lines.append(f"解析：{it['explanation']}")
    return truncate("\n".join(lines), BRIEF_LIMIT)


def render_html(cfg: dict, theme: str = "") -> str:
    payload = json.dumps(cfg, ensure_ascii=False).replace("</", "<\\/")
    return _TEMPLATE.read_text(encoding="utf-8").replace("__CONFIG__", payload).replace("__TITLE__", cfg["title"]).replace("__THEME__", theme or theme_css())


class QuizGenerator(Generator):
    name = "create_quiz"
    modality = "game"
    status_text = "正在出题……"
    description = (
        "生成一关游戏化练习（选择、判断、连线、排序混搭，有分数和星级），显示在学生右侧的工作区，结算结果会记入学习记录。"
        "适用于：讲完一个知识点想检验学生是否掌握、学生说'考考我/来点题/玩一玩'、或学习记录显示某知识点掌握度低需要巩固。"
        "调用前先用一句话告诉学生要闯关了；调用后只说怎么玩，不要剧透题目。"
    )
    parameters = {
        "type": "object",
        "properties": {
            "topic_id": {"type": "string", "description": "知识点清单里对应的 id（用于记录掌握度，务必填）"},
            "title": {"type": "string", "description": "关卡标题，中文，10 字以内"},
            "focus": {"type": "string", "description": "这关重点考什么，1～3 句；可点名要覆盖的要点或学生刚才的薄弱处"},
            "count": {"type": "integer", "description": "题数，4～8，默认 6"},
        },
        "required": ["topic_id", "title", "focus"],
    }

    async def run(self, args: dict, ctx: GenContext) -> Artifact:
        s = get_settings()
        instructions = prompts.build("generators/quiz", {"pack": ctx.pack, "profile": ctx.profile})
        count = int(args.get("count") or 6)
        count = max(4, min(8, count))
        brief = (
            f"请出「{args['title']}」这一关，共 {count} 题。\n\n{topic_brief(ctx)}\n\n"
            f"## 重点考查\n{args['focus']}\n\n难度等级（1 最易，4 最难）：{ctx.profile.difficulty}\n"
        )
        if ctx.references:
            brief += f"\n## 课程资料（题目依据）\n{ctx.references}\n"
        raw = await llm.generate_text(
            model=s.models.generator,
            instructions=instructions,
            input=brief,
            reasoning_effort=s.models.generator_reasoning_effort,
            max_output_tokens=4000,
        )
        cfg = parse_config(raw)
        topic_id = args.get("topic_id") or (ctx.topic.id if ctx.topic else None)
        cfg["topicId"] = topic_id
        return Artifact(
            kind="html",
            title=cfg["title"],
            html=render_html(cfg, theme_css(ctx.profile)),
            meta={"generator": self.name, "topic_id": topic_id, "count": len(cfg["items"]), "brief": build_brief(cfg)},
        )
