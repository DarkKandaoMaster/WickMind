"""课程包加载：packs/<id>/pack.yaml + syllabus.yaml + prompts/ (+ 可选 sources.yaml)。

课程包是"内容"，代码是"机制"：代码里不写死章节、知识点、教材页码、人设文案。

数据结构版（docs/数据结构版方案.md §3.4、§4、§9.1）：
- pack.yaml 有 `book` 节的是新格式课程包，校验严格：恰好一个 profile，default_profile 必须是它；
  topic.steps 只能取 profile.lesson_steps 里的 id。
- 没有 `book` 节的旧包（k12-ai，多学段）暂时宽松加载，P1-9 去 K12 后收紧为"只允许一个 profile"。
- 节号：章 `number` 与节 `number` 写死在 syllabus 里（直接取用）；没写才按课程包里的序号推算。

测试 / 工具可用环境变量把课程包目录与活动课程包指到别处（测试用 backend/tests/packs/mini-ds）：
  WICKMIND_PACKS_DIR    课程包根目录（默认 <仓库>/packs）
  WICKMIND_ACTIVE_PACK  活动课程包 id（默认 settings.toml 的 active_pack）
"""

from __future__ import annotations

import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..config import PACKS_DIR, get_settings

# 上课步骤的类型：explain / summary 由对话完成，其余与生成器模态名一致（见 agent/generators）。
# storybook 是 K12 绘本，数据结构版不用；generators / learner 里还有引用，P1-9 统一删。
LESSON_KINDS = ("explain", "animation", "storybook", "codelab", "game", "summary")
GENERATOR_KINDS = ("animation", "storybook", "codelab", "game")

_LAB_ID = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_NUMBER = re.compile(r"^\d+(?:\.\d+)*$")


def packs_dir() -> Path:
    """课程包根目录：环境变量 WICKMIND_PACKS_DIR 优先，否则 <仓库>/packs。"""
    env = os.environ.get("WICKMIND_PACKS_DIR", "").strip()
    return Path(env) if env else PACKS_DIR


def active_pack_id() -> str:
    """活动课程包 id：环境变量 WICKMIND_ACTIVE_PACK 优先，否则 settings.toml 的 active_pack。"""
    return os.environ.get("WICKMIND_ACTIVE_PACK", "").strip() or get_settings().active_pack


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
    audience: str = ""            # 面向谁，只用于提示词与界面
    persona: str = ""             # 智能体的自称 / 性格
    tone: str = ""                # 语气与表达要求
    depth: str = ""               # 知识深度与允许的抽象程度
    modalities: list[str] = Field(default_factory=list)  # chat/animation/codelab/game/material/voice（storybook 为 K12 旧值）
    max_answer_chars: int = 600
    theme: str = "default"        # 前端主题色 token
    difficulty: int = 1           # 1~4，练习题难度梯度
    # K12 旧字段：会话输入框默认"按住说话"（需开放 voice）。数据结构版不用，保留默认 False 供旧代码读取，P1-9 删。
    voice_first: bool = False
    # 首页输入框的提示文字；空 = 前端用默认句
    composer_hint: str = ""
    # 按路线上课的完整步骤；课程包没写就用"讲一讲 →（练习）→ 小结"。每节可在 syllabus 的 steps 里挑子集（Pack.steps_for）。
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
            raise ValueError(f"profile {self.id} 设了 voice_first 但没有开放 voice")
        ids = [s.id for s in self.lesson_steps]
        if len(ids) != len(set(ids)):
            raise ValueError(f"profile {self.id} 的上课步骤 id 重复：{ids}")
        for s in self.lesson_steps:
            if s.kind in GENERATOR_KINDS and s.kind not in self.modalities:
                raise ValueError(f"profile {self.id} 的上课步骤 {s.id} 用了没开放的模态 {s.kind}")
        return self


def _page_range(v: list[int] | None, what: str) -> list[int]:
    if not v:
        return []
    if len(v) != 2 or v[0] > v[1] or v[0] < 1:
        raise ValueError(f"{what} 应写成 [起, 止]（起 ≤ 止，从 1 起），实际 {v}")
    return v


