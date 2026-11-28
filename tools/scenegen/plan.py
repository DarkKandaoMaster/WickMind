"""第 1 步 策划：一课 → 场景课草稿（data/scenegen/<tb>/<lesson>/plan.json）。

读课名、映射知识点、本学段讲义、教材页文字 → gpt-6.2-astra 产出：构图、插画主体、入口文字、活动、讲义卡片、
小游戏配置、台词、贴纸。坐标不让模型写：按构图模板的槽位（obj1 / obj2 / b1～b4）由 assemble 填。
缓存：输入（上下文 + 提示词 + 模型 + 版本号）没变就跳过。
"""

from __future__ import annotations

import re
from pathlib import Path

import layouts
from common import (
    PACK_DIR, PLANNER_MODEL, ROOT, RUN, is_low, lesson_pages, lesson_work, light_pack, read_json, respond_json, sha,
    style_of, textbook_pages_text, write_json,
)

from app.agent import games as games_mod  # noqa: E402  (common 先把 backend 加进 sys.path)

VERSION = 4
ACT_ID = {"notes": "learn", "animation": "anim", "play": "play", "story": "story", "quiz": "quiz", "code": "code"}
CARD_LIMIT = {"kid": 60, "teen": 120, "low": 40}     # low = 小学低年级（p1）
LINE_LIMIT = {"kid": 70, "teen": 90, "low": 50}
# p1 小游戏要小：各模板的"件数"上限（validate_config 的下限照旧）
LOW_GAME = {
    "classify": ("cards", 6), "sequence": ("steps", 4), "pair-match": ("pairs", 3), "path-pick": ("nodes", 5),
    "sort-swap": ("items", 5),
}
LOW_TEXT = 8          # p1 小游戏卡片 / 步骤 / 配对每项文字上限（字）


def tier(style: str, profile_id: str) -> str:
    """卡片 / 台词长度档：low（p1）/ kid / teen。"""
    return "low" if style == "kid" and is_low(profile_id) else style
_GAMES_DIR = ROOT / "backend" / "app" / "agent" / "templates" / "generators" / "games"
_EXAMPLE = PACK_DIR / "scenes" / "ys-xxkj-g5" / "lessons" / "u5-4.yaml"


def game_schemas() -> str:
    out = []
    for g in games_mod.GAMES:
        head = (_GAMES_DIR / f"{g}.html").read_text(encoding="utf-8")
        m = re.search(r"<!--(.*?)-->", head, re.S)
        out.append(f"### {g}\n{(m.group(1).strip() if m else '')}")
    return "\n\n".join(out)


GAME_USE = {
    "sort-swap": "冒泡排序：每次比较相邻两个，学生决定换不换（只适合冒泡排序本身）",
    "classify": "把 6～10 张卡片拖进 2～4 个篮子（分类、按范围分桶、判断属于哪一类）",
    "sequence": "把 4～7 个步骤卡片排成正确顺序（算法步骤、流程、过程）",
    "pixel-paint": "按编号涂格子 / 看图写编号（像素、图像数字化、编码）",
    "path-pick": "在小地图上点出最短路线（最短路径、搜索、路线规划）",
    "pair-match": "左右连线配对 2～6 对（概念 ↔ 解释，通用）",
    "split-pick": "选一个条件把样本分成两堆，看纯度（决策树、分类特征；teen 为主）",
}


