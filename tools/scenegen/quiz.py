"""第 3 步 题库：知识点 × 学段 出 8～12 题（choice / truefalse / match / order / fill），规则校验 + 第二个模型盲答交叉核对。

- 出题：gpt-6.2-astra，依据本学段讲义 + 本教材里映射到这个知识点的各课教材页（题目分摊到各课）。
- 规则校验：app.agent.quizbank.validate_item（严格模式，带 profiles）+ 本脚本的长度 / 选项检查；不合格贴回去重写。
- 交叉核对：gpt-6-luna 不看答案独立作答（选项 / 配对 / 步骤打乱给它），和标准答案不一致的题丢掉（记日志）。
- 写入 quiz_bank/<topic>.yaml：流水线的题 id 一律 `sg-<topic>-<profile>-NN`、带 `profiles: [<profile>]`；
  别的条目（手写的、其它学段的）原样保留；--force 只替换本学段 sg- 开头的题。最后跑 scripts.verify_bank。
"""

from __future__ import annotations

import asyncio
import random
import re
import subprocess
import sys

import yaml

from common import (
    BACKEND, CHECK_MODEL, GEN_MARK, PACK_DIR, PACK_ID, PLANNER_MODEL, RUN, dump_yaml, light_pack, lesson_pages, read_json,
    respond_json, sha, style_of, textbook_pages_text, write_json, write_text, WORK, FlowList,
)

from app.agent import quizbank  # noqa: E402

VERSION = 2
TARGET = 12
MIN_KEEP = 8


def topics_for_lessons(tb, sel, extra: str) -> list[tuple[str, str]]:
    pk = light_pack()
    prof = tb.profile
    out: list[tuple[str, str]] = []
    for _, ls in sel:
        vis = [t for t in ls.topics if pk.has_topic(prof, t)]
        if vis and (vis[0], prof) not in out:
            out.append((vis[0], prof))
    if extra == "all":
        for _, t in pk.topics_for(prof):
            if (t.id, prof) not in out:
                out.append((t.id, prof))
    elif extra:
        for tid in extra.split(","):
            tid = tid.strip()
            if tid and pk.has_topic(prof, tid) and (tid, prof) not in out:
                out.append((tid, prof))
    return out


def instructions(style: str) -> str:
    kid = style == "kid"
    return f"""你是 K12 信息科技 / 人工智能课的命题老师，为闯关游戏的"考考你"出一组练习题（一题一屏、点选作答）。
## 原则
- 知识**只能**来自给你的「本学段讲义」和「教材页文字」，科学准确、答案唯一、无争议；不考教材里没有的细节、不考死记页码人名。
- 面向{"小学生：题干短（≤40 字）、生活化、具体，选项 2～3 个、每个 ≤12 字" if kid else "中学生：题干 ≤80 字，考理解与应用，选项 3～4 个"}。
- 题目**分摊到下面列出的各课**（每课至少 2 题），并标注 lesson（课 id）。
- 题型混搭：choice 单选（约一半）、truefalse 判断（2～3 题）、match 连线（1 题，3～4 对）、order 排序（1～2 题，3～5 步）、fill 填空（1～2 题，答案是一个数或一个很短的词，answers 列出所有可接受写法）。
- 模拟题（给一组数问"第一轮后变成什么 / 比较几次 / 最大数是几"）要**自己一步步算对**，在 explanation 里写出过程。
- 选择题选项不要出现"以上都对 / 以上都不对"；判断题陈述要么明确对、要么明确错。
- explanation 一两句，说清为什么（{"小学生能听懂" if kid else "点出原理"}）。
- 不用 Markdown、不用 emoji、不出现知识点 id 和学段名。

## 字段（只用这些，按题型）
- 公共：id（写 q1、q2……）、type、difficulty（1 基础 / 2 中等 / 3 提高）、tags（[concept] 概念 或 [simulate] 手工模拟，可以都有）、explanation、lesson（课 id）
- choice：question、options（字符串数组）、answer（正确选项下标，从 0 起）
- truefalse：statement、answer（true / false）
- match：prompt、pairs（[[左, 右], …]）
- order：prompt、steps（按正确顺序）
- fill：question、answers（可接受答案数组）、normalize（数字答案写 number，否则省略）

只输出 JSON：{{"items": [ ... ]}}"""


