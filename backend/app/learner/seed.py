"""演示账号的学习记录（比赛版，2026-11-06）。

seed_demo_history(db, user, pack_id, profile_id) 给一个还没有学习记录的账号种一份**确定性**的学习记录，
让演示账号一登录，首页 / 进度 / 报告 / 知识图谱就有东西可看：

- 取该 profile 可见的前 6 个非选学知识点（课程包 syllabus 的顺序），各给一段固定的练习成绩：
  第 1 节已掌握（3 次练习）、第 2 节接近掌握、第 3 节学习中、第 4 节偏弱、第 5 节只练过一次、第 6 节只看过演示；
- 每节先一条 demo_done（看完演示），再若干条 quiz_result（payload 带 correct / total / stars / streak_max / time_ms，
  以及按 learner.service 同样的平滑规则算出的 mastery_before / mastery_after），第 1 节最后有一条 lesson_summary；
- 2 条 badge 事件（first-quiz / perfect-quiz，payload {badge_id, title}，标题取 learner.achievements 的规则表）；
- 前 5 节各建一个上课会话（chat_sessions.topic_id），事件挂在对应会话上；
- 事件时间分散在最近 10 天（含今天），按顺序递增，不会晚于现在；
- 游戏版"闯关"记录与兴趣事件：见 learner.seed_game（账号教材里有专属场景的前几课种成 3★ / 3★ / 2★ / 1★ / 进行中）。

掌握度直接写 mastery 表（与事件里的 mastery_after 一致），不经 record_event（它会把时间记成"现在"）。
课程包加载不了 / profile 不存在时什么也不做，返回 0。
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db.models import ChatSession, LearnerEvent, Mastery, User
from ..packs.loader import Pack, get_pack
from .achievements import BADGES

log = logging.getLogger("wickmind")

# 每节的练习成绩 (答对, 总数)，按知识点顺序依次套用；None = 只看演示不做练习
_QUIZ_PLAN: tuple[tuple[tuple[int, int], ...] | None, ...] = (
    ((4, 5), (5, 5), (5, 5)),
    ((3, 5), (4, 5), (5, 5)),
    ((3, 5), (4, 5)),
    ((2, 5), (3, 5)),
    ((2, 5),),
    None,
)
_ALPHA = 0.5          # 与 learner.service._RULES["quiz_result"] 一致
_SESSION_TOPICS = 5   # 前几节建上课会话
_DAYS = 10            # 事件分散在最近几天
# 演示用的两枚徽章：id 与标题都取 learner.achievements 的规则表，不在这里另写
_BADGE_TITLES = {b["id"]: b["title"] for b in BADGES}
_BADGES = tuple({"badge_id": bid, "title": _BADGE_TITLES[bid]} for bid in ("first-quiz", "perfect-quiz"))


def _resolve_pack(pack_id: str) -> Pack | None:
    try:
        return get_pack(pack_id)
    except Exception as e:  # noqa: BLE001
        log.info("演示学习记录：课程包 %s 加载不了，跳过（%s: %s）", pack_id, type(e).__name__, e)
        return None


def _stars(correct: int, total: int) -> int:
    if total and correct >= total:
        return 3
    return 2 if total and correct / total >= 0.6 else 1


def _timeline(n: int, now: datetime) -> list[datetime]:
    """n 个递增时刻，均匀落在最近 _DAYS 天（UTC 11～13 点 = 北京时间晚上 7～9 点），都早于 now。"""
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    out: list[datetime] = []
    for k in range(n):
        back = (_DAYS - 1) - (k * (_DAYS - 1) // max(1, n - 1))
        t = today - timedelta(days=back) + timedelta(hours=11, minutes=(k % 6) * 17)
        if out and t <= out[-1]:
            t = out[-1] + timedelta(minutes=3)
        out.append(t)
    # 末尾几条可能落在"今天还没到的时刻"：整体往前挪，保证最后一条早于 now
    over = out[-1] - (now - timedelta(minutes=5)) if out else timedelta(0)
    if over > timedelta(0):
        out = [t - over for t in out]
    return out


def seed_demo_history(db: Session, user: User, pack_id: str, profile_id: str) -> int:
    """给 user 在 (pack_id, profile_id) 下种一份确定性的学习记录，返回写入的事件数。

    账号已经有任何学习事件时不动（返回 0）；课程包 / profile 不可用时返回 0。
    """
    if db.scalar(select(LearnerEvent.id).where(LearnerEvent.user_id == user.id).limit(1)) is not None:
        return 0
    pack = _resolve_pack(pack_id)
    if pack is None:
        return 0
    try:
        pack.profile(profile_id)
        topics = [t for _, t in pack.topics_for(profile_id) if not t.optional][: len(_QUIZ_PLAN)]
    except Exception as e:  # noqa: BLE001
        log.info("演示学习记录：%s 没有 profile %s，跳过（%s）", pack_id, profile_id, e)
        return 0
    if not topics:
        return 0

    # 1. 先排出事件序列（不带时间），再统一配时间
    plan: list[dict] = []
    first_quiz_done = first_perfect_done = False
    for i, topic in enumerate(topics):
        quizzes = _QUIZ_PLAN[i]
        plan.append({"kind": "demo_done", "topic": topic.id, "payload": {"source": "seed"}})
        score = 0.0
        for j, (correct, total) in enumerate(quizzes or ()):
            before = score
            score = round(before + _ALPHA * (correct / total - before), 4)
            plan.append({
                "kind": "quiz_result", "topic": topic.id,
                "payload": {
                    "correct": correct, "total": total, "score": correct * 10, "stars": _stars(correct, total),
                    "streak_max": correct if correct == total else max(1, correct - 1),
                    "time_ms": 60000 + 15000 * total - 4000 * correct + 3000 * j,
                    "mastery_before": round(before, 4), "mastery_after": score, "source": "seed",
                },
            })
            if not first_quiz_done:
                first_quiz_done = True
                plan.append({"kind": "badge", "topic": None, "payload": dict(_BADGES[0])})
            if correct == total and not first_perfect_done:
                first_perfect_done = True
                plan.append({"kind": "badge", "topic": None, "payload": dict(_BADGES[1])})
        if quizzes and i == 0:
            plan.append({"kind": "lesson_summary", "topic": topic.id, "payload": {"quizzes": len(quizzes), "source": "seed"}})

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    times = _timeline(len(plan), now)

    # 2. 上课会话（前几节）
    sessions: dict[str, ChatSession] = {}
    for topic in topics[:_SESSION_TOPICS]:
        t0 = next(t for t, ev in zip(times, plan) if ev["topic"] == topic.id)
        t1 = max(t for t, ev in zip(times, plan) if ev["topic"] == topic.id)
        s = ChatSession(
            user_id=user.id, pack_id=pack.id, profile_id=profile_id, topic_id=topic.id, title=topic.title,
            created_at=t0, updated_at=t1,
        )
        db.add(s)
        sessions[topic.id] = s
    db.flush()

    # 3. 事件 + 掌握度
    final: dict[str, tuple[float, int, datetime]] = {}
    for t, ev in zip(times, plan):
        payload = dict(ev["payload"])
        sess = sessions.get(ev["topic"]) if ev["topic"] else None
        db.add(LearnerEvent(
            user_id=user.id, session_id=sess.id if sess else None, pack_id=pack.id, profile_id=profile_id,
            kind=ev["kind"], topic_id=ev["topic"], payload=payload, created_at=t,
        ))
        if ev["kind"] == "quiz_result":
            _, attempts, _ = final.get(ev["topic"], (0.0, 0, t))
            final[ev["topic"]] = (payload["mastery_after"], attempts + 1, t)
    from .seed_game import seed_game

    backup = dict(final)
    try:
        with db.begin_nested():
            n_game = seed_game(db, user, pack, profile_id, dict(sessions), final, now, _timeline)
    except Exception as e:  # noqa: BLE001 —— 闯关记录种不了不影响基础记录（回滚到保存点）
        log.warning("演示闯关记录没种上：%s: %s", type(e).__name__, e)
        final.clear()
        final.update(backup)
        n_game = 0
    for topic_id, (score, attempts, t) in final.items():
        db.add(Mastery(
            user_id=user.id, pack_id=pack.id, profile_id=profile_id, topic_id=topic_id,
            score=score, attempts=attempts, updated_at=t,
        ))
    db.commit()
    return len(plan) + n_game
