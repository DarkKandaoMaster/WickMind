"""P2-6 讲义 / 习题只给老师：工具按角色给、老师提示词按角色注入、material 三种输出（讲义 / 习题集 / 课件提纲）。"""

from __future__ import annotations

import asyncio
import json

import pytest

from app.agent import generators, orchestrator
from app.agent import quizbank
from app.agent.generators import material
from app.agent.generators.base import GenContext
from app.packs.loader import get_active_pack
from scripts import invite
from tests.authutil import register

TEACHER_FLAG = "你在给任课老师备课"   # tests/packs/mini-ds/prompts/teacher.md 的标题

BANK_YAML = """\
topic: traversal-recursive
items:
  - id: mt-in-01
    type: tree_order
    difficulty: 1
    tags: [simulate]
    source: 自编
    book_page: 148
    prompt: 按中序遍历的访问顺序依次点击结点。
    tree: "ABD##E##C#F##"
    order: in
    explanation: 左子树 → 根 → 右子树。
  - id: mt-cx-01
    type: choice
    difficulty: 2
    tags: [complexity]
    question: 递归遍历 n 个结点的二叉树，时间复杂度是？
    options: ["O(1)", "O(log n)", "O(n)", "O(n²)"]
    answer: 2
    explanation: 每个结点恰好访问一次。
"""

MODEL_ITEMS = {
    "title": "",
    "subtitle": "课后作业",
    "items": [
        {"type": "算法设计", "difficulty": 3, "question": "写递归算法统计二叉树的叶子结点数。",
         "answer": "int Leaf(BiTree T)\n{\n    if (!T) return 0;\n    if (!T->lchild && !T->rchild) return 1;\n    return Leaf(T->lchild) + Leaf(T->rchild);\n}",
         "explanation": "后序框架。", "scoring": "递归出口 2 分；叶子判断 3 分；递归求和 3 分", "ref": "5.5.2"},
        {"type": "手工模拟", "difficulty": 2, "question": "以 ABD##E##C#F## 建立二叉树，写出后序序列。",
         "answer": "DEBFCA", "explanation": "左 → 右 → 根。", "ref": "5.5.1"},
        {"type": "概念题", "difficulty": 1, "question": "", "answer": "空题干会被丢掉"},
    ],
}


def _events(resp):
    return [json.loads(line[6:]) for line in resp.text.splitlines() if line.startswith("data: ")]


def _tool_names(call: dict) -> set[str]:
    return {t["name"] for t in (call.get("tools") or [])}


@pytest.fixture
def no_rag(monkeypatch):
    async def _none(*a, **k):
        return []

    monkeypatch.setattr("app.agent.orchestrator.retriever.retrieve", _none)


@pytest.fixture
def bank(monkeypatch, tmp_path):
    """material 习题集用的临时题库（不往 mini-ds 包里放文件，免得影响练习生成器的其它用例）。"""
    d = tmp_path / "bankpack" / "quiz_bank"
    d.mkdir(parents=True)
    (d / "traversal-recursive.yaml").write_text(BANK_YAML, encoding="utf-8")
    real = quizbank.load_bank
    monkeypatch.setattr(material.quizbank, "load_bank", lambda _pack_dir, tid: real(d.parent, tid))


@pytest.fixture
def media(monkeypatch, tmp_path):
    monkeypatch.setattr(material, "MEDIA_DIR", tmp_path / "media")
    return tmp_path / "media"


def _ctx(topic_id: str | None = "traversal-recursive", references: str = "") -> GenContext:
    pack = get_active_pack()
    return GenContext(pack=pack, profile=pack.profile("undergrad"), topic=pack.topic(topic_id) if topic_id else None,
                      references=references)


# ---------------------------------------------------------------- 工具按角色
def test_generators_for_role():
    p = get_active_pack().profile("undergrad")
    assert "material" in p.modalities
    for role in (None, "student", "", "admin"):
        assert "create_material" not in {g.name for g in generators.generators_for(p, role)}
    teacher = {g.name for g in generators.generators_for(p, "teacher")}
    assert "create_material" in teacher
    # 其它生成器不受角色影响
    assert teacher - {"create_material"} == {g.name for g in generators.generators_for(p)}
    assert "create_material" in {t["name"] for t in generators.tools_for(p, "teacher")}
    assert "create_material" not in {t["name"] for t in generators.tools_for(p)}


