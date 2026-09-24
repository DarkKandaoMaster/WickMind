"""离线 mock 后端：复用真实 app（路由 / 数据库 / 模板），只把模型调用换成假的。

用途：没有网络 / 没有 API 额度时验证前端与演示 UI。会话与消息写到 data/wickmind-mock.db（SQLite）。
- 对话：按关键词回固定文案并触发对应生成器（"动画" / "考考我" / "编程" / "故事" / "PPT"），逐字流式；
  上课会话（系统提示里有"【上课】"）按"当前步骤"走：讲一讲 → 讲解文字；看动画 / 听故事 / 写代码 / 练习 → 一句话 + 调对应生成器；
  小结（学生消息以"【小结】"开头）→ 小结文字；上课练习只出选择 / 判断题（1.3 是设计稿那套"能与不能"），
  6.2 计算机视觉的绘本是设计稿的"小机认水果"；自由提问"加权"→ 神经元加权求和编程题，"胡说"→ 幻觉的解释；
  带着工作区发消息（系统提示里有"学生右侧正在看的内容"）且话里有"这题 / 答案 / 报错 / 我的代码 / 这一步 / 这页 / 确认"
  → 引用"学生此刻的状态"那一行先引导，同一题第二次问或说"确认"就从内容说明里取答案（workspace_reply）；
- 检索：用索引里的分块做词面匹配，不调 embedding；
- 生成器：不调模型，返回内置的示例配置；sleep 模拟真实耗时（可用 --fast 缩短），绘本逐页汇报进度；
  动画走假流式（内置 HTML 补注释到约 12k 字符、分段吐出），前端能看到"已写 x.xk / ≈13k"与写作阶段。

    python tools/mock_server.py [--port 8000] [--fast] [--db data/xxx.db]
"""
from __future__ import annotations

import argparse
import asyncio
import contextvars
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

parser = argparse.ArgumentParser()
parser.add_argument("--port", type=int, default=8000)
parser.add_argument("--fast", action="store_true", help="生成器等待缩短到 2～4 s")
parser.add_argument("--db", default=str(ROOT / "data" / "wickmind-mock.db"), help="SQLite 文件（默认 data/wickmind-mock.db）")
ARGS = parser.parse_args()
SLOW = 0.1 if ARGS.fast else 1.0

os.environ["DATABASE_URL"] = f"sqlite:///{Path(ARGS.db).resolve().as_posix()}"
os.environ.setdefault("OPENAI_API_KEY", "mock")

from app.agent import llm  # noqa: E402
from app.agent import orchestrator  # noqa: E402
from app.agent.generators import animation, codelab, material, quiz, storybook  # noqa: E402
from app.rag import retriever  # noqa: E402
from app.rag.index import Hit, VectorIndex  # noqa: E402

