"""工作区内容进入小灯上下文：产物说明（brief）、brief_of 兜底、ChatIn.workspace、系统提示注入与给答案的规矩。"""

from __future__ import annotations

import asyncio
import json

from app.agent import orchestrator
from app.agent.generators import animation, codelab, material, quiz, storybook
from app.agent.generators.base import BRIEF_LIMIT, Artifact, GenContext, brief_of, truncate, widget_config
from app.api.schemas import ChatIn
from app.config import PACKS_DIR
from app.db import base as dbbase
from app.db.models import Message
from app.packs.loader import get_active_pack

QUIZ_CFG = {
    "title": "AI 能与不能",
    "intro": "来试试",
    "items": [
        {"type": "choice", "question": "下面哪件事 AI 最擅长？", "options": ["真正理解笑话", "从大量照片里认出猫", "知道杯子会碎"], "answer": 1, "explanation": "认图是找规律。"},
        {"type": "truefalse", "statement": "AI 和人一样有常识。", "answer": False, "explanation": "AI 没有真正的常识。"},
        {"type": "match", "prompt": "连一连", "pairs": [["认图", "找规律"], ["讲笑话", "要常识"]], "explanation": "看是不是找规律。"},
        {"type": "order", "prompt": "排一排", "steps": ["收集例子", "训练", "预测"], "explanation": "先有例子才能学。"},
    ],
}
CODE_CFG = {
    "title": "加权求和",
    "goal": "补全 weighted_sum，返回加权和再加偏置 b。",
    "starterCode": "def weighted_sum(x, w, b):\n    return 0  # TODO\n",
    "solution": "def weighted_sum(x, w, b):\n    return sum(a * c for a, c in zip(x, w)) + b\nprint(weighted_sum([1, 2], [3, 4], 1))\n",
    "expectedOutput": "12\n",
    "checkCode": "# 有偏置\nassert weighted_sum([1], [1], 1) == 2, \"别忘了加 b\"",
    "hints": ["想想公式里还有哪一项", "return 前加上 b"],
}
STORY_CFG = {
    "title": "小机认水果",
    "pages": [{"text": "小机第一次见到苹果。", "scene": "s"}, {"text": "它看了很多苹果，\n终于认出来了。", "scene": "s", "takeaway": "例子越多认得越准"}],
    "takeaway": "机器靠大量例子学会认东西",
}
MATERIAL_DATA = {
    "format": "pptx",
    "format_name": "PPT 课件",
    "subtitle": "入门",
    "sections": [
        {"heading": "什么是决策树", "bullets": ["一连串是/否问题", "叶子就是答案"], "notes": ""},
        {"heading": "动手画一棵", "bullets": [], "notes": ""},
    ],
}
ANIM_HTML = (
    '<!DOCTYPE html><html><head><style>body{color:red}</style></head><body><h1>冒泡排序</h1>'
    '<script type="application/json" id="widget-config">'
    + json.dumps({
        "type": "animation", "title": "冒泡排序：大的往后冒", "description": "相邻两个比一比，大的往后挪。",
        "variables": [{"name": "speed", "label": "速度", "min": 1, "max": 10, "default": 3, "unit": ""}],
        "steps": ["从最左边开始比", "左边大就交换", "一轮后最大的到最后"],
    }, ensure_ascii=False)
    + "</script><div id=\"caption\">点开始</div><script>var x=1;</script></body></html>"
)


def _events(resp):
    return [json.loads(line[len("data: ") :]) for line in resp.text.splitlines() if line.startswith("data: ")]


# ---------------------------------------------------------------- brief 生成
def test_truncate():
    assert truncate("  abc  ", 5) == "abc"
    assert truncate("一二三四五六", 4) == "一二三四……"


