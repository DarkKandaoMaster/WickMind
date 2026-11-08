"""课程包加载：packs/<id>/pack.yaml + syllabus.yaml + prompts/（+ 可选 sources.yaml、textbooks/*.yaml、prebuilt/），
以及学段目录 packs/catalog.yaml（比赛版施工说明 §1～3）。

课程包是"内容"，代码是"机制"：代码里不写死学段名、章节、知识点、教材页码、人设文案。

- 一个课程包 = 一个知识域，可以有多个 profile（学段）。知识点 `profiles` 为空 = 所有学段都学，否则只给列出的学段；
  `topics_for(profile_id)` 按学段裁剪。节号：syllabus 写了 `number` 就用它，没写按**裁剪后的**章内序号推算。
- topic.steps 是 profile.lesson_steps 的 id 子集，按各 profile 各自过滤；过滤后一步不剩时退回该 profile 的全部步骤。
- demos[]：`{algo, params}` 走算法演示追踪器；`{prebuilt: animations/x.html}` 是 packs/<pack>/prebuilt/ 下手写的
  自包含 HTML（加载时校验文件存在），两种都走"演示直出"不调模型；可选 `profiles` 限定学段。
- 教材（textbook）= 某个版本某一册的目录视图：册 → 单元 → 课，课的 `topics` 映射到知识点（必须存在且对该学段可见）。
  文件 packs/<pack>/textbooks/<id>.yaml；没有 textbooks/ 目录时按 syllabus 自动生成一本默认教材（章 = 单元，节 = 课），
  id 取 pack.yaml 的 `default_textbook`，没写就是 `<pack>-default`；短名取 `default_textbook_short`，没写用 `book.short`。
  教材的 `stage` 是 catalog 的学段 id，由它推出 profile（也可以直接写 `profile`）。
- `book` 节（教材信息）可选；有它的课程包 `strict` 为真（出处按教材印刷页码显示）。
- profile.code_langs：编程题可用的语言（c / cpp / py 的子集，第一个是默认语言；python / c++ 等写法归一；
  不写 = ["cpp", "c", "py"]）。codelab 生成器按它过滤题库语言版本、决定模型兜底出题的语言；非法值报进课程包问题汇总。
- 生成器的课程专属提示 packs/<pack>/prompts/<kind>_notes.md（kind = quiz / codelab / material…，`Pack.generator_notes`）：
  通用模板 agent/templates/generators/<kind>.md 只写机制，题型偏好、示例、记号、术语口径放这里；
  文件里 `## <profile-id>` 小节只给该学段（其它学段的小节去掉，标题行去掉），`##` 之前的公共内容与非学段名小节照留。

catalog.yaml：`stages[{id, name, grades, pack, profile}]`、`textbooks{stage_id: [textbook_id…]}`、`default{stage, textbook}`。
load_catalog() 校验每个学段的课程包 / profile 存在、每本教材属于该学段的课程包和 profile；
默认（strict=False）把出问题的学段 / 教材丢掉并记在 `Catalog.problems`（接口照常可用），strict=True 直接报错。

测试 / 工具可用环境变量把课程包目录与默认课程包指到别处（测试用 backend/tests/packs）：
  WICKMIND_PACKS_DIR    课程包根目录（默认 <仓库>/packs；catalog.yaml 也在这里）
  WICKMIND_ACTIVE_PACK  默认课程包 id（默认 settings.toml 的 default_pack；名字沿用旧的，语义同 default_pack）
"""

from __future__ import annotations

import logging
import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, field_validator, model_validator

from ..config import PACKS_DIR, get_settings

log = logging.getLogger("wickmind")

# 上课步骤的类型：explain / summary 由对话完成，其余与生成器模态名一致（见 agent/generators）。
LESSON_KINDS = ("explain", "animation", "codelab", "game", "storybook", "summary")
GENERATOR_KINDS = ("animation", "codelab", "game", "storybook")
# 预制学习资料的类型（syllabus 的 topic.resources[].kind）
RESOURCE_KINDS = ("video", "pdf", "html", "link", "pptx")
# 编程题语言（与 coderun.runner.LANGS / labbank.LANGS 一致）；profile.code_langs 不写时的缺省
CODE_LANGS = ("c", "cpp", "py")
DEFAULT_CODE_LANGS = ("cpp", "c", "py")
_CODE_LANG_ALIASES = {"c++": "cpp", "cxx": "cpp", "cc": "cpp", "python": "py", "python3": "py", "py3": "py"}

_LAB_ID = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_NUMBER = re.compile(r"^\d+(?:\.\d+)*$")
_H2 = re.compile(r"^##\s+(.+?)\s*$", re.M)


def packs_dir() -> Path:
    """课程包根目录：环境变量 WICKMIND_PACKS_DIR 优先，否则 <仓库>/packs。"""
    env = os.environ.get("WICKMIND_PACKS_DIR", "").strip()
    return Path(env) if env else PACKS_DIR


def default_pack_id() -> str:
    """默认课程包 id（没有任何上下文时兜底）：环境变量 WICKMIND_ACTIVE_PACK 优先，否则 settings.toml 的 default_pack。"""
    return os.environ.get("WICKMIND_ACTIVE_PACK", "").strip() or get_settings().default_pack


