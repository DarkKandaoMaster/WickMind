"""离线 mock 后端：复用真实 app（路由 / 数据库 / 模板 / 题库 / C 运行器），只把模型调用换成假的。

用途：没有网络 / 没有 API 额度时验证前端与上课流程。会话与消息写到 data/wickmind-mock-ds.db（SQLite）。
- 自由提问：按关键词回固定文案并触发对应生成器，逐字流式：
    "演示 / 动画"          → create_stage_demo（工具可用时；否则 create_algo_demo（按话里的知识点挑：该节 syllabus 配了 demos 就用 demos[0]，
                              否则中序遍历教材树 ABD##E##C#F##；话里有"先序 / 后序"就换遍历次序）
    "出…题 / 练习 / 考"    → create_quiz（题库优先；题库不够时假模型补 2 道合法题）
    "编程 / 代码"          → create_codelab（labs 题库优先；没有题的节由假模型出一道"统计结点个数"）
    "故事 / 绘本"          → create_storybook（离线假实现：不写故事、不生图、不配音，出"离线占位绘本"）
    "讲义 / 习题 / PPT"    → create_material（这一轮有该工具时：PPT / 课件 → slides，习题 / 试卷 / 作业题 → exercises，
                              其余 handout；没有这个工具时 mock 回"暂时用不了"并建议改做练习）
    其它                   → 一段中序遍历的讲解（带 C 代码块，验证 shiki 高亮）
  话里的知识点按 课程包节标题的二字词重合度 猜，猜不出用 5.5 遍历二叉树（K12 课程包：本学段第一个知识点）。
- 多课程包（比赛版）：课程包取会话的（包一层 orchestrator.respond，把 pack 记进 contextvar CUR_PACK），
  猜知识点 / 演示参数 / 讲解文案都按这个包；数据结构包用原来的数据结构口径文案，其它包用"知识点标题 + 要点"的通用文案。
- 上课会话（系统提示里有"【上课】"）按"当前步骤：X（kind）"走：explain → 数据结构口径的讲解；
  animation / game / codelab → 一句话 + 调对应生成器（配了 demos 的演示步骤由编排器直出，假模型只说两三句）；
  小结（学生消息以"【小结】"开头）→ 小结文字（含编程成绩那一句）；
  演示点评（intent=demo_review，学生消息以"【演示点评】"开头）→ 固定一段点评 + 引到下一步（"引到下一步「X」"里取 X）。
- 带着工作区发消息（系统提示里有"学生正在看的工作区内容"）且话里有"这题 / 第 n 题 / 答案 / 报错 / 我的代码 / 这一步 / 确认"
  → 引用"学生此刻的状态"先引导，同一题第二次问或说"确认"就从内容说明里取答案（workspace_reply）。
- 检索：用 data/index/<pack>/ 里的真实分块做词面匹配（不调 embedding），教材块优先，出处是真的教材小节 + 页码。
- 生成器：不调模型；算法演示 / 题库 / labs 本来就不调模型；兜底动画、补题、出编程题、讲义返回内置内容，
  sleep 模拟真实耗时（--fast 缩短）。/api/code/run|submit 走真编译器（config/settings.local.toml 的 gcc_dir）/ Python 解释器（[coderun] python_exe，空 = 本解释器）。
- 语音：/api/speech/asr 不加载 funasr，固定回一句假文本；/api/speech/status 报 tts_engine = browser，前端朗读直接用浏览器 speechSynthesis。
- 实时通话（/api/realtime/ws）：后端中转照真的走，上游换成 MockRealtime（不连 OpenAI）：接通先打招呼；按音量粗判一句话，
  回固定转写（MOCK_CALL_TEXTS 轮流）→ 调 search_course 检索（fake_retrieve，出处真实）→ 字幕 + 合成提示音（不是人声）。

- 登录照真实后端（强制登录、开放注册）：启动时按可见学段（catalog.yaml 里 hidden 的学段如大学跳过）各建（或复用）
  一个演示账号 demo-<stage_id> / demo123456（auth.service.ensure_demo_user，课程包能加载的学段顺带种一份演示学习记录），
  把账号密码打印出来；
  前端"演示账号一键进入"走 POST /api/auth/demo {stage_id}。课堂 / 作业 / 邀请码已移除（2026-11-06）。

    python tools/mock_server.py [--port 8000] [--fast] [--db data/xxx.db]
"""
from __future__ import annotations

import argparse
import asyncio
import contextvars
import html as _html
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

parser = argparse.ArgumentParser()
parser.add_argument("--port", type=int, default=8000)
parser.add_argument("--fast", action="store_true", help="生成器等待缩短到 1/10")
parser.add_argument("--db", default=str(ROOT / "data" / "wickmind-mock-ds.db"), help="SQLite 文件（默认 data/wickmind-mock-ds.db）")
ARGS = parser.parse_args()
SLOW = 0.1 if ARGS.fast else 1.0

os.environ["DATABASE_URL"] = f"sqlite:///{Path(ARGS.db).resolve().as_posix()}"
os.environ.setdefault("OPENAI_API_KEY", "mock")

from app.agent import llm  # noqa: E402
from app.agent import orchestrator  # noqa: E402
from app.agent.generators import animation, codelab, material, quiz, stage_demo, storybook  # noqa: E402
from app.packs.loader import Pack, default_pack_id, get_pack  # noqa: E402
from app.rag import retriever  # noqa: E402
from app.rag.index import Hit  # noqa: E402

# 这一轮对话所属的课程包（_respond 包装里设置）；没有就用默认课程包
CUR_PACK: contextvars.ContextVar[Pack | None] = contextvars.ContextVar("mock_pack", default=None)
CUR_PROFILE: contextvars.ContextVar[str | None] = contextvars.ContextVar("mock_profile", default=None)


def _pack() -> Pack:
    return CUR_PACK.get() or get_pack(default_pack_id())


def _is_ds() -> bool:
    """数据结构口径的文案只给带 book 节、有 traversal-recursive 的包（data-structures / mini-ds）。"""
    pk = _pack()
    return pk.strict and pk.topic("traversal-recursive") is not None


DEFAULT_TOPIC = "traversal-recursive"
BOOK_TREE = "ABD##E##C#F##"  # 教材算法 5.3 的输入（先序 ABDECF、中序 DBEACF、后序 DEBFCA）


# ---------------------------------------------------------------- 知识点猜测
def _grams(s: str) -> set[str]:
    s = re.sub(r"[\s，、。：；（）()·\-]", "", s)
    return {s[i : i + 2] for i in range(len(s) - 1)}


# K12 猜知识点时先去掉的虚词（否则"是怎么""什么是"会让"机器是怎么学习的"这类标题误中）
_STOP = re.compile(r"什么|怎么|怎样|为什么|是不是|可以|能不能|一下|给我|告诉我|讲讲|讲个|讲一讲|说说|小灯|请问|请|我们|你们|我|你|吗|呢|吧|啊|的|了|是|和|与|做")


def guess_topic(text: str) -> str:
    """按节标题的二字词重合度猜学生在问哪一节；"先序 / 中序 / 后序"且没提非递归 / 层次 / 栈 → 5.5。只在本学段可见的节里猜。"""
    pk, prof = _pack(), CUR_PROFILE.get()
    if re.search(r"[先中后]序", text) and not re.search(r"非递归|层次|栈|线索|还原|确定", text):
        if pk.has_topic(prof, DEFAULT_TOPIC):
            return DEFAULT_TOPIC
    g = _grams(_STOP.sub(" ", text)) if not _is_ds() else _grams(text)
    pairs = pk.topics_for(prof)
    best, score = (DEFAULT_TOPIC if pk.has_topic(prof, DEFAULT_TOPIC) else (pairs[0][1].id if pairs else "")), 0
    for _ch, t in pairs:
        n = len(g & _grams(t.title))
        if n > score:
            best, score = t.id, n
    if score < 2 and not _is_ds():
        # 非数据结构包（K12）：标题对不上时，按真实索引分块的词面匹配取最像的那块所属知识点（本学段可见的）
        tid = _lex_topic(pk, prof, text)
        if tid:
            return tid
    return best


def _lex_topic(pk: Pack, prof: str | None, text: str) -> str:
    """词面匹配真实索引分块（同 fake_retrieve 的打分），返回命中最多的块所属、本学段可见的知识点；没有返回空串。"""
    idx = retriever.get_index(pk.id)
    if idx is None:
        return ""
    g = _grams(_STOP.sub(" ", text))
    if not g:
        return ""
    best, score = "", 1
    for c in idx.chunks:
        tid = getattr(c, "topic_id", None)
        if not tid or (c.profile and prof and c.profile != prof) or not pk.has_topic(prof, tid):
            continue
        n = sum(1 for x in g if x in c.title + c.heading + c.text[:300]) + (2 if tid and g & _grams(_title(tid)) else 0)
        if n > score:
            best, score = tid, n
    return best


# 话里的关键词 → 该节 demos 里优先挑哪个追踪器
_KEY_ALGO = [
    (r"层次", "level_order"), (r"非递归|栈", "inorder_stack"), (r"深度|结点个数|叶子|复制", "tree_metrics"),
    (r"建立|创建", "build_preorder"), (r"顺序存储", "seq_storage"), (r"线索", "inorder_thread"),
    (r"还原|确定", "rebuild_pre_in"), (r"哈夫曼编码|前缀", "huffman_code"), (r"哈夫曼", "huffman_build"),
]


def demo_args(topic_id: str, text: str = "") -> dict:
    """create_algo_demo 的参数：该节配了 demos 就从中挑（话里点名的追踪器优先，否则 demos[0]），
    没配就遍历教材树；遍历演示按话里的"先序 / 中序 / 后序"换次序。"""
    t = _pack().topic(topic_id)
    algo_demos = [x for x in (t.demos if t is not None else []) if x.algo]
    if algo_demos:
        want = [algo for pat, algo in _KEY_ALGO if re.search(pat, text)]
        d = next((x for algo in want for x in algo_demos if x.algo == algo), algo_demos[0])
        args = {"topic_id": topic_id, "algo": d.algo, "params": dict(d.params), **({"title": d.title} if d.title else {})}
    else:
        args = {"topic_id": topic_id, "algo": "traverse", "params": {"order": "in", "tree": BOOK_TREE}}
    if args["algo"] == "traverse":
        order = "pre" if "先序" in text else ("post" if "后序" in text else ("in" if "中序" in text else None))
        if order:
            args["params"]["order"] = order
    return args


