"""把 提交材料/报告/报告正文.md 按模板生成 docx。

用法：python build_docx.py [--md 报告.md] [--out 报告.docx]
公式：$$…\\tag{n}$$ 显示公式、$…$ 行内公式，一次性交给 pandoc 转成 Word 原生公式（OMML）。
"""
import argparse
import copy
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

import docx
from docx.enum.section import WD_SECTION
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from PIL import Image

ROOT = Path(r"D:\Release\WickMind")
TPL = ROOT / "通知" / "附件2：各赛题报告模版.docx"
REPORT_DIR = ROOT / "提交材料" / "报告"
PANDOC = Path(r"D:/Programs/DevEnvironments/Anaconda/anaconda3/Scripts/pandoc.exe")

_ap = argparse.ArgumentParser(description="Markdown 报告 → 模板 docx")
_ap.add_argument("--md", type=Path, default=REPORT_DIR / "报告正文.md")
_ap.add_argument("--out", type=Path, default=REPORT_DIR / "WickMind-项目报告.docx")
_args = _ap.parse_args()
MD = _args.md.resolve()
OUT = _args.out.resolve()
MDDIR = MD.parent

BODY_FONT = "宋体"
HEAD_FONT = "黑体"
CODE_FONT = "Consolas"

d = docx.Document(str(TPL))
body = d.element.body
els = list(body.iterchildren())
# 保留揭榜挂帅赛那一组封面（19..37），删掉算法赛（0..18）、说明段（38）、专项赛（39..58）
keep = set(range(19, 38))
for i, el in enumerate(els):
    if el.tag == qn("w:sectPr"):
        continue
    if i not in keep:
        body.remove(el)

paras = d.paragraphs
# 勾选本赛题
for p in paras:
    if "多模态K12人工智能通识课教学助手对话智能体" in p.text:
        for sym in p._p.iter(qn("w:sym")):
            sym.set(qn("w:font"), "Wingdings 2")
            sym.set(qn("w:char"), "0052")
    if p.text.startswith("队伍名："):
        team_p = p
# 队伍名：本团队（匿名）
r0 = team_p.runs[0]
new_r = copy.deepcopy(r0._r)
for t in new_r.iter(qn("w:t")):
    t.text = "本团队"
b = new_r.find(qn("w:rPr")).find(qn("w:b"))
if b is not None:
    b.set(qn("w:val"), "0")
r0._r.addnext(new_r)
for br in list(team_p._p.iter(qn("w:br"))):
    br.getparent().remove(br)
final_sect = body.find(qn("w:sectPr"))
cover_sect = copy.deepcopy(final_sect)
team_p._p.get_or_add_pPr().append(cover_sect)
pm = final_sect.find(qn("w:pgMar"))
for k in ("w:left", "w:right"):
    pm.set(qn(k), str(int(Cm(2.5).twips)))
for k in ("w:top", "w:bottom"):
    pm.set(qn(k), str(int(Cm(2.54).twips)))
anchor = team_p._p  # 之后的正文依次插在它后面

# ---------- 样式 ----------
def set_font(run_or_style_font, name, size=None, bold=None, color=None):
    f = run_or_style_font
    f.name = name
    rpr = f.element.get_or_add_rPr() if hasattr(f, "element") else None
    if size:
        f.size = Pt(size)
    if bold is not None:
        f.bold = bold
    if color:
        f.color.rgb = RGBColor.from_string(color)


def east_asia(rpr_owner, name):
    rpr = rpr_owner.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.insert(0, rfonts)
    for k in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
        rfonts.set(qn(k), name)
    for k in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
        if rfonts.get(qn(k)) is not None:
            del rfonts.attrib[qn(k)]


def make_heading_style(name, size, level, before, after):
    try:
        st = d.styles[name]
    except KeyError:
        st = d.styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH)
    st.base_style = d.styles["Normal"]
    st.font.size = Pt(size)
    st.font.bold = True
    st.font.color.rgb = RGBColor(0x1F, 0x1F, 0x1F)
    east_asia(st.element, HEAD_FONT)
    pf = st.paragraph_format
    pf.space_before = Pt(before)
    pf.space_after = Pt(after)
    pf.keep_with_next = True
    pf.line_spacing = 1.3
    pf.first_line_indent = Cm(0)
    ppr = st.element.get_or_add_pPr()
    ol = OxmlElement("w:outlineLvl")
    ol.set(qn("w:val"), str(level))
    ppr.append(ol)
    return st