# ---------------------------------------------------------------- 对话
KICKOFF = "你好，我是小灯！今天我们继续一起学人工智能与编程。\n\n你想先看个**动画**，还是直接**考考自己**？"
REPLIES = [
    ("加权", "create_codelab", "**人工神经元**把输入按权重相加、再加上偏置，最后经过激活函数输出：\n\n$$y = f(w_1x_1 + \\cdots + w_nx_n + b)$$\n\n"
     "这题只做括号里的**加权求和**。右边的代码写了一半，第 3 个测试会失败——先想想少了哪一项。",
     {"topic_id": "neuron", "title": "加权求和", "task": "补全 weighted_sum", "focus": "偏置 b"}),
    ("动画", "create_animation", "好，我来做一个**冒泡排序**的动画，做好会出现在右边 →",
     {"topic_id": "sorting", "title": "冒泡排序动画", "concept_overview": "相邻比较交换", "key_points": ["相邻比较", "大的往后冒"], "design_idea": "柱状图"}),
    ("考", "create_quiz", "来，试试这几道题：", {"topic_id": "sorting", "title": "排序小测", "focus": "冒泡排序", "count": 4}),
    ("编程", "create_codelab", "我们动手写一段代码试试：", {"topic_id": "control-flow", "title": "for 循环练习", "task": "用 for 循环打印 1 到 5 的平方", "focus": "range 与循环变量"}),
    ("故事", "create_storybook", "好呀！我来画一本《小猫咪咪排玩具》📖", {"topic_id": "sorting", "title": "小猫咪咪排玩具", "lesson": "排序", "pages": 5}),
    ("PPT", "create_material", "我把决策树整理成课件：", {"topic_id": "decision-tree", "title": "决策树课件", "format": "pptx", "scope": "入门"}),
]
HALLUCINATION = (
    "这种现象叫**幻觉**：话说得很流畅，内容却是错的。原因主要有三点：\n\n"
    "1. **它在预测下一个词，而不是查资料**。模型根据前文，一个词一个词地挑“最可能接下去”的词。通顺不等于正确。\n"
    "2. **没见过的问题，它也会“补”**。它很少说“不知道”，而是按语言规律拼出一个像样的答案。\n"
    "3. **它没有核对事实这一步**。除非接入搜索或资料库，它无法判断自己说的是否属实。\n\n"
    "所以用 AI 查资料时，关键信息要到可靠来源再核对一遍。"
)
ANSWER = (
    "**冒泡排序**就是一种把数字从小到大排好的办法。它像水里的泡泡一样，**大的数会一轮一轮“冒”到后面**。\n\n"
    "### 怎么做\n1. 从头开始，**相邻两个数**比较\n2. 如果前面比后面大，就**交换**\n3. 一整轮下来，最大的数会跑到最后\n4. 再重复几轮，直到排好\n\n"
    "例子 `[5, 2, 4, 1]` 第一轮后变成 `[2, 4, 1, 5]`，你会发现 5 已经到最后了。"
)
# 含围栏代码块的回复（关键词"代码"，验证 shiki 高亮用）
CODE_ANSWER = (
    "用 Python 写冒泡排序是这样的：\n\n"
    "```python\n"
    "def bubble_sort(nums):\n"
    "    n = len(nums)\n"
    "    for i in range(n - 1):          # 一共 n-1 轮\n"
    "        for j in range(n - 1 - i):  # 每轮相邻比较\n"
    "            if nums[j] > nums[j + 1]:\n"
    "                nums[j], nums[j + 1] = nums[j + 1], nums[j]\n"
    "    return nums\n\n"
    "print(bubble_sort([5, 2, 4, 1]))  # [1, 2, 4, 5]\n"
    "```\n\n"
    "C 语言里要自己写交换：\n\n"
    "```c\n"
    "#include <stdio.h>\n"
    "int main(void) {\n"
    "    int a[4] = {5, 2, 4, 1};\n"
    "    for (int i = 0; i < 3; i++)\n"
    "        for (int j = 0; j < 3 - i; j++)\n"
    "            if (a[j] > a[j + 1]) { int t = a[j]; a[j] = a[j + 1]; a[j + 1] = t; }\n"
    "    printf(\"%d %d %d %d\\n\", a[0], a[1], a[2], a[3]);\n"
    "    return 0;\n"
    "}\n"
    "```\n\n"
    "注意 `range(n - 1 - i)`：每轮结束后最后一个已经排好，不用再比。"
)


# ---------------------------------------------------------------- 上课
LESSON_TOOL = {"animation": "create_animation", "storybook": "create_storybook", "codelab": "create_codelab", "game": "create_quiz"}
LESSON_ARGS = {tool: args for _k, tool, _r, args in REPLIES}
LESSON_ARGS["create_quiz"] = {**LESSON_ARGS["create_quiz"], "count": 6}
_CUR = re.compile(r"当前步骤：(.+?)（(\w+)）")
_TOPIC_ID = re.compile(r"知识点 id：([\w\-]+)")
_TOPIC_TITLE = re.compile(r"- 本节：第 \d+ 章「.*?」· [\d.]+ (.+)")
_NEXT = re.compile(r"引出下一步「(.+?)」")


