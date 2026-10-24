"""班级、作业与完成情况（方案 §8.1）。

完成情况不存表，现算（与 learner/lesson.lesson_state 同一思路）：
- 学生 u 的该节上课会话 = lesson.find_lesson_session(u, pack, profile, topic)；没有 → 没开始。
- 各步骤最早完成时刻 = lesson.step_done_at(session, require_code_pass=)（按步骤 kind；作业的演示步骤只认 demo_done 事件）。
- 完成 = required_steps 全部完成（+ require_code_pass 已体现在 codelab 的判定里 + min_mastery：该节掌握度
  曾经达到门槛，取第一条 mastery_after ≥ 门槛的事件时刻）；completed_at = 这些时刻的最大值。
  布置作业之前就做完的步骤同样算数（completed_at 可能早于 opens_at）。
- 状态：done（完成且不晚于截止 / 无截止）> late（完成但晚于截止）> overdue（已过截止未完成）
  > in_progress（有上课会话且有任何消息或步骤记录）> not_started。
- 时间一律 naive UTC；接口输出 ISO + "Z"（lesson.iso）。CSV 按本机本地时间显示。

班级视图只含学生（role == student），老师自己的学习记录不进统计。
"""

from __future__ import annotations

import csv
import io
from datetime import datetime, timezone

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..db.models import ASSIGNMENT_KINDS, Assignment, ChatSession, Class, LearnerEvent, Mastery, User
from ..learner import lesson as lessons
from ..learner import service as learner
from ..learner.service import MASTERED
from ..packs.loader import Pack

STATUSES = ("not_started", "in_progress", "done", "late", "overdue")
STATUS_LABEL = {"not_started": "未开始", "in_progress": "进行中", "done": "已完成", "late": "迟交", "overdue": "已逾期"}
KIND_LABEL = {"preview": "预习", "homework": "作业"}
# 不指定 required_steps 时的默认值（再与该节的步骤取交集）
DEFAULT_STEPS = {"preview": ["preview", "demo"], "homework": ["quiz", "code", "summary"]}
CLASS_NAME_MAX = 50
TITLE_MAX = 200


class AssignmentError(Exception):
    """带 HTTP 状态码的业务错误（路由层转 HTTPException）。"""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


# ---------------------------------------------------------------- 工具
def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def to_naive_utc(dt: datetime | None) -> datetime | None:
    """带时区 → UTC 去时区；不带时区的按 UTC 理解。"""
    if dt is None:
        return None
    return dt.astimezone(timezone.utc).replace(tzinfo=None) if dt.tzinfo else dt


_n = lessons._naive
iso = lessons.iso


def _max(*dts: datetime | None) -> datetime | None:
    xs = [_n(d) for d in dts if d is not None]
    return max(xs) if xs else None


def student_ref(u: User) -> dict:
    return {"id": u.id, "display_name": u.display_name, "username": u.username}


def shown_name(u: User) -> str:
    return u.display_name or u.username


def _profile_id(pack: Pack) -> str:
    return pack.profile().id


# ---------------------------------------------------------------- 班级
def teacher_classes(db: Session, teacher_id: str) -> list[Class]:
    return list(db.scalars(select(Class).where(Class.teacher_id == teacher_id).order_by(Class.created_at, Class.id)))


def class_for_teacher(db: Session, teacher: User, class_id: str) -> Class:
    """老师自己的班级；不存在或不是他的 → 404。"""
    c = db.get(Class, class_id)
    if c is None or c.teacher_id != teacher.id:
        raise AssignmentError(404, "班级不存在")
    return c


def create_class(db: Session, pack: Pack, teacher: User, name: str) -> Class:
    name = (name or "").strip()
    if not name or len(name) > CLASS_NAME_MAX:
        raise AssignmentError(422, f"班级名要 1～{CLASS_NAME_MAX} 个字")
    c = Class(name=name, teacher_id=teacher.id, pack_id=pack.id)
    db.add(c)
    db.commit()
    return c


def class_students(db: Session, class_ids: list[str]) -> list[User]:
    """这些班级里的学生（role == student），按姓名 / 用户名排序。"""
    if not class_ids:
        return []
    rows = db.scalars(select(User).where(User.class_id.in_(class_ids), User.role == "student"))
    return sorted(rows, key=lambda u: (shown_name(u), u.username_lower or u.username.lower()))


