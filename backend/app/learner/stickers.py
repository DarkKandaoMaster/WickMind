"""游戏版贴纸册（GET /api/learner/stickers）。

贴纸定义来自场景课 yaml 的 sticker {id, title}：只列**有专属场景**（Pack.has_scene）且写了 sticker 的课，按教材顺序。
earned = 这一课已过关；过关与星星复用 learner.scene 的推算（与 /api/learner/textbook 的 passed / stars 同一份结果）。
earned_at = 过关的课里最近一条相关产物 / 事件的时间（ISO，带 Z）；没过关为 None。
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from ..packs.loader import Pack, Textbook
from . import scene as scene_progress


def _iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt.isoformat() + "Z"


def stickers(db: Session, pack: Pack, profile_id: str, textbook: Textbook, *, user_id: str) -> dict:
    """{textbook_id, earned, total, stickers[{id, title, lesson_id, lesson_number, lesson_title, unit_id, unit_number,
    unit_title, earned, earned_at, stars}]}。"""
    data = scene_progress.collect(db, pack, profile_id, user_id, textbook.id)
    out: list[dict] = []
    for unit, ls in textbook.iter_lessons():
        if not pack.has_scene(textbook.id, ls.id):
            continue
        sc = pack.scene(textbook.id, ls.id, profile_id)
        if sc is None or sc.sticker is None:
            continue
        d = data.get((textbook.id, ls.id))
        p = scene_progress.progress_of(sc, d, textbook.id, ls.id)
        out.append({
            "id": sc.sticker.id, "title": sc.sticker.title,
            "lesson_id": ls.id, "lesson_number": ls.number, "lesson_title": ls.title,
            "unit_id": unit.id, "unit_number": unit.number, "unit_title": unit.title,
            "earned": p["passed"], "earned_at": _iso(d.last) if p["passed"] and d is not None else None,
            "stars": p["stars"],
        })
    return {
        "textbook_id": textbook.id,
        "earned": sum(1 for s in out if s["earned"]),
        "total": len(out),
        "stickers": out,
    }