def lesson_reply(instructions: str, last: str, tools: set[str]):
    """上课会话的假回复：返回 (文字, 工具调用或 None)；不是上课会话返回 None。"""
    if "【上课】" not in instructions:
        return None
    m = _CUR.search(instructions)
    label, kind = (m.group(1), m.group(2)) if m else ("", "done")
    topic_id = (_TOPIC_ID.search(instructions) or [None, ""])[1]
    title = (_TOPIC_TITLE.search(instructions) or [None, "这一节"])[1].strip()
    if last.startswith("【小结】"):
        nxt = re.search(r"可以开始下一节「(.+?)」", last)
        ending = f"这一节你已经掌握啦，可以开始下一节「{nxt.group(1)}」了！" if nxt else (
            "再练一次就能解锁下一节，小灯陪你～" if "再练一次" in last else "这一节你已经掌握啦！")
        return (
            f"这节课你表现得很认真，**选择题**做得又快又准！👍\n\n我们一起回顾「{title}」的要点：\n"
            "1. **AI 擅长找规律**：认图、听声音、下棋，这些都是从大量例子里学出来的。\n"
            "2. **AI 不懂常识**：它不知道“杯子掉地上会碎”，也不会真正理解笑话。\n"
            "3. **会用工具的是人**：AI 很厉害，但要由人来判断它说得对不对。\n\n"
            "刚才那道判断题有点绕：AI 并没有人的常识，它只是见过很多例子。下次遇到“AI 懂不懂”的题，先想想它是不是只在找规律～\n\n"
            + ending,
            None,
        )
    if kind == "explain":
        return (
            f"欢迎来到今天的课！我们学「{title}」。\n\n"
            "想一想：手机相册能自动认出哪些照片里有小猫，这就是 AI 在**找规律**——它看过成千上万张猫的照片，"
            "记住了猫耳朵、胡须的样子。\n\n"
            "但 AI 也有做不到的事：它不懂**常识**。你问它“把冰淇淋放进烤箱会怎样”，它可能答得头头是道，却并不真正理解“会化掉”。\n\n"
            "所以：AI 擅长**从例子里找规律**，不擅长**真正理解**。\n\n"
            "接下来我们看个动画，看看 AI 是怎么一步步认出小猫的。准备好了就跟我说“继续”～",
            None,
        )
    tool = LESSON_TOOL.get(kind)
    if tool and tool in tools:
        args = {**LESSON_ARGS[tool], "topic_id": topic_id, "title": f"{title}·{label}"}
        lead = f"今天我们学：\n{title}。\n\n先{label}吧！做好会出现在右边 →" if kind == "storybook" else f"好，我们来{label}！做好会出现在右边 →"
        return lead, (tool, args)
    if kind == "summary":
        return "练习做完啦，小灯马上给这节课做个小结～你有什么想问的也可以直接问我。", None
    return None


# ---------------------------------------------------------------- 工作区（学生问右侧的内容）
WS_KEYS = ("这题", "这道题", "答案", "报错", "我的代码", "这一步", "这页", "确认")
_WS_STATE = re.compile(r"^学生此刻的状态：(.*)$", re.M)
_WS_DETAIL = re.compile(r"^- (.+?)：(.*)$", re.M)
_WS_NO = re.compile(r"第 ?(\d+) ?题")


def _ws_block(instructions: str) -> str:
    """系统提示里"学生右侧正在看的内容"一节：从"模态："开始到"用法："之前。"""
    start = instructions.find("模态：", instructions.find("学生右侧正在看的内容"))
    end = instructions.find("\n用法：", start)
    return instructions[start:end if end > 0 else None] if start >= 0 else ""


def _quiz_answer(brief: str, k: str) -> str:
    """从练习说明里取第 k 题的正确答案 / 正确配对 / 正确顺序 + 解析。"""
    m = re.search(rf"^第 {k} 题（.*?$(.*?)(?=^第 \d+ 题（|\Z)", brief, re.M | re.S)
    if not m:
        return ""
    got = [ln.strip() for ln in m.group(1).splitlines() if ln.strip().startswith(("正确", "解析"))]
    return "\n".join(f"- {ln}" for ln in got)


