"""决策树（游乐场 8 天记录）：核对旁白里的各分组计数、"按天气分更干净"（猜错数与信息增益两种算法都比较）、
晴天再按风分后每片叶子纯净、"晴天 + 小风 → 来"，并生成 data.generated.ts。
    python src/decision-tree-p3/check.py
"""
import json, math
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROWS = [  # 天气, 风, 来了吗
    ("晴", "小", True), ("晴", "大", False), ("阴", "小", True), ("阴", "大", True),
    ("雨", "小", False), ("雨", "大", False), ("晴", "小", True), ("阴", "小", True),
]
FEAT = {"天气": 0, "风": 1}


def H(rows):
    c = Counter(r[2] for r in rows)
    n = len(rows)
    return -sum(v / n * math.log2(v / n) for v in c.values() if v)


def split(rows, f):
    g = {}
    for r in rows:
        g.setdefault(r[FEAT[f]], []).append(r)
    return g


def errors(rows, f):          # 每组按多数结论猜，猜错几个
    return sum(len(rs) - max(Counter(r[2] for r in rs).values()) for rs in split(rows, f).values())


def gain(rows, f):
    return H(rows) - sum(len(rs) / len(rows) * H(rs) for rs in split(rows, f).values())


w = split(ROWS, "天气")
assert len(w["阴"]) == 3 and all(r[2] for r in w["阴"])                 # 阴天三次都来了
assert len(w["雨"]) == 2 and not any(r[2] for r in w["雨"])             # 雨天两次都没来
assert {r[2] for r in w["晴"]} == {True, False}                         # 只有晴天还混着
v = split(ROWS, "风")
assert len(v["小"]) == 5 and sum(not r[2] for r in v["小"]) == 1        # 小风 5 天，1 天没来
assert len(v["大"]) == 3 and sum(r[2] for r in v["大"]) == 1            # 大风 3 天，1 天来了
e_w, e_v = errors(ROWS, "天气"), errors(ROWS, "风")
g_w, g_v = gain(ROWS, "天气"), gain(ROWS, "风")
assert e_w < e_v and g_w > g_v
sunny = w["晴"]
sv = split(sunny, "风")
assert all(r[2] for r in sv["小"]) and not any(r[2] for r in sv["大"])  # 小风来了，大风没来
assert gain(sunny, "风") == H(sunny)


def predict(weather, wind):
    if weather == "阴":
        return True
    if weather == "雨":
        return False
    return wind == "小"


assert all(predict(a, b) == c for a, b, c in ROWS)                      # 树把 8 天全部分对
assert predict("晴", "小") is True
print(f"总体：来 {sum(r[2] for r in ROWS)} 天、没来 {sum(not r[2] for r in ROWS)} 天，熵 {H(ROWS):.3f}")
print(f"按天气分：猜错 {e_w} 个，信息增益 {g_w:.3f}；按风分：猜错 {e_v} 个，信息增益 {g_v:.3f} → 树根 = 天气")
print(f"晴天 {len(sunny)} 天再按风分：信息增益 {gain(sunny, '风'):.3f}（分完全纯）；预测 晴天 + 小风 → 来")
(HERE / "data.generated.ts").write_text(
    "// 由 check.py 生成，勿手改\n"
    f"export const ROWS = {json.dumps([{'w': a, 'v': b, 'go': c} for a, b, c in ROWS], ensure_ascii=False)};\n"
    f"export const GAIN = {json.dumps({'天气': round(g_w, 2), '风': round(g_v, 2)}, ensure_ascii=False)};\n"
    f"export const ERR = {json.dumps({'天气': e_w, '风': e_v}, ensure_ascii=False)};\n", encoding="utf-8")
