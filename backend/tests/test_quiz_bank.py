"""题库机制（agent/quizbank.py）+ 练习生成器的题库优先 / 模型补题 / 服务端重算答案 + verify_bank 脚本。

不依赖具体课程包：tmp_path 里造 quiz_bank/*.yaml，Pack / Profile 直接构造。
"""

from __future__ import annotations

import asyncio
import json
import random
import textwrap

import pytest

from app.agent import quizbank
from app.agent.generators import quiz
from app.agent.generators.base import GenContext, widget_config
from app.packs.loader import Pack, Profile

BANK = """\
topic: traversal-recursive
items:
  - id: tr-c-01
    type: choice
    difficulty: 1
    tags: [concept]
    book_page: 147
    question: 先序遍历的访问次序是？
    options: [根左右, 左根右, 左右根]
    answer: 0
    explanation: 先序 = 先访问根。
  - id: tr-tf-01
    type: truefalse
    difficulty: 1
    tags: [concept]
    statement: 中序遍历一定先访问根。
    answer: false
  - id: tr-in-01
    type: tree_order
    difficulty: 1
    tags: [simulate]
    book_page: 148
    prompt: 按中序遍历的访问次序依次点击结点。
    tree: "ABD##E##C#F##"
    order: in
    answer: "DBEACF"
  - id: tr-fill-depth
    type: fill
    difficulty: 2
    tags: [simulate]
    question: 这棵树的深度是？
    tree: "ABD##E##C#F##"
    derive: depth
  - id: tr-fill-cx
    type: fill
    difficulty: 2
    tags: [complexity]
    question: 递归中序遍历的时间复杂度？
    answers: ["O(n)"]
  - id: tr-trace-01
    type: fill
    difficulty: 3
    tags: [trace]
    question: 程序输出？
    code: {lang: c, text: "void f(BiTree T){ if(T){ f(T->lchild); printf(\\"%c\\", T->data); f(T->rchild);} }"}
    answers: ["D B E A C F"]
    normalize: seq
    verify: run
    stdin: "ABD##E##C#F##"
  - id: tr-steps-01
    type: steps
    difficulty: 3
    tags: [simulate, trace]
    prompt: 写出各序列。
    tree: "AB#D##CE###"
    rows:
      - {label: 先序序列, derive: pre}
      - {label: 叶子数, answer: 2, normalize: number}
      - {label: 后序序列, answer: "D B E C A"}
"""


def _write_bank(tmp_path, name="traversal-recursive", text=BANK):
    d = tmp_path / "quiz_bank"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{name}.yaml").write_text(text, encoding="utf-8")
    return tmp_path


def _pack(tmp_path) -> Pack:
    prof = Profile(id="undergrad", name="大学本科", modalities=["chat", "game"], difficulty=3)
    return Pack(id="mini", name="mini", default_profile="undergrad", profiles=[prof], dir=tmp_path)


def _ctx(tmp_path) -> GenContext:
    pack = _pack(tmp_path)
    return GenContext(pack=pack, profile=pack.profiles[0], session_id="")


# ---------------------------------------------------------------- 加载与校验
def test_load_bank_validates_and_normalizes(tmp_path):
    items = quizbank.load_bank(_write_bank(tmp_path), "traversal-recursive")
    assert [it["id"] for it in items][:3] == ["tr-c-01", "tr-tf-01", "tr-in-01"]
    by = {it["id"]: it for it in items}
    assert by["tr-c-01"]["answer"] == 0 and by["tr-c-01"]["book_page"] == 147
    assert by["tr-fill-cx"]["normalize"] == "nospace"
    assert by["tr-steps-01"]["rows"][1]["answer"] == 2
    assert quizbank.load_bank(tmp_path, "no-such-topic") == []


