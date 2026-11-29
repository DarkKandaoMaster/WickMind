"""教材层：目录接口、教材进度、上课会话的教材位置与出处、预制动画直出、教材 PDF 入库与检索过滤（mini-k12）。"""

from __future__ import annotations

import json

import numpy as np
import pytest

from app.db import base as dbbase
from app.db.models import ChatSession, Mastery
from app.packs.loader import get_pack
from app.rag.chunker import Chunk
from app.rag.index import Hit, VectorIndex
from tests import authutil


def _events(resp):
    return [json.loads(line[len("data: "):]) for line in resp.text.splitlines() if line.startswith("data: ")]


def _junior(c, name="初中同学"):
    """注册一个初中（mini-k12 / k2，默认教材 tb-junior）的账号。"""
    return authutil.register_ok(c, name, stage_id="junior")


# ---------------------------------------------------------------- 目录接口
def test_textbook_detail_api(anon_client):
    r = anon_client.get("/api/pack/mini-k12/textbooks/tb-primary")  # 免登录
    assert r.status_code == 200
    tb = r.json()
    assert (tb["id"], tb["short"], tb["volume"], tb["profile"], tb["stage"]) == ("tb-primary", "教学指南", "三年级", "k1", "primary")
    assert (tb["units"] if isinstance(tb["units"], int) else len(tb["units"])) == 2
    u2 = tb["units"][1]
    assert u2["number"] == "" and [ls["number"] for ls in u2["lessons"]] == ["项目一", "第4课"]
    l3 = u2["lessons"][0]
    assert l3["mapped"] is False and l3["topics"] == []
    l2 = tb["units"][0]["lessons"][1]
    assert l2["mapped"] and l2["topics"] == [{"id": "ai-around-us", "title": "身边的人工智能"},
                                               {"id": "image-recognition", "title": "图像识别"}]
    assert "pdf" not in tb
    assert anon_client.get("/api/pack/mini-k12/textbooks/nope").status_code == 404
    assert anon_client.get("/api/pack/nope/textbooks/tb-primary").status_code == 404


def test_learner_textbook_progress(anon_client):
    u = _junior(anon_client)
    with dbbase.get_session_factory()() as db:
        db.add(Mastery(user_id=u["id"], pack_id="mini-k12", profile_id="k2", topic_id="what-is-ai", score=0.9, attempts=2))
        db.add(Mastery(user_id=u["id"], pack_id="mini-k12", profile_id="k2", topic_id="sorting", score=0.3, attempts=1))
        db.commit()
    # 不带参数：课程包 / 学段 / 教材都取账号的
    data = anon_client.get("/api/learner/textbook").json()
    assert data["pack_id"] == "mini-k12" and data["profile_id"] == "k2" and data["textbook"]["id"] == "tb-junior"
    lessons = {ls["id"]: ls for u_ in data["units"] for ls in u_["lessons"]}
    assert lessons["u1-1"]["status"] == "mastered" and lessons["u1-1"]["mastery"] == 0.9
    assert lessons["u2-1"]["status"] == "learning" and lessons["u2-1"]["mastery"] == 0.15  # (0 + 0.3) / 2
    assert lessons["u2-2"]["status"] == "new" and lessons["u2-3"]["status"] == "unmapped" and lessons["u2-3"]["mastery"] is None
    totals = {k: v for k, v in data["totals"].items() if k not in ("stars", "stars_max")}  # 星星见 test_scenes
    assert totals == {"lessons": 5, "mapped": 4, "mastered": 1, "learning": 1, "new": 2, "unmapped": 1}
    # 指定别的教材 / 不属于该学段的教材
    assert anon_client.get("/api/learner/textbook", params={"textbook_id": "tb-junior-b"}).json()["textbook"]["id"] == "tb-junior-b"
    assert anon_client.get("/api/learner/textbook", params={"textbook_id": "tb-primary"}).status_code == 404
    k1 = anon_client.get("/api/learner/textbook", params={"profile_id": "k1"}).json()
    assert k1["textbook"]["id"] == "tb-primary"  # 账号的教材不属于 k1 → 取 k1 的第一本


