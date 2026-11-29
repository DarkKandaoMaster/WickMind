"""学习资料预生成：每节专属场景课一份讲义（docx）、课件（pptx）、习题 / 练习单（docx），现场点开即得。

  python tools/scenegen/materials.py --textbook ys-xxkj-g5[,gz-zj-xb4] [--units u5] [--lessons u5-4] [--force] [--rebuild] [--all-mapped]
  python tools/scenegen/run.py --textbook ys-xxkj-g5 --steps materials        # 也可以作为 run.py 的一步

产物（课程包里）：packs/k12-ai/materials/<教材>/<课>/
  handout.docx / slides.pptx / exercises.docx   二进制，不进 git（.gitignore；上线由 tools/deploy-ss.sh 和配音一起同步）
  materials.json                                 大纲与下载名（入 git；后端据此列卡片、出 material 产物）
中间产物：data/scenegen/<教材>/<课>/materials.json（模型写的内容 + 核对记录，续跑 / 改版式重排用）。

每课流程：
1. 上下文：教材位置（教材 / 单元 / 课 / 页码）、教材页文字（pdftotext）、本学段讲义、场景课"讲一讲"卡片、本课题库题。
2. gpt-6.2-astra 一次写三份内容（JSON；讲义 / 课件 / 习题共用同一套例子，深浅按学段）；规则检查不过贴回去改（最多 3 次）。
   习题 = 题库里本课（不够用通用题）已核对的题 + 模型补的题（简答 / 动手 / 计算 / 编程按学段）。
3. gpt-6-luna 独立复核：逐题自己做一遍、读一遍讲义例题与要点，列出答案错误 / 题意不清 / 科学性问题；
   有问题让 astra 只改有问题的那几处（JSON 补丁），改完再查一次规则。
4. 排版（backend app/agent/generators/material_design.py，和现场生成同一套版式：kid / teen 配色、封面用本课场景插画），
   写 materials.json。

缓存：内容（第 2～3 步）粘性——有就用，--force 重写；版式改了用 --rebuild 只重排文件（不调模型）。
默认只做有专属场景 yaml 的课（114 节）；--all-mapped = 本书所有映射了知识点的课。
花费记在 data/logs/scenegen-*.json（同 run.py）。不删文件。
"""

from __future__ import annotations

import argparse
import asyncio
import re
import sys
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


from common import (  # noqa: E402
    CHECK_MODEL, PACK_DIR, PLANNER_MODEL, RUN, Fatal, is_low, lesson_pages, lesson_work, pack as load_pack, read_json,
    respond_json, select_lessons, sha, style_of, textbook_pages_text, write_json,
)

from app.agent import quizbank  # noqa: E402
from app.agent.generators import material as material_gen  # noqa: E402
from app.agent.generators import material_design  # noqa: E402

VERSION = 1
KIND_FILES = {"handout": "handout.docx", "slides": "slides.pptx", "exercises": "exercises.docx"}

# 各学段的份量：讲义小节数、课件页数（不含封面 / 结束页）、习题总数、其中题库题上限
SIZE = {
    "p1": {"handout": (5, 6), "slides": (5, 7), "exercises": 6, "bank": 3},
    "p2": {"handout": (6, 8), "slides": (6, 9), "exercises": 8, "bank": 4},
    "p3": {"handout": (6, 9), "slides": (7, 10), "exercises": 10, "bank": 5},
    "p4": {"handout": (6, 9), "slides": (7, 10), "exercises": 10, "bank": 5},
}
# 文件里的小标签（例题框 / 提示框 / 习题两部分），按学段
DOC_LABELS = {
    "p1": {"example": "和孩子一起试一试", "answer": "参考：", "notes": "给爸爸妈妈的小提示", "part1": "亲子小练习", "part2": "参考答案（给爸爸妈妈）"},
    "kid": {"example": "举个例子", "answer": "答案：", "notes": "小灯提示", "part1": "练一练", "part2": "参考答案"},
    "teen": {"example": "例题", "answer": "解答：", "notes": "学习提示", "part1": "题目", "part2": "参考答案与解析"},
}
SLIDE_EXAMPLE = {"p1": "一起试一试", "kid": "动手试一试", "teen": "例题 / 试一试"}
END_LINE = {"p1": "今天的小课堂结束啦！", "kid": "今天的学习完成啦！", "teen": "本课完"}
NAME_LINE = {"p1": "孩子姓名 ____________    陪练家长 ____________    日期 ____________"}

