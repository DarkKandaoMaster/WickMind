"""线性结构与查找的确定性参考实现（教材第 2、3、4、7 章），纯 Python、无依赖。

覆盖的算法演示（前端 ``algoviz/_linear.js`` + 各追踪器，``node tools/algoviz_check.mjs`` 对拍）：

- ``linked_list_insert`` / ``linked_list_delete``：算法 2.9 / 2.10，带头结点的单链表，位置 i 从 1 起；
  i 不合法时按教材返回 ERROR（插入合法位置 1..n+1，删除 1..n）。
- ``seq_stack``：算法 3.1～3.4 顺序栈（top 指向栈顶元素的上一个位置，栈满 top-base==stacksize）。
- ``circular_queue``：算法 3.11～3.14 循环队列（少用一个元素空间，队满 (rear+1)%MAXQSIZE==front）。
- ``kmp_next``：算法 4.3 next / 算法 4.4 nextval（数组下标从 1 起，列表第 k 项 = next[k+1]）。
- ``kmp_match``：算法 4.1 BF / 算法 4.2 KMP，返回位置（从 1 起，0 = 匹配失败）与字符比较次数
  （KMP 里 j==0 的那一轮不比较字符，不计数）。
- ``bst_insert`` / ``bst_search`` / ``bst_delete``：算法 7.5 / 7.6、7.4、7.7（删除左右子树都不空时用中序直接前驱替代）。
- ``hash_linear``：除留余数法 H(key)=key%p + 线性探测 Hi=(H0+i)%m（算法 7.10）；比较次数与平均查找长度按例 7.3 的口径
  （查找失败的入口是 0..p-1，碰到空单元也算一次比较）。

参数规整（``normalize``）与 JS 端同规则，非法输入抛 ValueError（中文）。
"""
from __future__ import annotations

import re

__all__ = ["ALGOS", "DEFAULTS", "normalize", "run", "input_text", "result_lines",
           "list_insert", "list_delete", "seq_stack", "circular_queue", "get_next", "get_nextval", "index_match",
           "bst_build", "bst_search", "bst_delete", "hash_build", "hash_search"]

ALGOS = ["linked_list_insert", "linked_list_delete", "seq_stack", "circular_queue", "kmp_next", "kmp_match",
         "bst_insert", "bst_search", "bst_delete", "hash_linear"]

BOOK_LIST = ["a", "b", "c", "d", "e"]                                         # 图 2.15 的线性表 (a, b, c, d, e)
BOOK_STACK = ["push 1", "push 2", "push 3", "pop", "push 4", "push 5", "push 6", "push 7", "pop", "top"]
BOOK_QUEUE = ["enq J1", "enq J2", "enq J3", "enq J4", "enq J5", "deq", "deq", "deq", "deq",
              "enq J6", "enq J7", "enq J8", "enq J9", "enq J10", "deq"]       # 图 3.14（MAXQSIZE = 6）
BOOK_BST_BUILD = [45, 24, 53, 45, 12, 24, 90]                                  # 图 7.8
BOOK_BST_SEARCH = [45, 12, 53, 3, 37, 100, 24, 61, 90, 78]                     # 按此次序插入得到图 7.5(a)
BOOK_BST_DELETE = [53, 17, 78, 9, 45, 70, 94, 23, 60, 75, 88]                  # 图 7.10(c)
BOOK_HASH = [19, 14, 23, 1, 68, 20, 84, 27, 55, 11, 10, 79]                    # 例 7.2 / 7.3

DEFAULTS: dict[str, dict] = {
    "linked_list_insert": {"list": BOOK_LIST, "e": "x"},
    "linked_list_delete": {"list": BOOK_LIST},
    "seq_stack": {"size": 5, "ops": BOOK_STACK},
    "circular_queue": {"size": 6, "ops": BOOK_QUEUE},
    "kmp_next": {"pattern": "abaabcac"},                                      # 图 4.10
    "kmp_match": {"text": "abaabaabcde", "pattern": "abaabc"},                # 例 4.1
    "bst_insert": {"keys": BOOK_BST_BUILD},
    "bst_search": {"keys": BOOK_BST_SEARCH, "key": 100},
    "bst_delete": {"keys": BOOK_BST_DELETE, "key": 78},
    "hash_linear": {"keys": BOOK_HASH, "m": 16, "p": 13},
}