# ---------------------------------------------------------------- 会话带教材
def test_session_create_with_textbook_and_breadcrumbs(anon_client):
    _junior(anon_client)
    s = anon_client.post("/api/sessions", json={"topic_id": "sorting"}).json()
    assert (s["pack_id"], s["profile_id"], s["textbook_id"], s["lesson_id"]) == ("mini-k12", "k2", "tb-junior", None)
    s2 = anon_client.post("/api/sessions", json={"topic_id": "sorting", "lesson_id": "u2-1"}).json()
    assert s2["id"] == s["id"] and s2["lesson_id"] == "u2-1"  # 幂等，只更新面包屑
    assert anon_client.post("/api/sessions", json={"topic_id": "sorting", "lesson_id": "nope"}).status_code == 400
    assert anon_client.post("/api/sessions", json={"topic_id": "sorting", "textbook_id": "tb-primary"}).status_code == 400
    # 换个学段（同一课程包）：另一个上课会话
    s3 = anon_client.post("/api/sessions", json={"profile_id": "k1", "topic_id": "sorting"}).json()
    assert s3["id"] != s["id"] and s3["profile_id"] == "k1" and s3["textbook_id"] is None
    # k1 看不到 ai-history
    assert anon_client.post("/api/sessions", json={"profile_id": "k1", "topic_id": "ai-history"}).status_code == 400
    detail = anon_client.get(f"/api/sessions/{s['id']}").json()
    assert detail["lesson"]["topic"]["number"] == "2.2" and detail["textbook_id"] == "tb-junior"


def test_lesson_textbook_position_and_citation(anon_client, fake_llm):
    _junior(anon_client)
    s = anon_client.post("/api/sessions", json={"topic_id": "sorting", "lesson_id": "u2-1"}).json()
    evs = _events(anon_client.post("/api/chat", json={"session_id": s["id"], "text": None}))
    cits = [e["citation"] for e in evs if e["type"] == "citation"]
    tb = [c for c in cits if c["kind"] == "textbook"]
    assert len(tb) == 1
    c = tb[0]
    assert (c["textbook"], c["lesson"], c["page"], c["textbook_id"], c["lesson_id"]) == ("测试版 选必 4", "2.1 算法与排序", 21, "tb-junior", "u2-1")
    assert c["title"] == "测试版 选必 4" and c["heading"] == "2.1 算法与排序" and c["topic_id"] == "sorting"
    assert "本课在教材的位置" in fake_llm[-1]["instructions"]
    assert "测试版 选择性必修 4《人工智能初步》 · 第2章 算法基础 · 2.1 算法与排序 · 第 21 页" in fake_llm[-1]["instructions"]
    # 引用存进消息，历史里也看得到
    detail = anon_client.get(f"/api/sessions/{s['id']}").json()
    assert any(c.get("kind") == "textbook" for m in detail["messages"] for c in (m["citations"] or []))


def test_textbook_page_prefers_rag_hit(anon_client, fake_llm, monkeypatch):
    _junior(anon_client)
    s = anon_client.post("/api/sessions", json={"topic_id": "sorting"}).json()  # 没给课：按本节知识点找到 u2-1
    seen = {}

    async def fake_retrieve(pack_id, query, **kw):
        seen.update(kw)
        chunk = Chunk(id="x", source="b.pdf", topic_id="sorting", title="测试版 选必 4 2.1 算法与排序", heading="2.1",
                      text="冒泡排序……", profile="k2", page=24, kind="textbook", textbook_id="tb-junior")
        other = Chunk(id="y", source="c.pdf", topic_id="sorting", title="别的书", heading="1", text="……",
                      page=99, kind="textbook", textbook_id="tb-other")
        return [Hit(other, 0.9), Hit(chunk, 0.42)]

    monkeypatch.setattr("app.agent.orchestrator.retriever.retrieve", fake_retrieve)
    evs = _events(anon_client.post("/api/chat", json={"session_id": s["id"], "text": "冒泡排序怎么比较？"}))
    tb = [e["citation"] for e in evs if e["type"] == "citation" and e["citation"].get("textbook")]
    assert tb and tb[0]["page"] == 24 and tb[0]["lesson"] == "2.1 算法与排序"
    assert any(e["type"] == "citation" and e["citation"]["score"] == 0.42 for e in evs)
    assert seen.get("textbook_id") == "tb-junior"  # 检索带上了会话的教材