# 旧名字（数据结构版的"活动课程包"），保留给老调用
active_pack_id = default_pack_id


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
    modalities: list[str] = Field(default_factory=list)  # chat/animation/codelab/game/storybook/material/voice
    max_answer_chars: int = 600
    theme: str = "default"        # 前端主题色 token
    difficulty: int = 1           # 1~4，练习题难度梯度
    # 输入框默认"按住说话"（需开放 voice）
    voice_first: bool = False
    # 首页输入框的提示文字；空 = 前端用默认句
    composer_hint: str = ""
    # 首页示例问句（按学段显示）
    examples: list[str] = Field(default_factory=list)
    # 按路线上课的完整步骤；课程包没写就用"讲一讲 →（练习）→ 小结"。每节可在 syllabus 的 steps 里挑子集（Pack.steps_for）。
    lesson_steps: list[LessonStep] = Field(default_factory=list)
    # 编程题可用语言（c / cpp / py 的子集，第一个是默认语言）；不写 = cpp, c, py。非法值由 Pack._validate 报进问题汇总
    code_langs: list[str] = Field(default_factory=lambda: list(DEFAULT_CODE_LANGS))

    @field_validator("code_langs", mode="before")
    @classmethod
    def _code_langs(cls, v):
        if v is None:
            return list(DEFAULT_CODE_LANGS)
        if isinstance(v, str):
            v = [v]
        out: list[str] = []
        for x in v:
            s = str(x or "").strip().lower()
            s = _CODE_LANG_ALIASES.get(s, s)
            if s and s not in out:
                out.append(s)
        return out or list(DEFAULT_CODE_LANGS)

    @model_validator(mode="after")
    def _default_steps(self):
        if not self.lesson_steps:
            steps = [LessonStep(id="explain", label="讲一讲", kind="explain")]
            if "game" in self.modalities:
                steps.append(LessonStep(id="quiz", label="练习", kind="game"))
            steps.append(LessonStep(id="summary", label="小结", kind="summary"))
            self.lesson_steps = steps
        ids = [s.id for s in self.lesson_steps]
        if len(ids) != len(set(ids)):
            raise ValueError(f"profile {self.id} 的上课步骤 id 重复：{ids}")
        if self.voice_first and "voice" not in self.modalities:
            raise ValueError(f"profile {self.id} 设了 voice_first 但没有开放 voice")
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
    """知识点在课件里的位置：文件名 + 幻灯片页码区间（可以多段）。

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


def _safe_rel(path: str, what: str) -> str:
    """课程包内的相对路径：不许绝对路径、不许 `..`（防止读到包外的文件）。"""
    p = (path or "").strip().replace("\\", "/")
    if not p or p.startswith("/") or re.match(r"^[A-Za-z]:", p) or ".." in p.split("/"):
        raise ValueError(f"{what} 要写课程包里的相对路径，实际 {path!r}")
    return p


class DemoSpec(BaseModel):
    """演示直出的配置：
    - `{algo, params}`：algo = 演示渲染器里的追踪器名，params = 它的输入（不调模型）；
    - `{prebuilt: animations/sorting.p2.html}`：packs/<pack>/prebuilt/ 下手写的自包含 HTML（不调模型）。
    `profiles` 可选：只给这些学段用（空 = 所有学段）。"""

    algo: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)
    title: str | None = None
    prebuilt: str | None = None
    profiles: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _one_kind(self):
        if bool(self.algo) == bool(self.prebuilt):
            raise ValueError(f"demos 的每一项要么写 algo（追踪器），要么写 prebuilt（预制动画），实际 {self.model_dump()}")
        if self.prebuilt:
            self.prebuilt = _safe_rel(self.prebuilt, "demos[].prebuilt")
        return self

    def for_profile(self, profile_id: str | None) -> bool:
        return not self.profiles or profile_id is None or profile_id in self.profiles


class Resource(BaseModel):
    """预制学习资料（节页"资料"分段先列它）：视频 / PDF / 网页 / 链接 / PPT。"""

    kind: str
    title: str
    url: str
    note: str = ""

    @field_validator("kind")
    @classmethod
    def _kind(cls, v):
        if v not in RESOURCE_KINDS:
            raise ValueError(f"resources[].kind 应为 {'/'.join(RESOURCE_KINDS)}，实际 {v!r}")
        return v


class Topic(BaseModel):
    id: str
    title: str
    summary: str = ""
    number: str = ""              # 节号，如 "5.5"（写死；空 = 按裁剪后的章内序号推算）
    optional: bool = False        # 选学节：地图标"选学"，不进"下一节"推荐链
    profiles: list[str] = Field(default_factory=list)       # 哪些学段学它；空 = 全部
    depth: dict[str, str] = Field(default_factory=dict)     # 各学段讲到什么程度的标签，只用于展示
    prerequisites: list[str] = Field(default_factory=list)
    book: BookRef | None = None
    ppt: PptRef | None = None
    steps: list[str] = Field(default_factory=list)   # profile.lesson_steps 的 id 子集；空 = 全部
    demos: list[DemoSpec] = Field(default_factory=list)
    labs: list[str] = Field(default_factory=list)    # labs/<topic>/<lab>.yaml 的 lab id
    resources: list[Resource] = Field(default_factory=list)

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

    @field_validator("depth", mode="before")
    @classmethod
    def _depth(cls, v):
        if not v:
            return {}
        if not isinstance(v, dict):
            raise ValueError(f"depth 应写成 {{学段: 标签}}，实际 {v!r}")
        return {str(k): str(x) for k, x in v.items()}

    @field_validator("labs")
    @classmethod
    def _labs(cls, v):
        for x in v:
            if not _LAB_ID.match(x):
                raise ValueError(f"编程题 id 只能是小写字母、数字和连字符（kebab-case），实际 {x!r}")
        if len(v) != len(set(v)):
            raise ValueError(f"编程题 id 重复：{v}")
        return v

    def visible_to(self, profile_id: str | None) -> bool:
        """这个学段学不学它（profile_id 为 None = 不按学段裁剪）。"""
        return profile_id is None or not self.profiles or profile_id in self.profiles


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


# ---------------------------------------------------------------- 教材
def _as_str(v) -> str:
    return "" if v is None else str(v)


class TextbookSection(BaseModel):
    """课下面的第三级（只做展示）。"""

    number: str = ""
    title: str
    page: int | None = None

    _num = field_validator("number", mode="before")(classmethod(lambda cls, v: _as_str(v)))


class Lesson(BaseModel):
    """教材里的一课：映射到 0～n 个知识点（空 = 暂未收录，目录灰显但可以点进去问小灯）。"""

    id: str
    number: str = ""              # "1.1" / "第3课" / "主题学习项目"……原样展示
    title: str
    page: int | None = None       # 印刷页码（起）
    pages: list[int] = Field(default_factory=list)   # 可选 [起, 止]
    topics: list[str] = Field(default_factory=list)
    sections: list[TextbookSection] = Field(default_factory=list)

    _num = field_validator("number", mode="before")(classmethod(lambda cls, v: _as_str(v)))

    @field_validator("pages")
    @classmethod
    def _pages(cls, v):
        return _page_range(v, "lessons[].pages")

    @property
    def mapped(self) -> bool:
        return bool(self.topics)

    @property
    def first_page(self) -> int | None:
        return self.page if self.page is not None else (self.pages[0] if self.pages else None)

    def label(self) -> str:
        """"2.4 决策树"（课号 + 课名）。"""
        return f"{self.number} {self.title}".strip()


class Unit(BaseModel):
    id: str
    number: str = ""              # "第一章" / "第一单元"……原样展示
    title: str
    page: int | None = None
    lessons: list[Lesson] = Field(default_factory=list)

    _num = field_validator("number", mode="before")(classmethod(lambda cls, v: _as_str(v)))


_VOLUME_SHORT = (("选择性必修", "选必"),)


class Textbook(BaseModel):
    """某个版本某一册的目录（packs/<pack>/textbooks/<id>.yaml，或由 syllabus 自动生成）。"""

    model_config = ConfigDict(extra="allow")

    id: str
    stage: str | None = None      # catalog 的学段 id（决定 profile）
    profile: str | None = None    # 本包的 profile；没写由 stage 经 catalog 推出
    series: str = ""
    publisher: str = ""
    short: str = "教材"           # 出处与胶囊里用的短名（"浙教版" / "教学指南"）
    volume: str = ""              # 册（"选择性必修 4"）
    title: str
    grades: list[int | str] = Field(default_factory=list)
    pdf: str | None = None        # 相对仓库根；没有就不写
    page_offset: int = 0          # PDF 页序 = 印刷页码 + page_offset
    cover_color: str | None = None
    layout: str | None = None     # PDF 版式：two-column = 横版两栏（义务教育指南）；不写按页面宽高自动判断
    auto: bool = False            # 由 syllabus 自动生成的默认教材
    units: list[Unit] = Field(default_factory=list)

    _vol = field_validator("volume", "series", "publisher", "short", mode="before")(
        classmethod(lambda cls, v: _as_str(v))
    )

    def iter_lessons(self) -> list[tuple[Unit, Lesson]]:
        return [(u, ls) for u in self.units for ls in u.lessons]

    def lesson(self, lesson_id: str | None) -> tuple[Unit, Lesson] | None:
        if not lesson_id:
            return None
        return next(((u, ls) for u, ls in self.iter_lessons() if ls.id == lesson_id), None)

    def lessons_for_topic(self, topic_id: str) -> list[tuple[Unit, Lesson]]:
        return [(u, ls) for u, ls in self.iter_lessons() if topic_id in ls.topics]

    def topic_ids(self) -> set[str]:
        return {t for _u, ls in self.iter_lessons() for t in ls.topics}

    def counts(self) -> dict[str, int]:
        lessons = self.iter_lessons()
        return {"units": len(self.units), "lessons": len(lessons), "mapped_lessons": sum(1 for _u, ls in lessons if ls.mapped)}

    def volume_short(self) -> str:
        """册名的短写（"选择性必修 4" → "选必 4"），出处用。"""
        v = self.volume
        for long, short in _VOLUME_SHORT:
            v = v.replace(long, short)
        return v.strip()

    def label(self) -> str:
        """出处里的教材名："浙教版 选必 4"；没有册名就用书名。"""
        return " ".join(x for x in (self.short, self.volume_short() or self.title) if x)


class Pack(BaseModel):
    id: str
    name: str
    description: str = ""
    default_profile: str
    profiles: list[Profile]
    book: BookInfo | None = None
    chapters: list[Chapter] = Field(default_factory=list)
    default_textbook: str | None = None   # 自动生成的默认教材 id（没有 textbooks/ 目录时用）
    default_textbook_short: str | None = None   # 自动生成的默认教材短名（胶囊 / 封面用）；空 = book.short
    textbooks: dict[str, Textbook] = Field(default_factory=dict)
    dir: Path

    _topic_index: dict[str, tuple[int, Chapter, Topic]] = PrivateAttr(default_factory=dict)

    @property
    def strict(self) -> bool:
        """有 book 节（教材信息）的课程包：出处按教材印刷页码显示。"""
        return self.book is not None

    @model_validator(mode="after")
    def _validate(self):
        ids = [p.id for p in self.profiles]
        if not ids:
            raise ValueError(f"课程包 {self.id} 没有 profile")
        if len(ids) != len(set(ids)):
            raise ValueError(f"课程包 {self.id} 的 profile id 重复：{ids}")
        if self.default_profile not in ids:
            raise ValueError(f"课程包 {self.id} 的 default_profile {self.default_profile} 不在 profiles 里")
        topic_ids = [t.id for ch in self.chapters for t in ch.topics]
        dup = {x for x in topic_ids if topic_ids.count(x) > 1}
        if dup:
            raise ValueError(f"课程包 {self.id} 的 topic id 重复：{sorted(dup)}")
        chapter_ids = [ch.id for ch in self.chapters]
        if len(chapter_ids) != len(set(chapter_ids)):
            raise ValueError(f"课程包 {self.id} 的章 id 重复：{chapter_ids}")
        known = set(topic_ids)
        known_profiles = set(ids)
        step_ids = {s.id for p in self.profiles for s in p.lesson_steps}
        problems: list[str] = []
        for p in self.profiles:
            bad_l = [x for x in p.code_langs if x not in CODE_LANGS]
            if bad_l:
                problems.append(f"profile {p.id} 的 code_langs {bad_l} 不认识（只能是 {'/'.join(CODE_LANGS)}）")
        for ch in self.chapters:
            for t in ch.topics:
                missing = [p for p in t.prerequisites if p not in known]
                if missing:
                    problems.append(f"知识点 {t.id} 的前置 {missing} 不存在")
                bad = [s for s in t.steps if s not in step_ids]
                if bad:
                    problems.append(f"知识点 {t.id} 的 steps {bad} 不在任何 profile 的 lesson_steps 里（可选 {sorted(step_ids)}）")
                bad_p = [p for p in t.profiles if p not in known_profiles]
                if bad_p:
                    problems.append(f"知识点 {t.id} 的 profiles {bad_p} 不是本包的 profile（可选 {ids}）")
                bad_d = [p for p in t.depth if p not in known_profiles]
                if bad_d:
                    problems.append(f"知识点 {t.id} 的 depth 里有未知学段 {bad_d}")
                for d in t.demos:
                    bad_dp = [p for p in d.profiles if p not in known_profiles]
                    if bad_dp:
                        problems.append(f"知识点 {t.id} 的 demos[].profiles {bad_dp} 不是本包的 profile")
                    if d.prebuilt and not (self.dir / "prebuilt" / d.prebuilt).is_file():
                        problems.append(f"知识点 {t.id} 的预制动画 prebuilt/{d.prebuilt} 不存在")
        topics = {t.id: t for ch in self.chapters for t in ch.topics}
        for tb in self.textbooks.values():
            if tb.profile not in known_profiles:
                problems.append(f"教材 {tb.id} 的 profile {tb.profile!r} 不是本包的 profile（可选 {ids}）")
                continue
            lesson_ids = [ls.id for _u, ls in tb.iter_lessons()]
            dup_l = {x for x in lesson_ids if lesson_ids.count(x) > 1}
            if dup_l:
                problems.append(f"教材 {tb.id} 的课 id 重复：{sorted(dup_l)}")
            for u, ls in tb.iter_lessons():
                for tid in ls.topics:
                    t = topics.get(tid)
                    if t is None:
                        problems.append(f"教材 {tb.id} 的课 {u.id}/{ls.id}「{ls.title}」映射的知识点 {tid} 不存在")
                    elif not t.visible_to(tb.profile):
                        problems.append(
                            f"教材 {tb.id} 的课 {u.id}/{ls.id}「{ls.title}」映射的知识点 {tid} 对学段 {tb.profile} 不可见"
                            f"（该知识点 profiles = {t.profiles}）"
                        )
        if problems:
            raise ValueError(f"课程包 {self.id} 校验不通过（{len(problems)} 处）：\n- " + "\n- ".join(problems))
        self._topic_index = {}
        for ci, ch in enumerate(self.chapters, start=1):
            for t in ch.topics:
                self._topic_index[t.id] = (ci, ch, t)
        return self

    # ------------------------------------------------------------ 基本查询
    def profile(self, profile_id: str | None = None) -> Profile:
        """按 id 取 profile；不传 = default_profile。"""
        pid = profile_id or self.default_profile
        for p in self.profiles:
            if p.id == pid:
                return p
        raise KeyError(f"课程包 {self.id} 没有 profile {pid}")

    def has_profile(self, profile_id: str | None) -> bool:
        return any(p.id == profile_id for p in self.profiles)

    def topics_for(self, profile_id: str | None = None) -> list[tuple[Chapter, Topic]]:
        """(章, 知识点) 按课程顺序，按学段裁剪（profile_id 为 None = 全部知识点）。"""
        return [(ch, t) for ch in self.chapters for t in ch.topics if t.visible_to(profile_id)]

    def topic(self, topic_id: str | None) -> Topic | None:
        hit = self._topic_index.get(topic_id or "")
        return hit[2] if hit else None

    def steps_for(self, topic: Topic | str, profile_id: str | None = None) -> list[LessonStep]:
        """这一节实际要走的步骤：topic.steps 非空就按它从该 profile 的 lesson_steps 里挑（保持 profile 里的顺序）；
        没写、或按这个 profile 过滤后一步不剩，就用该 profile 的全部步骤（多学段共用一个知识点时不报错）。"""
        t = self.topic(topic) if isinstance(topic, str) else topic
        steps = self.profile(profile_id).lesson_steps
        if t is None or not t.steps:
            return list(steps)
        want = set(t.steps)
        picked = [s for s in steps if s.id in want]
        return picked or list(steps)

    def demos_for(self, topic: Topic | str | None, profile_id: str | None = None) -> list[DemoSpec]:
        """这一节给这个学段用的演示配置（syllabus 顺序）。"""
        t = self.topic(topic) if isinstance(topic, str) else topic
        if t is None:
            return []
        return [d for d in t.demos if d.for_profile(profile_id)]

    def prebuilt_path(self, rel: str) -> Path:
        """预制动画的绝对路径（rel 相对 packs/<pack>/prebuilt/）。"""
        return self.dir / "prebuilt" / _safe_rel(rel, "prebuilt")

    def sources(self) -> dict:
        """packs/<id>/sources.yaml（外部教材 PDF / PPT / 源代码清单，见方案 §4.3）；没有就返回 {}。"""
        p = self.dir / "sources.yaml"
        if not p.exists():
            return {}
        data = yaml.safe_load(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}

    # ------------------------------------------------------------ 教材
    def textbook(self, textbook_id: str | None) -> Textbook | None:
        return self.textbooks.get(textbook_id or "")

    def textbooks_for(self, profile_id: str | None) -> list[Textbook]:
        return [tb for tb in self.textbooks.values() if profile_id is None or tb.profile == profile_id]

    # ------------------------------------------------------------ 节号与顺序
    def chapter_of(self, topic_id: str) -> tuple[int, Chapter] | None:
        """(章序, 章)。章序 = 课程包里的位置，从 1 起（用来下标 self.chapters）；显示用的章号见 chapter_number()。"""
        hit = self._topic_index.get(topic_id or "")
        return (hit[0], hit[1]) if hit else None

    def chapter_number(self, chapter: Chapter) -> int:
        """显示用的章号：syllabus 写了 number 就用它，否则用章序。"""
        if chapter.number is not None:
            return chapter.number
        for i, ch in enumerate(self.chapters, start=1):
            if ch is chapter or ch.id == chapter.id:
                return i
        return 0

    def topic_numbers(self, profile_id: str | None = None) -> dict[str, tuple[int, str]]:
        """topic_id → (章号, 节号字符串如 "5.5")，只含该学段可见的知识点。

        章号 / 节号优先取 syllabus 里写死的 number；没写才推算（章号 = 章序，节号 = 按学段裁剪后的章内序号，不跳号）。
        """
        out: dict[str, tuple[int, str]] = {}
        for ci, ch in enumerate(self.chapters, start=1):
            cno = ch.number if ch.number is not None else ci
            k = 0
            for t in ch.topics:
                if not t.visible_to(profile_id):
                    continue
                k += 1
                out[t.id] = (cno, t.number or f"{cno}.{k}")
        return out

    def has_topic(self, profile_id: str | None, topic_id: str) -> bool:
        t = self.topic(topic_id)
        return t is not None and t.visible_to(profile_id)

    def topic_ref(self, profile_id: str | None, topic_id: str | None) -> dict | None:
        """前后端共用的知识点引用：
        {id, title, number, optional, chapter_index, chapter_number, chapter_title}；不在该学段范围内时 number 为空串。

        chapter_index = 章在课程包里的位置（从 1 起，learner 用它下标 pack.chapters）；
        chapter_number = 显示用的章号（syllabus 的 number）。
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

    def next_topic_for(self, profile_id: str | None, topic_id: str) -> Topic | None:
        """该学段裁剪后的下一节：按课程顺序往后找第一个必修节（选学节不进"下一节"推荐链）；后面没有了返回 None。"""
        seq = [t for _ch, t in self.topics_for(profile_id)]
        for i, t in enumerate(seq):
            if t.id == topic_id:
                return next((x for x in seq[i + 1 :] if not x.optional), None)
        return None

    def prerequisites_for(self, profile_id: str | None, topic: Topic) -> list[str]:
        """知识点在这个学段的前置（只是"建议先学"，不挡路）：
        学段看不到的前置换成它自己的前置往上找，直到找到这个学段学的（知识图谱的边也用它）。"""
        out: list[str] = []
        seen: set[str] = {topic.id}

        def walk(ids: list[str]) -> None:
            for pid in ids:
                if pid in seen:
                    continue
                seen.add(pid)
                p = self.topic(pid)
                if p is None:
                    continue
                if p.visible_to(profile_id):
                    out.append(pid)
                else:
                    walk(p.prerequisites)

        walk(topic.prerequisites)
        return out

    def prompt_snippet(self, name: str) -> str:
        """packs/<id>/prompts/<name>.md，没有就返回空串。"""
        p = self.dir / "prompts" / f"{name}.md"
        return p.read_text(encoding="utf-8") if p.exists() else ""

    def generator_notes(self, kind: str, profile_id: str | None = None) -> str:
        """生成器的课程专属提示 packs/<id>/prompts/<kind>_notes.md（kind = quiz / codelab / material…），没有返回空串。

        `## <profile-id>` 小节只留 profile_id 的（标题行去掉），其它学段的小节去掉；`##` 之前的公共内容与
        非学段名的 `##` 小节照留。profile_id 为 None 时学段小节全部去掉。
        """
        if not re.fullmatch(r"[\w\-]+", kind or ""):
            return ""
        raw = self.prompt_snippet(f"{kind}_notes")
        if not raw.strip():
            return ""
        order = {p.id for p in self.profiles}
        heads = list(_H2.finditer(raw))
        if not heads:
            return raw.strip()
        out = [raw[: heads[0].start()]]
        for i, m in enumerate(heads):
            stop = heads[i + 1].start() if i + 1 < len(heads) else len(raw)
            name = m.group(1).strip()
            if name not in order:
                out.append(raw[m.start() : stop])
            elif name == profile_id:
                out.append(raw[m.end() : stop].lstrip("\n"))
        return re.sub(r"\n{3,}", "\n\n", "".join(out)).strip()

    def notes_markdown(self, topic_id: str, profile_id: str | None = None) -> str | None:
        """讲义 docs/<topic>.md；按学段小节过滤：`## <profile-id>` 小节只留本学段的（标题行去掉），
        `##` 之前的公共内容与非学段名的 `##` 小节照留。本学段没有小节时，取离它最近的学段的小节（先往低、再往高）。
        没有讲义文件返回 None；profile_id 为 None 原样返回。"""
        t = self.topic(topic_id)
        if t is None:
            return None
        path = self.dir / "docs" / f"{t.id}.md"
        if not path.is_file():
            return None
        raw = path.read_text(encoding="utf-8")
        if profile_id is None:
            return raw
        order = [p.id for p in self.profiles]
        heads = list(_H2.finditer(raw))
        if not heads:
            return raw
        parts: list[tuple[str | None, str, str]] = [(None, "", raw[: heads[0].start()])]
        for i, m in enumerate(heads):
            stop = heads[i + 1].start() if i + 1 < len(heads) else len(raw)
            name = m.group(1).strip()
            parts.append((name if name in order else None, m.group(0), raw[m.end() : stop]))
        have = [name for name, _h, _b in parts if name]
        if not have:
            return raw
        pick = profile_id
        if pick not in have:
            idx = order.index(profile_id) if profile_id in order else 0
            lower = [p for p in reversed(order[:idx]) if p in have]
            higher = [p for p in order[idx + 1 :] if p in have]
            pick = (lower or higher or have)[0]
        out = []
        for name, head, body in parts:
            if name is None:
                out.append(head + body)
            elif name == pick:
                out.append(body.lstrip("\n"))
        return "".join(out).strip() + "\n"

    def syllabus_outline(self, profile_id: str | None) -> str:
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

    # ------------------------------------------------------------ 默认教材
    def build_default_textbook(self, textbook_id: str | None = None, stage: str | None = None) -> Textbook:
        """没有 textbooks/ 目录时按 syllabus 生成的默认教材：章 = 单元，节 = 课（1:1），页码取 topic.book.pages。"""
        pid = self.default_profile
        nums = self.topic_numbers(pid)
        units = []
        for ch, _ in ((c, None) for c in self.chapters):
            lessons = []
            for t in ch.topics:
                if not t.visible_to(pid):
                    continue
                pages = list(t.book.pages) if t.book and t.book.pages else []
                lessons.append(Lesson(
                    id=t.id, number=nums[t.id][1], title=t.title, page=pages[0] if pages else None, pages=pages,
                    topics=[t.id],
                ))
            if lessons:
                cno = self.chapter_number(ch)
                units.append(Unit(
                    id=ch.id, number=f"第 {cno} 章", title=ch.title,
                    page=ch.book_pages[0] if ch.book_pages else None, lessons=lessons,
                ))
        extra = self.book.model_extra or {} if self.book else {}
        return Textbook(
            id=textbook_id or self.default_textbook or f"{self.id}-default",
            stage=stage,
            profile=pid,
            series=str(extra.get("series") or ""),
            publisher=str(extra.get("publisher") or ""),
            short=(self.default_textbook_short or "").strip() or (self.book.short if self.book else "教材"),
            volume="",
            title=self.book.title if self.book else self.name,
            pdf=None,
            page_offset=self.book.page_offset if self.book else 0,
            auto=True,
            units=units,
        )


