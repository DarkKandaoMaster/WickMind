"""编程题库：加载 / 校验 / 抽题（方案 §4.6）。

题库文件 ``packs/<pack>/labs/<topic_id>/<lab_id>.yaml``，字段：

| 字段           | 必填 | 说明 |
|----------------|------|------|
| id             | 是   | 全局唯一，小写字母 / 数字 / 连字符；学习事件 code_result 的 payload.lab_id |
| topic          | 是   | 与所在目录名一致 |
| title          | 是   | 题目标题 |
| mode           | 是   | complete 补全 / fix 改错 / write 从零写 |
| lang           | 是   | 主语言 c / cpp / py（教材代码用了 & 引用参数、new、cout，默认 cpp）；python / c++ 等写法会归一 |
| source         | 否   | 来源（"教材算法 5.1 改编"） |
| goal           | 是   | 题面：做什么、输入格式、输出格式（各语言共用） |
| starter        | 是   | 主语言的起始代码 |
| solution       | 是   | 主语言的参考答案（完整可编译）；只存服务端，不下发前端 |
| tests          | 是   | [{name, stdin, expected?, hidden?}]；expected 生成产物时以主语言参考答案真跑的结果为准 |
| compare        | 否   | exact / trim（默认）/ tokens |
| hints          | 否   | 主语言的提示，最多 2 条，用完才出"看参考答案" |
| time_limit_ms  | 否   | 每个用例的墙钟上限（不超过 settings [coderun] run_timeout_s；Python 再乘 python_time_factor） |
| variants       | 否   | 其它语言版本 {c / cpp / py: {starter, solution, hints?}}（三语言契约 §1） |
| profiles       | 否   | 限定学段（profile id 列表，例 [p4]）；不写 = 该知识点所有学段都能用（``for_profile`` 过滤；verify_labs 核对 profile 存在） |

``variants``：键 ∈ c / cpp / py（python / c++ 等写法归一），不能与主语言 lang 相同，每种语言最多一次；
每个版本必须有 starter / solution，hints 可省（省略 = 用顶层 hints，最多 2 条）。
goal / tests / compare / time_limit_ms 各语言共用：同一组 stdin、同一份 expected（以主语言 solution 真跑为准），
每个版本的 solution 跑出来必须按 compare 与之一致（codelab 生成器出题时验证，不一致就丢掉该语言；verify_labs 报错）。
``lab.langs()`` = [主语言, *variants]；``lab.variant(lang)`` = {starter, solution, hints}（主语言也能取）。

模型兜底出的题走同一个 ``Lab`` 校验（id 由服务端生成 ``gen-xxxxxxxx``，topic 由调用方补；模型只出主语言，没有 variants）。
"""

from __future__ import annotations

import logging
import random
import re
import uuid
from collections.abc import Iterable
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

log = logging.getLogger("wickmind.labbank")

MODES = ("complete", "fix", "write")
COMPARES = ("exact", "trim", "tokens")
LANGS = ("c", "cpp", "py")
MAX_HINTS = 2
_LANG_ALIASES = {"c++": "cpp", "cxx": "cpp", "cc": "cpp", "python": "py", "python3": "py", "py3": "py"}


def norm_lang(v) -> str:
    """题库里的语言写法 → c / cpp / py（不认识的原样返回，交给校验报错）。"""
    s = str(v or "").strip().lower()
    return _LANG_ALIASES.get(s, s)


def _clean_hints(v):
    if v is None:
        return None
    if isinstance(v, str):
        v = [v]
    return [str(h).strip() for h in v if str(h).strip()]
_LAB_ID = re.compile(r"^[a-z0-9][a-z0-9\-]*$")
_TOPIC_ID = re.compile(r"^[A-Za-z0-9_.\-]+$")


class LabError(ValueError):
    """编程题文件 / 题目不合法。消息里带文件名与题 id。"""