MAX_LIST, MAX_OPS, MAX_KEYS, MAX_HASH = 8, 24, 15, 15
_SPLIT = re.compile(r"[\s,，、;；]+")
_OP_SPLIT = re.compile(r"[,，;；、\n]+")
_INT = re.compile(r"^-?\d+$")


# ---------------------------------------------------------------- 规整小工具（与 _linear.js 的 AV.L.* 同规则）
def _js_str(x) -> str:
    if isinstance(x, bool):
        return "true" if x else "false"
    if isinstance(x, float) and x.is_integer():
        return str(int(x))
    return str(x)


def _empty(v) -> bool:
    return v is None or v == "" or (isinstance(v, list) and not v)


def _tokens(raw) -> list[str]:
    if isinstance(raw, list):
        return [_js_str(x).strip() for x in raw]
    return [x for x in _SPLIT.split(_js_str(raw)) if x != ""]


def _item(s: str, what: str) -> str:
    if not s or len(s) > 4 or re.search(r"\s", s):
        raise ValueError(f"{what}「{s}」不行：每个元素 1～4 个字符，不含空格")
    return s


def _int(v, lo: int, hi: int, what: str) -> int:
    if isinstance(v, bool):
        raise ValueError(f"{what}要是整数")
    s = _js_str(v).strip()
    if not _INT.match(s):
        raise ValueError(f"{what}要是整数：「{s}」不行")
    n = int(s)
    if n < lo or n > hi:
        raise ValueError(f"{what}要在 {lo}～{hi} 之间：{n} 不行")
    return n


def _ints(raw, lo: int, hi: int, max_n: int, what: str, unique: bool = False) -> list[int]:
    out = [_int(x, lo, hi, what) for x in _tokens(raw)]
    if not out:
        raise ValueError(f"至少要 1 个{what}")
    if len(out) > max_n:
        raise ValueError(f"{what}最多 {max_n} 个（现在 {len(out)} 个）")
    if unique and len(set(out)) != len(out):
        raise ValueError(f"{what}不能重复")
    return out


def _bool(v, what: str) -> bool:
    if v is None or v == "":
        return False
    if v is True or v is False:
        return v
    s = _js_str(v).strip().lower()
    if s in ("true", "1", "yes", "是"):
        return True
    if s in ("false", "0", "no", "否"):
        return False
    raise ValueError(f"{what}只能是 true 或 false")


def _text(v, max_len: int, what: str) -> str:
    s = "".join(_js_str(v).split()) if v is not None else ""
    if not s:
        raise ValueError(f"{what}不能为空")
    if len(s) > max_len:
        raise ValueError(f"{what}最多 {max_len} 个字符（现在 {len(s)} 个）")
    return s


_OPS = {"seq_stack": {"push": 1, "pop": 0, "top": 0}, "circular_queue": {"enq": 1, "deq": 0}}


def _ops(raw, algo: str) -> list[str]:
    spec = _OPS[algo]
    items = [_js_str(x) for x in raw] if isinstance(raw, list) else [x for x in _OP_SPLIT.split(_js_str(raw))]
    out = []
    for it in items:
        t = it.split()
        if not t:
            continue
        name = t[0].lower()
        if name not in spec:
            raise ValueError(f"操作「{it.strip()}」看不懂：只能是 " + " / ".join(
                f"{k} X" if n else k for k, n in spec.items()))
        if len(t) != 1 + spec[name]:
            raise ValueError(f"操作「{it.strip()}」" + ("要带一个元素值" if spec[name] else "不带参数"))
        out.append(name + (" " + _item(t[1], "元素") if spec[name] else ""))
    if not out:
        raise ValueError("至少要 1 个操作")
    if len(out) > MAX_OPS:
        raise ValueError(f"操作最多 {MAX_OPS} 个（现在 {len(out)} 个）")
    return out


