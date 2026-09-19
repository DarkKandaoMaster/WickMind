"""提示词模板：markdown 文件 + 三种占位符。

- `{{name}}`               变量插值（支持 `{{a.b}}` 取嵌套字段）
- `{{snippet:xxx}}`        拼入 templates/snippets/xxx.md（先于其他处理）
- `{{#if name}}...{{/if}}` 变量为真时保留

处理顺序：snippet → if → 变量。模板目录：backend/app/agent/templates/。
课程包自己的片段通过变量传入（如 {{course_rules}}），不走 snippet 目录。
"""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Any

from ..config import TEMPLATES_DIR

_SNIPPET = re.compile(r"\{\{snippet:([\w\-/]+)\}\}")
_IF = re.compile(r"\{\{#if\s+([\w.]+)\}\}(.*?)\{\{/if\}\}", re.S)
_VAR = re.compile(r"\{\{([\w.]+)\}\}")


@lru_cache
def _read(rel: str) -> str:
    path = TEMPLATES_DIR / rel
    if not path.exists():
        raise FileNotFoundError(f"模板不存在：{path}")
    return path.read_text(encoding="utf-8")


def _lookup(vars: dict[str, Any], dotted: str) -> Any:
    cur: Any = vars
    for part in dotted.split("."):
        if isinstance(cur, dict):
            cur = cur.get(part)
        else:
            cur = getattr(cur, part, None)
        if cur is None:
            return None
    return cur


def render(text: str, vars: dict[str, Any] | None = None) -> str:
    vars = vars or {}

    def _snip(m: re.Match) -> str:
        return _read(f"snippets/{m.group(1)}.md").strip()

    text = _SNIPPET.sub(_snip, text)

    def _cond(m: re.Match) -> str:
        return m.group(2) if _lookup(vars, m.group(1)) else ""

    text = _IF.sub(_cond, text)

    def _var(m: re.Match) -> str:
        v = _lookup(vars, m.group(1))
        return "" if v is None else str(v)

    text = _VAR.sub(_var, text)
    # 压掉条件块留下的多余空行
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def build(template_id: str, vars: dict[str, Any] | None = None) -> str:
    """templates/<template_id>.md → 渲染后的字符串。"""
    return render(_read(f"{template_id}.md"), vars)
