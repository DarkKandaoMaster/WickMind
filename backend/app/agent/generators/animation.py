"""动画讲解生成器：编排器给出设计简报 → `models.generator`（gpt-6.2-astra）写自包含 HTML 动画。

HTML 是流式收的（llm.stream_generate）：每收到约 1.6k 字符或每 1.5 s 经 ctx.report(stage="writing", …, partial=…)
汇报一次真实进度（已写字符数 / 估计总量 / 正在写哪一段 / 最近写到的标题），前端据此画"纸面上的动画草稿"。

讲解动画统一用共享播放器 WMPlayer（`templates/generators/_player/wm_player.js`）：模型只写画面与"拍"
（每拍一句旁白 + 一段补间，交给 `WMPlayer.create`），产出前这里把方格纸颜色变量（`<style id="wm-theme">`）
和播放器脚本内联进去——打开就自动讲、可见才播、控件条 / 字幕 / 朗读 / animation_finished 都由播放器负责。
"""

from __future__ import annotations

import html as htmllib
import logging
import re
import time
from collections.abc import Callable

from ...config import get_settings
from .. import llm, prompts
from ...packs.loader import Profile
from .base import PAPER, Artifact, GenContext, Generator, animation_brief, clean_html, palette_brief, theme_colors, topic_brief
from .player import inject_player

log = logging.getLogger("wickmind.animation")

# 历史产物平均约 13k 字符：前端进度 = chars / estimated_total（封顶 92%）
ESTIMATED_CHARS = 13000
REPORT_EVERY_CHARS = 1600
REPORT_EVERY_SECONDS = 1.5
# 写作阶段（顺序即前端步骤条顺序）；plan = 模型还在构思、一个字没出
PHASES: list[tuple[str, str]] = [("layout", "搭画面"), ("style", "上色"), ("script", "写动作")]
PHASE_LABELS = {"plan": "构思画面", **dict(PHASES)}
PHASE_INDEX = {"plan": 0, "layout": 1, "style": 2, "script": 3}

_SCRIPT_OPEN = re.compile(r"<script\b[^>]*>", re.I)
_HEADLINE = re.compile(
    r"<h[12]\b[^>]*>\s*([^<>]{1,60}?)\s*<"
    r"|\bid\s*=\s*[\"'](?:caption|subtitle|explain|narration|desc)[\w-]*[\"'][^>]*>\s*([^<>]{1,80}?)\s*<",
    re.I,
)


def _main_script_started(low: str) -> bool:
    return any("application/json" not in m.group(0) and "src=" not in m.group(0) for m in _SCRIPT_OPEN.finditer(low))


def writing_phase(text: str) -> str:
    """按写到哪里判断阶段：在 <style> 里 = 上色；主脚本（非 JSON 配置、非外链的 <script>）开写之后 = 写动作；
    其余标记 = 搭画面。主脚本总在文档最后，所以一旦开写就一直算写动作。"""
    if not text.strip():
        return "plan"
    low = text.lower()
    if _main_script_started(low):
        return "script"
    if low.rfind("<style") > low.rfind("</style"):
        return "style"
    return "layout"


def written_parts(text: str) -> list[str]:
    """已经动笔的部分（按 PHASES 顺序）：有 <body> = 搭过画面，有 <style> = 上过色，主脚本开写 = 写过动作。
    按内容判断而不是按采样到的阶段，免得两次汇报之间一闪而过的正文标记被漏掉。"""
    low = text.lower()
    got = {"layout": "<body" in low, "style": "<style" in low, "script": _main_script_started(low)}
    return [k for k, _ in PHASES if got[k]]


def latest_headline(text: str) -> str | None:
    """最近写完的一个标题 / 说明条文案（<h1>/<h2> 或 id=caption 之类的元素），没有就 None。"""
    last = None
    for m in _HEADLINE.finditer(text):
        got = (m.group(1) or m.group(2) or "").strip()
        if got and "{" not in got and "$" not in got:
            last = got
    return htmllib.unescape(last)[:40] if last else None


_HEAD_OPEN = re.compile(r"<head\b[^>]*>", re.I)


def theme_style(profile: Profile | None) -> str:
    """方格纸颜色变量（名字与前端 globals.css 一致），给模型写的动画用 var(--ink) 这类写法取色。"""
    c, p = theme_colors(profile), PAPER
    names = {
        "panel": p["paper"], "bg": p["page"], "ink": p["ink"], "ink-2": p["ink-2"], "line": p["line"],
        "line-soft": p["line-soft"], "btn-line": p["btn-line"], "chip": c["soft"], "track": "#E6EAF1",
        "amber": c["glow"], "amber-soft": c["glow_soft"], "amber-deep": c["glow_deep"],
    }
    return '<style id="wm-theme">:root{' + "".join(f"--{k}:{v};" for k, v in names.items()) + "}</style>"