@pytest.mark.parametrize(
    ("book_score", "textbook_id", "lesson_id", "page", "expected"),
    [
        (0.5999, "tb-junior", "u2-1", 24, False),
        (0.60, "tb-junior", "u2-1", 24, True),
        (0.60, "tb-junior", None, 24, True),
        (0.70, "tb-junior", "u2-1", 30, False),
        (0.70, "tb-junior", "u2-1", None, False),
        (0.70, "tb-other", "u2-1", 24, False),
    ],
)
def test_free_chat_textbook_citation_and_hint_threshold(
    anon_client, fake_llm, monkeypatch, book_score, textbook_id, lesson_id, page, expected,
):
    _junior(anon_client)
    s = anon_client.post("/api/sessions", json={}).json()
    assert s["textbook_id"] == "tb-junior" and s["topic_id"] is None
    notes = Chunk(id="n", source="sorting.md", topic_id="sorting", title="排序", heading="要点", text="排序讲义")
    book = Chunk(id="b", source="b.pdf", topic_id="sorting", title="算法与排序", heading="2.1",
                 text="教材片段正文", page=page, kind="textbook", textbook_id=textbook_id,
                 extra={"lesson_id": lesson_id} if lesson_id else {})

    async def fake_retrieve(*args, **kwargs):
        return [Hit(notes, 0.80), Hit(book, book_score)]

    monkeypatch.setattr("app.agent.orchestrator.retriever.retrieve", fake_retrieve)
    evs = _events(anon_client.post("/api/chat", json={"session_id": s["id"], "text": "这个问题怎么理解？"}))
    citations = [e["citation"] for e in evs if e["type"] == "citation"]
    hints = [(e["topic"]["id"], e["textbook_id"], e["lesson_id"]) for e in evs if e["type"] == "lesson_hint"]
    instructions = fake_llm[-1]["instructions"]
    assert citations[0]["kind"] == "notes" and "排序讲义" in instructions
    assert ("教材片段正文" in instructions) == expected
    assert [c["page"] for c in citations if c["source"] == "b.pdf"] == ([page] if expected else [])
    assert [c["page"] for c in citations if c.get("textbook")] == ([page] if expected else [])
    assert hints == ([("sorting", "tb-junior", "u2-1")] if expected else [])
    assert ("本课在教材的位置" in instructions) == expected


@pytest.mark.parametrize(("page", "expected_lesson"), [(38, "u2-3"), (44, None)])
def test_free_chat_uses_the_matched_lesson_and_rejects_appendix(
    anon_client, fake_llm, monkeypatch, page, expected_lesson,
):
    _junior(anon_client)
    textbook = get_pack("mini-k12").textbook("tb-junior")
    _, later_lesson = textbook.lesson("u2-3")
    monkeypatch.setattr(later_lesson, "pages", [36, 40])
    monkeypatch.setattr(later_lesson, "topics", ["sorting"])
    old = anon_client.post("/api/sessions", json={"topic_id": "sorting", "lesson_id": "u2-1"}).json()
    assert old["lesson_id"] == "u2-1"
    s = anon_client.post("/api/sessions", json={}).json()
    notes = Chunk(id="n", source="ai.md", topic_id="what-is-ai", title="AI", heading="要点", text="人工智能讲义")
    weaker = Chunk(id="b1", source="b.pdf", topic_id="sorting", title="算法与排序", heading="2.1",
                   text="另一课的教材片段", page=24, kind="textbook", textbook_id=textbook.id,
                   extra={"lesson_id": "u2-1"})
    best = Chunk(id="b2", source="b.pdf", topic_id="sorting", title=later_lesson.title, heading=later_lesson.title,
                 text="最高分教材片段", page=page, kind="textbook", textbook_id=textbook.id,
                 extra={"lesson_id": later_lesson.id})

    async def fake_retrieve(*args, **kwargs):
        return [Hit(notes, 0.80), Hit(best, 0.76), Hit(weaker, 0.603)]

    monkeypatch.setattr("app.agent.orchestrator.retriever.retrieve", fake_retrieve)
    evs = _events(anon_client.post("/api/chat", json={"session_id": s["id"], "text": "这是什么意思？"}))
    citations = [e["citation"] for e in evs if e["type"] == "citation"]
    hints = [e for e in evs if e["type"] == "lesson_hint"]
    assert "另一课的教材片段" not in fake_llm[-1]["instructions"]
    if expected_lesson:
        assert [(c["lesson_id"], c["page"]) for c in citations if c.get("textbook")] == [(expected_lesson, page)]
        assert [(e["lesson_id"], e["topic"]["id"], e["session_id"]) for e in hints] == [
            (expected_lesson, "sorting", None),
        ]
    else:
        assert [c["kind"] for c in citations] == ["notes"]
        assert not hints and "最高分教材片段" not in fake_llm[-1]["instructions"]