BAD_MARKS = re.compile(r"\*\*|```|\$|\\\(|\\\[|^#+\s", re.M)


def tier(profile_id: str) -> str:
    return "p1" if is_low(profile_id) else ("kid" if profile_id == "p2" else "teen")


def panel_labels(pack, style: str, profile_id: str) -> dict[str, str]:
    """卡片名（_defaults.yaml materials.items 按学段合并后的 label），用作文件名 / 封面标签。"""
    m = (pack.default_scenes.get(style) or None)
    mats = m.materials if m else None
    if mats is None:
        return {"handout": "讲义", "slides": "课件", "exercises": "习题"}
    items = mats.for_profile(profile_id, {}).items
    return {k: str((items.get(k) or {}).get("label") or v) for k, v in {"handout": "讲义", "slides": "课件", "exercises": "习题"}.items()}


# ---------------------------------------------------------------- 上下文
def lesson_context(pack, tb, unit, lesson, profile) -> dict:
    topics = []
    for tid in lesson.topics:
        t = pack.topic(tid)
        if t is None or not t.visible_to(profile.id):
            continue
        topics.append({"id": t.id, "title": t.title, "summary": t.summary, "depth": (t.depth or {}).get(profile.id, ""),
                       "notes": (pack.notes_markdown(t.id, profile.id) or "")[:5000]})
    start, end = lesson_pages(lesson, unit)
    cards = []
    sc = pack.scene(tb.id, lesson.id, profile.id)
    if sc is not None:
        for a in sc.activities:
            if a.kind == "notes":
                cards = [{"title": c.title, "text": re.sub(r"\*\*(.+?)\*\*", r"\1", c.text)} for c in a.cards]
    return {
        "textbook": tb.label(), "textbook_title": tb.title, "grades": tb.grades,
        "unit": f"{unit.number} {unit.title}".strip(), "lesson": f"{lesson.number} {lesson.title}".strip(),
        "pages": [start, end], "topics": topics, "cards": cards,
        "textbook_pages": textbook_pages_text(tb, start, end, limit=7000),
        "profile": {"id": profile.id, "name": profile.name, "audience": profile.audience, "depth": profile.depth, "tone": profile.tone},
    }


def bank_items(pack, tb, lesson, profile, n: int) -> list[dict]:
    """题库里本课（不够用通用题）的已核对题 → 纸面题（material.bank_to_exercise 的形状）。"""
    key = quizbank.lesson_key(tb.id, lesson.id)
    out: list[dict] = []
    import random

    rng = random.Random(f"{tb.id}/{lesson.id}")
    for tid in lesson.topics:
        if len(out) >= n:
            break
        if not pack.has_topic(profile.id, tid):
            continue
        got = material_gen.bank_exercises(pack.dir, tid, n - len(out), rng=rng, profile_id=profile.id, lesson=key)
        out += [x for x in got if x["question"] not in {y["question"] for y in out}]
    for x in out:
        x["source"] = "题库（已核对）"
    return out[:n]


