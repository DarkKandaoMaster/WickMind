"""课件快速入库（scripts.ingest_slides）与随堂题草稿（scripts.live_drafts / live_import），课堂版方案 §G。

用 python-pptx 现生成小课件到 tmp；不联网：embedding 换成随机向量（只在写索引的用例里），
模型用 live_drafts --fake 或替换 live.service._model；索引目录用 monkeypatch 指到 tmp。
"""

from __future__ import annotations

import json

import numpy as np
import pytest
import yaml

from app.rag import index as rag_index
from app.rag.chunker import Chunk
from app.rag.retriever import reference_label
from app.rag.sources import SyllabusIndex
from app.packs.loader import get_active_pack
from scripts import ingest_slides as ing
from scripts import live_drafts as drafts
from scripts import live_import as imp

SLIDES = [
    ("5.1 树的定义和基本术语", "树是 n（n≥0）个结点的有限集。结点拥有的子树数称为结点的度，度为 0 的结点称为叶子。", ""),
    ("遍历二叉树", "先序遍历：访问根结点，先序遍历左子树，先序遍历右子树。中序遍历与后序遍历只是访问根的时机不同。", ""),
    ("小结", "本章要点回顾。", "带教材。"),
]


def make_pptx(path, slides=SLIDES):
    from pptx import Presentation

    prs = Presentation()
    for title, body, notes in slides:
        s = prs.slides.add_slide(prs.slide_layouts[1])
        s.shapes.title.text = title
        s.placeholders[1].text = body
        if notes:
            s.notes_slide.notes_text_frame.text = notes
    prs.save(str(path))
    return path


@pytest.fixture
def pptx(tmp_path):
    return make_pptx(tmp_path / "本次课.pptx")


@pytest.fixture
def tmp_index(tmp_path, monkeypatch):
    d = tmp_path / "data"
    monkeypatch.setattr(rag_index, "DATA_DIR", d)
    return d


def fake_embed(calls: list):
    rng = np.random.default_rng(0)

    def _embed(texts):
        calls.append(list(texts))
        v = rng.normal(size=(len(texts), 8)).astype(np.float32)
        return v / np.linalg.norm(v, axis=1, keepdims=True)

    return _embed


# ---------------------------------------------------------------- 读课件 / 切块 / 知识点
def test_slide_pages_reads_title_body_notes(pptx):
    pages = ing.slide_pages(pptx)
    assert [p.page for p in pages] == [1, 2, 3]
    assert pages[0].head == "5.1 树的定义和基本术语"
    assert "结点的度" in pages[0].text
    assert "讲者备注：带教材。" in pages[2].text


def test_dry_run_chunks_and_topics(pptx, tmp_index, capsys):
    res = ing.run(["--pptx", str(pptx), "--title", "本次课课件", "--chapter", "5", "--dry-run"])
    chunks = res["chunks"]
    assert [c.id for c in chunks] == ["slides:本次课课件:1", "slides:本次课课件:2", "slides:本次课课件:3"]
    assert all(c.kind == "slides" and c.title == "本次课课件" for c in chunks)
    assert [c.page for c in chunks] == [1, 2, 3]
    assert [c.heading for c in chunks] == ["第 1 页", "第 2 页", "第 3 页"]
    # 第 1 页行首小节号 5.1 → mini-ds 的 tree-basics（sections 5.1.1 / 5.1.2）；其余没有参考课件 → 章级 ch5
    assert [c.topic_id for c in chunks] == ["tree-basics", "ch5", "ch5"]
    assert [t.method for t in res["topics"]] == ["section", "chapter", "chapter"]
    assert reference_label(chunks[1]) == "本次课课件 · 第 2 页"
    out = capsys.readouterr().out
    assert "dry-run" in out and "共 3 页，3 块" in out and "tree-basics" in out
    assert not (tmp_index / "index").exists()  # dry-run 不写索引


def test_dry_run_without_chapter_has_no_topic(pptx, tmp_index):
    res = ing.run(["--pptx", str(pptx), "--title", "课件", "--dry-run"])
    assert {c.topic_id for c in res["chunks"]} == {""}


def test_section_number_only_at_line_start():
    idx = SyllabusIndex.from_chapters([{"id": "ch5", "number": 5, "topics": [
        {"id": "binary-tree-def", "book": {"sections": ["5.2.1"]}},
        {"id": "traversal-iterative", "book": {"sections": ["5.5.1"]}},
    ]}])
    assert ing._section_topic("5.2 二叉树的定义", 5, idx) == "binary-tree-def"
    assert ing._section_topic("中序遍历非递归算法（算法5.2）", 5, idx) is None
    assert ing._section_topic("【算法练习题 5.2】LeetCode 113", 5, idx) is None
    assert ing._section_topic("6.2 图的定义", 5, idx) is None