def _last_active(db: Session, pack: Pack, user_ids: list[str]) -> dict[str, datetime | None]:
    """每个学生最近一次活动：学习事件与会话更新时间里较晚的。"""
    out: dict[str, datetime | None] = {uid: None for uid in user_ids}
    if not user_ids:
        return out
    for uid, t in db.execute(
        select(LearnerEvent.user_id, func.max(LearnerEvent.created_at))
        .where(LearnerEvent.user_id.in_(user_ids), LearnerEvent.pack_id == pack.id)
        .group_by(LearnerEvent.user_id)
    ):
        out[uid] = _max(out.get(uid), t)
    for uid, t in db.execute(
        select(ChatSession.user_id, func.max(ChatSession.updated_at))
        .where(ChatSession.user_id.in_(user_ids), ChatSession.pack_id == pack.id)
        .group_by(ChatSession.user_id)
    ):
        out[uid] = _max(out.get(uid), t)
    return out


def _mastery_rows(db: Session, pack: Pack, user_ids: list[str]) -> dict[str, dict[str, float]]:
    """user_id → {topic_id: score}（当前 profile）。"""
    out: dict[str, dict[str, float]] = {uid: {} for uid in user_ids}
    if not user_ids:
        return out
    rows = db.scalars(
        select(Mastery)
        .where(Mastery.user_id.in_(user_ids), Mastery.pack_id == pack.id, Mastery.profile_id == _profile_id(pack))
        .order_by(Mastery.id)
    )
    for m in rows:
        out.setdefault(m.user_id, {}).setdefault(m.topic_id, float(m.score or 0.0))
    return out


def class_out(db: Session, c: Class) -> dict:
    """{id, name, pack_id, created_at, student_count}"""
    n = db.scalar(select(func.count()).select_from(User).where(User.class_id == c.id, User.role == "student")) or 0
    return {"id": c.id, "name": c.name, "pack_id": c.pack_id, "created_at": iso(c.created_at), "student_count": int(n)}


def students_out(db: Session, pack: Pack, c: Class) -> list[dict]:
    """班级学生列表：[{id, username, display_name, created_at, mastered, last_active_at}]（mastered = 已掌握节数）。"""
    students = class_students(db, [c.id])
    ids = [u.id for u in students]
    last = _last_active(db, pack, ids)
    mm = _mastery_rows(db, pack, ids)
    known = set(pack.topic_numbers())
    return [
        {
            **student_ref(u),
            "created_at": iso(u.created_at),
            "mastered": sum(1 for tid, s in mm.get(u.id, {}).items() if tid in known and s >= MASTERED),
            "last_active_at": iso(last.get(u.id)),
        }
        for u in students
    ]


def student_in_teacher_class(db: Session, teacher: User, user_id: str) -> User:
    """老师名下班级里的学生；否则 404（不暴露"存在但无权"）。"""
    u = db.get(User, user_id)
    if u is None or not u.class_id or u.class_id not in {c.id for c in teacher_classes(db, teacher.id)}:
        raise AssignmentError(404, "学生不存在")
    return u


# ---------------------------------------------------------------- 作业：建 / 改 / 查
def resolve_steps(pack: Pack, topic_id: str, kind: str, requested: list[str] | None) -> list[str]:
    """要求步骤：不传取 kind 的默认值；与该节的步骤取交集（保持课程包里的顺序）。
    出现 profile 里根本没有的步骤 id → 422；交集为空 → 422。"""
    all_ids = [s.id for s in pack.profile().lesson_steps]
    want = list(requested) if requested is not None else list(DEFAULT_STEPS[kind])
    unknown = [s for s in want if s not in all_ids]
    if unknown:
        raise AssignmentError(422, f"未知的步骤：{'、'.join(unknown)}（可选 {'、'.join(all_ids)}）")
    out = [s.id for s in pack.steps_for(topic_id) if s.id in set(want)]
    if not out:
        ref = pack.topic_ref(_profile_id(pack), topic_id) or {}
        raise AssignmentError(422, f"{ref.get('number', '')} {ref.get('title', topic_id)} 没有所选的步骤".strip())
    return out


