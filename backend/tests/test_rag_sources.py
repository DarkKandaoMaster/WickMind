"""P1-2：教材 PDF / PPT / 源代码入库（rag/sources.py + chunker 的教材模式）。

全部用 tmp_path 里造的小文件或直接给"页文本"，不依赖 reference/ 与具体课程包，不联网。
"""

import json
from types import SimpleNamespace

import numpy as np
import yaml

from app.rag import retriever
from app.rag.chunker import (
    Chunk,
    _render_scripts,
    chunk_pdf_pages,
    chunk_pptx,
    clean_page_lines,
    parse_outline_title,
)
from app.rag.index import Hit, VectorIndex, chunk_from_dict
from app.rag.ingest import build_index
from app.rag.sources import (
    SyllabusIndex,
    TextbookTopics,
    build_source_chunks,
    load_syllabus_index,
    read_source_code,
    split_code,
)

# 方案 §3.2 的第 5 章（节选），与 packs/data-structures/syllabus.yaml 同形
CH5 = [
    {
        "id": "ch5",
        "number": 5,
        "title": "树和二叉树",
        "topics": [
            {"id": "tree-basics", "book": {"sections": ["5.1.1", "5.1.2"], "pages": [137, 139]}},
            {"id": "binary-tree-def", "book": {"sections": ["5.1.3", "5.2", "5.3"], "pages": [139, 143]}},
            {"id": "binary-tree-props", "book": {"sections": ["5.4.1"], "pages": [144, 146]}},
            {"id": "binary-tree-storage", "book": {"sections": ["5.4.2"], "pages": [146, 147]}},
            {"id": "traversal-recursive", "book": {"sections": ["5.5.1"], "pages": [147, 149], "algorithms": ["5.1"]}},
            {"id": "traversal-iterative", "book": {"sections": ["5.5.1"], "pages": [149, 150], "algorithms": ["5.2"]}},
            {"id": "traversal-rebuild", "book": {"sections": ["5.5.1"], "pages": [150, 151]}},
            {"id": "traversal-apps", "book": {"sections": ["5.5.1"], "pages": [151, 153], "algorithms": ["5.3", "5.4", "5.5", "5.6"]}},
            {"id": "threaded-tree", "book": {"sections": ["5.5.2"], "pages": [154, 157], "algorithms": ["5.7", "5.8", "5.9"]}},
            {"id": "huffman-tree", "book": {"sections": ["5.7.1", "5.7.2"], "pages": [162, 164], "algorithms": ["5.10"]}},
            {"id": "union-find", "book": {"sections": ["5.8"], "pages": [168, 173], "algorithms": ["5.12", "5.13"]}},
        ],
    }
]

HEADER_PATTERNS = [r"^\d{1,3}$", r"^数据结构\s*（C$", r"^语言版）\s*（第3版）\s*(数据结构\s*（C)?$", r"^第$", r"^第?\d+章$", r"^树和二叉树(第)?$"]


def _sec(raw, pdf_page, level, chapter=5):
    return parse_outline_title(raw, pdf_page, level, chapter)


def _resolver():
    return TextbookTopics(
        SyllabusIndex.from_chapters(CH5),
        section_topics={"5.10": {"traversal-apps": [176, 178], "traversal-iterative": [179, 180]}},
        subsection_topics={"5.5.1": {"1": ["traversal-recursive", "traversal-iterative"], "2": ["traversal-rebuild"], "3": ["traversal-apps"]}},
        exercise_topics={"5.1": "traversal-apps", "5.3": "traversal-iterative"},
    )


# ---------------------------------------------------------------- 页码偏移 / 页眉页脚

def test_page_offset_and_header_strip():
    even = "138\n数据结构 （C\n语言版）  （第3版）  \n的；图 5.2（b）是以广义表的形式表示的。\n"
    odd = "139\n第\n5章 \n树和二叉树\n（10）层次 ：结点的层次从根开始定义。\n"
    chunks = chunk_pdf_pages([(150, even), (151, odd)], source="book.pdf", page_offset=12, strip_lines=HEADER_PATTERNS)
    assert [c.page for c in chunks] == [138, 139]
    assert chunks[0].text == "的；图 5.2（b）是以广义表的形式表示的。"
    assert chunks[1].text.startswith("（10）层次")
    assert all(c.kind == "textbook" for c in chunks)