def normalize(algo: str, p: dict | None) -> dict:
    """校验并规整参数（与 JS 端 tracer.normalize 同规则）；非法抛 ValueError。"""
    if algo not in ALGOS:
        raise ValueError(f"没有这个算法演示：{algo}")
    p = dict(p or {})
    d = DEFAULTS[algo]
    if algo in ("linked_list_insert", "linked_list_delete"):
        lst = list(d["list"]) if _empty(p.get("list")) else [_item(x, "元素") for x in _tokens(p["list"])]
        if not lst:
            raise ValueError("链表至少要 1 个元素")
        if len(lst) > MAX_LIST:
            raise ValueError(f"链表最多 {MAX_LIST} 个元素（现在 {len(lst)} 个）")
        n = len(lst)
        if algo == "linked_list_insert":
            i = min(3, n + 1) if _empty(p.get("i")) else _int(p["i"], 0, 20, "位置 i")
            e = d["e"] if _empty(p.get("e")) else _item(_js_str(p["e"]).strip(), "插入的元素 e")
            return {"list": lst, "i": i, "e": e}
        i = min(3, n) if _empty(p.get("i")) else _int(p["i"], 0, 20, "位置 i")
        return {"list": lst, "i": i}
    if algo in ("seq_stack", "circular_queue"):
        lo, hi = (2, 10) if algo == "seq_stack" else (3, 10)
        size = d["size"] if _empty(p.get("size")) else _int(p["size"], lo, hi, "最大容量" if algo == "seq_stack" else "MAXQSIZE")
        ops = list(d["ops"]) if _empty(p.get("ops")) else _ops(p["ops"], algo)
        return {"size": size, "ops": ops}
    if algo == "kmp_next":
        pat = d["pattern"] if _empty(p.get("pattern")) else _text(p["pattern"], 12, "模式串")
        return {"pattern": pat, "nextval": _bool(p.get("nextval"), "nextval ")}
    if algo == "kmp_match":
        mode = "kmp" if _empty(p.get("mode")) else _js_str(p["mode"]).strip().lower()
        if mode not in ("kmp", "bf"):
            raise ValueError("mode 只能是 kmp 或 bf")
        text = d["text"] if _empty(p.get("text")) else _text(p["text"], 24, "主串")
        pat = d["pattern"] if _empty(p.get("pattern")) else _text(p["pattern"], 10, "模式串")
        return {"text": text, "pattern": pat, "mode": mode, "nextval": mode == "kmp" and _bool(p.get("nextval"), "nextval ")}
    if algo in ("bst_insert", "bst_search", "bst_delete"):
        keys = list(d["keys"]) if _empty(p.get("keys")) else _ints(p["keys"], 1, 999, MAX_KEYS, "关键字")
        if algo == "bst_insert":
            return {"keys": keys}
        key = d["key"] if _empty(p.get("key")) else _int(p["key"], 1, 999, "要" + ("查找" if algo == "bst_search" else "删除") + "的关键字")
        return {"keys": keys, "key": key}
    # hash_linear
    keys = list(d["keys"]) if _empty(p.get("keys")) else _ints(p["keys"], 1, 999, MAX_HASH, "关键字", unique=True)
    m = d["m"] if _empty(p.get("m")) else _int(p["m"], 5, 20, "表长 m")
    pp = (d["p"] if m == d["m"] else _max_prime(m)) if _empty(p.get("p")) else _int(p["p"], 2, m, "除数 p")
    if len(keys) >= m:
        raise ValueError(f"关键字个数（{len(keys)}）要小于表长 m（{m}），表里至少留一个空单元")
    out = {"keys": keys, "m": m, "p": pp}
    if not _empty(p.get("key")):
        out["key"] = _int(p["key"], 1, 999, "要查找的关键字")
    return out


def _max_prime(m: int) -> int:
    """不大于 m 的最大质数（教材：p 一般取小于表长的最大质数）。"""
    for k in range(m, 1, -1):
        if all(k % d for d in range(2, int(k ** 0.5) + 1)):
            return k
    return 2  # pragma: no cover


# ---------------------------------------------------------------- 第 2 章 单链表
def list_insert(lst: list, i: int, e) -> dict:
    """算法 2.9：p 从头结点出发找第 i-1 个结点；p 用下标表示（0 = 头结点，k = 第 k 个结点，None = 空）。"""
    n, p, j = len(lst), 0, 0
    while p is not None and j < i - 1:
        p = p + 1 if p < n else None
        j += 1
    if p is None or j > i - 1:
        return {"result": list(lst), "ok": False, "j": j}
    return {"result": lst[:p] + [e] + lst[p:], "ok": True, "j": j}


