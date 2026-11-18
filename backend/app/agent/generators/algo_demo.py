"""算法演示生成器（create_algo_demo）：固定渲染器 algoviz.html + JS 追踪器，不调模型、秒出、结果确定。

产物仍是自包含 HTML + widget-config（{algo, params, title, intro?, focus?, topicId}），前端一个 iframe 渲染：
渲染器把追踪器跑出的步骤画成 SVG 树 + 栈 / 队列 / 序列 / 表格面板 + 教材代码逐行高亮；打开就自动一拍一拍讲，学生可暂停、上一步 / 下一步、调速、换输入重新演示。
JS 全部在渲染时内联（iframe 没有 same-origin，不能 fetch、不能引 CDN）：共享播放器 `_player/wm_player.js`（WMPlayer：
打开就自动讲、字幕在舞台上方、暂停 / 上一步 / 下一步 / 倍速、父页面朗读）+ `_core.js` + `<lib>.js` + `<algo>.js` + `_render.js`；
`_render.js` 把相邻小步合并成"拍"（AV.beats），每拍内元素按 key 补间。

参数在这里先用 `app/ds/tree.py` 校验一遍（树串能解析、权值 2～12 个正整数……），并算出结果序列 / HT 表 / 编码写进 brief；
步骤序列只有 JS 追踪器会生成（Python 不重写追踪器），学生播到哪一步由 iframe 的 WIDGET_STATE 实时告诉小灯。
播放完最后一拍 iframe 发 WIDGET_EVENT event=demo_done → 学习事件 demo_done（只记录，不改掌握度）。
"""

from __future__ import annotations

import json
from html import escape

from ...config import TEMPLATES_DIR
from ...ds import graph as dg
from ...ds import linear as dl
from ...ds import sorting as dsort
from ...ds import tree as ds
from .base import BRIEF_LIMIT, Artifact, GenContext, Generator, theme_css, truncate
from .player import inject_player

_TEMPLATE = TEMPLATES_DIR / "generators" / "algoviz.html"
_JS_DIR = TEMPLATES_DIR / "generators" / "algoviz"
MAX_NODES = 20   # 与 _core.js 的 AV.MAX_NODES 一致
_ORDER_CN = {"pre": "先序", "in": "中序", "post": "后序"}
_METRIC_CN = {"depth": "深度", "count": "结点数", "leaves": "叶子数", "copy": "复制"}

_ARR = '{"arr": [2～16 个 1～99 的整数，可不填 = 教材例子]}'
_GRAPH = '{"vertices": [可选，顶点名], "edges": [[u, v], …]（可不填 = 教材例图）'
_GRAPH_W = '{"vertices": [可选，顶点名], "edges": [[u, v, 权值], …]（可不填 = 教材例图）'