@pytest.mark.parametrize(
    "item, msg",
    [
        ({"id": "x1", "type": "tree_order", "tree": "AB#", "order": "in"}, "扩展先序串"),
        ({"id": "x2", "type": "fill", "question": "q", "answers": []}, "answers 为空"),
        ({"id": "x3", "type": "steps", "prompt": "p", "rows": [{"label": "a", "answer": ""}]}, "answer 为空"),
        ({"id": "x4", "type": "choice", "question": "q", "options": ["a", "b"], "answer": 5}, "下标"),
        ({"id": "x5", "type": "fill", "question": "q", "answer": ["1"]}, "不认识的字段"),
        ({"id": "x6", "type": "tree_order", "tree": "A##", "order": "zig"}, "order"),
        ({"id": "x7", "type": "fill", "question": "q", "derive": "depth"}, "需要 tree"),
        ({"id": "x8", "type": "choice", "tags": ["fun"], "question": "q", "options": ["a", "b"], "answer": 0}, "tags"),
        ({"type": "truefalse", "statement": "s", "answer": True}, "缺 id"),
    ],
)
def test_validate_item_errors_carry_file_and_id(item, msg):
    with pytest.raises(quizbank.BankError) as e:
        quizbank.validate_item(item, strict=True, where="t.yaml")
    assert msg in str(e.value) and "t.yaml" in str(e.value)


def test_load_file_rejects_topic_mismatch_and_dup_ids(tmp_path):
    _write_bank(tmp_path, "other", BANK)
    with pytest.raises(quizbank.BankError, match="与文件名不一致"):
        quizbank.load_file(tmp_path / "quiz_bank" / "other.yaml")
    dup = "topic: a\nitems:\n  - {id: d1, type: truefalse, statement: s, answer: true}\n  - {id: d1, type: truefalse, statement: t, answer: false}\n"
    _write_bank(tmp_path, "a", dup)
    with pytest.raises(quizbank.BankError, match="d1"):
        quizbank.load_bank(tmp_path, "a")


def test_choice_answer_letter_and_truefalse_words():
    it = quizbank.validate_item({"id": "c", "type": "choice", "question": "q", "options": ["a", "b", "c"], "answer": "C"})
    assert it["answer"] == 2
    it = quizbank.validate_item({"id": "t", "type": "truefalse", "statement": "s", "answer": "错"})
    assert it["answer"] is False


# ---------------------------------------------------------------- 归一化
@pytest.mark.parametrize(
    "a, b, mode, same",
    [
        ("O( N )", "o(n)", "nospace", True),
        ("Ｏ（ｎ）", "O(n)", "nospace", True),   # 全角 → 半角
        ("abc", "ABC", "exact", False),
        (" abc ", "abc", "exact", True),
        ("3", "3.0", "number", True),
        ("３", "3", "number", True),
        ("0.5", ".5", "number", True),
        ("2", "3", "number", False),
        ("A B D", "abd", "seq", True),
        ("A,B,D", "A→B→D", "seq", True),
        ("A -> B -> D", "ABD", "seq", True),
        ("ABD", "ADB", "seq", False),
        ("D,E,F", "F E D", "set", True),
        ("FED", "D、E、F", "set", True),
        ("D,E", "D,E,F", "set", False),
    ],
)
def test_normalize_modes(a, b, mode, same):
    assert (quizbank.normalize_answer(a, mode) == quizbank.normalize_answer(b, mode)) is same


# ---------------------------------------------------------------- 服务端重算
def test_resolve_recomputes_tree_answers():
    it = quizbank.resolve(quizbank.validate_item({"id": "t", "type": "tree_order", "tree": "ABD##E##C#F##", "order": "post", "answer": "ZZZ"}))
    assert it["answer"] == ["D", "E", "B", "F", "C", "A"]
    f = quizbank.resolve(quizbank.validate_item({"id": "f", "type": "fill", "question": "q", "tree": "ABD##E##C#F##", "derive": "leaves", "answers": ["9"]}))
    assert f["answers"] == ["3"] and f["normalize"] == "number" and f["accept"] == ["3"] and "derive" not in f
    s = quizbank.resolve(quizbank.validate_item({
        "id": "s", "type": "steps", "prompt": "p", "tree": "AB#D##CE###",
        "rows": [{"label": "层次", "derive": "level"}, {"label": "深度", "derive": "depth"}, {"label": "x", "answer": ["甲", "乙"]}],
    }))
    assert s["rows"][0]["answer"] == "A B C D E" and s["rows"][0]["accept"] == ["abcde"]
    assert s["rows"][1]["accept"] == ["3"] and s["rows"][2]["accept"] == ["甲", "乙"]
    w = quizbank.resolve(quizbank.validate_item({"id": "w", "type": "fill", "question": "q", "array": [5, 29, 7, 8, 14, 23, 3, 11], "derive": "wpl"}))
    assert w["answers"] == ["271"]