def list_delete(lst: list, i: int) -> dict:
    """算法 2.10：循环条件是 p->next 非空（删除的合法位置只有 n 个）。"""
    n, p, j = len(lst), 0, 0
    while p < n and j < i - 1:
        p += 1
        j += 1
    if p >= n or j > i - 1:
        return {"result": list(lst), "ok": False, "j": j, "deleted": None}
    return {"result": lst[:p] + lst[p + 1:], "ok": True, "j": j, "deleted": lst[p]}


# ---------------------------------------------------------------- 第 3 章 顺序栈 / 循环队列
def seq_stack(ops: list[str], size: int) -> dict:
    st: list[str] = []
    res = []
    for op in ops:
        t = op.split()
        if t[0] == "push":
            if len(st) == size:
                res.append("ERROR")
            else:
                st.append(t[1])
                res.append("OK")
        elif t[0] == "pop":
            res.append(st.pop() if st else "ERROR")
        else:
            res.append(st[-1] if st else "ERROR")
    return {"stack": st, "top": len(st), "results": res}


def circular_queue(ops: list[str], size: int) -> dict:
    base: list = [None] * size
    front = rear = 0
    res = []
    for op in ops:
        t = op.split()
        if t[0] == "enq":
            if (rear + 1) % size == front:
                res.append("ERROR")
            else:
                base[rear] = t[1]
                rear = (rear + 1) % size
                res.append("OK")
        else:
            if front == rear:
                res.append("ERROR")
            else:
                res.append(base[front])
                base[front] = None
                front = (front + 1) % size
    q, k = [], front
    while k != rear:
        q.append(base[k])
        k = (k + 1) % size
    return {"queue": q, "front": front, "rear": rear, "slots": base, "length": (rear - front + size) % size, "results": res}


# ---------------------------------------------------------------- 第 4 章 串的模式匹配
def get_next(t: str) -> list[int]:
    """算法 4.3；返回 [next[1], …, next[m]]。"""
    m = len(t)
    T = " " + t
    nxt = [0] * (m + 1)
    i, j = 1, 0
    nxt[1] = 0
    while i < m:
        if j == 0 or T[i] == T[j]:
            i += 1
            j += 1
            nxt[i] = j
        else:
            j = nxt[j]
    return nxt[1:]


def get_nextval(t: str) -> list[int]:
    """算法 4.4；返回 [nextval[1], …, nextval[m]]。"""
    m = len(t)
    T = " " + t
    nv = [0] * (m + 1)
    i, j = 1, 0
    while i < m:
        if j == 0 or T[i] == T[j]:
            i += 1
            j += 1
            nv[i] = j if T[i] != T[j] else nv[j]
        else:
            j = nv[j]
    return nv[1:]


def index_match(s: str, t: str, mode: str = "kmp", nextval: bool = False) -> dict:
    """算法 4.1（bf）/ 4.2（kmp），pos = 1；返回 {pos（0 = 失败）, compares（字符比较次数）}。"""
    S, T = " " + s, " " + t
    n, m = len(s), len(t)
    nxt = [0] + (get_nextval(t) if nextval else get_next(t)) if mode == "kmp" else None
    i, j, cmp = 1, 1, 0
    while i <= n and j <= m:
        if mode == "bf":
            cmp += 1
            if S[i] == T[j]:
                i += 1
                j += 1
            else:
                i = i - j + 2
                j = 1
        else:
            if j == 0:
                i += 1
                j += 1
                continue
            cmp += 1
            if S[i] == T[j]:
                i += 1
                j += 1
            else:
                j = nxt[j]
    return {"pos": i - m if j > m else 0, "compares": cmp}


# ---------------------------------------------------------------- 第 7 章 二叉排序树
class _N:
    __slots__ = ("key", "left", "right")

    def __init__(self, key):
        self.key, self.left, self.right = key, None, None