def test_map_topics_by_reference_similarity_and_smoothing():
    idx = SyllabusIndex.from_chapters([{"id": "ch5", "number": 5, "topics": [{"id": "huffman-tree"}, {"id": "union-find"}]}])
    huff = "哈夫曼树的构造：在森林中选取两棵根结点权值最小的树作为左右子树构造一棵新的二叉树"
    uf = "并查集的查找与合并：每个集合用一棵树表示，根结点作为集合的代表元素"
    refs = [
        ing.RefSlide("第5章课件", 95, "huffman-tree", rag_index.lexical_terms(huff)),
        ing.RefSlide("第5章课件", 120, "union-find", rag_index.lexical_terms(uf)),
    ]
    pages = [
        ing.SlidePage(1, huff + "（老师改了几个字）"),
        ing.SlidePage(2, "例题"),                       # 太短，不比相似度 → 前后都是哈夫曼树 → 平滑
        ing.SlidePage(3, huff),
        ing.SlidePage(4, "完全无关的一页：课程安排与考核方式说明，期末占百分之六十"),
        ing.SlidePage(5, uf),
    ]
    got = ing.map_topics(pages, 5, idx, refs)
    assert [(t.topic, t.method) for t in got] == [
        ("huffman-tree", "match"), ("huffman-tree", "smooth"), ("huffman-tree", "match"),
        ("ch5", "chapter"), ("union-find", "match"),
    ]
    assert got[0].ref == "第5章课件 p95" and 0.6 < got[0].score < 1.0


# ---------------------------------------------------------------- 写索引（增量）
def _seed_index(pack_id: str, dim: int = 8) -> list[Chunk]:
    old = [Chunk(id=f"old{i}", source="x.md", topic_id="tree-basics", title="讲义", heading=f"h{i}", text=f"旧块 {i}")
           for i in range(2)]
    v = np.eye(2, dim, dtype=np.float32)
    from app.config import get_settings

    rag_index.VectorIndex.save(pack_id, v, old, {"pack": pack_id, "model": get_settings().models.embedding, "files": {"x.md": "1"}})
    return old


def test_write_index_incremental(pptx, tmp_path, tmp_index):
    pack = get_active_pack()
    _seed_index(pack.id)
    calls: list = []
    embed = fake_embed(calls)

    res = ing.run(["--pptx", str(pptx), "--title", "本次课课件", "--chapter", "5"], embed=embed)
    st = res["stats"]
    assert (st.total, st.kept, st.replaced, st.reused, st.embedded) == (5, 2, 0, 0, 3)
    idx = rag_index.VectorIndex.load(pack.id)
    assert [c.id for c in idx.chunks][:2] == ["old0", "old1"]
    assert idx.vectors.shape == (5, 8)
    assert np.allclose(idx.vectors[:2], np.eye(2, 8))  # 旧向量原样保留
    assert idx.manifest["adhoc_slides"]["本次课课件"]["chunks"] == 3
    assert idx.manifest["files"] == {"x.md": "1"} and idx.manifest["kinds"] == {"notes": 2, "slides": 3}
    assert idx.chunks[2].extra["adhoc_slides"] == "本次课课件"

    # 同一份课件再跑：同 id 同文本全部复用，不调 embedding
    calls.clear()
    st = ing.run(["--pptx", str(pptx), "--title", "本次课课件", "--chapter", "5"], embed=embed)["stats"]
    assert (st.total, st.replaced, st.reused, st.embedded) == (5, 3, 3, 0)
    assert calls == []

    # 改一页、删一页：只重算改了的那页，删掉的页从索引里消失
    changed = [SLIDES[0], (SLIDES[1][0], SLIDES[1][1] + "层次遍历借助队列。", "")]
    make_pptx(pptx, changed)
    st = ing.run(["--pptx", str(pptx), "--title", "本次课课件", "--chapter", "5"], embed=embed)["stats"]
    assert (st.total, st.replaced, st.reused, st.embedded) == (4, 3, 1, 1)
    assert len(calls) == 1 and "层次遍历借助队列" in calls[0][0]
    idx = rag_index.VectorIndex.load(pack.id)
    assert [c.id for c in idx.chunks] == ["old0", "old1", "slides:本次课课件:1", "slides:本次课课件:2"]

    # --force：这份课件全部重新向量化，其它块不动
    calls.clear()
    st = ing.run(["--pptx", str(pptx), "--title", "本次课课件", "--force"], embed=embed)["stats"]
    assert (st.kept, st.reused, st.embedded) == (2, 0, 2)


def test_write_index_creates_new_when_missing(pptx, tmp_index):
    pack = get_active_pack()
    st = ing.run(["--pptx", str(pptx), "--title", "课件"], embed=fake_embed([]))["stats"]
    assert (st.total, st.kept, st.embedded) == (3, 0, 3)
    idx = rag_index.VectorIndex.load(pack.id)
    assert idx.manifest["dim"] == 8 and len(idx) == 3