def lesson_context(tb, unit, lesson, profile, pack) -> dict:
    """策划用的上下文（也是缓存键的一部分）。"""
    topics = []
    for tid in lesson.topics:
        t = pack.topic(tid)
        if t is None or not t.visible_to(profile.id):
            continue
        demos = [d.title or d.prebuilt or d.algo for d in pack.demos_for(t, profile.id)]
        labs_dir = PACK_DIR / "labs" / t.id
        topics.append({
            "id": t.id, "title": t.title, "summary": t.summary, "depth": (t.depth or {}).get(profile.id, ""),
            "demos": demos, "has_labs": labs_dir.is_dir() and any(labs_dir.glob("*.yaml")),
            "notes": (pack.notes_markdown(t.id, profile.id) or "")[:6000],
        })
    start, end = lesson_pages(lesson, unit)
    pages = textbook_pages_text(tb, start, end)
    siblings = [f"{ls.number} {ls.title}" + ("（本课）" if ls.id == lesson.id else "") for ls in unit.lessons]
    return {
        "textbook": {"id": tb.id, "label": tb.label(), "title": tb.title, "volume": tb.volume, "grades": tb.grades},
        "unit": {"id": unit.id, "number": unit.number, "title": unit.title, "lessons": siblings},
        "lesson": {"id": lesson.id, "number": lesson.number, "title": lesson.title, "pages": [start, end]},
        "profile": {"id": profile.id, "name": profile.name, "audience": profile.audience, "depth": profile.depth,
                    "tone": profile.tone, "modalities": profile.modalities, "style": style_of(profile)},
        "topics": topics,
        "textbook_pages": pages,
    }


LOW_RULES = f"""
## 小学低年级（1～3 年级，6～9 岁）特别要求（比上面的通用要求更严）
- 字更少：讲义卡片 3～4 张，正文每张 ≤{CARD_LIMIT['low']} 字，一句话不超过 15 个字；台词每条 ≤{LINE_LIMIT['low']} 字。
- 句子短、口语化，**多用比喻和身边的事**（"像……一样"），讲"是什么"和"身边的例子"，不讲原理，不出现专业术语
  （必须用的词先用一句大白话解释）；不出现英文缩写、公式、代码。
- 台词像和小朋友面对面聊天："我们一起来看看吧！""你发现了吗？"
- 小游戏更简单：首选 classify（2 个篮子、6 张卡）、pair-match（2～3 对）、sequence（4 步）；path-pick 最多 5 个地点；
  pixel-paint 最多 5×5、2 种颜色；不要用 split-pick；卡片 / 步骤 / 配对每项文字 ≤{LOW_TEXT} 字，最好配 emoji。
- 必须有 story（听故事），绘本是这个学段最重要的入口之一。
"""


