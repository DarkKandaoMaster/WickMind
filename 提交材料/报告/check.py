"""检查 报告正文.md（唯一源文件）：字数、图表公式与引文编号、文风。只读，不改文件。

用法：python 提交材料/报告/check.py
"""
import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent
MD = ROOT / "报告正文.md"

MATH_BLOCK = re.compile(r"\$\$.*?\$\$", re.S)
MATH_INLINE = re.compile(r"\$[^$\n]+\$")
HAN = re.compile(r"[\u4e00-\u9fff]")
CITE = re.compile(r"\[(\d+(?:[,，]\s*\d+)*(?:[-–]\d+)?)\]")


def strip_math(text: str) -> str:
    return MATH_INLINE.sub("", MATH_BLOCK.sub("", text))


def cite_nums(s: str) -> list[int]:
    out: list[int] = []
    for part in re.split(r"[,，]\s*", s):
        a, _, b = re.sub(r"–", "-", part).partition("-")
        out += list(range(int(a), int(b) + 1)) if b else [int(a)]
    return out


def main() -> int:
    full = MD.read_text(encoding="utf-8").lstrip("\ufeff")
    if "## 参考文献" not in full:
        print("!! 缺少“## 参考文献”一节")
        return 1
    prose, refs = full.split("## 参考文献", 1)
    no_math = strip_math(prose)
    problems = 0

    # ---- 字数：正文+表格+图题的汉字，不含公式与参考文献 ----
    han_all = len(HAN.findall(no_math))
    han_tables = sum(len(HAN.findall(l)) for l in no_math.splitlines() if l.startswith("|"))
    print(f"汉字：正文+表格+图题 {han_all}（其中表格 {han_tables}）；参考文献另 {len(HAN.findall(refs))}")
    secs = re.split(r"(?m)^(?=## \d+\.)", no_math)
    per = {m.group(1): len(HAN.findall(s)) for s in secs if (m := re.match(r"## (\d+)\.", s))}
    print("各节汉字（含表）：", per)
    if han_all > 5000:
        print("!! 超过 5000 字")

    # ---- 图、表、公式 ----
    def seq(name: str, nums: list[int]) -> None:
        nonlocal problems
        ok = nums == list(range(1, len(nums) + 1))
        problems += not ok
        print(f"{name}编号：", nums, "连续" if ok else "!! 不连续")

    figs = [int(x) for x in re.findall(r"(?m)^!\[图 ?(\d+)", prose)]
    seq("图", figs)
    tabs = [int(x) for x in re.findall(r"(?m)^表 ?(\d+)  ", prose)]
    seq("表", tabs)
    tags = [int(x) for x in re.findall(r"\\tag\{(\d+)\}", prose)]
    seq("公式", tags)
    body_lines = "\n".join(l for l in no_math.splitlines() if not re.match(r"!\[|表 ?\d+  ", l))
    for name, pat, have in (("图", r"图 ?(\d+)", figs), ("表", r"表 ?(\d+)", tabs), ("公式", r"式（(\d+)）", tags)):
        refd = {int(x) for x in re.findall(pat, body_lines)}
        if bad := sorted(refd - set(have)):
            problems += 1
            print(f"!! 正文引用了不存在的{name}：", bad)
        if unref := sorted(set(have) - refd):
            print(f"注意：正文没有提到的{name}：", unref)

    # ---- 引文：顺序编码制，按首次出现顺序 1..N，与参考文献条目一一对应 ----
    entries = [int(x) for x in re.findall(r"(?m)^\[(\d+)\]\s", refs)]
    seq("参考文献条目", entries)
    appear: list[int] = []
    for m in CITE.finditer(no_math):
        for n in cite_nums(m.group(1)):
            if n not in appear:
                appear.append(n)
    first_order_ok = appear == list(range(1, len(appear) + 1))
    problems += not first_order_ok
    print("引文首次出现顺序：", appear, "正确" if first_order_ok else "!! 应按首次出现顺序编号")
    if missing := sorted(set(appear) - set(entries)):
        problems += 1
        print("!! 正文引用了不存在的文献：", missing)
    if unused := sorted(set(entries) - set(appear)):
        problems += 1
        print("!! 参考文献中未被正文引用：", unused)

    # ---- 文风 ----
    for pat, why in (
        (r"「|」", "直角引号"),
        (r"闭环|兜底|透传|链路|赋能|抓手", "黑话"),
        (r"(?m)^(- |\d+\. )", "项目符号"),
        (r"(?m)^\*\*[^*]+\*\*", "加粗段头"),
    ):
        hits = [l for l in no_math.splitlines() if re.search(pat, l)]
        if hits:
            print(f"!! {why} {len(hits)} 处：", [h[:40] for h in hits[:5]])
    body_after_1 = no_math.split("## 2.", 1)[-1] if "## 2." in no_math else ""
    if "小灯" in body_after_1:
        print("!! 第 1 节以外出现“小灯”：", [l[:40] for l in body_after_1.splitlines() if "小灯" in l][:5])
    for p in re.findall(r"!\[[^\]]*\]\(([^)]+)\)", prose):
        if not (ROOT / p).exists():
            problems += 1
            print("!! 图片不存在：", p)

    print("检查通过" if not problems else f"!! {problems} 项编号/引用问题")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
