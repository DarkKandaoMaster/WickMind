"""作业 / 班级接口的请求体（回包是 service 里拼的 dict，字段见各函数 docstring）。

时间：opens_at / due_at 接受 ISO 8601。带时区的换成 UTC；不带时区的按 UTC 理解（前端请发带 Z 或偏移的时间）。
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class ClassCreate(BaseModel):
    name: str


class AssignmentCreate(BaseModel):
    """topic_ids 多个 = 批量建多份（每节一份）。required_steps 不传按 kind 取默认值，并与该节的步骤取交集。"""

    class_id: str | None = None          # 空 = 该老师所有班级
    kind: Literal["preview", "homework"]
    topic_ids: list[str] = Field(min_length=1)
    title: str | None = None             # 只建一份时生效；多份一律用默认标题"预习：5.5 …"
    required_steps: list[str] | None = None
    require_code_pass: bool = False
    min_mastery: float | None = Field(default=None, ge=0, le=1)
    note: str = ""
    opens_at: datetime | None = None     # 空 = 立即开放
    due_at: datetime | None = None       # 空 = 不设截止


class AssignmentPatch(BaseModel):
    """只改请求体里出现的字段（null 表示清空：class_id / min_mastery / opens_at / due_at）。知识点不能改。"""

    title: str | None = None
    class_id: str | None = None
    kind: Literal["preview", "homework"] | None = None
    required_steps: list[str] | None = None
    require_code_pass: bool | None = None
    min_mastery: float | None = Field(default=None, ge=0, le=1)
    note: str | None = None
    opens_at: datetime | None = None
    due_at: datetime | None = None
    archived: bool | None = None


# ---------------------------------------------------------------- 按题统计（stats.question_stats；时间 ISO UTC 带 Z）
class QuestionStatItem(BaseModel):
    key: str                                  # "quiz:<item_id>" | "lab:<lab_id>"
    kind: Literal["quiz", "code"]
    type: str | None = None                   # quiz：choice / truefalse / match / order / fill / tree_order / steps；code：complete / fix / write
    stem: str                                 # ≤120 字纯文本；查不到 = "（小灯补充的题）"
    tags: list[str] = []                      # concept / trace / simulate / complexity（编程题为空）
    book_page: int | str | None = None
    answered: int                             # 答过这题的学生数（quiz 每人只算第一次作答；code 每人一次）
    correct: int
    correct_rate: float | None = None         # 0～1；answered = 0 时 null
    avg_mistakes: float | None = None         # 只有 match / tree_order 有（第一次作答的平均连错 / 撤销次数）


class QuestionStatsOut(BaseModel):
    assignment_id: str
    topic_id: str
    topic_number: str | None = None
    topic_title: str
    title: str
    kind: str                                 # preview / homework
    students_total: int
    students_answered: int                    # 至少做过一题的人数
    items: list[QuestionStatItem]             # correct_rate 升序（最差在前），null 放最后
    comment: str | None = None                # comment=1 时小灯一句点评（≤80 字）
    comment_source: Literal["model", "rule"] | None = None
    generated_at: str
    server_time: str
