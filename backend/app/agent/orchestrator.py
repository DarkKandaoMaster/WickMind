"""编排器：一次用户输入 → 一串事件（引用、文字增量、状态、产物、结束）。

流程：记录用户消息 → 检索 → 带工具的流式对话 → 若模型调用生成器则执行并发 artifact 事件，
再让模型收尾 → 落库。

两种会话：
- 自由提问（session.topic_id 为空）：系统提示 templates/system.md，按 profile 开放的模态给全部工具；
  自由提问命中本课教材原文时可发 lesson_hint 事件（前端"去上这一节"卡片）。
- 按路线上课（session.topic_id 非空）：系统提示 templates/lesson.md + 课程包 prompts/lesson.md，
  检索限定本节知识点，按 learner.lesson.lesson_state() 的当前步骤只给对应模态的工具；
  开场用 prompts/lesson_kickoff.md，小结（intent="summary"）用 prompts/lesson_summary.md；
  演示第一次播完（intent="demo_review"，前端自动发起）让小灯接两三句点评并引到下一步（不给工具）；
  每轮 done 前发 lesson 事件。

比赛版（多课程包 / 多教材，施工说明 §3、§4.5）：
- 演示直出支持 syllabus 的 demos[].prebuilt（packs/<pack>/prebuilt/ 下手写的动画，读文件当 html 产物，不调模型）。
- 上课会话带 textbook_id（/ lesson_id）或自由提问命中高分的本课教材原文时，系统提示追加"本课在教材的位置"，citation 里加一条教材出处
  {kind: "textbook", textbook: "浙教版 选必 4", lesson: "2.4 决策树", page: 56, …}（页码优先 RAG 命中的本教材块，
  否则取教材 yaml 里课的 page）。检索带 textbook_id：别的教材的教材块不进结果，本教材的块优先。
- 兴趣偏好：自由提问时检索命中的 top-1 知识点记 interest {topic_id, source: "ask"}；学生点名某种学习方式时
  记 interest {modality, source: "request"}（回答落库之后写，失败不影响回答）。
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import AsyncIterator
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import ObjectDeletedError, StaleDataError

from ..config import get_settings
from ..db.models import (
    DEMO_REVIEW_MARKER, HIDDEN_MARKERS, KICKOFF_MARKER, SUMMARY_MARKER, ChatSession, LearnerEvent, Message, _now,
)
from ..learner import lesson as lessons
from ..learner import service as learner
from ..packs.loader import GENERATOR_KINDS, Lesson, Pack, Profile, Textbook, Unit
from ..rag import retriever
from ..rag.index import Hit
from ..rag.textbooks import lesson_of_page
from . import generators, llm, prompts
from .generators.base import Artifact, animation_brief, truncate

log = logging.getLogger("wickmind.agent")

# KICKOFF_MARKER / SUMMARY_MARKER 定义在 db.models（learner 也要用），这里再导出一次保持旧的 import 路径可用
__all__ = [
    "KICKOFF_MARKER", "SUMMARY_MARKER", "DEMO_REVIEW_MARKER", "respond", "build_system_prompt", "build_lesson_prompt",
    "retrieval_query", "workspace_text", "reviewed_demos",
]


def build_system_prompt(
    pack: Pack,
    profile: Profile,
    learner_summary: str = "",
    references: str = "",
    tool_names: list[str] | None = None,
    workspace: str = "",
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
            "workspace": workspace,
        },
    )


# ---------------------------------------------------------------- 上课
_KIND_CN = {"explain": "讲解", "animation": "算法演示", "codelab": "编程", "game": "练习", "storybook": "绘本", "summary": "小结"}
_STATE_CN = {"done": "已完成", "current": "← 现在在这一步", "todo": "未开始"}


def _pct(x: float | None) -> int:
    return round((x or 0.0) * 100)


def _topic_vars(pack: Pack, profile: Profile, topic_id: str) -> dict:
    t = pack.topic(topic_id)
    ref = pack.topic_ref(profile.id, topic_id) or {}
    return {**ref, "summary": t.summary if t else ""}


def build_lesson_prompt(
    pack: Pack,
    profile: Profile,
    state: dict,
    *,
    learner_summary: str = "",
    references: str = "",
    tool_names: list[str] | None = None,
    summary_mode: bool = False,
    workspace: str = "",
    review_mode: bool = False,
    voice_mode: bool = False,
) -> str:
    """上课会话的系统提示。state = learner.lesson.lesson_state()。workspace = workspace_text() 的结果。
    review_mode = 演示播完后的自动点评轮（intent="demo_review"）：不走当前步骤的指示，按学生消息里的要求说两三句。
    voice_mode = 实时语音通话（realtime/）：不走当前步骤的"这一轮要做的事"（通话里没有工作区工具），换成 step_voice 一段。"""
    steps = state["steps"]
    cur = state["current"]
    if summary_mode:
        cur = next((s for s in steps if s["kind"] == "summary"), {"id": "summary", "label": "小结", "kind": "summary"})
    nxt = lessons.step_after(steps, cur) if cur else None
    kind = cur["kind"] if cur else "done"
    step_done = cur is None
    advice = ""
    if step_done:
        if state["next_unlocked"] and state["next_topic"]:
            advice = f"建议开始下一节「{state['next_topic']['title']}」（学习地图或顶栏的“下一节”按钮）。"
        elif not state["mastered"]:
            advice = "建议再做一次练习巩固，掌握度到 60% 算掌握这一节。"
    prev = []
    for t in state["chapter_topics"]:
        if t["current"]:
            break
        prev.append(f"{t['number']} {t['title']}")
    text = prompts.build(
        "lesson",
        {
            "pack": pack,
            "profile": profile,
            "course_rules": pack.prompt_snippet("course"),
            "lesson_rules": pack.prompt_snippet("lesson"),
            "topic": _topic_vars(pack, profile, state["topic"]["id"]),
            "mastery_pct": _pct(state["mastery"]),
            "prev_titles": "、".join(prev),
            "steps_text": "\n".join(
                f"{i}. {s['label']}（{_KIND_CN.get(s['kind'], s['kind'])}）—— {_STATE_CN[s['state']]}"
                for i, s in enumerate(steps, start=1)
            ),
            "current_label": cur["label"] if cur else "全部完成",
            "current_kind": kind,
            "next_label": nxt["label"] if nxt else "",
            "step_explain": kind == "explain" and not review_mode and not voice_mode,
            "step_generator": kind in GENERATOR_KINDS and not review_mode and not voice_mode,
            "step_await_summary": kind == "summary" and not summary_mode and not review_mode and not voice_mode,
            "step_summary": summary_mode and not voice_mode,
            "step_demo_review": review_mode and not voice_mode,
            "step_done": step_done and not review_mode and not voice_mode,
            "step_voice": voice_mode,
            "done_next_advice": advice,
            "learner_summary": learner_summary,
            "references": references,
            "has_tools": bool(tool_names),
            "tool_list": "、".join(tool_names or []),
            "workspace": workspace,
        },
    )
    return text


# 学生这句话里明确点名的模态（不管当前步骤，这些模态的工具一定给）。
# 先去掉容易误伤的词："参考代码 / 标准代码"是要答案、"参考 / 思考"里的"考"不是考试、"编程练习"算编程不算练习。
_NAMING_NOISE = re.compile(r"参考代码|标准代码|参考答案|参考|思考|考虑")
_NAMED_CODE = re.compile(r"编程|代码|写一道|写个程序|写程序|写一个程序")
_NAMED_CODE_EXERCISE = re.compile(r"(编程|代码)(练习|题)")
_NAMED_QUIZ = re.compile(r"练习|出.{0,6}题|做.{0,4}题|刷题|测验|考")
_NAMED_DEMO = re.compile(r"演示|动画")
_NAMED_STORY = re.compile(r"故事|绘本")
_NAMED_MATERIAL = re.compile(r"讲义|(?<!练)习题|课件|学习单|word|ppt|幻灯片", re.I)


def requested_modalities(text: str | None) -> set[str]:
    """学生这句话明确点名了哪些工作区模态（animation / game / codelab / storybook），没有就空集。
    例："出几道练习" → {game}；"演示一下" → {animation}；"写一道编程练习" → {codelab}（不算练习）；"讲个故事" → {storybook}；
    "做份讲义 / 出一份习题 / 做个 PPT" → {material}（"习题"算资料，不算练习）。"""
    if not text:
        return set()
    s = _NAMING_NOISE.sub("", text)
    out: set[str] = set()
    if _NAMED_CODE.search(s):
        out.add("codelab")
    if _NAMED_QUIZ.search(_NAMED_MATERIAL.sub("", _NAMED_CODE_EXERCISE.sub("", s))):
        out.add("game")
    if _NAMED_DEMO.search(s):
        out.add("animation")
    if _NAMED_STORY.search(s):
        out.add("storybook")
    if _NAMED_MATERIAL.search(s):
        out.add("material")
    return out


def lesson_generators(
    profile: Profile, state: dict, summary_mode: bool = False, user_text: str | None = None,
) -> list[generators.Generator]:
    """上课会话这一轮给哪些工具：生成器步骤只给该模态；讲解 / 小结不给；等小结时只给练习（再练一次）；全部完成后全给。
    学生这句话明确点名的模态（requested_modalities）不管当前步骤一定加上。"""
    if summary_mode:
        return []
    gens = generators.generators_for(profile)
    cur = state["current"]
    if cur is None:
        return gens
    if cur["kind"] in GENERATOR_KINDS:
        want = {cur["kind"]}
    elif cur["kind"] == "summary":
        want = {"game"}
    else:
        want = set()
    want |= requested_modalities(user_text)
    return [g for g in gens if g.modality in want]


def _lesson_kickoff(pack: Pack, profile: Profile, state: dict, tool_names: list[str]) -> str:
    steps, cur = state["steps"], state["current"] or state["steps"][0]
    nxt = lessons.step_after(steps, cur)
    return prompts.render(
        pack.prompt_snippet("lesson_kickoff"),
        {
            "topic": _topic_vars(pack, profile, state["topic"]["id"]),
            "steps_brief": " → ".join(s["label"] for s in steps),
            "first_label": cur["label"],
            "second_label": nxt["label"] if nxt else "",
            "first_explain": cur["kind"] == "explain",
            "first_generator": cur["kind"] in GENERATOR_KINDS and bool(tool_names),
            "tool_list": "、".join(tool_names),
            "max_answer_chars": profile.max_answer_chars,
        },
    )


def _lesson_summary_request(pack: Pack, profile: Profile, state: dict, payload: dict, review: dict) -> str:
    has_quiz = payload.get("total") is not None
    mastered = bool(payload.get("mastered"))
    nxt = state["next_topic"]
    return prompts.render(
        pack.prompt_snippet("lesson_summary"),
        {
            "topic": _topic_vars(pack, profile, state["topic"]["id"]),
            "has_quiz": has_quiz,
            "no_quiz": not has_quiz,
            "correct": payload.get("correct"),
            "total": payload.get("total"),
            "before_pct": _pct(payload.get("before")),
            "after_pct": _pct(payload.get("after")),
            "wrong": review.get("wrong", ""),
            "right": review.get("right", ""),
            "all_right": has_quiz and not review.get("wrong") and payload.get("correct") == payload.get("total"),
            "closing_next": mastered and bool(nxt),
            "closing_last": mastered and not nxt,
            "closing_retry": not mastered,
            "next_title": nxt["title"] if nxt else "",
            "max_answer_chars": profile.max_answer_chars,
            # 编程题成绩（lesson.summary_payload 取本节提交里通过率最高的一次）
            "has_code": payload.get("code_total") is not None,
            "code_passed": payload.get("code_passed"),
            "code_total": payload.get("code_total"),
        },
    )


def demo_player_text(profile: Profile | None) -> str:
    """演示（算法演示 / 舞台 / 预制动画 / 兜底动画）在学生那边是什么样子——给模型的说明，免得它提不存在的按钮。"""
    voice = "，开了语音的同时会朗读" if profile is not None and "voice" in profile.modalities else ""
    return (f"演示打开就自动从头播放，每一步都有字幕{voice}；底部有暂停 / 重播 / 上一步 / 下一步 / 速度。"
            "不要让学生“点开始 / 点播放 / 单步”（演示已经在播了），也不要把演示的每一步复述一遍。")


def _tool_result_text(art_title: str, lesson_state: dict | None, modality: str, profile: Profile | None = None) -> str:
    if modality == "animation":
        base = (f"已生成并展示在工作区：《{art_title}》。{demo_player_text(profile)}"
                "请用一两句话告诉学生重点看什么、注意什么，不要复述内容。")
    else:
        base = f"已生成并展示在工作区：《{art_title}》。请用一两句话告诉学生怎么操作、重点看什么，不要复述内容。"
    if not lesson_state:
        return base
    step = next((s for s in lesson_state["steps"] if s["kind"] == modality), None)
    nxt = lessons.step_after(lesson_state["steps"], step)
    if nxt is None:
        return base
    if modality == "animation":
        # 上课会话里演示第一次播完，前端会自动发起 demo_review，小灯在那一轮点评并引到下一步
        return base + f"这一轮不用引出下一步「{nxt['label']}」：演示播完后小灯会自动接着点评，再带学生进入下一步。"
    if nxt["kind"] == "summary":
        return base + "最后一句告诉学生：做完之后结果会自动记下来，小灯会给这节课做个小结。"
    return base + f"最后一句自然地引出下一步「{nxt['label']}」，比如“看完跟我说一声，我们就{nxt['label']}”。"


# ---------------------------------------------------------------- 默认算法演示直出
# 上课到"算法演示"步骤、且本节在 syllabus 里配了 demos 时，不经模型直接出演示产物（秒出、零费用），
# 模型只在产物出来之后说两三句（怎么操作、重点看哪一步、引出下一步）。学生在提问 / 说没听懂时不直出，走正常对话。
DEMO_GENERATOR = "create_algo_demo"
_ASKING = re.compile(r"[?？]|为什么|什么是|什么意思|怎么|不懂|没懂|不明白|没听懂|不理解|再讲")


def default_demo(pack: Pack, topic_id: str | None, profile_id: str | None = None) -> dict | None:
    """本节 syllabus 里配给这个学段的第一个演示：追踪器 {algo, params, title}，或预制动画 {prebuilt, title}；没配返回 None。"""
    topic = pack.topic(topic_id) if topic_id else None
    if topic is None:
        return None
    demos = pack.demos_for(topic, profile_id)
    if not demos:
        return None
    d = demos[0]
    if d.prebuilt:
        return {"prebuilt": d.prebuilt, "title": d.title}
    if not d.algo:
        return None
    return {"algo": d.algo, "params": dict(d.params or {}), "title": d.title}


def _direct_demo(pack: Pack, profile: Profile, state: dict | None, summary_mode: bool, user_text: str | None):
    """这一轮是否直出默认演示：返回 (生成器 | None, demo 配置) 或 None（预制动画不需要生成器，返回的生成器是 None）。"""
    if state is None or summary_mode or not state["current"] or state["current"]["kind"] != "animation":
        return None
    if user_text and _ASKING.search(user_text):
        return None
    if requested_modalities(user_text) - {"animation"}:
        return None  # 演示步骤上学生点名要练习 / 编程：走正常工具路径（点名的模态会进工具集）
    spec = default_demo(pack, state["topic"]["id"], profile.id)
    if spec is None or "animation" not in profile.modalities:
        return None
    if spec.get("prebuilt"):
        return None, spec
    gen = generators.get(DEMO_GENERATOR)
    if gen is None or gen.modality not in profile.modalities:
        return None
    return gen, spec


def prebuilt_artifact(pack: Pack, spec: dict, topic_id: str | None, style: str | None = None) -> Artifact:
    """预制动画（packs/<pack>/prebuilt/<相对路径>）→ html 产物。文件不在 / 读不了抛异常（由调用方降级成文字讲解）。
    预制文件里只写 `<!--WM_PLAYER-->` 占位，这里把共享播放器 WMPlayer 内联进去（自动讲解、控件条、字幕、朗读、完成事件）。
    style = 观看学段的游戏画风（kid / teen，profile.scene_style 或场景的 style）：改写 `<html data-style>`，不给就用文件里的缺省。"""
    from .generators.player import inject_player, with_scene_style

    path = pack.prebuilt_path(spec["prebuilt"])
    html = with_scene_style(inject_player(path.read_text(encoding="utf-8")), style)
    title = spec.get("title") or (pack.topic(topic_id).title if topic_id and pack.topic(topic_id) else path.stem)
    return Artifact(
        kind="html", title=title, html=html,
        meta={"modality": "animation", "generator": "prebuilt", "prebuilt": spec["prebuilt"], "topic_id": topic_id,
              "auto": True, "brief": animation_brief(html, title)},
    )


# ---------------------------------------------------------------- 教材位置与出处
def session_lesson(
    pack: Pack, session: ChatSession, topic_id: str | None = None,
) -> tuple[Textbook, Unit | None, Lesson | None] | None:
    """会话带 textbook_id 时：(教材, 单元, 课)。课优先取 session.lesson_id；没有就找教材里第一节映射到 topic_id
    （上课会话 = 本节知识点；自由提问 = 检索命中的知识点）的课；都找不到时单元 / 课为 None。会话没带教材返回 None。"""
    tb = pack.textbook(getattr(session, "textbook_id", None))
    if tb is None:
        return None
    hit = tb.lesson(getattr(session, "lesson_id", None))
    tid = session.topic_id or topic_id
    if hit is None and tid:
        found = tb.lessons_for_topic(tid)
        hit = found[0] if found else None
    if hit is None:
        return tb, None, None
    return tb, hit[0], hit[1]


def _textbook_page(tb: Textbook, lesson: Lesson, hits: list) -> int | None:
    """出处页码：RAG 命中的本教材块（教材 PDF 入了索引时）里落在本课页码范围内的优先，否则取课的起始页。"""
    lo = lesson.first_page
    hi = lesson.pages[1] if lesson.pages else None
    for h in hits:
        c = h.chunk
        if getattr(c, "kind", "") != "textbook" or c.page is None:
            continue
        own = getattr(c, "textbook_id", None)
        if own != tb.id and not (own is None and tb.auto):
            continue
        if lo is None or (c.page >= lo and (hi is None or c.page <= hi)):
            return c.page
    return lo


def _textbook_hit_lesson(tb: Textbook, hit: Hit) -> tuple[Unit, Lesson] | None:
    """用当前目录核对索引块的归课。入库时顺延归课的引言、附录不算课内页。"""
    chunk = hit.chunk
    if chunk.page is None:
        return None
    loc = lesson_of_page(tb, chunk.page)
    if loc is None:
        return None
    _, lesson = loc
    indexed_lesson_id = chunk.extra.get("lesson_id")
    if indexed_lesson_id and indexed_lesson_id != lesson.id:
        return None
    if lesson.pages:
        return loc if lesson.pages[0] <= chunk.page <= lesson.pages[1] else None
    return loc if lesson.first_page is not None and chunk.page >= lesson.first_page else None


def textbook_citation(tb: Textbook, unit: Unit | None, lesson: Lesson, page: int | None, topic_id: str | None) -> dict:
    """教材出处（citation 事件的一条）：前端显示"出处：浙教版 选必 4 · 2.4 决策树 · 第 56 页"。
    同时带上普通引用的字段（source / title / heading / snippet / score），老的渲染逻辑也能显示。"""
    return {
        "kind": "textbook",
        "textbook": tb.label(),
        "textbook_id": tb.id,
        "lesson": lesson.label(),
        "lesson_id": lesson.id,
        "unit": f"{unit.number} {unit.title}".strip() if unit else "",
        "page": page,
        "source": f"textbook:{tb.id}",
        "topic_id": topic_id or (lesson.topics[0] if lesson.topics else None),
        "title": tb.label(),
        "heading": lesson.label(),
        "snippet": "",
        "score": None,
    }


def textbook_position_text(tb: Textbook, unit: Unit | None, lesson: Lesson | None, page: int | None) -> str:
    """系统提示里"本课在教材的位置"一段。"""
    book = " ".join(x for x in (tb.short, tb.volume) if x) + (f"《{tb.title}》" if tb.title else "")
    parts = [book.strip()]
    if unit is not None:
        parts.append(f"{unit.number} {unit.title}".strip())
    if lesson is not None:
        parts.append(lesson.label())
    if page:
        parts.append(f"第 {page} 页")
    where = " · ".join(p for p in parts if p)
    tail = ("回答里需要指到课本时，可以说“在课本第 {} 页”。".format(page) if page else "")
    return f"\n\n## 本课在教材的位置\n学生正在用的教材：{where}。讲解的用词、例子与这本教材保持一致。{tail}"


_DEMO_KIND_CN = {
    "create_algo_demo": "算法演示", "create_stage_demo": "演示动画", "prebuilt": "讲解动画", "create_animation": "演示动画",
}


def _direct_demo_note(
    art_title: str | None, brief: str, state: dict, kickoff: bool,
    profile: Profile | None = None, generator: str | None = None,
) -> str:
    """直出演示后补给模型的一条（学生看不到的）说明。art_title 为 None 表示演示没做出来。
    generator = 产物 meta.generator（create_algo_demo / prebuilt …），只用来给演示换个叫法。"""
    if art_title is None:
        return ("【系统消息，学生看不到】本节的演示这次没做出来。这一轮不要调用工具；"
                "请告诉学生演示暂时打不开，改用文字把关键步骤讲清楚（可以手工模拟一个小例子）。")
    head = "【系统消息，学生看不到】" + ("先按上面的要求开场（打招呼、说明这节课怎么上），然后" if kickoff else "")
    kind = _DEMO_KIND_CN.get(generator or "", "演示")
    first = " ".join(x.strip() for x in brief.splitlines()[:3] if x.strip())
    tail = _tool_result_text(art_title, state, "animation", profile).split("不要复述内容。", 1)[-1]  # 只取"下一步"那句
    return (
        f"{head}说明：本节的{kind}《{art_title}》已经放在学生的工作区" + (f"（{truncate(first, 300)}）" if first else "")
        + f"。这一轮不要调用任何工具。{demo_player_text(profile)}"
        "用一两句话引导学生看：结合本节要点和上面的演示内容，点出最值得盯着看的一处（看什么、注意什么）。"
        + tail
    )


# ---------------------------------------------------------------- 演示播完后的自动点评（intent="demo_review"）
def reviewed_demos(session: ChatSession) -> list[str]:
    """本会话里已经自动点评过的演示产物 id（演示点评的隐藏 user 消息的 citations 里记着 artifact_id）。"""
    out: list[str] = []
    for m in session.messages:
        if m.role != "user" or m.content != DEMO_REVIEW_MARKER:
            continue
        for c in m.citations or []:
            if isinstance(c, dict) and c.get("kind") == "demo_review" and c.get("artifact_id"):
                out.append(str(c["artifact_id"]))
    return out


def _review_target(session: ChatSession, workspace: dict | None) -> dict | None:
    """要点评的演示产物：workspace.artifact_id 指向本会话里的演示（animation 模态）产物，且还没点评过；否则 None。"""
    aid = str((workspace or {}).get("artifact_id") or "")
    if not aid or aid in reviewed_demos(session):
        return None
    art = find_artifact(session, aid)
    if art is None or generators.artifact_modality(art) != "animation":
        return None
    return art


def _demo_review_request(profile: Profile, state: dict, art: dict) -> str:
    """演示点评轮补给模型的"学生消息"：点评刚播完的演示 + 按本节进度引到下一步。"""
    steps, cur = state["steps"], state["current"]
    nxt = lessons.step_after(steps, cur) if cur is not None and cur["kind"] == "animation" else cur
    if nxt is None:
        lead = "最后问一句学生还有没有哪里不清楚。"
    elif nxt["kind"] == "summary":
        lead = "最后一句告诉学生：有不清楚的地方随时问，本节马上就可以小结了。"
    else:
        lead = (f"最后一句自然地引到下一步「{nxt['label']}」，问学生准备好了没有"
                f"（例如“接下来我们{nxt['label']}，准备好了跟我说一声”）。")
    brief = truncate(generators.brief_of(art), 800)
    return (
        f"【演示点评】学生刚看完工作区里的演示《{art.get('title') or ''}》，演示播放结束，这一轮由系统自动发起，学生没有说话。\n"
        + (f"演示内容说明：\n{brief}\n" if brief else "")
        + f"请用 2～4 句话（不超过 {profile.max_answer_chars} 字）接一句点评：先就刚才的演示点出最关键的一两点"
        "（说学生刚才在画面上看到的，结合本节要点，不要把每一步复述一遍，不要念“内容说明”）；"
        + lead
        + "这一轮不调用工具，不出题，不要提“点开始 / 单步”之类的按钮，也不要说“系统让我……”。"
    )


# ---------------------------------------------------------------- 工作区
WORKSPACE_LIMIT = 4000       # 注入系统提示的工作区段总长上限（字符）
_DETAIL_VALUE_LIMIT = 1200   # detail 里单个值的上限（当前代码、输出这类可能很长）


def find_artifact(session: ChatSession, artifact_id: str) -> dict | None:
    """在本会话的助手消息里找产物（新的优先）；找不到返回 None。"""
    for m in reversed(session.messages):
        for a in m.artifacts or []:
            if isinstance(a, dict) and a.get("id") == artifact_id:
                return a
    return None


_ASK_SOLUTION = re.compile(r"答案|参考代码|参考答案|标准代码|确认")
_SOLUTION_LIMIT = 4000


def _solution_unlocked(session: ChatSession, art: dict, detail: dict[str, str], user_text: str | None) -> bool:
    """编程题的参考答案能不能给模型看（模型据此按"给答案的规矩"讲参考代码）：
    - 学生在编程面板里点了"请小灯讲参考答案"（WIDGET_STATE detail「已请小灯讲参考答案」，或本会话有该产物的 solution_viewed 事件）；
    - 或者提示都看完了、这句话又在要答案 / 说"确认"；
    - 或者学生在本会话里第三次（含这一次）要答案。
    """
    if detail.get("已请小灯讲参考答案") == "是":
        return True
    db = Session.object_session(session)
    if db is not None:
        try:
            for ev in db.scalars(
                select(LearnerEvent).where(LearnerEvent.session_id == session.id, LearnerEvent.kind == "solution_viewed")
            ):
                if (ev.payload or {}).get("artifact_id") == art.get("id"):
                    return True
        except Exception:  # noqa: BLE001 —— 查不到事件就按没看过处理
            log.debug("查 solution_viewed 失败", exc_info=True)
    if not user_text or not _ASK_SOLUTION.search(user_text):
        return False
    hints = re.match(r"\s*(\d+)\s*/\s*(\d+)", detail.get("已看提示", ""))
    if hints and int(hints.group(1)) >= int(hints.group(2)):
        return True
    asks = sum(1 for m in session.messages if m.role == "user" and m.content not in HIDDEN_MARKERS and _ASK_SOLUTION.search(m.content))
    return asks >= 3  # 当前这句已经写进 session.messages


_DETAIL_LANG = {"c": "c", "c++": "cpp", "cpp": "cpp", "python": "py", "py": "py"}


def _solution_for_lang(private: dict, lang_label: str) -> str | None:
    """按学生工作区 detail 的「语言」（C / C++ / Python）取对应语言的参考答案（private.solutions[lang]），
    没有这种语言 / 没说语言就用主语言的 private.solution。"""
    lang = _DETAIL_LANG.get(str(lang_label or "").strip().lower())
    solutions = private.get("solutions")
    if lang and isinstance(solutions, dict):
        sol = solutions.get(lang)
        if isinstance(sol, str) and sol.strip():
            return sol
    return private.get("solution")


def workspace_text(session: ChatSession, workspace: dict | None, user_text: str | None = None) -> str:
    """学生工作区正显示的产物 + 实时状态 → 注入系统提示的一段文字；没有 / 找不到产物返回空串。

    workspace = {artifact_id, summary?, detail?}（前端随 /chat 带上，状态来自 iframe 的 WIDGET_STATE）。
    brief 与 detail 各自截断，总长不超过 WORKSPACE_LIMIT。
    编程题的参考答案（artifact.data.private.solutions[学生当前语言]，没有则 private.solution；前端拿不到）
    只在 _solution_unlocked 时附在最后。
    """
    if not workspace or not workspace.get("artifact_id"):
        return ""
    art = find_artifact(session, str(workspace["artifact_id"]))
    if art is None:
        return ""
    label = generators.MODALITY_LABELS.get(generators.artifact_modality(art), "内容")
    lines = [f"模态：{label} · 标题：《{art.get('title') or ''}》", "内容说明：", generators.brief_of(art)]
    summary = truncate(str(workspace.get("summary") or ""), 120)
    detail = {str(k).strip(): str(v).strip() for k, v in (workspace.get("detail") or {}).items() if str(v).strip()}
    if summary or detail:
        lines.append(f"学生此刻的状态：{summary or '（见下）'}")
        for k, v in detail.items():
            v = truncate(v, _DETAIL_VALUE_LIMIT)
            lines.append(f"- {k}：\n{v}" if "\n" in v else f"- {k}：{v}")
    text = truncate("\n".join(lines), WORKSPACE_LIMIT)
    private = (art.get("data") or {}).get("private") if isinstance(art.get("data"), dict) else None
    solution = _solution_for_lang(private, detail.get("语言", "")) if isinstance(private, dict) else None
    if isinstance(solution, str) and solution.strip() and _solution_unlocked(session, art, detail, user_text):
        text += (
            "\n参考答案（只有你能看到；学生已经用完提示或明确要答案，这一轮可以给出完整参考代码并讲清思路）：\n"
            + truncate(solution, _SOLUTION_LIMIT)
        )
    return text


def _expected_seconds(gen: generators.Generator, settings, args: dict | None = None) -> int | None:
    """生成器自己给了预计耗时（算法演示 1 s；舞台动画按参数 estimate_seconds：规则命中 1 s）就用它，
    否则按 settings [expected_seconds] 的生成器名 / 模态取。"""
    est = getattr(gen, "estimate_seconds", None)
    own = est(args) if callable(est) else None
    own = own if own is not None else getattr(gen, "expected_seconds", None)
    return own if own is not None else settings.expected_seconds.for_generator(gen.name, gen.modality)


# ---------------------------------------------------------------- 历史与检索
def _history(session: ChatSession, limit_turns: int) -> list[dict[str, Any]]:
    msgs = [m for m in session.messages if m.content not in HIDDEN_MARKERS]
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
        if m.content in HIDDEN_MARKERS:
            continue
        if m.role == "user" and len(prev_users) < max_prev:
            prev_users.append(m.content.strip()[:80])
        elif m.role == "assistant" and not topics and m.citations:
            topics = [c.get("title", "") for c in m.citations if c.get("title")][:2]
        if len(prev_users) >= max_prev and topics:
            break
    parts = [t for t in [" ".join(topics), *reversed(prev_users)] if t]
    return " ".join([*parts, text]) if parts else text


def _mix_textbook(hits: list, k: int, want: int = 2) -> list:
    """上课开场 / 小结按"本节标题 + 要点"检索时，自写讲义的标题与查询几乎一样，前 k 条会全是讲义、出处里
    看不到教材页码。这里保证本节有教材块时至少留 want 条教材（按原分数顺序），其余按分数补满 k 条。"""
    if len(hits) <= k:
        return hits
    book = [h for h in hits if getattr(h.chunk, "kind", "notes") == "textbook"][:want]
    keep = set(map(id, book))
    rest = [h for h in hits if id(h) not in keep][: max(0, k - len(book))]
    keep |= set(map(id, rest))
    return [h for h in hits if id(h) in keep]


async def _retrieve(pack: Pack, profile: Profile, session: ChatSession, user_text: str | None, is_lesson: bool) -> list:
    """自由提问：按问题检索（开场不检索）。上课：先限定本节知识点，问题在本节资料里找不到再全库找；
    开场 / 小结没有问题，用本节标题 + 要点把本节资料取出来（不设分数下限）。会话带教材时按 textbook_id 过滤教材块。"""
    tb = getattr(session, "textbook_id", None) or None
    try:
        if not is_lesson:
            if not user_text:
                return []
            return await retriever.retrieve(
                pack.id, retrieval_query(session, user_text), profile_id=profile.id, textbook_id=tb,
            )
        topic = pack.topic(session.topic_id)
        if user_text:
            q = retrieval_query(session, user_text)
            hits = await retriever.retrieve(pack.id, q, profile_id=profile.id, topic_id=topic.id, textbook_id=tb)
            return hits or await retriever.retrieve(pack.id, q, profile_id=profile.id, textbook_id=tb)
        k = get_settings().rag.top_k
        hits = await retriever.retrieve(
            pack.id, f"{topic.title} {topic.summary}", profile_id=profile.id, topic_id=topic.id, min_score=0.0,
            top_k=k * 3, textbook_id=tb,
        )
        return _mix_textbook(hits, k)
    except Exception as e:  # noqa: BLE001 —— 检索失败不应影响回答
        log.warning("检索失败：%s", e)
        return []


def _record_interests(
    db: Session, pack: Pack, profile: Profile, session: ChatSession, user_text: str, asked_topic: str | None,
) -> None:
    """自由提问命中的 top-1 知识点 → interest {topic_id, source: ask}；点名的学习方式 → interest {modality, source: request}。"""
    try:
        if asked_topic:
            learner.record_event(
                db, pack_id=pack.id, profile_id=profile.id, kind="interest", topic_id=asked_topic,
                payload={"topic_id": asked_topic, "source": "ask"}, session_id=session.id, user_id=session.user_id,
            )
        for m in sorted(requested_modalities(user_text)):
            if m in profile.modalities:
                learner.record_event(
                    db, pack_id=pack.id, profile_id=profile.id, kind="interest", topic_id=session.topic_id,
                    payload={"modality": m, "source": "request"}, session_id=session.id, user_id=session.user_id,
                )
    except Exception:  # noqa: BLE001
        db.rollback()
        log.warning("记兴趣偏好失败", exc_info=True)


# ---------------------------------------------------------------- 主入口
async def respond(
    db: Session,
    session: ChatSession,
    pack: Pack,
    user_text: str | None,
    voice: bool = False,
    intent: str = "chat",
    workspace: dict | None = None,
) -> AsyncIterator[dict[str, Any]]:
    """user_text 为 None 表示由智能体主动开场。voice 表示这条用户消息是不是语音输入。
    workspace = {artifact_id, summary?, detail?}：学生工作区正显示的产物与实时状态，找得到产物就注入系统提示
    （"学生正在看的工作区内容"一节），找不到忽略。
    intent="summary" 只用于上课会话：练习结算后由前端发起，给本节做小结（user_text 忽略）。
    intent="demo_review" 只用于上课会话：演示第一次播完时前端自动发起（workspace.artifact_id = 刚播完的演示），
    小灯就这段演示接两三句点评并引到下一步，不给工具、不检索、不发引用；隐藏 user 消息 DEMO_REVIEW_MARKER 的
    citations 记下 artifact_id 判重。产物找不到 / 不是演示 / 已经点评过 / 不是上课会话时和重复小结一样是无操作。
    只有当前步骤 = 小结（练习已做、还没小结）时才真正小结；否则（没练习 / 已经小结过）不写标记、不调模型、
    不落库，只发一个 lesson（当前进度）+ done（message_id 为 None），所以重复发起或提前发起都是无操作。

    事件：
      {"type": "citation", "citation"}   检索命中的资料（在文字之前发出）
      {"type": "lesson_hint", topic, mastery, steps_count, session_id, textbook_id, lesson_id}
                                         自由提问里本轮最相关的知识点（在 citation 之后、文字之前）
      {"type": "delta", "text"}
      {"type": "status", "text", modality, expected_seconds, stages, title?, stage?, index?, detail?, partial?}
                                         生成器工作中的提示；text 为空串表示清除（failed=True 表示生成失败）；
                                         title = 工具参数里的产物标题；partial = 流式生成器（动画）的真实进度
                                         {chars, estimated_total, phase, phase_label, phases, seen, headline?}
      {"type": "artifact", "artifact"}   工作区产物
      {"type": "lesson", ...LessonState} 上课会话的本节进度（每轮 done 之前）
      {"type": "done", "message_id", "usage"}
    """
    settings = get_settings()
    sid = session.id  # 会话中途被删后再读属性会抛 ObjectDeletedError，日志用这个
    profile = pack.profile(session.profile_id)
    is_lesson = bool(session.topic_id) and pack.topic(session.topic_id) is not None
    summary_mode = is_lesson and intent == "summary"
    review_art = None
    if intent == "demo_review":
        user_text = None
        review_art = _review_target(session, workspace) if is_lesson else None
        state = lessons.lesson_state(db, pack, session) if is_lesson and review_art is None else None
        if review_art is None:
            if state is not None:
                yield {"type": "lesson", **state}
            yield {"type": "done", "message_id": None, "usage": None}
            return
    review_mode = review_art is not None
    quiet = summary_mode or review_mode  # 不发引用（小结 / 演示点评都不是在回答问题）
    if summary_mode:
        user_text = None
        state = lessons.lesson_state(db, pack, session)
        cur = state["current"] if state else None
        if cur is None or cur["kind"] != "summary":
            if state is not None:
                yield {"type": "lesson", **state}
            yield {"type": "done", "message_id": None, "usage": None}
            return

    # 1. 记录用户消息
    if user_text is not None:
        content = user_text
    else:
        content = SUMMARY_MARKER if summary_mode else DEMO_REVIEW_MARKER if review_mode else KICKOFF_MARKER
    user_msg = Message(
        session_id=session.id,
        seq=_next_seq(session),
        role="user",
        content=content,
        voice=bool(voice) if user_text is not None else False,
        # 演示点评：记下点评的是哪个产物（判重用；隐藏消息不出接口）
        citations=[{"kind": "demo_review", "artifact_id": review_art.get("id")}] if review_mode else None,
    )
    db.add(user_msg)
    session.messages.append(user_msg)
    # 只往 messages 追加子行不会触发 ChatSession.onupdate，显式刷新最近活动时间，
    # 否则侧边栏的排序 / 日期分组 / 游标分页都会停在会话创建那一刻。
    session.updated_at = _now()
    db.commit()

    state = lessons.lesson_state(db, pack, session) if is_lesson else None

    artifacts: list[dict] = []
    direct_note: str | None = None
    direct = _direct_demo(pack, profile, state, quiet, user_text)
    # 1b. 上课到"算法演示"且本节配了 demos：不经模型、在检索之前直接出演示（status → artifact → status""），
    #     再让模型说两三句（检索要先调 embedding，放在后面免得演示晚到 1～2 s）
    if direct is not None:
        gen, spec = direct
        if gen is not None:
            status_base = {
                "type": "status", "text": gen.status_text, "modality": gen.modality,
                "expected_seconds": _expected_seconds(gen, settings), "stages": gen.stages,
            }
        else:  # 预制动画：读文件，秒出
            status_base = {"type": "status", "text": "正在打开动画…", "modality": "animation", "expected_seconds": 1, "stages": []}
        if spec.get("title"):
            status_base["title"] = spec["title"]
        yield status_base
        ctx = generators.GenContext(
            pack=pack, profile=profile, topic=pack.topic(session.topic_id), references="", session_id=session.id,
        )
        try:
            if gen is None:
                art = prebuilt_artifact(pack, spec, session.topic_id, getattr(profile, "scene_style", None))
            else:
                art = await gen.run(
                    {"topic_id": session.topic_id, "algo": spec["algo"], "params": spec["params"], "title": spec.get("title")},
                    ctx,
                )
            art.meta.setdefault("modality", gen.modality if gen is not None else "animation")
            art.meta["auto"] = True  # 课程包默认演示，不是模型选的
            artifacts.append(art.to_dict())
            yield {"type": "artifact", "artifact": art.to_dict()}
            note = _direct_demo_note(
                art.title, art.meta.get("brief") or "", state, user_text is None, profile, art.meta.get("generator"),
            )
        except Exception:  # noqa: BLE001
            log.exception("默认算法演示失败：%s", spec)
            yield {"type": "status", "text": "", "failed": True}
            note = _direct_demo_note(None, "", state, user_text is None, profile)
        yield {"type": "status", "text": ""}
        direct_note = note

    # 2. 检索（自由提问的开场与上课小结不发引用）
    citations: list[dict] = []
    references = ""
    # 演示点评不检索：要说的是刚播完的演示（产物 brief 在工作区一节里），省一次 embedding、回得更快
    hits = [] if review_mode else await _retrieve(pack, profile, session, user_text, is_lesson)
    loc = None
    page = None
    cite_topic = session.topic_id
    reference_hits = hits
    if is_lesson:
        loc = session_lesson(pack, session)
        if loc is not None and loc[2] is not None:
            page = _textbook_page(loc[0], loc[2], hits)
    else:
        reference_hits = [h for h in hits if h.chunk.kind != "textbook"]
        tb = pack.textbook(session.textbook_id)
        if user_text and tb is not None:
            book_hits = [
                h for h in hits if h.chunk.kind == "textbook" and h.chunk.textbook_id == tb.id
                and h.score >= settings.rag.cite_min_score
            ]
            best = book_hits[0] if book_hits else None  # 检索结果已按分数降序排列
            match = _textbook_hit_lesson(tb, best) if best is not None else None
            # 最高分教材块若来自课外页，不用更弱的命中替它归课。
            if best is not None and match is not None:
                unit, lesson_ = match
                loc = tb, unit, lesson_
                page = best.chunk.page
                cite_topic = next(
                    (tid for tid in (best.chunk.topic_id, *lesson_.topics)
                     if tid in lesson_.topics and pack.has_topic(profile.id, tid)), None,
                )
                valid_book_hits = {id(h) for h in book_hits if _textbook_hit_lesson(tb, h) == match}
                reference_hits = [h for h in hits if h.chunk.kind != "textbook" or id(h) in valid_book_hits]
    if reference_hits:
        references = retriever.format_references(reference_hits)
        if not summary_mode:
            citations = [retriever.to_citation(h) for h in reference_hits]
            for c in citations:
                yield {"type": "citation", "citation": c}
    top_hit = next((h for h in hits if pack.has_topic(profile.id, h.chunk.topic_id)), None)
    top_topic = top_hit.chunk.topic_id if top_hit is not None else None
    tb_text = ""
    if loc is not None:
        tb, unit, lesson_ = loc
        tb_text = textbook_position_text(tb, unit, lesson_, page)
        if lesson_ is not None and not quiet:
            c = textbook_citation(tb, unit, lesson_, page, cite_topic)
            citations.append(c)
            yield {"type": "citation", "citation": c}
        if not is_lesson and lesson_ is not None and cite_topic:
            hint = lessons.lesson_hint(db, pack, profile.id, cite_topic, session.user_id)
            if hint:
                hint.update(textbook_id=tb.id, lesson_id=lesson_.id)
                existing = db.get(ChatSession, hint["session_id"]) if hint["session_id"] else None
                if existing and (existing.textbook_id, existing.lesson_id) != (tb.id, lesson_.id):
                    hint["session_id"] = None
                yield hint

    # 3. 组装输入
    try:
        learner_summary = learner.summary(db, pack, profile.id, user_id=session.user_id)
    except Exception as e:  # noqa: BLE001
        log.warning("学习记录摘要失败：%s", e)
        learner_summary = ""
    history = _history(session, settings.chat.history_turns)
    ws_text = workspace_text(session, workspace, user_text)
    summary_data: dict | None = None
    if state is not None:
        # 直出演示的这一轮不给模型工具（演示已经由系统放好）
        gens = [] if direct or review_mode else lesson_generators(profile, state, summary_mode, user_text)
        names = [g.name for g in gens]
        instructions = build_lesson_prompt(
            pack, profile, state, learner_summary=learner_summary, references=references,
            tool_names=names, summary_mode=summary_mode, workspace=ws_text, review_mode=review_mode,
        )
        if review_mode:
            history.append({"role": "user", "content": _demo_review_request(profile, state, review_art)})
        elif summary_mode:
            summary_data = lessons.summary_payload(db, pack, session)
            request = _lesson_summary_request(pack, profile, state, summary_data, lessons.quiz_review(db, session))
            history.append({"role": "user", "content": request})
        elif user_text is None:
            history.append({"role": "user", "content": _lesson_kickoff(pack, profile, state, names)})
    else:
        # 自由提问的开场不给工具，避免一上来就生成产物
        gens = generators.generators_for(profile) if user_text else []
        instructions = build_system_prompt(
            pack, profile, learner_summary, references, [g.name for g in gens], workspace=ws_text,
        )
        if user_text is None:
            kickoff = prompts.render(pack.prompt_snippet("kickoff"), {"max_answer_chars": profile.max_answer_chars})
            history.append({"role": "user", "content": kickoff})
    if tb_text:
        instructions += tb_text
    tools = [g.tool_spec() for g in gens]
    allowed = {g.name for g in gens}

    if direct_note is not None:
        history.append({"role": "user", "content": direct_note})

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
    if tool_calls:
        outputs: list[dict] = []
        for call in tool_calls:
            # allowed 已按步骤 + 角色过滤：学生调 create_material 会拿到"未知工具"
            gen = generators.get(call["name"]) if call["name"] in allowed else None
            try:
                args = json.loads(call["arguments"] or "{}")
            except json.JSONDecodeError:
                args = {}
            if gen is None:
                outputs.append({"type": "function_call_output", "call_id": call["call_id"], "output": "未知工具"})
                continue
            if state is not None and (state["current"] is not None or not args.get("topic_id")):
                args["topic_id"] = session.topic_id  # 上课推进步骤时产物一律记在本节知识点上
            status_base = {
                "type": "status",
                "text": gen.status_text,
                "modality": gen.modality,
                "expected_seconds": _expected_seconds(gen, settings, args),
                "stages": gen.stages,
            }
            if isinstance(args.get("title"), str) and args["title"].strip():
                status_base["title"] = args["title"].strip()  # 工作区骨架的纸面标题：产物还没做好就先写上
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
                art.meta.setdefault("modality", gen.modality)  # 本节进度按产物模态判断步骤是否完成
                artifacts.append(art.to_dict())
                yield {"type": "artifact", "artifact": art.to_dict()}
                result = _tool_result_text(art.title, state, gen.modality, profile)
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
    try:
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
    except (StaleDataError, ObjectDeletedError, IntegrityError):
        # 流式回答过程中会话被删了（另一个标签页 / 侧边栏删除）：回滚，发一条 error 优雅结束，不再写学习事件
        db.rollback()
        log.info("会话 %s 在回答过程中被删除，回复未保存", sid)
        yield {"type": "error", "message": "这个对话已经被删除，这次的回复没有保存。"}
        return

    # 6b. 兴趣偏好（只记录，不改掌握度；失败不影响回答）
    if user_text and session.user_id:
        _record_interests(db, pack, profile, session, user_text, None if is_lesson else top_topic)

    # 7. 上课：小结写学习事件；发本节进度（步骤可能推进了）
    if summary_mode and summary_data is not None:
        learner.record_event(
            db, pack_id=pack.id, profile_id=profile.id, kind="lesson_summary",
            topic_id=session.topic_id, payload=summary_data, session_id=session.id, user_id=session.user_id,
        )
    if is_lesson:
        st = lessons.lesson_state(db, pack, session)
        if st is not None:
            yield {"type": "lesson", **st}

    yield {"type": "done", "message_id": assistant_msg.id, "usage": usage}
