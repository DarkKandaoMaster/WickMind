"""按课件页让小灯出随堂题草稿（课堂版方案 §G）：每 N 页取这几页的文字做上下文，出一道题，写成 yaml 列表。

用法（在 backend/ 目录下）：
  python -m scripts.live_drafts --pptx <路径> --pages 2-29 --every 5 --dry-run     # 只打印分组，不调模型
  python -m scripts.live_drafts --pptx <路径> --pages 2-29 --every 5 --limit 2     # 先真出 2 道看看（每题几秒、几分钱）
  python -m scripts.live_drafts --pptx <路径> --every 5 [--chapter 5] [--out data/live_drafts.yaml] [--prompt "…"]
  python -m scripts.live_drafts --pptx <路径> --every 5 --fake                       # 假模型（不联网），走通 yaml → live_import

- 出题走 app.live.service 的同一套：提示词 templates/live_question.md、模型出口 service._model（[models] chat）、
  JSON 解析 service._parse_json、校验 service.normalize_question（choice 的答案必须在选项里），不合格重试一次。
  与 POST /api/live/{id}/questions/generate 的区别只是这里不落库（没有课堂 id），结果写进 yaml。
- --chapter 给了就按 ingest_slides 的规则推每组的主知识点，把该节的标题与 summary 一并放进上下文。
- 输出：yaml 列表，每项 = POST /api/live/{id}/questions 的请求体（kind / stem / options / answer / explanation /
  book_page / source: ai）+ slides: [起, 止]。老师看过、改过之后用 scripts.live_import 录成某个课堂的 draft 题，
  课堂页"固定题"里就能直接发。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import re
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import yaml

from app.agent import prompts
from app.config import DATA_DIR
from app.live import service as live_service
from app.packs.loader import Pack, get_active_pack, load_pack
from scripts.ingest_slides import SlidePage, page_topics_for, parse_pages, slide_pages

log = logging.getLogger("wickmind")

DEFAULT_PROMPT = "根据这几页课件出一道随堂题（单选为主），考这几页里最核心的一个概念或一步手算。"
PAGE_MAX = 1200          # 每页最多带多少字进上下文
CONTEXT_MAX = 5500       # 一组最多带多少字（service 侧还会截到 6000）
MIN_GROUP_CHARS = 30     # 一组文字太少（全是图）就跳过
FIELDS = ("kind", "stem", "options", "answer", "explanation", "book_page", "source")


@dataclass
class Group:
    start: int
    end: int
    pages: list[SlidePage]
    topic: str = ""

    @property
    def chars(self) -> int:
        return sum(len(p.text) for p in self.pages)

    @property
    def label(self) -> str:
        return f"第 {self.start} 页" if self.start == self.end else f"第 {self.start}～{self.end} 页"


def make_groups(pages: list[SlidePage], every: int, page_range: tuple[int, int]) -> list[Group]:
    """[a, b] 内每 every 页一组（最后一组可能不足 every 页）。"""
    if every < 1:
        raise SystemExit("--every 至少是 1")
    a, b = page_range
    by_no = {p.page: p for p in pages}
    out = []
    for s in range(a, b + 1, every):
        e = min(b, s + every - 1)
        out.append(Group(s, e, [by_no[i] for i in range(s, e + 1) if i in by_no]))
    return out


def group_context(g: Group, title: str, pack: Pack | None = None) -> str:
    parts = [f"{title}{g.label}："]
    total = 0
    for p in g.pages:
        if not p.text:
            continue
        body = p.text[:PAGE_MAX]
        if total + len(body) > CONTEXT_MAX:
            body = body[: max(0, CONTEXT_MAX - total)]
        if not body:
            break
        parts.append(f"【第 {p.page} 页】\n{body}")
        total += len(body)
    return "\n\n".join(parts)


def _assign_topics(pack: Pack, pages: list[SlidePage], groups: list[Group], chapter: int | None) -> None:
    """每组取页数最多的那一节（章级只在全组都没挂上节时用）。"""
    if chapter is None:
        return
    topics = {t.page: t for t in page_topics_for(pack, pages, chapter)}
    for g in groups:
        cnt = Counter(topics[p.page].topic for p in g.pages if p.text and p.page in topics)
        sec = [(n, t) for t, n in cnt.items() if topics and pack.topic(t) is not None]
        if sec:
            g.topic = max(sec)[1]
        elif cnt:
            g.topic = cnt.most_common(1)[0][0]


async def draft_question(pack: Pack, prompt: str, context: str, topic_id: str | None = None) -> dict:
    """与 live.service.generate_question 同一套提示词 / 模型出口 / 校验，只是不落库：返回规范化后的题目字段。"""
    book = pack.book.title if getattr(pack, "book", None) else ""
    ctx = live_service._generate_context(pack, context, topic_id if topic_id and pack.topic(topic_id) else None)
    instructions = prompts.build("live_question", {"prompt": prompt, "context": ctx, "book": book})
    err = ""
    for attempt in range(2):
        user_msg = prompt if not err else f"{prompt}\n\n上一次的输出不合格（{err}），请严格按要求只输出一个 JSON 对象。"
        try:
            raw = await asyncio.wait_for(
                live_service._model("question", instructions=instructions, input=user_msg),
                timeout=live_service.GENERATE_TIMEOUT,
            )
        except Exception as e:  # noqa: BLE001
            err = type(e).__name__
            log.warning("出题调用失败（第 %d 次）：%s: %s", attempt + 1, err, e)
            continue
        try:
            obj = live_service._parse_json(raw)
            return live_service.normalize_question(obj.get("kind"), obj.get("stem"), obj.get("options"),
                                                   obj.get("answer"), obj.get("explanation"), obj.get("book_page"))
        except (ValueError, live_service.LiveError) as e:
            err = e.message if isinstance(e, live_service.LiveError) else str(e)
            log.warning("出题输出不合格（第 %d 次）：%s", attempt + 1, err)
    raise live_service.LiveError(502, f"这一组没出好题（{err}）")


async def _fake_model(kind, *, instructions, input):
    """--fake：不联网的占位题（判断题），题干带上这组的页码与首行，便于核对分组。"""
    m = re.search(r"第 (\d+)(?:～(\d+))? 页：", instructions)
    rng = f"{m.group(1)}～{m.group(2)}" if m and m.group(2) else (m.group(1) if m else "?")
    first = re.search(r"【第 \d+ 页】\n(.+)", instructions)
    head = first.group(1).strip()[:24] if first else "这几页"
    return json.dumps({
        "kind": "truefalse", "stem": f"（假模型占位）课件第 {rng} 页讲到了「{head}」。", "options": None,
        "answer": "对", "explanation": "假模型生成的占位题，只用来走通 live_drafts → live_import 流程。", "book_page": None,
    }, ensure_ascii=False)


def to_draft(fields: dict, g: Group) -> dict:
    d = {k: fields.get(k) for k in FIELDS if k != "source"}
    d["source"] = "ai"
    d["slides"] = [g.start, g.end]
    return d


async def _draft_all(pack: Pack, todo: list[Group], base_prompt: str, title: str) -> tuple[list[dict], int]:
    drafts: list[dict] = []
    asked: list[str] = []
    for i, g in enumerate(todo, 1):
        prompt = base_prompt
        if asked:  # 让后面的题别和前面的重复
            prompt += "\n已经出过的题（不要重复考同一点）：\n" + "\n".join(f"- {s[:60]}" for s in asked[-6:])
        try:
            fields = await draft_question(pack, prompt, group_context(g, title), g.topic or None)
        except live_service.LiveError as e:
            print(f"  ✗ {g.label}：{e.message}")
            continue
        asked.append(fields["stem"])
        drafts.append(to_draft(fields, g))
        ans = fields["answer"]
        print(f"  ✓ {g.label}  [{fields['kind']}] {fields['stem'][:50]}  答案 {ans}")
    return drafts, len(todo) - len(drafts)


HEADER = """# 随堂题草稿（scripts.live_drafts 生成）。每项 = POST /api/live/{id}/questions 的请求体 + slides: [起, 止]（出自课件哪几页）。
# 老师看过、改过（删掉不要的项、改题干 / 选项 / 答案）后录入课堂：
#   python -m scripts.live_import --live <课堂 id> --file <本文件> --login 用户名:密码 [--base http://127.0.0.1:8000]
# kind: choice（answer 写 A～D）/ truefalse（answer 写 对 / 错，options: null）/ fill（answer 多个等价写法用 | 分隔）。
"""


def write_yaml(path: Path, drafts: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    body = yaml.safe_dump(drafts, allow_unicode=True, sort_keys=False, width=1000, default_flow_style=None)
    path.write_text(HEADER + body, encoding="utf-8")


async def run_async(argv: list[str] | None = None) -> dict:
    ap = argparse.ArgumentParser(prog="python -m scripts.live_drafts", description="按课件页让小灯出随堂题草稿")
    ap.add_argument("--pptx", required=True)
    ap.add_argument("--every", type=int, default=5, help="每几页出一道（默认 5）")
    ap.add_argument("--pages", default=None, help="页区间，如 2-29（默认全部）")
    ap.add_argument("--out", default=str(DATA_DIR / "live_drafts.yaml"), help="输出 yaml（默认 data/live_drafts.yaml）")
    ap.add_argument("--title", default="本次课课件", help="上下文里怎么称呼这份课件")
    ap.add_argument("--chapter", type=int, default=None, help="章号：按 ingest_slides 的规则推每组的知识点，带上该节要点")
    ap.add_argument("--prompt", default=DEFAULT_PROMPT, help="给小灯的出题要求（每组相同）")
    ap.add_argument("--limit", type=int, default=None, help="最多出几道（先试 2 道）")
    ap.add_argument("--pack", default=None)
    ap.add_argument("--fake", action="store_true", help="用不联网的假模型（占位判断题），走通流程用")
    ap.add_argument("--dry-run", action="store_true", help="只打印分组，不调模型、不写文件")
    args = ap.parse_args(argv)

    pptx = Path(args.pptx)
    if not pptx.exists():
        raise SystemExit(f"找不到课件：{pptx}")
    pack = load_pack(args.pack) if args.pack else get_active_pack()
    pages = slide_pages(pptx)
    rng = parse_pages(args.pages, len(pages))
    groups = make_groups(pages, args.every, rng)
    _assign_topics(pack, pages, groups, args.chapter)
    todo = [g for g in groups if g.chars >= MIN_GROUP_CHARS]
    if args.limit is not None:
        todo = todo[: max(0, args.limit)]
    print(f"{pptx.name}：共 {len(pages)} 页，取第 {rng[0]}～{rng[1]} 页，每 {args.every} 页一组 → {len(groups)} 组"
          + (f"，本次出 {len(todo)} 道" if not args.dry_run else "（dry-run，不调模型）"))
    for i, g in enumerate(groups, 1):
        skip = "  （文字太少，跳过）" if g.chars < MIN_GROUP_CHARS else ""
        heads = " / ".join(p.head[:14] for p in g.pages if p.text)[:70]
        topic = f"  [{g.topic}]" if g.topic else ""
        print(f"  #{i:<2} {g.label:<12} {len(g.pages)} 页 {g.chars:>5} 字{topic}  {heads}{skip}")
    result = {"groups": groups, "todo": todo, "drafts": []}
    if args.dry_run:
        return result

    real_model = live_service._model
    if args.fake:
        live_service._model = _fake_model
    try:
        drafts, failed = await _draft_all(pack, todo, args.prompt, args.title)
    finally:
        live_service._model = real_model
    out = Path(args.out)
    write_yaml(out, drafts)
    print(f"写入 {out}：{len(drafts)} 道草稿（{failed} 组失败）")
    result["drafts"] = drafts
    result["out"] = out
    return result


def run(argv: list[str] | None = None) -> dict:
    return asyncio.run(run_async(argv))


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    run()


if __name__ == "__main__":
    main()