def test_no_textbook_citation_without_textbook(client, fake_llm):
    s = client.post("/api/sessions", json={"topic_id": "traversal-recursive"}).json()
    assert s["textbook_id"] is None
    evs = _events(client.post("/api/chat", json={"session_id": s["id"], "text": None}))
    assert not any(e["type"] == "citation" and e["citation"].get("kind") == "textbook" for e in evs)
    assert "本课在教材的位置" not in fake_llm[-1]["instructions"]


# ---------------------------------------------------------------- 预制动画直出
def test_prebuilt_demo_is_sent_without_model_tools(anon_client, fake_llm):
    _junior(anon_client)
    s = anon_client.post("/api/sessions", json={"topic_id": "sorting"}).json()
    anon_client.post("/api/chat", json={"session_id": s["id"], "text": None})  # 开场 = 讲一讲
    evs = _events(anon_client.post("/api/chat", json={"session_id": s["id"], "text": "好的，继续"}))
    arts = [e["artifact"] for e in evs if e["type"] == "artifact"]
    assert len(arts) == 1
    a = arts[0]
    assert a["kind"] == "html" and a["title"] == "冒泡排序动画" and "widget-config" in a["html"]
    assert a["meta"]["auto"] is True and a["meta"]["prebuilt"] == "animations/sorting.html" and a["meta"]["modality"] == "animation"
    assert "冒泡排序" in a["meta"]["brief"]
    # 共享播放器 WMPlayer 内联到占位处（自动讲解、控件条、字幕都交给它），没有旧的"开始"按钮
    assert a["html"].count('data-wm-player="1"') == 1 and "<!--WM_PLAYER-->" not in a["html"]
    assert 'id="main-btn"' not in a["html"] and ">开始<" not in a["html"]
    assert fake_llm[-1].get("tools") is None  # 直出这一轮不给模型工具
    lesson = [e for e in evs if e["type"] == "lesson"][-1]
    assert lesson["current"]["kind"] == "game"  # 演示步骤已完成


def test_k12_prebuilt_animations_use_player():
    """真实课程包 k12-ai 的 4 段预制动画：WMPlayer 占位、无旧播放控件、播完发 animation_finished；内联后播放器只一份。"""
    import json
    import re
    from pathlib import Path

    from app.agent.generators.player import PLACEHOLDER, inject_player

    files = sorted((Path(__file__).resolve().parents[2] / "packs" / "k12-ai" / "prebuilt" / "animations").glob("*.html"))
    assert len(files) == 4
    for f in files:
        src = f.read_text(encoding="utf-8")
        cfg = json.loads(re.search(r'id="widget-config">(.*?)</script>', src, re.S).group(1))
        assert cfg["modality"] == "animation" and cfg["topic_id"] and cfg["profile_id"] and cfg["steps"], f.name
        assert src.count(PLACEHOLDER) == 1 and "WM.create(" in src and "doneEvent:'animation_finished'" in src, f.name
        for old in ('id="main-btn"', 'id="step-btn"', 'id="reset-btn"', "animation_started", "requestAnimationFrame"):
            assert old not in src, (f.name, old)
        assert 'id="cap"' in src and src.index('id="cap"') < src.index('id="stage"') < src.index('id="bar"'), f.name
        html = inject_player(src)
        assert html.count('data-wm-player="1"') == 1 and PLACEHOLDER not in html
        assert html.index("window.WMPlayer = W") < html.rindex("WM.create(")   # 播放器在页面脚本之前
        assert "src=" not in html and "https://" not in html
        # 游戏风：文件里带缺省画风，出产物时按观看学段改写 <html data-style>；没有画风（大学）原样
        from app.agent.generators.player import with_scene_style
        assert re.search(r'<html[^>]*data-style="(kid|teen)"', src) and ':root[data-style="teen"]' in src, f.name
        for st in ("kid", "teen"):
            out = with_scene_style(html, st)
            assert re.search(r"<html[^>]*>", out).group(0).count("data-style") == 1 and f'data-style="{st}"' in out
        assert with_scene_style(html, None) == html


def test_animation_finished_completes_demo_step(anon_client, fake_llm):
    """预制动画播完只发 animation_finished（不是 demo_done），也算演示步骤完成。"""
    from app.learner import lesson as lessons

    _junior(anon_client)
    s = anon_client.post("/api/sessions", json={"topic_id": "sorting"}).json()
    with dbbase.get_session_factory()() as db:
        sess = db.get(ChatSession, s["id"])
        assert lessons.step_done(sess, [])["animation"] is False
        from app.db.models import LearnerEvent

        assert lessons.step_done(sess, [LearnerEvent(kind="animation_finished")])["animation"] is True
        assert lessons.step_done(sess, [LearnerEvent(kind="story_done")])["storybook"] is True


