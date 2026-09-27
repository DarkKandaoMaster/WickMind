"""WickMind 报告参考文献改写：按 spec 增删 / 改正文角标与参考文献条目，并按首次出现顺序重新编号。

用法：
    python apply_refs.py --docx 源.docx --spec spec.json [--out 目标.docx] [--dry-run]
    python apply_refs.py --check 某.docx [--spec spec.json --docx 原稿.docx]   # 给 spec/原稿时显示 key 名

只改 word/document.xml，其余 zip 成员原样复制。--out 缺省 = 原地改，写之前自动备份到
<源目录>/_backup/<原名>.<时间戳>.docx。

spec.json：
    entries   {key: 条目全文（不含 "[n] "）}。旧条目不写就沿用原文；写了就覆盖。
    old_keys  按现有 [1]…[n] 顺序给旧条目起的 key（长度必须等于现有条目数）。
    drop      要删掉的旧 key；正文里不得再引用（用 remove_cite / replace 删角标）。
    edits     按顺序应用，match = Body Text 段落去掉角标后的开头文字（必须唯一）：
      {"match", "op":"replace", "old", "new"}   old/new 可含 {{cite:a,b}}（= 一个角标 run），
                                                 old 在该段序列化文本里必须恰好出现一次；
                                                 含公式（m:oMath）的段落拒绝 replace。
      {"match", "op":"insert_after", "text"}    在该段后插入同样式新段落，text 可含 {{cite:…}}。
      {"match", "op":"set_cite", "old_keys":[…], "new_keys":[…]}
                                                 原位把 key 列表恰好等于 old_keys 的唯一角标改成 new_keys（公式段可用）。
      {"match", "op":"insert_text", "after_text"|"before_text", "text"}
                                                 原位：锚点须完整落在某个普通文字 run 里且全段只出现一次；
                                                 拆开该 run，中间插入新 runs（文字复制被拆 run 的 rPr，
                                                 {{cite:…}} 为上标 run）。不动其它 run / 公式 / 书签（公式段可用）。
      {"match", "op":"remove_cite", "keys":[…]} 从该段角标里删掉这些 key（原位改 run，公式段也可）；
                                                 角标变空就删 run，并去掉由此产生的双标点。

实现要点：
- 正文角标 = 直接子元素只有 rPr + 一个 w:t、文本形如 [1] / [1,2] / [1-3]、rPr 带上标的 w:r。
  先把它们的文本换成 {{cite:key,…}} 标记，edits 就是对这种文本做操作，最后统一编号回写。
- replace 把段落 runs 序列化成字符串（普通文字逐字记住所属 rPr；角标 = {{cite:…}}；
  bookmark 等非文字子元素与带 tab/br/drawing 的 run = 不可见占位符，必须原样保留），
  替换后按 rPr 分组重建 runs；新文字继承被替换处（或其前一个字）的 rPr。
- 新角标 run 的 rPr 复制本段已有角标；本段没有就按 postfix_docx.py 的做法：
  复制相邻文字 run 的 rPr + <w:vertAlign w:val="superscript"/>。插入文本里角标前的 ASCII 空格会被删掉。
- 编号：角标在正文中首次出现的顺序（一个角标内部按其 key 顺序）；回写时角标内升序、去重，
  连续三个及以上写 [n-m]，其余逗号分隔、无空格。
- 参考文献：删除全部 Reference List 段落，在原位置按新编号重建（复制第一段的 pPr 与 rPr）。
"""
from __future__ import annotations

import argparse
import copy
import datetime as _dt
import json
import os
import re
import shutil
import sys
import zipfile

from lxml import etree

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
M = "http://schemas.openxmlformats.org/officeDocument/2006/math"
XML_NS = "http://www.w3.org/XML/1998/namespace"


def w(tag):
    return f"{{{W}}}{tag}"


NUM_CITE_RE = re.compile(r"^\[(\d+(?:\s*[,，\-–]\s*\d+)*)\]$")
NUM_CITE_ANY = re.compile(r"\[\d+(?:\s*[,，\-–]\s*\d+)*\]")
MARK_RE = re.compile(r"\{\{cite:([^}]*)\}\}")
MARK_FULL = re.compile(r"^\{\{cite:([^}]*)\}\}$")
OPQ_RE = re.compile("\ue000(\\d+)\ue001")
REF_TEXT_RE = re.compile(r"^\s*\[(\d+)\]\s*(.*)$", re.S)
HAN_RE = re.compile(r"[\u4e00-\u9fff]")
PUNCT_BEFORE = set("，、；：,;:")
PUNCT_AFTER = set("，。；：、！？）,.;:!?)")