class BookRef(BaseModel):
    """知识点在教材里的位置：小节号、印刷页码区间、教材算法编号。"""

    sections: list[str] = Field(default_factory=list)    # ["5.5.1"]
    pages: list[int] = Field(default_factory=list)       # 印刷页码 [起, 止]
    algorithms: list[str] = Field(default_factory=list)  # ["5.1", "5.2"]

    @field_validator("pages")
    @classmethod
    def _pages(cls, v):
        return _page_range(v, "book.pages")

    @field_validator("sections", "algorithms", mode="before")
    @classmethod
    def _as_str(cls, v):
        # YAML 里没加引号的 5.1 会被读成浮点数（5.10 还会变成 5.1），这里只接受字符串
        for x in v or []:
            if not isinstance(x, str):
                raise ValueError(f"小节号 / 算法编号要写成带引号的字符串（如 \"5.10\"），实际 {x!r}")
        return v


class PptRef(BaseModel):
    """知识点在老师课件里的位置：文件名 + 幻灯片页码区间（可以多段）。

    syllabus 里两种写法都接受，统一规范成多段 [[起, 止], …]：
      slides: [36, 51]                    单段
      slides: [[52, 53], [154, 159]]      多段（单页写 [98, 98]）
    """

    file: str = ""
    slides: list[list[int]] = Field(default_factory=list)

    @field_validator("slides", mode="before")
    @classmethod
    def _slides(cls, v):
        if not v:
            return []
        if not isinstance(v, list):
            raise ValueError(f"ppt.slides 应写成 [起, 止] 或 [[起, 止], …]，实际 {v!r}")
        if all(isinstance(x, int) and not isinstance(x, bool) for x in v):
            v = [v]  # 单段 [a, b]
        out = []
        for seg in v:
            if not isinstance(seg, list) or not all(isinstance(x, int) and not isinstance(x, bool) for x in seg):
                raise ValueError(f"ppt.slides 的每一段应是 [起, 止] 两个整数，实际 {seg!r}")
            out.append(_page_range(seg, "ppt.slides 的一段"))
        return out

    def contains(self, slide: int) -> bool:
        """幻灯片序号是否落在某一段里。"""
        return any(a <= slide <= b for a, b in self.slides)


class DemoSpec(BaseModel):
    """算法演示步骤的默认配置：algo = 演示渲染器里的追踪器名，params = 它的输入。"""

    algo: str
    params: dict[str, Any] = Field(default_factory=dict)
    title: str | None = None


class Topic(BaseModel):
    id: str
    title: str
    summary: str = ""
    number: str = ""              # 节号，如 "5.5"（写死；空 = 按章内序号推算）
    optional: bool = False        # 选学节：地图标"选学"，不进"下一节"推荐链
    # K12 旧字段：哪些学段学这个点（空 = 全部）。数据结构版单 profile 不用，P1-9 删。
    profiles: list[str] = Field(default_factory=list)
    prerequisites: list[str] = Field(default_factory=list)
    book: BookRef | None = None
    ppt: PptRef | None = None
    steps: list[str] = Field(default_factory=list)   # profile.lesson_steps 的 id 子集；空 = 全部
    demos: list[DemoSpec] = Field(default_factory=list)
    labs: list[str] = Field(default_factory=list)    # labs/<topic>/<lab>.yaml 的 lab id

    @field_validator("number", mode="before")
    @classmethod
    def _number(cls, v):
        if v is None:
            return ""
        if not isinstance(v, str):
            raise ValueError(f"节号要写成带引号的字符串（如 \"5.10\"），实际 {v!r}")
        if v and not _NUMBER.match(v):
            raise ValueError(f"节号格式应为 5.10 这样的数字串，实际 {v!r}")
        return v

    @field_validator("labs")
    @classmethod
    def _labs(cls, v):
        for x in v:
            if not _LAB_ID.match(x):
                raise ValueError(f"编程题 id 只能是小写字母、数字和连字符（kebab-case），实际 {x!r}")
        if len(v) != len(set(v)):
            raise ValueError(f"编程题 id 重复：{v}")
        return v


class Chapter(BaseModel):
    id: str
    title: str
    number: int | None = None     # 章号（与教材一致）；空 = 按课程包里的章序推算
    book_pages: list[int] = Field(default_factory=list)   # 本章教材印刷页码 [起, 止]
    topics: list[Topic] = Field(default_factory=list)

    @field_validator("book_pages")
    @classmethod
    def _pages(cls, v):
        return _page_range(v, "book_pages")


