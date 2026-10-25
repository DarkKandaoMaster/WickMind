"""舞台动画（stage）的剧本：schema 校验、逐步模拟、7 个确定性剧本与规则匹配。

"模型写剧本，我们来演"：渲染器（templates/generators/stage.html + stage/_core.js + stage/_render.js）固定，
剧本是一段 JSON：

    {"title", "intro", "scene": [{id, kind, label, ...}], "steps": [{"say", "ops": [{op, target, ...}]}]}

- scene.kind ∈ tree（`tree` = 扩展先序串，`#` 空；或括号表示的一般树 "A(B(E,F),C,D(G))"）/ array（items，index_from 0|1）
  / list（单链表 items）/ stack / queue / sequence / code（lang + lines）/ note（text）。
- 元素引用：树结点 `T.A`（结点名）；数组格 / 链表结点 `A[3]`（下标按该场景的 index_from 算，也可写 `A.3`）；
  树边 `T.A-B`（双亲-孩子，两端顺序不限）。
- ops：focus {target, style: current|visited|done|clear} / edge {target, style} / push|pop / enqueue|dequeue / append {target, value}
  / set {target: "A[3]", value} / pointer {name, target|null} / line {target, n} / note {target, text} / label {target, text}
  / tree_set {target, tree} / clear {target}。
- 样式语义：`current` 只在这一步有效（下一步开始自动撤掉）；visited / done 一直保留，直到被改或 clear。

`simulate()` 逐步执行剧本得到每一步的"规范状态"（canonical snapshot），规则与 `_core.js` 的 `ST.run()` 完全一致，
`tools/stage_check.mjs` 用它对拍。校验 = pydantic 字段检查 + 模拟一遍（target 存在、栈不下溢、树能解析……）。

确定性剧本 `build(kind, params)`：traverse / level_order / build_preorder / tree_terms / binary_shapes / seq_storage / props_count，
二叉树的答案全部由 `app/ds/tree.py` 算；一般树（tree_terms 用）的度 / 层次 / 深度在本文件里算（ds/tree.py 只有二叉树）。
`match_request(text)` 按关键词把老师 / 学生的一句话映射到这些 kind，命中就不调模型。
"""

from __future__ import annotations

import json
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from ..ds import tree as ds

MAX_STEPS = 60
MAX_NODES = 20
MAX_SCENE = 10
MAX_ARRAY = 48
MAX_LIST = 12
MAX_ITEMS = 40          # 栈 / 队列 / 序列同时最多几项
MAX_CODE_LINES = 30
SAY_LIMIT = 160
TEXT_LIMIT = 120
LABEL_LIMIT = 12
VALUE_LIMIT = 16

SCENE_KINDS = ("tree", "array", "list", "stack", "queue", "sequence", "code", "note")
OPS = ("focus", "edge", "push", "pop", "enqueue", "dequeue", "append", "set", "pointer", "line", "note", "label",
       "tree_set", "clear")
STYLES = ("current", "visited", "done", "clear")
KINDS = ("traverse", "level_order", "build_preorder", "tree_terms", "binary_shapes", "seq_storage", "props_count")
KIND_NAMES = {
    "traverse": "二叉树遍历（递归，带递归工作栈）",
    "level_order": "层次遍历（队列）",
    "build_preorder": "按先序次序建立二叉链表",
    "tree_terms": "树的基本术语（根、叶子、度、层次、深度）",
    "binary_shapes": "二叉树的五种基本形态",
    "seq_storage": "二叉树的顺序存储",
    "props_count": "二叉树的性质（逐层计数）",
}

BOOK_TREE = "ABD##E##C#F##"                          # 教材例：先序 ABDECF、中序 DBEACF
BOOK_BUILD = "ABC##DE#G##F###"                       # 教材图 5.10(b)：算法 5.3 的输入
BOOK_GENERAL = "A(B(E(K,L),F),C(G),D(H(M),I,J))"     # 教材图 5.1(b)：13 个结点、度 3、深度 4
ORDER_CN = {"pre": "先序", "in": "中序", "post": "后序", "level": "层次"}


class ScriptError(ValueError):
    """剧本不合法（中文说明，模型重试时原样贴回去）。"""


# ================================================================ 树：二叉（扩展先序串）与一般树（括号表示）
_BAD_LABEL = re.compile(r"[\s#(),]")


class Shape:
    """解析后的树：binary（扩展先序串）或一般树。结点按名字索引（名字必须互不相同）。"""

    def __init__(self, binary: bool, root: str | None, kids: dict[str, list[str | None]], norm: str):
        self.binary = binary
        self.root = root
        self.kids = kids            # 二叉：[左, 右]（None = 空）；一般树：孩子名列表
        self.norm = norm
        self.parent: dict[str, str | None] = {}
        self.level: dict[str, int] = {}
        self.order: list[str] = []  # 先序
        if root is not None:
            self._walk(root, None, 1)

    def _walk(self, n: str, p: str | None, lv: int) -> None:
        self.parent[n] = p
        self.level[n] = lv
        self.order.append(n)
        for c in self.kids[n]:
            if c is not None:
                self._walk(c, n, lv + 1)

    def children(self, n: str) -> list[str]:
        return [c for c in self.kids.get(n, []) if c is not None]

    def degree(self, n: str) -> int:
        return len(self.children(n))

    @property
    def nodes(self) -> list[str]:
        return list(self.order)

    def has(self, n: str) -> bool:
        return n in self.kids

    def leaves(self) -> list[str]:
        return [n for n in self.order if self.degree(n) == 0]

    def depth(self) -> int:
        return max(self.level.values(), default=0)

    def tree_degree(self) -> int:
        return max((self.degree(n) for n in self.order), default=0)

    def level_order(self) -> list[str]:
        out, q = [], [self.root] if self.root is not None else []
        while q:
            n = q.pop(0)
            out.append(n)
            q += self.children(n)
        return out

    def edges(self) -> list[str]:
        return [f"{self.parent[n]}-{n}" for n in self.order if self.parent[n] is not None]


def _from_node(root: ds.Node | None) -> tuple[str | None, dict[str, list[str | None]]]:
    kids: dict[str, list[str | None]] = {}

    def walk(n: ds.Node) -> None:
        if n.data in kids:
            raise ScriptError(f"树里有重名结点「{n.data}」：结点名要互不相同")
        kids[n.data] = [n.left.data if n.left else None, n.right.data if n.right else None]
        for c in (n.left, n.right):
            if c is not None:
                walk(c)

    if root is not None:
        walk(root)
    return (root.data if root else None), kids


def _parse_general(s: str) -> Shape:
    s = "".join(s.split())
    while s.startswith("(") and _matching(s, 0) == len(s) - 1:
        s = s[1:-1]
    if not s:
        raise ScriptError("树为空")
    kids: dict[str, list[str | None]] = {}
    pos = 0

    def label() -> str:
        nonlocal pos
        st = pos
        while pos < len(s) and s[pos] not in "(),":
            pos += 1
        name = s[st:pos]
        if not name:
            raise ScriptError(f"括号表示的树在第 {st + 1} 个字符处缺结点名")
        if len(name) > 4 or "#" in name:
            raise ScriptError(f"结点名「{name}」不行：1～4 个字符、不含 #")
        if name in kids:
            raise ScriptError(f"树里有重名结点「{name}」：结点名要互不相同")
        kids[name] = []
        return name

    def tree() -> str:
        nonlocal pos
        name = label()
        if pos < len(s) and s[pos] == "(":
            pos += 1
            while True:
                kids[name].append(tree())
                if pos < len(s) and s[pos] == ",":
                    pos += 1
                    continue
                if pos < len(s) and s[pos] == ")":
                    pos += 1
                    break
                raise ScriptError("括号表示的树括号不配对")
        return name

    root = tree()
    if pos != len(s):
        raise ScriptError(f"括号表示的树有多余字符：从第 {pos + 1} 个字符起的「{s[pos:]}」")
    return Shape(False, root, kids, _general_text(root, kids))


def _matching(s: str, i: int) -> int:
    d = 0
    for k in range(i, len(s)):
        d += {"(": 1, ")": -1}.get(s[k], 0)
        if d == 0:
            return k
    return -1


