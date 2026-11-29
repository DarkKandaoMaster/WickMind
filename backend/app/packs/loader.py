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

游戏版（施工-游戏 §2，docs/决赛/游戏版施工说明.md）：profile.scene_style（kid / teen；None = 不用场景形态）与 voice_style（朗读语气）；
scenes/<textbook>/maps/<unit>.yaml（UnitMap）、scenes/<textbook>/lessons/<lesson>.yaml（Scene）、scenes/_defaults.yaml（画风 → 通用 Scene），
另有 stories/<id>/story.json、games/<topic>.<profile>.<game>.yaml、voice/<sha1>.mp3 + voice/index.json。
Pack.scene() 给出已解析的场景（专属或通用 + 课名代入、按学段模态过滤）；asset_path() 只开放 scenes/ stories/ games/ 下的图片音频。
场景校验问题与课程包其它问题一起汇总报（不过整包加载失败）。

catalog.yaml：`stages[{id, name, grades, pack, profile, hidden?}]`、`textbooks{stage_id: [textbook_id…]}`、`default{stage, textbook}`。
load_catalog() 校验每个学段的课程包 / profile 存在、每本教材属于该学段的课程包和 profile；
默认（strict=False）把出问题的学段 / 教材丢掉并记在 `Catalog.problems`（接口照常可用），strict=True 直接报错。
`hidden: true` 的学段（2026-11-29 起大学学段这样藏起来）照常加载、照常校验、留在 `Catalog.stages` 里（老账号照常能用、
教材的学段映射不变），只是不对外露出：GET /api/catalog 不返回（`Catalog.visible_stages()`），注册 / 演示账号 / 改学段
拿它当新选择一律 422（auth.service）；`default.stage` 不能是隐藏学段（写了就记一条问题，退回第一个可见学段）。

测试 / 工具可用环境变量把课程包目录与默认课程包指到别处（测试用 backend/tests/packs）：
  WICKMIND_PACKS_DIR    课程包根目录（默认 <仓库>/packs；catalog.yaml 也在这里）
  WICKMIND_ACTIVE_PACK  默认课程包 id（默认 settings.toml 的 default_pack；名字沿用旧的，语义同 default_pack）
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import stat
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

# 游戏版场景课（施工-游戏 §2）：scenes/<textbook>/maps|lessons/*.yaml + scenes/_defaults.yaml
SCENE_STYLES = ("kid", "teen")
ACTIVITY_KINDS = ("notes", "animation", "story", "play", "quiz", "code", "material")
# 活动 → 需要 profile 开放的模态（notes / play 总是允许）
ACTIVITY_MODALITY = {"animation": "animation", "story": "storybook", "quiz": "game", "code": "codelab", "material": "material"}
ENTRY_TYPES = ("object", "bubble", "dock")   # dock = 不在插画上，画在顶栏右侧（学习资料入口），不用坐标
ENTRY_SKINS = ("wood", "chalk", "glass", "paper", "screen")
CARD_VISUALS = ("chips", "bubble-demo", "image")
ENTRY_Y_RANGE = (18.0, 88.0)       # 16:9 屏幕 cover 上下各裁约 8%，入口要落在这个区间
LAMP_ZONE = (30.0, 65.0)           # 左下角 x < 30% 且 y > 65% 留给小灯
IMAGE_EXTS = (".webp", ".png", ".jpg", ".jpeg", ".svg")
ASSET_EXTS = IMAGE_EXTS + (".mp3", ".mp4")
ASSET_ROOTS = ("scenes", "stories", "games", "videos")   # GET /api/pack/{pack}/asset/{path} 只开放这几个目录
# 学习资料（讲义 / 课件 / 习题）：materials/<教材>/<课>/{handout.docx, slides.pptx, exercises.docx} + materials.json（大纲，入 git）
MATERIAL_KINDS = ("handout", "slides", "exercises")
MATERIAL_FILES = {"handout": "handout.docx", "slides": "slides.pptx", "exercises": "exercises.docx"}
MATERIAL_PANEL_KINDS = MATERIAL_KINDS + ("video",)
_SCENE_ID = re.compile(r"^[A-Za-z0-9]+(?:[-_][A-Za-z0-9]+)*$")
_HAS_LABS_CACHE: dict[tuple[str, str], tuple[tuple, bool]] = {}   # Pack.has_labs：(labs 目录, 学段) → (文件签名, 结果)
_SHA1 = re.compile(r"^[0-9a-f]{40}$")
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
    # 游戏版（施工-游戏 §1）：场景课 / 闯关地图的画风 kid | teen；None = 不用场景形态（例如大学，保留原节页）
    scene_style: str | None = None
    # 即时朗读（gpt-4o-mini-tts）的语气指令；空 = 按 scene_style 取 settings [speech.tts_style_instructions]，再缺省 tts_instructions
    voice_style: str = ""

    @field_validator("scene_style", mode="before")
    @classmethod
    def _scene_style(cls, v):
        if v is None or (isinstance(v, str) and not v.strip()):
            return None
        s = str(v).strip().lower()
        if s not in SCENE_STYLES:
            raise ValueError(f"scene_style 只能是 {'/'.join(SCENE_STYLES)}，实际 {v!r}")
        return s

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


# ---------------------------------------------------------------- 游戏版：场景课与单元地图（施工-游戏 §2）
def _pct(v: float, what: str) -> float:
    if not 0 <= v <= 100:
        raise ValueError(f"{what} 是插画百分比，要在 0～100 之间，实际 {v}")
    return v


class ScenePoint(BaseModel):
    x: float
    y: float

    @model_validator(mode="after")
    def _range(self):
        _pct(self.x, "x")
        _pct(self.y, "y")
        return self


class MapLevel(BaseModel):
    """单元地图上的一关：lesson = 教材课 id；x / y = 关卡台子中心（插画百分比）。"""

    lesson: str
    x: float
    y: float

    @model_validator(mode="after")
    def _range(self):
        _pct(self.x, f"关卡 {self.lesson} 的 x")
        _pct(self.y, f"关卡 {self.lesson} 的 y")
        return self