H0 = make_heading_style("Title", 20, 0, 0, 12)
H1 = make_heading_style("Heading 1", 16, 0, 14, 6)
H2 = make_heading_style("Heading 2", 13.5, 1, 10, 4)

try:
    BT = d.styles["Body Text"]
except KeyError:
    BT = d.styles.add_style("Body Text", WD_STYLE_TYPE.PARAGRAPH)
BT.base_style = d.styles["Normal"]
BT.font.size = Pt(12)
east_asia(BT.element, BODY_FONT)
BT.paragraph_format.line_spacing = 1.5
BT.paragraph_format.first_line_indent = Pt(24)
BT.paragraph_format.space_after = Pt(0)
BT.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY

try:
    CAP = d.styles["Caption"]
except KeyError:
    CAP = d.styles.add_style("Caption", WD_STYLE_TYPE.PARAGRAPH)
CAP.base_style = d.styles["Normal"]
CAP.font.size = Pt(10.5)
CAP.font.bold = False
CAP.font.color.rgb = RGBColor(0x33, 0x33, 0x33)
east_asia(CAP.element, HEAD_FONT)
CAP.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
CAP.paragraph_format.space_before = Pt(3)
CAP.paragraph_format.space_after = Pt(9)
CAP.paragraph_format.first_line_indent = Cm(0)

# 参考文献：10.5pt、首行不缩进、悬挂缩进约 1.5 字符、行距 1.3
try:
    REF = d.styles["Reference List"]
except KeyError:
    REF = d.styles.add_style("Reference List", WD_STYLE_TYPE.PARAGRAPH)
REF.base_style = d.styles["Normal"]
REF.font.size = Pt(10.5)
east_asia(REF.element, BODY_FONT)
REF.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT  # 西文长串（URL）两端对齐会拉出大空隙
REF.paragraph_format.line_spacing = 1.3
REF.paragraph_format.left_indent = Pt(10.5 * 1.5)
REF.paragraph_format.first_line_indent = Pt(-10.5 * 1.5)
REF.paragraph_format.space_before = Pt(0)
REF.paragraph_format.space_after = Pt(3)

# 正文区宽度（显示公式的居中 / 右对齐制表位用）
_pg_w = int(final_sect.find(qn("w:pgSz")).get(qn("w:w")))
TEXT_W_TWIPS = _pg_w - int(pm.get(qn("w:left"))) - int(pm.get(qn("w:right")))

# ---------- 插入工具 ----------
cursor = [anchor]


def new_para(style):
    p = OxmlElement("w:p")
    cursor[0].addnext(p)
    cursor[0] = p
    from docx.text.paragraph import Paragraph

    para = Paragraph(p, d._body)
    para.style = style
    return para


# ---------- 公式：LaTeX → OMML（pandoc 一次性批量转换） ----------
# 行内公式 $…$：不与 $$ 相连、不含换行、不以 \$ 转义
MATH_INLINE_RE = r"(?<![\\$])\$(?!\$)[^$\n]+?(?<![\\$])\$(?!\$)"
MATH_INLINE = re.compile(MATH_INLINE_RE)
CODE_SPAN = re.compile(r"`[^`]+`")
TAG = re.compile(r"\\tag\*?\s*\{([^{}]*)\}")
HRULE = re.compile(r"^\s*(-{3,}|\*{3,}|_{3,})\s*$")


def is_display_start(line):
    return line.strip().startswith("$$")


def read_display(lines, i):
    """从第 i 行（以 $$ 开头）读一个显示公式块，返回 (tex, tag 或 None, 下一行下标)。"""
    first = lines[i].strip()[2:]
    buf = []
    if first.rstrip().endswith("$$"):  # 单行 $$…$$
        buf.append(first.rstrip()[:-2])
        j = i + 1
    else:
        buf.append(first)
        j = i + 1
        while j < len(lines):
            s = lines[j].rstrip()
            j += 1
            if s.endswith("$$"):
                buf.append(s[:-2])
                break
            buf.append(s)
    src = " ".join(x.strip() for x in buf if x.strip())
    m = TAG.search(src)
    tag = m.group(1).strip() if m else None
    tex = TAG.sub("", src).strip()
    return tex, tag, j


