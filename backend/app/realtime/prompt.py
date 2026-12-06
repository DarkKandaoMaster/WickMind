"""通话的会话指令、带进通话的文字历史、检索工具与演示工具。

演示工具 show_demo：参数 topic_id 的 enum = 本学段可见、syllabus 里配了现成演示的知识点（demo_topics）；
放的是课程包默认演示（orchestrator.default_demo：预制动画 / 算法演示追踪器，不调模型）。本学段一个都没有就不注册。

指令复用文字问答的提示词体系（orchestrator.build_system_prompt / build_lesson_prompt：课程包 prompts、profile 的
persona / tone / depth / max_answer_chars、知识点清单、学习记录；上课会话带本节知识点与步骤、教材位置），
末尾再接 templates/realtime.md（口语化规则，不含任何课程内容）。课程内容只来自课程包。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from types import SimpleNamespace

from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from ..agent import generators, orchestrator, prompts
from ..agent.generators.base import truncate
from ..agent.generators.player import with_scene_style
from ..config import get_settings
from ..db.models import HIDDEN_MARKERS, ChatSession
from ..learner import lesson as lessons
from ..learner import service as learner
from ..packs.loader import Pack, Profile, Topic
from ..rag import retriever

log = logging.getLogger("wickmind.realtime")

SEARCH_TOOL = "search_course"
DEMO_TOOL = "show_demo"
REFERENCES_LIMIT = 3000      # 工具结果里参考资料的总长上限（字符），太长拖慢首字
HISTORY_CHARS = 600          # 带进通话的每条历史消息截断长度
DEMO_BRIEF_CHARS = 600       # show_demo 的工具结果里"画面内容"的长度上限
DEMO_MISSING = "这个知识点没有现成的演示，用语言讲清楚，可以打个生活里的比方。"


@dataclass
class CallContext:
    """一次通话需要的会话快照（不持有数据库对象，通话期间 DB 会话早已关掉）。"""

    user_id: str
    session_id: str
    pack: Pack
    profile: Profile
    topic_id: str | None
    textbook_id: str | None
    lesson_id: str | None
    instructions: str = ""
    history: list[dict] = field(default_factory=list)
    delegate_instructions: str = ""   # GPT-Live：委托后端的指令（instructions 存语音模型的短指令）

    @property
    def is_lesson(self) -> bool:
        return bool(self.topic_id) and self.pack.topic(self.topic_id) is not None

    def session_like(self) -> SimpleNamespace:
        """给 orchestrator.session_lesson 用的只读替身。"""
        return SimpleNamespace(topic_id=self.topic_id, textbook_id=self.textbook_id, lesson_id=self.lesson_id)


TERMS_CHARS = 1500           # 术语提示（知识点"标题：摘要"）的总长上限
TRANSCRIBE_TERMS_CHARS = 200 # 拼进 Realtime 转写提示的标题总长上限（whisper 系提示上限 224 token，按 1 字≈1 token 留余量）


def _strip_paren(s: str) -> str:
    for l, r in (("（", "）"), ("(", ")")):
        i = s.find(l)
        if i > 0 and s.endswith(r):
            s = s[:i]
    return s.strip()


def term_lines(pack: Pack, profile: Profile, limit: int = TERMS_CHARS) -> str:
    """通话里的术语提示：本学段可见知识点每个一行"标题：摘要"（附上演示标题），全部来自课程包；超长截断。"""
    lines: list[str] = []
    total = 0
    for _ch, t in pack.topics_for(profile.id):
        demos = [d.title for d in pack.demos_for(t, profile.id) if d.title]
        line = t.title + (f"：{t.summary.strip()}" if (t.summary or "").strip() else "")
        if demos:
            line += "（演示：" + "、".join(demos) + "）"
        if total + len(line) + 1 > limit:
            break
        lines.append(line)
        total += len(line) + 1
    return "\n".join(lines)


def term_titles(pack: Pack, profile: Profile, limit: int = TRANSCRIBE_TERMS_CHARS) -> str:
    """拼进转写提示的词：知识点标题与演示标题（去掉括号注释），顿号分隔，去重，超长截断。"""
    words: list[str] = []
    for _ch, t in pack.topics_for(profile.id):
        for w in [t.title, *(d.title for d in pack.demos_for(t, profile.id) if d.title)]:
            w = _strip_paren(w or "")
            if w and w not in words:
                words.append(w)
    out = ""
    for w in words:
        nxt = f"{out}、{w}" if out else w
        if len(nxt) > limit:
            break
        out = nxt
    return out


def voice_chars(profile: Profile) -> int:
    ratio = get_settings().realtime.answer_chars_ratio
    return max(40, int(profile.max_answer_chars * ratio))


def build_instructions(db: Session, pack: Pack, profile: Profile, session: ChatSession) -> str:
    """通话的 session.instructions（Realtime）。"""
    text, voice_style = _course_prompt(db, pack, profile, session)
    text += "\n\n" + prompts.build(
        "realtime",
        {"profile": profile, "voice_chars": voice_chars(profile), "has_search": True, "search_tool": SEARCH_TOOL,
         "has_demo": bool(demo_topics(pack, profile)), "demo_tool": DEMO_TOOL, "voice_style": voice_style,
         "terms": term_lines(pack, profile)},
    )
    return text


def build_live_instructions(db: Session, pack: Pack, profile: Profile, session: ChatSession) -> tuple[str, str]:
    """GPT-Live 的两份指令（按官方迁移指南拆开）：
    - 语音模型（session.instructions）：短——人设、学段口吻、口语规则、何时委托后端、演示时的说法；
    - 委托后端（delegation.responses.instructions）：文字问答那套课程提示词（课程包 prompts、persona / depth、知识点清单、
      学习记录、上课位置、教材位置）+ 怎么用两个工具、给语音模型返回什么。"""
    course, voice_style = _course_prompt(db, pack, profile, session)
    has_demo = bool(demo_topics(pack, profile))
    lesson_title = ""
    if session.topic_id:
        t = pack.topic(session.topic_id)
        lesson_title = t.title if t is not None else ""
    loc = orchestrator.session_lesson(pack, session)
    textbook = ""
    if loc is not None:
        tb, _unit, lesson_ = loc
        textbook = tb.label() + (f" {lesson_.number} {lesson_.title}" if lesson_ is not None else "")
    vars_ = {
        "pack": pack, "profile": profile, "voice_chars": voice_chars(profile), "search_tool": SEARCH_TOOL,
        "has_demo": has_demo, "demo_tool": DEMO_TOOL, "voice_style": voice_style, "lesson_title": lesson_title,
        "textbook": textbook, "terms": term_lines(pack, profile),
    }
    live = prompts.build("realtime_live", vars_)
    delegate = course + "\n\n" + prompts.build("realtime_live_delegate", vars_)
    return live, delegate


def _course_prompt(db: Session, pack: Pack, profile: Profile, session: ChatSession) -> tuple[str, str]:
    """文字问答那套课程提示词（+ 教材位置）与课程包的"声音与语气"小节。"""
    try:
        summary = learner.summary(db, pack, profile.id, user_id=session.user_id) if session.user_id else ""
    except Exception as e:  # noqa: BLE001
        log.warning("学习记录摘要失败：%s", e)
        summary = ""
    is_lesson = bool(session.topic_id) and pack.topic(session.topic_id) is not None
    state = lessons.lesson_state(db, pack, session) if is_lesson else None
    if state is not None:
        text = orchestrator.build_lesson_prompt(pack, profile, state, learner_summary=summary, voice_mode=True)
    else:
        text = orchestrator.build_system_prompt(pack, profile, summary)
    loc = orchestrator.session_lesson(pack, session)
    if loc is not None:
        tb, unit, lesson_ = loc
        text += orchestrator.textbook_position_text(tb, unit, lesson_, lesson_.first_page if lesson_ else None)
    # 声音与语气：课程包 prompts/voice_notes.md（`## <学段>` 分学段），没有就不写
    voice_style = pack.generator_notes("voice", profile.id)
    voice_style = "\n".join(l for l in voice_style.splitlines() if not l.startswith("# ")).strip()
    return text, voice_style


def history_items(session: ChatSession, turns: int) -> list[dict]:
    """最近 turns 轮文字对话 → conversation.item.create 的 item（user = input_text，assistant = output_text）。"""
    if turns <= 0:
        return []
    # 以前通话的转写不带进来：学生那侧是另一个模型转写的、常常是错的（"冒泡排序"记成"火炮盘势"），
    # 带进上下文会让模型下一通电话照着错的去听（12-06 实测同一句话在有脏历史的会话里连续听错）
    msgs = [
        m for m in session.messages
        if m.content not in HIDDEN_MARKERS and m.role in ("user", "assistant") and getattr(m, "source", None) != "realtime"
    ]
    out = []
    for m in msgs[-(turns * 2) :]:
        text = (m.content or "").strip()
        if not text:
            continue
        if len(text) > HISTORY_CHARS:
            text = text[:HISTORY_CHARS] + "…"
        part = "input_text" if m.role == "user" else "output_text"
        out.append({"type": "message", "role": m.role, "content": [{"type": part, "text": text}]})
    return out


def search_tool_spec(pack: Pack) -> dict:
    return {
        "type": "function",
        "name": SEARCH_TOOL,
        "description": (
            f"查《{pack.name}》这门课的讲义与教材原文。回答课程知识（概念、例子、课本上怎么讲）之前调用；"
            "返回最相关的几段资料。打招呼、闲聊不用调用。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "要查的问题或关键词，用学生的问题改写成完整的一句话"},
            },
            "required": ["query"],
        },
    }


def demo_topics(pack: Pack, profile: Profile) -> list[Topic]:
    """本学段可见、且 syllabus 里配了给本学段的现成演示（预制动画 / 算法演示追踪器）的知识点，按课程顺序。
    学段不开 animation 模态时为空（通话里就不注册 show_demo）。"""
    if "animation" not in profile.modalities:
        return []
    algo_ok = generators.get(orchestrator.DEMO_GENERATOR) is not None
    out: list[Topic] = []
    for _ch, t in pack.topics_for(profile.id):
        spec = orchestrator.default_demo(pack, t.id, profile.id)
        if spec is None or (not spec.get("prebuilt") and not algo_ok):
            continue
        out.append(t)
    return out


def demo_tool_spec(ctx: CallContext) -> dict | None:
    """show_demo 工具定义；本学段一个带演示的知识点都没有时返回 None（不注册）。"""
    topics = demo_topics(ctx.pack, ctx.profile)
    if not topics:
        return None
    ids = [t.id for t in topics]
    # 带上演示自己的标题：只给知识点标题时，模型会把"二分查找"对到"搜索与启发式搜索"（查找 / 搜索混淆）
    def _line(t: Topic) -> str:
        demo = (orchestrator.default_demo(ctx.pack, t.id, ctx.profile.id) or {}).get("title")
        return f"{t.id}：{t.title}" + (f"（演示内容：{demo}）" if demo and demo != t.title else "")

    listing = "；".join(_line(t) for t in topics)
    desc = (
        "在学生屏幕上放这门课现成的演示动画。讲到下面这些知识点的过程、步骤、原理时调用，"
        "学生屏幕上会立刻放出对应的演示动画，你再照着画面讲。只能从下面的知识点里选（id：知识点标题（演示内容））："
        f"{listing}。按演示内容选最贴合学生要看的那一个；别的知识点没有演示，不要调用。"
    )
    if ctx.is_lesson and ctx.topic_id in ids:
        desc += f"本节课的知识点是 {ctx.topic_id}。"
    return {
        "type": "function",
        "name": DEMO_TOOL,
        "description": desc,
        "parameters": {
            "type": "object",
            "properties": {
                "topic_id": {"type": "string", "enum": ids, "description": "要演示的知识点 id"},
            },
            "required": ["topic_id"],
        },
    }


def call_tools(ctx: CallContext) -> list[dict]:
    """通话会话配置里的 tools：检索一定有；本学段有现成演示时再加 show_demo。"""
    tools = [search_tool_spec(ctx.pack)]
    try:
        demo = demo_tool_spec(ctx)
    except Exception:  # noqa: BLE001 —— 演示工具出问题不影响通话
        log.warning("show_demo 工具定义失败", exc_info=True)
        demo = None
    if demo is not None:
        tools.append(demo)
    return tools


@dataclass
class DemoResult:
    output: str                    # 给模型的 function_call_output
    artifact: dict | None          # 完整产物 dict（存库用；发前端用 public_artifact）；None = 没有演示 / 失败


async def build_demo(ctx: CallContext, topic_id: str) -> dict | None:
    """按知识点取课程包默认演示（orchestrator.default_demo）→ 产物完整 dict；不调模型。
    没有演示返回 None；生成失败抛异常（由调用方降级）。"""
    pack, profile = ctx.pack, ctx.profile
    if topic_id not in {t.id for t in demo_topics(pack, profile)}:
        return None
    spec = orchestrator.default_demo(pack, topic_id, profile.id)
    if spec is None:
        return None
    style = getattr(profile, "scene_style", None)
    if spec.get("prebuilt"):
        art = await run_in_threadpool(orchestrator.prebuilt_artifact, pack, spec, topic_id, style)
    else:
        gen = generators.get(orchestrator.DEMO_GENERATOR)
        if gen is None:
            return None
        gctx = generators.GenContext(pack=pack, profile=profile, topic=pack.topic(topic_id), references="",
                                     session_id=ctx.session_id)
        art = await gen.run(
            {"topic_id": topic_id, "algo": spec["algo"], "params": spec["params"], "title": spec.get("title")}, gctx,
        )
        if art.html:
            art.html = with_scene_style(art.html, style)
        art.meta.setdefault("modality", gen.modality)
    art.meta.setdefault("modality", "animation")
    art.meta.setdefault("topic_id", topic_id)
    art.meta["auto"] = True   # 课程包默认演示，不是模型现写的
    art.meta["call"] = True   # 通话里放的（前端据此不在挂断后自动弹出）
    return art.to_dict()


def demo_output(artifact: dict) -> str:
    title = artifact.get("title") or "演示"
    brief = truncate(str((artifact.get("meta") or {}).get("brief") or ""), DEMO_BRIEF_CHARS)
    return (
        f"演示《{title}》已经在学生屏幕上自动播放。" + (f"画面内容：{brief}。" if brief else "")
        + "照着画面给学生讲，不要说'我没法展示画面'，也不要把步骤念成清单。"
    )


@dataclass
class SearchResult:
    output: str                    # 给模型的 function_call_output
    citations: list[dict]          # 给前端 / 落库的出处（与文字问答同结构）
    top_topic: str | None          # 命中的第一个本学段知识点（记兴趣用）
    demo_topic: str | None = None  # 第一条命中（分数够高）所在的知识点有现成演示：检索完顺手把演示放出来，不指望模型再调一次 show_demo


async def run_search(ctx: CallContext, query: str) -> SearchResult:
    """检索：上课会话先限定本节知识点、没命中再全库；会话带教材时按 textbook_id 过滤教材块。出处与文字问答一致。"""
    query = (query or "").strip()[:300]
    pack, profile = ctx.pack, ctx.profile
    hits: list = []
    if query:
        try:
            if ctx.is_lesson:
                hits = await retriever.retrieve(
                    pack.id, query, profile_id=profile.id, topic_id=ctx.topic_id, textbook_id=ctx.textbook_id,
                )
            if not hits:
                hits = await retriever.retrieve(pack.id, query, profile_id=profile.id, textbook_id=ctx.textbook_id)
        except Exception as e:  # noqa: BLE001 —— 检索失败照样能聊
            log.warning("通话检索失败：%s", e)
            hits = []
    citations = [retriever.to_citation(h) for h in hits]
    top_topic = next((h.chunk.topic_id for h in hits if pack.has_topic(profile.id, h.chunk.topic_id)), None)
    demo_topic = None
    if hits:
        first = hits[0]
        if first.score >= get_settings().rag.cite_min_score and first.chunk.topic_id in {t.id for t in demo_topics(pack, profile)}:
            demo_topic = first.chunk.topic_id
    tb_text = ""
    loc = orchestrator.session_lesson(pack, ctx.session_like(), top_topic)
    if loc is not None and (hits or ctx.is_lesson):
        tb, unit, lesson_ = loc
        if lesson_ is not None:
            page = orchestrator._textbook_page(tb, lesson_, hits)
            citations.append(orchestrator.textbook_citation(tb, unit, lesson_, page, ctx.topic_id or top_topic))
            tb_text = orchestrator.textbook_position_text(tb, unit, lesson_, page).strip()
    if not hits:
        output = "课程资料里没有查到直接相关的内容。用你自己的知识简短回答，不要说成是课本上写的。"
        if tb_text:
            output += "\n\n" + tb_text
        return SearchResult(output, citations, top_topic, demo_topic)
    refs = retriever.format_references(hits)
    if len(refs) > REFERENCES_LIMIT:
        refs = refs[:REFERENCES_LIMIT] + "…"
    output = (
        "下面是课程资料里最相关的片段（方括号是编号，只供你参考，不要念出来）。按这些内容、用学生听得懂的口语回答：\n\n" + refs
    )
    if tb_text:
        output += "\n\n" + tb_text
    return SearchResult(output, citations, top_topic, demo_topic)
