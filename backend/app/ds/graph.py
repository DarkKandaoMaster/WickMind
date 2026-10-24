"""图的确定性算法（教材第 6 章），纯 Python、无依赖：参数规整 + DFS / BFS / Prim / Kruskal / Dijkstra / 拓扑排序。

约定（与前端 ``algoviz/_graph.js`` 及各图追踪器一致，``node tools/algoviz_check.mjs`` 对拍）：

- 规整后的参数 ``{vertices: [名字…], edges: [[u, v] | [u, v, w] …], directed?, start?, pos?}``，顶点写名字；
  顶点编号 = 在 vertices 里的位置；邻接点一律按编号**升序**检查（相当于邻接矩阵按行扫描 / 邻接表按编号排好）。
- 不给 edges 就用教材例图：DFS/BFS = 图 6.17 的 G4，Prim/Kruskal = 图 6.19 的 G5，Dijkstra = 图 6.22 的 G6，拓扑排序 = 图 6.27 的 AOV-网。
- DFS / BFS：先从 start 出发，图不连通时再按编号从下一个未访问的顶点出发（算法 6.4 的写法）。
- Prim：closedge 选最小时权值相同取编号小的；Kruskal：边按权值稳定排序（权值相同按输入顺序），选够 n-1 条就停。
- Dijkstra：选 D 最小时相同取编号小的；剩下的都不可达（D=∞）就结束。
- 拓扑排序：教材算法 6.12（入度为 0 的按编号依次进栈，出栈一个就把它的邻接点入度减 1，减到 0 进栈）；
  另提供 ``rule="min"``（每次输出入度为 0 的顶点里编号最小的）给题库用，答案唯一、便于手算。
"""
from __future__ import annotations

import copy
import re

__all__ = ["DEFAULTS", "OPTIONS", "normalize", "build", "dfs", "bfs", "prim", "kruskal", "dijkstra", "topo_sort", "run",
           "input_text", "result_lines"]

MAX_V, MAX_E = 10, 45

DEFAULTS: dict[str, dict] = {
    "g4": {"vertices": ["v1", "v2", "v3", "v4", "v5", "v6", "v7", "v8"],
           "edges": [["v1", "v2"], ["v1", "v3"], ["v2", "v4"], ["v2", "v5"], ["v3", "v6"], ["v3", "v7"], ["v4", "v8"], ["v5", "v8"], ["v6", "v7"]],
           "directed": False, "start": "v1",
           "pos": {"v1": [3, 0], "v2": [1.5, 1], "v3": [4.5, 1], "v4": [0.5, 2], "v5": [2.5, 2], "v6": [3.8, 2], "v7": [5.2, 2], "v8": [1.5, 3]}},
    "g5": {"vertices": ["v1", "v2", "v3", "v4", "v5", "v6"],
           "edges": [["v1", "v2", 6], ["v1", "v3", 1], ["v1", "v4", 5], ["v2", "v3", 5], ["v2", "v5", 3], ["v3", "v4", 5], ["v3", "v5", 6],
                     ["v3", "v6", 4], ["v4", "v6", 2], ["v5", "v6", 6]],
           "start": "v1",
           "pos": {"v1": [2, 0], "v2": [0, 1.1], "v3": [2, 1.45], "v4": [4, 1.1], "v5": [0.8, 2.8], "v6": [3.2, 2.8]}},
    "g6": {"vertices": ["v0", "v1", "v2", "v3", "v4", "v5"],
           "edges": [["v0", "v2", 10], ["v0", "v4", 30], ["v0", "v5", 100], ["v1", "v2", 5], ["v2", "v3", 50], ["v3", "v5", 10],
                     ["v4", "v3", 20], ["v4", "v5", 60]],
           "directed": True, "start": "v0",
           "pos": {"v0": [0, 1], "v1": [0, 2.6], "v2": [2, 3.2], "v3": [4, 2.6], "v4": [4, 1], "v5": [2, 0]}},
    "aov": {"vertices": ["v1", "v2", "v3", "v4", "v5", "v6"],
            "edges": [["v1", "v2"], ["v1", "v3"], ["v1", "v4"], ["v3", "v2"], ["v3", "v5"], ["v4", "v5"], ["v6", "v4"], ["v6", "v5"]],
            "pos": {"v1": [0, 0], "v2": [2, 0], "v3": [2, 1.2], "v4": [0, 1.2], "v5": [2, 2.4], "v6": [0, 2.4]}},
}