def collect_math(lines):
    """第一遍：按出现顺序收集全部公式源码（显示 ("D", tex) / 行内 ("I", tex)），去重。"""
    keys = {}
    i = 0
    while i < len(lines):
        if is_display_start(lines[i]):
            tex, _, i = read_display(lines, i)
            keys.setdefault(("D", tex), None)
            continue
        for m in MATH_INLINE.finditer(CODE_SPAN.sub("", lines[i])):
            keys.setdefault(("I", m.group(0)[1:-1].strip()), None)
        i += 1
    return list(keys)


# pandoc 用 m:scr / m:sty 表示 \mathcal \mathbb \mathbf 等字母样式，Word 认、LibreOffice 不认。
# 统一改写成 Unicode 数学字母（两边都按字形显示），样式改为 sty=p。
_MATH_ALPHA = {  # (样式) -> (大写 A 起点, 小写 a 起点, 数字 0 起点 或 None, 例外表)
    "script": (0x1D49C, 0x1D4B6, None, {"B": 0x212C, "E": 0x2130, "F": 0x2131, "H": 0x210B, "I": 0x2110,
                                         "L": 0x2112, "M": 0x2133, "R": 0x211B, "e": 0x212F, "g": 0x210A, "o": 0x2134}),
    "double-struck": (0x1D538, 0x1D552, 0x1D7D8, {"C": 0x2102, "H": 0x210D, "N": 0x2115, "P": 0x2119,
                                                  "Q": 0x211A, "R": 0x211D, "Z": 0x2124}),
    "fraktur": (0x1D504, 0x1D51E, None, {"C": 0x212D, "H": 0x210C, "I": 0x2111, "R": 0x211C, "Z": 0x2128}),
    "sans-serif": (0x1D5A0, 0x1D5BA, 0x1D7E2, {}),
    "monospace": (0x1D670, 0x1D68A, 0x1D7F6, {}),
    "bold": (0x1D400, 0x1D41A, 0x1D7CE, {}),
    "bold-italic": (0x1D468, 0x1D482, 0x1D7CE, {}),
}
_SPACES = set("             　")
_ALNUM = re.compile(r"[A-Za-z0-9]+")
_REL_OPS = set("=≠<>≤≥≈≡∼≃≅∈∉∋⊂⊃⊆⊇→←↔⇒⇐⇔↦:×⋅·∧∨∪∩")


def _map_alpha(text, style):
    up, low, dig, exc = _MATH_ALPHA[style]
    out = []
    for ch in text:
        if ch in exc:
            out.append(chr(exc[ch]))
        elif "A" <= ch <= "Z":
            out.append(chr(up + ord(ch) - 65))
        elif "a" <= ch <= "z":
            out.append(chr(low + ord(ch) - 97))
        elif dig and "0" <= ch <= "9":
            out.append(chr(dig + ord(ch) - 48))
        else:
            out.append(ch)
    return "".join(out)


def _mr_props(mr):
    rpr = mr.find(qn("m:rPr"))
    if rpr is None:
        return rpr, None, None, False
    sty = rpr.find(qn("m:sty"))
    scr = rpr.find(qn("m:scr"))
    return (rpr, sty.get(qn("m:val")) if sty is not None else None,
            scr.get(qn("m:val")) if scr is not None else None, rpr.find(qn("m:nor")) is not None)


def _set_run(mr, sty="p", nor=False, font=None):
    """把 m:r 的样式重写为 sty（p=直立），nor=True 时按普通文字排（LibreOffice 会原样直立显示）。"""
    rpr = mr.find(qn("m:rPr"))
    if rpr is not None:
        mr.remove(rpr)
    rpr = OxmlElement("m:rPr")
    if nor:
        rpr.append(OxmlElement("m:nor"))
    s = OxmlElement("m:sty")
    s.set(qn("m:val"), sty)
    rpr.append(s)
    mr.insert(0, rpr)
    if font:  # 普通文字在 Word 里用 w:rPr 的字体；西文用 Cambria Math，与公式其余部分一致
        wrpr = mr.find(qn("w:rPr"))
        if wrpr is None:
            wrpr = OxmlElement("w:rPr")
            rpr.addnext(wrpr)
        rf = OxmlElement("w:rFonts")
        rf.set(qn("w:ascii"), font)
        rf.set(qn("w:hAnsi"), font)
        wrpr.insert(0, rf)