# ---------------------------------------------------------------- 提示词
TIER_RULES = {
    "p1": """
## 这个学段：小学低年级（6～9 岁）——讲义写成"给爸爸妈妈的学习单"
- 讲义（handout）的读者是**家长**：告诉家长孩子这一课学了什么、用孩子听得懂的话怎么讲、在家怎么陪孩子玩着练。
  小节建议：孩子今天学了什么 → 用孩子听得懂的话说一说（2～3 个比喻 / 身边例子）→ 在家一起玩（1～2 个亲子小活动：
  需要什么、怎么做、做到什么程度就算会了，放进 example / answer）→ 和孩子聊一聊（3 个可以问孩子的问题，answer 写参考回答）
  → 小贴士（用眼、上网安全、多鼓励等，和本课相关）。body 用对家长说话的口吻，平实、具体，不说教。
- 课件（slides）是家长和孩子一起翻的"亲子小课件"：每页 2～3 条要点，每条 ≤ 14 字、口语化，多用"我们""你发现了吗"；
  example 写一个一起做的小动作 / 小问题；body（讲者备注）写给家长：这一页怎么讲给孩子听。
- 习题（exercises）是"亲子小练习"：只用选择题、判断题和"说一说 / 画一画 / 找一找"类的动手题；题干一句话（≤ 25 字），
  选项 ≤ 8 字；answer 写给家长看的参考答案，explanation 一句话说为什么。不出现代码、英文缩写和术语。
- 讲义的 body / notes 和课件的讲者备注是写给家长的：用自然、完整的句子（不受下面"每句不超过 20 个字"的限制），
  一段 2～4 句，说清"为什么这样做、孩子可能怎么回答、怎么接话"；给孩子看的要点、例子和题目才要短句。""",
    "kid": """
## 这个学段：小学高年级（10～12 岁）
- 讲义：学习目标 → 知识要点 2～3 节（每节一个要点 + 一个身边的例子）→ 举个例子（带答案）→ 动手试一试 → 容易弄错的地方 → 小结。
  句子短、具体，可以用比喻但要点明真实概念；代码最多 5 行。
- 课件：每页 3～4 条要点，每条 ≤ 22 字；body（讲者备注）写老师 / 学生翻到这页时可以怎么讲。
- 习题：选择、判断、填空、连线 / 排序题为主，简答题不超过 2 道；题干清楚、贴近生活。""",
    "teen": """
## 这个学段：初中 / 高中
- 讲义：学习目标与重难点 → 知识要点 3～4 节（是什么、怎么做到的、为什么有效；有算法写清步骤）→ 例题（完整解答，
  手工推算写出每一步）→ 易错点 → 要点回顾 → 拓展思考（标"（拓展）"）。可以有简单的数学表达（写成普通文字）和短小的 Python。
- 课件：每页 3～5 条要点，每条 ≤ 28 字；body（讲者备注）写展开讲解；example 放这一页的例题 / 小练习。
- 习题：选择 / 判断 / 填空 / 简答为主，高中可以有计算题（如准确率、信息熵）和短编程题（Python，参考代码写在 answer 里，
  用 input()/print()，≤ 20 行）；difficulty 1 基础 / 2 中等 / 3 提高，大致 5 : 3 : 2。""",
}


