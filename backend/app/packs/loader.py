"""课程包加载：packs/<id>/pack.yaml + syllabus.yaml + prompts/。

课程包是"内容"，代码是"机制"。学段只是 profile，代码里不出现具体学段名。
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml
from pydantic import BaseModel, Field, model_validator

from ..config import PACKS_DIR, get_settings

# 上课步骤的类型：explain / summary 由对话完成，其余与生成器模态名一致（见 agent/generators）
LESSON_KINDS = ("explain", "animation", "storybook", "codelab", "game", "summary")
GENERATOR_KINDS = ("animation", "storybook", "codelab", "game")


class LessonStep(BaseModel):
    """一节课里的一步（pack.yaml profile.lesson_steps）。"""

    id: str
    label: str
    kind: str

    @model_validator(mode="after")
    def _check_kind(self):
        if self.kind not in LESSON_KINDS:
            raise ValueError(f"未知的上课步骤类型 {self.kind}（应为 {'/'.join(LESSON_KINDS)}）")
        return self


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
    # 会话输入框默认"按住说话"（需开放 voice）；其它开了 voice 的学段默认键盘、只放一个麦克风按钮
    voice_first: bool = False
    # 首页输入框的提示文字（按学段语气举例说能让小灯做什么）；空 = 前端用默认句
    composer_hint: str = ""
    # 按路线上课的步骤；课程包没写就用"讲一讲 →（练习）→ 小结"
    lesson_steps: list[LessonStep] = Field(default_factory=list)

    @model_validator(mode="after")
    def _default_steps(self):
        if not self.lesson_steps:
            steps = [LessonStep(id="explain", label="讲一讲", kind="explain")]
            if "game" in self.modalities:
                steps.append(LessonStep(id="quiz", label="练习", kind="game"))
            steps.append(LessonStep(id="summary", label="小结", kind="summary"))
            self.lesson_steps = steps
        if self.voice_first and "voice" not in self.modalities:
            raise ValueError(f"学段 {self.id} 设了 voice_first 但没有开放 voice")
        for s in self.lesson_steps:
            if s.kind in GENERATOR_KINDS and s.kind not in self.modalities:
                raise ValueError(f"学段 {self.id} 的上课步骤 {s.id} 用了没开放的模态 {s.kind}")
        return self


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

    # ------------------------------------------------------------ 节号与顺序
    def chapter_of(self, topic_id: str) -> tuple[int, Chapter] | None:
        """(章号, 章)。章号 = 课程包里的章序，从 1 起，与学段无关。"""
        for i, ch in enumerate(self.chapters, start=1):
            if any(t.id == topic_id for t in ch.topics):
                return i, ch
        return None

    def topic_numbers(self, profile_id: str) -> dict[str, tuple[int, str]]:
        """topic_id → (章号, 节号字符串如 "1.3")。节号是该学段裁剪后的章内序号（不跳号）。"""
        out: dict[str, tuple[int, str]] = {}
        for ci, ch in enumerate(self.chapters, start=1):
            k = 0
            for t in ch.topics:
                if not t.profiles or profile_id in t.profiles:
                    k += 1
                    out[t.id] = (ci, f"{ci}.{k}")
        return out

    def has_topic(self, profile_id: str, topic_id: str) -> bool:
        return topic_id in self.topic_numbers(profile_id)

    def topic_ref(self, profile_id: str, topic_id: str | None) -> dict | None:
        """前后端共用的知识点引用 {id, title, number, chapter_index, chapter_title}；不在该学段范围内时 number 为空串。"""
        if not topic_id:
            return None
        t = self.topic(topic_id)
        loc = self.chapter_of(topic_id)
        if t is None or loc is None:
            return None
        ci, ch = loc
        num = self.topic_numbers(profile_id).get(topic_id)
        return {"id": t.id, "title": t.title, "number": num[1] if num else "", "chapter_index": ci, "chapter_title": ch.title}

    def next_topic_for(self, profile_id: str, topic_id: str) -> Topic | None:
        """该学段裁剪后的下一节：本章下一节，本章完则下一章第一节；最后一节返回 None。"""
        seq = [t for _ch, t in self.topics_for(profile_id)]
        for i, t in enumerate(seq):
            if t.id == topic_id:
                return seq[i + 1] if i + 1 < len(seq) else None
        return None

    def prerequisites_for(self, profile_id: str, topic: Topic) -> list[str]:
        """只保留该学段也学的前置（学段外的前置学生根本见不到，不能拿来挡路）。"""
        nums = self.topic_numbers(profile_id)
        return [p for p in topic.prerequisites if p in nums]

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