def _mt(mr):
    return mr.find(qn("m:t"))


def normalize_omath(om):
    """让 pandoc 产出的 OMML 在 Word 与 LibreOffice 里显示一致（语义不变）：
    1. \\mathcal \\mathbb \\mathbf \\mathfrak \\mathsf \\texttt → Unicode 数学字母，按“普通文字”run 排
       （LibreOffice 把数学模式里的增补平面字母画成空白，普通文字则会回退字体正常显示）；
    2. \\mathrm{Top}、\\mathrm{p1} 这类被 pandoc 拆成单字母的直立串合并为一个“普通文字”run（LibreOffice 否则按斜体逐字排）；
    3. \\; \\quad 等空白 run 改为普通文字（LibreOffice 否则整段丢掉）；
    4. \\varnothing 在 pandoc 里是 U+2300（直径符号），改成 U+2205 空集。
    普通文字 run 的西文字体指定为 Cambria Math，Word 里与公式其余部分同一字体。"""
    for mr in list(om.iter(qn("m:r"))):
        t = _mt(mr)
        if t is None or t.text is None:
            continue
        if "⌀" in t.text:
            t.text = t.text.replace("⌀", "∅")
        rpr, sty, scr, nor = _mr_props(mr)
        style = scr if scr in _MATH_ALPHA else None
        if style is None and sty in ("b", "bi") and scr is None:
            style = "bold" if sty == "b" else "bold-italic"
        if style is not None and _ALNUM.search(t.text):
            t.text = _map_alpha(t.text, style)
            _set_run(mr, "p", nor=True, font="Cambria Math")
            continue
        if t.text and all(ch in _SPACES for ch in t.text):
            _set_run(mr, "p", nor=True)
            t.set(qn("xml:space"), "preserve")
    # 合并相邻的直立字母数字 run（\mathrm{Top} → T/o/p 三个 run）
    for parent in {mr.getparent() for mr in om.iter(qn("m:r"))}:
        kids = list(parent)
        k = 0
        while k < len(kids):
            mr = kids[k]
            if mr.tag != qn("m:r"):
                k += 1
                continue
            _, sty, scr, nor = _mr_props(mr)
            t = _mt(mr)
            if sty != "p" or scr or t is None or not t.text or not _ALNUM.fullmatch(t.text):
                k += 1
                continue
            j = k + 1
            while j < len(kids) and kids[j].tag == qn("m:r"):
                _, s2, c2, n2 = _mr_props(kids[j])
                t2 = _mt(kids[j])
                if s2 != "p" or c2 or n2 != nor or t2 is None or not t2.text or not _ALNUM.fullmatch(t2.text):
                    break
                t.text += t2.text
                parent.remove(kids[j])
                j += 1
            if re.search(r"[A-Za-z]", t.text):
                _set_run(mr, "p", nor=True, font="Cambria Math")
            kids = list(parent)
            k += 1
    # aligned / cases 等矩阵单元格以关系符开头或结尾（a&=b、a=&b）时，LibreOffice 会报缺操作数（显示 ¿）；
    # 在该侧补一个零宽空格当操作数，Word 里不可见、对齐不变
    for cell in om.iter(qn("m:e")):
        if cell.getparent().tag != qn("m:mr"):
            continue
        if not len(cell):
            continue
        for node, at_start in ((cell[0], True), (cell[-1], False)):
            if node.tag != qn("m:r"):
                continue
            t = _mt(node)
            if t is None or not t.text:
                continue
            ch = t.text[0] if at_start else t.text[-1]
            if ch in _REL_OPS:
                z = OxmlElement("m:r")
                zt = OxmlElement("m:t")
                zt.text = "​"
                z.append(zt)
                _set_run(z, "p", nor=True)  # 须是普通文字 run，数学 run 里的零宽空格会被 LibreOffice 吞掉
                (node.addprevious(z) if at_start else node.addnext(z))
    # 已经是普通文字的西文 run（pandoc 对 \operatorname \min 等给 nor）也补 Cambria Math 字体
    for mr in om.iter(qn("m:r")):
        _, sty, scr, nor = _mr_props(mr)
        t = _mt(mr)
        if nor and t is not None and t.text and re.fullmatch(r"[A-Za-z0-9]+", t.text) and mr.find(qn("w:rPr")) is None:
            _set_run(mr, "p", nor=True, font="Cambria Math")