def syllabus_with_steps(pack: Pack) -> dict:
    """布置作业页用的章节树：{steps: [{id, label, kind}]（profile 全部步骤）, default_steps: {preview, homework},
    chapters: [{id, number, title, topics: [{id, number, title, optional, steps: [{id, label, kind}]}]}]}。"""
    pid = _profile_id(pack)
    chapters = []
    for ch in pack.chapters:
        topics = []
        for t in ch.topics:
            ref = pack.topic_ref(pid, t.id)
            if ref is None:
                continue
            topics.append({
                "id": t.id,
                "number": ref["number"],
                "title": ref["title"],
                "optional": bool(ref.get("optional")),
                "steps": [{"id": s.id, "label": s.label, "kind": s.kind} for s in pack.steps_for(t.id)],
            })
        if topics:
            chapters.append({"id": ch.id, "number": pack.chapter_number(ch), "title": ch.title, "topics": topics})
    return {
        "steps": [{"id": s.id, "label": s.label, "kind": s.kind} for s in pack.profile().lesson_steps],
        "default_steps": {k: list(v) for k, v in DEFAULT_STEPS.items()},
        "chapters": chapters,
    }


def default_title(pack: Pack, kind: str, topic_id: str) -> str:
    ref = pack.topic_ref(_profile_id(pack), topic_id) or {"number": "", "title": topic_id}
    return f"{KIND_LABEL.get(kind, '作业')}：{ref['number']} {ref['title']}".strip()[:TITLE_MAX]


def _check_times(opens_at: datetime | None, due_at: datetime | None) -> None:
    if opens_at and due_at and due_at <= opens_at:
        raise AssignmentError(422, "截止时间要晚于开放时间")


def create_assignments(
    db: Session,
    pack: Pack,
    teacher: User,
    *,
    kind: str,
    topic_ids: list[str],
    class_id: str | None = None,
    title: str | None = None,
    required_steps: list[str] | None = None,
    require_code_pass: bool = False,
    min_mastery: float | None = None,
    note: str = "",
    opens_at: datetime | None = None,
    due_at: datetime | None = None,
) -> list[Assignment]:
    """每个知识点建一份；全部校验通过才一起提交。"""
    if kind not in ASSIGNMENT_KINDS:
        raise AssignmentError(422, f"kind 只能是 {'/'.join(ASSIGNMENT_KINDS)}")
    if class_id:
        class_for_teacher(db, teacher, class_id)
    topic_ids = list(dict.fromkeys(t.strip() for t in topic_ids if t and t.strip()))
    if not topic_ids:
        raise AssignmentError(422, "至少选一个知识点")
    for tid in topic_ids:
        if not pack.has_topic(None, tid):
            raise AssignmentError(400, f"课程包里没有知识点 {tid}")
    opens_at, due_at = to_naive_utc(opens_at), to_naive_utc(due_at)
    _check_times(opens_at, due_at)
    custom = (title or "").strip()[:TITLE_MAX] if len(topic_ids) == 1 else ""
    out = []
    for tid in topic_ids:
        a = Assignment(
            pack_id=pack.id,
            teacher_id=teacher.id,
            class_id=class_id or None,
            kind=kind,
            title=custom or default_title(pack, kind, tid),
            topic_id=tid,
            required_steps=resolve_steps(pack, tid, kind, required_steps),
            require_code_pass=bool(require_code_pass),
            min_mastery=min_mastery,
            note=note or "",
            opens_at=opens_at,
            due_at=due_at,
            archived=False,
        )
        out.append(a)
    db.add_all(out)
    db.commit()
    return out


def assignment_for_teacher(db: Session, teacher: User, assignment_id: str) -> Assignment:
    a = db.get(Assignment, assignment_id)
    if a is None or a.teacher_id != teacher.id:
        raise AssignmentError(404, "作业不存在")
    return a


def update_assignment(db: Session, pack: Pack, teacher: User, a: Assignment, fields: dict) -> Assignment:
    """fields 只含请求体里出现的字段（AssignmentPatch.model_fields_set）。"""
    if "class_id" in fields:
        if fields["class_id"]:
            class_for_teacher(db, teacher, fields["class_id"])
        a.class_id = fields["class_id"] or None
    if "kind" in fields and fields["kind"]:
        a.kind = fields["kind"]
    if "title" in fields:
        t = (fields["title"] or "").strip()[:TITLE_MAX]
        a.title = t or default_title(pack, a.kind, a.topic_id)
    if "required_steps" in fields:
        a.required_steps = resolve_steps(pack, a.topic_id, a.kind, fields["required_steps"])
    if "require_code_pass" in fields and fields["require_code_pass"] is not None:
        a.require_code_pass = bool(fields["require_code_pass"])
    if "min_mastery" in fields:
        a.min_mastery = fields["min_mastery"]
    if "note" in fields:
        a.note = fields["note"] or ""
    if "opens_at" in fields:
        a.opens_at = to_naive_utc(fields["opens_at"])
    if "due_at" in fields:
        a.due_at = to_naive_utc(fields["due_at"])
    if "archived" in fields and fields["archived"] is not None:
        a.archived = bool(fields["archived"])
    _check_times(_n(a.opens_at), _n(a.due_at))
    db.commit()
    return a


