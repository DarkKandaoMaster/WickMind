"""课堂（/api/live）冒烟 + 小并发压测：老师开课 → 手写一题（+ 小灯出一题）→ 发题 → N 个学生并发轮询 / 作答 → 统计 → 结束。

    python tools/live_smoke.py (--login 用户名:密码 | --register 用户名:密码:姓名:老师邀请码)
                               [--base http://127.0.0.1:8000] [--students 30] [--class 班级id或名字]
                               [--student-code 学生邀请码] [--prefix live_s] [--seconds 30] [--polls 5] [--no-generate]
                               [--quiz N]

- 老师账号：mock 后端启动时打印的 mock_teacher / mock123456（tools/mock_server.py），或用老师邀请码 --register。
- 学生账号 <prefix>001…：先按 <prefix>NNN / --student-password 登录，登录不上就用学生码注册到该班
  （没给 --student-code 时用老师接口找该班一个剩余次数够的码，没有就新建一个）。
- 老师没有班级时自动建一个"课堂冒烟班"。
- 打印每一步耗时；学生并发请求（轮询 current、作答）打印 p50 / p95 / 最大值。
- --quiz N（2～8）：单题流程之后再走一遍课前小测：手写 N 道题 → 一次发出 → 学生并发逐题作答 → 收卷
  → 组结果（规则句 / 模型句）+ 学生看对错 + 本课总览（规则句 / 模型句），打印耗时。
对真实后端也能跑：小灯出题（generate）与 closed 后的分析会调模型（各一次，花费很少；--no-generate 跳过出题）。
依赖 httpx（myenv 里有）。
"""

from __future__ import annotations

import argparse
import asyncio
import math
import sys
import time

import httpx

sys.stdout.reconfigure(encoding="utf-8")

ap = argparse.ArgumentParser()
ap.add_argument("--base", default="http://127.0.0.1:8000")
ap.add_argument("--login", metavar="用户名:密码", help="老师账号登录")
ap.add_argument("--register", metavar="用户名:密码:姓名:邀请码", help="用老师邀请码注册老师账号（注册即登录）")
ap.add_argument("--students", type=int, default=30, help="并发学生数（默认 30）")
ap.add_argument("--class", dest="klass", help="班级 id 或名字（默认老师的第一个班）")
ap.add_argument("--student-code", help="学生邀请码（默认用老师接口找 / 建一个）")
ap.add_argument("--prefix", default="live_s", help="学生账号前缀（默认 live_s → live_s001…）")
ap.add_argument("--student-password", default="live123456")
ap.add_argument("--seconds", type=int, default=30, help="发题倒计时（默认 30 s；冒烟里老师会提前结束）")
ap.add_argument("--polls", type=int, default=5, help="作答后再并发轮询 current 几轮（模拟 2 s 轮询）")
ap.add_argument("--no-generate", action="store_true", help="跳过小灯出题（真实后端会调模型）")
ap.add_argument("--quiz", type=int, default=0, metavar="N", help="再测一组 N 道（2～8）的课前小测；0 = 不测")
ARGS = ap.parse_args()
if ARGS.quiz and not 2 <= ARGS.quiz <= 8:
    ap.error("--quiz 要 2～8")

TIMEOUT = httpx.Timeout(60.0, connect=10.0)
STEPS: list[tuple[str, float]] = []
OK = True


def check(cond: bool, what: str) -> bool:
    global OK
    OK &= bool(cond)
    print(f"  {'✓' if cond else '✗'} {what}")
    return bool(cond)


class Step:
    """with Step("名字"): ... → 记录耗时并打印。"""

    def __init__(self, name: str):
        self.name = name

    def __enter__(self):
        print(f"\n[{len(STEPS) + 1}] {self.name}")
        self.t0 = time.perf_counter()
        return self

    def __exit__(self, *exc):
        dt = time.perf_counter() - self.t0
        STEPS.append((self.name, dt))
        print(f"  耗时 {dt * 1000:.0f} ms")
        return False


def pct(xs: list[float], q: float) -> float:
    if not xs:
        return float("nan")
    s = sorted(xs)
    return s[min(len(s) - 1, max(0, math.ceil(q * len(s)) - 1))]