class UnitMap(BaseModel):
    """scenes/<textbook>/maps/<unit>.yaml：一个单元一张闯关地图。image 相对 scenes/<textbook>/。"""

    model_config = ConfigDict(extra="ignore")

    image: str | None = None
    style: str | None = None
    title: str = ""               # 彩带上的单元名；空 = 教材单元名
    intro: str = ""               # 进地图时小灯说的话（可选）
    levels: list[MapLevel] = Field(default_factory=list)
    chest: ScenePoint | None = None
    # 加载器填：所属教材 / 单元，图片路径的基准目录（相对课程包根）
    textbook: str = ""
    unit: str = ""
    base: str = ""

    def image_rel(self) -> str | None:
        """图片相对课程包根的路径。"""
        return f"{self.base}/{self.image}" if self.image else None


class SceneEntry(BaseModel):
    """场景里的入口：object = 画面物件热区（x / y = 左上角，w / h 宽高，skin 决定文字样式）；
    bubble = 漂浮气泡 / 玻璃药丸（x / y = 中心，icon 取前端图标表）。坐标都是插画百分比。
    dock = 不在插画上（前端画在顶栏右侧，例如"学习资料"），不用写坐标、不参与碰撞检查。"""

    model_config = ConfigDict(extra="ignore")

    type: str
    x: float = 0.0
    y: float = 0.0
    w: float | None = None
    h: float | None = None
    skin: str | None = None
    icon: str | None = None
    label: str = ""
    sub: str = ""

    @model_validator(mode="after")
    def _check(self):
        if self.type not in ENTRY_TYPES:
            raise ValueError(f"entry.type 只能是 {'/'.join(ENTRY_TYPES)}，实际 {self.type!r}")
        if self.type == "dock":
            return self
        if "x" not in self.model_fields_set or "y" not in self.model_fields_set:
            raise ValueError(f"{self.type} 入口要写 x / y（插画百分比）")
        _pct(self.x, "entry.x")
        lo, hi = ENTRY_Y_RANGE
        if not lo <= self.y <= hi:
            raise ValueError(f"entry.y 要在 {lo:g}%～{hi:g}% 之间（16:9 屏幕上下会被裁掉），实际 {self.y}")
        lx, ly = LAMP_ZONE
        if self.type == "object":
            if not self.w or not self.h or self.w <= 0 or self.h <= 0:
                raise ValueError("object 入口要写 w / h（插画百分比，> 0）")
            if self.x + self.w > 100.01 or self.y + self.h > 100.01:
                raise ValueError(f"object 入口超出插画：x + w = {self.x + self.w:g}，y + h = {self.y + self.h:g}")
            self.skin = self.skin or "wood"
            if self.skin not in ENTRY_SKINS:
                raise ValueError(f"entry.skin 只能是 {'/'.join(ENTRY_SKINS)}，实际 {self.skin!r}")
            if self.x < lx and self.y + self.h > ly:
                raise ValueError(f"object 入口压到了左下角小灯的位置（x < {lx:g}% 且 y > {ly:g}% 的区域）")
        else:
            if self.x < lx and self.y > ly:
                raise ValueError(f"bubble 入口落在左下角小灯的位置（x < {lx:g}% 且 y > {ly:g}%）")
        return self

    def box(self) -> tuple[float, float, float, float]:
        """占用的矩形 (x0, y0, x1, y1)，插画百分比；气泡按中心 ±6% 估。"""
        if self.type == "object":
            return self.x, self.y, self.x + (self.w or 0), self.y + (self.h or 0)
        return self.x - 6, self.y - 6, self.x + 6, self.y + 6

    def overlaps(self, other: "SceneEntry") -> bool:
        if self.type == "dock" or other.type == "dock":
            return False
        a, b = self.box(), other.box()
        return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


class SceneCard(BaseModel):
    """讲义卡片：text 里只用 **加粗**；visual = {kind: chips|bubble-demo, values} 或 {kind: image, src}（src 相对场景目录）。
    say = 朗读用的文字（空 = 标题 + 正文去掉标记）。"""

    model_config = ConfigDict(extra="ignore")

    title: str
    text: str = ""
    visual: dict[str, Any] | None = None
    say: str = ""

    @model_validator(mode="after")
    def _visual(self):
        v = self.visual
        if v is None:
            return self
        kind = v.get("kind")
        if kind not in CARD_VISUALS:
            raise ValueError(f"cards[].visual.kind 只能是 {'/'.join(CARD_VISUALS)}，实际 {kind!r}")
        if kind == "image":
            v["src"] = _safe_rel(str(v.get("src") or ""), "cards[].visual.src")
        else:
            vals = v.get("values")
            if not isinstance(vals, list) or not vals or len(vals) > 12:
                raise ValueError(f"cards[].visual（{kind}）要写 values：1～12 个数")
        return self

    def speech(self) -> str:
        if self.say.strip():
            return self.say.strip()
        body = re.sub(r"\*\*(.+?)\*\*", r"\1", self.text).strip()
        title = self.title.strip()
        if not body:
            return title
        return f"{title}{'' if title[-1:] in '。！？!?：:' else '。'}{body}" if title else body