# algo → 规整选项（与各追踪器 normalize 里传给 AV.G.normalize 的 o 一致）
OPTIONS: dict[str, dict] = {
    "graph_dfs": {"def": "g4", "weighted": False, "directed": "param", "start": True},
    "graph_bfs": {"def": "g4", "weighted": False, "directed": "param", "start": True},
    "prim": {"def": "g5", "weighted": True, "directed": False, "start": True, "connected": True},
    "kruskal": {"def": "g5", "weighted": True, "directed": False, "start": False, "connected": True},
    "dijkstra": {"def": "g6", "weighted": True, "directed": "param", "start": True},
    "topo_sort": {"def": "aov", "weighted": False, "directed": True, "start": False},
}

_BAD_NAME = re.compile(r"[\s\-–—:：>→,，;；、]")
_TOKEN_SPLIT = re.compile(r"[\s\-–—:：>→]+")
_ENTRY_SPLIT = re.compile(r"[,，;；\n]+")


def _nat_key(s: str):
    m = re.match(r"^(.*?)(\d+)$", s)
    return (m.group(1), int(m.group(2)), s) if m else (s, -1, s)


def _bool(v, default: bool) -> bool:
    if v is None or v == "":
        return default
    if v is True or v == 1:
        return True
    if v is False or v == 0:
        return False
    s = str(v).strip().lower()
    if s in ("true", "1", "yes", "有向", "有向图", "有向网"):
        return True
    if s in ("false", "0", "no", "无向", "无向图", "无向网"):
        return False
    raise ValueError("directed 只能是 true（有向）或 false（无向）")


def _js_str(x) -> str:
    """与 JS 的 String(x) 一致（整数型浮点数不带 .0）。"""
    if isinstance(x, bool):
        return "true" if x else "false"
    if isinstance(x, float) and x.is_integer():
        return str(int(x))
    return str(x)


def _raw_edges(raw) -> list[list[str]]:
    items = raw if isinstance(raw, list) else [x for x in _ENTRY_SPLIT.split(str(raw)) if x.strip()]
    out = []
    for e in items:
        t = [_js_str(x).strip() for x in e] if isinstance(e, list) else [x for x in _TOKEN_SPLIT.split(str(e)) if x]
        if len(t) < 2 or len(t) > 3:
            shown = " ".join(map(_js_str, e)) if isinstance(e, list) else e
            raise ValueError(f"边「{shown}」看不懂：每条边写成 u-v 或 u-v 权值")
        out.append(t)
    return out