def convert_math(keys):
    """把全部公式拼成一个 markdown，一次调用 pandoc 转 docx，按占位段落取回各自的 m:oMath。"""
    if not keys:
        return {}
    pandoc = PANDOC if PANDOC.exists() else shutil.which("pandoc")
    if not pandoc:
        raise SystemExit("找不到 pandoc，无法转换公式")
    chunks = []
    for n, (kind, tex) in enumerate(keys):
        chunks.append(f"WMFORMULA{n}END")
        chunks.append(f"$${tex}$$" if kind == "D" else f"${tex}$")
    with tempfile.TemporaryDirectory() as td:
        src = Path(td) / "math.md"
        dst = Path(td) / "math.docx"
        src.write_text("\n\n".join(chunks) + "\n", encoding="utf-8")
        proc = subprocess.run([str(pandoc), "-f", "markdown", "-t", "docx", "-o", str(dst), str(src)],
                              capture_output=True, text=True, encoding="utf-8", errors="replace")
        if proc.returncode != 0:
            raise SystemExit("pandoc 转换公式失败：\n" + proc.stderr)
        if proc.stderr.strip():
            print("[pandoc]", proc.stderr.strip())
        with zipfile.ZipFile(dst) as z:
            root = parse_xml(z.read("word/document.xml"))
    out, cur = {}, None
    for p in root.iter(qn("w:p")):
        txt = "".join(t.text or "" for t in p.iter(qn("w:t"))).strip()
        m = re.fullmatch(r"WMFORMULA(\d+)END", txt)
        if m:
            cur = int(m.group(1))
            continue
        if cur is None:
            continue
        om = p.find(".//" + qn("m:oMath"))  # 显示公式在 m:oMathPara 里，取里面的 m:oMath
        if om is not None:
            normalize_omath(om)
            out[keys[cur]] = om
        cur = None
    for k in keys:
        if k not in out:
            print(f"[警告] pandoc 未能把公式转成 OMML，将按原文输出：{k[1]}")
    return out


_md_lines = MD.read_text(encoding="utf-8").split("\n")
MATH = convert_math(collect_math(_md_lines))


def omml(kind, tex, size=None):
    """取一份公式的 m:oMath 深拷贝；size 给定时写进每个 m:r 的字号。转换失败返回 None。"""
    src = MATH.get((kind, tex))
    if src is None:
        return None
    om = copy.deepcopy(src)
    if size:
        for mr in om.iter(qn("m:r")):
            rpr = mr.find(qn("w:rPr"))
            if rpr is None:
                rpr = OxmlElement("w:rPr")
                mrpr = mr.find(qn("m:rPr"))
                (mrpr.addnext(rpr) if mrpr is not None else mr.insert(0, rpr))
            for t in ("w:sz", "w:szCs"):
                e = OxmlElement(t)
                e.set(qn("w:val"), str(int(round(size * 2))))
                rpr.append(e)
    return om


def add_display_math(tex, tag):
    """独立公式段：居中制表位放公式，右对齐制表位放（n）；无编号则直接居中。"""
    p = new_para(BT)
    pf = p.paragraph_format
    pf.first_line_indent = Cm(0)
    pf.space_before = Pt(6)
    pf.space_after = Pt(6)
    pf.line_spacing = 1.0
    om = omml("D", tex)
    if tag is not None:
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        pf.tab_stops.add_tab_stop(Pt(TEXT_W_TWIPS / 40), WD_TAB_ALIGNMENT.CENTER)
        pf.tab_stops.add_tab_stop(Pt(TEXT_W_TWIPS / 20), WD_TAB_ALIGNMENT.RIGHT)
        p.add_run("\t")
    else:
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    if om is not None:
        p._p.append(om)
    else:
        p.add_run(tex)
    if tag is not None:
        p.add_run(f"\t（{tag}）")


