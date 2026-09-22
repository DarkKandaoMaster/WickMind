import json

import numpy as np

from app.packs.loader import Pack, Profile, get_active_pack
from app.rag import retriever
from app.rag.chunker import _pptx_slide_text, chunk_file, chunk_markdown, chunk_pptx, iter_doc_files
from app.rag.index import VectorIndex
from app.rag.ingest import build_index


def test_docs_cover_every_topic_and_profile():
    pack = get_active_pack()
    docs_dir = pack.dir / "docs"
    files = {p.stem: p for p in iter_doc_files(docs_dir)}
    profile_ids = {p.id for p in pack.profiles}
    for ch in pack.chapters:
        for t in ch.topics:
            assert t.id in files, f"缺少文档 {t.id}.md"
            chunks = chunk_markdown(files[t.id], docs_dir)
            assert chunks, f"{t.id}.md 没切出块"
            assert chunks[0].title and chunks[0].topic_id == t.id
            want = set(t.profiles) or profile_ids
            got = {c.profile for c in chunks if c.profile}
            assert want <= got, f"{t.id}.md 缺少学段小节 {want - got}"
            assert got <= profile_ids, f"{t.id}.md 出现未知学段 {got - profile_ids}"
            for c in chunks:
                assert 0 < len(c.text) <= 1200
                assert c.heading


def _fake_embed(dim=8):
    """确定性的假向量：按文本哈希取种子，保证同一文本同一向量。"""

    def _one(t: str) -> np.ndarray:
        rng = np.random.default_rng(abs(hash(t)) % (2**32))
        v = rng.normal(size=dim)
        return v / np.linalg.norm(v)

    def embed(texts):
        return np.vstack([_one(t) for t in texts]).astype(np.float32)

    return embed, _one