def stats(label: str, lat: list[float]) -> str:
    ms = [x * 1000 for x in lat]
    line = (f"{label}：{len(ms)} 个请求  p50 {pct(ms, 0.5):.0f} ms  p95 {pct(ms, 0.95):.0f} ms  "
            f"最大 {max(ms) if ms else float('nan'):.0f} ms")
    print("  " + line)
    return line


async def req(c: httpx.AsyncClient, method: str, path: str, body: dict | None = None) -> tuple[httpx.Response, float]:
    t0 = time.perf_counter()
    r = await c.request(method, path, json=body)
    return r, time.perf_counter() - t0


async def must(c: httpx.AsyncClient, method: str, path: str, body: dict | None = None) -> dict:
    r, _ = await req(c, method, path, body)
    if r.status_code >= 400:
        raise SystemExit(f"{method} {path} → HTTP {r.status_code} {r.text}")
    return r.json()


async def teacher_sign_in(t: httpx.AsyncClient) -> dict:
    if ARGS.register:
        parts = ARGS.register.split(":", 3)
        if len(parts) != 4:
            raise SystemExit("--register 的格式是 用户名:密码:姓名:邀请码")
        path, body = "/api/auth/register", dict(zip(("username", "password", "display_name", "invite_code"), parts))
    elif ARGS.login:
        user, sep, pw = ARGS.login.partition(":")
        if not sep:
            raise SystemExit("--login 的格式是 用户名:密码")
        path, body = "/api/auth/login", {"username": user, "password": pw}
    else:
        raise SystemExit("要老师账号：--login 用户名:密码 或 --register 用户名:密码:姓名:老师邀请码"
                         "（mock 后端启动时打印 mock_teacher / mock123456）")
    u = (await must(t, "POST", path, body))["user"]
    if u.get("role") != "teacher":
        raise SystemExit(f"{u['username']} 不是老师账号（role={u.get('role')}）")
    print(f"  老师：{u['username']}（{u.get('display_name') or '-'}）")
    return u


async def pick_class(t: httpx.AsyncClient) -> dict:
    classes = await must(t, "GET", "/api/teacher/classes")
    if ARGS.klass:
        k = next((c for c in classes if ARGS.klass in (c["id"], c["name"])), None)
        if k is None:
            raise SystemExit(f"老师名下没有班级 {ARGS.klass}：{[c['name'] for c in classes]}")
        return k
    if classes:
        return classes[0]
    return await must(t, "POST", "/api/teacher/classes", {"name": "课堂冒烟班"})


async def student_code(t: httpx.AsyncClient, class_id: str, need: int) -> str:
    if ARGS.student_code:
        return ARGS.student_code
    invs = await must(t, "GET", f"/api/teacher/classes/{class_id}/invites")
    ok = [i for i in invs if not i["disabled"] and (i.get("remaining") or 0) >= need]
    if ok:
        return ok[0]["code"]
    inv = await must(t, "POST", f"/api/teacher/classes/{class_id}/invites", {"max_uses": max(300, need), "note": "live_smoke"})
    return inv["code"]


async def student_ready(i: int, class_id: str, code_box: dict, t: httpx.AsyncClient) -> tuple[httpx.AsyncClient, str]:
    """登录 <prefix>NNN；登录不上就注册。返回 (client, 状态)。"""
    name = f"{ARGS.prefix}{i:03d}"
    c = httpx.AsyncClient(base_url=ARGS.base, timeout=TIMEOUT)
    r, _ = await req(c, "POST", "/api/auth/login", {"username": name, "password": ARGS.student_password})
    how = "登录"
    if r.status_code == 401:
        if "code" not in code_box:
            async with code_box["lock"]:
                if "code" not in code_box:
                    code_box["code"] = await student_code(t, class_id, ARGS.students)
        r, _ = await req(c, "POST", "/api/auth/register", {
            "username": name, "password": ARGS.student_password, "display_name": f"冒烟学生{i:03d}",
            "invite_code": code_box["code"],
        })
        how = "注册"
    if r.status_code != 200:
        return c, f"{how}失败 HTTP {r.status_code} {r.text[:80]}"
    u = r.json()["user"]
    if (u.get("class") or {}).get("id") != class_id:
        return c, f"{name} 不在这个班（在 {(u.get('class') or {}).get('name')}），换 --prefix"
    return c, how


