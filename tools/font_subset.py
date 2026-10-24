"""把 Noto Serif SC 变量字体子集化成前端用的 woff2。

字集 = GB2312 一级字（3755）+ 指定目录里文本文件出现的全部非 ASCII 字符
      + ASCII 0x20–0x7E + 常用中英文标点 / 数学符号 / 上下标数字 / 希腊字母。
源字体：GitHub notofonts/noto-cjk 的 Serif/Variable/OTF/Subset/NotoSerifSC-VF.otf（约 22 MB，不入库）。

用法（在仓库根目录）：
    $PY tools/font_subset.py --src "D:/Programs/DevEnvironments/安装包/noto-serif-sc/NotoSerifSC-VF.otf"
    $PY tools/font_subset.py --src <otf> --dry-run              # 只统计字集，不写字体
    $PY tools/font_subset.py --src <otf> --dirs packs/data-structures frontend/src   # 自定义扫描目录
    $PY tools/font_subset.py --src <otf> --out <其它输出路径>

改了课程包内容或界面文案后重跑一次即可。默认会覆盖 frontend/public/fonts/noto-serif-sc-vf.woff2；
需要留旧版时先自己复制到 _待删除/ 下（本脚本不删除任何文件）。
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = ROOT / "frontend" / "public" / "fonts" / "noto-serif-sc-vf.woff2"
DEFAULT_DIRS = [
    "packs/data-structures",
    "frontend/src",
    "backend/app/agent/templates",
    "packs/data-structures/prompts",
]
TEXT_EXTS = {
    ".md", ".yaml", ".yml", ".ts", ".tsx", ".js", ".mjs", ".jsx", ".json", ".css",
    ".html", ".htm", ".txt", ".toml", ".c", ".cpp", ".h", ".hpp",
}
SKIP_DIRS = {"node_modules", ".next", "__pycache__", ".git"}

PUNCT = (
    "，。、；：？！“”‘’（）《》〈〉【】—…·～×÷≤≥≠≈∑∞√→←↑↓△○●■□★☆※§¥°′″％"
    "∈∉⊂⊆∪∩∧∨¬∀∃"
    "⁰¹²³⁴⁵⁶⁷⁸⁹₀₁₂₃₄₅₆₇₈₉"
    "「」『』〔〕［］｛｝＜＞＝＋－／＼｜＿＃＆＊＠＾｀；：，．"
    "–―‐‰№℃⇒⇔↔⌈⌉⌊⌋∅∵∴±"
)
GREEK = "".join(chr(c) for c in range(0x3B1, 0x3CA) if c != 0x3C2) + "ς" + "".join(
    chr(c) for c in range(0x391, 0x3AA) if c != 0x3A2
)
ASCII = "".join(chr(c) for c in range(0x20, 0x7F))


def gb2312_level1() -> str:
    """GB2312 一级汉字：区 16～55（0xB0～0xD7），位 1～94；55 区只到 89 位。"""
    out = []
    for hi in range(0xB0, 0xD8):
        for lo in range(0xA1, 0xFF):
            if hi == 0xD7 and lo > 0xF9:
                break
            out.append(bytes([hi, lo]).decode("gb2312"))
    assert len(out) == 3755, len(out)
    return "".join(out)


def read_text(p: Path) -> str:
    raw = p.read_bytes()
    for enc in ("utf-8-sig", "gbk"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="ignore")


def is_cjk(ch: str) -> bool:
    c = ord(ch)
    return 0x3400 <= c <= 0x4DBF or 0x4E00 <= c <= 0x9FFF or 0xF900 <= c <= 0xFAFF or 0x20000 <= c <= 0x2FA1F


def scan_dirs(dirs: list[str]) -> tuple[Counter, dict[str, int]]:
    """返回 (字符计数, 每个目录贡献的非 ASCII 字符种数)。"""
    seen: set[Path] = set()
    counts: Counter = Counter()
    per_dir: dict[str, int] = {}
    for d in dirs:
        base = (ROOT / d).resolve()
        if not base.exists():
            print(f"  [跳过] 目录不存在：{d}")
            continue
        chars: set[str] = set()
        nfiles = 0
        for p in base.rglob("*"):
            if not p.is_file() or p.suffix.lower() not in TEXT_EXTS:
                continue
            if any(part in SKIP_DIRS for part in p.parts):
                continue
            nfiles += 1
            text = read_text(p)
            nonascii = [ch for ch in text if ord(ch) > 0x7E and not ch.isspace()]
            chars.update(nonascii)
            if p not in seen:
                counts.update(nonascii)
                seen.add(p)
        per_dir[d] = len(chars)
        print(f"  {d}: {nfiles} 个文件，非 ASCII 字符 {len(chars)} 种（汉字 {sum(map(is_cjk, chars))}）")
    return counts, per_dir


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--src", required=True, help="源字体 NotoSerifSC-VF.otf 路径")
    ap.add_argument("--out", default=str(DEFAULT_OUT), help=f"输出 woff2（默认 {DEFAULT_OUT.relative_to(ROOT)}）")
    ap.add_argument("--dirs", nargs="+", default=DEFAULT_DIRS, help="扫描字符的目录（相对仓库根）")
    ap.add_argument("--dry-run", action="store_true", help="只统计字集，不写字体")
    args = ap.parse_args()

    from fontTools import subset
    from fontTools.ttLib import TTFont

    src = Path(args.src)
    out = Path(args.out)
    if not src.exists():
        print(f"源字体不存在：{src}", file=sys.stderr)
        return 2

    print("扫描目录：")
    counts, _ = scan_dirs(args.dirs)
    lvl1 = set(gb2312_level1())
    scanned = set(counts)
    base = set(ASCII) | set(PUNCT) | set(GREEK)
    wanted = lvl1 | scanned | base

    font = TTFont(src, lazy=True)
    cmap = font.getBestCmap()
    covered = {ch for ch in wanted if ord(ch) in cmap}
    missing = sorted(wanted - covered)
    extra_cjk = sorted(ch for ch in scanned if is_cjk(ch) and ch not in lvl1)

    print("字集：")
    print(f"  GB2312 一级字 {len(lvl1)}")
    print(f"  扫描到的非 ASCII 字符 {len(scanned)}（汉字 {sum(map(is_cjk, scanned))}，其中一级字以外 {len(extra_cjk)}）")
    print(f"  ASCII + 标点符号 + 希腊字母 {len(base)}")
    print(f"  合计 {len(wanted)}，源字体覆盖 {len(covered)}（汉字 {sum(map(is_cjk, covered))}）")
    if extra_cjk:
        print(f"  一级字以外的汉字：{''.join(extra_cjk)}")
    if missing:
        shown = "".join(missing[:80])
        print(f"  源字体没有的字符 {len(missing)} 个（走回退字体）：{shown}{' …' if len(missing) > 80 else ''}")

    old_size = out.stat().st_size if out.exists() else None
    if out.exists():
        try:
            old_cmap = set(TTFont(out, lazy=True).getBestCmap())
            new_cps = {ord(c) for c in covered}
            print(f"  与旧字体相比：新增 {len(new_cps - old_cmap)} 个码位，去掉 {len(old_cmap - new_cps)} 个")
        except Exception as e:  # noqa: BLE001
            print(f"  旧字体读不了：{e}")
    font.close()

    if args.dry_run:
        return 0

    opts = subset.Options()
    opts.flavor = "woff2"
    opts.hinting = False
    opts.desubroutinize = True
    opts.layout_features = ["*"]
    opts.name_IDs = ["*"]
    opts.name_languages = ["*"]
    opts.notdef_outline = True
    f = subset.load_font(str(src), opts)
    sub = subset.Subsetter(opts)
    sub.populate(unicodes=sorted(ord(c) for c in covered))
    sub.subset(f)
    out.parent.mkdir(parents=True, exist_ok=True)
    subset.save_font(f, str(out), opts)

    new_size = out.stat().st_size
    chk = TTFont(out)
    axes = [(a.axisTag, a.minValue, a.defaultValue, a.maxValue) for a in chk["fvar"].axes] if "fvar" in chk else []
    print("输出：")
    print(f"  {out}")
    print(f"  体积 {new_size / 1024 / 1024:.2f} MB" + (f"（旧 {old_size / 1024 / 1024:.2f} MB）" if old_size else ""))
    print(f"  cmap {len(chk.getBestCmap())} 个码位，变量轴 {axes}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