def test_default_demo_spec_shapes():
    from app.agent import orchestrator

    pack = get_pack("mini-k12")
    assert orchestrator.default_demo(pack, "sorting", "k2") == {"prebuilt": "animations/sorting.html", "title": "冒泡排序动画"}
    assert orchestrator.default_demo(pack, "what-is-ai", "k2") is None


# ---------------------------------------------------------------- 讲义按学段过滤
def test_notes_filtered_by_profile(anon_client):
    r = anon_client.get("/api/pack/topics/what-is-ai/notes", params={"pack_id": "mini-k12", "profile_id": "k1"})
    md = r.json()["markdown"]
    assert r.json()["profile_id"] == "k1"
    assert "公共导语" in md and "会思考的机器" in md and "弱人工智能" not in md and "## k1" not in md
    md2 = anon_client.get("/api/pack/topics/what-is-ai/notes", params={"pack_id": "mini-k12", "profile_id": "k2"}).json()["markdown"]
    assert "弱人工智能" in md2 and "会思考的机器" not in md2
    # 本学段没有小节：取最近学段（k1 没有 → k2）
    md3 = anon_client.get("/api/pack/topics/sorting/notes", params={"pack_id": "mini-k12", "profile_id": "k1"}).json()["markdown"]
    assert "冒泡排序" in md3
    assert anon_client.get("/api/pack/topics/searching/notes", params={"pack_id": "mini-k12"}).status_code == 404  # 没讲义
    assert anon_client.get("/api/pack/topics/what-is-ai/notes", params={"pack_id": "mini-k12", "profile_id": "zz"}).status_code == 404


# ---------------------------------------------------------------- 教材 PDF 入库与检索
def test_textbook_pdf_chunks(tmp_path):
    from app.rag.textbooks import lesson_of_page, textbook_chunks

    pack = get_pack("mini-k12")
    tb = pack.textbook("tb-junior").model_copy(update={"pdf": "book.pdf", "page_offset": 2})
    (tmp_path / "book.pdf").write_bytes(b"%PDF-fake")
    body = "这一页讲人工智能的定义与例子，内容足够长，能切成一个块。" * 2
    pages = ["封面", "目录", body, body, "12"] + [body] * 25   # PDF 第 3 页 = 印刷第 1 页

    def fake_extract(path, two_column):
        assert path.name == "book.pdf" and two_column is None
        return pages

    chunks, hashes = textbook_chunks(pack, tb, root=tmp_path, extract=fake_extract)
    assert list(hashes) == ["book.pdf"]
    by_page = {c.page: c for c in chunks}
    assert min(by_page) == 1 and 3 not in by_page  # 只有页码的页被跳过
    c1 = by_page[1]
    assert (c1.kind, c1.textbook_id, c1.profile, c1.topic_id) == ("textbook", "tb-junior", "k2", "what-is-ai")
    assert c1.title == "测试版 选必 4 1.1 人工智能是什么" and c1.extra == {"lesson_id": "u1-1", "unit_id": "u1"}
    assert by_page[22].topic_id == "what-is-algorithm" and by_page[22].extra["lesson_id"] == "u2-1"
    # 单元引言页（第 20 页，第一课从 21 页开始）归到该单元第一课
    assert lesson_of_page(tb, 20)[1].id == "u2-1"
    assert textbook_chunks(pack, pack.textbook("tb-junior"), root=tmp_path)[0] == []  # 没写 pdf


def test_index_filters_other_textbooks():
    def ch(i, tb, kind="textbook"):
        return Chunk(id=str(i), source="s", topic_id="t", title=f"c{i}", heading="h", text="x", page=i, kind=kind, textbook_id=tb)

    chunks = [ch(1, "tb-a"), ch(2, "tb-b"), ch(3, None, "notes")]
    vecs = np.array([[1.0, 0.0], [1.0, 0.0], [0.9, 0.1]], dtype=np.float32)
    idx = VectorIndex(vecs, chunks, {})
    q = np.array([1.0, 0.0], dtype=np.float32)
    assert {h.chunk.id for h in idx.search(q, top_k=5)} == {"1", "2", "3"}
    hits = idx.search(q, top_k=5, textbook_id="tb-a")
    assert [h.chunk.id for h in hits][0] == "1" and "2" not in {h.chunk.id for h in hits}
