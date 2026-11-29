import json
from pathlib import Path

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
        assert kw["tools"] and "create_animation" in [t["name"] for t in kw["tools"]]
        yield {"type": "delta", "text": "我来做个动画。"}
        yield {
            "type": "tool_call",
            "call_id": "c1",
            "name": "create_animation",
            "arguments": json.dumps({"topic_id": "binary-search", "title": "冒泡排序", "concept_overview": "x", "key_points": ["a"], "design_idea": "y"}),
        }
        yield {"type": "done", "text": "我来做个动画。", "usage": {"input": 1, "output": 1}, "response_id": "r1"}

    async def fake_generate(**kw):
        assert "动画" in kw["instructions"] and "冒泡排序" in kw["input"]
        yield "<!DOCTYPE html><html><body><canvas id=\"canvas\"></canvas></body></html>"

    monkeypatch.setattr("app.agent.orchestrator.llm.stream_text", fake_stream)
    monkeypatch.setattr("app.agent.generators.animation.llm.stream_generate", fake_generate)

    async def no_rag(*a, **k):
        return []

    monkeypatch.setattr("app.agent.orchestrator.retriever.retrieve", no_rag)

    r = client.post("/api/chat", json={"session_id": s["id"], "text": "给我看看冒泡排序的动画"})
    evs = _events(r)
    types = [e["type"] for e in evs]
    # 第二个 status 是动画开写前的"构思画面"进度（HTML 太短，没到汇报间隔，之后不再有 writing 进度）
    assert types == ["delta", "status", "status", "artifact", "status", "delta", "delta", "done"]
    # 等待态：status 带模态 / 预计时长 / 产物标题；动画没有阶段列表
    assert evs[1]["modality"] == "animation" and evs[1]["expected_seconds"] == 40 and evs[1]["stages"] == []
    assert evs[1]["title"] == "冒泡排序" and "partial" not in evs[1]
    assert evs[2]["stage"] == "writing" and evs[2]["partial"]["phase"] == "plan" and evs[2]["title"] == "冒泡排序"
    assert evs[4]["text"] == ""
    art = evs[3]["artifact"]
    assert art["kind"] == "html" and art["title"] == "冒泡排序" and art["html"].startswith("<!DOCTYPE")
    assert art["meta"]["topic_id"] == "binary-search"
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


def test_codelab_model_lab_parsed_and_rendered_without_private_fields():
    """模型兜底出题的 JSON → Lab（id 服务端生成、模型写的 expected 丢掉）；HTML 里只有公开字段（详细用例见 test_codelab.py）。"""
    from app.agent.generators import codelab

    lab_json = {
        "title": "求和", "mode": "write", "lang": "c", "goal": "读入 n，输出 1 到 n 的和",
        "starter": "#include <stdio.h>\nint main(){ /* TODO */ return 0; }\n",
        "solution": "#include <stdio.h>\nint main(){int n,s=0;scanf(\"%d\",&n);for(int i=1;i<=n;i++)s+=i;printf(\"%d\\n\",s);return 0;}\n",
        "tests": [{"name": "十", "stdin": "10\n", "expected": "54"}, {"name": "一", "stdin": "1\n", "hidden": True}],
        "hints": ["用 for 循环", "s += i", "多余的提示"],
    }
    raw = "```json\n" + json.dumps(lab_json, ensure_ascii=False) + "\n```"
    lab = codelab.parse_model_lab(raw, "binary-search")
    assert lab.id.startswith("gen-") and lab.topic == "binary-search" and lab.lang == "c"
    assert all(t.expected is None for t in lab.tests) and lab.hints == ["用 for 循环", "s += i"]
    tests = [{"name": t.name, "stdin": t.stdin, "expected": "55\n" if t.name == "十" else "1\n", "hidden": t.hidden} for t in lab.tests]
    art = codelab.build_artifact(lab, tests, topic_id="binary-search", theme="", origin="model")
    assert art.html.count("<!DOCTYPE") == 1 and 'id="widget-config"' in art.html and "pyodide" not in art.html.lower()
    assert "scanf" not in art.html and art.data["private"]["solution"] == lab.solution


