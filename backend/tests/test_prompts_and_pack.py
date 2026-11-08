import re

import pytest

from app.agent import prompts
from app.agent.orchestrator import build_system_prompt
from app.config import PACKS_DIR
from app.packs.loader import LessonStep, Pack, Profile, Topic, get_active_pack, load_pack


def test_render_variables_and_dotted():
    assert prompts.render("你好 {{name}}，{{p.id}}", {"name": "小灯", "p": {"id": "p1"}}) == "你好 小灯，p1"


def test_render_conditional():
    tpl = "A{{#if flag}} B{{/if}} C"
    assert prompts.render(tpl, {"flag": True}) == "A B C"
    assert prompts.render(tpl, {"flag": ""}) == "A C"


def test_render_snippet():
    out = prompts.render("{{snippet:teaching-principles}}")
    assert out.startswith("# 教学原则")


# ---------------------------------------------------------------- 小课程包（mini-ds）
def test_active_pack_is_mini_ds():
    pack = get_active_pack()
    assert pack.id == "mini-ds" and pack.strict
    assert [p.id for p in pack.profiles] == ["undergrad"] and pack.default_profile == "undergrad"
    assert pack.profile().id == "undergrad"  # 不传 = default_profile
    assert pack.book.short == "教材" and pack.book.page_offset == 12
    assert [s.id for s in pack.profile().lesson_steps] == ["preview", "demo", "quiz", "code", "summary"]
    # 没写 profiles 的知识点全返回
    assert [t.id for _ch, t in pack.topics_for("undergrad")] == [
        "tree-basics", "traversal-recursive", "binary-search", "red-black-tree"]


def test_numbers_are_taken_from_syllabus():
    pack = get_active_pack()
    nums = pack.topic_numbers("undergrad")
    # 章号 / 节号直接取 syllabus（第 1 个章是第 5 章，节号 5.5 不按序号推算成 5.2）
    assert nums == {"tree-basics": (5, "5.1"), "traversal-recursive": (5, "5.5"),
                    "binary-search": (7, "7.3"), "red-black-tree": (7, "7.7")}
    assert pack.topic_ref("undergrad", "traversal-recursive") == {
        "id": "traversal-recursive", "title": "遍历二叉树：先序、中序、后序（递归）", "number": "5.5",
        "optional": False, "chapter_index": 1, "chapter_number": 5, "chapter_title": "树和二叉树",
    }
    assert pack.topic_ref("undergrad", "red-black-tree")["optional"] is True
    assert pack.topic_ref("undergrad", "nope") is None and pack.topic_ref("undergrad", None) is None
    assert pack.chapter_of("binary-search")[0] == 2 and pack.chapter_number(pack.chapters[1]) == 7


def test_numbers_fall_back_to_order():
    """没写 number 的章 / 节按序号推算。"""
    pack = Pack(
        id="x", name="x", default_profile="u", profiles=[Profile(id="u", name="u")], dir=PACKS_DIR,
        chapters=[{"id": "a", "title": "A", "topics": [{"id": "t1", "title": "T1"}, {"id": "t2", "title": "T2"}]},
                  {"id": "b", "title": "B", "number": 9, "topics": [{"id": "t3", "title": "T3"}, {"id": "t4", "title": "T4", "number": "9.7"}]}],
    )
    assert pack.topic_numbers("u") == {"t1": (1, "1.1"), "t2": (1, "1.2"), "t3": (9, "9.1"), "t4": (9, "9.7")}


def test_steps_for_trims_and_keeps_order():
    pack = get_active_pack()
    assert [s.id for s in pack.steps_for("tree-basics")] == ["preview", "quiz", "summary"]
    assert [s.kind for s in pack.steps_for(pack.topic("tree-basics"))] == ["explain", "game", "summary"]
    # 不写 steps = 全部五步
    assert [s.id for s in pack.steps_for("binary-search")] == ["preview", "demo", "quiz", "code", "summary"]
    # 顺序以 profile.lesson_steps 为准，与 topic.steps 的书写顺序无关
    t = Topic(id="z", title="z", steps=["summary", "preview"])
    assert [s.id for s in pack.steps_for(t, "undergrad")] == ["preview", "summary"]


