"""把 提交材料/报告/稿/ 下的分节稿拼成 报告正文.md，替换引文占位键，做编号与字数检查。

用法：python 提交材料/报告/assemble.py [--check-only]
"""
import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent
DRAFT = ROOT / "稿"
OUT = ROOT / "报告正文.md"
TITLE = "# WickMind：多模态 K12 人工智能通识课教学助手对话智能体"

MATH_BLOCK = re.compile(r"\$\$.*?\$\$", re.S)
MATH_INLINE = re.compile(r"\$[^$\n]+\$")
HAN = re.compile(r"[\u4e00-\u9fff]")


def read(name: str) -> str:
    return (DRAFT / name).read_text(encoding="utf-8").strip("\ufeff").strip()


def strip_math(text: str) -> str:
    return MATH_INLINE.sub("", MATH_BLOCK.sub("", text))


def split_sections(text: str) -> dict[int, str]:
    out: dict[int, str] = {}
    for p in re.split(r"(?m)^(?=## \d+\.)", text):
        m = re.match(r"## (\d+)\.", p)
        if m:
            out[int(m.group(1))] = p.strip()
    return out


def load_refs() -> tuple[dict[str, int], dict[int, str]]:
    text = read("参考文献.md")
    keys: dict[str, int] = {}
    for line in text.splitlines():
        m = re.match(r"\|\s*`?\[@([\w-]+)\]`?\s*\|\s*(\d+)\s*\|", line)
        if m:
            keys[m.group(1)] = int(m.group(2))
    entries = {int(n): body.strip() for n, body in re.findall(r"(?m)^\[(\d+)\]\s+(.+)$", text)}
    return keys, entries


def main() -> int:
    check_only = "--check-only" in sys.argv
    secs: dict[int, str] = {}
    for f in ("第1-2-8节.md", "第3节.md", "第4节.md", "第5-6-7节.md"):
        secs.update(split_sections(read(f)))
    missing = [n for n in range(1, 9) if n not in secs]
    if missing:
        print("缺节：", missing)
        return 1
    old_keys, old_entries = load_refs()
    body = "\n\n".join(secs[n] for n in range(1, 9))

    unknown = sorted(set(re.findall(r"\[@([\w-]+)\]", body)) - set(old_keys))
    if unknown:
        print("!! 未知引文键：", unknown)

    # 顺序编码制：按正文首次出现顺序编号；未引用的条目丢弃
    appear: list[str] = []
    for k in re.findall(r"\[@([\w-]+)\]", strip_math(body)):
        if k in old_keys and k not in appear:
            appear.append(k)
    keys = {k: i + 1 for i, k in enumerate(appear)}
    dropped = [k for k in old_keys if k not in keys]
    if dropped:
        print("未被引用、已丢弃的文献：", dropped)
    entries = [f"[{keys[k]}] {old_entries[old_keys[k]]}" for k in appear]

    def repl(m: re.Match) -> str:
        ks = re.findall(r"\[@([\w-]+)\]", m.group(0))
        nums = sorted({keys[k] for k in ks if k in keys})
        return "[" + ",".join(str(n) for n in nums) + "]" if nums else m.group(0)

    body = re.sub(r"(\[@[\w-]+\]\s*)+", repl, body)
    body = re.sub(r"(?<=[\u4e00-\u9fff）])\[(\d[\d,]*)\]", r" [\1]", body)  # 汉字后角标前留一个空格
    body = re.sub(r"\[(\d[\d,]*)\](?=[\u4e00-\u9fff])", r"[\1] ", body)  # 角标后接汉字也留一个空格

    full = TITLE + "\n\n" + body + "\n\n## 参考文献\n\n" + "\n\n".join(entries) + "\n"

    # ---- 检查 ----
    prose = full.split("## 参考文献")[0]
    no_math = strip_math(prose)
    han_all = len(HAN.findall(no_math))
    han_tables = sum(len(HAN.findall(l)) for l in no_math.splitlines() if l.startswith("|"))
    han_refs = len(HAN.findall(full.split("## 参考文献")[1]))
    print(f"汉字：正文+表格+图题 {han_all}（其中表格 {han_tables}）；参考文献另 {han_refs}")
    per = {n: len(HAN.findall(strip_math(secs[n]))) for n in range(1, 9)}
    print("各节汉字（含表）：", per)

    figs = [int(x) for x in re.findall(r"(?m)^!\[图 (\d+)", full)]
    print("图编号：", figs, "连续" if figs == list(range(1, len(figs) + 1)) else "!! 不连续")
    fig_refs = sorted({int(x) for x in re.findall(r"图 (\d+)", no_math)})
    bad = [f for f in fig_refs if f not in figs]
    if bad:
        print("!! 正文引用了不存在的图：", bad)
    tabs = [int(x) for x in re.findall(r"(?m)^表 (\d+)  ", full)]
    print("表编号：", tabs, "连续" if tabs == list(range(1, len(tabs) + 1)) else "!! 不连续")
    tags = [int(x) for x in re.findall(r"\\tag\{(\d+)\}", full)]
    print("公式编号：", tags, "连续" if tags == list(range(1, len(tags) + 1)) else "!! 不连续")
    eq_refs = sorted({int(x) for x in re.findall(r"式（(\d+)）", no_math)})
    bad = [e for e in eq_refs if e not in tags]
    if bad:
        print("!! 正文引用了不存在的公式：", bad)
    print("引文编号顺序：", [keys[k] for k in appear], "共", len(entries), "条")
    for pat, why in (
        (r"「|」", "直角引号"),
        (r"闭环|兜底|透传|链路|赋能|抓手", "黑话"),
        (r"(?m)^(- |\d+\. )", "项目符号"),
        (r"(?m)^\*\*[^*]+\*\*", "加粗段头"),
    ):
        hits = [l for l in no_math.splitlines() if re.search(pat, l)]
        if hits:
            print(f"!! {why} {len(hits)} 处：", [h[:40] for h in hits[:5]])
    others = "\n".join(secs[n] for n in range(2, 9))
    if "小灯" in others:
        print("!! 第 1 节以外出现“小灯”：", [l[:40] for l in others.splitlines() if "小灯" in l][:5])
    for p in re.findall(r"!\[[^\]]*\]\(([^)]+)\)", full):
        if not (ROOT / p).exists():
            print("!! 图片不存在：", p)

    if not check_only:
        OUT.write_text(full, encoding="utf-8")
        print("->", OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