def workspace_reply(instructions: str, last: str, history: list) -> str | None:
    """系统提示里有工作区一节、学生话里指着右侧内容时的假回复：引用状态摘要；同一题第二次问 / 说"确认"就从说明里取答案。"""
    if "学生右侧正在看的内容" not in instructions or not any(k in last for k in WS_KEYS):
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
            return f"好，直接告诉你第 {k} 题：\n\n{ans or '（说明里没找到这题的答案）'}\n\n记住这个思路，下次遇到类似的题就不怕啦。"
        q = detail.get("本题", "")
        return (
            f"{where}{('题目是：' + q + '。') if q else ''}\n\n"
            "先想想这题考的是哪个知识点？把明显说不通的选项先排除掉，再比一比剩下的。\n\n"
            "要是真想直接看答案，回我一句「确认」就告诉你。"
        )
    if modality == "编程":
        err = detail.get("最近一次报错", "")
        if "报错" in last and err:
            err = err.strip().splitlines()[-1]
            return f"{where}\n\n你这次运行的报错是：`{err}`。\n\n它的意思是代码在这一行出了问题，先看报错指的那一行，检查变量名和括号有没有写对。"
        hints_given = earlier.count("【提示】")
        if "确认" in last or hints_given >= 2:
            sol = brief.split("参考答案：", 1)[-1].split("\n检查代码：", 1)[0].split("\n提示：", 1)[0].strip() if "参考答案：" in brief else ""
            return f"好，这是完整的参考代码：\n\n```python\n{sol}\n```\n\n对照一下你的代码，看看差在哪一步。"
        return f"{where}\n\n【提示】先看看你的代码离题目要求还差哪一步，公式里的每一项都算进去了吗？\n\n再试两次还不行，跟我说「确认」我就给你参考代码。"
    if modality == "动画":
        return f"{where}\n\n这一步就是在演示画面上正在变化的那一处，注意看说明条上的那句话，它说的就是现在发生了什么。"
    if modality == "绘本":
        page = detail.get("本页正文", "")
        return f"{where}\n\n这一页讲的是：{page or '（没收到本页正文）'}\n\n你觉得主角接下来会怎么做？"
    return f"{where}我看到你右边正打开着这份内容，你想问哪一部分？"


async def fake_stream(**kw):
    if kw.get("previous_response_id"):
        text = "右边已经做好了，你先看看。**看完告诉我**哪里还不太懂。"
        out = kw["input"][0].get("output", "") if kw["input"] else ""
        nxt = _NEXT.search(out)
        if nxt:
            text = f"右边已经做好了，你先看看。看完跟我说一声“继续”，我们就{nxt.group(1)}。"
        elif "小结" in out:
            text = "认真做完每一题，做完之后结果会自动记下来，小灯会给这节课做个小结。加油！"
        for ch in text:
            yield {"type": "delta", "text": ch}
            await asyncio.sleep(0.02)
        yield {"type": "done", "text": text, "usage": {"input": 1, "output": 1}, "response_id": "r2"}
        return
    last = kw["input"][-1]["content"] if kw["input"] else ""
    tools = {t["name"] for t in (kw.get("tools") or [])}
    ws = workspace_reply(kw.get("instructions") or "", last, kw.get("input") or [])
    lesson = None if ws is not None else lesson_reply(kw.get("instructions") or "", last, tools)
    if ws is not None:
        text, call = ws, None
    elif lesson is not None:
        text, call = lesson
    else:
        text, call = KICKOFF if not tools else ANSWER, None
        if tools and "代码" in last and "编程" not in last and "加权" not in last:
            text = CODE_ANSWER
        if "胡说" in last or "幻觉" in last:
            text = HALLUCINATION
        for key, tool, reply, args in REPLIES:
            if key in last and tool in tools:
                text, call = reply, (tool, args)
                break
    for ch in text:
        yield {"type": "delta", "text": ch}
        await asyncio.sleep(0.015)
    if call:
        yield {"type": "tool_call", "call_id": "c1", "name": call[0], "arguments": json.dumps(call[1], ensure_ascii=False)}
    yield {"type": "done", "text": text, "usage": {"input": 1, "output": 1}, "response_id": "r1"}


orchestrator.llm.stream_text = fake_stream