def _general_text(root: str, kids: dict[str, list]) -> str:
    cs = [c for c in kids[root] if c is not None]
    return root + ("(" + ",".join(_general_text(c, kids) for c in cs) + ")" if cs else "")


def parse_tree(s: Any) -> Shape:
    """场景里的树串 → Shape。含 "("（或只有一个结点名）按一般树（括号表示）解析，否则按扩展先序串（`#` 空，单个 "#" = 空二叉树）。"""
    if not isinstance(s, str) or not s.strip():
        raise ScriptError("tree 要写扩展先序串（例如 ABD##E##C#F##）或括号表示的树（例如 A(B,C(D))）")
    t = "".join(s.split())
    if "(" in t or (len(t) == 1 and t != "#"):   # 单个结点名（不带 #）= 只有根的树
        sh = _parse_general(t)
    else:
        if any(c in t for c in ",，;；"):
            raise ScriptError("扩展先序串里不要逗号：每个字符就是一个结点，空子树写 #")
        try:
            node = ds.parse_preorder(t)
        except ValueError as e:
            raise ScriptError(f"扩展先序串「{t}」不对：{e}") from None
        root, kids = _from_node(node)
        sh = Shape(True, root, kids, ds.to_preorder(node))
    if len(sh.kids) > MAX_NODES:
        raise ScriptError(f"结点太多（{len(sh.kids)} 个），舞台最多 {MAX_NODES} 个")
    return sh


def bin_node(s: str) -> ds.Node | None:
    return ds.parse_preorder("".join(s.split()))


# ================================================================ schema
def _s(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v)


def _clip(v: str, n: int) -> str:
    v = v.strip()
    return v if len(v) <= n else v[: n - 1] + "…"


_ID = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,15}$")


class SceneItem(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str
    kind: Literal["tree", "array", "list", "stack", "queue", "sequence", "code", "note"]
    label: str = ""
    tree: str | None = None
    items: list[str] = Field(default_factory=list)
    index_from: int = 0
    lang: str = "c"
    lines: list[str] = Field(default_factory=list)
    text: str = ""

    @field_validator("id")
    @classmethod
    def _id(cls, v: str) -> str:
        v = str(v).strip()
        if not _ID.match(v):
            raise ValueError(f"场景 id「{v}」只能用字母、数字、下划线，字母开头，最多 16 个字符")
        return v

    @field_validator("items", mode="before")
    @classmethod
    def _items(cls, v: Any) -> list[str]:
        if v is None:
            return []
        if not isinstance(v, list):
            raise ValueError("items 要是列表")
        return [_clip(_s(x), VALUE_LIMIT) for x in v]

    @field_validator("lines", mode="before")
    @classmethod
    def _lines(cls, v: Any) -> list[str]:
        if v is None:
            return []
        if isinstance(v, str):
            v = v.split("\n")
        return [_s(x).rstrip()[:90] for x in v]

    @field_validator("label", "text", "lang", mode="before")
    @classmethod
    def _txt(cls, v: Any) -> str:
        return _clip(_s(v), TEXT_LIMIT)

    @field_validator("index_from", mode="before")
    @classmethod
    def _base(cls, v: Any) -> int:
        v = 0 if v in (None, "") else int(v)
        if v not in (0, 1):
            raise ValueError("index_from 只能是 0 或 1")
        return v


class Op(BaseModel):
    model_config = ConfigDict(extra="ignore")
    op: Literal["focus", "edge", "push", "pop", "enqueue", "dequeue", "append", "set", "pointer", "line", "note",
                "label", "tree_set", "clear"]
    target: str | None = None
    style: str | None = None
    value: str | None = None
    n: int | None = None
    text: str | None = None
    name: str | None = None
    tree: str | None = None

    @field_validator("value", mode="before")
    @classmethod
    def _value(cls, v: Any) -> str | None:
        return None if v is None else _clip(_s(v), VALUE_LIMIT)

    @field_validator("text", mode="before")
    @classmethod
    def _text(cls, v: Any) -> str | None:
        return None if v is None else _clip(_s(v), TEXT_LIMIT)

    @field_validator("target", "name", "style", "tree", mode="before")
    @classmethod
    def _str(cls, v: Any) -> str | None:
        return None if v is None else _s(v).strip()

    @field_validator("n", mode="before")
    @classmethod
    def _n(cls, v: Any) -> int | None:
        return None if v in (None, "") else int(v)


class Step(BaseModel):
    model_config = ConfigDict(extra="ignore")
    say: str
    ops: list[Op] = Field(default_factory=list)

    @field_validator("say", mode="before")
    @classmethod
    def _say(cls, v: Any) -> str:
        v = _s(v).strip()
        if not v:
            raise ValueError("每一步都要有 say（一句解说）")
        return _clip(v, SAY_LIMIT)


class Script(BaseModel):
    model_config = ConfigDict(extra="ignore")
    title: str
    intro: str = ""
    scene: list[SceneItem] = Field(min_length=1, max_length=MAX_SCENE)
    steps: list[Step] = Field(min_length=1, max_length=MAX_STEPS)

    @field_validator("title", mode="before")
    @classmethod
    def _title(cls, v: Any) -> str:
        v = _s(v).strip()
        if not v:
            raise ValueError("缺少 title")
        return _clip(v, 40)

    @field_validator("intro", mode="before")
    @classmethod
    def _intro(cls, v: Any) -> str:
        return _clip(_s(v), 300)


# ================================================================ 模拟（与 _core.js 的 ST.run 同规则）
_REF = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)(?:\[(-?\d+)\]|\.(.+))?$")