def instructions(style: str, low: bool = False) -> str:
    example = _EXAMPLE.read_text(encoding="utf-8") if _EXAMPLE.is_file() else ""
    lim, line = CARD_LIMIT["low" if low else style], LINE_LIMIT["low" if low else style]
    kid = style == "kid"
    return f"""你是 WickMind 游戏版的关卡策划。WickMind 是 K12 人工智能 / 信息科技学习助教，现在做成"闯关游戏"：
一本教材的一课 = 一关 = 一张整屏场景插画，画面里的物件（告示牌、黑板、海报、屏幕……）和漂浮气泡是入口，点开做活动；
左下角站着吉祥物"小灯"（一盏会说话的小油灯），进场说开场白，做完核心活动领星星过关。

你的任务：为给定的一课写出场景课草稿（JSON）。画风：{style}（{"小学童趣插画：肥皂泡气泡、圆润可爱" if kid else "初高中成熟扁平插画：玻璃药丸入口、克制"}）。

## 内容原则（最重要）
- 知识只能来自给你的「教材页文字」和「本学段讲义」，**科学准确**，不能编造教材里没有的事实（页码、出版信息、人名、数据都不要编）。
- 紧扣**这一课**的内容（同一单元的其它课讲别的，看「单元里的课」区分开）：教材这课讲"找最大数"就讲找最大数，讲"从大到小排序"就别写成从小到大。
- 面向：{"小学生，句子短、口语、具体，像好朋友聊天，可以用一两个语气词，不要说教" if kid else "中学生，准确、清楚、友好，像学长学姐讲解，术语要对，不要幼儿腔"}。
- 文字里不要出现知识点 id、学段名；不用 emoji（小游戏卡片的 emoji 字段除外）；不用 Markdown（讲义卡片正文只许用 **加粗**）。

## 构图（选一个 layout，坐标由程序按构图固定）
{layouts.describe_for_planner(style)}
- `image_subject`：英文，描述这课场景的**中间主体**和环境（谁在哪儿做什么，和本课内容有关的有趣画面），40～80 词；
  不要描述告示牌 / 黑板 / 屏幕的位置（程序会加），画面里**不能有文字、数字、字母、图表**；主体放在画面中间。
- `scene`：中文一句话说明这张场景画的是什么、和本课什么关系（给人审看）。

## 活动（activities，顺序 = 推荐顺序）
每个活动：{{"kind", "slot", "label", "sub", ...}}。slot 取 obj1 / obj2 / b1 / b2 / b3 / b4，每个槽位只用一次；**obj1、obj2 两个物件都要用上**（画面里的物件都是入口）：有 animation 就放 obj2，没有就把 play 或 quiz 放 obj2；
label = 入口大字（2～4 字，如"讲一讲""看动画""玩一玩""听故事""考考你"{"" if kid else "；teen 可用\"原理板\"\"看演示\"\"动手做\"\"测一测\""}），sub = 入口小字（4～10 字，具体到本课，如"大的往后冒"）。
- `notes`（必有，放 obj1）：讲义卡片 `cards` 3～5 张：{{"title": 标题≤12字, "text": 正文≤{lim}字（只许 **加粗** 关键词）, "visual": ..., "say": 可省}}。
  visual 只能是：{{"kind":"chips","values":[1～8 个整数]}}（一排高矮不同的数字条，适合比较大小 / 排序 / 一组数）、
  {{"kind":"bubble-demo","values":[3～6 个整数]}}（可单步的冒泡比较演示，**只用于冒泡排序**）、
  {{"kind":"image","prompt":"英文插图描述，无文字"}}（一张小插图，整课最多 1 张）、或 null。
  卡片从本学段讲义 + 教材这课的内容压缩而来：第一张引出问题，中间讲方法 / 步骤（可以带一个小例子），最后一张"动手试试"或小结。
  say = 朗读文字（纯文本；正文里有"点下一步"之类只适合看的话时才写 say，否则省略，程序用 标题 + 正文）。
- `animation`（放 obj2）：只有「知识点」里列了 demos 的才可以放，并且**演示内容要和这课相符**（演示讲冒泡排序，而这课讲找最大数 / 选择排序 / 桶排序，就**不要**放）。
- `play`（必有，一般放气泡）：从小游戏模板里选最贴合本课的一个，写 `template` 和 `config`（按下面 schema，**不要写 style**，程序加）。
  config 里写 title（≤10 字）、intro（规则台词，1～2 句，小灯念）、praise（2～3 句夸奖）、hints（1～2 句提示）；内容必须是本课知识，答案正确。
{"- `story`（kid 必有，放气泡）：写 `story_brief`：中文 2～3 句，说这本绘本用什么主角、什么身边的情境讲明白本课的什么（5 页）。" if kid else "- teen 不放 story。"}
- `quiz`（必有，放气泡）：`count` = {"3" if kid else "5"}。
- `code`：{"不放。" if kid else "只有知识点 has_labs 为 true 才放。"}
- 核心活动（必须做完才过关）程序自动定：notes / animation / play / quiz。

小游戏模板（选择参考）：
{chr(10).join(f"- {k}：{v}" for k, v in GAME_USE.items())}

模板配置 schema：
{game_schemas()}

## 台词（小灯说，会预先合成配音，要能读出来：不要括号注释、不要符号、数字写阿拉伯数字即可）
- `intro`：开场白，1～2 句、≤{line} 字：用场景里的画面引出本课问题，并指引先去 obj1 那个物件（用画面里的名字，如"告示牌""海报""原理板"）。
- `why_hint`：点小灯时的提示，≤{line} 字：{"\"有不懂的就按住黄色按钮问我，比如：……？\"" if kid else "\"点我可以直接语音提问，比如：……？\""}，举一个和本课相关的好问题。
- `summary`：过关页一句话小结，≤{line} 字，说清本课学会了什么。
- `sticker`：{{"id": 英文小写连字符, "title": 中文 ≤6 字，如"排序小能手"}}。

{LOW_RULES if low else ""}
## 参考样板（第19课，已人审，学它的口吻、卡片写法、入口文字）
```yaml
{example}
```

## 输出（只输出一个 JSON 对象，不要围栏、不要解释）
{{"layout": "...", "scene": "...", "image_subject": "...", "intro": "...", "why_hint": "...", "summary": "...",
 "sticker": {{"id": "...", "title": "..."}},
 "activities": [{{"kind": "notes", "slot": "obj1", "label": "...", "sub": "...", "cards": [...]}},
                {{"kind": "play", "slot": "b2", "label": "...", "sub": "...", "template": "...", "config": {{...}}}}, ...]}}
"""