# ---------------------------------------------------------------- 检索：词面匹配
async def fake_retrieve(pack_id, query, *, profile_id=None, top_k=None, min_score=None, topic_id=None):
    idx = VectorIndex.load(pack_id)
    if idx is None:
        return []
    grams = {query[i : i + 2] for i in range(len(query) - 1)}
    # 限定知识点且不设下限（上课开场 / 小结取本节资料）时，本节的块全部算命中
    need = 0 if topic_id and min_score == 0.0 else 2
    scored = []
    for c in idx.chunks:
        if c.profile and profile_id and c.profile != profile_id:
            continue
        if topic_id and c.topic_id != topic_id:
            continue
        hay = c.title + c.heading + c.text[:200]
        n = sum(1 for g in grams if g in hay)
        if n >= need:
            scored.append((n, c))
    scored.sort(key=lambda x: -x[0])
    out, seen = [], set()
    for n, c in scored:
        if (c.topic_id, c.heading) in seen:
            continue
        seen.add((c.topic_id, c.heading))
        out.append(Hit(chunk=c, score=min(0.9, 0.4 + n * 0.05)))
        if len(out) >= 4:
            break
    return out


orchestrator.retriever.retrieve = fake_retrieve
retriever.retrieve = fake_retrieve

# ---------------------------------------------------------------- 生成器
ANIMATION_HTML = """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><title>冒泡排序</title>
<style>body{margin:0;font-family:"Microsoft YaHei",sans-serif;background:#fff;color:#1f1915;padding:16px}
.bars{display:flex;align-items:flex-end;gap:18px;height:260px;justify-content:center;border:1px solid #e4e1db;border-radius:14px;padding:20px}
.bar{width:44px;background:#e4e1db;border-radius:8px 8px 4px 4px;position:relative;transition:height .3s,background .3s}
.bar.on{background:#399d57}.bar span{position:absolute;bottom:-24px;left:0;right:0;text-align:center;font-family:monospace;font-weight:600}
#caption{margin:28px 0 12px;padding:12px 16px;background:#e6fae9;color:#0b5d2a;border-radius:10px;font-size:15px}
button{height:34px;padding:0 14px;border-radius:10px;border:1px solid #e4e1db;background:#fff;cursor:pointer;font-size:14px;margin-right:6px}
#main-btn{background:#399d57;color:#fff;border-color:transparent}</style></head><body>
<div class="bars" id="bars"></div><div id="caption">点“开始”或“单步”，看最大的数怎么冒到最后。</div>
<button id="main-btn">开始</button><button id="step-btn">单步</button><button id="reset-btn">重置</button>
<script type="application/json" id="widget-config">{"topicId":"sorting"}</script>
<script>
let a,i,j,timer;const reported={started:false,finished:false};
function report(ev){if(reported[ev])return;reported[ev]=true;try{parent.postMessage({type:'WIDGET_EVENT',event:'animation_'+ev,topicId:'sorting'},'*')}catch(e){}}
const bars=document.getElementById('bars'),cap=document.getElementById('caption');
function reset(){clearInterval(timer);timer=null;reported.finished=false;a=[5,2,4,1,3];i=0;j=0;document.getElementById('main-btn').textContent='开始';draw(-1);cap.textContent='点“开始”或“单步”，看最大的数怎么冒到最后。'}
function draw(k){bars.innerHTML='';a.forEach((v,idx)=>{const d=document.createElement('div');d.className='bar'+(idx===k||idx===k+1?' on':'');d.style.height=(v*44)+'px';d.innerHTML='<span>'+v+'</span>';bars.appendChild(d)})}
function step(){if(i>=a.length-1){cap.textContent='排好啦：'+a.join(', ');report('finished');clearInterval(timer);timer=null;document.getElementById('main-btn').textContent='开始';return}
if(a[j]>a[j+1]){[a[j],a[j+1]]=[a[j+1],a[j]];cap.textContent='比较 '+a[j+1]+' 和 '+a[j]+'：前面大，交换！'}else{cap.textContent='比较 '+a[j]+' 和 '+a[j+1]+'：不用换。'}
draw(j);j++;if(j>=a.length-1-i){j=0;i++}}
document.getElementById('step-btn').onclick=function(){report('started');step()};document.getElementById('reset-btn').onclick=reset;
document.getElementById('main-btn').onclick=function(){report('started');if(timer){clearInterval(timer);timer=null;this.textContent='开始'}else{timer=setInterval(step,700);this.textContent='暂停'}};
reset();</script></body></html>"""

