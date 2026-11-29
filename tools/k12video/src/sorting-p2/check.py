"""冒泡排序（[5, 2, 4, 1]）：独立模拟一遍，核对旁白里每一步的数字与"换 / 不换"，并生成画面用的 data.generated.ts。
    python src/sorting-p2/check.py
"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
START = [5, 2, 4, 1]
CN = {1: "一", 2: "二", 4: "四", 5: "五"}

events = []          # {pass, i, a, b, swap}
settled = []         # (pass, 位置)
arr = START[:]
n = len(arr)
for p in range(n - 1):
    for i in range(n - 1 - p):
        a, b = arr[i], arr[i + 1]
        sw = a > b
        events.append({"pass": p + 1, "i": i, "a": a, "b": b, "swap": sw})
        if sw:
            arr[i], arr[i + 1] = b, a
    settled.append((p + 1, n - 1 - p))
assert arr == sorted(START), arr
passes = n - 1

# 旁白核对：每次比较都在旁白里以"X和Y比"出现，换 / 不换说法一致
nar = json.loads((HERE / "narration.json").read_text(encoding="utf-8"))
speak = {it["id"]: it["speak"] for it in nar["items"]}
CUE = ["s5", "s6", "s7", "s9", "s9", "s10"]          # 每次比较落在哪条旁白
ok = 0
for e, cid in zip(events, CUE):
    phrase = f"{CN[e['a']]}和{CN[e['b']]}比"
    assert phrase in speak[cid], (phrase, cid)
    tail = speak[cid][speak[cid].index(phrase):]
    nxt = tail.split("比", 1)[1]
    said_swap = ("换" in nxt.split("；")[0]) and ("不用换" not in nxt.split("；")[0])
    assert said_swap == e["swap"], (phrase, e)
    ok += 1
assert len(events) == len(CUE)
assert "一，二，四，五" in speak["s10"] and arr == [1, 2, 4, 5]
assert passes == 3 and "走三遍" in speak["s11"]
big = 10000
cmp_big = big * (big - 1) // 2
assert 45_000_000 <= cmp_big <= 55_000_000      # "差不多五千万次"
print(f"比较 {len(events)} 次，交换 {sum(e['swap'] for e in events)} 次，{passes} 遍；结果 {arr}")
for e in events:
    print(f"  第{e['pass']}遍 位置{e['i']}-{e['i'] + 1}：{e['a']} vs {e['b']} → {'交换' if e['swap'] else '不换'}")
print(f"10000 个数最坏比较次数 n(n-1)/2 = {cmp_big:,}（≈ 5000 万）")
print(f"旁白核对 {ok} 项通过")
(HERE / "data.generated.ts").write_text(
    "// 由 check.py 生成，勿手改\n"
    f"export const START = {json.dumps(START)};\n"
    f"export const EVENTS = {json.dumps(events)} as const;\n"
    f"export const SETTLED = {json.dumps(settled)} as const;\n"
    f"export const BIG_COMPARES = {cmp_big};\n",
    encoding="utf-8",
)