def _title(topic_id: str) -> str:
    t = _pack().topic(topic_id)
    return t.title if t else "这一节"


def _generic_answer(text: str, topic_id: str = "") -> str:
    """非数据结构课程包的通用讲解：知识点标题 + 要点（都来自课程包）。上课会话里（topic_id 非空）就讲本节。"""
    pk = _pack()
    t = pk.topic(topic_id or guess_topic(text))
    if t is None:
        return "这是小灯的 mock 回答。"
    body = _notes_excerpt(pk, t.id) or t.summary
    return (f"我们来说说「{t.title}」。\n\n{body}\n\n"
            "想更直观一点的话，可以让我**讲个故事**、**做个动画**，或者**考考你**。")


def _notes_excerpt(pk: Pack, topic_id: str) -> str:
    """离线时问答的正文：取本学段讲义（docs/<topic>.md 的本学段小节）开头几段，长度按学段 max_answer_chars。
    跳过标题行与表格；拿不到返回空串（退回知识点 summary）。"""
    prof = CUR_PROFILE.get()
    try:
        md = pk.notes_markdown(topic_id, prof) or ""
        # 假模型逐字流式（每字 10 ms），离线演示别让一段话念太久：最多 360 字
        limit = min(360, int(pk.profile(prof).max_answer_chars or 400) if prof else 400)
    except Exception:  # noqa: BLE001 —— 讲义读不了就退回 summary
        return ""
    paras, cur = [], []
    for line in md.splitlines():
        if line.startswith("#") or line.lstrip().startswith("|"):
            if cur:
                paras.append("\n".join(cur)); cur = []
            continue
        if not line.strip():
            if cur:
                paras.append("\n".join(cur)); cur = []
            continue
        cur.append(line)
    if cur:
        paras.append("\n".join(cur))
    out, n = [], 0
    for para in paras:
        if out and n + len(para) > limit:
            break
        out.append(para)
        n += len(para)
    return "\n\n".join(out).strip()


def _generic_kickoff() -> str:
    pk = _pack()
    return f"你好，我是小灯！这里是《{pk.name}》。想听故事、看动画、做练习，都可以直接跟我说。"


def _short(title: str) -> str:
    """产物标题用的短名：取冒号 / 括号前的部分，最多 10 字。"""
    return re.split(r"[：（(]", title)[0][:10]


# ---------------------------------------------------------------- 对话
KICKOFF = (
    "你好，我是小灯，《数据结构》的课程助教。\n\n"
    "建议从 **5.5 遍历二叉树** 开始：先序、中序、后序三种遍历是后面线索二叉树、哈夫曼树、表达式树的共同框架。"
    "从这一节开始，还是你有自己想问的问题？也可以直接贴代码。"
)
ANSWER = (
    "**中序遍历**（LDR）的定义是递归的：若二叉树为空，则空操作；否则\n\n"
    "1. 中序遍历左子树；\n2. 访问根结点；\n3. 中序遍历右子树。\n\n"
    "教材算法 5.1 的写法（二叉链表存储）：\n\n"
    "```c\n"
    "void InOrderTraverse(BiTree T)\n"
    "{\n"
    "    if (T) {\n"
    "        InOrderTraverse(T->lchild);   /* 中序遍历左子树 */\n"
    "        printf(\"%c\", T->data);       /* 访问根结点 */\n"
    "        InOrderTraverse(T->rchild);   /* 中序遍历右子树 */\n"
    "    }\n"
    "}\n"
    "```\n\n"
    f"以扩展先序串 `{BOOK_TREE}` 建立的二叉树为例，中序序列是 **DBEACF**。"
    "每个结点恰好访问一次，时间复杂度 $O(n)$；递归工作栈的深度等于树的深度，最坏情况（单支树）空间复杂度 $O(n)$。\n\n"
    "可以动手画一下：每次\"访问根\"之前，栈里压着哪些结点？"
)


def _replies(text: str, tools: set[str] | None = None):
    """自由提问的关键词 → (工具, 开场白, 参数)；不触发工具返回 None。
    tools = 这一轮给了哪些工具：有 create_material 时说"出 10 道习题带答案"走习题集；没有就走练习。"""
    tid = guess_topic(text)
    title = _title(tid)
    has_material = tools is not None and "create_material" in tools
    if has_material and re.search(r"讲义|(?<!练)习题|PPT|ppt|课件|试卷|作业题|带答案", text):
        return _material_reply(text, tid, title)
    if re.search(r"故事|绘本", text):
        if not _is_ds():
            # 离线：猜到的知识点没有预生成绘本时，换成本学段有绘本的第一个知识点（大纲顺序），免得出占位绘本
            have = _story_topics()
            if have and tid not in have:
                tid = have[0]
                title = _title(tid)
        return "create_storybook", f"好，我给你讲一个关于「{title}」的小故事，在工作区里一页一页翻：", {
            "topic": title, "topic_id": tid, "request": text, "title": f"{_short(title)}的故事"}
    if re.search(r"演示|动画", text):
        tp = _pack().topic(tid)
        if not _is_ds() and tools is not None and "create_animation" in tools and not any(d.algo for d in (tp.demos if tp else [])):
            return "create_animation", f"好，我做一个「{title}」的小动画，打开就会自动一拍一拍讲：", {
                "topic_id": tid, "title": f"{_short(title)}动画", "concept_overview": title, "key_points": [title], "design_idea": "逐步出现"}
        if tools is not None and "create_stage_demo" in tools and _is_ds():
            return "create_stage_demo", f"好，我来演示。工作区里会自动一步步讲，可以暂停、上一步，也可以点「投影」放大。", {"request": text, "context": title}
        return "create_algo_demo", f"好，我来演示「{title}」，工作区里会自动一步步讲，可以暂停、上一步，也可以换一个输入。", demo_args(tid, text)
    if re.search(r"出.{0,15}题|做.{0,6}题|练习|练一练|考", text) and not re.search(r"编程|代码", text):
        return "create_quiz", f"来做几道「{title}」的题：", {"topic_id": tid, "title": f"{_short(title)}练习", "count": 5}
    if re.search(r"编程|代码", text):
        return "create_codelab", f"来动手写一写「{title}」：", {"topic_id": tid, "title": f"{_short(title)}编程"}
    if re.search(r"讲义|(?<!练)习题|PPT|ppt|课件|试卷|作业题", text):
        return _material_reply(text, tid, title)
    return None


def _story_topics() -> list[str]:
    """本学段有预生成绘本的知识点（stories/<topic>.<profile>.*），按大纲顺序。"""
    pk, prof = _pack(), CUR_PROFILE.get()
    root = pk.dir / "stories"
    if not prof or not root.is_dir():
        return []
    have = {d.name.split(".", 1)[0] for d in root.iterdir() if d.is_dir() and f".{prof}." in d.name}
    return [t.id for _ch, t in pk.topics_for(prof) if t.id in have]


def _material_reply(text: str, tid: str, title: str):
    """讲义 / 习题 / 课件 → create_material 的参数：PPT / 课件 → slides，习题 / 试卷 / 作业题 / 带答案 → exercises，其余 handout。"""
    if re.search(r"PPT|ppt|课件", text):
        kind = "slides"
    elif re.search(r"习题|试卷|作业题|带答案|出.{0,15}题", text):
        kind = "exercises"
    else:
        kind = "handout"
    name = {"slides": "课件提纲", "exercises": "习题集（题目与答案分两部分）", "handout": "讲义"}[kind]
    args = {"topic_id": tid, "kind": kind}
    m = re.search(r"(\d+)\s*道", text)
    if m and kind == "exercises":
        args["count"] = int(m.group(1))
    return "create_material", f"我把「{title}」整理成{name}：", args


# 这一轮没有 create_material 工具时，对"讲义 / 习题 / 课件"的回答（真实模型下是因为没有工具自然不会调）
STUDENT_NO_MATERIAL = (
    "这一步暂时生成不了可下载的讲义、习题集和课件。\n\n"
    "想巩固这一节的话，我可以直接**出几道练习题**在工作区里做（做完自动判分、记进学习记录），"
    "或者把要点在这里给你梳理一遍。要哪一种？"
)


# ---------------------------------------------------------------- 上课
LESSON_TOOL = {"animation": "create_algo_demo", "codelab": "create_codelab", "game": "create_quiz", "storybook": "create_storybook"}
_CUR = re.compile(r"当前步骤：(.+?)（(\w+)）")
_AFTER = re.compile(r"当前步骤之后：(.+)")
_TOPIC_ID = re.compile(r"知识点 id：([\w\-]+)")
_TOPIC_TITLE = re.compile(r"- 本节：第 \d+ 章「.*?」· [\d.]+ (.+)")
_SUMMARY = re.compile(r"- 内容要点：(.+)")
_NEXT = re.compile(r"引出下一步「(.+?)」")
_REVIEW_NEXT = re.compile(r"引到下一步「(.+?)」")


def _lesson_title(instructions: str) -> str:
    m = _TOPIC_TITLE.search(instructions)
    return m.group(1).replace("（选学）", "").strip() if m else "这一节"


def _lesson_named(last: str, tools: set[str], topic_id: str, title: str):
    """上课会话里学生明确点名"演示 / 动画""练习 / 考考我""编程题"：返回 (文字, (工具, 参数))；没点名或这一轮没这个工具返回 None。"""
    if re.search(r"演示|动画", last):
        spec = orchestrator.default_demo(_pack(), topic_id, CUR_PROFILE.get())  # 本学段的第一个演示（预制动画 / 追踪器）
        if spec and spec.get("algo") and "create_algo_demo" in tools:
            return "好，我来演示，稍等一下。", ("create_algo_demo", {"topic_id": topic_id, **spec})
        if _is_ds() and "create_stage_demo" in tools:
            return "好，我来演示，稍等一下。", ("create_stage_demo", {"request": last, "context": title})
        if "create_animation" in tools:
            return "好，我做一个小动画，稍等一下。", ("create_animation", {
                "topic_id": topic_id, "title": f"{_short(title)}动画", "concept_overview": title, "key_points": [title], "design_idea": "逐步出现"})
    if re.search(r"编程|代码", last) and "create_codelab" in tools:
        return "好，来一道编程题，稍等一下。", ("create_codelab", {"topic_id": topic_id, "title": f"{_short(title)}编程"})
    if re.search(r"出.{0,15}题|练习|考考", last) and "create_quiz" in tools:
        return "好，出几道题考考你，稍等一下。", ("create_quiz", {"topic_id": topic_id, "title": f"{_short(title)}练习", "count": 5})
    return None


