"""第 3 步 题库：每课自己的题（带 lessons）+ 每个（知识点，学段）的通用题（不带 lessons）。

两种题（都写在 quiz_bank/<topic>.yaml 末尾本学段那一段 `sg-<topic>-<profile>-NN` 里，带 `profiles: [<profile>]`）：
- **本课题**（教材流水线的 quiz 步骤）：每课按本课教材页 + 本学段讲义出 kid 4 / teen 5 道，写 `lessons: ["<教材>/<课>"]`，
  存进这课"考考你"用的那个知识点的题库（场景里 quiz 活动的 topic，缺省 = 本课第一个知识点）。
  缓存按课判断：这课已有 ≥ 3 道本课题就跳过；不够就补差额（已有的算数，不重出）。--force = 重出这课的流水线题（手写题不动）。
- **通用题**（`--quiz-all` / `--quiz-topics`）：不依赖教材，只按本学段讲义（docs/<topic>.md 的 `## <profile>` 小节）出，
  不写 lessons；保证每个（知识点，学段）至少 8 道（本学段可见、不带 lessons 的题都算，含手写的）。--force = 重出流水线的通用题。
后端抽题顺序：本课题 → 通用题 → 同知识点别的课的题（quizbank.pick_for_lesson）。

- 出题：gpt-6.2-astra；规则校验：app.agent.quizbank.validate_item（严格模式）+ 本脚本的长度 / 选项检查，不合格贴回去重写。
- 交叉核对：gpt-6-luna 不看答案独立作答（选项 / 配对 / 步骤打乱给它），和标准答案不一致的题丢掉（记日志）。
- 写入：只动本学段 sg- 段（文件末尾带标记行），手写条目的文字和格式一个字不动；同一文件几个学段各一段。
  写之前重新读文件、同步写完（asyncio 里不会和别的写交错），题号 = 本段最大号 + 1（已有题号不变）。最后跑 scripts.verify_bank。
"""

from __future__ import annotations

import asyncio
import random
import re
import subprocess
import sys

import yaml

from common import (
    BACKEND, CHECK_MODEL, GEN_MARK, PACK_DIR, PACK_ID, PLANNER_MODEL, RUN, WORK, Fatal, FlowList, dump_yaml, is_generated,
    is_low, lesson_pages, light_pack, read_json, respond_json, sha, style_of, textbook_pages_text, write_json, write_text,
)

from app.agent import quizbank  # noqa: E402

VERSION = 3
GENERAL_MIN = 8                       # 每个（知识点，学段）至少这么多通用题
LESSON_MIN = 3                        # 每课至少这么多本课题（不够就补到 LESSON_TARGET）
LESSON_TARGET = {"kid": 4, "teen": 5}
BACKEND_KNOWS_LESSONS = "lessons" in getattr(quizbank, "_COMMON", set())


def lesson_key(tb_id: str, lesson_id: str) -> str:
    return f"{tb_id}/{lesson_id}"


# ---------------------------------------------------------------- 题库文件读写
def _bank_path(topic_id: str):
    return PACK_DIR / "quiz_bank" / f"{topic_id}.yaml"


def _read_bank(topic_id: str) -> tuple[list[dict], str]:
    p = _bank_path(topic_id)
    if not p.is_file():
        return [], ""
    text = p.read_text(encoding="utf-8")
    data = yaml.safe_load(text) or {}
    header = "".join(line for line in text.splitlines(keepends=True)[:3] if line.startswith("#"))
    return list(data.get("items") or []), header


def _prefix(topic_id: str, profile_id: str) -> str:
    return f"sg-{topic_id}-{profile_id}-"


def _visible(items: list[dict], profile_id: str) -> list[dict]:
    return [it for it in items if not it.get("profiles") or profile_id in it["profiles"]]


def general_items(topic_id: str, profile_id: str) -> list[dict]:
    """本学段可见、不带 lessons 的题（手写的也算）。"""
    items, _ = _read_bank(topic_id)
    return [it for it in _visible(items, profile_id) if not it.get("lessons")]


def lesson_items(topic_id: str, profile_id: str, key: str) -> list[dict]:
    items, _ = _read_bank(topic_id)
    return [it for it in _visible(items, profile_id) if key in (it.get("lessons") or [])]


