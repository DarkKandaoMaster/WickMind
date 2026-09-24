"""编程环境生成器：模型只写练习配置（JSON），运行器是固定模板 codelab.html（Pyodide）。

参考答案会在本机 Python 子进程里跑一遍：期望输出以真实运行结果为准，跑不通就把 expectedOutput 清空
（只靠 checkCode 判定），避免模型"心算"错误导致学生永远通不过。
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from ...config import TEMPLATES_DIR, get_settings
from .. import llm, prompts
from .base import BRIEF_LIMIT, Artifact, GenContext, Generator, theme_css, topic_brief, truncate

log = logging.getLogger("wickmind.codelab")

_TEMPLATE = TEMPLATES_DIR / "generators" / "codelab.html"
_FENCE = re.compile(r"^\s*```(?:json)?\s*\n(.*?)\n```\s*$", re.S)
MAX_HINTS = 2


def parse_config(raw: str) -> dict:
    text = raw.strip()
    m = _FENCE.match(text)
    if m:
        text = m.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < 0:
        raise ValueError("生成器没有返回 JSON")
    cfg = json.loads(text[start : end + 1])
    for key in ("title", "goal", "starterCode", "solution"):
        if not cfg.get(key):
            raise ValueError(f"练习配置缺少 {key}")
    cfg.setdefault("expectedOutput", "")
    cfg.setdefault("checkCode", "")
    hints = cfg.get("hints")
    # 提示最多两条：运行器的"看答案"在提示用完之后出现，也就是提示两次后才给参考答案
    cfg["hints"] = [str(h) for h in hints if h][:MAX_HINTS] if isinstance(hints, list) else []
    cfg.setdefault("successMessage", "")
    cfg.setdefault("packages", [])
    return cfg


def run_python(code: str, timeout: float = 5.0) -> tuple[bool, str]:
    """在隔离子进程里跑一段代码，返回 (成功, 标准输出/错误)。"""
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "solution.py"
        path.write_text(code, encoding="utf-8")
        try:
            r = subprocess.run(
                [sys.executable, "-I", "-X", "utf8", str(path)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=timeout,
                cwd=d,
                stdin=subprocess.DEVNULL,
            )
        except subprocess.TimeoutExpired:
            return False, "超时"
    if r.returncode != 0:
        lines = (r.stderr or "").strip().splitlines()
        return False, lines[-1] if lines else "运行失败"
    return True, r.stdout


def verify_config(cfg: dict) -> dict:
    """用真实运行结果校正 expectedOutput；顺带跑一遍 checkCode 确认答案能通过检查。"""
    ok, out = run_python(cfg["solution"])
    if not ok:
        log.warning("参考答案跑不通：%s", out)
        cfg["expectedOutput"] = ""
        cfg["_verified"] = False
        return cfg
    cfg["expectedOutput"] = out
    if cfg.get("checkCode"):
        ok2, err = run_python(cfg["solution"] + "\n\n" + cfg["checkCode"])
        if not ok2:
            log.warning("checkCode 对参考答案不通过，已移除：%s", err)
            cfg["checkCode"] = ""
    cfg["_verified"] = True
    return cfg


def build_brief(cfg: dict) -> str:
    """给小灯看的编程练习说明：题目、起始代码、参考答案、检查代码、提示、期望输出（各段先各自截断）。"""
    parts = [f"编程练习《{cfg.get('title', '')}》", f"题目：{truncate(str(cfg.get('goal', '')), 300)}"]
    for label, key, limit in (("起始代码", "starterCode", 400), ("参考答案", "solution", 500), ("检查代码", "checkCode", 300)):
        if cfg.get(key):
            parts.append(f"{label}：\n{truncate(str(cfg[key]), limit)}")
    hints = [str(h) for h in cfg.get("hints") or [] if h]
    if hints:
        parts.append("提示：" + "；".join(f"{i}. {h}" for i, h in enumerate(hints, start=1)))
    if cfg.get("expectedOutput"):
        parts.append(f"期望输出：\n{truncate(str(cfg['expectedOutput']), 200)}")
    return truncate("\n".join(parts), BRIEF_LIMIT)


def render_html(cfg: dict, theme: str = "") -> str:
    public = {k: v for k, v in cfg.items() if not k.startswith("_")}
    payload = json.dumps(public, ensure_ascii=False).replace("</", "<\\/")
    return _TEMPLATE.read_text(encoding="utf-8").replace("__CONFIG__", payload).replace("__TITLE__", public["title"]).replace("__THEME__", theme or theme_css())


class CodelabGenerator(Generator):
    name = "create_codelab"
    modality = "codelab"
    status_text = "正在准备编程练习……"
    description = (
        "生成一道可以在浏览器里直接运行 Python 的编程小练习（带起始代码、运行、检查、逐级提示、参考答案），"
        "显示在学生右侧的工作区。适用于：学生想动手写代码、试试某个语法/算法，或者概念讲完后需要一个编程小任务巩固。"
        "调用前先用一句话告诉学生要练什么；调用后只说怎么开始、卡住了可以点提示，不要把答案讲出来。"
    )
    parameters = {
        "type": "object",
        "properties": {
            "topic_id": {"type": "string", "description": "知识点清单里对应的 id"},
            "title": {"type": "string", "description": "练习标题，中文，10 字以内"},
            "task": {"type": "string", "description": "要学生做什么，2～4 句；包括用到的语法/算法和难度要求"},
            "focus": {"type": "string", "description": "这道题重点练的一个知识点"},
        },
        "required": ["title", "task"],
    }

    async def run(self, args: dict, ctx: GenContext) -> Artifact:
        s = get_settings()
        instructions = prompts.build("generators/codelab", {"pack": ctx.pack, "profile": ctx.profile})
        brief = (
            f"请设计练习「{args['title']}」。\n\n{topic_brief(ctx)}\n\n"
            f"## 任务\n{args['task']}\n\n## 重点练\n{args.get('focus') or '（见任务）'}\n"
        )
        if ctx.references:
            brief += f"\n## 课程资料（讲法与深度以此为准）\n{ctx.references}\n"
        raw = await llm.generate_text(
            model=s.models.generator,
            instructions=instructions,
            input=brief,
            reasoning_effort=s.models.generator_reasoning_effort,
            max_output_tokens=4000,
        )
        cfg = parse_config(raw)
        cfg = await asyncio.to_thread(verify_config, cfg)
        return Artifact(
            kind="html",
            title=cfg["title"],
            html=render_html(cfg, theme_css(ctx.profile)),
            meta={
                "generator": self.name,
                "topic_id": args.get("topic_id") or (ctx.topic.id if ctx.topic else None),
                "verified": cfg.get("_verified", False),
                "brief": build_brief(cfg),
            },
        )