def test_optional_demos_labs_book():
    pack = get_active_pack()
    tr = pack.topic("traversal-recursive")
    assert tr.optional is False and pack.topic("red-black-tree").optional is True
    assert len(tr.demos) == 1 and tr.demos[0].algo == "traverse"
    assert tr.demos[0].params == {"order": "in", "tree": "ABD##E##C#F##"} and tr.demos[0].title is None
    assert tr.labs == ["inorder-complete", "postorder-write"]
    assert tr.book.sections == ["5.5.1"] and tr.book.pages == [147, 149] and tr.book.algorithms == ["5.1"]
    assert tr.ppt.file.endswith(".pptx") and tr.ppt.slides == [[35, 52]]  # mini-ds 用单段写法，规范成多段
    bs = pack.topic("binary-search")
    assert bs.demos == [] and bs.labs == [] and bs.ppt is None and bs.steps == []
    assert pack.chapters[0].number == 5 and pack.chapters[0].book_pages == [137, 183]


def test_ppt_slides_single_and_multi_segment():
    """ppt.slides 两种写法：单段 [a, b] 与多段 [[a, b], …]，统一规范成多段。"""
    from app.packs.loader import PptRef

    assert PptRef(file="x.pptx", slides=[36, 51]).slides == [[36, 51]]
    multi = PptRef(file="x.pptx", slides=[[91, 94], [98, 98], [110, 113]])
    assert multi.slides == [[91, 94], [98, 98], [110, 113]]
    assert multi.contains(98) and multi.contains(112) and not multi.contains(95)
    assert PptRef(file="x.pptx").slides == [] and not PptRef(file="x.pptx").contains(1)
    for bad in ([5], [9, 3], [[1, 2], [5]], [[1, 2], 3], [[0, 2]], "1-2"):
        with pytest.raises(ValueError):
            PptRef(file="x.pptx", slides=bad)


def test_next_topic_skips_optional():
    pack = get_active_pack()
    assert pack.next_topic_for("undergrad", "tree-basics").id == "traversal-recursive"
    assert pack.next_topic_for("undergrad", "traversal-recursive").id == "binary-search"
    # 后面只剩选学节 → 没有下一节
    assert pack.next_topic_for("undergrad", "binary-search") is None
    assert pack.next_topic_for("undergrad", "red-black-tree") is None


def test_syllabus_outline_has_numbers():
    text = get_active_pack().syllabus_outline("undergrad")
    assert "# 第 5 章 树和二叉树" in text and "# 第 7 章 查找" in text
    assert "- [traversal-recursive] 5.5 遍历二叉树：先序、中序、后序（递归）：" in text
    assert "- [red-black-tree] 7.7 红黑树（选学）：" in text


def test_sources_missing_returns_empty(tmp_path):
    pack = get_active_pack()
    assert pack.sources() == {}
    (tmp_path / "sources.yaml").write_text("textbook:\n  page_offset: 12\n", encoding="utf-8")
    assert pack.model_copy(update={"dir": tmp_path}).sources() == {"textbook": {"page_offset": 12}}


def _strict_pack(**over):
    base = dict(
        id="s", name="s", default_profile="u", book={"title": "教材"},
        profiles=[{"id": "u", "name": "u", "modalities": ["chat", "game"]}],
        chapters=[{"id": "c", "title": "C", "topics": [{"id": "t", "title": "T"}]}], dir=PACKS_DIR,
    )
    base.update(over)
    return Pack(**base)


