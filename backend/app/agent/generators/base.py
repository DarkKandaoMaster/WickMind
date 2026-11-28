"""生成器公共部分：工具定义、上下文、产物结构、HTML 清洗。

每个生成器 = 一个 function tool（给编排器调用）+ 一个 `run()`（调大模型产出 artifact）。
动画 / 游戏 / 编程三种的输出契约统一为自包含 HTML（含 <script type="application/json" id="widget-config">），
前端只需一个 iframe 渲染器。
"""

from __future__ import annotations

import html as htmllib
import json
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
    kind: str                  # html / material
    title: str
    html: str | None = None
    data: Any = None
    meta: dict = field(default_factory=dict)
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])

    def to_dict(self, public: bool = False) -> dict:
        """public=False：完整（存库、服务端判题用）；public=True：发给前端的（剥掉 data 里的私有字段，见 public_artifact）。"""
        d = {"id": self.id, "kind": self.kind, "title": self.title, "meta": self.meta}
        if self.html is not None:
            d["html"] = self.html
        if self.data is not None:
            d["data"] = self.data
        return public_artifact(d) if public else d


def public_artifact(artifact: Any) -> Any:
    """产物 dict 的公开版本（SSE artifact 事件、会话详情）：去掉 data.private 与 data 里以 `_` 开头的键。

    编程题的隐藏用例与参考答案放在 data.private（方案 §9.3-7），只在服务端（库里的完整 data）用。
    不是 dict / 没有 data 的原样返回；不修改传入的对象。
    """
    if not isinstance(artifact, dict):
        return artifact
    data = artifact.get("data")
    if not isinstance(data, dict):
        return artifact
    clean = {k: v for k, v in data.items() if k != "private" and not str(k).startswith("_")}
    return {**artifact, "data": clean}


# 主题色（2026-10-25 起为方向 A「方格纸」：hex 与 frontend/src/app/globals.css 的 --ink / --chip / --amber 一致，改一处要同步另一处）：
# 固定模板与动画提示词都靠它跟前端同色。数据结构版只有一套（键名沿用 ocean，profile.theme 写了别的值也按它）。
# primary = 墨色（当前元素、主按钮），deep = 更深的墨色（强调文字），soft = 芯片浅底，accent = 小灯琥珀（唯一彩色）。
THEME_COLORS: dict[str, dict[str, str]] = {
    "ocean": {"primary": "#16213B", "deep": "#0E1628", "soft": "#F0F3F8", "accent": "#D9962B"},
}
_DEFAULT_COLORS = THEME_COLORS["ocean"]
# 琥珀（= globals.css 的 --amber / --amber-deep / --amber-soft）：正在比较 / 正在变化的高亮
GLOW = {"glow": "#D9962B", "glow_deep": "#7A4F0A", "glow_soft": "#FBEFD6"}
# 纸面中性色（与 globals.css 的方格纸中性色一致，不随主题变）：产物嵌在白色面板里，iframe 要和它协调
PAPER: dict[str, str] = {
    "paper": "#FFFFFF",       # = --panel
    "ink": "#16213B",         # = --ink
    "ink-2": "#5A6478",       # = --ink-2
    "muted": "#5A6478",       # 最浅的灰字也要 ≥ 4.5:1，与 ink-2 相同
    "line": "#D9DEE7",        # = --line
    "line-soft": "#EEF1F5",   # = --line-soft
    "success": "#2F7D4F",     # = --ok
    "success-soft": "#E6F4EA",
    "danger": "#B4453B",      # = --bad
    "danger-soft": "#FBE9E7",
    "desk": "#F0F3F8",        # = --chip：字母徽标、行内代码底
    "page": "#F4F6F9",        # = --bg：禁用按钮、输出小框
    "btn-line": "#C7CED9",    # = --btn-line：次按钮描边
}

# 与 generators/games/ 的 kid / teen 面板、按钮和反馈配色一致。
SCENE_COLORS: dict[str, dict[str, str]] = {
    "kid": {
        "sky": "#4FB3FF", "land": "#B36BFF", "ink": "#2B2340", "muted": "#554461",
        "paper": "#FFF8EA", "rim": "#FFFFFF", "well": "#FFEAC8", "line": "#E1BF88",
        "card": "#FFFFFF", "ledge": "#D5C2A0", "accent": "#FFC93C", "on-accent": "#3C290B",
        "accent-ledge": "#E9A100", "accent-light": "#FFE272", "ribbon": "#FF7A6B",
        "on-ribbon": "#3B2035", "good": "#216742", "good-soft": "#C8F1BA",
        "bad": "#972B42", "bad-soft": "#FFDED7", "green": "#5CC46B",
        "shadow": "#38285838", "glint": "#FFFFFF9E",
    },
    "teen": {
        "sky": "#263E59", "land": "#101720", "ink": "#F3F6FB", "muted": "#D1DFED",
        "paper": "#142230ED", "rim": "#4B6680", "well": "#0D1925", "line": "#59718B",
        "card": "#223447", "ledge": "#101B28", "accent": "#FFC778", "on-accent": "#1E160E",
        "accent-ledge": "#CF9A5A", "accent-light": "#FFD392", "ribbon": "#473826",
        "on-ribbon": "#FFD392", "good": "#A2E9BD", "good-soft": "#193C36",
        "bad": "#FF9DA9", "bad-soft": "#432737", "green": "#9ED4C2",
        "shadow": "#0006", "glint": "#B6DFFF20",
    },
}