def test_header_patterns_only_apply_in_header_footer_zone_and_margin_notes():
    body = [f"正文第 {i} 行，内容足够长足够长足够长足够长足够长足够长。" for i in range(10)]
    text = "\n".join(["145", *body[:5], "7", *body[5:], "中序遍历的 ", "递归算法", ""])
    lines = clean_page_lines(text, HEADER_PATTERNS, margin_notes=True)
    assert lines[0].startswith("正文第 0 行")
    assert "7" in lines  # 页中间的孤立数字（图里的结点编号）不当页码删
    assert lines[-1].startswith("正文第 9 行")  # 页尾空行前的页边注被删
    # 不开 margin_notes 时保留
    assert "递归算法" in clean_page_lines(text, HEADER_PATTERNS)


def test_superscript_and_subscript_rendering():
    # (文本, 字号, 基线 y, 位置未知)
    frags = [("满二叉树含有 2", 9.5, 100.0, False), ("k ", 5.5, 104.2, False), ("− 1 个结点；", 9.5, 100.0, False),
             ("第 i 层至多 2", 9.5, 80.0, False), ("i", 5.5, 84.2, False), (" ", 9.5, 80.0, False), ("− 1", 5.5, 84.2, False),
             (" 个；n", 9.5, 80.0, False), ("0", 5.5, 78.7, False), (" = n", 9.5, 80.0, False), ("2", 5.5, 78.7, False), (" + 1", 9.5, 80.0, False)]
    out = _render_scripts(frags)
    assert "2^k − 1 个结点" in out
    assert "2^(i − 1)" in out
    assert "n_0 = n_2 + 1" in out


# ---------------------------------------------------------------- 书签切小节

def test_outline_sections_split_pages_and_subheadings():
    sections = [
        _sec("第5章 树和二叉树", 149, 0),
        _sec("5.4.2　二叉树的存储结构", 158, 2),
        _sec("5.5　遍历二叉树和线索二叉树", 159, 1),
        _sec("5.5.1　遍历二叉树", 159, 2),
        _sec("5.5.2　线索二叉树", 166, 2),
    ]
    assert sections[0].label == "第5章 树和二叉树" and sections[3].number == "5.5.1" and sections[3].name == "遍历二叉树"
    p159 = "\n".join([
        "147", "第", "5章 ", "树和二叉树",
        "在不同的存储结构中，实现二叉树的操作方法也不同。",
        "5.5　遍历二叉树和线索二叉树",
        "在二叉树的一些应用中，常常要求在树中查找具有某种特征的结点。",
        "5.5.1　遍历二叉树",
        "1．遍历二叉树算法描述",
        "遍历二叉树是指按某条搜索路径巡访树中每个结点。",
        "算法 5.1　中序遍历的递归算法",
        "void InOrderTraverse(BiTree T)",
        "{// 中序遍历二叉树T 的递归算法",
        "}",
    ])
    p162 = "\n".join([
        "150", "数据结构 （C", "语言版）  （第3版）  ",
        "算法 5.2　中序遍历的非递归算法",
        "按上述算法，栈 S 的变化过程如图 5.12 所示。",
        "2．根据遍历序列确定二叉树",
        "由二叉树的先序序列和中序序列，能唯一地确定一棵二叉树。",
    ])
    chunks = chunk_pdf_pages(
        [(159, p159), (162, p162)], source="book.pdf", sections=sections, page_offset=12,
        strip_lines=HEADER_PATTERNS, title_prefix="教材", topic_of=_resolver(),
    )
    by_title = {}
    for c in chunks:
        by_title.setdefault(c.title, []).append(c)
    # 5.5 书签行之前的文字仍属上一小节 5.4.2
    assert by_title["教材 5.4.2 二叉树的存储结构"][0].text.startswith("在不同的存储结构中")
    assert by_title["教材 5.4.2 二叉树的存储结构"][0].topic_id == "binary-tree-storage"
    # 5.5 的导语没有知识点直接对应：取下属小节里页码覆盖本页的
    assert by_title["教材 5.5 遍历二叉树和线索二叉树"][0].topic_id == "traversal-recursive"
    c551 = by_title["教材 5.5.1 遍历二叉树"]
    first = c551[0]
    assert first.page == 147 and first.heading == "5.5.1 遍历二叉树 · 1．遍历二叉树算法描述"
    assert "5.1" in first.extra["algorithms"] and first.extra["section"] == "5.5.1" and first.extra["pdf_page"] == 159
    assert "void InOrderTraverse" in first.text and "5.5.1　遍历二叉树" not in first.text  # 书签标题行本身不进正文
    # 第 150 页：三级标题之前属"1．"且在算法 5.2 之下（→ 非递归），之后属"2．"（→ 由遍历序列确定二叉树）
    p150 = [c for c in c551 if c.page == 150]
    assert [c.topic_id for c in p150] == ["traversal-iterative", "traversal-rebuild"]
    assert p150[1].heading.endswith("2．根据遍历序列确定二叉树")
    assert len({c.id for c in chunks}) == len(chunks)