def test_codelab_tool_only_for_codelab_profiles():
    pack = get_active_pack()
    for p in pack.profiles:
        names = {t["name"] for t in generators.tools_for(p)}
        assert ("create_codelab" in names) == ("codelab" in p.modalities)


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
    # 封面 + 2 节 + 结束页；有例题的那页讲者备注先放展开说明
    assert len(prs.slides) == 4 and prs.slides[2].notes_slide.notes_text_frame.text.startswith("展开说明")
    url2, name2 = material.build_file(cfg, "docx", "m2")
    from docx import Document
    doc = Document(str(tmp_path / "m2" / name2))
    assert any(p.text.endswith("冒泡排序") for p in doc.paragraphs)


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
        yield "<!DOCTYPE html><html><body></body></html>"

    monkeypatch.setattr("app.agent.generators.animation.llm.stream_generate", fake_generate)
    pack = get_active_pack()
    profile = next(p for p in pack.profiles if "animation" in p.modalities)
    ctx = GenContext(pack=pack, profile=profile, topic=pack.topic("traversal-recursive"), references="")
    art = asyncio.run(
        animation.AnimationGenerator().run(
            {"topic_id": "binary-search", "title": "冒泡排序", "concept_overview": "x", "key_points": ["a"], "design_idea": "y"}, ctx
        )
    )
    ins = seen["instructions"]
    # 新规范：讲解交给共享播放器 WMPlayer，完成事件由播放器发（donePayload 带本节 topicId）
    assert "WMPlayer.create" in ins and "doneEvent: 'animation_finished'" in ins
    assert "donePayload: { topicId: 'binary-search' }" in ins and "{{topic_id}}" not in ins
    assert "WMPlayer.tween" in ins and "ctx.animate" in ins and 'id="cap"' in ins and 'id="bar"' in ins
    assert "{{" not in ins and "main-btn" not in ins
    assert art.meta["topic_id"] == "binary-search"
    # 产出的 HTML 内联了播放器与方格纸颜色变量
    assert art.html.count('data-wm-player="1"') == 1 and "window.WMPlayer = W" in art.html
    assert 'id="wm-theme"' in art.html and "--amber:#D9962B" in art.html
    assert art.html.index('id="wm-theme"') < art.html.index('data-wm-player="1"') < art.html.index("</head>")


def test_animation_finish_html_variants():
    """模型的 HTML 没有 <head> / 自己写了占位 / 已经注入过：颜色变量与播放器都只出现一次。"""
    from app.agent.generators import animation

    pack = get_active_pack()
    prof = pack.profiles[0]
    bare = animation.finish_html("<!DOCTYPE html><html><body><div id='cap'></div></body></html>", prof)
    assert bare.count('id="wm-theme"') == 1 and bare.count('data-wm-player="1"') == 1
    assert bare.index('id="wm-theme"') < bare.index("<body>")
    ph = animation.finish_html("<html><head><title>x</title></head><body><!--WM_PLAYER--><script>go()</script></body></html>", prof)
    assert "<!--WM_PLAYER-->" not in ph and ph.index('data-wm-player="1"') < ph.index("go()")
    assert animation.finish_html(ph, prof) == ph


def test_animation_run_handles_missing_topic_id(monkeypatch, caplog):
    """模型没填 topic_id、且当前上下文没有话题可回退时：不报错，meta.topic_id 为 None，并打日志提醒不计入学习记录。"""
    import asyncio
    import logging

    from app.agent.generators import animation
    from app.agent.generators.base import GenContext

    async def fake_generate(**kw):
        yield "<!DOCTYPE html><html><body></body></html>"

    monkeypatch.setattr("app.agent.generators.animation.llm.stream_generate", fake_generate)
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


# ---------------------------------------------------------------- 动画流式预览
_ANIM_HTML = (
    "```html\n<!DOCTYPE html><html lang=\"zh-CN\"><head><meta charset=\"utf-8\"><title>冒泡排序</title>\n"
    "<style>\n" + "".join(f".c{i}{{margin:{i}px;padding:{i}px;border-radius:{i}px}}\n" for i in range(80)) + "</style></head>\n"
    "<body><h1>冒泡排序：大的往后冒</h1><div id=\"stage\"></div>\n"
    "<p id=\"caption\">比较第 1 和第 2 个数</p>\n"
    "<script type=\"application/json\" id=\"widget-config\">{\"type\":\"animation\"}</script>\n"
    "<script>\n" + "".join(f"function step{i}(a){{ return a.map(x => x + {i}); }}\n" for i in range(60)) + "</script>\n"
    "</body></html>\n```"
)


