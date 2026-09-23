import json

from app.agent import generators
from app.agent.generators.base import clean_html
from app.packs.loader import get_active_pack


def _events(resp):
    return [json.loads(line[6:]) for line in resp.text.splitlines() if line.startswith("data: ")]


def test_clean_html_strips_fence_and_trailing_junk():
    raw = "```html\n<!DOCTYPE html><html><body>hi</body></html>\n```\n后记"
    assert clean_html(raw) == "<!DOCTYPE html><html><body>hi</body></html>"
    assert clean_html("说明：\n<html><body>x</body></html>") == "<html><body>x</body></html>"


def test_tools_follow_profile_modalities():
    pack = get_active_pack()
    for p in pack.profiles:
        names = {t["name"] for t in generators.tools_for(p)}
        assert ("create_animation" in names) == ("animation" in p.modalities)


def test_chat_with_tool_call_emits_artifact(client, monkeypatch):
    pack = client.get("/api/pack").json()
    pid = next(p["id"] for p in pack["profiles"] if "animation" in p["modalities"])
    s = client.post("/api/sessions", json={"profile_id": pid}).json()

    calls = []

    async def fake_stream(**kw):
        calls.append(kw)
        if kw.get("previous_response_id"):
            # 第二轮：收尾
            assert kw["input"][0]["type"] == "function_call_output"
            yield {"type": "delta", "text": "点开始就能看到啦。"}
            yield {"type": "done", "text": "点开始就能看到啦。", "usage": {"input": 1, "output": 1}, "response_id": "r2"}
            return
        assert kw["tools"] and kw["tools"][0]["name"] == "create_animation"
        yield {"type": "delta", "text": "我来做个动画。"}
        yield {
            "type": "tool_call",
            "call_id": "c1",
            "name": "create_animation",
            "arguments": json.dumps({"topic_id": "sorting", "title": "冒泡排序", "concept_overview": "x", "key_points": ["a"], "design_idea": "y"}),
        }
        yield {"type": "done", "text": "我来做个动画。", "usage": {"input": 1, "output": 1}, "response_id": "r1"}

    async def fake_generate(**kw):
        assert "动画" in kw["instructions"] and "冒泡排序" in kw["input"]
        return "<!DOCTYPE html><html><body><canvas id=\"canvas\"></canvas></body></html>"

    monkeypatch.setattr("app.agent.orchestrator.llm.stream_text", fake_stream)
    monkeypatch.setattr("app.agent.generators.animation.llm.generate_text", fake_generate)

    async def no_rag(*a, **k):
        return []

    monkeypatch.setattr("app.agent.orchestrator.retriever.retrieve", no_rag)

    r = client.post("/api/chat", json={"session_id": s["id"], "text": "给我看看冒泡排序的动画"})
    evs = _events(r)
    types = [e["type"] for e in evs]
    assert types == ["delta", "status", "artifact", "status", "delta", "delta", "done"]
    # 等待态：status 带模态 / 预计时长；动画没有阶段列表
    assert evs[1]["modality"] == "animation" and evs[1]["expected_seconds"] == 40 and evs[1]["stages"] == []
    assert evs[3]["text"] == ""
    art = evs[2]["artifact"]
    assert art["kind"] == "html" and art["title"] == "冒泡排序" and art["html"].startswith("<!DOCTYPE")
    assert art["meta"]["topic_id"] == "sorting"
    assert "工作区工具" in calls[0]["instructions"]

    detail = client.get(f"/api/sessions/{s['id']}").json()
    last = detail["messages"][-1]
    assert last["content"] == "我来做个动画。\n\n点开始就能看到啦。"
    assert last["artifacts"][0]["id"] == art["id"]


def test_kickoff_has_no_tools(client, fake_llm):
    pid = client.get("/api/pack").json()["default_profile"]
    s = client.post("/api/sessions", json={"profile_id": pid}).json()
    client.post("/api/chat", json={"session_id": s["id"], "text": None})
    assert not fake_llm[-1].get("tools")


