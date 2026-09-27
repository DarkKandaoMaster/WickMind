"""WickMind 报告 docx 后处理：引文上标 + 编号公式改为"右对齐数学段 + 空格居中"排版。

用法：
    python postfix_docx.py <in.docx> [--out out.docx] [--measure] [--pad 3=10 ...] [--shrink 3=20 ...]

只改 word/document.xml，其余 zip 成员按原压缩方式原样复制。

做三件事：
1. 正文引文 [1] / [1,2] 改上标（拆 run，加 <w:vertAlign w:val="superscript"/>），
   引文前紧挨的一个 ASCII 空格删掉；参考文献条目（段落以 "[n] " 开头）不动。
2. 编号公式（两种形态：制表位式 "<tab> 公式 <tab>(n)"；或 居中公式段 + 下一段只有 "(n)"）
   改成参考样本的写法：
       <w:p><m:oMathPara><m:oMathParaPr><m:jc m:val="right"/></m:oMathParaPr>
         <m:oMath> 公式 <m:r>…<m:t xml:space="preserve">{N 个空格}(n)   </m:t></m:r></m:oMath>
       </m:oMathPara></w:p>
   N 使公式视觉居中。默认按 OMML 结构粗估公式宽度；--measure（推荐）用本机 Word（COM）
   以 N=1 试排导出 PDF，按编号所在行的墨迹量出公式左右边界与空格宽，精确求 N；
   N=1 仍整行放不下的公式（折行或编号出界）逐级把公式本体字号降到 11 / 10.5 / 10 / 9.5 / 9 pt。
   --pad n=N、--shrink n=半磅 可强制指定。
   多行公式（前一行为独立居中公式段、编号只跟在最后一行）只改最后一行，前一行保持居中不动。
3. 所有 <m:t> 里的 Unicode 空格（U+2000–U+200A、U+202F、U+205F、U+3000、U+00A0）规范化：
   U+2009 删除；含 U+2001 的连续空白 → 2 个空格；其余连续空白 → 1 个空格。
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

from lxml import etree

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
M = "http://schemas.openxmlformats.org/officeDocument/2006/math"
XML_NS = "http://www.w3.org/XML/1998/namespace"


def w(tag):
    return f"{{{W}}}{tag}"


def m(tag):
    return f"{{{M}}}{tag}"


# ---------------------------------------------------------------- 版面常量
TEXT_WIDTH_PT = 8306 / 20          # 正文行宽 415.3 pt
MATH_PT = 12.0                      # 公式字号 sz=24
SPACE_EM = 0.2197                   # Cambria Math 空格宽（em），--measure 时实测覆盖
TAIL_SPACES = 3                     # 编号后固定 3 个空格
SAFETY_PT = 6.0                     # 放不下时留的余量

CITE_RE = re.compile(r"( ?)(\[\d+(?:[,，]\s?\d+)*\])")
REF_ENTRY_RE = re.compile(r"^\s*\[\d+\]\s")
NUM_ONLY_RE = re.compile(r"^\s*[（(]\s*(\d+)\s*[)）]\s*$")
USPACE_RUN_RE = re.compile(r"[ \u2000-\u200a\u202f\u205f\u3000\u00a0]+")
USPACE_CHARS = re.compile(r"[\u2000-\u200a\u202f\u205f\u3000\u00a0]")


def para_text(p):
    return "".join(t.text or "" for t in p.iter(w("t")))


# ================================================================ 1. 引文上标
def superscript_citations(body):
    count = 0
    for p in body.iter(w("p")):
        if REF_ENTRY_RE.match(para_text(p)):
            continue
        for r in list(p.iter(w("r"))):
            kids = [k for k in r if k.tag != w("rPr")]
            if len(kids) != 1 or kids[0].tag != w("t"):
                if any(k.tag == w("t") and CITE_RE.search(k.text or "") for k in kids):
                    print(f"  ! 跳过复杂 run：{para_text(r)[:40]}", file=sys.stderr)
                continue
            text = kids[0].text or ""
            if not CITE_RE.search(text):
                continue
            pieces = []  # (text, is_cite)
            pos = 0
            for mt in CITE_RE.finditer(text):
                pieces.append((text[pos:mt.start()], False))  # 前面的空格 group(1) 丢弃
                pieces.append((mt.group(2), True))
                pos = mt.end()
            pieces.append((text[pos:], False))
            parent = r.getparent()
            idx = parent.index(r)
            new_runs = []
            for s, is_cite in pieces:
                if not s:
                    continue
                nr = copy.deepcopy(r)
                for k in list(nr):
                    if k.tag != w("rPr"):
                        nr.remove(k)
                t = etree.SubElement(nr, w("t"))
                t.text = s
                if s != s.strip():
                    t.set(f"{{{XML_NS}}}space", "preserve")
                if is_cite:
                    rpr = nr.find(w("rPr"))
                    if rpr is None:
                        rpr = etree.Element(w("rPr"))
                        nr.insert(0, rpr)
                    for old in rpr.findall(w("vertAlign")):
                        rpr.remove(old)
                    va = etree.SubElement(rpr, w("vertAlign"))
                    va.set(w("val"), "superscript")
                    _order_rpr(rpr)
                    count += 1
                new_runs.append(nr)
            parent.remove(r)
            for i, nr in enumerate(new_runs):
                parent.insert(idx + i, nr)
    return count


# rPr 子元素的 schema 顺序（只列常见的，vertAlign 须在 sz/szCs/highlight/u 等之后、lang 之前）
_RPR_ORDER = ["rStyle", "rFonts", "b", "bCs", "i", "iCs", "caps", "smallCaps", "strike",
              "dstrike", "outline", "shadow", "emboss", "imprint", "noProof", "snapToGrid",
              "vanish", "webHidden", "color", "spacing", "w", "kern", "position", "sz", "szCs",
              "highlight", "u", "effect", "bdr", "shd", "fitText", "vertAlign", "rtl", "cs",
              "em", "lang", "eastAsianLayout", "specVanish", "oMath"]


def _order_rpr(rpr):
    def key(e):
        name = etree.QName(e).localname
        return _RPR_ORDER.index(name) if name in _RPR_ORDER else len(_RPR_ORDER)
    kids = sorted(list(rpr), key=key)
    for k in kids:
        rpr.remove(k)
    for k in kids:
        rpr.append(k)


# ================================================================ 3. Unicode 空格
def normalize_math_spaces(root):
    replaced = 0
    for t in list(root.iter(m("t"))):
        s = t.text or ""
        if not USPACE_CHARS.search(s):
            continue
        replaced += len(USPACE_CHARS.findall(s))
        s = s.replace("\u2009", "")

        def sub(mt):
            seg = mt.group(0)
            return "  " if "\u2001" in seg else " "
        s2 = USPACE_RUN_RE.sub(lambda mt: sub(mt) if USPACE_CHARS.search(mt.group(0)) else mt.group(0), s)
        if s2 == "":
            r = t.getparent()
            if r is not None and r.tag == m("r") and len([k for k in r if k.tag == m("t")]) == 1:
                r.getparent().remove(r)
                continue
        t.text = s2
    for t in root.iter(m("t")):  # 含空格的 m:t 一律 preserve（原文件里也有漏标的）
        if t.text and " " in t.text:
            t.set(f"{{{XML_NS}}}space", "preserve")
    return replaced


# ================================================================ 2. 公式
def find_equations(body):
    """返回 [(eq_no, para, omath, form, number_para_or_None)]"""
    out = []
    paras = list(body.iter(w("p")))
    for i, p in enumerate(paras):
        oms = [k for k in p if k.tag == m("oMath")]
        if len(oms) != 1:
            continue
        # 形态 A：最后一个 run = <w:tab/><w:t>(n)</w:t>
        runs = [k for k in p if k.tag == w("r")]
        if runs and runs[-1].find(w("tab")) is not None:
            mt = NUM_ONLY_RE.match("".join(t.text or "" for t in runs[-1].iter(w("t"))))
            if mt:
                out.append((int(mt.group(1)), p, oms[0], "A", None))
                continue
        # 形态 B：本段只有公式，下一段只有 (n)
        if i + 1 < len(paras) and not para_text(p).strip():
            nxt = paras[i + 1]
            mt = NUM_ONLY_RE.match(para_text(nxt))
            if mt and nxt.find(f".//{m('oMath')}") is None and nxt.getparent() is p.getparent():
                out.append((int(mt.group(1)), p, oms[0], "B", nxt))
    return out


def pad_run(n_spaces, eq_no):
    r = etree.Element(m("r"))
    rpr = etree.SubElement(r, m("rPr"))
    etree.SubElement(rpr, m("sty")).set(m("val"), "p")
    wr = etree.SubElement(r, w("rPr"))
    f = etree.SubElement(wr, w("rFonts"))
    f.set(w("ascii"), "Cambria Math")
    f.set(w("hAnsi"), "Cambria Math")
    etree.SubElement(wr, w("sz")).set(w("val"), "24")
    etree.SubElement(wr, w("szCs")).set(w("val"), "24")
    t = etree.SubElement(r, m("t"))
    t.set(f"{{{XML_NS}}}space", "preserve")
    t.text = " " * n_spaces + f"({eq_no})" + " " * TAIL_SPACES
    return r


def restructure(eq, n_spaces):
    eq_no, p, om, form, num_p = eq
    ppr = p.find(w("pPr"))
    if ppr is not None:
        for tag in ("tabs", "jc", "keepNext"):
            for e in ppr.findall(w(tag)):
                ppr.remove(e)
    for r in [k for k in p if k.tag == w("r")]:
        p.remove(r)
    idx = p.index(om)
    p.remove(om)
    para = etree.Element(m("oMathPara"))
    pr = etree.SubElement(para, m("oMathParaPr"))
    etree.SubElement(pr, m("jc")).set(m("val"), "right")
    para.append(om)
    p.insert(idx, para)
    om.append(pad_run(n_spaces, eq_no))
    if num_p is not None:
        num_p.getparent().remove(num_p)


# ---------------------------------------------------------------- 宽度估算（em）
_REL = set("=<>≤≥≠≈≡∈∉⊂⊆⊇⊃←→↦⇒⇔↔:")
_BIN = set("+−-×·⋅∪∩∖")
_PUNCT = set(",;")


def _char_em(ch, normal):
    o = ord(ch)
    if 0x4E00 <= o <= 0x9FFF or 0x3000 <= o <= 0x303F or 0xFF00 <= o <= 0xFFEF:
        return 1.0
    if ch in _REL:
        return 0.55 + 0.56
    if ch in _BIN:
        return 0.55 + 0.44
    if ch in _PUNCT:
        return 0.28 + 0.17
    if ch in "()[]{}|":
        return 0.36
    if ch == " ":
        return SPACE_EM
    if o > 0x1D400 or ch in "ℛℒℋℐ":
        return 0.85
    if ch.isdigit() or ch == ".":
        return 0.5
    if ch in "mwMW":
        return 0.8
    if ch in "ilj":
        return 0.3
    return 0.55 if normal else 0.52


def est_width(e, scale=1.0):
    tag = etree.QName(e).localname
    if tag == "r":
        normal = e.find(f"{m('rPr')}/{m('nor')}") is not None
        s = "".join(t.text or "" for t in e.findall(m("t")))
        return scale * sum(_char_em(c, normal) for c in s)
    if tag in ("sSub", "sSup"):
        base = est_width(e.find(m("e")), scale)
        scr = e.find(m("sub")) if tag == "sSub" else e.find(m("sup"))
        return base + est_width(scr, scale * 0.7) + 0.05 * scale
    if tag == "sSubSup":
        return est_width(e.find(m("e")), scale) + max(
            est_width(e.find(m("sub")), scale * 0.7), est_width(e.find(m("sup")), scale * 0.7))
    if tag == "f":
        return max(est_width(e.find(m("num")), scale), est_width(e.find(m("den")), scale)) + 0.2 * scale
    if tag == "d":
        es = e.findall(m("e"))
        return sum(est_width(x, scale) for x in es) + 0.5 * scale * max(1, len(es) - 1) + 0.8 * scale
    if tag == "m":
        cols = {}
        for mr in e.findall(m("mr")):
            for j, cell in enumerate(mr.findall(m("e"))):
                cols[j] = max(cols.get(j, 0), est_width(cell, scale))
        return sum(cols.values()) + 1.0 * scale * max(0, len(cols) - 1)
    if tag == "nary":
        return 1.2 * scale + est_width(e.find(m("e")), scale) + max(
            est_width(e.find(m("sub")), scale * 0.7) if e.find(m("sub")) is not None else 0,
            est_width(e.find(m("sup")), scale * 0.7) if e.find(m("sup")) is not None else 0)
    if tag.endswith("Pr") or tag in ("t",):
        return 0.0
    return sum(est_width(k, scale) for k in e)


def tail_em(eq_no):
    return 0.33 * 2 + 0.5 * len(str(eq_no)) + TAIL_SPACES * SPACE_EM


def solve_n(formula_pt, eq_no, space_pt=None, tail_pt=None):
    """公式宽 formula_pt → 使其居中所需的空格数（放不下时取可行的最小值 ≥1）。"""
    sp = space_pt if space_pt is not None else SPACE_EM * MATH_PT
    tl = tail_pt if tail_pt is not None else tail_em(eq_no) * MATH_PT
    ideal = ((TEXT_WIDTH_PT - formula_pt) / 2 - tl) / sp
    fit_max = (TEXT_WIDTH_PT - SAFETY_PT - formula_pt - tl) / sp
    n = round(ideal)
    forced = False
    if n > fit_max:
        n = int(fit_max)
        forced = True
    if n < 1:
        n, forced = 1, True
    return n, forced, ideal


def shrink_formula(om, half_points):
    """把公式本体（不含编号 pad run）字号改为 half_points（半磅）。仅用于整行放不下的公式。"""
    for rpr in om.iter(w("rPr")):
        par = rpr.getparent()
        if par is om[-1] or par.getparent() is om[-1]:
            continue  # 编号 pad run 保持 12 pt
        for tag in ("sz", "szCs"):
            e = rpr.find(w(tag))
            if e is None:
                e = etree.SubElement(rpr, w(tag))
            e.set(w("val"), str(half_points))
        _order_rpr(rpr)
    # 没有 w:rPr 的 m:r 补一个
    for r in om.iter(m("r")):
        if r is om[-1]:
            continue
        if r.find(w("rPr")) is None:
            wr = etree.Element(w("rPr"))
            etree.SubElement(wr, w("sz")).set(w("val"), str(half_points))
            etree.SubElement(wr, w("szCs")).set(w("val"), str(half_points))
            mrpr = r.find(m("rPr"))
            r.insert(1 if mrpr is not None else 0, wr)


# ---------------------------------------------------------------- Word 实测（导出 PDF + 墨迹测量）
POPPLER_DIRS = [r"D:/Programs/DevEnvironments/Anaconda/anaconda3/envs/myenv/Library/bin"]
LEFT_MARGIN_PT = 90.0                       # 1800 twips
RIGHT_EDGE_PT = LEFT_MARGIN_PT + TEXT_WIDTH_PT

_PS_PDF = r"""
param([string]$in, [string]$out)
$ErrorActionPreference = 'Stop'
$word = New-Object -ComObject Word.Application
$word.Visible = $false
$word.DisplayAlerts = 0
try {
  $doc = $word.Documents.Open($in, $false, $true)
  $doc.Repaginate()
  $lines = @()
  foreach ($om in $doc.OMaths) {
    if ($om.Type -ne 0) { continue }   # 只看 display 公式；输出其所在段落的行数
    $lines += $om.Range.Paragraphs(1).Range.ComputeStatistics(1)
  }
  $lines -join ',' | Out-File -Encoding ascii ($out + '.lines.txt')
  $doc.ExportAsFixedFormat($out, 17)
  $doc.Close($false)
} finally { $word.Quit() }
"""


def _tool(name):
    for d in POPPLER_DIRS:
        p = os.path.join(d, name + ".exe")
        if os.path.exists(p):
            return p
    found = shutil.which(name)
    if not found:
        raise RuntimeError(f"找不到 {name}（poppler）")
    return found


def docx_to_pdf(docx, pdf):
    """Word 导出 PDF；返回每个 display 公式所在段落的行数（按文档顺序）。"""
    with tempfile.TemporaryDirectory() as td:
        ps = os.path.join(td, "pdf.ps1")
        with open(ps, "w", encoding="utf-8-sig") as f:
            f.write(_PS_PDF)
        subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ps,
                        "-in", os.path.abspath(docx), "-out", os.path.abspath(pdf)],
                       check=True, capture_output=True, timeout=600)
    with open(pdf + ".lines.txt", encoding="ascii") as f:
        txt = f.read().strip()
    os.remove(pdf + ".lines.txt")
    return [int(x) for x in txt.split(",") if x.strip()]


def measure_pdf(pdf, eq_nos, dpi=200, keep_png_dir=None):
    """在 PDF 里找每个 "(n)"，量同一行公式墨迹的左右边界。返回 {n: dict(page, L, R, num_x0, num_x1)}（pt）。"""
    import numpy as np
    from PIL import Image
    with tempfile.TemporaryDirectory() as td:
        html = os.path.join(td, "b.html")
        subprocess.run([_tool("pdftotext"), "-bbox", pdf, html], check=True)
        pages = []
        cur = None
        for line in open(html, encoding="utf-8"):
            if "<page " in line:
                cur = []
                pages.append(cur)
            mt = re.search(r'xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">\((\d+)\)</word>', line)
            if mt and cur is not None:
                x0, y0, x1, y1 = map(float, mt.groups()[:4])
                if x0 > LEFT_MARGIN_PT + TEXT_WIDTH_PT / 2:      # 只要右半边的编号，排除正文里的"式（n）"
                    cur.append((int(mt.group(5)), x0, y0, x1, y1))
        hits = {}
        for pi, words in enumerate(pages):
            for (n, x0, y0, x1, y1) in words:
                if n in eq_nos and n not in hits:
                    hits[n] = (pi + 1, x0, y0, x1, y1)
        cache = {}
        res = {}
        k = dpi / 72.0
        for n in eq_nos:
            if n not in hits:
                res[n] = None
                continue
            pg, x0, y0, x1, y1 = hits[n]
            if pg not in cache:
                base = os.path.join(td, f"pg{pg}")
                subprocess.run([_tool("pdftoppm"), "-r", str(dpi), "-png", "-gray", "-f", str(pg), "-l", str(pg),
                                "-singlefile", pdf, base], check=True)
                cache[pg] = np.array(Image.open(base + ".png").convert("L")) < 150
            ink = cache[pg]
            cx0 = int((LEFT_MARGIN_PT - 30) * k)
            cx1 = int((x0 - 1.5) * k)
            ya, yb = int(y0 * k), int(y1 * k)
            band = ink[:, cx0:cx1]
            # 从编号所在行向上下扩展，直到遇到全空行
            top, bot = ya, yb
            while top > 0 and band[top - 1].any():
                top -= 1
            while bot < band.shape[0] - 1 and band[bot + 1].any():
                bot += 1
            cols = np.where(band[top:bot + 1].any(axis=0))[0]
            if len(cols) == 0:
                res[n] = None
                continue
            L = (cx0 + cols[0]) / k
            R = (cx0 + cols[-1] + 1) / k
            res[n] = dict(page=pg, L=round(L, 2), R=round(R, 2), num_x0=x0, num_x1=x1,
                          top=round(top / k, 1), bot=round(bot / k, 1),
                          # 编号后 3 个空格被挤掉 / 编号出界 / 公式越过左边距，都算整行放不下
                          wrapped=(x1 > RIGHT_EDGE_PT - TAIL_SPACES * 2.2 or L < LEFT_MARGIN_PT - 1.0))
        return res


def _build(src_xml, n_by_eq, shrink):
    xml, _ = process(src_xml, pads=n_by_eq, shrink=shrink, verbose=False)
    return drop_unnumbered_display(xml)


def drop_unnumbered_display(xml):
    """试排专用：删掉多行公式里不带编号的独立公式行（整段只有 m:oMath、没有文字），
    让编号所在行上下都有空白，墨迹测量不会把上一行公式并进来。水平排版不受影响。"""
    root = etree.fromstring(xml)
    for p in list(root.iter(w("p"))):
        if any(k.tag == m("oMath") for k in p) and not para_text(p).strip():
            p.getparent().remove(p)
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)


def measure_and_solve(src_xml, src_zip, fixed_shrink=None, shrink_steps=(22, 21, 20, 19, 18)):
    """Word 实测求每式 N：N=1 试排 → 量公式左右墨迹 → 算居中所需空格数；
    N=1 仍放不下（折行 / 编号出界）的公式逐级缩小字号。返回 (pads, shrink, report)。"""
    root = etree.fromstring(src_xml)
    eq_nos = [e[0] for e in find_equations(root.find(w("body")))]
    fixed_shrink = dict(fixed_shrink or {})
    shrink = dict(fixed_shrink)            # --shrink 指定的字号固定不动，不参与自动缩小
    with tempfile.TemporaryDirectory() as td:
        for attempt in range(len(shrink_steps) + 1):
            docx = os.path.join(td, f"probe{attempt}.docx")
            pdf = os.path.join(td, f"probe{attempt}.pdf")
            rewrite_zip(src_zip, docx, _build(src_xml, {k: 1 for k in eq_nos}, shrink))
            lines = docx_to_pdf(docx, pdf)   # 试排里无编号公式行已删，display 公式即各编号式
            meas = measure_pdf(pdf, eq_nos)
            if len(lines) == len(eq_nos):
                for n, ln in zip(eq_nos, lines):
                    if meas[n] is not None and ln > 1:
                        meas[n]["wrapped"] = True   # Word 自动折行
            bad = [n for n in eq_nos if (meas[n] is None or meas[n]["wrapped"]) and n not in fixed_shrink]
            if not bad or attempt == len(shrink_steps):
                break
            for n in bad:
                shrink[n] = shrink_steps[attempt]
                print(f"  式({n}) 整行放不下，公式字号降为 {shrink[n] / 2:g} pt 重试", file=sys.stderr)
    # 空格宽：N=1 时 编号右端 + 3 空格 = 右边距
    sps = [(RIGHT_EDGE_PT - meas[n]["num_x1"]) / TAIL_SPACES for n in eq_nos if meas[n] and not meas[n]["wrapped"]]
    sp = sorted(sps)[len(sps) // 2]
    pads, report = {}, {}
    for n in eq_nos:
        mm = meas[n]
        if mm is None or mm["wrapped"]:
            pads[n] = 1
            report[n] = dict(N=1, forced=True, note="实测失败或放不下")
            continue
        W_ = mm["R"] - mm["L"]
        target_L = LEFT_MARGIN_PT + (TEXT_WIDTH_PT - W_) / 2
        ideal = 1 + (mm["L"] - target_L) / sp
        # 可行上限：公式左端不越过左边距 SAFETY_PT 以内
        fit_max = 1 + (mm["L"] - LEFT_MARGIN_PT - SAFETY_PT) / sp
        nn = round(ideal)
        forced = False
        if nn > fit_max:
            nn, forced = int(fit_max), True
        if nn < 1:
            nn, forced = 1, True
        pads[n] = nn
        report[n] = dict(N=nn, ideal=round(ideal, 1), forced=forced, width_pt=round(W_, 1),
                         space_pt=round(sp, 3))
    return pads, shrink, report


# ================================================================ 主流程
def process(xml_bytes, pads=None, shrink=None, verbose=True):
    """pads: {eq_no: N}（给定则用它，否则按结构估算）；shrink: {eq_no: 半磅字号}。"""
    root = etree.fromstring(xml_bytes)
    body = root.find(w("body"))
    stats = {}
    stats["citations"] = superscript_citations(body)
    stats["uspaces"] = normalize_math_spaces(root)
    eqs = find_equations(body)
    stats["equations"] = []
    for eq in eqs:
        eq_no, p, om, form, _ = eq
        wpt = est_width(om) * MATH_PT
        n, forced, ideal = solve_n(wpt, eq_no)
        src = "估算"
        if pads and eq_no in pads:
            n, forced, src = pads[eq_no], False, "指定"
        restructure(eq, n)
        if shrink and eq_no in shrink:
            shrink_formula(om, shrink[eq_no])
        stats["equations"].append(dict(no=eq_no, form=form, N=n, src=src,
                                       shrink_pt=(shrink[eq_no] / 2 if shrink and eq_no in shrink else None)))
    out = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
    return out, stats


def rewrite_zip(src, dst, new_doc_xml):
    tmp = dst + ".tmp"
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(tmp, "w") as zout:
        for info in zin.infolist():
            data = new_doc_xml if info.filename == "word/document.xml" else zin.read(info.filename)
            zout.writestr(copy.copy(info), data, compress_type=info.compress_type)
    os.replace(tmp, dst)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("src")
    ap.add_argument("--out", help="输出路径；缺省原地覆写")
    ap.add_argument("--pad", action="append", default=[], metavar="n=N", help="强制第 n 式用 N 个空格")
    ap.add_argument("--shrink", action="append", default=[], metavar="n=HALFPT",
                    help="强制第 n 式公式本体字号（半磅，如 20 = 10 pt）")
    ap.add_argument("--measure", action="store_true",
                    help="用本机 Word 导出 PDF 实测公式宽度求 N（整行放不下时自动缩字号）")
    a = ap.parse_args()
    dst = a.out or a.src
    pads = {int(k): int(v) for k, v in (s.split("=") for s in a.pad)}
    shrink = {int(k): int(v) for k, v in (s.split("=") for s in a.shrink)}
    with zipfile.ZipFile(a.src) as z:
        src_xml = z.read("word/document.xml")
    report = None
    if a.measure:
        mpads, mshrink, report = measure_and_solve(src_xml, a.src, fixed_shrink=shrink)
        mpads.update(pads)
        mshrink.update(shrink)
        pads, shrink = mpads, mshrink
    xml, stats = process(src_xml, pads=pads or None, shrink=shrink or None)
    etree.fromstring(xml)  # 自检：可解析
    rewrite_zip(a.src, dst, xml)
    if report:
        stats["measure"] = report
    print(json.dumps(stats, ensure_ascii=False, indent=1))
    print(f"已写出 {dst}", file=sys.stderr)


if __name__ == "__main__":
    main()
