from app.agent import prompts
from app.agent.orchestrator import build_system_prompt
from app.packs.loader import get_active_pack


def test_render_variables_and_dotted():
    assert prompts.render("你好 {{name}}，{{p.id}}", {"name": "小灯", "p": {"id": "p1"}}) == "你好 小灯，p1"


def test_render_conditional():
    tpl = "A{{#if flag}} B{{/if}} C"
    assert prompts.render(tpl, {"flag": True}) == "A B C"
    assert prompts.render(tpl, {"flag": ""}) == "A C"


def test_render_snippet():
    out = prompts.render("{{snippet:teaching-principles}}")
    assert out.startswith("# 教学原则")


def test_pack_loads_and_profiles_filter_topics():
    pack = get_active_pack()
    ids = [p.id for p in pack.profiles]
    assert pack.default_profile in ids
    # 每个学段都至少有知识点，且第一学段的知识点少于最后一个
    counts = [len(pack.topics_for(p.id)) for p in pack.profiles]
    assert all(c > 0 for c in counts)
    assert counts[0] < counts[-1]
    # topic id 不重复
    all_ids = [t.id for ch in pack.chapters for t in ch.topics]
    assert len(all_ids) == len(set(all_ids))
    # 前置知识点都存在
    for ch in pack.chapters:
        for t in ch.topics:
            for pre in t.prerequisites:
                assert pack.topic(pre) is not None, f"{t.id} 的前置 {pre} 不存在"


def test_system_prompt_contains_profile_and_syllabus():
    pack = get_active_pack()
    profile = pack.profiles[0]
    text = build_system_prompt(pack, profile)
    assert profile.audience in text
    assert "# 教学原则" in text
    assert "[what-is-ai]" in text
    assert "{{" not in text  # 没有漏渲染的占位符