def test_chunks_respect_max_chars_and_merge_tiny_leads():
    sections = [_sec("第5章 树和二叉树", 149, 0), _sec("5.3　树和二叉树的抽象数据类型定义", 155, 1)]
    code_lines = ["　　InitBiTree(&T)", "　　　操作结果 ： 构造空二叉树T。"] * 40
    text = "\n".join(["5.3　树和二叉树的抽象数据类型定义", "基本操作P ：", *code_lines])
    chunks = chunk_pdf_pages([(155, text)], source="b.pdf", sections=sections, page_offset=12, max_chars=300, title_prefix="教材")
    assert all(len(c.text) <= 300 + 150 for c in chunks)
    assert chunks[0].text.startswith("基本操作P") and "InitBiTree" in chunks[0].text  # 7 个字的碎开头并进下一块


# ---------------------------------------------------------------- 知识点映射

def test_textbook_topic_mapping_rules():
    r = _resolver()
    s551 = _sec("5.5.1　遍历二叉树", 159, 2)
    # 多个知识点都含 5.5.1 且页码覆盖 149：取区间最窄的（非递归 [149,150] 比递归 [147,149] 窄）
    assert r(s551, "1．遍历二叉树算法描述", 149, set()) == "traversal-iterative"
    # 块里出现"算法 5.1"：只留 algorithms 命中的
    assert r(s551, "1．遍历二叉树算法描述", 149, {"5.1"}) == "traversal-recursive"
    assert r(s551, "1．遍历二叉树算法描述", 148, set()) == "traversal-recursive"
    # 三级标题细分
    assert r(s551, "2．根据遍历序列确定二叉树", 150, set()) == "traversal-rebuild"
    assert r(s551, "3．二叉树遍历算法的应用", 151, set()) == "traversal-apps"
    # 父节导语
    assert r(_sec("5.4　二叉树的性质和存储结构", 156, 1), None, 144, set()) == "binary-tree-props"
    # 上级节号写在 syllabus 里（并查集写的是 5.8），小节 5.8.2 也算命中
    assert r(_sec("5.8.2 并查集的实现及优化", 181, 2), None, 170, set()) == "union-find"
    # 没覆盖的小节 → section_topics 按页 → 章级
    s510 = _sec("5.10 LeetCode算法练习题", 188, 1)
    assert r(s510, None, 177, set()) == "traversal-apps"
    assert r(s510, None, 180, set()) == "traversal-iterative"
    assert r(s510, None, 179, {"练习题5.3"}) == "traversal-iterative"  # 练习题标记优先于页码
    assert r(_sec("5.11　小结", 192, 1), None, 180, set()) == "ch5"
    assert r(_sec("习题", 193, 1), "1．选择题", 181, set()) == "ch5"
    assert r(_sec("第5章 树和二叉树", 149, 0), None, 137, set()) == "ch5"


def test_load_syllabus_index_from_yaml(tmp_path):
    (tmp_path / "syllabus.yaml").write_text(yaml.safe_dump(CH5, allow_unicode=True), encoding="utf-8")
    idx = load_syllabus_index(tmp_path)
    assert idx.chapter_id(5) == "ch5" and idx.chapter_id(6) == "ch6"
    assert idx.by_algorithm("5.2") == "traversal-iterative"
    t = next(t for t in idx.topics if t.id == "traversal-recursive")
    assert t.pages == (147, 149) and t.sections == ["5.5.1"] and t.chapter == 5