_RPR_ORDER = ["rStyle", "rFonts", "b", "bCs", "i", "iCs", "caps", "smallCaps", "strike",
              "dstrike", "outline", "shadow", "emboss", "imprint", "noProof", "snapToGrid",
              "vanish", "webHidden", "color", "spacing", "w", "kern", "position", "sz", "szCs",
              "highlight", "u", "effect", "bdr", "shd", "fitText", "vertAlign", "rtl", "cs",
              "em", "lang", "eastAsianLayout", "specVanish", "oMath"]


class SpecError(Exception):
    pass


# ================================================================ 基础工具
def _order_rpr(rpr):
    def key(e):
        name = etree.QName(e).localname
        return _RPR_ORDER.index(name) if name in _RPR_ORDER else len(_RPR_ORDER)
    kids = sorted(list(rpr), key=key)
    for k in kids:
        rpr.remove(k)
    for k in kids:
        rpr.append(k)


def style_ids(zf):
    """{样式名(小写): styleId}"""
    st = etree.fromstring(zf.read("word/styles.xml"))
    out = {}
    for s in st.findall(w("style")):
        n = s.find(w("name"))
        if n is not None:
            out[n.get(w("val")).lower()] = s.get(w("styleId"))
    return out


def p_style(p):
    e = p.find(f"{w('pPr')}/{w('pStyle')}")
    return e.get(w("val")) if e is not None else None


def has_math(p):
    return p.find(f".//{{{M}}}oMath") is not None


def para_text(p):
    """段落 w:t 文本（不含公式 m:t）。"""
    return "".join(t.text or "" for t in p.iter(w("t")))


def is_superscript(r):
    va = r.find(f"{w('rPr')}/{w('vertAlign')}")
    return va is not None and va.get(w("val")) == "superscript"


def simple_text_run(r):
    """w:r 只含 rPr + 若干 w:t → 返回文本，否则 None。"""
    if r.tag != w("r"):
        return None
    kids = [k for k in r if k.tag != w("rPr")]
    if not kids or any(k.tag != w("t") for k in kids):
        return None
    return "".join(k.text or "" for k in kids)


def set_run_text(r, text):
    for k in [k for k in r if k.tag != w("rPr")]:
        r.remove(k)
    t = etree.SubElement(r, w("t"))
    t.text = text
    if text != text.strip() or "  " in text:
        t.set(f"{{{XML_NS}}}space", "preserve")


def make_run(rpr, text):
    r = etree.Element(w("r"))
    if rpr is not None:
        r.append(copy.deepcopy(rpr))
    set_run_text(r, text)
    return r


def cite_runs(root, skip_style):
    """文档顺序的角标 run（不含参考文献段落）。"""
    out = []
    for p in root.iter(w("p")):
        if p_style(p) == skip_style:
            continue
        for r in p.iter(w("r")):
            txt = simple_text_run(r)
            if txt is not None and (MARK_FULL.match(txt) or NUM_CITE_RE.match(txt)) and is_superscript(r):
                out.append(r)
    return out


def parse_nums(inner):
    nums = []
    for part in re.split(r"\s*[,，]\s*", inner.strip()):
        if re.search(r"[\-–]", part):
            a, b = (int(x) for x in re.split(r"\s*[\-–]\s*", part))
            nums.extend(range(a, b + 1))
        elif part:
            nums.append(int(part))
    return nums


def fmt_nums(nums):
    ns = sorted(set(nums))
    parts, i = [], 0
    while i < len(ns):
        j = i
        while j + 1 < len(ns) and ns[j + 1] == ns[j] + 1:
            j += 1
        if j - i >= 2:
            parts.append(f"{ns[i]}-{ns[j]}")
        else:
            parts.extend(str(x) for x in ns[i:j + 1])
        i = j + 1
    return "[" + ",".join(parts) + "]"


def mark(keys):
    return "{{cite:" + ",".join(keys) + "}}"


def mark_keys(txt):
    mt = MARK_FULL.match(txt)
    return [k.strip() for k in mt.group(1).split(",") if k.strip()]


def norm_marks(s):
    return MARK_RE.sub(lambda mt: mark([k.strip() for k in mt.group(1).split(",") if k.strip()]), s)


