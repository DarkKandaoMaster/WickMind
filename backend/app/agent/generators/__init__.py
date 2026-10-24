"""生成器注册表：按学段开放的模态挑选可用工具。"""

from __future__ import annotations

from ...packs.loader import Profile
from .algo_demo import AlgoDemoGenerator
from .animation import AnimationGenerator
from .base import MODALITY_LABELS, Artifact, GenContext, Generator, artifact_modality, brief_of
from .codelab import CodelabGenerator
from .quiz import QuizGenerator
from .material import MaterialGenerator
from .storybook import StorybookGenerator

_ALL: list[Generator] = [
    AlgoDemoGenerator(),   # 算法演示优先（同属 animation 模态；没有合适追踪器才用 create_animation）
    AnimationGenerator(),
    CodelabGenerator(),
    QuizGenerator(),
    StorybookGenerator(),
    MaterialGenerator(),
]
_BY_NAME: dict[str, Generator] = {g.name: g for g in _ALL}


def generators_for(profile: Profile) -> list[Generator]:
    return [g for g in _ALL if g.modality in profile.modalities]


def tools_for(profile: Profile) -> list[dict]:
    return [g.tool_spec() for g in generators_for(profile)]


def get(name: str) -> Generator | None:
    return _BY_NAME.get(name)


__all__ = [
    "MODALITY_LABELS", "Artifact", "GenContext", "Generator", "artifact_modality", "brief_of",
    "generators_for", "tools_for", "get",
]