def archive(db: Session, a: Assignment) -> Assignment:
    a.archived = True
    db.commit()
    return a


def teacher_assignments(
    db: Session, pack: Pack, teacher: User, class_id: str | None = None, include_archived: bool = False
) -> list[Assignment]:
    """老师自己布的（当前课程包）；class_id 非空时取发给该班的 + 发给全部班级的。新建的在前。"""
    stmt = select(Assignment).where(Assignment.teacher_id == teacher.id, Assignment.pack_id == pack.id)
    if class_id:
        stmt = stmt.where(or_(Assignment.class_id == class_id, Assignment.class_id.is_(None)))
    if not include_archived:
        stmt = stmt.where(Assignment.archived.is_(False))
    return list(db.scalars(stmt.order_by(Assignment.created_at.desc(), Assignment.id.desc())))


def _steps_def(pack: Pack, a: Assignment) -> list:
    """作业要求的步骤（LessonStep），按课程包顺序；课程包改过、已不在该节里的步骤忽略。"""
    want = set(a.required_steps or [])
    return [s for s in pack.steps_for(a.topic_id) if s.id in want]


def assignment_out(db: Session, pack: Pack, a: Assignment) -> dict:
    """老师端：{id, kind, title, topic: TopicRef | null, class: {id, name} | null, required_steps: [{id, label, kind}],
    require_code_pass, min_mastery, note, opens_at, due_at, archived, created_at, updated_at}"""
    c = db.get(Class, a.class_id) if a.class_id else None
    return {
        "id": a.id,
        "kind": a.kind,
        "title": a.title,
        "topic": pack.topic_ref(_profile_id(pack), a.topic_id),
        "class": {"id": c.id, "name": c.name} if c else None,
        "required_steps": [{"id": s.id, "label": s.label, "kind": s.kind} for s in _steps_def(pack, a)],
        "require_code_pass": bool(a.require_code_pass),
        "min_mastery": a.min_mastery,
        "note": a.note or "",
        "opens_at": iso(a.opens_at),
        "due_at": iso(a.due_at),
        "archived": bool(a.archived),
        "created_at": iso(a.created_at),
        "updated_at": iso(a.updated_at),
    }


def target_students(db: Session, a: Assignment) -> list[User]:
    """作业面向的学生：发给某班 = 该班学生；class_id 为空 = 布置老师名下所有班级的学生。"""
    if a.class_id:
        return class_students(db, [a.class_id])
    return class_students(db, [c.id for c in teacher_classes(db, a.teacher_id)])


# ---------------------------------------------------------------- 完成情况
def _mastery_reached_at(db: Session, pack: Pack, a: Assignment, u: User, current: float, updated_at) -> datetime | None:
    """该节掌握度第一次达到 min_mastery 的时刻（事件 payload.mastery_after）；事件里找不到但当前已达到 → 掌握度更新时间。"""
    threshold = float(a.min_mastery or 0.0)
    rows = db.scalars(
        select(LearnerEvent)
        .where(LearnerEvent.user_id == u.id, LearnerEvent.pack_id == pack.id, LearnerEvent.topic_id == a.topic_id)
        .order_by(LearnerEvent.created_at, LearnerEvent.id)
    )
    for e in rows:
        after = (e.payload or {}).get("mastery_after")
        if isinstance(after, (int, float)) and after >= threshold - 1e-9:
            return _n(e.created_at)
    return _n(updated_at) if current >= threshold - 1e-9 else None