def normalize(algo: str, p: dict | None) -> dict:
    """校验并规整图参数（与 _graph.js 的 AV.G.normalize + 各追踪器的附加检查同规则），非法抛 ValueError（中文）。"""
    o = OPTIONS[algo]
    p = dict(p or {})
    edges_raw = p.get("edges")
    if edges_raw is None or edges_raw == "" or (isinstance(edges_raw, list) and not edges_raw):
        d = copy.deepcopy(DEFAULTS[o["def"]])
        if p.get("start") not in (None, ""):
            d["start"] = p["start"]
        p = d
    default_directed = bool(DEFAULTS[o["def"]].get("directed", False))
    if o["directed"] == "param":
        directed = _bool(p.get("directed"), default_directed)
    else:
        directed = o["directed"]
        if p.get("directed") not in (None, "") and _bool(p.get("directed"), directed) != directed:
            raise ValueError("拓扑排序只能用于有向图" if directed else "最小生成树只能用于无向网")
    raw = _raw_edges(p.get("edges"))
    if len(raw) > MAX_E:
        raise ValueError(f"边太多（{len(raw)} 条），最多 {MAX_E} 条")
    verts = p.get("vertices")
    if verts not in (None, "", []):
        items = verts if isinstance(verts, list) else re.split(r"[\s,，、;；]+", str(verts))
        names = [x for x in (_js_str(v).strip() for v in items) if x]
    elif p.get("n") not in (None, ""):
        nn = _js_str(p["n"]).strip()
        if not nn.isdigit():
            raise ValueError("n（顶点数）要是整数")
        names = [f"v{i}" for i in range(1, int(nn) + 1)]
    else:
        seen: dict[str, int] = {}
        for e in raw:
            for x in (e[0], e[1]):
                seen["v" + x if x.isdigit() else x] = 1
        names = sorted(seen, key=_nat_key)
    for x in names:
        if len(x) > 4:
            raise ValueError(f"顶点名「{x}」太长，最多 4 个字符")
        if _BAD_NAME.search(x):
            raise ValueError(f"顶点名「{x}」里不能有空格、横线、冒号、箭头或逗号")
    if len(set(names)) != len(names):
        dupe = next(x for x in names if names.count(x) > 1)
        raise ValueError(f"顶点「{dupe}」重复了")
    if len(names) < 2:
        raise ValueError("至少要 2 个顶点")
    if len(names) > MAX_V:
        raise ValueError(f"顶点太多（{len(names)} 个），最多 {MAX_V} 个")
    nameset = set(names)

    def res(x: str, e) -> str:
        if x in nameset:
            return x
        if x.isdigit() and "v" + x in nameset:
            return "v" + x
        raise ValueError(f"边「{' '.join(e)}」里的顶点 {x} 不在顶点表（{' '.join(names)}）里")

    seen_e: set[str] = set()
    edges = []
    for e in raw:
        u, v = res(e[0], e), res(e[1], e)
        if u == v:
            raise ValueError(f"边「{' '.join(e)}」是自环，不支持")
        key = f"{u}>{v}" if directed else "-".join(sorted([u, v]))
        arrow = "→" if directed else "-"
        if key in seen_e:
            raise ValueError(f"边 {u}{arrow}{v} 重复了")
        seen_e.add(key)
        if not o["weighted"]:
            edges.append([u, v])
            continue
        if len(e) < 3 or not e[2].isdigit():
            raise ValueError(f"边 {u}{arrow}{v} 要写权值（1～999 的整数）")
        w = int(e[2])
        if w < 1 or w > 999:
            raise ValueError(f"权值要在 1～999 之间：{e[2]} 不行")
        edges.append([u, v, w])
    if not edges:
        raise ValueError("至少要 1 条边")
    out: dict = {"vertices": names, "edges": edges}
    if o["directed"] == "param":
        out["directed"] = directed
    if o["start"]:
        st = names[0] if p.get("start") in (None, "") else _js_str(p["start"]).strip()
        if st not in nameset and st.isdigit() and "v" + st in nameset:
            st = "v" + st
        if st not in nameset:
            raise ValueError(f"起点 {st} 不在顶点表里")
        out["start"] = st
    pos = p.get("pos")
    if isinstance(pos, dict) and all(
        isinstance(pos.get(nm), list) and len(pos[nm]) == 2
        and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in pos[nm]) for nm in names
    ):
        out["pos"] = {nm: list(pos[nm]) for nm in names}
    if o.get("connected") and not _connected(build(out, False)):
        raise ValueError("这个网不连通，求不出最小生成树")
    return out


# ---------------------------------------------------------------- 图对象
def build(np: dict, directed: bool | None = None) -> dict:
    """规整参数 → {names, n, idx, edges[(u, v, w)], directed, adj[[(v, k, w)]]}（邻接点按编号升序）。"""
    if directed is None:
        directed = bool(np.get("directed", False))
    names = list(np["vertices"])
    idx = {x: i for i, x in enumerate(names)}
    adj: list[list[tuple]] = [[] for _ in names]
    edges = []
    for k, e in enumerate(np["edges"]):
        u, v, w = idx[e[0]], idx[e[1]], (e[2] if len(e) > 2 else None)
        edges.append((u, v, w))
        adj[u].append((v, k, w))
        if not directed:
            adj[v].append((u, k, w))
    for a in adj:
        a.sort(key=lambda t: t[0])
    return {"names": names, "n": len(names), "idx": idx, "edges": edges, "directed": directed, "adj": adj}


def _connected(g) -> bool:
    seen, q = {0}, [0]
    while q:
        u = q.pop(0)
        for v, _, _ in g["adj"][u]:
            if v not in seen:
                seen.add(v)
                q.append(v)
    return len(seen) == g["n"]


def _starts(g, start: str):
    s = g["idx"][start]
    return [s] + [v for v in range(g["n"]) if v != s]


