"""演示账号的"闯关"记录（游戏版，2026-11-28）。由 learner.seed.seed_demo_history 在种完基础记录后调用。

按"当前课程包里有什么"动态取（不写死课 id）：账号教材里**有专属场景**（scenes/<教材>/lessons/<课>.yaml）的课，
按教材顺序取前 len(GRADES) 课，依次种成 GRADES 的梯度：3★ / 3★ / 2★ / 1★ 过关 / 进行中（做了两个 core 活动）。
没有专属场景的教材什么也不种。

写法与真实流程同形状（learner.scene 据此推算进度，/api/learner/textbook 的星星、/api/learner/stickers 的贴纸都由它算出，三者一致）：
  notes      notes_done 事件，payload {activity_id, lesson_id, textbook_id, unit_id, cards}
  animation  上课会话里一条 assistant 消息，artifacts = [真实的预制动画 / 算法演示产物]（meta 带 activity_id / lesson_id / textbook_id / unit_id / auto）
  story      同上，预生成绘本产物
  play       play_done 事件，payload 带课 id + stars / mistakes / time_ms
  quiz       quiz_result 事件，payload 带课 id + correct / total / stars / mastery_before / mastery_after
  code       code_result 事件，payload 带课 id + passed / total
做不出产物的活动（例如演示没有预制内容）所在的课跳过，换下一课。事件挂在该课第一个知识点的上课会话上
（与前端进课时按 (账号, 学段, 知识点) 取的会话是同一个），掌握度按 learner.service 同样的平滑规则累加到 mastery 里。

另种几条兴趣事件（interest）：两三个知识点（source ask）+ 两三种学习方式（source request）。
"""

from __future__ import annotations

import logging
import math
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from ..db.models import ChatSession, LearnerEvent, Message, User
from ..packs.loader import Pack, Scene, SceneActivity, Textbook

log = logging.getLogger("wickmind")

# 每课的目标：星级 1～3 = 过关并拿这么多星；0 = 进行中（只做前两个 core 活动）
GRADES: tuple[int, ...] = (3, 3, 2, 1, 0)
PARTIAL_DONE = 2
_ALPHA_QUIZ = 0.5
_ALPHA_PLAY = 0.2
# 兴趣：知识点被问的次数（按本学段前几个知识点依次套）、学习方式被点名的次数
_INTEREST_TOPIC_COUNTS = (3, 2, 1)
_INTEREST_MODES = (("animation", 2), ("game", 1), ("storybook", 1))


def _textbook(pack: Pack, user: User, profile_id: str) -> Textbook | None:
    tb = pack.textbook(user.textbook_id) if user.textbook_id else None
    if tb is None or tb.profile != profile_id:
        tb = next(iter(pack.textbooks_for(profile_id)), None)
    return tb


def _artifact(pack: Pack, profile_id: str, act: SceneActivity) -> dict | None:
    """animation / story 活动的真实产物（与 agent.activity.open_activity 出的一样，只是同步构造）；做不出 None。"""
    from ..agent.activity import story_artifact

    profile = pack.profile(profile_id)
    art = None
    try:
        if act.kind == "story":
            art = story_artifact(pack, profile, act.story or f"{act.topic}.{profile.id}", act.topic)
        elif act.kind == "animation":
            from ..agent.generators import algo_demo
            from ..agent.orchestrator import prebuilt_artifact

            if act.prebuilt:
                art = prebuilt_artifact(pack, {"prebuilt": act.prebuilt, "title": act.title or None}, act.topic)
            else:
                demos = pack.demos_for(act.topic, profile.id)
                k = act.demo or 0
                if 0 <= k < len(demos):
                    d = demos[k]
                    if d.prebuilt:
                        art = prebuilt_artifact(pack, {"prebuilt": d.prebuilt, "title": d.title}, act.topic)
                    elif d.algo:
                        cfg = algo_demo.build_config(d.algo, dict(d.params or {}), title=d.title, topic_id=act.topic)
                        if not pack.strict:
                            cfg["code_label"] = algo_demo.CODE_LABEL_GENERIC
                        art = algo_demo.make_artifact(cfg, profile)
                        art.meta.setdefault("modality", "animation")
    except Exception as e:  # noqa: BLE001
        log.info("演示闯关记录：活动 %s 的产物做不出（%s: %s）", act.id, type(e).__name__, e)
        return None
    return art.to_dict() if art is not None else None


def _plan_lesson(pack: Pack, profile_id: str, tb: Textbook, unit_id: str, lesson_id: str, sc: Scene, grade: int) -> list[dict] | None:
    """一课要写的东西（按活动顺序）；有 core 活动做不出来时 None（跳过这一课）。"""
    core = [a for a in sc.activities if a.core]
    if not core:
        return None
    todo = core if grade > 0 else core[: min(PARTIAL_DONE, max(0, len(core) - 1))]
    stamp = {"textbook_id": tb.id, "lesson_id": lesson_id, "unit_id": unit_id}
    out: list[dict] = []
    for i, a in enumerate(todo):
        st = {**stamp, "activity_id": a.id}
        stars = grade if grade > 0 else 3
        if a.kind == "notes":
            out.append({"type": "event", "kind": "notes_done", "topic": a.topic, "payload": {**st, "cards": len(a.cards), "source": "seed"}})
        elif a.kind in ("animation", "story"):
            art = _artifact(pack, profile_id, a)
            if art is None:
                return None
            art["meta"].update(st)
            art["meta"]["auto"] = True
            art["meta"].setdefault("topic_id", a.topic)
            out.append({"type": "artifact", "topic": a.topic, "artifact": art})
        elif a.kind == "play":
            out.append({"type": "event", "kind": "play_done", "topic": a.topic,
                        "payload": {**st, "stars": stars, "mistakes": 3 - stars, "time_ms": 50000 + 9000 * i, "source": "seed"}})
        elif a.kind == "quiz":
            total = a.count or 3
            correct = total if stars == 3 else math.ceil(0.6 * total) if stars == 2 else max(0, math.ceil(0.6 * total) - 1)
            out.append({"type": "event", "kind": "quiz_result", "topic": a.topic,
                        "payload": {**st, "correct": correct, "total": total, "stars": stars,
                                    "streak_max": max(1, correct), "time_ms": 40000 + 12000 * total, "source": "seed"}})
        elif a.kind == "code":
            out.append({"type": "event", "kind": "code_result", "topic": a.topic,
                        "payload": {**st, "passed": 5, "total": 5, "lang": "py", "source": "seed"}})
        else:  # material 不能是 core（加载器保证）
            return None
    return out


