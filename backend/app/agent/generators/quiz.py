"""练习生成器：题库优先（packs/<pack>/quiz_bank/<topic>.yaml），不够再让模型按同一 schema 补题。

运行器是固定模板 quiz.html：choice / truefalse / match / order / fill / tree_order / steps 七种题型，一题一屏 + 进度条 / 连击，
结算页有星级（≥90% 三星、≥60% 两星、否则一星）、用时、最长连击、掌握度 before → after 环形动画、"错题再练"与"再来一组"。
结算事件 WIDGET_EVENT quiz_result 的 payload：topicId / score / correct / total / stars / streak_max / time_ms / retry /
items[] = {i, item_id, type, tags, correct, mistakes, credit?}；retry = true 是"错题再练"（只含重做的题、score 为 0，不应再计入掌握度）。
"再来一组"发 WIDGET_EVENT quiz_more {topicId, retry, stars, correct, total, item_ids, wrong_item_ids}，由前端交给小灯。
配置里的 mastery_before（生成时本节掌握度 0～1）/ mastery_alpha（结算时的平滑系数）供结算页估算 after；父页面也可以用
SET_WIDGET_STATE {state: {mastery_before, mastery_after}} 推真实值。
题库题和模型补的题都过 ``quizbank.resolve``：tree_order 的标准序列、带 derive 的 fill / steps 答案一律由服务端（app/ds/tree.py）重算。
题目字段说明见 ``agent/quizbank.py`` 顶部。

按课出题：题目可带 ``lessons: ["<textbook>/<lesson>", …]``。知道当前是哪一课时（内部参数 ``_lesson``，场景活动传；
否则取上课会话的面包屑 textbook_id / lesson_id）按 本课的题 → 通用题 → 同知识点别的课的题 的顺序抽（quizbank.pick_for_lesson）。
内部参数 ``_bank_first``（场景活动传 True）：没做过的题不够时先拿做过的题（同样的层次顺序）补齐，题库总数（按学段过滤后）
不够 count 才调模型；不传（聊天里）时照旧：没做过的题不够就先让模型补、模型失败再拿做过的题补。
以 ``_`` 开头的参数不在工具 schema 里，模型不会传。
"""

from __future__ import annotations

import inspect
import json
import logging
import random
import re
from collections.abc import Awaitable, Callable

from ...config import TEMPLATES_DIR, get_settings
from .. import llm, prompts, quizbank
from .base import BRIEF_LIMIT, Artifact, GenContext, Generator, theme_css, topic_brief, truncate

log = logging.getLogger("wickmind.quiz")

_TEMPLATE = TEMPLATES_DIR / "generators" / "quiz.html"
_FENCE = re.compile(r"^\s*```(?:json)?\s*\n(.*?)\n```\s*$", re.S)
TYPES = set(quizbank.TYPES)
DEFAULT_COUNT = 6
MIN_COUNT, MAX_COUNT = 3, 10

# 代码追踪填空题（fill + code + verify: run）的运行校验钩子，由 C 运行器（P1-4）接入：
#   async/同步 hook(item) -> list[str] | None：返回真跑出来的答案列表（覆盖 answers），None = 跑不通、丢掉这道题。
# 没接入时（None）不校验，题目原样保留。
VerifyHook = Callable[[dict], "list[str] | None | Awaitable[list[str] | None]"]
verify_hook: VerifyHook | None = None


def set_verify_hook(fn: VerifyHook | None) -> None:
    global verify_hook
    verify_hook = fn


async def _verify(item: dict) -> dict | None:
    """fill + verify: run：有钩子就真跑，答案以运行结果为准；没钩子原样返回。"""
    if item.get("type") != "fill" or item.get("verify") != "run" or verify_hook is None:
        return item
    try:
        res = verify_hook(item)
        if inspect.isawaitable(res):
            res = await res
    except Exception:  # noqa: BLE001
        log.warning("代码追踪题 %s 运行校验出错，丢弃", item.get("id"), exc_info=True)
        return None
    if not res:
        return None
    return {**item, "answers": [str(a) for a in res], "derive": None} if isinstance(res, list) else item


def _parse_json(raw: str) -> dict:
    text = raw.strip()
    m = _FENCE.match(text)
    if m:
        text = m.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < 0:
        raise ValueError("生成器没有返回 JSON")
    cfg = json.loads(text[start : end + 1])
    if not isinstance(cfg, dict):
        raise ValueError("生成器返回的不是 JSON 对象")
    return cfg


