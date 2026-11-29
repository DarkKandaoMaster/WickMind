"""游戏版场景课（施工-游戏 §2 / §5）：加载与校验、通用场景回退、地图 / 场景 / 素材 / 配音接口、
POST /api/lesson/activity 出各类产物并写进会话、星星计算、越界路径拒绝。测试包 mini-k12 的 scenes/ 与 stories/。"""

from __future__ import annotations

import asyncio
import re
import shutil
from pathlib import Path

import pytest

from app.agent.generators.base import widget_config
from app.packs.loader import load_pack
from app.speech import tts
from tests import authutil
from tests.conftest import TEST_PACKS_DIR

TB, LESSON = "tb-primary", "l4"


def _pack_copy(tmp_path: Path) -> Path:
    """mini-k12 拷到临时目录（改坏它测校验，不动仓库里的测试包）。"""
    base = tmp_path / "packs"
    shutil.copytree(TEST_PACKS_DIR / "mini-k12", base / "mini-k12")
    shutil.copy(TEST_PACKS_DIR / "catalog.yaml", base / "catalog.yaml")
    return base


def _primary(c):
    authutil.register_ok(c, "kid_one", "小朋友", stage_id="primary")
    return c.post("/api/sessions", json={"topic_id": "sorting", "textbook_id": TB, "lesson_id": LESSON}).json()


def _open(c, sid, aid, **kw):
    return c.post("/api/lesson/activity", json={"session_id": sid, "activity_id": aid, "textbook_id": TB, "lesson_id": LESSON, **kw})


# ---------------------------------------------------------------- 加载与校验
def test_load_scenes_and_profile_fields():
    pack = load_pack("mini-k12")
    assert pack.profile("k1").scene_style == "kid" and pack.profile("k2").scene_style == "teen"
    assert pack.profile("k2").voice_style and not pack.profile("k1").voice_style
    assert set(pack.default_scenes) == {"kid", "teen"}
    assert pack.has_scene(TB, LESSON) and not pack.has_scene(TB, "l1")
    m = pack.unit_map(TB, "u2")
    assert m is not None and [lv.lesson for lv in m.levels] == ["l3", "l4"] and m.image_rel() == "scenes/tb-primary/img/map.webp"
    assert pack.unit_map(TB, "u1") is None
    sc = pack.scene(TB, LESSON)
    assert not sc.default and sc.style == "kid" and sc.title == "第4课 排排队"
    assert [a.id for a in sc.activities] == ["learn", "anim", "play", "story", "quiz"]
    assert all(a.topic == "sorting" for a in sc.activities) and sc.core_ids() == ["learn", "anim", "play", "quiz"]
    assert sc.activities[0].cards[0].speech() == "什么是排序？把东西按顺序排好。"
    assert sc.activities[0].cards[1].speech() == "排好序找东西快。"
    # 大学学段没有 scene_style：没有场景
    assert load_pack("mini-ds").profile("undergrad").scene_style is None


def test_default_scene_fallback():
    pack = load_pack("mini-k12")
    sc = pack.scene(TB, "l1")   # 第1课 机器也会想（what-is-ai）：没有专属场景 → kid 通用场景
    assert sc.default and sc.style == "kid" and sc.image_rel() == "scenes/_defaults/img/kid.webp"
    assert sc.title == "第1课 机器也会想" and sc.intro == "我们来学「机器也会想」！" and sc.summary == "「机器也会想」过关啦！"
    learn = sc.activity("learn")
    assert learn.topic == "what-is-ai" and learn.entry.sub == "什么是人工智能"
    # what-is-ai 没有演示 / 小游戏 / 绘本：这些入口不出现；quiz 总在
    assert [a.id for a in sc.activities] == ["learn", "quiz"]
    # sorting 有演示与预生成绘本，但没有 games/ 配置：play 不出现
    jr = pack.scene("tb-junior", "u2-1")   # k2（teen）：算法与排序 → what-is-algorithm 第一个
    assert jr.default and jr.style == "teen" and jr.title == "2.1 算法与排序"
    assert [a.id for a in jr.activities] == ["learn", "quiz"]   # what-is-algorithm 没有演示；没有编程题 → code 不出
    # 暂未收录的课：没有活动，开场白换成 unmapped_intro
    un = pack.scene(TB, "l3")
    assert un.default and un.activities == [] and un.intro == "「整理书包」还在准备。"
    # 暂未收录的课：告示牌上写课号课名（占位已代入）+ "问问小灯"入口；已收录的课没有这两个
    assert un.unmapped_title.type == "object" and un.unmapped_title.label == "项目一 整理书包" and un.unmapped_title.sub == "这一课还在准备"
    assert un.unmapped_ask.type == "object" and un.unmapped_ask.skin == "chalk" and un.unmapped_ask.label == "问问小灯"
    assert sc.unmapped_title is None and sc.unmapped_ask is None
    # 已收录的课：右边那块物件没被活动占用 → free_ask（占位已代入）；暂未收录的课用 unmapped_ask，free_ask 为 None
    assert sc.free_ask is not None and sc.free_ask.label == "问问小灯" and sc.free_ask.sub == "「什么是人工智能」哪里不懂就问我"
    assert un.free_ask is None
    assert pack.default_scenes["kid"].unmapped_title.label == "{number} {lesson}"   # 模板本身不被改写
    assert pack.default_scenes["kid"].free_ask.sub == "「{topic}」哪里不懂就问我"
    assert pack.scene(TB, "nope") is None and pack.scene("nope", "l1") is None