# algo → 中文名、参数说明（给模型看）、lib（追踪器依赖的公共 JS：_sort / _graph）。JS 文件名 = algo + ".js"。
ALGOS: dict[str, dict] = {
    "traverse": {
        "name": "二叉树遍历（递归，教材算法 5.1）",
        "params": '{"order": "pre|in|post", "tree": "扩展先序串"}',
    },
    "inorder_stack": {"name": "中序遍历的非递归算法（算法 5.2，栈）", "params": '{"tree": "扩展先序串"}'},
    "level_order": {"name": "层次遍历（队列）", "params": '{"tree": "扩展先序串"}'},
    "build_preorder": {"name": "按先序次序建立二叉链表（算法 5.3）", "params": '{"tree": "扩展先序串"}'},
    "tree_metrics": {
        "name": "遍历的应用：深度 / 结点数 / 叶子数 / 复制（算法 5.4～5.6）",
        "params": '{"tree": "扩展先序串", "metric": "depth|count|leaves|copy"}',
    },
    "seq_storage": {"name": "二叉树的顺序存储（完全二叉树编号 ↔ 数组下标）", "params": '{"tree": "扩展先序串（深度 ≤ 5）"}'},
    "huffman_build": {"name": "构造哈夫曼树（算法 5.10，HT 表 + 森林合并）", "params": '{"weights": [2～12 个正整数]}'},
    "huffman_code": {
        "name": "求哈夫曼编码（算法 5.11，左 0 右 1）",
        "params": '{"weights": [2～12 个正整数], "symbols": [可选，与权值等长的字符]}',
    },
    "rebuild_pre_in": {"name": "由先序和中序序列还原二叉树", "params": '{"pre": "先序序列", "in": "中序序列"}（字符不重复）'},
    "inorder_thread": {"name": "中序线索化（算法 5.7、5.8，带头结点）", "params": '{"tree": "扩展先序串（≤ 15 个结点）"}'},
    # ---- 第 8 章 排序：arr 不填 = 教材例子；关键字 2～16 个 1～99 的整数（基数排序 0～999）
    "insertion_sort": {"name": "直接插入排序（算法 8.1，监视哨）", "params": _ARR, "lib": "_sort"},
    "binary_insertion_sort": {"name": "折半插入排序（算法 8.2）", "params": _ARR, "lib": "_sort"},
    "shell_sort": {"name": "希尔排序（算法 8.3）", "params": '{"arr": [...], "gaps": [可选，从大到小、最后是 1，默认 5,3,1]}', "lib": "_sort"},
    "bubble_sort": {"name": "冒泡排序（算法 8.4）", "params": _ARR, "lib": "_sort"},
    "quick_sort": {"name": "快速排序（算法 8.5，枢轴 + low/high）", "params": _ARR, "lib": "_sort"},
    "selection_sort": {"name": "简单选择排序（算法 8.6）", "params": _ARR, "lib": "_sort"},
    "heap_sort": {"name": "堆排序（算法 8.7～8.9，筛选 + 建初堆）", "params": _ARR, "lib": "_sort"},
    "merge_sort": {"name": "2-路归并排序（算法 8.10、8.11，递归）", "params": _ARR, "lib": "_sort"},
    "radix_sort": {"name": "链式基数排序（算法 8.12，LSD 分配 / 收集）", "params": '{"arr": [2～16 个 0～999 的整数]}', "lib": "_sort"},
    # ---- 第 6 章 图：edges 不填 = 教材例图；顶点 ≤ 10；邻接点按编号升序检查
    "graph_dfs": {"name": "深度优先搜索遍历（算法 6.3 / 6.6，递归 + 邻接表）", "params": _GRAPH + '，directed 可选（默认无向），start 起点}', "lib": "_graph"},
    "graph_bfs": {"name": "广度优先搜索遍历（算法 6.7，队列）", "params": _GRAPH + '，directed 可选（默认无向），start 起点}', "lib": "_graph"},
    "prim": {"name": "普里姆算法构造最小生成树（算法 6.8，closedge）", "params": _GRAPH_W + '，start 起点；必须是连通的无向网}', "lib": "_graph"},
    "kruskal": {"name": "克鲁斯卡尔算法构造最小生成树（算法 6.9，Vexset）", "params": _GRAPH_W + '；必须是连通的无向网}', "lib": "_graph"},
    "dijkstra": {"name": "迪杰斯特拉算法求单源最短路径（算法 6.10，S / D / Path）", "params": _GRAPH_W + '，directed 可选（默认有向），start 源点}', "lib": "_graph"},
    "topo_sort": {"name": "拓扑排序（算法 6.12，入度表 + 栈）", "params": _GRAPH + '（有向图）}', "lib": "_graph"},
    # ---- 第 2、3、4、7 章 线性结构与查找：参数都可不填 = 教材例子
    "linked_list_insert": {"name": "单链表的插入（算法 2.9，带头结点）", "params": '{"list": [1～8 个元素], "i": 插入位置, "e": 插入的元素}', "lib": "_linear"},
    "linked_list_delete": {"name": "单链表的删除（算法 2.10，带头结点）", "params": '{"list": [1～8 个元素], "i": 删除第几个}', "lib": "_linear"},
    "seq_stack": {"name": "顺序栈的入栈 / 出栈 / 取栈顶（算法 3.1～3.4）", "params": '{"size": 最大容量 2～10, "ops": ["push 1", "pop", "top", …]}', "lib": "_linear"},
    "circular_queue": {"name": "循环队列的入队 / 出队（算法 3.11～3.14，少用一个单元）", "params": '{"size": MAXQSIZE 3～10, "ops": ["enq A", "deq", …]}', "lib": "_linear"},
    "kmp_next": {"name": "求模式串的 next / nextval 函数值（算法 4.3 / 4.4）", "params": '{"pattern": "模式串", "nextval": 是否求修正值}', "lib": "_linear"},
    "kmp_match": {"name": "串的模式匹配：BF（算法 4.1）/ KMP（算法 4.2）", "params": '{"text": "主串", "pattern": "模式串", "mode": "kmp|bf", "nextval": KMP 是否用 nextval}', "lib": "_linear"},
    "bst_insert": {"name": "二叉排序树的插入与创建（算法 7.5、7.6）", "params": '{"keys": [1～15 个 1～999 的整数，按次序插入]}', "lib": "_linear"},
    "bst_search": {"name": "二叉排序树的递归查找（算法 7.4）", "params": '{"keys": [建树的序列], "key": 要查找的关键字}', "lib": "_linear"},
    "bst_delete": {"name": "二叉排序树的删除（算法 7.7，三种情况）", "params": '{"keys": [建树的序列], "key": 要删除的关键字}', "lib": "_linear"},
    "hash_linear": {"name": "散列表：除留余数法 + 线性探测、ASL（例 7.3、算法 7.10）", "params": '{"keys": [互不相同的关键字], "m": 表长, "p": 除数, "key": 可选，建好后查找}', "lib": "_linear"},
}
SORT_ALGOS = [a for a, v in ALGOS.items() if v.get("lib") == "_sort"]
GRAPH_ALGOS = [a for a, v in ALGOS.items() if v.get("lib") == "_graph"]
LINEAR_ALGOS = [a for a, v in ALGOS.items() if v.get("lib") == "_linear"]


