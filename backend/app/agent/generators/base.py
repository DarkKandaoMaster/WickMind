"""生成器公共部分：工具定义、上下文、产物结构、HTML 清洗。

每个生成器 = 一个 function tool（给编排器调用）+ 一个 `run()`（调大模型产出 artifact）。
动画 / 游戏 / 编程三种的输出契约统一为自包含 HTML（含 <script type="application/json" id="widget-config">），
前端只需一个 iframe 渲染器。
"""

from __future__ import annotations

import re
import uuid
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


class Generator:
    """子类填 name / modality / description / parameters，并实现 run()。"""

    name: str = ""
    modality: str = ""         # 对应 pack.yaml profile.modalities 里的名字
    description: str = ""
    parameters: dict = {}
    status_text: str = "正在生成…"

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