# ---------------------------------------------------------------- 加载
def _raw_catalog(base_dir: Path) -> dict:
    p = base_dir / "catalog.yaml"
    if not p.is_file():
        return {}
    try:
        data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as e:
        log.warning("packs/catalog.yaml 解析失败：%s", e)
        return {}
    return data if isinstance(data, dict) else {}


def _stage_map(base_dir: Path) -> dict[str, tuple[str, str]]:
    """catalog 里的学段 → (课程包, profile)，只读不校验（加载课程包时给教材推 profile 用）。"""
    out: dict[str, tuple[str, str]] = {}
    for st in _raw_catalog(base_dir).get("stages") or []:
        if isinstance(st, dict) and st.get("id") and st.get("pack") and st.get("profile"):
            out[str(st["id"])] = (str(st["pack"]), str(st["profile"]))
    return out


def _load_textbooks(pack_id: str, pack_dir: Path, base_dir: Path, profile_ids: list[str]) -> dict[str, Textbook]:
    tb_dir = pack_dir / "textbooks"
    if not tb_dir.is_dir():
        return {}
    stages = _stage_map(base_dir)
    out: dict[str, Textbook] = {}
    problems: list[str] = []
    for f in sorted(tb_dir.glob("*.yaml"), key=lambda f: f.stem):
        try:
            raw = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
            tb = Textbook(**raw)
        except Exception as e:  # noqa: BLE001 —— 汇总报错
            problems.append(f"教材 {f.name} 读取 / 格式错误：{e}")
            continue
        if tb.id != f.stem:
            problems.append(f"教材 {f.name} 的 id {tb.id!r} 与文件名不一致")
        if tb.id in out:
            problems.append(f"教材 id 重复：{tb.id}")
            continue
        if tb.stage and tb.stage in stages:
            st_pack, st_profile = stages[tb.stage]
            if st_pack != pack_id:
                problems.append(f"教材 {tb.id} 的学段 {tb.stage} 在 catalog 里属于课程包 {st_pack}，不是 {pack_id}")
                continue
            if tb.profile and tb.profile != st_profile:
                problems.append(f"教材 {tb.id} 写的 profile {tb.profile} 与学段 {tb.stage} 的 {st_profile} 不一致")
                continue
            tb.profile = st_profile
        elif not tb.profile:
            if len(profile_ids) == 1:
                tb.profile = profile_ids[0]
            else:
                problems.append(f"教材 {tb.id} 的学段 {tb.stage!r} 不在 catalog.yaml 里，也没写 profile")
                continue
        out[tb.id] = tb
    if problems:
        raise ValueError(f"课程包 {pack_id} 的教材有问题（{len(problems)} 处）：\n- " + "\n- ".join(problems))
    return out


