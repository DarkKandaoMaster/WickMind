"""内部排序的确定性参考实现（教材第 8 章），纯 Python、无依赖。

与教材一致：记录存在 r[1..n]（r[0] 是监视哨 / 暂存单元），关键字非递减排序；
每个函数返回 ``{"result": 排好的关键字, "order": 排好后各记录在原序列里的下标（0 起，用来看稳定性）,
"passes": 每一趟结束后的关键字序列, ...}``。"一趟"的口径（与前端 JS 追踪器一致，题库出"第 k 趟结果"也按它）：

- 直接插入 / 折半插入：i = 2..n 每个 i 一趟（共 n-1 趟，没移动的趟也算）；
- 希尔：每个增量一趟（ShellInsert 一次）；
- 冒泡：while 循环每执行一次算一趟（某趟没有交换就结束，这一趟也算）；
- 快速：每调用一次 Partition 算一趟（按递归调用的先后），另给 ``pivots`` = 每趟枢轴落定的位置（1 起）；
- 简单选择：i = 1..n-1 每个 i 一趟；
- 堆排序：``passes[0]`` 是建好的初堆，之后每次"交换堆顶 + 重新调整"算一趟（共 n 项）；
- 归并（递归 MSort）：每调用一次 Merge 算一趟，另给 ``merges`` = 每次的 (low, mid, high)（1 起）；
- 基数（LSD，十进制）：每一位"分配 + 收集"算一趟（位数 = 最大关键字的位数）。

前端 ``agent/templates/generators/algoviz/*_sort.js`` 与本文件对拍（``node tools/algoviz_check.mjs``），改规则两边一起改。
"""
from __future__ import annotations

__all__ = [
    "DEFAULTS", "SORTS", "check_keys", "insertion_sort", "binary_insertion_sort", "shell_sort", "default_gaps",
    "bubble_sort", "quick_sort", "selection_sort", "heap_sort", "merge_sort", "radix_sort", "run",
]

BOOK = [49, 38, 65, 97, 76, 13, 27, 49]
DEFAULTS: dict[str, list[int]] = {
    "insertion_sort": BOOK,                                     # 例 8.1
    "binary_insertion_sort": BOOK,
    "shell_sort": [49, 38, 65, 97, 76, 13, 27, 49, 55, 4],      # 例 8.2（增量 5、3、1）
    "bubble_sort": BOOK,                                        # 例 8.3
    "quick_sort": BOOK,                                         # 例 8.4
    "selection_sort": [49, 38, 65, 97, 49, 13, 27, 76],         # 例 8.5
    "heap_sort": BOOK,                                          # 例 8.6 / 8.7
    "merge_sort": [49, 38, 65, 97, 76, 13, 27],                 # 例 8.8
    "radix_sort": [278, 109, 63, 930, 589, 184, 505, 269, 8, 83],  # 图 8.15
}
MAX_N = 16


def check_keys(raw, algo: str = "insertion_sort") -> list[int]:
    """校验关键字（与 _sort.js 的 AV.S.check 同规则）：2～16 个整数，基数排序 0～999，其余 1～99；空 → 教材例子。"""
    lo, hi = (0, 999) if algo == "radix_sort" else (1, 99)
    if raw is None or raw == "" or (isinstance(raw, list) and not raw):
        return list(DEFAULTS.get(algo, BOOK))
    if isinstance(raw, str):
        for sep in "，、;；,":
            raw = raw.replace(sep, " ")
        raw = raw.split()
    if not isinstance(raw, list):
        raise ValueError("关键字要是整数列表")
    out = []
    for x in raw:
        if isinstance(x, bool):
            raise ValueError(f"关键字要是整数：{x!r} 不行")
        if isinstance(x, float) and x.is_integer():
            x = int(x)
        s = str(x).strip()
        if not s.isdigit():
            raise ValueError(f"关键字要是整数：「{s}」不行")
        out.append(int(s))
    if len(out) < 2:
        raise ValueError("至少要 2 个关键字")
    if len(out) > MAX_N:
        raise ValueError(f"关键字最多 {MAX_N} 个（现在 {len(out)} 个）")
    for v in out:
        if v < lo or v > hi:
            raise ValueError(f"关键字要在 {lo}～{hi} 之间：{v} 不行")
    return out