def seed_game(
    db: Session,
    user: User,
    pack: Pack,
    profile_id: str,
    sessions: dict[str, ChatSession],
    mastery: dict[str, tuple[float, int, datetime]],
    now: datetime,
    timeline,
) -> int:
    """种闯关与兴趣记录；sessions（知识点 → 上课会话）与 mastery（知识点 → (分数, 次数, 时间)）就地更新。返回写入的事件 + 产物数。"""
    tb = _textbook(pack, user, profile_id)
    plan: list[dict] = []
    lesson_sessions: dict[str, tuple[str, str]] = {}   # 课 id → (会话知识点, 课)
    if tb is not None:
        picked = 0
        for unit, ls in tb.iter_lessons():
            if picked >= len(GRADES):
                break
            if not pack.has_scene(tb.id, ls.id):
                continue
            sc = pack.scene(tb.id, ls.id, profile_id)
            topics = [t for t in ls.topics if pack.has_topic(profile_id, t)]
            if sc is None or not topics:
                continue
            items = _plan_lesson(pack, profile_id, tb, unit.id, ls.id, sc, GRADES[picked])
            if items is None:
                continue
            for it in items:
                it["lesson"] = ls
                it["session_topic"] = topics[0]
            plan += items
            lesson_sessions[ls.id] = (topics[0], ls.id)
            picked += 1

    # 兴趣
    visible = [t for _, t in pack.topics_for(profile_id) if not t.optional]
    for t, n in zip(visible, _INTEREST_TOPIC_COUNTS):
        plan += [{"type": "event", "kind": "interest", "topic": t.id, "payload": {"topic_id": t.id, "source": "ask"}}] * n
    modalities = set(pack.profile(profile_id).modalities)
    for m, n in _INTEREST_MODES:
        if m in modalities:
            plan += [{"type": "event", "kind": "interest", "topic": None, "payload": {"modality": m, "source": "request"}}] * n
    if not plan:
        return 0

    # 时间：同样分散在最近几天，比基础记录晚 50 分钟一档，都早于现在
    times = [t + timedelta(minutes=50) for t in timeline(len(plan), now - timedelta(minutes=60))]
    seqs: dict[str, int] = {}
    for t, it in zip(times, plan):
        sess = None
        if "session_topic" in it:
            tid = it["session_topic"]
            sess = sessions.get(tid)
            if sess is None:
                ls = it["lesson"]
                sess = ChatSession(
                    user_id=user.id, pack_id=pack.id, profile_id=profile_id, topic_id=tid,
                    title=pack.topic(tid).title if pack.topic(tid) else ls.title,
                    textbook_id=tb.id, lesson_id=ls.id, created_at=t, updated_at=t,
                )
                db.add(sess)
                db.flush()
                sessions[tid] = sess
            elif not sess.textbook_id:
                sess.textbook_id, sess.lesson_id = tb.id, it["lesson"].id
            sess.updated_at = max(sess.updated_at or t, t)
        if it["type"] == "artifact":
            seq = seqs.get(sess.id, 0)
            seqs[sess.id] = seq + 1
            db.add(Message(session_id=sess.id, seq=seq, role="assistant", content="", artifacts=[it["artifact"]], created_at=t))
            continue
        payload = dict(it["payload"])
        topic = it["topic"]
        if topic and it["kind"] in ("quiz_result", "play_done", "code_result"):
            before, attempts, _ = mastery.get(topic, (0.0, 0, t))
            if it["kind"] == "quiz_result":
                obs, alpha = payload["correct"] / payload["total"], _ALPHA_QUIZ
            elif it["kind"] == "code_result":
                obs, alpha = payload["passed"] / payload["total"], _ALPHA_QUIZ
            else:
                obs, alpha = 0.4 + 0.1 * payload["stars"], _ALPHA_PLAY
            after = round(before + alpha * (obs - before), 4)
            if it["kind"] == "play_done":
                after = max(before, after)
            if it["kind"] == "quiz_result":
                payload["mastery_before"], payload["mastery_after"] = round(before, 4), after
            mastery[topic] = (after, attempts + 1, t)
        db.add(LearnerEvent(
            user_id=user.id, session_id=sess.id if sess else None, pack_id=pack.id, profile_id=profile_id,
            kind=it["kind"], topic_id=topic if it["kind"] != "interest" or payload.get("topic_id") else None,
            payload=payload, created_at=t,
        ))
    return len(plan)