def test_codelab_config_verified_by_running_solution():
    from app.agent.generators import codelab

    raw = '```json\n' + json.dumps({
        "title": "求和",
        "goal": "打印 1 到 10 的和",
        "starterCode": "total = 0\n# TODO\nprint(total)",
        "solution": "print(sum(range(1, 11)))",
        "expectedOutput": "54",   # 模型算错了，应被真实运行结果 55 覆盖
        "checkCode": "assert True",
        "hints": ["用 for 循环"],
    }, ensure_ascii=False) + '\n```'
    cfg = codelab.verify_config(codelab.parse_config(raw))
    assert cfg["expectedOutput"].strip() == "55" and cfg["_verified"]
    html = codelab.render_html(cfg)
    assert html.count("<!DOCTYPE") == 1 and 'id="widget-config"' in html and "pyodide" in html
    assert "_verified" not in html and "求和" in html

    bad = codelab.verify_config(codelab.parse_config('{"title":"x","goal":"y","starterCode":"z","solution":"print(1/0)"}'))
    assert bad["_verified"] is False and bad["expectedOutput"] == ""


def test_codelab_tool_only_for_codelab_profiles():
    pack = get_active_pack()
    for p in pack.profiles:
        names = {t["name"] for t in generators.tools_for(p)}
        assert ("create_codelab" in names) == ("codelab" in p.modalities)


def test_storybook_config_and_media(tmp_path, monkeypatch):
    import asyncio

    from app.agent.generators import storybook

    monkeypatch.setattr(storybook, "MEDIA_DIR", tmp_path)
    raw = '{"title":"小灯找玩具","characters":"a small orange fox named Dandan","style":"watercolor","pages":[{"text":"第一页","scene":"fox in room"},{"text":"第二页","scene":"fox sorting toys"}],"takeaway":"排好序更好找"}'
    cfg = storybook.parse_config(raw)
    assert len(cfg["pages"]) == 2 and "Dandan" in storybook.image_prompt(cfg, cfg["pages"][0])
    br = storybook.parse_config('{"title":"t","pages":[{"text":"米米来了。<br>她问：<b>你好</b><BR/>吗","scene":"s"}]}')
    assert br["pages"][0]["text"] == "米米来了。\n她问：你好\n吗"
    # 比较式不能被当成标签吞掉（含跨行）；br 各种写法都换行；实体解码
    assert storybook._plain("a<b，所以 b>a") == "a<b，所以 b>a"
    assert storybook._plain("x<y 并且\ny>z") == "x<y 并且\ny>z"
    assert storybook._plain("一<br/>二<BR>三</br>四") == "一\n二\n三\n四"
    assert storybook._plain("你&nbsp;好&lt;") == "你\xa0好<"
    assert storybook._plain('<span style="x">甲</span><p>乙</p>') == "甲乙"

    async def fake_img(prompt, out, **kw):
        out.write_bytes(b"jpg")
        return True

    async def fake_tts(text, out, **kw):
        return False  # 配音失败 → 页面无 audio，前端退回 speechSynthesis

    monkeypatch.setattr(storybook, "_gen_image", fake_img)
    monkeypatch.setattr(storybook, "_gen_tts", fake_tts)
    from app.agent.generators.base import GenContext
    from app.packs.loader import get_active_pack

    pack = get_active_pack()
    reports: list[dict] = []
    ctx = GenContext(pack=pack, profile=pack.profile("p1"), progress=reports.append)
    cfg = asyncio.run(storybook.produce_media(cfg, "abc123", with_audio=True, ctx=ctx))
    # 阶段汇报：画插图 0/2 → 1/2 → 配音 → 装订
    assert [(r["stage"], r["detail"]) for r in reports] == [("画插图", "0 / 2"), ("画插图", "1 / 2"), ("配音", "2 段"), ("装订", None)]
    assert cfg["pages"][0]["image"] == "/api/media/abc123/page-1.jpg" and cfg["pages"][0]["audio"] is None
    assert (tmp_path / "abc123" / "page-2.jpg").exists()
    html = storybook.render_html(cfg)
    assert "characters" not in html and "page-1.jpg" in html and html.count("<!DOCTYPE") == 1
    assert "__THEME__" not in html and "--paper:#FFFDF8" in html