class _Sim:
    def __init__(self, script: dict):
        self.meta = {s["id"]: s for s in script["scene"]}
        self.scenes: dict[str, dict] = {}
        self.shapes: dict[str, Shape] = {}
        self.pointers: dict[str, str] = {}
        for s in script["scene"]:
            self.scenes[s["id"]] = self._init(s)

    # ---- 初始状态
    def _init(self, s: dict) -> dict:
        k = s["kind"]
        if k == "tree":
            sh = parse_tree(s.get("tree") or "")
            self.shapes[s["id"]] = sh
            return {"kind": k, "tree": sh.norm, "cur": set(), "marks": {}, "ecur": set(), "emarks": {}, "labels": {}}
        if k in ("array", "list"):
            items = list(s.get("items") or [])
            lim = MAX_ARRAY if k == "array" else MAX_LIST
            if len(items) > lim:
                raise ScriptError(f"场景 {s['id']}（{k}）最多 {lim} 个元素")
            return {"kind": k, "items": items, "base": s.get("index_from", 0), "cur": set(), "marks": {}, "labels": {}}
        if k in ("stack", "queue", "sequence"):
            items = list(s.get("items") or [])
            if len(items) > MAX_ITEMS:
                raise ScriptError(f"场景 {s['id']} 最多 {MAX_ITEMS} 项")
            return {"kind": k, "items": items}
        if k == "code":
            lines = s.get("lines") or []
            if not lines:
                raise ScriptError(f"代码场景 {s['id']} 没有 lines")
            if len(lines) > MAX_CODE_LINES:
                raise ScriptError(f"代码场景 {s['id']} 最多 {MAX_CODE_LINES} 行")
            return {"kind": k, "line": 0, "nlines": len(lines)}
        return {"kind": "note", "text": s.get("text") or ""}

    # ---- 引用
    def scene(self, sid: str | None) -> dict:
        if not sid or sid not in self.scenes:
            raise ScriptError(f"没有 id 为「{sid}」的场景")
        return self.scenes[sid]

    def elem(self, ref: str | None) -> tuple[str, Any]:
        """元素引用 → (场景 id, 键)：树 = 结点名；数组 / 链表 = 内部 0 起下标。"""
        m = _REF.match(ref or "")
        if not m:
            raise ScriptError(f"引用「{ref}」写法不对：树结点写 T.A，数组格写 A[3]")
        sid, idx, key = m.group(1), m.group(2), m.group(3)
        sc = self.scene(sid)
        if sc["kind"] == "tree":
            name = key if key is not None else idx
            if name is None or not self.shapes[sid].has(name):
                raise ScriptError(f"树 {sid} 里没有结点「{name}」")
            return sid, name
        if sc["kind"] in ("array", "list"):
            raw = idx if idx is not None else key
            if raw is None or not re.fullmatch(r"-?\d+", raw):
                raise ScriptError(f"「{ref}」要写下标，例如 {sid}[{sc['base']}]")
            i = int(raw) - sc["base"]
            if not 0 <= i < len(sc["items"]):
                raise ScriptError(f"「{ref}」下标越界（{sid} 现在有 {len(sc['items'])} 个元素，下标从 {sc['base']} 起）")
            return sid, i
        raise ScriptError(f"「{ref}」不是树结点 / 数组格 / 链表结点")

    def ref_text(self, sid: str, key: Any) -> str:
        sc = self.scenes[sid]
        return f"{sid}.{key}" if sc["kind"] == "tree" else f"{sid}[{key + sc['base']}]"

    def edge(self, ref: str | None) -> tuple[str, str]:
        m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\.(.+)$", ref or "")
        if not m:
            raise ScriptError(f"边「{ref}」要写成 T.A-B")
        sid, rest = m.group(1), m.group(2)
        sc = self.scene(sid)
        if sc["kind"] != "tree":
            raise ScriptError(f"边「{ref}」：{sid} 不是树")
        sh = self.shapes[sid]
        for k, ch in enumerate(rest):
            if ch != "-":
                continue
            a, b = rest[:k], rest[k + 1:]
            if sh.has(a) and sh.has(b):
                if sh.parent.get(b) == a:
                    return sid, f"{a}-{b}"
                if sh.parent.get(a) == b:
                    return sid, f"{b}-{a}"
        raise ScriptError(f"树 {sid} 里没有边「{rest}」（要写双亲-孩子，例如 {sid}.A-B）")

    # ---- 一步
    def begin_step(self) -> None:
        for sc in self.scenes.values():
            if sc["kind"] == "tree":
                sc["cur"].clear()
                sc["ecur"].clear()
            elif sc["kind"] in ("array", "list"):
                sc["cur"].clear()

    @staticmethod
    def _style(op: dict) -> str:
        st = op.get("style") or "current"
        if st not in STYLES:
            raise ScriptError(f"style 只能是 {' / '.join(STYLES)}，不能是「{st}」")
        return st

    @staticmethod
    def _mark(cur: set, marks: dict, key: Any, st: str) -> None:
        if st == "current":
            cur.add(key)
        elif st == "clear":
            cur.discard(key)
            marks.pop(key, None)
        else:
            cur.discard(key)
            marks[key] = st

    def apply(self, op: dict) -> None:
        kind = op["op"]
        tgt = op.get("target")
        if kind == "focus":
            sid, key = self.elem(tgt)
            sc = self.scenes[sid]
            self._mark(sc["cur"], sc["marks"], key, self._style(op))
        elif kind == "edge":
            sid, key = self.edge(tgt)
            sc = self.scenes[sid]
            self._mark(sc["ecur"], sc["emarks"], key, self._style(op))
        elif kind in ("push", "enqueue", "append"):
            sc = self.scene(tgt)
            if sc["kind"] not in ("stack", "queue", "sequence", "array", "list"):
                raise ScriptError(f"{kind}：{tgt} 不是栈 / 队列 / 序列 / 数组 / 链表")
            if op.get("value") is None:
                raise ScriptError(f"{kind} {tgt} 缺少 value")
            lim = {"array": MAX_ARRAY, "list": MAX_LIST}.get(sc["kind"], MAX_ITEMS)
            if len(sc["items"]) >= lim:
                raise ScriptError(f"{tgt} 已经有 {lim} 项，放不下了")
            sc["items"].append(op["value"])
        elif kind in ("pop", "dequeue"):
            sc = self.scene(tgt)
            if sc["kind"] not in ("stack", "queue", "sequence"):
                raise ScriptError(f"{kind}：{tgt} 不是栈 / 队列 / 序列")
            if not sc["items"]:
                raise ScriptError(f"{kind}：{tgt} 已经空了")
            if sc["kind"] == "queue":
                sc["items"].pop(0)
            else:
                sc["items"].pop()
        elif kind == "set":
            m = _REF.match(tgt or "")
            if m and m.group(2) is None and m.group(3) is None and m.group(1) in self.scenes \
                    and self.scenes[m.group(1)]["kind"] == "note":
                self.scenes[m.group(1)]["text"] = op.get("text") if op.get("text") is not None else (op.get("value") or "")
                return
            sid, key = self.elem(tgt)
            sc = self.scenes[sid]
            if sc["kind"] == "tree":
                raise ScriptError(f"set 不能改树结点（{tgt}），换树用 tree_set、贴标签用 label")
            if op.get("value") is None:
                raise ScriptError(f"set {tgt} 缺少 value")
            sc["items"][key] = op["value"]
        elif kind == "pointer":
            name = (op.get("name") or "").strip()
            if not name or len(name) > 8:
                raise ScriptError("pointer 要有 name（1～8 个字符，如 p、T、lchild）")
            if not tgt or tgt.lower() in ("null", "none"):
                self.pointers.pop(name, None)
            else:
                sid, key = self.elem(tgt)
                self.pointers[name] = self.ref_text(sid, key)
        elif kind == "line":
            sc = self.scene(tgt)
            if sc["kind"] != "code":
                raise ScriptError(f"line：{tgt} 不是代码场景")
            n = op.get("n")
            if n is None and op.get("value") is not None and re.fullmatch(r"\d+", op["value"]):
                n = int(op["value"])
            if n is None or not 0 <= n <= sc["nlines"]:
                raise ScriptError(f"line {tgt}：n 要在 0～{sc['nlines']} 之间")
            sc["line"] = n
        elif kind in ("note", "label"):
            text = op.get("text") if op.get("text") is not None else (op.get("value") or "")
            m = _REF.match(tgt or "")
            if kind == "note" and m and m.group(2) is None and m.group(3) is None:
                sc = self.scene(tgt)
                if sc["kind"] != "note":
                    raise ScriptError(f"note：{tgt} 不是 note 场景（给元素贴字用 label）")
                sc["text"] = text
                return
            sid, key = self.elem(tgt)
            sc = self.scenes[sid]
            text = _clip(text, LABEL_LIMIT)
            if text:
                sc["labels"][key] = text
            else:
                sc["labels"].pop(key, None)
        elif kind == "tree_set":
            sc = self.scene(tgt)
            if sc["kind"] != "tree":
                raise ScriptError(f"tree_set：{tgt} 不是树")
            sh = parse_tree(op.get("tree") or op.get("value") or "")
            self.shapes[tgt] = sh
            sc["tree"] = sh.norm
            keep = set(sh.kids)
            edges = set(sh.edges())
            for key in ("cur",):
                sc[key] = {x for x in sc[key] if x in keep}
            sc["ecur"] = {x for x in sc["ecur"] if x in edges}
            for key in ("marks", "labels"):
                sc[key] = {k: v for k, v in sc[key].items() if k in keep}
            sc["emarks"] = {k: v for k, v in sc["emarks"].items() if k in edges}
            for name, ref in list(self.pointers.items()):
                if ref.startswith(tgt + ".") and ref[len(tgt) + 1:] not in keep:
                    del self.pointers[name]
        elif kind == "clear":
            m = _REF.match(tgt or "")
            if m and m.group(2) is None and m.group(3) is None:
                sc = self.scene(tgt)
                k = sc["kind"]
                if k == "tree":
                    sc.update(cur=set(), marks={}, ecur=set(), emarks={}, labels={})
                elif k in ("array", "list"):
                    sc.update(cur=set(), marks={}, labels={})
                elif k in ("stack", "queue", "sequence"):
                    sc["items"] = []
                elif k == "code":
                    sc["line"] = 0
                else:
                    sc["text"] = ""
                return
            sid, key = self.elem(tgt)
            sc = self.scenes[sid]
            sc["cur"].discard(key)
            sc["marks"].pop(key, None)
            sc["labels"].pop(key, None)
        else:  # pragma: no cover —— Literal 已经挡住
            raise ScriptError(f"未知操作 {kind}")

    # ---- 规范状态
    def snapshot(self) -> dict:
        out: dict[str, Any] = {}
        for sid, sc in self.scenes.items():
            k = sc["kind"]
            if k == "tree":
                out[sid] = {"kind": k, "tree": sc["tree"], "cur": sorted(sc["cur"]), "marks": dict(sorted(sc["marks"].items())),
                            "ecur": sorted(sc["ecur"]), "emarks": dict(sorted(sc["emarks"].items())),
                            "labels": dict(sorted(sc["labels"].items()))}
            elif k in ("array", "list"):
                out[sid] = {"kind": k, "items": list(sc["items"]), "cur": sorted(sc["cur"]),
                            "marks": {str(i): v for i, v in sorted(sc["marks"].items())},
                            "labels": {str(i): v for i, v in sorted(sc["labels"].items())}}
            elif k in ("stack", "queue", "sequence"):
                out[sid] = {"kind": k, "items": list(sc["items"])}
            elif k == "code":
                out[sid] = {"kind": k, "line": sc["line"]}
            else:
                out[sid] = {"kind": k, "text": sc["text"]}
        return {"scenes": out, "pointers": dict(sorted(self.pointers.items()))}


