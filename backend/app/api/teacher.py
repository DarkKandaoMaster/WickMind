"""老师端接口 /api/teacher/*（require_teacher：未登录 401，非老师 403）。方案 §8.2。

班级
- GET  /api/teacher/classes                              [{id, name, pack_id, created_at, student_count}]
- POST /api/teacher/classes {name}                       新班级
- GET  /api/teacher/classes/{id}/students                [{id, username, display_name, created_at, mastered, last_active_at}]
- GET  /api/teacher/classes/{id}/mastery?chapter=ch5     学生 × 知识点掌握度（service.class_mastery）
邀请码（阶段三，契约 §3；InviteOut 见 auth.invites.invite_out）
- POST /api/teacher/classes/{id}/invites {max_uses?=300, expires_in_days?=null, note?=""}   生成该班学生邀请码
- GET  /api/teacher/classes/{id}/invites                 该班的码（created_at 倒序，含已禁用 / 用完的）
- POST /api/teacher/invites/{code}/disable               禁用（只能禁用自己班级的码，否则 404）
作业
- GET  /api/teacher/assignments?class_id=&include_archived=   [assignment + summary]
- POST /api/teacher/assignments {class_id?, kind, topic_ids[], title?, required_steps?, require_code_pass?, min_mastery?, note?, opens_at?, due_at?}
       → {assignments: [assignment …]}（topic_ids 多个 = 每节一份）
- PATCH /api/teacher/assignments/{id}                    改字段（只改出现的字段）
- POST /api/teacher/assignments/{id}/archive             归档（学生不再看到）
- GET  /api/teacher/assignments/{id}/progress            {assignment, summary, rows}
- GET  /api/teacher/assignments/{id}/progress.csv        UTF-8 BOM CSV
- GET  /api/teacher/assignments/{id}/questions?comment=0|1   按题的全班答题情况（assignments.stats；schemas.QuestionStatsOut）；
       comment=1 时附小灯一句点评（模型，按统计指纹缓存；失败退规则句），默认 0 不调模型
章节树
- GET  /api/teacher/syllabus                             各节可选步骤 + 默认步骤（布置作业页用，service.syllabus_with_steps）
学生报告
- GET  /api/teacher/students/{uid}/report?days=7         learner.report.build_report（只允许本人班级的学生）

别的老师的班级 / 作业 / 学生 / 邀请码一律 404。
"""

from __future__ import annotations

from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..assignments import service as asg
from ..assignments import stats as asg_stats
from ..assignments.schemas import AssignmentCreate, AssignmentPatch, ClassCreate, QuestionStatsOut
from ..auth import invites
from ..auth.service import require_teacher
from ..db.base import get_db
from ..db.models import User
from ..learner import report as reports
from ..packs.loader import Pack, get_active_pack

router = APIRouter(prefix="/api/teacher")


def _pack() -> Pack:
    return get_active_pack()


