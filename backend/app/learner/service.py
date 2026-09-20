"""学习画像：记录学习事件，按知识点更新掌握度（0～1）。

掌握度更新是简单的指数平滑：score ← score + α·(观测 − score)。
  quiz_result        观测 = 答对率，α = 0.5
  code_check_passed  观测 = 1，α = 0.4
  solution_viewed    观测 = 0.3，α = 0.2（看了答案说明还没掌握）
其余事件只记录不更新。
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db.models import LearnerEvent, Mastery

_RULES: dict[str, tuple[float | None, float]] = {
    "quiz_result": (None, 0.5),  # 观测取 payload 的答对率
    "code_check_passed": (1.0, 0.4),
    "solution_viewed": (0.3, 0.2),
}


def _observation(kind: str, payload: dict) -> tuple[float, float] | None:
    rule = _RULES.get(kind)
    if rule is None:
        return None
    obs, alpha = rule
    if obs is None:
        total = payload.get("total") or 0
        correct = payload.get("correct") or 0
        if not total:
            return None
        obs = max(0.0, min(1.0, correct / total))
    return obs, alpha


def record_event(
    db: Session,
    *,
    pack_id: str,
    profile_id: str,
    kind: str,
    topic_id: str | None,
    payload: dict | None,
    session_id: str | None = None,
) -> tuple[LearnerEvent, Mastery | None]:
    ev = LearnerEvent(
        session_id=session_id,
        pack_id=pack_id,
        profile_id=profile_id,
        kind=kind,
        topic_id=topic_id,
        payload=payload,
    )
    db.add(ev)
    mastery = None
    obs = _observation(kind, payload or {})
    if topic_id and obs is not None:
        value, alpha = obs
        mastery = db.scalar(select(Mastery).where(Mastery.pack_id == pack_id, Mastery.topic_id == topic_id))
        if mastery is None:
            mastery = Mastery(pack_id=pack_id, topic_id=topic_id, score=0.0, attempts=0)
            db.add(mastery)
        mastery.score = round(mastery.score + alpha * (value - mastery.score), 4)
        mastery.attempts += 1
    db.commit()
    return ev, mastery


def all_mastery(db: Session, pack_id: str) -> list[Mastery]:
    return list(db.scalars(select(Mastery).where(Mastery.pack_id == pack_id).order_by(Mastery.updated_at.desc())))


def recent_events(db: Session, pack_id: str, limit: int = 20) -> list[LearnerEvent]:
    stmt = select(LearnerEvent).where(LearnerEvent.pack_id == pack_id).order_by(LearnerEvent.created_at.desc()).limit(limit)
    return list(db.scalars(stmt))
