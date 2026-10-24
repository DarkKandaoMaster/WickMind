"""学生端作业接口 /api/assignments（必须登录，require_user）。

- GET /api/assignments                         本班、未归档、已开放的作业（完成的排后），字段见 assignments.service.student_assignments
- GET /api/assignments/for-topic/{topic_id}    该节相关的未完成作业（上课顶栏的作业胶囊用）
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..assignments import service as asg
from ..auth.service import require_user
from ..db.base import get_db
from ..db.models import User
from ..packs.loader import Pack, get_active_pack

router = APIRouter(prefix="/api/assignments")


def _pack() -> Pack:
    return get_active_pack()


@router.get("")
def list_my_assignments(db: Session = Depends(get_db), pack: Pack = Depends(_pack), user: User = Depends(require_user)):
    return asg.student_assignments(db, pack, user)


@router.get("/for-topic/{topic_id}")
def assignments_for_topic(
    topic_id: str, db: Session = Depends(get_db), pack: Pack = Depends(_pack), user: User = Depends(require_user)
):
    if not pack.has_topic(None, topic_id):
        raise HTTPException(404, f"课程包里没有知识点 {topic_id}")
    return asg.student_assignments(db, pack, user, topic_id=topic_id, unfinished_only=True)