def simulate(script: dict) -> list[dict]:
    """逐步执行（script 须是 validate() 过的 dict）：返回每一步执行完后的规范状态。出错抛 ScriptError（带步号）。"""
    sim = _Sim(script)
    snaps = []
    for i, st in enumerate(script["steps"], start=1):
        sim.begin_step()
        for j, op in enumerate(st.get("ops") or [], start=1):
            try:
                sim.apply(op)
            except ScriptError as e:
                raise ScriptError(f"第 {i} 步第 {j} 个操作（{op.get('op')}）：{e}") from None
        snaps.append(sim.snapshot())
    return snaps


_PYD_CN = {"missing": "缺少这个字段", "literal_error": "取值不在允许范围内", "string_type": "要是字符串",
           "list_type": "要是列表", "int_parsing": "要是整数", "dict_type": "要是对象", "model_type": "要是对象"}


def _pyd_errors(e: ValidationError) -> str:
    out = []
    for err in e.errors()[:8]:
        loc = ".".join(str(x) for x in err.get("loc", ()))
        typ = err.get("type", "")
        ctx = err.get("ctx") or {}
        if typ == "too_long":
            msg = f"太多了（最多 {ctx.get('max_length')} 个）"
        elif typ == "too_short":
            msg = f"太少了（至少 {ctx.get('min_length')} 个）"
        else:
            msg = _PYD_CN.get(typ) or str(err.get("msg", "")).removeprefix("Value error, ")
        if typ == "literal_error":
            msg += f"（可选 {ctx.get('expected', '')}）"
        out.append(f"{loc}：{msg}" if loc else msg)
    return "；".join(out)


def validate(data: Any) -> dict:
    """剧本 JSON（dict 或字符串）→ 规整后的 dict；不合法抛 ScriptError（中文，列出前几条问题）。"""
    if isinstance(data, str):
        data = parse_json(data)
    if not isinstance(data, dict):
        raise ScriptError("剧本要是一个 JSON 对象 {title, intro, scene, steps}")
    try:
        sc = Script.model_validate(data)
    except ValidationError as e:
        raise ScriptError("剧本格式不对：" + _pyd_errors(e)) from None
    ids = [s.id for s in sc.scene]
    dup = sorted({x for x in ids if ids.count(x) > 1})
    if dup:
        raise ScriptError(f"场景 id 重复：{'、'.join(dup)}")
    out = sc.model_dump(exclude_none=True)
    # 只保留每种场景用得到的字段（模型多写的空字段不进 widget-config）
    keep = {"tree": ("tree",), "array": ("items", "index_from"), "list": ("items", "index_from"),
            "stack": ("items",), "queue": ("items",), "sequence": ("items",), "code": ("lang", "lines"), "note": ("text",)}
    out["scene"] = [{"id": s["id"], "kind": s["kind"], "label": s["label"], **{k: s[k] for k in keep[s["kind"]] if k in s}}
                    for s in out["scene"]]
    for s in out["scene"]:
        if s["kind"] == "tree":
            s["tree"] = parse_tree(s.get("tree") or "").norm
    for st in out["steps"]:
        st["ops"] = [{k: v for k, v in op.items() if v is not None} for op in st["ops"]]
    simulate(out)
    return out


_FENCE = re.compile(r"```(?:json)?\s*\n(.*?)\n```", re.S)


def parse_json(text: str) -> Any:
    """模型输出 → JSON：去掉 markdown 围栏，取第一个 { 到最后一个 }。"""
    t = (text or "").strip()
    m = _FENCE.search(t)
    if m:
        t = m.group(1).strip()
    a, b = t.find("{"), t.rfind("}")
    if a < 0 or b <= a:
        raise ScriptError("没有找到 JSON 对象")
    try:
        return json.loads(t[a: b + 1])
    except json.JSONDecodeError as e:
        raise ScriptError(f"JSON 解析失败：{e.msg}（第 {e.lineno} 行第 {e.colno} 列）") from None


# ================================================================ 剧本拼装小工具
class _B:
    """按步追加：b.step(say, op, op, ...)；op 用 dict。"""

    def __init__(self, title: str, intro: str, scene: list[dict]):
        self.d: dict = {"title": title, "intro": intro, "scene": scene, "steps": []}

    def step(self, say: str, *ops: dict) -> None:
        self.d["steps"].append({"say": say, "ops": [o for o in ops if o]})

    def done(self) -> dict:
        return validate(self.d)


def _op(op: str, target: str | None = None, **kw) -> dict:
    d: dict = {"op": op}
    if target is not None:
        d["target"] = target
    d.update({k: v for k, v in kw.items() if v is not None})
    return d


def _seq(xs) -> str:
    return " ".join(xs) if xs else "空"


def _check_bin(tree: str | None, default: str, max_depth: int | None = None) -> str:
    t = "".join((tree or default).split())
    sh = parse_tree(t)
    if not sh.binary:
        raise ScriptError("这个演示要二叉树：请用扩展先序串（例如 ABD##E##C#F##）")
    if sh.root is None:
        raise ScriptError("这是一棵空树，换一个至少有一个结点的先序串")
    if max_depth and sh.depth() > max_depth:
        raise ScriptError(f"树太深（{sh.depth()} 层），这个演示最多 {max_depth} 层")
    return sh.norm


# ---------------------------------------------------------------- traverse
_FN = {"pre": "PreOrderTraverse", "in": "InOrderTraverse", "post": "PostOrderTraverse"}
_SHORT = {"pre": "Pre", "in": "In", "post": "Post"}
_BODY = {"pre": "VLR", "in": "LVR", "post": "LRV"}


def traverse_code(order: str) -> list[str]:
    f, cn = _FN[order], ORDER_CN[order]
    text = {"V": "    cout<<T->data;            // 访问根结点",
            "L": f"    {f}(T->lchild);   // {cn}遍历左子树",
            "R": f"    {f}(T->rchild);   // {cn}遍历右子树"}
    return [f"void {f}(BiTree T)", f"{{// {cn}遍历二叉树 T 的递归算法", "  if(T)                        // 若二叉树非空", "  {"] \
        + [text[k] for k in _BODY[order]] + ["  }", "}"]