# 记录 = (关键字, 原下标)；r[0] 是监视哨
def _recs(arr):
    return [None] + [(v, i) for i, v in enumerate(arr)]


def _keys(r, lo=1, hi=None):
    hi = len(r) - 1 if hi is None else hi
    return [r[k][0] for k in range(lo, hi + 1)]


def _done(r, passes, **extra):
    out = {"result": _keys(r), "order": [r[k][1] for k in range(1, len(r))], "passes": passes}
    out.update(extra)
    return out


def insertion_sort(arr):
    """算法 8.1。"""
    r, n, passes = _recs(arr), len(arr), []
    for i in range(2, n + 1):
        if r[i][0] < r[i - 1][0]:
            r[0] = r[i]
            r[i] = r[i - 1]
            j = i - 2
            while r[0][0] < r[j][0]:
                r[j + 1] = r[j]
                j -= 1
            r[j + 1] = r[0]
        passes.append(_keys(r))
    return _done(r, passes)


def binary_insertion_sort(arr):
    """算法 8.2。"""
    r, n, passes = _recs(arr), len(arr), []
    for i in range(2, n + 1):
        r[0] = r[i]
        low, high = 1, i - 1
        while low <= high:
            m = (low + high) // 2
            if r[0][0] < r[m][0]:
                high = m - 1
            else:
                low = m + 1
        for j in range(i - 1, high, -1):
            r[j + 1] = r[j]
        r[high + 1] = r[0]
        passes.append(_keys(r))
    return _done(r, passes)


def default_gaps(n: int) -> list[int]:
    """默认增量：教材的 5、3、1 里小于 n 的（1 总保留）。"""
    return [d for d in (5, 3) if d < n] + [1]


def check_gaps(raw, n: int) -> list[int]:
    if raw is None or raw == "" or (isinstance(raw, list) and not raw):
        return default_gaps(n)
    if isinstance(raw, str):
        for sep in "，、;；,":
            raw = raw.replace(sep, " ")
        raw = raw.split()
    if not isinstance(raw, list):
        raise ValueError("增量要是正整数列表，例如 5, 3, 1")
    gaps = []
    for x in raw:
        s = str(x).strip()
        if isinstance(x, bool) or not s.isdigit() or int(s) <= 0:
            raise ValueError(f"增量要是正整数：「{s}」不行")
        gaps.append(int(s))
    if len(gaps) > 5:
        raise ValueError("增量最多 5 个")
    if any(a <= b for a, b in zip(gaps, gaps[1:])):
        raise ValueError("增量要从大到小排，例如 5, 3, 1")
    if gaps[-1] != 1:
        raise ValueError("最后一个增量必须是 1")
    if gaps[0] >= n:
        raise ValueError(f"增量要小于关键字个数 {n}")
    return gaps


def shell_sort(arr, gaps=None):
    """算法 8.3。"""
    r, n, passes = _recs(arr), len(arr), []
    for dk in (gaps or default_gaps(len(arr))):
        for i in range(dk + 1, n + 1):
            if r[i][0] < r[i - dk][0]:
                r[0] = r[i]
                j = i - dk
                while j > 0 and r[0][0] < r[j][0]:
                    r[j + dk] = r[j]
                    j -= dk
                r[j + dk] = r[0]
        passes.append(_keys(r))
    return _done(r, passes)


def bubble_sort(arr):
    """算法 8.4（flag 标记本趟有没有交换）。"""
    r, passes = _recs(arr), []
    m, flag = len(arr) - 1, 1
    while m > 0 and flag == 1:
        flag = 0
        for j in range(1, m + 1):
            if r[j][0] > r[j + 1][0]:
                flag = 1
                r[j], r[j + 1] = r[j + 1], r[j]
        m -= 1
        passes.append(_keys(r))
    return _done(r, passes)