QUIZ_JSON = json.dumps({
    "title": "排序小测", "intro": "试试这几题，看看冒泡排序你掌握了没。", "praise": "太棒了！",
    "items": [
        {"type": "choice", "question": "冒泡排序每一轮比较的是？", "options": ["相邻的两个数", "第一个和最后一个", "随机两个数"], "answer": 0, "explanation": "相邻比较，大的往后换。"},
        {"type": "truefalse", "statement": "冒泡排序一轮之后，最大的数一定在最后。", "answer": True, "explanation": "对，最大的数会一路冒到最后。"},
        {"type": "match", "question": "把术语和意思连起来", "pairs": [["交换", "把两个数的位置对调"], ["一轮", "从头到尾比一遍"], ["排好序", "从小到大排列"]], "explanation": ""},
        {"type": "order", "question": "把冒泡排序的步骤排好", "steps": ["比较相邻两个数", "前面大就交换", "一轮结束最大的到最后", "重复直到排好"], "explanation": ""},
    ],
}, ensure_ascii=False)

# 上课练习（设计稿 Quiz / LessonEnd 屏的"能与不能"）：只有选择题和判断题，便于脚本按答案作答
LESSON_QUIZ_CAN = json.dumps({
    "title": "能与不能", "intro": "", "praise": "闯关成功！",
    "items": [
        {"type": "choice", "question": "下面哪件事最像 AI 擅长做的事？", "options": ["看很多车牌照片后，快速认出车牌号", "判断一个同学说的话是不是伤人", "第一次见到外星动物就马上了解它的习惯", "像老师一样真正懂每个笑话为什么好笑"], "answer": 0, "explanation": "认车牌是从大量例子里找规律，正是 AI 的强项。"},
        {"type": "truefalse", "statement": "扫地机器人会自己想去公园玩。", "answer": False, "explanation": "它只会按程序和学到的规律工作，没有自己的想法。"},
        {"type": "choice", "question": "AI 第一次见到一种从没见过的动物，会怎样？", "options": ["一定认得出", "常常认错，因为没见过这样的例子", "会去问动物园"], "answer": 1, "explanation": "AI 只能从见过的例子里找规律，全新的东西它常常认错。"},
        {"type": "choice", "question": "语音助手“听懂”你说话，靠的是什么？", "options": ["它真的理解了你的心情", "从大量录音里学到的声音规律", "有人在后台帮它听"], "answer": 1, "explanation": "语音识别靠的是从海量录音里学到的规律。"},
        {"type": "truefalse", "statement": "AI 可以替我们判断谁对谁错。", "answer": False, "explanation": "对和错要靠人来判断，AI 只能提供参考。"},
        {"type": "choice", "question": "视频网站给你推荐视频，靠的是什么？", "options": ["你以前看过、点过的记录", "随便抽一个", "工作人员一个个挑"], "answer": 0, "explanation": "推荐系统从你的观看记录里找规律。"},
    ],
}, ensure_ascii=False)
LESSON_QUIZ = json.dumps({
    "title": "小练习", "intro": "", "praise": "闯关成功！",
    "items": [
        {"type": "choice", "question": "这一节最重要的一句话是？", "options": ["AI 从很多例子里找规律", "AI 什么都懂", "AI 不需要数据"], "answer": 0, "explanation": "AI 的本事来自大量例子。"},
        {"type": "truefalse", "statement": "例子越多、越多样，AI 通常学得越好。", "answer": True, "explanation": "见得多，规律找得更准。"},
        {"type": "choice", "question": "下面哪一个是数据？", "options": ["一张猫的照片", "一个想法还没说出来", "明天的天气"], "answer": 0, "explanation": "照片能被记录和存储，是数据。"},
        {"type": "truefalse", "statement": "AI 做出的判断永远是对的。", "answer": False, "explanation": "AI 也会出错，要由人来核对。"},
    ],
}, ensure_ascii=False)

