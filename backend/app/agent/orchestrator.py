"""编排器：一次用户输入 → 一串事件（文字增量、产物、结束）。

第一步只有"带学段人设的流式问答"和"主动开场"两条路径；
检索、工具调用、各生成器在后续步骤接入这里。
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from typing import Any

from sqlalchemy.orm import Session

from ..config import get_settings
from ..db.models import ChatSession, Message
from ..packs.loader import Pack, Profile
from ..rag import retriever
from . import llm, prompts

log = logging.getLogger("wickmind.agent")

KICKOFF_MARKER = "__kickoff__"  # 记在 user 消息里表示"这是系统触发的开场"，前端不显示


def build_system_prompt(
    pack: Pack, profile: Profile, learner_summary: str = "", references: str = ""
) -> str:
    return prompts.build(
        "system",
        {
            "pack": pack,
            "profile": profile,
            "course_rules": pack.prompt_snippet("course"),
            "syllabus": pack.syllabus_outline(profile.id),
            "learner_summary": learner_summary,
            "references": references,
        },
    )


def _history(session: ChatSession, limit_turns: int) -> list[dict[str, Any]]:
    msgs = [m for m in session.messages if m.content != KICKOFF_MARKER]
    msgs = msgs[-(limit_turns * 2) :]
    return [{"role": m.role, "content": m.content} for m in msgs]


def _next_seq(session: ChatSession) -> int:
    return (session.messages[-1].seq + 1) if session.messages else 0


async def respond(
    db: Session,
    session: ChatSession,
    pack: Pack,
    user_text: str | None,
) -> AsyncIterator[dict[str, Any]]:
    """user_text 为 None 表示由智能体主动开场。

    事件：
      {"type": "citation", "citation"}   检索命中的资料（在文字之前发出）
      {"type": "delta", "text"}
      {"type": "done", "message_id", "usage"}
    """
    settings = get_settings()
    profile = pack.profile(session.profile_id)

    # 1. 记录用户消息
    user_msg = Message(
        session_id=session.id,
        seq=_next_seq(session),
        role="user",
        content=user_text if user_text is not None else KICKOFF_MARKER,
    )
    db.add(user_msg)
    session.messages.append(user_msg)
    db.commit()

    # 2. 检索（开场不检索）
    citations: list[dict] = []
    references = ""
    if user_text:
        try:
            hits = await retriever.retrieve(pack.id, user_text, profile_id=profile.id)
        except Exception as e:  # noqa: BLE001 —— 检索失败不应影响回答
            log.warning("检索失败：%s", e)
            hits = []
        if hits:
            references = retriever.format_references(hits)
            citations = [retriever.to_citation(h) for h in hits]
            for c in citations:
                yield {"type": "citation", "citation": c}

    # 3. 组装输入
    learner_summary = ""  # TODO(learner): 从 Mastery / LearnerEvent 生成
    instructions = build_system_prompt(pack, profile, learner_summary, references)
    history = _history(session, settings.chat.history_turns)
    if user_text is None:
        kickoff = prompts.render(pack.prompt_snippet("kickoff"), {"max_answer_chars": profile.max_answer_chars})
        history.append({"role": "user", "content": kickoff})

    # 4. 流式调用
    full_text = ""
    usage = None
    async for ev in llm.stream_text(
        model=settings.models.chat,
        instructions=instructions,
        input=history,
        reasoning_effort=settings.models.reasoning_effort,
    ):
        if ev["type"] == "delta":
            yield ev
        else:
            full_text, usage = ev["text"], ev["usage"]

    # 5. 落库
    assistant_msg = Message(
        session_id=session.id,
        seq=_next_seq(session),
        role="assistant",
        content=full_text,
        citations=citations or None,
    )
    db.add(assistant_msg)
    session.messages.append(assistant_msg)
    if not session.title and user_text:
        session.title = user_text[:40]
    db.commit()

    yield {"type": "done", "message_id": assistant_msg.id, "usage": usage}
