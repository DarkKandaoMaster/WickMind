"""k 近邻分苹果 / 橘子：核对旁白说的"最近 3 个 = 2 苹果 + 1 橘子 → 苹果"、"只看最近 1 个是个特殊的橘子"，
并且苹果都在左下、橘子都在右上（除那个特殊橘子）；生成 data.generated.ts（画面只从这里取点）。
    python src/classify-p3/check.py
"""
import json, math
from pathlib import Path

HERE = Path(__file__).resolve().parent
# (颜色 0=偏红…1=偏橙, 表皮 0=光滑…1=粗糙, 类别)
APPLES = [(0.14, 0.18), (0.22, 0.30), (0.30, 0.16), (0.18, 0.40), (0.33, 0.30), (0.26, 0.08), (0.10, 0.28), (0.37, 0.22), (0.27, 0.46)]
ORANGES = [(0.70, 0.66), (0.82, 0.74), (0.76, 0.86), (0.64, 0.80), (0.88, 0.62), (0.72, 0.56), (0.90, 0.86), (0.60, 0.68)]
ODD = (0.52, 0.42)            # 特殊的橘子：颜色偏红、表皮偏光滑
NEW = (0.45, 0.36)
pts = [(x, y, "apple") for x, y in APPLES] + [(x, y, "orange") for x, y in ORANGES] + [(ODD[0], ODD[1], "orange")]
d = sorted(((math.dist(NEW, (x, y)), x, y, c) for x, y, c in pts))
k1 = [c for _, _, _, c in d[:1]]
k3 = [c for _, _, _, c in d[:3]]
assert k1 == ["orange"] and (d[0][1], d[0][2]) == ODD, d[:1]
assert k3.count("apple") == 2 and k3.count("orange") == 1, k3
assert d[3][0] > d[2][0] + 0.01                          # 第 3、4 近不并列，圈画得清楚
for k in (5, 7):
    v = [c for _, _, _, c in d[:k]]
    print(f"k={k}: 苹果 {v.count('apple')}、橘子 {v.count('orange')}")
assert all(x < 0.5 and y < 0.5 for x, y in APPLES) and all(x > 0.55 and y > 0.5 for x, y in ORANGES)
print("离新水果最近的点：" + "；".join(f"{c} ({x:.2f},{y:.2f}) 距离 {r:.3f}" for r, x, y, c in d[:4]))
print("k=1 → 橘子（被特殊点带偏）；k=3 → 苹果 2 : 橘子 1 → 苹果")
(HERE / "data.generated.ts").write_text(
    "// 由 check.py 生成，勿手改\n"
    f"export const POINTS = {json.dumps([{'x': x, 'y': y, 'c': c, 'odd': (x, y) == ODD} for x, y, c in pts])};\n"
    f"export const NEW = {json.dumps(NEW)};\n"
    f"export const NEAR = {json.dumps([{'x': x, 'y': y, 'c': c, 'r': round(r, 4)} for r, x, y, c in d[:4]])};\n",
    encoding="utf-8")