CODELAB_JSON = json.dumps({
    "title": "for 循环练习", "goal": "用 for 循环打印 1 到 5 的平方。",
    "starterCode": "# 把下面补完整\nfor i in range(1, 6):\n    print(???)\n",
    "solution": "for i in range(1, 6):\n    print(i * i)\n",
    "expectedOutput": "1\n4\n9\n16\n25\n",
    "checkCode": "", "hints": ["i 的平方就是 i 乘 i", "print(i * i)"], "successMessage": "漂亮！", "packages": [],
}, ensure_ascii=False)

# 神经元加权求和（设计稿 Code 屏）：3 个测试，起始代码漏了偏置 b，第 3 个会失败
CODELAB_NEURON = json.dumps({
    "title": "加权求和", "goal": "补全 `weighted_sum`，让它返回 w·x + b。三个测试全部通过即完成。",
    "starterCode": "def weighted_sum(x, w, b):\n    total = 0\n    for xi, wi in zip(x, w):\n        total += xi * wi\n    return total  # 还差一步？\n\nx = [1.0, 0.5, 2.0]\nw = [0.2, -0.4, 0.3]\nprint(weighted_sum(x, w, 0.5))\n",
    "solution": "def weighted_sum(x, w, b):\n    total = 0\n    for xi, wi in zip(x, w):\n        total += xi * wi\n    return total + b\n",
    "expectedOutput": "",
    "checkCode": "# 没有偏置\nassert abs(weighted_sum([1, 0.5, 2], [0.2, -0.4, 0.3], 0) - 0.6) < 1e-9\n# 全零输入\nassert weighted_sum([0, 0, 0], [0.2, -0.4, 0.3], 0) == 0\n# 带偏置 b = 0.5\nassert abs(weighted_sum([1, 0.5, 2], [0.2, -0.4, 0.3], 0.5) - 1.1) < 1e-9, 'b 还没加进去'\n",
    "hints": ["公式里除了 w·x 还有一项", "return total + b"], "successMessage": "三个测试全过，这就是神经元的第一步。", "packages": [],
}, ensure_ascii=False)

# 上课绘本（设计稿 Story 屏，计算机视觉）
STORY_VISION = json.dumps({
    "title": "小机认水果", "characters": "a small white round robot named Xiaoji, a boy Lele, a kind shopkeeper", "style": "watercolor",
    "pages": [
        {"text": "乐乐来到水果店。小机也摇摇晃晃跟着来。桌上有苹果、香蕉和橙子。小机会认识它们吗？", "scene": "fruit shop"},
        {"text": "小机看过好多好多苹果的照片。红红的，圆圆的，上面有个小把儿。", "scene": "photos of apples"},
        {"text": "小机眨眨眼睛：“这个红红圆圆的，是苹果！”乐乐拍手说：“答对啦！”", "scene": "robot points at apple"},
        {"text": "老板拿来一个青苹果。小机愣住了：“绿绿的……是橙子吗？”", "scene": "green apple"},
        {"text": "乐乐笑了：“多看几张青苹果的照片，你就认得啦！”", "scene": "learning more photos"},
    ],
    "takeaway": "机器靠看很多很多照片，学会认东西。",
}, ensure_ascii=False)

STORY_JSON = json.dumps({
    "title": "小猫咪咪排玩具", "characters": "a small orange cat named Mimi", "style": "watercolor",
    "pages": [{"text": f"第 {i} 页：咪咪在整理玩具……", "scene": f"scene {i}"} for i in range(1, 6)],
    "takeaway": "排好序，找东西更快。",
}, ensure_ascii=False)