def test_writing_phase_and_headline():
    from app.agent.generators import animation

    assert animation.writing_phase("") == "plan"
    assert animation.writing_phase("<!DOCTYPE html><html><head>") == "layout"
    assert animation.writing_phase("<html><head><style>body{") == "style"
    assert animation.writing_phase("<style>a{}</style></head><body><div>") == "layout"
    # JSON 配置不算写动作；主脚本一开写就算，写完收尾也还是
    assert animation.writing_phase('<body><script type="application/json" id="widget-config">{}</script>') == "layout"
    assert animation.writing_phase("<body><script>const a = 1") == "script"
    assert animation.writing_phase("<body><script>1</script></body></html>") == "script"
    assert animation.written_parts("<html><head><style>a{") == ["style"]
    assert animation.written_parts('<style></style><body><script type="application/json">{}</script>') == ["layout", "style"]
    assert animation.written_parts("<style></style><body><script>go()") == ["layout", "style", "script"]
    assert animation.latest_headline("<h1>冒泡排序</h1><p id='caption'>第 1 步 &amp; 比较</p>") == "第 1 步 & 比较"
    assert animation.latest_headline("<h1>冒泡") is None  # 没写完的不算
    assert animation.latest_headline('<p id="caption">${text}</p>') is None  # 模板字符串不算


def test_animation_streams_writing_progress(monkeypatch):
    """假流式：按 400 字符一段吐出 HTML → 至少 2 次 writing 进度，字符数递增、阶段按 上色 → 写动作 走，
    最后产物是清洗后的完整 HTML。"""
    import asyncio

    from app.agent.generators import animation
    from app.agent.generators.base import GenContext

    assert len(_ANIM_HTML) > 2 * animation.REPORT_EVERY_CHARS

    async def fake_stream(**kw):
        assert kw["max_output_tokens"] == 16000 and "冒泡排序" in kw["input"]
        for i in range(0, len(_ANIM_HTML), 400):
            yield _ANIM_HTML[i : i + 400]

    monkeypatch.setattr("app.agent.generators.animation.llm.stream_generate", fake_stream)
    pack = get_active_pack()
    profile = next(p for p in pack.profiles if "animation" in p.modalities)
    reports: list[dict] = []
    ctx = GenContext(pack=pack, profile=profile, topic=pack.topic("traversal-recursive"), progress=reports.append)
    art = asyncio.run(
        animation.AnimationGenerator().run(
            {"topic_id": "binary-search", "title": "冒泡排序", "concept_overview": "x", "key_points": ["a"], "design_idea": "y"}, ctx
        )
    )
    assert art.kind == "html" and art.title == "冒泡排序" and art.meta["topic_id"] == "binary-search"
    assert art.html.startswith("<!DOCTYPE html>") and art.html.endswith("</html>") and "```" not in art.html

    first = reports[0]
    assert first["stage"] == "writing" and first["partial"]["phase"] == "plan" and first["partial"]["chars"] == 0
    writing = [r for r in reports if r["partial"]["chars"] > 0]
    assert len(writing) >= 2 and all(r["stage"] == "writing" for r in writing)
    chars = [r["partial"]["chars"] for r in writing]
    assert chars == sorted(chars) and chars[-1] <= len(_ANIM_HTML)
    for r in writing:
        p = r["partial"]
        assert p["estimated_total"] >= animation.ESTIMATED_CHARS
        assert p["phase_label"] == dict(animation.PHASES)[p["phase"]]
        assert r["index"] == animation.PHASE_INDEX[p["phase"]] and p["phase_label"] in r["detail"]
        assert [x["id"] for x in p["phases"]] == ["layout", "style", "script"]
    phases = [r["partial"]["phase"] for r in writing]
    assert "style" in phases and phases[-1] == "script"
    assert writing[-1]["partial"]["seen"] == ["layout", "style", "script"]  # 正文标记夹在两次汇报之间也不漏
    assert writing[-1]["partial"].get("headline") in {"冒泡排序：大的往后冒", "比较第 1 和第 2 个数"}


def test_writing_progress_time_based_and_estimate_grows():
    """字符不够但过了 1.5 s 也要汇报；写得比估计多时 estimated_total 往上抬，已写 / 总量 < 0.92。"""
    from app.agent.generators import animation
    from app.agent.generators.base import GenContext

    pack = get_active_pack()
    reports: list[dict] = []
    t = [0.0]
    w = animation.WritingProgress(
        GenContext(pack=pack, profile=pack.profiles[0], progress=reports.append), estimated_total=1000, clock=lambda: t[0]
    )
    w.feed("<html>")
    assert reports == []
    t[0] = 2.0
    w.feed("<head>")
    assert len(reports) == 1 and reports[0]["partial"]["chars"] == 12
    t[0] = 5.0
    w.feed("x" * 1200)
    p = reports[-1]["partial"]
    assert p["chars"] == 1212 and p["estimated_total"] > 1212 and p["chars"] / p["estimated_total"] < 0.92


