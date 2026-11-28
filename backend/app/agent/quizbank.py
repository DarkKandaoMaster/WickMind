"""练习题库：加载 / 校验 / 抽题 / 答案归一化与服务端重算。

题库文件 ``packs/<pack>/quiz_bank/<topic_id>.yaml``::

    topic: traversal-recursive
    items:
      - id: tr-in-01
        type: tree_order
        difficulty: 1
        tags: [simulate]
        source: 自编
        book_page: 148
        prompt: 按中序遍历的访问顺序依次点击结点。
        tree: "ABD##E##C#F##"
        order: in
        explanation: 中序 = 左子树 → 根 → 右子树……

题库 yaml 的字段名与模型补题输出的 JSON 字段名**完全一致**，两者走同一条 校验 → resolve → 渲染 / 判分 路径。

一、所有题型共有的字段
======================
| 字段          | 必填 | 说明 |
|---------------|------|------|
| id            | 题库必填 | 全局唯一（跨文件），字母 / 数字 / ``- _ .``；学习事件里记为 item_id。模型补的题由服务端生成 ``gen-xxxxxxxx`` |
| type          | 必填 | choice / truefalse / match / order / fill / tree_order / steps |
| difficulty    | 选填 | 1 基础 / 2 中等 / 3 提高，默认 2；抽题后按它从易到难排 |
| tags          | 选填 | 子集 of [concept 概念, trace 代码追踪, simulate 手工模拟, complexity 复杂度] |
| profiles      | 选填 | 只给这些学段（profile id）抽，如 [p2]；空 = 所有学段（多学段共用一个知识点时用，见 for_profile） |
| lessons       | 选填 | 专属哪几课：``["<textbook_id>/<lesson_id>", …]``，如 ``[ys-xxkj-g5/u5-1]``；空 = 本知识点的通用题。抽题按课分层：本课的题 → 通用题 → 同知识点别的课的题（见 by_lesson / pick_for_lesson）。verify_bank 核对教材与课存在、且该课映射了本知识点 |
| source        | 选填 | "自编" / "教材习题 5(2)" / "课件 p40" |
| book_page     | 选填 | 教材印刷页码：整数，或 "148-149" 这样的字符串；结算页显示"教材第 N 页"。模型补题不写 |
| prompt        | 视题型 | 题干 / 操作说明（match / order / tree_order / steps 用它当题干） |
| explanation   | 选填 | 解析（强烈建议写） |
| code          | 选填 | ``{lang: c, text: "..."}``：题干下方显示的代码块（等宽深色纸面）。lang 默认 c |
| tree          | 选填 | 扩展先序串（'#' = 空树，如 "ABD##E##C#F##"）：题干下方画 SVG 二叉树。tree_order 必填 |
| array         | 选填 | 列表（数字或字符串）：题干下方画一排格子（顺序存储、权值等）；derive: wpl 时它就是权值 |

二、各题型的专属字段
====================
choice 单选
  question: 题干；options: [2～6 个选项]；answer: 正确选项下标（从 0 起；也可写字母 "B"）
truefalse 判断
  statement: 陈述句；answer: true / false
match 连线
  prompt；pairs: [[左, 右], …] 至少 2 对
order 排序
  prompt；steps: [按正确顺序的步骤…] 至少 3 步
fill 填空
  question（或 prompt）：题干；answers: [可接受答案…]（非空，数字也行）；
  normalize: nospace（默认）| exact | number | seq | set（见下）；
  derive（选填）: 由 tree / array 算出答案，写了就以计算结果为准（见下）；
  verify: run + stdin（选填，代码追踪题）：verify_bank 用 C 运行器真跑 code，核对 answers[0]（P1-4 接入前只打印"待校验"）
tree_order 点结点
  prompt；tree（必填）；order: pre | in | post | level；
  answer（选填，结点序列，如 "DBEACF" 或 [D, B, …]）：写了 verify_bank 会与重算结果比对；运行时一律用服务端重算的序列
steps 手工模拟（多行填空表）
  prompt；可选 tree / array / code；rows: [{label: "第 1 次出栈后栈内", answer: "A B"}, …] 至少 1 行；
  normalize（整题默认，默认 nospace）；行内也可写 normalize 覆盖；行内 derive 同 fill；
  行内 answer 也可以写成列表（多个可接受答案）。逐行判，按行给分。

三、normalize 归一化（服务端与 quiz.html 里的 JS 是同一套规则，改一处要同步另一处）
================================================================================
- nospace（默认）：全角转半角（NFKC）、大小写不敏感、去掉所有空白。
- exact：只去首尾空白，区分大小写。
- number：按数值比较（"3" = "3.0" = "３"）；不是数字时退回 nospace。
- seq：结点序列，去掉空白和分隔符（, ; 、 → -> => > |），大小写不敏感："A B D" = "A,B,D" = "A→B→D" = "abd"。
  只适合结点名是单个字符的序列。
- set：集合（无序去重）：按分隔符（空白 , ; 、 |）切开；没有分隔符时按单个字符切。"D,E,F" = "F E D" = "FED"。

四、derive（答案由服务端算，不信手写 / 模型写的答案）
=====================================================
pre / in / post / level → 该遍历序列（以空格连接，归一化自动用 seq）；depth 深度；nodes 结点数；leaves 叶子数（这三种归一化自动用 number）；
wpl → 以 array 为权值的哈夫曼树带权路径长度（number）。pre～leaves 需要 tree，wpl 需要 array。

五、resolve 之后（发给前端的配置）多出的字段
==========================================
- fill：``accept``（归一化后的可接受答案）、``normalize``；
- tree_order：``answer``（标准序列，列表）；
- steps：每行 ``accept``、``normalize``；
- 去掉 verify / stdin / derive。
"""