def test_free_ask_hidden_when_spot_taken(tmp_path):
    """通用场景里 free_ask 那块地方被某个活动入口占了（例如有演示的课，黑板上是"看动画"）→ 不给问问小灯入口。"""
    base = _pack_copy(tmp_path)
    f = base / "mini-k12/scenes/_defaults.yaml"
    s = f.read_text(encoding="utf-8")
    f.write_text(s.replace("{type: bubble, x: 80, y: 30, icon: question, label: 考考你}",
                           "{type: bubble, x: 80, y: 50, icon: question, label: 考考你}", 1), encoding="utf-8")
    pack = load_pack("mini-k12", base_dir=base)
    assert [a.id for a in pack.scene(TB, "l1").activities] == ["learn", "quiz"] and pack.scene(TB, "l1").free_ask is None
    # 专属场景没写 free_ask：没有
    assert pack.scene(TB, LESSON).free_ask is None


def test_default_scene_filters_by_modality(tmp_path):
    base = _pack_copy(tmp_path)
    # k1 不开 codelab：给 tb-primary 的专属场景加 code 活动 → 校验报错
    f = base / "mini-k12/scenes/tb-primary/lessons/l4.yaml"
    f.write_text(f.read_text(encoding="utf-8") + "  - {id: code, kind: code, entry: {type: bubble, x: 60, y: 60, label: 写代码}}\n",
                 encoding="utf-8")
    with pytest.raises(ValueError, match="没开放 codelab"):
        load_pack("mini-k12", base_dir=base)


@pytest.mark.parametrize("patch, msg", [
    (("y: 23, icon: puzzle", "y: 95, icon: puzzle"), "entry.y"),
    (("x: 31, y: 24", "x: 10, y: 80"), "小灯"),
    (("img/l4.webp", "img/missing.webp"), "不存在"),
    (("story: sorting.k1", "story: nope.k1"), "stories/nope.k1"),
    (("game: sort-swap\n", "game: nope\n"), "小游戏"),
    (("kind: quiz\n    count: 3", "kind: quiz\n    topic: what-is-ai\n    count: 3"), "不是这一课映射的知识点"),
    (("count: 3", "count: 2"), "count"),
    (("id: story\n", "id: quiz\n"), "活动 id 重复"),
    (("kind: story\n", "kind: video\n"), "不认识"),
])
def test_scene_validation_errors(tmp_path, patch, msg):
    base = _pack_copy(tmp_path)
    f = base / "mini-k12/scenes/tb-primary/lessons/l4.yaml"
    old, new = patch
    text = f.read_text(encoding="utf-8")
    assert old in text
    f.write_text(text.replace(old, new, 1), encoding="utf-8")
    with pytest.raises(ValueError, match=msg):
        load_pack("mini-k12", base_dir=base)