def parse_config(raw: str) -> dict:
    """解析模型输出的练习 JSON：逐题宽松校验（不合格的题丢掉）+ 服务端重算答案。没有一道有效题就抛 ValueError。"""
    cfg = _parse_json(raw)
    items = []
    for it in cfg.get("items") or []:
        try:
            v = quizbank.validate_item(it, strict=False, where="模型补题")
            v.pop("book_page", None)  # 模型不许编页码
            v.pop("lessons", None)
            v["source"] = "AI 补题"
            items.append(v)
        except quizbank.BankError as e:
            log.info("丢弃一道模型补的题：%s", e)
    if not items:
        raise ValueError("没有有效的题目")
    cfg["items"] = items
    cfg.setdefault("title", "练习")
    cfg.setdefault("intro", "")
    cfg.setdefault("praise", "")
    return cfg


_TYPE_CN = {"choice": "单选", "truefalse": "判断", "match": "连线", "order": "排序",
            "fill": "填空", "tree_order": "点结点", "steps": "手工模拟"}
_ORDER_CN = {"pre": "先序", "in": "中序", "post": "后序", "level": "层次"}


def build_brief(cfg: dict) -> str:
    """给小灯看的练习说明：逐题题干 / 选项（字母与学生界面一致）/ 正确答案 / 解析。"""
    items = cfg.get("items") or []
    lines = [f"练习《{cfg.get('title', '')}》，共 {len(items)} 题（选项字母与学生看到的一致）："]
    for k, it in enumerate(items, start=1):
        t = it.get("type")
        head = f"第 {k} 题（{_TYPE_CN.get(t, t)}）："
        if t == "choice":
            opts = it.get("options") or []
            lines.append(head + str(it.get("question", "")))
            lines.append("选项：" + " / ".join(f"{chr(65 + i)}. {o}" for i, o in enumerate(opts)))
        elif t == "truefalse":
            lines.append(head + str(it.get("statement", "")))
        elif t == "match":
            lines.append(head + str(it.get("prompt") or "把左右两边对应的连起来"))
        elif t == "order":
            lines.append(head + str(it.get("prompt") or "按正确顺序排好"))
        elif t == "fill":
            lines.append(head + str(it.get("question") or it.get("prompt") or ""))
        elif t == "tree_order":
            lines.append(head + str(it.get("prompt") or f"按{_ORDER_CN.get(it.get('order'), '')}遍历次序点击结点"))
        elif t == "steps":
            lines.append(head + str(it.get("prompt") or ""))
            lines.append("要填的行：" + "；".join(str(r.get("label")) for r in it.get("rows") or []))
        else:
            continue
        if it.get("tree"):
            lines.append(f"题中的二叉树（扩展先序串，# 为空）：{it['tree']}")
        if it.get("array"):
            lines.append("题中的数组：" + " ".join(str(x) for x in it["array"]))
        if it.get("code"):
            lines.append("题中的代码：\n" + truncate(str(it["code"].get("text", "")), 400))
        ans = quizbank.answer_text(it)
        if ans:
            lines.append(("正确配对：" if t == "match" else "正确顺序：" if t == "order" else "正确答案：") + ans)
        if it.get("explanation"):
            lines.append(f"解析：{it['explanation']}")
        if it.get("book_page"):
            lines.append(f"教材第 {it['book_page']} 页")
    return truncate("\n".join(lines), BRIEF_LIMIT)


def render_html(cfg: dict, theme: str = "") -> str:
    payload = json.dumps(cfg, ensure_ascii=False).replace("</", "<\\/")
    title = str(cfg.get("title", "练习")).replace("<", "&lt;")
    return _TEMPLATE.read_text(encoding="utf-8").replace("__CONFIG__", payload).replace("__TITLE__", title).replace("__THEME__", theme or theme_css())


# 发给前端的每题字段（其余如 verify / stdin / derive 不下发）
_CLIENT_DROP = {"verify", "stdin", "derive", "profiles", "lessons"}


def _client_item(it: dict) -> dict:
    out = {k: v for k, v in it.items() if k not in _CLIENT_DROP}
    out.setdefault("tags", [])
    return out


def _done_ids(ctx: GenContext, topic_id: str | None) -> set[str]:
    """本用户在该知识点做过的题 id。GenContext 没有 db / user，按 session_id 查会话拿 user_id；查不到就当没做过。"""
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
            return quizbank.done_item_ids(db, user_id, ctx.pack.id, ctx.profile.id, topic_id)
        finally:
            if own:
                db.close()
    except Exception:  # noqa: BLE001
        log.warning("查做过的题失败，按没做过处理", exc_info=True)
        return set()


