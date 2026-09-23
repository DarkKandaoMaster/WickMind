"""生成器公共部分：工具定义、上下文、产物结构、HTML 清洗。

每个生成器 = 一个 function tool（给编排器调用）+ 一个 `run()`（调大模型产出 artifact）。
动画 / 游戏 / 编程三种的输出契约统一为自包含 HTML（含 <script type="application/json" id="widget-config">），
前端只需一个 iframe 渲染器。
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from ...packs.loader import Pack, Profile, Topic


@dataclass
class GenContext:
    pack: Pack
    profile: Profile
    topic: Topic | None = None
    references: str = ""       # RAG 命中的资料（可为空）
    session_id: str = ""
    # 生成器汇报阶段进度：progress({"stage": 名称, "index": 第几段, "detail": "3 / 5"})；编排器把它转成 status 事件
    progress: Callable[[dict], None] | None = None

    def report(self, stage: str, index: int, detail: str | None = None, partial: dict | None = None) -> None:
        """partial：流式生成器的真实进度 {chars, estimated_total, phase, ...}，原样放进 status 事件的 partial 字段。"""
        if self.progress:
            p: dict = {"stage": stage, "index": index, "detail": detail}
            if partial is not None:
                p["partial"] = partial
            self.progress(p)


@dataclass
class Artifact:
    kind: str                  # html / quiz / storybook / material
    title: str
    html: str | None = None
    data: Any = None
    meta: dict = field(default_factory=dict)
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])

    def to_dict(self) -> dict:
        d = {"id": self.id, "kind": self.kind, "title": self.title, "meta": self.meta}
        if self.html is not None:
            d["html"] = self.html
        if self.data is not None:
            d["data"] = self.data
        return d


# 学段主题色（hex 与 frontend/src/app/globals.css 的 [data-theme] 变量一致，改一处要同步另一处）：固定模板与动画提示词都靠它跟前端同色
THEME_COLORS: dict[str, dict[str, str]] = {
    "sunrise": {"primary": "#eb7c33", "deep": "#943600", "soft": "#ffefe0"},
    "meadow": {"primary": "#399d57", "deep": "#0b5d2a", "soft": "#e6fae9"},
    "ocean": {"primary": "#0079b5", "deep": "#004d77", "soft": "#e5f6ff"},
    "graphite": {"primary": "#3c4253", "deep": "#232838", "soft": "#eef0f6"},
}
_DEFAULT_COLORS = {"primary": "#e58212", "deep": "#5a544f", "soft": "#fff1d6"}
GLOW = {"glow": "#f5ae39", "glow_deep": "#e58212", "glow_soft": "#fff1d6"}
# 纸面中性色（与 globals.css 的暖纸色一致，不随学段变）：工作区纸面 = --paper，iframe 产物要和它协调
PAPER: dict[str, str] = {
    "paper": "#FFFDF8",
    "ink": "#221E19",
    "ink-2": "#554C42",
    "muted": "#6B6258",
    "line": "#E3DACB",
    "line-soft": "#EAE3D6",
    "success": "#2F8A4C",
    "success-soft": "#E8F5EC",
    "danger": "#B3372B",
    "danger-soft": "#FBEAE7",
    "desk": "#ECE5D8",        # 桌面底：字母徽标、行内代码底
    "page": "#F7F3EC",        # 页面底：禁用按钮、输出小框
}


def theme_colors(profile: Profile | None) -> dict[str, str]:
    base = THEME_COLORS.get(profile.theme, _DEFAULT_COLORS) if profile is not None else _DEFAULT_COLORS
    return {**base, **GLOW}


def theme_css(profile: Profile | None = None) -> str:
    """注入固定模板 `<style>` 里的 `__THEME__`：学段主色 + 暖光 + 纸面中性色。profile 为空时用默认暖色。"""
    c = theme_colors(profile)
    neutrals = "".join(f"--{k}:{v};" for k, v in PAPER.items())
    return (
        f":root{{--primary:{c['primary']};--primary-deep:{c['deep']};--primary-soft:{c['soft']};"
        f"--glow:{c['glow']};--glow-deep:{c['glow_deep']};--glow-soft:{c['glow_soft']};"
        f"{neutrals}}}"
    )


def palette_brief(profile: Profile) -> str:
    """给动画提示词的配色说明。"""
    c = theme_colors(profile)
    p = PAPER
    return (
        f"主色 {c['primary']}（当前元素、选中、进度），深色 {c['deep']}（强调文字），浅底 {c['soft']}（说明区、选中底）；"
        f"暖光 {c['glow']}（浅 {c['glow_soft']}）只用于正在比较/正在变化的元素做高亮。"
        f"动画嵌在一张暖白纸面上：页面与画布底一律用纸色 {p['paper']}（或透明），不要纯白 #ffffff、不要深色底；"
        f"卡片/分区用 {p['line']} 细描边（分隔线 {p['line-soft']}）区分，不要大阴影；正文墨色 {p['ink']}，次要文字 {p['ink-2']}，弱文字 {p['muted']}；"
        f"对/错用 {p['success']} / {p['danger']}（浅底 {p['success-soft']} / {p['danger-soft']}）；"
        f"行动按钮（开始、下一步）用墨色 {p['ink']} 底白字，圆角 12。"
        "不要用紫色、靛蓝色或渐变背景。"
    )


class Generator:
    """子类填 name / modality / description / parameters，并实现 run()。"""

    name: str = ""
    modality: str = ""         # 对应 pack.yaml profile.modalities 里的名字
    description: str = ""
    parameters: dict = {}
    status_text: str = "正在生成…"
    # 有明确阶段的生成器列出阶段名（顺序即进度）；没有的留空，前端只显示三点 + 时间
    stages: list[str] = []

    def tool_spec(self) -> dict:
        return {
            "type": "function",
            "name": self.name,
            "description": self.description,
            "parameters": self.parameters,
        }

    async def run(self, args: dict, ctx: GenContext) -> Artifact:  # pragma: no cover
        raise NotImplementedError


_FENCE = re.compile(r"^\s*```(?:html)?\s*\n(.*?)\n```\s*$", re.S)


def clean_html(raw: str) -> str:
    """去掉模型偶尔带上的 markdown 围栏；只保留第一个完整 HTML 文档。"""
    text = raw.strip()
    m = _FENCE.match(text)
    if m:
        text = m.group(1).strip()
    lower = text.lower()
    start = lower.find("<!doctype html")
    if start < 0:
        start = lower.find("<html")
    if start > 0:
        text = text[start:]
        lower = text.lower()
    end = lower.find("</html>")
    if end >= 0:
        text = text[: end + len("</html>")]
    return text


def topic_brief(ctx: GenContext) -> str:
    if ctx.topic is None:
        return ""
    return f"知识点：{ctx.topic.title}——{ctx.topic.summary}"