def test_lesson_generators_role():
    p = get_active_pack().profile("undergrad")
    done = {"current": None}
    assert "create_material" not in {g.name for g in orchestrator.lesson_generators(p, done)}
    assert "create_material" not in {g.name for g in orchestrator.lesson_generators(p, done, role="student")}
    assert "create_material" in {g.name for g in orchestrator.lesson_generators(p, done, role="teacher")}
    # 推进步骤时学生只给该模态；老师不受步骤门控（全部演示 + 练习 + 编程 + 讲义）
    game = {"current": {"id": "quiz", "kind": "game", "label": "练习"}}
    assert [g.name for g in orchestrator.lesson_generators(p, game, role="student")] == ["create_quiz"]
    assert {g.name for g in orchestrator.lesson_generators(p, game, role="teacher")} == {
        g.name for g in generators.generators_for(p, "teacher")
    }
    assert orchestrator.lesson_generators(p, done, summary_mode=True, role="teacher") == []


def test_teacher_rules_for():
    pack = get_active_pack()
    assert TEACHER_FLAG in orchestrator.teacher_rules_for(pack, "teacher")
    assert orchestrator.teacher_rules_for(pack, "student") == "" and orchestrator.teacher_rules_for(pack, None) == ""


# ---------------------------------------------------------------- /api/chat：工具列表与提示词随角色变化
def test_chat_tools_and_prompt_follow_role(client, fake_llm, no_rag, capsys):
    # 默认的学生账号（conftest 的 client）
    s0 = client.post("/api/sessions", json={}).json()
    client.post("/api/chat", json={"session_id": s0["id"], "text": "出一份 5.5 遍历的讲义"})
    assert "create_material" not in _tool_names(fake_llm[-1]) and "create_quiz" in _tool_names(fake_llm[-1])
    assert TEACHER_FLAG not in fake_llm[-1]["instructions"]

    # 学生
    assert register(client, "teacher_zhou").status_code == 200
    s = client.post("/api/sessions", json={}).json()
    client.post("/api/chat", json={"session_id": s["id"], "text": "出一份 5.5 遍历的讲义"})
    assert "create_material" not in _tool_names(fake_llm[-1])
    assert TEACHER_FLAG not in fake_llm[-1]["instructions"]

    # set-role 之后同一个账号再问：工具与提示词都变了
    invite.main(["set-role", "teacher_zhou", "teacher"])
    assert "teacher" in capsys.readouterr().out
    client.post("/api/chat", json={"session_id": s["id"], "text": "出 10 道习题带答案"})
    assert "create_material" in _tool_names(fake_llm[-1])
    ins = fake_llm[-1]["instructions"]
    assert TEACHER_FLAG in ins and ins.index(TEACHER_FLAG) > ins.index("工作区工具")  # 追加在最后，覆盖前面的规矩

    # 改回学生
    invite.main(["set-role", "teacher_zhou", "student"])
    client.post("/api/chat", json={"session_id": s["id"], "text": "再出一份讲义"})
    assert "create_material" not in _tool_names(fake_llm[-1]) and TEACHER_FLAG not in fake_llm[-1]["instructions"]


def test_lesson_prompt_has_teacher_rules_only_for_teacher(client, fake_llm, no_rag):
    register(client, "stu_a")
    s = client.post("/api/sessions", json={"topic_id": "traversal-recursive"}).json()
    client.post("/api/chat", json={"session_id": s["id"]})  # 开场（讲解步骤：不给工具）
    assert TEACHER_FLAG not in fake_llm[-1]["instructions"] and not fake_llm[-1].get("tools")

    invite.main(["set-role", "stu_a", "teacher"])
    client.post("/api/chat", json={"session_id": s["id"], "text": "继续讲"})
    ins = fake_llm[-1]["instructions"]
    assert "【上课】" in ins and ins.rstrip().endswith(orchestrator.teacher_rules_for(get_active_pack(), "teacher"))
    assert not fake_llm[-1].get("tools")  # 讲解步骤老师也不给工具：上课按步骤给工具的逻辑不变


def _scripted(monkeypatch, call_args: dict, seen: list):
    async def fake_stream(**kw):
        seen.append(kw)
        if kw.get("previous_response_id"):
            yield {"type": "delta", "text": "右侧可以预览、点下载。"}
            yield {"type": "done", "text": "右侧可以预览、点下载。", "usage": {"input": 1, "output": 1}, "response_id": "r2"}
            return
        yield {"type": "delta", "text": "好的。"}
        yield {"type": "tool_call", "call_id": "c1", "name": "create_material",
               "arguments": json.dumps(call_args, ensure_ascii=False)}
        yield {"type": "done", "text": "好的。", "usage": {"input": 1, "output": 1}, "response_id": "r1"}

    monkeypatch.setattr("app.agent.orchestrator.llm.stream_text", fake_stream)