def load_pack(pack_id: str, base_dir: Path | None = None) -> Pack:
    """读 packs/<pack_id>/ 并校验（不缓存；业务代码用 get_pack）。"""
    base = base_dir or packs_dir()
    pack_dir = base / pack_id
    meta = yaml.safe_load((pack_dir / "pack.yaml").read_text(encoding="utf-8"))
    syllabus_path = pack_dir / "syllabus.yaml"
    chapters = yaml.safe_load(syllabus_path.read_text(encoding="utf-8")) if syllabus_path.exists() else []
    profile_ids = [str(p.get("id")) for p in (meta.get("profiles") or []) if isinstance(p, dict)]
    textbooks = _load_textbooks(str(meta.get("id") or pack_id), pack_dir, base, profile_ids)
    pack = Pack(**meta, chapters=chapters or [], dir=pack_dir, textbooks=textbooks)
    if not pack.textbooks:
        stage = next((sid for sid, (p, prof) in _stage_map(base).items() if p == pack.id and prof == pack.default_profile), None)
        tb = pack.build_default_textbook(stage=stage)
        pack.textbooks = {tb.id: tb}
    return pack


@lru_cache(maxsize=None)
def _get_pack_cached(pack_id: str, base: str) -> Pack:
    return load_pack(pack_id, Path(base))