class SceneActivity(BaseModel):
    """场景课里的一个活动（入口点开后做的事）。kind 见 ACTIVITY_KINDS；topic 缺省 = 本课第一个知识点。

    - notes：cards（讲义卡片；空 = 前端渲染 docs 讲义）
    - animation：prebuilt（prebuilt/ 下的相对路径）或 demo（syllabus demos 里给本学段用的第几个，从 0 起）；都没写 = 第一个
    - story：story = stories/ 下的目录名（缺省 <topic>.<profile>）
    - play：game = games/<topic>.<profile>.<game>.yaml 的 game id，或小游戏模板名 + config 内联；_defaults 里可省（取第一个配置）
    - quiz：count 题（3～10，缺省 3）
    - code：labs 题库（codelab 生成器挑题）
    - material：学习资料面板（预生成的讲义 / 课件 / 习题 materials/<教材>/<课>/ + 本课知识点的教学视频 videos/，
      另可让小灯现做一份）；不能设 core。场景 yaml 不写也会由 Scene.materials / _defaults 的 materials 自动加上
      （入口 type dock = 顶栏右侧），panel = 面板文案（已按学段合并、代入占位）
    ask = 没有预制内容时替学生发给小灯的一句话（可选）。"""

    model_config = ConfigDict(extra="ignore")

    id: str
    kind: str
    topic: str | None = None
    core: bool = False
    title: str = ""
    entry: SceneEntry
    cards: list[SceneCard] = Field(default_factory=list)
    count: int | None = None
    game: str | None = None
    config: dict[str, Any] | None = None
    story: str | None = None
    prebuilt: str | None = None
    demo: int | None = None
    ask: str = ""
    panel: dict[str, Any] | None = None    # material：面板文案（Pack.scene 填，见 SceneMaterials）

    @model_validator(mode="after")
    def _check(self):
        if not _SCENE_ID.match(self.id):
            raise ValueError(f"活动 id 只能用字母、数字和 - _，实际 {self.id!r}")
        if self.kind not in ACTIVITY_KINDS:
            raise ValueError(f"活动 {self.id} 的 kind {self.kind!r} 不认识（只能是 {'/'.join(ACTIVITY_KINDS)}）")
        if self.count is not None and not 3 <= self.count <= 10:
            raise ValueError(f"活动 {self.id} 的 count 要在 3～10 之间（与练习生成器一致）")
        if self.prebuilt:
            self.prebuilt = _safe_rel(self.prebuilt, f"活动 {self.id} 的 prebuilt")
        if self.story and not _SCENE_ID.match(self.story.replace(".", "_")):
            raise ValueError(f"活动 {self.id} 的 story 只能用字母、数字和 . - _")
        if self.game and not _SCENE_ID.match(self.game):
            raise ValueError(f"活动 {self.id} 的 game 只能用字母、数字和 - _")
        if self.kind == "material" and self.core:
            raise ValueError(f"活动 {self.id}：material（讲义 / 课件文件要模型现做）不能设 core")
        return self

    def display_title(self) -> str:
        return self.title or self.entry.label or self.id


class SceneMaterials(BaseModel):
    """场景课的"学习资料"入口与面板文案（写在 _defaults.yaml 的 kid / teen 里，专属场景也可以自己写一份覆盖）。

    title / intro = 面板标题与一句说明；items = {handout|slides|exercises|video: {label, sub}}（卡片名，sub 是一行小字）；
    make = {label, sub, wait}（"让小灯现做一份"按钮与等待时的话）；profiles = {学段 id: 同结构的局部覆盖}（例如 p1 写成
    "给爸爸妈妈的学习单"）。文字可用占位 {lesson} {number} {unit} {topic}。入口 entry 缺省是 dock（顶栏右侧）。"""

    model_config = ConfigDict(extra="ignore")

    id: str = "material"
    entry: SceneEntry = Field(default_factory=lambda: SceneEntry(type="dock", label="学习资料"))
    title: str = ""
    intro: str = ""
    items: dict[str, dict[str, str]] = Field(default_factory=dict)
    make: dict[str, str] = Field(default_factory=dict)
    profiles: dict[str, dict[str, Any]] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _check(self):
        if not _SCENE_ID.match(self.id):
            raise ValueError(f"materials.id 只能用字母、数字和 - _，实际 {self.id!r}")
        bad = [k for k in self.items if k not in MATERIAL_PANEL_KINDS]
        if bad:
            raise ValueError(f"materials.items 的键只能是 {'/'.join(MATERIAL_PANEL_KINDS)}，实际 {bad}")
        return self

    def for_profile(self, profile_id: str | None, values: dict[str, str]) -> "SceneMaterials":
        """按学段合并覆盖、代入占位后的副本。"""
        base = self.model_dump()
        over = dict(self.profiles.get(profile_id or "") or {})
        base.pop("profiles", None)
        for k, v in over.items():
            if isinstance(v, dict) and isinstance(base.get(k), dict):
                merged = dict(base[k])
                for kk, vv in v.items():
                    merged[kk] = {**merged[kk], **vv} if isinstance(vv, dict) and isinstance(merged.get(kk), dict) else vv
                base[k] = merged
            else:
                base[k] = v

        def fill(x):
            if isinstance(x, str):
                return _fill(x, values)
            if isinstance(x, dict):
                return {k: fill(v) for k, v in x.items()}
            return x

        out = SceneMaterials(**fill(base))
        return out

    def panel(self) -> dict[str, Any]:
        return {"title": self.title or self.entry.label, "intro": self.intro, "items": self.items, "make": self.make}


class Video(BaseModel):
    """videos/index.yaml 的一条教学视频：file / poster 是 videos/ 下的文件名（mp4 不进 git，poster 入 git）。
    topics = 对应的知识点（场景课资料面板按"本课知识点 ∩ topics"列出），profiles 空 = 全部学段。"""

    model_config = ConfigDict(extra="ignore")

    id: str
    title: str
    summary: str = ""
    topics: list[str] = Field(default_factory=list)
    profiles: list[str] = Field(default_factory=list)
    file: str = ""
    poster: str = ""
    duration_s: float | None = None

    @model_validator(mode="after")
    def _check(self):
        if not _SCENE_ID.match(self.id):
            raise ValueError(f"视频 id 只能用字母、数字和 - _，实际 {self.id!r}")
        self.file = _safe_rel(self.file or f"{self.id}.mp4", f"视频 {self.id} 的 file")
        if not self.file.lower().endswith(".mp4"):
            raise ValueError(f"视频 {self.id} 的 file 要是 .mp4")
        if self.poster:
            self.poster = _safe_rel(self.poster, f"视频 {self.id} 的 poster")
            if not self.poster.lower().endswith(IMAGE_EXTS):
                raise ValueError(f"视频 {self.id} 的 poster 要是图片")
        return self


class SceneSticker(BaseModel):
    id: str
    title: str


