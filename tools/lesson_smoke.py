"""上课模式冒烟：直连后端（默认 :8000，一般是 `python tools/mock_server.py --fast`），走完一节课并打印每步的本节进度。

    python tools/lesson_smoke.py (--login 用户名:密码 | --register 用户名:密码:姓名[:stage_id])
                                 [--base http://127.0.0.1:8000] [--topic traversal-recursive] [--keep] [--lang c|cpp|py]

后端强制登录：必须带 --login 或 --register（开放注册、不要邀请码，注册成功即登录）；后续请求都带登录 Cookie。
mock 后端启动时会打印各学段的演示账号（demo-<stage_id> / demo123456，tools/mock_server.py），也可以直接 --login 它们。

流程（数据结构版，默认 5.5 遍历二叉树，讲 → 演 → 练 → 编 → 结）：
  [1] 新建（或删掉重建）上课会话，重复创建应返回同一个
  [2] 开场（text=null）→ 预习讲解
  [3] "继续" → 算法演示：本节配了 demos 时由编排器直出，检查 1 s 内收到 artifact、meta.auto
  [4] POST /api/learner/events demo_done
  [5] "继续" → 练习：从 widget-config 读题，按题里的答案作答（故意错 1 题），POST quiz_result
  [6] "继续" → 编程：读产物的 lab_id，取 packs/<pack>/labs/<topic>/<lab_id>.yaml 的 solution，POST /api/code/submit，检查全部通过
      （--lang 指定提交哪种语言：取 variants.<lang>.solution；题目没有该语言版本 / 产物 langs 里没有就提示并退回主语言）
  [7] 小结 POST /api/chat intent=summary：检查 lesson.summary 与掌握度、学习事件里有 lesson_summary
  [8] 自由提问里的 lesson_hint；学习地图里本节的状态
步骤按课程包里本节的 steps 走（没有演示 / 编程的节自动跳过对应步骤）。对 mock 与真实后端都能跑（真实后端会花模型费用）。
默认会删掉该知识点已有的上课会话再重建（--keep 则复用），不动掌握度。
"""

from __future__ import annotations

import argparse
import http.cookiejar
import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import yaml

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]

ap = argparse.ArgumentParser()
ap.add_argument("--base", default="http://127.0.0.1:8000")
ap.add_argument("--topic", default="traversal-recursive")
ap.add_argument("--keep", action="store_true", help="复用已有的上课会话，不删掉重建")
ap.add_argument("--lang", choices=["c", "cpp", "py"], help="编程步骤用哪种语言提交参考答案（默认题目主语言）")
ap.add_argument("--login", metavar="用户名:密码", help="先登录（后端强制登录）")
ap.add_argument("--register", metavar="用户名:密码:姓名[:stage_id]", help="先注册（不要邀请码，注册即登录；可带学段 id）")
ARGS = ap.parse_args()
# 登录 Cookie（wm_session）存在这里，所有请求共用
OPENER = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

_CONFIG = re.compile(r'<script type="application/json" id="widget-config">(.*?)</script>', re.S)


def call(method: str, path: str, body: dict | None = None, timeout: float = 300) -> str:
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    req = urllib.request.Request(ARGS.base + path, data=data, method=method, headers={"Content-Type": "application/json"})
    with OPENER.open(req, timeout=timeout) as r:
        return r.read().decode("utf-8")


def get(path: str):
    return json.loads(call("GET", path))


def post(path: str, body: dict):
    return json.loads(call("POST", path, body))