QUIZ_BANK = [  # 课前小测用的题（5.1～5.3，答案已核对）；N 超过条数就循环
    {"kind": "choice", "stem": "树中一个结点拥有的子树个数称为该结点的什么？", "options": ["度", "深度", "层次", "叶子"], "answer": "A"},
    {"kind": "truefalse", "stem": "二叉树就是度为 2 的有序树。", "answer": "错"},
    {"kind": "choice", "stem": "二叉树的第 4 层上最多有几个结点？", "options": ["16", "15", "8", "4"], "answer": "C"},
    {"kind": "fill", "stem": "一棵二叉树有 10 个度为 2 的结点、5 个度为 1 的结点，叶子结点有几个？（填数字）", "answer": "11"},
    {"kind": "choice", "stem": "深度为 5 的二叉树最多有几个结点？", "options": ["16", "31", "32", "63"], "answer": "B"},
]


def quiz_pick(i: int, k: int, q: dict) -> str:
    """第 i 个学生对组内第 k 题的答案：大约六到七成答对，错的轮流选（每题错法不同，分布有差别）。"""
    right = (i + k) % 10 < 7 - k % 3
    if q["kind"] == "truefalse":
        return q["answer"] if right else ("对" if q["answer"] == "错" else "错")
    if q["kind"] == "fill":
        return q["answer"] if right else str(int(q["answer"]) - 1)
    if right:
        return q["answer"]
    wrong = [chr(65 + j) for j in range(len(q["options"])) if chr(65 + j) != q["answer"]]
    return wrong[(i + k) % len(wrong)]


def pick_answer(i: int, correct: str, letters: list[str]) -> str:
    """七成答对，其余轮流选错误项（结果可预期，便于核对分布）。"""
    if i % 10 < 7:
        return correct
    wrong = [x for x in letters if x != correct]
    return wrong[i % len(wrong)]