INLINE = re.compile(r"(\*\*[^*]+\*\*|`[^`]+`|" + MATH_INLINE_RE + ")")


def add_inline(para, text, size=None, bold=False):
    for part in INLINE.split(text):
        if not part:
            continue
        if part.startswith("$"):
            tex = part[1:-1].strip()
            lone = {"*": "*", "+": "+", "-": "−", "?": "?", "\\ast": "*", "\\star": "⋆"}.get(tex)
            if lone:  # 单独一个运算符（“上标 $*$、$+$”）：LibreOffice 会把它当缺操作数的公式报错，直接排成文字
                r = para.add_run(lone)
                if bold:
                    r.bold = True
                if size:
                    r.font.size = Pt(size)
                continue
            om = omml("I", tex, size)
            if om is not None:
                para._p.append(om)
                continue
            r = para.add_run(tex)  # 转换失败：按原文输出
        elif part.startswith("**"):
            inner = part[2:-2]
            if MATH_INLINE.search(inner):  # 粗体里夹公式：公式照常转，文字加粗
                add_inline(para, inner, size=size, bold=True)
                continue
            r = para.add_run(inner)
            r.bold = True
        elif part.startswith("`"):
            r = para.add_run(part[1:-1])
            r.font.name = CODE_FONT
            east_asia(r._r, CODE_FONT)
            rpr = r._r.get_or_add_rPr()
            rpr.find(qn("w:rFonts")).set(qn("w:eastAsia"), BODY_FONT)
            r.font.size = Pt((size or 12) - 1)
        else:
            r = para.add_run(part)
            if bold:
                r.bold = True
        if size:
            r.font.size = Pt(size)


def set_cell_bg(cell, hexcolor):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hexcolor)
    tcPr.append(shd)


def set_borders(table):
    tblPr = table._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        e = OxmlElement(f"w:{edge}")
        e.set(qn("w:val"), "single")
        e.set(qn("w:sz"), "6")
        e.set(qn("w:space"), "0")
        e.set(qn("w:color"), "8C8C8C")
        borders.append(e)
    tblPr.append(borders)


TABLE_WIDTHS = {
    6: [2.0, 3.6, 3.2, 1.3, 2.4, 3.5],
    3: None,
}


def add_table(rows):
    header, data = rows[0], rows[1:]
    ncol = len(header)
    t = d.add_table(rows=len(rows), cols=ncol)
    cursor[0].addnext(t._tbl)
    cursor[0] = t._tbl
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    set_borders(t)
    total = 16.0
    if ncol == 6:
        widths = TABLE_WIDTHS[6]
    elif ncol == 3:
        widths = [4.2, 6.6, 5.2] if header[0] == "任务" else [2.8, 10.0, 3.2]
    else:
        widths = [total / ncol] * ncol
    for ri, row in enumerate(rows):
        for ci, text in enumerate(row):
            cell = t.cell(ri, ci)
            cell.width = Cm(widths[ci])
            p = cell.paragraphs[0]
            p.style = d.styles["Normal"]
            p.paragraph_format.first_line_indent = Cm(0)
            p.paragraph_format.line_spacing = 1.15
            p.paragraph_format.space_before = Pt(2)
            p.paragraph_format.space_after = Pt(2)
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT
            if ri == 0:
                # 不设 keep_with_next：避免表头行被强行与首个数据行锁在一起，
                # 逼得排版引擎在页尾空间不够时把整张表推到下一页、留下大片空白。
                # 表头跨页重复靠下面的 w:tblHeader，与这里无关。
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                set_cell_bg(cell, "EDE8E1")
            add_inline(p, text, size=10 if ncol == 6 else 10.5, bold=(ri == 0))
            for r in p.runs:
                if r.font.name != CODE_FONT:
                    east_asia(r._r, HEAD_FONT if ri == 0 else BODY_FONT)
    for row in t.rows:
        cs = OxmlElement("w:cantSplit"); cs.set(qn("w:val"), "true"); row._tr.get_or_add_trPr().append(cs)
    # 表头行重复
    trPr = t.rows[0]._tr.get_or_add_trPr()
    th = OxmlElement("w:tblHeader")
    th.set(qn("w:val"), "true")
    trPr.append(th)
    # 表后空一点
    sp = new_para(BT)
    sp.paragraph_format.space_after = Pt(0)
    sp.paragraph_format.line_spacing = 0.8