# ---------------------------------------------------------------- 随堂题草稿
def test_live_drafts_groups_dry_run(pptx, capsys):
    pages = ing.slide_pages(pptx)
    gs = drafts.make_groups(pages, 2, (1, 3))
    assert [(g.start, g.end, len(g.pages)) for g in gs] == [(1, 2, 2), (3, 3, 1)]
    assert ing.parse_pages("2-29", 10) == (2, 10)
    assert ing.parse_pages(None, 10) == (1, 10)

    res = drafts.run(["--pptx", str(pptx), "--every", "2", "--pages", "1-3", "--chapter", "5", "--dry-run"])
    assert [(g.start, g.end) for g in res["groups"]] == [(1, 2), (3, 3)]
    assert res["groups"][0].topic == "tree-basics"
    assert [(g.start, g.end) for g in res["todo"]] == [(1, 2)]  # 第 3 页文字太少，跳过
    out = capsys.readouterr().out
    assert "→ 2 组" in out and "dry-run" in out and "跳过" in out
    ctx = drafts.group_context(res["groups"][0], "本次课课件")
    assert ctx.startswith("本次课课件第 1～2 页：") and "【第 2 页】" in ctx


def test_live_drafts_uses_live_service_model(pptx, tmp_path, monkeypatch):
    from app.live import service as live_service

    seen: list[dict] = []

    async def _fake(kind, *, instructions, input):
        seen.append({"kind": kind, "instructions": instructions, "input": input})
        if len(seen) == 1:
            return "不是 JSON"  # 第一次不合格 → 重试
        return json.dumps({"kind": "choice", "stem": "结点拥有的子树数称为？", "options": ["深度", "度", "层次", "叶子"],
                           "answer": "度", "explanation": "定义。", "book_page": 138}, ensure_ascii=False)

    monkeypatch.setattr(live_service, "_model", _fake)
    out = tmp_path / "drafts.yaml"
    res = drafts.run(["--pptx", str(pptx), "--every", "5", "--chapter", "5", "--out", str(out)])
    assert len(res["drafts"]) == 1 and len(seen) == 2
    assert seen[0]["kind"] == "question" and "【第 1 页】" in seen[0]["instructions"]
    assert "本节：5.1" in seen[0]["instructions"]  # --chapter 推出的知识点要点进了上下文
    items = yaml.safe_load(out.read_text(encoding="utf-8"))
    assert items == [{"kind": "choice", "stem": "结点拥有的子树数称为？", "options": ["深度", "度", "层次", "叶子"],
                      "answer": "B", "explanation": "定义。", "book_page": 138, "source": "ai", "slides": [1, 3]}]


def test_live_import_http_and_validation(pptx, tmp_path, teacher_client, capsys):
    out = tmp_path / "drafts.yaml"
    drafts.run(["--pptx", str(pptx), "--every", "1", "--pages", "1-2", "--fake", "--out", str(out)])
    items = imp.load_items(out)
    assert len(items) == 2 and items[0]["kind"] == "truefalse" and items[0]["slides"] == [1, 1]
    assert imp.run(["--file", str(out), "--dry-run"]) == 0

    bad = tmp_path / "bad.yaml"
    bad.write_text(yaml.safe_dump([{"kind": "choice", "stem": "x", "options": ["1", "2"], "answer": "C"}]), encoding="utf-8")
    assert imp.run(["--file", str(bad), "--dry-run"]) == 1

    lv = teacher_client.post("/api/live", json={"class_id": teacher_client.class_id, "title": "导入测试"}).json()
    ids, failed = imp.import_http(teacher_client, lv["id"], items + imp.load_items(bad))
    assert len(ids) == 2 and failed == 1
    got = teacher_client.get(f"/api/live/{lv['id']}").json()
    assert [q["id"] for q in got["questions"]] == ids
    assert all(q["status"] == "draft" and q["source"] == "ai" for q in got["questions"])
    assert "HTTP 422" in capsys.readouterr().out


def test_live_import_db_mode(teacher_client):
    from app.db import base as dbbase

    lv = teacher_client.post("/api/live", json={"class_id": teacher_client.class_id}).json()
    items = [{"kind": "fill", "stem": "深度为 4 的满二叉树有几个结点？", "answer": 15, "slides": [22, 26]}]
    with dbbase.get_session_factory()() as db:
        ids, failed = imp.import_db(db, lv["id"], items)
    assert len(ids) == 1 and failed == 0
    q = teacher_client.get(f"/api/live/{lv['id']}").json()["questions"][0]
    assert (q["kind"], q["answer"], q["source"], q["status"]) == ("fill", "15", "ai", "draft")
