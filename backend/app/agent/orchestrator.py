"""编排器：一次用户输入 → 一串事件（引用、文字增量、状态、产物、结束）。

流程：记录用户消息 → 检索 → 带工具的流式对话 → 若模型调用生成器则执行并发 artifact 事件，
再让模型收尾 → 落库。
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import AsyncIterator
from typing import Any

from sqlalchemy.orm import Session

from ..config import get_settings
from ..db.models import ChatSession, Message, _now
from ..learner import service as learner
from ..packs.loader import Pack, Profile
from ..rag import retriever
from . import generators, llm, prompts

log = logging.getLogger("wickmind.agent")

KICKOFF_MARKER = "__kickoff__"  # 记在 user 消息里表示"这是系统触发的开场"，前端不显示


def build_system_prompt(
    pack: Pack,
    profile: Profile,
    learner_summary: str = "",
    references: str = "",
    tool_names: list[str] | None = None,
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
            "has_tools": bool(tool_names),
            "tool_list": "、".join(tool_names or []),
        },
    )


def _history(session: ChatSession, limit_turns: int) -> list[dict[str, Any]]:
    msgs = [m for m in session.messages if m.content != KICKOFF_MARKER]
    msgs = msgs[-(limit_turns * 2) :]
    out = []
    for m in msgs:
        content = m.content
        if m.role == "assistant" and m.artifacts:
            titles = "、".join(a.get("title", "") for a in m.artifacts)
            content = f"{content}\n\n（已在工作区展示：{titles}）"
        out.append({"role": m.role, "content": content})
    return out


def _next_seq(session: ChatSession) -> int:
    return (session.messages[-1].seq + 1) if session.messages else 0


_FOLLOWUP = re.compile(r"它|他们|这个|那个|这些|那些|这种|那种|这样|那样|上面|刚才|刚刚|前面|还有|再|另外|也|呢|为什么|怎么|举个|例子|详细|具体|简单点|再讲|继续|然后")


def retrieval_query(session: ChatSession, user_text: str, max_prev: int = 2) -> str:
    """追问（"那它呢""为什么"这类短句 / 带指代）单独检索命中不了，拼上最近几句用户话和上一轮引用的标题。

    只在问题短或含指代词时拼；独立完整的问题原样检索，避免旧话题干扰。
    """
    text = user_text.strip()
    followup = len(text) <= 12 or bool(_FOLLOWUP.search(text))
    if not followup:
        return text
    prev_users: list[str] = []
    topics: list[str] = []
    for m in reversed(session.messages[:-1]):  # 最后一条是刚写入的当前提问
        if m.content == KICKOFF_MARKER:
            continue
        if m.role == "user" and len(prev_users) < max_prev:
            prev_users.append(m.content.strip()[:80])
        elif m.role == "assistant" and not topics and m.citations:
            topics = [c.get("title", "") for c in m.citations if c.get("title")][:2]
        if len(prev_users) >= max_prev and topics:
            break
    parts = [t for t in [" ".join(topics), *reversed(prev_users)] if t]
    return " ".join([*parts, text]) if parts else text


async def respond(
    db: Session,
    session: ChatSession,
    pack: Pack,
    user_text: str | None,
    voice: bool = False,
) -> AsyncIterator[dict[str, Any]]:
    """user_text 为 None 表示由智能体主动开场。voice 表示这条用户消息是不是语音输入。

    事件：
      {"type": "citation", "citation"}   检索命中的资料（在文字之前发出）
      {"type": "delta", "text"}
      {"type": "status", "text", modality, expected_seconds, stages, stage?, index?, detail?}
                                         生成器工作中的提示；text 为空串表示清除（failed=True 表示生成失败）
      {"type": "artifact", "artifact"}   工作区产物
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
        voice=bool(voice) if user_text is not None else False,
    )
    db.add(user_msg)
    session.messages.append(user_msg)
    # 只往 messages 追加子行不会触发 ChatSession.onupdate，显式刷新最近活动时间，
    # 否则侧边栏的排序 / 日期分组 / 游标分页都会停在会话创建那一刻。
    session.updated_at = _now()
    db.commit()

    # 2. 检索（开场不检索）
    citations: list[dict] = []
    references = ""
    hits = []
    if user_text:
        try:
            hits = await retriever.retrieve(pack.id, retrieval_query(session, user_text), profile_id=profile.id)
        except Exception as e:  # noqa: BLE001 —— 检索失败不应影响回答
            log.warning("检索失败：%s", e)
        if hits:
            references = retriever.format_references(hits)
            citations = [retriever.to_citation(h) for h in hits]
            for c in citations:
                yield {"type": "citation", "citation": c}

    # 3. 组装输入（开场不给工具，避免一上来就生成产物）
    try:
        learner_summary = learner.summary(db, pack, profile.id)
    except Exception as e:  # noqa: BLE001
        log.warning("学习记录摘要失败：%s", e)
        learner_summary = ""
    gens = generators.generators_for(profile) if user_text else []
    tools = [g.tool_spec() for g in gens]
    instructions = build_system_prompt(pack, profile, learner_summary, references, [g.name for g in gens])
    history = _history(session, settings.chat.history_turns)
    if user_text is None:
        kickoff = prompts.render(pack.prompt_snippet("kickoff"), {"max_answer_chars": profile.max_answer_chars})
        history.append({"role": "user", "content": kickoff})

    # 4. 流式调用（第一轮：可能带工具调用）
    text_parts: list[str] = []
    tool_calls: list[dict] = []
    usage = None
    response_id = None
    async for ev in llm.stream_text(
        model=settings.models.chat,
        instructions=instructions,
        input=history,
        reasoning_effort=settings.models.reasoning_effort,
        tools=tools or None,
    ):
        if ev["type"] == "delta":
            yield ev
        elif ev["type"] == "tool_call":
            tool_calls.append(ev)
        else:
            text_parts.append(ev["text"])
            usage, response_id = ev["usage"], ev.get("response_id")

    # 5. 执行生成器 → artifact 事件 → 让模型收尾
    artifacts: list[dict] = []
    if tool_calls:
        outputs: list[dict] = []
        for call in tool_calls:
            gen = generators.get(call["name"])
            try:
                args = json.loads(call["arguments"] or "{}")
            except json.JSONDecodeError:
                args = {}
            if gen is None:
                outputs.append({"type": "function_call_output", "call_id": call["call_id"], "output": "未知工具"})
                continue
            status_base = {
                "type": "status",
                "text": gen.status_text,
                "modality": gen.modality,
                "expected_seconds": settings.expected_seconds.for_modality(gen.modality),
                "stages": gen.stages,
            }
            yield status_base
            topic = pack.topic(args.get("topic_id", "")) if args.get("topic_id") else None
            if topic is None and hits:
                topic = pack.topic(hits[0].chunk.topic_id)
            # 生成器在后台任务里跑；它汇报的阶段进度经队列转成 status 事件，随时可以 yield 给前端
            progress: asyncio.Queue[dict | None] = asyncio.Queue()
            ctx = generators.GenContext(
                pack=pack, profile=profile, topic=topic, references=references, session_id=session.id,
                progress=progress.put_nowait,
            )
            task = asyncio.create_task(gen.run(args, ctx))
            task.add_done_callback(lambda _t: progress.put_nowait(None))
            while (p := await progress.get()) is not None:
                yield {**status_base, **p}
            try:
                art = task.result()
                artifacts.append(art.to_dict())
                yield {"type": "artifact", "artifact": art.to_dict()}
                result = f"已生成并展示在工作区：《{art.title}》。请用一两句话告诉学生怎么操作、重点看什么，不要复述内容。"
            except Exception as e:  # noqa: BLE001
                log.exception("生成器 %s 失败", gen.name)
                yield {"type": "status", "text": "", "failed": True}
                result = f"生成失败（{type(e).__name__}）。请告诉学生这次没做出来，改用文字讲解要点。"
            outputs.append({"type": "function_call_output", "call_id": call["call_id"], "output": result})
        yield {"type": "status", "text": ""}

        if text_parts and text_parts[-1]:
            yield {"type": "delta", "text": "\n\n"}
            text_parts.append("\n\n")
        async for ev in llm.stream_text(
            model=settings.models.chat,
            instructions=instructions,
            input=outputs,
            reasoning_effort=settings.models.reasoning_effort,
            previous_response_id=response_id,
        ):
            if ev["type"] == "delta":
                yield ev
            elif ev["type"] == "done":
                text_parts.append(ev["text"])
                if ev["usage"] and usage:
                    usage = {k: usage[k] + ev["usage"][k] for k in usage}

    full_text = "".join(text_parts).strip()

    # 6. 落库
    assistant_msg = Message(
        session_id=session.id,
        seq=_next_seq(session),
        role="assistant",
        content=full_text,
        citations=citations or None,
        artifacts=artifacts or None,
    )
    db.add(assistant_msg)
    session.messages.append(assistant_msg)
    if not session.title and user_text:
        session.title = user_text[:40]
    session.updated_at = _now()
    db.commit()

    yield {"type": "done", "message_id": assistant_msg.id, "usage": usage}