def user_prompt(topic, profile, notes: str, lessons: list[dict], n: int) -> str:
    parts = [f"# 知识点：{topic.title}\n摘要：{topic.summary}\n本学段：{profile.name}（{profile.audience}）",
             f"\n请出 {n} 题。\n\n# 本学段讲义\n{notes or '（无）'}"]
    if lessons:
        parts.append("\n# 教材里讲这个知识点的课（题目分摊到这些课）")
        for ls in lessons:
            parts.append(f"## {ls['id']}：{ls['label']}\n{ls['pages'] or '（没有教材文字）'}")
    else:
        parts.append("\n（本教材没有直接讲这个知识点的课，按讲义出题，lesson 写空串）")
    return "\n".join(parts)


def _strip(it: dict) -> dict:
    return {k: v for k, v in it.items() if k != "lesson"}


def check_items(obj, style: str, lesson_ids: set[str]) -> list[str]:
    if not isinstance(obj, dict) or not isinstance(obj.get("items"), list):
        return ["顶层要 {\"items\": [...]}"]
    errs = []
    items = obj["items"]
    if len(items) < MIN_KEEP:
        errs.append(f"至少 {MIN_KEEP} 题")
    for i, it in enumerate(items, 1):
        if not isinstance(it, dict):
            errs.append(f"第 {i} 题不是对象")
            continue
        raw = _strip(it)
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
        if lesson_ids and it.get("lesson") not in lesson_ids:
            errs.append(f"第 {i} 题 lesson 要是 {sorted(lesson_ids)} 之一")
        if t == "choice":
            opts = it.get("options") or []
            if len(set(opts)) != len(opts):
                errs.append(f"第 {i} 题选项重复")
            if any(re.search(r"以上", str(o)) for o in opts):
                errs.append(f"第 {i} 题不要'以上都…'选项")
            lim = 12 if style == "kid" else 30
            if any(len(str(o)) > lim + 4 for o in opts):
                errs.append(f"第 {i} 题选项太长（≤{lim} 字）")
    return errs


# ---------------------------------------------------------------- 交叉核对
CROSS_INSTR = """你是一名认真的学生，请独立完成下面每道题（不要猜题目来源，按常识和题目给的信息作答）。
只输出 JSON：{"answers": [{"i": 题号, "answer": ...}, ...]}，answer 的格式：
- choice：选项下标（整数，从 0 起）
- truefalse：true 或 false
- match：对象 {左项: 右项}
- order：按正确顺序排好的步骤文字数组
- fill：字符串（只写答案本身）"""


def _cross_view(items: list[dict], rng: random.Random) -> tuple[str, list[dict]]:
    lines, shown = [], []
    for i, it in enumerate(items, 1):
        t = it["type"]
        if t == "choice":
            opts = "；".join(f"{k}. {o}" for k, o in enumerate(it["options"]))
            lines.append(f"{i}.（choice）{it['question']}  选项：{opts}")
            shown.append({})
        elif t == "truefalse":
            lines.append(f"{i}.（truefalse）判断：{it['statement']}")
            shown.append({})
        elif t == "match":
            rights = [p[1] for p in it["pairs"]]
            rng.shuffle(rights)
            lines.append(f"{i}.（match）{it.get('prompt', '连线')}  左：{[p[0] for p in it['pairs']]}  右（已打乱）：{rights}")
            shown.append({})
        elif t == "order":
            steps = list(it["steps"])
            while steps == it["steps"]:
                rng.shuffle(steps)
            lines.append(f"{i}.（order）{it.get('prompt', '排序')}  步骤（已打乱）：{steps}")
            shown.append({})
        elif t == "fill":
            lines.append(f"{i}.（fill）{it.get('question') or it.get('prompt')}")
            shown.append({})
    return "\n".join(lines), shown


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
            return isinstance(ans, dict) and all(str(ans.get(l, "")).strip() == r for l, r in it["pairs"])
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
    view, _ = _cross_view(items, rng)
    res = await respond_json(
        CHECK_MODEL, CROSS_INSTR, f"（你是{profile.audience}）\n\n{view}", kind="quiz-cross", effort="medium",
        check=lambda r: [] if isinstance(r, dict) and isinstance(r.get("answers"), list) else ["要 answers 数组"],
    )
    got = {int(a.get("i", 0)): a.get("answer") for a in res["answers"] if isinstance(a, dict)}
    keep, dropped = [], []
    for i, it in enumerate(items, 1):
        if i in got and _agree(it, got[i]):
            keep.append(it)
        else:
            dropped.append({"item": it, "other": got.get(i)})
    return keep, dropped