def lesson_reply(instructions: str, last: str, tools: set[str]):
    """上课会话的假回复：返回 (文字, 工具调用或 None)；不是上课会话返回 None。"""
    if "【上课】" not in instructions:
        return None
    m = _CUR.search(instructions)
    label, kind = (m.group(1), m.group(2)) if m else ("", "done")
    topic_id = (_TOPIC_ID.search(instructions) or [None, ""])[1]
    title = _lesson_title(instructions)
    after = (_AFTER.search(instructions) or [None, ""])[1].strip()
    if last.startswith("【小结】"):
        nxt = re.search(r"可以开始下一节「(.+?)」", last)
        code = re.search(r"本节编程题：通过 (\d+) / (\d+)", last)
        ending = f"这一节已经掌握，可以开始下一节「{nxt.group(1)}」了。" if nxt else (
            "建议再练一次：掌握度到 60% 算掌握这一节，先回看讲解里的递归出口。" if "再练一次" in last else "这一节已经掌握。")
        code_line = ""
        if code:
            p, t = int(code.group(1)), int(code.group(2))
            code_line = ("编程题测试用例全部通过，说明递归框架已经写对了。\n\n" if p == t
                         else f"编程题通过了 {p} / {t} 个用例，没过的多半是边界情况（空树、单支树），回头对照一下递归出口。\n\n")
        if not _is_ds():
            summ = (_SUMMARY.search(instructions) or [None, ""])[1].strip()
            return (f"这节课你把「{title}」的步骤完整走了一遍，练习也做完了。\n\n"
                    + (f"本节要点：{summ}\n\n" if summ else "") + ending.replace("先回看讲解里的递归出口", "先回看讲义要点"), None)
        return (
            f"这节课你把「{title}」的步骤完整走了一遍，遍历序列那几道题做得很稳。\n\n"
            "本节要点：\n"
            "1. 先序、中序、后序的区别只在于**访问根结点的时机**，递归框架完全相同。\n"
            "2. 每个结点恰好访问一次，时间复杂度 $O(n)$；递归栈深度等于树的深度，最坏 $O(n)$。\n"
            "3. 由先序（或后序）序列定根、中序序列分左右子树，可以唯一确定一棵二叉树。\n\n"
            + code_line + ending,
            None,
        )
    if last.startswith("【演示点评】"):
        nxt = _REVIEW_NEXT.search(last)
        lead = f"接下来我们{nxt.group(1)}，准备好了跟我说一声“继续”。" if nxt else "还有哪里不清楚，随时问我。"
        if not _is_ds():
            return (f"看完了！刚才的动画里，「{title}」最关键的就是每一步发生了什么变化。"
                    "记住它每一步在做什么，比记住结果更重要。" + lead), None
        return (f"看完了。「{title}」这段演示里，关键不是最后的结果，而是**每一步为什么这样变**；"
                "没看清的那一步可以点“上一步”退回去再看一遍。" + lead), None
    if last.startswith("【系统消息，学生看不到】"):
        if "没做出来" in last:
            return "工作区的演示这次没打开，我用文字手工模拟一遍：从根 A 出发，先一路向左走到 D，访问 D，再回到 B……", None
        lead = f"今天这节学「{title}」，按步骤条一步步走。\n\n" if "开场" in last else ""
        tail = "播完我们再聊两句。"
        if not _is_ds():
            return lead + "工作区里的动画已经开始播放了，画面上方是每一步的字幕，注意看每一步发生了什么变化。" + tail, None
        return (
            lead + "工作区里的算法演示已经开始播放了，画面上方是每一步的字幕，想停下来细看可以暂停、用“上一步”回看。"
            f"重点盯住「{title}」里每一步**为什么这样变**。" + tail,
            None,
        )
    # 学生点名要讲义 / 习题 / 课件或绘本（编排器已把对应工具放进这一轮）：不管当前在哪一步都先照办
    if "create_material" in tools and re.search(r"讲义|(?<!练)习题|PPT|ppt|课件|试卷|作业题|带答案", last):
        tool, text, args = _material_reply(last, topic_id or guess_topic(last), title)
        return text, (tool, args)
    if "create_storybook" in tools and re.search(r"故事|绘本", last):
        return f"好，我给你讲一个关于「{title}」的小故事，稍等一下。", (
            "create_storybook", {"topic": title, "topic_id": topic_id, "request": last, "title": f"{_short(title)}的故事"})
    named = _lesson_named(last, tools, topic_id, title)
    if named is not None:
        return named
    # 学生在提问：先回答，这一轮不调工具（templates/lesson.md 的规则）
    if not last.startswith("【") and len(last.strip()) <= 60 and re.search(r"[？?]$|什么|为什么|怎么|吗[？?]?$|区别|不同", last.strip()):  # 开场提示词很长，不算提问
        return (ANSWER if _is_ds() else _generic_answer(last, topic_id)) + (f"\n\n准备好了我们就{label}。" if label and kind not in ("summary", "done") else ""), None
    if kind == "explain" and not _is_ds():
        summ = (_SUMMARY.search(instructions) or [None, ""])[1].strip()
        return (
            f"这一节我们学「{title}」。\n\n" + (f"**本节要点**：{summ}\n\n" if summ else "")
            + (f"接下来我们{after}，准备好了就跟我说“继续”。" if after else "有哪里没听懂吗？"),
            None,
        )
    if kind == "explain":
        summ = (_SUMMARY.search(instructions) or [None, ""])[1].strip()
        return (
            f"这一节我们学「{title}」。\n\n"
            "先看一个例子：电脑里的文件夹目录就是一棵树，打开一个文件夹、再逐个打开它的子文件夹，就是在按某种次序**遍历**这棵树。\n\n"
            + (f"**本节要点**：{summ}\n\n" if summ else "")
            + f"以扩展先序串 `{BOOK_TREE}` 建立的二叉树为例：根是 A，左子树以 B 为根，右子树以 C 为根。"
            "先序序列 ABDECF、中序序列 DBEACF、后序序列 DEBFCA——三者的差别只在于什么时候访问根。\n\n"
            "思考题：只给先序和后序序列，能唯一确定这棵树吗？\n\n"
            + (f"接下来我们{after}，准备好了就跟我说“继续”。" if after else "有哪里没听懂吗？"),
            None,
        )
    tool = LESSON_TOOL.get(kind)
    if re.search(r"故事|绘本", last) and "create_storybook" in tools:  # 学生点名要绘本（编排器已把它放进工具集）
        tool, kind, label = "create_storybook", "storybook", "讲个故事"
    if kind == "animation" and tool not in tools and "create_stage_demo" in tools and _is_ds():
        tool = "create_stage_demo"
    if kind == "animation" and tool not in tools and "create_animation" in tools:
        tool = "create_animation"
    if tool and tool in tools:
        if tool == "create_algo_demo":
            args = demo_args(topic_id)
        elif tool == "create_animation":
            args = {"topic_id": topic_id, "title": f"{_short(title)}演示", "concept_overview": title,
                    "key_points": ["访问根的时机"] if _is_ds() else [title], "design_idea": "结点逐个高亮" if _is_ds() else "逐步出现"}
        elif tool == "create_quiz":
            args = {"topic_id": topic_id, "title": f"{_short(title)}练习", "count": 5}
        elif tool == "create_storybook":
            args = {"topic": title, "topic_id": topic_id, "title": f"{_short(title)}的故事"}
        elif tool == "create_stage_demo":
            args = {"request": f"演示{title}", "context": title}
        else:
            args = {"topic_id": topic_id, "title": f"{_short(title)}编程"}
        return f"好，我们来{label}，稍等一下。", (tool, args)
    if kind == "summary":
        return "前面的步骤都做完了，系统马上给这节课做小结；你有什么想问的也可以直接问。", None
    return None


# ---------------------------------------------------------------- 工作区（学生问工作区里的内容）
WS_KEYS = ("这题", "这道题", "答案", "报错", "我的代码", "这一步", "选什么", "确认")
_WS_STATE = re.compile(r"^学生此刻的状态：(.*)$", re.M)
_WS_DETAIL = re.compile(r"^- (.+?)：(.*)$", re.M)
_WS_NO = re.compile(r"第 ?(\d+) ?题")


def _ws_block(instructions: str) -> str:
    """系统提示里"学生正在看的工作区内容"一节：从"模态："开始到"用法："之前。"""
    start = instructions.find("模态：", instructions.find("学生正在看的工作区内容"))
    end = instructions.find("\n用法：", start)
    return instructions[start:end if end > 0 else None] if start >= 0 else ""


def _quiz_answer(brief: str, k: str) -> str:
    """从练习说明里取第 k 题的正确答案 + 解析。"""
    m = re.search(rf"^第 {k} 题（.*?$(.*?)(?=^第 \d+ 题（|\Z)", brief, re.M | re.S)
    if not m:
        return ""
    got = [ln.strip() for ln in m.group(1).splitlines() if ln.strip().startswith(("正确", "解析", "答案"))]
    return "\n".join(f"- {ln}" for ln in got)