def instructions(t: str, size: dict, n_model: int, notes: str) -> str:
    hs, he = size["handout"]
    ss, se = size["slides"]
    return f"""你是中小学人工智能 / 信息科技课的资深教研员，给一节课写三份配套学习资料的**内容**（之后由程序排版成 Word 讲义、PPT 课件、Word 习题）。
三份资料讲同一节课、用同一套例子，紧扣下面给出的"本课教材位置、教材页文字、本学段讲义、场景课讲一讲卡片"，深浅严格按学段。
{TIER_RULES[t]}

## 输出：一个 JSON 对象，只输出 JSON（不要围栏、不要解释）
{{
  "handout": {{"title": "讲义标题（带课号课名）", "subtitle": "一句话：本讲内容",
    "sections": [{{"heading": "小节标题", "ref": "出处：只写本课的教材页码，如 教材第 56 页；不确定就写空串",
                  "bullets": ["要点（一句话）"], "body": "展开说明（完整句子）", "example": "可选：例子 / 例题 / 活动",
                  "answer": "可选：例子的答案或活动的参考", "notes": "可选：提示（容易错在哪 / 怎么检查 / 给家长的话）"}}]}},
  "slides": {{"title": "课件标题", "subtitle": "一句话",
    "sections": [{{"heading": "这一页的标题", "bullets": ["屏幕上的要点"], "body": "讲者备注：这一页怎么讲",
                  "example": "可选：这一页上展示的小例子 / 小练习", "answer": "可选：小练习答案（只进备注）"}}]}},
  "exercises": {{"title": "习题标题", "subtitle": "一句话：适用范围",
    "items": [{{"type": "选择题|判断题|填空题|连线题|排序题|简答题|动手题|计算题|编程题", "difficulty": 1,
               "question": "题干（完整、无歧义，需要的数据写在题干里；连线题把两列都写在题干里）",
               "options": ["选择题才写，3～4 个，不带 A. B. 前缀"], "code": "可选：题干附带的代码（保留换行）",
               "answer": "答案（选择题写字母 + 选项内容）", "explanation": "解析", "scoring": "简答 / 编程题的评分要点",
               "ref": "可选：教材第 N 页"}}]}}
}}

## 份量
- handout.sections {hs}～{he} 节；每节 bullets 2～5 条（每条 ≤ 40 字）。
- slides.sections {ss}～{se} 页（不含封面和结束页，程序会加）：第一页是"这节课我们要……"（学习目标），最后一页是小结；
  中间每页只讲一件事；example 放在 2～4 页上即可。
- exercises.items 恰好 {n_model} 道（下面"已有题目"是题库里已核对过的题，程序会放在前面，你写的不要和它们重复）。

## 准确性（最重要）
- 内容只依据给出的资料与公认常识；数字、年代、人名、产品名不确定就不写。不要编造教材里没有的出处、实验数据、网址、书名。
- ref 只能写给出的教材页码范围内、在页文字里确实出现相关内容的页码；拿不准就写空串。
- 题目答案必须唯一且正确：先自己做一遍再写答案；判断题 answer 写"对"或"错"；有计算的写出算式。
- 所有文字用简体中文；不要 Markdown（不要 ** # ``` 列表符号）、不要 LaTeX；公式写成普通文字（如 准确率 = 预测对的个数 ÷ 总数）。
- 不要出现知识点 id、"WickMind""小灯"之类产品名（程序会加页脚）。
{('## 课程包对资料的约定（优先）' + chr(10) + notes) if notes else ''}
"""


def brief(ctx: dict, bank: list[dict]) -> str:
    parts = [
        f"# 本课教材位置\n{ctx['textbook']}（{ctx['textbook_title']}，{ctx['grades']}）· {ctx['unit']} · {ctx['lesson']}"
        + (f"，教材第 {ctx['pages'][0]}～{ctx['pages'][1]} 页" if ctx["pages"][0] else ""),
        f"# 学段\n{ctx['profile']['name']}：{ctx['profile']['audience']}\n讲解口径：{ctx['profile']['depth']}\n语气：{ctx['profile']['tone']}",
    ]
    for t in ctx["topics"]:
        parts.append(f"# 本课知识点：{t['title']}（{t['depth']}）\n{t['summary']}\n\n## 本学段讲义稿\n{t['notes']}")
    if ctx["cards"]:
        parts.append("# 场景课里\"讲一讲\"的卡片（学生在课上已经看过，资料里的例子尽量和它们一致、再展开）\n"
                     + "\n".join(f"- {c['title']}：{c['text']}" for c in ctx["cards"]))
    if ctx["textbook_pages"]:
        parts.append(f"# 教材页文字（pdftotext 抽取，可能有错字和断行；页码以【第 N 页】为准）\n{ctx['textbook_pages']}")
    if bank:
        parts.append("# 已有题目（题库里已核对，程序放在习题最前面；不要重复）\n"
                     + "\n".join(f"- {x['type_label']}：{' '.join(x['question'].split())[:90]}" for x in bank))
    return "\n\n".join(parts)


# ---------------------------------------------------------------- 检查
def _texts(obj) -> list[str]:
    if isinstance(obj, str):
        return [obj]
    if isinstance(obj, dict):
        return [s for v in obj.values() for s in _texts(v)]
    if isinstance(obj, list):
        return [s for v in obj for s in _texts(v)]
    return []


def _page_nums(ref: str) -> list[int]:
    return [int(x) for x in re.findall(r"(\d+)\s*页", ref or "")] + [int(x) for x in re.findall(r"第\s*(\d+)\s*[～~\-]", ref or "")]