def available_algos() -> list[str]:
    """有 JS 追踪器文件的算法（ALGOS 里登记了但文件缺失的不算）。"""
    return [a for a in ALGOS if (_JS_DIR / f"{a}.js").is_file()]


# ---------------------------------------------------------------- 参数校验（与 JS 端 normalize 同规则）
def _tree(p: dict, max_depth: int | None = None) -> str:
    raw = p.get("tree")
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("缺少 tree（扩展先序串，空子树写 #，例如 ABD##E##C#F##）")
    s = "".join(raw.split())
    if any(c in s for c in ",，;；"):
        raise ValueError("先序串里不要逗号：每个字符就是一个结点，空子树写 #")
    root = ds.parse_preorder(s)
    if root is None:
        raise ValueError("这是一棵空树")
    n = ds.count_nodes(root)
    if n > MAX_NODES:
        raise ValueError(f"结点太多（{n} 个），演示最多 {MAX_NODES} 个")
    if max_depth and ds.depth(root) > max_depth:
        raise ValueError(f"树太深（{ds.depth(root)} 层），这个演示最多 {max_depth} 层")
    return s


def _weights(p: dict) -> list[int]:
    raw = p.get("weights")
    if isinstance(raw, str):
        raw = [x for x in raw.replace("，", ",").replace("、", ",").replace(",", " ").split()]
    if not isinstance(raw, list):
        raise ValueError("weights 要是正整数列表")
    out = []
    for x in raw:
        if isinstance(x, bool) or not (isinstance(x, int) or (isinstance(x, str) and x.strip().isdigit())
                                      or (isinstance(x, float) and x.is_integer())):
            raise ValueError(f"权值要是正整数：{x!r} 不行")
        out.append(int(x))
    if len(out) < 2 or len(out) > 12:
        raise ValueError("权值要 2～12 个")
    if any(w <= 0 or w > 9999 for w in out):
        raise ValueError("权值要在 1～9999 之间")
    return out


def _symbols(p: dict, n: int) -> list[str] | None:
    raw = p.get("symbols")
    if raw in (None, "", []):
        return None
    if isinstance(raw, str):
        raw = raw.replace("，", " ").replace(",", " ").replace("、", " ").split()
    syms = [str(x) for x in raw]
    if len(syms) != n:
        raise ValueError(f"symbols 个数（{len(syms)}）要和权值个数（{n}）一样")
    if len(set(syms)) != n:
        raise ValueError("symbols 不能重复")
    if any(len(x) > 4 or not x for x in syms):
        raise ValueError("每个符号 1～4 个字符")
    return syms


def _seq(p: dict, key: str) -> str:
    raw = p.get(key)
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError(f"缺少 {key}（结点字符序列）")
    return "".join(raw.split())


def _choice(v, options: dict, default: str, what: str) -> str:
    if v in (None, ""):
        return default
    if v not in options:
        raise ValueError(f"{what}只能是 " + " / ".join(options))
    return v


def normalize(algo: str, params: dict | None) -> dict:
    """校验并规整参数；algo 不存在或参数非法抛 ValueError（中文）。"""
    if algo not in ALGOS or algo not in available_algos():
        raise ValueError(f"没有这个算法演示：{algo}（可用：{'、'.join(available_algos())}）")
    p = dict(params or {})
    if algo == "traverse":
        return {"order": _choice(p.get("order"), _ORDER_CN, "in", "order "), "tree": _tree(p)}
    if algo in ("inorder_stack", "level_order", "build_preorder"):
        return {"tree": _tree(p)}
    if algo == "tree_metrics":
        return {"metric": _choice(p.get("metric"), _METRIC_CN, "depth", "metric "), "tree": _tree(p)}
    if algo == "seq_storage":
        return {"tree": _tree(p, max_depth=5)}
    if algo == "inorder_thread":
        t = _tree(p)
        if ds.count_nodes(ds.parse_preorder(t)) > 15:
            raise ValueError("线索化演示最多 15 个结点")
        return {"tree": t}
    if algo == "rebuild_pre_in":
        pre, ino = _seq(p, "pre"), _seq(p, "in")
        if len(pre) > MAX_NODES:
            raise ValueError(f"结点太多（{len(pre)} 个），演示最多 {MAX_NODES} 个")
        ds.rebuild_pre_in(pre, ino)
        return {"pre": pre, "in": ino}
    if algo == "huffman_build":
        return {"weights": _weights(p)}
    if algo in SORT_ALGOS:
        arr = dsort.check_keys(p.get("arr"), algo)
        if algo == "shell_sort":
            return {"arr": arr, "gaps": dsort.check_gaps(p.get("gaps"), len(arr))}
        return {"arr": arr}
    if algo in GRAPH_ALGOS:
        return dg.normalize(algo, p)
    if algo in LINEAR_ALGOS:
        return dl.normalize(algo, p)
    if algo == "huffman_code":
        w = _weights(p)
        out: dict = {"weights": w}
        syms = _symbols(p, len(w))
        if syms:
            out["symbols"] = syms
        return out
    raise ValueError(f"没有这个算法演示：{algo}")  # pragma: no cover