def dfs(np: dict) -> dict:
    """算法 6.3 / 6.6（+ 6.4）：访问序列与深度优先生成树（森林）的边。"""
    g = build(np)
    names, visited, order, tree = g["names"], [False] * g["n"], [], []

    def go(v):
        visited[v] = True
        order.append(names[v])
        for w, _, _ in g["adj"][v]:
            if not visited[w]:
                tree.append([names[v], names[w]])
                go(w)

    for s in _starts(g, np["start"]):
        if not visited[s]:
            go(s)
    return {"order": order, "tree": tree}


def bfs(np: dict) -> dict:
    """算法 6.7（+ 非连通时换起点）：访问序列与广度优先生成树（森林）的边。"""
    g = build(np)
    names, visited, order, tree = g["names"], [False] * g["n"], [], []
    for s in _starts(g, np["start"]):
        if visited[s]:
            continue
        visited[s] = True
        order.append(names[s])
        q = [s]
        while q:
            u = q.pop(0)
            for w, _, _ in g["adj"][u]:
                if not visited[w]:
                    visited[w] = True
                    order.append(names[w])
                    tree.append([names[u], names[w]])
                    q.append(w)
    return {"order": order, "tree": tree}


INF = float("inf")


def prim(np: dict) -> dict:
    """算法 6.8：按选中的先后给出最小生成树的边 (u0, v0, w) 与权值和。"""
    g = build(np, False)
    n, names = g["n"], g["names"]
    cost = [[INF] * n for _ in range(n)]
    for u, v, w in g["edges"]:
        cost[u][v] = cost[v][u] = w
    k = g["idx"][np["start"]]
    adjvex = [k] * n
    low = [cost[k][j] for j in range(n)]
    low[k] = 0
    edges, total = [], 0
    for _ in range(1, n):
        best = None
        for j in range(n):
            if low[j] != 0 and low[j] != INF and (best is None or low[j] < low[best]):
                best = j
        k = best
        edges.append([names[adjvex[k]], names[k], low[k]])
        total += low[k]
        low[k] = 0
        for j in range(n):
            if cost[k][j] < low[j]:
                adjvex[j], low[j] = k, cost[k][j]
    return {"edges": edges, "total": total}


def kruskal(np: dict) -> dict:
    """算法 6.9：边按权值稳定排序后依次看，接受的边、（选够 n-1 条之前）舍弃的边、权值和。"""
    g = build(np, False)
    names, n = g["names"], g["n"]
    order = sorted(range(len(g["edges"])), key=lambda k: g["edges"][k][2])
    vexset = list(range(n))
    acc, rej, total = [], [], 0
    for k in order:
        if len(acc) == n - 1:
            break
        u, v, w = g["edges"][k]
        vs1, vs2 = vexset[u], vexset[v]
        if vs1 != vs2:
            acc.append([names[u], names[v], w])
            total += w
            vexset = [vs1 if x == vs2 else x for x in vexset]
        else:
            rej.append([names[u], names[v], w])
    return {"edges": acc, "rejected": rej, "total": total}


def dijkstra(np: dict) -> dict:
    """算法 6.10：D（不可达为 None）、Path（前驱下标，-1 = 无）、顶点加入 S 的先后。"""
    g = build(np)
    n, names = g["n"], g["names"]
    arcs = [[INF] * n for _ in range(n)]
    for u, v, w in g["edges"]:
        arcs[u][v] = w
        if not g["directed"]:
            arcs[v][u] = w
    v0 = g["idx"][np["start"]]
    S = [False] * n
    D = [arcs[v0][v] for v in range(n)]
    path = [v0 if D[v] < INF else -1 for v in range(n)]
    S[v0], D[v0], order = True, 0, [names[v0]]
    path[v0] = -1
    for _ in range(1, n):
        v, mn = None, INF
        for w in range(n):
            if not S[w] and D[w] < mn:
                v, mn = w, D[w]
        if v is None:
            break
        S[v] = True
        order.append(names[v])
        for w in range(n):
            if not S[w] and D[v] + arcs[v][w] < D[w]:
                D[w] = D[v] + arcs[v][w]
                path[w] = v
    return {"D": [None if d == INF else d for d in D], "path": path, "order": order}