def build_traverse(tree: str | None = None, order: str | None = None) -> dict:
    order = order or "pre"
    if order == "level":
        return build_level_order(tree)
    if order not in _FN:
        raise ScriptError("order 只能是 pre / in / post / level")
    t = _check_bin(tree, BOOK_TREE)
    sh = parse_tree(t)
    root = bin_node(t)
    n = len(sh.nodes)
    cn, sn = ORDER_CN[order], _SHORT[order]
    with_null, with_exit = 4 * n + 2 <= MAX_STEPS, 3 * n + 2 <= MAX_STEPS
    seq = ds.traverse(root, order)
    b = _B(f"{cn}遍历：{'根最先访问' if order == 'pre' else '根在中间访问' if order == 'in' else '根最后访问'}",
           f"{cn}遍历（{'根左右' if order == 'pre' else '左根右' if order == 'in' else '左右根'}）的递归过程：每调用一次压一帧，"
           f"返回时出栈。看访问序列是怎样一个个长出来的。",
           [{"id": "T", "kind": "tree", "tree": t, "label": "二叉树 T"},
            {"id": "S", "kind": "stack", "label": "递归工作栈", "items": []},
            {"id": "OUT", "kind": "sequence", "label": f"{cn}序列", "items": []},
            {"id": "CODE", "kind": "code", "lang": "c", "lines": traverse_code(order)}])
    out: list[str] = []
    pending: list[dict] = []
    vline = {k: 5 + _BODY[order].index(k) for k in "VLR"}

    def take() -> list[dict]:
        ops = list(pending)
        pending.clear()
        return ops

    def walk(x: ds.Node | None, where: str, caller: str, parent: str | None) -> None:
        if x is None:
            if with_null:
                b.step(f"{where}为空：if(T) 不成立，这一层什么也不做，返回到 {caller}。",
                       *take(), _op("push", "S", value=f"{sn}(∧)"), _op("pointer", name="T", target=None), _op("line", "CODE", n=3))
                pending.append(_op("pop", "S"))
            return
        frame = f"{sn}({x.data})"
        b.step((f"{where}非空：" if parent else f"调用 {_FN[order]}(T)，") + f"进入 {frame}，T 指向 {x.data}，压入一帧。",
               *take(), _op("push", "S", value=frame), _op("focus", f"T.{x.data}"),
               _op("edge", f"T.{parent}-{x.data}") if parent else None,
               _op("pointer", name="T", target=f"T.{x.data}"), _op("line", "CODE", n=3))
        for k in _BODY[order]:
            if k == "V":
                out.append(x.data)
                b.step(f"访问根结点 {x.data}，输出 {x.data}。{cn}序列：{' '.join(out)}",
                       *take(), _op("append", "OUT", value=x.data), _op("focus", f"T.{x.data}", style="visited"),
                       _op("focus", f"T.{x.data}"), _op("pointer", name="T", target=f"T.{x.data}"), _op("line", "CODE", n=vline["V"]))
            elif k == "L":
                walk(x.left, f"{x.data} 的左子树", frame, x.data)
            else:
                walk(x.right, f"{x.data} 的右子树", frame, x.data)
        exit_ops = [_op("pop", "S"), _op("edge", f"T.{parent}-{x.data}", style="visited") if parent else None]
        if with_exit:
            b.step(f"{frame} 执行完毕，出栈" + (f"，回到 {caller}。" if caller else "。"),
                   *take(), *exit_ops, _op("focus", f"T.{x.data}"), _op("pointer", name="T", target=f"T.{x.data}"),
                   _op("line", "CODE", n=len(traverse_code(order))))
        else:
            pending.extend(o for o in exit_ops if o)

    walk(root, "", "", None)
    assert out == seq
    b.step(f"遍历结束，递归工作栈已空。{cn}序列：{' '.join(seq)}。每个结点恰好访问一次，时间 O(n)；栈最深 {sh.depth() + 1} 帧，空间 O(h)。",
           *take(), _op("pointer", name="T", target=None), _op("line", "CODE", n=0))
    return b.done()


# ---------------------------------------------------------------- level_order
LEVEL_CODE = [
    "void LevelOrder(BiTree T)",
    "{// 层次遍历：借助队列 Q",
    "  InitQueue(Q); EnQueue(Q, T);       // 根结点入队",
    "  while(!QueueEmpty(Q))",
    "  {",
    "    DeQueue(Q, p); cout<<p->data;    // 队头出队并访问",
    "    if(p->lchild) EnQueue(Q, p->lchild);",
    "    if(p->rchild) EnQueue(Q, p->rchild);",
    "  }",
    "}",
]


def build_level_order(tree: str | None = None) -> dict:
    t = _check_bin(tree, BOOK_TREE)
    sh = parse_tree(t)
    seq = ds.traverse(bin_node(t), "level")
    b = _B("层次遍历：一层一层从左往右", "借助队列：队头出队并访问，再把它的左、右孩子依次入队；队列空了遍历就结束。",
           [{"id": "T", "kind": "tree", "tree": t, "label": "二叉树 T"},
            {"id": "Q", "kind": "queue", "label": "队列 Q", "items": []},
            {"id": "OUT", "kind": "sequence", "label": "层序序列", "items": []},
            {"id": "CODE", "kind": "code", "lang": "c", "lines": LEVEL_CODE}])
    b.step(f"初始化队列，根结点 {sh.root} 入队。", _op("enqueue", "Q", value=sh.root), _op("focus", f"T.{sh.root}"),
           _op("line", "CODE", n=3))
    q, out = [sh.root], []
    while q:
        p = q.pop(0)
        out.append(p)
        kids = sh.children(p)
        ops = [_op("dequeue", "Q"), _op("append", "OUT", value=p), _op("focus", f"T.{p}", style="visited"), _op("focus", f"T.{p}"),
               _op("pointer", name="p", target=f"T.{p}"), _op("line", "CODE", n=6)]
        if not kids:
            b.step(f"队头 {p} 出队并访问；{p} 没有孩子，不入队。序列：{' '.join(out)}", *ops)
            continue
        b.step(f"队头 {p} 出队并访问。序列：{' '.join(out)}", *ops)
        l, r = sh.kids[p]
        names = "、".join((["左孩子 " + l] if l else []) + (["右孩子 " + r] if r else []))
        b.step(f"{p} 的{names}依次入队。", *[_op("enqueue", "Q", value=c) for c in kids],
               *[_op("focus", f"T.{c}") for c in kids], *[_op("edge", f"T.{p}-{c}") for c in kids],
               _op("pointer", name="p", target=f"T.{p}"), _op("line", "CODE", n=8 if r else 7))
        q += kids
    assert out == seq
    b.step(f"队列空，循环结束。层序序列：{' '.join(seq)}。每个结点进队、出队各一次，时间 O(n)。",
           _op("pointer", name="p", target=None), _op("line", "CODE", n=0))
    return b.done()


# ---------------------------------------------------------------- build_preorder
BUILD_CODE = [
    "void CreateBiTree(BiTree &T)",
    "{// 按先序次序输入结点的值（一个字符），创建二叉链表 T",
    "  cin>>ch;",
    "  if(ch=='#') T=NULL;             // 递归结束，建空树",
    "  else",
    "  {",
    "    T=new BiTNode; T->data=ch;    // 生成根结点",
    "    CreateBiTree(T->lchild);      // 递归创建左子树",
    "    CreateBiTree(T->rchild);      // 递归创建右子树",
    "  }",
    "}",
]


def partial_preorder(prefix: str) -> str:
    """先序串读到一半时已经建好的那部分树：没读到的位置一律当空（补 #）。"""
    need = 1 + 2 * sum(c != "#" for c in prefix) - len(prefix)
    return prefix + "#" * max(need, 0)


def build_build_preorder(input: str | None = None) -> dict:  # noqa: A002 —— 参数名与方案一致
    t = _check_bin(input, BOOK_BUILD)
    chars = list(t)
    n = len(parse_tree(t).nodes)
    b = _B("按先序次序建立二叉链表", "算法 5.3：逐个读入字符，读到 # 建空树并返回，否则生成结点、递归建左子树、再建右子树。",
           [{"id": "IN", "kind": "array", "label": "输入串（先序次序，# 表示空树）", "items": chars, "index_from": 1},
            {"id": "T", "kind": "tree", "tree": "#", "label": "二叉链表 T"},
            {"id": "S", "kind": "stack", "label": "递归工作栈", "items": []},
            {"id": "CODE", "kind": "code", "lang": "c", "lines": BUILD_CODE}])
    pos = 0

    def create(where: str, parent: str | None) -> None:
        nonlocal pos
        i, c = pos, chars[pos]
        pos += 1
        read = [_op("focus", f"IN[{i + 1}]", style="visited"), _op("focus", f"IN[{i + 1}]")]
        if c == "#":
            b.step(f"读入第 {i + 1} 个字符 #：{where or '整棵树'}为空，T=NULL，返回。",
                   *read, _op("pointer", name="T", target=None), _op("line", "CODE", n=4))
            return
        b.step(f"读入第 {i + 1} 个字符 {c}：生成结点 {c}" + (f"，作为{where}" if where else "，它是根") + f"；接着递归建 {c} 的左子树。",
               *read, _op("tree_set", "T", tree=partial_preorder("".join(chars[: i + 1]))), _op("focus", f"T.{c}"),
               _op("edge", f"T.{parent}-{c}") if parent else None, _op("push", "S", value=f"Create({c})"),
               _op("pointer", name="T", target=f"T.{c}"), _op("line", "CODE", n=7))
        create(f"{c} 的左子树", c)
        create(f"{c} 的右子树", c)
        # 右子树建完 = 这个结点建好了：出栈放进刚才那一步（读最后一个 # 的那一步）
        last = b.d["steps"][-1]
        last["ops"].append(_op("pop", "S"))
        if parent:
            last["ops"].append(_op("edge", f"T.{parent}-{c}", style="visited"))
        last.setdefault("_done", []).append(c)

    create("", None)
    for st in b.d["steps"]:
        xs = st.pop("_done", None)
        if xs:
            st["say"] += f"{'、'.join(xs)} 的左右子树都建好了，依次出栈返回。"
    root = t[0]
    b.step(f"输入读完，二叉链表建好了：{n} 个结点，对应 {n + 1} 个 #（n 个结点有 n+1 个空链域）。",
           _op("pointer", name="T", target=f"T.{root}"), _op("focus", f"T.{root}"), _op("line", "CODE", n=0))
    return b.done()