MAX_IMG_H = 17.0  # cm；21 cm 封顶时合图几乎顶满一页、前一页塞不下就整页留白；压到 13 cm 能消掉留白但截图里的界面文字已看不清；17 cm 取可读性与留白的折中（定案，不再下调）


def resolve_image(rel):
    """图片按 md 所在目录解析；找不到再按 提交材料/报告/ 解析（便于把 md 复制到别处测试）。"""
    for base in (MDDIR, REPORT_DIR):
        cand = (base / rel).resolve()
        if cand.exists():
            return cand
    return (MDDIR / rel).resolve()


def split_row(line):
    """表格行按 | 切分，但不切 $…$ 公式与 `代码` 里的 |，反斜杠转义的 | 还原为 |。"""
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|") and not s.endswith("\\|"):
        s = s[:-1]
    cells, buf, mode, k = [], [], None, 0
    while k < len(s):
        ch = s[k]
        if ch == "\\" and k + 1 < len(s) and s[k + 1] == "|" and mode is None:
            buf.append("|"); k += 2; continue
        if mode is None and ch in "$`":
            mode = ch
        elif mode == ch:
            mode = None
        if ch == "|" and mode is None:
            cells.append("".join(buf).strip()); buf = []
        else:
            buf.append(ch)
        k += 1
    cells.append("".join(buf).strip())
    return cells


def add_image(path, caption):
    p = new_para(d.styles["Normal"])
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(6)
    p.paragraph_format.first_line_indent = Cm(0)
    p.paragraph_format.line_spacing = 1.0
    p.paragraph_format.keep_with_next = True  # 图与图题不分页
    width = 15.5
    with Image.open(path) as im:  # 按真实长宽比算：15.5 cm 宽时若高于 21 cm，等比缩到高 21 cm
        pw, ph = im.size
    if pw and width * ph / pw > MAX_IMG_H:
        width = MAX_IMG_H * pw / ph
    p.add_run().add_picture(str(path), width=Cm(width))
    c = new_para(CAP)
    add_inline(c, caption)


# ---------- 解析 markdown（第二遍） ----------
lines = _md_lines
i = 0
fig_n = 0
tables = 0
formulas = 0
in_refs = False  # 进入含“参考文献”的标题后，[n] 行用参考文献样式，直到下一个其它标题
while i < len(lines):
    line = lines[i].rstrip()
    if not line:
        i += 1
        continue
    if is_display_start(line):
        tex, tag, i = read_display(lines, i)
        add_display_math(tex, tag)
        formulas += 1
        continue
    if HRULE.match(line):  # 分隔线不输出
        i += 1
        continue
    if re.match(r"^#{1,3} ", line):
        in_refs = "参考文献" in line
    if line.startswith("# "):
        p = new_para(H0)
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        add_inline(p, line[2:])
    elif line.startswith("## "):
        p = new_para(H1)
        add_inline(p, line[3:])
    elif line.startswith("### "):
        p = new_para(H2)
        add_inline(p, line[4:])
    elif line.startswith("!["):
        m = re.match(r"!\[(.*?)\]\((.*?)\)", line)
        fig_n += 1
        add_image(resolve_image(m.group(2)), m.group(1))
    elif re.match(r"^表 ?\d+  ", line):
        c = new_para(CAP)
        c.paragraph_format.space_before = Pt(8)
        c.paragraph_format.space_after = Pt(4)
        c.paragraph_format.keep_with_next = True
        add_inline(c, line)
    elif line.startswith("|"):
        rows = []
        while i < len(lines) and lines[i].startswith("|"):
            cells = split_row(lines[i])
            if not all(re.fullmatch(r":?-+:?", c) for c in cells):
                rows.append(cells)
            i += 1
        add_table(rows)
        tables += 1
        continue
    elif in_refs and re.match(r"^\[\d+\]", line):
        p = new_para(REF)
        add_inline(p, line)
    elif re.match(r"^(\d+\.|-) ", line):
        m = re.match(r"^(\d+\.|-) (.*)", line)
        p = new_para(BT)
        p.paragraph_format.first_line_indent = Pt(-18)
        p.paragraph_format.left_indent = Pt(42)
        mark = m.group(1)
        p.add_run(("•" if mark == "-" else mark) + " ")
        add_inline(p, m.group(2))
    else:
        p = new_para(BT)
        add_inline(p, line)
    i += 1

