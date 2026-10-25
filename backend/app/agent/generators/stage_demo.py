"""舞台动画生成器（create_stage_demo）："模型写剧本，我们来演"。

产物 = 固定渲染器 stage.html + `stage/_core.js`（剧本解释器）+ `stage/_render.js`（SVG 布局与动效），
widget-config = {title, intro, script, kind, source, topicId}，与 algo_demo 同一套契约（自包含 HTML、WIDGET_PROGRESS / WIDGET_STATE、
播到最后一步 WIDGET_EVENT demo_done {algo: "stage"}）。

两条路：
- 规则命中（`stage_scripts.match_request`：先序 / 中序 / 后序 / 层次 / 建树 / 术语 / 五种形态 / 顺序存储 / 性质……）→
  确定性剧本（答案由 ds/tree.py 算），不调模型，1 s 内出；
- 否则让 `gpt-6-sol`（reasoning low）按 `templates/generators/stage.md` 写剧本 JSON，`stage_scripts.validate` 校验；
  不过就把错误贴回去重试一次，再不过抛错（编排器会告诉模型生成失败、改用文字或别的演示工具）。
"""

from __future__ import annotations

import json
import logging
from html import escape

from ...config import TEMPLATES_DIR, get_settings
from .. import llm, prompts
from .. import stage_scripts as ss
from .base import BRIEF_LIMIT, Artifact, GenContext, Generator, theme_css, topic_brief, truncate

log = logging.getLogger("wickmind.stage")

_TEMPLATE = TEMPLATES_DIR / "generators" / "stage.html"
_JS_DIR = TEMPLATES_DIR / "generators" / "stage"
_JS = ["_core.js", "_render.js"]


def _script_tag(name: str) -> str:
    js = (_JS_DIR / name).read_text(encoding="utf-8")
    if "</script" in js.lower():  # pragma: no cover
        raise ValueError(f"{name} 里不能出现 </script")
    return f"<script>\n{js}\n</script>"


def render_html(cfg: dict, theme: str = "") -> str:
    payload = json.dumps(cfg, ensure_ascii=False).replace("</", "<\\/")
    html = _TEMPLATE.read_text(encoding="utf-8")
    html = html.replace("__THEME__", theme or theme_css()).replace("__TITLE__", escape(cfg.get("title") or "舞台演示"))
    html = html.replace("__CONFIG__", payload)
    return html.replace("__SCRIPTS__", "\n".join(_script_tag(n) for n in _JS))


def build_brief(cfg: dict) -> str:
    script = cfg.get("script") or {}
    src = "确定性剧本：" + ss.KIND_NAMES.get(cfg.get("kind") or "", cfg.get("kind") or "") if cfg.get("source") == "rule" else "小灯写的剧本"
    lines = [f"舞台演示《{script.get('title') or cfg.get('title') or ''}》（{src}）。"]
    if script.get("intro"):
        lines.append(f"说明：{script['intro']}")
    try:
        lines.append("画面：" + "；".join(ss.scene_text(script)) + "。")
        fin = ss.final_text(script)
        if fin:
            lines.append("播完时：" + "；".join(fin) + "。")
    except Exception:  # noqa: BLE001 —— brief 只求有东西可看
        pass
    lines.append("页面：主区是树 / 数组（当前元素琥珀色、已访问浅琥珀底），旁边是栈、队列、序列，底部是代码（当前行高亮）；"
                 "每一步下方一句大字解说；控制条可播放 / 暂停 / 上一步 / 下一步 / 重置 / 调速度，「投影」按钮把字号和结点放大 1.4 倍。")
    steps = script.get("steps") or []
    lines.append(f"共 {len(steps)} 步：")
    lines += [f"{i}. {st.get('say', '')}" for i, st in enumerate(steps, start=1)]
    return truncate("\n".join(lines), BRIEF_LIMIT)


def build_config(script: dict, *, kind: str | None, source: str, topic_id: str | None) -> dict:
    return {"title": script["title"], "intro": script.get("intro") or "", "script": script, "kind": kind,
            "source": source, "topicId": topic_id}


def make_artifact(cfg: dict, profile=None, generator_name: str = "create_stage_demo") -> Artifact:
    return Artifact(
        kind="html",
        title=cfg["title"],
        html=render_html(cfg, theme_css(profile)),
        meta={
            "generator": generator_name,
            "modality": "animation",
            "topic_id": cfg.get("topicId"),
            "stage_kind": cfg.get("kind"),
            "source": cfg.get("source"),
            "steps": len(cfg["script"].get("steps") or []),
            "brief": build_brief(cfg),
        },
    )


def deterministic(args: dict) -> tuple[str, dict] | None:
    """工具参数 → 规则匹配结果；没有 request 但给了 order 时按遍历处理。"""
    req = str(args.get("request") or "")
    tree = args.get("tree") if isinstance(args.get("tree"), str) else None
    order = args.get("order") if isinstance(args.get("order"), str) else None
    return ss.match_request(req, tree=tree, order=order)