# ---------------------------------------------------------------- 标题与 brief
def default_title(algo: str, p: dict) -> str:
    if algo == "traverse":
        return f"{_ORDER_CN[p['order']]}遍历的递归算法"
    return {
        "inorder_stack": "中序遍历的非递归算法",
        "level_order": "二叉树的层次遍历",
        "build_preorder": "先序建立二叉链表",
        "tree_metrics": {"depth": "计算二叉树的深度", "count": "统计二叉树的结点个数", "leaves": "统计二叉树的叶子结点个数",
                         "copy": "复制二叉树"}.get(p.get("metric", ""), "遍历的应用"),
        "seq_storage": "二叉树的顺序存储结构",
        "huffman_build": "构造哈夫曼树",
        "huffman_code": "根据哈夫曼树求哈夫曼编码",
        "rebuild_pre_in": "由先序和中序序列确定二叉树",
        "inorder_thread": "中序线索化（带头结点）",
        "insertion_sort": "直接插入排序",
        "binary_insertion_sort": "折半插入排序",
        "shell_sort": "希尔排序",
        "bubble_sort": "冒泡排序",
        "quick_sort": "快速排序",
        "selection_sort": "简单选择排序",
        "heap_sort": "堆排序",
        "merge_sort": "2-路归并排序",
        "radix_sort": "链式基数排序",
        "graph_dfs": "深度优先搜索遍历",
        "graph_bfs": "广度优先搜索遍历",
        "prim": "普里姆算法构造最小生成树",
        "kruskal": "克鲁斯卡尔算法构造最小生成树",
        "dijkstra": "迪杰斯特拉算法求最短路径",
        "topo_sort": "拓扑排序",
        "linked_list_insert": "单链表的插入",
        "linked_list_delete": "单链表的删除",
        "seq_stack": "顺序栈的入栈和出栈",
        "circular_queue": "循环队列的入队和出队",
        "kmp_next": "计算 next 函数修正值 nextval" if p.get("nextval") else "计算 next 函数值",
        "kmp_match": "BF 模式匹配算法" if p.get("mode") == "bf" else "KMP 模式匹配算法",
        "bst_insert": "二叉排序树的创建",
        "bst_search": f"二叉排序树的查找（key={p.get('key')}）",
        "bst_delete": f"二叉排序树的删除（删 {p.get('key')}）",
        "hash_linear": "散列表的查找（线性探测法）" if "key" in p else "用线性探测法构造散列表",
    }.get(algo, "算法演示")


def input_text(algo: str, p: dict) -> str:
    if algo in LINEAR_ALGOS:
        return dl.input_text(algo, p)
    parts = []
    if "order" in p:
        parts.append(_ORDER_CN[p["order"]])
    if "metric" in p:
        parts.append(_METRIC_CN[p["metric"]])
    if "tree" in p:
        parts.append(f"扩展先序串 {p['tree']}")
    if "pre" in p:
        parts.append(f"先序 {p['pre']}，中序 {p['in']}")
    if "weights" in p:
        parts.append("权值 " + ", ".join(map(str, p["weights"])))
    if p.get("symbols"):
        parts.append("字符 " + " ".join(p["symbols"]))
    if "arr" in p:
        parts.append("关键字 " + ", ".join(map(str, p["arr"])))
    if p.get("gaps"):
        parts.append("增量 " + ", ".join(map(str, p["gaps"])))
    if "edges" in p:
        parts.append(dg.input_text(algo, p))
    return "，".join(parts)


