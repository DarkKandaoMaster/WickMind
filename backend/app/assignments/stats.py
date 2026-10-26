"""课前作业的按题统计 + 小灯一句点评（老师课上在浮窗"作业"标签里看）。

接口：GET /api/teacher/assignments/{id}/questions?comment=0|1（api/teacher.py），输出形状见 schemas.QuestionStatsOut。

统计口径（现算，不存表）：
- 学生 = service.target_students(a)（只算 role == student）；只看该作业知识点 a.topic_id 上的学习事件
  （LearnerEvent.topic_id，由 lesson.event_topic 定：上课会话里的事件记到本节）。布置作业之前做的也算（与完成判定一致）。
- 练习：quiz_result 事件的 payload.items[] = {i, item_id, type, tags, correct, mistakes, credit?}（quiz.html finish()）。
  每个学生抽到的题不一定相同，所以按 item_id 跨学生聚合，每题带"答过的人数" answered。
  **每个 (学生, item_id) 只取第一次作答**（看初次理解；"再练一次"、换一组再抽到同一题都不算）。
  对错直接用 items[].correct：quiz.html 里 steps（手工模拟）题的 correct = 全部行都对（credit = 答对行数 / 总行数，
  credit < 1 即 correct = false），所以"部分对"算错；只有 correct 缺失时才按 credit ≥ 1 判。没有 item_id 的条目跳过。
  avg_mistakes：只有会记"中间错几次"的题型（match 连错次数、tree_order 撤销次数）给平均值，其余 null。
- 编程：code_result 事件（只有编译通过才记，沿用 /api/code/submit），按 payload.lab_id 算一题；
  **全部用例通过才算对，有一个不过就算错**；每个 (学生, lab) 只要有一次全过就算对（最终状态），否则算错。
- 题干：quiz 先查课程包题库（quiz_bank/<topic>.yaml，按 item_id），lab 先查 labs/<topic>/（按 lab_id 取 title）；
  查不到（模型补的 gen-xxxx 题）再去该学生会话里那份产物（payload.artifact_id）的 widget-config 里找；
  再不行写"（小灯补充的题）"。题干压成 ≤120 字纯文本。
- 排序：correct_rate 升序（最差在前），null 放最后；同正确率答的人多的在前。
- students_answered = 至少做过一题（一道练习或一次编译通过的提交）的学生数。

小灯一句点评（comment=1）：最差的几道题的题干 / 正确率 / tags → templates/assignment_comment.md → [models] chat（gpt-6-luna），
≤80 字；模型失败 / 超时退回规则句（comment_source = "rule"）。按 (assignment_id, 统计指纹) 进程内存缓存：
指纹 = 各题 (key, answered, correct) + 作答人数，数据变了才重新生成；规则句只缓存 RULE_TTL 秒（过后再试模型）。
同一份作业的并发请求用 asyncio.Lock 串行，第二个直接拿缓存。没人做时不调模型，回固定的规则句。
模型调用只经 _model()，测试与 tools/mock_server.py 替换它即可不联网（与 live.service._model 同一种写法）。
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import time
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..agent import llm, prompts, labbank, quizbank
from ..agent.generators.base import widget_config
from ..config import get_settings
from ..db.models import Assignment, ChatSession, LearnerEvent
from ..packs.loader import Pack
from . import service

log = logging.getLogger("wickmind")

STEM_MAX = 120
COMMENT_MAX = 80
COMMENT_TIMEOUT = 30.0
COMMENT_TOP = 5           # 给模型看最差的几道题
RULE_TTL = 120.0          # 规则句（模型失败时）缓存多久后再试模型
UNKNOWN_STEM = "（小灯补充的题）"
MISTAKE_TYPES = {"match", "tree_order"}
TAG_LABEL = {"concept": "概念", "trace": "代码追踪", "simulate": "手工模拟", "complexity": "复杂度"}
LAB_MODE_LABEL = {"complete": "补全", "fix": "改错", "write": "从零写"}


# ---------------------------------------------------------------- 模型（唯一出口，测试 / mock 替换它）
async def _model(kind: str, *, instructions: str, input) -> str:
    """kind = "comment"（作业点评）。用 [models] chat（gpt-6-luna）。"""
    m = get_settings().models
    return await llm.generate_text(model=m.chat, instructions=instructions, input=input, reasoning_effort=m.reasoning_effort)


# ---------------------------------------------------------------- 题干
_TAGS = re.compile(r"</?(?:b|i|em|strong|br|code|sub|sup|p|span)\s*/?>", re.I)   # 只去常见行内标签，别把 <stdio.h>、a<b 吃掉
_MD = re.compile(r"\*\*|`+")   # 只去 markdown 粗体与反引号；# 与 * 在题干里常是内容（先序 # 串、*p、a+b*c）
_WS = re.compile(r"\s+")


def plain_stem(text) -> str:
    s = _WS.sub(" ", _MD.sub("", _TAGS.sub("", str(text or "")))).strip()
    return s if len(s) <= STEM_MAX else s[: STEM_MAX - 1].rstrip() + "…"


def _quiz_text(it: dict) -> str:
    return it.get("question") or it.get("statement") or it.get("prompt") or ""


def _book_page(v):
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, int):
        return v
    s = str(v).strip()
    return s or None


class _Lookup:
    """题干查找：课程包题库 / labs → 会话产物 widget-config（按 (session_id, artifact_id) 缓存）。"""

    def __init__(self, db: Session, pack: Pack, topic_id: str):
        self.db = db
        try:
            self.bank = {it["id"]: it for it in quizbank.load_bank(pack.dir, topic_id)}
        except Exception:  # noqa: BLE001 —— 题库文件坏了不影响统计
            log.warning("读题库失败（按题统计）：%s", topic_id, exc_info=True)
            self.bank = {}
        try:
            self.labs = {lab.id: lab for lab in labbank.load_labs(pack.dir, topic_id)}
        except Exception:  # noqa: BLE001
            self.labs = {}
        self._cfg: dict[tuple, dict | None] = {}

    def config(self, session_id: str | None, artifact_id: str | None) -> dict | None:
        if not session_id or not artifact_id:
            return None
        key = (session_id, artifact_id)
        if key not in self._cfg:
            cfg = None
            s = self.db.get(ChatSession, session_id)
            if s is not None:
                for m in s.messages:
                    for art in m.artifacts or []:
                        if isinstance(art, dict) and art.get("id") == artifact_id:
                            cfg = widget_config(art.get("html"))
                            break
                    if cfg is not None:
                        break
            self._cfg[key] = cfg
        return self._cfg[key]

    def quiz(self, item_id: str, session_id, artifact_id) -> dict:
        it = self.bank.get(item_id)
        if it is None:
            cfg = self.config(session_id, artifact_id) or {}
            it = next((x for x in cfg.get("items") or [] if isinstance(x, dict) and x.get("id") == item_id), None)
        if it is None:
            return {}
        return {"stem": plain_stem(_quiz_text(it)), "type": it.get("type"), "tags": list(it.get("tags") or []),
                "book_page": _book_page(it.get("book_page"))}

    def lab(self, lab_id: str, session_id, artifact_id) -> dict:
        lab = self.labs.get(lab_id)
        if lab is not None:
            return {"stem": plain_stem(lab.title), "type": lab.mode}
        cfg = self.config(session_id, artifact_id) or {}
        if cfg.get("title"):
            return {"stem": plain_stem(cfg["title"]), "type": cfg.get("mode")}
        return {}


# ---------------------------------------------------------------- 统计
def _quiz_correct(it: dict) -> bool:
    if "correct" in it and it["correct"] is not None:
        return bool(it["correct"])
    credit = it.get("credit")
    return isinstance(credit, (int, float)) and credit >= 1 - 1e-9


def question_stats(db: Session, pack: Pack, a: Assignment, now: datetime | None = None) -> dict:
    """按题统计（不含点评）：输出字段同 schemas.QuestionStatsOut，comment / comment_source 为 null。"""
    now = service._n(now) or service.utcnow()
    students = service.target_students(db, a)
    ids = [u.id for u in students]
    ref = pack.topic_ref(pack.profile().id, a.topic_id) or {}
    look = _Lookup(db, pack, a.topic_id)

    quiz_first: dict[tuple[str, str], dict] = {}     # (uid, item_id) → 第一次作答
    quiz_meta: dict[str, dict] = {}                  # item_id → {type, tags, session_id, artifact_id}（第一次见到时）
    code_ok: dict[tuple[str, str], bool] = {}        # (uid, lab_id) → 有没有一次全过
    code_meta: dict[str, dict] = {}
    if ids:
        rows = db.scalars(
            select(LearnerEvent)
            .where(
                LearnerEvent.user_id.in_(ids),
                LearnerEvent.pack_id == pack.id,
                LearnerEvent.topic_id == a.topic_id,
                LearnerEvent.kind.in_(("quiz_result", "code_result")),
            )
            .order_by(LearnerEvent.created_at, LearnerEvent.id)
        )
        for e in rows:
            p = e.payload or {}
            if e.kind == "quiz_result":
                for it in p.get("items") or []:
                    if not isinstance(it, dict) or not it.get("item_id"):
                        continue
                    iid = str(it["item_id"])
                    k = (e.user_id, iid)
                    if k in quiz_first:
                        continue
                    quiz_first[k] = {"correct": _quiz_correct(it), "mistakes": it.get("mistakes") or 0}
                    quiz_meta.setdefault(iid, {"type": it.get("type"), "tags": it.get("tags") or [],
                                               "session_id": e.session_id, "artifact_id": p.get("artifact_id")})
            else:
                lid = p.get("lab_id")
                total = p.get("total") or 0
                if not lid or not total:
                    continue
                lid = str(lid)
                ok = (p.get("passed") or 0) >= total
                k = (e.user_id, lid)
                code_ok[k] = code_ok.get(k, False) or ok
                code_meta.setdefault(lid, {"session_id": e.session_id, "artifact_id": p.get("artifact_id")})

    items: list[dict] = []
    for iid, meta in quiz_meta.items():
        firsts = [v for (uid, i), v in quiz_first.items() if i == iid]
        answered = len(firsts)
        correct = sum(1 for v in firsts if v["correct"])
        info = look.quiz(iid, meta["session_id"], meta["artifact_id"])
        qtype = info.get("type") or meta.get("type")
        avg_m = None
        if qtype in MISTAKE_TYPES and answered:
            avg_m = round(sum(float(v["mistakes"] or 0) for v in firsts) / answered, 2)
        items.append({
            "key": f"quiz:{iid}", "kind": "quiz", "type": qtype, "stem": info.get("stem") or UNKNOWN_STEM,
            "tags": list(info.get("tags") or meta.get("tags") or []), "book_page": info.get("book_page"),
            "answered": answered, "correct": correct, "correct_rate": round(correct / answered, 4) if answered else None,
            "avg_mistakes": avg_m,
        })
    for lid, meta in code_meta.items():
        vals = [ok for (uid, i), ok in code_ok.items() if i == lid]
        answered, correct = len(vals), sum(1 for ok in vals if ok)
        info = look.lab(lid, meta["session_id"], meta["artifact_id"])
        items.append({
            "key": f"lab:{lid}", "kind": "code", "type": info.get("type"), "stem": info.get("stem") or UNKNOWN_STEM,
            "tags": [], "book_page": None,
            "answered": answered, "correct": correct, "correct_rate": round(correct / answered, 4) if answered else None,
            "avg_mistakes": None,
        })
    items.sort(key=lambda x: (x["correct_rate"] is None, x["correct_rate"] or 0.0, -x["answered"], x["key"]))

    answered_users = {uid for uid, _ in quiz_first} | {uid for uid, _ in code_ok}
    return {
        "assignment_id": a.id,
        "topic_id": a.topic_id,
        "topic_number": ref.get("number"),
        "topic_title": ref.get("title") or a.topic_id,
        "title": a.title,
        "kind": a.kind,
        "students_total": len(students),
        "students_answered": len(answered_users),
        "items": items,
        "comment": None,
        "comment_source": None,
        "generated_at": service.iso(now),
        "server_time": service.iso(now),
    }


# ---------------------------------------------------------------- 点评
_CACHE: dict[str, dict] = {}            # assignment_id → {fp, comment, source, at}
_LOCKS: dict[str, asyncio.Lock] = {}


def reset_cache() -> None:
    _CACHE.clear()
    _LOCKS.clear()


def fingerprint(stats: dict) -> str:
    raw = json.dumps(
        [stats["students_answered"], sorted((i["key"], i["answered"], i["correct"]) for i in stats["items"])],
        ensure_ascii=False,
    )
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


def _pct(rate) -> str:
    return f"{round(rate * 100)}%" if rate is not None else "—"


def _short(stem: str, n: int = 18) -> str:
    return stem if len(stem) <= n else stem[: n - 1] + "…"


def fallback_comment(stats: dict) -> str:
    """模型失败时的规则句子。"""
    items = [i for i in stats["items"] if i["answered"]]
    if not items:
        return "还没有学生做这份作业。"
    total_a = sum(i["answered"] for i in items)
    overall = sum(i["correct"] for i in items) / total_a if total_a else 0
    worst = items[0]
    if overall >= 0.85 and (worst["correct_rate"] or 0) >= 0.6:
        return f"整体正确率 {_pct(overall)}，基本掌握，课上可以直接往下讲。"
    what = "编程题" if worst["kind"] == "code" else "题"
    tip = "建议课上带着手工模拟一遍" if set(worst["tags"]) & {"trace", "simulate"} else "建议课上再过一遍"
    return f"「{_short(worst['stem'])}」这道{what}错得最多（{worst['correct']}/{worst['answered']} 人对），{tip}。"


def _comment_prompt(stats: dict) -> str:
    worst = [i for i in stats["items"] if i["answered"]][:COMMENT_TOP]
    lines = []
    for i in worst:
        tags = "、".join(TAG_LABEL.get(t, t) for t in i["tags"]) or "—"
        kind = "编程题（全部用例通过才算对）" if i["kind"] == "code" else f"练习（{i['type'] or '—'}）"
        lines.append(f"- {kind}：{i['stem']}｜正确率 {_pct(i['correct_rate'])}（{i['correct']}/{i['answered']} 人）｜类型标签 {tags}")
    total_a = sum(i["answered"] for i in stats["items"])
    overall = sum(i["correct"] for i in stats["items"]) / total_a if total_a else None
    return prompts.build("assignment_comment", {
        "topic": f"{stats.get('topic_number') or ''} {stats['topic_title']}".strip(),
        "title": stats["title"],
        "students_total": stats["students_total"],
        "students_answered": stats["students_answered"],
        "count": len(stats["items"]),
        "overall": _pct(overall),
        "items": "\n".join(lines) or "（无）",
    })


def _clean_sentence(text: str) -> str:
    s = re.sub(r"^```\w*|```$", "", (text or "").strip()).strip()
    s = next((ln.strip() for ln in s.splitlines() if ln.strip()), "")
    s = re.sub(r"^[\"“「]|[\"”」]$", "", s).strip()
    return s[:COMMENT_MAX]


async def ensure_comment(stats: dict) -> dict:
    """给 stats 填上 comment / comment_source（有缓存且指纹一致就用缓存）。"""
    aid = stats["assignment_id"]
    if not any(i["answered"] for i in stats["items"]):
        return {**stats, "comment": fallback_comment(stats), "comment_source": "rule"}
    fp = fingerprint(stats)

    def cached() -> dict | None:
        c = _CACHE.get(aid)
        if c and c["fp"] == fp and (c["source"] == "model" or time.monotonic() - c["at"] < RULE_TTL):
            return {**stats, "comment": c["comment"], "comment_source": c["source"]}
        return None

    hit = cached()
    if hit:
        return hit
    lock = _LOCKS.setdefault(aid, asyncio.Lock())
    async with lock:
        hit = cached()
        if hit:
            return hit
        try:
            raw = await asyncio.wait_for(
                _model("comment", instructions=_comment_prompt(stats), input="请给老师一句话点评。"),
                timeout=COMMENT_TIMEOUT,
            )
            text, source = _clean_sentence(raw), "model"
            if not text:
                text, source = fallback_comment(stats), "rule"
        except Exception as e:  # noqa: BLE001 —— 模型失败退回规则句子
            log.warning("作业点评生成失败，用规则句子：%s: %s", type(e).__name__, e)
            text, source = fallback_comment(stats), "rule"
        _CACHE[aid] = {"fp": fp, "comment": text, "source": source, "at": time.monotonic()}
        return {**stats, "comment": text, "comment_source": source}