def _qtext(it: dict) -> str:
    return str(it.get("question") or it.get("statement") or it.get("prompt") or "")


def _row(iid: str, it: dict, profile_id: str, lessons: list[str] | None) -> dict:
    row = {"id": iid}
    body = {k: v for k, v in it.items() if k not in ("id", "lesson", "lessons", "profiles", "source")}
    row.update(body)
    row["profiles"] = FlowList([profile_id])
    if lessons:
        row["lessons"] = FlowList(lessons)
    row["source"] = "自编"
    if isinstance(row.get("tags"), list):
        row["tags"] = FlowList(row["tags"])
    for f in ("options", "answers", "steps"):
        if isinstance(row.get(f), list):
            row[f] = FlowList(row[f])
    if isinstance(row.get("pairs"), list):
        row["pairs"] = FlowList(FlowList(p) for p in row["pairs"])
    return row


def _validate(row: dict, where: str) -> None:
    raw = dict(row)
    if not BACKEND_KNOWS_LESSONS:
        raw.pop("lessons", None)
    quizbank.validate_item(raw, strict=True, where=where)


def merge_write(topic, profile_id: str, group: str | None, new: list[dict], *, replace: bool) -> list[str]:
    """把新题并进本学段 sg- 段。group = 课 key（本课题）或 None（通用题）；replace = 先去掉本段里这一组的流水线题。
    同步执行（不 await），重新读文件，保证并发的几个协程不会互相覆盖。返回新题 id。"""
    existing, header = _read_bank(topic.id)
    prefix = _prefix(topic.id, profile_id)
    mine = [it for it in existing if str(it.get("id", "")).startswith(prefix)]
    nums = [int(m.group(1)) for it in mine if (m := re.fullmatch(re.escape(prefix) + r"(\d+)", str(it.get("id"))))]
    nxt = max(nums, default=0) + 1

    def in_group(it):
        ls = it.get("lessons") or []
        return (group in ls) if group else not ls

    if replace:
        mine = [it for it in mine if not in_group(it)]
    rows, ids = [], []
    for it in new:
        row = _row(f"{prefix}{nxt:02d}", it, profile_id, [group] if group else None)
        nxt += 1
        _validate(row, f"{topic.id}.yaml")
        rows.append(row)
        ids.append(row["id"])
    # 保持原有题的写法（重新套 FlowList，dump 出来和以前一样）
    kept = [_row(str(it["id"]), it, profile_id, it.get("lessons")) | ({"source": it["source"]} if it.get("source") else {})
            for it in mine]
    write_bank(topic, profile_id, kept + rows, existing, header)
    return ids


def _block_marks(profile_id: str) -> tuple[str, str]:
    return (f"  # --- scenegen {profile_id} 开始（tools/scenegen/quiz.py 自动写入，重跑会整段替换）---",
            f"  # --- scenegen {profile_id} 结束 ---")


def write_bank(topic, profile_id: str, new: list[dict], existing: list[dict], header: str) -> None:
    """把本学段的流水线题写成文件末尾的一段（有标记行，重跑整段替换），手写条目的文字和格式一个字不动。"""
    p = _bank_path(topic.id)
    start, end = _block_marks(profile_id)
    body = dump_yaml(new) if new else ""
    block = start + "\n" + "".join(("  " + ln if ln.strip() else ln) for ln in body.splitlines(keepends=True)) + end + "\n"
    if p.is_file():
        text = p.read_text(encoding="utf-8")
        if start in text and end in text:
            a, b = text.index(start), text.index(end) + len(end)
            text = text[:a].rstrip("\n") + "\n" + text[b:].lstrip("\n")
        text = text.rstrip("\n") + ("\n" if text.rstrip().endswith("items:") else "\n\n") + block
    else:
        head = f"{GEN_MARK}（tools/scenegen/quiz.py）：{topic.title} 题库（schema 见 backend/app/agent/quizbank.py）。\n"
        text = head + f"topic: {topic.id}\nitems:\n" + block
    data = yaml.safe_load(text) or {}
    got = [it.get("id") for it in data.get("items") or []]
    prefix = _prefix(topic.id, profile_id)
    others = [it.get("id") for it in existing if not str(it.get("id", "")).startswith(prefix)]
    if got != others + [it["id"] for it in new]:
        # items 不是文件最后一个键之类的意外：退回整体重写
        RUN.problem("quiz", f"{topic.id}.yaml 段落追加后条目对不上，改为整体重写（手写条目格式会变）")
        text = dump_yaml({"topic": topic.id, "items": [it for it in existing if it.get("id") in others] + new}, header)
    write_text(p, text)