class LabTest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    stdin: str = ""
    expected: str | None = None
    hidden: bool = False

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = str(v).strip()
        if not v:
            raise ValueError("用例 name 为空")
        return v

    @field_validator("stdin", mode="before")
    @classmethod
    def _stdin(cls, v):
        if v is None:
            return ""
        if isinstance(v, (int, float)):
            return str(v)
        return v

    @field_validator("expected", mode="before")
    @classmethod
    def _expected(cls, v):
        if isinstance(v, (int, float)):
            return str(v)
        return v


class LabVariant(BaseModel):
    """一道题的其它语言版本（starter / solution 必填，hints 省略 = 用顶层 hints）。"""

    model_config = ConfigDict(extra="forbid")
    starter: str
    solution: str
    hints: list[str] | None = None

    @field_validator("starter", "solution")
    @classmethod
    def _nonempty(cls, v: str) -> str:
        if not str(v).strip():
            raise ValueError("不能为空")
        return v

    @field_validator("hints", mode="before")
    @classmethod
    def _hints(cls, v):
        return _clean_hints(v)

    @field_validator("hints")
    @classmethod
    def _hints_max(cls, v: list[str] | None) -> list[str] | None:
        if v is not None and len(v) > MAX_HINTS:
            raise ValueError(f"hints 最多 {MAX_HINTS} 条")
        return v