def test_quiz_brief():
    b = quiz.build_brief(quiz.parse_config(json.dumps(QUIZ_CFG, ensure_ascii=False)))
    assert "共 4 题" in b
    assert "第 1 题（单选）：下面哪件事 AI 最擅长？" in b
    assert "A. 真正理解笑话 / B. 从大量照片里认出猫 / C. 知道杯子会碎" in b
    assert "正确答案：B（从大量照片里认出猫）" in b and "解析：认图是找规律。" in b
    assert "第 2 题（判断）：AI 和人一样有常识。" in b and "正确答案：错" in b
    assert "第 3 题（连线）" in b and "认图 — 找规律；讲笑话 — 要常识" in b
    assert "第 4 题（排序）" in b and "正确顺序：收集例子 → 训练 → 预测" in b


def test_codelab_brief_and_two_hints():
    cfg = codelab.parse_config(json.dumps({**CODE_CFG, "hints": ["一", "二", "三", ""]}, ensure_ascii=False))
    assert cfg["hints"] == ["一", "二"]  # 最多两条提示：两次提示后才出现"看答案"
    b = codelab.build_brief({**cfg, "hints": CODE_CFG["hints"]})
    for part in ("编程练习《加权求和》", "题目：补全 weighted_sum", "起始代码：\ndef weighted_sum", "参考答案：\n",
                 "zip(x, w)) + b", "检查代码：\n# 有偏置", "提示：1. 想想公式里还有哪一项；2. return 前加上 b", "期望输出：\n12"):
        assert part in b, part
    assert codelab.parse_config('{"title":"x","goal":"y","starterCode":"z","solution":"s"}')["hints"] == []


def test_codelab_prompt_asks_for_two_hints():
    text = (codelab.TEMPLATES_DIR / "generators" / "codelab.md").read_text(encoding="utf-8")
    assert '"hints": ["提示 1（只指方向）", "提示 2（更具体，几乎给出关键代码）"]' in text


def test_storybook_brief():
    b = storybook.build_brief(STORY_CFG)
    assert "绘本《小机认水果》，共 2 页" in b
    assert "第 1 页：小机第一次见到苹果。" in b
    assert "第 2 页：它看了很多苹果， 终于认出来了。" in b  # 页内换行压成空格，一页一行
    assert "例子越多认得越准" in b and "读完点题：机器靠大量例子学会认东西" in b


def test_material_brief():
    b = material.build_brief(MATERIAL_DATA, "决策树课件")
    assert b.startswith("PPT 课件《决策树课件》（入门），共 2 节")
    assert "1. 什么是决策树：一连串是/否问题；叶子就是答案" in b and "2. 动手画一棵" in b


def test_animation_brief_from_widget_config_and_fallback():
    b = animation.animation_brief(ANIM_HTML, "x")
    assert "动画《冒泡排序：大的往后冒》" in b and "演示了什么：相邻两个比一比，大的往后挪。" in b
    assert "分 3 步" in b and "第 2 步：左边大就交换" in b and "可调参数：速度 1～10，默认 3" in b
    # 没有 widget-config：退回去标签的可见文字（不含 style / script）
    plain = '<html><head><style>.a{color:red}</style></head><body><h1>查找</h1><p>一个一个找 &amp; 对半找</p><script>var q=1</script></body></html>'
    fb = animation.animation_brief(plain, "查找动画")
    assert fb == "动画《查找动画》页面上的文字：查找 一个一个找 & 对半找"
    long = "<body>" + "字" * 2000 + "</body>"
    assert animation.animation_brief(long, "t").endswith("字……") and len(animation.animation_brief(long, "t")) < 900


def test_brief_is_capped():
    cfg = {**QUIZ_CFG, "items": QUIZ_CFG["items"] * 20}
    b = quiz.build_brief(cfg)
    assert BRIEF_LIMIT - 10 < len(b) <= BRIEF_LIMIT + 2 and b.endswith("……")


# ---------------------------------------------------------------- 生成器把 brief 写进 meta
def _ctx():
    pack = get_active_pack()
    return GenContext(pack=pack, profile=pack.profile("p2"))


