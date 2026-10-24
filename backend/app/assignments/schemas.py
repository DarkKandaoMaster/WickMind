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