def finish_html(html: str, profile: Profile | None) -> str:
    """模型写的动画 → 产物 HTML：在 <head> 最前面放颜色变量（模型自己的 :root 可以覆盖），再内联共享播放器。"""
    if 'id="wm-theme"' not in html:
        style = theme_style(profile)
        m = _HEAD_OPEN.search(html)
        if m:
            html = html[: m.end()] + style + html[m.end():]
        else:  # 模型没写 <head>：补一个（播放器也要插在 </head> 前，不能落到 <!DOCTYPE> 前面去）
            low = html.lower()
            i = low.find("<html")
            if i < 0:
                i = low.find("<!doctype")
            j = html.find(">", i) + 1 if i >= 0 else 0
            html = html[:j] + "<head>" + style + "</head>" + html[j:]
    return inject_player(html)


class WritingProgress:
    """边收 HTML 边决定何时汇报：够 REPORT_EVERY_CHARS 个新字符，或距上次 ≥ REPORT_EVERY_SECONDS 且有新内容。"""

    def __init__(self, ctx: GenContext, estimated_total: int = ESTIMATED_CHARS, clock: Callable[[], float] = time.monotonic):
        self.ctx = ctx
        self.estimated = estimated_total
        self.clock = clock
        self.parts: list[str] = []
        self.chars = 0
        self.last_chars = 0
        self.last_t = clock()

    @property
    def text(self) -> str:
        return "".join(self.parts)

    def start(self) -> None:
        """模型还没出字（构思阶段）先报一次，前端立刻切到草稿纸面。"""
        self._report("")

    def feed(self, delta: str) -> None:
        self.parts.append(delta)
        self.chars += len(delta)
        now = self.clock()
        due = self.chars - self.last_chars >= REPORT_EVERY_CHARS or (
            now - self.last_t >= REPORT_EVERY_SECONDS and self.chars > self.last_chars
        )
        if due:
            self._report(self.text)

    def _report(self, text: str) -> None:
        phase = writing_phase(text)
        # 写超了就把估计总量往上抬（取整到 500），"已写 / 总量"不超过 90%
        est = self.estimated if self.chars < self.estimated * 0.9 else int(round(self.chars / 0.9 / 500) * 500)
        label = PHASE_LABELS[phase]
        partial = {
            "chars": self.chars,
            "estimated_total": est,
            "phase": phase,
            "phase_label": label,
            "phases": [{"id": k, "label": v} for k, v in PHASES],
            "seen": written_parts(text),
        }
        headline = latest_headline(text)
        if headline:
            partial["headline"] = headline
        detail = label if self.chars == 0 else f"{label} · 已写 {self.chars / 1000:.1f}k 字符"
        self.ctx.report("writing", PHASE_INDEX[phase], detail, partial=partial)
        self.last_chars, self.last_t = self.chars, self.clock()


class AnimationGenerator(Generator):
    name = "create_animation"
    modality = "animation"
    status_text = "正在制作动画……"
    description = (
        "兜底：由模型现写一个自包含 HTML 讲解动画（约 40 秒，结果不保证与教材逐步一致），显示在学生的工作区。"
        "动画打开就自动一拍一拍讲下去（每拍一句字幕旁白配一段动作），底部控件条可暂停、重播、上一步 / 下一步、调速度。"
        "只在 create_algo_demo 没有合适的算法追踪器时才用（例如概念示意、本章还没有追踪器的过程）；"
        "create_algo_demo 能演示的算法一律用它。"
        "调用前先用一两句话告诉学生你要做什么动画；调用后不要再复述动画内容，只提示看哪里、想一想什么。"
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
                "description": "可选：让学生调节的输入（如 '元素个数 3~8'、'要找的数 1~50'），改了就按新输入重新讲一遍；0～2 个，播放速度由播放器负责，不用写",
            },
            "design_idea": {
                "type": "string",
                "description": "画面设计：用什么具象元素、分几拍讲（每拍一句旁白）、每拍画面怎么动。要具体。",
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
        variables = "\n".join(f"- {v}" for v in args.get("variables", [])) or "- （可以不设；确有教学价值再加 1 个）"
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
        writing = WritingProgress(ctx)
        writing.start()
        async for delta in llm.stream_generate(
            model=s.models.generator,
            instructions=instructions,
            input=brief,
            reasoning_effort=s.models.generator_reasoning_effort,
            max_output_tokens=16000,
        ):
            writing.feed(delta)
        html = finish_html(clean_html(writing.text), ctx.profile)
        return Artifact(
            kind="html",
            title=args["title"],
            html=html,
            meta={"generator": self.name, "topic_id": topic_id, "brief": animation_brief(html, args["title"])},
        )