def test_status_events_carry_partial_for_animation(client, monkeypatch):
    """SSE：动画的 status 事件带 partial（字符数递增），且保留旧字段 text / modality / expected_seconds / stages。"""
    pack = client.get("/api/pack").json()
    pid = next(p["id"] for p in pack["profiles"] if "animation" in p["modalities"])
    s = client.post("/api/sessions", json={"profile_id": pid}).json()

    async def fake_stream(**kw):
        if kw.get("previous_response_id"):
            yield {"type": "done", "text": "", "usage": None, "response_id": "r2"}
            return
        yield {
            "type": "tool_call", "call_id": "c1", "name": "create_animation",
            "arguments": json.dumps({"topic_id": "binary-search", "title": "冒泡排序", "concept_overview": "x", "key_points": ["a"], "design_idea": "y"}),
        }
        yield {"type": "done", "text": "", "usage": None, "response_id": "r1"}

    async def fake_generate(**kw):
        for i in range(0, len(_ANIM_HTML), 500):
            yield _ANIM_HTML[i : i + 500]

    async def no_rag(*a, **k):
        return []

    monkeypatch.setattr("app.agent.orchestrator.llm.stream_text", fake_stream)
    monkeypatch.setattr("app.agent.generators.animation.llm.stream_generate", fake_generate)
    monkeypatch.setattr("app.agent.orchestrator.retriever.retrieve", no_rag)

    evs = _events(client.post("/api/chat", json={"session_id": s["id"], "text": "做个冒泡排序动画"}))
    partial = [e for e in evs if e["type"] == "status" and "partial" in e]
    assert len(partial) >= 3  # 构思 + ≥2 次写作进度
    for e in partial:
        assert e["text"] and e["modality"] == "animation" and e["expected_seconds"] == 40 and e["stages"] == []
        assert e["title"] == "冒泡排序" and e["stage"] == "writing"
        assert {"chars", "estimated_total", "phase"} <= set(e["partial"])
    chars = [e["partial"]["chars"] for e in partial]
    assert chars[0] == 0 and chars == sorted(chars) and chars[-1] > 0
    types = [e["type"] for e in evs]
    art = evs[types.index("artifact")]["artifact"]
    assert types.index("artifact") > types.index("status") and art["title"] == "冒泡排序" and art["html"].endswith("</html>")


def test_non_streaming_generators_have_no_partial(client, monkeypatch):
    """练习等非流式生成器：status 不带 partial（前端仍按时间估算）。"""
    pack = client.get("/api/pack").json()
    pid = next(p["id"] for p in pack["profiles"] if "game" in p["modalities"])
    s = client.post("/api/sessions", json={"profile_id": pid}).json()

    async def fake_stream(**kw):
        if kw.get("previous_response_id"):
            yield {"type": "done", "text": "", "usage": None, "response_id": "r2"}
            return
        yield {"type": "tool_call", "call_id": "c1", "name": "create_quiz", "arguments": json.dumps({"topic_id": "binary-search", "title": "小测"})}
        yield {"type": "done", "text": "", "usage": None, "response_id": "r1"}

    async def boom(**kw):
        raise RuntimeError("离线")

    async def no_rag(*a, **k):
        return []

    monkeypatch.setattr("app.agent.orchestrator.llm.stream_text", fake_stream)
    monkeypatch.setattr("app.agent.llm.generate_text", boom)
    monkeypatch.setattr("app.agent.orchestrator.retriever.retrieve", no_rag)
    evs = _events(client.post("/api/chat", json={"session_id": s["id"], "text": "考考我"}))
    st = [e for e in evs if e["type"] == "status"]
    assert st and st[0]["modality"] == "game" and st[0]["title"] == "小测" and all("partial" not in e for e in st)


# ---------------------------------------------------------------- 绘本（storybook，子代理 D）

_STORY_RAW = (
    '{"title":"小灯找玩具","characters":"a small orange fox named Dandan","style":"watercolor",'
    '"pages":[{"heading":"玩具不见了","text":"第一页","scene":"fox in room"},'
    '{"heading":"排排队","text":"第二页","image_prompt":"fox sorting toys"}],"takeaway":"排好序更好找"}'
)


