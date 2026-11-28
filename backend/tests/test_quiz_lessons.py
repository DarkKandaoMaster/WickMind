"""按课出题（题库 lessons 字段：本课的题 → 通用题 → 同知识点别的课的题）与小游戏台词的预合成配音表（data.voice_lines）。"""

from __future__ import annotations

import asyncio
import random
import textwrap

import pytest

from app.agent import activity, quizbank
from app.agent.generators import quiz
from app.agent.generators.base import GenContext, widget_config
from app.packs.loader import get_pack, load_pack
from tests import authutil

TB, LESSON = "tb-primary", "l4"
OWN = f"{TB}/{LESSON}"


def _it(iid: str, lessons=None, profiles=None, **kw) -> dict:
    raw = {"id": iid, "type": "truefalse", "statement": f"陈述 {iid}", "answer": True, **kw}
    if lessons is not None:
        raw["lessons"] = lessons
    if profiles is not None:
        raw["profiles"] = profiles
    return quizbank.validate_item(raw, where="t.yaml")


# 本课 2 题、通用 2 题、别的课 2 题（都给 k1）；k2 专属 1 题（本课，但学段不对）
BANK = [
    _it("own-1", [OWN]), _it("own-2", [OWN, "tb-primary/l2"]),
    _it("gen-1"), _it("gen-2"),
    _it("oth-1", ["tb-primary/l1"]), _it("oth-2", ["tb-junior/x9"]),
    _it("k2-own", [OWN], profiles=["k2"]),
]


# ---------------------------------------------------------------- 字段校验
def test_lessons_field_validates():
    it = _it("a", [" tb/l1 ", "tb/l1", "tb-2/u5-1"])
    assert it["lessons"] == ["tb/l1", "tb-2/u5-1"]   # 去空白、去重
    assert _it("b")["lessons"] == []
    for bad, msg in ((["tb-l1"], "<textbook_id>/<lesson_id>"), (["a/b/c"], "<textbook_id>/<lesson_id>"),
                     ("tb/l1", "字符串列表"), ([1], "字符串列表")):
        with pytest.raises(quizbank.BankError, match=msg):
            _it("c", bad)
    # 模型补的题不许带 lessons
    cfg = quiz.parse_config('{"items": [{"type": "truefalse", "statement": "s", "answer": true, "lessons": ["a/b"]}]}')
    assert "lessons" not in cfg["items"][0]


def test_lesson_tiers_and_pick_order():
    k1 = quizbank.for_profile(BANK, "k1")
    assert [len(t) for t in quizbank.by_lesson(k1, OWN)] == [2, 2, 2]
    assert quizbank.by_lesson(k1, None) == [k1]                       # 没有课的上下文：不分层
    assert quizbank.lesson_key("tb", "l1") == "tb/l1" and quizbank.lesson_key("tb", None) is None
    for seed in range(20):
        rng = random.Random(seed)
        ids = [it["id"] for it in quizbank.pick_for_lesson(k1, 3, OWN, rng=rng)]
        assert set(ids[:2]) == {"own-1", "own-2"} and ids[2] in {"gen-1", "gen-2"}
        ids = [it["id"] for it in quizbank.pick_for_lesson(k1, 5, OWN, rng=rng)]
        assert set(ids[:4]) == {"own-1", "own-2", "gen-1", "gen-2"} and ids[4] in {"oth-1", "oth-2"}
        ids = [it["id"] for it in quizbank.pick_for_lesson(k1, 3, OWN, {"own-1", "gen-1"}, rng=rng)]
        assert ids[:2] == ["own-2", "gen-2"] and ids[2] in {"oth-1", "oth-2"}
    # l2 的视角：own-2 是本课，own-1 是别的课
    ids = [it["id"] for it in quizbank.pick_for_lesson(k1, 1, "tb-primary/l2")]
    assert ids == ["own-2"]


# ---------------------------------------------------------------- 生成器
def _no_model(monkeypatch):
    async def boom(**kwargs):
        raise AssertionError("题库够用时不应调用模型")

    monkeypatch.setattr("app.agent.llm.generate_text", boom)


def _ctx(session_id: str = "") -> GenContext:
    pack = get_pack("mini-k12")
    return GenContext(pack=pack, profile=pack.profile("k1"), topic=pack.topic("sorting"), session_id=session_id)


def test_generator_bank_first_reuses_done_items_before_model(monkeypatch):
    monkeypatch.setattr(quizbank, "load_bank", lambda d, t: list(BANK))
    _no_model(monkeypatch)
    # 本课 + 通用题都做过：先出没做过的（别的课的题），再按层次顺序拿做过的补齐，不调模型
    monkeypatch.setattr(quiz, "_done_ids", lambda ctx, tid: {"own-1", "own-2", "gen-1", "gen-2"})
    args = {"topic_id": "sorting", "title": "t", "count": 4, "_lesson": OWN, "_bank_first": True}
    art = asyncio.run(quiz.QuizGenerator().run(args, _ctx()))
    ids = {it["id"] for it in widget_config(art.html)["items"]}
    assert ids == {"oth-1", "oth-2", "own-1", "own-2"} and art.meta["lesson"] == OWN
    assert all("lessons" not in it for it in widget_config(art.html)["items"])


