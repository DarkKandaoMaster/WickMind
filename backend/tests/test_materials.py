"""场景课"学习资料"（material 活动）：_defaults 的 materials 自动加 dock 入口（按学段覆盖文案）、预生成资料直出与下载、
现场生成（live）、教学视频清单（videos/index.yaml）与 Range 播放、排版（material_design）。测试包 mini-k12 拷到临时目录改。"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from app.agent.generators import material_design
from app.packs import loader
from app.packs.loader import load_pack
from tests import authutil
from tests.conftest import TEST_PACKS_DIR

TB, LESSON, TOPIC = "tb-junior", "u2-1", "what-is-algorithm"

MATERIALS = """
  materials:
    entry: {type: dock, label: 学习资料, sub: 讲义 · 课件 · 习题}
    title: 学习资料
    intro: 「{lesson}」的资料。
    items:
      handout: {label: 讲义, sub: Word}
      slides: {label: 课件, sub: PPT}
      exercises: {label: 课后习题, sub: Word}
      video: {label: 教学视频, sub: 看一看}
    make: {label: 让小灯现场生成, sub: 约半分钟}
    profiles:
      k2:
        title: 给 k2 的资料
        items: {exercises: {label: 练习单}}
"""

CFG = {"title": "2.1 算法与排序 讲义", "subtitle": "副标题", "sections": [
    {"heading": "一、什么是算法", "bullets": ["解决问题的步骤", "有穷、确定"], "body": "说明", "ref": "教材第 21 页"},
    {"heading": "例题", "bullets": ["排一排"], "example": "排 3,1,2", "answer": "1,2,3"},
]}


def _base(tmp_path: Path) -> Path:
    base = tmp_path / "packs"
    for name in ("mini-k12", "mini-ds"):
        shutil.copytree(TEST_PACKS_DIR / name, base / name)
    shutil.copy(TEST_PACKS_DIR / "catalog.yaml", base / "catalog.yaml")
    f = base / "mini-k12/scenes/_defaults.yaml"
    s = f.read_text(encoding="utf-8")
    f.write_text(s.replace("teen:\n  image: _defaults/img/teen.webp\n", "teen:\n  image: _defaults/img/teen.webp\n" + MATERIALS.lstrip("\n"), 1),
                 encoding="utf-8")
    return base


def _prebuilt(base: Path, kinds=("handout",)) -> Path:
    d = base / "mini-k12" / "materials" / TB / LESSON
    d.mkdir(parents=True)
    items = {}
    for k in kinds:
        f = d / loader.MATERIAL_FILES[k]
        if k == "exercises":
            material_design.build("exercises", {"title": "习题", "subtitle": "", "items": [
                {"type_label": "选择题", "difficulty": 1, "question": "算法是？", "lines": ["A. 步骤", "B. 机器"], "answer": "A", "explanation": "步骤"}]}, f)
        else:
            material_design.build(k, CFG, f, {"style": "teen", "meta": "测试教材 · 2.1"})
        items[k] = {"title": f"预生成{k}", "subtitle": "s", "format_name": "Word 讲义", "filename": f"2.1 算法与排序-{k}.{f.suffix[1:]}",
                    "pages": 2, "sections": [{"heading": "什么是算法", "bullets": ["步骤"], "notes": ""}], "brief": "预生成资料"}
    (d / "materials.json").write_text(json.dumps({"items": items}, ensure_ascii=False), encoding="utf-8")
    return d


# ---------------------------------------------------------------- 加载
def test_materials_dock_injected_per_profile(tmp_path):
    base = _base(tmp_path)
    pack = load_pack("mini-k12", base_dir=base)
    sc = pack.scene(TB, LESSON)
    mat = sc.activity("material")
    assert mat is not None and mat.kind == "material" and not mat.core and mat.entry.type == "dock"
    assert mat.topic == TOPIC and sc.core_ids() == ["learn", "quiz"]   # 不影响过关
    assert mat.panel["title"] == "给 k2 的资料" and mat.panel["intro"] == "「算法与排序」的资料。"
    assert mat.panel["items"]["exercises"]["label"] == "练习单" and mat.panel["items"]["handout"]["label"] == "讲义"
    # dock 不占插画位置：不和任何入口重叠、不挤掉 free_ask
    assert all(not mat.entry.overlaps(a.entry) for a in sc.activities)
    # k1（小学）没开 material 模态：没有
    assert pack.scene("tb-primary", "l1").activity("material") is None
    # 暂未收录的课没有
    assert pack.scene(TB, "u2-3").activities == []
    assert pack.lesson_materials(TB, LESSON) == {} and pack.material_dir("..", "x") is None


def test_dock_entry_needs_no_coords_but_others_do():
    assert loader.SceneEntry(type="dock", label="学习资料").type == "dock"
    with pytest.raises(ValueError, match="x / y"):
        loader.SceneEntry(type="bubble", label="x")


def test_videos_index(tmp_path):
    base = _base(tmp_path)
    vd = base / "mini-k12" / "videos"
    vd.mkdir()
    (vd / "index.yaml").write_text(
        "videos:\n"
        f"  - {{id: algo-intro, title: 什么是算法, summary: 两分钟, topics: [{TOPIC}], profiles: [k2], file: algo-intro.mp4, duration_s: 90}}\n"
        "  - {id: sort-kid, title: 排序, topics: [sorting], profiles: [k1]}\n",
        encoding="utf-8",
    )
    pack = load_pack("mini-k12", base_dir=base)
    assert pack.videos_for([TOPIC], "k2") == []          # mp4 不在：不列
    (vd / "algo-intro.mp4").write_bytes(b"\x00" * 4096)
    assert [v.id for v in pack.videos_for([TOPIC, "sorting"], "k2")] == ["algo-intro"]
    assert pack.videos_for([TOPIC], "k1") == []
    (vd / "index.yaml").write_text("videos:\n  - {id: bad, title: x, topics: [no-such-topic]}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="no-such-topic"):
        load_pack("mini-k12", base_dir=base)


# ---------------------------------------------------------------- 接口
@pytest.fixture
def mat_client(anon_client, tmp_path, monkeypatch):
    base = _base(tmp_path)
    monkeypatch.setenv("WICKMIND_PACKS_DIR", str(base))
    loader.clear_caches()
    yield anon_client, base
    loader.clear_caches()


def _junior(c):
    authutil.register_ok(c, "teen_one", "初中生", stage_id="junior", textbook_id=TB)
    return c.post("/api/sessions", json={"topic_id": TOPIC, "textbook_id": TB, "lesson_id": LESSON}).json()["id"]


def _open(c, sid, **kw):
    return c.post("/api/lesson/activity", json={"session_id": sid, "activity_id": "material", "textbook_id": TB, "lesson_id": LESSON, **kw})


def test_scene_api_lists_materials_and_videos(mat_client):
    c, base = mat_client
    _prebuilt(base, ("handout", "slides"))
    vd = base / "mini-k12" / "videos"
    vd.mkdir()
    (vd / "index.yaml").write_text(f"videos:\n  - {{id: v1, title: 视频, topics: [{TOPIC}], poster: v1.jpg}}\n", encoding="utf-8")
    shutil.copy(base / "mini-k12/scenes/_defaults/img/teen.webp", vd / "v1.jpg")
    (vd / "v1.mp4").write_bytes(bytes(range(256)) * 64)
    loader.clear_caches()
    s = c.get(f"/api/pack/mini-k12/textbooks/{TB}/lessons/{LESSON}/scene?profile_id=k2").json()
    m = next(a for a in s["activities"] if a["kind"] == "material")
    assert m["entry"]["type"] == "dock" and m["core"] is False and m["instant"] is True
    cards = {x["kind"]: x for x in m["materials"]}
    assert cards["handout"]["ready"] and cards["slides"]["ready"] and not cards["exercises"]["ready"]
    assert cards["exercises"]["label"] == "练习单" and cards["handout"]["url"].endswith(f"/material/{TB}/{LESSON}/handout")
    assert m["videos"][0]["url"] == "/api/pack/mini-k12/asset/videos/v1.mp4" and m["videos"][0]["poster_url"].endswith("v1.jpg")
    assert m["expected_seconds"] > 0 and m["panel"]["make"]["label"] == "让小灯现场生成"
    # 视频支持 Range（拖进度条）
    r = c.get("/api/pack/mini-k12/asset/videos/v1.mp4", headers={"Range": "bytes=0-99"})
    assert r.status_code == 206 and len(r.content) == 100 and r.headers["content-type"] == "video/mp4"


def test_prebuilt_material_opens_instantly_and_downloads(mat_client, fake_llm):
    c, base = mat_client
    _prebuilt(base, ("handout", "exercises"))
    sid = _junior(c)
    r = _open(c, sid, material="handout").json()
    a = r["artifact"]
    assert a["kind"] == "material" and a["meta"]["generator"] == "prebuilt-material" and a["meta"]["activity_id"] == "material"
    assert a["data"]["url"] == f"/api/pack/mini-k12/material/{TB}/{LESSON}/handout" and a["data"]["format"] == "docx"
    assert a["data"]["sections"][0]["heading"] == "什么是算法" and a["data"]["size_bytes"] > 1000
    assert "material" in r["progress"]["done"] and r["progress"]["passed"] is False   # 打开即算，但不是 core
    assert fake_llm == []
    # 再开同一份：复用；不写 material = 第一份有文件的（handout）
    r2 = _open(c, sid).json()
    assert r2["reused"] is True and r2["artifact"]["id"] == a["id"]
    a3 = _open(c, sid, material="exercises").json()["artifact"]
    assert a3["data"]["kind"] == "exercises" and a3["id"] != a["id"]
    # 下载：附件、文件名是课名
    d = c.get(a["data"]["url"])
    assert d.status_code == 200 and d.content[:2] == b"PK" and "attachment" in d.headers["content-disposition"]
    assert "wordprocessingml" in d.headers["content-type"]
    assert c.get(f"/api/pack/mini-k12/material/{TB}/{LESSON}/slides").status_code == 404
    assert c.get("/api/pack/mini-k12/material/../x/handout").status_code == 404
    # 不认识的 kind
    assert _open(c, sid, material="poster").status_code == 422


def test_live_material_and_fallback(mat_client, monkeypatch):
    c, base = mat_client
    sid = _junior(c)
    # 一份预生成都没有、也没点名：fallback
    r = _open(c, sid).json()
    assert r["artifact"] is None and r["fallback"]["reason"] == "no_prebuilt"
    from app.agent.generators import material

    seen = {}

    async def fake_outline(self, args, ctx, topic, kind, format_name):
        seen.update(args=args, topic=topic.id, profile=ctx.profile.id)
        return dict(CFG)

    monkeypatch.setattr(material.MaterialGenerator, "_outline", fake_outline)
    monkeypatch.setattr(material, "MEDIA_DIR", base.parent / "media")
    r = _open(c, sid, material="slides", live=True).json()
    a = r["artifact"]
    assert a["meta"]["live"] is True and a["meta"]["material"] == "slides" and a["data"]["format"] == "pptx"
    assert a["data"]["url"].startswith("/api/media/") and a["data"]["pages"] == 4   # 封面 + 2 节 + 结束页
    assert seen["topic"] == TOPIC and seen["profile"] == "k2"
    assert seen["args"]["_look"]["style"] == "teen" and "2.1 算法与排序" in seen["args"]["_lesson"]
    assert seen["args"]["_look"]["cover"] and seen["args"]["_lesson_key"] == f"{TB}/{LESSON}"
    # 现做的不复用：再做一次是新的
    a2 = _open(c, sid, material="slides", live=True).json()["artifact"]
    assert a2["id"] != a["id"]


# ---------------------------------------------------------------- 排版
def test_design_builds_kid_and_teen(tmp_path):
    from docx import Document
    from pptx import Presentation

    cover = TEST_PACKS_DIR / "mini-k12/scenes/_defaults/img/kid.webp"
    for style in ("kid", "teen"):
        n = material_design.build_pptx(CFG, tmp_path / f"{style}.pptx", {"style": style, "cover": str(cover), "meta": "m"})
        prs = Presentation(str(tmp_path / f"{style}.pptx"))
        assert n == len(prs.slides) == 4 and prs.slide_width == 12192000
        material_design.build_docx(CFG, tmp_path / f"{style}.docx", {"style": style, "cover": str(cover)})
        texts = [p.text for p in Document(str(tmp_path / f"{style}.docx")).paragraphs]
        assert any(t.endswith("什么是算法") and "一、" not in t for t in texts)   # 模型自带的"一、"编号去掉