def _insert(root, key):
    if root is None:
        return _N(key), True
    p = root
    while True:
        if key == p.key:
            return root, False
        nxt = p.left if key < p.key else p.right
        if nxt is None:
            if key < p.key:
                p.left = _N(key)
            else:
                p.right = _N(key)
            return root, True
        p = nxt


def _order(root, kind: str) -> list[int]:
    out: list[int] = []

    def walk(n):
        if not n:
            return
        if kind == "pre":
            out.append(n.key)
        walk(n.left)
        if kind == "in":
            out.append(n.key)
        walk(n.right)

    walk(root)
    return out


def _depth(n) -> int:
    return 1 + max(_depth(n.left), _depth(n.right)) if n else 0


def _build(keys):
    root, skipped = None, []
    for k in keys:
        root, ok = _insert(root, k)
        if not ok:
            skipped.append(k)
    return root, skipped


def bst_build(keys: list[int]) -> dict:
    root, skipped = _build(keys)
    return {"inorder": _order(root, "in"), "pre": _order(root, "pre"), "skipped": skipped, "depth": _depth(root)}


def bst_search(keys: list[int], key: int) -> dict:
    root, _ = _build(keys)
    path, t = [], root
    while t is not None:
        path.append(t.key)
        if key == t.key:
            return {"path": path, "found": True}
        t = t.left if key < t.key else t.right
    return {"path": path, "found": False}


def bst_delete(keys: list[int], key: int) -> dict:
    """算法 7.7（左右子树都不空时：中序直接前驱 *s 替代 *p，再删去 *s）。"""
    root, _ = _build(keys)
    p, f = root, None
    while p is not None:
        if p.key == key:
            break
        f = p
        p = p.left if p.key > key else p.right
    if p is None:
        return {"inorder": _order(root, "in"), "pre": _order(root, "pre"), "found": False, "case": None, "by": None}
    q = p
    if p.left and p.right:
        s = p.left
        while s.right:
            q, s = s, s.right
        p.key = s.key
        if q is not p:
            q.right = s.left
        else:
            q.left = s.left
        return {"inorder": _order(root, "in"), "pre": _order(root, "pre"), "found": True, "case": "both", "by": s.key}
    case = "leaf" if not p.left and not p.right else ("no-right" if not p.right else "no-left")
    p = p.left if not p.right else p.right
    if f is None:
        root = p
    elif q is f.left:
        f.left = p
    else:
        f.right = p
    return {"inorder": _order(root, "in"), "pre": _order(root, "pre"), "found": True, "case": case, "by": None}


# ---------------------------------------------------------------- 第 7 章 散列表（线性探测）
def hash_build(keys: list[int], m: int, p: int) -> dict:
    table: list = [None] * m
    cmps = []
    for k in keys:
        h0 = k % p
        for i in range(m):
            hi = (h0 + i) % m
            if table[hi] is None:
                table[hi] = k
                cmps.append(i + 1)
                break
    unsucc = []
    for h in range(p):
        c, idx = 1, h
        while table[idx] is not None and c < m:
            c += 1
            idx = (idx + 1) % m
        unsucc.append(c)
    return {"table": table, "cmps": cmps, "succ": [sum(cmps), len(keys)], "unsucc": [sum(unsucc), p], "unsucc_each": unsucc}


def hash_search(table: list, m: int, p: int, key: int) -> dict:
    """算法 7.10；返回 {pos（-1 = 不存在）, cmps（与关键字 / 空单元比较的次数）, probes（依次探测的地址）}。"""
    h0 = key % p
    probes = [h0]
    if table[h0] is None:
        return {"pos": -1, "cmps": 1, "probes": probes}
    if table[h0] == key:
        return {"pos": h0, "cmps": 1, "probes": probes}
    for i in range(1, m):
        hi = (h0 + i) % m
        probes.append(hi)
        if table[hi] is None:
            return {"pos": -1, "cmps": i + 1, "probes": probes}
        if table[hi] == key:
            return {"pos": hi, "cmps": i + 1, "probes": probes}
    return {"pos": -1, "cmps": m, "probes": probes}