class Scene(BaseModel):
    """scenes/<textbook>/lessons/<lesson>.yaml 场景课；scenes/_defaults.yaml 里按画风各一个通用场景（台词可用
    {lesson} 课名 / {number} 课号 / {unit} 单元名 / {topic} 第一个知识点名 占位，unmapped_intro = 暂未收录的课的开场白）。
    暂未收录的课（没有知识点、没有活动）另有两个入口（都是 SceneEntry，坐标规则同活动入口，label / sub 可用占位）：
    unmapped_title = 只展示的物件（type 必须 object；告示牌 / 玻璃板上写课号课名 + 一行小字），
    unmapped_ask = "问问小灯"入口（object 或 bubble；点开 = 和小灯自由对话）。已收录的课解析后这两个是 None。
    free_ask = 已收录的课的"问问小灯"入口（多半写在通用场景里，放在右边黑板 / 平板上）：解析后只在这块地方没被
    任何活动入口占用时保留（例如这一课没有演示，"看动画"黑板空着），否则 None；暂未收录的课也是 None（用 unmapped_ask）。
    image 相对 base（专属场景 = scenes/<textbook>，通用场景 = scenes）。"""

    model_config = ConfigDict(extra="ignore")

    image: str
    style: str | None = None
    title: str = ""
    intro: str = ""
    why_hint: str = ""
    summary: str = ""
    unmapped_intro: str = ""
    unmapped_title: SceneEntry | None = None
    unmapped_ask: SceneEntry | None = None
    free_ask: SceneEntry | None = None
    materials: SceneMaterials | None = None   # "学习资料"入口与面板文案（专属场景不写 = 用 _defaults 同画风的）
    sticker: SceneSticker | None = None
    activities: list[SceneActivity] = Field(default_factory=list)
    # 加载器 / Pack.scene 填
    base: str = ""
    textbook: str = ""
    lesson: str = ""
    default: bool = False

    @model_validator(mode="after")
    def _check(self):
        if self.style is not None and self.style not in SCENE_STYLES:
            raise ValueError(f"style 只能是 {'/'.join(SCENE_STYLES)}，实际 {self.style!r}")
        ids = [a.id for a in self.activities]
        dup = sorted({x for x in ids if ids.count(x) > 1})
        if dup:
            raise ValueError(f"活动 id 重复：{dup}")
        self.image = _safe_rel(self.image, "image")
        return self

    def image_rel(self) -> str:
        return f"{self.base}/{self.image}" if self.base else self.image

    def activity(self, activity_id: str | None) -> SceneActivity | None:
        return next((a for a in self.activities if a.id == activity_id), None)

    def core_ids(self) -> list[str]:
        return [a.id for a in self.activities if a.core]