def workspace_reply(instructions: str, last: str, history: list) -> str | None:
    """系统提示里有工作区一节、学生话里指着工作区内容时的假回复：引用状态摘要；同一题第二次问 / 说"确认"就从说明里取答案。"""
    if "学生正在看的工作区内容" not in instructions or not (any(k in last for k in WS_KEYS) or _WS_NO.search(last)):
        return None
    block = _ws_block(instructions)
    state = (_WS_STATE.search(block) or [None, ""])[1].strip()
    detail: dict[str, str] = {}
    key = None
    tail = block.split("\n学生此刻的状态", 1)[1] if "\n学生此刻的状态" in block else ""
    for ln in tail.splitlines()[1:]:  # 状态行之后：- 标签：值（值可能换行续写）
        m = _WS_DETAIL.match(ln)
        if m:
            key = m.group(1)
            detail[key] = m.group(2).strip()
        elif key:
            detail[key] = (detail[key] + "\n" + ln).strip()
    brief = block.split("内容说明：", 1)[-1].split("\n学生此刻的状态", 1)[0].strip()
    modality = (re.match(r"模态：(\S+)", block) or [None, ""])[1]
    earlier = " ".join(m.get("content", "") for m in history[:-1] if isinstance(m, dict))
    where = (f"你现在在{state}。" if modality == "练习" else f"我看到你这边：{state}。") if state else ""
    if modality == "练习":
        k = (_WS_NO.search(last) or _WS_NO.search(state) or [None, ""])[1]
        asked_before = bool(k) and f"第 {k} 题" in earlier and "「确认」" in earlier
        if "确认" in last or asked_before:
            ans = _quiz_answer(brief, k) if k else ""
            return f"好，直接告诉你第 {k} 题：\n\n{ans or '（说明里没找到这题的答案）'}\n\n下次遇到类似的题，先在纸上把树画出来再写序列。"
        q = detail.get("本题", "")
        return (
            f"{where}{('题目是：' + q + '。') if q else ''}\n\n"
            + ("先想想这题考的是哪种遍历、访问根的时机在哪里？在纸上把树画出来，按次序一个个写下结点。\n\n" if _is_ds()
               else "先回想一下讲义要点里对应的那一句，再对照每个选项。\n\n") +
            "要是真想直接看答案，回我一句「确认」就告诉你。"
        )
    if modality == "编程":
        err = detail.get("最近一次报错", "") or detail.get("编译输出", "")
        if "报错" in last and err:
            err = err.strip().splitlines()[-1]
            return f"{where}\n\n这次的报错是：`{err}`。\n\n先看报错指的那一行：多半是指针没判空或者递归出口写漏了。"
        hints_given = earlier.count("【提示】")
        if "确认" in last or hints_given >= 2:
            # 编排器只在学生用完提示 / 明确要答案时把 data.private.solution 附在工作区一节最后
            m = re.search(r"参考答案（[^）]*）：\n(.*)", instructions, re.S)
            sol = m.group(1).split("\n用法：", 1)[0].strip() if m else ""
            return (f"好，这是参考代码：\n\n```c\n{sol}\n```\n\n对照一下你的代码，看看差在哪一步。" if sol
                    else "参考代码在工作区里用完提示后可以直接查看，对照一下你的递归出口和访问根的位置。")
        return f"{where}\n\n【提示】先确认递归出口：`T == NULL` 时应该返回什么？再看访问根的那一行放在两次递归调用的哪里。\n\n再试两次还不行，跟我说「确认」我就给你参考代码。"
    if modality in ("算法演示", "动画", "演示"):
        return f"{where}\n\n这一步就是演示画面上高亮的那一处，对照左边代码里高亮的那一行，说明条上那句话说的就是现在发生了什么。"
    return f"{where}我看到你工作区里正打开着这份内容，你想问哪一部分？"


async def fake_stream(**kw):
    if kw.get("previous_response_id"):
        text = "工作区里已经做好了，你先看看。**看完告诉我**哪里还不太懂。"
        out = kw["input"][0].get("output", "") if kw["input"] else ""
        nxt = _NEXT.search(out)
        if "演示播完后小灯会自动" in out:  # 上课会话里的演示：播完会自动点评（intent=demo_review），这里不引下一步
            text = "演示已经开始播放了，画面上方是每一步的字幕。播完我们再聊两句。"
        elif "演示打开就自动从头播放" in out and "【上课】" in (kw.get("instructions") or ""):
            # 上课会话里非演示步出的演示（如兜底动画）：播完同样会自动点评，别再让学生"看完告诉我"，免得问两遍
            text = "演示已经开始播放了，画面上方是每一步的字幕，播完我再接着说。"
        elif nxt:
            text = f"工作区里已经做好了，你先看看。看完跟我说一声“继续”，我们就开始「{nxt.group(1)}」。"
        elif "小结" in out:
            text = "做完之后结果会自动记下来，小灯会给这节课做个小结。"
        elif "生成失败" in out:
            text = "这次没做出来，我先用文字把要点讲一遍。"
        for ch in text:
            yield {"type": "delta", "text": ch}
            await asyncio.sleep(0.01)
        yield {"type": "done", "text": text, "usage": {"input": 1, "output": 1}, "response_id": "r2"}
        return
    last = kw["input"][-1]["content"] if kw["input"] else ""
    tools = {t["name"] for t in (kw.get("tools") or [])}
    # 小结请求里会带错题"正确答案"等字样，也可能带着工作区：小结优先，不当成"问工作区里的题"
    ws = None if last.startswith(("【小结】", "【演示点评】")) else workspace_reply(kw.get("instructions") or "", last, kw.get("input") or [])
    lesson = None if ws is not None else lesson_reply(kw.get("instructions") or "", last, tools)
    if ws is not None:
        text, call = ws, None
    elif lesson is not None:
        text, call = lesson
    else:
        if _is_ds():
            text, call = KICKOFF if not tools else ANSWER, None
        else:
            lesson_tid = (_TOPIC_ID.search(kw.get("instructions") or "") or [None, ""])[1] if "【上课】" in (kw.get("instructions") or "") else ""
            text, call = (_generic_kickoff() if not tools else _generic_answer(last, lesson_tid)), None
        hit = _replies(last, tools) if tools else None
        if hit and hit[0] in tools:
            text, call = hit[1], (hit[0], hit[2])
        elif hit and hit[0] == "create_material":
            text = STUDENT_NO_MATERIAL
    for ch in text:
        yield {"type": "delta", "text": ch}
        await asyncio.sleep(0.01)
    if call:
        yield {"type": "tool_call", "call_id": "c1", "name": call[0], "arguments": json.dumps(call[1], ensure_ascii=False)}
    yield {"type": "done", "text": text, "usage": {"input": 1, "output": 1}, "response_id": "r1"}


orchestrator.llm.stream_text = fake_stream


# ---------------------------------------------------------------- 检索：词面匹配（真实索引，不调 embedding）
async def fake_retrieve(pack_id, query, *, profile_id=None, top_k=None, min_score=None, topic_id=None, textbook_id=None):
    idx = retriever.get_index(pack_id)
    if idx is None:
        return []
    grams = _grams(query)
    # 限定知识点且不设下限（上课开场 / 小结取本节资料）时，本节的块全部算命中
    need = 0 if topic_id and min_score == 0.0 else 2
    scored = []
    for c in idx.chunks:
        if c.profile and profile_id and c.profile != profile_id:
            continue
        if topic_id and c.topic_id != topic_id:
            continue
        if textbook_id and getattr(c, "textbook_id", None) not in (None, textbook_id):
            continue
        hay = c.title + c.heading + c.text[:300]
        n = sum(1 for g in grams if g in hay)
        if n >= need:
            kind = getattr(c, "kind", "") or ""
            scored.append((n + (1 if kind == "textbook" else 0), c))
    scored.sort(key=lambda x: -x[0])
    out, seen = [], set()
    for n, c in scored:
        key = (c.source, c.heading, c.page)
        if key in seen:
            continue
        seen.add(key)
        out.append(Hit(chunk=c, score=min(0.9, 0.4 + n * 0.05)))
        if len(out) >= (top_k or 4):
            break
    return out


orchestrator.retriever.retrieve = fake_retrieve
retriever.retrieve = fake_retrieve

# 记下这一轮对话的课程包与学段（多课程包：假模型按会话的包出内容）；路由里按 orchestrator.respond 调用
_real_respond = orchestrator.respond


async def _respond(db, session, pack, *a, **kw):
    CUR_PACK.set(pack)
    CUR_PROFILE.set(session.profile_id)
    async for ev in _real_respond(db, session, pack, *a, **kw):
        yield ev


orchestrator.respond = _respond