# ---------------------------------------------------------------- tree_terms
def _names(xs) -> str:
    return "、".join(xs)


def build_tree_terms(tree: str | None = None) -> dict:
    sh = parse_tree((tree or BOOK_GENERAL).strip())
    if sh.root is None:
        raise ScriptError("这是一棵空树，没有术语可标")
    what = "二叉树" if sh.binary else "树"
    n, leaves, depth, deg = len(sh.nodes), sh.leaves(), sh.depth(), sh.tree_degree()
    by_level: dict[int, list[str]] = {}
    for x in sh.level_order():
        by_level.setdefault(sh.level[x], []).append(x)
    b = _B(f"{what}的基本术语", f"在一棵 {n} 个结点的{what}上逐个认识：根、双亲 / 孩子 / 兄弟、结点的度、叶子、树的度、层次和深度。",
           [{"id": "T", "kind": "tree", "tree": sh.norm, "label": f"{what} T"},
            {"id": "N", "kind": "note", "label": "结论", "text": ""}])
    b.step(f"这是一棵有 {n} 个结点的{what}。下面逐个认识它的术语。", _op("note", "N", text=f"结点数 n = {n}"))
    r = sh.root
    b.step(f"{r} 是根结点：唯一没有双亲的结点，其余结点都是它的子孙。", _op("focus", f"T.{r}"), _op("label", f"T.{r}", text="根"))
    # 双亲 / 孩子 / 兄弟：挑一个至少两个孩子的非根结点，没有就用根
    cand = [x for x in sh.level_order() if x != r and sh.degree(x) >= 2] or [x for x in sh.level_order() if sh.degree(x) >= 2] \
        or [x for x in sh.level_order() if sh.degree(x) >= 1]
    if cand:
        p = cand[0]
        cs = sh.children(p)
        sib = f"{_names(cs)} 有同一个双亲，互为兄弟。" if len(cs) >= 2 else ""
        b.step(f"{p} 的孩子是 {_names(cs)}，{p} 是它们的双亲。{sib}",
               _op("clear", "T"), _op("focus", f"T.{p}"), _op("label", f"T.{p}", text="双亲"),
               *[_op("focus", f"T.{c}") for c in cs], *[_op("label", f"T.{c}", text="孩子") for c in cs],
               *[_op("edge", f"T.{p}-{c}") for c in cs])
    first = True
    for lv, xs in by_level.items():
        ops = [_op("clear", "T")] if first else []
        first = False
        ops += [_op("focus", f"T.{x}") for x in xs] + [_op("label", f"T.{x}", text=f"度 {sh.degree(x)}") for x in xs]
        desc = "，".join(f"{x} 的度为 {sh.degree(x)}" for x in xs)
        b.step(("结点拥有的子树数叫结点的度。" if lv == 1 else "") + f"第 {lv} 层：{desc}。", *ops)
    branch = [x for x in sh.order if sh.degree(x) > 0]
    b.step(f"度为 0 的结点叫叶子（终端结点）：{_names(leaves)}，共 {len(leaves)} 个；度不为 0 的叫分支结点，共 {len(branch)} 个。",
           *[_op("focus", f"T.{x}", style="visited") for x in leaves], *[_op("focus", f"T.{x}") for x in leaves],
           *[_op("label", f"T.{x}", text="叶子") for x in leaves])
    top = [x for x in sh.order if sh.degree(x) == deg]
    b.step(f"树的度是树内各结点度的最大值：{_names(top)} 的度为 {deg}，所以这棵{what}的度是 {deg}。",
           *[_op("focus", f"T.{x}") for x in top], _op("note", "N", text=f"结点 {n} 个 · 叶子 {len(leaves)} 个 · 树的度 {deg}"))
    first = True
    for lv, xs in by_level.items():
        ops = [_op("clear", "T"), *[_op("focus", f"T.{x}", style="visited") for x in leaves]] if first else []
        ops += [_op("focus", f"T.{x}") for x in xs] + [_op("label", f"T.{x}", text=f"第 {lv} 层") for x in xs]
        say = ("结点的层次从根开始定义：根为第 1 层，根的孩子为第 2 层。" if first else "") + f"第 {lv} 层：{_names(xs)}。"
        first = False
        b.step(say, *ops)
    deep = by_level[depth]
    b.step(f"树中结点的最大层次叫树的深度（高度）：最深的是第 {depth} 层的 {_names(deep)}，所以深度为 {depth}。",
           *[_op("focus", f"T.{x}") for x in deep],
           _op("note", "N", text=f"结点 {n} 个 · 叶子 {len(leaves)} 个 · 树的度 {deg} · 深度 {depth}"))
    return b.done()


# ---------------------------------------------------------------- binary_shapes
SHAPES = [
    ("#", "(a) 空二叉树", "(a) 空二叉树：一个结点也没有。"),
    ("A##", "(b) 仅有根", "(b) 只有根结点：左、右子树都为空。"),
    ("AB###", "(c) 右子树空", "(c) 右子树为空：根只有左子树 B。"),
    ("A#C##", "(d) 左子树空", "(d) 左子树为空：根只有右子树 C。注意 (c) 和 (d) 是两棵不同的二叉树——子树分左右，次序不能颠倒。"),
    ("AB##C##", "(e) 左右都有", "(e) 左、右子树均非空。"),
]


def build_binary_shapes() -> dict:
    b = _B("二叉树的五种基本形态", "二叉树要么是空树，要么由根、左子树、右子树组成（左右有次序），所以只有五种基本形态。",
           [{"id": "T", "kind": "tree", "tree": "#", "label": "二叉树"},
            {"id": "SH", "kind": "sequence", "label": "五种基本形态", "items": []},
            {"id": "N", "kind": "note", "label": "定义", "text": "二叉树 = 空树，或 根 + 左子树 + 右子树（左右子树有次序）"}])
    for tree, name, say in SHAPES:
        sh = parse_tree(tree)
        ops = [_op("tree_set", "T", tree=tree), _op("append", "SH", value=name)]
        if sh.root:
            ops += [_op("focus", f"T.{sh.root}", style="visited")]
            ops += [_op("focus", f"T.{c}") for c in sh.children(sh.root)] + [_op("edge", f"T.{sh.root}-{c}") for c in sh.children(sh.root)]
        b.step(say, *ops)
    b.step("任何一棵二叉树都是这五种形态之一，而且它的每棵子树也是。树的子树不分左右，(c)(d) 在树里算同一种；二叉树要分。",
           _op("note", "N", text="五种：空 · 仅根 · 右子树空 · 左子树空 · 左右都有"))
    return b.done()