from __future__ import annotations

import logging
import random
import re
import unicodedata
import uuid
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from ..ds import tree as dstree

log = logging.getLogger("wickmind.quizbank")

TYPES = ("choice", "truefalse", "match", "order", "fill", "tree_order", "steps")
TAGS = ("concept", "trace", "simulate", "complexity")
NORMALIZE_MODES = ("nospace", "exact", "number", "seq", "set")
ORDERS = ("pre", "in", "post", "level")
DERIVES = ("pre", "in", "post", "level", "depth", "nodes", "leaves", "wpl")
_DERIVE_MODE = {"pre": "seq", "in": "seq", "post": "seq", "level": "seq",
                "depth": "number", "nodes": "number", "leaves": "number", "wpl": "number"}
_ID_RE = re.compile(r"^[A-Za-z0-9_.\-]+$")
_LESSON_RE = re.compile(r"^[A-Za-z0-9_.\-]+/[A-Za-z0-9_.\-]+$")

# 每种题型允许出现的字段（题库严格模式下多余字段报错，防止拼错字段名）
_COMMON = {"id", "type", "difficulty", "tags", "source", "book_page", "prompt", "explanation", "code", "tree", "array", "profiles",
           "lessons"}
_FIELDS: dict[str, set[str]] = {
    "choice": {"question", "options", "answer"},
    "truefalse": {"statement", "answer"},
    "match": {"pairs"},
    "order": {"steps"},
    "fill": {"question", "answers", "normalize", "derive", "verify", "stdin"},
    "tree_order": {"order", "answer"},
    "steps": {"rows", "normalize"},
}


class BankError(ValueError):
    """题库文件 / 题目不合法。消息里带文件名与题 id。"""


# ---------------------------------------------------------------- 归一化
_SEQ_STRIP = re.compile(r"->|=>|[\s,;、→>|]+")
_SET_SPLIT = re.compile(r"[\s,;、|]+")
_NUM_RE = re.compile(r"^[+-]?(\d+\.?\d*|\.\d+)(e[+-]?\d+)?$")


def _canon_number(v: float) -> str:
    v = float("%.10g" % v)
    if v.is_integer() and abs(v) < 1e15:
        return str(int(v))
    return repr(v)