def _fill(text: str, values: dict[str, str]) -> str:
    """通用场景台词的占位替换（只认 {lesson} {number} {unit} {topic}，其它花括号原样留着）。"""
    for k, v in values.items():
        text = text.replace("{" + k + "}", v)
    return text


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
    # 游戏版：scenes/<textbook>/lessons/*.yaml（教材 → 课 → 场景）、maps/*.yaml（教材 → 单元 → 地图）、_defaults.yaml（画风 → 通用场景）
    scenes: dict[str, dict[str, Scene]] = Field(default_factory=dict)
    unit_maps: dict[str, dict[str, UnitMap]] = Field(default_factory=dict)
    default_scenes: dict[str, Scene] = Field(default_factory=dict)
    videos: list[Video] = Field(default_factory=list)   # videos/index.yaml（教学视频；mp4 不进 git）
    dir: Path

    _topic_index: dict[str, tuple[int, Chapter, Topic]] = PrivateAttr(default_factory=dict)
    _voice_index: dict[str, str] | None = PrivateAttr(default=None)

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
        problems += self._scene_problems(topics)
        vids = [v.id for v in self.videos]
        for v in self.videos:
            where = f"videos/index.yaml 的 {v.id}"
            if vids.count(v.id) > 1:
                problems.append(f"{where}：id 重复")
            bad_t = [x for x in v.topics if x not in known]
            if bad_t:
                problems.append(f"{where}：topics {bad_t} 不存在")
            bad_p = [x for x in v.profiles if x not in known_profiles]
            if bad_p:
                problems.append(f"{where}：profiles {bad_p} 不是本包的 profile")
            if v.poster and not (self.dir / "videos" / v.poster).is_file():
                problems.append(f"{where}：封面 videos/{v.poster} 不存在")
        if problems:
            raise ValueError(f"课程包 {self.id} 校验不通过（{len(problems)} 处）：\n- " + "\n- ".join(problems))
        self._topic_index = {}
        for ci, ch in enumerate(self.chapters, start=1):
            for t in ch.topics:
                self._topic_index[t.id] = (ci, ch, t)
        return self

    # ------------------------------------------------------------ 游戏版：场景校验
    def _scene_problems(self, topics: dict[str, Topic]) -> list[str]:
        """scenes/ 的语义校验（图片存在、课 / 单元存在、kind 在学段模态里、topic 属于本课、引用的 game / story / demo 存在）。"""
        problems: list[str] = []
        profiles = {p.id: p for p in self.profiles}

        def image_ok(rel: str | None, where: str) -> None:
            if not rel:
                return
            if not rel.lower().endswith(IMAGE_EXTS):
                problems.append(f"{where} 的图片 {rel} 扩展名不对（只能是 {'/'.join(IMAGE_EXTS)}）")
            elif not (self.dir / rel).is_file():
                problems.append(f"{where} 的图片 {rel} 不存在")

        def demos_of(topic: Topic, profile_id: str) -> list[DemoSpec]:
            return [d for d in topic.demos if d.for_profile(profile_id)]

        def check_activity(a: SceneActivity, where: str, profile: Profile, lesson: Lesson | None, scene: Scene) -> None:
            w = f"{where} 活动 {a.id}"
            need = ACTIVITY_MODALITY.get(a.kind)
            if lesson is not None and need and need not in profile.modalities:
                problems.append(f"{w}：学段 {profile.id} 没开放 {need}（kind {a.kind}）")
            for c in a.cards:
                if c.visual and c.visual.get("kind") == "image":
                    image_ok(f"{scene.base}/{c.visual['src']}", f"{w} 的卡片「{c.title}」")
            if lesson is None:  # 通用场景：topic 按课代入，引用到运行时再找
                if a.topic:
                    problems.append(f"{w}：通用场景里不能写死 topic（按课代入）")
                return  # 模态按学段过滤、引用的内容按课找，都在 Pack.scene 里运行时处理（找不到就不出这个入口）
            tid = a.topic or (lesson.topics[0] if lesson.topics else None)
            if tid is None:
                problems.append(f"{w}：这一课暂未收录（没有知识点），不能放活动")
                return
            if tid not in lesson.topics:
                problems.append(f"{w}：topic {tid} 不是这一课映射的知识点（{lesson.topics}）")
                return
            topic = topics.get(tid)
            if topic is None:
                return  # 教材校验已报
            if a.kind == "animation":
                if a.prebuilt:
                    if not (self.dir / "prebuilt" / a.prebuilt).is_file():
                        problems.append(f"{w}：预制动画 prebuilt/{a.prebuilt} 不存在")
                else:
                    ds = demos_of(topic, profile.id)
                    k = a.demo or 0
                    if not ds:
                        problems.append(f"{w}：知识点 {tid} 没有给学段 {profile.id} 的演示（syllabus demos），也没写 prebuilt")
                    elif not 0 <= k < len(ds):
                        problems.append(f"{w}：demo {k} 越界（知识点 {tid} 给学段 {profile.id} 的演示只有 {len(ds)} 个）")
            elif a.kind == "story" and a.story:
                if not (self.dir / "stories" / a.story / "story.json").is_file():
                    problems.append(f"{w}：预生成绘本 stories/{a.story}/story.json 不存在")
            elif a.kind == "play":
                if not a.game:
                    problems.append(f"{w}：play 活动要写 game")
                    return
                found = self.game_config(tid, profile.id, a.game, a.config)
                if found is None:
                    problems.append(
                        f"{w}：找不到小游戏配置 games/{tid}.{profile.id}.{a.game}.yaml（或写模板名 + config 内联）"
                    )
                else:
                    try:
                        from ..agent import games as games_mod  # 另一个模块维护的小游戏模板
                    except ImportError:
                        games_mod = None
                    if games_mod is not None:
                        tmpl, cfg = found
                        errs = games_mod.validate_config(tmpl, {"style": scene.style or profile.scene_style or "kid", **cfg})
                        if errs:
                            problems.append(f"{w}：小游戏 {tmpl} 配置不合法：{'；'.join(errs)}")

        def check_unmapped(sc: Scene, where: str) -> None:
            if sc.unmapped_title is not None and sc.unmapped_title.type != "object":
                problems.append(f"{where}：unmapped_title 只展示文字，type 要是 object（画里的告示牌 / 玻璃板）")

        for style, sc in self.default_scenes.items():
            where = f"scenes/_defaults.yaml 的 {style}"
            if style not in SCENE_STYLES:
                problems.append(f"{where}：画风只能是 {'/'.join(SCENE_STYLES)}")
                continue
            image_ok(sc.image_rel(), where)
            check_unmapped(sc, where)
            for a in sc.activities:
                check_activity(a, where, self.profiles[0], None, sc)
        for tb_id, lessons in self.scenes.items():
            tb = self.textbooks.get(tb_id)
            if tb is None:
                problems.append(f"scenes/{tb_id}/ 对应的教材 {tb_id} 不存在")
                continue
            profile = profiles.get(tb.profile or "")
            if profile is None:
                continue  # 教材校验已报
            for lesson_id, sc in lessons.items():
                where = f"scenes/{tb_id}/lessons/{lesson_id}.yaml"
                hit = tb.lesson(lesson_id)
                if hit is None:
                    problems.append(f"{where}：教材 {tb_id} 没有这一课")
                    continue
                if profile.scene_style is None:
                    problems.append(f"{where}：学段 {profile.id} 没设 scene_style，不用场景形态")
                image_ok(sc.image_rel(), where)
                check_unmapped(sc, where)
                for a in sc.activities:
                    check_activity(a, where, profile, hit[1], sc)
        for tb_id, maps in self.unit_maps.items():
            tb = self.textbooks.get(tb_id)
            if tb is None:
                problems.append(f"scenes/{tb_id}/ 对应的教材 {tb_id} 不存在")
                continue
            for unit_id, m in maps.items():
                where = f"scenes/{tb_id}/maps/{unit_id}.yaml"
                unit = next((u for u in tb.units if u.id == unit_id), None)
                if unit is None:
                    problems.append(f"{where}：教材 {tb_id} 没有单元 {unit_id}")
                    continue
                if m.style is not None and m.style not in SCENE_STYLES:
                    problems.append(f"{where}：style 只能是 {'/'.join(SCENE_STYLES)}")
                image_ok(m.image_rel(), where)
                own = {ls.id for ls in unit.lessons}
                seen: set[str] = set()
                for lv in m.levels:
                    if lv.lesson not in own:
                        problems.append(f"{where}：关卡 {lv.lesson} 不是单元 {unit_id} 的课")
                    if lv.lesson in seen:
                        problems.append(f"{where}：关卡 {lv.lesson} 重复")
                    seen.add(lv.lesson)
        return problems

    # ------------------------------------------------------------ 游戏版：查询
    def unit_map(self, textbook_id: str | None, unit_id: str | None) -> UnitMap | None:
        """单元地图（scenes/<textbook>/maps/<unit>.yaml）；没有返回 None。"""
        return self.unit_maps.get(textbook_id or "", {}).get(unit_id or "")

    def has_scene(self, textbook_id: str | None, lesson_id: str | None) -> bool:
        """这一课有没有专属场景 yaml。"""
        return (lesson_id or "") in self.scenes.get(textbook_id or "", {})

    def scene(self, textbook_id: str | None, lesson_id: str | None, profile_id: str | None = None) -> Scene | None:
        """这一课给这个学段用的场景（已解析的副本）：专属场景，或 _defaults.yaml 里该学段画风的通用场景（台词代入课名）。

        解析后：style 有值；title 有值（缺省 = 课号 + 课名）；每个活动的 topic 填好（缺省 = 本课第一个知识点）；
        学段没开放的模态的活动去掉；通用场景里没有预制内容可出的活动（没有演示 / 没有小游戏配置 / 没有预生成绘本 /
        没有编程题）也去掉；专属场景的 code 活动在知识点没有本学段能用的编程题时也去掉；暂未收录的课没有活动，只留 unmapped_title / unmapped_ask（占位已代入；已收录的课这两个是 None）。教材 / 课不存在、学段没有 scene_style 且没有专属场景 → None。"""
        tb = self.textbook(textbook_id)
        hit = tb.lesson(lesson_id) if tb else None
        if tb is None or hit is None:
            return None
        unit, lesson = hit
        pid = profile_id or tb.profile
        if not self.has_profile(pid):
            return None
        profile = self.profile(pid)
        own = self.scenes.get(tb.id, {}).get(lesson.id)
        topic_ids = [t for t in lesson.topics if self.has_topic(pid, t)]
        first = self.topic(topic_ids[0]) if topic_ids else None
        values = {
            "lesson": lesson.title, "number": lesson.number, "unit": unit.title,
            "topic": first.title if first else lesson.title,
        }
        if own is not None:
            sc = own.model_copy(deep=True)
            sc.default = False
        else:
            tmpl = self.default_scenes.get(profile.scene_style or "")
            if tmpl is None:
                return None
            sc = tmpl.model_copy(deep=True)
            sc.default = True
            sc.textbook, sc.lesson = tb.id, lesson.id
            if not topic_ids and sc.unmapped_intro:
                sc.intro = sc.unmapped_intro
            for f in ("title", "intro", "why_hint", "summary"):
                setattr(sc, f, _fill(getattr(sc, f), values))
            if sc.sticker:
                sc.sticker.title = _fill(sc.sticker.title, values)
            for a in sc.activities:
                a.title, a.ask = _fill(a.title, values), _fill(a.ask, values)
                a.entry.label, a.entry.sub = _fill(a.entry.label, values), _fill(a.entry.sub, values)
                for c in a.cards:
                    c.title, c.text, c.say = _fill(c.title, values), _fill(c.text, values), _fill(c.say, values)
        if topic_ids:
            sc.unmapped_title = sc.unmapped_ask = None
            if sc.free_ask is not None:
                sc.free_ask.label, sc.free_ask.sub = _fill(sc.free_ask.label, values), _fill(sc.free_ask.sub, values)
        else:
            sc.free_ask = None
            for e in (sc.unmapped_title, sc.unmapped_ask):
                if e is not None:
                    e.label, e.sub = _fill(e.label, values), _fill(e.sub, values)
        sc.style = sc.style or profile.scene_style or "kid"
        sc.title = sc.title or lesson.label()
        kept: list[SceneActivity] = []
        for a in sc.activities:
            need = ACTIVITY_MODALITY.get(a.kind)
            if need and need not in profile.modalities:
                continue
            if not topic_ids:
                continue
            a.topic = a.topic or topic_ids[0]
            if sc.default and not self._default_activity_ok(a, pid):
                continue
            if a.kind == "code" and not sc.default and not self.has_labs(a.topic, pid):
                continue  # 专属场景写了"写代码"，但这个知识点没有本学段能用的编程题：不放入口
            kept.append(a)
        sc.activities = kept
        if sc.free_ask is not None and any(a.entry.overlaps(sc.free_ask) for a in kept):
            sc.free_ask = None  # 那块地方有活动入口了（例如有演示的课，黑板上是"看动画"）
        # 学习资料：学段开了 material 的已收录课都有（场景 yaml 自己写了 material 活动就只补面板文案）
        mats = sc.materials or (self.default_scenes.get(sc.style).materials if self.default_scenes.get(sc.style) else None)
        if topic_ids and "material" in profile.modalities and mats is not None:
            m = mats.for_profile(pid, values)
            own_mat = next((a for a in kept if a.kind == "material"), None)
            if own_mat is None:
                own_mat = SceneActivity(id=m.id, kind="material", topic=topic_ids[0], entry=m.entry, title=m.title)
                if sc.activity(m.id) is None:
                    kept.append(own_mat)
            own_mat.panel = m.panel()
        sc.materials = None
        return sc

    # ------------------------------------------------------------ 学习资料 / 教学视频
    def material_dir(self, textbook_id: str, lesson_id: str) -> Path | None:
        """materials/<教材>/<课>/（id 不合法 → None；目录不一定存在）。"""
        if not (_SCENE_ID.match(textbook_id or "") and _SCENE_ID.match(lesson_id or "")):
            return None
        return self.dir / "materials" / textbook_id / lesson_id

    def lesson_materials(self, textbook_id: str, lesson_id: str) -> dict[str, dict]:
        """预生成的学习资料 {kind: 条目}（只收文件在的）。条目 = materials.json 里的 {title, subtitle, format, format_name,
        filename（下载名）, pages, size_bytes, sections[{heading, bullets, notes}], brief, preview?[图片文件名]}，
        并带实际的 path、size_bytes 和 version。"""
        d = self.material_dir(textbook_id, lesson_id)
        if d is None or not (d / "materials.json").is_file():
            return {}
        try:
            raw = json.loads((d / "materials.json").read_text(encoding="utf-8")) or {}
        except (OSError, ValueError):
            return {}
        items = raw.get("items") if isinstance(raw, dict) else None
        if not isinstance(items, dict):
            return {}
        out: dict[str, dict] = {}
        for kind, item in items.items():
            if kind not in MATERIAL_FILES or not isinstance(item, dict):
                continue
            f = d / MATERIAL_FILES[kind]
            try:
                info = f.stat()
            except OSError:
                continue
            if not stat.S_ISREG(info.st_mode):
                continue
            version_input = json.dumps([item, info.st_mtime_ns, info.st_size], sort_keys=True)
            version = hashlib.sha256(version_input.encode("utf-8")).hexdigest()[:16]
            out[kind] = {**item, "path": f, "size_bytes": info.st_size, "version": version}
        return out

    def videos_for(self, topic_ids: list[str], profile_id: str) -> list[Video]:
        """本课知识点 ∩ 视频 topics、本学段可见、mp4 文件在的教学视频（按 index.yaml 顺序）。"""
        want = set(topic_ids)
        out = []
        for v in self.videos:
            if v.profiles and profile_id not in v.profiles:
                continue
            if not want.intersection(v.topics):
                continue
            if (self.dir / "videos" / v.file).is_file():
                out.append(v)
        return out

    def _default_activity_ok(self, a: SceneActivity, profile_id: str) -> bool:
        """通用场景里这个活动有没有预制内容可出（没有就不放这个入口）。会就地把 play 的 game 补成找到的配置 id。"""
        t = self.topic(a.topic)
        if t is None:
            return False
        if a.kind == "animation":
            return bool(a.prebuilt) or bool(self.demos_for(t, profile_id))
        if a.kind == "story":
            return (self.dir / "stories" / (a.story or f"{t.id}.{profile_id}") / "story.json").is_file()
        if a.kind == "play":
            if a.game and self.game_config(t.id, profile_id, a.game, a.config) is not None:
                return True
            files = self.game_files(t.id, profile_id)
            if not files:
                return False
            a.game, a.config = files[0], None
            return True
        if a.kind == "code":
            return self.has_labs(t.id, profile_id)
        return True

    def has_labs(self, topic_id: str | None, profile_id: str | None = None) -> bool:
        """这个知识点有没有这个学段能用的编程题（labs/<topic>/*.yaml，题目 profiles 没写或包含该学段；读不了的题不算）。"""
        d = self.dir / "labs" / (topic_id or "")
        if not topic_id or not _SCENE_ID.match(topic_id) or not d.is_dir() or not any(d.glob("*.yaml")):
            return False
        files = sorted(d.glob("*.yaml"))
        sig = tuple((f.name, f.stat().st_mtime_ns) for f in files)
        key = (str(d), profile_id or "")
        hit = _HAS_LABS_CACHE.get(key)
        if hit is not None and hit[0] == sig:
            return hit[1]
        from ..agent import labbank  # 编程题 schema 归 agent/labbank 管

        ok = bool(labbank.load_labs(self.dir, topic_id, profile_id))
        _HAS_LABS_CACHE[key] = (sig, ok)
        return ok

    def game_files(self, topic_id: str | None, profile_id: str | None, game: str | None = None) -> list[str]:
        """games/<topic>.<profile>.<game>.yaml 里的 game id（按文件名排序）；topic / profile 为 None 时不限。"""
        d = self.dir / "games"
        if not d.is_dir():
            return []
        out = []
        for f in sorted(d.glob("*.yaml")):
            parts = f.stem.split(".")
            if len(parts) != 3:
                continue
            if (topic_id is None or parts[0] == topic_id) and (profile_id is None or parts[1] == profile_id) and (
                game is None or parts[2] == game
            ):
                out.append(parts[2])
        return out

    def game_config(
        self, topic_id: str, profile_id: str, game: str, inline: dict | None = None,
    ) -> tuple[str, dict] | None:
        """小游戏 (模板名, 配置)：games/<topic>.<profile>.<game>.yaml（`template` + `config`；没写 template = game）；
        没有这个文件时，game 是模板名且活动里内联了 config 就用内联的。都没有返回 None。"""
        if not (_SCENE_ID.match(game or "") and _SCENE_ID.match(topic_id or "") and _SCENE_ID.match(profile_id or "")):
            return None
        f = self.dir / "games" / f"{topic_id}.{profile_id}.{game}.yaml"
        if f.is_file():
            try:
                data = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
            except yaml.YAMLError:
                return None
            if not isinstance(data, dict):
                return None
            tmpl = str(data.get("template") or game)
            cfg = data.get("config") if isinstance(data.get("config"), dict) else {k: v for k, v in data.items() if k != "template"}
            return tmpl, dict(cfg)
        if inline is not None:
            return game, dict(inline)
        return None

    def story_dir(self, story_id: str) -> Path | None:
        """预生成绘本目录 stories/<story_id>/（有 story.json 才算）。"""
        if not _SCENE_ID.match((story_id or "").replace(".", "_")):
            return None
        d = self.dir / "stories" / story_id
        return d if (d / "story.json").is_file() else None

    def asset_path(self, rel: str) -> Path:
        """GET /api/pack/{pack}/asset/{rel} 用：rel 相对课程包根，只许 scenes/ stories/ games/ 下的图片 / 音频；
        越界（..、绝对路径、软链接指出包外）或扩展名不对 → ValueError。文件不一定存在（调用方再查 is_file）。"""
        p = _safe_rel(rel, "素材路径")
        if p.split("/", 1)[0] not in ASSET_ROOTS or "/" not in p:
            raise ValueError(f"素材路径只能在 {'/'.join(ASSET_ROOTS)} 下：{rel!r}")
        if not p.lower().endswith(ASSET_EXTS):
            raise ValueError(f"素材只能是 {'/'.join(ASSET_EXTS)}：{rel!r}")
        root = self.dir.resolve()
        full = (self.dir / p).resolve()
        if root not in full.parents:
            raise ValueError(f"素材路径越界：{rel!r}")
        return full

    def asset_url(self, rel: str | None) -> str | None:
        """课程包相对路径 → 站内 URL（/api/pack/<id>/asset/<rel>）。"""
        return f"/api/pack/{self.id}/asset/{rel}" if rel else None

    def voice_path(self, sha1: str) -> Path | None:
        """预合成配音 voice/<sha1>.mp3（sha1 = 40 位小写十六进制，否则 None；文件不一定存在）。"""
        s = (sha1 or "").strip().lower()
        if not _SHA1.match(s):
            return None
        return self.dir / "voice" / f"{s}.mp3"

    def voice_by_text(self, text: str) -> str | None:
        """按台词原文在 voice/index.json（{sha1: {text, seconds}}）里找已合成的 sha1（文件要在）；找不到 None。"""
        if self._voice_index is None:
            idx: dict[str, str] = {}
            f = self.dir / "voice" / "index.json"
            if f.is_file():
                try:
                    import json

                    data = json.loads(f.read_text(encoding="utf-8")) or {}
                    for k, v in data.items():
                        t = v.get("text") if isinstance(v, dict) else None
                        if isinstance(t, str) and _SHA1.match(str(k)) and (self.dir / "voice" / f"{k}.mp3").is_file():
                            idx.setdefault(t.strip(), str(k))
                except Exception as e:  # noqa: BLE001
                    log.warning("课程包 %s 的 voice/index.json 读不了：%s", self.id, e)
            self._voice_index = idx
        return self._voice_index.get((text or "").strip())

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