# ---------------------------------------------------------------- 生成器的假模型输出
# 兜底动画（create_animation，只有没有合适追踪器时才用）：二叉树中序遍历，结点逐个高亮。
# 按 templates/generators/animation.md 的规范写（#cap / #stage / #bar + WMPlayer.create，不自带开始 / 单步按钮），
# 播放器与方格纸颜色变量由 animation.finish_html 注入。
ANIMATION_HTML = """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><title>中序遍历</title>
<style>html,body{margin:0;height:100%}
body{display:flex;flex-direction:column;gap:6px;padding:8px 8px 0;box-sizing:border-box;font-family:system-ui,"Microsoft YaHei",sans-serif;background:var(--panel,#fff);color:var(--ink,#16213B)}
#cap{flex:none}#stage{flex:1;min-height:0;position:relative}#bar{flex:none}
#stage svg{display:block;width:100%;height:100%}
.edge{stroke:var(--line,#E3E7EE);stroke-width:2}
.node{stroke:var(--ink,#16213B);stroke-width:2}
.lbl{font:600 16px ui-monospace,Consolas,monospace;text-anchor:middle;dominant-baseline:central}
.slot{fill:var(--chip,#F4F6FA);stroke:var(--line,#E3E7EE)}
.slbl{font:600 15px ui-monospace,Consolas,monospace;text-anchor:middle;dominant-baseline:central;fill:var(--ink,#16213B)}
.hint{font:13px system-ui,"Microsoft YaHei",sans-serif;fill:var(--ink-2,#5B6478)}</style></head><body>
<div id="cap"></div>
<div id="stage"><svg id="tree" viewBox="0 0 420 300" preserveAspectRatio="xMidYMid meet"></svg></div>
<div id="bar"></div>
<script type="application/json" id="widget-config">{"type":"animation","concept":"inorder-traversal","title":"中序遍历","description":"一棵六个结点的二叉树，按左子树、根、右子树的次序逐个访问结点。","topicId":"traversal-recursive","steps":["这是一棵二叉树。中序遍历的规矩：先左子树，再根，最后右子树。","从 A 一路向左走到底，最先访问最左下的 D。","D 没有右孩子，退回到 B，访问 B。","接着走 B 的右子树，访问 E。","A 的左子树全部走完，这时访问根 A。","转到右子树，C 没有左孩子，直接访问 C。","最后访问 C 的右孩子 F。","中序序列是 D、B、E、A、C、F，每个结点恰好访问一次。"]}</script>
<script>
var CFG=JSON.parse(document.getElementById('widget-config').textContent);
var N={A:[210,40],B:[120,105],C:[300,105],D:[70,170],E:[170,170],F:[350,170]},EDGES=[['A','B'],['A','C'],['B','D'],['B','E'],['C','F']];
var ORDER=['D','B','E','A','C','F'],NS='http://www.w3.org/2000/svg',svg=document.getElementById('tree');
var beats=CFG.steps.map(function(say,i){return {say:say,k:Math.min(i,ORDER.length),fin:i===CFG.steps.length-1}});
var cs=getComputedStyle(document.documentElement);
function cv(n,d){return (cs.getPropertyValue(n)||'').trim()||d}
var INK=cv('--ink','#16213B'),AMB=cv('--amber','#D9962B'),PANEL=cv('--panel','#FFFFFF');
function mk(tag,attrs,parent){var e=document.createElementNS(NS,tag);for(var k in attrs)e.setAttribute(k,attrs[k]);(parent||svg).appendChild(e);return e}
EDGES.forEach(function(p){mk('line',{'class':'edge',x1:N[p[0]][0],y1:N[p[0]][1],x2:N[p[1]][0],y2:N[p[1]][1]})});
var nodes={};Object.keys(N).forEach(function(n){var g=mk('g',{});nodes[n]={c:mk('circle',{'class':'node',cx:N[n][0],cy:N[n][1],r:18},g),t:mk('text',{'class':'lbl',x:N[n][0],y:N[n][1]},g)};nodes[n].t.textContent=n});
mk('text',{'class':'hint',x:40,y:232}).textContent='访问序列';
var slots=ORDER.map(function(n,j){var x=70+j*52,g=mk('g',{});mk('rect',{'class':'slot',x:x-20,y:248,width:40,height:36,rx:8},g);var t=mk('text',{'class':'slbl',x:x,y:266},g);t.textContent=n;return {g:g,t:t}});
function col(s,i){if(s.fin||i<s.k-1)return INK;if(i===s.k-1)return AMB;return PANEL}
function draw(a,b,t){
  ORDER.forEach(function(n,i){var ca=col(a,i),cb=col(b,i),nd=nodes[n];
    nd.c.style.fill=WMPlayer.mix(ca,cb,t);
    var cur=!b.fin&&i===b.k-1&&a.k!==b.k;nd.c.setAttribute('r',18+(cur?5*Math.sin(Math.PI*t):0));
    var dark=(t<0.5?ca:cb)===INK;nd.t.style.fill=dark?PANEL:INK;});
  slots.forEach(function(s,j){var oa=a.k>j?1:0,ob=b.k>j?1:0,o=WMPlayer.lerp(oa,ob,t);
    s.g.style.opacity=o;s.g.setAttribute('transform','translate(0 '+((1-o)*-14)+')');});
}
var lastState='';
function reportState(i){var say=beats[i].say,n=beats.length;var summary='第 '+(i+1)+' / '+n+' 步：'+say;if(summary.length>60)summary=summary.slice(0,59)+'…';
  var msg={type:'WIDGET_STATE',widget:'animation',summary:summary,detail:{'当前说明':say,'进度':(i+1)+' / '+n}};var key=JSON.stringify(msg);if(key===lastState)return;lastState=key;try{parent.postMessage(msg,'*')}catch(e){}}
var player=WMPlayer.create({
  count:beats.length,
  caption:function(i){return beats[i].say},
  render:function(i,ctx){var b=beats[i];if(!ctx.animate){draw(b,b,1);return}var a=beats[ctx.from];
    return WMPlayer.tween(800,function(t){if(ctx.alive())draw(a,b,t)},WMPlayer.ease.inOut)},
  motionMs:function(){return 800},
  captionHost:document.getElementById('cap'),controlsHost:document.getElementById('bar'),
  doneEvent:'animation_finished',donePayload:{topicId:CFG.topicId},widget:'animation',
  onStep:reportState
});
</script>
<script>
window.addEventListener('message',function(event){var d=event.data||{};
  if(d.type==='SET_WIDGET_STATE'&&d.state){Object.keys(d.state).forEach(function(k){var el=document.getElementById(k+'-slider')||document.querySelector('[data-var="'+k+'"]');if(el){el.value=d.state[k];el.dispatchEvent(new Event('input',{bubbles:true}))}})}
  else if(d.type==='HIGHLIGHT_ELEMENT'&&d.target){var h=document.querySelector(d.target);if(h){h.style.outline='3px solid rgba(217,150,43,.9)';h.style.outlineOffset='4px';setTimeout(function(){h.style.outline=''},3000)}}
});
</script></body></html>"""

# 练习补题：题库不够时假模型补的 2 道（fill 用 derive 由服务端算答案）
QUIZ_FILL_JSON = json.dumps({
    "title": "补充练习", "intro": "两道补充题：手工模拟与复杂度。", "praise": "全部正确。",
    "items": [
        {"type": "fill", "difficulty": 2, "tags": ["simulate"], "question": f"以扩展先序串 {BOOK_TREE} 建立的二叉树，后序序列是？",
         "tree": BOOK_TREE, "derive": "post", "explanation": "后序：左子树、右子树、根，根 A 最后访问。"},
        {"type": "choice", "difficulty": 1, "tags": ["complexity"], "question": "含 n 个结点的二叉树，递归先序遍历的时间复杂度是？",
         "options": ["O(n)", "O(log n)", "O(n²)", "O(1)"], "answer": 0, "explanation": "每个结点恰好访问一次。"},
    ],
}, ensure_ascii=False)

# 编程题兜底：没有 labs 的节由"模型"出一道统计结点个数（参考答案真编译、真跑出 expected）
_LAB_HEAD = (
    "#include <iostream>\nusing namespace std;\n"
    "typedef struct BiTNode{ char data; struct BiTNode *lchild,*rchild; }BiTNode,*BiTree;\n"
    "void CreateBiTree(BiTree &T){ char ch; cin>>ch; if(ch=='#') T=NULL; else { T=new BiTNode; T->data=ch; "
    "CreateBiTree(T->lchild); CreateBiTree(T->rchild); } }\n"
)
CODELAB_JSON = json.dumps({
    "title": "统计二叉树的结点个数", "mode": "complete", "lang": "cpp",
    "goal": "输入一行扩展先序串（'#' 表示空树），按教材算法 5.3 建立二叉链表，补全 NodeCount，输出结点个数。",
    "starter": _LAB_HEAD + "int NodeCount(BiTree T){\n    // 在这里补全：空树返回 0，否则 = 左子树结点数 + 右子树结点数 + 1\n    return 0;\n}\n"
               "int main(){ BiTree T; CreateBiTree(T); cout<<NodeCount(T)<<endl; return 0; }\n",
    "solution": _LAB_HEAD + "int NodeCount(BiTree T){\n    if(T==NULL) return 0;\n    return NodeCount(T->lchild)+NodeCount(T->rchild)+1;\n}\n"
                "int main(){ BiTree T; CreateBiTree(T); cout<<NodeCount(T)<<endl; return 0; }\n",
    "tests": [
        {"name": "教材例子", "stdin": BOOK_TREE + "\n"},
        {"name": "空树", "stdin": "#\n"},
        {"name": "单支树", "stdin": "AB#C#D###\n", "hidden": True},
    ],
    "compare": "trim",
    "hints": ["递归出口：T 为空时返回 0", "return NodeCount(T->lchild) + NodeCount(T->rchild) + 1;"],
}, ensure_ascii=False)

MATERIAL_JSON = json.dumps({
    "title": "二叉树的遍历", "subtitle": "先序、中序、后序与层次遍历",
    "sections": [
        {"heading": "学习目标", "bullets": ["掌握三种递归遍历的定义", "能手工写出遍历序列", "理解遍历的时间与空间复杂度"],
         "notes": "先让学生按文件夹目录的打开顺序说一遍，引出\"遍历\""},
        {"heading": "递归遍历", "bullets": ["先序：根 左 右", "中序：左 根 右", "后序：左 右 根"], "notes": "教材算法 5.1"},
        {"heading": "例题", "bullets": [f"扩展先序串 {BOOK_TREE}", "先序 ABDECF，中序 DBEACF，后序 DEBFCA"], "notes": "让学生先写再对答案"},
        {"heading": "复杂度", "bullets": ["时间 O(n)：每个结点访问一次", "空间 O(n)：递归栈深度等于树的深度"], "notes": ""},
        {"heading": "习题", "bullets": ["由先序和中序序列还原二叉树", "写出层次序列", "统计叶子结点个数"], "notes": "答案见课后"},
    ],
}, ensure_ascii=False)


# 习题集：题库够数就不调模型；不够时假模型补这 3 道（generator 截到需要的道数）
MATERIAL_EXERCISES_JSON = json.dumps({
    "title": "", "subtitle": "课后作业",
    "items": [
        {"type": "复杂度分析", "difficulty": 1, "question": "n 个结点的二叉树做递归中序遍历，时间复杂度与最坏情况下的空间复杂度各是多少？",
         "answer": "时间 O(n)，空间 O(n)", "explanation": "每个结点访问一次；递归栈深度等于树的深度，单支树时为 n。", "ref": "5.5.1"},
        {"type": "手工模拟", "difficulty": 2, "question": f"以扩展先序序列 {BOOK_TREE} 建立二叉树，写出后序遍历序列。",
         "answer": "DEBFCA", "explanation": "左子树 B（D、E）→ 右子树 C（F）→ 根 A。", "ref": "5.5.1"},
        {"type": "算法设计", "difficulty": 3, "question": "写一个递归算法，统计二叉树中度为 1 的结点个数。",
         "answer": "int Count1(BiTree T)\n{\n    if (!T) return 0;\n    int k = (T->lchild == NULL) != (T->rchild == NULL);\n    return k + Count1(T->lchild) + Count1(T->rchild);\n}",
         "explanation": "后序框架：左右子树的结果加上根是否度为 1。", "scoring": "递归出口 2 分；判断度为 1 正确 3 分；左右子树递归求和 3 分；复杂度说明 2 分", "ref": "5.5.2"},
    ],
}, ensure_ascii=False)