def test_generator_without_bank_first_still_asks_model(monkeypatch):
    """聊天里（不传 _bank_first）照旧：没做过的题不够就让模型补。"""
    monkeypatch.setattr(quizbank, "load_bank", lambda d, t: list(BANK))
    monkeypatch.setattr(quiz, "_done_ids", lambda ctx, tid: {"own-1", "own-2", "gen-1", "gen-2", "oth-1"})
    asked = []

    async def fake(**kwargs):
        asked.append(kwargs)
        return '{"items": [{"type": "truefalse", "statement": "模型补的", "answer": false}]}'

    monkeypatch.setattr("app.agent.llm.generate_text", fake)
    art = asyncio.run(quiz.QuizGenerator().run({"topic_id": "sorting", "title": "t", "count": 3, "_lesson": OWN}, _ctx()))
    ids = [it["id"] for it in widget_config(art.html)["items"]]
    assert asked and "oth-2" in ids and any(i.startswith("gen-") and i not in ("gen-1", "gen-2") for i in ids)


def _primary(c):
    authutil.register_ok(c, "kid_q", "小朋友", stage_id="primary")
    return c.post("/api/sessions", json={"topic_id": "sorting", "textbook_id": TB, "lesson_id": LESSON}).json()


def test_chat_quiz_uses_session_lesson(anon_client, monkeypatch):
    """聊天里的 create_quiz：会话面包屑上的课就是"本课"。"""
    monkeypatch.setattr(quizbank, "load_bank", lambda d, t: list(BANK))
    _no_model(monkeypatch)
    s = _primary(anon_client)
    art = asyncio.run(quiz.QuizGenerator().run({"topic_id": "sorting", "title": "t", "count": 3}, _ctx(s["id"])))
    ids = {it["id"] for it in widget_config(art.html)["items"]}
    assert {"own-1", "own-2"} < ids and ids <= {"own-1", "own-2", "gen-1", "gen-2"}
    assert art.meta["lesson"] == OWN


# ---------------------------------------------------------------- 场景活动
def _open(c, sid, **kw):
    return c.post("/api/lesson/activity", json={"session_id": sid, "activity_id": "quiz", "textbook_id": TB,
                                                "lesson_id": LESSON, **kw}).json()


def _done(c, sid, art, ids):
    r = c.post("/api/learner/events", json={"session_id": sid, "kind": "quiz_result", "payload": {
        "artifact_id": art["id"], "correct": len(ids), "total": len(ids),
        "items": [{"i": k, "item_id": i, "correct": True} for k, i in enumerate(ids)]}})
    assert r.status_code == 200


def test_activity_quiz_orders_by_lesson_and_new_avoids_done(anon_client, monkeypatch):
    monkeypatch.setattr(quizbank, "load_bank", lambda d, t: list(BANK))
    _no_model(monkeypatch)
    s = _primary(anon_client)
    sid = s["id"]
    a1 = _open(anon_client, sid)["artifact"]
    ids1 = [it["id"] for it in widget_config(a1["html"])["items"]]
    assert {"own-1", "own-2"} <= set(ids1) and len(ids1) == 3 and "k2-own" not in ids1
    _done(anon_client, sid, a1, ids1)
    # 再来一组：避开做过的，本课的已做完 → 剩下的通用题 → 别的课的题
    a2 = _open(anon_client, sid, new=True)["artifact"]
    ids2 = [it["id"] for it in widget_config(a2["html"])["items"]]
    rest_gen = ({"gen-1", "gen-2"} - set(ids1)).pop()
    assert set(ids2) == {rest_gen, "oth-1", "oth-2"}
    _done(anon_client, sid, a2, ids2)
    # 全做过了：题库够 count 就不调模型，按层次顺序重出（本课的 → 通用）
    a3 = _open(anon_client, sid, new=True)["artifact"]
    ids3 = {it["id"] for it in widget_config(a3["html"])["items"]}
    assert {"own-1", "own-2"} <= ids3 and len(ids3) == 3 and ids3 <= {"own-1", "own-2", "gen-1", "gen-2"}


