"""游戏版场景课的本课进度与星星（施工-游戏 §5）。不存表，按上课会话里的产物与学习事件推算。

一课的活动 = Pack.scene(教材, 课, 学段) 解析后的 activities（专属场景或 _defaults 通用场景）。
POST /api/lesson/activity 出的产物 meta 带 activity_id / lesson_id / textbook_id；iframe 发来的事件 payload 带 artifact_id，
据此把事件归到 (教材, 课, 活动)。同一知识点的几课共用一个上课会话，靠产物 meta 里的课 id 互不串。

活动算"完成"：
  notes                    有 notes_done 事件（payload 直接带 textbook_id / lesson_id / activity_id）
  animation / story / material   出过产物（打开即算，与 lesson_state 里"演示 / 绘本步骤"的口径一致）
  play                     有 play_done 事件
  quiz                     有非重练（retry）的 quiz_result 事件
  code                     有全部用例都通过的 code_result 事件（passed == total > 0；部分通过不算，和前端打勾口径一致）
过关（passed）= core 活动全部完成。星星 0～3：没过关 0；过关后取 core 里有成绩的活动（quiz / play）各自最好星级里的最低一个，
没有成绩的活动按 3 星，最少 1 星。quiz 的星级取 payload.stars，没有就按正确率（≥90% 3、≥60% 2、否则 1，与 quiz.html 一致）。
"""

from __future__ import annotations

from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db.models import ChatSession, LearnerEvent, Message
from ..packs.loader import Pack, Scene, Textbook
from .service import owner

OPEN_DONE = frozenset({"animation", "story", "material"})     # 出过产物就算完成
RESULT_EVENT = {"notes": "notes_done", "play": "play_done", "quiz": "quiz_result", "code": "code_result"}
SCORED = frozenset({"quiz", "play"})                         # 有星级成绩的活动
PROGRESS_EVENTS = tuple(sorted(set(RESULT_EVENT.values())))


def _stars_of(kind: str, payload: dict) -> int | None:
    try:
        s = int(payload.get("stars") or 0)
    except (TypeError, ValueError):
        s = 0
    if 1 <= s <= 3:
        return s
    if kind == "quiz_result":
        total, correct = payload.get("total") or 0, payload.get("correct") or 0
        if total:
            r = correct / total
            return 3 if r >= 0.9 else 2 if r >= 0.6 else 1
    return None


def _all_passed(payload: dict) -> bool:
    try:
        passed, total = int(payload.get("passed") or 0), int(payload.get("total") or 0)
    except (TypeError, ValueError):
        return False
    return total > 0 and passed == total


class _LessonData:
    __slots__ = ("opened", "results", "last")

    def __init__(self) -> None:
        self.opened: set[str] = set()                       # 出过产物的活动 id
        self.results: dict[str, list[tuple[str, dict]]] = defaultdict(list)   # 活动 id → [(事件 kind, payload)]
        self.last = None                                    # 最近一条产物 / 事件的时间（贴纸 earned_at 用）

    def touch(self, at) -> None:
        if at is not None and (self.last is None or at > self.last):
            self.last = at


def collect(db: Session, pack: Pack, profile_id: str, user_id: str, textbook_id: str | None = None) -> dict[tuple[str, str], _LessonData]:
    """(教材, 课) → 该课的产物与事件（只看本账号本学段的上课会话）。"""
    sids = list(db.scalars(
        select(ChatSession.id).where(
            ChatSession.pack_id == pack.id, ChatSession.profile_id == profile_id,
            ChatSession.topic_id.is_not(None), owner(ChatSession.user_id, user_id),
        )
    ))
    out: dict[tuple[str, str], _LessonData] = defaultdict(_LessonData)
    if not sids:
        return out
    arts: dict[str, tuple[str, str, str]] = {}   # artifact id → (教材, 课, 活动)
    for row, at in db.execute(select(Message.artifacts, Message.created_at).where(Message.session_id.in_(sids), Message.artifacts.is_not(None))):
        for a in row or []:
            meta = (a or {}).get("meta") or {}
            tb, ls, act = meta.get("textbook_id"), meta.get("lesson_id"), meta.get("activity_id")
            if not (tb and ls and act) or (textbook_id and tb != textbook_id):
                continue
            arts[str(a.get("id"))] = (tb, ls, act)
            out[(tb, ls)].opened.add(act)
            out[(tb, ls)].touch(at)
    stmt = select(LearnerEvent.kind, LearnerEvent.payload, LearnerEvent.created_at).where(
        LearnerEvent.session_id.in_(sids), LearnerEvent.kind.in_(PROGRESS_EVENTS), owner(LearnerEvent.user_id, user_id),
    ).order_by(LearnerEvent.created_at, LearnerEvent.id)
    for kind, payload, at in db.execute(stmt):
        p = payload or {}
        if kind == "quiz_result" and p.get("retry"):
            continue
        hit = arts.get(str(p.get("artifact_id") or ""))
        if hit is None and p.get("textbook_id") and p.get("lesson_id") and p.get("activity_id"):
            hit = (str(p["textbook_id"]), str(p["lesson_id"]), str(p["activity_id"]))
        if hit is None or (textbook_id and hit[0] != textbook_id):
            continue
        out[(hit[0], hit[1])].results[hit[2]].append((kind, p))
        out[(hit[0], hit[1])].touch(at)
    return out