# ---------------------------------------------------------------- 非数据结构课程包（K12）的假模型输出
# 上面的内置内容都是数据结构口径（二叉树）；K12 课程包没有题库 / labs，生成器全靠模型，
# mock 下按当前知识点从课程包里取标题、摘要、讲义小标题拼出来，免得 K12 页面里冒出二叉树题。
_SENT_RE = re.compile(r"(?<=[。！？；])")


def _cur_topic(args: dict):
    pk = _pack()
    tid = args.get("topic_id") or ""
    t = pk.topic(tid) if tid else None
    if t is None:
        pairs = pk.topics_for(CUR_PROFILE.get())
        t = pairs[0][1] if pairs else None
    return t


def _others(t, n: int) -> list:
    """同学段里别的知识点（按课程包顺序，从当前知识点之后取，取满 n 个）。"""
    pairs = [x for _c, x in _pack().topics_for(CUR_PROFILE.get()) if x.id != t.id and x.summary]
    k = next((i for i, x in enumerate(pairs) if x.id > t.id), 0)
    return (pairs[k:] + pairs[:k])[:n]


def _clip(s: str, n: int = 38) -> str:
    s = " ".join(s.split())
    return s if len(s) <= n else s[: n - 1] + "…"


def _k12_quiz(args: dict) -> str:
    t = _cur_topic(args)
    if t is None:
        return QUIZ_FILL_JSON
    others = _others(t, 3)
    summ = _clip(t.summary)
    opts = [_clip(o.summary) for o in others]
    pos = len(t.id) % (len(opts) + 1)
    opts.insert(pos, summ)
    sents = [x.strip() for x in _SENT_RE.split(t.summary) if x.strip()]
    items = [
        {"type": "choice", "difficulty": 1, "tags": ["concept"], "question": f"下面哪一句说的是「{t.title}」？",
         "options": opts, "answer": pos, "explanation": t.summary},
        {"type": "truefalse", "difficulty": 1, "tags": ["concept"], "statement": f"「{t.title}」：{_clip(sents[0] if sents else t.summary, 60)}",
         "answer": True, "explanation": t.summary},
    ]
    if others:
        o = others[0]
        items.append({"type": "truefalse", "difficulty": 2, "tags": ["concept"],
                      "statement": f"「{t.title}」说的就是：{_clip(o.summary, 60)}", "answer": False,
                      "explanation": f"这句说的是「{o.title}」。{t.title}：{t.summary}"})
    if len(others) >= 3:
        names = [t.title] + [o.title for o in others[:3]]
        items.append({"type": "match", "difficulty": 2, "tags": ["concept"],
                      "pairs": [[n, _clip(x.summary, 24)] for n, x in zip(names, [t] + others[:3])],
                      "explanation": "每个知识点和它的一句话说明连起来。"})
    return json.dumps({"title": f"{_short(t.title)}练习", "intro": f"几道小题，看看「{t.title}」掌握得怎么样。",
                       "praise": "全部答对，真棒！", "items": items}, ensure_ascii=False)


# K12 编程题兜底（初中 / 高中写代码步骤）：人工神经元的加权求和，Python
_NEURON_SOLUTION = (
    "xs = list(map(float, input().split()))\n"
    "ws = list(map(float, input().split()))\n"
    "b = float(input())\n"
    "s = sum(x * w for x, w in zip(xs, ws)) + b\n"
    "print(1 if s > 0 else 0)\n"
)
K12_CODELAB_JSON = json.dumps({
    "title": "人工神经元：加权求和", "mode": "complete", "lang": "py",
    "goal": "第一行是输入 x1…xn，第二行是权重 w1…wn，第三行是偏置 b。算出 x1·w1 + … + xn·wn + b，大于 0 输出 1，否则输出 0。",
    "starter": (
        "xs = list(map(float, input().split()))\n"
        "ws = list(map(float, input().split()))\n"
        "b = float(input())\n"
        "s = 0\n"
        "# 在这里补全：把每个输入乘上对应的权重加起来，再加上偏置 b\n"
        "print(1 if s > 0 else 0)\n"
    ),
    "solution": _NEURON_SOLUTION,
    "tests": [
        {"name": "两个输入", "stdin": "1 2\n0.5 0.5\n-1\n"},
        {"name": "结果为负", "stdin": "1 1\n-1 -1\n0.5\n"},
        {"name": "三个输入", "stdin": "0.2 0.4 0.6\n1 1 1\n-1.5\n", "hidden": True},
    ],
    "compare": "trim",
    "hints": ["用 zip(xs, ws) 把输入和权重一一配对", "s = sum(x * w for x, w in zip(xs, ws)) + b"],
}, ensure_ascii=False)


def _k12_material(args: dict) -> str:
    t = _cur_topic(args)
    if t is None:
        return MATERIAL_JSON
    md = _pack().notes_markdown(t.id, CUR_PROFILE.get()) or ""
    secs, cur = [], None
    for ln in md.splitlines():
        if ln.startswith("### "):
            cur = {"heading": ln[4:].strip(), "bullets": [], "notes": ""}
            secs.append(cur)
        elif cur is not None and ln.strip() and not ln.startswith("#") and len(cur["bullets"]) < 3:
            cur["bullets"].append(_clip(re.sub(r"[*`]", "", ln.strip("-* ")), 40))
    secs = [s for s in secs if s["bullets"]][:5] or [{"heading": "要点", "bullets": [t.summary], "notes": ""}]
    return json.dumps({"title": t.title, "subtitle": _clip(t.summary, 30), "sections": secs}, ensure_ascii=False)


def _k12_exercises(args: dict) -> str:
    t = _cur_topic(args)
    if t is None:
        return MATERIAL_EXERCISES_JSON
    others = _others(t, 2)
    items = [{"type": "概念理解", "difficulty": 1, "question": f"用自己的话说说什么是「{t.title}」，再举一个生活中的例子。",
              "answer": t.summary, "explanation": "说清楚是什么、举出一个贴切的例子即可。", "ref": t.number or ""}]
    for o in others:
        items.append({"type": "辨析", "difficulty": 2, "question": f"「{t.title}」和「{o.title}」有什么不同？",
                      "answer": f"{t.title}：{t.summary}\n{o.title}：{o.summary}", "explanation": "分别说出两者是什么，再比较。",
                      "ref": t.number or ""})
    return json.dumps({"title": "", "subtitle": "课后练习", "items": items}, ensure_ascii=False)


K12_ANIMATION_HTML = """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><title>__TITLE__</title>
<style>html,body{margin:0;height:100%}
body{display:flex;flex-direction:column;gap:6px;padding:8px 8px 0;box-sizing:border-box;font-family:system-ui,"Microsoft YaHei",sans-serif;background:var(--panel,#fff);color:var(--ink,#16213B)}
#cap{flex:none}#stage{flex:1;min-height:0;position:relative;overflow:auto;padding:4px 6px}#bar{flex:none}
h2{margin:4px 0 12px;font-size:20px}
.cards{display:flex;flex-direction:column;gap:10px}
.card{display:flex;gap:12px;align-items:flex-start;padding:14px 16px;border:1px solid var(--line,#E3E7EE);border-radius:8px;background:var(--panel,#fff);font-size:15px;line-height:1.6}
.n{width:26px;height:26px;border-radius:6px;background:var(--ink,#16213B);color:var(--panel,#fff);display:flex;align-items:center;justify-content:center;font:700 13px ui-monospace,Consolas,monospace;flex-shrink:0}</style></head><body>
<div id="cap"></div>
<div id="stage"><h2 id="t"></h2><div class="cards" id="cards"></div></div>
<div id="bar"></div>
<script type="application/json" id="widget-config">__CFG__</script>
<script>
var CFG=JSON.parse(document.getElementById('widget-config').textContent);
var pts=CFG.points,beats=CFG.steps.map(function(say,i){return {say:say,k:Math.min(i,pts.length),fin:i===CFG.steps.length-1}});
var cs=getComputedStyle(document.documentElement);
function cv(n,d){return (cs.getPropertyValue(n)||'').trim()||d}
var LINE=cv('--line','#E3E7EE'),AMB=cv('--amber','#D9962B'),PANEL=cv('--panel','#FFFFFF'),SOFT=cv('--amber-soft','#FBF3E4');
document.getElementById('t').textContent=CFG.title;
var box=document.getElementById('cards'),cards=pts.map(function(s,i){var d=document.createElement('div');d.className='card';
  d.innerHTML='<span class="n">'+(i+1)+'</span><span></span>';d.lastChild.textContent=s;box.appendChild(d);return d});
function draw(a,b,t){cards.forEach(function(c,i){
  var oa=a.k>i?1:0.18,ob=b.k>i?1:0.18,o=WMPlayer.lerp(oa,ob,t);c.style.opacity=o;
  var dy=(a.k>i?0:12)*(1-t)+(b.k>i?0:12)*t;c.style.transform='translateY('+dy+'px)';
  var ha=!a.fin&&i===a.k-1,hb=!b.fin&&i===b.k-1;
  c.style.borderColor=WMPlayer.mix(ha?AMB:LINE,hb?AMB:LINE,t);c.style.background=WMPlayer.mix(ha?SOFT:PANEL,hb?SOFT:PANEL,t);})}
var lastState='';
function reportState(i){var say=beats[i].say,n=beats.length;var summary='第 '+(i+1)+' / '+n+' 步：'+say;if(summary.length>60)summary=summary.slice(0,59)+'…';
  var msg={type:'WIDGET_STATE',widget:'animation',summary:summary,detail:{'当前说明':say,'进度':(i+1)+' / '+n}};var key=JSON.stringify(msg);if(key===lastState)return;lastState=key;try{parent.postMessage(msg,'*')}catch(e){}}
var player=WMPlayer.create({
  count:beats.length,
  caption:function(i){return beats[i].say},
  render:function(i,ctx){var b=beats[i];if(!ctx.animate){draw(b,b,1);return}var a=beats[ctx.from];
    return WMPlayer.tween(700,function(t){if(ctx.alive())draw(a,b,t)},WMPlayer.ease.out)},
  motionMs:function(){return 700},
  captionHost:document.getElementById('cap'),controlsHost:document.getElementById('bar'),
  doneEvent:'animation_finished',donePayload:{topicId:CFG.topicId},widget:'animation',
  onStep:reportState
});
</script>
<script>
window.addEventListener('message',function(event){var d=event.data||{};
  if(d.type==='SET_WIDGET_STATE'&&d.state){Object.keys(d.state).forEach(function(k){var el=document.getElementById(k+'-slider')||document.querySelector('[data-var="'+k+'"]');if(el){el.value=d.state[k];el.dispatchEvent(new Event('input',{bubbles:true}))}})}
  else if(d.type==='HIGHLIGHT_ELEMENT'&&d.target){var h=document.querySelector(d.target);if(h){h.style.outline='3px solid rgba(217,150,43,.9)';h.style.outlineOffset='4px';setTimeout(function(){h.style.outline=''},3000)}}
});
</script></body></html>"""