@pytest.mark.parametrize("patch, msg", [
    (("unmapped_title: {type: object, x: 2, y: 20, w: 20, h: 20, skin: wood,", "unmapped_title: {type: bubble, x: 50, y: 30,"), "unmapped_title"),
    (("unmapped_ask: {type: object, x: 75, y: 35,", "unmapped_ask: {type: object, x: 75, y: 92,"), "entry.y"),
    (("unmapped_ask: {type: object, x: 75, y: 35, w: 15, h: 20,", "unmapped_ask: {type: object, x: 10, y: 60, w: 15, h: 20,"), "小灯"),
])
def test_unmapped_entries_validation(tmp_path, patch, msg):
    base = _pack_copy(tmp_path)
    f = base / "mini-k12/scenes/_defaults.yaml"
    old, new = patch
    text = f.read_text(encoding="utf-8")
    assert old in text
    f.write_text(text.replace(old, new, 1), encoding="utf-8")
    with pytest.raises(ValueError, match=msg):
        load_pack("mini-k12", base_dir=base)


def test_map_validation_and_unknown_textbook(tmp_path):
    base = _pack_copy(tmp_path)
    f = base / "mini-k12/scenes/tb-primary/maps/u2.yaml"
    f.write_text(f.read_text(encoding="utf-8").replace("lesson: l3", "lesson: l1"), encoding="utf-8")
    with pytest.raises(ValueError, match="不是单元 u2 的课"):
        load_pack("mini-k12", base_dir=base)
    base2 = _pack_copy(tmp_path / "b")
    shutil.copytree(base2 / "mini-k12/scenes/tb-primary", base2 / "mini-k12/scenes/tb-nope")
    with pytest.raises(ValueError, match="教材 tb-nope 不存在"):
        load_pack("mini-k12", base_dir=base2)


def test_asset_and_voice_paths():
    pack = load_pack("mini-k12")
    assert pack.asset_path("scenes/tb-primary/img/l4.webp").is_file()
    for bad in ("../catalog.yaml", "scenes/../pack.yaml", "/etc/passwd", "pack.yaml", "docs/sorting.md",
                "scenes/_defaults.yaml", "C:/x.png", "scenes/tb-primary/lessons/l4.yaml"):
        with pytest.raises(ValueError):
            pack.asset_path(bad)
    assert pack.voice_path("A" * 40).name == "a" * 40 + ".mp3"
    assert pack.voice_path("../x") is None and pack.voice_path("abc") is None
    assert pack.voice_by_text("小动物要排队拍照啦！") == "a" * 40 and pack.voice_by_text("没有") is None


# ---------------------------------------------------------------- 接口
def test_map_api(anon_client):
    data = anon_client.get(f"/api/pack/mini-k12/textbooks/{TB}/units/u2/map").json()
    assert data["auto"] is False and data["style"] == "kid" and data["unit"]["title"] == "算法游戏"
    assert data["image_url"] == "/api/pack/mini-k12/asset/scenes/tb-primary/img/map.webp"
    assert data["intro"] == {"text": "欢迎来到算法乐园！", "voice_url": None}
    assert [(lv["lesson_id"], lv["x"], lv["y"], lv["mapped"], lv["has_scene"]) for lv in data["levels"]] == [
        ("l3", 10, 80, False, False), ("l4", 60, 40, True, True)]
    assert data["chest"] == {"x": 80, "y": 20} and data["prev_unit"] == "u1" and data["next_unit"] is None
    assert [u["has_map"] for u in data["units"]] == [False, True]
    # 没有地图 yaml 的单元：自动排关卡
    auto = anon_client.get(f"/api/pack/mini-k12/textbooks/{TB}/units/u1/map").json()
    assert auto["auto"] is True and auto["image_url"] is None and len(auto["levels"]) == 2
    assert all(0 <= lv["x"] <= 100 and 18 <= lv["y"] <= 88 for lv in auto["levels"])
    assert anon_client.get(f"/api/pack/mini-k12/textbooks/{TB}/units/zz/map").status_code == 404
    assert anon_client.get("/api/pack/mini-k12/textbooks/zz/units/u1/map").status_code == 404


