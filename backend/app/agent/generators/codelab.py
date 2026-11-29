"""编程生成器（C / C++ / Python，方案 §5.4、三语言契约 §3）：题库优先（packs/<pack>/labs/<topic>/），没有再让模型按 §4.6 schema 出题。

- 每个用例的 expected 一律用运行器跑主语言参考答案得到（runner.expected_outputs，带缓存）；题库里写的 expected
  与重算不一致时记日志、以重算为准。模型出的题跑不通就重试一次，再失败抛错——不给学生一道坏题。
- 其它语言版本（题库 variants）：每个版本的 solution 也真跑（有缓存），输出按 compare 与主语言 expected 一致才保留；
  跑不通 / 不一致 / 该语言的编译器或解释器不可用 → 记 warning 并丢掉这个语言（不给学生一个过不了的版本）。
  编译器不可用但 Python 可用时，纯 Python 版本仍可对照题库写的 expected 验证。
- 语言由学段决定：profile.code_langs（c / cpp / py 的子集，第一个是默认）。题库题按它过滤语言版本
  （restrict_langs：主语言不在里面时改用 code_langs 里第一个该题有的语言当主语言；一个都没有 → 这道题不出）；
  模型兜底只用 code_langs 里工具可用的语言出题（默认 = 第一个可用的），"可用语言 / 默认"一行由 lang_rule 生成后传给模板。
- 模型兜底（prompts generators/codelab.md + 课程包 prompts/codelab_notes.md）只出主语言的题，不带 variants（模型输出里的 variants 会被丢掉）。
- 产物 ``Artifact(kind="html")``：
    data = {lab_id, lang(主), langs: [主语言, ...], mode,
            private: {tests: [{name, stdin, expected, hidden}], compare, time_limit_ms, solution(主), solutions: {lang: solution}}}
    隐藏用例与参考答案只在 data.private（服务端判题 /api/code/submit 读库里完整的 data；
    SSE / 会话详情输出时由 Artifact.to_dict(public=True) / public_artifact() 剥掉）。
- HTML 运行器是固定模板 codelab.html（无 Pyodide、无 CDN）；widget-config 只放公开字段：
    {title, goal, mode, lang, langs, code_langs, source, starter, starters: {lang: starter}, tests: [可见用例 {name, stdin, expected}],
     total, hints, hints_by_lang: {lang: hints}（只放与顶层 hints 不同的）, artifact_id, topicId}
    langs = 本题有起始代码的语言（主语言在前）；code_langs = 本学段允许的语言（编辑器上方只该出现这些切换项）。
  iframe 不能请求后端：运行 / 提交经 postMessage 交给 workspace-panel 代发（CODE_RUN / CODE_SUBMIT → CODE_RESULT）。
- 顺带给练习生成器装上代码追踪题（fill + verify: run）的运行校验钩子 quiz.set_verify_hook。
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import uuid

from ...coderun import runner
from ...config import TEMPLATES_DIR, get_settings
from .. import labbank, llm, prompts, quizbank
from . import quiz
from .base import BRIEF_LIMIT, Artifact, GenContext, Generator, theme_css, topic_brief, truncate

log = logging.getLogger("wickmind.codelab")

_TEMPLATE = TEMPLATES_DIR / "generators" / "codelab.html"
_FENCE = re.compile(r"^\s*```(?:json)?\s*\n(.*?)\n```\s*$", re.S)
MAX_HINTS = labbank.MAX_HINTS
_HAS_MAIN = re.compile(r"\bmain\s*\(")
MODE_CN = {"complete": "补全代码", "fix": "改错", "write": "从零写"}
LANG_CN = {"c": "C", "cpp": "C++", "py": "Python"}


class LabUnavailable(RuntimeError):
    """出不了题（编译器不可用 / 参考答案跑不通）。"""


# ---------------------------------------------------------------- 模型输出解析
def parse_model_lab(raw: str, topic_id: str | None, langs: list[str] | tuple[str, ...] | None = None) -> labbank.Lab:
    """模型输出的 JSON → Lab（id 由服务端生成，topic 用调用方的；模型写的 expected 不信，清掉）。

    langs = 允许的语言（第一个是默认）：模型没写 lang 时用默认，写了不在里面的抛 LabError（调用方会带着原因重试一次）。
    """
    text = raw.strip()
    m = _FENCE.match(text)
    if m:
        text = m.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < 0:
        raise ValueError("生成器没有返回 JSON")
    data = json.loads(text[start : end + 1])
    if not isinstance(data, dict):
        raise ValueError("生成器返回的不是 JSON 对象")
    allowed = set(labbank.Lab.model_fields) - {"variants"}  # 模型只出主语言
    data = {k: v for k, v in data.items() if k in allowed}
    data["id"] = labbank.new_id()
    data["topic"] = topic_id or "free"
    hints = data.get("hints")
    if isinstance(hints, list):
        data["hints"] = [str(h) for h in hints if h][:MAX_HINTS]
    tests = data.get("tests")
    if isinstance(tests, list):
        data["tests"] = [
            {k: v for k, v in t.items() if k in ("name", "stdin", "hidden")} for t in tests if isinstance(t, dict)
        ]
    if langs and not data.get("lang"):
        data["lang"] = langs[0]
    lab = labbank.validate_lab(data, where="模型出题")
    if langs and lab.lang not in langs:
        allowed = " / ".join(f"{LANG_CN.get(x, x)}（{x}）" for x in langs)
        raise labbank.LabError(f"模型出题：lang 写成了 {lab.lang}，这道题只能用 {allowed}")
    return lab


# ---------------------------------------------------------------- 学段语言
def profile_langs(profile) -> list[str]:
    """profile.code_langs 里认识的语言（顺序不变，第一个是默认）；没有 / 全不认识 = c、cpp、py 全开（老行为）。"""
    raw = list(getattr(profile, "code_langs", None) or [])
    out = [x for x in raw if x in labbank.LANGS]
    return out or ["cpp", "c", "py"]


def restrict_langs(lab: labbank.Lab, langs: list[str]) -> labbank.Lab | None:
    """按学段允许的语言裁剪一道题库题：只留 langs 里的语言版本。

    主语言在 langs 里 → 主语言不变、只丢掉不允许的 variants；主语言不在 → 改用 langs 顺序里第一个本题有的语言
    当主语言（它的 starter / solution / hints 提到顶层，原主语言若允许则降为 variant）；一个都没有 → None（这道题不出）。
    """
    have = lab.langs()
    allowed = [x for x in have if x in langs]
    if not allowed:
        return None
    if allowed == have:
        return lab
    if lab.lang in allowed:
        return lab.model_copy(update={"variants": {x: v for x, v in lab.variants.items() if x in allowed}})
    main = next(x for x in langs if x in allowed)
    top = lab.variant(main) or {}
    variants = {}
    for x in allowed:
        if x == main:
            continue
        v = lab.variant(x) or {}
        variants[x] = {"starter": v["starter"], "solution": v["solution"], "hints": v["hints"]}
    data = {**lab.model_dump(), "lang": main, "starter": top["starter"], "solution": top["solution"],
            "hints": top["hints"], "variants": variants}
    return labbank.validate_lab(data, where=f"题 {lab.id} 改用 {LANG_CN.get(main, main)} 作主语言")


def lang_rule(langs: list[str]) -> str:
    """给模型的"可用语言 / 默认"一行（按 profile.code_langs 现算，不写死在模板里）。"""
    names = [f"{LANG_CN.get(x, x)}（`{x}`）" for x in langs]
    if len(langs) == 1:
        return f"可用语言：{names[0]}。`lang` 只能写 `{langs[0]}`，starter / solution 都用这种语言写。"
    return (f"可用语言：{' / '.join(names)}，默认 `{langs[0]}`。`lang` 只能从这几个里选，"
            f"没有特别理由就用默认；starter / solution 都用 `lang` 指定的语言写。")


# ---------------------------------------------------------------- 期望输出
def compute_tests(lab: labbank.Lab) -> list[dict]:
    """参考答案真跑出每个用例的 expected（同步，放线程池调）。

    题库里写了 expected 的：与重算按 compare 规则比较，不一致记日志、以重算为准。
    编译器不可用时：题库题全部写了 expected 就照用（verified=False 由调用方看 runner.available()），否则抛 LabUnavailable。
    """
    tests = lab.tests_dicts()
    if not runner.available(lab.lang):
        if all(t.get("expected") is not None for t in tests):
            log.warning("%s不可用，编程题 %s 直接用题库里写的 expected", _tool_name(lab.lang), lab.id)
            return [{**t, "expected": t["expected"] or ""} for t in tests]
        raise LabUnavailable(f"{_tool_name(lab.lang)}不可用，暂时出不了编程题")
    try:
        outs = runner.expected_outputs(lab.solution, lab.lang, tests, lab.time_limit_ms)
    except runner.CodeRunError as e:
        raise LabUnavailable(f"编程题 {lab.id} 的参考答案跑不通：{e}") from e
    out = []
    for t, got in zip(tests, outs):
        given = t.get("expected")
        if given is not None and not runner.outputs_match(got, given, lab.compare):
            log.warning("编程题 %s 用例「%s」：题库 expected 与参考答案跑出的不一致，以重算为准（题库 %r，重算 %r）",
                        lab.id, t["name"], given[:200], got[:200])
        out.append({"name": t["name"], "stdin": t["stdin"], "expected": got, "hidden": bool(t.get("hidden"))})
    return out


def _tool_name(lang: str) -> str:
    return {"py": "Python 解释器", "cpp": "C++ 编译器"}.get(lang, "C 编译器")


def verified_variants(lab: labbank.Lab, tests: list[dict]) -> dict[str, dict]:
    """题库 variants 里能用的语言版本 {lang: {starter, solution, hints}}（同步，放线程池调）。

    每个版本的 solution 用 runner.expected_outputs 真跑（有缓存），输出按 lab.compare 与 tests 的 expected
    （主语言跑出来的）逐个比较；跑不通 / 不一致 / 该语言工具不可用 → 记 warning、丢掉这个语言。
    """
    out: dict[str, dict] = {}
    for lang in lab.langs()[1:]:
        v = lab.variant(lang)
        if v is None:
            continue
        name = LANG_CN.get(lang, lang)
        if not runner.available(lang):
            log.warning("编程题 %s 的 %s 版本没法验证（%s不可用），不提供", lab.id, name, _tool_name(lang))
            continue
        try:
            outs = runner.expected_outputs(v["solution"], lang, tests, lab.time_limit_ms)
        except runner.CodeRunError as e:
            log.warning("编程题 %s 的 %s 版本参考答案跑不通，不提供：%s", lab.id, name, e)
            continue
        bad = [t["name"] for t, got in zip(tests, outs) if not runner.outputs_match(got, t.get("expected") or "", lab.compare)]
        if bad:
            log.warning("编程题 %s 的 %s 版本参考答案在用例 %s 上与主语言输出不一致，不提供", lab.id, name, "、".join(bad))
            continue
        out[lang] = v
    return out


def prepare_lab(lab: labbank.Lab) -> tuple[list[dict], dict[str, dict]]:
    """compute_tests + verified_variants（同步，放线程池调）。"""
    tests = compute_tests(lab)
    return tests, verified_variants(lab, tests)


# ---------------------------------------------------------------- 配置 / brief / HTML
def widget_cfg(
    lab: labbank.Lab,
    tests: list[dict],
    artifact_id: str,
    topic_id: str | None,
    variants: dict[str, dict] | None = None,
    code_langs: list[str] | None = None,
) -> dict:
    """发给前端的配置：只有公开字段（无参考答案、无隐藏用例）。variants = verified_variants 的结果。

    code_langs = 学段允许的语言（编辑器上方的切换项）；主语言总在里面（不在就补到最前）。不传 = c / cpp / py 全开。
    """
    visible = [{"name": t["name"], "stdin": t["stdin"], "expected": t["expected"]} for t in tests if not t.get("hidden")]
    variants = variants or {}
    langs = [lab.lang, *[x for x in variants if x != lab.lang]]
    allowed = [x for x in (code_langs or ["cpp", "c", "py"]) if x in labbank.LANGS]
    if lab.lang not in allowed:
        allowed.insert(0, lab.lang)
    starters = {lab.lang: lab.starter, **{x: v["starter"] for x, v in variants.items()}}
    hints_by_lang = {x: list(v["hints"]) for x, v in variants.items() if list(v["hints"]) != list(lab.hints)}
    return {
        "title": lab.title,
        "goal": lab.goal.strip(),
        "mode": lab.mode,
        "lang": lab.lang,
        "langs": langs,
        "code_langs": allowed,
        "source": lab.source,
        "starter": lab.starter,
        "starters": starters,
        "tests": visible,
        "total": len(tests),
        "hints": list(lab.hints),
        "hints_by_lang": hints_by_lang,
        "artifact_id": artifact_id,
        "topicId": topic_id,
    }


def _one_line(s: str, limit: int) -> str:
    s = (s or "").replace("\r\n", "\n")
    s = s.rstrip("\n").replace("\n", "⏎")
    return truncate(s, limit) or "（空）"


def build_brief(cfg: dict) -> str:
    """给小灯看的编程题说明（≤1500 字）：题目 / 目标 / 可见用例 / 提示。不含参考答案与隐藏用例。

    cfg 是 widget 配置（widget_cfg 的输出），老产物按 HTML 里的配置现算时也走这里。
    """
    mode = MODE_CN.get(str(cfg.get("mode") or ""), "")
    lang = LANG_CN.get(str(cfg.get("lang") or ""), str(cfg.get("lang") or ""))
    head = f"编程题《{cfg.get('title', '')}》" + (f"（{lang} · {mode}）" if lang or mode else "")
    parts = [head]
    langs = [str(x) for x in cfg.get("langs") or [] if x]
    if langs:
        parts.append("可用语言：" + " / ".join(LANG_CN.get(x, x) for x in langs) + "（学生可以在编辑器上方切换）")
    parts.append(f"题目：{truncate(str(cfg.get('goal', '')), 500)}")
    tests = [t for t in cfg.get("tests") or [] if isinstance(t, dict)]
    total = int(cfg.get("total") or len(tests))
    if tests:
        lines = [f"- {t.get('name', '')}：输入 {_one_line(str(t.get('stdin', '')), 80)} → 期望输出 {_one_line(str(t.get('expected', '')), 80)}"
                 for t in tests[:5]]
        hidden = total - len(tests)
        parts.append(f"测试用例共 {total} 个" + (f"（另有 {hidden} 个隐藏用例，学生看不到输入）" if hidden > 0 else "") + "，可见用例：")
        parts += lines
    hints = [str(h) for h in cfg.get("hints") or [] if h]
    if hints:
        parts.append("提示：" + "；".join(f"{i}. {h}" for i, h in enumerate(hints, start=1)))
    starter = str(cfg.get("starter") or "")
    if starter:
        parts.append(f"起始代码（前 30 行）：\n" + "\n".join(starter.splitlines()[:30]))
    return truncate("\n".join(parts), BRIEF_LIMIT)


def render_html(cfg: dict, theme: str = "") -> str:
    payload = json.dumps(cfg, ensure_ascii=False).replace("</", "<\\/")
    title = str(cfg.get("title") or "编程").replace("<", "&lt;").replace(">", "&gt;")
    return (
        _TEMPLATE.read_text(encoding="utf-8")
        .replace("__CONFIG__", payload)
        .replace("__TITLE__", title)
        .replace("__THEME__", theme or theme_css())
    )


def build_artifact(
    lab: labbank.Lab,
    tests: list[dict],
    *,
    topic_id: str | None,
    theme: str,
    origin: str,
    variants: dict[str, dict] | None = None,
    code_langs: list[str] | None = None,
) -> Artifact:
    aid = uuid.uuid4().hex[:12]
    variants = variants or {}
    cfg = widget_cfg(lab, tests, aid, topic_id, variants, code_langs)
    solutions = {lab.lang: lab.solution, **{x: v["solution"] for x, v in variants.items()}}
    return Artifact(
        id=aid,
        kind="html",
        title=lab.title,
        html=render_html(cfg, theme),
        data={
            "lab_id": lab.id,
            "lang": lab.lang,
            "langs": cfg["langs"],
            "mode": lab.mode,
            "private": {
                "tests": tests,
                "compare": lab.compare,
                "time_limit_ms": lab.time_limit_ms,
                "solution": lab.solution,
                "solutions": solutions,
            },
        },
        meta={
            "generator": CodelabGenerator.name,
            "topic_id": topic_id,
            "lab_id": lab.id,
            "mode": lab.mode,
            "lang": lab.lang,
            "langs": cfg["langs"],
            "origin": origin,              # bank 题库 / model 模型兜底
            "verified": runner.available(lab.lang),
            "brief": build_brief(cfg),
        },
    )


# ---------------------------------------------------------------- 做过的题
def _passed_ids(ctx: GenContext, topic_id: str | None) -> set[str]:
    """本用户在该知识点已全部通过的题 id。GenContext 没有 db / user，按 session_id 查会话拿 user_id；查不到当没做过。"""
    db = getattr(ctx, "db", None)
    try:
        from ...db.base import get_session_factory
        from ...db.models import ChatSession

        own = db is None
        db = db or get_session_factory()()
        try:
            user_id = getattr(ctx, "user_id", None)
            if not user_id and ctx.session_id:
                s = db.get(ChatSession, ctx.session_id)
                user_id = s.user_id if s else None
            return labbank.passed_lab_ids(db, user_id, ctx.pack.id, ctx.profile.id, topic_id)
        finally:
            if own:
                db.close()
    except Exception:  # noqa: BLE001
        log.warning("查已通过的编程题失败，按没做过处理", exc_info=True)
        return set()


class CodelabGenerator(Generator):
    name = "create_codelab"
    modality = "codelab"
    status_text = "正在准备编程题……"
    description = (
        "出一道编程题（补全代码 / 改错 / 从零写；用哪些语言由学生所在学段决定，有多种语言版本时学生可以自己切换），"
        "显示在学生的工作区：学生在编辑器里写代码，"
        "可以自己给输入运行，提交后服务端编译并跑全部测试用例（含隐藏用例），通过情况记入学习记录。"
        "优先用课程题库里本知识点的题（避开学生已经通过的），没有才现出一道。"
        "适用于：讲完 / 演示完一个算法后动手实现；学生说'写写代码 / 编程练习'。"
        "调用前先用一句话告诉学生要写什么；调用后只说怎么开始、卡住了可以点提示，不要把答案讲出来。"
    )
    parameters = {
        "type": "object",
        "properties": {
            "topic_id": {"type": "string", "description": "知识点清单里对应的 id（用于抽题库与记录掌握度，务必填）"},
            "title": {"type": "string", "description": "题目标题，中文，12 字以内（只在题库没有题、需要现出时用）"},
            "mode": {
                "type": "string",
                "enum": list(labbank.MODES),
                "description": "complete 补全代码 / fix 改错 / write 从零写；不填 = 题库推荐顺序",
            },
            "focus": {"type": "string", "description": "这道题重点练什么，1～2 句（只在题库没有题、需要现出时用）"},
        },
        "required": ["topic_id"],
    }

    async def run(self, args: dict, ctx: GenContext) -> Artifact:
        topic_id = args.get("topic_id") or (ctx.topic.id if ctx.topic else None)
        mode = args.get("mode") if args.get("mode") in labbank.MODES else None
        theme = theme_css(ctx.profile)
        code_langs = profile_langs(ctx.profile)

        # 1. 题库（只取本学段能用的题（profiles），按学段允许的语言裁剪；一种允许的语言都没有的题不出）
        labs = labbank.load_labs(ctx.pack.dir, topic_id, ctx.profile.id if ctx.profile else None) if topic_id else []
        kept: list[labbank.Lab] = []
        for x in labs:
            try:
                r = restrict_langs(x, code_langs)
            except labbank.LabError as e:
                log.warning("编程题 %s 按学段语言裁剪失败，跳过：%s", x.id, e)
                continue
            if r is not None:
                kept.append(r)
        labs = kept
        if labs:
            topic = ctx.pack.topic(topic_id)
            labs = labbank.order_by_syllabus(labs, topic.labs if topic else ())
            passed = _passed_ids(ctx, topic_id)
            tried: set[str] = set()
            while True:
                lab = labbank.pick([x for x in labs if x.id not in tried], passed, mode)
                if lab is None:
                    break
                tried.add(lab.id)
                try:
                    tests, variants = await asyncio.to_thread(prepare_lab, lab)
                except LabUnavailable as e:
                    log.error("%s", e)
                    if not runner.available(lab.lang):
                        raise
                    continue  # 这道题坏了，换下一道
                return build_artifact(lab, tests, topic_id=topic_id, theme=theme, origin="bank", variants=variants,
                                      code_langs=code_langs)

        # 2. 模型兜底：只用本学段允许且工具可用的语言；跑不通重试一次
        model_langs = [x for x in code_langs if runner.available(x)]
        if not model_langs:
            tools = "、".join(dict.fromkeys(_tool_name(x) for x in code_langs))
            raise LabUnavailable(f"{tools}不可用，暂时出不了编程题")
        error = ""
        for attempt in range(2):
            try:
                lab = await self._model_lab(args, ctx, topic_id, mode, error, model_langs)
                tests = await asyncio.to_thread(compute_tests, lab)
                return build_artifact(lab, tests, topic_id=topic_id, theme=theme, origin="model", code_langs=code_langs)
            except (ValueError, LabUnavailable) as e:  # LabError 是 ValueError；json.JSONDecodeError 也是
                error = str(e)
                log.warning("模型出的编程题不可用（第 %d 次）：%s", attempt + 1, error)
        raise LabUnavailable(f"没能出一道能运行的编程题：{error}")

    async def _model_lab(
        self, args: dict, ctx: GenContext, topic_id: str | None, mode: str | None, error: str, langs: list[str] | None = None
    ) -> labbank.Lab:
        s = get_settings()
        langs = langs or profile_langs(ctx.profile)
        instructions = prompts.build("generators/codelab", {
            "pack": ctx.pack,
            "profile": ctx.profile,
            "lang_names": " / ".join(LANG_CN.get(x, x) for x in langs),
            "default_lang": langs[0],
            "lang_rule": lang_rule(langs),
            "notes": ctx.pack.generator_notes("codelab", ctx.profile.id),
        })
        title = str(args.get("title") or (ctx.topic.title if ctx.topic else "编程练习"))
        brief = f"请出一道编程题「{title}」。\n\n{topic_brief(ctx)}\n"
        if mode:
            brief += f"\n## 题型\n{mode}（{MODE_CN[mode]}）\n"
        if args.get("focus"):
            brief += f"\n## 重点练\n{args['focus']}\n"
        if ctx.references:
            brief += f"\n## 课程资料（讲法、记号与教材一致）\n{ctx.references}\n"
        if error:
            brief += f"\n## 上一次出的题不能用，原因如下，请修正后重新输出完整 JSON\n{truncate(error, 1500)}\n"
        raw = await llm.generate_text(
            model=s.models.generator,
            instructions=instructions,
            input=brief,
            reasoning_effort=s.models.generator_reasoning_effort,
            max_output_tokens=6000,
        )
        return parse_model_lab(raw, topic_id, langs)


# ---------------------------------------------------------------- 练习题的代码追踪校验（quiz.verify_hook）
def verify_trace_item(item: dict) -> list[str] | None:
    """fill + verify: run 的代码追踪题：用 C 运行器真跑 code.text（完整程序）+ stdin，答案以运行结果为准。

    - 原 answers 里有与运行结果（按题目 normalize 规则）一致的 → 原样返回 answers（保留多种可接受写法）；
    - 不一致 → 记日志，返回 [运行结果]；
    - 跑不通（编译失败 / 运行出错）→ None（这道题丢掉）；
    - 编译器不可用 / code 只是片段（没有 main）→ 原 answers（没法校验，不丢题）。
    同步函数：verify_bank 直接调；练习生成器里由 quiz._verify 调（会短暂阻塞，代码追踪题很少，结果有缓存）。
    """
    code = item.get("code") or {}
    text = code.get("text") if isinstance(code, dict) else None
    answers = [str(a) for a in item.get("answers") or []]
    if not text:
        return answers or None
    try:
        lang = runner.norm_lang(code.get("lang") or "c")
    except ValueError:
        return None
    if not runner.available(lang) or (lang != "py" and not _HAS_MAIN.search(text)):
        # 没有编译器 / 只是代码片段（没有 main，跑不起来）：没法校验，原样保留，不丢题
        return answers or None
    try:
        out = runner.expected_outputs(text, lang, [{"name": "trace", "stdin": str(item.get("stdin") or "")}])[0]
    except runner.CodeRunError as e:
        log.warning("代码追踪题 %s 跑不通：%s", item.get("id"), e)
        return None
    got = out.strip()
    mode = item.get("normalize") or "nospace"
    want = quizbank.normalize_answer(got, mode)
    if any(quizbank.normalize_answer(a, mode) == want for a in answers):
        return answers
    if answers:
        log.warning("代码追踪题 %s：answers %r 与运行结果 %r 不一致，以运行结果为准", item.get("id"), answers, got[:200])
    return [got]


def _trace_hook(item: dict):
    """在事件循环里（练习生成器）放线程池跑，免得编译卡住事件循环；没有事件循环（verify_bank）就直接跑。"""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return verify_trace_item(item)
    return asyncio.to_thread(verify_trace_item, item)


quiz.set_verify_hook(_trace_hook)