def get_pack(pack_id: str) -> Pack:
    """按 id 取课程包（进程内缓存）。不存在 → FileNotFoundError；校验不过 → ValueError（pydantic ValidationError）。"""
    pid = (pack_id or "").strip()
    if not pid or "/" in pid or "\\" in pid or pid.startswith("."):
        raise FileNotFoundError(f"没有课程包 {pack_id!r}")
    if not (packs_dir() / pid / "pack.yaml").is_file():
        raise FileNotFoundError(f"没有课程包 {pack_id!r}")
    return _get_pack_cached(pid, str(packs_dir()))


def list_packs() -> list[Pack]:
    """packs 目录下能加载的全部课程包（按 id 排序；加载失败的跳过并记日志）。"""
    out = []
    base = packs_dir()
    if not base.is_dir():
        return out
    for d in sorted(base.iterdir()):
        if d.is_dir() and (d / "pack.yaml").is_file():
            try:
                out.append(get_pack(d.name))
            except Exception as e:  # noqa: BLE001
                log.warning("课程包 %s 加载失败：%s", d.name, e)
    return out


def get_active_pack() -> Pack:
    """旧名字：= get_pack(default_pack_id())。"""
    return get_pack(default_pack_id())


# ---------------------------------------------------------------- 学段目录 catalog.yaml
class Stage(BaseModel):
    id: str
    name: str
    grades: str = ""
    pack: str
    profile: str
    textbooks: list[str] = Field(default_factory=list)   # 可选教材 id，第一本是默认

    _g = field_validator("grades", mode="before")(classmethod(lambda cls, v: _as_str(v)))