def test_scene_api(anon_client):
    data = anon_client.get(f"/api/pack/mini-k12/textbooks/{TB}/lessons/{LESSON}/scene").json()
    assert data["profile_id"] == "k1" and data["default"] is False and data["style"] == "kid"
    assert data["image_url"] == "/api/pack/mini-k12/asset/scenes/tb-primary/img/l4.webp"
    assert data["intro"] == {"text": "小动物要排队拍照啦！", "voice_url": "/api/pack/mini-k12/voice/" + "a" * 40 + ".mp3"}
    assert data["sticker"] == {"id": "sort-master", "title": "排序小能手"}
    assert data["lesson"]["unit"]["id"] == "u2" and data["lesson"]["topics"] == [{"id": "sorting", "title": "排序"}]
    acts = {a["id"]: a for a in data["activities"]}
    assert list(acts) == ["learn", "anim", "play", "story", "quiz"]
    learn = acts["learn"]
    assert learn["entry"]["type"] == "object" and learn["entry"]["skin"] == "wood" and learn["core"] is True
    assert learn["cards"][1]["visual"] == {"kind": "image", "src": "/api/pack/mini-k12/asset/scenes/tb-primary/img/card.svg"}
    assert learn["notes_url"].startswith("/api/pack/topics/sorting/notes")
    assert acts["quiz"]["count"] == 3 and acts["quiz"]["instant"] is True and acts["play"]["game"] == "sort-swap"
    # 通用场景 / 学段不符 / 大学没有场景
    d2 = anon_client.get(f"/api/pack/mini-k12/textbooks/{TB}/lessons/l1/scene").json()
    assert d2["default"] is True and d2["title"] == "第1课 机器也会想"
    assert d2["title_entry"] is None and data["title_entry"] is None and data["ask_entry"] is None
    # 通用场景、右边那块物件空着：ask_entry = free_ask（点开和小灯对话）
    assert d2["ask_entry"]["label"] == "问问小灯" and d2["ask_entry"]["x"] == 75.0 and d2["ask_entry"]["y"] == 45.0
    # 暂未收录的课：activities 为空，给 title_entry（只展示）与 ask_entry
    d3 = anon_client.get(f"/api/pack/mini-k12/textbooks/{TB}/lessons/l3/scene").json()
    assert d3["lesson"]["mapped"] is False and d3["activities"] == []
    assert d3["title_entry"] == {"type": "object", "x": 2.0, "y": 20.0, "w": 20.0, "h": 20.0, "skin": "wood", "icon": None,
                                 "label": "项目一 整理书包", "sub": "这一课还在准备"}
    assert d3["ask_entry"]["label"] == "问问小灯" and d3["ask_entry"]["skin"] == "chalk" and d3["ask_entry"]["icon"] == "question"
    assert anon_client.get(f"/api/pack/mini-k12/textbooks/{TB}/lessons/{LESSON}/scene", params={"profile_id": "k2"}).status_code == 404
    assert anon_client.get("/api/pack/mini-ds/textbooks/mini-ds-default/lessons/tree-basics/scene").status_code == 404
    assert anon_client.get(f"/api/pack/mini-k12/textbooks/{TB}/lessons/zz/scene").status_code == 404


def test_voice_url_by_key(anon_client, monkeypatch):
    """台词先按 sha1(voice + instructions + text) 找 voice/<sha1>.mp3。"""
    monkeypatch.setattr(tts, "voice_key", lambda text, profile=None, voice=None: "a" * 40 if text == "两两比较，大的往后冒。" else "0" * 40)
    data = anon_client.get(f"/api/pack/mini-k12/textbooks/{TB}/lessons/{LESSON}/scene").json()
    assert data["summary"]["voice_url"] == "/api/pack/mini-k12/voice/" + "a" * 40 + ".mp3"
    assert data["why_hint"]["voice_url"] is None


def test_voice_key_uses_style_instructions():
    pack = load_pack("mini-k12")
    k1, k2 = pack.profile("k1"), pack.profile("k2")
    assert tts.instructions_for(k2) == "用清楚自然的语气说话。"
    assert tts.instructions_for(k1) == tts.get_settings().speech.tts_style_instructions["kid"]
    assert tts.instructions_for(None) == tts.get_settings().speech.tts_instructions
    assert tts.voice_key("你好", k1) != tts.voice_key("你好", k2)
    import hashlib

    v = tts.get_settings().speech.tts_voice
    assert v == "marin"
    assert tts.voice_key(" 你好 ", k1) == hashlib.sha1((v + tts.instructions_for(k1) + "你好").encode()).hexdigest()


