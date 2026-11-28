"""第 4 步 小游戏：策划里的 play 配置 → validate_config → render_game → 无头 Chrome #autosolve（3 星通关）→ games/<topic>.<profile>.<id>.yaml。

- id = <教材>-<课>（例：ys-xxkj-g5-u5-1），模板名写在 yaml 的 template 里。
- 没通过：把问题贴给 gpt-6.2-astra 改一次配置再测；还不过就不写（场景里不放"玩一玩"），记问题。
- 渲染页存 data/scenegen/<tb>/<lesson>/game.html，可以直接用浏览器打开玩。
"""

from __future__ import annotations

import asyncio
import json
import sys

from common import (
    GEN_MARK, PACK_DIR, PLANNER_MODEL, ROOT, RUN, Fatal, Flow, dump_yaml, is_low, lesson_work, read_json, respond_json, sha,
    write_json, write_text,
)
from plan import load_plan, low_game_problems

from app.agent import games as games_mod  # noqa: E402
from app.agent.generators.base import theme_css  # noqa: E402

sys.path.insert(0, str(ROOT / "tools"))
CHROME_OK = True
try:
    from game_check import CHROME, autosolve  # noqa: E402
    CHROME_OK = CHROME.is_file()
except Exception:  # noqa: BLE001
    CHROME_OK = False

_chrome_sem = asyncio.Semaphore(3)


async def solve(html: str, path) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(html, encoding="utf-8")
    if not CHROME_OK:
        return "跳过（没有 Chrome）"
    async with _chrome_sem:
        res = await asyncio.to_thread(autosolve, path.as_uri())
        if res.startswith("失败（Chrome") or res.startswith("失败（Timeout") or res.startswith("失败（OSError"):
            res = await asyncio.to_thread(autosolve, path.as_uri())     # Chrome 本身偶发失败：再跑一次，不算配置问题
        return res


def _yaml_cfg(cfg: dict) -> dict:
    """小对象写成一行，读起来像手写样板。"""
    out = {}
    for k, v in cfg.items():
        if isinstance(v, list) and v and all(isinstance(x, dict) for x in v):
            out[k] = [Flow(x) for x in v]
        else:
            out[k] = v
    return out


async def one(tb, lesson, *, force: bool) -> dict | None:
    pd = load_plan(tb.id, lesson.id)
    if not pd:
        RUN.mark(tb.id, lesson.id, "games", "skip：没有策划结果" if lesson.topics else "skip：暂未收录")
        return None
    act = next((a for a in pd["plan"]["activities"] if a["kind"] == "play"), None)
    if not act:
        RUN.mark(tb.id, lesson.id, "games", "skip：策划里没有小游戏")
        return None
    low = is_low(pd["profile"])
    from assemble import game_id

    topic = act.get("topic") or pd["topics"][0]
    gid = game_id(tb.id, lesson.id)
    tmpl = act["template"]
    cfg = {k: v for k, v in act["config"].items() if k != "style"}
    cfg = {"style": pd["style"], **cfg}
    work = lesson_work(tb.id, lesson.id)
    state_p = work / "game.json"
    state = read_json(state_p, {})
    out = PACK_DIR / "games" / f"{topic}.{pd['profile']}.{gid}.yaml"
    key = sha(tmpl, cfg)
    if not force and state.get("key") == key and state.get("ok") and out.is_file():
        RUN.note("games", f"{lesson.id} 缓存命中（{tmpl}）")
        RUN.mark(tb.id, lesson.id, "games", f"cached（{tmpl}）")
        return state
    result, errs = "", []
    for k in range(2):
        errs = games_mod.validate_config(tmpl, cfg) + (low_game_problems(tmpl, cfg) if low else [])
        if not errs:
            html = games_mod.render_game(tmpl, cfg, theme_css())
            result = await solve(html, work / "game.html")
            if result == "3 星" or result.startswith("跳过"):
                break
            errs = [f"自动通关结果：{result}"]
        RUN.note("games", f"{lesson.id} {tmpl} 第 {k + 1} 次不合格", why="；".join(errs)[:200])
        if k == 0:
            fixed = await respond_json(
                PLANNER_MODEL,
                "你在修一个教学小游戏的配置 JSON。按模板 schema 改正问题，保持教学内容正确、贴合原意。只输出改好的完整配置 JSON。",
                f"模板：{tmpl}\n问题：{'；'.join(errs)}\n原配置：{json.dumps(cfg, ensure_ascii=False)}",
                kind="game-fix",
                check=lambda c: (games_mod.validate_config(tmpl, {**c, "style": pd["style"]})
                                 + (low_game_problems(tmpl, c) if low else [])) if isinstance(c, dict) else ["要对象"],
            )
            cfg = {**fixed, "style": pd["style"]}
    ok = result == "3 星" or result.startswith("跳过")
    state = {"key": key, "ok": ok, "id": gid, "template": tmpl, "topic": topic, "result": result, "errors": errs}
    if ok:
        body = {"template": tmpl, "config": _yaml_cfg({k: v for k, v in cfg.items() if k != "style"})}
        head = (f"{GEN_MARK}（tools/scenegen/games.py）：{tb.label()} {lesson.number} {lesson.title} 的「玩一玩」\n"
                f"# 模板 backend/app/agent/templates/generators/games/{tmpl}.html（配置说明见模板顶部）；无头 Chrome 自动通关：{result}")
        write_text(out, dump_yaml(body, head))
        RUN.note("games", f"{lesson.id} {tmpl} 通过（{result}）")
        RUN.mark(tb.id, lesson.id, "games", f"ok（{tmpl} {result}）")
    else:
        RUN.problem("games", f"{tb.id}/{lesson.id} 小游戏 {tmpl} 没通过：{'；'.join(errs)}")
        RUN.mark(tb.id, lesson.id, "games", f"FAIL：{tmpl} 没通过自动通关，场景里不放玩一玩")
    write_json(state_p, state)
    return state


async def run(tb, sel, *, force: bool = False) -> dict:
    res = await asyncio.gather(*(one(tb, ls, force=force) for _, ls in sel), return_exceptions=True)
    ok = fail = 0
    for (_, ls), r in zip(sel, res):
        if isinstance(r, Exception):
            fail += 1
            RUN.problem("games", f"{tb.id}/{ls.id}：{r!r}"[:400])
            RUN.mark(tb.id, ls.id, "games", f"FAIL：{r!r}")
            if isinstance(r, Fatal):
                raise r
        elif r:
            ok += bool(r.get("ok"))
            fail += not r.get("ok")
    return {"ok": ok, "failed": fail, "chrome": CHROME_OK}