def theme_colors(profile: Profile | None) -> dict[str, str]:
    base = THEME_COLORS.get(profile.theme, _DEFAULT_COLORS) if profile is not None else _DEFAULT_COLORS
    return {**base, **GLOW}


def theme_css(profile: Profile | None = None) -> str:
    """注入纸面变量，以及由场景产物模板选用的游戏主题变量。"""
    c = theme_colors(profile)
    neutrals = "".join(f"--{k}:{v};" for k, v in PAPER.items())
    style = profile.scene_style if profile is not None else None
    scene = ""
    if style in SCENE_COLORS:
        scene = f"--scene-style:{style};" + "".join(f"--scene-{k}:{v};" for k, v in SCENE_COLORS[style].items())
    return (
        f":root{{--primary:{c['primary']};--primary-deep:{c['deep']};--primary-soft:{c['soft']};--accent:{c['accent']};"
        f"--glow:{c['glow']};--glow-deep:{c['glow_deep']};--glow-soft:{c['glow_soft']};"
        f"{neutrals}{scene}}}"
    )


def palette_brief(profile: Profile) -> str:
    """给动画提示词的配色说明。"""
    c = theme_colors(profile)
    p = PAPER
    return (
        f"主色（墨色）{c['primary']}（已访问 / 已完成元素的描边、选中、主按钮），深色 {c['deep']}（强调文字），浅底 {c['soft']}（说明区、已访问元素的底）；"
        f"琥珀 {c['glow']}（浅 {c['glow_soft']}，琥珀底上只放墨色或深字 {c['glow_deep']}）是唯一的彩色，"
        "只用于当前元素 / 正在比较 / 正在变化的高亮（当前 = 琥珀实心，正在比较 = 琥珀浅底 + 琥珀描边）。"
        f"动画嵌在一张白色面板上：页面与画布底一律用 {p['paper']}（或浅灰 {p['page']}），不要深色底、不要暖黄纸色底；"
        f"卡片/分区用 {p['line']} 1px 细描边、圆角 8（分隔线 {p['line-soft']}）区分，不要阴影；正文墨色 {p['ink']}，次要文字 {p['ink-2']}；"
        "字体只用无衬线系统字体栈 'Noto Sans SC', 'PingFang SC', 'Microsoft YaHei', sans-serif，数字 / 代码用等宽字体，不要衬线字体；"
        f"红绿只在表示对 / 错时用：{p['success']} / {p['danger']}（浅底 {p['success-soft']} / {p['danger-soft']}）；"
        f"行动按钮（开始、下一步）高 40、圆角 6：主按钮墨色 {p['ink']} 底白字，次按钮白底 + #C7CED9 描边。"
        "不要用紫色、靛蓝色、蓝色或渐变背景。"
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
    # 预计耗时（秒）；None = 按 settings [expected_seconds] 的模态值（算法演示这类秒出的生成器自己给）
    expected_seconds: int | None = None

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


# ---------------------------------------------------------------- 产物说明（brief）
# 每个生成器产出 Artifact 时往 meta["brief"] 写一段纯文本，给小灯看"工作区这张纸上是什么"：
# 学生问"这道题 / 我的代码 / 这一步"时，编排器把它和前端发来的实时状态一起注入系统提示。
BRIEF_LIMIT = 1500

# 模态的中文名（与前端 lib/theme.ts 的工作区标签对应）
MODALITY_LABELS: dict[str, str] = {
    "animation": "演示",  # K12 的动画也归这一类，不叫"算法演示"（前端 lib/theme.ts 同名）
    "game": "练习",
    "codelab": "编程",
    "material": "讲义与习题",
    "storybook": "绘本",
    "play": "小游戏",     # 游戏版"玩一玩"（agent/games.py 渲染，POST /api/lesson/activity 出）
}
# 生成器名 → 模态（老产物 meta 里可能没有 modality，只有 generator）
GENERATOR_MODALITY: dict[str, str] = {
    "create_animation": "animation",
    "create_algo_demo": "animation",
    "create_quiz": "game",
    "create_codelab": "codelab",
    "create_material": "material",
    "create_storybook": "storybook",
}

_WIDGET_CONFIG = re.compile(r"<script\b[^>]*\bid\s*=\s*[\"']widget-config[\"'][^>]*>(.*?)</script>", re.S | re.I)
_INVISIBLE = re.compile(r"<(script|style|noscript|template)\b[^>]*>.*?</\1\s*>", re.S | re.I)
_ANY_TAG = re.compile(r"<[^>]+>")


def truncate(text: str, limit: int) -> str:
    """去掉首尾空白；超过 limit 个字符就截断并加"……"。"""
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    return text[:limit].rstrip() + "……"


def widget_config(html: str | None) -> dict | None:
    """取 HTML 里 `<script type="application/json" id="widget-config">` 的 JSON；没有或解析失败返回 None。"""
    if not html:
        return None
    m = _WIDGET_CONFIG.search(html)
    if not m:
        return None
    try:
        cfg = json.loads(m.group(1).strip())
    except (json.JSONDecodeError, ValueError):
        return None
    return cfg if isinstance(cfg, dict) else None


def visible_text(html: str | None) -> str:
    """HTML 去掉 script / style 与标签后的可见文字（空白压成单个空格）。"""
    if not html:
        return ""
    text = _ANY_TAG.sub(" ", _INVISIBLE.sub(" ", html))
    return re.sub(r"\s+", " ", htmllib.unescape(text)).strip()


def _variable_text(v: Any) -> str:
    if isinstance(v, str):
        return v
    if not isinstance(v, dict):
        return str(v)
    name = v.get("label") or v.get("name") or ""
    lo, hi, unit = v.get("min"), v.get("max"), v.get("unit") or ""
    rng = f" {lo}～{hi}{unit}" if lo is not None and hi is not None else ""
    default = f"，默认 {v['default']}{unit}" if v.get("default") is not None else ""
    return f"{name}{rng}{default}".strip()


def animation_brief(html: str | None, title: str = "") -> str:
    """动画：从 widget-config 取 title / description / steps / variables；取不到就退回可见文字前 800 字。"""
    cfg = widget_config(html)
    steps = cfg.get("steps") if cfg else None
    if cfg and (cfg.get("description") or steps):
        lines = [f"动画《{cfg.get('title') or title}》"]
        if cfg.get("description"):
            lines.append(f"演示了什么：{cfg['description']}")
        if isinstance(steps, list) and steps:
            lines.append(f"分 {len(steps)} 步：")
            lines += [f"第 {i} 步：{s}" for i, s in enumerate(steps, start=1)]
        variables = [t for t in (_variable_text(v) for v in cfg.get("variables") or []) if t]
        if variables:
            lines.append("可调参数：" + "；".join(variables))
        return truncate("\n".join(lines), BRIEF_LIMIT)
    text = truncate(visible_text(html), 800)
    return f"动画《{title}》页面上的文字：{text}" if text else f"动画《{title}》"


def artifact_modality(artifact: dict) -> str:
    """产物的模态：meta.modality → meta.generator 对照 → kind 推断（material / 其余按 html 里的配置猜）。"""
    meta = artifact.get("meta") or {}
    if meta.get("modality") in MODALITY_LABELS:
        return meta["modality"]
    if meta.get("generator") in GENERATOR_MODALITY:
        return GENERATOR_MODALITY[meta["generator"]]
    if artifact.get("kind") == "material":
        return "material"
    cfg = widget_config(artifact.get("html")) or {}
    if isinstance(cfg.get("items"), list):
        return "game"
    if cfg.get("starterCode") is not None or cfg.get("goal"):
        return "codelab"
    return "animation"


def brief_of(artifact: dict) -> str:
    """产物说明：有 meta.brief 就用；老产物（库里没存 brief）按内容现算。"""
    meta = artifact.get("meta") or {}
    if isinstance(meta.get("brief"), str) and meta["brief"].strip():
        return meta["brief"]
    title = artifact.get("title") or ""
    modality = artifact_modality(artifact)
    try:
        if modality == "material":
            from .material import build_brief as material_brief

            return material_brief(artifact.get("data") or {}, title)
        cfg = widget_config(artifact.get("html"))
        if modality == "game" and cfg and cfg.get("items"):
            from .quiz import build_brief as quiz_brief

            return quiz_brief(cfg)
        if modality == "codelab" and cfg and cfg.get("goal"):
            from .codelab import build_brief as codelab_brief

            return codelab_brief(cfg)
        if modality == "animation" and cfg and cfg.get("algo"):
            from .algo_demo import build_brief as algo_demo_brief

            return algo_demo_brief(cfg)
    except Exception:  # noqa: BLE001 —— 兜底只求有东西可看，配置格式不对就退回去标签文本
        pass
    if modality == "animation":
        return animation_brief(artifact.get("html"), title)
    text = truncate(visible_text(artifact.get("html")), 800)
    return f"《{title}》页面上的文字：{text}" if text else f"《{title}》"