async def run_quiz(t: httpx.AsyncClient, students: list[httpx.AsyncClient], lid: str) -> None:
    n = ARGS.quiz
    bank = [dict(QUIZ_BANK[k % len(QUIZ_BANK)], explanation="冒烟") for k in range(n)]
    with Step(f"课前小测：手写 {n} 道 draft"):
        qs = [await must(t, "POST", f"/api/live/{lid}/questions", b) for b in bank]
        check(all(q["status"] == "draft" for q in qs), f"{n} 道草稿")
    ids = [q["id"] for q in qs]
    with Step(f"发小测 POST /api/live/{{id}}/quiz（{n} 道一起，300 s）"):
        lv = await must(t, "POST", f"/api/live/{lid}/quiz", {"question_ids": ids, "seconds": 300})
        batch = lv["batch"]
        opened = [q for q in lv["questions"] if q["id"] in ids]
        check(bool(batch) and all(q["status"] == "open" and q["batch"] == batch for q in opened), f"同组 open，batch={batch}")
        r, _ = await req(t, "POST", f"/api/live/{lid}/quiz", {"question_ids": ids, "seconds": 60})
        check(r.status_code == 409, f"重复发 → {r.status_code}")
    with Step("学生并发拉 current（看到整组题，不带答案）"):
        res = await asyncio.gather(*(req(c, "GET", "/api/live/current") for c in students))
        stats("current（小测）", [dt for _, dt in res])
        got = [rr.json().get("quiz") or {} for rr, _ in res]
        check(all(g.get("batch") == batch and len(g.get("questions") or []) == n for g in got),
              f"{len(students)} 个学生都看到 {n} 道题")
        check(all(q.get("answer") is None for g in got for q in g.get("questions") or []), "作答中不带答案")
    picks = [[quiz_pick(i, k, bank[k]) for k in range(n)] for i in range(len(students))]

    async def answer_all(c: httpx.AsyncClient, mine: list[str]) -> list[tuple[int, float]]:
        out = []
        for qid, a in zip(ids, mine):
            rr, dt = await req(c, "POST", f"/api/live/questions/{qid}/answer", {"answer": a})
            out.append((rr.status_code, dt))
        return out

    with Step(f"学生并发逐题作答（每人 {n} 题，人与人并发）"):
        t0 = time.perf_counter()
        res = await asyncio.gather(*(answer_all(c, m) for c, m in zip(students, picks)))
        wall = time.perf_counter() - t0
        flat = [x for one in res for x in one]
        stats("answer（小测）", [dt for _, dt in flat])
        print(f"  并发墙钟 {wall * 1000:.0f} ms")
        check(all(code == 200 for code, _ in flat), f"{len(flat)} 次作答全部成功")
    with Step("老师 GET 组结果（open 中，实时）"):
        r = await must(t, "GET", f"/api/live/{lid}/quiz/{batch}/results")
        print(f"  已答 {r['students_answered']}，答完 {r['students_finished']}，在线 {r['online']}")
        for x in r["questions"]:
            print(f"   第 {x['index']} 题 正确率 {x['correct_rate']}  分布 {x['counts']}")
        check(r["status"] == "open" and r["summary"] is None, "作答中没有 summary")
        check(r["students_finished"] == len(students), "所有学生都答完了")
        exp = [sum(1 for m in picks if m[k] == bank[k]["answer"]) for k in range(n)]
        check([x["correct"] for x in r["questions"]] == exp, f"各题答对人数与预期一致 {exp}")
    with Step("整组收卷 POST …/quiz/{batch}/close"):
        lv = await must(t, "POST", f"/api/live/{lid}/quiz/{batch}/close")
        check(all(q["status"] == "closed" for q in lv["questions"] if q["batch"] == batch), "整组 closed")
    with Step("组结果 ?summary=rule（规则句，不调模型）"):
        r = await must(t, "GET", f"/api/live/{lid}/quiz/{batch}/results?summary=rule")
        print(f"  规则句：{r['summary']}")
        check(r["summary_source"] == "rule" and bool(r["summary"]), "有规则句")
    with Step("组结果（closed 后第一次：生成小灯一句）"):
        r = await must(t, "GET", f"/api/live/{lid}/quiz/{batch}/results")
        print(f"  [{r['summary_source']}] {r['summary']}")
        check(bool(r["summary"]), "有 summary")
    with Step("组结果再取一次（读缓存）"):
        r2 = await must(t, "GET", f"/api/live/{lid}/quiz/{batch}/results")
        check(r2["summary"] == r["summary"], "summary 不变")
    with Step("学生并发拉 current（收卷后看自己对错）"):
        res = await asyncio.gather(*(req(c, "GET", "/api/live/current") for c in students))
        stats("current（小测结果）", [dt for _, dt in res])
        ok = 0
        for (rr, _), mine in zip(res, picks):
            qz = rr.json().get("quiz") or {}
            if qz.get("status") == "closed" and [q.get("my_correct") for q in qz.get("questions") or []] == \
                    [m == b["answer"] for m, b in zip(mine, bank)]:
                ok += 1
        check(ok == len(students), f"每个学生的逐题对错正确 {ok} / {len(students)}")
    with Step("本课总览 overview?summary=rule"):
        ov = await must(t, "GET", f"/api/live/{lid}/overview?summary=rule")
        print(f"  {len(ov['items'])} 道已收卷，出现过 {ov['students_seen']} 人；{ov['summary']}")
        check(len(ov["items"]) >= n and ov["students_seen"] == len(students), "总览题数 / 人数")
    with Step("本课总览 overview?summary=1（小灯一句，指纹缓存）"):
        ov = await must(t, "GET", f"/api/live/{lid}/overview?summary=1")
        print(f"  [{ov['summary_source']}] {ov['summary']}")
        check(bool(ov["summary"]), "有本课一句")


