"""把 提交材料/报告/报告正文.md 按模板生成 docx。"""
import copy
import re
import shutil
import zipfile
from pathlib import Path

import docx
from docx.enum.section import WD_SECTION
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

ROOT = Path(r"D:\Release\WickMind")
TPL = ROOT / "通知" / "附件2：各赛题报告模版.docx"
MD = ROOT / "提交材料" / "报告" / "报告正文.md"
OUT = ROOT / "提交材料" / "报告" / "WickMind-项目报告.docx"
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


INLINE = re.compile(r"(\*\*[^*]+\*\*|`[^`]+`)")


def add_inline(para, text, size=None, bold=False):
    for part in INLINE.split(text):
        if not part:
            continue
        if part.startswith("**"):
            r = para.add_run(part[2:-2])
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
                p.paragraph_format.keep_with_next = True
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


def add_image(path, caption):
    p = new_para(d.styles["Normal"])
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(6)
    p.paragraph_format.first_line_indent = Cm(0)
    p.paragraph_format.line_spacing = 1.0
    p.paragraph_format.keep_with_next = True  # 图与图题不分页
    p.add_run().add_picture(str(path), width=Cm(15.5))
    c = new_para(CAP)
    add_inline(c, caption)


# ---------- 解析 markdown ----------
lines = MD.read_text(encoding="utf-8").split("\n")
i = 0
fig_n = 0
tables = 0
while i < len(lines):
    line = lines[i].rstrip()
    if not line:
        i += 1
        continue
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
        add_image((MDDIR / m.group(2)).resolve(), m.group(1))
    elif re.match(r"^表 \d+  ", line):
        c = new_para(CAP)
        c.paragraph_format.space_before = Pt(8)
        c.paragraph_format.space_after = Pt(4)
        c.paragraph_format.keep_with_next = True
        add_inline(c, line)
    elif line.startswith("|"):
        rows = []
        while i < len(lines) and lines[i].startswith("|"):
            cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
            if not all(re.fullmatch(r"-+", c) for c in cells):
                rows.append(cells)
            i += 1
        add_table(rows)
        tables += 1
        continue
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
        zout.writestr(item, data)
tmp.unlink()
print("figures", fig_n, "tables", tables, "->", OUT)