def strip_space_before_cite(s):
    return re.sub(r" +(?=\{\{cite:)", "", s)


def body_hanzi(root, body_style):
    return sum(len(HAN_RE.findall(para_text(p))) for p in root.iter(w("p")) if p_style(p) == body_style)


def plain_view(p):
    """段落文字（角标 run 去掉）。"""
    out = []
    for r in p.iter(w("r")):
        txt = simple_text_run(r)
        if txt is not None and MARK_FULL.match(txt) and is_superscript(r):
            continue
        out.extend(t.text or "" for t in r.findall(w("t")))
    return "".join(out)


def marked_view(p):
    return "".join(t.text or "" for t in p.iter(w("t")))


# ================================================================ 段落序列化 / 重建（replace 用）
def serialize(p):
    """→ (S, owners, opaques)。owners[i] = S[i] 所属的 rPr（普通文字）或 None；opaques = 原样保留的子元素。"""
    S, owners, opaques = [], [], []
    for child in p:
        if child.tag == w("pPr"):
            continue
        txt = simple_text_run(child) if child.tag == w("r") else None
        if txt is not None and MARK_FULL.match(txt) and is_superscript(child):
            S.append(txt)
            owners.extend([None] * len(txt))
        elif txt is not None:
            rpr = child.find(w("rPr"))
            S.append(txt)
            owners.extend([rpr] * len(txt))
        else:
            tok = f"\ue000{len(opaques)}\ue001"
            opaques.append(child)
            S.append(tok)
            owners.extend([None] * len(tok))
    return "".join(S), owners, opaques


def rpr_key(rpr):
    return b"" if rpr is None else etree.tostring(rpr)


def cite_rpr_for(p, neighbour_rpr, doc_default=None):
    for r in p.iter(w("r")):
        txt = simple_text_run(r)
        if txt is not None and (MARK_FULL.match(txt) or NUM_CITE_RE.match(txt)) and is_superscript(r):
            return copy.deepcopy(r.find(w("rPr")))
    # postfix_docx.py 的做法：复制相邻文字 run 的 rPr，加上标
    rpr = copy.deepcopy(neighbour_rpr) if neighbour_rpr is not None else etree.Element(w("rPr"))
    for old in rpr.findall(w("vertAlign")):
        rpr.remove(old)
    etree.SubElement(rpr, w("vertAlign")).set(w("val"), "superscript")
    _order_rpr(rpr)
    return rpr


def rebuild(p, S2, owners2, opaques):
    """按新字符串重建段落 runs（pPr 保留；opaque 原样放回）。"""
    seen = [int(x) for x in OPQ_RE.findall(S2)]
    if sorted(seen) != list(range(len(opaques))):
        raise SpecError("替换会删除或复制段内的非文字元素（书签 / 图 / 制表符等），拒绝修改")
    ppr = p.find(w("pPr"))
    first_plain = next((o for o in owners2 if o is not None), None)
    cite_rpr = cite_rpr_for(p, first_plain)
    for child in list(p):
        if child is not ppr:
            p.remove(child)
    # 切 token
    tokens = []  # (kind, value, rpr)
    pos = 0
    pat = re.compile("\\{\\{cite:[^}]*\\}\\}|\ue000\\d+\ue001")
    for mt in pat.finditer(S2):
        for i in range(pos, mt.start()):
            tokens.append(("c", S2[i], owners2[i]))
        g = mt.group(0)
        if g.startswith("{{"):
            ks = mark_keys(g)
            if tokens and tokens[-1][0] == "cite":           # 相邻角标合并
                merged = tokens[-1][1] + [k for k in ks if k not in tokens[-1][1]]
                tokens[-1] = ("cite", merged, None)
            else:
                tokens.append(("cite", ks, None))
        else:
            tokens.append(("opq", int(OPQ_RE.match(g).group(1)), None))
        pos = mt.end()
    for i in range(pos, len(S2)):
        tokens.append(("c", S2[i], owners2[i]))
    # 普通字符按 rPr 分组
    buf, buf_rpr = [], None

    def flush():
        nonlocal buf
        if buf:
            p.append(make_run(buf_rpr, "".join(buf)))
            buf = []
    for kind, val, rpr in tokens:
        if kind == "c":
            if buf and rpr_key(rpr) != rpr_key(buf_rpr):
                flush()
            if not buf:
                buf_rpr = rpr
            buf.append(val)
        else:
            flush()
            if kind == "cite":
                if val:
                    p.append(make_run(cite_rpr, mark(val)))
            else:
                p.append(opaques[val])
    flush()


