"""校验并渲染自包含的「玩一玩」小游戏。各玩法的配置说明见模板顶部。"""

from __future__ import annotations

import json
import re
from math import isfinite
from pathlib import Path
from urllib.parse import urlsplit

GAMES = ("sort-swap", "classify", "sequence", "pixel-paint", "path-pick", "pair-match", "split-pick")
_TEMPLATES = Path(__file__).with_name("templates") / "generators" / "games"
_PLACEHOLDERS = re.compile(r"__CONFIG__|__THEME__")


def _text(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _number(value: object) -> bool:
    # 限制为 JavaScript 可以精确表示的整数范围，浮点特征也须为有限值。
    return type(value) in (int, float) and -2**53 < value < 2**53 and isfinite(value)


def _scalar(value: object) -> bool:
    return type(value) is bool or _text(value) or _number(value)


def _image(value: object) -> bool:
    if not _text(value):
        return False
    if re.fullmatch(r"data:image/[\w.+-]+(?:;[\w.+-]+(?:=[\w.+-]+)?)*,.+", value, re.DOTALL):
        return True
    try:
        parsed = urlsplit(value)
        return parsed.scheme in ("http", "https") and bool(parsed.hostname)
    except ValueError:
        return False


def validate_config(name: str, cfg: object) -> list[str]:
    """返回所有能独立检查出的配置问题，空列表表示可以渲染。"""
    if name not in GAMES:
        return [f"未知游戏：{name}"]
    if not isinstance(cfg, dict):
        return ["配置必须是 JSON 对象"]

    problems = []
    if "title" in cfg and not _text(cfg["title"]):
        problems.append("title 必须是非空字符串")
    if cfg.get("style", "kid") not in ("kid", "teen"):
        problems.append("style 须为 kid 或 teen")
    if "intro" in cfg and not isinstance(cfg["intro"], str):
        problems.append("intro 必须是字符串")
    for field in ("praise", "hints"):
        pool = cfg.get(field, [])
        if not isinstance(pool, list) or not all(map(_text, pool)):
            problems.append(f"{field} 必须是非空字符串组成的数组，可为空数组")

    def objects(field: str, low: int, high: int) -> list[dict]:
        value = cfg.get(field)
        if not isinstance(value, list) or not low <= len(value) <= high or not all(isinstance(item, dict) for item in value):
            problems.append(f"{field} 必须包含 {low}～{high} 个对象")
            return []
        return value

    def unique(items: list[dict], field: str, group: str) -> set[str]:
        values = [item.get(field) for item in items]
        if not all(map(_text, values)) or len(set(values)) != len(values):
            problems.append(f"{group} 的 {field} 必须是互不重复的非空字符串")
            return set()
        return set(values)

    if name == "sort-swap":
        for i, item in enumerate(objects("items", 2, 8), 1):
            value = item.get("value")
            if not _text(item.get("name")) or type(value) is not int or not -999 <= value <= 999:
                problems.append(f"第 {i} 项需要 name 和 −999～999 的整型 value")
            if "color" in item and not (isinstance(item["color"], str) and re.fullmatch(r"#[0-9a-fA-F]{6}", item["color"])):
                problems.append(f"第 {i} 项的 color 须为 #RRGGBB")

    elif name == "classify":
        baskets = objects("baskets", 2, 4)
        ids = unique(baskets, "id", "baskets")
        if not all(_text(basket.get("label")) for basket in baskets):
            problems.append("每个篮子都需要 label")
        cards = objects("cards", 6, 10)
        used = set()
        for i, card in enumerate(cards, 1):
            basket = card.get("basket")
            if not _text(card.get("text")) or not _text(basket) or basket not in ids:
                problems.append(f"第 {i} 张卡需要 text 和有效的 basket")
            else:
                used.add(basket)
            if "emoji" in card and not _text(card["emoji"]):
                problems.append(f"第 {i} 张卡的 emoji 必须是非空字符串")
            if "image" in card and not _image(card["image"]):
                problems.append(f"第 {i} 张卡的 image 须为图片 data URI 或绝对 HTTP(S) URL")
        if cards and ids - used:
            problems.append("每个篮子至少对应一张卡")

    elif name == "sequence":
        steps = objects("steps", 4, 7)
        ids = unique(steps, "id", "steps")
        if not all(_text(step.get("text")) for step in steps):
            problems.append("每个步骤都需要 text")
        if "start" in cfg:
            start = cfg["start"]
            if (not isinstance(start, list) or not all(map(_text, start)) or len(start) != len(ids)
                    or set(start) != ids or start == [step.get("id") for step in steps]):
                problems.append("start 须是所有步骤 id 的非正确次序排列")

    elif name == "pixel-paint":
        levels = cfg.get("levels", 2)
        if type(levels) is not int or levels not in (2, 4):
            problems.append("levels 须为 2 或 4")
            levels = 2
        if cfg.get("mode", "paint") not in ("paint", "decode"):
            problems.append("mode 须为 paint 或 decode")
        pixels = cfg.get("pixels")
        if not isinstance(pixels, list) or not 2 <= len(pixels) <= 12 or any(
            not isinstance(row, list) or len(row) != len(pixels)
            or any(type(value) is not int or not 0 <= value < levels for value in row)
            for row in pixels
        ):
            problems.append(f"pixels 须为 2×2～12×12 的整型方阵，编号范围 0～{levels - 1}")

    elif name == "path-pick":
        nodes = objects("nodes", 3, 10)
        ids = unique(nodes, "id", "nodes")
        graph = {key: set() for key in ids}
        coordinates = set()
        for i, point in enumerate(nodes, 1):
            x, y = point.get("x"), point.get("y")
            if not _text(point.get("label")) or not (_number(x) and _number(y) and 8 <= x <= 92 and 12 <= y <= 88):
                problems.append(f"第 {i} 个节点需要 label、x（8～92）及 y（12～88）")
            elif (x, y) in coordinates:
                problems.append(f"第 {i} 个节点与其他节点坐标重复")
            else:
                coordinates.add((x, y))
        for i, edge in enumerate(objects("edges", 1, 45), 1):
            source, target, weight = edge.get("from"), edge.get("to"), edge.get("weight")
            if (not _text(source) or not _text(target) or source not in ids or target not in ids
                    or source == target or type(weight) is not int or not 0 <= weight <= 999):
                problems.append(f"第 {i} 条边需要两个不同的有效节点 id 和整型 weight（0～999）")
            elif target in graph[source]:
                problems.append(f"第 {i} 条边重复")
            else:
                graph[source].add(target)
                graph[target].add(source)
        start, goal = cfg.get("start"), cfg.get("goal")
        if not _text(start) or not _text(goal) or start not in ids or goal not in ids or start == goal:
            problems.append("start 和 goal 必须是不同的有效节点 id")
        else:
            visited = {start}
            frontier = [start]
            while frontier:
                neighbors = graph[frontier.pop()] - visited
                frontier.extend(neighbors)
                visited.update(neighbors)
            if goal not in visited:
                problems.append("起点与终点必须连通")
        if "unit" in cfg and not _text(cfg["unit"]):
            problems.append("unit 必须是非空字符串")

    elif name == "pair-match":
        pairs = objects("pairs", 2, 6)
        unique(pairs, "left", "pairs")
        unique(pairs, "right", "pairs")

    elif name == "split-pick":
        samples = objects("samples", 4, 12)
        unique(samples, "name", "samples")
        labels = set()
        for i, sample in enumerate(samples, 1):
            label, features = sample.get("label"), sample.get("features")
            if _text(label):
                labels.add(label)
            if not _text(label) or not isinstance(features, dict) or not features or not all(
                _text(key) and _scalar(value) for key, value in features.items()
            ):
                problems.append(f"第 {i} 个样本需要 label 和有效的 features")
        if samples and len(labels) < 2:
            problems.append("samples 至少包含两个类别")
        for i, candidate in enumerate(objects("candidates", 2, 4), 1):
            op, feature, value = candidate.get("op"), candidate.get("feature"), candidate.get("value")
            if (not _text(candidate.get("label")) or not _text(feature) or op not in ("eq", "le")
                    or not (_number(value) if op == "le" else _scalar(value))):
                problems.append(f"第 {i} 个条件需要 label、feature、op 和匹配的 value")
                continue
            values = [sample["features"].get(feature) if isinstance(sample.get("features"), dict) else None for sample in samples]
            if not all(_number(item) if op == "le" else _scalar(item) for item in values):
                problems.append(f"第 {i} 个条件引用的特征必须在所有样本中存在，le 需要数值")
                continue
            # Python 的布尔值可与整数相等，模板的严格相等会区分两者。
            sides = {item <= value if op == "le" else (type(item) is bool) == (type(value) is bool) and item == value
                     for item in values}
            if samples and len(sides) != 2:
                problems.append(f"第 {i} 个条件的两组都必须有样本")

    return problems


def render_game(name: str, cfg: dict, theme_css: str = "") -> str:
    """校验配置并填入 HTML，主题样式由调用方提供。"""
    problems = validate_config(name, cfg)
    if problems:
        raise ValueError("；".join(problems))
    template = (_TEMPLATES / f"{name}.html").read_text(encoding="utf-8")
    # 转义所有小于号，避免闭合 script，也避免进入 HTML 注释解析状态。
    data = json.dumps(cfg, ensure_ascii=False, allow_nan=False).replace("<", r"\u003c")
    values = {"__CONFIG__": data, "__THEME__": theme_css}
    return _PLACEHOLDERS.sub(lambda match: values[match[0]], template)