class Lab(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    topic: str
    title: str
    mode: Literal["complete", "fix", "write"] = "complete"
    lang: Literal["c", "cpp", "py"] = "cpp"
    source: str = ""
    goal: str
    starter: str
    solution: str
    tests: list[LabTest]
    compare: Literal["exact", "trim", "tokens"] = "trim"
    hints: list[str] = Field(default_factory=list)
    time_limit_ms: int | None = None
    variants: dict[Literal["c", "cpp", "py"], LabVariant] = Field(default_factory=dict)
    profiles: list[str] = Field(default_factory=list)

    @field_validator("profiles", mode="before")
    @classmethod
    def _profiles(cls, v):
        if v is None:
            return []
        if isinstance(v, str):
            v = [v]
        if not isinstance(v, list):
            raise ValueError("profiles 应是 profile id 的列表")
        out = [str(x).strip() for x in v if str(x).strip()]
        if len(out) != len(set(out)):
            raise ValueError(f"profiles 有重复：{out}")
        return out

    def for_profile(self, profile_id: str | None) -> bool:
        """这道题给不给这个学段用（没写 profiles = 都给；profile_id 为空也给）。"""
        return not self.profiles or not profile_id or profile_id in self.profiles

    @field_validator("id")
    @classmethod
    def _id(cls, v: str) -> str:
        if not _LAB_ID.match(v or ""):
            raise ValueError(f"id 只能是小写字母、数字和连字符，实际 {v!r}")
        return v

    @field_validator("lang", mode="before")
    @classmethod
    def _lang(cls, v):
        return norm_lang(v or "cpp")

    @field_validator("variants", mode="before")
    @classmethod
    def _variants(cls, v):
        if v is None:
            return {}
        if not isinstance(v, dict):
            raise ValueError("variants 应是 {语言: {starter, solution, hints?}} 的表")
        out: dict = {}
        for k, val in v.items():
            lang = norm_lang(k)
            if lang not in LANGS:
                raise ValueError(f"variants 的语言只能是 c / cpp / py，实际 {k!r}")
            if lang in out:
                raise ValueError(f"variants 里语言 {lang} 出现了不止一次")
            out[lang] = val
        return out

    @field_validator("title", "goal", "starter", "solution")
    @classmethod
    def _nonempty(cls, v: str) -> str:
        if not str(v).strip():
            raise ValueError("不能为空")
        return v

    @field_validator("hints", mode="before")
    @classmethod
    def _hints(cls, v):
        return _clean_hints(v) or []

    @field_validator("hints")
    @classmethod
    def _hints_max(cls, v: list[str]) -> list[str]:
        if len(v) > MAX_HINTS:
            raise ValueError(f"hints 最多 {MAX_HINTS} 条")
        return v

    @field_validator("time_limit_ms")
    @classmethod
    def _tl(cls, v: int | None) -> int | None:
        if v is not None and v <= 0:
            raise ValueError("time_limit_ms 必须是正整数")
        return v

    @model_validator(mode="after")
    def _tests(self):
        if not self.tests:
            raise ValueError("tests 至少一个用例")
        names = [t.name for t in self.tests]
        if len(names) != len(set(names)):
            raise ValueError(f"用例 name 重复：{names}")
        if all(t.hidden for t in self.tests):
            raise ValueError("至少要有一个非隐藏用例")
        if self.lang in self.variants:
            raise ValueError(f"variants 里不能再写主语言 {self.lang}（主语言的代码写在顶层 starter / solution）")
        return self

    def tests_dicts(self) -> list[dict]:
        return [t.model_dump() for t in self.tests]

    def langs(self) -> list[str]:
        """本题有的语言：主语言在前，其余按 variants 的书写顺序。"""
        return [self.lang, *[x for x in self.variants if x != self.lang]]

    def variant(self, lang: str) -> dict | None:
        """某种语言的 {starter, solution, hints}（hints 省略时用顶层的）；没有这种语言返回 None。"""
        lang = norm_lang(lang)
        if lang == self.lang:
            return {"starter": self.starter, "solution": self.solution, "hints": list(self.hints)}
        v = self.variants.get(lang)  # type: ignore[call-overload]
        if v is None:
            return None
        return {"starter": v.starter, "solution": v.solution, "hints": list(v.hints if v.hints is not None else self.hints)}


def _fmt_errors(e: ValidationError) -> str:
    out = []
    for err in e.errors():
        loc = ".".join(str(x) for x in err.get("loc") or ()) or "（整题）"
        out.append(f"{loc}：{err.get('msg')}")
    return "；".join(out)


def validate_lab(raw: dict, *, where: str = "") -> Lab:
    """校验一道题（题库 yaml 或模型输出的 JSON）。不合法抛 LabError。"""
    if not isinstance(raw, dict):
        raise LabError(f"{where}：题目应是一个表 / 对象")
    try:
        return Lab.model_validate(raw)
    except ValidationError as e:
        rid = raw.get("id") or "?"
        raise LabError(f"{where} 题 {rid}：{_fmt_errors(e)}") from None


def labs_dir(pack_dir: Path | str) -> Path:
    return Path(pack_dir) / "labs"


class UniqueKeyLoader(yaml.SafeLoader):
    """同一个表里键重复就报错（yaml.safe_load 默认静默取最后一个；variants 里同一种语言写两次要能查出来）。"""


def _construct_mapping(loader: UniqueKeyLoader, node, deep: bool = False):
    seen: set = set()
    for key_node, _ in node.value:
        key = loader.construct_object(key_node, deep=deep)
        try:
            dup = key in seen
        except TypeError:
            continue
        if dup:
            raise yaml.constructor.ConstructorError(
                None, None, f"键 {key!r} 重复（第 {key_node.start_mark.line + 1} 行）", key_node.start_mark
            )
        seen.add(key)
    return loader.construct_mapping(node, deep=deep)


UniqueKeyLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_mapping)


def load_yaml(text: str):
    """读题库 yaml（键重复报 yaml.YAMLError）。"""
    return yaml.load(text, Loader=UniqueKeyLoader)  # noqa: S506 —— SafeLoader 子类


