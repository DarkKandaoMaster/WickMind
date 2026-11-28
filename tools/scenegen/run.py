"""游戏版内容流水线入口（施工-游戏 §6）。

  python tools/scenegen/run.py --textbook ys-xxkj-g5 --units u5 [--lessons u5-1,u5-2] \
      [--steps plan,images,quiz,games,stories,voice] [--force] [--maps] [--quiz-topics sorting,data|all]

步骤（默认全做，顺序固定）：plan → images → quiz → games → stories → write → voice → check
- 每步可单独重跑、有缓存（输入没变就跳过）；--force 忽略缓存重做（手写样板 yaml 仍然不覆盖）。
- write（把草稿 + 插画校验结果 + 小游戏 / 绘本落成 scenes/<tb>/lessons/<lesson>.yaml）在任何步骤之后都会跑。
- 日志与花费估计：data/logs/scenegen-<时间>.json。
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import common  # noqa: E402
from common import RUN, light_pack, select_lessons  # noqa: E402

ALL_STEPS = ["plan", "images", "quiz", "games", "stories", "voice"]


async def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="WickMind 游戏版内容流水线")
    ap.add_argument("--textbook", required=True)
    ap.add_argument("--units", default="", help="逗号分隔的单元 id；不给 = 全书")
    ap.add_argument("--lessons", default="", help="逗号分隔的课 id；不给 = 所选单元的全部课")
    ap.add_argument("--steps", default=",".join(ALL_STEPS))
    ap.add_argument("--force", action="store_true", help="忽略缓存重做（手写样板不覆盖）")
    ap.add_argument("--maps", action="store_true", help="images 步骤顺带给没有地图的单元生成闯关地图")
    ap.add_argument("--quiz-topics", default="", help="题库额外覆盖的知识点（逗号分隔，或 all = 本学段全部知识点）")
    ap.add_argument("--no-check", action="store_true", help="跳过最后的 load_pack 校验")
    a = ap.parse_args(argv)
    steps = [s.strip() for s in a.steps.split(",") if s.strip()]
    bad = [s for s in steps if s not in ALL_STEPS]
    if bad:
        print("不认识的步骤：", bad)
        return 2
    RUN.args = vars(a)
    pack = light_pack()
    tb = pack.textbook(a.textbook)
    if tb is None:
        print("没有这本教材：", a.textbook)
        return 2
    units = [x for x in a.units.split(",") if x] or None
    lessons = [x for x in a.lessons.split(",") if x] or None
    sel = select_lessons(tb, units, lessons)
    if not sel:
        print("没有选中任何课")
        return 2
    RUN.note("run", f"{tb.id}：{len(sel)} 课", lessons=",".join(ls.id for _, ls in sel), steps=",".join(steps))

    async def timed(name, coro):
        t0 = time.time()
        res = await coro
        RUN.steps[name] = {"seconds": round(time.time() - t0, 1), **(res if isinstance(res, dict) else {})}
        RUN.save()

    try:
        if "plan" in steps:
            import plan

            async def do_plan():
                res = await asyncio.gather(*(plan.plan_lesson(tb, u, ls, force=a.force) for u, ls in sel
                                             if not protected(tb.id, ls.id)), return_exceptions=True)
                errs = [str(r) for r in res if isinstance(r, Exception)]
                for e in errs:
                    RUN.problem("plan", e[:500])
                return {"lessons": len(res), "failed": len(errs)}

            await timed("plan", do_plan())
        if "images" in steps:
            import images

            await timed("images", images.run(tb, sel, force=a.force, maps=a.maps, units=units))
        if "quiz" in steps:
            import quiz

            await timed("quiz", quiz.run(tb, sel, force=a.force, extra=a.quiz_topics))
        if "games" in steps:
            import games

            await timed("games", games.run(tb, sel, force=a.force))
        if "stories" in steps:
            import stories

            await timed("stories", stories.run(tb, sel, force=a.force))
        import assemble

        await timed("write", assemble.run(tb, sel))
        if "voice" in steps:
            import voice

            await timed("voice", voice.run(tb, sel, force=a.force, units=units))
        if not a.no_check:
            import assemble

            await timed("check", assemble.check(tb, sel))
    finally:
        p = RUN.save()
        t = RUN.totals()
        print(f"\n花费估计 ≈ {t['usd']} 美元；用时 {time.time() - RUN.started:.0f} s；日志 {p}")
        for m, v in t["by_model"].items():
            print(f"  {m}: {v}")
        if RUN.problems:
            print(f"\n问题 {len(RUN.problems)} 条：")
            for x in RUN.problems:
                print("  -", x)
    return 0


def protected(tb_id: str, lesson_id: str) -> bool:
    """手写的场景 yaml（没有 scenegen 标记）不策划、不覆盖。"""
    p = common.PACK_DIR / "scenes" / tb_id / "lessons" / f"{lesson_id}.yaml"
    return not common.is_generated(p)


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
