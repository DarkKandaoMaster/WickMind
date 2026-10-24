"""按路线上课：本节进度、学习地图、首页三卡。

一节课 = 一个绑定知识点的会话（chat_sessions.topic_id）。进度不单独存表，全部由
会话里的消息 / 产物 / 学习事件推算（lesson_state 是唯一事实来源）：
  explain                         会话里已有非空的 assistant 消息
  animation                       会话里出现过演示 / 动画产物，或有本节知识点的 demo_done 事件（算法演示播到最后一步）
  codelab                         该会话有本节知识点的 code_result 事件（编译通过的提交）
  game                            该会话有本节知识点的 quiz_result 事件
  summary                         该会话有本节知识点的 lesson_summary 事件
每节实际走哪些步骤按 syllabus 的 topic.steps 裁剪（pack.steps_for），概念节没有演示 / 编程。
不锁节：前置没掌握只在地图上给"建议先学 x.y"（prereq_hint），状态照样是 ready；选学节不进"下一节"推荐。
上课会话里的学习事件只统计 topic_id == 会话知识点的（全部完成后模型可能出别的知识点的练习，
那些只算掌握度、不算本节进度）。小结只能在"当前步骤 = 小结"时做一次（见 orchestrator.respond）；
小结后又做了本节练习，LessonState.summary 置 None（旧小结卡不再代表现在的成绩）。

按账号隔离：地图 / 首页三卡 / lesson_hint 由调用方传 user_id（None = 未登录）；
本节进度 / 小结按会话自己的 session.user_id 取掌握度（会话本身已按账号隔离）。
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db.models import HIDDEN_MARKERS, ChatSession, LearnerEvent
from ..packs.loader import Pack
from . import service as learner
from .service import MASTERED, WEAK

# 上课会话里、本节知识点的闯关练习是"学完一节后的检验"，比随手"考考我"更能说明掌握情况，平滑系数取大一些：
# 从 0 开始答对 5/6 → 0.67（达到 MASTERED，算掌握）；答对 4/6 → 0.53（还差一点）。
LESSON_QUIZ_ALPHA = 0.8


# ---------------------------------------------------------------- 查询
def _owner(user_id: str | None):
    return learner.owner(ChatSession.user_id, user_id)


def find_lesson_session(
    db: Session, pack_id: str, profile_id: str, topic_id: str, user_id: str | None = None
) -> ChatSession | None:
    """同一 (user, pack, profile, topic) 只有一个上课会话。"""
    stmt = (
        select(ChatSession)
        .where(
            ChatSession.pack_id == pack_id,
            ChatSession.profile_id == profile_id,
            ChatSession.topic_id == topic_id,
            _owner(user_id),
        )
        .order_by(ChatSession.updated_at.desc())
        .limit(1)
    )
    return db.scalar(stmt)


def lesson_sessions(db: Session, pack_id: str, profile_id: str, user_id: str | None = None) -> list[ChatSession]:
    """某 profile 的全部上课会话，最近更新的在前。"""
    stmt = (
        select(ChatSession)
        .where(
            ChatSession.pack_id == pack_id,
            ChatSession.profile_id == profile_id,
            ChatSession.topic_id.is_not(None),
            _owner(user_id),
        )
        .order_by(ChatSession.updated_at.desc(), ChatSession.id.desc())
    )
    return list(db.scalars(stmt))


def event_alpha(session: ChatSession | None, kind: str, topic_id: str | None) -> float | None:
    """上课会话里本节的闯关练习用更大的平滑系数；其余用默认规则（返回 None）。"""
    if session is not None and session.topic_id and kind == "quiz_result" and topic_id == session.topic_id:
        return LESSON_QUIZ_ALPHA
    return None


def _artifact_topic(session: ChatSession, artifact_id: str | None) -> str | None:
    """会话里某个产物记在哪个知识点上（meta.topic_id）；找不到产物或没记返回 None。"""
    if not artifact_id:
        return None
    for m in session.messages:
        for a in m.artifacts or []:
            if a.get("id") == artifact_id:
                return (a.get("meta") or {}).get("topic_id") or None
    return None


def event_topic(pack: Pack, session: ChatSession, topic_id: str | None, payload: dict | None) -> str | None:
    """学习事件记到哪个知识点上（POST /api/learner/events 用）。

    - 自由会话：topic_id 不是课程包里的知识点 → None（只记事件、不动掌握度）。
    - 上课会话：topic_id 为空、不是课程包里的知识点、或与事件所指产物（payload.artifact_id）的 meta.topic_id 不符
      → 以会话知识点为准；只有"课程包里的知识点且与产物一致"时才按传入的记（全部完成后模型可能出别的知识点的练习）。
    """
    tid = (topic_id or "").strip() or None
    if tid is not None and not pack.has_topic(session.profile_id, tid):
        tid = None
    if not session.topic_id:
        return tid
    art_topic = _artifact_topic(session, (payload or {}).get("artifact_id"))
    if tid is not None and art_topic is not None and tid != art_topic:
        tid = None
    if tid is None:
        return session.topic_id if pack.has_topic(session.profile_id, session.topic_id) else None
    return tid


# ---------------------------------------------------------------- 工具
def _naive(dt: datetime | None) -> datetime | None:
    """库里是 naive UTC；刚创建、还没从库里读回的对象是 aware，统一成 naive UTC 再比较。"""
    if dt is None:
        return None
    return dt.astimezone(timezone.utc).replace(tzinfo=None) if dt.tzinfo else dt


def iso(dt: datetime | None) -> str | None:
    dt = _naive(dt)
    return dt.isoformat() + "Z" if dt else None


def _pct(x: float) -> int:
    return round(x * 100)


def artifact_modality(a: dict) -> str | None:
    """产物是哪种模态：编排器写在 meta.modality；老产物按 meta.generator 反查生成器。"""
    meta = a.get("meta") or {}
    if meta.get("modality"):
        return meta["modality"]
    name = meta.get("generator")
    if not name:
        return None
    from ..agent import generators  # 延迟导入：generators → llm → openai，别让 learner 一加载就拉进来

    g = generators.get(name)
    return g.modality if g else None


def _visible(session: ChatSession):
    return [m for m in session.messages if m.content not in HIDDEN_MARKERS]


def step_done(session: ChatSession, events: list[LearnerEvent]) -> dict[str, bool]:
    """kind → 这一类步骤在本会话里是否已完成。"""
    msgs = _visible(session)
    kinds = {e.kind for e in events}
    modalities = {artifact_modality(a) for m in msgs for a in (m.artifacts or [])}
    return {
        "explain": any(m.role == "assistant" and m.content.strip() for m in msgs),
        "animation": "animation" in modalities or "demo_done" in kinds,
        "codelab": "code_result" in kinds,  # 编程：提交过（编译通过才记 code_result），出了题没提交不算
        "game": "quiz_result" in kinds,
        "summary": "lesson_summary" in kinds,
    }


def steps_with_state(pack: Pack, topic_id: str, done: dict[str, bool], profile_id: str | None = None) -> list[dict]:
    """本节的步骤（pack.steps_for 按 topic.steps 裁剪）+ 每步状态 done / current / todo。"""
    out, current_seen = [], False
    for s in pack.steps_for(topic_id, profile_id):
        if done.get(s.kind):
            state = "done"
        elif not current_seen:
            state, current_seen = "current", True
        else:
            state = "todo"
        out.append({"id": s.id, "label": s.label, "kind": s.kind, "state": state})
    return out


def current_step(steps: list[dict]) -> dict | None:
    return next((s for s in steps if s["state"] == "current"), None)


def step_after(steps: list[dict], step: dict | None) -> dict | None:
    """step 之后的下一步（按课程包顺序）。"""
    if step is None:
        return None
    ids = [s["id"] for s in steps]
    i = ids.index(step["id"])
    return steps[i + 1] if i + 1 < len(steps) else None


# ---------------------------------------------------------------- 本节进度
def lesson_state(db: Session, pack: Pack, session: ChatSession) -> dict | None:
    """上课会话的进度（JSON，前后端共用）；自由提问会话返回 None。"""
    if not session.topic_id:
        return None
    try:
        profile = pack.profile(session.profile_id)
    except KeyError:
        return None
    ref = pack.topic_ref(profile.id, session.topic_id)
    if ref is None:
        return None
    events = learner.session_events(
        db, session.id, ("quiz_result", "lesson_summary", "demo_done", "code_result"), topic_id=session.topic_id
    )
    steps = steps_with_state(pack, session.topic_id, step_done(session, events), profile.id)
    mm = learner.mastery_map(db, pack.id, profile.id, user_id=session.user_id)
    score = mm[session.topic_id].score if session.topic_id in mm else 0.0

    nums = pack.topic_numbers(profile.id)
    chapter = pack.chapters[ref["chapter_index"] - 1]
    chapter_topics = []
    for t in chapter.topics:
        if t.id not in nums:
            continue
        s = mm[t.id].score if t.id in mm else 0.0
        chapter_topics.append(
            {"id": t.id, "title": t.title, "number": nums[t.id][1], "mastery": round(s, 4),
             "mastered": s >= MASTERED, "current": t.id == session.topic_id}
        )
    nxt = pack.next_topic_for(profile.id, session.topic_id)
    summary = None
    summaries = [e for e in events if e.kind == "lesson_summary"]
    if summaries:
        last = summaries[-1]
        quizzes = [e for e in events if e.kind == "quiz_result"]
        covered = (last.payload or {}).get("quizzes")
        if isinstance(covered, int):  # 小结时记下了当时有几次本节练习：多出来的就是小结后又练的
            redone = len(quizzes) > covered
        else:  # 老数据按时间比较
            at = _naive(last.created_at)
            redone = any(_naive(e.created_at) > at for e in quizzes)
        if not redone:
            p = last.payload or {}
            summary = {k: p.get(k) for k in ("before", "after", "mastered", "correct", "total")}
    return {
        "session_id": session.id,
        "topic": ref,
        "steps": steps,
        "current": current_step(steps),
        "mastery": round(score, 4),
        "mastered": score >= MASTERED,
        "chapter_topics": chapter_topics,
        "next_topic": {"id": nxt.id, "title": nxt.title, "number": nums[nxt.id][1]} if nxt else None,
        "next_unlocked": score >= MASTERED,  # 不锁节；前端只用它决定"下一节"按钮是否强调
        "summary": summary,
    }


# ---------------------------------------------------------------- 小结
def summary_payload(db: Session, pack: Pack, session: ChatSession) -> dict:
    """小结卡数据：before = 本节第一次练习前的掌握度，after = 现在的掌握度，correct/total = 最近一次练习，
    quizzes = 小结时本节已有几次练习（lesson_state 据此判断小结后是否又练过；不进 LessonState.summary）；
    code_passed / code_total = 本节编程题提交里通过率最高的一次（没提交过为 None；不进 LessonState.summary）。"""
    quizzes = learner.session_events(db, session.id, ("quiz_result",), topic_id=session.topic_id)
    m = learner.topic_mastery(db, pack.id, session.profile_id, session.topic_id or "", user_id=session.user_id)
    after = m.score if m else 0.0
    first = (quizzes[0].payload or {}) if quizzes else {}
    last = (quizzes[-1].payload or {}) if quizzes else {}
    before = first.get("mastery_before", after)
    return {
        "before": round(float(before), 4),
        "after": round(float(after), 4),
        "mastered": after >= MASTERED,
        "correct": last.get("correct"),
        "total": last.get("total"),
        "quizzes": len(quizzes),
        **_best_code(db, session),
    }


def _best_code(db: Session, session: ChatSession) -> dict:
    """本节编程题提交（code_result）里通过率最高的一次：{code_passed, code_total}；没有提交过时两者为 None。"""
    best: tuple[float, int, int] | None = None
    for e in learner.session_events(db, session.id, ("code_result",), topic_id=session.topic_id):
        p = e.payload or {}
        try:
            passed, total = int(p.get("passed") or 0), int(p.get("total") or 0)
        except (TypeError, ValueError):
            continue
        if total <= 0:
            continue
        key = (passed / total, passed, total)
        if best is None or key >= best:  # 同样的通过率取后一次
            best = key
    return {"code_passed": best[1] if best else None, "code_total": best[2] if best else None}


_WIDGET_CONFIG = re.compile(r'<script[^>]*id="widget-config"[^>]*>(.*?)</script>', re.S)


def _quiz_items(session: ChatSession, artifact_id: str | None) -> list[dict]:
    """从会话里的练习产物 HTML 取出题目配置（找不到 artifact_id 就取最后一个练习）。"""
    arts = [a for m in session.messages for a in (m.artifacts or []) if artifact_modality(a) == "game"]
    if artifact_id:
        arts = [a for a in arts if a.get("id") == artifact_id] or arts
    for a in reversed(arts):
        mt = _WIDGET_CONFIG.search(a.get("html") or "")
        if not mt:
            continue
        try:
            return json.loads(mt.group(1).replace("<\\/", "</")).get("items") or []
        except (json.JSONDecodeError, AttributeError):
            continue
    return []


def _answer_text(it: dict) -> str:
    """正确答案的可读文字：全部题型（含 fill / tree_order / steps）交给 quizbank.answer_text。"""
    if not it:
        return ""
    from ..agent import quizbank  # 延迟导入，与 artifact_modality 同理

    try:
        return quizbank.answer_text(it) or ""
    except Exception:  # noqa: BLE001 —— 老产物 / 字段不全时只是少一句正确答案
        return ""


_TYPE_NAME = {"choice": "选择", "truefalse": "判断", "match": "连线", "order": "排序",
              "fill": "填空", "tree_order": "点结点", "steps": "手工模拟"}


def quiz_review(db: Session, session: ChatSession) -> dict:
    """最近一次本节练习的结果、错题说明与答对的题（注入小结提示词）。

    right = 答对的题（题型 + 题干）：小结开头的表扬要落在真答对的题上——真实模型实测只给错题时，
    它会凭印象夸到学生恰好答错的那个点。
    """
    quizzes = learner.session_events(db, session.id, ("quiz_result",), topic_id=session.topic_id)
    if not quizzes:
        return {"correct": None, "total": None, "wrong": "", "right": ""}
    p = quizzes[-1].payload or {}
    items = _quiz_items(session, p.get("artifact_id"))
    lines, right = [], []
    for r in p.get("items") or []:
        if not isinstance(r, dict):
            continue
        i = r.get("i")
        it = items[i] if isinstance(i, int) and 0 <= i < len(items) else {}
        kind = _TYPE_NAME.get(r.get("type") or it.get("type") or "", "")
        stem = (it.get("question") or it.get("statement") or it.get("prompt") or "").rstrip("。；;")
        line = f"- 第 {i + 1 if isinstance(i, int) else '?'} 题" + (f"（{kind}题）" if kind else "") + (f"：{stem}" if stem else "")
        if r.get("correct"):
            right.append(line)
            continue
        ans = _answer_text(it)
        if ans:
            line += f"；正确答案：{ans}"
        if it.get("explanation"):
            line += f"；解析：{it['explanation']}"
        if r.get("mistakes"):
            line += f"（试错 {r['mistakes']} 次）"
        lines.append(line)
    return {"correct": p.get("correct"), "total": p.get("total"), "wrong": "\n".join(lines), "right": "\n".join(right)}


# ---------------------------------------------------------------- 学习地图与首页三卡
def _plan(db: Session, pack: Pack, profile_id: str, user_id: str | None = None) -> dict:
    """地图、首页三卡、建议共用的一次性计算。"""
    profile = pack.profile(profile_id)
    pairs = pack.topics_for(profile_id)
    nums = pack.topic_numbers(profile_id)
    mm = learner.mastery_map(db, pack.id, profile_id, user_id=user_id)
    scores = {tid: m.score for tid, m in mm.items()}
    sessions = [s for s in lesson_sessions(db, pack.id, profile_id, user_id) if s.topic_id in nums]
    by_topic: dict[str, ChatSession] = {}
    for s in sessions:
        by_topic.setdefault(s.topic_id, s)
    # 当前在上 = 最近更新的、知识点还没掌握的上课会话
    current = next((s for s in sessions if scores.get(s.topic_id, 0.0) < MASTERED), None)
    current_tid = current.topic_id if current else None
    nexts = [t for t in learner.next_topics(pack, profile_id, scores) if t != current_tid]

    def last_seen(tid: str) -> datetime | None:
        cands = [_naive(mm[tid].updated_at) if tid in mm else None, _naive(by_topic[tid].updated_at) if tid in by_topic else None]
        cands = [c for c in cands if c]
        return max(cands) if cands else None

    reviews = sorted(
        (t.id for _ch, t in pairs if t.id in mm and mm[t.id].attempts > 0 and mm[t.id].score < WEAK
         and t.id != current_tid and t.id not in nexts[:1]),
        key=lambda tid: last_seen(tid) or datetime.min,
    )
    return {
        "profile": profile, "pairs": pairs, "nums": nums, "mm": mm, "scores": scores,
        "by_topic": by_topic, "current": current, "nexts": nexts, "reviews": reviews, "last_seen": last_seen,
    }


def _topic_status(pack: Pack, plan: dict, t) -> tuple[str, str | None]:
    """mastered > current > next > learning > ready。不锁节：前置没掌握也是 ready，
    另给第一个未掌握前置的节号（前端显示"建议先学 5.1"）。"""
    scores, nums = plan["scores"], plan["nums"]
    s = scores.get(t.id, 0.0)
    m = plan["mm"].get(t.id)
    if s >= MASTERED:
        return "mastered", None
    if plan["current"] is not None and plan["current"].topic_id == t.id:
        return "current", None
    if plan["nexts"] and plan["nexts"][0] == t.id:
        return "next", None
    if (m and m.attempts > 0) or s > 0:
        return "learning", None
    missing = [p for p in pack.prerequisites_for(plan["profile"].id, t) if scores.get(p, 0.0) < MASTERED and p in nums]
    return "ready", (nums[missing[0]][1] if missing else None)


def _days_since(dt: datetime | None) -> int | None:
    if dt is None:
        return None
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    return max(0, int((now - dt).total_seconds() // 86400))


def _continue_detail(db: Session, pack: Pack, session: ChatSession) -> str:
    st = lesson_state(db, pack, session)
    if st is None:
        return ""
    cur = st["current"]
    if cur is not None:
        idx = [s["id"] for s in st["steps"]].index(cur["id"]) + 1
        return f"接下来：{cur['label']} · 第 {idx} / {len(st['steps'])} 步"
    return f"掌握度 {_pct(st['mastery'])}%，再练一次巩固一下"


def _next_detail(pack: Pack, plan: dict, tid: str) -> str:
    t = pack.topic(tid)
    pre = pack.prerequisites_for(plan["profile"].id, t) if t is not None else []
    if pre:
        names = "、".join(plan["nums"][p][1] for p in pre[:3] if p in plan["nums"])
        return f"前置 {names} 已掌握，可以开始" if names else "前置已掌握，可以开始"
    return f"共 {len(pack.steps_for(tid, plan['profile'].id))} 步 · 从这里开始"


def _review_detail(plan: dict, tid: str) -> str:
    days = _days_since(plan["last_seen"](tid))
    if days:
        return f"{days} 天没碰，做两道找找感觉"
    return f"掌握度 {_pct(plan['scores'].get(tid, 0.0))}%，做两道巩固一下"


def _card(pack: Pack, plan: dict, tid: str, detail: str) -> dict:
    s = plan["by_topic"].get(tid)
    return {"topic": pack.topic_ref(plan["profile"].id, tid), "mastery": round(plan["scores"].get(tid, 0.0), 4),
            "session_id": s.id if s else None, "detail": detail}


def _cards(db: Session, pack: Pack, plan: dict) -> dict:
    cur, nexts, reviews = plan["current"], plan["nexts"], plan["reviews"]
    return {
        "continue": _card(pack, plan, cur.topic_id, _continue_detail(db, pack, cur)) if cur else None,
        "next": _card(pack, plan, nexts[0], _next_detail(pack, plan, nexts[0])) if nexts else None,
        "review": _card(pack, plan, reviews[0], _review_detail(plan, reviews[0])) if reviews else None,
    }


def _suggestions(pack: Pack, plan: dict, cards: dict, limit: int = 3) -> list[dict]:
    """小灯的建议：继续上课 / 下一节 / 该复习了，不足 3 条再用 next_topics 与薄弱点补齐。"""
    out: list[dict] = []
    seen: set[str] = set()

    def add(kind: str, title: str, c: dict | None) -> None:
        if c is None or c["topic"] is None or c["topic"]["id"] in seen or len(out) >= limit:
            return
        seen.add(c["topic"]["id"])
        out.append({"kind": kind, "topic": c["topic"], "title": title, "detail": c["detail"], "session_id": c["session_id"]})

    add("continue", "把这一节上完", cards["continue"])
    add("next", "开始新的一节", cards["next"])
    add("review", "该复习了", cards["review"])
    for tid in plan["nexts"][1:]:
        add("next", "也可以学这一节", _card(pack, plan, tid, _next_detail(pack, plan, tid)))
    for tid in plan["reviews"][1:]:
        add("review", "该复习了", _card(pack, plan, tid, _review_detail(plan, tid)))
    return out


_EVENT_LABEL = {
    "quiz_result": "练习",
    "animation_started": "演示",
    "animation_finished": "演示",
    "demo_done": "演示",
    "code_result": "编程",
    "code_check_passed": "编程",
    "code_check_failed": "编程",
    "code_run": "编程",
    "hint_used": "提示",
    "solution_viewed": "编程",
    "lesson_summary": "小结",
}


def _delta(p: dict) -> str:
    if "mastery_before" not in p or "mastery_after" not in p:
        return ""
    d = _pct(float(p["mastery_after"]) - float(p["mastery_before"]))
    return f" · 掌握度 {'+' if d >= 0 else '−'}{abs(d)}%"


def event_line(ev: LearnerEvent) -> tuple[str, str]:
    """学习事件 → ("练习", "答对 3 / 4 · 掌握度 +12%")。"""
    p = ev.payload or {}
    label = _EVENT_LABEL.get(ev.kind, "学习")
    if ev.kind == "quiz_result":
        detail = f"答对 {p.get('correct', '?')} / {p.get('total', '?')}" + _delta(p)
    elif ev.kind == "animation_finished":
        detail = "看完了" + _delta(p)
    elif ev.kind == "animation_started":
        detail = "开始看"
    elif ev.kind == "demo_done":
        detail = "看完了算法演示"
    elif ev.kind == "code_result":
        detail = f"通过 {p.get('passed', '?')} / {p.get('total', '?')} 个测试用例" + _delta(p)
    elif ev.kind == "code_check_passed":
        detail = "检查通过" + _delta(p)
    elif ev.kind == "code_check_failed":
        detail = "检查没通过，再改改"
    elif ev.kind == "code_run":
        detail = "运行了代码"
    elif ev.kind == "hint_used":
        detail = "看了提示"
    elif ev.kind == "solution_viewed":
        detail = "看了参考答案" + _delta(p)
    elif ev.kind == "lesson_summary":
        detail = f"本节 {_pct(float(p.get('before') or 0))}% → {_pct(float(p.get('after') or 0))}%"
        if p.get("mastered"):
            detail += " · 已掌握"
    else:
        detail = ev.kind
    return label, detail


def recent_learning(db: Session, pack: Pack, profile_id: str, limit: int = 3, *, user_id: str | None = None) -> list[dict]:
    nums = pack.topic_numbers(profile_id)
    out = []
    for ev in learner.recent_events(db, pack.id, profile_id, limit=50, user_id=user_id):
        if not ev.topic_id or ev.topic_id not in nums or ev.kind not in _EVENT_LABEL:
            continue
        label, detail = event_line(ev)
        out.append({"at": iso(ev.created_at), "topic": pack.topic_ref(profile_id, ev.topic_id), "kind": ev.kind,
                    "label": label, "detail": detail})
        if len(out) >= limit:
            break
    return out


def learner_map(db: Session, pack: Pack, profile_id: str, user_id: str | None = None) -> dict:
    """学习地图页：章 / 节 / 节号 / 掌握度 / 状态 / 前置建议 + 小灯的建议 + 最近的学习。"""
    plan = _plan(db, pack, profile_id, user_id)
    nums, mm, by_topic = plan["nums"], plan["mm"], plan["by_topic"]
    chapters, n_mastered, n_learning = [], 0, 0
    for ci, ch in enumerate(pack.chapters, start=1):
        topics = []
        for t in ch.topics:
            if t.id not in nums:
                continue
            status, hint = _topic_status(pack, plan, t)
            n_mastered += status == "mastered"
            n_learning += status in ("current", "learning")
            m, s = mm.get(t.id), by_topic.get(t.id)
            topics.append({
                "id": t.id, "number": nums[t.id][1], "title": t.title, "optional": t.optional,
                "mastery": round(m.score, 4) if m else 0.0, "attempts": m.attempts if m else 0,
                "status": status, "prereq_hint": hint,
                "session_id": s.id if s else None, "last_seen_at": iso(plan["last_seen"](t.id)),
            })
        if topics:
            done = sum(1 for x in topics if x["status"] == "mastered")
            chapters.append({"id": ch.id, "index": ci, "number": pack.chapter_number(ch), "title": ch.title,
                             "book_pages": list(ch.book_pages) or None,
                             "progress": round(done / len(topics), 2), "topics": topics})
    cards = _cards(db, pack, plan)
    return {
        "profile_id": profile_id,
        "course_title": pack.name,
        "totals": {"chapters": len(chapters), "topics": len(nums), "mastered": n_mastered, "learning": n_learning},
        "chapters": chapters,
        "suggestions": _suggestions(pack, plan, cards),
        "recent": recent_learning(db, pack, profile_id, user_id=user_id),
    }


def overview(db: Session, pack: Pack, profile_id: str, user_id: str | None = None) -> dict:
    """首页"按路线上课"三卡 + 侧边栏"已掌握 / 总节数"。"""
    plan = _plan(db, pack, profile_id, user_id)
    mastered = sum(1 for tid in plan["nums"] if plan["scores"].get(tid, 0.0) >= MASTERED)
    return {"mastered": mastered, "total": len(plan["nums"]), "cards": _cards(db, pack, plan)}


def lesson_hint(db: Session, pack: Pack, profile_id: str, topic_id: str, user_id: str | None = None) -> dict | None:
    """自由提问里"去上这一节"卡片的数据（SSE 事件 lesson_hint）；不是课程包里的知识点返回 None。"""
    if not pack.has_topic(profile_id, topic_id):
        return None
    m = learner.topic_mastery(db, pack.id, profile_id, topic_id, user_id=user_id)
    s = find_lesson_session(db, pack.id, profile_id, topic_id, user_id)
    return {
        "type": "lesson_hint",
        "topic": pack.topic_ref(profile_id, topic_id),
        "mastery": round(m.score, 4) if m else 0.0,
        "steps_count": len(pack.steps_for(topic_id, profile_id)),
        "session_id": s.id if s else None,
    }


# ---------------------------------------------------------------- 作业判定（assignments/service 用）
def step_done_at(
    db: Session, pack: Pack, session: ChatSession, *, require_code_pass: bool = False
) -> dict[str, datetime | None]:
    """上课会话里每类步骤最早完成的时刻（naive UTC），没完成为 None。键是步骤 kind：

      explain    第一条非空 assistant 消息
      animation  第一个本节 demo_done 事件（作业判定只认事件，不认演示产物——兜底动画没有"播完"信号）
      game       第一个本节 quiz_result 事件
      codelab    第一个本节 code_result 事件；require_code_pass 时要 passed == total > 0 的那次
      summary    第一个本节 lesson_summary 事件

    与 step_done 的区别：step_done 是上课步骤条用的"做没做过"（演示产物也算），这里给作业算完成时刻。
    自由提问会话（没有 topic_id）一律全 None。
    """
    out: dict[str, datetime | None] = {k: None for k in ("explain", "animation", "game", "codelab", "summary")}
    if not session.topic_id:
        return out
    for m in _visible(session):
        if m.role == "assistant" and (m.content or "").strip():
            t = _naive(m.created_at)
            if out["explain"] is None or (t is not None and t < out["explain"]):
                out["explain"] = t
    kind_of = {"demo_done": "animation", "quiz_result": "game", "code_result": "codelab", "lesson_summary": "summary"}
    events = learner.session_events(db, session.id, tuple(kind_of), topic_id=session.topic_id)
    for e in events:  # 已按时间正序
        k = kind_of[e.kind]
        if out[k] is not None:
            continue
        if e.kind == "code_result" and require_code_pass:
            p = e.payload or {}
            try:
                passed, total = int(p.get("passed") or 0), int(p.get("total") or 0)
            except (TypeError, ValueError):
                continue
            if total <= 0 or passed < total:
                continue
        out[k] = _naive(e.created_at)
    return out