# ================================================================ edits
def find_para(root, body_style, match):
    hits = [p for p in root.iter(w("p")) if p_style(p) == body_style and plain_view(p).startswith(match)]
    if len(hits) != 1:
        raise SpecError(f"match「{match}」命中 {len(hits)} 个 Body Text 段落（需要恰好 1 个）")
    return hits[0]


def ctx(s, i, j, pad=24):
    return ("…" if i > pad else "") + s[max(0, i - pad):j + pad] + ("…" if j + pad < len(s) else "")


def op_replace(p, e, log):
    if has_math(p):
        raise SpecError(f"段落「{plain_view(p)[:20]}」含公式，拒绝 replace")
    old, new = norm_marks(e["old"]), strip_space_before_cite(norm_marks(e["new"]))
    S, owners, opaques = serialize(p)
    n = S.count(old)
    if n != 1:
        raise SpecError(f"replace 的 old「{old}」在段落「{plain_view(p)[:20]}」里出现 {n} 次（需要 1 次）\n  段落序列化：{S}")
    i = S.index(old)
    j = i + len(old)
    inherit = next((o for o in owners[i:j] if o is not None), None)
    if inherit is None:
        inherit = next((o for o in reversed(owners[:i]) if o is not None), None)
    if inherit is None:
        inherit = next((o for o in owners[j:] if o is not None), None)
    S2 = S[:i] + new + S[j:]
    owners2 = owners[:i] + [inherit] * len(new) + owners[j:]
    rebuild(p, S2, owners2, opaques)
    log.append(dict(op="replace", head=plain_view(p)[:40], before=ctx(S, i, j), after=ctx(S2, i, i + len(new))))
    if re.search(r"[，。；：、][，。；：、]", S2.replace("\ue000", "").replace("\ue001", "")):
        print(f"  ! 警告：replace 后段落「{plain_view(p)[:20]}」出现连续标点，请检查", file=sys.stderr)


def op_insert_after(p, e, log, body_style):
    text = strip_space_before_cite(norm_marks(e["text"]))
    np_ = etree.Element(w("p"))
    ppr = p.find(w("pPr"))
    if ppr is not None:
        ppr2 = copy.deepcopy(ppr)
        for sp in ppr2.findall(w("sectPr")):
            ppr2.remove(sp)
        np_.append(ppr2)
    plain_rpr = None
    for r in p.iter(w("r")):
        txt = simple_text_run(r)
        if txt is not None and not (MARK_FULL.match(txt) and is_superscript(r)):
            plain_rpr = r.find(w("rPr"))
            break
    cite_rpr = cite_rpr_for(p, plain_rpr)
    pos = 0
    for mt in MARK_RE.finditer(text):
        if mt.start() > pos:
            np_.append(make_run(plain_rpr, text[pos:mt.start()]))
        np_.append(make_run(cite_rpr, mark(mark_keys(mt.group(0)))))
        pos = mt.end()
    if pos < len(text):
        np_.append(make_run(plain_rpr, text[pos:]))
    p.addnext(np_)
    log.append(dict(op="insert_after", head=plain_view(p)[:40], before="(无)", after=text))


def _neighbour_text_run(r, direction):
    sib = r.getprevious() if direction < 0 else r.getnext()
    if sib is None or simple_text_run(sib) is None:
        return None
    if MARK_FULL.match(simple_text_run(sib)) and is_superscript(sib):
        return None
    return sib


def op_set_cite(p, e, log):
    """原位：把 key 列表恰好等于 old_keys 的那个角标 run 改成 new_keys（可用于含公式的段落）。"""
    old = [k.strip() for k in e["old_keys"]]
    new = [k.strip() for k in e["new_keys"]]
    if not new:
        raise SpecError("set_cite 的 new_keys 为空；删角标请用 remove_cite")
    have, hits = [], []
    for r in p.iter(w("r")):
        txt = simple_text_run(r)
        if txt is not None and MARK_FULL.match(txt) and is_superscript(r):
            have.append(mark_keys(txt))
            if mark_keys(txt) == old:
                hits.append(r)
    if len(hits) != 1:
        raise SpecError(f"set_cite：段落「{plain_view(p)[:20]}」里 key 列表等于 {old} 的角标有 {len(hits)} 个"
                        f"（需要 1 个）；该段角标：{have}")
    set_run_text(hits[0], mark(new))
    log.append(dict(op="set_cite", head=plain_view(p)[:40], before=mark(old), after=mark(new)))