def test_generators_write_meta_brief(monkeypatch):
    async def fake_text(**kw):
        return json.dumps(QUIZ_CFG, ensure_ascii=False)

    monkeypatch.setattr("app.agent.generators.quiz.llm.generate_text", fake_text)
    art = asyncio.run(quiz.QuizGenerator().run({"topic_id": "sorting", "title": "t", "focus": "f"}, _ctx()))
    assert art.meta["brief"] == quiz.build_brief(QUIZ_CFG) and "正确答案：B" in art.meta["brief"]

    async def fake_code(**kw):
        return json.dumps(CODE_CFG, ensure_ascii=False)

    monkeypatch.setattr("app.agent.generators.codelab.llm.generate_text", fake_code)
    art = asyncio.run(codelab.CodelabGenerator().run({"title": "t", "task": "x"}, _ctx()))
    assert "参考答案" in art.meta["brief"] and "期望输出：\n12" in art.meta["brief"]

    async def fake_stream(**kw):
        yield ANIM_HTML

    monkeypatch.setattr("app.agent.generators.animation.llm.stream_generate", fake_stream)
    art = asyncio.run(animation.AnimationGenerator().run(
        {"topic_id": "sorting", "title": "冒泡", "concept_overview": "x", "key_points": ["a"], "design_idea": "y"}, _ctx()))
    assert "第 3 步：一轮后最大的到最后" in art.meta["brief"]

    async def fake_story(**kw):
        return json.dumps(STORY_CFG, ensure_ascii=False)

    async def no_media(cfg, artifact_id, **kw):
        return cfg

    monkeypatch.setattr("app.agent.generators.storybook.llm.generate_text", fake_story)
    monkeypatch.setattr("app.agent.generators.storybook.produce_media", no_media)
    art = asyncio.run(storybook.StorybookGenerator().run({"title": "t", "lesson": "x"}, _ctx()))
    assert "第 1 页：小机第一次见到苹果。" in art.meta["brief"]


def test_material_generator_writes_brief(monkeypatch, tmp_path):
    async def fake_text(**kw):
        return json.dumps({"title": "决策树课件", "sections": MATERIAL_DATA["sections"]}, ensure_ascii=False)

    monkeypatch.setattr("app.agent.generators.material.llm.generate_text", fake_text)
    monkeypatch.setattr(material, "MEDIA_DIR", tmp_path)
    art = asyncio.run(material.MaterialGenerator().run({"title": "t", "format": "docx", "scope": "x"}, _ctx()))
    assert art.meta["brief"].startswith("Word 讲义《决策树课件》") and "1. 什么是决策树" in art.meta["brief"]


# ---------------------------------------------------------------- brief_of 兜底
def test_brief_of_prefers_meta_and_recomputes_for_old_artifacts():
    assert brief_of({"kind": "html", "title": "x", "html": ANIM_HTML, "meta": {"brief": "现成的说明"}}) == "现成的说明"

    old_quiz = {"kind": "html", "title": "t", "html": quiz.render_html(QUIZ_CFG), "meta": {"generator": "create_quiz"}}
    assert "正确答案：B（从大量照片里认出猫）" in brief_of(old_quiz)
    # 连 generator 都没有：按 widget-config 的形状认出是练习 / 编程 / 绘本
    assert "第 2 题（判断）" in brief_of({**old_quiz, "meta": {}})
    old_code = {"kind": "html", "title": "t", "html": codelab.render_html(codelab.parse_config(json.dumps(CODE_CFG, ensure_ascii=False))), "meta": {}}
    assert "参考答案" in brief_of(old_code)
    old_story = {"kind": "html", "title": "t", "html": storybook.render_html(storybook.parse_config(json.dumps(STORY_CFG, ensure_ascii=False))), "meta": {}}
    assert "第 2 页" in brief_of(old_story)
    old_material = {"kind": "material", "title": "决策树课件", "data": MATERIAL_DATA, "meta": {}}
    assert "1. 什么是决策树" in brief_of(old_material)
    assert "分 3 步" in brief_of({"kind": "html", "title": "t", "html": ANIM_HTML, "meta": {"modality": "animation"}})
    # 什么都解析不出来：去标签文字
    assert brief_of({"kind": "html", "title": "t", "html": "<p>你好</p>", "meta": {}}) == "动画《t》页面上的文字：你好"
    assert brief_of({"kind": "html", "title": "t", "meta": {}}) == "动画《t》"