def test_material_builds_pptx_and_docx(tmp_path, monkeypatch):
    from app.agent.generators import material

    monkeypatch.setattr(material, "MEDIA_DIR", tmp_path)
    raw = json.dumps({
        "title": "排序算法：一节课",
        "subtitle": "副标题",
        "sections": [
            {"heading": "学习目标", "bullets": ["知道什么是排序", "会冒泡排序"], "notes": "先提问"},
            {"heading": "冒泡排序", "bullets": ["相邻比较", "大的往后"], "example": "排 3,1,2", "body": "展开说明"},
            {"heading": ""},
        ],
    }, ensure_ascii=False)
    cfg = material.parse_config(raw)
    assert len(cfg["sections"]) == 2
    url, name = material.build_file(cfg, "pptx", "m1")
    assert url == "/api/media/m1/排序算法-一节课.pptx" and (tmp_path / "m1" / name).stat().st_size > 10000
    from pptx import Presentation
    prs = Presentation(str(tmp_path / "m1" / name))
    assert len(prs.slides) == 3 and prs.slides[2].notes_slide.notes_text_frame.text.startswith("展开说明")
    url2, name2 = material.build_file(cfg, "docx", "m2")
    from docx import Document
    doc = Document(str(tmp_path / "m2" / name2))
    assert any(p.text == "冒泡排序" for p in doc.paragraphs)


def test_animation_prompt_has_widget_event_contract(monkeypatch):
    import asyncio

    from app.agent.generators import animation
    from app.agent.generators.base import GenContext

    spec = animation.AnimationGenerator().tool_spec()
    params = spec["parameters"]
    assert "topic_id" in params["properties"] and "topic_id" in params["required"]

    seen = {}

    async def fake_generate(**kw):
        seen.update(kw)
        return "<!DOCTYPE html><html><body></body></html>"

    monkeypatch.setattr("app.agent.generators.animation.llm.generate_text", fake_generate)
    pack = get_active_pack()
    profile = next(p for p in pack.profiles if "animation" in p.modalities)
    ctx = GenContext(pack=pack, profile=profile, topic=pack.topic("sorting"), references="")
    art = asyncio.run(
        animation.AnimationGenerator().run(
            {"topic_id": "sorting", "title": "冒泡排序", "concept_overview": "x", "key_points": ["a"], "design_idea": "y"}, ctx
        )
    )
    ins = seen["instructions"]
    assert "parent.postMessage({ type: 'WIDGET_EVENT', event: 'animation_' + event, topicId: 'sorting' }, '*')" in ins
    assert "animation_started" in ins and "animation_finished" in ins and "{{topic_id}}" not in ins
    assert art.meta["topic_id"] == "sorting"


def test_animation_run_handles_missing_topic_id(monkeypatch, caplog):
    """模型没填 topic_id、且当前上下文没有话题可回退时：不报错，meta.topic_id 为 None，并打日志提醒不计入学习记录。"""
    import asyncio
    import logging

    from app.agent.generators import animation
    from app.agent.generators.base import GenContext

    async def fake_generate(**kw):
        return "<!DOCTYPE html><html><body></body></html>"

    monkeypatch.setattr("app.agent.generators.animation.llm.generate_text", fake_generate)
    pack = get_active_pack()
    profile = next(p for p in pack.profiles if "animation" in p.modalities)
    ctx = GenContext(pack=pack, profile=profile, topic=None, references="")

    with caplog.at_level(logging.WARNING, logger="wickmind.animation"):
        art = asyncio.run(
            animation.AnimationGenerator().run(
                {"title": "冒泡排序", "concept_overview": "x", "key_points": ["a"], "design_idea": "y"}, ctx
            )
        )
    assert art.meta["topic_id"] is None
    assert any("topic_id" in r.message for r in caplog.records)
