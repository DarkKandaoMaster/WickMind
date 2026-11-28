"""通话的会话指令、带进通话的文字历史、检索工具。

指令复用文字问答的提示词体系（orchestrator.build_system_prompt / build_lesson_prompt：课程包 prompts、profile 的
persona / tone / depth / max_answer_chars、知识点清单、学习记录；上课会话带本节知识点与步骤、教材位置），
末尾再接 templates/realtime.md（口语化规则，不含任何课程内容）。课程内容只来自课程包。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from types import SimpleNamespace

from sqlalchemy.orm import Session

from ..agent import orchestrator, prompts
from ..config import get_settings
from ..db.models import HIDDEN_MARKERS, ChatSession
from ..learner import lesson as lessons
from ..learner import service as learner
from ..packs.loader import Pack, Profile
from ..rag import retriever

log = logging.getLogger("wickmind.realtime")

SEARCH_TOOL = "search_course"
REFERENCES_LIMIT = 3000      # 工具结果里参考资料的总长上限（字符），太长拖慢首字
HISTORY_CHARS = 600          # 带进通话的每条历史消息截断长度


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

    @property
    def is_lesson(self) -> bool:
        return bool(self.topic_id) and self.pack.topic(self.topic_id) is not None

    def session_like(self) -> SimpleNamespace:
        """给 orchestrator.session_lesson 用的只读替身。"""
        return SimpleNamespace(topic_id=self.topic_id, textbook_id=self.textbook_id, lesson_id=self.lesson_id)


def voice_chars(profile: Profile) -> int:
    ratio = get_settings().realtime.answer_chars_ratio
    return max(40, int(profile.max_answer_chars * ratio))


def build_instructions(db: Session, pack: Pack, profile: Profile, session: ChatSession) -> str:
    """通话的 session.instructions。"""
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
    text += "\n\n" + prompts.build(
        "realtime",
        {"profile": profile, "voice_chars": voice_chars(profile), "has_search": True, "search_tool": SEARCH_TOOL,
         "voice_style": voice_style},
    )
    return text


def history_items(session: ChatSession, turns: int) -> list[dict]:
    """最近 turns 轮文字对话 → conversation.item.create 的 item（user = input_text，assistant = output_text）。"""
    if turns <= 0:
        return []
    msgs = [m for m in session.messages if m.content not in HIDDEN_MARKERS and m.role in ("user", "assistant")]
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


@dataclass
class SearchResult:
    output: str                    # 给模型的 function_call_output
    citations: list[dict]          # 给前端 / 落库的出处（与文字问答同结构）
    top_topic: str | None          # 命中的第一个本学段知识点（记兴趣用）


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
        return SearchResult(output, citations, top_topic)
    refs = retriever.format_references(hits)
    if len(refs) > REFERENCES_LIMIT:
        refs = refs[:REFERENCES_LIMIT] + "…"
    output = (
        "下面是课程资料里最相关的片段（方括号是编号，只供你参考，不要念出来）。按这些内容、用学生听得懂的口语回答：\n\n" + refs
    )
    if tb_text:
        output += "\n\n" + tb_text
    return SearchResult(output, citations, top_topic)