# ---------------------------------------------------------------- 一个知识点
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


async def one_topic(tb, topic_id: str, profile_id: str, *, force: bool) -> dict:
    pk = light_pack()
    topic, profile = pk.topic(topic_id), pk.profile(profile_id)
    style = style_of(profile)
    prefix = f"sg-{topic_id}-{profile_id}-"
    existing, header = _read_bank(topic_id)
    mine = [it for it in existing if str(it.get("id", "")).startswith(prefix)]
    if mine and not force:
        RUN.note("quiz", f"{topic_id}.{profile_id} 已有 {len(mine)} 道流水线题，跳过（--force 重出）")
        return {"topic": topic_id, "kept": len(mine), "cached": True}
    lessons = []
    for u in tb.units:
        for ls in u.lessons:
            if topic_id in ls.topics:
                s, e = lesson_pages(ls, u)
                lessons.append({"id": ls.id, "label": f"{ls.number} {ls.title}",
                                "pages": textbook_pages_text(tb, s, e, limit=5000)})
    notes = pk.notes_markdown(topic_id, profile_id) or ""
    n = TARGET
    instr = instructions(style)
    user = user_prompt(topic, profile, notes, lessons, n)
    key = sha(VERSION, PLANNER_MODEL, instr, user)
    work = WORK / "_quiz" / f"{topic_id}.{profile_id}.json"
    cache = read_json(work, {})
    if not force and cache.get("key") == key and cache.get("keep"):
        keep, dropped = cache["keep"], cache.get("dropped", [])
        RUN.note("quiz", f"{topic_id}.{profile_id} 用缓存的题（{len(keep)} 道）")
    else:
        RUN.note("quiz", f"{topic_id}.{profile_id} 出题中", lessons=len(lessons))
        lesson_ids = {x["id"] for x in lessons}
        gen = await respond_json(PLANNER_MODEL, instr, user, kind="quiz-gen",
                                 check=lambda o: check_items(o, style, lesson_ids))
        items = gen["items"]
        keep, dropped = await cross_check(items, profile)
        write_json(work, {"key": key, "keep": keep, "dropped": dropped, "generated": len(items)})
    for d in dropped:
        it = d["item"]
        q = it.get("question") or it.get("statement") or it.get("prompt")
        RUN.note("quiz", f"{topic_id}.{profile_id} 交叉核对不一致，丢掉：{q}", other=str(d.get("other"))[:80])
    if len(keep) < MIN_KEEP:
        RUN.problem("quiz", f"{topic_id}.{profile_id} 只留下 {len(keep)} 题（< {MIN_KEEP}）")
    # 合并写回
    others = [it for it in existing if not str(it.get("id", "")).startswith(prefix)]
    new = []
    for k, it in enumerate(keep, 1):
        row = {"id": f"{prefix}{k:02d}"}
        body = _strip(it)
        body.pop("id", None)
        row.update(body)
        row["profiles"] = FlowList([profile_id])
        row["source"] = "自编"
        if isinstance(row.get("tags"), list):
            row["tags"] = FlowList(row["tags"])
        for f in ("options", "answers", "steps"):
            if isinstance(row.get(f), list):
                row[f] = FlowList(row[f])
        if isinstance(row.get("pairs"), list):
            row["pairs"] = FlowList(FlowList(p) for p in row["pairs"])
        quizbank.validate_item({k2: v for k2, v in row.items()}, strict=True, where=f"{topic_id}.yaml")
        new.append(row)
    write_bank(topic, profile_id, new, existing, header)
    by_type: dict[str, int] = {}
    for it in new:
        by_type[it["type"]] = by_type.get(it["type"], 0) + 1
    RUN.note("quiz", f"{topic_id}.{profile_id} 写入 {len(new)} 题，丢 {len(dropped)} 题", types=str(by_type))
    return {"topic": topic_id, "profile": profile_id, "kept": len(new), "dropped": len(dropped), "types": by_type}


