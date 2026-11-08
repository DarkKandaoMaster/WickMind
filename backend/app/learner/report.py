"""一页学习报告（给学生自己看）：最近 N 天学了什么、掌握度怎么变化、练习与编程题的成绩。

纯规则生成，不调模型。数据全部来自 learner_events / mastery / 会话消息，按账号隔离（user_id 必填）。

- 时间范围按**本机本地日期**算：今天往前数 days 天（含今天），库里的时间是 naive UTC，比较前换算。
- 知识点的 before = 本期第一条"改过掌握度"的事件里记的 mastery_before（record_event 写进 payload）；
  本期没有改过掌握度的事件 → before = 当前值（没有变化）。同一时刻的多条事件（Windows 时钟精度约 15 ms）
  按"mastery_before 没有被别的事件的 mastery_after 接上"找链头，找不到再按时间取第一条。
- 学习时长是估计值：每类事件 / 每条学生消息按固定分钟数累加（见 _MINUTES），只用于给一个量级。
- 编程通过率：本期全部 code_result 事件（payload {artifact_id, lab_id, passed, total}）的 passed 之和 / total 之和；
  另按 lab_id 数提交过几道题、几道有过全部通过的提交。
- 错题重做（quiz_result.payload.retry）算学习活动，但不进练习次数与答对率。
- interests：兴趣偏好（learner.graph.interests，最常问的知识点 / 最常点名的学习方式）。
- calendar：近 30 天（含今天）每天的学习次数 = 学习事件数（interest / badge 不算）+ 学生消息数，前端画日历热力。
"""

from __future__ import annotations

from collections import Counter
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db.models import HIDDEN_MARKERS, ChatSession, LearnerEvent, Message
from ..packs.loader import Pack
from . import graph as graphs
from . import lesson as lessons
from . import service as learner
from .service import MASTERED, WEAK

FALLBACK_NAME = "同学"  # 没传 username 时报告上的称呼（接口总会传）

# 估算学习时长：每条事件 / 每条学生消息大约占几分钟（quiz_result 另按题数算）
_MINUTES = {
    "animation_started": 1.0,
    "animation_finished": 2.0,
    "demo_done": 2.0,
    "code_run": 1.0,
    "code_result": 3.0,
    "code_check_passed": 2.0,
    "code_check_failed": 2.0,
    "hint_used": 0.5,
    "solution_viewed": 1.0,
    "lesson_summary": 1.0,
}
_MSG_MINUTES = 1.5
_EVENTS_PER_TOPIC = 6  # 每个知识点在报告里最多列几条事件


# ---------------------------------------------------------------- 时间
def _local_date(dt: datetime) -> date:
    """库里的 naive UTC → 本机本地日期。"""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone().date()


def _range(days: int, now: datetime | None) -> tuple[date, date, datetime]:
    """(起始本地日期, 结束本地日期 = 今天, 起始时刻的 naive UTC)。"""
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    today = now.astimezone().date()
    start = today - timedelta(days=days - 1)
    start_local = datetime.combine(start, time.min).astimezone()  # 本地零点（带本地时区）
    return start, today, start_local.astimezone(timezone.utc).replace(tzinfo=None)


def _event_minutes(ev: LearnerEvent) -> float:
    if ev.kind == "quiz_result":
        total = (ev.payload or {}).get("total") or 0
        return max(3.0, 0.8 * float(total))  # 一道题约 0.8 分钟，至少 3 分钟
    return _MINUTES.get(ev.kind, 0.5)


# ---------------------------------------------------------------- 掌握度推算
def _has_change(ev: LearnerEvent) -> bool:
    p = ev.payload or {}
    return "mastery_before" in p and "mastery_after" in p