# ---------------------------------------------------------------- 源代码 / 课件 / 汇总

def _make_sources(tmp_path):
    pack = tmp_path / "packs" / "ds"
    (pack / "docs").mkdir(parents=True)
    (pack / "syllabus.yaml").write_text(yaml.safe_dump(CH5, allow_unicode=True), encoding="utf-8")
    (pack / "docs" / "traversal-recursive.md").write_text(
        "# 5.5 遍历二叉树\n\n### 要点\n\n先序、中序、后序三种遍历。\n", encoding="utf-8"
    )
    code_dir = tmp_path / "ref" / "src" / "第5章"
    code_dir.mkdir(parents=True)
    (code_dir / "5.3 按照先序遍历的顺序建立二叉链表.cpp").write_bytes(
        "//算法5.3 按照先序遍历的顺序建立二叉链表\r\nvoid CreateBiTree(BiTree &T)\r\n{\t//按先序次序输入二叉树中结点的值\r\n}\r\n".encode("gbk")
    )
    (code_dir / "5.10 构造哈夫曼树.cpp").write_bytes("// 已经是 UTF-8 的文件\nint main(){}\n".encode("utf-8"))
    leet = tmp_path / "ref" / "leet" / "第5章-算法练习题"
    leet.mkdir(parents=True)
    (leet / "算法练习题5.3.cpp").write_bytes("int* largestValues(struct TreeNode* root, int* returnSize)\n{//寻找每层的最大值\n}\n".encode("gbk"))
    cfg = {
        "chapters": [5],
        "textbook": {"path": "ref/没有这本书.pdf", "title": "教材", "page_offset": 12},
        "slides": [{"path": "ref/没有.pptx", "title": "第5章课件", "chapter": 5, "topics": {}}],
        "code": {"dir": "ref/src", "encoding": "gbk"},
        "leetcode": {"dirs": ["ref/不存在", "ref/leet"], "encoding": "gbk", "topics": {"5.3": "traversal-iterative"},
                     "titles": {"5.3": "在每个树行中找最大值（LeetCode 515）"}},
    }
    (pack / "sources.yaml").write_text(yaml.safe_dump(cfg, allow_unicode=True), encoding="utf-8")
    return pack


def test_code_chunks_gbk_and_missing_files_skipped(tmp_path, caplog):
    pack = _make_sources(tmp_path)
    with caplog.at_level("WARNING", logger="wickmind.ingest"):
        chunks, files = build_source_chunks(pack, root=tmp_path)
    assert "没有这本书" in caplog.text and "课件不存在" in caplog.text  # 找不到就警告跳过
    by_title = {c.title: c for c in chunks}
    c53 = by_title["算法 5.3 按照先序遍历的顺序建立二叉链表"]
    assert c53.kind == "code" and c53.heading == "源代码" and c53.topic_id == "traversal-apps" and c53.page is None
    assert "按先序次序输入二叉树中结点的值" in c53.text and "\r" not in c53.text
    assert c53.extra["algorithms"] == ["5.3"]
    assert by_title["算法 5.10 构造哈夫曼树"].topic_id == "huffman-tree"
    assert "已经是 UTF-8" in by_title["算法 5.10 构造哈夫曼树"].text
    leet = by_title["算法练习题 5.3 在每个树行中找最大值（LeetCode 515）"]
    assert leet.topic_id == "traversal-iterative" and "寻找每层的最大值" in leet.text
    assert [c.title for c in chunks if c.kind == "code"][:2] == ["算法 5.3 按照先序遍历的顺序建立二叉链表", "算法 5.10 构造哈夫曼树"]
    assert len(files) == 3
    # 指定别的章：没有源代码
    assert build_source_chunks(pack, root=tmp_path, chapters=[6])[0] == []


def test_read_and_split_code(tmp_path):
    p = tmp_path / "a.cpp"
    p.write_bytes("// 中文注释\nint a;\n".encode("gbk"))
    assert read_source_code(p) == "// 中文注释\nint a;"
    funcs = [f"void f{i}()\n{{\n" + "    x++;\n" * 30 + "}" for i in range(6)]
    parts = split_code("\n\n".join(funcs), 500)
    assert len(parts) > 1 and all(len(x) <= 500 for x in parts)
    assert all(x.startswith("void f") for x in parts)  # 按函数切，不从函数中间断开