# ---------------------------------------------------------------- 出题
def instructions(style: str, low: bool, mode: str, n: int) -> str:
    kid = style == "kid"
    if low:
        who = ("小学低年级（1～3 年级）：题干 ≤30 字、像和小朋友说话；选项 2～3 个、每个 ≤8 字；"
               "多用身边的事和比喻；不出现专业术语、英文、公式")
        mix = ("题型以 choice 和 truefalse 为主；可以有 1 道 match（2～3 对，每项 ≤8 字）或 1 道 order（3～4 步）；"
               "fill 最多 1 道，而且答案只能是一个数字")
    elif kid:
        who = "小学生：题干短（≤40 字）、生活化、具体，选项 2～3 个、每个 ≤12 字"
        mix = ("choice 单选（约一半）、truefalse 判断（2～3 题）、match 连线（1 题，3～4 对）、order 排序（1～2 题，3～5 步）、"
               "fill 填空（1～2 题，答案是一个数或一个很短的词，answers 列出所有可接受写法）")
    else:
        who = "中学生：题干 ≤80 字，考理解与应用，选项 3～4 个"
        mix = ("choice 单选（约一半）、truefalse 判断（2～3 题）、match 连线（1 题，3～4 对）、order 排序（1～2 题，3～5 步）、"
               "fill 填空（1～2 题，答案是一个数或一个很短的词，answers 列出所有可接受写法）")
    if n < 5:
        mix = "题型尽量不重复（choice / truefalse / match / order / fill 里挑）" + ("；fill 的答案只能是一个数字" if low else "")
    if mode == "lesson":
        scope = ("这组题**专属于给出的这一课**：紧扣「本课教材页文字」讲的内容（例子、活动、结论），学生上完这课就能答；"
                 "不考同单元别的课讲的东西。")
    else:
        scope = ("这组是这个知识点的**通用题**（不针对哪本教材的哪一课）：考本学段讲义里的核心概念、方法和身边的例子，"
                 "不要提教材、课号、页码，不要依赖某本教材里的特定情境。")
    return f"""你是 K12 信息科技 / 人工智能课的命题老师，为闯关游戏的"考考你"出一组练习题（一题一屏、点选作答）。
## 原则
- 知识**只能**来自给你的「本学段讲义」{"和「本课教材页文字」" if mode == "lesson" else ""}，科学准确、答案唯一、无争议；不考死记页码人名。
- {scope}
- 面向{who}。
- 题型：{mix}。
- 模拟题（给一组数问"第一轮后变成什么 / 比较几次 / 最大数是几"）要**自己一步步算对**，在 explanation 里写出过程。
- 选择题选项不要出现"以上都对 / 以上都不对"；判断题陈述要么明确对、要么明确错。
- 不要和「已有的题」重复或换汤不换药。
- explanation 一两句，说清为什么（{"小学生能听懂" if kid else "点出原理"}）。
- 不用 Markdown、不用 emoji、不出现知识点 id 和学段名。

## 字段（只用这些，按题型）
- 公共：id（写 q1、q2……）、type、difficulty（1 基础 / 2 中等 / 3 提高）、tags（[concept] 概念 或 [simulate] 手工模拟，可以都有）、explanation
- choice：question、options（字符串数组）、answer（正确选项下标，从 0 起）
- truefalse：statement、answer（true / false）
- match：prompt、pairs（[[左, 右], …]）
- order：prompt、steps（按正确顺序）
- fill：question、answers（可接受答案数组）、normalize（数字答案写 number，否则省略）

只输出 JSON：{{"items": [ ... ]}}"""


def _existing_block(items: list[dict]) -> str:
    qs = [q for q in (_qtext(it) for it in items) if q]
    if not qs:
        return ""
    return "\n# 已有的题（不要重复）\n" + "\n".join(f"- {q[:80]}" for q in qs[:40])


