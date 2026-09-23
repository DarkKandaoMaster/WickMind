"""动画讲解生成器：编排器给出设计简报 → gpt-6-sol 写自包含 HTML 动画。"""

from __future__ import annotations

import logging

from ...config import get_settings
from .. import llm, prompts
from .base import Artifact, GenContext, Generator, clean_html, palette_brief, topic_brief

log = logging.getLogger("wickmind.animation")


class AnimationGenerator(Generator):
    name = "create_animation"
    modality = "animation"
    status_text = "正在制作动画……"
    description = (
        "为一个概念生成互动动画讲解，显示在学生右侧的工作区。适用于：学生想'看看是怎么动的'、"
        "概念涉及过程/步骤/变化（排序过程、神经元加权求和、感知—决策—执行循环、二分查找缩小范围等）。"
        "调用前先用一两句话告诉学生你要做什么动画；调用后不要再复述动画内容，只说怎么玩、看什么。"
    )
    parameters = {
        "type": "object",
        "properties": {
            # 虽在下面 required 里，但 function calling 未开 strict 模式，OpenAI 并不会强制模型填它，
            # 实际等价于可选字段——run() 里对缺失情况做了兜底和日志。
            "topic_id": {"type": "string", "description": "知识点清单里对应的 id（用于记录学习记录，务必填）"},
            "title": {"type": "string", "description": "动画标题，中文，10 字以内"},
            "concept_overview": {"type": "string", "description": "用 2～4 句话说明要讲的概念和动画的目标"},
            "key_points": {
                "type": "array",
                "items": {"type": "string"},
                "description": "学生看完必须理解的 2～4 个要点",
            },
            "variables": {
                "type": "array",
                "items": {"type": "string"},
                "description": "让学生调节的变量（如 '元素个数 3~8'、'速度 1~5'），1～3 个",
            },
            "design_idea": {
                "type": "string",
                "description": "画面设计：用什么具象元素、分几步演示、每步动什么。要具体。",
            },
        },
        "required": ["topic_id", "title", "concept_overview", "key_points", "design_idea"],
    }

    async def run(self, args: dict, ctx: GenContext) -> Artifact:
        s = get_settings()
        topic_id = args.get("topic_id") or (ctx.topic.id if ctx.topic else None)
        if topic_id is None:
            log.warning("动画生成缺少 topic_id（模型未填且当前上下文无话题），本次动画不会计入学习记录/掌握度")
        instructions = prompts.build(
            "generators/animation",
            {"pack": ctx.pack, "profile": ctx.profile, "palette": palette_brief(ctx.profile), "topic_id": topic_id or ""},
        )
        key_points = "\n".join(f"- {k}" for k in args.get("key_points", []))
        variables = "\n".join(f"- {v}" for v in args.get("variables", [])) or "- （由你决定 1～2 个最有教学价值的变量）"
        brief = (
            f"请为「{args['title']}」做一个动画。\n\n"
            f"{topic_brief(ctx)}\n\n"
            f"## 概念说明\n{args['concept_overview']}\n\n"
            f"## 必须讲清的要点\n{key_points}\n\n"
            f"## 可调变量\n{variables}\n\n"
            f"## 画面设计\n{args['design_idea']}\n"
        )
        if ctx.references:
            brief += f"\n## 课程资料（讲法与深度以此为准）\n{ctx.references}\n"
        raw = await llm.generate_text(
            model=s.models.generator,
            instructions=instructions,
            input=brief,
            reasoning_effort=s.models.generator_reasoning_effort,
            max_output_tokens=16000,
        )
        html = clean_html(raw)
        return Artifact(
            kind="html",
            title=args["title"],
            html=html,
            meta={"generator": self.name, "topic_id": topic_id},
        )