def user_prompt(ctx: dict) -> str:
    tb, unit, ls, pf = ctx["textbook"], ctx["unit"], ctx["lesson"], ctx["profile"]
    lines = [
        f"# 这一课\n教材：{tb['label']}《{tb['title']}》（{tb['volume']}）",
        f"单元：{unit['number']} {unit['title']}；单元里的课：{'、'.join(unit['lessons'])}",
        f"本课：{ls['number']} {ls['title']}（教材第 {ls['pages'][0]}～{ls['pages'][1]} 页）",
        f"学段：{pf['name']}（{pf['audience']}）；画风 {pf['style']}；开放的模态：{', '.join(pf['modalities'])}",
        "\n# 知识点（这一课映射的）",
    ]
    for t in ctx["topics"]:
        lines.append(f"## {t['title']}（id {t['id']}，本学段深度：{t['depth'] or '—'}）\n摘要：{t['summary']}")
        lines.append(f"demos：{t['demos'] or '无'}；has_labs：{t['has_labs']}")
        lines.append(f"### 本学段讲义\n{t['notes'] or '（无）'}")
    lines.append("\n# 教材页文字（pdftotext 抽取，版面可能错乱；右侧栏常是给老师的教学建议，可参考）")
    lines.append(ctx["textbook_pages"] or "（没有教材文字）")
    return "\n".join(lines)