def _k12_animation(args: dict) -> str:
    """K12 的兜底动画：本节配了预制动画就直接用它；否则把摘要按句子做成"逐条出现"的要点卡片（WMPlayer 自动讲）。"""
    t = _cur_topic(args)
    if t is None:
        return ANIMATION_HTML
    for d in _pack().demos_for(t, CUR_PROFILE.get()):
        if d.prebuilt:
            try:
                return _pack().prebuilt_path(d.prebuilt).read_text(encoding="utf-8")
            except OSError:
                pass
    sents = [x.strip().rstrip("；;，,、") for x in _SENT_RE.split(t.summary) if x.strip()] or [t.title]
    # 旁白要适合朗读（animation.md）：箭头读成"再到"，句末补句号；卡片上保留原文
    said = [re.sub(r"\s*→\s*", "，再到", s).rstrip("。") + "。" for s in sents]
    steps = [f"一起来看看「{t.title}」，一共 {len(sents)} 个要点。", *said, f"这就是「{t.title}」的要点，记住了吗？"]
    cfg = json.dumps({"type": "animation", "concept": t.id, "title": t.title, "description": f"{t.title}的要点逐条出现",
                      "topicId": t.id, "points": sents, "steps": steps}, ensure_ascii=False).replace("</", "<\\/")
    return K12_ANIMATION_HTML.replace("__TITLE__", _html.escape(t.title)).replace("__CFG__", cfg)

# 所有生成器共用同一个 llm 模块，所以用 contextvar 标记"当前是哪个生成器在跑"，generate_text / stream_generate 按它返回内置内容
CURRENT: contextvars.ContextVar[tuple[str, float]] = contextvars.ContextVar("current_gen")


def canned(cls, text, seconds: float):
    """text 可以是字符串，也可以是 args -> 字符串（按生成器参数挑内置内容）。"""
    orig = cls.run

    async def run(self, args, ctx):
        CURRENT.set((text(args) if callable(text) else text, seconds))
        return await orig(self, args, ctx)

    cls.run = run


async def fake_generate(**kw):
    text, seconds = CURRENT.get()
    await asyncio.sleep(seconds * SLOW)
    return text


def _padded_animation(html: str) -> str:
    """内置动画只有 3k 字符；流式 mock 时在 <style> / 主 <script> 里补注释凑到真实产物的量级（约 12k），
    这样前端"已写 x.xk / ≈13k"和 搭画面 → 上色 → 写动作 的阶段都能看到。"""
    css = "".join(f"/* 草稿 {i:02d}：结点、连线、说明条、按钮的样式先占个位 */\n" for i in range(150))
    js = "".join(f"// 草稿 {i:02d}：每一步访问、回溯、重画都在这里安排\n" for i in range(190))
    html = html.replace("</style>", "\n" + css + "</style>", 1)
    at = html.rfind("</script>")
    return html[:at] + "\n" + js + html[at:]