def _load_scenes(pack_id: str, pack_dir: Path) -> tuple[dict, dict, dict]:
    """读 scenes/：(教材 → 课 → Scene, 教材 → 单元 → UnitMap, 画风 → 通用 Scene)。格式错误汇总后抛 ValueError；
    语义校验（图片、课、知识点、引用）在 Pack._scene_problems。以 _ 开头的目录（如 _defaults/ 放通用场景的图）不当教材。"""
    root = pack_dir / "scenes"
    scenes: dict[str, dict[str, Scene]] = {}
    maps: dict[str, dict[str, UnitMap]] = {}
    defaults: dict[str, Scene] = {}
    if not root.is_dir():
        return scenes, maps, defaults
    problems: list[str] = []

    def read(f: Path) -> Any:
        return yaml.safe_load(f.read_text(encoding="utf-8")) or {}

    dflt = root / "_defaults.yaml"
    if dflt.is_file():
        try:
            raw = read(dflt)
            if not isinstance(raw, dict):
                raise ValueError("顶层应是 {kid: 场景, teen: 场景}")
            for style, body in raw.items():
                try:
                    sc = Scene(**(body or {}), base="scenes")
                    sc.style = sc.style or str(style)
                    defaults[str(style)] = sc
                except Exception as e:  # noqa: BLE001
                    problems.append(f"scenes/_defaults.yaml 的 {style}：{e}")
        except Exception as e:  # noqa: BLE001
            problems.append(f"scenes/_defaults.yaml 读取 / 格式错误：{e}")
    for d in sorted(p for p in root.iterdir() if p.is_dir() and not p.name.startswith(("_", "."))):
        base = f"scenes/{d.name}"
        for f in sorted((d / "lessons").glob("*.yaml")) if (d / "lessons").is_dir() else []:
            try:
                sc = Scene(**read(f), base=base, textbook=d.name, lesson=f.stem)
                scenes.setdefault(d.name, {})[f.stem] = sc
            except Exception as e:  # noqa: BLE001
                problems.append(f"{base}/lessons/{f.name} 读取 / 格式错误：{e}")
        for f in sorted((d / "maps").glob("*.yaml")) if (d / "maps").is_dir() else []:
            try:
                m = UnitMap(**read(f), base=base, textbook=d.name, unit=f.stem)
                if m.image:
                    m.image = _safe_rel(m.image, "image")
                maps.setdefault(d.name, {})[f.stem] = m
            except Exception as e:  # noqa: BLE001
                problems.append(f"{base}/maps/{f.name} 读取 / 格式错误：{e}")
    if problems:
        raise ValueError(f"课程包 {pack_id} 的场景有问题（{len(problems)} 处）：\n- " + "\n- ".join(problems))
    return scenes, maps, defaults