# ---------------------------------------------------------------- 统一入口（对拍用：与 JS 追踪器 run().result 的键一致）
def run(algo: str, np: dict) -> dict:
    if algo == "linked_list_insert":
        r = list_insert(np["list"], np["i"], np["e"])
        return {"result": r["result"], "ok": r["ok"]}
    if algo == "linked_list_delete":
        r = list_delete(np["list"], np["i"])
        return {"result": r["result"], "ok": r["ok"], "deleted": r["deleted"]}
    if algo == "seq_stack":
        r = seq_stack(np["ops"], np["size"])
        return {"stack": r["stack"], "results": r["results"]}
    if algo == "circular_queue":
        r = circular_queue(np["ops"], np["size"])
        return {"queue": r["queue"], "front": r["front"], "rear": r["rear"], "results": r["results"]}
    if algo == "kmp_next":
        return {"next": get_next(np["pattern"]), "nextval": get_nextval(np["pattern"])} if np["nextval"] else {"next": get_next(np["pattern"])}
    if algo == "kmp_match":
        return index_match(np["text"], np["pattern"], np["mode"], np["nextval"])
    if algo == "bst_insert":
        r = bst_build(np["keys"])
        return {"inorder": r["inorder"], "pre": r["pre"], "skipped": r["skipped"]}
    if algo == "bst_search":
        return bst_search(np["keys"], np["key"])
    if algo == "bst_delete":
        r = bst_delete(np["keys"], np["key"])
        return {"inorder": r["inorder"], "pre": r["pre"], "found": r["found"], "case": r["case"]}
    if algo == "hash_linear":
        b = hash_build(np["keys"], np["m"], np["p"])
        out = {"table": b["table"], "cmps": b["cmps"], "succ": b["succ"], "unsucc": b["unsucc"]}
        if "key" in np:
            s = hash_search(b["table"], np["m"], np["p"], np["key"])
            out["search"] = {"pos": s["pos"], "cmps": s["cmps"]}
        return out
    raise ValueError(f"没有这个算法：{algo}")


# ---------------------------------------------------------------- 给小灯看的文字
_OP_CN = {"push": "入栈", "pop": "出栈", "top": "取栈顶", "enq": "入队", "deq": "出队"}


def _ops_text(ops: list[str]) -> str:
    return "、".join(_OP_CN[o.split()[0]] + (" " + o.split()[1] if " " in o else "") for o in ops)


def _frac(a: int, b: int) -> str:
    v = a / b
    return f"{a}/{b} = {v:.2f}".rstrip("0").rstrip(".") if v != int(v) else f"{a}/{b} = {int(v)}"


def input_text(algo: str, p: dict) -> str:
    if algo in ("linked_list_insert", "linked_list_delete"):
        s = f"单链表 ({', '.join(p['list'])})，i = {p['i']}"
        return s + (f"，e = {p['e']}" if algo == "linked_list_insert" else "")
    if algo == "seq_stack":
        return f"栈的最大容量 {p['size']}，操作：{_ops_text(p['ops'])}"
    if algo == "circular_queue":
        return f"MAXQSIZE = {p['size']}，操作：{_ops_text(p['ops'])}"
    if algo == "kmp_next":
        return f"模式串 {p['pattern']}" + ("，求 nextval" if p["nextval"] else "，求 next")
    if algo == "kmp_match":
        how = "BF 算法" if p["mode"] == "bf" else ("KMP 算法（用 nextval）" if p["nextval"] else "KMP 算法（用 next）")
        return f"主串 S = {p['text']}，模式 T = {p['pattern']}，{how}"
    if algo in ("bst_insert", "bst_search", "bst_delete"):
        s = "关键字序列 " + ", ".join(map(str, p["keys"]))
        if algo == "bst_search":
            s += f"，查找 {p['key']}"
        elif algo == "bst_delete":
            s += f"，删除 {p['key']}"
        return s
    s = f"关键字 {', '.join(map(str, p['keys']))}，表长 m = {p['m']}，H(key) = key % {p['p']}，线性探测"
    return s + (f"，再查找 {p['key']}" if "key" in p else "")