def quick_sort(arr):
    """算法 8.5（r[0] 暂存枢轴，low / high 交替向中间扫描）。"""
    r, passes, pivots = _recs(arr), [], []

    def partition(low, high):
        r[0] = r[low]
        pivotkey = r[low][0]
        while low < high:
            while low < high and r[high][0] >= pivotkey:
                high -= 1
            r[low] = r[high]
            while low < high and r[low][0] <= pivotkey:
                low += 1
            r[high] = r[low]
        r[low] = r[0]
        return low

    def qsort(low, high):
        if low < high:
            loc = partition(low, high)
            passes.append(_keys(r))
            pivots.append(loc)
            qsort(low, loc - 1)
            qsort(loc + 1, high)

    qsort(1, len(arr))
    return _done(r, passes, pivots=pivots)


def selection_sort(arr):
    """算法 8.6。"""
    r, n, passes = _recs(arr), len(arr), []
    for i in range(1, n):
        k = i
        for j in range(i + 1, n + 1):
            if r[j][0] < r[k][0]:
                k = j
        if k != i:
            r[i], r[k] = r[k], r[i]
        passes.append(_keys(r))
    return _done(r, passes)


def _heap_adjust(r, s, m):
    """算法 8.7：r[s+1..m] 已是大根堆，把 r[s..m] 调整为以 r[s] 为根的大根堆。"""
    rc = r[s]
    j = 2 * s
    while j <= m:
        if j < m and r[j][0] < r[j + 1][0]:
            j += 1
        if rc[0] >= r[j][0]:
            break
        r[s] = r[j]
        s = j
        j *= 2
    r[s] = rc


def heap_sort(arr):
    """算法 8.8（建初堆）+ 8.9。"""
    r, n = _recs(arr), len(arr)
    for i in range(n // 2, 0, -1):
        _heap_adjust(r, i, n)
    passes = [_keys(r)]
    for i in range(n, 1, -1):
        r[1], r[i] = r[i], r[1]
        _heap_adjust(r, 1, i - 1)
        passes.append(_keys(r))
    return _done(r, passes)


def merge_sort(arr):
    """算法 8.10 + 8.11（递归 2-路归并；每次 Merge 后把 T[low..high] 写回序列，便于逐趟查看）。"""
    r, passes, merges = _recs(arr), [], []

    def msort(low, high):
        if low == high:
            return
        mid = (low + high) // 2
        msort(low, mid)
        msort(mid + 1, high)
        i, j, t = low, mid + 1, []
        while i <= mid and j <= high:
            if r[i][0] <= r[j][0]:
                t.append(r[i])
                i += 1
            else:
                t.append(r[j])
                j += 1
        t += r[i:mid + 1] + r[j:high + 1]
        r[low:high + 1] = t
        passes.append(_keys(r))
        merges.append((low, mid, high))

    msort(1, len(arr))
    return _done(r, passes, merges=merges)


def radix_digits(arr) -> int:
    return max(len(str(max(arr))), 1)


def radix_sort(arr):
    """算法 8.12（链式基数排序，LSD，基数 10）：每一位先分配到 10 个队列，再按 0..9 收集。"""
    r, passes = _recs(arr), []
    order = list(range(1, len(arr) + 1))       # 静态链表的当前次序
    for i in range(radix_digits(arr)):
        queues: list[list[int]] = [[] for _ in range(10)]
        for p in order:
            queues[(r[p][0] // 10 ** i) % 10].append(p)
        order = [p for q in queues for p in q]
        passes.append([r[p][0] for p in order])
    return {"result": [r[p][0] for p in order], "order": [r[p][1] for p in order], "passes": passes,
            "digits": radix_digits(arr)}


SORTS = {
    "insertion_sort": insertion_sort,
    "binary_insertion_sort": binary_insertion_sort,
    "shell_sort": shell_sort,
    "bubble_sort": bubble_sort,
    "quick_sort": quick_sort,
    "selection_sort": selection_sort,
    "heap_sort": heap_sort,
    "merge_sort": merge_sort,
    "radix_sort": radix_sort,
}

STABLE = {"insertion_sort": True, "binary_insertion_sort": True, "shell_sort": False, "bubble_sort": True,
          "quick_sort": False, "selection_sort": False, "heap_sort": False, "merge_sort": True, "radix_sort": True}


def run(algo: str, params: dict) -> dict:
    """按演示参数（已规整的 {arr, gaps?}）跑一遍。"""
    if algo == "shell_sort":
        return shell_sort(params["arr"], params.get("gaps"))
    return SORTS[algo](params["arr"])
