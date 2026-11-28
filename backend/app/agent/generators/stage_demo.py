"""舞台动画生成器（create_stage_demo）："模型写剧本，我们来演"。

产物 = 固定渲染器 stage.html + `stage/_core.js`（剧本解释器）+ `stage/_render.js`（SVG 布局与动效），
widget-config = {title, intro, script, kind, source, topicId}，与 algo_demo 同一套契约（自包含 HTML、WIDGET_PROGRESS / WIDGET_STATE、
播完最后一拍 WIDGET_EVENT demo_done {algo: "stage"}）。播放交给共享播放器 WMPlayer（`player.inject_player` 内联进 HTML）：
产物一可见就自动讲（每步一句字幕 / 旁白，动效补间跟着节拍走），隐藏时暂停；底部控件条有 暂停·继续 / 重播 / 上一步 / 下一步 /
进度 / 倍速 + 「投影」。地址 `#step=N` 停在第 N 拍、`#autoplay=0` 不自动播、`#proj` 投影模式，可组合。

两条路：
- 规则命中（`stage_scripts.match_request`：先序 / 中序 / 后序 / 层次 / 建树 / 术语 / 五种形态 / 顺序存储 / 性质……）→
  确定性剧本（答案由 ds/tree.py 算），不调模型，1 s 内出；
- 否则让 `models.generator`（gpt-6.2-astra，reasoning low）按 `templates/generators/stage.md` 写剧本 JSON，`stage_scripts.validate` 校验；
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
from .player import inject_player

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
    html = html.replace("__SCRIPTS__", "\n".join(_script_tag(n) for n in _JS))
    return inject_player(html)   # 共享播放器内联在 widget-config 与渲染脚本之前（占位 <!--WM_PLAYER-->）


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
    lines.append("页面：打开就自动一步步讲（舞台上方一句大字字幕，可配音朗读），主区是树 / 数组（当前元素琥珀色、已访问浅琥珀底），"
                 "旁边是栈、队列、序列，底部是代码（当前行高亮）；底部控件条可暂停 / 继续、重播、上一步 / 下一步、调速度，"
                 "「投影」按钮把字号和结点放大 1.4 倍。")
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


def clean_args(args: dict) -> tuple[dict, list[str]]:
    """模型给的 tree / order 先检查一遍：不合法的丢掉（不抛），原因记成 warning，后面写进给生成器模型的提示。"""
    out, warns = dict(args or {}), []
    tree = out.get("tree")
    if tree is not None and not (isinstance(tree, str) and tree.strip()):
        out.pop("tree", None)
    elif isinstance(tree, str):
        try:
            out["tree"] = ss.parse_tree(tree).norm
        except ss.ScriptError as e:
            out.pop("tree", None)
            warns.append(f"你之前给的树串「{tree.strip()[:60]}」不合法：{e}")
    order = out.get("order")
    if order not in (None, "", "pre", "in", "post", "level"):
        out.pop("order", None)
        warns.append(f"order 只能是 pre / in / post / level，不能是「{str(order)[:20]}」")
    return out, warns


def deterministic(args: dict) -> tuple[str, dict] | None:
    """工具参数 → 规则匹配结果（kind 只由原话决定；参数先经 clean_args 丢掉非法的，所以这里不抛）。"""
    a, _ = clean_args(args)
    return ss.match_request(str(a.get("request") or ""), tree=a.get("tree"), order=a.get("order"))


def _model_input(args: dict, ctx: GenContext, errors: list[str], warns: list[str] | None = None) -> str:
    parts = [f"## 要演示的内容\n{str(args.get('request') or '').strip()}"]
    if args.get("tree"):
        parts.append(f"## 指定的树\n{args['tree']}")
    if args.get("order"):
        parts.append(f"## 指定的遍历次序\n{args['order']}")
    if args.get("context"):
        parts.append(f"## 上下文（前面的对话 / 学生正在看的内容）\n{str(args['context'])[:3000]}")
    tb = topic_brief(ctx)
    if tb:
        parts.append(f"## 当前知识点\n{tb}")
    if ctx.references:
        parts.append(f"## 教材资料（术语与讲法以此为准）\n{ctx.references[:4000]}")
    if warns:
        parts.append("## 注意（调用参数有问题，已忽略）\n" + "\n".join(f"- {w}" for w in warns)
                     + "\n- 扩展先序串：每个字符一个结点，空子树写 #，n 个结点恰好 n+1 个 #，例如 AB#D##C##")
    if errors:
        parts.append("## 上一次的剧本没通过校验，请改正后重新输出完整 JSON\n" + "\n".join(f"- {e}" for e in errors))
    return "\n\n".join(parts)


async def write_script(args: dict, ctx: GenContext, warns: list[str] | None = None) -> dict:
    """让模型写剧本：校验失败重试一次，再失败抛 ScriptError。warns = 调用参数的问题（写进提示）。"""
    s = get_settings()
    instructions = prompts.build("generators/stage", {"pack": ctx.pack, "profile": ctx.profile})
    errors: list[str] = []
    for attempt in range(2):
        ctx.report("writing", attempt, "小灯在写剧本" if attempt == 0 else "剧本有问题，正在改")
        text = await llm.generate_text(
            model=s.models.generator,
            instructions=instructions,
            input=_model_input(args, ctx, errors, warns),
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
        "打开就自动一步步讲、每步一句大字字幕，底部有暂停 / 重播 / 上一步 / 下一步 / 速度，可投影放大）。用一句话描述要演示什么即可（request），常见请求秒出、答案由程序计算："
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
            "request": {"type": "string", "description": "要演示什么，一句话（照抄学生的原话最好），例如“后序遍历 AB#D##C##”“画一棵 8 个结点的树，把根、叶子、度和层次标出来”"},
            "tree": {"type": "string", "description": "可选：指定的树。二叉树用扩展先序串：按先序每个字符一个结点，空子树写 #，"
                                                     "n 个结点恰好 n+1 个 #（例如 \"AB#D##C##\" = 根 A、左孩子 B、B 的右孩子 D、右孩子 C）；"
                                                     "一般树用括号表示（如 A(B(E,F),C,D(G))）。拿不准就不填，在 request 里用文字描述"},
            "order": {"type": "string", "enum": ["pre", "in", "post", "level"], "description": "可选：遍历次序"},
            "context": {"type": "string", "description": "可选：上下文，例如前面的对话、学生正在看的讲义文字"},
            "topic_id": {"type": "string", "description": "可选：知识点 id（用于记录学习）"},
        },
        "required": ["request"],
    }

    def estimate_seconds(self, args: dict | None) -> int | None:
        """规则能命中 → 1 s；否则 None（= settings [expected_seconds] 的 animation）。"""
        try:
            return 1 if deterministic(args or {}) else None
        except Exception:  # noqa: BLE001 —— 估时不能让流程出错
            return None

    async def run(self, args: dict, ctx: GenContext) -> Artifact:
        topic_id = args.get("topic_id") or (ctx.topic.id if ctx.topic else None)
        clean, warns = clean_args(args)   # 非法的 tree / order 丢掉、不抛，原因带给模型
        for w in warns:
            log.warning("create_stage_demo 参数不合法，已忽略：%s", w)
        hit = ss.match_request(str(clean.get("request") or ""), tree=clean.get("tree"), order=clean.get("order"))
        script = None
        if hit is not None:
            kind, params = hit
            try:
                script, source = ss.build(kind, params), "rule"
            except ss.ScriptError as e:   # 例如树太深、不适合这个演示：交给模型写
                log.warning("确定性剧本 %s 建不出来，改由模型写：%s", kind, e)
                warns.append(f"按「{ss.KIND_NAMES.get(kind, kind)}」直接生成失败：{e}")
        if script is None:
            if not str(clean.get("request") or "").strip():
                raise ss.ScriptError("没说要演示什么（request 为空）" + ("；" + "；".join(warns) if warns else ""))
            script, source, kind = await write_script(clean, ctx, warns), "model", None
        cfg = build_config(script, kind=kind, source=source, topic_id=topic_id)
        return make_artifact(cfg, ctx.profile, self.name)