def _story_ctx(reports, modalities=None):
    from app.agent.generators.base import GenContext

    pack = get_active_pack()
    profile = pack.profile()
    if modalities is not None:
        profile = profile.model_copy(update={"modalities": modalities})
    return GenContext(pack=pack, profile=profile, topic=pack.topics_for()[0][1], progress=reports.append)


def test_storybook_parse_and_plain():
    from app.agent.generators import storybook

    cfg = storybook.parse_config(_STORY_RAW)
    assert len(cfg["pages"]) == 2 and "Dandan" in storybook.image_prompt(cfg, cfg["pages"][0])
    assert cfg["pages"][1]["scene"] == "fox sorting toys" and "image_prompt" not in cfg["pages"][1]
    br = storybook.parse_config('{"title":"t","pages":[{"text":"米米来了。<br>她问：<b>你好</b><BR/>吗","scene":"s"}]}')
    assert br["pages"][0]["text"] == "米米来了。\n她问：你好\n吗"
    assert storybook._plain("a<b，所以 b>a") == "a<b，所以 b>a"
    assert storybook._plain("一<br/>二<BR>三</br>四") == "一\n二\n三\n四"
    assert storybook._plain('<span style="x">甲</span><p>乙</p>') == "甲乙"


def test_storybook_media_placeholder_and_stages(tmp_path, monkeypatch):
    import asyncio

    from app.agent.generators import storybook

    monkeypatch.setattr(storybook, "MEDIA_DIR", tmp_path)

    async def fake_img(prompt, **kw):
        return None if "sorting" in prompt else b"not-really-a-jpg"  # 第 2 页失败 → 占位图

    async def fake_tts(text, profile):
        return "/api/media/tts/x.mp3" if text == "第一页" else None

    monkeypatch.setattr(storybook, "_gen_image", fake_img)
    monkeypatch.setattr(storybook, "_gen_tts", fake_tts)
    reports: list[dict] = []
    cfg = storybook.parse_config(_STORY_RAW)
    cfg = asyncio.run(storybook.produce_media(cfg, "abc123", with_audio=True, ctx=_story_ctx(reports)))
    assert [(r["stage"], r["index"], r["detail"]) for r in reports] == [
        ("画插图", 1, "0 / 2"), ("画插图", 1, "1 / 2"), ("配音", 2, "2 段"), ("装订", 3, None)]
    p1, p2 = cfg["pages"]
    assert p1["image"] == "/api/media/abc123/page-1.jpg" and not p1["placeholder"] and p1["audio"] == "/api/media/tts/x.mp3"
    assert (tmp_path / "abc123" / "page-1.jpg").exists()  # PIL 打不开就存原图
    assert p2["placeholder"] and p2["image"].startswith("data:image/png;base64,") and p2["audio"] is None
    html = storybook.render_html(cfg)
    assert "characters" not in html and "fox sorting" not in html and html.count("<!DOCTYPE") == 1
    assert "__THEME__" not in html and "__CONFIG__" not in html and "story_done" in html


def test_storybook_run_with_fake_model(monkeypatch, tmp_path):
    import asyncio

    from app.agent.generators import storybook
    from app.agent.generators.base import artifact_modality, widget_config

    monkeypatch.setattr(storybook, "MEDIA_DIR", tmp_path)
    seen = {}

    async def fake_story(instructions, brief):
        seen["instructions"], seen["brief"] = instructions, brief
        return _STORY_RAW

    async def no_img(prompt, **kw):
        return None

    monkeypatch.setattr(storybook, "_write_story", fake_story)
    monkeypatch.setattr(storybook, "_gen_image", no_img)
    reports: list[dict] = []
    gen = generators.get("create_storybook")
    art = asyncio.run(gen.run({"topic": "排序让找东西更快", "request": "主角是小狐狸"}, _story_ctx(reports)))
    assert "排序让找东西更快" in seen["brief"] and "主角是小狐狸" in seen["brief"] and "{{" not in seen["instructions"]
    assert reports[0]["stage"] == "写故事" and reports[-1]["stage"] == "装订"
    assert all(r["stage"] != "配音" for r in reports)  # mini-ds 没开 voice → 不配音
    cfg = widget_config(art.html)
    assert len(cfg["pages"]) == 2 and all(p["image"].startswith("data:image/png") for p in cfg["pages"])
    assert cfg["readAloud"] == "" and cfg["topicId"] == get_active_pack().topics_for()[0][1].id
    assert art.meta["images"] == 0 and art.meta["pages"] == 2 and "第 1 页：第一页" in art.meta["brief"]
    assert len(art.meta["brief"]) <= 1500 and artifact_modality(art.to_dict()) == "storybook"