# ---------------------------------------------------------------- seq_storage
def build_seq_storage(tree: str | None = None) -> dict:
    t = _check_bin(tree, BOOK_TREE, max_depth=5)
    root = bin_node(t)
    arr = ds.seq_storage(root)          # 下标 0 不用，缺位 None
    size = len(arr) - 1
    pos: dict[str, int] = {v: k for k, v in enumerate(arr) if v is not None}
    b = _B("二叉树的顺序存储结构", "按完全二叉树给结点编号（根 1，结点 i 的左孩子 2i、右孩子 2i+1），编号 i 的结点存进 bt[i-1]，没有结点的位置记 #。",
           [{"id": "T", "kind": "tree", "tree": t, "label": "二叉树 T"},
            {"id": "BT", "kind": "array", "label": "顺序存储 bt[ ]", "items": [""] * size, "index_from": 0},
            {"id": "N", "kind": "note", "label": "编号规则", "text": "根为 1；结点 i 的左孩子 2i，右孩子 2i+1，双亲 ⌊i/2⌋"}])
    b.step(f"按完全二叉树的编号规则给结点编号，一共要 {size} 个单元（最大编号是 {size}）。")
    for k in range(1, size + 1):
        x = arr[k]
        if x is None:
            continue
        rel = "根" if k == 1 else f"{arr[k // 2]}（编号 {k // 2}）的{'左' if k % 2 == 0 else '右'}孩子，编号 {k // 2}×2{'' if k % 2 == 0 else '+1'} = {k}"
        b.step(f"{x} 是{rel}，存进 bt[{k - 1}]。", _op("focus", f"T.{x}", style="visited"), _op("focus", f"T.{x}"),
               _op("label", f"T.{x}", text=str(k)), _op("set", f"BT[{k - 1}]", value=x), _op("focus", f"BT[{k - 1}]", style="visited"),
               _op("focus", f"BT[{k - 1}]"))
    holes = [k for k in range(1, size + 1) if arr[k] is None]
    if holes:
        b.step(f"编号 {'、'.join(map(str, holes))} 的位置没有结点，对应单元留空记 #，白白占了 {len(holes)} 个单元。",
               *[_op("set", f"BT[{k - 1}]", value="#") for k in holes], *[_op("focus", f"BT[{k - 1}]") for k in holes])
    b.step("顺序存储适合完全二叉树（一个单元也不浪费）；一般二叉树会浪费空间，最坏的右单支树深度 k 就要 2^k−1 个单元。",
           _op("note", "N", text=f"本树 {len(pos)} 个结点占 {size} 个单元，空 {len(holes)} 个"))
    return b.done()


# ---------------------------------------------------------------- props_count
def full_tree(k: int) -> str:
    """深度 k 的满二叉树，结点按层序编号取字母 A、B、C……（扩展先序串）。"""
    m = 2 ** k - 1

    def rec(i: int) -> str:
        return "#" if i > m else chr(ord("A") + i - 1) + rec(2 * i) + rec(2 * i + 1)

    return rec(1)


def build_props_count(k: int | None = None) -> dict:
    k = int(k or 4)
    if not 1 <= k <= 6:
        raise ScriptError("深度 k 要在 1～6 之间")
    draw = k <= 4
    scene: list[dict] = []
    if draw:
        scene.append({"id": "T", "kind": "tree", "tree": full_tree(k), "label": f"深度为 {k} 的满二叉树"})
    scene += [{"id": "CNT", "kind": "array", "label": "第 i 层至多结点数", "items": [""] * k, "index_from": 1},
              {"id": "SUM", "kind": "sequence", "label": "累计至多结点数", "items": []},
              {"id": "N", "kind": "note", "label": "性质", "text": ""}]
    b = _B("二叉树的性质：逐层数结点", f"从第 1 层数到第 {k} 层：第 i 层至多 2^(i−1) 个结点，深度为 {k} 的二叉树至多 2^{k}−1 个结点。", scene)
    b.step("性质 1：在二叉树的第 i 层上至多有 2^(i−1) 个结点（i ≥ 1）。从第 1 层开始数。",
           _op("note", "N", text="性质 1：第 i 层至多 2^(i−1) 个结点"))
    total = 0
    lv_nodes: dict[int, list[str]] = {}
    if draw:
        sh = parse_tree(full_tree(k))
        for x in sh.level_order():
            lv_nodes.setdefault(sh.level[x], []).append(x)
    for i in range(1, k + 1):
        c = 2 ** (i - 1)
        total += c
        say = "第 1 层只有根：2^0 = 1 个。" if i == 1 else \
            f"第 {i} 层：上一层每个结点至多两个孩子，{2 ** (i - 2)}×2 = 2^{i - 1} = {c} 个。累计 {total} 个。"
        ops = [_op("set", f"CNT[{i}]", value=str(c)), _op("focus", f"CNT[{i}]", style="visited"), _op("focus", f"CNT[{i}]"),
               _op("append", "SUM", value=str(total))]
        ops += [_op("focus", f"T.{x}", style="visited") for x in lv_nodes.get(i, [])] + [_op("focus", f"T.{x}") for x in lv_nodes.get(i, [])]
        b.step(say, *ops)
    assert total == 2 ** k - 1
    b.step(f"性质 2：深度为 {k} 的二叉树至多 1+2+…+2^{k - 1} = 2^{k}−1 = {total} 个结点；恰好这么多的叫满二叉树。",
           _op("note", "N", text=f"性质 2：深度为 k 的二叉树至多 2^k−1 个结点（k={k}：{total} 个）"))
    if draw:
        root = bin_node(full_tree(k))
        n0, n = ds.count_leaves(root), ds.count_nodes(root)
        leaves = lv_nodes[k]
        b.step(f"性质 3：任何二叉树的叶子数 n0 = 度为 2 的结点数 n2 + 1。这棵满二叉树 n0 = {n0}，n2 = {n - n0}，{n0} = {n - n0} + 1。",
               *[_op("focus", f"T.{x}") for x in leaves], _op("note", "N", text=f"性质 3：n0 = n2 + 1（这里 {n0} = {n - n0} + 1）"))
    return b.done()


# ================================================================ 入口
_BUILDERS = {
    "traverse": lambda p: build_traverse(p.get("tree"), p.get("order")),
    "level_order": lambda p: build_level_order(p.get("tree")),
    "build_preorder": lambda p: build_build_preorder(p.get("input") or p.get("tree")),
    "tree_terms": lambda p: build_tree_terms(p.get("tree")),
    "binary_shapes": lambda p: build_binary_shapes(),
    "seq_storage": lambda p: build_seq_storage(p.get("tree")),
    "props_count": lambda p: build_props_count(p.get("k")),
}


def build(kind: str, params: dict | None = None) -> dict:
    """确定性剧本：kind ∈ KINDS。参数非法抛 ScriptError。"""
    if kind not in _BUILDERS:
        raise ScriptError(f"没有这种确定性剧本：{kind}（可用：{'、'.join(KINDS)}）")
    return _BUILDERS[kind](dict(params or {}))


# ================================================================ 规则匹配
_CN_NUM = {"两": 2, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10, "十一": 11, "十二": 12,
           "十三": 13, "十四": 14, "十五": 15, "十六": 16, "十七": 17, "十八": 18, "十九": 19, "二十": 20}
_NUM = r"(\d+|二十|十[一二三四五六七八九]?|[两二三四五六七八九])"


def _num(s: str) -> int:
    return int(s) if s.isdigit() else _CN_NUM[s]


def _order_of(text: str) -> str | None:
    if re.search(r"层次遍历|层序|按层|广度优先|层次.{0,4}遍历", text):
        return "level"
    for pat, o in ((r"先序|前序|先根", "pre"), (r"中序|中根", "in"), (r"后序|后根", "post")):
        if re.search(pat, text):
            return o
    return None


def find_tree(text: str) -> str | None:
    """从一句话里找树：扩展先序串（含 #）或括号表示（A(B,C)）；找不到 / 都不合法返回 None。"""
    for m in re.finditer(r"[\w+\-*/^%#]*#[\w+\-*/^%#]*", text, re.ASCII):
        cand = m.group(0)
        if "(" in cand:
            continue
        try:
            sh = parse_tree(cand)
        except ScriptError:
            continue
        if sh.root is not None:
            return sh.norm
    for m in re.finditer(r"[A-Za-z0-9]\(", text):
        st = m.start()
        end = _matching(text, st + 1)
        if end < 0:
            continue
        try:
            return parse_tree(text[st: end + 1]).norm
        except ScriptError:
            continue
    return None


def gen_binary(n: int, max_depth: int = 5, seed: int | None = None) -> str:
    """n 个结点的确定性"随机形状"二叉树（结点名按先序 A、B、C……），深度不超过 max_depth。"""
    n = max(1, min(n, MAX_NODES))
    state = (seed if seed is not None else n * 7919 + 17) & 0x7FFFFFFF
    slots = {1}
    while len(slots) < n:
        cand = sorted(c for k in slots for c in (2 * k, 2 * k + 1) if c not in slots and c < 2 ** max_depth)
        state = (state * 1103515245 + 12345) & 0x7FFFFFFF
        slots.add(cand[state % len(cand)])
    names = iter("ABCDEFGHIJKLMNOPQRSTUVWXYZ")

    def rec(k: int) -> str:
        return "#" if k not in slots else next(names) + rec(2 * k) + rec(2 * k + 1)

    return rec(1)