# ---------------------------------------------------------------- verify_bank
def test_verify_bank_checks_lessons(tmp_path, capsys):
    import shutil

    from scripts import verify_bank
    from tests.conftest import TEST_PACKS_DIR

    base = tmp_path / "packs"
    shutil.copytree(TEST_PACKS_DIR / "mini-k12", base / "mini-k12")
    shutil.copy(TEST_PACKS_DIR / "catalog.yaml", base / "catalog.yaml")
    f = base / "mini-k12/quiz_bank/sorting.yaml"
    f.write_text(f.read_text(encoding="utf-8") + textwrap.indent(textwrap.dedent("""\
          - {id: lz-ok, type: truefalse, lessons: [tb-primary/l4], statement: s, answer: true}
          - {id: lz-k2, type: truefalse, profiles: [k2], lessons: [tb-primary/l4], statement: s, answer: true}
          - {id: lz-nomap, type: truefalse, lessons: [tb-primary/l1], statement: s, answer: true}
          - {id: lz-notb, type: truefalse, lessons: [tb-nope/l1], statement: s, answer: true}
          - {id: lz-nols, type: truefalse, lessons: [tb-primary/l99], statement: s, answer: true}
        """), "  "), encoding="utf-8")
    rc = verify_bank.main(["--pack-dir", str(base / "mini-k12")])
    out = capsys.readouterr().out
    assert rc == 1 and "其中 5 题限定了课" in out
    assert "lz-k2：tb-primary/l4 属于学段 k1" in out
    assert "lz-nomap：tb-primary/l1（第1课 机器也会想）没有映射知识点 sorting" in out
    assert "lz-notb：lessons 里的教材 tb-nope 不存在" in out
    assert "lz-nols：教材 tb-primary 没有课 l99" in out
    assert "lz-ok" not in out
    # 去掉坏题就通过
    text = f.read_text(encoding="utf-8")
    f.write_text("\n".join(ln for ln in text.splitlines() if "lz-" not in ln or "lz-ok" in ln) + "\n", encoding="utf-8")
    assert verify_bank.main(["--pack-dir", str(base / "mini-k12")]) == 0


# ---------------------------------------------------------------- 小游戏台词的预合成配音
def test_game_lines_and_reused_play_gets_voice(anon_client, monkeypatch):
    assert activity.game_lines({"intro": " 开场 \n", "praise": ["好！", "开场"], "hints": ["", "再想想"]}) == ["开场", "好！", "再想想"]
    url = "/api/pack/mini-k12/voice/" + "a" * 40 + ".mp3"
    monkeypatch.setattr(activity, "game_lines", lambda cfg: ["排排队开场"])
    monkeypatch.setattr("app.api.game.voice_url", lambda pack, profile, t: url if t == "排排队开场" else None)
    s = _primary(anon_client)
    r = anon_client.post("/api/lesson/activity", json={"session_id": s["id"], "activity_id": "play",
                                                       "textbook_id": TB, "lesson_id": LESSON}).json()
    assert r["artifact"]["data"] == {"voice_lines": {"排排队开场": url}}
    r2 = anon_client.post("/api/lesson/activity", json={"session_id": s["id"], "activity_id": "play",
                                                        "textbook_id": TB, "lesson_id": LESSON}).json()
    assert r2["reused"] is True and r2["artifact"]["data"]["voice_lines"] == {"排排队开场": url}
    detail = anon_client.get(f"/api/sessions/{s['id']}").json()
    stored = [a for m in detail["messages"] for a in (m["artifacts"] or [])]
    assert stored[-1]["data"]["voice_lines"] == {"排排队开场": url}


def test_real_pack_play_artifacts_carry_voice_files():
    """真实课程包 ys-xxkj-g5 第五单元的小游戏：产物 data.voice_lines 里每个 URL 在磁盘上都有 mp3，
    且模板会念的 intro / praise / hints（去首尾空白）都查得到（流水线已配音时）。"""
    from app.config import PACKS_DIR

    pack = load_pack("k12-ai", base_dir=PACKS_DIR)
    if not (pack.dir / "voice" / "index.json").is_file():
        pytest.skip("本机没有预合成配音（packs/k12-ai/voice/ 不入 git）")
    checked = 0
    for k in range(1, 6):
        lesson = f"u5-{k}"
        sc = pack.scene("ys-xxkj-g5", lesson)
        if sc is None or sc.default:
            continue
        profile = pack.profile("p2")
        for act in sc.activities:
            if act.kind != "play":
                continue
            found = pack.game_config(act.topic, profile.id, act.game, act.config)
            assert found is not None, lesson
            art = activity.play_artifact(pack, profile, act, sc.style or "kid")
            lines = (art.data or {}).get("voice_lines") or {}
            want = activity.game_lines(found[1])
            assert lines, f"{lesson} 的小游戏没有一句预合成配音"
            missing = [t for t in want if t not in lines]
            assert not missing, f"{lesson} 小游戏这些台词没有配音：{missing}"
            for text, url in lines.items():
                assert url.startswith("/api/pack/k12-ai/voice/") and url.endswith(".mp3")
                sha1 = url.rsplit("/", 1)[1][:-4]
                assert pack.voice_path(sha1).is_file(), (text, url)
            # 模板原样念 cfg.intro：配置里的 intro 去首尾空白后就是表的键
            if isinstance(found[1].get("intro"), str) and found[1]["intro"].strip():
                assert found[1]["intro"].strip() in lines
            checked += 1
    assert checked >= 1