def test_storybook_offline_without_api_key(monkeypatch, tmp_path):
    """没有 OPENAI_API_KEY：不调模型、不生图，按知识点摘要出一本占位绘本。"""
    import asyncio

    from app.agent.generators import storybook
    from app.agent.generators.base import widget_config
    from app.config import get_settings

    monkeypatch.setattr(storybook, "MEDIA_DIR", tmp_path)
    monkeypatch.setattr(get_settings(), "openai_api_key", "")
    reports: list[dict] = []
    ctx = _story_ctx(reports, modalities=["chat", "storybook", "voice"])
    art = asyncio.run(generators.get("create_storybook").run({"topic": "先看根，再看左右。"}, ctx))
    cfg = widget_config(art.html)
    assert art.meta["offline"] and cfg["pages"] and all(p["placeholder"] for p in cfg["pages"])
    assert cfg["readAloud"] == "browser" and all(p["audio"] is None for p in cfg["pages"])


def test_storybook_tool_follows_modalities_for_everyone():
    pack = get_active_pack()
    base = pack.profile()
    on = base.model_copy(update={"modalities": [*base.modalities, "storybook"]})
    names = [g.name for g in generators.generators_for(on)]
    assert "create_storybook" in names and names.index("create_storybook") < names.index("create_material")
    assert "create_storybook" not in {t["name"] for t in generators.tools_for(base)}
    # 不再分角色：material 只看 modalities
    assert ("create_material" in {g.name for g in generators.generators_for(base, "student")}) == ("material" in base.modalities)
    spec = generators.get("create_storybook").tool_spec()
    assert spec["parameters"]["required"] == ["topic"] and "request" in spec["parameters"]["properties"]



# ---------------------------------------------------------------- 练习（quiz）游戏化：模板契约与掌握度快照
def test_quiz_template_gamified_contract():
    """一题一屏 + 进度条 / 连击；结算页星级、用时、最长连击、掌握度环、错题再练、再来一组；事件新字段；颜色只走主题变量。"""
    import re

    from app.agent.generators import quiz

    html = quiz.render_html({"title": "t", "items": [], "topicId": "x", "mastery_before": 0.3, "mastery_alpha": 0.8})
    # quiz_result 原字段不改名，新增 stars / streak_max / time_ms / retry
    for needle in ("item_id: it.id", "tags: it.tags", "mistakes: r.mistakes", "o.credit", "correct: correct, total: total",
                   "stars: stars", "streak_max: state.streakMax", "time_ms: timeMs", "retry: state.retry"):
        assert needle in html, needle
    # 游戏化部件
    for needle in ("hud-bar", "连击", "hit-ok", "hit-bad", "错题再练", "再来一组", "'quiz_more'", "mastery_before", "mastery_alpha",
                   "最长连击", "用时", "正确率", "ratio >= 0.9 ? 3 : ratio >= 0.6 ? 2 : 1"):
        assert needle in html, needle
    # 150 ms 判题动效
    assert "animation: hitOk .15s" in html and "animation: hitBad .15s" in html
    # 配置原样注入（mastery 字段给结算页用）
    assert '"mastery_before": 0.3' in html and '"mastery_alpha": 0.8' in html
    # 颜色一律走 CSS 变量：去掉 var(--x, #hex) 兜底后，模板里不能再有裸 hex；不用衬线字体
    raw = quiz._TEMPLATE.read_text(encoding="utf-8")  # 未注入主题的模板本身
    css_js = re.sub(r"var\(--[\w-]+,\s*#[0-9A-Fa-f]{3,8}\)", "", raw)
    assert not re.search(r"#[0-9A-Fa-f]{6}\b|#[0-9A-Fa-f]{3}\b(?![\w-])", css_js.replace("'#'", "")), "模板里写死了颜色"
    assert "serif" not in html.replace("sans-serif", "")


def test_scene_theme_is_injected_for_k12_profiles():
    from app.agent.generators import codelab, quiz, storybook
    from app.agent.generators.base import theme_css, widget_config
    from app.packs.loader import load_pack

    packs = Path(__file__).resolve().parents[2] / "packs"
    k12 = load_pack("k12-ai", packs)
    university = load_pack("data-structures", packs).profile()
    cfg = {"title": "主题预览", "pages": []}
    profiles = [(k12.profile(pid), style) for pid, style in (
        ("p1", "kid"), ("p2", "kid"), ("p3", "teen"), ("p4", "teen"),
    )] + [(university, None)]
    for profile, style in profiles:
        for renderer in (quiz, storybook, codelab):
            html = renderer.render_html(cfg, theme_css(profile))
            marker = f"--scene-style:{style};" if style else "--scene-style:"
            assert (marker in html) == (style is not None)
            assert widget_config(html) == cfg


