"""成就：连续学习天数、星星、练习次数与徽章（比赛版施工说明 §5 `GET /api/learner/achievements`）。

全部按 (账号, 课程包, profile) 统计，纯规则，不调模型。日期按**本机本地日期**算（库里是 naive UTC）。

徽章规则表（id · 名称 · 条件）：
  first-quiz    第一次练习      做完至少 1 次练习（quiz_result，错题重做不算）
  perfect-quiz  一次全对        有一次练习全部答对（correct == total > 0，错题重做不算）
  streak-3      连续学习 3 天   连续学习天数 ≥ 3
  streak-7      连续学习 7 天   连续学习天数 ≥ 7
  five-mastered 掌握 5 个知识点 掌握度 ≥ 60% 的知识点 ≥ 5 个
  explorer      学习方式探索家  用过 3 种学习方式（演示 / 练习 / 小游戏 / 编程 / 绘本，按学习事件判断）
  story-lover   故事迷          看完一本绘本（story_done 事件）
  coder         小程序员        有一次编程题全部用例通过（code_result passed == total > 0）

- 连续学习天数（streak_days）：有学习事件（interest / badge 不算）的本地日期，从今天往前连续数；今天还没学时从昨天数起
  （昨天也没学 = 0）。
- 徽章事件：learner_events.kind = badge，payload {badge_id, title}。check_badges() 在每次 record_event 之后调用，
  已经有同 badge_id 的徽章事件就不再写（幂等）；演示账号的种子记录（learner.seed）也写这种事件。
- recent_badge：最近 24 小时内得到的徽章里最新的一枚（前端弹"获得新徽章"）；没有为 None。
- 每枚徽章带 progress {current, target}（current 封顶到 target；已得到的 = target）：连续 3 / 7 天、掌握 5 个知识点、
  用过 3 种学习方式这类有计数的才有，"有没有"型（第一次练习、一次全对、故事迷、小程序员）与规则表以外的徽章为 null。
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db.models import LearnerEvent, Mastery
from .service import MASTERED, owner

BADGES: tuple[dict, ...] = (
    {"id": "first-quiz", "title": "第一次练习", "desc": "做完第一次练习"},
    {"id": "perfect-quiz", "title": "一次全对", "desc": "有一次练习全部答对"},
    {"id": "streak-3", "title": "连续学习 3 天", "desc": "连续 3 天都在学习"},
    {"id": "streak-7", "title": "连续学习 7 天", "desc": "连续 7 天都在学习"},
    {"id": "five-mastered", "title": "掌握 5 个知识点", "desc": "5 个知识点的掌握度达到 60%"},
    {"id": "explorer", "title": "学习方式探索家", "desc": "用过 3 种学习方式（演示、练习、小游戏、编程、绘本）"},
    {"id": "story-lover", "title": "故事迷", "desc": "看完一本绘本"},
    {"id": "coder", "title": "小程序员", "desc": "编程题全部测试用例通过"},
)
_BY_ID = {b["id"]: b for b in BADGES}
RECENT_HOURS = 24

# 学习事件 → 学习方式（explorer 徽章用）
_EVENT_MODALITY = {
    "quiz_result": "game",
    "demo_done": "animation",
    "animation_started": "animation",
    "animation_finished": "animation",
    "code_result": "codelab",
    "code_run": "codelab",
    "code_check_passed": "codelab",
    "code_check_failed": "codelab",
    "story_done": "storybook",
    "play_done": "play",  # 游戏版场景课的"玩一玩"小游戏（高中没有绘本、也多没有编程题，不算它就很难集齐 3 种）
}
_NOT_STUDY = {"interest", "badge"}


def _naive(dt: datetime) -> datetime:
    return dt.astimezone(timezone.utc).replace(tzinfo=None) if dt.tzinfo else dt


def _local_date(dt: datetime) -> date:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone().date()


def _iso(dt: datetime | None) -> str | None:
    return _naive(dt).isoformat() + "Z" if dt else None


def _events(db: Session, pack_id: str, profile_id: str, user_id: str) -> list[LearnerEvent]:
    return list(db.scalars(
        select(LearnerEvent)
        .where(LearnerEvent.pack_id == pack_id, LearnerEvent.profile_id == profile_id, owner(LearnerEvent.user_id, user_id))
        .order_by(LearnerEvent.created_at, LearnerEvent.id)
    ))


def streak_days(days: set[date], today: date) -> int:
    """从今天（今天没学就从昨天）往前数连续有学习的天数。"""
    d = today if today in days else today - timedelta(days=1)
    n = 0
    while d in days:
        n += 1
        d -= timedelta(days=1)
    return n


def _stats(db: Session, pack_id: str, profile_id: str, user_id: str, now: datetime | None = None) -> dict:
    events = _events(db, pack_id, profile_id, user_id)
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    study = [e for e in events if e.kind not in _NOT_STUDY]
    quizzes = [e for e in study if e.kind == "quiz_result"]
    firsts = [e for e in quizzes if not (e.payload or {}).get("retry")]
    mastered = db.scalars(
        select(Mastery.topic_id).where(
            Mastery.pack_id == pack_id, Mastery.profile_id == profile_id, owner(Mastery.user_id, user_id),
            Mastery.score >= MASTERED,
        )
    )

    def full(p: dict, a: str, b: str) -> bool:
        try:
            return int(p.get(b) or 0) > 0 and int(p.get(a) or 0) >= int(p.get(b) or 0)
        except (TypeError, ValueError):
            return False

    return {
        "events": events,
        "streak_days": streak_days({_local_date(e.created_at) for e in study}, now.astimezone().date()),
        "stars_total": sum(int((e.payload or {}).get("stars") or 0) for e in quizzes),
        "quizzes_done": len(firsts),
        "perfect": any(full(e.payload or {}, "correct", "total") for e in firsts),
        "mastered": len(set(mastered)),
        "modalities": {_EVENT_MODALITY[e.kind] for e in study if e.kind in _EVENT_MODALITY},
        "story": any(e.kind == "story_done" for e in study),
        "coder": any(e.kind == "code_result" and full(e.payload or {}, "passed", "total") for e in study),
    }


def _met(st: dict) -> list[str]:
    rules = {
        "first-quiz": st["quizzes_done"] >= 1,
        "perfect-quiz": st["perfect"],
        "streak-3": st["streak_days"] >= 3,
        "streak-7": st["streak_days"] >= 7,
        "five-mastered": st["mastered"] >= 5,
        "explorer": len(st["modalities"]) >= 3,
        "story-lover": st["story"],
        "coder": st["coder"],
    }
    return [b["id"] for b in BADGES if rules.get(b["id"])]


def _earned(events: list[LearnerEvent]) -> dict[str, LearnerEvent]:
    """badge_id → 最早的那条徽章事件。"""
    out: dict[str, LearnerEvent] = {}
    for e in events:
        if e.kind == "badge":
            bid = (e.payload or {}).get("badge_id")
            if bid and bid not in out:
                out[bid] = e
    return out


def _progress(bid: str, st: dict | None, earned: bool) -> dict | None:
    """有计数的徽章的进度 {current, target}；没有计数的 / 不认识的 None。"""
    counts = {
        "streak-3": ("streak_days", 3),
        "streak-7": ("streak_days", 7),
        "five-mastered": ("mastered", 5),
        "explorer": ("modalities", 3),
    }
    if bid not in counts or st is None:
        return None
    key, target = counts[bid]
    v = st[key]
    cur = len(v) if isinstance(v, (set, list, tuple)) else int(v or 0)
    return {"current": target if earned else min(cur, target), "target": target}


def _badge_out(bid: str, ev: LearnerEvent | None, st: dict | None = None) -> dict:
    b = _BY_ID.get(bid) or {"id": bid, "title": (ev.payload or {}).get("title") if ev else bid, "desc": ""}
    return {"id": bid, "title": b["title"], "desc": b["desc"], "earned": ev is not None,
            "earned_at": _iso(ev.created_at) if ev else None, "progress": _progress(bid, st, ev is not None)}


def check_badges(db: Session, pack_id: str, profile_id: str, *, user_id: str) -> list[dict]:
    """按规则补发还没得过的徽章（写 badge 事件），返回这次新得的徽章 [{id, title, desc, earned, earned_at}]。"""
    st = _stats(db, pack_id, profile_id, user_id)
    have = _earned(st["events"])
    new: list[LearnerEvent] = []
    for bid in _met(st):
        if bid in have:
            continue
        ev = LearnerEvent(
            user_id=user_id, pack_id=pack_id, profile_id=profile_id, kind="badge", topic_id=None,
            payload={"badge_id": bid, "title": _BY_ID[bid]["title"]},
        )
        db.add(ev)
        new.append(ev)
    if not new:
        return []
    db.commit()
    return [_badge_out((e.payload or {})["badge_id"], e) for e in new]


def achievements(db: Session, pack_id: str, profile_id: str, *, user_id: str, now: datetime | None = None) -> dict:
    """{streak_days, stars_total, quizzes_done, badges[{id,title,desc,earned,earned_at,progress}], recent_badge?}。
    badges 列出规则表里的全部徽章（没得到的 earned=false、earned_at=null），已得到的排前面。"""
    st = _stats(db, pack_id, profile_id, user_id, now)
    have = _earned(st["events"])
    badges = [_badge_out(b["id"], have.get(b["id"]), st) for b in BADGES]
    # 规则表以外的徽章事件（老数据 / 种子）也列出来
    badges += [_badge_out(bid, ev) for bid, ev in have.items() if bid not in _BY_ID]
    badges.sort(key=lambda b: (not b["earned"], b["earned_at"] or ""))
    now_naive = _naive(now or datetime.now(timezone.utc))
    recent = [ev for ev in have.values() if now_naive - _naive(ev.created_at) <= timedelta(hours=RECENT_HOURS)]
    recent.sort(key=lambda e: _naive(e.created_at))
    return {
        "streak_days": st["streak_days"],
        "stars_total": st["stars_total"],
        "quizzes_done": st["quizzes_done"],
        "badges": badges,
        "recent_badge": _badge_out((recent[-1].payload or {})["badge_id"], recent[-1]) if recent else None,
    }