def student_row(db: Session, pack: Pack, a: Assignment, u: User, now: datetime | None = None) -> dict:
    """一个学生在一份作业上的完成情况：
    {student, status, steps: {step_id: bool}, step_done_at: {step_id: iso | null}, mastery, quiz: {correct, total} | null,
     code: {passed, total} | null, completed_at, last_active_at, session_id}"""
    now = _n(now) or utcnow()
    pid = _profile_id(pack)
    steps_def = _steps_def(pack, a)
    session = lessons.find_lesson_session(db, pack.id, pid, a.topic_id, u.id)
    done_at = lessons.step_done_at(db, pack, session, require_code_pass=bool(a.require_code_pass)) if session else {}
    step_times = {s.id: done_at.get(s.kind) for s in steps_def}

    m = learner.topic_mastery(db, pack.id, pid, a.topic_id, user_id=u.id)
    score = float(m.score or 0.0) if m else 0.0
    conds_ok = bool(steps_def) and all(t is not None for t in step_times.values())
    times = list(step_times.values())
    if a.min_mastery is not None:
        reached = _mastery_reached_at(db, pack, a, u, score, m.updated_at if m else None) if m else None
        conds_ok = conds_ok and reached is not None
        times.append(reached)
    completed_at = _max(*times) if conds_ok else None

    due = _n(a.due_at)
    if completed_at is not None:
        status = "late" if due is not None and completed_at > due else "done"
    elif due is not None and now > due:
        status = "overdue"
    elif session is not None and (any(v is not None for v in done_at.values()) or lessons._visible(session)):
        status = "in_progress"
    else:
        status = "not_started"

    quiz = code = None
    last_event = None
    if session is not None:
        quizzes = learner.session_events(db, session.id, ("quiz_result",), topic_id=a.topic_id)
        if quizzes:
            p = quizzes[-1].payload or {}
            quiz = {"correct": p.get("correct"), "total": p.get("total")}
        best = lessons._best_code(db, session)
        if best.get("code_total"):
            code = {"passed": best["code_passed"], "total": best["code_total"]}
    last_event = db.scalar(
        select(func.max(LearnerEvent.created_at)).where(
            LearnerEvent.user_id == u.id, LearnerEvent.pack_id == pack.id, LearnerEvent.topic_id == a.topic_id
        )
    )
    return {
        "student": student_ref(u),
        "status": status,
        "steps": {sid: t is not None for sid, t in step_times.items()},
        "step_done_at": {sid: iso(t) for sid, t in step_times.items()},
        "mastery": round(score, 4),
        "quiz": quiz,
        "code": code,
        "completed_at": iso(completed_at),
        "last_active_at": iso(_max(session.updated_at if session else None, last_event)),
        "session_id": session.id if session else None,
    }


def summarize(rows: list[dict]) -> dict:
    """{total, done, late, in_progress, not_started, overdue}"""
    out = {"total": len(rows), **{s: 0 for s in ("done", "late", "in_progress", "not_started", "overdue")}}
    for r in rows:
        out[r["status"]] += 1
    return out


def progress(db: Session, pack: Pack, a: Assignment, now: datetime | None = None) -> dict:
    """{assignment, summary: {total, done, late, in_progress, not_started, overdue}, rows: [student_row …]}"""
    rows = [student_row(db, pack, a, u, now) for u in target_students(db, a)]
    return {"assignment": assignment_out(db, pack, a), "summary": summarize(rows), "rows": rows}


def _local(dt_iso: str | None) -> str:
    if not dt_iso:
        return ""
    dt = datetime.fromisoformat(dt_iso.rstrip("Z")).replace(tzinfo=timezone.utc).astimezone()
    return dt.strftime("%Y-%m-%d %H:%M")


def progress_csv(db: Session, pack: Pack, a: Assignment, now: datetime | None = None) -> str:
    """完成情况表 CSV（带 UTF-8 BOM，Excel 直接打开中文不乱码；时间按本机本地时间）。"""
    data = progress(db, pack, a, now)
    steps = data["assignment"]["required_steps"]
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(["姓名", "用户名", "状态", *[s["label"] for s in steps], "掌握度", "练习（答对/总数）",
                "编程（通过/用例）", "完成时间", "最近活动"])
    for r in data["rows"]:
        st = r["student"]
        quiz, code = r["quiz"], r["code"]
        w.writerow([
            st["display_name"] or st["username"],
            st["username"],
            STATUS_LABEL.get(r["status"], r["status"]),
            *["✓" if r["steps"].get(s["id"]) else "" for s in steps],
            f"{round(r['mastery'] * 100)}%",
            f"{quiz['correct']}/{quiz['total']}" if quiz else "",
            f"{code['passed']}/{code['total']}" if code else "",
            _local(r["completed_at"]),
            _local(r["last_active_at"]),
        ])
    return "﻿" + buf.getvalue()