def _run_list(p):
    out = []
    for k in p:
        name = etree.QName(k).localname
        if name == "pPr":
            continue
        txt = simple_text_run(k) if k.tag == w("r") else None
        out.append(f"<{name}>" if txt is None else repr(txt))
    return "\n    ".join(out)


def op_insert_text(p, e, log):
    """原位：在某个普通文字 run 的 after_text 之后 / before_text 之前拆开，插入新 runs（可用于含公式的段落）。"""
    if ("after_text" in e) == ("before_text" in e):
        raise SpecError("insert_text 需要 after_text 或 before_text 之一（只能给一个）")
    after = "after_text" in e
    anchor = e["after_text"] if after else e["before_text"]
    text = strip_space_before_cite(norm_marks(e["text"]))
    cands = []
    for r in p:
        if r.tag != w("r"):
            continue
        txt = simple_text_run(r)
        if txt is None or (MARK_FULL.match(txt) and is_superscript(r)):
            continue
        cands.extend([r] * txt.count(anchor))
    if len(cands) != 1:
        raise SpecError(f"insert_text：锚点「{anchor}」在段落「{plain_view(p)[:20]}」的普通文字 run 里出现 "
                        f"{len(cands)} 次（需要恰好 1 次，且不能跨 run）。该段各 run：\n    {_run_list(p)}")
    r = cands[0]
    txt = simple_text_run(r)
    i = txt.index(anchor)
    cut = i + len(anchor) if after else i
    head, tail = txt[:cut], txt[cut:]
    rpr = r.find(w("rPr"))
    cite_rpr = cite_rpr_for(p, rpr)
    new_runs, pos = [], 0
    for mt in MARK_RE.finditer(text):
        if mt.start() > pos:
            new_runs.append(make_run(rpr, text[pos:mt.start()]))
        new_runs.append(make_run(cite_rpr, mark(mark_keys(mt.group(0)))))
        pos = mt.end()
    if pos < len(text):
        new_runs.append(make_run(rpr, text[pos:]))
    if not head:                       # 插在 run 开头：新 runs 放到 r 前面，r 不动
        for nr in new_runs:
            r.addprevious(nr)
    else:
        set_run_text(r, head)
        cur = r
        for nr in new_runs:
            cur.addnext(nr)
            cur = nr
        if tail:
            cur.addnext(make_run(rpr, tail))
    log.append(dict(op="insert_text", head=plain_view(p)[:40],
                    before=ctx(txt, cut, cut), after=ctx(head + text + tail, cut, cut + len(text))))


def op_remove_cite(p, e, log):
    keys = set(e["keys"])
    before = marked_view(p)
    hit = False
    for r in list(p.iter(w("r"))):
        txt = simple_text_run(r)
        if txt is None or not MARK_FULL.match(txt) or not is_superscript(r):
            continue
        ks = mark_keys(txt)
        if not keys & set(ks):
            continue
        hit = True
        rest = [k for k in ks if k not in keys]
        if rest:
            set_run_text(r, mark(rest))
            continue
        prev, nxt = _neighbour_text_run(r, -1), _neighbour_text_run(r, 1)
        r.getparent().remove(r)
        # 去掉由此产生的双标点：前一字与后一字都是标点 → 删前一个
        if prev is not None and nxt is not None:
            a, b = simple_text_run(prev), simple_text_run(nxt)
            if a and b and a[-1] in PUNCT_BEFORE and b[0] in PUNCT_AFTER:
                a = a[:-1]
                set_run_text(prev, a)
            if rpr_key(prev.find(w("rPr"))) == rpr_key(nxt.find(w("rPr"))):   # 同格式的两段文字合并
                set_run_text(prev, a + b)
                nxt.getparent().remove(nxt)
    if not hit:
        raise SpecError(f"remove_cite：段落「{plain_view(p)[:20]}」里没有 {sorted(keys)} 的角标")
    after = marked_view(p)
    k = next((i for i, (a, b) in enumerate(zip(before, after)) if a != b), min(len(before), len(after)))
    log.append(dict(op="remove_cite", head=plain_view(p)[:40],
                    before=ctx(before, k, k + (len(before) - len(after))), after=ctx(after, k, k)))


# ================================================================ 主流程
def load_doc(path):
    with zipfile.ZipFile(path) as z:
        return etree.fromstring(z.read("word/document.xml")), style_ids(z)