def check_content(obj: dict, size: dict, n_model: int, pages: list, topic_ids: list[str], t: str) -> list[str]:
    errs: list[str] = []
    if not isinstance(obj, dict):
        return ["顶层要是对象 {handout, slides, exercises}"]
    for part in ("handout", "slides", "exercises"):
        if not isinstance(obj.get(part), dict):
            errs.append(f"缺 {part}")
    if errs:
        return errs
    for part in ("handout", "slides"):
        secs = obj[part].get("sections") or []
        lo, hi = size[part]
        if not lo <= len(secs) <= hi + 1:
            errs.append(f"{part}.sections 要 {lo}～{hi} 节，实际 {len(secs)}")
        for i, sec in enumerate(secs):
            if not isinstance(sec, dict) or not str(sec.get("heading") or "").strip():
                errs.append(f"{part}.sections[{i}] 缺 heading")
                continue
            bl = [b for b in sec.get("bullets") or [] if str(b).strip()]
            if not 1 <= len(bl) <= 6:
                errs.append(f"{part}.sections[{i}] bullets 要 1～5 条，实际 {len(bl)}")
            lim = {"p1": 18, "kid": 26, "teen": 34}[t] if part == "slides" else 48
            long = [b for b in bl if len(str(b)) > lim]
            if long:
                errs.append(f"{part}.sections[{i}] 有要点超过 {lim} 字：{str(long[0])[:30]}…")
    items = obj["exercises"].get("items") or []
    if len(items) != n_model:
        errs.append(f"exercises.items 要恰好 {n_model} 道，实际 {len(items)}")
    for i, it in enumerate(items):
        if not isinstance(it, dict) or not str(it.get("question") or "").strip() or not str(it.get("answer") or "").strip():
            errs.append(f"exercises.items[{i}] 缺 question / answer")
            continue
        if "选择" in str(it.get("type")):
            opts = it.get("options") or []
            if not 3 <= len(opts) <= 4:
                errs.append(f"exercises.items[{i}] 选择题要 3～4 个选项")
            elif not re.match(r"^\s*[A-D]", str(it["answer"])):
                errs.append(f"exercises.items[{i}] 选择题 answer 要以选项字母开头（如 B. …）")
        if t == "p1" and ("代码" in str(it.get("type")) or it.get("code")):
            errs.append(f"exercises.items[{i}] 小学低年级不出代码题")
    texts = _texts(obj)
    bad = [x for x in texts if BAD_MARKS.search(x)]
    if bad:
        errs.append(f"有 Markdown / LaTeX 记号（** # ``` $ \\( 之类），如：{bad[0][:40]}")
    ids = [tid for tid in topic_ids if "-" in tid and any(tid in x for x in texts)]
    if ids:
        errs.append(f"出现了知识点 id {ids}，改成中文名称")
    lo, hi = pages if pages and pages[0] else (None, None)
    for part in ("handout",):
        for i, sec in enumerate(obj[part].get("sections") or []):
            nums = _page_nums(str((sec or {}).get("ref") or ""))
            if nums and (lo is None or any(n < lo - 1 or n > (hi or lo) + 1 for n in nums)):
                errs.append(f"{part}.sections[{i}].ref 的页码 {nums} 不在本课教材页 {lo}～{hi} 里（拿不准就写空串）")
    return errs


# ---------------------------------------------------------------- 复核
REVIEW = """你是严格的学科审校。下面是一节中小学人工智能 / 信息科技课的学习资料（讲义、课件要点、习题，JSON）。
请逐题自己独立做一遍，并通读讲义与课件，找出**确定的**问题：
- 习题答案错误、不唯一，或题干信息不足 / 有歧义；选择题选项里有两个都对；
- 讲义 / 课件里的科学性错误（概念说错、例子算错、因果说反），或明显超出学段 / 编造的出处与数据；
- 对低龄学段用了难懂的术语且没解释。
不要挑措辞风格的小毛病；没把握的不要报。只输出 JSON：
{"problems": [{"where": "exercises.items[3] | handout.sections[2] | slides.sections[1]", "issue": "问题", "fix": "怎么改（给出正确内容）"}]}
没有问题就输出 {"problems": []}。"""

