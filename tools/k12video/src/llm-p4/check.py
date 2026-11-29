"""大模型逐字生成：画面里的示意数字自洽性核对（候选字概率和 ≤ 1 且"光"最高、诗句原文、接龙顺序），生成 data.generated.ts。
概率与词元编号都是示意值，画面上标"示意"。
    python src/llm-p4/check.py
"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROMPT = "床前明月"
CANDS = [("光", 0.83), ("亮", 0.06), ("下", 0.04), ("夜", 0.03), ("楼", 0.02)]
POEM = "床前明月光，疑是地上霜"          # 李白《静夜思》
TRAIN = ("春眠不觉晓，处处闻啼", "鸟", "猫")  # 孟浩然《春晓》：前文、正确的下一个字、示意的错误猜测
TOKENS = [("我", 2769), ("喜欢", 18034), ("人工", 30287), ("智能", 41522)]   # 编号为示意
ATT = ["小猫", "追", "着", "毛线", "球", "跑", "，", "它"]
ATT_W = [0.58, 0.06, 0.02, 0.17, 0.10, 0.06, 0.01]                         # "它"看前面各词的注意力（示意）

assert abs(sum(p for _, p in CANDS)) <= 1 and max(CANDS, key=lambda c: c[1])[0] == "光"
assert POEM.startswith(PROMPT + "光") and len(POEM) == 11
assert TRAIN[0] + TRAIN[1] == "春眠不觉晓，处处闻啼鸟"
assert "".join(t for t, _ in TOKENS) == "我喜欢人工智能"
assert abs(sum(ATT_W) - 1) < 1e-9 and ATT_W.index(max(ATT_W)) == 0      # "它"最关注"小猫"
nar = json.loads((HERE / "narration.json").read_text(encoding="utf-8"))
sp = {it["id"]: it["speak"] for it in nar["items"]}
assert "床前明月" in sp["s3"] and "床前明月光" in sp["s4"] and "自回归" in sp["s5"] and "词元" in sp["s6"]
print(f"候选（示意）：{CANDS}，合计 {sum(p for _, p in CANDS):.2f}（其余字分走剩下的）")
print(f"接龙：{PROMPT} → " + " → ".join(POEM[len(PROMPT) + i] for i in range(len(POEM) - len(PROMPT))))
print(f"训练样例：{TRAIN[0]}[?] 正确 = {TRAIN[1]}；注意力（示意）：'它' 最关注 '{ATT[0]}'")
(HERE / "data.generated.ts").write_text(
    "// 由 check.py 生成，勿手改（概率、编号、注意力权重都是示意值）\n"
    f"export const PROMPT = {json.dumps(PROMPT, ensure_ascii=False)};\n"
    f"export const CANDS = {json.dumps(CANDS, ensure_ascii=False)} as [string, number][];\n"
    f"export const POEM = {json.dumps(POEM, ensure_ascii=False)};\n"
    f"export const TRAIN = {json.dumps(TRAIN, ensure_ascii=False)};\n"
    f"export const TOKENS = {json.dumps(TOKENS, ensure_ascii=False)} as [string, number][];\n"
    f"export const ATT = {json.dumps(ATT, ensure_ascii=False)};\n"
    f"export const ATT_W = {json.dumps(ATT_W)};\n", encoding="utf-8")
