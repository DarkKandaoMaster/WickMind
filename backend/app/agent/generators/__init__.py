"""生成器注册表：按 profile 开放的模态挑选可用工具（比赛版起不分角色，讲义 / 习题也对学生开放）。"""

from __future__ import annotations

from ...packs.loader import Profile
from .algo_demo import AlgoDemoGenerator
from .animation import AnimationGenerator
from .base import MODALITY_LABELS, Artifact, GenContext, Generator, artifact_modality, brief_of
from .codelab import CodelabGenerator
from .quiz import QuizGenerator
from .stage_demo import StageDemoGenerator
from .storybook import StorybookGenerator
from .material import MaterialGenerator

_ALL: list[Generator] = [
    StageDemoGenerator(),  # 舞台动画最优先（animation 模态：规则剧本秒出，其余小灯写剧本）
    AlgoDemoGenerator(),   # 算法演示（追踪器，学生可改输入重放；没有合适追踪器才用 create_animation）
    AnimationGenerator(),
    CodelabGenerator(),
    QuizGenerator(),
    StorybookGenerator(),  # 绘本：故事 + 插图（+ 朗读）
    MaterialGenerator(),
]
_BY_NAME: dict[str, Generator] = {g.name: g for g in _ALL}


def generators_for(profile: Profile, role: str | None = None) -> list[Generator]:  # noqa: ARG001
    """profile 开放的模态里的生成器。role 形参保留只为兼容老调用，已不起作用。"""
    return [g for g in _ALL if g.modality in profile.modalities]


def tools_for(profile: Profile, role: str | None = None) -> list[dict]:
    return [g.tool_spec() for g in generators_for(profile, role)]


def get(name: str) -> Generator | None:
    return _BY_NAME.get(name)


__all__ = [
    "MODALITY_LABELS", "Artifact", "GenContext", "Generator", "artifact_modality", "brief_of",
    "generators_for", "tools_for", "get",
]