def _first_before(events: list[LearnerEvent]) -> float | None:
    """本期第一条改过掌握度的事件的 mastery_before（events 已按时间正序）。"""
    changes = [e for e in events if _has_change(e)]
    if not changes:
        return None
    afters = Counter(round(float(e.payload["mastery_after"]), 4) for e in changes)
    t0 = changes[0].created_at
    # 与第一条同一时刻的事件里找链头：它的 before 不是任何事件的 after
    for e in changes:
        if e.created_at != t0:
            break
        b = round(float(e.payload["mastery_before"]), 4)
        if afters[b] == 0:
            return b
    return round(float(changes[0].payload["mastery_before"]), 4)


# ---------------------------------------------------------------- 文案
def _period(days: int) -> str:
    return "本周" if days == 7 else f"近 {days} 天"


def _pct(x: float) -> int:
    """四舍五入到整数百分比（不用 round：Python 是银行家舍入，0.125 会变 12，而前端 Math.round 显示 13）。"""
    return int(x * 100 + 0.5)


def _topic_label(t: dict) -> str:
    return f"{t['number']} {t['title']}"


def _highlights(days: int, topics: list[dict], totals: dict, gained: list[dict], active_days: int) -> list[str]:
    period = _period(days)
    out: list[str] = []
    ups = sorted((t for t in topics if t["after"] - t["before"] >= 0.01), key=lambda t: t["after"] - t["before"], reverse=True)
    if ups:
        t = ups[0]
        line = f"{_topic_label(t)} 从 {_pct(t['before'])}% 提到 {_pct(t['after'])}%"
        if t["after"] >= MASTERED:
            line += "，已掌握"
        out.append(line)
    if totals["quizzes"]:
        line = f"练习共 {totals['quizzes']} 次，答对 {totals['correct']} / {totals['total']}"
        if totals["total"]:
            line += f"（{_pct(totals['correct'] / totals['total'])}%）"
        out.append(line)
    if len(gained) >= 2 or (gained and not ups):
        names = "、".join(t["number"] for t in gained[:4]) + ("等" if len(gained) > 4 else "")
        out.append(f"{period}新掌握 {len(gained)} 节：{names}")
    if totals["code_submits"]:
        line = f"编程题提交 {totals['code_submits']} 次（{totals['code_labs']} 道题，{totals['code_labs_solved']} 道全部通过）"
        if totals["code_total"]:
            line += f"，测试用例通过率 {_pct(totals['code_passed'] / totals['code_total'])}%"
        out.append(line)
    if totals["lessons_done"]:
        out.append(f"按路线上完 {totals['lessons_done']} 节课并做了小结")
    if active_days:
        out.append(f"{period}有 {active_days} 天在学习，累计约 {totals['minutes_estimate']} 分钟，碰过 {len(topics)} 个知识点")
    downs = [t for t in topics if t["before"] - t["after"] >= 0.05]
    if downs:
        t = downs[0]
        out.append(f"{_topic_label(t)} 从 {_pct(t['before'])}% 降到 {_pct(t['after'])}%，需要再巩固")
    return out[:3]


def _suggestions(db: Session, pack: Pack, profile_id: str, user_id: str, touched: list[dict]) -> list[dict]:
    """2～3 条：先把正在上的一节上完，再是薄弱点（本期碰过的优先）、按知识点树往下学的下一节。"""
    plan = lessons._plan(db, pack, profile_id, user_id)
    scores, nums = plan["scores"], plan["nums"]
    out: list[dict] = []
    seen: set[str] = set()

    def add(kind: str, tid: str, text: str) -> None:
        if tid in seen or len(out) >= 3 or tid not in nums:
            return
        seen.add(tid)
        out.append({"kind": kind, "topic": pack.topic_ref(profile_id, tid), "text": text})

    def label(tid: str) -> str:
        return f"{nums[tid][1]} {pack.topic(tid).title}"

    cur = plan["current"]
    if cur is not None:
        add("continue", cur.topic_id, f"把 {label(cur.topic_id)} 这一节上完（现在掌握度 {_pct(scores.get(cur.topic_id, 0.0))}%）")
    weak_touched = [t["id"] for t in sorted(touched, key=lambda t: t["after"]) if t["after"] < WEAK and t["attempts"] > 0]
    for tid in weak_touched[:1] + plan["reviews"][:1]:
        add("review", tid, f"{label(tid)} 掌握度 {_pct(scores.get(tid, 0.0))}%，建议再做一次练习巩固")
    for tid in plan["nexts"]:
        add("next", tid, f"可以开始学 {label(tid)}")
        if len(out) >= 3:
            break
    for tid in weak_touched[1:] + plan["reviews"][1:]:
        add("review", tid, f"{label(tid)} 掌握度 {_pct(scores.get(tid, 0.0))}%，建议再做一次练习巩固")
    return out