def check_plan(plan: dict, ctx: dict) -> list[str]:
    errs: list[str] = []
    style = ctx["profile"]["style"]
    tr = tier(style, ctx["profile"]["id"])
    if not isinstance(plan, dict):
        return ["顶层应是 JSON 对象"]
    lay = layouts.LAYOUTS.get(plan.get("layout"))
    if not lay or lay["style"] != style:
        errs.append(f"layout 只能是 {list(layouts.layouts_for(style))}")
    for k in ("scene", "image_subject", "intro", "why_hint", "summary"):
        if not isinstance(plan.get(k), str) or not plan[k].strip():
            errs.append(f"缺 {k}")
    for k in ("intro", "why_hint", "summary"):
        if isinstance(plan.get(k), str) and len(plan[k]) > LINE_LIMIT[tr] + 10:
            errs.append(f"{k} 太长（{len(plan[k])} 字，上限 {LINE_LIMIT[tr]}）")
    if isinstance(plan.get("image_subject"), str) and re.search(r"[一-鿿]", plan["image_subject"]):
        errs.append("image_subject 要用英文")
    st = plan.get("sticker")
    if not isinstance(st, dict) or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", str(st.get("id", ""))) or not st.get("title"):
        errs.append("sticker 要 {id: 英文小写连字符, title: 中文}")
    elif len(st["title"]) > 8:
        errs.append("sticker.title 太长")
    acts = plan.get("activities")
    if not isinstance(acts, list) or not acts:
        return errs + ["缺 activities"]
    topics = {t["id"]: t for t in ctx["topics"]}
    first = ctx["topics"][0] if ctx["topics"] else None
    kinds, slots = [], []
    allowed_slots = set((lay or {}).get("objects", {})) | {"b1", "b2", "b3", "b4"}
    for i, a in enumerate(acts, 1):
        if not isinstance(a, dict):
            errs.append(f"第 {i} 个活动不是对象")
            continue
        k = a.get("kind")
        w = f"活动 {k or i}"
        if k not in ACT_ID:
            errs.append(f"{w}：kind 只能是 {list(ACT_ID)}")
            continue
        kinds.append(k)
        if a.get("slot") not in allowed_slots:
            errs.append(f"{w}：slot 只能是 {sorted(allowed_slots)}")
        slots.append(a.get("slot"))
        if not a.get("label") or len(str(a.get("label"))) > 5:
            errs.append(f"{w}：label 要 2～4 字")
        if not a.get("sub") or len(str(a.get("sub"))) > 12:
            errs.append(f"{w}：sub 要 4～10 字")
        tid = a.get("topic") or (first or {}).get("id")
        if a.get("topic") and a["topic"] not in topics:
            errs.append(f"{w}：topic 只能是 {list(topics)}")
        t = topics.get(tid)
        if k == "notes":
            if a.get("slot") != "obj1":
                errs.append("notes 要放 obj1")
            cards = a.get("cards")
            hi = 4 if tr == "low" else 5
            if not isinstance(cards, list) or not 3 <= len(cards) <= hi:
                errs.append(f"notes 要 3～{hi} 张 cards")
                cards = []
            n_img = 0
            for j, c in enumerate(cards, 1):
                if not isinstance(c, dict) or not c.get("title") or not c.get("text"):
                    errs.append(f"第 {j} 张卡片要 title 和 text")
                    continue
                plain = re.sub(r"\*\*(.+?)\*\*", r"\1", c["text"])
                if len(plain) > CARD_LIMIT[tr]:
                    errs.append(f"第 {j} 张卡片正文 {len(plain)} 字，超过 {CARD_LIMIT[tr]}")
                if len(c["title"]) > 14:
                    errs.append(f"第 {j} 张卡片标题太长")
                if re.search(r"(?<!\*)\*(?!\*)|`|#|<|\[", c["text"]):
                    errs.append(f"第 {j} 张卡片正文只能用 **加粗**")
                v = c.get("visual")
                if v is None:
                    continue
                vk = v.get("kind") if isinstance(v, dict) else None
                if vk in ("chips", "bubble-demo"):
                    vals = v.get("values")
                    if not isinstance(vals, list) or not all(type(x) is int for x in vals) or not 1 <= len(vals) <= 8:
                        errs.append(f"第 {j} 张卡片 {vk} 要 1～8 个整数")
                    if vk == "bubble-demo" and isinstance(vals, list) and not 3 <= len(vals) <= 6:
                        errs.append(f"第 {j} 张卡片 bubble-demo 要 3～6 个数")
                elif vk == "image":
                    n_img += 1
                    if not isinstance(v.get("prompt"), str) or re.search(r"[一-鿿]", v["prompt"]):
                        errs.append(f"第 {j} 张卡片 image 要英文 prompt")
                else:
                    errs.append(f"第 {j} 张卡片 visual.kind 只能是 chips / bubble-demo / image 或 null")
            if n_img > 1:
                errs.append("整课最多 1 张 image 卡片")
        elif k == "animation":
            if not t or not t["demos"]:
                errs.append("这课的知识点没有 demos，不能放 animation")
        elif k == "play":
            tmpl = a.get("template")
            cfg = a.get("config")
            if tmpl not in games_mod.GAMES or not isinstance(cfg, dict):
                errs.append(f"play 要 template（{list(games_mod.GAMES)}）和 config")
            else:
                cfg = {**cfg, "style": style}
                p = games_mod.validate_config(tmpl, cfg)
                if p:
                    errs.append(f"play 配置不合法：{'；'.join(p)}")
                for f in ("intro",):
                    if not str(cfg.get(f) or "").strip():
                        errs.append("play.config 要写 intro")
                if len(cfg.get("praise") or []) < 2 or len(cfg.get("hints") or []) < 1:
                    errs.append("play.config 要 2～3 句 praise、1～2 句 hints")
                if tr == "low":
                    errs += low_game_problems(tmpl, cfg)
        elif k == "story":
            if style != "kid":
                errs.append("teen 不放 story")
            if not str(a.get("story_brief") or "").strip():
                errs.append("story 要写 story_brief")
        elif k == "quiz":
            if a.get("count") not in (3, 4, 5):
                errs.append("quiz 的 count 要 3～5")
        elif k == "code":
            if not t or not t["has_labs"]:
                errs.append("知识点没有编程题，不能放 code")
    dup = {x for x in kinds if kinds.count(x) > 1}
    if dup:
        errs.append(f"每种活动只放一个：{sorted(dup)} 重复")
    dslot = {x for x in slots if slots.count(x) > 1}
    if dslot:
        errs.append(f"槽位重复：{sorted(dslot)}")
    if lay and "obj2" in lay["objects"] and "obj2" not in slots:
        errs.append("obj2 也要放一个活动（没有 animation 就放 play 或 quiz）")
    for need in ("notes", "play", "quiz") + (("story",) if style == "kid" else ()):
        if need not in kinds:
            errs.append(f"缺 {need} 活动")
    return errs