def test_pptx_slide_topics_and_superscripts(tmp_path):
    from pptx import Presentation
    from pptx.util import Inches

    prs = Presentation()
    for k in range(3):
        slide = prs.slides.add_slide(prs.slide_layouts[5])
        slide.shapes.title.text = f"第 {k + 1} 页标题"
        tf = slide.shapes.add_textbox(Inches(1), Inches(2), Inches(6), Inches(1)).text_frame
        para = tf.paragraphs[0]
        for text, baseline in (("深度为k的二叉树至多有2", None), ("k", "30000"), ("-1", "30000"), ("个结点，n", None), ("0", "-25000")):
            run = para.add_run()
            run.text = text
            if baseline:
                run.font._element.set("baseline", baseline)
    path = tmp_path / "ch5.pptx"
    prs.save(str(path))
    chunks = chunk_pptx(path, tmp_path, mark_scripts=True, title="第5章课件",
                        topic_of=lambda n: "binary-tree-props" if n >= 2 else "ch5")
    assert [c.page for c in chunks] == [1, 2, 3]
    assert [c.topic_id for c in chunks] == ["ch5", "binary-tree-props", "binary-tree-props"]
    assert all(c.kind == "slides" and c.title == "第5章课件" and c.heading == f"第 {c.page} 页" for c in chunks)
    assert "2^(k-1)个结点，n_0" in chunks[0].text
    # 不开 mark_scripts 时保持原行为（文字原样拼接）
    plain = chunk_pptx(path, tmp_path)
    assert "2k-1" in plain[0].text and plain[0].topic_id == "ch5" and plain[0].title == "ch5"


# ---------------------------------------------------------------- 出处文案 / kind 加权 / 索引

def _chunk(**kw):
    base = dict(id="x", source="s", topic_id="t", title="T", heading="H", text="正文")
    base.update(kw)
    return Chunk(**base)


def test_format_references_and_citation_kind():
    hits = [
        Hit(_chunk(title="教材 5.5.1 遍历二叉树", heading="5.5.1 遍历二叉树 · 1．遍历二叉树算法描述", page=148, kind="textbook"), 0.6),
        Hit(_chunk(title="第5章课件", heading="第 40 页", page=40, kind="slides"), 0.5),
        Hit(_chunk(title="算法 5.3 按照先序遍历的顺序建立二叉链表", heading="源代码", kind="code"), 0.5),
        Hit(_chunk(title="5.5 遍历二叉树", heading="要点"), 0.4),
    ]
    refs = retriever.format_references(hits)
    assert "[1] 教材 5.5.1 遍历二叉树 · 第 148 页\n" in refs
    assert "[2] 第5章课件 · 第 40 页\n" in refs
    assert "[3] 算法 5.3 按照先序遍历的顺序建立二叉链表 · 源代码\n" in refs
    assert "[4] 《5.5 遍历二叉树》· 要点\n" in refs
    cit = retriever.to_citation(hits[0])
    assert cit["kind"] == "textbook" and cit["page"] == 148 and cit["title"] == "教材 5.5.1 遍历二叉树"
    assert {"source", "topic_id", "title", "heading", "page", "snippet", "score", "kind", "textbook_id"} == set(cit)
    assert cit["textbook_id"] is None  # sources.yaml 的教材块不属于 textbooks/ 里的某本教材
    assert retriever.to_citation(hits[3])["kind"] == "notes"


def test_kind_weighting_prefers_textbook_and_notes_over_slides():
    v = np.array([1.0, 0.0], dtype=np.float32)
    chunks = [
        _chunk(id="a", source="ppt", heading="第 1 页", page=1, kind="slides"),
        _chunk(id="b", source="pdf", heading="5.5.1", page=148, kind="textbook"),
        _chunk(id="c", source="md", heading="要点", kind="notes"),
    ]
    idx = VectorIndex(np.vstack([v, v, v]), chunks, {})
    hits = idx.search(v, top_k=3)
    assert [h.chunk.kind for h in hits][-1] == "slides"
    assert hits[-1].score < hits[0].score
    # 同一来源、同一 heading 但不同页的教材块不互相去重
    more = [_chunk(id=f"p{i}", source="pdf", heading="5.5.1 遍历二叉树", page=147 + i, kind="textbook") for i in range(3)]
    idx2 = VectorIndex(np.vstack([v, v, v]), more, {})
    assert len(idx2.search(v, top_k=3)) == 3