def result_lines(algo: str, p: dict) -> list[str]:
    r = run(algo, p)
    if algo == "linked_list_insert":
        n = len(p["list"])
        if not r["ok"]:
            return [f"i = {p['i']} 不合法（合法位置 1～{n + 1}），算法返回 ERROR，链表不变。"]
        return [f"插入后：({', '.join(r['result'])})。指针 p 从头结点出发后移 {p['i'] - 1} 次停在第 {p['i'] - 1} 个结点"
                f"{'（头结点）' if p['i'] == 1 else ''}，再 s->next=p->next; p->next=s（顺序不能反）。"]
    if algo == "linked_list_delete":
        n = len(p["list"])
        if not r["ok"]:
            return [f"i = {p['i']} 不合法（合法位置 1～{n}），算法返回 ERROR，链表不变。"]
        return [f"删除第 {p['i']} 个结点 {r['deleted']} 后：({', '.join(r['result']) or '空表'})。"
                "先用 q 保存被删结点，再 p->next=q->next，最后 delete q。"]
    if algo == "seq_stack":
        res = "，".join(f"{o.split()[0]}→{x}" if o.split()[0] != "push" else f"{o}→{x}" for o, x in zip(p["ops"], r["results"]))
        return [f"各操作结果：{res}。", f"最后栈里（栈底→栈顶）：{' '.join(r['stack']) or '空'}，top - base = {len(r['stack'])}。"]
    if algo == "circular_queue":
        res = "，".join(f"{o}→{x}" for o, x in zip(p["ops"], r["results"]))
        return [f"各操作结果：{res}。",
                f"最后 front = {r['front']}，rear = {r['rear']}，队列（队头→队尾）：{' '.join(r['queue']) or '空'}，长度 {len(r['queue'])}。"
                f"队空 front==rear，队满 (rear+1)%{p['size']}==front（少用一个单元）。"]
    if algo == "kmp_next":
        lines = [f"模式串 {p['pattern']} 的 next = {' '.join(map(str, r['next']))}（j 从 1 起）。"]
        if p["nextval"]:
            lines.append(f"nextval = {' '.join(map(str, r['nextval']))}。")
        return lines
    if algo == "kmp_match":
        pos = f"匹配成功，位置 {r['pos']}" if r["pos"] else "匹配失败，返回 0"
        extra = "" if p["mode"] == "bf" else f"；模式串的 {'nextval' if p['nextval'] else 'next'} = " + " ".join(
            map(str, get_nextval(p["pattern"]) if p["nextval"] else get_next(p["pattern"])))
        return [f"{pos}，共比较字符 {r['compares']} 次{extra}。"]
    if algo == "bst_insert":
        sk = f"；重复的 {', '.join(map(str, r['skipped']))} 不再插入" if r["skipped"] else ""
        return [f"建成的二叉排序树：先序 {' '.join(map(str, r['pre']))}，中序（有序）{' '.join(map(str, r['inorder']))}{sk}。"]
    if algo == "bst_search":
        return [f"查找 {p['key']}：依次与 {' → '.join(map(str, r['path']))} 比较，" + ("查找成功。" if r["found"] else "走到空指针，查找失败。")]
    if algo == "bst_delete":
        if not r["found"]:
            return [f"树中没有 {p['key']}，什么也不做。"]
        how = {"leaf": "是叶子，双亲对应指针置空", "no-right": "没有右子树，用左子树顶替", "no-left": "没有左子树，用右子树顶替",
               "both": "左右子树都不空，用中序直接前驱（左子树最右下结点）替代再删去它"}[r["case"]]
        return [f"删除 {p['key']}：{how}。删除后先序 {' '.join(map(str, r['pre']))}，中序 {' '.join(map(str, r['inorder']))}。"]
    cells = "，".join(f"{k}:{v}" for k, v in enumerate(r["table"]) if v is not None)
    lines = [f"散列表（地址:关键字）：{cells}；各关键字的比较次数（按插入顺序）{' '.join(map(str, r['cmps']))}。",
             f"ASL成功 = {_frac(*r['succ'])}，ASL失败 = {_frac(*r['unsucc'])}（失败入口 0～{p['p'] - 1}，遇空单元也算一次比较）。"]
    if "search" in r:
        s = r["search"]
        lines.append(f"查找 {p['key']}：" + (f"在地址 {s['pos']} 找到" if s["pos"] >= 0 else "查找失败") + f"，比较 {s['cmps']} 次。")
    return lines