_DEG_PATTERN = [3, 2, 1, 2, 0, 1, 0, 0, 2, 0, 1, 0]


def gen_general(n: int) -> str:
    """n 个结点的一般树（结点名按层序 A、B、C……，度按固定模式分配）。"""
    n = max(1, min(n, MAX_NODES))
    kids: dict[str, list] = {"A": []}
    names = list("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
    q, used, i = ["A"], 1, 0
    while used < n:
        if not q:   # 模式把队列分空了：从最后一个结点继续往下长
            q = [names[used - 1]]
        x = q.pop(0)
        d = min(_DEG_PATTERN[i % len(_DEG_PATTERN)] or (1 if not q else 0), n - used)
        if x == "A":
            d = min(3, n - 1)
        i += 1
        for _ in range(d):
            c = names[used]
            used += 1
            kids[x].append(c)
            kids[c] = []
            q.append(c)
    return _general_text("A", kids)


_TERMS = (r"(?<![深高])度", r"叶子", r"根", r"层次", r"深度", r"双亲", r"孩子", r"兄弟", r"分支")


_KIND_PATTERNS: dict[str, str] = {
    "binary_shapes": r"五种|基本形态",
    "seq_storage": r"顺序存储|顺序结构|编号.{0,8}数组|数组.{0,6}存",
    "props_count": r"性质|至多|最多.{0,4}多少.{0,2}结点|2\s*\^|2 的.{0,3}次|满二叉树",
    "build_preorder": r"建立|建树|创建|CreateBiTree|构造二叉链表|输入.{0,6}先序",
    "level_order": r"层次遍历|层序|按层|广度优先|层次.{0,4}遍历",
    "traverse": r"先序|前序|先根|中序|中根|后序|后根|遍历",
}
# 后者被前者"吸收"：同一句里两种都命中时只算前者（"先序建立"不是遍历请求，"满二叉树的深度"不是术语请求……）
_ABSORBS: dict[str, tuple[str, ...]] = {
    "build_preorder": ("traverse",),
    "level_order": ("traverse",),
    "binary_shapes": ("tree_terms",),
    "seq_storage": ("tree_terms",),
    "props_count": ("tree_terms",),
}
# 比较 / 退化 / 区别之类的复合请求：确定性剧本只演一件事，交给模型写
_COMPOUND = r"比较|对比|区别|不同|退化|变成|顺便|同时|分别|以及|vs|VS"


def request_kinds(text: str) -> list[str]:
    """话里命中的剧本种类（已按 _ABSORBS 去掉被吸收的），按 KINDS 顺序。"""
    text = text or ""
    got = {k for k, pat in _KIND_PATTERNS.items() if re.search(pat, text)}
    hits = sum(bool(re.search(p, text)) for p in _TERMS)
    if re.search(r"术语", text) or hits >= 2 or (hits >= 1 and re.search(r"标出|标上|标注|标一下", text)):
        got.add("tree_terms")
    for k, gone in _ABSORBS.items():
        if k in got:
            got -= set(gone)
    return [k for k in KINDS if k in got]


def match_request(text: str, tree: str | None = None, order: str | None = None) -> tuple[str, dict] | None:
    """一句话 → (kind, params)；匹配不到返回 None（交给模型写剧本）。

    **种类只由原话决定**：话里命中两种以上（如"中序遍历……再比较满二叉树的深度"）或是比较 / 退化类的复合请求 → None。
    tree / order 是工具参数里显式给的：tree 优先于话里找到的树；order 只在原话是遍历请求时才用（不会把"标出度和层次"变成遍历）。
    显式给的 tree 不合法会抛 ScriptError（stage_demo.deterministic 会先把非法参数丢掉再调这里）。"""
    text = (text or "").strip()
    if tree is not None and str(tree).strip():
        tree = parse_tree(str(tree)).norm
    else:
        tree = find_tree(text)
    if order not in (None, "", "pre", "in", "post", "level"):
        order = None
    kinds = request_kinds(text)
    if len(kinds) != 1 or (kinds[0] != "binary_shapes" and re.search(_COMPOUND, text)):
        return None
    kind = kinds[0]
    m = re.search(_NUM + r"\s*个\s*结点", text)
    count = _num(m.group(1)) if m else None
    if count is not None and not 1 <= count <= MAX_NODES:
        count = None
    bintree = tree if tree and "(" not in tree else None

    def bt(max_depth: int = 6) -> str | None:
        if bintree:
            return bintree
        return gen_binary(count, max_depth=max_depth) if count else None

    if kind == "binary_shapes":
        return "binary_shapes", {}
    if kind == "seq_storage":
        return "seq_storage", {"tree": bt(5)}
    if kind == "props_count":
        km = re.search(r"深度\s*(?:为|是|=|k\s*=)?\s*" + _NUM, text) or re.search(r"k\s*=\s*(\d)", text)
        k = _num(km.group(1)) if km else None
        return "props_count", {"k": k if k and 1 <= k <= 6 else None}
    if kind == "build_preorder":
        return "build_preorder", {"input": bt()}
    if kind == "level_order":
        return "level_order", {"tree": bt()}
    if kind == "traverse":
        o = _order_of(text) or order or "pre"
        if o == "level":
            return "level_order", {"tree": bt()}
        return "traverse", {"tree": bt(), "order": o}
    # tree_terms
    if tree:
        return "tree_terms", {"tree": tree}
    if count:
        return "tree_terms", {"tree": gen_binary(count) if "二叉树" in text else gen_general(count)}
    return "tree_terms", {"tree": BOOK_TREE if "二叉树" in text else None}


# ================================================================ brief 用的小结
def scene_text(script: dict) -> list[str]:
    """画面上有什么（给小灯看）：树写出遍历序列与统计，其余写标签。"""
    out = []
    for s in script["scene"]:
        k, lab = s["kind"], s.get("label") or s["id"]
        if k == "tree":
            sh = parse_tree(s.get("tree") or "#")
            if sh.root is None:
                out.append(f"{lab}（{s['id']}）：开始是空树")
            elif sh.binary:
                root = bin_node(sh.norm)
                seqs = {o: "".join(ds.traverse(root, o)) for o in ("pre", "in", "post", "level")}
                out.append(f"{lab}（{s['id']}，扩展先序串 {sh.norm}）：先序 {seqs['pre']}，中序 {seqs['in']}，后序 {seqs['post']}，层序 {seqs['level']}；"
                           f"{ds.count_nodes(root)} 个结点、{ds.count_leaves(root)} 个叶子、深度 {ds.depth(root)}")
            else:
                out.append(f"{lab}（{s['id']}，括号表示 {sh.norm}）：{len(sh.nodes)} 个结点、叶子 {_names(sh.leaves())}、树的度 {sh.tree_degree()}、深度 {sh.depth()}")
        elif k == "code":
            out.append(f"代码（{s.get('lang') or 'c'}，{len(s.get('lines') or [])} 行，当前行高亮）")
        elif k == "note":
            out.append(f"说明框「{lab}」")
        else:
            cn = {"array": "数组", "list": "单链表", "stack": "栈", "queue": "队列", "sequence": "序列"}[k]
            out.append(f"{cn}「{lab}」（{s['id']}）")
    return out


def final_text(script: dict) -> list[str]:
    """播完时各容器里是什么。"""
    last = simulate(script)[-1]["scenes"]
    labels = {s["id"]: s.get("label") or s["id"] for s in script["scene"]}
    out = []
    for sid, st in last.items():
        k = st["kind"]
        if k in ("stack", "queue", "sequence", "array", "list") and st["items"]:
            out.append(f"{labels[sid]} = {' '.join(x if x != '' else '·' for x in st['items'])}")
        elif k == "note" and st["text"]:
            out.append(f"{labels[sid]}：{st['text']}")
        elif k == "tree" and st["labels"]:
            out.append(f"{labels[sid]} 结点旁的标注：" + "，".join(f"{a}「{b}」" for a, b in st["labels"].items()))
    return out