class BookInfo(BaseModel):
    """pack.yaml 的 book 节：教材信息（出处显示、讲义页码用）。"""

    model_config = ConfigDict(extra="allow")

    title: str
    short: str = "教材"
    page_offset: int = 0          # 印刷页码 = PDF 页序 - page_offset


class Pack(BaseModel):
    id: str
    name: str
    description: str = ""
    default_profile: str
    profiles: list[Profile]
    book: BookInfo | None = None
    chapters: list[Chapter] = Field(default_factory=list)
    dir: Path

    @property
    def strict(self) -> bool:
        """新格式课程包（有 book 节）按数据结构版规则严格校验。"""
        return self.book is not None

    @model_validator(mode="after")
    def _validate(self):
        ids = [p.id for p in self.profiles]
        if not ids:
            raise ValueError(f"课程包 {self.id} 没有 profile")
        if self.default_profile not in ids:
            raise ValueError(f"课程包 {self.id} 的 default_profile {self.default_profile} 不在 profiles 里")
        if self.strict and len(ids) != 1:
            # 旧包（k12-ai，多学段）不受此限，P1-9 收紧为所有课程包都只允许一个 profile
            raise ValueError(f"课程包 {self.id} 只能有一个 profile，实际 {ids}")
        topic_ids = [t.id for ch in self.chapters for t in ch.topics]
        dup = {x for x in topic_ids if topic_ids.count(x) > 1}
        if dup:
            raise ValueError(f"课程包 {self.id} 的 topic id 重复：{sorted(dup)}")
        chapter_ids = [ch.id for ch in self.chapters]
        if len(chapter_ids) != len(set(chapter_ids)):
            raise ValueError(f"课程包 {self.id} 的章 id 重复：{chapter_ids}")
        known = set(topic_ids)
        step_ids = {s.id for p in self.profiles for s in p.lesson_steps}
        for ch in self.chapters:
            for t in ch.topics:
                missing = [p for p in t.prerequisites if p not in known]
                if missing:
                    raise ValueError(f"知识点 {t.id} 的前置 {missing} 不存在")
                bad = [s for s in t.steps if s not in step_ids]
                if bad:
                    raise ValueError(f"知识点 {t.id} 的 steps {bad} 不在 profile.lesson_steps 里（可选 {sorted(step_ids)}）")
        return self

    # ------------------------------------------------------------ 基本查询
    def profile(self, profile_id: str | None = None) -> Profile:
        """按 id 取 profile；不传 = default_profile（数据结构版只有一个）。"""
        pid = profile_id or self.default_profile
        for p in self.profiles:
            if p.id == pid:
                return p
        raise KeyError(f"课程包 {self.id} 没有 profile {pid}")

    def topics_for(self, profile_id: str) -> list[tuple[Chapter, Topic]]:
        """(章, 知识点) 按课程顺序。没写 profiles 的知识点对所有 profile 可见（数据结构版全部如此）。"""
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

    def steps_for(self, topic: Topic | str, profile_id: str | None = None) -> list[LessonStep]:
        """这一节实际要走的步骤：topic.steps 非空就按它从 profile.lesson_steps 里挑（保持 profile 里的顺序），否则全部。"""
        t = self.topic(topic) if isinstance(topic, str) else topic
        steps = self.profile(profile_id).lesson_steps
        if t is None or not t.steps:
            return list(steps)
        want = set(t.steps)
        return [s for s in steps if s.id in want]

    def sources(self) -> dict:
        """packs/<id>/sources.yaml（外部教材 PDF / PPT / 源代码清单，见方案 §4.3）；没有就返回 {}。"""
        p = self.dir / "sources.yaml"
        if not p.exists():
            return {}
        data = yaml.safe_load(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}

    # ------------------------------------------------------------ 节号与顺序
    def chapter_of(self, topic_id: str) -> tuple[int, Chapter] | None:
        """(章序, 章)。章序 = 课程包里的位置，从 1 起（用来下标 self.chapters）；显示用的章号见 chapter_number()。"""
        for i, ch in enumerate(self.chapters, start=1):
            if any(t.id == topic_id for t in ch.topics):
                return i, ch
        return None

    def chapter_number(self, chapter: Chapter) -> int:
        """显示用的章号：syllabus 写了 number 就用它，否则用章序。"""
        if chapter.number is not None:
            return chapter.number
        for i, ch in enumerate(self.chapters, start=1):
            if ch is chapter or ch.id == chapter.id:
                return i
        return 0

    def topic_numbers(self, profile_id: str) -> dict[str, tuple[int, str]]:
        """topic_id → (章号, 节号字符串如 "5.5")。

        章号 / 节号优先取 syllabus 里写死的 number；没写才推算（章号 = 章序，节号 = 该 profile 可见知识点的章内序号，不跳号）。
        """
        out: dict[str, tuple[int, str]] = {}
        for ci, ch in enumerate(self.chapters, start=1):
            cno = ch.number if ch.number is not None else ci
            k = 0
            for t in ch.topics:
                if not t.profiles or profile_id in t.profiles:
                    k += 1
                    out[t.id] = (cno, t.number or f"{cno}.{k}")
        return out

    def has_topic(self, profile_id: str, topic_id: str) -> bool:
        return topic_id in self.topic_numbers(profile_id)

    def topic_ref(self, profile_id: str, topic_id: str | None) -> dict | None:
        """前后端共用的知识点引用：
        {id, title, number, optional, chapter_index, chapter_number, chapter_title}。

        chapter_index = 章在课程包里的位置（从 1 起，learner 用它下标 pack.chapters）；
        chapter_number = 显示用的章号（syllabus 的 number）。数据结构版两者相同。
        不在该 profile 范围内时 number 为空串。
        """
        if not topic_id:
            return None
        t = self.topic(topic_id)
        loc = self.chapter_of(topic_id)
        if t is None or loc is None:
            return None
        ci, ch = loc
        num = self.topic_numbers(profile_id).get(topic_id)
        return {
            "id": t.id,
            "title": t.title,
            "number": num[1] if num else "",
            "optional": t.optional,
            "chapter_index": ci,
            "chapter_number": ch.number if ch.number is not None else ci,
            "chapter_title": ch.title,
        }

    def next_topic_for(self, profile_id: str, topic_id: str) -> Topic | None:
        """下一节：按课程顺序往后找第一个必修节（选学节不进"下一节"推荐链）；后面没有了返回 None。"""
        seq = [t for _ch, t in self.topics_for(profile_id)]
        for i, t in enumerate(seq):
            if t.id == topic_id:
                return next((x for x in seq[i + 1 :] if not x.optional), None)
        return None

    def prerequisites_for(self, profile_id: str, topic: Topic) -> list[str]:
        """只保留该 profile 也学的前置（看不到的前置不能拿来挡路）。"""
        nums = self.topic_numbers(profile_id)
        return [p for p in topic.prerequisites if p in nums]

    def prompt_snippet(self, name: str) -> str:
        """packs/<id>/prompts/<name>.md，没有就返回空串。"""
        p = self.dir / "prompts" / f"{name}.md"
        return p.read_text(encoding="utf-8") if p.exists() else ""

    def syllabus_outline(self, profile_id: str) -> str:
        """给模型看的知识点清单（纯文本），每行带节号：`- [traversal-recursive] 5.5 遍历二叉树…：要点`。"""
        nums = self.topic_numbers(profile_id)
        lines = []
        current = None
        for ch, t in self.topics_for(profile_id):
            if ch is not current:
                lines.append(f"# 第 {self.chapter_number(ch)} 章 {ch.title}")
                current = ch
            tag = "（选学）" if t.optional else ""
            summary = " ".join(t.summary.split())
            lines.append(f"- [{t.id}] {nums[t.id][1]} {t.title}{tag}：{summary}")
        return "\n".join(lines)


def load_pack(pack_id: str, base_dir: Path | None = None) -> Pack:
    pack_dir = (base_dir or packs_dir()) / pack_id
    meta = yaml.safe_load((pack_dir / "pack.yaml").read_text(encoding="utf-8"))
    syllabus_path = pack_dir / "syllabus.yaml"
    chapters = yaml.safe_load(syllabus_path.read_text(encoding="utf-8")) if syllabus_path.exists() else []
    return Pack(**meta, chapters=chapters or [], dir=pack_dir)


@lru_cache
def get_active_pack() -> Pack:
    return load_pack(active_pack_id())