# ---------------------------------------------------------------- 抽题
def _many():
    items = []
    for tag in quizbank.TAGS:
        for k in range(4):
            items.append({"id": f"{tag}-{k}", "type": "truefalse", "statement": "s", "answer": True, "tags": [tag], "difficulty": 1 + k % 3})
    return items


def test_pick_excludes_done_and_mixes_tags():
    items = _many()
    got = quizbank.pick(items, 8, exclude_ids={"concept-0", "trace-0"}, rng=random.Random(1))
    ids = [it["id"] for it in got]
    assert len(ids) == 8 and len(set(ids)) == 8 and not {"concept-0", "trace-0"} & set(ids)
    assert {it["tags"][0] for it in got} == set(quizbank.TAGS)  # 8 题 4 类，各至少 1
    assert [it["difficulty"] for it in got] == sorted(it["difficulty"] for it in got)  # 从易到难


def test_pick_prefers_requested_tags_then_fills():
    items = _many()
    got = quizbank.pick(items, 6, tags=["complexity"], rng=random.Random(2), difficulty_spread=False)
    assert [it["tags"][0] for it in got[:4]] == ["complexity"] * 4 and len(got) == 6
    assert quizbank.pick(items, 5, exclude_ids={it["id"] for it in items}) == []


def test_done_item_ids_from_quiz_result_events():
    from app.db import base as dbbase
    from app.learner import service

    dbbase.reset_for_tests("sqlite://")
    db = dbbase.get_session_factory()()
    try:
        pl = {"total": 2, "correct": 1, "items": [{"i": 0, "item_id": "a1", "correct": True}, {"i": 1, "item_id": "a2", "correct": False}, {"i": 2}]}
        service.record_event(db, pack_id="p", profile_id="u", kind="quiz_result", topic_id="t1", payload=pl, user_id="U1")
        service.record_event(db, pack_id="p", profile_id="u", kind="quiz_result", topic_id="t2", payload={"total": 1, "correct": 1, "items": [{"item_id": "b1"}]}, user_id="U1")
        service.record_event(db, pack_id="p", profile_id="u", kind="quiz_result", topic_id="t1", payload={"total": 1, "correct": 1, "items": [{"item_id": "c1"}]}, user_id="U3")
        assert quizbank.done_item_ids(db, "U1", "p", "u", "t1") == {"a1", "a2"}
        assert quizbank.done_item_ids(db, "U3", "p", "u", "t1") == {"c1"}
        assert quizbank.done_item_ids(db, None, "p", "u", "t1") == set()  # 不知道是谁 = 没做过
        import pytest

        with pytest.raises(ValueError):  # 学习记录必须属于一个账号
            service.record_event(db, pack_id="p", profile_id="u", kind="quiz_result", topic_id="t1", payload=pl, user_id=None)
        assert quizbank.done_item_ids(db, "U2", "p", "u", "t1") == set()
    finally:
        db.close()


# ---------------------------------------------------------------- 生成器
def _no_model(monkeypatch):
    async def boom(**kw):
        raise AssertionError("题库够用时不应调用模型")

    monkeypatch.setattr("app.agent.llm.generate_text", boom)