class CatalogDefault(BaseModel):
    stage: str | None = None
    textbook: str | None = None


class Catalog(BaseModel):
    stages: list[Stage] = Field(default_factory=list)
    default: CatalogDefault = Field(default_factory=CatalogDefault)
    problems: list[str] = Field(default_factory=list)    # 非严格模式下被丢掉的学段 / 教材及原因

    def stage(self, stage_id: str | None) -> Stage | None:
        return next((s for s in self.stages if s.id == (stage_id or "").strip()), None)

    def stage_of_textbook(self, textbook_id: str | None) -> Stage | None:
        return next((s for s in self.stages if textbook_id and textbook_id in s.textbooks), None)

    def stages_of(self, pack_id: str, profile_id: str | None = None) -> list[Stage]:
        return [s for s in self.stages if s.pack == pack_id and (profile_id is None or s.profile == profile_id)]


def _build_catalog(base: Path) -> Catalog:
    raw = _raw_catalog(base)
    problems: list[str] = []
    if not raw:
        return Catalog(problems=[f"{base / 'catalog.yaml'} 不存在或为空"])
    books = raw.get("textbooks") or {}
    stages: list[Stage] = []
    seen: set[str] = set()
    for st in raw.get("stages") or []:
        try:
            stage = Stage(**{k: v for k, v in (st or {}).items() if k != "textbooks"})
        except Exception as e:  # noqa: BLE001
            problems.append(f"学段 {st!r} 格式不对：{e}")
            continue
        if stage.id in seen:
            problems.append(f"学段 id 重复：{stage.id}")
            continue
        seen.add(stage.id)
        try:
            pack = get_pack(stage.pack)
        except Exception as e:  # noqa: BLE001
            problems.append(f"学段 {stage.id} 的课程包 {stage.pack} 加载失败：{type(e).__name__}: {e}")
            continue
        if not pack.has_profile(stage.profile):
            problems.append(f"学段 {stage.id} 的 profile {stage.profile} 不在课程包 {stage.pack} 里")
            continue
        listed = books.get(stage.id)
        if listed is None:  # catalog 没列这个学段的教材：用课程包里属于该 profile 的全部教材
            listed = [tb.id for tb in pack.textbooks_for(stage.profile)]
        for tid in listed or []:
            tid = str(tid or "").strip()
            if not tid or tid == "...":
                continue
            tb = pack.textbook(tid)
            if tb is None:
                problems.append(f"学段 {stage.id} 的教材 {tid} 不在课程包 {stage.pack} 里")
            elif tb.profile != stage.profile:
                problems.append(f"学段 {stage.id} 的教材 {tid} 属于 profile {tb.profile}，不是 {stage.profile}")
            elif tb.stage and tb.stage != stage.id:
                problems.append(f"学段 {stage.id} 的教材 {tid} 写的学段是 {tb.stage}")
            elif tid not in stage.textbooks:
                stage.textbooks.append(tid)
        stages.append(stage)
    d = raw.get("default") or {}
    default = CatalogDefault(stage=d.get("stage"), textbook=d.get("textbook"))
    st = next((s for s in stages if s.id == default.stage), None)
    if default.stage and st is None:
        problems.append(f"default.stage {default.stage} 不可用")
    st = st or (stages[0] if stages else None)
    if st is None:
        default = CatalogDefault()
    else:
        tb = default.textbook if default.textbook in st.textbooks else (st.textbooks[0] if st.textbooks else None)
        if default.textbook and tb != default.textbook:
            problems.append(f"default.textbook {default.textbook} 不属于学段 {st.id}")
        default = CatalogDefault(stage=st.id, textbook=tb)
    return Catalog(stages=stages, default=default, problems=problems)


@lru_cache(maxsize=None)
def _catalog_cached(base: str) -> Catalog:
    cat = _build_catalog(Path(base))
    for p in cat.problems:
        log.warning("catalog：%s", p)
    return cat


def load_catalog(strict: bool = False) -> Catalog:
    """学段目录（进程内缓存）。strict=True 时有任何问题直接 ValueError；默认把出问题的学段 / 教材丢掉，问题记在 problems。"""
    cat = _catalog_cached(str(packs_dir()))
    if strict and cat.problems:
        raise ValueError("catalog.yaml 校验不通过：\n- " + "\n- ".join(cat.problems))
    return cat


def clear_caches() -> None:
    """清掉课程包与 catalog 的缓存（测试 / 改了内容后热加载用）。"""
    _get_pack_cached.cache_clear()
    _catalog_cached.cache_clear()