def _check_items(obj, style: str, low: bool, n_min: int) -> list[str]:
    if not isinstance(obj, dict) or not isinstance(obj.get("items"), list):
        return ["顶层要 {\"items\": [...]}"]
    errs = []
    items = obj["items"]
    if len(items) < n_min:
        errs.append(f"至少 {n_min} 题")
    for i, it in enumerate(items, 1):
        if not isinstance(it, dict):
            errs.append(f"第 {i} 题不是对象")
            continue
        raw = {k: v for k, v in it.items() if k not in ("lesson", "lessons")}
        raw["id"] = f"x{i}"
        try:
            quizbank.validate_item(raw, strict=True, where="items")
        except quizbank.BankError as e:
            errs.append(f"第 {i} 题：{e}")
            continue
        t = it.get("type")
        if t not in ("choice", "truefalse", "match", "order", "fill"):
            errs.append(f"第 {i} 题：只出 choice / truefalse / match / order / fill")
        if not str(it.get("explanation") or "").strip():
            errs.append(f"第 {i} 题缺 explanation")
        if t == "choice":
            opts = it.get("options") or []
            if len(set(opts)) != len(opts):
                errs.append(f"第 {i} 题选项重复")
            if any(re.search(r"以上", str(o)) for o in opts):
                errs.append(f"第 {i} 题不要'以上都…'选项")
            lim = 8 if low else 12 if style == "kid" else 30
            if any(len(str(o)) > lim + 4 for o in opts):
                errs.append(f"第 {i} 题选项太长（≤{lim} 字）")
        if low and len(_qtext(it)) > 40:
            errs.append(f"第 {i} 题题干太长（小学低年级 ≤30 字）")
    if low and sum(1 for it in items if isinstance(it, dict) and it.get("type") == "fill") > 1:
        errs.append("小学低年级 fill 最多 1 道")
    return errs


# ---------------------------------------------------------------- 交叉核对
CROSS_INSTR = """你是一名认真的学生，请独立完成下面每道题（不要猜题目来源，按常识和题目给的信息作答）。
只输出 JSON：{"answers": [{"i": 题号, "answer": ...}, ...]}，answer 的格式：
- choice：选项下标（整数，从 0 起）
- truefalse：true 或 false
- match：对象 {左项: 右项}
- order：按正确顺序排好的步骤文字数组
- fill：字符串（只写答案本身）"""


def _cross_view(items: list[dict], rng: random.Random) -> str:
    lines = []
    for i, it in enumerate(items, 1):
        t = it["type"]
        if t == "choice":
            opts = "；".join(f"{k}. {o}" for k, o in enumerate(it["options"]))
            lines.append(f"{i}.（choice）{it['question']}  选项：{opts}")
        elif t == "truefalse":
            lines.append(f"{i}.（truefalse）判断：{it['statement']}")
        elif t == "match":
            rights = [p[1] for p in it["pairs"]]
            rng.shuffle(rights)
            lines.append(f"{i}.（match）{it.get('prompt', '连线')}  左：{[p[0] for p in it['pairs']]}  右（已打乱）：{rights}")
        elif t == "order":
            steps = list(it["steps"])
            while steps == it["steps"]:
                rng.shuffle(steps)
            lines.append(f"{i}.（order）{it.get('prompt', '排序')}  步骤（已打乱）：{steps}")
        elif t == "fill":
            lines.append(f"{i}.（fill）{it.get('question') or it.get('prompt')}")
    return "\n".join(lines)


def _agree(it: dict, ans) -> bool:
    t = it["type"]
    try:
        if t == "choice":
            a = it["answer"]
            a = ord(a.upper()) - 65 if isinstance(a, str) and not a.isdigit() else int(a)
            return int(ans) == a
        if t == "truefalse":
            return (ans if isinstance(ans, bool) else str(ans).lower() in ("true", "对", "正确")) == bool(it["answer"])
        if t == "match":
            return isinstance(ans, dict) and all(str(ans.get(left, "")).strip() == right for left, right in it["pairs"])
        if t == "order":
            return [str(x).strip() for x in ans] == list(it["steps"])
        if t == "fill":
            mode = it.get("normalize") or "nospace"
            acc = {quizbank.normalize_answer(x, mode) for x in it["answers"]}
            return quizbank.normalize_answer(str(ans), mode) in acc
    except Exception:  # noqa: BLE001
        return False
    return False