def _quiz_model_json(n=2):
    items = [{"type": "choice", "question": f"第{k}题", "options": ["甲", "乙"], "answer": 0} for k in range(n)]
    return json.dumps({"title": "小测", "items": items}, ensure_ascii=False)


def test_quiz_config_carries_mastery_before_and_alpha(client, monkeypatch):
    """练习配置带生成时的本节掌握度与平滑系数：上课会话本节 α = 0.8，自由会话 0.5；没有会话就不带。"""
    import asyncio

    from app.agent.generators import quiz
    from app.agent.generators.base import GenContext, widget_config

    async def fake_text(**kw):
        return _quiz_model_json()

    monkeypatch.setattr("app.agent.generators.quiz.llm.generate_text", fake_text)
    pack = get_active_pack()
    profile = pack.profiles[0]
    topic = "traversal-recursive"

    def run(session_id):
        ctx = GenContext(pack=pack, profile=profile, topic=pack.topic(topic), session_id=session_id)
        art = asyncio.run(quiz.QuizGenerator().run({"topic_id": topic, "title": "小测", "count": 3}, ctx))
        return widget_config(art.html), art.meta

    lesson = client.post("/api/sessions", json={"topic_id": topic}).json()
    cfg, meta = run(lesson["id"])
    assert cfg["mastery_before"] == 0.0 and cfg["mastery_alpha"] == 0.8 and meta["mastery_before"] == 0.0

    # 记一次练习（2 题对 1）→ 掌握度 0 + 0.8 × 0.5 = 0.4；新出的练习 before 跟着变
    r = client.post("/api/learner/events", json={
        "session_id": lesson["id"], "kind": "quiz_result", "topic_id": topic,
        "payload": {"correct": 1, "total": 2, "stars": 1, "streak_max": 1, "time_ms": 12000, "retry": False,
                    "items": [{"i": 0, "item_id": "a", "type": "choice", "tags": [], "correct": True, "mistakes": 0},
                              {"i": 1, "item_id": "b", "type": "choice", "tags": [], "correct": False, "mistakes": 0}]},
    })
    assert r.status_code == 200, r.text
    cfg, _ = run(lesson["id"])
    assert abs(cfg["mastery_before"] - 0.4) < 1e-6

    free = client.post("/api/sessions", json={}).json()
    cfg, _ = run(free["id"])
    assert cfg["mastery_alpha"] == 0.5

    cfg, meta = run("")
    assert "mastery_before" not in cfg and "mastery_alpha" not in cfg and meta["mastery_before"] is None


# ---------------------------------------------------------------- 编程语言由 profile 决定 / 课程专属提示
def test_profile_code_langs_default_alias_and_validation(tmp_path):
    import pytest

    from app.packs.loader import Pack, Profile, get_pack

    assert Profile(id="x", name="x").code_langs == ["cpp", "c", "py"]            # 不写 = 老行为
    assert Profile(id="x", name="x", code_langs=["Python", "C++", "py"]).code_langs == ["py", "cpp"]
    assert get_pack("mini-k12").profile("k2").code_langs == ["py"]
    assert get_active_pack().profile().code_langs == ["cpp", "c", "py"]          # mini-ds 没写
    with pytest.raises(ValueError, match="code_langs"):
        Pack(id="bad", name="bad", default_profile="x", dir=tmp_path,
             profiles=[Profile(id="x", name="x", code_langs=["py", "java"])])


def test_generator_notes_filters_profile_sections(tmp_path):
    from app.packs.loader import Pack, Profile

    pack = Pack(id="p", name="p", default_profile="a", dir=tmp_path,
                profiles=[Profile(id="a", name="A"), Profile(id="b", name="B")])
    assert pack.generator_notes("quiz", "a") == ""                                 # 没有文件 = 空串
    (tmp_path / "prompts").mkdir()
    (tmp_path / "prompts" / "quiz_notes.md").write_text(
        "公共约定\n\n## a\n\n只给 A\n\n## b\n\n只给 B\n\n## 其它\n\n大家都看\n", encoding="utf-8")
    a = pack.generator_notes("quiz", "a")
    assert "公共约定" in a and "只给 A" in a and "只给 B" not in a and "## 其它" in a and "## a" not in a
    b = pack.generator_notes("quiz", "b")
    assert "只给 B" in b and "只给 A" not in b
    assert pack.generator_notes("../quiz", "a") == ""