async def main() -> int:
    t = httpx.AsyncClient(base_url=ARGS.base, timeout=TIMEOUT)
    students: list[httpx.AsyncClient] = []
    try:
        try:
            health = (await t.get("/api/health")).json()
        except httpx.HTTPError as e:
            print(f"连不上 {ARGS.base}：{e}（先起 python tools/mock_server.py）")
            return 2
        print(f"health: {health}  学生数 {ARGS.students}")

        with Step("老师登录"):
            await teacher_sign_in(t)
        with Step("选班级"):
            klass = await pick_class(t)
            print(f"  班级：{klass['name']}（{klass['id']}，现有学生 {klass.get('student_count')}）")
        with Step(f"{ARGS.students} 个学生登录 / 注册（并发）"):
            box = {"lock": asyncio.Lock()}
            got = await asyncio.gather(*(student_ready(i, klass["id"], box, t) for i in range(1, ARGS.students + 1)))
            students = [c for c, _ in got]
            hows = [h for _, h in got]
            bad = [h for h in hows if h not in ("登录", "注册")]
            print(f"  登录 {hows.count('登录')}，注册 {hows.count('注册')}" + (f"，失败 {len(bad)}：{bad[:3]}" if bad else ""))
            if not check(not bad, "学生账号全部就绪且都在这个班"):
                return 1

        with Step("开课 POST /api/live（再调一次应返回同一个）"):
            lv = await must(t, "POST", "/api/live", {"class_id": klass["id"], "title": "冒烟课堂 · 树的基本术语"})
            if lv["questions"]:  # 上次没下课的课堂：先下课，重新开一堂干净的
                print(f"  该班已有进行中的课堂 {lv['id']}（{len(lv['questions'])} 道题），先下课再重开")
                await must(t, "POST", f"/api/live/{lv['id']}/close")
                lv = await must(t, "POST", "/api/live", {"class_id": klass["id"], "title": "冒烟课堂 · 树的基本术语"})
            again = await must(t, "POST", "/api/live", {"class_id": klass["id"]})
            print(f"  课堂 {lv['id']}「{lv['title']}」 status={lv['status']}  已有题 {len(lv['questions'])}")
            check(again["id"] == lv["id"], "开课幂等")
        lid = lv["id"]

        with Step("老师手写一题（draft）"):
            q = await must(t, "POST", f"/api/live/{lid}/questions", {
                "kind": "choice", "stem": "一棵度为 3 的树中，度为 3、2、1 的结点各 1 个，叶子结点有几个？",
                "options": ["3", "4", "5", "6"], "answer": "B", "explanation": "待补",
            })
            print(f"  #{q['ord']} {q['stem']}  答案 {q['answer']}  status={q['status']}")
            check(q["status"] == "draft" and q["answer"] == "B", "新题是草稿")
        with Step("修改草稿 PATCH（补解析）"):
            q = await must(t, "PATCH", f"/api/live/{lid}/questions/{q['id']}",
                           {"explanation": "总结点数 = 分支数 + 1 = (3+2+1)+1 = 7，叶子 n0 = 7 − 3 = 4。"})
            check(q["explanation"].startswith("总结点数"), "草稿已改")

        if not ARGS.no_generate:
            with Step("小灯出题 POST …/questions/generate（不自动发送）"):
                g = await must(t, "POST", f"/api/live/{lid}/questions/generate", {
                    "prompt": "出一道关于结点的度的选择题", "context": "5.1 树的定义和基本术语：结点的度、树的度、叶子、分支结点、层次、深度",
                })
                print(f"  #{g['ord']} [{g['source']}] {g['stem']}")
                print(f"     选项 {g['options']}  答案 {g['answer']}  解析 {g['explanation'][:60]}")
                check(g["status"] == "draft" and g["source"] == "ai", "AI 题是草稿、source=ai")

        with Step(f"发题 open {ARGS.seconds} s"):
            o = await must(t, "POST", f"/api/live/{lid}/questions/{q['id']}/open", {"seconds": ARGS.seconds})
            print(f"  opened_at {o['opened_at']}  closes_at {o['closes_at']}")
            check(o["status"] == "open", "题目 open")

        with Step("学生并发拉 current（看到题目）"):
            res = await asyncio.gather(*(req(c, "GET", "/api/live/current") for c in students))
            lat_cur1 = [dt for _, dt in res]
            seen = [r.json() for r, _ in res if r.status_code == 200]
            n_seen = sum(1 for x in seen if (x.get("question") or {}).get("id") == q["id"])
            stats("current", lat_cur1)
            check(n_seen == len(students), f"{n_seen} / {len(students)} 个学生看到了题目（不带答案）")
            check(all("answer" not in (x.get("question") or {}) for x in seen), "current 里没有正确答案")

        letters = [chr(65 + k) for k in range(len(q["options"]))]
        picks = [pick_answer(i, q["answer"], letters) for i in range(len(students))]
        with Step("学生并发作答 POST /api/live/questions/{qid}/answer"):
            t0 = time.perf_counter()
            res = await asyncio.gather(*(req(c, "POST", f"/api/live/questions/{q['id']}/answer", {"answer": a})
                                         for c, a in zip(students, picks)))
            wall = time.perf_counter() - t0
            lat_ans = [dt for _, dt in res]
            codes = [r.status_code for r, _ in res]
            ans_line = stats("answer", lat_ans)
            print(f"  并发墙钟 {wall * 1000:.0f} ms，状态码 {sorted(set(codes))}")
            check(all(c == 200 for c in codes), "全部作答成功")

        lat_poll: list[float] = []
        with Step(f"学生并发轮询 current × {ARGS.polls} 轮（每轮间隔 2 s，模拟作答期间）"):
            for k in range(ARGS.polls):
                res = await asyncio.gather(*(req(c, "GET", "/api/live/current") for c in students))
                lat_poll += [dt for _, dt in res]
                mine_ok = sum(1 for (r, _), a in zip(res, picks) if (r.json().get("question") or {}).get("my_answer") == a)
                if k == 0:
                    check(mine_ok == len(students), f"my_answer 回显正确 {mine_ok} / {len(students)}")
                if k < ARGS.polls - 1:
                    await asyncio.sleep(2)
            poll_line = stats("current（轮询）", lat_poll)

        expect = {x: picks.count(x) for x in letters}
        with Step("老师 GET 课堂 + 实时 results（open 中）"):
            g = await must(t, "GET", f"/api/live/{lid}")
            r = await must(t, "GET", f"/api/live/{lid}/questions/{q['id']}/results")
            print(f"  在线 {g['online']}  已答 {r['answered']} / 在线 {r['total_online']}  分布 {r['counts']}  正确率 {r['correct_rate']}")
            check(g["online"] >= len(students), f"在线人数 {g['online']} ≥ {len(students)}")
            check(r["answered"] == len(students) and r["counts"] == expect, f"分布与预期一致 {expect}")
            check(r["analysis"] is None, "作答中没有 analysis")

        with Step("老师结束作答 close"):
            c = await must(t, "POST", f"/api/live/{lid}/questions/{q['id']}/close")
            check(c["status"] == "closed", "题目 closed")
        with Step("老师 results（closed 后第一次：生成小灯分析）"):
            r = await must(t, "GET", f"/api/live/{lid}/questions/{q['id']}/results")
            rate = picks.count(q["answer"]) / len(picks)
            print(f"  正确率 {r['correct_rate']}  分析：{r['analysis']}")
            check(abs((r["correct_rate"] or 0) - rate) < 1e-3, f"正确率 = {rate:.2f}")
            check(bool(r["analysis"]), "有 analysis")
        with Step("老师 results 再取一次（读缓存）"):
            r2 = await must(t, "GET", f"/api/live/{lid}/questions/{q['id']}/results")
            check(r2["analysis"] == r["analysis"], "analysis 不变（只生成一次）")

        with Step("学生并发拉 current（看到结果）+ 迟到作答 409 + 学生 results"):
            res = await asyncio.gather(*(req(c, "GET", "/api/live/current") for c in students))
            lat_cur2 = [dt for _, dt in res]
            stats("current（结果）", lat_cur2)
            right = sum(1 for (rr, _), a in zip(res, picks)
                        if (rr.json().get("results") or {}).get("my_correct") == (a == q["answer"]))
            check(right == len(students), f"每个学生的对错正确 {right} / {len(students)}")
            late, _ = await req(students[0], "POST", f"/api/live/questions/{q['id']}/answer", {"answer": "A"})
            check(late.status_code == 409, f"closed 后作答 → {late.status_code}")
            sr, _ = await req(students[0], "GET", f"/api/live/questions/{q['id']}/results")
            check(sr.status_code == 200 and sr.json()["counts"] == expect, "学生 results 可取、分布一致")

        if ARGS.quiz:
            await run_quiz(t, students, lid)

        with Step("下课 POST /api/live/{id}/close"):
            done = await must(t, "POST", f"/api/live/{lid}/close")
            cur = await must(students[0], "GET", "/api/live/current")
            check(done["status"] == "closed" and cur["live"] is None, "课堂 closed，学生端没有课堂了")
    finally:
        await asyncio.gather(*(c.aclose() for c in students))
        await t.aclose()

    print("\n================ 耗时汇总 ================")
    for name, dt in STEPS:
        print(f"  {dt * 1000:8.0f} ms  {name}")
    print("  " + ans_line)
    print("  " + poll_line)
    print("\n结果：" + ("通过" if OK else "失败"))
    return 0 if OK else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