def _model_input(args: dict, ctx: GenContext, errors: list[str]) -> str:
    parts = [f"## 要演示的内容\n{str(args.get('request') or '').strip()}"]
    if args.get("tree"):
        parts.append(f"## 指定的树\n{args['tree']}")
    if args.get("order"):
        parts.append(f"## 指定的遍历次序\n{args['order']}")
    if args.get("context"):
        parts.append(f"## 上下文（老师当场的话 / 课件页）\n{str(args['context'])[:3000]}")
    tb = topic_brief(ctx)
    if tb:
        parts.append(f"## 当前知识点\n{tb}")
    if ctx.references:
        parts.append(f"## 教材资料（术语与讲法以此为准）\n{ctx.references[:4000]}")
    if errors:
        parts.append("## 上一次的剧本没通过校验，请改正后重新输出完整 JSON\n" + "\n".join(f"- {e}" for e in errors))
    return "\n\n".join(parts)


async def write_script(args: dict, ctx: GenContext) -> dict:
    """让模型写剧本：校验失败重试一次，再失败抛 ScriptError。"""
    s = get_settings()
    instructions = prompts.build("generators/stage", {"pack": ctx.pack, "profile": ctx.profile})
    errors: list[str] = []
    for attempt in range(2):
        ctx.report("writing", attempt, "小灯在写剧本" if attempt == 0 else "剧本有问题，正在改")
        text = await llm.generate_text(
            model=s.models.generator,
            instructions=instructions,
            input=_model_input(args, ctx, errors),
            reasoning_effort=s.models.generator_reasoning_effort,
            max_output_tokens=8000,
        )
        try:
            return ss.validate(text)
        except ss.ScriptError as e:
            log.warning("舞台剧本第 %d 次校验失败：%s", attempt + 1, e)
            errors = [str(e)]
    raise ss.ScriptError("剧本两次都没通过校验：" + errors[0])


class StageDemoGenerator(Generator):
    name = "create_stage_demo"
    modality = "animation"
    status_text = "正在准备舞台演示……"
    expected_seconds = None   # 规则路径 1 s、模型路径按 settings [expected_seconds] animation：见 estimate_seconds()
    description = (
        "在工作区放一段**舞台动画**（统一的投影级渲染器：树 / 数组 / 链表 / 栈 / 队列 / 序列 / 代码 / 说明框，"
        "逐步播放、每步一句大字解说，可投影放大）。用一句话描述要演示什么即可（request），常见请求秒出、答案由程序计算："
        "先序 / 中序 / 后序遍历（带递归工作栈和代码行）、层次遍历（带队列）、按先序次序建立二叉链表、"
        "树的术语（根、叶子、结点的度、树的度、层次、深度，可说“画一棵 8 个结点的树”）、二叉树的五种基本形态、"
        "二叉树的顺序存储、二叉树的性质（第 i 层至多 2^(i-1)、深度 k 至多 2^k−1、n0 = n2 + 1）；"
        "其它概念或过程会由小灯现写剧本（约 10～20 秒）。**演示 / 动画类请求优先用它**；"
        "需要学生自己改输入重放的标准算法（排序、图、哈夫曼、线索化、KMP 等）用 create_algo_demo，两者都不合适才用 create_animation。"
        "调用前用一句话告诉对方要看演示；调用后说重点看哪一步，不要把每一步复述一遍。"
    )
    parameters = {
        "type": "object",
        "properties": {
            "request": {"type": "string", "description": "要演示什么，一句话（照抄老师 / 学生的原话最好），例如“后序遍历 AB#D##C##”“画一棵 8 个结点的树，把根、叶子、度和层次标出来”"},
            "tree": {"type": "string", "description": "可选：指定的树。二叉树用扩展先序串（空子树写 #，如 ABD##E##C#F##）；一般树用括号表示（如 A(B(E,F),C,D(G))）"},
            "order": {"type": "string", "enum": ["pre", "in", "post", "level"], "description": "可选：遍历次序"},
            "context": {"type": "string", "description": "可选：上下文，例如老师刚说的话、当前课件页的文字"},
            "topic_id": {"type": "string", "description": "可选：知识点 id（用于记录学习）"},
        },
        "required": ["request"],
    }

    def estimate_seconds(self, args: dict | None) -> int | None:
        """规则能命中 → 1 s；否则 None（= settings [expected_seconds] 的 animation）。"""
        try:
            return 1 if deterministic(args or {}) else None
        except ss.ScriptError:
            return 1

    async def run(self, args: dict, ctx: GenContext) -> Artifact:
        topic_id = args.get("topic_id") or (ctx.topic.id if ctx.topic else None)
        hit = deterministic(args)   # 显式给的 tree 不合法会抛 ScriptError（中文原因）
        if hit is not None:
            kind, params = hit
            script, source = ss.build(kind, params), "rule"
        else:
            if not str(args.get("request") or "").strip():
                raise ss.ScriptError("没说要演示什么（request 为空）")
            script, source, kind = await write_script(args, ctx), "model", None
        cfg = build_config(script, kind=kind, source=source, topic_id=topic_id)
        return make_artifact(cfg, ctx.profile, self.name)