def _call(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except asg.AssignmentError as e:
        raise HTTPException(e.status, e.message)


# ---------------------------------------------------------------- 班级
@router.get("/classes")
def list_classes(db: Session = Depends(get_db), teacher: User = Depends(require_teacher)):
    return [asg.class_out(db, c) for c in asg.teacher_classes(db, teacher.id)]


@router.post("/classes")
def create_class(
    body: ClassCreate, db: Session = Depends(get_db), pack: Pack = Depends(_pack), teacher: User = Depends(require_teacher)
):
    c = _call(asg.create_class, db, pack, teacher, body.name)
    return asg.class_out(db, c)


@router.get("/classes/{class_id}/students")
def list_students(
    class_id: str, db: Session = Depends(get_db), pack: Pack = Depends(_pack), teacher: User = Depends(require_teacher)
):
    c = _call(asg.class_for_teacher, db, teacher, class_id)
    return asg.students_out(db, pack, c)


@router.get("/classes/{class_id}/mastery")
def class_mastery(
    class_id: str,
    chapter: str | None = None,
    db: Session = Depends(get_db),
    pack: Pack = Depends(_pack),
    teacher: User = Depends(require_teacher),
):
    c = _call(asg.class_for_teacher, db, teacher, class_id)
    return _call(asg.class_mastery, db, pack, c.id, chapter)


# ---------------------------------------------------------------- 邀请码
class InviteCreate(BaseModel):
    max_uses: int = 300
    expires_in_days: int | None = None
    note: str = ""


def _invite_call(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except invites.InviteError as e:
        raise HTTPException(e.status, e.message)


@router.post("/classes/{class_id}/invites")
def create_invite(
    class_id: str, body: InviteCreate, db: Session = Depends(get_db), teacher: User = Depends(require_teacher)
):
    c = _call(asg.class_for_teacher, db, teacher, class_id)
    inv = _invite_call(
        invites.create_invite, db, "student", class_id=c.id, created_by=teacher.id,
        max_uses=body.max_uses, expires_in_days=body.expires_in_days, note=body.note,
    )
    return invites.invite_out(inv)


@router.get("/classes/{class_id}/invites")
def list_invites(class_id: str, db: Session = Depends(get_db), teacher: User = Depends(require_teacher)):
    c = _call(asg.class_for_teacher, db, teacher, class_id)
    return [invites.invite_out(i) for i in invites.list_invites(db, class_id=c.id)]


@router.post("/invites/{code}/disable")
def disable_invite(code: str, db: Session = Depends(get_db), teacher: User = Depends(require_teacher)):
    inv = invites.get_invite(db, code)
    mine = {c.id for c in asg.teacher_classes(db, teacher.id)}
    if inv is None or not inv.class_id or inv.class_id not in mine:
        raise HTTPException(404, "邀请码不存在")
    return invites.invite_out(invites.disable_invite(db, inv))


@router.get("/syllabus")
def syllabus(pack: Pack = Depends(_pack), teacher: User = Depends(require_teacher)):
    return asg.syllabus_with_steps(pack)


# ---------------------------------------------------------------- 作业
@router.get("/assignments")
def list_assignments(
    class_id: str | None = None,
    include_archived: bool = False,
    db: Session = Depends(get_db),
    pack: Pack = Depends(_pack),
    teacher: User = Depends(require_teacher),
):
    """每份带完成统计 summary（现算）。class_id 非空 = 发给该班的 + 发给全部班级的。"""
    if class_id:
        _call(asg.class_for_teacher, db, teacher, class_id)
    out = []
    for a in asg.teacher_assignments(db, pack, teacher, class_id, include_archived):
        p = asg.progress(db, pack, a)
        out.append({**p["assignment"], "summary": p["summary"]})
    return out


@router.post("/assignments")
def create_assignments(
    body: AssignmentCreate,
    db: Session = Depends(get_db),
    pack: Pack = Depends(_pack),
    teacher: User = Depends(require_teacher),
):
    items = _call(
        asg.create_assignments,
        db,
        pack,
        teacher,
        kind=body.kind,
        topic_ids=body.topic_ids,
        class_id=body.class_id,
        title=body.title,
        required_steps=body.required_steps,
        require_code_pass=body.require_code_pass,
        min_mastery=body.min_mastery,
        note=body.note,
        opens_at=body.opens_at,
        due_at=body.due_at,
    )
    return {"assignments": [asg.assignment_out(db, pack, a) for a in items]}


@router.get("/assignments/{assignment_id}")
def get_assignment(
    assignment_id: str, db: Session = Depends(get_db), pack: Pack = Depends(_pack), teacher: User = Depends(require_teacher)
):
    a = _call(asg.assignment_for_teacher, db, teacher, assignment_id)
    return asg.assignment_out(db, pack, a)


@router.patch("/assignments/{assignment_id}")
def patch_assignment(
    assignment_id: str,
    body: AssignmentPatch,
    db: Session = Depends(get_db),
    pack: Pack = Depends(_pack),
    teacher: User = Depends(require_teacher),
):
    a = _call(asg.assignment_for_teacher, db, teacher, assignment_id)
    fields = {k: getattr(body, k) for k in body.model_fields_set}
    a = _call(asg.update_assignment, db, pack, teacher, a, fields)
    return asg.assignment_out(db, pack, a)


@router.post("/assignments/{assignment_id}/archive")
def archive_assignment(
    assignment_id: str, db: Session = Depends(get_db), pack: Pack = Depends(_pack), teacher: User = Depends(require_teacher)
):
    a = _call(asg.assignment_for_teacher, db, teacher, assignment_id)
    return asg.assignment_out(db, pack, asg.archive(db, a))


@router.get("/assignments/{assignment_id}/progress")
def assignment_progress(
    assignment_id: str, db: Session = Depends(get_db), pack: Pack = Depends(_pack), teacher: User = Depends(require_teacher)
):
    a = _call(asg.assignment_for_teacher, db, teacher, assignment_id)
    return asg.progress(db, pack, a)


@router.get("/assignments/{assignment_id}/progress.csv")
def assignment_progress_csv(
    assignment_id: str, db: Session = Depends(get_db), pack: Pack = Depends(_pack), teacher: User = Depends(require_teacher)
):
    a = _call(asg.assignment_for_teacher, db, teacher, assignment_id)
    body = asg.progress_csv(db, pack, a)
    name = f"{a.title}-完成情况.csv"
    return Response(
        content=body.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename=\"progress.csv\"; filename*=UTF-8''{quote(name)}"},
    )


@router.get("/assignments/{assignment_id}/questions", response_model=QuestionStatsOut)
async def assignment_questions(
    assignment_id: str,
    comment: bool = False,
    db: Session = Depends(get_db),
    pack: Pack = Depends(_pack),
    teacher: User = Depends(require_teacher),
):
    """按题统计（口径见 assignments/stats.py 顶部）；comment=1 时附小灯一句点评。"""
    a = _call(asg.assignment_for_teacher, db, teacher, assignment_id)
    out = asg_stats.question_stats(db, pack, a)
    if comment:
        out = await asg_stats.ensure_comment(out)
    return out


# ---------------------------------------------------------------- 学生报告
@router.get("/students/{user_id}/report")
def student_report(
    user_id: str,
    days: int = Query(7, ge=1, le=90),
    db: Session = Depends(get_db),
    pack: Pack = Depends(_pack),
    teacher: User = Depends(require_teacher),
):
    u = _call(asg.student_in_teacher_class, db, teacher, user_id)
    return reports.build_report(
        db, pack, pack.profile().id, days=days, user_id=u.id, username=u.display_name or u.username
    )


# ---------------------------------------------------------------- 节开放（课堂版 §B；没有记录 = 开放，全课程包共用一份）
# - GET   /api/teacher/topics                 [{topic_id, open, number, title, chapter_id}]（按课程顺序，全部节）
# - PATCH /api/teacher/topics/{topic_id} {open}   → {topic_id, open, number, title, chapter_id}；没有这一节 404
from ..live import schemas as live_schemas  # noqa: E402
from ..live import service as live_service  # noqa: E402


@router.get("/topics", response_model=list[live_schemas.TopicOpenOut])
def list_topic_visibility(db: Session = Depends(get_db), pack: Pack = Depends(_pack), teacher: User = Depends(require_teacher)):
    return live_service.topics_out(db, pack)


@router.patch("/topics/{topic_id}", response_model=live_schemas.TopicOpenOut)
def set_topic_visibility(
    topic_id: str,
    body: live_schemas.TopicOpenPatch,
    db: Session = Depends(get_db),
    pack: Pack = Depends(_pack),
    teacher: User = Depends(require_teacher),
):
    try:
        return live_service.set_topic_open(db, pack, topic_id, body.open, teacher.id)
    except live_service.LiveError as e:
        raise HTTPException(e.status, e.message)
