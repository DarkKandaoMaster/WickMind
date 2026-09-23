"""离线 mock 后端：复用真实 app（路由 / 数据库 / 模板），只把模型调用换成假的。

用途：没有网络 / 没有 API 额度时验证前端与演示 UI。会话与消息写到 data/wickmind-mock.db（SQLite）。
- 对话：按关键词回固定文案并触发对应生成器（"动画" / "考考我" / "编程" / "故事" / "PPT"），逐字流式；
  上课会话（系统提示里有"【上课】"）按"当前步骤"走：讲一讲 → 讲解文字；看动画 / 听故事 / 写代码 / 练习 → 一句话 + 调对应生成器；
  小结（学生消息以"【小结】"开头）→ 小结文字；
- 检索：用索引里的分块做词面匹配，不调 embedding；
- 生成器：不调模型，返回内置的示例配置；sleep 模拟真实耗时（可用 --fast 缩短），绘本逐页汇报进度。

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
    ("动画", "create_animation", "好，我来做一个**冒泡排序**的动画，做好会出现在右边 →",
     {"topic_id": "sorting", "title": "冒泡排序动画", "concept_overview": "相邻比较交换", "key_points": ["相邻比较", "大的往后冒"], "design_idea": "柱状图"}),
    ("考", "create_quiz", "来，试试这几道题：", {"topic_id": "sorting", "title": "排序小测", "focus": "冒泡排序", "count": 4}),
    ("编程", "create_codelab", "我们动手写一段代码试试：", {"topic_id": "control-flow", "title": "for 循环练习", "task": "用 for 循环打印 1 到 5 的平方", "focus": "range 与循环变量"}),
    ("故事", "create_storybook", "好呀！我来画一本《小猫咪咪排玩具》📖", {"topic_id": "sorting", "title": "小猫咪咪排玩具", "lesson": "排序", "pages": 5}),
    ("PPT", "create_material", "我把决策树整理成课件：", {"topic_id": "decision-tree", "title": "决策树课件", "format": "pptx", "scope": "入门"}),
]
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
        return f"好，我们来{label}！做好会出现在右边 →", (tool, args)
    if kind == "summary":
        return "练习做完啦，小灯马上给这节课做个小结～你有什么想问的也可以直接问我。", None
    return None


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
    lesson = lesson_reply(kw.get("instructions") or "", last, tools)
    if lesson is not None:
        text, call = lesson
    else:
        text, call = KICKOFF if not tools else ANSWER, None
        if tools and "代码" in last and "编程" not in last:
            text = CODE_ANSWER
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

CODELAB_JSON = json.dumps({
    "title": "for 循环练习", "goal": "用 for 循环打印 1 到 5 的平方。",
    "starterCode": "# 把下面补完整\nfor i in range(1, 6):\n    print(???)\n",
    "solution": "for i in range(1, 6):\n    print(i * i)\n",
    "expectedOutput": "1\n4\n9\n16\n25\n",
    "checkCode": "", "hints": ["i 的平方就是 i 乘 i", "print(i * i)"], "successMessage": "漂亮！", "packages": [],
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


# 所有生成器共用同一个 llm 模块，所以用 contextvar 标记"当前是哪个生成器在跑"，generate_text 按它返回内置内容
CURRENT: contextvars.ContextVar[tuple[str, float]] = contextvars.ContextVar("current_gen")


def canned(cls, text: str, seconds: float):
    orig = cls.run

    async def run(self, args, ctx):
        CURRENT.set((text, seconds))
        return await orig(self, args, ctx)

    cls.run = run


async def fake_generate(**kw):
    text, seconds = CURRENT.get()
    await asyncio.sleep(seconds * SLOW)
    return text


llm.generate_text = fake_generate
canned(animation.AnimationGenerator, ANIMATION_HTML, 30)
canned(quiz.QuizGenerator, QUIZ_JSON, 8)
canned(codelab.CodelabGenerator, CODELAB_JSON, 6)
canned(storybook.StorybookGenerator, STORY_JSON, 6)
canned(material.MaterialGenerator, MATERIAL_JSON, 10)


async def fake_img(prompt, out, **kw):
    await asyncio.sleep(4 * SLOW)
    from PIL import Image, ImageDraw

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
