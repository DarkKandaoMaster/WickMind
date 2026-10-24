"""树和二叉树的确定性算法（教材第 5 章），纯 Python、无依赖。

约定与教材一致：
- 二叉树用"扩展先序串"表示，空树记 ``#``，例如 ``ABD##E##C#F##``（算法 5.3 的输入）；
  结点数据是单个字符，空白字符忽略。
- 哈夫曼树 HT 表按教材下标 1..2n-1，每行 ``[weight, parent, lchild, rchild]``，
  0 表示没有（返回的列表不含第 0 行，``ht[k-1]`` = 教材第 k 行）；前 n 行是叶子，第 n+i 行是第 i 次合并产生的新结点（算法 5.10）。
- 哈夫曼编码左 0 右 1，从叶子向上回溯（算法 5.11）。

前端 JS 追踪器（``agent/templates/generators/algoviz/*.js``）与本文件对拍，
改规则时两边一起改（``node tools/algoviz_check.mjs``）。
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass

__all__ = [
    "Node", "parse_preorder", "to_preorder", "traverse", "depth", "count_nodes",
    "count_leaves", "rebuild_pre_in", "huffman_build", "huffman_wpl", "huffman_codes",
    "seq_storage",
]


@dataclass
class Node:
    data: str
    left: "Node | None" = None
    right: "Node | None" = None


# ---------------------------------------------------------------- 建树 / 序列化

def parse_preorder(s: str, empty: str = "#") -> Node | None:
    """按扩展先序串建树（算法 5.3）。字符不足或有多余字符抛 ValueError。"""
    chars = [c for c in str(s) if not c.isspace()]
    if not chars:
        raise ValueError("先序串为空")
    pos = 0

    def build() -> Node | None:
        nonlocal pos
        if pos >= len(chars):
            raise ValueError("先序串字符不足：还缺空树标记 " + empty)
        c = chars[pos]
        pos += 1
        if c == empty:
            return None
        node = Node(c)
        node.left = build()
        node.right = build()
        return node

    root = build()
    if pos != len(chars):
        raise ValueError(f"先序串有多余字符：第 {pos + 1} 个字符起的 {''.join(chars[pos:])!r}")
    return root


def to_preorder(root: Node | None, empty: str = "#") -> str:
    out: list[str] = []

    def walk(n: Node | None) -> None:
        if n is None:
            out.append(empty)
            return
        out.append(n.data)
        walk(n.left)
        walk(n.right)

    walk(root)
    return "".join(out)


# ---------------------------------------------------------------- 遍历与统计

def traverse(root: Node | None, order: str) -> list[str]:
    """order ∈ pre / in / post / level。"""
    out: list[str] = []
    if order == "level":
        if root is None:
            return out
        q: deque[Node] = deque([root])
        while q:
            n = q.popleft()
            out.append(n.data)
            if n.left:
                q.append(n.left)
            if n.right:
                q.append(n.right)
        return out
    if order not in ("pre", "in", "post"):
        raise ValueError(f"未知遍历次序：{order}")

    def walk(n: Node | None) -> None:
        if n is None:
            return
        if order == "pre":
            out.append(n.data)
        walk(n.left)
        if order == "in":
            out.append(n.data)
        walk(n.right)
        if order == "post":
            out.append(n.data)

    walk(root)
    return out


def depth(root: Node | None) -> int:
    if root is None:
        return 0
    return max(depth(root.left), depth(root.right)) + 1


def count_nodes(root: Node | None) -> int:
    if root is None:
        return 0
    return count_nodes(root.left) + count_nodes(root.right) + 1


def count_leaves(root: Node | None) -> int:
    if root is None:
        return 0
    if root.left is None and root.right is None:
        return 1
    return count_leaves(root.left) + count_leaves(root.right)


# ---------------------------------------------------------------- 先序 + 中序还原

def rebuild_pre_in(pre: str, ino: str) -> Node | None:
    """由先序序列和中序序列还原二叉树；序列不匹配抛 ValueError。"""
    pre = "".join(c for c in str(pre) if not c.isspace())
    ino = "".join(c for c in str(ino) if not c.isspace())
    if len(pre) != len(ino):
        raise ValueError("先序与中序长度不同")
    if len(set(pre)) != len(pre):
        raise ValueError("结点字符有重复，无法唯一还原")
    if set(pre) != set(ino):
        raise ValueError("先序与中序的结点集合不同")
    if not pre:
        return None

    def build(p: str, i: str) -> Node | None:
        if not p:
            return None
        root = Node(p[0])
        k = i.index(p[0])
        root.left = build(p[1:k + 1], i[:k])
        root.right = build(p[k + 1:], i[k + 1:])
        return root

    def check(p: str, i: str) -> None:
        if not p:
            return
        k = i.find(p[0])
        if k < 0 or set(p[1:k + 1]) != set(i[:k]):
            raise ValueError("先序与中序不能对应同一棵二叉树")
        check(p[1:k + 1], i[:k])
        check(p[k + 1:], i[k + 1:])

    check(pre, ino)
    return build(pre, ino)


# ---------------------------------------------------------------- 哈夫曼

def _check_weights(weights: list[int]) -> list[int]:
    ws = [int(w) for w in weights]
    if len(ws) < 2:
        raise ValueError("至少要 2 个权值")
    if any(w <= 0 for w in ws):
        raise ValueError("权值必须是正整数")
    return ws


def huffman_build(weights: list[int]) -> dict:
    """算法 5.10 构造哈夫曼树。

    每轮在 1..i-1 中选 parent 为 0 且权值最小的两个结点 s1、s2（s1 最小；权值相等时下标小的优先），
    新结点放在第 i = n+1..2n-1 行，lchild = s1、rchild = s2。
    返回 ``{"ht": [第 1 行, …, 第 2n-1 行], "wpl": int, "steps": [{i, s1, s2, weight}]}``：
    ht 共 2n-1 行，``ht[k-1]`` 是教材第 k 行；行内 parent / lchild / rchild 都是教材下标（1 起，0 = 无）。
    """
    ws = _check_weights(weights)
    n = len(ws)
    m = 2 * n - 1
    ht = [[0, 0, 0, 0] for _ in range(m + 1)]
    for i in range(1, n + 1):
        ht[i][0] = ws[i - 1]
    steps: list[dict] = []
    for i in range(n + 1, m + 1):
        cand = [j for j in range(1, i) if ht[j][1] == 0]
        cand.sort(key=lambda j: (ht[j][0], j))
        s1, s2 = cand[0], cand[1]
        ht[s1][1] = i
        ht[s2][1] = i
        ht[i][2] = s1
        ht[i][3] = s2
        ht[i][0] = ht[s1][0] + ht[s2][0]
        steps.append({"i": i, "s1": s1, "s2": s2, "weight": ht[i][0]})
    wpl = sum(ht[i][0] for i in range(n + 1, m + 1))
    return {"ht": ht[1:], "wpl": wpl, "steps": steps}


def huffman_wpl(weights: list[int]) -> int:
    return huffman_build(weights)["wpl"]


def huffman_codes(weights: list[int], symbols: list[str] | None = None) -> dict[str, str]:
    """算法 5.11：从叶子向上回溯求编码，左 0 右 1。symbols 缺省为 "1".."n"（叶子下标）。"""
    ws = _check_weights(weights)
    n = len(ws)
    if symbols is None:
        symbols = [str(i) for i in range(1, n + 1)]
    symbols = [str(x) for x in symbols]
    if len(symbols) != n:
        raise ValueError("符号个数与权值个数不同")
    if len(set(symbols)) != n:
        raise ValueError("符号有重复")
    ht = [[0, 0, 0, 0]] + huffman_build(ws)["ht"]  # 补回第 0 行，按教材下标访问
    codes: dict[str, str] = {}
    for i in range(1, n + 1):
        cd: list[str] = []
        c, f = i, ht[i][1]
        while f != 0:
            cd.append("0" if ht[f][2] == c else "1")
            c, f = f, ht[f][1]
        codes[symbols[i - 1]] = "".join(reversed(cd))
    return codes


# ---------------------------------------------------------------- 顺序存储

def seq_storage(root: Node | None) -> list[str | None]:
    """按完全二叉树编号（根 1，左 2i，右 2i+1）放进数组；下标 0 不用，缺位为 None。"""
    if root is None:
        return [None]
    slots: dict[int, str] = {}

    def walk(n: Node | None, k: int) -> None:
        if n is None:
            return
        slots[k] = n.data
        walk(n.left, 2 * k)
        walk(n.right, 2 * k + 1)

    walk(root, 1)
    size = max(slots) + 1
    return [slots.get(k) for k in range(size)]
