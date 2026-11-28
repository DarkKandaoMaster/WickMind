"""知识图谱 / 推荐 / 兴趣 / 教材目录进度（比赛版施工说明 §5：/api/learner/graph、recommend、textbook）。

纯规则，不调模型；按 (账号, 课程包, profile) 统计，数据来自 mastery / learner_events / chat_sessions。

知识图谱
- 节点 = 该学段可见的知识点（pack.topics_for）；边 = pack.prerequisites_for（学段看不到的先修沿先修链往上接到可见祖先）。
- layer = 拓扑分层：没有先修的在第 0 层，其余 = 先修的最大层 + 1。
- status：mastered（掌握度 ≥ 60%）/ learning（练过、看过演示或开过这一节的课）/ new。
- in_textbook：知识点是否出现在当前教材（参数 textbook_id，缺省取账号的教材）的某一课里；没有教材时全为 false。
- depth：该学段的深度标签（syllabus 的 depth[profile]），没有为空串。

推荐路径 path（3～6 个）：从"已掌握的边界"出发贪心地挑——候选 = 没掌握、不是选学、先修都已掌握（或已在路径里）的知识点，
按分数从高到低取：教材里有 +2、学过一部分 +1、是某个"学过但先修没掌握"的知识点的先修 +1.5、兴趣（被问过的次数归一）+0.5、
层越深越靠后（−0.1 × layer），同分时教材里的知识点按教材课序（第一次出现的那一课）在前，再按课程顺序
（新账号的"推荐下一课"因此与"从第一课开始"一致）。每取一个就把它当作"已掌握"再找下一个。
reasons = 路径上每个知识点一句中文理由，例如"5.7 的先修 5.5 只有 40%，先补 5.5"。

兴趣 interests：interest 事件（编排器在自由提问时记命中的知识点、在学生点名某种学习方式时记模态）按次数排序，
topics[{id, title, count}]（前 5）、modalities[{id, label, count}]。

推荐 recommend：next = 推荐路径前 3 个（带理由）；review = 掌握度下降 / 偏弱 / 已掌握但久未复习的知识点（前 3 个）；
resources = 按兴趣 top 知识点、推荐路径、正在学的知识点挑出的预制资料（topic.resources，前 4 条）。
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db.models import ChatSession, LearnerEvent
from ..packs.loader import Pack, Textbook, Topic
from . import service as learner
from .service import MASTERED, WEAK

PATH_MAX = 6          # 推荐路径最多几个（可选的少于 3 个时就只有那么多）
REVIEW_DAYS = 7          # 已掌握的知识点这么多天没碰就提醒复习
INTEREST_TOPICS = 5


def _naive(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.astimezone(timezone.utc).replace(tzinfo=None) if dt.tzinfo else dt


def _pct(x: float) -> int:
    return int(x * 100 + 0.5)


def _events(db: Session, pack: Pack, profile_id: str, user_id: str) -> list[LearnerEvent]:
    return list(db.scalars(
        select(LearnerEvent)
        .where(LearnerEvent.pack_id == pack.id, LearnerEvent.profile_id == profile_id, learner.owner(LearnerEvent.user_id, user_id))
        .order_by(LearnerEvent.created_at, LearnerEvent.id)
    ))


def _session_topics(db: Session, pack: Pack, profile_id: str, user_id: str) -> set[str]:
    rows = db.scalars(
        select(ChatSession.topic_id).where(
            ChatSession.pack_id == pack.id, ChatSession.profile_id == profile_id,
            learner.owner(ChatSession.user_id, user_id), ChatSession.topic_id.is_not(None),
        )
    )
    return {t for t in rows if t}


# ---------------------------------------------------------------- 兴趣
def interests_from(pack: Pack, profile_id: str, events: list[LearnerEvent]) -> dict:
    topics: Counter[str] = Counter()
    mods: Counter[str] = Counter()
    for e in events:
        if e.kind != "interest":
            continue
        p = e.payload or {}
        tid = p.get("topic_id") or e.topic_id
        if tid and pack.has_topic(profile_id, tid):
            topics[tid] += 1
        if p.get("modality"):
            mods[str(p["modality"])] += 1
    from ..agent.generators.base import MODALITY_LABELS  # 延迟导入，与 lesson.artifact_modality 同理

    return {
        "topics": [{"id": t, "title": pack.topic(t).title, "count": n} for t, n in topics.most_common(INTEREST_TOPICS)],
        "modalities": [{"id": m, "label": MODALITY_LABELS.get(m, m), "count": n} for m, n in mods.most_common()],
    }


def interests(db: Session, pack: Pack, profile_id: str, *, user_id: str) -> dict:
    return interests_from(pack, profile_id, _events(db, pack, profile_id, user_id))


# ---------------------------------------------------------------- 图谱
def _layers(pack: Pack, profile_id: str, topics: list[Topic]) -> tuple[dict[str, int], dict[str, list[str]]]:
    prereqs = {t.id: pack.prerequisites_for(profile_id, t) for t in topics}
    layer: dict[str, int] = {}

    def depth(tid: str, stack: frozenset) -> int:
        if tid in layer:
            return layer[tid]
        if tid in stack:  # 环：当作根
            return 0
        ps = [p for p in prereqs.get(tid, []) if p in prereqs]
        v = 0 if not ps else 1 + max(depth(p, stack | {tid}) for p in ps)
        layer[tid] = v
        return v

    for t in topics:
        depth(t.id, frozenset())
    return layer, prereqs


def _context(db: Session, pack: Pack, profile_id: str, user_id: str, textbook: Textbook | None) -> dict:
    """图谱 / 推荐共用的一次性计算。"""
    topics = [t for _ch, t in pack.topics_for(profile_id)]
    order = {t.id: i for i, t in enumerate(topics)}
    module = {t.id: ch for ch, t in pack.topics_for(profile_id)}
    layer, prereqs = _layers(pack, profile_id, topics)
    mm = learner.mastery_map(db, pack.id, profile_id, user_id=user_id)
    scores = {tid: m.score for tid, m in mm.items()}
    events = _events(db, pack, profile_id, user_id)
    touched = {e.topic_id for e in events if e.topic_id and e.kind not in ("interest", "badge")}
    touched |= _session_topics(db, pack, profile_id, user_id)
    touched |= {tid for tid, m in mm.items() if (m.attempts or 0) > 0 or (m.score or 0) > 0}
    in_tb = textbook.topic_ids() if textbook is not None else set()
    tb_order: dict[str, int] = {}  # 知识点 → 它第一次出现的那一课在教材里的序号
    if textbook is not None:
        for i, (_u, ls) in enumerate(textbook.iter_lessons()):
            for tid in ls.topics:
                tb_order.setdefault(tid, i)
    ints = interests_from(pack, profile_id, events)

    def status(tid: str) -> str:
        if scores.get(tid, 0.0) >= MASTERED:
            return "mastered"
        return "learning" if tid in touched else "new"

    return {
        "topics": topics, "order": order, "module": module, "layer": layer, "prereqs": prereqs, "mm": mm,
        "scores": scores, "events": events, "status": {t.id: status(t.id) for t in topics}, "in_tb": in_tb,
        "tb_order": tb_order,
        "interests": ints, "nums": pack.topic_numbers(profile_id), "textbook": textbook,
        # 游戏版学段（有 scene_style）的理由里不写知识点编号（"2.2 的先修 2.1"），孩子看不懂，改写「知识点名」
        "by_title": bool(getattr(pack.profile(profile_id), "scene_style", None)),
    }


def _label(ctx: dict, pack: Pack, tid: str) -> str:
    if ctx.get("by_title"):
        return f"「{pack.topic(tid).title}」"
    num = ctx["nums"].get(tid, (0, ""))[1]
    return num or pack.topic(tid).title


def _path(pack: Pack, ctx: dict) -> tuple[list[str], dict[str, str]]:
    scores, status, prereqs, layer, order = ctx["scores"], ctx["status"], ctx["prereqs"], ctx["layer"], ctx["order"]
    tb_order = ctx["tb_order"]
    no_tb = len(tb_order) + len(order)  # 不在教材里的排在教材课之后
    by_id = {t.id: t for t in ctx["topics"]}
    interest = {x["id"]: x["count"] for x in ctx["interests"]["topics"]}
    top_interest = max(interest.values(), default=0)
    done = {tid for tid, s in status.items() if s == "mastered"}
    # 学过一部分、但先修没掌握的知识点 → 它们没掌握的先修要先补
    blocked: dict[str, str] = {}  # 先修 → 被它挡住的知识点
    for tid, s in status.items():
        if s == "learning":
            for p in prereqs[tid]:
                if p not in done and p not in blocked:
                    blocked[p] = tid
    path: list[str] = []
    reasons: dict[str, str] = {}
    while len(path) < PATH_MAX:
        ready = [
            t for t in ctx["topics"]
            if t.id not in done and t.id not in path and not t.optional
            and all(p in done or p in path for p in prereqs[t.id])
        ]
        if not ready:
            break

        def score(t: Topic) -> tuple[float, int, int]:
            v = 0.0
            if t.id in ctx["in_tb"]:
                v += 2.0
            if status[t.id] == "learning":
                v += 1.0
            if t.id in blocked:
                v += 1.5
            if top_interest and t.id in interest:
                v += 0.5 * interest[t.id] / top_interest
            v -= 0.1 * layer.get(t.id, 0)
            return (-v, tb_order.get(t.id, no_tb), order[t.id])

        pick = min(ready, key=score)
        path.append(pick.id)
        reasons[pick.id] = _reason(pack, ctx, pick, path, blocked, interest)
    return path, reasons


def _reason(pack: Pack, ctx: dict, t: Topic, path: list[str], blocked: dict[str, str], interest: dict) -> str:
    scores, prereqs, status = ctx["scores"], ctx["prereqs"], ctx["status"]
    me = _label(ctx, pack, t.id)
    kid = bool(ctx.get("by_title"))  # 游戏版学段：不说"先修"，用知识点名
    if t.id in blocked:
        other = blocked[t.id]
        pct = _pct(scores.get(t.id, 0.0))
        line = (f"学{_label(ctx, pack, other)}要先会{me}，现在只有 {pct}%，先补一补" if kid
                else f"{_label(ctx, pack, other)} 的先修 {me} 只有 {pct}%，先补 {me}")
    elif status[t.id] == "learning":
        pct = _pct(scores.get(t.id, 0.0))
        line = "刚开了个头，接着学" if pct < 5 else f"已经学了一部分（掌握度 {pct}%），接着学完"
    else:
        earlier = [p for p in prereqs[t.id] if p in path[:-1]]
        if earlier:
            line = f"学完{_label(ctx, pack, earlier[-1])}再学它" if kid else f"学完 {_label(ctx, pack, earlier[-1])} 之后接着学"
        elif prereqs[t.id]:
            names = "、".join(_label(ctx, pack, p) for p in prereqs[t.id][:3])
            line = f"{names}已经会了，可以开始" if kid else f"先修 {names} 已掌握，可以开始"
        else:
            line = "不用先学别的，可以直接开始" if kid else "不需要先修，可以直接开始"
    if t.id in interest:
        line += "，也是你常问的方向"
    return line


def graph(db: Session, pack: Pack, profile_id: str, *, user_id: str, textbook: Textbook | None = None) -> dict:
    ctx = _context(db, pack, profile_id, user_id, textbook)
    nodes, edges = [], []
    for t in ctx["topics"]:
        ch = ctx["module"][t.id]
        nodes.append({
            "id": t.id,
            "title": t.title,
            "number": ctx["nums"][t.id][1],
            "module": ch.id,
            "module_title": ch.title,
            "mastery": round(ctx["scores"].get(t.id, 0.0), 4),
            "status": ctx["status"][t.id],
            "in_textbook": t.id in ctx["in_tb"],
            "depth": t.depth.get(profile_id, ""),
            "layer": ctx["layer"].get(t.id, 0),
            "optional": t.optional,
        })
        edges += [{"from": p, "to": t.id} for p in ctx["prereqs"][t.id]]
    path, reasons = _path(pack, ctx)
    return {
        "pack_id": pack.id,
        "profile_id": profile_id,
        "textbook_id": textbook.id if textbook else None,
        "nodes": nodes,
        "edges": edges,
        "path": path,
        "reasons": reasons,
        "interests": ctx["interests"],
    }


# ---------------------------------------------------------------- 推荐
def _review(pack: Pack, ctx: dict, now: datetime, exclude: set[str], limit: int = 3) -> list[dict]:
    last_change: dict[str, LearnerEvent] = {}
    last_seen: dict[str, datetime] = {}
    for e in ctx["events"]:
        if not e.topic_id or e.kind in ("interest", "badge"):
            continue
        last_seen[e.topic_id] = _naive(e.created_at)
        p = e.payload or {}
        if "mastery_before" in p and "mastery_after" in p:
            last_change[e.topic_id] = e
    for tid, m in ctx["mm"].items():
        u = _naive(m.updated_at)
        if u and (tid not in last_seen or u > last_seen[tid]):
            last_seen[tid] = u
    out: list[tuple[int, datetime, dict]] = []
    for t in ctx["topics"]:
        m = ctx["mm"].get(t.id)
        if m is None or (m.attempts or 0) <= 0 or t.id in exclude:
            continue
        s = m.score or 0.0
        ev = last_change.get(t.id)
        seen = last_seen.get(t.id) or datetime.min
        days = max(0, int((now - seen).total_seconds() // 86400)) if seen != datetime.min else None
        reason, rank = None, 9
        if ev is not None:
            b, a = float(ev.payload["mastery_before"]), float(ev.payload["mastery_after"])
            if a < b - 0.01:
                reason, rank = f"最近一次练习掌握度从 {_pct(b)}% 降到 {_pct(a)}%，再巩固一下", 0
        if reason is None and s < WEAK:
            reason, rank = f"掌握度只有 {_pct(s)}%，做两道找找感觉", 1
        if reason is None and s >= MASTERED and days is not None and days >= REVIEW_DAYS:
            reason, rank = f"已经 {days} 天没复习了，做两道防止遗忘", 2
        if reason:
            out.append((rank, seen, {"topic_id": t.id, "title": t.title, "reason": reason}))
    out.sort(key=lambda x: (x[0], x[1]))
    return [x[2] for x in out[:limit]]


def _resources(pack: Pack, ctx: dict, path: list[str], limit: int = 4) -> list[dict]:
    picks: list[tuple[str, str]] = []
    for x in ctx["interests"]["topics"]:
        picks.append((x["id"], f"你常问「{x['title']}」方面的问题，这份资料可以看看"))
    for tid in path:
        picks.append((tid, f"下一步要学「{pack.topic(tid).title}」，可以先看看"))
    for t in ctx["topics"]:
        if ctx["status"][t.id] == "learning":
            picks.append((t.id, f"正在学「{t.title}」，这是配套资料"))
    out, seen = [], set()
    for tid, reason in picks:
        t = pack.topic(tid)
        for r in (t.resources if t else []):
            if r.url in seen:
                continue
            seen.add(r.url)
            out.append({"topic_id": tid, "kind": r.kind, "title": r.title, "url": r.url, "note": r.note, "reason": reason})
            if len(out) >= limit:
                return out
    return out


def recommend(
    db: Session, pack: Pack, profile_id: str, *, user_id: str, textbook: Textbook | None = None, now: datetime | None = None,
) -> dict:
    ctx = _context(db, pack, profile_id, user_id, textbook)
    path, reasons = _path(pack, ctx)
    nxt = [{"topic_id": tid, "title": pack.topic(tid).title, "reason": reasons[tid]} for tid in path[:3]]
    now = _naive(now or datetime.now(timezone.utc))
    return {
        "next": nxt,
        "review": _review(pack, ctx, now, exclude=set(path[:1])),
        "resources": _resources(pack, ctx, path),
    }


# ---------------------------------------------------------------- 教材目录 + 进度
def textbook_progress(db: Session, pack: Pack, profile_id: str, textbook: Textbook, *, user_id: str) -> dict:
    """教材目录 + 每课掌握度（所含知识点平均）与状态 new / learning / mastered / unmapped。"""
    ctx = _context(db, pack, profile_id, user_id, textbook)
    scores, status, nums = ctx["scores"], ctx["status"], ctx["nums"]
    units, totals = [], Counter()
    for u in textbook.units:
        lessons = []
        for ls in u.lessons:
            tops = [t for t in ls.topics if pack.has_topic(profile_id, t)]
            if not tops:
                st, avg = "unmapped", None
            else:
                avg = sum(scores.get(t, 0.0) for t in tops) / len(tops)
                if avg >= MASTERED:
                    st = "mastered"
                elif any(status.get(t) != "new" for t in tops):
                    st = "learning"
                else:
                    st = "new"
            totals["lessons"] += 1
            totals[st] += 1
            lessons.append({
                "id": ls.id, "number": ls.number, "title": ls.title, "page": ls.first_page, "pages": list(ls.pages),
                "mapped": bool(tops), "mastery": round(avg, 4) if avg is not None else None, "status": st,
                "topics": [{"id": t, "title": pack.topic(t).title, "number": nums.get(t, (0, ""))[1],
                            "mastery": round(scores.get(t, 0.0), 4), "status": status.get(t, "new")} for t in tops],
                "sections": [sec.model_dump() for sec in ls.sections],
            })
        units.append({"id": u.id, "number": u.number, "title": u.title, "page": u.page, "lessons": lessons})
    return {
        "pack_id": pack.id,
        "profile_id": profile_id,
        "textbook": textbook_meta(textbook),
        "units": units,
        "totals": {
            "lessons": totals["lessons"], "mapped": totals["lessons"] - totals["unmapped"],
            "mastered": totals["mastered"], "learning": totals["learning"], "new": totals["new"],
            "unmapped": totals["unmapped"],
        },
    }


def textbook_meta(tb: Textbook) -> dict:
    """教材的展示信息（不含 pdf 路径）+ 单元 / 课 / 已映射课数。"""
    return {
        "id": tb.id, "stage": tb.stage, "profile": tb.profile, "short": tb.short, "series": tb.series,
        "publisher": tb.publisher, "volume": tb.volume, "title": tb.title, "grades": list(tb.grades),
        "cover_color": tb.cover_color, "label": tb.label(), "auto": tb.auto, **tb.counts(),
    }