def result_lines(algo: str, p: dict) -> list[str]:
    """由 ds/tree.py 算出的结果（与 JS 追踪器对拍过）：给小灯看的"正确答案"。"""
    lines: list[str] = []
    if "tree" in p:
        root = ds.parse_preorder(p["tree"])
        seqs = {o: "".join(ds.traverse(root, o)) for o in ("pre", "in", "post", "level")}
        lines.append(f"这棵树：先序 {seqs['pre']}，中序 {seqs['in']}，后序 {seqs['post']}，层序 {seqs['level']}；"
                     f"结点 {ds.count_nodes(root)} 个，叶子 {ds.count_leaves(root)} 个，深度 {ds.depth(root)}。")
        if algo == "traverse":
            lines.append(f"演示的结果：{_ORDER_CN[p['order']]}序列 {' '.join(ds.traverse(root, p['order']))}。"
                         "演示逐步展示：进入每次递归调用（递归工作栈压一帧）、空子树直接返回、访问根结点（输出）、本层执行完出栈。")
        elif algo == "inorder_stack":
            lines.append(f"演示的结果：中序序列 {' '.join(ds.traverse(root, 'in'))}。"
                         "每步要么 p 非空 → p 进栈、p 移到左孩子；要么 p 为空 → 退栈得 q、访问 q、p 移到 q 的右孩子；p 空且栈空时结束。")
        elif algo == "level_order":
            lines.append(f"演示的结果：层序序列 {' '.join(ds.traverse(root, 'level'))}。每步队头出队并访问，再把它的左、右孩子依次入队。")
        elif algo == "build_preorder":
            lines.append(f"演示按输入串逐字符 cin>>ch：读到 # 建空树并返回，否则生成结点、递归建左子树、再建右子树。"
                         f"{ds.count_nodes(root)} 个结点对应 {ds.count_nodes(root) + 1} 个 #（空链域）。")
        elif algo == "tree_metrics":
            m = p["metric"]
            if m == "copy":
                lines.append("演示复制二叉树：先复制根结点，再递归复制左、右子树（先序的顺序），右侧长出新树 NewT。")
            else:
                val = {"depth": ds.depth, "count": ds.count_nodes, "leaves": ds.count_leaves}[m](root)
                lines.append(f"演示的结果：{_METRIC_CN[m]} = {val}。每个结点先算左右子树、再算自己（后序），返回值标在结点旁。")
        elif algo == "seq_storage":
            arr = ds.seq_storage(root)
            cells = [f"bt[{k - 1}]={v if v is not None else 0}" for k, v in enumerate(arr) if k > 0]
            lines.append("按完全二叉树编号，编号 i 的结点存在 bt[i-1]，空位记 0：" + "，".join(cells) + "。")
        elif algo == "inorder_thread":
            seq = ds.traverse(root, "in")
            th = []
            for i, n in enumerate(_nodes(root)):
                k = seq.index(n.data)
                if n.left is None:
                    th.append(f"{n.data} 左线索→{seq[k - 1] if k > 0 else '头结点'}")
                if n.right is None:
                    th.append(f"{n.data} 右线索→{seq[k + 1] if k + 1 < len(seq) else '头结点'}")
            lines.append("中序线索（空指针改成指向中序前驱 / 后继，首尾指向头结点）：" + "；".join(th) + "。")
    if algo == "rebuild_pre_in":
        root = ds.rebuild_pre_in(p["pre"], p["in"])
        lines.append(f"还原结果：扩展先序串 {ds.to_preorder(root)}，后序 {''.join(ds.traverse(root, 'post'))}，层序 {''.join(ds.traverse(root, 'level'))}。"
                     "演示逐层：先序片段第一个是根 → 在中序片段里找到根 → 左边是左子树、右边是右子树 → 递归。")
    if algo in SORT_ALGOS:
        lines += _sort_lines(algo, p)
    if algo in GRAPH_ALGOS:
        lines += dg.result_lines(algo, p)
    if algo in LINEAR_ALGOS:
        lines += dl.result_lines(algo, p)
    if algo in ("huffman_build", "huffman_code"):
        w = p["weights"]
        b = ds.huffman_build(w)
        rows = [f"{k}:{r[0]}/{r[1]}/{r[2]}/{r[3]}" for k, r in enumerate(b["ht"], start=1)]
        merges = "；".join(f"i={s['i']} 选 s1={s['s1']}、s2={s['s2']} 合并成权 {s['weight']}" for s in b["steps"])
        lines.append(f"HT 终态（下标:weight/parent/lchild/rchild）：{'，'.join(rows)}。WPL = {b['wpl']}。")
        lines.append(f"合并过程：{merges}。")
        if algo == "huffman_code":
            codes = ds.huffman_codes(w, p.get("symbols"))
            lines.append("哈夫曼编码（左 0 右 1）：" + "，".join(f"{k}={v}" for k, v in codes.items()) + "。")
    return lines