PATCH = """下面是学习资料 JSON 和审校列出的问题。只改有问题的地方，输出 JSON 补丁（只输出 JSON）：
{"handout.sections": {"<下标>": 整节新内容}, "slides.sections": {"<下标>": 整页新内容}, "exercises.items": {"<下标>": 整题新内容}}
没涉及的键不要写；新内容字段格式和原来一样；仍要遵守原来的要求（不用 Markdown / LaTeX、答案唯一正确、页码不编造）。
审校意见如果是错的，可以不改那一处。"""


def _review_view(obj: dict, bank: list[dict]) -> str:
    view = {
        "handout": obj["handout"],
        "slides": {"sections": [{k: s.get(k) for k in ("heading", "bullets", "example", "answer")} for s in obj["slides"]["sections"]]},
        "exercises": {"items": obj["exercises"]["items"]},
    }
    import json

    return json.dumps(view, ensure_ascii=False)


def apply_patch(obj: dict, patch: dict) -> int:
    n = 0
    for key, path in (("handout.sections", ("handout", "sections")), ("slides.sections", ("slides", "sections")),
                      ("exercises.items", ("exercises", "items"))):
        for k, v in (patch.get(key) or {}).items():
            try:
                i = int(k)
            except (TypeError, ValueError):
                continue
            arr = obj[path[0]][path[1]]
            if 0 <= i < len(arr) and isinstance(v, dict):
                arr[i] = v
                n += 1
    return n


# ---------------------------------------------------------------- 一课
def _clean_name(s: str) -> str:
    return re.sub(r'[\\/:*?"<>|]+', "-", s).strip() or "资料"


async def make_content(pack, tb, unit, lesson, profile, *, force: bool) -> dict:
    """模型写内容 + 复核（缓存 data/scenegen/<tb>/<lesson>/materials.json）。"""
    work = lesson_work(tb.id, lesson.id)
    cache = work / "materials.json"
    old = read_json(cache)
    if old and not force and old.get("version") == VERSION and old.get("content"):
        return old
    t = tier(profile.id)
    size = SIZE.get(profile.id, SIZE["p4"])
    ctx = lesson_context(pack, tb, unit, lesson, profile)
    bank = bank_items(pack, tb, lesson, profile, size["bank"])
    n_model = size["exercises"] - len(bank)
    notes = pack.generator_notes("material", profile.id)
    ins = instructions(t, size, n_model, notes)
    topic_ids = [x["id"] for x in ctx["topics"]]
    chk = lambda o: check_content(o, size, n_model, ctx["pages"], topic_ids, t)  # noqa: E731
    t0 = time.time()
    obj = await respond_json(PLANNER_MODEL, ins, brief(ctx, bank), kind="materials", check=chk)
    review = await respond_json(CHECK_MODEL, REVIEW, _review_view(obj, bank), kind="materials-review", effort="low",
                                check=lambda o: [] if isinstance(o, dict) and isinstance(o.get("problems"), list) else ["要 {problems: [...]}"])
    problems = review.get("problems") or []
    patched = 0
    if problems:
        import json

        patch = await respond_json(
            PLANNER_MODEL, PATCH,
            f"# 资料 JSON\n{json.dumps(obj, ensure_ascii=False)}\n\n# 审校问题\n{json.dumps(problems, ensure_ascii=False)}",
            kind="materials-patch",
            check=lambda o: [] if isinstance(o, dict) else ["要 JSON 对象"],
        )
        trial = json.loads(json.dumps(obj, ensure_ascii=False))
        patched = apply_patch(trial, patch)
        errs = chk(trial)
        if errs:
            RUN.note("materials", f"{tb.id}/{lesson.id} 补丁后规则不过，保留原稿", why="；".join(errs)[:200])
        else:
            obj = trial
    data = {
        "version": VERSION, "made": time.strftime("%Y-%m-%d %H:%M"), "model": PLANNER_MODEL, "seconds": round(time.time() - t0, 1),
        "content": obj, "bank": bank, "review": problems, "patched": patched,
        "context_sha": sha(ctx, ins),
    }
    write_json(cache, data)
    return data


