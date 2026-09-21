import json

import numpy as np

from app.packs.loader import get_active_pack
from app.rag import retriever
from app.rag.chunker import chunk_markdown, iter_doc_files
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