def _load_videos(pack_id: str, pack_dir: Path) -> list[dict]:
    """videos/index.yaml → [{id, title, summary, topics, profiles, file, poster, duration_s}]（缺失 / 空 = 没有视频）。
    字段校验在 Video，知识点 / 学段 / 封面校验在 Pack._validate。"""
    f = pack_dir / "videos" / "index.yaml"
    if not f.is_file():
        return []
    try:
        raw = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as e:
        raise ValueError(f"课程包 {pack_id} 的 videos/index.yaml 格式错误：{e}") from e
    items = raw.get("videos") if isinstance(raw, dict) else raw
    if items is None:
        return []
    if not isinstance(items, list):
        raise ValueError(f"课程包 {pack_id} 的 videos/index.yaml 应是 videos: [...]")
    return [x for x in items if isinstance(x, dict)]


def load_pack(pack_id: str, base_dir: Path | None = None) -> Pack:
    """读 packs/<pack_id>/ 并校验（不缓存；业务代码用 get_pack）。"""
    base = base_dir or packs_dir()
    pack_dir = base / pack_id
    meta = yaml.safe_load((pack_dir / "pack.yaml").read_text(encoding="utf-8"))
    syllabus_path = pack_dir / "syllabus.yaml"
    chapters = yaml.safe_load(syllabus_path.read_text(encoding="utf-8")) if syllabus_path.exists() else []
    profile_ids = [str(p.get("id")) for p in (meta.get("profiles") or []) if isinstance(p, dict)]
    textbooks = _load_textbooks(str(meta.get("id") or pack_id), pack_dir, base, profile_ids)
    scenes, unit_maps, default_scenes = _load_scenes(str(meta.get("id") or pack_id), pack_dir)
    videos = _load_videos(str(meta.get("id") or pack_id), pack_dir)
    pack = Pack(
        **meta, chapters=chapters or [], dir=pack_dir, textbooks=textbooks,
        scenes=scenes, unit_maps=unit_maps, default_scenes=default_scenes, videos=videos,
    )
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
    hidden: bool = False   # 隐藏学段：照常加载，但目录接口不返回、不能被新选（见顶部 docstring）

    _g = field_validator("grades", mode="before")(classmethod(lambda cls, v: _as_str(v)))


class CatalogDefault(BaseModel):
    stage: str | None = None
    textbook: str | None = None


class Catalog(BaseModel):
    stages: list[Stage] = Field(default_factory=list)
    default: CatalogDefault = Field(default_factory=CatalogDefault)
    problems: list[str] = Field(default_factory=list)    # 非严格模式下被丢掉的学段 / 教材及原因

    def stage(self, stage_id: str | None) -> Stage | None:
        """按 id 找学段（含隐藏学段）。"""
        return next((s for s in self.stages if s.id == (stage_id or "").strip()), None)

    def visible_stages(self) -> list[Stage]:
        """对外露出的学段（去掉 hidden 的），GET /api/catalog 用。"""
        return [s for s in self.stages if not s.hidden]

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
    visible = [s for s in stages if not s.hidden]
    st = next((s for s in visible if s.id == default.stage), None)
    if default.stage and st is None:
        problems.append(f"default.stage {default.stage} 不可用（不存在或是隐藏学段）")
    st = st or (visible[0] if visible else None)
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