def test_codelab_restrict_langs_follows_profile():
    from app.agent import labbank
    from app.agent.generators import codelab

    lab = labbank.validate_lab({
        "id": "x", "topic": "t", "title": "x", "lang": "cpp", "goal": "g",
        "starter": "// cpp starter", "solution": "// cpp solution", "hints": ["cpp 提示"],
        "tests": [{"name": "a", "stdin": "1\n"}],
        "variants": {"c": {"starter": "/* c */", "solution": "/* c sol */"},
                     "py": {"starter": "# py", "solution": "print(1)", "hints": ["py 提示"]}},
    })
    assert codelab.restrict_langs(lab, ["cpp", "c", "py"]) is lab
    only_py = codelab.restrict_langs(lab, ["py"])
    assert only_py.lang == "py" and only_py.starter == "# py" and only_py.solution == "print(1)"
    assert only_py.hints == ["py 提示"] and only_py.variants == {}
    py_c = codelab.restrict_langs(lab, ["py", "c"])                               # 主语言不允许：按 code_langs 顺序换主语言
    assert py_c.lang == "py" and py_c.langs() == ["py", "c"] and py_c.variant("c")["hints"] == ["cpp 提示"]
    keep = codelab.restrict_langs(lab, ["cpp", "py"])                             # 主语言允许：只丢 variants
    assert keep.lang == "cpp" and keep.langs() == ["cpp", "py"]
    no_py = labbank.validate_lab({"id": "y", "topic": "t", "title": "y", "lang": "c", "goal": "g",
                                  "starter": "s", "solution": "s", "tests": [{"name": "a"}]})
    assert codelab.restrict_langs(no_py, ["py"]) is None


def test_codelab_model_fallback_uses_profile_langs(monkeypatch):
    """mini-k12 的 k2 写了 code_langs: [py]：模型兜底只出 Python 题（提示词里的语言行按 code_langs 生成），
    模型写成别的语言要重试；页面配置的 code_langs 只有 py。"""
    import asyncio

    from app.agent.generators import codelab
    from app.agent.generators.base import GenContext, widget_config
    from app.packs.loader import get_pack

    pack = get_pack("mini-k12")
    ctx = GenContext(pack=pack, profile=pack.profile("k2"), topic=pack.topic("sorting"))
    monkeypatch.setattr(codelab, "_passed_ids", lambda ctx, tid: set())
    monkeypatch.setattr(codelab.runner, "available", lambda lang=None: lang == "py")
    monkeypatch.setattr(codelab, "compute_tests", lambda lab: [
        {"name": t.name, "stdin": t.stdin, "expected": "3\n", "hidden": t.hidden} for t in lab.tests])
    lab_json = {"title": "求和", "mode": "complete", "goal": "读入两个整数，输出它们的和。",
                "starter": "a, b = map(int, input().split())\n# TODO\n", "solution": "a, b = map(int, input().split())\nprint(a + b)\n",
                "tests": [{"name": "一", "stdin": "1 2\n"}, {"name": "二", "stdin": "0 3\n", "hidden": True}]}
    calls = []

    async def fake(**kw):
        calls.append(kw)
        return json.dumps({**lab_json, "lang": "cpp"} if len(calls) == 1 else lab_json, ensure_ascii=False)

    monkeypatch.setattr("app.agent.generators.codelab.llm.generate_text", fake)
    art = asyncio.run(codelab.CodelabGenerator().run({"topic_id": "sorting"}, ctx))
    ins = calls[0]["instructions"]
    assert len(calls) == 2 and "lang 写成了 cpp" in calls[1]["input"]
    assert "人工智能通识（测试）" in ins and "Python 编程题" in ins and "`lang` 只能写 `py`" in ins
    assert "C++" not in ins.split("## 输出")[0] and "{{" not in ins and "数据结构" not in ins
    assert art.data["lang"] == "py" and art.data["langs"] == ["py"]
    cfg = widget_config(art.html)
    assert cfg["lang"] == "py" and cfg["code_langs"] == ["py"]

    # Python 解释器也不可用：报错文案跟着语言走
    monkeypatch.setattr(codelab.runner, "available", lambda lang=None: False)
    import pytest

    with pytest.raises(codelab.LabUnavailable, match="Python 解释器不可用"):
        asyncio.run(codelab.CodelabGenerator().run({"topic_id": "sorting"}, ctx))
