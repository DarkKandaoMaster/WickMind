"""校验课程包题库 packs/<pack>/quiz_bank/*.yaml。

用法（在 backend/ 目录下）：
  python -m scripts.verify_bank                          # settings.toml 的 default_pack
  python -m scripts.verify_bank --pack data-structures
  python -m scripts.verify_bank --pack-dir ../packs/data-structures --chapters 5 --strict

检查（任何一条不过 → 非零退出）：
  - 每个文件：YAML 语法、topic 与文件名一致、每题按题型的字段校验（见 app/agent/quizbank.py 顶部字段表）；
  - id 跨文件全局唯一；
  - tree 能按扩展先序串解析；tree_order 若写了 answer，必须与 app/ds/tree.py 重算的序列一致；
  - fill / steps 写了 derive 又写了 answers / answer 的，两者必须一致；答案非空；resolve 能成功；
  - topic 在 syllabus.yaml 里存在（找不到 syllabus 时跳过这条）；
  - 写了 lessons（["<textbook_id>/<lesson_id>", …]）的题：教材存在、教材里有这一课、这一课映射了本题的知识点；
    题目写了 profiles 的，教材的学段要在 profiles 里（否则这一课永远抽不到它）。课程包加载失败时这条记为错误。
覆盖统计（默认只警告，--strict 时算错误）：
  - 每节题数：必修节 ≥ --min（默认 8），选学节（syllabus optional: true）≥ --min-optional（默认 4）；
  - tags 覆盖：concept / trace / simulate / complexity 各至少 1 题；该节 steps 里没有 code（概念节）时可以没有 trace；
  - --chapters 5,6：这些章里没有题库文件的节也列为缺题。
fill 题写了 verify: run 的：C 运行器接入（quiz.verify_hook）前只打印"待 C 运行器校验"。
quiz_bank 目录不存在或为空：打印提示，正常退出。
"""

from __future__ import annotations

import argparse
import asyncio
import inspect
import sys
from collections import Counter
from pathlib import Path

import yaml

from app.agent import quizbank
from app.packs.loader import default_pack_id
from app.config import PACKS_DIR

TAG_CN = {"concept": "概念", "trace": "追踪", "simulate": "模拟", "complexity": "复杂度"}


def _syllabus(pack_dir: Path) -> dict[str, dict]:
    """topic_id → {number, title, optional, steps, chapter}；没有 syllabus.yaml 返回 {}。"""
    path = pack_dir / "syllabus.yaml"
    if not path.is_file():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or []
    chapters = data.get("chapters") if isinstance(data, dict) else data
    out: dict[str, dict] = {}
    for ci, ch in enumerate(chapters or [], start=1):
        if not isinstance(ch, dict):
            continue
        cnum = str(ch.get("number") or ci)
        for t in ch.get("topics") or []:
            if isinstance(t, dict) and t.get("id"):
                out[t["id"]] = {
                    "number": str(t.get("number") or ""),
                    "title": t.get("title") or "",
                    "optional": bool(t.get("optional")),
                    "steps": t.get("steps"),
                    "chapter": cnum,
                }
    return out


def _run_hook(item: dict):
    from app.agent.generators import quiz

    if quiz.verify_hook is None:
        return None
    res = quiz.verify_hook(item)
    if inspect.isawaitable(res):
        res = asyncio.run(res)
    return res if res is not None else []


def _load_pack(pack_dir: Path):
    """按目录加载课程包（核对 lessons 用）；失败返回 (None, 错误信息)。"""
    from app.packs.loader import load_pack

    try:
        return load_pack(pack_dir.name, base_dir=pack_dir.parent), None
    except Exception as e:  # noqa: BLE001
        return None, f"{type(e).__name__}: {e}"