def test_asset_and_voice_api(anon_client):
    r = anon_client.get("/api/pack/mini-k12/asset/scenes/tb-primary/img/l4.webp")
    assert r.status_code == 200 and r.headers["content-type"] == "image/webp" and "max-age" in r.headers["cache-control"]
    assert anon_client.get("/api/pack/mini-k12/asset/scenes/tb-primary/img/card.svg").headers["content-type"].startswith("image/svg")
    for bad in ("scenes/%2e%2e/%2e%2e/pack.yaml", "scenes/..%2F..%2Fpack.yaml", "pack.yaml", "scenes/tb-primary/lessons/l4.yaml",
                "scenes/tb-primary/img/none.webp", "docs/sorting.md"):
        assert anon_client.get(f"/api/pack/mini-k12/asset/{bad}").status_code == 404, bad
    r = anon_client.get("/api/pack/mini-k12/voice/" + "a" * 40 + ".mp3")
    assert r.status_code == 200 and r.headers["content-type"] == "audio/mpeg" and r.content == b"ID3-fake-mp3"
    assert anon_client.get("/api/pack/mini-k12/voice/" + "b" * 40 + ".mp3").status_code == 404
    assert anon_client.get("/api/pack/mini-k12/voice/xyz.mp3").status_code == 404


# ---------------------------------------------------------------- 活动
@pytest.mark.parametrize(("textbook", "lesson", "profile_id", "algo", "style"), [
    ("ys-xxkj-g5", "u7-3", "p2", "dijkstra", "kid"),
    ("gz-zj-xb4", "u2-3", "p4", "graph_bfs", "teen"),
])
def test_scene_algo_animation_style(textbook, lesson, profile_id, algo, style):
    from app.agent.activity import _animation, _restyled_animation
    from app.agent.generators.base import GenContext
    from app.config import PACKS_DIR

    pack = load_pack("k12-ai", base_dir=PACKS_DIR)
    profile = pack.profile(profile_id)
    scene = pack.scene(textbook, lesson)
    activity = next(a for a in scene.activities if a.kind == "animation")
    art = asyncio.run(_animation(pack, profile, activity, GenContext(pack, profile), scene.style))
    assert widget_config(art.html)["algo"] == algo
    assert re.search(rf'<html[^>]*data-style="{style}"', art.html)
    old = {"meta": art.meta, "html": art.html.replace(f' data-style="{style}"', "", 1)}
    assert _restyled_animation(pack, profile, old, None)["html"] == art.html


def test_activity_produces_artifacts_into_session(anon_client, fake_llm):
    s = _primary(anon_client)
    sid = s["id"]
    # notes：不出产物，记 notes_done
    r = _open(anon_client, sid, "learn").json()
    assert r["artifact"] is None and r["event"]["kind"] == "notes_done" and r["progress"]["done"] == ["learn"]
    arts = {}
    for aid, modality in (("anim", "animation"), ("play", "play"), ("story", "storybook"), ("quiz", "game")):
        r = _open(anon_client, sid, aid).json()
        a = r["artifact"]
        assert a is not None and r["reused"] is False and r["fallback"] is None and r["message_id"], aid
        assert a["meta"]["modality"] == modality and a["meta"]["activity_id"] == aid
        assert a["meta"]["lesson_id"] == LESSON and a["meta"]["textbook_id"] == TB and a["meta"]["auto"] is True
        assert a["meta"]["topic_id"] == "sorting" and a["html"]
        arts[aid] = a
    assert arts["anim"]["meta"]["generator"] == "prebuilt"
    assert re.search(r'<html[^>]*data-style="(kid|teen)"', arts["anim"]["html"])   # 预制动画按场景画风出
    assert arts["story"]["meta"]["generator"] == "prebuilt-story" and arts["story"]["meta"]["images"] == 1
    assert "/api/pack/mini-k12/asset/stories/sorting.k1/p1.webp" in arts["story"]["html"]
    qcfg = widget_config(arts["quiz"]["html"])
    assert len(qcfg["items"]) == 3 and {it["id"] for it in qcfg["items"]} <= {"mk-s1", "mk-s2", "mk-s3"}   # 只抽 k1 的题
    assert all("profiles" not in it for it in qcfg["items"])
    assert arts["play"]["meta"]["game"] == "sort-swap"
    assert fake_llm == []   # 一次模型都没调
    # 产物写进了同一会话（和聊天产物同格式）
    detail = anon_client.get(f"/api/sessions/{sid}").json()
    ids = [a["id"] for m in detail["messages"] for a in (m["artifacts"] or [])]
    assert ids == [arts[k]["id"] for k in ("anim", "play", "story", "quiz")]
    assert all(m["content"] == "" for m in detail["messages"] if m["artifacts"])
    steps = {st["kind"]: st["state"] for st in detail["lesson"]["steps"]}
    assert steps["storybook"] == "done"   # k1 的步骤：听故事（绘本产物）→ 小练习 → 小结
    # 再点一次：复用原产物、不新写消息；new = true 才重新出
    r = _open(anon_client, sid, "quiz").json()
    assert r["reused"] is True and r["artifact"]["id"] == arts["quiz"]["id"] and r["message_id"] is None
    r = _open(anon_client, sid, "quiz", new=True).json()
    assert r["reused"] is False and r["artifact"]["id"] != arts["quiz"]["id"]