async def fake_stream_generate(**kw):
    """兜底动画走流式：把内置 HTML 切成小段，在 seconds × SLOW 内均匀吐完（真实生成器据此汇报 writing 进度）。"""
    text, seconds = CURRENT.get()
    text = _padded_animation(text)
    size = 200
    n = max(1, (len(text) + size - 1) // size)
    for k in range(n):
        await asyncio.sleep(seconds * SLOW / n)
        yield text[k * size : (k + 1) * size]


llm.generate_text = fake_generate
llm.stream_generate = fake_stream_generate
canned(animation.AnimationGenerator, lambda a: ANIMATION_HTML if _is_ds() else _k12_animation(a), 30)
# 舞台动画的模型路径（规则没命中时）：拿提示词 stage.md 里的示例 1（后序遍历）当假模型输出，20 s
import re as _re  # noqa: E402
_STAGE_MD = ROOT / "backend" / "app" / "agent" / "templates" / "generators" / "stage.md"
STAGE_SCRIPT_JSON = _re.findall(r"```json\n(.*?)\n```", _STAGE_MD.read_text(encoding="utf-8"), _re.S)[0]
canned(stage_demo.StageDemoGenerator, STAGE_SCRIPT_JSON, 20)
canned(quiz.QuizGenerator, lambda a: QUIZ_FILL_JSON if _is_ds() else _k12_quiz(a), 8)
canned(codelab.CodelabGenerator, lambda a: CODELAB_JSON if _is_ds() else K12_CODELAB_JSON, 6)
canned(material.MaterialGenerator, lambda a: (
    (MATERIAL_EXERCISES_JSON if _is_ds() else _k12_exercises(a)) if material.resolve_kind(a) == "exercises"
    else (MATERIAL_JSON if _is_ds() else _k12_material(a))), 10)


# 绘本：不写故事（抛 OfflineError → 生成器出"离线占位绘本"）、不生图（占位图）、不配音
async def _offline_story(instructions, brief):
    await asyncio.sleep(3 * SLOW)
    raise storybook.OfflineError("mock：不调模型")


async def _no_image(prompt, *, model, quality):
    await asyncio.sleep(0.5 * SLOW)
    return None


async def _no_tts(text, profile):
    return None


storybook._write_story = _offline_story

# 离线时"讲个故事"：本知识点有预生成绘本（packs/<pack>/stories/<topic>.<profile>.<教材>-<课>/）就直接用它
# （本学段的优先，再取别的学段），没有才走上面的离线占位绘本。
_real_storybook_run = storybook.StorybookGenerator.run


def _prebaked_story(pk: Pack, profile, topic_id: str):
    from app.agent import activity as _activity

    root = pk.dir / "stories"
    if not topic_id or not root.is_dir():
        return None
    names = sorted(d.name for d in root.iterdir() if d.is_dir() and d.name.startswith(topic_id + "."))
    names.sort(key=lambda n: 0 if n.startswith(f"{topic_id}.{profile.id}.") else 1)
    for name in names:
        art = _activity.story_artifact(pk, profile, name, topic_id)
        if art is not None:
            return art
    return None


async def _storybook_run(self, args, ctx):
    tid = str(args.get("topic_id") or (ctx.topic.id if ctx.topic else "")).strip()
    art = _prebaked_story(ctx.pack, ctx.profile, tid)
    if art is not None:
        ctx.report("翻出做好的绘本", 1)
        await asyncio.sleep(1 * SLOW)
        return art
    return await _real_storybook_run(self, args, ctx)


storybook.StorybookGenerator.run = _storybook_run
storybook._gen_image = _no_image
storybook._gen_tts = _no_tts

# ---------------------------------------------------------------- 语音：不加载 funasr、不调 OpenAI TTS
# 识别回固定假文本；朗读让 /api/speech/status 报 tts_engine = browser，前端直接用浏览器 speechSynthesis
# （真读出声，不用等服务端）；直接调 /api/speech/tts 的仍走下面的 440 Hz 提示音假语音。
from app.config import get_settings  # noqa: E402
from app.speech import asr, tts  # noqa: E402

MOCK_ASR_TEXT = "冒泡排序是怎么一步步交换的"
get_settings().speech.tts_engine = "browser"

asr.preload = lambda: None
asr._model = object()  # status 显示 ready


async def fake_transcribe(audio, suffix=".webm"):
    await asyncio.sleep(0.8 * SLOW)
    return {"text": MOCK_ASR_TEXT, "duration": 2.0, "language": "zh"}


asr.transcribe = fake_transcribe


async def fake_segment(seg, text, sem):
    """用 ffmpeg 合成一段 440 Hz 提示音当假语音（没有 ffmpeg 就发空字节）。"""
    import subprocess

    await asyncio.sleep(1.5 * SLOW)
    dur = max(0.5, min(len(text) * 0.25, 20))
    try:
        proc = subprocess.run(
            [asr.ffmpeg_path(), "-loglevel", "error", "-f", "lavfi", "-i", f"sine=frequency=440:duration={dur}", "-f", "mp3", "-"],
            capture_output=True, timeout=30,
        )
        data = proc.stdout if proc.returncode == 0 else b""
    except Exception:  # noqa: BLE001
        data = b""
    for i in range(0, len(data), 8192):
        async with seg.cond:
            seg.chunks.append(data[i : i + 8192])
            seg.cond.notify_all()
        await asyncio.sleep(0.05)
    async with seg.cond:
        seg.done = True
        seg.cond.notify_all()


tts._fetch_segment = fake_segment
# 假语音单独缓存，别污染真实的 data/media/tts（按文本内容做键）
tts.TTS_DIR = tts.TTS_DIR.parent / "tts-mock"
tts.TTS_URL = "/api/media/tts-mock"

# ---------------------------------------------------------------- 实时通话：不连 OpenAI 的假上游
# 接通后先打招呼；收到的麦克风音频按音量做个粗糙的 VAD（说话 → 停顿 0.7 s 算一句），每句话回固定转写
# （MOCK_CALL_TEXTS 轮流），然后像真模型一样先调 search_course 检索（走上面的 fake_retrieve，出处是真的教材 / 讲义），
# 再"说"一段话：字幕逐字给，音频是按字合成的柔和提示音（24 kHz PCM16，不是人声）。插话时取消当前回答。
from app.realtime import upstream as rtupstream  # noqa: E402

MOCK_CALL_TEXTS = ["人工智能是什么呀", "那机器是怎么学习的呢", "谢谢小灯"]
MOCK_GREETING = "你好呀！我是小灯，这是离线演示通话。有什么想问的，直接说就行。"


def _mock_tone(text: str) -> bytes:
    """每个字 0.16 s 的柔和提示音（音高随字变化），句末停顿；返回 PCM16 小端字节。"""
    import numpy as np

    sr = 24000
    parts = []
    for i, ch in enumerate(text):
        if ch in "，。！？、,.!?…":
            parts.append(np.zeros(int(sr * 0.12)))
            continue
        n = int(sr * 0.16)
        t = np.arange(n) / sr
        f = 200 + (ord(ch) % 7) * 25
        env = np.sin(np.pi * t / t[-1]) ** 2
        parts.append(0.12 * env * np.sin(2 * np.pi * f * t))
    pcm = np.concatenate(parts) if parts else np.zeros(sr // 4)
    return (pcm * 32767).astype("<i2").tobytes()


class MockRealtime:
    def __init__(self):
        self.q: asyncio.Queue = asyncio.Queue()
        self.n_item = 0
        self.n_resp = 0
        self.turn = 0
        self.speaking = False
        self.silence_ms = 0.0
        self.cur_user: str | None = None
        self.last_user_text = ""
        self.tool_output: str | None = None
        self.resp_task: asyncio.Task | None = None
        self.closed = False

    def _id(self, p: str) -> str:
        self.n_item += 1
        return f"{p}_mock{self.n_item}"

    async def send(self, ev: dict) -> None:
        t = ev.get("type")
        if t == "session.update":
            await self.q.put({"type": "session.updated", "session": {}})
        elif t == "response.create":
            self._respond()
        elif t == "response.cancel":
            self._cancel()
        elif t == "conversation.item.create":
            item = ev.get("item") or {}
            if item.get("type") == "function_call_output":
                self.tool_output = item.get("output") or ""
        elif t == "input_audio_buffer.clear":
            self.speaking, self.silence_ms = False, 0.0
        elif t == "input_audio_buffer.append":
            await self._vad(ev.get("audio") or "")

    async def _vad(self, b64: str) -> None:
        import base64 as _b64

        import numpy as np

        pcm = np.frombuffer(_b64.b64decode(b64), dtype="<i2").astype("float32")
        if pcm.size == 0:
            return
        ms = pcm.size / 24.0
        loud = float(np.sqrt(np.mean(pcm**2))) > 700
        if loud and not self.speaking:
            self.speaking, self.silence_ms = True, 0.0
            self.cur_user = self._id("item_user")
            self._cancel()  # 插话：打断正在说的回答（真 API 的 interrupt_response）
            await self.q.put({"type": "input_audio_buffer.speech_started", "item_id": self.cur_user, "audio_start_ms": 0})
        elif self.speaking:
            self.silence_ms = 0.0 if loud else self.silence_ms + ms
            if self.silence_ms >= 700:
                self.speaking = False
                uid = self.cur_user
                await self.q.put({"type": "input_audio_buffer.speech_stopped", "item_id": uid, "audio_end_ms": 0})
                await self.q.put({"type": "input_audio_buffer.committed", "item_id": uid, "previous_item_id": None})
                text = MOCK_CALL_TEXTS[self.turn % len(MOCK_CALL_TEXTS)]
                self.turn += 1
                self.last_user_text = text
                await self.q.put({"type": "conversation.item.input_audio_transcription.delta", "item_id": uid,
                                  "content_index": 0, "delta": text[:4]})
                await self.q.put({"type": "conversation.item.input_audio_transcription.completed", "item_id": uid,
                                  "content_index": 0, "transcript": text})
                self.tool_output = None
                self._respond(tool_query=text)

    def _cancel(self) -> None:
        if self.resp_task and not self.resp_task.done():
            self.resp_task.cancel()

    def _respond(self, tool_query: str | None = None) -> None:
        self._cancel()
        self.resp_task = asyncio.create_task(self._run_response(tool_query))

    def _answer_text(self) -> str:
        if self.n_resp <= 1 and not self.last_user_text:
            return MOCK_GREETING
        out = self.tool_output or ""
        self.tool_output = None
        m = re.search(r"\[1\][^\n]*\n(.+)", out)
        if m:
            snippet = re.sub(r"\s+", "", m.group(1))[:36]
            return f"我翻了翻课本：{snippet}……这就是要点。（离线演示，不是真回答）还有哪里想问吗？"
        if "谢谢" in self.last_user_text:
            return "不客气！想继续学的时候再叫我。"
        return "这个问题课本里没查到，我们换个问法试试？（离线演示）"

    async def _run_response(self, tool_query: str | None) -> None:
        import base64 as _b64

        self.n_resp += 1
        rid = f"resp_mock{self.n_resp}"
        cancelled = False
        output: list[dict] = []
        try:
            await self.q.put({"type": "response.created", "response": {"id": rid, "status": "in_progress"}})
            await asyncio.sleep(0.4 * SLOW)
            if tool_query and "谢谢" not in tool_query:
                cid = self._id("call")
                await self.q.put({"type": "response.function_call_arguments.done", "response_id": rid, "item_id": self._id("item_fc"),
                                  "call_id": cid, "name": "search_course", "arguments": json.dumps({"query": tool_query}, ensure_ascii=False)})
                output.append({"type": "function_call", "call_id": cid, "name": "search_course"})
                return
            text = self._answer_text()
            iid = self._id("item_asst")
            output.append({"type": "message", "id": iid, "role": "assistant"})
            await self.q.put({"type": "response.output_item.added", "response_id": rid,
                              "item": {"id": iid, "type": "message", "role": "assistant"}})
            audio = _mock_tone(text)
            step = 4800  # 100 ms
            chars_per = max(1, round(len(text) / max(1, len(audio) // step)))
            ci = 0
            for i in range(0, len(audio), step):
                await self.q.put({"type": "response.output_audio.delta", "response_id": rid, "item_id": iid,
                                  "delta": _b64.b64encode(audio[i:i + step]).decode("ascii")})
                if ci < len(text):
                    await self.q.put({"type": "response.output_audio_transcript.delta", "response_id": rid, "item_id": iid,
                                      "delta": text[ci:ci + chars_per]})
                    ci += chars_per
                await asyncio.sleep(0.05)  # 比实时快一倍，和真模型一样先到先排队
            if ci < len(text):
                await self.q.put({"type": "response.output_audio_transcript.delta", "response_id": rid, "item_id": iid, "delta": text[ci:]})
            await self.q.put({"type": "response.output_audio.done", "response_id": rid, "item_id": iid})
            await self.q.put({"type": "response.output_audio_transcript.done", "response_id": rid, "item_id": iid, "transcript": text})
        except asyncio.CancelledError:
            cancelled = True
        finally:
            if not self.closed:
                self.q.put_nowait({"type": "response.done", "response": {
                    "id": rid, "status": "cancelled" if cancelled else "completed", "output": output}})

    async def recv(self) -> dict:
        return await self.q.get()

    async def close(self) -> None:
        self.closed = True
        self._cancel()


async def mock_realtime_connect(*, model, user_id):
    await asyncio.sleep(0.3 * SLOW)
    return MockRealtime()


rtupstream.connect = mock_realtime_connect


def seed_demo_accounts() -> None:
    """可见学段各建（或复用）一个演示账号 demo-<stage_id>（幂等；hidden 学段跳过），课程包加载得了的顺带种演示学习记录；打印出来。"""
    from app.auth import service as auth_service
    from app.db import base as dbbase

    dbbase.init_db()
    print("=" * 60)
    with dbbase.get_session_factory()() as db:
        for st in auth_service.stage_table().values():
            if st.hidden:  # 隐藏学段（如大学）不建演示账号（ensure_demo_user 也会拒绝）
                continue
            try:
                u = auth_service.ensure_demo_user(db, st.id)
            except Exception as e:  # noqa: BLE001 —— 一个学段失败不挡其它学段
                db.rollback()
                print(f"  演示账号 {auth_service.demo_username(st.id)} 建立失败：{type(e).__name__}: {e}")
                continue
            print(f"  演示账号（{st.name}）：{u.username} / {auth_service.DEMO_PASSWORD}"
                  f"  pack={u.pack_id} profile={u.profile_id} textbook={u.textbook_id}")
    print("  一键进入：登录页「演示账号一键进入」，或 POST /api/auth/demo {\"stage_id\": \"<学段 id>\"}")
    print(f"  访问地址：后端 http://127.0.0.1:{ARGS.port}/api/health；前端 http://localhost:3000/login"
          f"（frontend/ 下 pnpm dev；后端不是 8000 时先设 BACKEND_URL=http://127.0.0.1:{ARGS.port}）")
    print(f"  语音：识别固定回「{MOCK_ASR_TEXT}」，朗读用浏览器 speechSynthesis（不加载 funasr）")
    print("  实时通话：假上游（固定转写 + 合成提示音），不连 OpenAI")
    print(f"  冒烟：python tools/lesson_smoke.py --base http://127.0.0.1:{ARGS.port} --register 用户名:密码:姓名[:stage_id]")
    print("=" * 60, flush=True)


if __name__ == "__main__":
    import uvicorn

    from app.main import app

    seed_demo_accounts()

    # health 带 mock 标记（lesson_smoke 等工具据此区分 mock / 真实后端）；插到最前面才能盖过原路由
    @app.get("/api/health")
    def mock_health():
        return {"ok": True, "mock": True}

    app.router.routes.insert(0, app.router.routes.pop())

    print(f"mock backend on :{ARGS.port}  default_pack={default_pack_id()}  db={os.environ['DATABASE_URL']}  slow={SLOW}")
    uvicorn.run(app, host="127.0.0.1", port=ARGS.port)