def need_style(sids, name):
    sid = sids.get(name.lower())
    if sid is None:
        raise SpecError(f"styles.xml 里找不到样式 {name}")
    return sid


def apply(root, sids, spec):
    body_style = need_style(sids, "Body Text")
    ref_style = need_style(sids, "Reference List")
    old_keys = spec["old_keys"]
    drop = set(spec.get("drop", []))
    entries = dict(spec.get("entries", {}))
    report = []

    # ---- 旧参考文献
    ref_ps = [p for p in root.iter(w("p")) if p_style(p) == ref_style]
    if not ref_ps:
        raise SpecError("文档里没有 Reference List 段落")
    parent = ref_ps[0].getparent()
    idxs = [parent.index(p) for p in ref_ps]
    if any(p.getparent() is not parent for p in ref_ps) or idxs != list(range(idxs[0], idxs[0] + len(idxs))):
        raise SpecError("Reference List 段落不连续")
    old_text = {}
    for i, p in enumerate(ref_ps, 1):
        mt = REF_TEXT_RE.match(para_text(p))
        if not mt or int(mt.group(1)) != i:
            raise SpecError(f"第 {i} 条参考文献编号不对：{para_text(p)[:30]}")
        old_text[i] = mt.group(2).strip()
    if len(old_keys) != len(ref_ps) or len(set(old_keys)) != len(old_keys):
        raise SpecError(f"old_keys 有 {len(old_keys)} 个（或有重复），现有参考文献 {len(ref_ps)} 条")
    for d in drop:
        if d not in old_keys:
            raise SpecError(f"drop 里的 {d} 不是旧 key")
    for i, k in enumerate(old_keys, 1):
        if k not in entries and k not in drop:
            entries[k] = old_text[i]
    for d in drop:
        if d in entries:
            print(f"  ! entries 里的 {d} 在 drop 中，忽略", file=sys.stderr)
            entries.pop(d)

    hanzi_before = body_hanzi(root, body_style)

    # ---- 角标 → 标记
    for r in cite_runs(root, ref_style):
        txt = simple_text_run(r)
        mt = NUM_CITE_RE.match(txt)
        if not mt:
            continue
        keys = []
        for n in parse_nums(mt.group(1)):
            if not 1 <= n <= len(old_keys):
                raise SpecError(f"正文角标 {txt} 超出现有参考文献范围")
            keys.append(old_keys[n - 1])
        set_run_text(r, mark(keys))

    # ---- edits
    log = []
    for n, e in enumerate(spec.get("edits", []), 1):
        try:
            p = find_para(root, body_style, e["match"])
            op = e.get("op")
            if op == "replace":
                op_replace(p, e, log)
            elif op == "insert_after":
                op_insert_after(p, e, log, body_style)
            elif op == "set_cite":
                op_set_cite(p, e, log)
            elif op == "insert_text":
                op_insert_text(p, e, log)
            elif op == "remove_cite":
                op_remove_cite(p, e, log)
            else:
                raise SpecError(f"未知 op：{op}")
        except SpecError as ex:
            raise SpecError(f"edits[{n}]：{ex}") from None

    # ---- 编号
    order = []
    runs = cite_runs(root, ref_style)
    for r in runs:
        txt = simple_text_run(r)
        if not MARK_FULL.match(txt):
            raise SpecError(f"残留未解析的角标 {txt}")
        for k in mark_keys(txt):
            if k not in order:
                order.append(k)
    errs = []
    for k in order:
        if k in drop:
            errs.append(f"drop 的 {k} 仍被正文引用")
        elif k not in entries:
            errs.append(f"{k} 被引用但 entries 里没有条目")
    for k in entries:
        if k not in order:
            errs.append(f"entries 里的 {k} 没有被正文引用")
    if errs:
        raise SpecError("；".join(errs))
    num = {k: i for i, k in enumerate(order, 1)}
    counts = {k: 0 for k in order}
    for r in runs:
        for k in dict.fromkeys(mark_keys(simple_text_run(r))):
            counts[k] += 1
    for r in runs:
        ks = mark_keys(simple_text_run(r))
        if not ks:
            r.getparent().remove(r)
            continue
        set_run_text(r, fmt_nums([num[k] for k in ks]))

    # ---- 重建参考文献
    ppr0 = ref_ps[0].find(w("pPr"))
    run0 = ref_ps[0].find(w("r"))
    rpr0 = run0.find(w("rPr")) if run0 is not None else None
    sect = None
    for p in ref_ps:
        sp = p.find(f"{w('pPr')}/{w('sectPr')}")
        if sp is not None:
            sect = sp
    pos = parent.index(ref_ps[0])          # edits 可能在前面插了段落，这里重新取位置
    for p in ref_ps:
        parent.remove(p)
    new_ps = []
    for i, k in enumerate(order, 1):
        np_ = etree.Element(w("p"))
        if ppr0 is not None:
            ppr = copy.deepcopy(ppr0)
            for sp in ppr.findall(w("sectPr")):
                ppr.remove(sp)
            np_.append(ppr)
        np_.append(make_run(rpr0, f"[{i}] {entries[k]}"))
        parent.insert(pos + i - 1, np_)
        new_ps.append(np_)
    if sect is not None:
        new_ps[-1].find(w("pPr")).append(sect)

    hanzi_after = body_hanzi(root, body_style)

    # ---- 报告
    old_num = {k: i for i, k in enumerate(old_keys, 1)}
    report.append("== 新旧编号映射 ==")
    report.append(f"{'key':<14}{'旧':>4}{'新':>4}{'引用次数':>6}  状态")
    for k in order:
        o = old_num.get(k)
        st = "新增" if o is None else ("不变" if o == num[k] else "改号")
        if o is not None and entries[k] != old_text[o]:
            st += "·条目文字已改"
        report.append(f"{k:<14}{(o or '-'):>4}{num[k]:>4}{counts[k]:>8}  {st}")
    report.append("\n== 被删除的旧条目 ==")
    for k in old_keys:
        if k in drop:
            report.append(f"{k:<14} 原 [{old_num[k]}]  {old_text[old_num[k]][:60]}")
    if not drop:
        report.append("（无）")
    report.append("\n== 改动 ==（{{cite:…}} 为角标，按 key 显示）")
    for i, L in enumerate(log, 1):
        report.append(f"[{i}] {L['op']}  段落：{L['head']}")
        report.append(f"    前：{L['before']}")
        report.append(f"    后：{L['after']}")
    report.append("\n== 最终参考文献 ==")
    for i, k in enumerate(order, 1):
        report.append(f"[{i}] {entries[k]}")
    report.append(f"\n== 正文（Body Text）汉字数 ==  改前 {hanzi_before} → 改后 {hanzi_after}"
                  f"（{hanzi_after - hanzi_before:+d}）")
    return "\n".join(report)