def test_brief_of_prebuilt_demo_animations():
    """tools/seed_demo.py 种入的手写动画没存 brief：现算出来要带说明与步骤。"""
    files = sorted((PACKS_DIR / get_active_pack().id / "prebuilt" / "animations").glob("*.html"))
    assert files
    for f in files:
        html = f.read_text(encoding="utf-8")
        cfg = widget_config(html)
        b = brief_of({"kind": "html", "title": cfg["title"], "html": html, "meta": {"generator": "create_animation"}})
        assert cfg["description"] in b and "第 1 步" in b, f.name


# ---------------------------------------------------------------- ChatIn / 注入
def test_chat_in_accepts_workspace():
    body = ChatIn.model_validate({"session_id": "s", "text": "这题为什么错", "workspace": {
        "artifact_id": "a1", "summary": "第 2 题 / 4", "detail": {"本题": "AI 和人一样有常识。"}}})
    assert body.workspace.artifact_id == "a1" and body.workspace.detail == {"本题": "AI 和人一样有常识。"}
    assert ChatIn.model_validate({"session_id": "s", "workspace": {"artifact_id": "a1"}}).workspace.summary is None
    assert ChatIn.model_validate({"session_id": "s"}).workspace is None


def _add_artifact(session_id: str, art: dict) -> None:
    db = dbbase.get_session_factory()()
    try:
        db.add(Message(session_id=session_id, seq=5, role="assistant", content="右边是练习。", artifacts=[art]))
        db.commit()
    finally:
        db.close()


QUIZ_ART = Artifact(kind="html", title="AI 能与不能", html=quiz.render_html(QUIZ_CFG),
                    meta={"generator": "create_quiz", "modality": "game", "brief": quiz.build_brief(QUIZ_CFG)}, id="quiz0001").to_dict()
WS = {
    "artifact_id": "quiz0001",
    "summary": "第 2 题 / 4，本题已答：选了 对，答错",
    "detail": {"本题": "AI 和人一样有常识。（判断）", "本题作答": "选了 对（错，正确答案 错）", "空的": "  "},
}


def test_workspace_injected_into_free_chat(client, fake_llm):
    s = client.post("/api/sessions", json={"profile_id": "p2"}).json()
    _add_artifact(s["id"], QUIZ_ART)

    r = client.post("/api/chat", json={"session_id": s["id"], "text": "这题为什么错", "workspace": WS})
    assert _events(r)[-1]["type"] == "done"
    ins = fake_llm[-1]["instructions"]
    assert "# 学生右侧正在看的内容" in ins
    assert "模态：练习 · 标题：《AI 能与不能》" in ins
    assert "内容说明：\n练习《AI 能与不能》" in ins and "正确答案：B（从大量照片里认出猫）" in ins
    assert "学生此刻的状态：第 2 题 / 4，本题已答：选了 对，答错" in ins
    assert "- 本题作答：选了 对（错，正确答案 错）" in ins and "空的" not in ins
    # 历史里其它产物仍只留标题
    assert all("正确答案" not in m["content"] for m in fake_llm[-1]["input"])

    # artifact_id 找不到 → 不注入；不带 workspace → 不注入
    client.post("/api/chat", json={"session_id": s["id"], "text": "这题呢", "workspace": {"artifact_id": "nope"}})
    assert "学生右侧正在看的内容" not in fake_llm[-1]["instructions"]
    client.post("/api/chat", json={"session_id": s["id"], "text": "再问一句"})
    assert "学生右侧正在看的内容" not in fake_llm[-1]["instructions"]

    # 只有 artifact_id（没收到过 WIDGET_STATE 的产物）：注入说明，不写状态行
    client.post("/api/chat", json={"session_id": s["id"], "text": "讲讲这个", "workspace": {"artifact_id": "quiz0001"}})
    ins = fake_llm[-1]["instructions"]
    assert "正确答案：B" in ins and "学生此刻的状态" not in ins