async def cross_check(items: list[dict], profile) -> tuple[list[dict], list[dict]]:
    rng = random.Random(7)
    view = _cross_view(items, rng)
    res = await respond_json(
        CHECK_MODEL, CROSS_INSTR, f"（你是{profile.audience}的学生）\n\n{view}", kind="quiz-cross", effort="medium",
        check=lambda r: [] if isinstance(r, dict) and isinstance(r.get("answers"), list) else ["要 answers 数组"],
    )
    got = {}
    for a in res["answers"]:
        if isinstance(a, dict):
            try:
                got[int(a.get("i", 0))] = a.get("answer")
            except (TypeError, ValueError):
                continue
    keep, dropped = [], []
    for i, it in enumerate(items, 1):
        if i in got and _agree(it, got[i]):
            keep.append(it)
        else:
            dropped.append({"item": it, "other": got.get(i)})
    return keep, dropped


async def _generate(tag: str, cache_name: str, profile, instr: str, user: str, n_min: int, *, force: bool) -> list[dict]:
    """出题 + 交叉核对（结果缓存在 data/scenegen/_quiz/<cache_name>.json：出完题还没写进题库就被打断，重跑直接用）。"""
    style = style_of(profile)
    low = is_low(profile.id)
    key = sha(VERSION, PLANNER_MODEL, instr, user)
    work = WORK / "_quiz" / f"{cache_name}.json"
    cache = read_json(work, {})
    if not force and cache.get("key") == key and cache.get("keep") and not cache.get("written"):
        RUN.note("quiz", f"{tag} 用缓存的题（{len(cache['keep'])} 道）")
        return cache["keep"]
    RUN.note("quiz", f"{tag} 出题中（≥{n_min} 道）")
    gen = await respond_json(PLANNER_MODEL, instr, user, kind="quiz-gen", check=lambda o: _check_items(o, style, low, n_min))
    items = gen["items"]
    keep, dropped = await cross_check(items, profile)
    for d in dropped:
        RUN.note("quiz", f"{tag} 交叉核对不一致，丢掉：{_qtext(d['item'])[:60]}", other=str(d.get("other"))[:80])
    write_json(work, {"key": key, "keep": keep, "dropped": dropped, "generated": len(items), "written": False})
    return keep


def _mark_written(cache_name: str, ids: list[str]) -> None:
    work = WORK / "_quiz" / f"{cache_name}.json"
    cache = read_json(work, {})
    if cache:
        cache.update(written=True, ids=ids)
        write_json(work, cache)


# ---------------------------------------------------------------- 本课题
def quiz_topic_for(tb, lesson) -> str | None:
    """这课"考考你"用哪个知识点：场景 yaml（手写）/ 策划里 quiz 活动的 topic，缺省 = 本课第一个本学段可见的知识点。"""
    from plan import load_plan

    pk = light_pack()
    vis = [t for t in lesson.topics if pk.has_topic(tb.profile, t)]
    if not vis:
        return None
    p = PACK_DIR / "scenes" / tb.id / "lessons" / f"{lesson.id}.yaml"
    if p.is_file() and not is_generated(p):
        data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        for a in data.get("activities") or []:
            if a.get("kind") == "quiz":
                return a.get("topic") or lesson.topics[0]
    pd = load_plan(tb.id, lesson.id)
    if pd:
        act = next((a for a in pd["plan"]["activities"] if a.get("kind") == "quiz"), None)
        if act and act.get("topic") in vis:
            return act["topic"]
    return vis[0]