def check(root, sids, spec=None, src_root=None):
    body_style = need_style(sids, "Body Text")
    ref_style = need_style(sids, "Reference List")
    errs, info = [], []
    # 所有像角标的文字
    seq = []
    for p in root.iter(w("p")):
        if p_style(p) == ref_style:
            continue
        for r in p.iter(w("r")):
            txt = simple_text_run(r)
            if txt is not None and NUM_CITE_RE.match(txt):
                if not is_superscript(r):
                    errs.append(f"角标 {txt} 不是上标（段落：{plain_view(p)[:20]}）")
                seq.append(parse_nums(NUM_CITE_RE.match(txt).group(1)))
                continue
            for t in r.findall(w("t")):
                for mt in NUM_CITE_ANY.finditer(t.text or ""):
                    errs.append(f"角标 {mt.group(0)} 嵌在普通文字 run 里（段落：{plain_view(p)[:20]}）")
            if txt is not None and MARK_RE.search(txt):
                errs.append(f"残留标记 {txt}")
    seen, mx = set(), 0
    for nums in seq:
        for n in sorted(set(nums)):
            if n not in seen:
                if n != mx + 1:
                    errs.append(f"编号 {n} 首次出现时应为 {mx + 1}（首次出现须递增连续）")
                seen.add(n)
                mx = max(mx, n)
    refs, ref_body = [], {}
    for p in root.iter(w("p")):
        if p_style(p) == ref_style:
            mt = REF_TEXT_RE.match(para_text(p))
            if not mt:
                errs.append(f"参考文献段落没有 [n] 编号：{para_text(p)[:30]}")
            else:
                refs.append(int(mt.group(1)))
                ref_body[int(mt.group(1))] = mt.group(2).strip()
    counts = {}
    for nums in seq:
        for n in set(nums):
            counts[n] = counts.get(n, 0) + 1
    # key 名：按条目全文反查 spec.entries 与原稿（--docx）旧条目
    text2key = {}
    old_keys = spec.get("old_keys", []) if spec else []
    if spec and src_root is not None:
        for p in src_root.iter(w("p")):
            if p_style(p) == ref_style:
                mt = REF_TEXT_RE.match(para_text(p))
                if mt and 1 <= int(mt.group(1)) <= len(old_keys):
                    text2key[mt.group(2).strip()] = old_keys[int(mt.group(1)) - 1]
    if spec:
        for k, v in spec.get("entries", {}).items():
            text2key[v.strip()] = k
    info.append("各编号引用次数（按角标处数计）：")
    for n in refs:
        key = text2key.get(ref_body.get(n, ""), "")
        info.append(f"  [{n}] {key + ' ' if key else ''}×{counts.get(n, 0)}  {ref_body.get(n, '')[:50]}")
    if spec:
        dropped = [k for k in old_keys if k in set(spec.get("drop", []))]
        info.append("被删除的旧 key：" + ("、".join(f"{k}（原 [{old_keys.index(k) + 1}]）" for k in dropped) or "无"))
    if refs != list(range(1, len(refs) + 1)):
        errs.append(f"参考文献编号不是 1…{len(refs)} 依次排列：{refs}")
    missing = sorted(seen - set(refs))
    unused = sorted(set(refs) - seen)
    if missing:
        errs.append(f"角标编号在参考文献里没有：{missing}")
    if unused:
        errs.append(f"参考文献未被正文引用：{unused}")
    info.append(f"角标 {len(seq)} 处，引用编号 {len(seen)} 个；参考文献 {len(refs)} 条；"
                f"正文汉字 {body_hanzi(root, body_style)}")
    return errs, info