# ---------- 页码：封面不显示 ----------
sec = d.sections[-1]
sec.start_type = WD_SECTION.NEW_PAGE
sec.footer.is_linked_to_previous = False
pg = OxmlElement("w:pgNumType"); pg.set(qn("w:start"), "1"); sec._sectPr.append(pg)
d.sections[0].different_first_page_header_footer = False
fp = sec.footer.paragraphs[0]
fp.alignment = WD_ALIGN_PARAGRAPH.CENTER


def fld(par, instr):
    r = par.add_run()
    b = OxmlElement("w:fldChar"); b.set(qn("w:fldCharType"), "begin"); r._r.append(b)
    r2 = par.add_run()
    it = OxmlElement("w:instrText"); it.set(qn("xml:space"), "preserve"); it.text = instr; r2._r.append(it)
    r3 = par.add_run()
    e = OxmlElement("w:fldChar"); e.set(qn("w:fldCharType"), "end"); r3._r.append(e)
    for rr in (r, r2, r3):
        rr.font.size = Pt(10.5)


fld(fp, "PAGE")


# ---------- 元数据清空 ----------
cp = d.core_properties
cp.author = ""
cp.last_modified_by = ""
cp.title = "WickMind 项目报告"
cp.subject = ""
cp.keywords = ""
cp.comments = ""
cp.category = ""
cp.revision = 1

for dp in d.element.body.iter(qn("wp:docPr")):
    for k in ("descr", "title"):
        if dp.get(k) is not None:
            del dp.attrib[k]
    dp.set("name", "图片 " + dp.get("id"))
tmp = OUT.with_suffix(".tmp.docx")
d.save(str(tmp))

# 清 app.xml 的 Company/Manager/Application 与 custom.xml（WPS 模板记录里带模板作者的 userId）
with zipfile.ZipFile(tmp) as zin, zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as zout:
    for item in zin.infolist():
        data = zin.read(item.filename)
        if item.filename == "docProps/app.xml":
            s = data.decode("utf-8")
            s = re.sub(r"<(Company|Manager|Application|HyperlinkBase)>.*?</\1>", "", s)
            data = s.encode("utf-8")
        elif item.filename == "word/document.xml":
            s = data.decode("utf-8")
            s = re.sub(r' (descr|o:title)="[^"]*"', "", s)
            data = s.encode("utf-8")
        elif item.filename == "docProps/custom.xml":
            s = data.decode("utf-8")
            s = re.sub(r"<property .*?</property>", "", s, flags=re.S)
            data = s.encode("utf-8")
        elif item.filename == "docProps/core.xml":
            s = data.decode("utf-8")
            s = re.sub(r"<cp:lastModifiedBy>.*?</cp:lastModifiedBy>", "<cp:lastModifiedBy></cp:lastModifiedBy>", s)
            s = re.sub(r"<dc:creator>.*?</dc:creator>", "<dc:creator></dc:creator>", s)
            data = s.encode("utf-8")
        elif item.filename == "word/fontTable.xml":
            # 模板内嵌的 Wingdings 2 子集字体只含原模板用到的“空方框”字形，不含我们写入的“打勾方框”
            # （w:char 0052），LibreOffice/Word 会优先用内嵌子集，导致勾选框在导出的 PDF 里显示为空白。
            # 去掉这个字体的 w:embedRegular 引用，让它回退到系统已安装的完整 Wingdings 2 字体。
            s = data.decode("utf-8")
            s = re.sub(r'(<w:font w:name="Wingdings 2">.*?)<w:embedRegular[^>]*/>(</w:font>)', r"\1\2", s, flags=re.S)
            data = s.encode("utf-8")
        zout.writestr(item, data)
tmp.unlink()
print("figures", fig_n, "tables", tables, "formulas", formulas, "->", OUT)
