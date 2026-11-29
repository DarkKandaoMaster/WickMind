"""游戏版内容流水线入口（施工-游戏 §6）。

  # 教材：一本或几本（逗号分隔，按顺序一本一本跑）；--units 不写或写 all = 全书
  python tools/scenegen/run.py --textbook ys-xxkj-g5[,ys-xxkj-g3] [--units u1,u2|all] [--lessons u5-1,u5-2] \
      [--steps plan,images,quiz,games,stories,voice] [--force] [--maps] [--quiz-topics sorting,data|all]
  # 全部知识点的通用题（不依赖教材）：每个学段可见的每个知识点保证 ≥ 8 道不带 lessons 的题
  python tools/scenegen/run.py --quiz-all [--profiles p1,p2,p3,p4] [--topics privacy,pixels] [--force]

步骤（默认全做，顺序固定）：plan → images → quiz → games → stories → write → voice → check
- 每步可单独重跑、有缓存；--force 忽略缓存重做（手写样板 yaml 仍然不覆盖）。
- 无人值守：单课某一步失败只记进问题清单，别的课、后面的步骤照跑；某一步整体出错也只记问题、接着跑下一步；
  接口超时 / 429 / 5xx 指数退避重试（common.api）；key 无效 / 额度用完 = 致命错误，停下（已完成的照常落盘）。
  中途被打断：重跑同一条命令，靠各步缓存续上。
- 跑完打印并写日志：每课各步结果、问题清单、花费估计（本次 + 历次累计）。
  日志 data/logs/scenegen-<时间>.json（每 30 s 自动存一次）+ 同名 .txt（人看的汇总）。
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import common  # noqa: E402
from common import RUN, Fatal, light_pack, select_lessons  # noqa: E402

ALL_STEPS = ["plan", "images", "quiz", "games", "stories", "voice"]
EXTRA_STEPS = ["materials"]   # 不在默认步骤里，要用 --steps materials 显式点名（学习资料：讲义 / 课件 / 习题，见 materials.py）


async def _step(name: str, coro_fn) -> bool:
    """跑一步；整步出错只记问题（Fatal 往上抛）。返回是否该继续。"""
    t0 = time.time()
    try:
        res = await coro_fn()
        RUN.steps[name] = {"wall_s": round(time.time() - t0, 1), **(res if isinstance(res, dict) else {})}
    except Fatal:
        raise
    except Exception as e:  # noqa: BLE001
        RUN.problem(name.split(":")[-1], f"{name} 整步出错（跳过，接着跑后面的步骤）：{e!r}\n{traceback.format_exc()[-1200:]}")
        RUN.steps[name] = {"wall_s": round(time.time() - t0, 1), "error": repr(e)[:500]}
    RUN.save()
    return not RUN.fatal


async def run_textbook(tb, a, steps: list[str], units: list[str] | None, lessons: list[str] | None) -> None:
    sel = select_lessons(tb, units, lessons)
    if not sel:
        RUN.problem("run", f"{tb.id}：没有选中任何课")
        return
    mapped = sum(1 for _, ls in sel if ls.topics)
    RUN.note("run", f"{tb.id}（{tb.profile}）：{len(sel)} 课，其中已映射 {mapped} 课（暂未收录的课只用通用场景）",
             steps=",".join(steps))
    for _, ls in sel:
        RUN.lessons.setdefault(f"{tb.id}/{ls.id}", {} if ls.topics else {"plan": "skip：暂未收录"})
    unit_ids = None if not units or "all" in units else units
    p = f"{tb.id}:"
    if "plan" in steps:
        import plan

        async def do_plan():
            todo = [(u, ls) for u, ls in sel if not protected(tb.id, ls.id)]
            for _, ls in sel:
                if protected(tb.id, ls.id):
                    RUN.mark(tb.id, ls.id, "plan", "skip：手写样板")
            res = await asyncio.gather(*(plan.plan_lesson(tb, u, ls, force=a.force) for u, ls in todo),
                                       return_exceptions=True)
            errs = 0
            for (_, ls), r in zip(todo, res):
                if isinstance(r, Exception):
                    errs += 1
                    RUN.problem("plan", f"{tb.id}/{ls.id}：{r!r}"[:500])
                    RUN.mark(tb.id, ls.id, "plan", f"FAIL：{r!r}")
                    if isinstance(r, Fatal):
                        raise r
            return {"lessons": len(res), "failed": errs}

        if not await _step(p + "plan", do_plan):
            return
    if "images" in steps:
        import images

        if not await _step(p + "images", lambda: images.run(tb, sel, force=a.force, maps=a.maps, units=unit_ids)):
            return
    if "quiz" in steps:
        import quiz

        if not await _step(p + "quiz", lambda: quiz.run(tb, sel, force=a.force, extra=a.quiz_topics)):
            return
    if "games" in steps:
        import games

        if not await _step(p + "games", lambda: games.run(tb, sel, force=a.force)):
            return
    if "stories" in steps:
        import stories

        if not await _step(p + "stories", lambda: stories.run(tb, sel, force=a.force)):
            return
    import assemble

    if not await _step(p + "write", lambda: assemble.run(tb, sel)):
        return
    if "voice" in steps:
        import voice

        if not await _step(p + "voice", lambda: voice.run(tb, sel, force=a.force, units=unit_ids)):
            return
    if "materials" in steps:
        import materials

        if not await _step(p + "materials", lambda: materials.run(tb, sel, force=a.force)):
            return
    if not a.no_check:
        await _step(p + "check", lambda: assemble.check(tb, sel))


async def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="WickMind 游戏版内容流水线")
    ap.add_argument("--textbook", default="", help="教材 id，几本用逗号分隔（按顺序串行跑）")
    ap.add_argument("--units", default="", help="逗号分隔的单元 id；不给或 all = 全书")
    ap.add_argument("--lessons", default="", help="逗号分隔的课 id；不给 = 所选单元的全部课")
    ap.add_argument("--steps", default=",".join(ALL_STEPS))
    ap.add_argument("--force", action="store_true", help="忽略缓存重做（手写样板不覆盖）")
    ap.add_argument("--maps", action="store_true", help="images 步骤顺带给所选单元画闯关地图（已有的不重画）")
    ap.add_argument("--quiz-topics", default="", help="教材流水线里额外补通用题的知识点（逗号分隔，或 all = 本学段全部知识点）")
    ap.add_argument("--quiz-all", action="store_true", help="全部知识点 × 学段的通用题（≥ 8 道 / 个）")
    ap.add_argument("--profiles", default="", help="--quiz-all 只做这些学段（逗号分隔）")
    ap.add_argument("--topics", default="", help="--quiz-all 只做这些知识点（逗号分隔）")
    ap.add_argument("--no-check", action="store_true", help="跳过最后的 load_pack 校验")
    a = ap.parse_args(argv)
    steps = [s.strip() for s in a.steps.split(",") if s.strip()]
    bad = [s for s in steps if s not in ALL_STEPS + EXTRA_STEPS]
    if bad:
        print("不认识的步骤：", bad)
        return 2
    if not a.textbook and not a.quiz_all:
        print("要 --textbook 或 --quiz-all")
        return 2
    RUN.args = vars(a)
    pack = light_pack()
    tbs = []
    for tid in [x.strip() for x in a.textbook.split(",") if x.strip()]:
        tb = pack.textbook(tid)
        if tb is None:
            print("没有这本教材：", tid)
            return 2
        tbs.append(tb)
    units = [x for x in a.units.split(",") if x] or None
    lessons = [x for x in a.lessons.split(",") if x] or None
    code = 0
    try:
        for tb in tbs:
            await run_textbook(tb, a, steps, units, lessons)
            if RUN.fatal:
                break
        if a.quiz_all and not RUN.fatal:
            import quiz

            profiles = [x for x in a.profiles.split(",") if x] or None
            topics = [x for x in a.topics.split(",") if x] or None
            await _step("quiz-all", lambda: quiz.run_all(profiles, topics, force=a.force))
    except Fatal as e:
        RUN.fatal = RUN.fatal or str(e)
    except KeyboardInterrupt:
        RUN.problem("run", "被手动中断（重跑同一条命令会靠缓存续上）")
        code = 130
    finally:
        p = RUN.save()
        rep = RUN.report()
        p.with_suffix(".txt").write_text(rep + "\n", encoding="utf-8")
        print("\n" + rep)
        print(f"\n日志：{p}（汇总 {p.with_suffix('.txt').name}）")
    if RUN.fatal:
        return 3
    return code


def protected(tb_id: str, lesson_id: str) -> bool:
    """手写的场景 yaml（没有 scenegen 标记）不策划、不覆盖。"""
    p = common.PACK_DIR / "scenes" / tb_id / "lessons" / f"{lesson_id}.yaml"
    return not common.is_generated(p)


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