def chat(session_id: str, text: str | None, intent: str = "chat") -> list[dict]:
    """逐行读 SSE，给每个事件记下到达时刻（相对请求开始的秒数，键 _t）。"""
    t0 = time.time()
    data = json.dumps({"session_id": session_id, "text": text, "intent": intent}, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(ARGS.base + "/api/chat", data=data, method="POST", headers={"Content-Type": "application/json"})
    evs: list[dict] = []
    with OPENER.open(req, timeout=300) as r:
        for raw in r:
            line = raw.decode("utf-8").rstrip("\r\n")
            if line.startswith("data: "):
                e = json.loads(line[6:])
                e["_t"] = time.time() - t0
                evs.append(e)
    types: list[str] = []
    for e in evs:  # 连续的 delta / status 折叠成一个
        if not types or types[-1] != e["type"] or e["type"] not in ("delta", "status"):
            types.append(e["type"])
    text_out = "".join(e.get("text", "") for e in evs if e["type"] == "delta").strip().replace("\n", " ")
    print(f"  事件：{' → '.join(types)}  （{time.time() - t0:.1f} s）")
    print(f"  回复：{text_out[:100]}{'…' if len(text_out) > 100 else ''}")
    cits = [e["citation"] for e in evs if e["type"] == "citation"]
    if cits:
        print(f"  出处：{' | '.join(c.get('title', '') for c in cits)}")
    for e in evs:
        if e["type"] == "artifact":
            a = e["artifact"]
            m = a.get("meta") or {}
            print(f"  产物：{a['title']}  modality={m.get('modality')}  topic={m.get('topic_id')}  auto={m.get('auto')}  到达 {e['_t']:.2f} s")
        elif e["type"] == "error":
            print(f"  !! error：{e.get('message')}")
    return evs


def show_lesson(st: dict | None, prefix: str = "  本节：") -> None:
    if not st:
        print(prefix + "（无）")
        return
    marks = {"done": "●", "current": "◐", "todo": "○"}
    steps = " ".join(f"{marks[s['state']]}{s['label']}" for s in st["steps"])
    cur = st["current"]["label"] if st["current"] else "全部完成"
    nxt = st.get("next_topic")
    print(f"{prefix}{st['topic']['number']} {st['topic']['title']} | {steps} | 当前={cur} | 掌握度 {round(st['mastery'] * 100)}%"
          f" | 下一节 {nxt['number'] + ' ' + nxt['title'] if nxt else '无'} | summary={st.get('summary')}")


def last_lesson(evs: list[dict]) -> dict | None:
    ls = [e for e in evs if e["type"] == "lesson"]
    return ls[-1] if ls else None


def artifact_of(evs: list[dict]) -> dict | None:
    return next((e["artifact"] for e in evs if e["type"] == "artifact"), None)


def widget_config(art: dict | None) -> dict:
    m = _CONFIG.search((art or {}).get("html") or "")
    return json.loads(m.group(1).replace("<\\/", "</")) if m else {}


def current_kind(st: dict | None) -> str | None:
    return st["current"]["kind"] if st and st.get("current") else None


def check(ok: bool, what: str) -> bool:
    print(f"  {'✓' if ok else '✗'} {what}")
    return ok


USER: dict = {}  # 登录后的 UserOut（stage_id / pack_id / profile_id / textbook_id）


def sign_in() -> bool:
    """--login / --register 拿登录 Cookie；失败打印原因返回 False。"""
    if ARGS.register:
        parts = ARGS.register.split(":", 3)
        if len(parts) < 3 or not all(parts):
            print("--register 的格式是 用户名:密码:姓名[:stage_id]")
            return False
        path, body = "/api/auth/register", dict(zip(("username", "password", "display_name", "stage_id"), parts))
    elif ARGS.login:
        user, sep, pw = ARGS.login.partition(":")
        if not sep:
            print("--login 的格式是 用户名:密码")
            return False
        path, body = "/api/auth/login", {"username": user, "password": pw}
    else:
        print("后端要求登录：请加 --login 用户名:密码，或 --register 用户名:密码:姓名[:stage_id]"
              "（mock 后端启动时会打印各学段的演示账号 demo-<stage_id> / demo123456）")
        return False
    global USER
    try:
        u = USER = post(path, body)["user"]
    except urllib.error.HTTPError as e:
        print(f"{'注册' if ARGS.register else '登录'}失败：HTTP {e.code} {e.read().decode('utf-8', 'replace')}")
        return False
    print(f"已{'注册并' if ARGS.register else ''}登录：{u['username']}（{u.get('display_name') or '-'}，"
          f"学段 {u.get('stage_id') or '-'}，教材 {u.get('textbook_id') or '-'}）")
    return True


def main() -> int:
    ok = True
    try:
        health = get("/api/health")
    except urllib.error.URLError as e:
        print(f"连不上 {ARGS.base}：{e}（先起 python tools/mock_server.py --fast）")
        return 2
    if not sign_in():
        return 2
    # 按账号的学段走（课程包 / profile / 教材都取账号上的），账号没有学段才用默认课程包
    pack = get("/api/pack" + (f"?pack_id={USER['pack_id']}" if USER.get("pack_id") else ""))
    pid = USER.get("profile_id") or pack["default_profile"]
    print(f"health: {health}  pack={pack['id']}  profile={pid}")

    body = {"pack_id": pack["id"], "profile_id": pid, "topic_id": ARGS.topic, "textbook_id": USER.get("textbook_id")}
    s = post("/api/sessions", body)
    if not ARGS.keep:
        call("DELETE", f"/api/sessions/{s['id']}")
        s = post("/api/sessions", body)
    again = post("/api/sessions", body)
    print(f"\n[1] 新建上课会话 {s['id']}  topic={s['topic']}")
    ok &= check(again["id"] == s["id"], "重复创建返回同一个会话")
    sid = s["id"]

    print("\n[2] 开场（text=null）")
    evs = chat(sid, None)
    st = last_lesson(evs)
    show_lesson(st)
    kinds = [x["kind"] for x in st["steps"]] if st else []
    ok &= check(bool(st) and kinds[0] == "explain", f"本节步骤 {kinds}，开场在讲解")

    # 演示
    if "animation" in kinds:
        print("\n[3] 学生：继续（算法演示）")
        evs = chat(sid, "继续")
        st = last_lesson(evs)
        show_lesson(st)
        demo = artifact_of(evs)
        art_ev = next((e for e in evs if e["type"] == "artifact"), None)
        ok &= check(demo is not None and (demo.get("meta") or {}).get("modality") == "animation", "出了演示产物")
        if demo and (demo.get("meta") or {}).get("auto"):
            ok &= check(art_ev["_t"] < 1.0, f"默认演示直出，{art_ev['_t']:.2f} s 收到 artifact（< 1 s），meta.auto")
        cfg = widget_config(demo)
        print("\n[4] 看完演示 POST /api/learner/events demo_done")
        r = post("/api/learner/events", {
            "session_id": sid, "kind": "demo_done", "topic_id": ARGS.topic,
            "payload": {"widget": "algoviz", "artifact_id": demo["id"] if demo else None,
                        "algo": cfg.get("algo"), "params": cfg.get("params"), "steps": 10},
        })
        st = r.get("lesson")
        show_lesson(st)
        ok &= check(current_kind(st) != "animation", "演示步骤已完成")

    # 练习
    if "game" in kinds:
        print("\n[5] 学生：继续（练习）")
        evs = chat(sid, "继续")
        st = last_lesson(evs)
        show_lesson(st)
        q = artifact_of(evs)
        cfg = widget_config(q)
        items = cfg.get("items") or []
        ok &= check(q is not None and len(items) > 0, f"出了练习：{len(items)} 题，题型 {[it.get('type') for it in items]}")
        res = [{"i": i, "item_id": it.get("id"), "type": it.get("type"), "tags": it.get("tags") or [],
                "correct": i != 1, "mistakes": 1 if i == 1 else 0} for i, it in enumerate(items)]
        correct = sum(1 for x in res if x["correct"])
        r = post("/api/learner/events", {
            "session_id": sid, "kind": "quiz_result", "topic_id": ARGS.topic,
            "payload": {"widget": "quiz", "artifact_id": q["id"] if q else None, "correct": correct, "total": len(res),
                        "score": correct * 100, "items": res},
        })
        m = r.get("mastery") or {}
        print(f"  quiz_result {correct}/{len(res)}：掌握度 {round((m.get('before') or 0) * 100)}% → {round((m.get('after') or 0) * 100)}%")
        st = r.get("lesson")
        show_lesson(st)
        ok &= check(current_kind(st) != "game", "练习步骤已完成")

    # 编程
    if "codelab" in kinds:
        print("\n[6] 学生：继续（编程）")
        evs = chat(sid, "继续")
        st = last_lesson(evs)
        show_lesson(st)
        lab = artifact_of(evs)
        cfg = widget_config(lab)
        data = (lab or {}).get("data") or {}
        lab_id = data.get("lab_id") or cfg.get("labId") or cfg.get("lab_id")
        ok &= check(lab is not None and (lab.get("meta") or {}).get("modality") == "codelab", f"出了编程题 lab_id={lab_id}")
        leaked = "private" in data or "solution" in json.dumps(data, ensure_ascii=False)
        ok &= check(not leaked, "产物里没有隐藏用例 / 参考答案")
        path = ROOT / "packs" / pack["id"] / "labs" / ARGS.topic / f"{lab_id}.yaml"
        if lab and path.exists():
            spec = yaml.safe_load(path.read_text(encoding="utf-8"))
            lang, code = spec.get("lang"), spec["solution"]
            want = ARGS.lang
            if want and want != lang:
                variant = (spec.get("variants") or {}).get(want)
                if not variant:
                    print(f"  题目没有 {want} 版本，退回主语言 {lang}")
                elif want not in (data.get("langs") or cfg.get("langs") or [lang]):
                    print(f"  产物的 langs 里没有 {want}（版本没通过验证被丢掉了？），退回主语言 {lang}")
                else:
                    lang, code = want, variant["solution"]
            print(f"  产物语言：{data.get('langs') or cfg.get('langs')}，用 {lang} 提交")
            r = post("/api/code/submit", {"session_id": sid, "artifact_id": lab["id"], "code": code, "lang": lang})
            print(f"  提交参考答案：status={r.get('status')} 通过 {r.get('passed')} / {r.get('total')}  "
                  f"用例 {[(c['name'], c['ok']) for c in r.get('cases') or []]}")
            ok &= check(r.get("total") and r.get("passed") == r.get("total"), "参考答案全部通过")
            st = r.get("lesson") or st
            show_lesson(st)
            ok &= check(current_kind(st) != "codelab", "编程步骤已完成")
        else:
            ok &= check(False, f"找不到题库文件 {path}（模型现出的题？）")

    print("\n[7] 小结 POST /api/chat intent=summary")
    evs = chat(sid, None, intent="summary")
    st = last_lesson(evs)
    show_lesson(st)
    ok &= check(bool(st and st.get("summary")), f"lesson.summary = {st.get('summary') if st else None}")
    ok &= check(bool(st) and st.get("current") is None, "本节步骤全部完成")
    recent = get(f"/api/learner/events?profile_id={pid}")
    ok &= check(any(e["kind"] == "lesson_summary" and e.get("topic_id") == ARGS.topic for e in recent), "学习事件里有 lesson_summary")

    print("\n[8] 自由提问里的 lesson_hint / 学习地图")
    f = post("/api/sessions", {"profile_id": pid})
    title = s["topic"]["title"] if s.get("topic") else ARGS.topic
    evs = chat(f["id"], f"{title.split('：')[0]}是什么意思？")
    hint = next((e for e in evs if e["type"] == "lesson_hint"), None)
    print(f"  lesson_hint：{ {k: v for k, v in (hint or {}).items() if k != '_t'} }")
    call("DELETE", f"/api/sessions/{f['id']}")
    mp = get(f"/api/learner/map?profile_id={pid}")
    print(f"  totals：{mp['totals']}")
    for ch in mp["chapters"]:
        if any(t["id"] == ARGS.topic for t in ch["topics"]):
            print(f"  第 {ch.get('number', ch['index'])} 章 {ch['title']} 页码 {ch.get('book_pages')}（{ch['progress']}）：")
            print("    " + "，".join(f"{t['number']}{'(选学)' if t.get('optional') else ''}={t['status']}" for t in ch["topics"]))
            me = next(t for t in ch["topics"] if t["id"] == ARGS.topic)
            ok &= check(me["status"] in ("mastered", "learning", "current"), f"本节地图状态 {me['status']}（掌握度 {round(me['mastery'] * 100)}%）")
    print(f"  建议：{[(x['kind'], x['topic']['number'], x['detail']) for x in mp['suggestions']]}")

    print("\n结果：" + ("通过" if ok else "失败"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