def test_activity_errors_and_fallback(anon_client, tmp_path, monkeypatch):
    s = _primary(anon_client)
    assert _open(anon_client, s["id"], "nope").status_code == 404
    assert anon_client.post("/api/lesson/activity", json={"session_id": "zz", "activity_id": "learn"}).status_code == 404
    free = anon_client.post("/api/sessions", json={}).json()
    assert anon_client.post("/api/lesson/activity", json={"session_id": free["id"], "activity_id": "learn"}).status_code == 400
    # 别人的会话 404
    other = anon_client.post("/api/sessions", json={"topic_id": "sorting", "textbook_id": TB, "lesson_id": LESSON}).json()
    authutil.register_ok(anon_client, "kid_two", "另一个", stage_id="primary")
    assert _open(anon_client, other["id"], "learn").status_code == 404
    # 预生成绘本不在了 → fallback（不调模型）
    from app.packs.loader import Pack

    monkeypatch.setattr(Pack, "story_dir", lambda self, story_id: None)
    s2 = anon_client.post("/api/sessions", json={"topic_id": "sorting", "textbook_id": TB, "lesson_id": LESSON}).json()
    r = _open(anon_client, s2["id"], "story").json()
    assert r["artifact"] is None and r["fallback"] == {"reason": "no_prebuilt", "ask": None}


def test_play_placeholder_without_games_module(anon_client, monkeypatch):
    import sys

    import app.agent

    monkeypatch.setitem(sys.modules, "app.agent.games", None)   # import 抛 ImportError
    monkeypatch.delattr(app.agent, "games", raising=False)
    s = _primary(anon_client)
    a = _open(anon_client, s["id"], "play").json()["artifact"]
    assert a["meta"]["placeholder"] is True and "play_done" in a["html"]


# ---------------------------------------------------------------- 星星
def _event(c, sid, kind, payload):
    return c.post("/api/learner/events", json={"session_id": sid, "kind": kind, "payload": payload}).json()