# ---------------------------------------------------------------- 报告
def build_report(
    db: Session,
    pack: Pack,
    profile_id: str,
    *,
    days: int = 7,
    user_id: str,
    username: str | None = None,
    now: datetime | None = None,
) -> dict:
    profile = pack.profile(profile_id)  # profile 不存在 → KeyError，由接口转 404
    start, today, since = _range(days, now)
    nums = pack.topic_numbers(profile_id)

    events = list(
        db.scalars(
            select(LearnerEvent)
            .where(
                LearnerEvent.pack_id == pack.id,
                LearnerEvent.profile_id == profile_id,
                learner.owner(LearnerEvent.user_id, user_id),
                LearnerEvent.created_at >= since,
                LearnerEvent.kind.not_in(("interest", "badge")),  # 兴趣 / 徽章不算学习活动
            )
            .order_by(LearnerEvent.created_at, LearnerEvent.id)
        )
    )
    msgs = list(
        db.execute(
            select(Message.session_id, Message.created_at)
            .join(ChatSession, ChatSession.id == Message.session_id)
            .where(
                ChatSession.pack_id == pack.id,
                ChatSession.profile_id == profile_id,
                learner.owner(ChatSession.user_id, user_id),
                Message.role == "user",
                Message.content.not_in(HIDDEN_MARKERS),
                Message.created_at >= since,
            )
        )
    )

    # 每日活动（含没有活动的日子，前端画条形图用）
    daily = {start + timedelta(days=i): {"events": 0, "minutes": 0.0} for i in range(days)}
    for ev in events:
        d = daily.get(_local_date(ev.created_at))
        if d is not None:
            d["events"] += 1
            d["minutes"] += _event_minutes(ev)
    for _sid, at in msgs:
        d = daily.get(_local_date(at))
        if d is not None:
            d["minutes"] += _MSG_MINUTES

    quizzes = [e for e in events if e.kind == "quiz_result" and not (e.payload or {}).get("retry")]
    correct = sum(int((e.payload or {}).get("correct") or 0) for e in quizzes)
    total = sum(int((e.payload or {}).get("total") or 0) for e in quizzes)
    sessions = {e.session_id for e in events if e.session_id} | {sid for sid, _ in msgs}
    codes = [e for e in events if e.kind == "code_result"]
    labs: dict = {}
    for e in codes:
        p = e.payload or {}
        key = p.get("lab_id") or p.get("artifact_id") or e.id
        ok = bool(p.get("total")) and int(p.get("passed") or 0) >= int(p.get("total") or 0)
        labs[key] = labs.get(key, False) or ok
    totals = {
        "sessions": len(sessions),
        "lessons_done": sum(1 for e in events if e.kind == "lesson_summary"),
        "quizzes": len(quizzes),
        "correct": correct,
        "total": total,
        # 编程题：提交次数、用例通过数之和 / 用例数之和、提交过几道题、几道有过全部通过
        "code_submits": len(codes),
        "code_passed": sum(int((e.payload or {}).get("passed") or 0) for e in codes),
        "code_total": sum(int((e.payload or {}).get("total") or 0) for e in codes),
        "code_labs": len(labs),
        "code_labs_solved": sum(1 for v in labs.values() if v),
        "minutes_estimate": round(sum(d["minutes"] for d in daily.values())),
    }

    # 本期碰过的知识点（按节号顺序）
    mm = learner.mastery_map(db, pack.id, profile_id, user_id=user_id)
    by_topic: dict[str, list[LearnerEvent]] = {}
    for ev in events:
        if ev.topic_id in nums:
            by_topic.setdefault(ev.topic_id, []).append(ev)
    order = {t.id: i for i, (_ch, t) in enumerate(pack.topics_for(profile_id))}
    topics: list[dict] = []
    for tid in sorted(by_topic, key=lambda x: order.get(x, 1_000_000)):
        evs = by_topic[tid]
        after = round(mm[tid].score, 4) if tid in mm else 0.0
        before = _first_before(evs)
        lines = []
        for ev in evs[-_EVENTS_PER_TOPIC:]:
            label, detail = lessons.event_line(ev)
            lines.append({"at": lessons.iso(ev.created_at), "kind": ev.kind, "label": label, "detail": detail})
        topics.append({
            "id": tid,
            "number": nums[tid][1],
            "title": pack.topic(tid).title,
            "before": before if before is not None else after,
            "after": after,
            "attempts": sum(1 for e in evs if _has_change(e)),
            "events": lines,
        })

    gained = [t for t in topics if t["before"] < MASTERED <= t["after"]]
    mastered_now = sum(1 for tid in nums if tid in mm and mm[tid].score >= MASTERED)
    active_days = sum(1 for d in daily.values() if d["events"] or d["minutes"])

    return {
        "profile": {"id": profile.id, "name": profile.name},
        "course_title": pack.name,
        "range": {"from": start.isoformat(), "to": today.isoformat(), "days": days},
        "student": username or FALLBACK_NAME,
        "totals": totals,
        "mastered_now": mastered_now,
        "mastered_gain": len(gained),
        "topics_total": len(nums),
        "topics": topics,
        "highlights": _highlights(days, topics, totals, gained, active_days),
        "suggestions": _suggestions(db, pack, profile_id, user_id, topics),
        "daily": [{"date": d.isoformat(), "events": v["events"], "minutes": round(v["minutes"])} for d, v in daily.items()],
        "interests": graphs.interests(db, pack, profile_id, user_id=user_id),
        "calendar": _calendar(db, pack, profile_id, user_id, now),
    }