def _block_marks(profile_id: str) -> tuple[str, str]:
    return (f"  # --- scenegen {profile_id} 开始（tools/scenegen/quiz.py 自动写入，重跑会整段替换）---",
            f"  # --- scenegen {profile_id} 结束 ---")


def write_bank(topic, profile_id: str, new: list[dict], existing: list[dict], header: str) -> None:
    """把本学段的流水线题写成文件末尾的一段（有标记行，重跑整段替换），手写条目的文字和格式一个字不动。"""
    p = _bank_path(topic.id)
    start, end = _block_marks(profile_id)
    body = dump_yaml(new)
    block = start + "\n" + "".join(("  " + ln if ln.strip() else ln) for ln in body.splitlines(keepends=True)) + end + "\n"
    if p.is_file():
        text = p.read_text(encoding="utf-8")
        if start in text and end in text:
            a, b = text.index(start), text.index(end) + len(end)
            text = text[:a].rstrip("\n") + "\n" + text[b:].lstrip("\n")
        text = text.rstrip("\n") + "\n\n" + block
    else:
        head = f"{GEN_MARK}（tools/scenegen/quiz.py）：{topic.title} 题库（schema 见 backend/app/agent/quizbank.py）。\n"
        text = head + f"topic: {topic.id}\nitems:\n" + block
    data = yaml.safe_load(text) or {}
    got = [it.get("id") for it in data.get("items") or []]
    others = [it.get("id") for it in existing if not str(it.get("id", "")).startswith(f"sg-{topic.id}-{profile_id}-")]
    if got != others + [it["id"] for it in new]:
        # items 不是文件最后一个键之类的意外：退回整体重写
        RUN.problem("quiz", f"{topic.id}.yaml 段落追加后条目对不上，改为整体重写（手写条目格式会变）")
        text = dump_yaml({"topic": topic.id, "items": [it for it in existing if it.get("id") in others] + new}, header)
    write_text(p, text)


def verify_bank() -> tuple[bool, str]:
    r = subprocess.run([sys.executable, "-m", "scripts.verify_bank", "--pack", PACK_ID], cwd=BACKEND,
                       capture_output=True, text=True, env={**__import__("os").environ, "PYTHONIOENCODING": "utf-8"})
    return r.returncode == 0, (r.stdout + r.stderr)[-3000:]


async def run(tb, sel, *, force: bool = False, extra: str = "") -> dict:
    pairs = topics_for_lessons(tb, sel, extra)
    res = await asyncio.gather(*(one_topic(tb, t, p, force=force) for t, p in pairs), return_exceptions=True)
    out = []
    for (t, p), r in zip(pairs, res):
        if isinstance(r, Exception):
            RUN.problem("quiz", f"{t}.{p}：{r!r}"[:600])
        else:
            out.append(r)
    ok, log = verify_bank()
    RUN.note("quiz", f"verify_bank {'通过' if ok else '不通过'}")
    if not ok:
        RUN.problem("quiz", "verify_bank 不通过：" + log[-1500:])
    return {"topics": out, "verify_bank": ok, "verify_log": log[-1500:]}