def normalize_answer(text: Any, mode: str = "nospace") -> str:
    """把一个答案归一化成可直接比较的字符串（quiz.html 里的 JS `norm()` 与此一致）。"""
    s = "" if text is None else str(text)
    if mode == "exact":
        return s.strip()
    s = unicodedata.normalize("NFKC", s).lower()
    if mode == "number":
        t = re.sub(r"\s+", "", s)
        if _NUM_RE.match(t):
            return _canon_number(float(t))
        return t
    if mode == "seq":
        return _SEQ_STRIP.sub("", s)
    if mode == "set":
        t = s.strip()
        parts = [p for p in _SET_SPLIT.split(t) if p] if _SET_SPLIT.search(t) else list(t)
        return ",".join(sorted(set(parts)))
    return re.sub(r"\s+", "", s)  # nospace


# ---------------------------------------------------------------- 校验模型
class CodeBlock(BaseModel):
    model_config = ConfigDict(extra="ignore")
    lang: str = "c"
    text: str

    @field_validator("text")
    @classmethod
    def _nonempty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("code.text 为空")
        return v.rstrip("\n")


class StepRow(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str
    answer: Any = None
    normalize: str | None = None
    derive: str | None = None


class BankItem(BaseModel):
    """一道题（宽松：多余字段由 validate_item 在严格模式下另查）。"""

    model_config = ConfigDict(extra="allow")
    id: str = ""
    type: str
    difficulty: int = 2
    tags: list[str] = Field(default_factory=list)
    profiles: list[str] = Field(default_factory=list)   # 限定学段（profile id）；空 = 所有学段
    lessons: list[str] = Field(default_factory=list)    # 专属的课 "<textbook_id>/<lesson_id>"；空 = 本知识点通用题
    source: str = ""
    book_page: int | str | None = None
    prompt: str = ""
    explanation: str = ""
    code: CodeBlock | None = None
    tree: str | None = None
    array: list[int | float | str] | None = None
    # 各题型字段
    question: str = ""
    statement: str = ""
    options: list[str] | None = None
    answer: Any = None
    pairs: list[list[str]] | None = None
    steps: list[str] | None = None
    answers: list[Any] | None = None
    normalize: str | None = None
    derive: str | None = None
    verify: str | None = None
    stdin: str | None = None
    order: str | None = None
    rows: list[StepRow] | None = None

    @field_validator("difficulty")
    @classmethod
    def _diff(cls, v: int) -> int:
        if v not in (1, 2, 3):
            raise ValueError("difficulty 只能是 1 / 2 / 3")
        return v

    @field_validator("tags")
    @classmethod
    def _tags(cls, v: list[str]) -> list[str]:
        bad = [t for t in v if t not in TAGS]
        if bad:
            raise ValueError(f"未知 tags {bad}（只能是 {'/'.join(TAGS)}）")
        return list(dict.fromkeys(v))

    @field_validator("lessons", mode="before")
    @classmethod
    def _lessons(cls, v: Any) -> list[str]:
        if v is None:
            return []
        if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
            raise ValueError('lessons 应是字符串列表，如 ["ys-xxkj-g5/u5-1"]')
        out = [x.strip() for x in v]
        bad = [x for x in out if not _LESSON_RE.match(x)]
        if bad:
            raise ValueError(f"lessons 的格式应是 <textbook_id>/<lesson_id>：{bad}")
        return list(dict.fromkeys(out))

    @field_validator("tree")
    @classmethod
    def _tree(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = "".join(str(v).split())
        try:
            dstree.parse_preorder(v)
        except ValueError as e:
            raise ValueError(f"tree 不是合法的扩展先序串：{e}") from e
        return v

    @model_validator(mode="after")
    def _by_type(self):
        t = self.type
        if t not in TYPES:
            raise ValueError(f"未知题型 {t}（应为 {'/'.join(TYPES)}）")
        if self.normalize is not None and self.normalize not in NORMALIZE_MODES:
            raise ValueError(f"normalize 只能是 {'/'.join(NORMALIZE_MODES)}")
        if t == "choice":
            opts = [str(o) for o in self.options or [] if str(o).strip()]
            if not self.question.strip():
                raise ValueError("choice 缺 question")
            if not 2 <= len(opts) <= 6:
                raise ValueError("choice 需要 2～6 个选项")
            ans = self.answer
            if isinstance(ans, str) and len(ans.strip()) == 1 and ans.strip().upper() in "ABCDEF":
                ans = ord(ans.strip().upper()) - 65
            if isinstance(ans, bool) or not isinstance(ans, int) or not 0 <= ans < len(opts):
                raise ValueError("choice 的 answer 应是正确选项的下标（0 起）或字母")
            self.options, self.answer = opts, ans
        elif t == "truefalse":
            if not self.statement.strip():
                raise ValueError("truefalse 缺 statement")
            ans = self.answer
            if isinstance(ans, str):
                ans = {"true": True, "对": True, "正确": True, "false": False, "错": False, "错误": False}.get(ans.strip().lower(), ans)
            if not isinstance(ans, bool):
                raise ValueError("truefalse 的 answer 应是 true / false")
            self.answer = ans
        elif t == "match":
            pairs = [[str(p[0]), str(p[1])] for p in self.pairs or [] if isinstance(p, list) and len(p) == 2 and p[0] and p[1]]
            if len(pairs) < 2:
                raise ValueError("match 至少 2 对")
            self.pairs = pairs
        elif t == "order":
            steps = [str(s) for s in self.steps or [] if str(s).strip()]
            if len(steps) < 3:
                raise ValueError("order 至少 3 步")
            self.steps = steps
        elif t == "fill":
            if not (self.question.strip() or self.prompt.strip()):
                raise ValueError("fill 缺 question")
            if self.derive is not None:
                _check_derive(self.derive, self.tree, self.array)
            elif not [a for a in self.answers or [] if str(a).strip()]:
                raise ValueError("fill 的 answers 为空")
            if self.verify is not None and self.verify != "run":
                raise ValueError("verify 只能写 run")
            if self.verify == "run" and self.code is None:
                raise ValueError("verify: run 需要 code")
        elif t == "tree_order":
            if not self.tree:
                raise ValueError("tree_order 缺 tree")
            if self.order not in ORDERS:
                raise ValueError(f"tree_order 的 order 只能是 {'/'.join(ORDERS)}")
        elif t == "steps":
            if not self.prompt.strip():
                raise ValueError("steps 缺 prompt")
            if not self.rows:
                raise ValueError("steps 至少 1 行 rows")
            for k, r in enumerate(self.rows, start=1):
                if r.normalize is not None and r.normalize not in NORMALIZE_MODES:
                    raise ValueError(f"rows 第 {k} 行 normalize 不合法")
                if r.derive is not None:
                    _check_derive(r.derive, self.tree, self.array)
                elif not [a for a in _as_list(r.answer) if str(a).strip()]:
                    raise ValueError(f"rows 第 {k} 行 answer 为空")
        return self


def _check_derive(derive: str, tree: str | None, array: list | None) -> None:
    if derive not in DERIVES:
        raise ValueError(f"derive 只能是 {'/'.join(DERIVES)}")
    if derive == "wpl":
        if not array:
            raise ValueError("derive: wpl 需要 array（权值）")
    elif not tree:
        raise ValueError(f"derive: {derive} 需要 tree")


def _as_list(v: Any) -> list:
    if v is None:
        return []
    return list(v) if isinstance(v, (list, tuple)) else [v]


def _fmt_errors(e: ValidationError) -> str:
    parts = []
    for err in e.errors():
        loc = ".".join(str(x) for x in err.get("loc", ()) if x != "__root__")
        msg = str(err.get("msg", "")).removeprefix("Value error, ")
        parts.append(f"{loc}: {msg}" if loc else msg)
    return "；".join(parts)


def validate_item(raw: Any, *, strict: bool = True, where: str = "") -> dict:
    """校验一道题，返回规整后的 dict（不含未设置的空字段）。

    strict=True（题库）：id 必填且合法、不允许题型之外的字段；strict=False（模型补题）：id 可缺、多余字段丢掉。
    出错抛 BankError，消息带 where（文件名）与题 id。
    """
    if not isinstance(raw, dict):
        raise BankError(f"{where}：题目应是映射（key: value），得到 {type(raw).__name__}")
    iid = str(raw.get("id") or "").strip()
    label = f"{where} 题 {iid or '(无 id)'}".strip()
    if strict:
        if not iid:
            raise BankError(f"{label}：缺 id")
        if not _ID_RE.match(iid):
            raise BankError(f"{label}：id 只能用字母、数字和 - _ .")
        t = raw.get("type")
        if t in _FIELDS:
            extra = set(raw) - _COMMON - _FIELDS[t]
            if extra:
                raise BankError(f"{label}：{t} 题不认识的字段 {sorted(extra)}")
    else:
        raw = {k: v for k, v in raw.items() if k in _COMMON or k in _FIELDS.get(raw.get("type"), set())}
    try:
        item = BankItem.model_validate(raw)
    except ValidationError as e:
        raise BankError(f"{label}：{_fmt_errors(e)}") from None
    keep = _COMMON | _FIELDS[item.type]
    out = {k: v for k, v in item.model_dump(exclude_none=True).items() if k in keep}
    for k in ("prompt", "explanation", "source", "question", "statement"):
        if out.get(k) == "":
            out.pop(k)
    if item.type in ("fill", "steps"):
        out.setdefault("normalize", "nospace")
    if not iid:
        out["id"] = "gen-" + uuid.uuid4().hex[:8]
    else:
        out["id"] = iid
    return out


# ---------------------------------------------------------------- 加载
def bank_dir(pack_dir: Path | str) -> Path:
    return Path(pack_dir) / "quiz_bank"


def load_file(path: Path | str) -> tuple[str, list[dict]]:
    """读一个题库文件 → (topic, items)。任何错误抛 BankError（带文件名与题 id）。"""
    path = Path(path)
    name = path.name
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        raise BankError(f"{name}：YAML 语法错误：{e}") from None
    if not isinstance(data, dict):
        raise BankError(f"{name}：顶层应是 {{topic, items}}")
    topic = str(data.get("topic") or "").strip()
    if not topic:
        raise BankError(f"{name}：缺 topic")
    if topic != path.stem:
        raise BankError(f"{name}：topic {topic!r} 与文件名不一致（应为 {path.stem!r}）")
    raw_items = data.get("items")
    if not isinstance(raw_items, list):
        raise BankError(f"{name}：items 应是列表")
    items, seen = [], set()
    for raw in raw_items:
        it = validate_item(raw, strict=True, where=name)
        if it["id"] in seen:
            raise BankError(f"{name} 题 {it['id']}：id 在本文件内重复")
        seen.add(it["id"])
        items.append(it)
    return topic, items


def load_bank(pack_dir: Path | str, topic_id: str) -> list[dict]:
    """读 ``<pack_dir>/quiz_bank/<topic_id>.yaml``；文件不存在返回 []，内容不合法抛 BankError。"""
    if not topic_id or not _ID_RE.match(topic_id):
        return []
    path = bank_dir(pack_dir) / f"{topic_id}.yaml"
    if not path.is_file():
        return []
    return load_file(path)[1]


# ---------------------------------------------------------------- 抽题
def for_profile(items: list[dict], profile_id: str | None) -> list[dict]:
    """按题目的 profiles 过滤：空 = 所有学段都能用；profile_id 为 None 不过滤。"""
    if profile_id is None:
        return list(items)
    return [it for it in items if not it.get("profiles") or profile_id in it["profiles"]]


def lesson_key(textbook_id: str | None, lesson_id: str | None) -> str | None:
    """题目 lessons 字段里一课的写法 "<textbook_id>/<lesson_id>"；缺一个就 None（= 不按课分层）。"""
    tb, ls = (textbook_id or "").strip(), (lesson_id or "").strip()
    return f"{tb}/{ls}" if tb and ls else None


def lesson_tier(item: dict, lesson: str | None) -> int:
    """0 = 本课的题（lessons 含本课）；1 = 通用题（没有 lessons）；2 = 同知识点别的课的题。lesson 为 None 时一律 1。"""
    tagged = item.get("lessons") or []
    if not tagged:
        return 1
    if lesson is None:
        return 1
    return 0 if lesson in tagged else 2


def by_lesson(items: list[dict], lesson: str | None) -> list[list[dict]]:
    """按课分三层 [本课, 通用, 别的课]（层内保持原顺序）。lesson 为 None（没有课的上下文）：只有一层，全部题平等。"""
    if lesson is None:
        return [list(items)]
    tiers: list[list[dict]] = [[], [], []]
    for it in items:
        tiers[lesson_tier(it, lesson)].append(it)
    return tiers


def pick_for_lesson(
    items: list[dict],
    n: int,
    lesson: str | None,
    exclude_ids: Iterable[str] = (),
    tags: Iterable[str] | None = None,
    rng: random.Random | None = None,
) -> list[dict]:
    """按课分层抽至多 n 道没做过的题：先本课的题，不够再通用题，再不够同知识点别的课的题（每层内部仍按 pick 的 tag 混搭）。
    items 应已按学段过滤（for_profile）。结果按层的先后排（调用方再按难度排）；够不够由调用方判断。"""
    rng = rng or random.Random()
    out: list[dict] = []
    used = set(exclude_ids or ())
    for tier in by_lesson(items, lesson):
        if len(out) >= n:
            break
        got = pick(tier, n - len(out), used, tags=tags, difficulty_spread=False, rng=rng)
        out += got
        used |= {it.get("id") for it in got}
    return out


def pick(
    items: list[dict],
    n: int,
    exclude_ids: Iterable[str] = (),
    tags: Iterable[str] | None = None,
    difficulty_spread: bool = True,
    rng: random.Random | None = None,
) -> list[dict]:
    """从题库里抽至多 n 道：避开 exclude_ids；按 tags 轮流混搭；difficulty_spread 时结果按难度从易到难排。

    tags 非空：先从带这些 tag 的题里按 tag 轮流抽，不够再从其余题里补；
    tags 为空：按每题的第一个 tag 分组轮流抽（概念 / 追踪 / 模拟 / 复杂度尽量都有）。
    只返回没做过的题；够不够由调用方判断（不够时调模型补，或放宽 exclude 再抽）。
    """
    rng = rng or random.Random()
    excl = set(exclude_ids or ())
    pool = [it for it in items if it.get("id") not in excl]
    rng.shuffle(pool)
    want = [t for t in (tags or []) if t in TAGS]

    def round_robin(cands: list[dict], keys: list[str], key_of) -> list[dict]:
        groups: dict[str, list[dict]] = {k: [] for k in keys}
        for it in cands:
            groups.setdefault(key_of(it), []).append(it)
        order = [k for k in groups if groups[k]]
        out: list[dict] = []
        while order:
            for k in list(order):
                out.append(groups[k].pop(0))
                if not groups[k]:
                    order.remove(k)
        return out

    if want:
        preferred = [it for it in pool if set(it.get("tags") or []) & set(want)]
        rest = [it for it in pool if it not in preferred]
        first = round_robin(preferred, want, lambda it: next(t for t in want if t in (it.get("tags") or [])))
        seq = first + round_robin(rest, list(TAGS), lambda it: (it.get("tags") or ["other"])[0])
    else:
        keys = list(TAGS)
        rng.shuffle(keys)
        seq = round_robin(pool, keys, lambda it: (it.get("tags") or ["other"])[0])
    chosen = seq[: max(0, n)]
    if difficulty_spread:
        chosen.sort(key=lambda it: it.get("difficulty", 2))  # sort 稳定：同难度保持混搭顺序
    return chosen


def done_item_ids(db, user_id: str | None, pack, profile, topic) -> set[str]:
    """该用户在该知识点做过的题（quiz_result 事件 payload.items[].item_id）。pack / profile / topic 可传 id 或对象。
    不知道是谁（user_id 空）就当没做过。"""
    if not user_id:
        return set()
    from sqlalchemy import select

    from ..db.models import LearnerEvent
    from ..learner.service import owner

    def _id(x) -> str | None:
        return x if isinstance(x, str) or x is None else getattr(x, "id", None)

    stmt = select(LearnerEvent.payload).where(
        LearnerEvent.kind == "quiz_result",
        LearnerEvent.pack_id == _id(pack),
        LearnerEvent.profile_id == _id(profile),
        owner(LearnerEvent.user_id, user_id),
    )
    tid = _id(topic)
    if tid:
        stmt = stmt.where(LearnerEvent.topic_id == tid)
    out: set[str] = set()
    for payload in db.scalars(stmt):
        for r in (payload or {}).get("items") or []:
            if isinstance(r, dict) and r.get("item_id"):
                out.add(str(r["item_id"]))
    return out


# ---------------------------------------------------------------- 服务端重算答案
def derive_answer(derive: str, tree: str | None, array: list | None) -> str:
    """按 derive 规则算出标准答案（字符串）。"""
    if derive == "wpl":
        return str(dstree.huffman_wpl([int(float(x)) for x in array or []]))
    root = dstree.parse_preorder(tree or "")
    if derive in ORDERS:
        return " ".join(dstree.traverse(root, derive))
    if derive == "depth":
        return str(dstree.depth(root))
    if derive == "nodes":
        return str(dstree.count_nodes(root))
    if derive == "leaves":
        return str(dstree.count_leaves(root))
    raise ValueError(f"未知 derive {derive}")


def tree_order_answer(tree: str, order: str) -> list[str]:
    return dstree.traverse(dstree.parse_preorder(tree), order)


def _accept(answers: list, mode: str) -> list[str]:
    return list(dict.fromkeys(a for a in (normalize_answer(x, mode) for x in answers) if a != ""))


def resolve(item: dict) -> dict:
    """规整成发给前端的题目：tree_order 补标准序列；fill / steps 按 derive 重算并给出归一化后的 accept。

    题库题和模型补的题都过这一步——答案以服务端计算为准。不合法时抛 ValueError。
    """
    it = dict(item)
    t = it.get("type")
    if t == "tree_order":
        it["answer"] = tree_order_answer(it["tree"], it["order"])
    elif t == "fill":
        derive = it.pop("derive", None)
        mode = it.get("normalize") or "nospace"
        if derive:
            it["answers"] = [derive_answer(derive, it.get("tree"), it.get("array"))]
            mode = _DERIVE_MODE[derive] if mode == "nospace" else mode
        it["answers"] = [str(a) for a in it.get("answers") or []]
        it["normalize"] = mode
        it["accept"] = _accept(it["answers"], mode)
        if not it["accept"]:
            raise ValueError(f"题 {it.get('id')}：没有可接受的答案")
    elif t == "steps":
        base_mode = it.get("normalize") or "nospace"
        rows = []
        for r in it.get("rows") or []:
            r = dict(r)
            derive = r.pop("derive", None)
            mode = r.get("normalize") or base_mode
            if derive:
                r["answer"] = derive_answer(derive, it.get("tree"), it.get("array"))
                mode = _DERIVE_MODE[derive] if mode == "nospace" else mode
            answers = [str(a) for a in _as_list(r.get("answer"))]
            r["answer"] = answers[0] if answers else ""
            r["normalize"] = mode
            r["accept"] = _accept(answers, mode)
            if not r["accept"]:
                raise ValueError(f"题 {it.get('id')}：第 {len(rows) + 1} 行没有可接受的答案")
            rows.append(r)
        it["rows"] = rows
        it["normalize"] = base_mode
    it.pop("verify", None)
    it.pop("stdin", None)
    return it


def answer_text(item: dict) -> str:
    """正确答案的可读文字（brief / 小结用）。item 应已 resolve。"""
    t = item.get("type")
    if t == "choice":
        opts, ans = item.get("options") or [], item.get("answer")
        return f"{chr(65 + ans)}（{opts[ans]}）" if isinstance(ans, int) and 0 <= ans < len(opts) else ""
    if t == "truefalse":
        return "对" if item.get("answer") else "错"
    if t == "match":
        return "；".join(f"{a} — {b}" for a, b in item.get("pairs") or [])
    if t == "order":
        return " → ".join(str(x) for x in item.get("steps") or [])
    if t == "fill":
        return " 或 ".join(item.get("answers") or [])
    if t == "tree_order":
        return " ".join(item.get("answer") or [])
    if t == "steps":
        return "；".join(f"{r.get('label')}：{r.get('answer')}" for r in item.get("rows") or [])
    return ""