# ---------------------------------------------------------------- 学生端
def _visible_assignments(db: Session, pack: Pack, u: User, now: datetime) -> list[Assignment]:
    """学生能看到的：本班的（发给本班 + 本班老师发给全部班级的）、未归档、已开放、当前课程包。"""
    if not u.class_id:
        return []
    c = db.get(Class, u.class_id)
    if c is None:
        return []
    stmt = select(Assignment).where(
        Assignment.pack_id == pack.id,
        Assignment.archived.is_(False),
        or_(Assignment.class_id == c.id, (Assignment.class_id.is_(None)) & (Assignment.teacher_id == c.teacher_id)),
        or_(Assignment.opens_at.is_(None), Assignment.opens_at <= now),
    )
    return list(db.scalars(stmt))


def student_assignments(
    db: Session, pack: Pack, u: User, *, topic_id: str | None = None, unfinished_only: bool = False,
    now: datetime | None = None,
) -> list[dict]:
    """学生端作业列表：[{id, kind, title, topic: TopicRef, required_steps: [{id, label, kind, done}], require_code_pass,
    min_mastery, note, opens_at, due_at, status, completed_at, mastery, session_id}]。
    排序：没完成的在前，按截止时间升序（没截止的排后），完成的排最后。"""
    now = _n(now) or utcnow()
    pid = _profile_id(pack)
    out = []
    for a in _visible_assignments(db, pack, u, now):
        if topic_id and a.topic_id != topic_id:
            continue
        ref = pack.topic_ref(pid, a.topic_id)
        if ref is None:
            continue
        row = student_row(db, pack, a, u, now)
        if unfinished_only and row["status"] in ("done", "late"):
            continue
        out.append({
            "id": a.id,
            "kind": a.kind,
            "title": a.title,
            "topic": ref,
            "required_steps": [
                {"id": s.id, "label": s.label, "kind": s.kind, "done": bool(row["steps"].get(s.id))}
                for s in _steps_def(pack, a)
            ],
            "require_code_pass": bool(a.require_code_pass),
            "min_mastery": a.min_mastery,
            "note": a.note or "",
            "opens_at": iso(a.opens_at),
            "due_at": iso(a.due_at),
            "status": row["status"],
            "completed_at": row["completed_at"],
            "mastery": row["mastery"],
            "session_id": row["session_id"],
            "_sort": (row["status"] in ("done", "late"), _n(a.due_at) is None, _n(a.due_at) or datetime.max,
                      _n(a.created_at) or datetime.min),
        })
    out.sort(key=lambda x: x["_sort"])
    for x in out:
        x.pop("_sort")
    return out


# ---------------------------------------------------------------- 班级掌握度
def _chapter_matches(pack: Pack, ch, chapter: str) -> bool:
    key = chapter.strip().lower()
    return ch.id.lower() == key or str(pack.chapter_number(ch)) == key.removeprefix("ch")


def class_mastery(db: Session, pack: Pack, class_id: str, chapter: str | None = None) -> dict:
    """学生 × 知识点掌握度：{class, topics: [TopicRef], students: [{student, mastery: {topic_id: 0~1 | null},
    mastered, last_active_at}], topic_avg: {topic_id: 平均 | null}}。
    null = 没学过（没有掌握度记录）；topic_avg 只平均学过的人。chapter = 章 id（ch5）或章号（5）；对不上 → 404。"""
    pid = _profile_id(pack)
    chapters = pack.chapters
    if chapter:
        chapters = [ch for ch in pack.chapters if _chapter_matches(pack, ch, chapter)]
        if not chapters:
            raise AssignmentError(404, f"没有这一章：{chapter}")
    topics = [pack.topic_ref(pid, t.id) for ch in chapters for t in ch.topics]
    tids = [t["id"] for t in topics]
    c = db.get(Class, class_id)
    students = class_students(db, [class_id])
    ids = [u.id for u in students]
    mm = _mastery_rows(db, pack, ids)
    last = _last_active(db, pack, ids)
    rows = []
    for u in students:
        scores = mm.get(u.id, {})
        rows.append({
            "student": student_ref(u),
            "mastery": {tid: (round(scores[tid], 4) if tid in scores else None) for tid in tids},
            "mastered": sum(1 for tid in tids if scores.get(tid, 0.0) >= MASTERED),
            "last_active_at": iso(last.get(u.id)),
        })
    avg = {}
    for tid in tids:
        vals = [r["mastery"][tid] for r in rows if r["mastery"][tid] is not None]
        avg[tid] = round(sum(vals) / len(vals), 4) if vals else None
    return {
        "class": {"id": c.id, "name": c.name} if c else None,
        "topics": topics,
        "students": rows,
        "topic_avg": avg,
    }
