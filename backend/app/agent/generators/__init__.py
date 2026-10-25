"""生成器注册表：按 profile 开放的模态 + 当前用户角色挑选可用工具。

讲义 / 习题（material）只给老师账号（role == "teacher"）；学生一律拿不到。"""

from __future__ import annotations

from ...packs.loader import Profile
from .algo_demo import AlgoDemoGenerator
from .animation import AnimationGenerator
from .base import MODALITY_LABELS, Artifact, GenContext, Generator, artifact_modality, brief_of
from .codelab import CodelabGenerator
from .quiz import QuizGenerator
from .stage_demo import StageDemoGenerator
from .material import MaterialGenerator

_ALL: list[Generator] = [
    StageDemoGenerator(),  # 舞台动画最优先（animation 模态：规则剧本秒出，其余小灯写剧本）
    AlgoDemoGenerator(),   # 算法演示（追踪器，学生可改输入重放；没有合适追踪器才用 create_animation）
    AnimationGenerator(),
    CodelabGenerator(),
    QuizGenerator(),
    MaterialGenerator(),
]
_BY_NAME: dict[str, Generator] = {g.name: g for g in _ALL}


# 只对老师开放的模态
TEACHER_ONLY: frozenset[str] = frozenset({"material"})


def generators_for(profile: Profile, role: str | None = None) -> list[Generator]:
    """profile 开放的模态里、该角色能用的生成器。role = users.role（None 按学生处理）。"""
    return [
        g for g in _ALL
        if g.modality in profile.modalities and (g.modality not in TEACHER_ONLY or role == "teacher")
    ]


def tools_for(profile: Profile, role: str | None = None) -> list[dict]:
    return [g.tool_spec() for g in generators_for(profile, role)]


def get(name: str) -> Generator | None:
    return _BY_NAME.get(name)


__all__ = [
    "MODALITY_LABELS", "Artifact", "GenContext", "Generator", "artifact_modality", "brief_of",
    "generators_for", "tools_for", "get", "TEACHER_ONLY",
]