def test_workspace_injected_into_lesson(client, fake_llm):
    s = client.post("/api/sessions", json={"profile_id": "p2", "topic_id": "ai-can-cannot"}).json()
    _add_artifact(s["id"], QUIZ_ART)
    client.post("/api/chat", json={"session_id": s["id"], "text": "这题选什么", "workspace": WS})
    ins = fake_llm[-1]["instructions"]
    assert "【上课】" in ins and "# 学生右侧正在看的内容" in ins and "学生此刻的状态：第 2 题 / 4" in ins
    assert "不调用工具" in ins


def test_workspace_text_limits(client):
    from app.db.models import ChatSession

    s = ChatSession(pack_id="x", profile_id="p2", title="")
    s.messages = [Message(session_id="s", seq=0, role="assistant", content="",
                          artifacts=[{**QUIZ_ART, "meta": {**QUIZ_ART["meta"], "brief": "说" * 3000}}])]
    text = orchestrator.workspace_text(s, {"artifact_id": "quiz0001", "summary": "s" * 500,
                                           "detail": {"当前代码": "x = 1\n" * 1000, "最近一次报错": "NameError: y"}})
    assert len(text) <= orchestrator.WORKSPACE_LIMIT + 2
    assert "说" * 1000 in text  # brief 用存下来的（已截断过）；这里特意塞长的，总长仍被截住
    assert orchestrator.workspace_text(s, {"artifact_id": "quiz0001", "detail": {"当前代码": "a = 1\nb = 2"}}).endswith(
        "- 当前代码：\na = 1\nb = 2")
    assert orchestrator.workspace_text(s, None) == "" and orchestrator.workspace_text(s, {"artifact_id": "zz"}) == ""


def test_answer_rules_in_templates():
    pack = get_active_pack()
    profile = pack.profile("p2")
    plain = orchestrator.build_system_prompt(pack, profile)
    assert "学生右侧正在看的内容" not in plain
    ins = orchestrator.build_system_prompt(pack, profile, workspace="模态：练习 · 标题：《x》")
    for needle in ("# 学生右侧正在看的内容", "模态：练习 · 标题：《x》", "练习还没交卷时", "绝不要说\"我不能告诉你\"",
                   "回我一句「确认」就告诉你", "同一道题", "前两次求助（包括\"直接给我答案\"这种说法）只给提示", "第三次求助", "回我一句「确认」就贴给你", "不要把题干或正确的配对", "这不算给答案",
                   "不要**提\"配置 / 内容说明 / 状态 / brief\""):
        assert needle in ins, needle
    lesson_tpl = (orchestrator.prompts.TEMPLATES_DIR / "lesson.md").read_text(encoding="utf-8")
    assert "{{#if workspace}}" in lesson_tpl and "前两次求助（包括\"直接给我答案\"这种说法）只给提示" in lesson_tpl and "绝不要说\"我不能告诉你\"" in lesson_tpl


def test_animation_prompt_asks_for_widget_state():
    text = (orchestrator.prompts.TEMPLATES_DIR / "generators" / "animation.md").read_text(encoding="utf-8")
    assert "type: 'WIDGET_STATE', widget: 'animation', summary: summary" in text
    assert "'参数'" in text and '"description"' in text and '"steps"' in text
