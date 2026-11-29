"""二分查找猜数（1～100，答案 62）：核对旁白里的每次猜测、松鼠的回答、剩下的范围，暴力验证"最多 7 次"，生成 data.generated.ts。
    python src/searching-p2/check.py
"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
LO, HI, SECRET = 1, 100, 62


def play(secret):
    lo, hi, log = LO, HI, []
    while True:
        g = (lo + hi) // 2
        if g == secret:
            log.append({"guess": g, "reply": "对", "lo": lo, "hi": hi})
            return log
        if g < secret:
            log.append({"guess": g, "reply": "小了", "lo": lo, "hi": hi})
            lo = g + 1
        else:
            log.append({"guess": g, "reply": "大了", "lo": lo, "hi": hi})
            hi = g - 1


log = play(SECRET)
assert [x["guess"] for x in log] == [50, 75, 62] and [x["reply"] for x in log] == ["小了", "大了", "对"]
after2 = (51, 74)
assert log[2]["lo"] == after2[0] and log[2]["hi"] == after2[1]
worst = max(len(play(s)) for s in range(LO, HI + 1))
assert worst == 7, worst
# 最坏情况下每猜一次后还剩几个数（下一次比较前）
sizes, n = [100], 100
while n > 1:
    n = n // 2          # 猜中间、没猜中：较大的一边最多 n//2 个
    sizes.append(n)
assert sizes[:3] == [100, 50, 25]
nar = json.loads((HERE / "narration.json").read_text(encoding="utf-8"))
sp = {it["id"]: it["speak"] for it in nar["items"]}
assert "先猜五十" in sp["s5"] and "小了" in sp["s5"]
assert "七十五" in sp["s6"] and "大了" in sp["s6"] and "五十一到七十四" in sp["s6"]
assert "六十二" in sp["s7"] and "三次" in sp["s7"]
assert "最多猜七次" in sp["s9"] and "剩五十" in sp["s9"] and "剩二十五" in sp["s9"]
assert "一百次" in sp["s3"]
print("答案 62：" + " → ".join(f"{x['guess']}（{x['reply']}）" for x in log))
print(f"1～100 里所有答案，二分最多 {worst} 次；顺序查找最多 100 次")
print("最坏情况剩下的数：" + " → ".join(map(str, sizes)))
(HERE / "data.generated.ts").write_text(
    "// 由 check.py 生成，勿手改\n"
    f"export const LOG = {json.dumps(log, ensure_ascii=False)} as const;\n"
    f"export const SIZES = {json.dumps(sizes)};\n"
    f"export const WORST = {worst};\n", encoding="utf-8")