def test_stars_and_progress(anon_client):
    s = _primary(anon_client)
    sid = s["id"]
    _open(anon_client, sid, "learn")
    anim = _open(anon_client, sid, "anim").json()["artifact"]
    play = _open(anon_client, sid, "play").json()["artifact"]
    quiz = _open(anon_client, sid, "quiz").json()
    assert quiz["progress"] == {"textbook_id": TB, "lesson_id": LESSON, "done": ["learn", "anim"], "core_done": 2,
                                "core_total": 4, "passed": False, "stars": 0, "best": {}}
    qa = quiz["artifact"]
    # play_done：掌握度小幅加分（只升不降），进度里有星级
    r = _event(anon_client, sid, "play_done", {"artifact_id": play["id"], "stars": 3, "mistakes": 0})
    assert r["mastery"]["after"] == pytest.approx(0.2 * 0.7)
    assert r["scene_progress"]["done"] == ["learn", "anim", "play"] and r["scene_progress"]["best"] == {"play": 3}
    # 错题再练不算
    r = _event(anon_client, sid, "quiz_result", {"artifact_id": qa["id"], "retry": True, "correct": 1, "total": 1, "stars": 3})
    assert r["scene_progress"]["passed"] is False
    r = _event(anon_client, sid, "quiz_result", {"artifact_id": qa["id"], "correct": 1, "total": 3})   # 33% → 1 星
    sp = r["scene_progress"]
    assert sp["passed"] is True and sp["stars"] == 1 and sp["best"] == {"play": 3, "quiz": 1}
    r = _event(anon_client, sid, "quiz_result", {"artifact_id": qa["id"], "correct": 3, "total": 3, "stars": 3})
    assert r["scene_progress"]["stars"] == 3
    assert anon_client.get("/api/lesson/progress", params={"textbook_id": TB, "lesson_id": LESSON}).json() == r["scene_progress"]
    # 教材进度：每课 / 单元 / 合计星星
    tb = anon_client.get("/api/learner/textbook").json()
    lessons = {ls["id"]: ls for u in tb["units"] for ls in u["lessons"]}
    assert (lessons["l4"]["stars"], lessons["l4"]["passed"], lessons["l4"]["core_done"], lessons["l4"]["core_total"]) == (3, True, 4, 4)
    assert lessons["l3"]["core_total"] == 0 and lessons["l3"]["stars"] == 0
    assert lessons["l1"]["stars"] == 0 and lessons["l1"]["core_total"] == 2   # 通用场景：learn + quiz
    u2 = next(u for u in tb["units"] if u["id"] == "u2")
    assert (u2["stars"], u2["stars_max"]) == (3, 3)
    assert tb["totals"]["stars"] == 3 and tb["totals"]["stars_max"] == 9   # l1 / l2 / l4 各 3
    # 同一知识点的别的课（同一个会话）互不串：l4 的进度不算到别的课上
    assert anim["meta"]["lesson_id"] == LESSON


def test_play_done_mastery_rule():
    from app.learner.service import _observation

    assert _observation("play_done", {"stars": 1}) == (pytest.approx(0.5), 0.2)
    assert _observation("play_done", {"stars": 3}) == (pytest.approx(0.7), 0.2)
    assert _observation("play_done", {}) is None and _observation("notes_done", {}) is None


def test_progress_requires_login(anon_client):
    assert anon_client.get("/api/lesson/progress", params={"textbook_id": TB, "lesson_id": LESSON}).status_code == 401
    assert anon_client.post("/api/lesson/activity", json={"session_id": "x", "activity_id": "y"}).status_code == 401


def test_real_k12_pack_scenes_load():
    """真实课程包的样板单元（ys-xxkj-g5 第五单元）能加载、样板课用专属场景；其余课不论有没有专属场景都能取到场景。"""
    from app.config import PACKS_DIR

    pack = load_pack("k12-ai", base_dir=PACKS_DIR)
    assert pack.unit_map("ys-xxkj-g5", "u5") is not None
    sc = pack.scene("ys-xxkj-g5", "u5-4")
    # material = 学习资料（_defaults 的 materials 自动加的 dock 入口，顶栏右侧，不是 core）
    assert not sc.default and [a.id for a in sc.activities] == ["learn", "anim", "play", "story", "quiz", "material"]
    assert sc.activity("material").entry.type == "dock" and not sc.activity("material").core
    assert all(pack.scene("ys-xxkj-g5", f"u5-{k}") is not None for k in (1, 2, 3, 5))
    assert pack.profile("p1").scene_style == "kid" and pack.profile("p4").scene_style == "teen"
    # 两种画风的通用场景都给暂未收录的课配了"课名牌 + 问问小灯"（ys-xxkj-g3 第2课、ys-xxkj-g7 第1课都没有知识点）
    for tb, ls in (("ys-xxkj-g3", "u1-2"), ("ys-xxkj-g7", "u1-1")):
        un = pack.scene(tb, ls)
        assert un.default and un.activities == [] and un.unmapped_title.type == "object" and un.unmapped_ask is not None
        assert "{" not in un.unmapped_title.label and un.unmapped_title.label.endswith(tb == "ys-xxkj-g3" and "使用数字设备" or "互联网发展靠创新")


# ---------------------------------------------------------------- 写代码（code 活动与编程题库）
_LAB = """id: algo-steps-complete
topic: what-is-algorithm
title: 两数相加
mode: complete
lang: py
profiles: {profiles}
goal: 读两个整数，输出它们的和。
starter: |
  a, b = map(int, input().split())
  print(0)  # TODO
solution: |
  a, b = map(int, input().split())
  print(a + b)
tests:
- {{name: 例子, stdin: "1 2\\n", expected: "3\\n"}}
"""