def test_quiz_generator_uses_bank_only_when_enough(tmp_path, monkeypatch):
    _write_bank(tmp_path)
    _no_model(monkeypatch)
    monkeypatch.setattr(quiz, "_done_ids", lambda ctx, tid: {"tr-tf-01"})
    art = asyncio.run(quiz.QuizGenerator().run({"topic_id": "traversal-recursive", "title": "遍历练习", "count": 6}, _ctx(tmp_path)))
    cfg = widget_config(art.html)
    ids = [it["id"] for it in cfg["items"]]
    assert len(ids) == 6 and "tr-tf-01" not in ids
    assert all({"id", "type", "tags"} <= set(it) for it in cfg["items"])
    by = {it["id"]: it for it in cfg["items"]}
    assert by["tr-in-01"]["answer"] == list("DBEACF") and by["tr-in-01"]["book_page"] == 148
    assert by["tr-fill-depth"]["accept"] == ["3"]
    assert "verify" not in by["tr-trace-01"] and "stdin" not in by["tr-trace-01"]
    assert [it["difficulty"] for it in cfg["items"]] == sorted(it["difficulty"] for it in cfg["items"])
    assert art.meta["bank_count"] == 6 and art.meta["item_ids"] == ids
    assert "正确答案" in art.meta["brief"] and "教材第 148 页" in art.meta["brief"]


def test_quiz_generator_model_fills_gap_with_server_answers(tmp_path, monkeypatch):
    _write_bank(tmp_path)
    # 课程专属的出题约定（扩展先序串等）放在课程包 prompts/quiz_notes.md，由 Pack.generator_notes 注入
    (tmp_path / "prompts").mkdir(exist_ok=True)
    (tmp_path / "prompts" / "quiz_notes.md").write_text("- 二叉树一律用扩展先序串表示。\n", encoding="utf-8")
    monkeypatch.setattr(quiz, "_done_ids", lambda ctx, tid: set())
    calls = []
    model_json = {
        "title": "补题", "intro": "练遍历", "praise": "好",
        "items": [
            {"type": "tree_order", "difficulty": 1, "tags": ["simulate"], "prompt": "先序点击", "tree": "ABD##E##C#F##", "order": "pre", "answer": ["F", "C", "A"]},
            {"type": "steps", "difficulty": 2, "tags": ["simulate"], "prompt": "写序列", "tree": "AB##C##",
             "rows": [{"label": "后序", "derive": "post", "answer": "A B C"}]},
            {"type": "fill", "difficulty": 2, "question": "结点数？", "tree": "AB##C##", "derive": "nodes", "answers": ["99"], "book_page": 999},
            {"type": "tree_order", "tree": "A#", "order": "in"},     # 坏树：丢掉
            {"type": "choice", "question": "q", "options": ["a"], "answer": 0},  # 选项不足：丢掉
        ],
    }

    async def fake_generate(**kw):
        calls.append(kw)
        return "```json\n" + json.dumps(model_json, ensure_ascii=False) + "\n```"

    monkeypatch.setattr("app.agent.llm.generate_text", fake_generate)
    art = asyncio.run(quiz.QuizGenerator().run({"topic_id": "traversal-recursive", "title": "遍历", "count": 10}, _ctx(tmp_path)))
    cfg = widget_config(art.html)
    assert len(calls) == 1 and "出 3 道题" in calls[0]["input"]
    assert len(cfg["items"]) == 10 and all(it.get("id") for it in cfg["items"])
    gen = [it for it in cfg["items"] if it["id"].startswith("gen-")]
    assert len(gen) == 3
    to = next(it for it in gen if it["type"] == "tree_order")
    assert to["answer"] == ["A", "B", "D", "E", "C", "F"]           # 模型给的错答案被重算覆盖
    st = next(it for it in gen if it["type"] == "steps")
    assert st["rows"][0]["answer"] == "B C A"
    fl = next(it for it in gen if it["type"] == "fill")
    assert fl["answers"] == ["3"] and "book_page" not in fl              # 不许模型编页码
    assert art.meta["bank_count"] == 7
    assert "扩展先序串" in calls[0]["instructions"] and "不要编造教材页码" in calls[0]["instructions"]


def test_quiz_generator_falls_back_to_done_items_when_model_fails(tmp_path, monkeypatch):
    _write_bank(tmp_path)
    all_ids = {"tr-c-01", "tr-tf-01", "tr-in-01", "tr-fill-depth", "tr-fill-cx", "tr-trace-01", "tr-steps-01"}
    monkeypatch.setattr(quiz, "_done_ids", lambda ctx, tid: all_ids - {"tr-c-01"})

    async def boom(**kw):
        raise RuntimeError("离线")

    monkeypatch.setattr("app.agent.llm.generate_text", boom)
    art = asyncio.run(quiz.QuizGenerator().run({"topic_id": "traversal-recursive", "title": "t", "count": 5}, _ctx(tmp_path)))
    cfg = widget_config(art.html)
    ids = [it["id"] for it in cfg["items"]]
    assert len(ids) == 5 and "tr-c-01" in ids and len(set(ids)) == 5


