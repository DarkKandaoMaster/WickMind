"""学习画像：记录学习事件，按知识点更新掌握度（0～1）。

掌握度更新是简单的指数平滑：score ← score + α·(观测 − score)。
  quiz_result        观测 = 答对率，α = 0.5
  code_result        观测 = 用例通过率 passed / total，α = 0.5（POST /api/code/submit 记）
  code_check_passed  观测 = 1，α = 0.4
  solution_viewed    观测 = 0.3，α = 0.2（看了答案说明还没掌握）
  animation_finished 观测 = 0.5，α = 0.15，且只升不降（看完动画只算"接触过"，
                     不能把掌握度抬太高；已经 ≥ 0.5 的不因为看动画被拉低）
  play_done          小游戏通关（游戏版"玩一玩"，payload {stars, mistakes, time_ms, artifact_id}）：
                     观测 = 0.4 + 0.1 × 星级（1★ 0.5 / 2★ 0.6 / 3★ 0.7），α = 0.2，且只升不降（玩游戏是体验，小幅加分）
其余事件（含 animation_started、lesson_summary、interest、badge、story_done、notes_done）只记录不更新。
  notes_done         游戏版场景课看完讲义卡片（POST /api/lesson/activity 记，payload {activity_id, lesson_id, textbook_id, cards}）：
                     只记录；上课会话里它让"讲一讲"步骤算完成（learner/lesson.step_done），场景课里让 notes 活动算完成。
  quiz_result 带 payload.retry = true（错题重做，只含重做的题）：只记事件、不改掌握度。
  interest           兴趣偏好 {topic_id?, modality?, source: ask|request}（编排器记）：只记录。
  badge              得到徽章 {badge_id, title}（learner/achievements 在每次 record_event 后检查、幂等写入）。

record_event 返回的事件对象上挂一个临时属性 new_badges（这次新得的徽章列表，可能为空），接口据此提示"得到新徽章"。
  demo_done          看完算法演示（algoviz 播到最后一步）：只记录、不改掌握度（演示只算"接触过"）；
                     上课会话里它让"算法演示"步骤算完成（learner/lesson.step_done）。
  animation_finished 与 demo_done 在"演示步骤完成"上等同（预制动画 prebuilt/ 播完只发 animation_finished）。

会更新掌握度的事件，payload 里会补上 mastery_before / mastery_after（小结卡与"最近的学习"用）。
上课会话里本节的闯关练习权重更高（α 由调用方传入，见 learner/lesson.event_alpha）。

学习记录的读写都走本模块的函数（record_event / all_mastery / mastery_map / topic_mastery / recent_events / reset / summary），
全部必须带 user_id（阶段三强制登录，没有匿名数据；owner() 拿到空 user_id 直接报错，防止误查到老库的匿名行）。
session_events 按会话取，会话本身已按用户隔离。
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..db.models import LearnerEvent, Mastery
from ..packs.loader import Pack

log = logging.getLogger("wickmind.learner")

MASTERED = 0.6   # 掌握度达到这个值视为"已掌握"（只用于建议与显示，不锁后续知识点）
WEAK = 0.5       # 练过但低于这个值视为"薄弱"

_RULES: dict[str, tuple[float | None, float]] = {
    "quiz_result": (None, 0.5),  # 观测取 payload 的答对率
    "code_check_passed": (1.0, 0.4),
    "solution_viewed": (0.3, 0.2),
    "animation_finished": (0.5, 0.15),
    "code_result": (None, 0.5),  # C 编程题提交：观测取 payload 的 passed / total（编译不过不记事件）
    "play_done": (None, 0.2),    # 小游戏通关：观测按星级（_play_observation）
}
# 这些事件只在会提高掌握度时才更新（观测值低于当前分数就不动）
_ONLY_RAISE = {"animation_finished", "play_done"}
# 这些事件之后不用检查徽章（不会让任何徽章条件变化）
_NO_BADGE_CHECK = {"badge", "interest", "artifact_opened", "animation_started", "hint_used", "code_run"}
# 不进"给模型看的最近学习活动"的事件
_NOT_ACTIVITY = {"badge", "interest"}


def owner(column, user_id: str):
    """按账号过滤。user_id 必须非空（SQLAlchemy 里 column == None 会变成 IS NULL，查到老库的匿名数据）。"""
    if not user_id:
        raise ValueError("学习记录必须属于一个账号（user_id 不能为空）")
    return column == user_id


def _observation(kind: str, payload: dict, alpha: float | None = None) -> tuple[float, float] | None:
    rule = _RULES.get(kind)
    if rule is None:
        return None
    obs, default_alpha = rule
    if kind == "play_done":
        try:
            stars = int(payload.get("stars") or 0)
        except (TypeError, ValueError):
            stars = 0
        if not 1 <= stars <= 3:
            return None
        return 0.4 + 0.1 * stars, (alpha if alpha is not None else default_alpha)
    if obs is None:
        total = payload.get("total") or 0
        correct = (payload.get("passed") if kind == "code_result" else payload.get("correct")) or 0
        if not total:
            return None
        obs = max(0.0, min(1.0, correct / total))
    return obs, (alpha if alpha is not None else default_alpha)


def record_event(
    db: Session,
    *,
    pack_id: str,
    profile_id: str,
    kind: str,
    topic_id: str | None,
    payload: dict | None,
    session_id: str | None = None,
    alpha: float | None = None,
    user_id: str,
) -> tuple[LearnerEvent, Mastery | None]:
    """记一条学习事件并按规则更新掌握度。alpha 不为 None 时覆盖该事件的默认平滑系数。

    掌握度是"先查后插"：两个并发的首个事件会有一个撞唯一索引（IntegrityError），
    这时回滚、重查（另一个请求已经插好了那一行）再更新一次。读取一律按 id 取最早那行（topic_mastery / mastery_map / all_mastery）。
    """
    owner(Mastery.user_id, user_id)  # 空 user_id 直接报错
    try:
        ev, mastery = _record_event_once(db, pack_id, profile_id, kind, topic_id, payload, session_id, alpha, user_id)
    except IntegrityError:
        db.rollback()
        ev, mastery = _record_event_once(db, pack_id, profile_id, kind, topic_id, payload, session_id, alpha, user_id)
    new_badges: list[dict] = []
    if kind not in _NO_BADGE_CHECK:
        from . import achievements  # 延迟导入：achievements 也 import 本模块

        try:
            new_badges = achievements.check_badges(db, pack_id, profile_id, user_id=user_id)
        except Exception:  # noqa: BLE001 —— 徽章算错不能挡住学习记录
            db.rollback()
            log.warning("检查徽章失败", exc_info=True)
    ev.new_badges = new_badges
    return ev, mastery


def _record_event_once(
    db: Session,
    pack_id: str,
    profile_id: str,
    kind: str,
    topic_id: str | None,
    payload: dict | None,
    session_id: str | None,
    alpha: float | None,
    user_id: str,
) -> tuple[LearnerEvent, Mastery | None]:
    payload = dict(payload) if payload else None
    mastery = None
    retry = kind == "quiz_result" and bool((payload or {}).get("retry"))
    obs = None if retry else _observation(kind, payload or {}, alpha)
    if topic_id and obs is not None:
        value, alpha = obs
        mastery = topic_mastery(db, pack_id, profile_id, topic_id, user_id=user_id)
        if mastery is None:
            mastery = Mastery(
                user_id=user_id, pack_id=pack_id, profile_id=profile_id, topic_id=topic_id, score=0.0, attempts=0
            )
            db.add(mastery)
        if kind in _ONLY_RAISE and value <= mastery.score:
            pass  # 不降低；也不算一次练习
        else:
            before = mastery.score or 0.0
            mastery.score = round(before + alpha * (value - before), 4)
            mastery.attempts = (mastery.attempts or 0) + 1
            payload = {**(payload or {}), "mastery_before": round(before, 4), "mastery_after": mastery.score}
    ev = LearnerEvent(
        user_id=user_id,
        session_id=session_id,
        pack_id=pack_id,
        profile_id=profile_id,
        kind=kind,
        topic_id=topic_id,
        payload=payload,
    )
    db.add(ev)
    db.commit()
    return ev, mastery


def all_mastery(db: Session, pack_id: str, profile_id: str | None = None, *, user_id: str) -> list[Mastery]:
    """profile_id 为 None 时返回课程包下所有 profile 的记录（最近更新的在前；数据结构版只有一个 profile）。

    同一 (profile, topic) 万一有重复行时只保留 id 最小的那行，与 topic_mastery 取的是同一行。
    """
    stmt = select(Mastery).where(Mastery.pack_id == pack_id, owner(Mastery.user_id, user_id))
    if profile_id:
        stmt = stmt.where(Mastery.profile_id == profile_id)
    rows = list(db.scalars(stmt.order_by(Mastery.updated_at.desc(), Mastery.id.desc())))
    first_id: dict[tuple[str, str], int] = {}
    for m in rows:
        key = (m.profile_id, m.topic_id)
        first_id[key] = min(first_id.get(key, m.id), m.id)
    return [m for m in rows if first_id[(m.profile_id, m.topic_id)] == m.id]


def mastery_map(db: Session, pack_id: str, profile_id: str, *, user_id: str) -> dict[str, Mastery]:
    """topic_id → Mastery（某 profile；重复行按 id 取第一行，见 all_mastery）。"""
    return {m.topic_id: m for m in all_mastery(db, pack_id, profile_id, user_id=user_id)}


def topic_mastery(
    db: Session, pack_id: str, profile_id: str, topic_id: str, *, user_id: str
) -> Mastery | None:
    return db.scalar(
        select(Mastery)
        .where(
            Mastery.pack_id == pack_id,
            Mastery.profile_id == profile_id,
            Mastery.topic_id == topic_id,
            owner(Mastery.user_id, user_id),
        )
        .order_by(Mastery.id)
        .limit(1)
    )


def session_events(
    db: Session, session_id: str, kinds: tuple[str, ...] | None = None, *, topic_id: str | None = None
) -> list[LearnerEvent]:
    """某个会话里的学习事件，按时间正序。topic_id 非空时只取该知识点的事件（上课会话的本节进度用）。"""
    stmt = select(LearnerEvent).where(LearnerEvent.session_id == session_id)
    if kinds:
        stmt = stmt.where(LearnerEvent.kind.in_(kinds))
    if topic_id:
        stmt = stmt.where(LearnerEvent.topic_id == topic_id)
    return list(db.scalars(stmt.order_by(LearnerEvent.created_at, LearnerEvent.id)))


def reset(db: Session, pack_id: str, profile_id: str | None = None, *, user_id: str) -> int:
    """删除当前账号的掌握度与学习事件（可只删某个 profile 的），返回删除的行数。"""
    n = 0
    for model in (Mastery, LearnerEvent):
        stmt = select(model).where(model.pack_id == pack_id, owner(model.user_id, user_id))
        if profile_id:
            stmt = stmt.where(model.profile_id == profile_id)
        for row in db.scalars(stmt):
            db.delete(row)
            n += 1
    db.commit()
    return n


def recent_events(
    db: Session, pack_id: str, profile_id: str | None = None, limit: int = 20, *, user_id: str
) -> list[LearnerEvent]:
    stmt = select(LearnerEvent).where(LearnerEvent.pack_id == pack_id, owner(LearnerEvent.user_id, user_id))
    if profile_id:
        stmt = stmt.where(LearnerEvent.profile_id == profile_id)
    return list(db.scalars(stmt.order_by(LearnerEvent.created_at.desc()).limit(limit)))


_KIND_LABEL = {
    "quiz_result": "做了练习",
    "code_result": "提交了编程题",
    "code_check_passed": "编程练习通过",
    "code_check_failed": "编程练习未通过",
    "code_run": "运行了代码",
    "hint_used": "看了提示",
    "solution_viewed": "看了参考答案",
    "demo_done": "看完了算法演示",
    "animation_started": "开始看演示",
    "animation_finished": "看完了演示",
    "lesson_summary": "上完一节课并做了小结",
    "story_done": "看完了绘本",
}


def _ago(t: datetime) -> str:
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    mins = max(0, int((now - t.replace(tzinfo=None)).total_seconds() // 60))
    if mins < 1:
        return "刚刚"
    if mins < 60:
        return f"{mins} 分钟前"
    if mins < 60 * 24:
        return f"{mins // 60} 小时前"
    return f"{mins // (60 * 24)} 天前"


def next_topics(pack: Pack, profile_id: str, scores: dict[str, float]) -> list[str]:
    """建议往下学的知识点（最多 3 个）：必修、自身未掌握、前置都已掌握。只是建议，不锁任何一节。

    优先"顺着刚学会的往下走"（有前置且前置已掌握的），其次按知识点树顺序；选学节不进推荐。
    """
    cands: list[tuple[int, int, str]] = []
    for idx, (_ch, t) in enumerate(pack.topics_for(profile_id)):
        if t.optional or scores.get(t.id, 0.0) >= MASTERED:
            continue
        prereqs = pack.prerequisites_for(profile_id, t)
        if all(scores.get(p, 0.0) >= MASTERED for p in prereqs):
            cands.append((0 if prereqs else 1, idx, t.id))
    cands.sort()
    return [tid for _, _, tid in cands[:3]]


def summary(db: Session, pack: Pack, profile_id: str, *, user_id: str) -> str:
    """给模型看的学习记录摘要；没有任何记录时返回空串。"""
    masteries = all_mastery(db, pack.id, profile_id, user_id=user_id)
    events = [e for e in recent_events(db, pack.id, profile_id, limit=12, user_id=user_id) if e.kind not in _NOT_ACTIVITY][:6]
    if not masteries and not events:
        return ""
    scores = {m.topic_id: m.score for m in masteries}
    lines: list[str] = []
    if masteries:
        lines.append("知识点掌握度（0～100，60 以上算掌握）：")
        for m in masteries:
            t = pack.topic(m.topic_id)
            if t is None:
                continue
            tag = "已掌握" if m.score >= MASTERED else ("薄弱" if m.score < WEAK else "接近掌握")
            lines.append(f"- {t.title}：{round(m.score * 100)}（练过 {m.attempts} 次，{tag}）")
    if events:
        lines.append("最近的学习活动：")
        for e in events:
            t = pack.topic(e.topic_id) if e.topic_id else None
            where = f"《{t.title}》" if t else ""
            detail = ""
            if e.kind == "quiz_result" and e.payload and e.payload.get("retry"):
                detail = f"（错题重做），答对 {e.payload.get('correct', '?')}/{e.payload.get('total', '?')}"
            elif e.kind == "quiz_result" and e.payload:
                detail = f"，答对 {e.payload.get('correct', '?')}/{e.payload.get('total', '?')}"
            elif e.kind == "code_result" and e.payload:
                detail = f"，通过 {e.payload.get('passed', '?')}/{e.payload.get('total', '?')} 个测试用例"
            lines.append(f"- {_ago(e.created_at)}{where}{_KIND_LABEL.get(e.kind, e.kind)}{detail}")
    weak = [pack.topic(m.topic_id).title for m in masteries if m.score < WEAK and pack.topic(m.topic_id)]
    if weak:
        lines.append("需要巩固：" + "、".join(weak))
    nxt = [pack.topic(tid).title for tid in next_topics(pack, profile_id, scores)]
    if nxt:
        lines.append("按知识点树可以往下学的：" + "、".join(nxt))
    return "\n".join(lines)
