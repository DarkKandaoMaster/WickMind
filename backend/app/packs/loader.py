"""课程包加载：packs/<id>/pack.yaml + syllabus.yaml + prompts/。

课程包是"内容"，代码是"机制"。学段只是 profile，代码里不出现具体学段名。
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml
from pydantic import BaseModel, Field

from ..config import PACKS_DIR, get_settings


class Profile(BaseModel):
    id: str
    name: str
    audience: str = ""            # 面向谁（年龄/年级），只用于提示词与界面
    persona: str = ""             # 智能体在这个学段的自称/性格
    tone: str = ""                # 语气与表达要求
    depth: str = ""               # 知识深度与允许的抽象程度
    modalities: list[str] = Field(default_factory=list)  # chat/animation/codelab/game/storybook/material/voice
    max_answer_chars: int = 600
    theme: str = "default"        # 前端主题色 token
    difficulty: int = 1           # 1~4，练习题难度梯度


class Topic(BaseModel):
    id: str
    title: str
    summary: str = ""
    profiles: list[str] = Field(default_factory=list)  # 哪些学段学这个点；空 = 全部
    prerequisites: list[str] = Field(default_factory=list)


class Chapter(BaseModel):
    id: str
    title: str
    topics: list[Topic] = Field(default_factory=list)


class Pack(BaseModel):
    id: str
    name: str
    description: str = ""
    default_profile: str
    profiles: list[Profile]
    chapters: list[Chapter] = Field(default_factory=list)
    dir: Path

    def profile(self, profile_id: str) -> Profile:
        for p in self.profiles:
            if p.id == profile_id:
                return p
        raise KeyError(f"课程包 {self.id} 没有学段 {profile_id}")

    def topics_for(self, profile_id: str) -> list[tuple[Chapter, Topic]]:
        out = []
        for ch in self.chapters:
            for t in ch.topics:
                if not t.profiles or profile_id in t.profiles:
                    out.append((ch, t))
        return out

    def topic(self, topic_id: str) -> Topic | None:
        for ch in self.chapters:
            for t in ch.topics:
                if t.id == topic_id:
                    return t
        return None

    def prompt_snippet(self, name: str) -> str:
        """packs/<id>/prompts/<name>.md，没有就返回空串。"""
        p = self.dir / "prompts" / f"{name}.md"
        return p.read_text(encoding="utf-8") if p.exists() else ""

    def syllabus_outline(self, profile_id: str) -> str:
        """给模型看的知识点清单（纯文本）。"""
        lines = []
        current = None
        for ch, t in self.topics_for(profile_id):
            if ch is not current:
                lines.append(f"# {ch.title}")
                current = ch
            lines.append(f"- [{t.id}] {t.title}：{t.summary}")
        return "\n".join(lines)


def load_pack(pack_id: str) -> Pack:
    pack_dir = PACKS_DIR / pack_id
    meta = yaml.safe_load((pack_dir / "pack.yaml").read_text(encoding="utf-8"))
    syllabus_path = pack_dir / "syllabus.yaml"
    chapters = yaml.safe_load(syllabus_path.read_text(encoding="utf-8")) if syllabus_path.exists() else []
    return Pack(**meta, chapters=chapters or [], dir=pack_dir)


@lru_cache
def get_active_pack() -> Pack:
    return load_pack(get_settings().active_pack)