def _sort_lines(algo: str, p: dict) -> list[str]:
    r = dsort.run(algo, p)
    fmt = (lambda xs: " ".join(str(x).zfill(r["digits"]) for x in xs)) if algo == "radix_sort" else (lambda xs: " ".join(map(str, xs)))
    lines = [f"排序结果：{fmt(r['result'])}（{'稳定' if dsort.STABLE[algo] else '不稳定'}排序）。"]
    unit = {"quick_sort": "趟（每次 Partition 算一趟）", "merge_sort": "次归并（每次 Merge）", "heap_sort": "项（第 1 项是初堆，之后每次交换堆顶并重新调整）",
            "radix_sort": "趟（每一位分配 + 收集）", "shell_sort": "趟（每个增量一趟）"}.get(algo, "趟")
    lines.append(f"共 {len(r['passes'])} {unit}，依次为：" + "；".join(f"{k + 1}) {fmt(x)}" for k, x in enumerate(r["passes"])) + "。")
    if algo == "quick_sort":
        lines.append("各趟枢轴最终位置（下标从 1 起）：" + "、".join(map(str, r["pivots"])) + "。")
    if algo == "merge_sort":
        lines.append("归并顺序 (low,mid,high)：" + "、".join(f"({a},{b},{c})" for a, b, c in r["merges"]) + "。")
    if len(set(p["arr"])) < len(p["arr"]):
        lines.append("关键字有重复：演示里第二次出现的同值关键字记作 49* 这样（教材用横线），用来看稳定性。")
    return lines


def _nodes(root) -> list:
    out, stack = [], [root] if root else []
    while stack:
        n = stack.pop()
        out.append(n)
        stack += [c for c in (n.right, n.left) if c]
    return out


_LINEAR_VIEW = {
    "linked_list_insert": ("上面是带头结点的单链表（每个结点左格数据域、右格指针域，箭头是 next，∧ 是空指针；p 指的结点暖色，新结点 s 画在下方、主色），下面是变量 i / j / p / e", "链表元素、位置 i、元素 e"),
    "linked_list_delete": ("上面是带头结点的单链表（p 指的结点暖色、被删结点 q 红色虚线，改接的指针主色），下面是变量 i / j / p / q", "链表元素、位置 i"),
    "seq_stack": ("上面是顺序栈的数组（下标下面标着 base / top 指针；栈中元素主色浅底、刚入栈暖色、出栈的暖色浅底），下面是操作序列、变量、出栈序列", "最大容量和操作序列"),
    "circular_queue": ("上面是循环队列的数组（下标下面标着 front / rear；队中元素主色浅底、刚入队暖色、刚出队暖色浅底、空单元虚线），下面是操作序列和变量（含队长、(rear+1)%MAXQSIZE）", "MAXQSIZE 和操作序列"),
    "kmp_next": ("上面两行都是模式串 T：上行标 i（后缀末尾）、下行随 j 滑动标 j（前缀末尾），已相等的前后缀主色浅底、相等暖色、不等红色；下面是 next / nextval 表（刚求出的格子高亮）和变量", "模式串、是否求 nextval"),
    "kmp_match": ("上面是主串 S（标 i）和下方随 j 滑动的模式串 T（标 j），已匹配的主色浅底、相等暖色、失配红色；下面是 next 表（KMP）和变量（含比较次数）", "主串、模式串、算法"),
    "bst_insert": ("左边是二叉排序树（正在比较的结点暖色、查找路径高亮、刚插入的结点主色、结点旁标着比较结果），右边是递归调用，下面是输入序列和中序序列", "关键字序列"),
    "bst_search": ("左边是二叉排序树（当前 T 暖色、查找路径高亮、找到的结点主色，查找失败时空位置画 ∧），右边是递归工作栈，下面是比较次数和路径", "关键字序列和要查的 key"),
    "bst_delete": ("左边是二叉排序树（结点旁标着 f / p / q / s 指针，查找路径高亮，摘下的结点画在右侧、标“待释放”），下面是指针变量", "关键字序列和要删的 key"),
    "hash_linear": ("上面是散列表 HT（已存放的主色浅底、正在探测的暖色浅底、本次冲突过的主色描边、刚放入的暖色，下标下面标着 H0 / H1…），下面是插入序列、变量和教材表 7.4 式的“关键字 / 比较次数 / 失败查找长度”表", "关键字、表长 m、除数 p、要查找的 key"),
}