CALENDAR_DAYS = 30


def _calendar(db: Session, pack: Pack, profile_id: str, user_id: str, now: datetime | None) -> list[dict]:
    """近 CALENDAR_DAYS 天每天的学习次数 [{date, count}]（按本机本地日期，含没有学习的日子）。"""
    start, _today, since = _range(CALENDAR_DAYS, now)
    counts = {start + timedelta(days=i): 0 for i in range(CALENDAR_DAYS)}
    for (at,) in db.execute(
        select(LearnerEvent.created_at).where(
            LearnerEvent.pack_id == pack.id, LearnerEvent.profile_id == profile_id,
            learner.owner(LearnerEvent.user_id, user_id), LearnerEvent.created_at >= since,
            LearnerEvent.kind.not_in(("interest", "badge")),
        )
    ):
        d = _local_date(at)
        if d in counts:
            counts[d] += 1
    for (at,) in db.execute(
        select(Message.created_at)
        .join(ChatSession, ChatSession.id == Message.session_id)
        .where(
            ChatSession.pack_id == pack.id, ChatSession.profile_id == profile_id,
            learner.owner(ChatSession.user_id, user_id), Message.role == "user",
            Message.content.not_in(HIDDEN_MARKERS), Message.created_at >= since,
        )
    ):
        d = _local_date(at)
        if d in counts:
            counts[d] += 1
    return [{"date": d.isoformat(), "count": n} for d, n in counts.items()]