def test_strict_pack_validation():
    assert _strict_pack().strict
    # 比赛版起一个课程包可以有多个 profile
    assert [p.id for p in _strict_pack(profiles=[{"id": "u", "name": "u"}, {"id": "v", "name": "v"}]).profiles] == ["u", "v"]
    with pytest.raises(ValueError):  # profile id 不能重复
        _strict_pack(profiles=[{"id": "u", "name": "u"}, {"id": "u", "name": "v"}])
    with pytest.raises(ValueError):  # default_profile 必须是它
        _strict_pack(default_profile="v")
    with pytest.raises(ValueError):  # steps 只能取 lesson_steps 的 id
        _strict_pack(chapters=[{"id": "c", "title": "C", "topics": [{"id": "t", "title": "T", "steps": ["demo"]}]}])
    with pytest.raises(ValueError):  # 前置必须存在
        _strict_pack(chapters=[{"id": "c", "title": "C", "topics": [{"id": "t", "title": "T", "prerequisites": ["nope"]}]}])
    with pytest.raises(ValueError):  # topic id 不能重复
        _strict_pack(chapters=[{"id": "c", "title": "C", "topics": [{"id": "t", "title": "T"}, {"id": "t", "title": "T2"}]}])
    with pytest.raises(ValueError):  # 节号必须是字符串（YAML 里 5.10 不加引号会变成 5.1）
        Topic(id="t", title="T", number=5.1)
    with pytest.raises(ValueError):  # lab id 必须 kebab-case
        Topic(id="t", title="T", labs=["Bad_Id"])
    with pytest.raises(ValueError):  # 页码区间 [起, 止]
        Topic(id="t", title="T", book={"pages": [149, 147]})
    with pytest.raises(ValueError):  # demos 必须有 algo
        Topic(id="t", title="T", demos=[{"params": {}}])
    # 没有 book 节的多学段课程包（比赛版 K12）
    assert len(Pack(id="o", name="o", default_profile="a", profiles=[Profile(id="a", name="a"), Profile(id="b", name="b")], dir=PACKS_DIR).profiles) == 2
    with pytest.raises(ValueError):  # topic.profiles 只能写本包的 profile
        _strict_pack(chapters=[{"id": "c", "title": "C", "topics": [{"id": "t", "title": "T", "profiles": ["zz"]}]}])
    with pytest.raises(ValueError):  # demos 的 algo 与 prebuilt 二选一
        Topic(id="t", title="T", demos=[{"algo": "traverse", "prebuilt": "animations/x.html"}])
    with pytest.raises(ValueError):  # prebuilt 只能是包内相对路径
        Topic(id="t", title="T", demos=[{"prebuilt": "../../x.html"}])
    with pytest.raises(ValueError):  # prebuilt 文件必须存在
        _strict_pack(chapters=[{"id": "c", "title": "C", "topics": [{"id": "t", "title": "T", "demos": [{"prebuilt": "nope.html"}]}]}])
    assert not Pack(id="o", name="o", default_profile="a", profiles=[Profile(id="a", name="a")], dir=PACKS_DIR).strict
    # 绘本步骤类型比赛版加回来了（2026-11-06）
    assert LessonStep(id="story", label="绘本", kind="storybook").kind == "storybook"


def test_system_prompt_contains_profile_and_syllabus():
    pack = get_active_pack()
    profile = pack.profiles[0]
    text = build_system_prompt(pack, profile)
    assert profile.audience in text
    assert "# 教学原则" in text
    assert "[traversal-recursive] 5.5" in text
    assert "以教材为准" in text  # 课程包 prompts/course.md
    assert "{{" not in text  # 没有漏渲染的占位符


# ---------------------------------------------------------------- 真实课程包 packs/data-structures
@pytest.fixture(scope="module")
def ds_pack():
    return load_pack("data-structures", base_dir=PACKS_DIR)


CH5 = [
    "tree-basics", "binary-tree-def", "binary-tree-props", "binary-tree-storage", "traversal-recursive",
    "traversal-iterative", "traversal-rebuild", "traversal-apps", "threaded-tree", "tree-storage-forest",
    "tree-forest-traversal", "huffman-tree", "huffman-code", "union-find", "expression-tree", "tree-ai",
]


def test_real_pack_loads(ds_pack):
    assert ds_pack.id == "data-structures" and ds_pack.strict
    assert [p.id for p in ds_pack.profiles] == ["undergrad"] and ds_pack.default_profile == "undergrad"
    prof = ds_pack.profile()
    assert "voice" not in prof.modalities and prof.theme == "ocean"
    assert [(s.id, s.kind) for s in prof.lesson_steps] == [
        ("preview", "explain"), ("demo", "animation"), ("quiz", "game"), ("code", "codelab"), ("summary", "summary")]
    assert ds_pack.book.page_offset == 12
    # 8 章，章号 1～8，每章都有节
    assert [ch.number for ch in ds_pack.chapters] == list(range(1, 9))
    assert all(ch.topics and len(ch.book_pages) == 2 for ch in ds_pack.chapters)
    for name in ("course", "kickoff", "lesson", "lesson_kickoff", "lesson_summary"):
        assert ds_pack.prompt_snippet(name).strip(), f"缺少 prompts/{name}.md"