def test_teacher_chat_produces_exercises_docx(client, monkeypatch, no_rag, bank, media):
    gen_calls = []

    async def fake_text(**kw):
        gen_calls.append(kw)
        return json.dumps(MODEL_ITEMS, ensure_ascii=False)

    monkeypatch.setattr(material.llm, "generate_text", fake_text)
    seen: list = []
    _scripted(monkeypatch, {"topic_id": "traversal-recursive", "kind": "exercises", "count": 4}, seen)

    register(client, "teacher_wu")
    invite.main(["set-role", "teacher_wu", "teacher"])
    s = client.post("/api/sessions", json={}).json()
    evs = _events(client.post("/api/chat", json={"session_id": s["id"], "text": "出 4 道 5.5 遍历的习题带答案"}))
    arts = [e["artifact"] for e in evs if e["type"] == "artifact"]
    assert len(arts) == 1, evs
    art = arts[0]
    assert art["kind"] == "material" and art["meta"]["modality"] == "material"
    assert art["data"]["kind"] == "exercises" and art["data"]["format"] == "docx" and art["data"]["format_name"] == "Word 习题集"
    assert art["meta"]["count"] == 4 and art["meta"]["bank_count"] == 2
    assert art["title"] == "5.5 遍历二叉树：先序、中序、后序（递归） 习题"
    assert art["data"]["url"].startswith(f"/api/media/{art['id']}/") and art["data"]["filename"].endswith(".docx")
    assert [x["heading"] for x in art["data"]["sections"]] == ["第一部分 题目（4 道）", "第二部分 答案与解析"]
    assert art["meta"]["brief"].startswith("Word 习题集《") and "第二部分 答案与解析" in art["meta"]["brief"]

    # 模型只补 2 道，且知道题库里已有哪些题、本节教材位置与讲义稿
    assert len(gen_calls) == 1
    inp = gen_calls[0]["input"]
    assert "请补 2 道习题" in inp and "已有题目" in inp and "第 147～149 页" in inp and "中序遍历的递归算法" in inp
    assert "评分要点" in gen_calls[0]["instructions"] and "5 : 3 : 2" in gen_calls[0]["instructions"]

    from docx import Document

    doc = Document(str(media / art["id"] / art["data"]["filename"]))
    text = "\n".join(p.text for p in doc.paragraphs)
    i_q, i_a = text.index("第一部分 题目"), text.index("第二部分 答案与解析")
    assert i_q < i_a and "答案：" in text[i_a:] and "答案：" not in text[:i_a]
    # 题库题：tree_order 改成书面题，答案服务端重算；选择题带选项
    assert "写出下面二叉树的中序遍历序列" in text[:i_a] and "ABD##E##C#F##" in text[:i_a]
    assert "D B E A C F" in text[i_a:] and "D B E A C F" not in text[:i_a]
    assert "C. O(n)" in text[:i_a] and "C（O(n)）" in text[i_a:]
    # 模型补的题：评分要点、出处、参考代码（多行答案按代码排）
    assert "评分要点：递归出口 2 分" in text and "教材 5.5.2" in text and "return Leaf(T->lchild) + Leaf(T->rchild);" in text
    assert "教材第 148 页" in text and "小灯补充" in text
    # 难度从易到难
    assert text.index("（基础") < text.index("（中等") < text.index("（提高")

    # 收尾那一轮拿到的是"已生成"
    assert "已生成" in seen[-1]["input"][0]["output"]


def test_student_cannot_call_material(client, monkeypatch, no_rag, media):
    seen: list = []
    _scripted(monkeypatch, {"topic_id": "traversal-recursive", "kind": "handout"}, seen)
    register(client, "stu_b")
    s = client.post("/api/sessions", json={}).json()
    evs = _events(client.post("/api/chat", json={"session_id": s["id"], "text": "出一份讲义"}))
    assert not [e for e in evs if e["type"] == "artifact"]
    assert seen[-1]["input"][0]["output"] == "未知工具"
    assert not media.exists()