MATERIAL_JSON = json.dumps({
    "title": "决策树课件", "subtitle": "用一连串“是/否”问题完成分类",
    "sections": [
        {"heading": "学习目标", "bullets": ["知道决策树是什么", "认识根、分支和叶子", "会按问题路径做分类"], "notes": "先让学生猜“我心里想的动物”，引出“问问题”的思路"},
        {"heading": "什么是决策树", "bullets": ["一连串是/否问题", "每个问题是一个节点", "最后到达叶子就是答案"], "notes": ""},
        {"heading": "动手画一棵", "bullets": ["选一个分类任务", "想 3 个问题", "画出来并试着分类"], "notes": "分组，每组画一棵"},
    ],
}, ensure_ascii=False)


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
    css = "".join(f"/* 草稿 {i:02d}：柱子、说明条、按钮的样式先占个位 */\n" for i in range(150))
    js = "".join(f"// 草稿 {i:02d}：每一步比较、交换、重画都在这里安排\n" for i in range(190))
    html = html.replace("</style>", "\n" + css + "</style>", 1)
    at = html.rfind("</script>")
    return html[:at] + "\n" + js + html[at:]


async def fake_stream_generate(**kw):
    """动画生成器走流式：把内置 HTML 切成小段，在 seconds × SLOW 内均匀吐完（真实生成器据此汇报 writing 进度）。"""
    text, seconds = CURRENT.get()
    text = _padded_animation(text)
    size = 200
    n = max(1, (len(text) + size - 1) // size)
    for k in range(n):
        await asyncio.sleep(seconds * SLOW / n)
        yield text[k * size : (k + 1) * size]


llm.generate_text = fake_generate
llm.stream_generate = fake_stream_generate
canned(animation.AnimationGenerator, ANIMATION_HTML, 30)
def _in_lesson(args) -> bool:
    return "·" in (args.get("title") or "")  # lesson_reply 给的标题是"知识点·步骤名"


canned(quiz.QuizGenerator, lambda a: LESSON_QUIZ_CAN if a.get("topic_id") == "ai-can-cannot" else (LESSON_QUIZ if _in_lesson(a) else QUIZ_JSON), 8)
canned(codelab.CodelabGenerator, lambda a: CODELAB_NEURON if a.get("topic_id") == "neuron" else CODELAB_JSON, 6)
canned(storybook.StorybookGenerator, lambda a: STORY_VISION if a.get("topic_id") == "vision" else STORY_JSON, 6)
canned(material.MaterialGenerator, MATERIAL_JSON, 10)


STORY_IMG = ROOT / "design" / "assets" / "story-1.jpg"


async def fake_img(prompt, out, **kw):
    await asyncio.sleep(4 * SLOW)
    from PIL import Image, ImageDraw

    if "fruit shop" in prompt and STORY_IMG.exists():  # 设计稿里的那张示例图
        import shutil

        shutil.copyfile(STORY_IMG, out)
        return True

    im = Image.new("RGB", (768, 768), "#ffefe0")
    ImageDraw.Draw(im).ellipse((234, 234, 534, 534), fill="#f5ae39")
    im.save(out, "JPEG")
    return True


async def fake_tts(text, out, **kw):
    await asyncio.sleep(5 * SLOW)
    return False


storybook._gen_image = fake_img
storybook._gen_tts = fake_tts

# ---------------------------------------------------------------- 语音：不加载 funasr、不调 OpenAI TTS
from app.speech import asr, tts  # noqa: E402

asr.preload = lambda: None
asr._model = object()  # status 显示 ready


async def fake_transcribe(audio, suffix=".webm"):
    await asyncio.sleep(0.8 * SLOW)
    return {"text": "我想听一个关于排序的故事", "duration": 3.2, "language": "zh"}


asr.transcribe = fake_transcribe


async def fake_segment(seg, text, sem):
    """用 ffmpeg 合成一段 0.4 s/字的 440 Hz 提示音当假语音（没有 ffmpeg 就发空字节）。"""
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

if __name__ == "__main__":
    import uvicorn

    from app.main import app

    # health 带 mock 标记，record_demo 复用已起服务时据此核对 --backend；插到最前面才能盖过原路由
    @app.get("/api/health")
    def mock_health():
        return {"ok": True, "mock": True}

    app.router.routes.insert(0, app.router.routes.pop())

    print(f"mock backend on :{ARGS.port}  db={os.environ['DATABASE_URL']}  slow={SLOW}")
    uvicorn.run(app, host="127.0.0.1", port=ARGS.port)