def write_docx(src, dst, root):
    xml = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
    etree.fromstring(xml)
    tmp = dst + ".tmp"
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(tmp, "w") as zout:
        for info in zin.infolist():
            data = xml if info.filename == "word/document.xml" else zin.read(info.filename)
            zout.writestr(copy.copy(info), data, compress_type=info.compress_type)
    os.replace(tmp, dst)


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--docx")
    ap.add_argument("--spec")
    ap.add_argument("--out")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--check", metavar="DOCX")
    a = ap.parse_args()

    if a.check:
        root, sids = load_doc(a.check)
        spec = src_root = None
        if a.spec:
            with open(a.spec, encoding="utf-8") as f:
                spec = json.load(f)
        if a.docx:   # --docx = 改之前的原稿（原地改过的话用 _backup 里的备份），用来给旧条目认 key
            if os.path.abspath(a.docx) == os.path.abspath(a.check):
                print("  ! --docx 与 --check 是同一个文件，旧条目无法认 key（请给改前的备份）", file=sys.stderr)
            else:
                src_root = load_doc(a.docx)[0]
        errs, info = check(root, sids, spec, src_root)
        for s in info:
            print(s)
        if errs:
            print("检查未通过：")
            for s in errs:
                print("  - " + s)
            sys.exit(1)
        print("检查通过")
        return

    if not a.docx or not a.spec:
        ap.error("需要 --docx 与 --spec（或 --check）")
    with open(a.spec, encoding="utf-8") as f:
        spec = json.load(f)
    root, sids = load_doc(a.docx)
    try:
        rep = apply(root, sids, spec)
    except SpecError as ex:
        print(f"错误：{ex}", file=sys.stderr)
        sys.exit(2)
    print(rep)
    errs, info = check(root, sids, spec, load_doc(a.docx)[0])
    print("\n== 自检 ==\n" + "\n".join(info))
    if errs:
        print("自检未通过：\n  - " + "\n  - ".join(errs))
        sys.exit(3)
    if a.dry_run:
        print("\n(--dry-run，未写文件)")
        return
    dst = a.out or a.docx
    if os.path.abspath(dst) == os.path.abspath(a.docx):
        bdir = os.path.join(os.path.dirname(os.path.abspath(a.docx)), "_backup")
        os.makedirs(bdir, exist_ok=True)
        stem, ext = os.path.splitext(os.path.basename(a.docx))
        bak = os.path.join(bdir, f"{stem}.{_dt.datetime.now():%Y%m%d-%H%M%S}{ext}")
        shutil.copy2(a.docx, bak)
        print(f"已备份原文件 → {bak}")
    write_docx(a.docx, dst, root)
    print(f"已写出 {dst}")


if __name__ == "__main__":
    main()