def test_code_activity_needs_labs_for_profile(tmp_path):
    """通用场景 / 专属场景的"写代码"入口：只有本课知识点有本学段能用的编程题（labs 的 profiles 过滤）才出现。"""
    from app.agent import labbank

    base = _pack_copy(tmp_path)
    pk_dir = base / "mini-k12"
    labs = pk_dir / "labs" / "what-is-algorithm"
    labs.mkdir(parents=True)
    f = labs / "algo-steps-complete.yaml"
    f.write_text(_LAB.format(profiles="[k2]"), encoding="utf-8")
    assert [x.id for x in labbank.load_labs(pk_dir, "what-is-algorithm", "k2")] == ["algo-steps-complete"]
    assert labbank.load_labs(pk_dir, "what-is-algorithm", "k1") == []
    assert len(labbank.load_labs(pk_dir, "what-is-algorithm")) == 1   # 不给学段 = 不过滤
    pack = load_pack("mini-k12", base_dir=base)
    assert pack.has_labs("what-is-algorithm", "k2") and not pack.has_labs("what-is-algorithm", "k1")
    assert not pack.has_labs("sorting", "k2") and not pack.has_labs("../x", "k2")
    jr = pack.scene("tb-junior", "u2-1")   # teen 通用场景，第一个知识点 what-is-algorithm 有 k2 的题 → 写代码出现
    assert [a.id for a in jr.activities] == ["learn", "code", "quiz"] and jr.activity("code").topic == "what-is-algorithm"
    # 专属 teen 场景写了 code：知识点没有本学段的题就去掉
    d = pk_dir / "scenes" / "tb-junior"
    (d / "img").mkdir(parents=True)
    shutil.copy(pk_dir / "scenes/_defaults/img/teen.webp", d / "img/u2-1.webp")
    (d / "lessons").mkdir()
    (d / "lessons/u2-1.yaml").write_text(
        "image: img/u2-1.webp\nstyle: teen\nactivities:\n"
        "- {id: learn, kind: notes, core: true, entry: {type: object, x: 5, y: 30, w: 20, h: 20, skin: glass, label: 原理板}}\n"
        "- {id: code, kind: code, topic: sorting, entry: {type: bubble, x: 70, y: 40, icon: code, label: 写代码}}\n"
        "- {id: code2, kind: code, entry: {type: bubble, x: 50, y: 40, icon: code, label: 写代码}}\n",
        encoding="utf-8",
    )
    pack = load_pack("mini-k12", base_dir=base)
    sc = pack.scene("tb-junior", "u2-1")
    assert not sc.default and [a.id for a in sc.activities] == ["learn", "code2"]   # sorting 没有编程题 → code 去掉
    f.write_text(_LAB.format(profiles="[k1]"), encoding="utf-8")   # 题只给 k1：k2 的入口也没了
    assert [a.id for a in load_pack("mini-k12", base_dir=base).scene("tb-junior", "u2-1").activities] == ["learn"]
    with pytest.raises(labbank.LabError, match="profiles"):
        labbank.validate_lab({**labbank.load_yaml(_LAB.format(profiles="[k2]")), "profiles": ["k2", "k2"]})


def test_code_progress_needs_all_tests_passed():
    """场景进度里"写代码"算完成 = 有全部用例通过的 code_result（部分通过不算）。"""
    from app.learner import scene as scene_mod
    from app.packs.loader import Scene

    sc = Scene.model_validate({"image": "x.webp", "activities": [
        {"id": "learn", "kind": "notes", "core": True, "entry": {"type": "object", "x": 5, "y": 30, "w": 20, "h": 20, "label": "讲"}},
        {"id": "code", "kind": "code", "entry": {"type": "bubble", "x": 70, "y": 40, "label": "写代码"}},
    ]})
    data = scene_mod._LessonData()
    data.results["code"].append(("code_result", {"passed": 3, "total": 5}))
    assert scene_mod.progress_of(sc, data, "tb", "l")["done"] == []
    data.results["code"].append(("code_result", {"passed": 5, "total": 5}))
    data.results["learn"].append(("notes_done", {}))
    p = scene_mod.progress_of(sc, data, "tb", "l")
    assert p["done"] == ["learn", "code"] and p["passed"] is True and p["best"] == {}