def build_brief(cfg: dict) -> str:
    algo, p = cfg.get("algo", ""), cfg.get("params") or {}
    info = ALGOS.get(algo, {})
    lines = [f"算法演示《{cfg.get('title', '')}》：{info.get('name', algo)}。", f"输入：{input_text(algo, p)}。"]
    try:
        lines += result_lines(algo, p)
    except Exception:  # noqa: BLE001 —— brief 只求有东西可看
        pass
    if algo in SORT_ALGOS:
        view = ("上面是数组（条形高度 = 关键字大小；正在比较的暖色浅底、正在移动 / 待插入的暖色、已到最终位置的主色浅底；"
                "下标下面标着 i / j / low / high 等指针），" + ("下面是完全二叉树视图（堆）和数组，" if algo == "heap_sort" else "")
                + "下面是变量面板")
        what = "关键字"
    elif algo in GRAPH_ALGOS:
        view = "左边是图（当前顶点暖色、已访问主色浅底、选中的边主色加粗、正在看的边暖色），右边 / 下面是邻接表、栈 / 队列或辅助数组表格"
        what = "图（顶点、边、起点）"
    elif algo in LINEAR_ALGOS:
        view, what = _LINEAR_VIEW[algo]
    else:
        view = "左边是树（当前结点暖色、已访问主色），右边 / 下面是栈、队列、输出序列或表格"
        what = "树或权值"
    lines.append(f"页面：{view}，底部是教材代码（当前行高亮），"
                 f"打开就自动一步步讲（舞台上方一句字幕）；底部控件条可暂停 / 继续、重播、上一步 / 下一步、调速度，「换一个输入」可以改{what}重新演示。")
    if cfg.get("intro"):
        lines.append(f"开头说明：{cfg['intro']}")
    if cfg.get("focus"):
        lines.append(f"重点：{cfg['focus']}")
    return truncate("\n".join(lines), BRIEF_LIMIT)


# ---------------------------------------------------------------- 渲染
CODE_LABEL_GENERIC = "参考算法"  # 代码面板标题：数据结构课程包叫"教材算法"（模板默认），其它课程包用这个
def _script(path) -> str:
    js = path.read_text(encoding="utf-8")
    if "</script" in js.lower():  # pragma: no cover —— 防止有人在 JS 里写出结束标签
        raise ValueError(f"{path.name} 里不能出现 </script")
    return f"<script>\n{js}\n</script>"


def render_html(cfg: dict, theme: str = "") -> str:
    payload = json.dumps(cfg, ensure_ascii=False).replace("</", "<\\/")
    lib = ALGOS.get(cfg["algo"], {}).get("lib")
    names = ["_core.js"] + ([f"{lib}.js"] if lib else []) + [f"{cfg['algo']}.js", "_render.js"]
    scripts = "\n".join(_script(_JS_DIR / name) for name in names)
    html = _TEMPLATE.read_text(encoding="utf-8")
    html = html.replace("__THEME__", theme or theme_css()).replace("__TITLE__", escape(cfg.get("title") or "算法演示"))
    html = html.replace("__CONFIG__", payload)
    if cfg.get("code_label"):
        html = html.replace("<span>教材算法</span>", f"<span>{escape(cfg['code_label'])}</span>", 1)
    html = html.replace("__SCRIPTS__", scripts)  # 最后替换：JS 里可能出现上面几个占位符字样
    return inject_player(html)  # 共享播放器 WMPlayer 内联到模板的 <!--WM_PLAYER--> 处（在追踪器脚本之前）


def build_config(algo: str, params: dict | None, *, title: str | None = None, intro: str | None = None,
                 focus: str | None = None, topic_id: str | None = None) -> dict:
    p = normalize(algo, params)
    cfg: dict = {"algo": algo, "params": p, "title": (title or "").strip()[:40] or default_title(algo, p)}
    if intro and intro.strip():
        cfg["intro"] = intro.strip()[:300]
    if focus and focus.strip():
        cfg["focus"] = focus.strip()[:200]
    cfg["topicId"] = topic_id
    return cfg


def make_artifact(cfg: dict, profile=None, generator_name: str = "create_algo_demo") -> Artifact:
    return Artifact(
        kind="html",
        title=cfg["title"],
        html=render_html(cfg, theme_css(profile)),
        meta={
            "generator": generator_name,
            "topic_id": cfg.get("topicId"),
            "algo": cfg["algo"],
            "params": cfg["params"],
            "brief": build_brief(cfg),
        },
    )


def _algo_list_text() -> str:
    return "；".join(f"{a} = {ALGOS[a]['name']}，params {ALGOS[a]['params']}" for a in available_algos())