def test_real_pack_chapter5(ds_pack):
    ch5 = ds_pack.chapters[4]
    assert ch5.id == "ch5" and ch5.number == 5 and ch5.book_pages == [137, 183]
    assert [t.id for t in ch5.topics] == CH5
    nums = ds_pack.topic_numbers("undergrad")
    assert [nums[t][1] for t in CH5] == [f"5.{i}" for i in range(1, 17)]
    assert [t.id for t in ch5.topics if t.optional] == ["union-find"]
    tr = ds_pack.topic("traversal-recursive")
    assert tr.prerequisites == ["binary-tree-storage"] and tr.book.pages == [147, 149] and tr.book.algorithms == ["5.1"]
    assert [s.id for s in ds_pack.steps_for("tree-basics")] == ["preview", "quiz", "summary"]
    assert [s.id for s in ds_pack.steps_for("binary-tree-storage")] == ["preview", "demo", "quiz", "summary"]
    demos = {t.id: [d.algo for d in t.demos] for t in ch5.topics if t.demos}
    assert demos == {
        "binary-tree-storage": ["seq_storage"], "traversal-recursive": ["traverse"],
        "traversal-iterative": ["inorder_stack", "level_order"], "traversal-apps": ["build_preorder", "tree_metrics"],
        "huffman-tree": ["huffman_build"], "huffman-code": ["huffman_code"],
        "traversal-rebuild": ["rebuild_pre_in"], "threaded-tree": ["inorder_thread"],
    }
    labs = {t.id: t.labs for t in ch5.topics if t.labs}
    assert labs == {
        "traversal-recursive": ["inorder-complete", "postorder-write"],
        "traversal-iterative": ["inorder-stack-fix", "level-max-write"],
        "traversal-apps": ["depth-complete", "count-leaves-write", "copy-tree-fix", "leaf-similar-write", "path-sum-write"],
        "huffman-tree": ["huffman-select-complete", "huffman-wpl-write"],
        "huffman-code": ["huffman-code-complete"],
        "union-find": ["union-find-complete"],
        "expression-tree": ["expr-eval-write"],
    }


def test_real_pack_chapter5_ppt_slides(ds_pack):
    """第 5 章课件页区间（P1-2 逐页核对）：每节都有，可多段，各节之间不重叠。"""
    slides = {t.id: t.ppt.slides for t in ds_pack.chapters[4].topics}
    assert all(slides.values()), [k for k, v in slides.items() if not v]
    assert slides["traversal-iterative"] == [[52, 53], [154, 159]]
    assert slides["huffman-code"] == [[91, 94], [98, 98], [110, 113], [162, 162]]
    owner: dict[int, str] = {}
    for tid, segs in slides.items():
        for a, b in segs:
            for k in range(a, b + 1):
                assert k not in owner, f"第 {k} 页同时属于 {owner[k]} 和 {tid}"
                owner[k] = tid


def test_real_pack_topics_well_formed(ds_pack):
    step_ids = {s.id for s in ds_pack.profile().lesson_steps}
    all_labs: list[str] = []
    for ch in ds_pack.chapters:
        lo, hi = ch.book_pages
        for t in ch.topics:
            assert re.fullmatch(rf"{ch.number}\.\d+", t.number), f"{t.id} 节号 {t.number} 不属于第 {ch.number} 章"
            assert t.title and t.summary and t.steps, t.id
            assert set(t.steps) <= step_ids and t.steps[0] == "preview" and t.steps[-1] == "summary", t.id
            # 有演示 / 编程题的节，步骤里必须有对应步骤
            if t.demos:
                assert "demo" in t.steps, t.id
            if t.labs:
                assert "code" in t.steps, t.id
            for d in t.demos:
                assert re.fullmatch(r"[a-z][a-z0-9_]*", d.algo) and isinstance(d.params, dict), t.id
            all_labs += t.labs
            if t.book and t.book.pages:
                assert lo <= t.book.pages[0] <= t.book.pages[1] <= hi, f"{t.id} 页码超出本章范围"
    assert len(all_labs) == len(set(all_labs)), "lab id 全局不能重复"
    # 每章节号连续 1..n
    nums = ds_pack.topic_numbers("undergrad")
    for ch in ds_pack.chapters:
        assert [nums[t.id][1] for t in ch.topics] == [f"{ch.number}.{i}" for i in range(1, len(ch.topics) + 1)]
    optional = sorted(t.id for ch in ds_pack.chapters for t in ch.topics if t.optional)
    assert optional == ["external-sort", "red-black-tree", "union-find"]