def test_quiz_generator_without_bank_still_raises_when_model_fails(tmp_path, monkeypatch):
    async def boom(**kw):
        raise RuntimeError("离线")

    monkeypatch.setattr("app.agent.llm.generate_text", boom)
    with pytest.raises(RuntimeError):
        asyncio.run(quiz.QuizGenerator().run({"topic_id": "nothing", "title": "t"}, _ctx(tmp_path)))


def test_verify_hook_overrides_or_drops_trace_items(tmp_path, monkeypatch):
    _write_bank(tmp_path)
    _no_model(monkeypatch)
    monkeypatch.setattr(quiz, "_done_ids", lambda ctx, tid: set())
    seen = []

    async def hook(item):
        seen.append(item["id"])
        return ["D B E A C F"]

    monkeypatch.setattr(quiz, "verify_hook", hook)
    art = asyncio.run(quiz.QuizGenerator().run({"topic_id": "traversal-recursive", "title": "t", "count": 7}, _ctx(tmp_path)))
    assert seen == ["tr-trace-01"]
    tr = next(it for it in widget_config(art.html)["items"] if it["id"] == "tr-trace-01")
    assert tr["accept"] == ["dbeacf"]
    monkeypatch.setattr(quiz, "verify_hook", lambda item: None)  # 跑不通 → 丢掉
    art = asyncio.run(quiz.QuizGenerator().run({"topic_id": "traversal-recursive", "title": "t", "count": 7}, _ctx(tmp_path)))
    assert "tr-trace-01" not in [it["id"] for it in widget_config(art.html)["items"]]


def test_tool_spec_has_tags_and_count_default():
    spec = quiz.QuizGenerator().tool_spec()
    props = spec["parameters"]["properties"]
    assert props["tags"]["items"]["enum"] == list(quizbank.TAGS)
    assert "默认 6" in props["count"]["description"] and spec["parameters"]["required"] == ["topic_id", "title"]


def test_html_template_has_new_types_and_payload_fields():
    html = quiz.render_html({"title": "t", "items": [], "topicId": "x"})
    for needle in ("renderFill", "renderTreeOrder", "renderSteps", "item_id: it.id", "tags: it.tags", "教材第 "):
        assert needle in html


# ---------------------------------------------------------------- verify_bank
def test_verify_bank_script(tmp_path, capsys):
    from scripts import verify_bank

    assert verify_bank.main(["--pack-dir", str(tmp_path)]) == 0           # 没有题库：提示后正常退出
    assert "跳过" in capsys.readouterr().out
    _write_bank(tmp_path)
    (tmp_path / "syllabus.yaml").write_text(textwrap.dedent("""\
        - id: ch5
          number: 5
          topics:
            - {id: traversal-recursive, number: "5.5", title: 遍历, steps: [preview, quiz, code, summary]}
            - {id: huffman, number: "5.7", title: 哈夫曼, optional: true}
        """), encoding="utf-8")
    rc = verify_bank.main(["--pack-dir", str(tmp_path), "--chapters", "5"])
    out = capsys.readouterr().out
    assert rc == 0 and "待 C 运行器校验" in out and "tr-trace-01" in out and "只有 7 题" in out and "huffman" in out
    assert verify_bank.main(["--pack-dir", str(tmp_path), "--strict"]) == 1
    capsys.readouterr()
    bad = BANK.replace('answer: "DBEACF"', 'answer: "ABDECF"')
    _write_bank(tmp_path, text=bad)
    _write_bank(tmp_path, "huffman", "topic: huffman\nitems:\n  - {id: tr-in-01, type: truefalse, statement: s, answer: true}\n")
    rc = verify_bank.main(["--pack-dir", str(tmp_path)])
    out = capsys.readouterr().out
    assert rc == 1 and "不一致" in out and "重复" in out