def to_exercise(it: dict) -> dict:
    """模型写的题 → 纸面题（material.parse_exercises 的单题形状）。"""
    import json

    return material_gen.parse_exercises(json.dumps({"items": [it]}, ensure_ascii=False))["items"][0]


def build_files(pack, tb, unit, lesson, profile, data: dict) -> dict:
    """按内容排版三份文件 + 写 materials.json（课程包里）。返回条目。"""
    out_dir = pack.material_dir(tb.id, lesson.id)
    out_dir.mkdir(parents=True, exist_ok=True)
    style = style_of(profile)
    t = tier(profile.id)
    labels = panel_labels(pack, style, profile.id)
    sc = pack.scene(tb.id, lesson.id, profile.id)
    cover = pack.dir / sc.image_rel() if sc is not None else None
    from app.agent.activity import material_meta_line

    meta_line = material_meta_line(tb, unit, lesson)
    lesson_name = f"{lesson.number} {lesson.title}".strip()
    content = data["content"]
    look = {
        "style": style, "cover": str(cover) if cover and cover.is_file() else None, "meta": meta_line,
        "labels": DOC_LABELS[t], "example_label": SLIDE_EXAMPLE[t], "end": END_LINE[t], "tier": t,
    }
    if t in NAME_LINE:
        look["name_line"] = NAME_LINE[t]
    items: dict[str, dict] = {}
    # 讲义 / 课件
    for kind in ("handout", "slides"):
        cfg = material_gen.parse_config(__import__("json").dumps(content[kind], ensure_ascii=False))
        pages = material_design.build(kind, cfg, out_dir / KIND_FILES[kind], {**look, "tag": labels[kind]})
        fmt, fmt_name = material_gen.KINDS[kind]
        data_ = {"format_name": fmt_name, "filename": _clean_name(f"{lesson_name}-{labels[kind]}") + f".{fmt}",
                 "sections": [{"heading": s["heading"], "bullets": s["bullets"], "notes": s.get("notes", "")} for s in cfg["sections"]]}
        items[kind] = {
            "title": cfg["title"], "subtitle": cfg["subtitle"], "format": fmt, **data_,
            "pages": pages if kind == "slides" else len(cfg["sections"]),
            "brief": material_gen.build_brief({**data_, "subtitle": cfg["subtitle"]}, cfg["title"]),
        }
    # 习题
    ex = content["exercises"]
    model_items = [to_exercise(x) for x in ex.get("items") or []]
    for x in model_items:
        x["source"] = ""
    all_items = sorted(list(data.get("bank") or []) + model_items, key=lambda x: x["difficulty"])
    cfg = {"title": str(ex.get("title") or f"{lesson_name} {labels['exercises']}"), "subtitle": str(ex.get("subtitle") or ""), "items": all_items}
    material_design.build("exercises", cfg, out_dir / KIND_FILES["exercises"], {**look, "tag": labels["exercises"], "cover": None})
    secs = material_gen.exercise_sections(all_items)
    data_ = {"format_name": "Word 习题集", "filename": _clean_name(f"{lesson_name}-{labels['exercises']}") + ".docx", "sections": secs}
    items["exercises"] = {"title": cfg["title"], "subtitle": cfg["subtitle"] or f"共 {len(all_items)} 题，附答案与解析", "format": "docx",
                          **data_, "pages": None, "count": len(all_items),
                          "brief": material_gen.build_brief({**data_, "subtitle": cfg["subtitle"]}, cfg["title"])}
    for k, it in items.items():
        it["size_bytes"] = (out_dir / KIND_FILES[k]).stat().st_size
    manifest = {
        "textbook": tb.id, "lesson": lesson.id, "profile": profile.id, "made": data.get("made"), "model": data.get("model"),
        "review_problems": len(data.get("review") or []), "patched": data.get("patched", 0), "items": items,
    }
    (out_dir / "materials.json").write_text(__import__("json").dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return manifest


async def do_lesson(pack, tb, unit, lesson, *, force: bool, rebuild: bool) -> str:
    profile = pack.profile(tb.profile)
    out_dir = pack.material_dir(tb.id, lesson.id)
    have = out_dir is not None and all((out_dir / f).is_file() for f in KIND_FILES.values()) and (out_dir / "materials.json").is_file()
    cache = read_json(lesson_work(tb.id, lesson.id) / "materials.json")
    cached = bool(cache and cache.get("version") == VERSION and cache.get("content"))
    if have and cached and not force and not rebuild:
        return "cached"
    data = await make_content(pack, tb, unit, lesson, profile, force=force)
    await asyncio.to_thread(build_files, pack, tb, unit, lesson, profile, data)
    return "rebuilt" if cached and not force else "ok"


async def run(tb, sel, force: bool = False, rebuild: bool = False, all_mapped: bool = False) -> dict:
    """run.py 的一步 / 命令行入口共用：sel = [(unit, lesson)]。"""
    pack = load_pack(fresh=True)
    todo = []
    for unit, ls in sel:
        if not ls.topics:
            continue
        if not all_mapped and not pack.has_scene(tb.id, ls.id):
            RUN.mark(tb.id, ls.id, "materials", "skip：没有专属场景")
            continue
        todo.append((unit, ls))
    RUN.note("materials", f"{tb.id}：{len(todo)} 课")
    res = await asyncio.gather(*(do_lesson(pack, tb, u, ls, force=force, rebuild=rebuild) for u, ls in todo), return_exceptions=True)
    fails = 0
    for (_, ls), r in zip(todo, res):
        if isinstance(r, Exception):
            fails += 1
            RUN.problem("materials", f"{tb.id}/{ls.id}：{r!r}"[:400])
            RUN.mark(tb.id, ls.id, "materials", f"FAIL：{r!r}")
            if isinstance(r, Fatal):
                raise r
        else:
            RUN.mark(tb.id, ls.id, "materials", r)
    return {"lessons": len(todo), "failed": fails}


async def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="学习资料预生成（讲义 / 课件 / 习题）")
    ap.add_argument("--textbook", required=True)
    ap.add_argument("--units", default="")
    ap.add_argument("--lessons", default="")
    ap.add_argument("--force", action="store_true", help="内容也重写（调模型）")
    ap.add_argument("--rebuild", action="store_true", help="只按缓存内容重排文件（版式改了用）")
    ap.add_argument("--all-mapped", action="store_true", help="所有映射了知识点的课（默认只做有专属场景的课）")
    a = ap.parse_args(argv)
    RUN.args = {**vars(a), "tool": "materials"}
    pack = load_pack(fresh=True)
    units = [x for x in a.units.split(",") if x] or None
    lessons = [x for x in a.lessons.split(",") if x] or None
    code = 0
    try:
        for tid in [x.strip() for x in a.textbook.split(",") if x.strip()]:
            tb = pack.textbook(tid)
            if tb is None:
                print("没有这本教材：", tid)
                return 2
            sel = select_lessons(tb, units, lessons)
            t0 = time.time()
            try:
                r = await run(tb, sel, force=a.force, rebuild=a.rebuild, all_mapped=a.all_mapped)
                RUN.steps[f"{tid}:materials"] = {"wall_s": round(time.time() - t0, 1), **r}
            except Fatal:
                raise
            except Exception as e:  # noqa: BLE001
                RUN.problem("materials", f"{tid} 整步出错：{e!r}\n{traceback.format_exc()[-1200:]}")
            RUN.save()
    except Fatal as e:
        RUN.fatal = RUN.fatal or str(e)
    except KeyboardInterrupt:
        RUN.problem("materials", "被手动中断（重跑同一条命令会靠缓存续上）")
        code = 130
    finally:
        p = RUN.save()
        rep = RUN.report()
        p.with_suffix(".txt").write_text(rep + "\n", encoding="utf-8")
        print("\n" + rep)
        print(f"\n日志：{p}")
    return 3 if RUN.fatal else code


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