def check_lessons(it: dict, topic: str, pack, where: str) -> list[str]:
    """题目 lessons 字段：每一课 "<textbook>/<lesson>" 要存在且映射了 topic；profiles 要含教材学段。"""
    errs: list[str] = []
    label = f"{where} 题 {it['id']}"
    for ref in it.get("lessons") or []:
        tb_id, _, ls_id = ref.partition("/")
        tb = pack.textbook(tb_id)
        if tb is None:
            errs.append(f"{label}：lessons 里的教材 {tb_id} 不存在（{ref}）")
            continue
        hit = tb.lesson(ls_id)
        if hit is None:
            errs.append(f"{label}：教材 {tb_id} 没有课 {ls_id}（{ref}）")
            continue
        if topic not in hit[1].topics:
            errs.append(f"{label}：{ref}（{hit[1].number} {hit[1].title}）没有映射知识点 {topic}"
                        f"（映射的是 {hit[1].topics or '无'}）")
        profiles = it.get("profiles") or []
        if profiles and tb.profile not in profiles:
            errs.append(f"{label}：{ref} 属于学段 {tb.profile}，不在题目的 profiles {profiles} 里")
    return errs


def check_item(it: dict, where: str) -> list[str]:
    """单题的答案一致性检查（字段校验已在 load_file 里做过）。返回错误列表。"""
    errs: list[str] = []
    label = f"{where} 题 {it['id']}"
    t = it["type"]
    try:
        if t == "tree_order" and it.get("answer") not in (None, "", []):
            given = it["answer"]
            given = [str(x) for x in given] if isinstance(given, list) else [c for c in str(given) if not c.isspace() and c not in ",，、→>"]
            want = quizbank.tree_order_answer(it["tree"], it["order"])
            if given != want:
                errs.append(f"{label}：answer {' '.join(given)} 与重算的 {it['order']} 序列 {' '.join(want)} 不一致")
        if t == "fill" and it.get("derive") and it.get("answers"):
            want = quizbank.derive_answer(it["derive"], it.get("tree"), it.get("array"))
            mode = it.get("normalize") if it.get("normalize") not in (None, "nospace") else quizbank._DERIVE_MODE[it["derive"]]
            if quizbank.normalize_answer(want, mode) not in {quizbank.normalize_answer(a, mode) for a in it["answers"]}:
                errs.append(f"{label}：answers {it['answers']} 与 derive: {it['derive']} 算出的 {want} 不一致")
        if t == "steps":
            for k, r in enumerate(it.get("rows") or [], start=1):
                if r.get("derive") and r.get("answer") not in (None, "", []):
                    want = quizbank.derive_answer(r["derive"], it.get("tree"), it.get("array"))
                    mode = r.get("normalize") or it.get("normalize") or "nospace"
                    mode = quizbank._DERIVE_MODE[r["derive"]] if mode == "nospace" else mode
                    got = {quizbank.normalize_answer(a, mode) for a in quizbank._as_list(r["answer"])}
                    if quizbank.normalize_answer(want, mode) not in got:
                        errs.append(f"{label}：第 {k} 行 answer {r['answer']} 与 derive: {r['derive']} 算出的 {want} 不一致")
        quizbank.resolve(it)
    except (ValueError, KeyError) as e:
        errs.append(f"{label}：{e}")
    return errs


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="校验课程包题库 quiz_bank/*.yaml")
    ap.add_argument("--pack", default=None, help="课程包 id，默认 settings.toml 的 default_pack")
    ap.add_argument("--pack-dir", default=None, help="直接给课程包目录（优先于 --pack）")
    ap.add_argument("--min", type=int, default=8, help="必修节最少题数（默认 8）")
    ap.add_argument("--min-optional", type=int, default=4, help="选学节最少题数（默认 4）")
    ap.add_argument("--chapters", default="", help="逗号分隔的章号：这些章里没有题库的节也报缺题，如 5")
    ap.add_argument("--strict", action="store_true", help="题数 / tags 覆盖不足也算错误")
    args = ap.parse_args(argv)

    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except AttributeError:
            pass
    pack_dir = Path(args.pack_dir) if args.pack_dir else PACKS_DIR / (args.pack or default_pack_id())
    bdir = quizbank.bank_dir(pack_dir)
    files = sorted(bdir.glob("*.yaml")) if bdir.is_dir() else []
    if not files:
        print(f"{bdir} 不存在或没有 *.yaml，跳过（题库还没写）。")
        return 0

    syl = _syllabus(pack_dir)
    pack = None
    pack_err: str | None = None
    errors: list[str] = []
    warnings: list[str] = []
    pending_run: list[str] = []
    seen: dict[str, str] = {}
    stats: dict[str, list[dict]] = {}

    for path in files:
        try:
            topic, items = quizbank.load_file(path)
        except quizbank.BankError as e:
            errors.append(str(e))
            continue
        if syl and topic not in syl:
            errors.append(f"{path.name}：topic {topic} 不在 syllabus.yaml 里")
        for it in items:
            if it["id"] in seen and seen[it["id"]] != path.name:
                errors.append(f"{path.name} 题 {it['id']}：id 与 {seen[it['id']]} 里的题重复（id 要全局唯一）")
            seen.setdefault(it["id"], path.name)
            errors += check_item(it, path.name)
            if it.get("lessons"):
                if pack is None and pack_err is None:
                    pack, pack_err = _load_pack(pack_dir)
                    if pack_err:
                        errors.append(f"课程包加载失败，lessons 没法核对：{pack_err}")
                if pack is not None:
                    errors += check_lessons(it, topic, pack, path.name)
            if it["type"] == "fill" and it.get("verify") == "run":
                try:
                    res = _run_hook(it)
                except Exception as e:  # noqa: BLE001
                    errors.append(f"{path.name} 题 {it['id']}：C 运行器校验出错：{e}")
                    continue
                if res is None:
                    pending_run.append(f"{path.name} 题 {it['id']}")
                else:
                    mode = it.get("normalize") or "nospace"
                    got = quizbank.normalize_answer(res[0] if res else "", mode)
                    if got != quizbank.normalize_answer((it.get("answers") or [""])[0], mode):
                        errors.append(f"{path.name} 题 {it['id']}：代码真跑输出 {res[0] if res else '(空)'!r} 与 answers[0] {it['answers'][0]!r} 不一致")
        stats[topic] = items

    # ---- 覆盖统计
    chapters = {c.strip() for c in args.chapters.split(",") if c.strip()}
    topics = list(stats)
    if chapters:
        topics += [tid for tid, info in syl.items() if info["chapter"] in chapters and tid not in stats]

    def sort_key(tid: str):
        num = syl.get(tid, {}).get("number") or ""
        parts = [int(p) if p.isdigit() else 0 for p in num.split(".")] if num else [999]
        return parts, tid

    n_lesson = sum(1 for v in stats.values() for it in v if it.get("lessons"))
    print(f"题库：{bdir}（{len(files)} 个文件，{sum(len(v) for v in stats.values())} 题，其中 {n_lesson} 题限定了课）\n")
    print(f"{'节号':<6}{'知识点':<28}{'题数':>4}  {'概念':>3}{'追踪':>4}{'模拟':>4}{'复杂度':>5}  难度1/2/3   题型")
    for tid in sorted(set(topics), key=sort_key):
        info = syl.get(tid, {})
        items = stats.get(tid, [])
        tags = Counter(t for it in items for t in it.get("tags") or [])
        diff = Counter(it.get("difficulty", 2) for it in items)
        types = Counter(it["type"] for it in items)
        print(f"{info.get('number', '') or '-':<6}{tid:<28}{len(items):>4}  {tags['concept']:>3}{tags['trace']:>4}{tags['simulate']:>4}{tags['complexity']:>5}"
              f"  {diff[1]}/{diff[2]}/{diff[3]:<7} {', '.join(f'{k}×{v}' for k, v in sorted(types.items()))}")
        need = args.min_optional if info.get("optional") else args.min
        if len(items) < need:
            warnings.append(f"{info.get('number') or ''} {tid}：只有 {len(items)} 题（要求 ≥ {need}）")
        steps = info.get("steps")
        concept_only = isinstance(steps, list) and "code" not in steps
        required_tags = [t for t in quizbank.TAGS if not (t == "trace" and concept_only)]
        missing = [TAG_CN[t] for t in required_tags if not tags[t]]
        if items and missing:
            warnings.append(f"{info.get('number') or ''} {tid}：缺 {'、'.join(missing)} 类题")

    if pending_run:
        print(f"\n待 C 运行器校验（verify: run，{len(pending_run)} 题）：")
        for p in pending_run:
            print(f"  - {p}")
    if warnings:
        print(f"\n覆盖{'错误' if args.strict else '提醒'}（{len(warnings)}）：")
        for w in warnings:
            print(f"  - {w}")
    if errors:
        print(f"\n错误（{len(errors)}）：")
        for e in errors:
            print(f"  - {e}")
    bad = bool(errors) or (args.strict and bool(warnings))
    print("\n" + ("未通过。" if bad else "通过。"))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