def test_old_index_without_kind_loads_as_notes(tmp_path, monkeypatch):
    monkeypatch.setattr("app.rag.index.DATA_DIR", tmp_path)
    d = tmp_path / "index" / "old"
    d.mkdir(parents=True)
    np.save(d / "vectors.npy", np.ones((1, 2), dtype=np.float32))
    old = {"id": "x", "source": "a.md", "topic_id": "t", "title": "T", "heading": "H", "text": "正文", "profile": None, "page": None, "extra": {}}
    (d / "chunks.json").write_text(json.dumps([old], ensure_ascii=False), encoding="utf-8")
    idx = VectorIndex.load("old")
    assert idx.chunks[0].kind == "notes"
    assert chunk_from_dict({**old, "kind": "code", "future_field": 1}).kind == "code"


def test_build_index_with_sources_and_text_based_reuse(tmp_path, monkeypatch):
    monkeypatch.setattr("app.rag.index.DATA_DIR", tmp_path / "data")
    pack_dir = _make_sources(tmp_path)
    pack = SimpleNamespace(id="ds", dir=pack_dir)
    calls = []

    def embed(texts):
        calls.append(len(texts))
        return np.vstack([np.eye(4, dtype=np.float32)[i % 4] for i in range(len(texts))])

    idx = build_index(pack, force=True, embed=embed, root=tmp_path)
    kinds = sorted(c.kind for c in idx.chunks)
    assert kinds == ["code", "code", "code", "notes"]
    assert idx.chunks[0].kind == "notes"  # docs/ 先切，sources 追加在后
    manifest = json.loads((tmp_path / "data" / "index" / "ds" / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["kinds"] == {"notes": 1, "code": 3} and manifest["chunks"] == 4
    assert calls == [4]
    # 第二次：文本没变，全部复用
    build_index(pack, embed=embed, root=tmp_path)
    assert calls == [4]
    # 改一份源代码：只重算这一块
    f = tmp_path / "ref" / "src" / "第5章" / "5.10 构造哈夫曼树.cpp"
    f.write_bytes("// 改过了\nint main(){return 0;}\n".encode("utf-8"))
    build_index(pack, embed=embed, root=tmp_path)
    assert calls == [4, 1]


# ---------------------------------------------------------------- P2-1：其余各章（多份课件、目录形式的源代码、英文开头的三级标题）

CH2_CH4 = [
    {
        "id": "ch2", "number": 2, "title": "线性表",
        "topics": [
            {"id": "seq-list", "book": {"sections": ["2.4"], "pages": [23, 29], "algorithms": ["2.1", "2.2"]},
             "ppt": {"file": "第2章 线性表.pptx", "slides": [[2, 3]]}},
            {"id": "linked-list", "book": {"sections": ["2.5.1", "2.5.2"], "pages": [29, 38], "algorithms": ["2.6"]},
             "ppt": {"file": "第2章 线性表.pptx", "slides": [[4, 4], [6, 6]]}},
        ],
    },
    {
        "id": "ch4", "number": 4, "title": "串、数组和广义表",
        "topics": [
            {"id": "string-bf", "book": {"sections": ["4.3.3"], "pages": [109, 112], "algorithms": ["4.1"]}},
            {"id": "string-kmp", "book": {"sections": ["4.3.3"], "pages": [112, 118], "algorithms": ["4.2", "4.3", "4.4"]}},
            {"id": "virus-detection", "book": {"sections": ["4.6"], "pages": [125, 126], "algorithms": ["4.5"]}},
        ],
    },
]


def _pptx(path, n):
    from pptx import Presentation

    prs = Presentation()
    for k in range(n):
        prs.slides.add_slide(prs.slide_layouts[5]).shapes.title.text = f"{path.stem} 第 {k + 1} 页"
    prs.save(str(path))


def test_multiple_slides_topics_from_syllabus_or_sources(tmp_path):
    """多份课件：写了 topics 的按 sources.yaml（第 5 章），没写的按 syllabus 的 ppt.slides（按文件名对上）；只入 chapters 里的章。"""
    pack = tmp_path / "packs" / "ds"
    pack.mkdir(parents=True)
    (pack / "syllabus.yaml").write_text(yaml.safe_dump(CH5 + CH2_CH4, allow_unicode=True), encoding="utf-8")
    ppt_dir = tmp_path / "ref" / "ppt"
    ppt_dir.mkdir(parents=True)
    _pptx(ppt_dir / "第2章 线性表.pptx", 7)
    _pptx(ppt_dir / "第5章 树和二叉树.pptx", 3)
    _pptx(ppt_dir / "第4章 串.pptx", 2)
    cfg = {
        "chapters": [2, 5],
        "slides": [
            {"path": "ref/ppt/第2章 线性表.pptx", "title": "第2章课件", "chapter": 2},
            {"path": "ref/ppt/第4章 串.pptx", "title": "第4章课件", "chapter": 4},
            {"path": "ref/ppt/第5章 树和二叉树.pptx", "title": "第5章课件", "chapter": 5,
             "topics": {"tree-basics": [2, 3]}},
        ],
    }
    (pack / "sources.yaml").write_text(yaml.safe_dump(cfg, allow_unicode=True), encoding="utf-8")
    chunks, files = build_source_chunks(pack, root=tmp_path)
    got = {(c.title, c.page): c.topic_id for c in chunks}
    assert [got[("第2章课件", p)] for p in range(1, 8)] == [
        "ch2", "seq-list", "seq-list", "linked-list", "ch2", "linked-list", "ch2"]
    assert [got[("第5章课件", p)] for p in range(1, 4)] == ["ch5", "tree-basics", "tree-basics"]
    assert not any(c.title == "第4章课件" for c in chunks)  # 第 4 章不在 chapters 里
    assert len(files) == 2
    # syllabus 侧的反查
    idx = load_syllabus_index(pack)
    assert idx.slide_topics("第2章 线性表.pptx") == {"seq-list": [(2, 3)], "linked-list": [(4, 4), (6, 6)]}
    assert idx.slide_topics("别的.pptx") == {}


def test_code_dir_per_algorithm_and_other_chapters(tmp_path):
    """第 4 章：文件名不带空格（"4.1BF算法.cpp"）；4.5 是一个目录（多份 .cpp + 数据 .txt）。"""
    pack = tmp_path / "packs" / "ds"
    pack.mkdir(parents=True)
    (pack / "syllabus.yaml").write_text(yaml.safe_dump(CH5 + CH2_CH4, allow_unicode=True), encoding="utf-8")
    d4 = tmp_path / "ref" / "src" / "第4章"
    (d4 / "4.5病毒感染检测").mkdir(parents=True)
    (d4 / "4.1BF算法.cpp").write_bytes("int Index_BF(){} // 朴素匹配\n".encode("gbk"))
    (d4 / "4.2KMP算法.cpp").write_bytes("int Index_KMP(){}\n".encode("gbk"))
    (d4 / "4.5病毒感染检测" / "BF_Algorithm.cpp").write_bytes("// 病毒 DNA 环状\nint main(){}\n".encode("gbk"))
    (d4 / "4.5病毒感染检测" / "Extend_KMP_Algorithm.cpp").write_bytes("int main(){}\n".encode("gbk"))
    (d4 / "4.5病毒感染检测" / "病毒感染检测输入数据.txt").write_bytes("3\nbaa bbaabbba\n".encode("gbk"))
    cfg = {"chapters": [4], "code": {"dir": "ref/src", "encoding": "gbk"}}
    (pack / "sources.yaml").write_text(yaml.safe_dump(cfg, allow_unicode=True), encoding="utf-8")
    chunks, files = build_source_chunks(pack, root=tmp_path)
    assert [(c.title, c.topic_id) for c in chunks] == [
        ("算法 4.1 BF算法", "string-bf"),
        ("算法 4.2 KMP算法", "string-kmp"),
        ("算法 4.5 病毒感染检测（BF_Algorithm）", "virus-detection"),
        ("算法 4.5 病毒感染检测（Extend_KMP_Algorithm）", "virus-detection"),
    ]
    assert "病毒 DNA 环状" in chunks[2].text and chunks[2].extra["algorithms"] == ["4.5"]
    assert not any(s.endswith(".txt") for s in files) and len(files) == 4
    assert len({c.id for c in chunks}) == len(chunks)


def test_latin_subheadings_and_exercises_in_other_chapters():
    """"2．KMP 算法"这种英文开头的三级标题也要识别；KMP 段落里提到"算法 4.1"时仍按三级标题挂 KMP；
    第 2 章 2.9 节的【算法练习题 2.4】按 leetcode.topics 挂知识点。"""
    resolver = TextbookTopics(
        SyllabusIndex.from_chapters(CH2_CH4),
        section_topics={"2.9": {"linked-list": [49, 49]}},
        subsection_topics={"4.3.3": {"1": ["string-bf"], "2": ["string-kmp"]}},
        exercise_topics={"2.1": "seq-list", "2.4": "linked-list"},
    )
    sections = [
        _sec("第2章 线性表", 31, 0, 2),
        _sec("2.9　LeetCode算法练习题", 61, 1, 2),
        _sec("第4章 串、数组和广义表", 117, 0, 4),
        _sec("4.3.3　串的模式匹配算法", 121, 2, 4),
    ]
    p121 = "\n".join([
        "4.3.3　串的模式匹配算法",
        "1．BF 算法",
        "最简单直观的模式匹配算法是BF（Brute-Force）算法，也称串匹配的朴素算法。",
        "算法 4.1　BF 算法",
        "2．KMP 算法",
        "根据 BF 算法（算法 4.1），例 4.1 在第一趟匹配后，i 不必回溯，只需使 j 回溯到第 3 个位置继续比较。",
    ])
    p61 = "\n".join([
        "2.9　LeetCode算法练习题",
        "为使本节各算法练习题中的算法描述部分所使用的链表存储结构与 LeetCode 官方一致，定义如下。",
        "【算法练习题 2.1】 LeetCode 26 删除有序数组中的重复项★",
        "给你一个升序排列的数组 nums，请你原地删除重复出现的元素。",
        "【算法练习题 2.4】LeetCode 142 环形链表 II ★★",
        "给定一个链表的头结点 head，返回链表开始入环的第一个结点。",
    ])
    chunks = chunk_pdf_pages(
        [(61, p61), (121, p121)], source="book.pdf", sections=sections, page_offset=12,
        title_prefix="教材", topic_of=resolver,
    )
    kmp = [c for c in chunks if c.page == 109]
    assert [c.topic_id for c in kmp] == ["string-bf", "string-kmp"]
    assert kmp[1].heading == "4.3.3 串的模式匹配算法 · 2．KMP 算法" and "4.1" in kmp[1].extra["algorithms"]
    leet = [c for c in chunks if c.page == 49]
    assert [c.topic_id for c in leet] == ["linked-list", "seq-list", "linked-list"]  # 导语按 section_topics
    assert leet[2].extra["exercises"] == ["2.4"]


def test_slide_title_placeholder_holding_a_table():
    """第 8 章课件有一页的标题占位符里放的是表格（PlaceholderGraphicFrame，没有 .text）：不能崩，表格文字照常抽出。"""
    from lxml import etree
    from pptx import Presentation
    from pptx.oxml.ns import qn
    from pptx.util import Inches

    from app.rag.chunker import _pptx_slide_text

    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    gf = slide.shapes.add_table(2, 2, Inches(1), Inches(1), Inches(4), Inches(1))
    gf.table.cell(0, 0).text = "排序方法"
    gf.table.cell(1, 0).text = "快速排序"
    etree.SubElement(gf._element.xpath("./p:nvGraphicFramePr/p:nvPr")[0], qn("p:ph"), type="title")
    slide.shapes.add_textbox(Inches(1), Inches(3), Inches(4), Inches(1)).text_frame.text = "稳定性比较"
    assert type(slide.shapes.title).__name__ == "PlaceholderGraphicFrame"
    assert _pptx_slide_text(slide) == "排序方法\n\n快速排序\n\n稳定性比较"