def test_build_index_and_search(tmp_path, monkeypatch):
    monkeypatch.setattr("app.rag.index.DATA_DIR", tmp_path)
    pack = get_active_pack()
    embed, one = _fake_embed()
    idx = build_index(pack, force=True, embed=embed)
    assert len(idx) > 100
    assert (tmp_path / "index" / pack.id / "vectors.npy").exists()
    manifest = json.loads((tmp_path / "index" / pack.id / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["chunks"] == len(idx)

    # 增量：第二次全部复用，不再调用 embed
    calls = []

    def embed_counting(texts):
        calls.append(len(texts))
        return embed(texts)

    idx2 = build_index(pack, force=False, embed=embed_counting)
    assert calls == [] and len(idx2) == len(idx)

    # 用某个块自己的向量去查，应该命中它自己，且学段过滤生效
    target = next(c for c in idx.chunks if c.profile == pack.profiles[0].id)
    q = one(f"{target.title}｜{target.heading}\n{target.text}")
    hits = idx.search(q, profile_id=target.profile, top_k=3)
    assert hits and hits[0].chunk.id == target.id
    other = [p.id for p in pack.profiles if p.id != target.profile][0]
    hits_other = idx.search(q, profile_id=other, top_k=50)
    assert all(h.chunk.profile in (None, other) for h in hits_other)


def test_chat_emits_citations(client, fake_llm, monkeypatch):
    pack_id = client.get("/api/pack").json()["id"]
    pid = client.get("/api/pack").json()["default_profile"]
    s = client.post("/api/sessions", json={"profile_id": pid}).json()

    from app.rag.chunker import Chunk
    from app.rag.index import Hit

    async def fake_retrieve(pack, query, **kw):
        assert pack == pack_id and kw["profile_id"] == pid
        return [Hit(Chunk(id="x", source="sorting.md", topic_id="sorting", title="排序算法", heading="冒泡排序", text="相邻两两比较……", profile=pid), 0.8)]

    monkeypatch.setattr(retriever, "retrieve", fake_retrieve)
    r = client.post("/api/chat", json={"session_id": s["id"], "text": "冒泡排序是什么？"})
    evs = [json.loads(l[6:]) for l in r.text.splitlines() if l.startswith("data: ")]
    assert evs[0]["type"] == "citation" and evs[0]["citation"]["title"] == "排序算法"
    assert "参考资料" in fake_llm[-1]["instructions"] and "相邻两两比较" in fake_llm[-1]["instructions"]
    detail = client.get(f"/api/sessions/{s['id']}").json()
    assert detail["messages"][-1]["citations"][0]["heading"] == "冒泡排序"


def test_followup_query_carries_context(client, fake_llm, monkeypatch):
    """追问带上最近的用户话与上一轮引用标题；独立问题原样检索。"""
    pid = client.get("/api/pack").json()["default_profile"]
    s = client.post("/api/sessions", json={"profile_id": pid}).json()
    from app.rag.chunker import Chunk
    from app.rag.index import Hit

    queries = []

    async def fake_retrieve(pack, query, **kw):
        queries.append(query)
        return [Hit(Chunk(id="x", source="sorting.md", topic_id="sorting", title="排序算法", heading="冒泡排序", text="相邻两两比较", profile=pid), 0.8)]

    monkeypatch.setattr(retriever, "retrieve", fake_retrieve)
    client.post("/api/chat", json={"session_id": s["id"], "text": "冒泡排序是怎么把数字排好的？"})
    client.post("/api/chat", json={"session_id": s["id"], "text": "那它为什么慢？"})
    client.post("/api/chat", json={"session_id": s["id"], "text": "人工智能和机器学习有什么关系"})
    assert queries[0] == "冒泡排序是怎么把数字排好的？"
    assert queries[1] == "排序算法 冒泡排序是怎么把数字排好的？ 那它为什么慢？"
    assert queries[2] == "人工智能和机器学习有什么关系"


def _make_test_pptx(path):
    """现场生成一个 3 页小 pptx：第 1 页标题+正文+备注；第 2 页标题+表格；第 3 页空白。"""
    from pptx import Presentation
    from pptx.util import Inches

    prs = Presentation()

    # 第 1 页：标题 + 正文文本框 + 讲者备注
    slide1 = prs.slides.add_slide(prs.slide_layouts[1])  # 标题 + 内容
    slide1.shapes.title.text = "第一页标题"
    slide1.placeholders[1].text_frame.text = "第一页正文内容"
    slide1.notes_slide.notes_text_frame.text = "这是讲者备注文字"

    # 第 2 页：标题 + 表格
    slide2 = prs.slides.add_slide(prs.slide_layouts[5])  # 仅标题
    slide2.shapes.title.text = "第二页标题"
    table_shape = slide2.shapes.add_table(2, 2, Inches(1), Inches(2), Inches(4), Inches(1))
    table = table_shape.table
    table.cell(0, 0).text = "表头A"
    table.cell(0, 1).text = "表头B"
    table.cell(1, 0).text = "数据1"
    table.cell(1, 1).text = "数据2"

    # 第 3 页：完全空白
    prs.slides.add_slide(prs.slide_layouts[6])  # 空白版式

    prs.save(str(path))
    return path


def test_chunk_pptx_slides(tmp_path):
    pptx_path = _make_test_pptx(tmp_path / "slides.pptx")
    chunks = chunk_pptx(pptx_path, tmp_path)

    assert len(chunks) == 2  # 第 3 页空白被跳过

    c1, c2 = chunks
    assert c1.page == 1 and c1.heading == "第 1 页"
    assert c2.page == 2 and c2.heading == "第 2 页"

    assert "第一页标题" in c1.text
    assert "第一页正文内容" in c1.text
    assert "这是讲者备注文字" in c1.text

    assert "表头A" in c2.text and "数据1" in c2.text

    assert c1.profile is None and c2.profile is None
    assert c1.id != c2.id


def test_chunk_file_dispatches_pptx(tmp_path):
    pptx_path = _make_test_pptx(tmp_path / "slides.pptx")
    chunks = chunk_file(pptx_path, tmp_path)
    assert len(chunks) == 2
    assert all(c.source == "slides.pptx" for c in chunks)


def test_build_index_with_pptx_chunks(tmp_path, monkeypatch):
    """独立的临时课程包（md + pptx 混合），验证假 embed 建索引后 pptx 块能被检索到，且页码正确。"""
    monkeypatch.setattr("app.rag.index.DATA_DIR", tmp_path / "data")

    docs_dir = tmp_path / "pack" / "docs"
    docs_dir.mkdir(parents=True)
    (docs_dir / "note.md").write_text(
        "# 测试笔记\n\n### 小节\n这是一段用于测试的知识点正文。\n", encoding="utf-8"
    )
    _make_test_pptx(docs_dir / "slides.pptx")

    pack = Pack(
        id="tmp-test-pack",
        name="临时测试课程包",
        default_profile="p1",
        profiles=[Profile(id="p1", name="测试学段")],
        dir=tmp_path / "pack",
    )

    embed, one = _fake_embed()
    idx = build_index(pack, force=True, embed=embed)

    pptx_chunks = [c for c in idx.chunks if c.source == "slides.pptx"]
    assert len(pptx_chunks) == 2

    target = next(c for c in pptx_chunks if c.page == 1)
    q = one(f"{target.title}｜{target.heading}\n{target.text}")
    hits = idx.search(q, profile_id="p1", top_k=3)
    assert hits and hits[0].chunk.id == target.id
    assert hits[0].chunk.page == 1
    assert hits[0].chunk.source == "slides.pptx"


def test_iter_doc_files_skips_office_lock_files(tmp_path):
    """Word/PPT 打开时的 `~$xxx` 锁文件、LibreOffice 的 `.~lock.xxx#` 锁文件都不该被当成文档。"""
    (tmp_path / "note.md").write_text("# 标题\n\n正文\n", encoding="utf-8")
    (tmp_path / "~$a.pptx").write_bytes(b"lock")
    (tmp_path / ".~lock.note.md#").write_bytes(b"lock")

    names = {p.name for p in iter_doc_files(tmp_path)}
    assert "note.md" in names
    assert "~$a.pptx" not in names
    assert ".~lock.note.md#" not in names


def test_build_index_skips_broken_files(tmp_path, monkeypatch):
    """损坏/锁文件不该让整批 ingest 抛异常；跳过它们之后，正常文件仍然正常入库。"""
    monkeypatch.setattr("app.rag.index.DATA_DIR", tmp_path / "data")

    docs_dir = tmp_path / "pack" / "docs"
    docs_dir.mkdir(parents=True)
    (docs_dir / "note.md").write_text(
        "# 测试笔记\n\n### 小节\n这是一段用于测试的正常知识点正文。\n", encoding="utf-8"
    )
    (docs_dir / "~$a.pptx").write_bytes(b"office lock file junk")
    (docs_dir / "bad.pptx").write_bytes(b"this is not a real pptx, just random junk bytes")

    pack = Pack(
        id="tmp-broken-pack",
        name="临时坏文件课程包",
        default_profile="p1",
        profiles=[Profile(id="p1", name="测试学段")],
        dir=tmp_path / "pack",
    )

    embed, _ = _fake_embed()
    idx = build_index(pack, force=True, embed=embed)

    assert len(idx) > 0
    assert any(c.source == "note.md" for c in idx.chunks)
    assert all(c.source != "~$a.pptx" for c in idx.chunks)
    assert all(c.source != "bad.pptx" for c in idx.chunks)


def test_pptx_slide_text_extracts_group_shape_text(tmp_path):
    """GroupShape 内的文本框文字要被递归抽取，而不是整个 group 被跳过。"""
    from pptx import Presentation
    from pptx.util import Inches

    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])  # 空白版式
    tb = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(3), Inches(1))
    tb.text_frame.text = "分组内的文字"
    slide.shapes.add_group_shape([tb])

    text = _pptx_slide_text(slide)
    assert "分组内的文字" in text