def _session_lesson(ctx: GenContext) -> str | None:
    """上课会话面包屑上的课（"<textbook>/<lesson>"）；查不到 None（= 不按课分层）。"""
    if not ctx.session_id:
        return None
    db = getattr(ctx, "db", None)
    try:
        from ...db.base import get_session_factory
        from ...db.models import ChatSession

        own = db is None
        db = db or get_session_factory()()
        try:
            s = db.get(ChatSession, ctx.session_id)
            return quizbank.lesson_key(s.textbook_id, s.lesson_id) if s and s.topic_id else None
        finally:
            if own:
                db.close()
    except Exception:  # noqa: BLE001
        log.warning("查会话的课失败，不按课分层", exc_info=True)
        return None


def _mastery_snapshot(ctx: GenContext, topic_id: str | None) -> tuple[float | None, float | None]:
    """生成时本用户本节的掌握度（0～1）与结算时会用的平滑系数 α（与 learner/service、learner/lesson.event_alpha 一致）。

    查不到会话 / 用户 → (None, None)，结算页就只画本次正确率；有用户但没有掌握度记录 → 0.0（后端第一次记录也从 0 起）。
    """
    if not topic_id or not ctx.session_id:
        return None, None
    db = getattr(ctx, "db", None)
    try:
        from ...db.base import get_session_factory
        from ...db.models import ChatSession
        from ...learner import lesson as lesson_mod
        from ...learner import service as learner

        own = db is None
        db = db or get_session_factory()()
        try:
            session = db.get(ChatSession, ctx.session_id)
            user_id = getattr(ctx, "user_id", None) or (session.user_id if session else None)
            if not user_id:
                return None, None
            m = learner.topic_mastery(db, ctx.pack.id, ctx.profile.id, topic_id, user_id=user_id)
            alpha = lesson_mod.event_alpha(session, "quiz_result", topic_id)
            if alpha is None:
                alpha = learner._RULES.get("quiz_result", (None, 0.5))[1]
            return round(float(m.score or 0.0), 4) if m else 0.0, float(alpha)
        finally:
            if own:
                db.close()
    except Exception:  # noqa: BLE001
        log.warning("查本节掌握度失败，结算页只画正确率", exc_info=True)
        return None, None


async def _resolve_all(items: list[dict]) -> list[dict]:
    out = []
    for it in items:
        try:
            v = await _verify(it)
            if v is not None:
                out.append(quizbank.resolve(v))
        except (ValueError, KeyError) as e:
            log.info("丢弃一道题 %s：%s", it.get("id"), e)
    return out