def progress_of(scene: Scene | None, data: _LessonData | None, textbook_id: str, lesson_id: str) -> dict:
    """一课的进度（SceneProgress，见施工-游戏 §5 实现备注）。"""
    data = data or _LessonData()
    acts = scene.activities if scene is not None else []
    done: list[str] = []
    best: dict[str, int] = {}
    for a in acts:
        if a.kind in OPEN_DONE:
            ok = a.id in data.opened
        else:
            want = RESULT_EVENT.get(a.kind)
            evs = [p for k, p in data.results.get(a.id, []) if k == want and (a.kind != "code" or _all_passed(p))]
            ok = bool(evs)
            if a.kind in SCORED:
                stars = [s for s in (_stars_of(want, p) for p in evs) if s is not None]
                if stars:
                    best[a.id] = max(stars)
        if ok:
            done.append(a.id)
    core = [a for a in acts if a.core]
    core_done = sum(1 for a in core if a.id in done)
    passed = bool(core) and core_done == len(core)
    stars = 0
    if passed:
        stars = max(1, min([best.get(a.id, 3) if a.kind in SCORED else 3 for a in core] or [3]))
    return {
        "textbook_id": textbook_id, "lesson_id": lesson_id, "done": done,
        "core_done": core_done, "core_total": len(core), "passed": passed, "stars": stars, "best": best,
    }


def lesson_progress(db: Session, pack: Pack, profile_id: str, textbook: Textbook, lesson_id: str, *, user_id: str) -> dict:
    data = collect(db, pack, profile_id, user_id, textbook.id)
    scene = pack.scene(textbook.id, lesson_id, profile_id)
    return progress_of(scene, data.get((textbook.id, lesson_id)), textbook.id, lesson_id)


def textbook_stars(db: Session, pack: Pack, profile_id: str, textbook: Textbook, *, user_id: str) -> dict[str, dict]:
    """课 id → SceneProgress（整本教材一次查完）。"""
    data = collect(db, pack, profile_id, user_id, textbook.id)
    out = {}
    for _u, ls in textbook.iter_lessons():
        out[ls.id] = progress_of(pack.scene(textbook.id, ls.id, profile_id), data.get((textbook.id, ls.id)), textbook.id, ls.id)
    return out


def attach_stars(result: dict, stars: dict[str, dict]) -> dict:
    """给 graph.textbook_progress 的结果加星星：每课 stars / passed / core_done / core_total，
    每单元 stars / stars_max（= 3 × 有活动的课数），totals.stars / stars_max。就地修改并返回。"""
    t_stars = t_max = 0
    for u in result.get("units") or []:
        u_stars = u_max = 0
        for ls in u.get("lessons") or []:
            p = stars.get(ls["id"]) or {}
            ls["stars"] = p.get("stars", 0)
            ls["passed"] = p.get("passed", False)
            ls["core_done"] = p.get("core_done", 0)
            ls["core_total"] = p.get("core_total", 0)
            u_stars += ls["stars"]
            if ls["core_total"]:
                u_max += 3
        u["stars"], u["stars_max"] = u_stars, u_max
        t_stars += u_stars
        t_max += u_max
    totals = result.setdefault("totals", {})
    totals["stars"], totals["stars_max"] = t_stars, t_max
    return result