async def lesson_quiz(tb, unit, lesson, *, force: bool) -> dict | None:
    pk = light_pack()
    topic_id = quiz_topic_for(tb, lesson)
    if topic_id is None:
        RUN.mark(tb.id, lesson.id, "quiz", "skip：暂未收录")
        return None
    topic, profile = pk.topic(topic_id), pk.profile(tb.profile)
    style, low = style_of(profile), is_low(profile.id)
    key = lesson_key(tb.id, lesson.id)
    have = lesson_items(topic_id, profile.id, key)
    mine = [it for it in have if str(it.get("id", "")).startswith(_prefix(topic_id, profile.id))]
    tag = f"{topic_id}.{profile.id}@{key}"
    if len(have) >= LESSON_MIN and not force:
        RUN.note("quiz", f"{tag} 已有 {len(have)} 道本课题，跳过")
        RUN.mark(tb.id, lesson.id, "quiz", f"cached（{topic_id} {len(have)} 题）")
        return {"lesson": key, "topic": topic_id, "kept": len(have), "cached": True}
    base = len(have) - (len(mine) if force else 0)        # --force：流水线的本课题重出，手写的照算
    target = LESSON_TARGET[style]
    need = max(1, target - base)
    s, e = lesson_pages(lesson, unit)
    pages = textbook_pages_text(tb, s, e, limit=6000)
    others = [t for t in lesson.topics if t != topic_id and pk.has_topic(profile.id, t)]
    siblings = "、".join(f"{x.number} {x.title}" for x in unit.lessons if x.id != lesson.id)
    all_vis = _visible(_read_bank(topic_id)[0], profile.id)
    existing = [it for it in all_vis if not (force and it in mine)]
    user = "\n".join([
        f"# 知识点：{topic.title}\n摘要：{topic.summary}\n本学段：{profile.name}（{profile.audience}）",
        f"\n# 这一课\n{tb.label()}《{tb.title}》 {unit.number} {unit.title} · {lesson.number} {lesson.title}",
        (f"本课还涉及：{'、'.join(pk.topic(t).title for t in others)}（题目可以结合，但以「{topic.title}」为主）" if others else ""),
        f"同单元别的课（不要考它们的内容）：{siblings or '无'}",
        f"\n请出 {need + 1} 题（至少 {need} 题）。",
        f"\n# 本学段讲义\n{pk.notes_markdown(topic_id, profile.id) or '（无）'}",
        f"\n# 本课教材页文字（pdftotext 抽取，版面可能错乱；右侧栏常是给老师的教学建议，可参考）\n{pages or '（没有教材文字，按课名和讲义出）'}",
        _existing_block(existing),
    ])
    instr = instructions(style, low, "lesson", need + 1)
    cache_name = f"{topic_id}.{profile.id}.{tb.id}-{lesson.id}"
    keep = await _generate(tag, cache_name, profile, instr, user, need, force=force)
    keep = keep[: need + 1]
    ids = merge_write(topic, profile.id, key, keep, replace=force)
    _mark_written(cache_name, ids)
    total = base + len(ids)
    if total < LESSON_MIN:
        RUN.problem("quiz", f"{tag} 本课题只有 {total} 道（< {LESSON_MIN}）")
    RUN.note("quiz", f"{tag} 写入 {len(ids)} 道本课题（共 {total} 道）")
    RUN.mark(tb.id, lesson.id, "quiz", f"ok（{topic_id} +{len(ids)}={total}）")
    return {"lesson": key, "topic": topic_id, "kept": total, "added": len(ids)}


# ---------------------------------------------------------------- 通用题
async def general_quiz(topic_id: str, profile_id: str, *, force: bool) -> dict:
    pk = light_pack()
    topic, profile = pk.topic(topic_id), pk.profile(profile_id)
    style, low = style_of(profile), is_low(profile_id)
    gen = general_items(topic_id, profile_id)
    prefix = _prefix(topic_id, profile_id)
    mine = [it for it in gen if str(it.get("id", "")).startswith(prefix)]
    base = len(gen) - (len(mine) if force else 0)
    tag = f"{topic_id}.{profile_id}（通用）"
    if base >= GENERAL_MIN:
        RUN.note("quiz", f"{tag} 已有 {base} 道通用题，跳过")
        return {"topic": topic_id, "profile": profile_id, "general": base, "cached": True}
    need = GENERAL_MIN - base
    ask = need + (2 if need >= 5 else 1)
    notes = pk.notes_markdown(topic_id, profile_id) or ""
    all_vis = _visible(_read_bank(topic_id)[0], profile_id)
    existing = [it for it in all_vis if not (force and it in mine)]
    user = "\n".join([
        f"# 知识点：{topic.title}\n摘要：{topic.summary}\n本学段：{profile.name}（{profile.audience}）；本学段深度：{(topic.depth or {}).get(profile_id, '—')}",
        f"\n请出 {ask} 题（至少 {need} 题）。",
        f"\n# 本学段讲义\n{notes or '（无）'}",
        _existing_block(existing),
    ])
    instr = instructions(style, low, "general", ask)
    cache_name = f"{topic_id}.{profile_id}.general"
    keep = await _generate(tag, cache_name, profile, instr, user, need, force=force)
    keep = keep[:ask]
    ids = merge_write(topic, profile_id, None, keep, replace=force)
    _mark_written(cache_name, ids)
    total = base + len(ids)
    if total < GENERAL_MIN:
        RUN.problem("quiz", f"{tag} 只有 {total} 道通用题（< {GENERAL_MIN}）；重跑会补差额")
    by_type: dict[str, int] = {}
    for it in keep:
        by_type[it["type"]] = by_type.get(it["type"], 0) + 1
    RUN.note("quiz", f"{tag} 写入 {len(ids)} 道（共 {total} 道）", types=str(by_type))
    return {"topic": topic_id, "profile": profile_id, "general": total, "added": len(ids), "types": by_type}