# ---------------------------------------------------------------- 生成器单元：三种输出
def test_exercises_bank_enough_skips_model(monkeypatch, bank, media):
    async def boom(**kw):
        raise AssertionError("题库够数时不应调模型")

    monkeypatch.setattr(material.llm, "generate_text", boom)
    art = asyncio.run(material.MaterialGenerator().run({"topic_id": "traversal-recursive", "kind": "exercises", "count": 2}, _ctx()))
    assert art.meta["count"] == 2 and art.meta["bank_count"] == 2 and "题库 2 道，小灯补充 0 道" in art.data["subtitle"]


def test_exercises_model_failure_falls_back_to_bank(monkeypatch, bank, media):
    async def bad(**kw):
        return "不是 JSON"

    monkeypatch.setattr(material.llm, "generate_text", bad)
    art = asyncio.run(material.MaterialGenerator().run({"topic_id": "traversal-recursive", "kind": "exercises", "count": 5}, _ctx()))
    assert art.meta["count"] == 2  # 只剩题库题
    # 题库也没有时报错（编排器把它变成"生成失败"）
    with pytest.raises(ValueError):
        asyncio.run(material.MaterialGenerator().run({"topic_id": "binary-search", "kind": "exercises"}, _ctx("binary-search")))


HANDOUT = {
    "title": "5.5 遍历二叉树（讲义）",
    "subtitle": "教材 5.5.1",
    "sections": [
        {"heading": "教学目标与重难点", "ref": "教材 5.5.1，第 147 页", "bullets": ["掌握三种递归遍历"], "body": "本讲讲遍历。"},
        {"heading": "例题", "ref": "教材 5.5.1，第 148 页", "bullets": ["中序遍历"], "example": "写出 ABD##E##C#F## 的中序序列",
         "answer": "DBEACF", "notes": "先让学生自己写"},
        {"heading": "板书提纲", "bullets": ["定义", "算法 5.1", "复杂度 O(n)"]},
    ],
}


@pytest.mark.parametrize("kind,fmt,marker", [("handout", "docx", "板书提纲"), ("slides", "pptx", "讲者备注")])
def test_handout_and_slides(monkeypatch, media, kind, fmt, marker):
    calls = []

    async def fake_text(**kw):
        calls.append(kw)
        return json.dumps(HANDOUT, ensure_ascii=False)

    monkeypatch.setattr(material.llm, "generate_text", fake_text)
    art = asyncio.run(material.MaterialGenerator().run(
        {"topic_id": "traversal-recursive", "kind": kind, "focus": "侧重手工模拟"},
        _ctx(references="[1] 教材 5.5.1 遍历二叉树（第 147 页）……"),
    ))
    ins, inp = calls[0]["instructions"], calls[0]["input"]
    assert marker in ins and "kind_" not in ins and "{{" not in ins
    assert "侧重手工模拟" in inp and "中序遍历的递归算法" in inp and "第 147 页" in inp and "算法 5.1" in inp
    assert art.data["kind"] == kind and art.data["format"] == fmt and art.meta["kind"] == kind
    assert art.meta["brief"].startswith(f"{material.KINDS[kind][1]}《5.5 遍历二叉树（讲义）》") and "3. 板书提纲" in art.meta["brief"]
    path = media / art.id / art.data["filename"]
    if fmt == "docx":
        from docx import Document

        text = "\n".join(p.text for p in Document(str(path)).paragraphs)
        assert "教材 5.5.1，第 148 页" in text and "例题：写出" in text and "解答：DBEACF" in text and "教学提示：先让学生自己写" in text
        assert art.data["pages"] == 3
    else:
        from pptx import Presentation

        prs = Presentation(str(path))
        assert len(prs.slides) == 4 and art.data["pages"] == 4
        assert "解答：DBEACF" in prs.slides[2].notes_slide.notes_text_frame.text


def test_legacy_format_args_still_work(monkeypatch, media):
    async def fake_text(**kw):
        return json.dumps(HANDOUT, ensure_ascii=False)

    monkeypatch.setattr(material.llm, "generate_text", fake_text)
    art = asyncio.run(material.MaterialGenerator().run({"title": "t", "format": "pptx", "scope": "x"}, _ctx(None)))
    assert art.data["kind"] == "slides" and art.data["filename"].endswith(".pptx")
    assert material.resolve_kind({"format": "docx"}) == "handout" and material.resolve_kind({"kind": "exercises"}) == "exercises"


def test_tool_spec_requires_topic_and_kind():
    spec = material.MaterialGenerator().tool_spec()
    assert spec["parameters"]["required"] == ["topic_id", "kind"]
    assert spec["parameters"]["properties"]["kind"]["enum"] == ["handout", "exercises", "slides"]
