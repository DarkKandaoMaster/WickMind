"""像素（小学低年级）：核对笑脸 8×8 黑白图 ↔ 0/1 串互相还原一致、粉色 RGB 数值，并生成 data.generated.ts；
另从课程包插画做"放大变像素"用的低分辨率图（public/img/pixels-p1-low.png，96×64，画面里用 pixelated 放大）。
    python src/pixels-p1/check.py
"""
import json
from pathlib import Path
from PIL import Image

HERE = Path(__file__).resolve().parent
PROJ = HERE.parents[1]
PACK = PROJ.parents[1] / "packs" / "k12-ai"
SMILE = ["00111100", "01000010", "10100101", "10000001", "10100101", "10011001", "01000010", "00111100"]
assert len(SMILE) == 8 and all(len(r) == 8 and set(r) <= {"0", "1"} for r in SMILE)
grid = [[int(c) for c in r] for r in SMILE]
bits = "".join(SMILE)
back = [[int(bits[r * 8 + c]) for c in range(8)] for r in range(8)]          # 由 0/1 串还原
assert back == grid
assert grid[2][2] == grid[2][5] == 1 and grid[5][3] == grid[5][4] == 1      # 两只眼睛、嘴巴
PINK = (255, 192, 203)                                                      # CSS pink = #FFC0CB
assert "#%02X%02X%02X" % PINK == "#FFC0CB"
nar = json.loads((HERE / "narration.json").read_text(encoding="utf-8"))
sp = {it["id"]: it["speak"] for it in nar["items"]}
assert "涂黑的格子记作一" in sp["s7"] and "留白的格子记作零" in sp["s7"]
print(f"笑脸 8×8：黑格 {bits.count('1')} 个、白格 {bits.count('0')} 个，0/1 串还原一致")
print("每行：" + " ".join(SMILE))
print(f"粉色 RGB {PINK} = #FFC0CB")
# 放大用的低分辨率图：原图 1536×1024 → 96×64（每格 = 原图 16×16 的平均色）
src = Image.open(PACK / "scenes/ys-xxkj-g3/img/u2-1.webp").convert("RGB")
low = src.resize((96, 64), Image.BOX)
(PROJ / "public" / "img").mkdir(parents=True, exist_ok=True)
low.save(PROJ / "public" / "img" / "pixels-p1-low.png")
src.save(PROJ / "public" / "img" / "pixels-p1-photo.jpg", quality=92)
(HERE / "data.generated.ts").write_text(
    "// 由 check.py 生成，勿手改\n"
    f"export const SMILE = {json.dumps(SMILE)};\n"
    f"export const PINK = {json.dumps(PINK)};\n", encoding="utf-8")