class AlgoDemoGenerator(Generator):
    name = "create_algo_demo"
    modality = "animation"
    status_text = "正在准备算法演示……"
    expected_seconds = 1
    description = (
        "在学生的工作区放一个**算法演示**（固定渲染器 + 确定性追踪器，秒出、步骤与结果保证正确、不花钱）："
        "SVG 画出树 / 森林，配栈、队列、输出序列或 HT 表面板，教材代码逐行高亮，每一步一句解说；"
        "打开就自动一步步讲（字幕在舞台上方），学生可以暂停 / 重播 / 上一步 / 下一步 / 调速，并能自己改输入重新演示。播完最后一步会记入学习记录。"
        "讲到下面这些算法时**优先用它**，没有合适的追踪器才用 create_animation。可用算法：" + _algo_list_text() + "。"
        "扩展先序串里每个字符是一个结点，空子树写 #，例如 ABD##E##C#F##（最多 20 个结点）。"
        "排序的 arr 不填就用教材例子（{49,38,65,97,76,13,27,49*} 等）。"
        "图的参数：vertices 顶点名列表（可不填，按边里出现的顶点自动编号；或给 n = 顶点数，自动叫 v1..vn），"
        "edges 边列表 [[u, v, 权值?], …]（顶点写名字，如 v1；无权图不写权值），directed 是否有向，start 起点；"
        "不填 edges 就用教材的例图（DFS/BFS 用图 6.17 的 G4、Prim/Kruskal 用图 6.19 的 G5、Dijkstra 用图 6.22 的 G6、拓扑排序用图 6.27）。顶点最多 10 个。"
        "第 2、3、4、7 章的演示参数都可以不填（= 教材例子：链表 (a,b,c,d,e)、图 3.14 的循环队列、例 4.1 的 S/T、图 4.10 的 abaabcac、"
        "图 7.8 / 7.5(a) / 7.10 的二叉排序树、例 7.3 的散列表）；栈 / 队列的 ops 写成 [\"push 1\", \"pop\", \"top\"] / [\"enq A\", \"deq\"]。"
        "调用前用一句话告诉学生要看演示；调用后只说重点看哪一步，不要把每一步复述一遍。"
    )
    parameters = {
        "type": "object",
        "properties": {
            "topic_id": {"type": "string", "description": "知识点清单里对应的 id（用于记录学习，务必填）"},
            "algo": {"type": "string", "enum": available_algos(), "description": "算法（追踪器）名"},
            "params": {
                "type": "object",
                "description": "算法输入，按 algo 填：tree = 扩展先序串；order = pre|in|post；metric = depth|count|leaves|copy；"
                               "weights = 2～12 个正整数；symbols = 可选字符列表；pre / in = 先序 / 中序序列；"
                               "arr = 排序关键字（可不填）；gaps = 希尔排序增量；vertices / n / edges / directed / start = 图（可不填 = 教材例图）；"
                               "list / i / e = 单链表；size / ops = 栈或队列；pattern / nextval / text / mode = 串匹配；keys / key = 二叉排序树；keys / m / p / key = 散列表",
                "properties": {
                    "tree": {"type": "string"},
                    "order": {"type": "string", "enum": ["pre", "in", "post"]},
                    "metric": {"type": "string", "enum": ["depth", "count", "leaves", "copy"]},
                    "weights": {"type": "array", "items": {"type": "integer"}},
                    "symbols": {"type": "array", "items": {"type": "string"}},
                    "pre": {"type": "string"},
                    "in": {"type": "string"},
                    "arr": {"type": "array", "items": {"type": "integer"}},
                    "gaps": {"type": "array", "items": {"type": "integer"}},
                    "vertices": {"type": "array", "items": {"type": "string"}},
                    "n": {"type": "integer"},
                    "edges": {"type": "array", "items": {"type": "array", "items": {"type": ["string", "integer"]}}},
                    "directed": {"type": "boolean"},
                    "start": {"type": "string"},
                    "list": {"type": "array", "items": {"type": "string"}},
                    "i": {"type": "integer"},
                    "e": {"type": "string"},
                    "size": {"type": "integer"},
                    "ops": {"type": "array", "items": {"type": "string"}},
                    "pattern": {"type": "string"},
                    "nextval": {"type": "boolean"},
                    "text": {"type": "string"},
                    "mode": {"type": "string", "enum": ["kmp", "bf"]},
                    "keys": {"type": "array", "items": {"type": "integer"}},
                    "key": {"type": "integer"},
                    "m": {"type": "integer"},
                    "p": {"type": "integer"},
                },
            },
            "title": {"type": "string", "description": "演示标题，中文，16 字以内；不填按算法自动起"},
            "intro": {"type": "string", "description": "可选：演示上方的一句说明（这棵树 / 这组权值是怎么来的）"},
            "focus": {"type": "string", "description": "可选：提醒学生重点看什么，一句话"},
        },
        "required": ["topic_id", "algo", "params"],
    }

    async def run(self, args: dict, ctx: GenContext) -> Artifact:
        algo = str(args.get("algo") or "")
        params = args.get("params")
        if isinstance(params, str):  # 模型偶尔把对象写成 JSON 字符串
            try:
                params = json.loads(params)
            except json.JSONDecodeError:
                params = {}
        topic_id = args.get("topic_id") or (ctx.topic.id if ctx.topic else None)
        cfg = build_config(algo, params if isinstance(params, dict) else {}, title=args.get("title"),
                           intro=args.get("intro"), focus=args.get("focus"), topic_id=topic_id)
        if ctx.pack is not None and not ctx.pack.strict:
            # 追踪器里的代码出自数据结构教材；没有 book 的课程包（K12）不能叫它"教材算法"
            cfg["code_label"] = CODE_LABEL_GENERIC
        return make_artifact(cfg, ctx.profile, self.name)