def load_file(path: Path | str) -> Lab:
    path = Path(path)
    where = f"{path.parent.name}/{path.name}"
    try:
        data = load_yaml(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        raise LabError(f"{where}：YAML 语法错误：{e}") from None
    lab = validate_lab(data, where=where)
    if lab.topic != path.parent.name:
        raise LabError(f"{where}：topic {lab.topic!r} 与所在目录 {path.parent.name!r} 不一致")
    return lab


def load_labs(pack_dir: Path | str, topic_id: str | None, profile_id: str | None = None) -> list[Lab]:
    """读 ``<pack_dir>/labs/<topic_id>/*.yaml``（按文件名排序）；目录不存在返回 []。
    给了 profile_id 时只留这个学段能用的题（题目 ``profiles`` 没写或包含它）。

    单个文件不合法时记日志并跳过（不让一道坏题拖垮整个知识点的编程步骤；verify_labs 会把它找出来）。
    """
    if not topic_id or not _TOPIC_ID.match(topic_id):
        return []
    d = labs_dir(pack_dir) / topic_id
    if not d.is_dir():
        return []
    out: list[Lab] = []
    seen: set[str] = set()
    for p in sorted(d.glob("*.yaml")):
        try:
            lab = load_file(p)
        except LabError as e:
            log.warning("跳过不合法的编程题：%s", e)
            continue
        if lab.id in seen:
            log.warning("编程题 id 重复，跳过 %s", p)
            continue
        seen.add(lab.id)
        if lab.for_profile(profile_id):
            out.append(lab)
    return out


def order_by_syllabus(labs: list[Lab], preferred: Iterable[str] = ()) -> list[Lab]:
    """按 syllabus topic.labs 的顺序排（写在里面的在前，其余按文件名）。"""
    rank = {lid: i for i, lid in enumerate(preferred or ())}
    return sorted(labs, key=lambda lab: (rank.get(lab.id, len(rank)), lab.id))


def pick(
    labs: list[Lab],
    exclude_ids: Iterable[str] = (),
    mode: str | None = None,
    rng: random.Random | None = None,
    ordered: bool = True,
) -> Lab | None:
    """抽一道题：优先没通过过的（exclude_ids）且 mode 符合的。

    回退顺序：没通过 + mode 符合 → 没通过（任意 mode）→ mode 符合（通过过也行）→ 任意一道。
    ordered=True 时按 labs 的顺序取第一道（syllabus 里写的顺序 = 推荐顺序）；否则在候选里随机。
    labs 为空返回 None。
    """
    if not labs:
        return None
    excl = set(exclude_ids or ())
    want = mode if mode in MODES else None
    tiers = [
        [x for x in labs if x.id not in excl and (want is None or x.mode == want)],
        [x for x in labs if x.id not in excl],
        [x for x in labs if want is None or x.mode == want],
        list(labs),
    ]
    for cands in tiers:
        if cands:
            if ordered:
                return cands[0]
            return (rng or random.Random()).choice(cands)
    return None


def passed_lab_ids(db, user_id: str | None, pack, profile, topic=None) -> set[str]:
    """该用户（在该知识点）全部用例都通过过的编程题 id：code_result 事件 payload.lab_id 且 passed == total > 0。

    pack / profile / topic 可传 id 或对象；topic 为 None 时不限知识点。不知道是谁（user_id 空）就当没做过。
    """
    if not user_id:
        return set()
    from sqlalchemy import select

    from ..db.models import LearnerEvent
    from ..learner.service import owner

    def _id(x) -> str | None:
        return x if isinstance(x, str) or x is None else getattr(x, "id", None)

    stmt = select(LearnerEvent.payload).where(
        LearnerEvent.kind == "code_result",
        LearnerEvent.pack_id == _id(pack),
        LearnerEvent.profile_id == _id(profile),
        owner(LearnerEvent.user_id, user_id),
    )
    tid = _id(topic)
    if tid:
        stmt = stmt.where(LearnerEvent.topic_id == tid)
    out: set[str] = set()
    for payload in db.scalars(stmt):
        p = payload or {}
        lid = p.get("lab_id")
        try:
            passed, total = int(p.get("passed") or 0), int(p.get("total") or 0)
        except (TypeError, ValueError):
            continue
        if lid and total > 0 and passed == total:
            out.add(str(lid))
    return out


def new_id() -> str:
    """模型兜底出的题的 id。"""
    return f"gen-{uuid.uuid4().hex[:8]}"
