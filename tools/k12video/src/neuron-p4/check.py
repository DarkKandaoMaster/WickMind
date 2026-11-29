"""人工神经元（周末爬山）：核对旁白里的权重、偏置、两种情况的加权和与输出，并生成 data.generated.ts。
    python src/neuron-p4/check.py
"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
W = [3, 2, 1]                 # 天气、作业、朋友
B = -4
CASES = [[1, 1, 0], [0, 1, 1]]  # 情况一：天气好、作业完、朋友没空；情况二：天气不好、作业完、朋友来


def neuron(x):
    z = sum(w * xi for w, xi in zip(W, x)) + B
    return z, 1 if z > 0 else 0


out = [neuron(x) for x in CASES]
assert out[0] == (1, 1) and out[1] == (-1, 0), out
# 顺便确认：8 种输入里，这个神经元什么时候说"去"
table = {(a, b, c): neuron([a, b, c])[1] for a in (0, 1) for b in (0, 1) for c in (0, 1)}
go = [k for k, v in table.items() if v]
assert go == [(1, 1, 0), (1, 1, 1)] or sorted(go) == sorted([(1, 1, 0), (1, 1, 1)])
nar = json.loads((HERE / "narration.json").read_text(encoding="utf-8"))
sp = {it["id"]: it["speak"] for it in nar["items"]}
assert "天气是三，作业是二，朋友是一" in sp["s5"] and "负四" in sp["s5"]
assert "三乘一，加二乘一，加一乘零，再加负四，等于一" in sp["s6"]
assert "零加二加一，再减四，等于负一" in sp["s8"]
assert "参数" in sp["s10"]
print(f"权重 {W}，偏置 {B}，激活：z > 0 输出 1")
for x, (z, y) in zip(CASES, out):
    print(f"  输入 {x}：z = {' + '.join(f'{w}×{xi}' for w, xi in zip(W, x))} + ({B}) = {z} → 输出 {y}（{'去' if y else '不去'}）")
print(f"8 种输入里输出 1 的：{sorted(go)}（天气好且作业写完才去）；参数个数 = 3 个权重 + 1 个偏置 = 4")
(HERE / "data.generated.ts").write_text(
    "// 由 check.py 生成，勿手改\n"
    f"export const W = {json.dumps(W)};\nexport const B = {B};\n"
    f"export const CASES = {json.dumps([{'x': x, 'z': z, 'y': y} for x, (z, y) in zip(CASES, out)])};\n", encoding="utf-8")