def low_game_problems(tmpl: str, cfg: dict) -> list[str]:
    """小学低年级的小游戏要小、字要少。"""
    out = []
    if tmpl == "split-pick":
        out.append("小学低年级不用 split-pick（换 classify / pair-match / sequence）")
    if tmpl in LOW_GAME:
        field, mx = LOW_GAME[tmpl]
        n = len(cfg.get(field) or [])
        if n > mx:
            out.append(f"小学低年级的 {tmpl} 最多 {mx} 个 {field}（现在 {n} 个）")
    if tmpl == "classify" and len(cfg.get("baskets") or []) > 2:
        out.append("小学低年级的 classify 只用 2 个篮子")
    if tmpl == "pixel-paint":
        px = cfg.get("pixels") or []
        if len(px) > 5 or int(cfg.get("levels") or 2) > 2:
            out.append("小学低年级的 pixel-paint 最多 5×5、levels 2")
    texts = []
    for f in ("cards", "steps"):
        texts += [str(x.get("text", "")) for x in cfg.get(f) or [] if isinstance(x, dict)]
    for x in cfg.get("pairs") or []:
        if isinstance(x, dict):
            texts += [str(x.get("left", "")), str(x.get("right", ""))]
    long = [t for t in texts if len(t) > LOW_TEXT + 2]
    if long:
        out.append(f"小学低年级的小游戏每项文字 ≤{LOW_TEXT} 字：{long[:3]}")
    return out


async def plan_lesson(tb, unit, lesson, *, force: bool = False) -> dict | None:
    pack = light_pack()
    profile = pack.profile(tb.profile)
    if not lesson.topics:
        RUN.note("plan", f"{lesson.id} 暂未收录（没有知识点），跳过")
        RUN.mark(tb.id, lesson.id, "plan", "skip：暂未收录")
        return None
    ctx = lesson_context(tb, unit, lesson, profile, pack)
    style = ctx["profile"]["style"]
    instr = instructions(style, low=tier(style, profile.id) == "low")
    user = user_prompt(ctx)
    key = sha(VERSION, PLANNER_MODEL, instr, user)
    out = lesson_work(tb.id, lesson.id) / "plan.json"
    old = read_json(out, {})
    # 粘性缓存：已有策划就用（后面的插画 / 绘本 / 配音都以它为准，提示词改动不会悄悄触发整课重做）；要重做用 --force
    if not force and old.get("plan"):
        same = old.get("input_hash") == key
        RUN.note("plan", f"{lesson.id} 已有策划，跳过" + ("" if same else "（输入 / 提示词有变化，要按新规则重做用 --force）"))
        RUN.mark(tb.id, lesson.id, "plan", "cached")
        return old
    RUN.note("plan", f"{lesson.id} 策划中（{PLANNER_MODEL}）", title=lesson.title)
    plan = await respond_json(PLANNER_MODEL, instr, user, kind="plan", check=lambda p: check_plan(p, ctx))
    data = {
        "input_hash": key, "version": VERSION, "textbook": tb.id, "unit": unit.id, "lesson": lesson.id,
        "profile": profile.id, "style": style, "topics": [t["id"] for t in ctx["topics"]],
        "lesson_title": f"{lesson.number} {lesson.title}", "plan": plan,
    }
    write_json(out, data)
    RUN.note("plan", f"{lesson.id} 完成", layout=plan.get("layout"),
             acts=",".join(f"{a['kind']}@{a['slot']}" for a in plan["activities"]))
    RUN.mark(tb.id, lesson.id, "plan", "ok")
    return data


def load_plan(tb_id: str, lesson_id: str) -> dict | None:
    d = read_json(lesson_work(tb_id, lesson_id) / "plan.json")
    return d if d and d.get("plan") else None


def plan_path(tb_id: str, lesson_id: str) -> Path:
    return lesson_work(tb_id, lesson_id) / "plan.json"