# ---------------------------------------------------------------- 多学段课程包（mini-k12）
def test_multi_profile_pack_trims_topics_and_numbers():
    pack = load_pack("mini-k12")
    assert [p.id for p in pack.profiles] == ["k1", "k2"] and pack.default_profile == "k2"
    k1 = pack.profile("k1")
    assert k1.voice_first and k1.examples == ["给我讲个故事", "考考我"] and k1.composer_hint == "想听故事吗？"
    assert [t.id for _c, t in pack.topics_for("k1")] == [
        "what-is-ai", "ai-around-us", "image-recognition", "what-is-algorithm", "sorting"]
    assert len(pack.topics_for("k2")) == 7 and len(pack.topics_for(None)) == 7
    # 节号按裁剪后的章内序号推算；写了 number 的直接用
    assert pack.topic_numbers("k1")["image-recognition"] == (1, "1.3")
    assert pack.topic_numbers("k2")["image-recognition"] == (1, "1.4")
    assert pack.topic_numbers("k2")["searching"] == (2, "2.5") and "searching" not in pack.topic_numbers("k1")
    assert pack.has_topic("k2", "ai-history") and not pack.has_topic("k1", "ai-history")
    assert pack.topic_ref("k1", "ai-history")["number"] == ""  # 学段外：节号为空
    assert pack.next_topic_for("k1", "ai-around-us").id == "image-recognition"
    # 看不到的先修沿先修链往上接
    assert pack.prerequisites_for("k1", pack.topic("image-recognition")) == ["what-is-ai"]
    assert pack.prerequisites_for("k2", pack.topic("image-recognition")) == ["ai-history"]
    outline = pack.syllabus_outline("k1")
    assert "ai-history" not in outline and "- [sorting] 2.2 排序：" in outline


def test_multi_profile_steps_demos_resources_depth():
    pack = load_pack("mini-k12")
    assert [s.id for s in pack.steps_for("sorting", "k1")] == ["story", "quiz", "summary"]
    assert [s.id for s in pack.steps_for("sorting", "k2")] == ["explain", "animation", "quiz", "summary"]
    assert [s.id for s in pack.steps_for("ai-history", "k2")] == ["explain", "quiz", "summary"]
    t = Topic(id="z", title="z", steps=["explain"])  # 只写了 k2 的步骤：k1 过滤后一步不剩 → k1 全部步骤
    assert [s.id for s in pack.steps_for(t, "k1")] == ["story", "quiz", "summary"]
    d = pack.topic("sorting").demos[0]
    assert d.prebuilt == "animations/sorting.html" and d.algo is None and d.title == "冒泡排序动画"
    assert pack.prebuilt_path(d.prebuilt).is_file() and pack.demos_for("sorting", "k1") == [d]
    res = pack.topic("sorting").resources
    assert [(r.kind, r.title) for r in res] == [("html", "排序互动页"), ("pdf", "排序学习单")]
    assert pack.topic("what-is-ai").depth == {"k1": "体验", "k2": "认识"}
    with pytest.raises(ValueError):
        Topic(id="t", title="T", resources=[{"kind": "mp3", "title": "x", "url": "u"}])
    with pytest.raises(ValueError):  # voice_first 要开 voice
        Profile(id="x", name="x", voice_first=True, modalities=["chat"])


def test_system_prompt_uses_profile_trimmed_outline():
    pack = load_pack("mini-k12")
    text = build_system_prompt(pack, pack.profile("k1"))
    assert "1～3 年级" in text and "[sorting] 2.2" in text and "[ai-history]" not in text