# ---------------------------------------------------------------- 入口
def verify_bank() -> tuple[bool, str]:
    r = subprocess.run([sys.executable, "-m", "scripts.verify_bank", "--pack", PACK_ID], cwd=BACKEND,
                       capture_output=True, text=True, env={**__import__("os").environ, "PYTHONIOENCODING": "utf-8"})
    return r.returncode == 0, (r.stdout + r.stderr)[-3000:]


def _verify() -> dict:
    ok, log = verify_bank()
    RUN.note("quiz", f"verify_bank {'通过' if ok else '不通过'}")
    if not ok:
        RUN.problem("quiz", "verify_bank 不通过：" + log[-1500:])
    return {"verify_bank": ok, "verify_log": log[-1500:]}


def _extra_topics(prof: str, extra: str) -> list[str]:
    pk = light_pack()
    if extra == "all":
        return [t.id for _, t in pk.topics_for(prof)]
    return [t.strip() for t in extra.split(",") if t.strip() and pk.has_topic(prof, t.strip())]


async def run(tb, sel, *, force: bool = False, extra: str = "") -> dict:
    """教材流水线的 quiz 步骤：所选每课补本课题；--quiz-topics 给的知识点补通用题。"""
    res = await asyncio.gather(*(lesson_quiz(tb, u, ls, force=force) for u, ls in sel), return_exceptions=True)
    out = []
    for (_, ls), r in zip(sel, res):
        if isinstance(r, Exception):
            RUN.problem("quiz", f"{tb.id}/{ls.id}：{r!r}"[:600])
            RUN.mark(tb.id, ls.id, "quiz", f"FAIL：{r!r}")
            if isinstance(r, Fatal):
                raise r
        elif r:
            out.append(r)
    gen = []
    if extra:
        pairs = [(t, tb.profile) for t in _extra_topics(tb.profile, extra)]
        gen = await _general_many(pairs, force=force)
    return {"lessons": out, "general": gen, **_verify()}


async def _general_many(pairs: list[tuple[str, str]], *, force: bool) -> list:
    res = await asyncio.gather(*(general_quiz(t, p, force=force) for t, p in pairs), return_exceptions=True)
    out = []
    for (t, p), r in zip(pairs, res):
        if isinstance(r, Exception):
            RUN.problem("quiz", f"通用题 {t}.{p}：{r!r}"[:600])
            if isinstance(r, Fatal):
                raise r
        else:
            out.append(r)
    return out


async def run_all(profiles: list[str] | None = None, topics: list[str] | None = None, *, force: bool = False) -> dict:
    """--quiz-all：每个学段可见的每个知识点（或 topics 里的）保证 ≥ GENERAL_MIN 道通用题。"""
    pk = light_pack()
    pids = profiles or [p.id for p in pk.profiles]
    pairs = []
    for pid in pids:
        for _, t in pk.topics_for(pid):
            if topics and t.id not in topics:
                continue
            pairs.append((t.id, pid))
    RUN.note("quiz", f"通用题：{len(pairs)} 个（知识点，学段）", profiles=",".join(pids))
    gen = await _general_many(pairs, force=force)
    added = sum(r.get("added", 0) for r in gen)
    short = [f"{r['topic']}.{r['profile']}" for r in gen if r.get("general", 0) < GENERAL_MIN]
    return {"pairs": len(pairs), "added": added, "short": short, **_verify()}