def topo_sort(np: dict, rule: str = "stack") -> dict:
    """算法 6.12（rule="stack"，与演示一致）；rule="min" = 每次输出入度为 0 的顶点中编号最小的。"""
    g = build(np, True)
    n, names = g["n"], g["names"]
    indeg = [0] * n
    for _, v, _ in g["edges"]:
        indeg[v] += 1
    order = []
    if rule == "min":
        ready = [i for i in range(n) if indeg[i] == 0]
        while ready:
            i = min(ready)
            ready.remove(i)
            order.append(names[i])
            for k, _, _ in g["adj"][i]:
                indeg[k] -= 1
                if indeg[k] == 0:
                    ready.append(k)
    else:
        stack = [i for i in range(n) if indeg[i] == 0]
        while stack:
            i = stack.pop()
            order.append(names[i])
            for k, _, _ in g["adj"][i]:
                indeg[k] -= 1
                if indeg[k] == 0:
                    stack.append(k)
    return {"order": order, "cycle": len(order) < n}


def run(algo: str, np: dict) -> dict:
    return {"graph_dfs": dfs, "graph_bfs": bfs, "prim": prim, "kruskal": kruskal, "dijkstra": dijkstra, "topo_sort": topo_sort}[algo](np)


# ---------------------------------------------------------------- 给小灯看的文字
def _edge_text(e, directed: bool) -> str:
    s = f"<{e[0]},{e[1]}>" if directed else f"({e[0]},{e[1]})"
    return s + (f" 权{e[2]}" if len(e) > 2 else "")


def input_text(algo: str, p: dict) -> str:
    directed = p.get("directed", OPTIONS[algo]["directed"] is True)
    es = "、".join(_edge_text(e, directed) for e in p["edges"])
    parts = [f"{'有向' if directed else '无向'}{'网' if OPTIONS[algo]['weighted'] else '图'}，顶点 {' '.join(p['vertices'])}", f"边 {es}"]
    if p.get("start"):
        parts.append(f"起点 {p['start']}")
    return "，".join(parts)


def result_lines(algo: str, p: dict) -> list[str]:
    r = run(algo, p)
    if algo in ("graph_dfs", "graph_bfs"):
        cn = "深度" if algo == "graph_dfs" else "广度"
        return [f"{cn}优先搜索访问序列：{' → '.join(r['order'])}（邻接点按编号从小到大检查）。",
                f"{cn}优先生成树（森林）的边：" + "、".join(f"({a},{b})" for a, b in r["tree"]) + "。"]
    if algo == "prim":
        return [f"普里姆算法从 {p['start']} 出发，依次选出的边：" + "、".join(f"({a},{b}) 权{w}" for a, b, w in r["edges"]) +
                f"；最小生成树权值和 = {r['total']}。"]
    if algo == "kruskal":
        rej = "、".join(f"({a},{b}) 权{w}" for a, b, w in r["rejected"]) or "无"
        return [f"克鲁斯卡尔算法（边按权值从小到大，权值相同按输入顺序）依次选入：" + "、".join(f"({a},{b}) 权{w}" for a, b, w in r["edges"]) +
                f"；因会形成回路而舍去：{rej}；权值和 = {r['total']}。"]
    if algo == "dijkstra":
        names = p["vertices"]
        rows = []
        for i, nm in enumerate(names):
            if nm == p["start"]:
                continue
            if r["D"][i] is None:
                rows.append(f"{nm}：不可达（∞）")
                continue
            chain, c = [], i
            while c != -1:
                chain.append(names[c])
                c = r["path"][c]
            rows.append(f"{nm}：{r['D'][i]}，路径 ({', '.join(reversed(chain))})")
        return [f"从 {p['start']} 出发的最短路径：" + "；".join(rows) + "。", f"顶点加入 S 的次序：{' → '.join(r['order'])}。"]
    if algo == "topo_sort":
        if r["cycle"]:
            return [f"拓扑排序只输出了 {len(r['order'])} 个顶点（{' '.join(r['order'])}），剩下的顶点都在有向环上，该图不是 AOV-网（存在回路）。"]
        alt = topo_sort(p, "min")["order"]
        return [f"拓扑序列（教材算法 6.12，栈）：{' '.join(r['order'])}。拓扑序列不唯一；若每次取入度为 0 的顶点中编号最小的，得到 {' '.join(alt)}。"]
    return []