class QuizGenerator(Generator):
    name = "create_quiz"
    modality = "game"
    status_text = "正在出题……"
    description = (
        "生成一组练习（概念题、代码追踪、手工模拟、复杂度分析；题型有单选、判断、连线、排序、填空、多行手工模拟表，课程支持时还有在树上按遍历次序点结点），"
        "显示在学生的工作区，结算结果会记入学习记录。优先从课程题库抽题（避开学生做过的），不够再补题。"
        "适用于：讲完一个知识点要检验掌握情况、学生说'出几道题/考考我/练一练'、或学习记录显示某知识点掌握度低需要巩固。"
        "调用前先用一句话告诉学生要做练习了；调用后只说怎么作答，不要剧透题目和答案。"
    )
    parameters = {
        "type": "object",
        "properties": {
            "topic_id": {"type": "string", "description": "知识点清单里对应的 id（用于抽题库与记录掌握度，务必填）"},
            "title": {"type": "string", "description": "练习标题，中文，12 字以内"},
            "focus": {"type": "string", "description": "这组题重点考什么，1～3 句；可点名学生刚才的薄弱处（题库不够时用于补题）"},
            "count": {"type": "integer", "description": f"题数，{MIN_COUNT}～{MAX_COUNT}，默认 {DEFAULT_COUNT}"},
            "tags": {
                "type": "array",
                "items": {"type": "string", "enum": list(quizbank.TAGS)},
                "description": "偏重的题目类别：concept 概念 / trace 代码追踪 / simulate 手工模拟 / complexity 复杂度；不填 = 混搭",
            },
        },
        "required": ["topic_id", "title"],
    }

    async def run(self, args: dict, ctx: GenContext) -> Artifact:
        topic_id = args.get("topic_id") or (ctx.topic.id if ctx.topic else None)
        try:
            count = int(args.get("count") or DEFAULT_COUNT)
        except (TypeError, ValueError):
            count = DEFAULT_COUNT
        count = max(MIN_COUNT, min(MAX_COUNT, count))
        tags = [t for t in args.get("tags") or [] if t in quizbank.TAGS]
        title = str(args.get("title") or "练习")

        # 1. 题库
        bank: list[dict] = []
        if topic_id:
            try:
                bank = quizbank.for_profile(quizbank.load_bank(ctx.pack.dir, topic_id), ctx.profile.id)
            except quizbank.BankError:
                log.exception("题库 %s 不合法，跳过题库", topic_id)
        lesson = args.get("_lesson") or (_session_lesson(ctx) if bank else None)
        bank_first = bool(args.get("_bank_first"))
        done = _done_ids(ctx, topic_id) if bank else set()
        rng = random.Random()
        items = await _resolve_all(quizbank.pick_for_lesson(bank, count, lesson, done, tags=tags, rng=rng))
        if bank_first and len(items) < count and bank:
            # 场景活动：题库里做过的题也算（同样的层次顺序），题库总数不够才调模型
            used = {it["id"] for it in items}
            items += await _resolve_all(quizbank.pick_for_lesson(bank, count - len(items), lesson, used, tags=tags, rng=rng))

        # 2. 不够：模型按同一 schema 补
        intro = praise = ""
        if len(items) < count:
            try:
                extra = await self._model_items(args, ctx, count - len(items), items, tags, title)
                items += extra["items"]
                intro, praise = extra.get("intro", ""), extra.get("praise", "")
            except Exception:  # noqa: BLE001
                if not bank:
                    raise
                log.warning("模型补题失败，只用题库里的题", exc_info=True)

        # 3. 还不够：放宽"没做过"，用题库里做过的题补齐
        if len(items) < count and bank:
            used = {it["id"] for it in items}
            items += await _resolve_all(quizbank.pick_for_lesson(bank, count - len(items), lesson, used, tags=tags, rng=rng))
        if not items:
            raise ValueError("没有可用的题目")
        items = sorted(items[:count], key=lambda it: it.get("difficulty", 2))

        cfg = {"title": title, "intro": intro, "praise": praise, "items": [_client_item(it) for it in items], "topicId": topic_id}
        before, alpha = _mastery_snapshot(ctx, topic_id)
        if before is not None:
            cfg["mastery_before"] = before
            cfg["mastery_alpha"] = alpha
        n_bank = sum(1 for it in items if not str(it.get("id", "")).startswith("gen-"))
        return Artifact(
            kind="html",
            title=title,
            html=render_html(cfg, theme_css(ctx.profile)),
            meta={
                "generator": self.name,
                "topic_id": topic_id,
                "count": len(items),
                "bank_count": n_bank,
                "item_ids": [it["id"] for it in items],
                "lesson": lesson,
                "brief": build_brief(cfg),
                "mastery_before": cfg.get("mastery_before"),
            },
        )

    async def _model_items(self, args: dict, ctx: GenContext, need: int, have: list[dict], tags: list[str], title: str) -> dict:
        s = get_settings()
        instructions = prompts.build(
            "generators/quiz",
            {"pack": ctx.pack, "profile": ctx.profile, "notes": ctx.pack.generator_notes("quiz", ctx.profile.id)},
        )
        brief = f"请为「{title}」出 {need} 道题。\n\n{topic_brief(ctx)}\n"
        if args.get("focus"):
            brief += f"\n## 重点考查\n{args['focus']}\n"
        if tags:
            brief += "\n## 偏重的类别\n" + "、".join(tags) + "\n"
        if have:
            brief += "\n## 已经有的题（不要重复）\n" + "\n".join(
                f"- {_TYPE_CN.get(it['type'], it['type'])}：{it.get('question') or it.get('statement') or it.get('prompt') or ''}" for it in have
            ) + "\n"
        brief += f"\n难度等级（1 基础 / 2 中等 / 3 提高）：整体以 {min(3, max(1, ctx.profile.difficulty))} 为上限，从易到难。\n"
        if ctx.references:
            brief += f"\n## 课程资料（题目依据）\n{ctx.references}\n"
        raw = await llm.generate_text(
            model=s.models.generator,
            instructions=instructions,
            input=brief,
            reasoning_effort=s.models.generator_reasoning_effort,
            max_output_tokens=5000,
        )
        cfg = parse_config(raw)
        cfg["items"] = (await _resolve_all(cfg["items"]))[:need]
        if not cfg["items"]:
            raise ValueError("模型补的题全部无效")
        return cfg
