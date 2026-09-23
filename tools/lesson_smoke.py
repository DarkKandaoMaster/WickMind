"""上课模式冒烟：直连后端（默认 :8000，一般是 `python tools/mock_server.py --fast`），走完一节课并打印每步的本节进度。

    python tools/lesson_smoke.py [--base http://127.0.0.1:8000] [--profile p2] [--topic ai-can-cannot] [--keep]

流程：新建（或复用后删掉重建）上课会话 → 开场讲一讲 → "继续" → 动画 → "继续" → 练习
→ POST /api/learner/events quiz_result（5/6）→ POST /api/chat intent=summary → 检查小结与解锁；
最后在自由提问里问一句本节相关的话，检查 lesson_hint，并打印地图 / 首页三卡摘要。
默认会删掉该知识点已有的上课会话再重建（--keep 则复用），不动掌握度。
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request

sys.stdout.reconfigure(encoding="utf-8")

ap = argparse.ArgumentParser()
ap.add_argument("--base", default="http://127.0.0.1:8000")
ap.add_argument("--profile", default="p2")
ap.add_argument("--topic", default="ai-can-cannot")
ap.add_argument("--keep", action="store_true", help="复用已有的上课会话，不删掉重建")
ARGS = ap.parse_args()


def call(method: str, path: str, body: dict | None = None, timeout: float = 180):
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    req = urllib.request.Request(ARGS.base + path, data=data, method=method, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read().decode("utf-8")
    return raw


def get(path: str):
    return json.loads(call("GET", path))


def post(path: str, body: dict):
    return json.loads(call("POST", path, body))


def chat(session_id: str, text: str | None, intent: str = "chat") -> list[dict]:
    t0 = time.time()
    raw = call("POST", "/api/chat", {"session_id": session_id, "text": text, "intent": intent})
    evs = [json.loads(line[6:]) for line in raw.splitlines() if line.startswith("data: ")]
    types: list[str] = []
    for e in evs:  # 连续的 delta / status 折叠成一个
        if not types or types[-1] != e["type"] or e["type"] not in ("delta", "status"):
            types.append(e["type"])
    text_out = "".join(e.get("text", "") for e in evs if e["type"] == "delta").strip().replace("\n", " ")
    print(f"  事件：{' → '.join(types)}  （{time.time() - t0:.1f} s）")
    print(f"  回复：{text_out[:90]}{'…' if len(text_out) > 90 else ''}")
    for e in evs:
        if e["type"] == "artifact":
            a = e["artifact"]
            print(f"  产物：{a['title']}  modality={a['meta'].get('modality')}  topic={a['meta'].get('topic_id')}")
        elif e["type"] == "error":
            print(f"  !! error：{e['message']}")
    return evs


def show_lesson(st: dict | None, prefix: str = "  本节：") -> None:
    if not st:
        print(prefix + "（无）")
        return
    marks = {"done": "●", "current": "◐", "todo": "○"}
    steps = " ".join(f"{marks[s['state']]}{s['label']}" for s in st["steps"])
    cur = st["current"]["label"] if st["current"] else "全部完成"
    nxt = st["next_topic"]
    print(f"{prefix}{st['topic']['number']} {st['topic']['title']} | {steps} | 当前={cur} | 掌握度 {round(st['mastery'] * 100)}%"
          f" | 下一节 {nxt['number'] + ' ' + nxt['title'] if nxt else '无'} 解锁={st['next_unlocked']} | summary={st['summary']}")


def last_lesson(evs: list[dict]) -> dict | None:
    ls = [e for e in evs if e["type"] == "lesson"]
    return ls[-1] if ls else None


def main() -> int:
    ok = True
    try:
        health = get("/api/health")
    except urllib.error.URLError as e:
        print(f"连不上 {ARGS.base}：{e}（先起 python tools/mock_server.py --fast）")
        return 2
    print(f"health: {health}")

    body = {"profile_id": ARGS.profile, "topic_id": ARGS.topic}
    s = post("/api/sessions", body)
    if not ARGS.keep:
        call("DELETE", f"/api/sessions/{s['id']}")
        s = post("/api/sessions", body)
    again = post("/api/sessions", body)
    print(f"\n[1] 新建上课会话 {s['id']}  topic={s['topic']}  重复创建返回同一个：{again['id'] == s['id']}")
    ok &= again["id"] == s["id"]
    sid = s["id"]

    print("\n[2] 开场（text=null）")
    evs = chat(sid, None)
    show_lesson(last_lesson(evs))

    print("\n[3] 学生：继续")
    evs = chat(sid, "继续")
    show_lesson(last_lesson(evs))

    print("\n[4] 学生：继续")
    evs = chat(sid, "继续")
    st = last_lesson(evs)
    show_lesson(st)
    quiz = next((e["artifact"] for e in evs if e["type"] == "artifact"), None)
    ok &= quiz is not None and st is not None and st["current"] and st["current"]["kind"] == "game"

    print("\n[5] 练习结算 POST /api/learner/events quiz_result 5/6")
    items = [{"i": i, "type": "choice", "correct": i != 1, "mistakes": 1 if i == 1 else 0} for i in range(6)]
    r = post("/api/learner/events", {
        "session_id": sid, "kind": "quiz_result", "topic_id": ARGS.topic,
        "payload": {"widget": "quiz", "artifact_id": quiz["id"] if quiz else None, "correct": 5, "total": 6, "score": 520, "items": items},
    })
    m = r["mastery"]
    print(f"  mastery：{round(m['before'] * 100)}% → {round(m['after'] * 100)}%（attempts={m['attempts']}）")
    show_lesson(r["lesson"])
    ok &= r["lesson"]["current"] is not None and r["lesson"]["current"]["kind"] == "summary"

    print("\n[6] 小结 POST /api/chat intent=summary")
    evs = chat(sid, None, intent="summary")
    st = last_lesson(evs)
    show_lesson(st)
    ok &= bool(st and st["summary"] and st["next_unlocked"])

    print("\n[7] 自由提问里的 lesson_hint")
    f = post("/api/sessions", {"profile_id": ARGS.profile})
    evs = chat(f["id"], "AI 能做什么、不能做什么？")
    hint = next((e for e in evs if e["type"] == "lesson_hint"), None)
    print(f"  lesson_hint：{hint}")
    ok &= bool(hint and hint["session_id"] == sid)
    call("DELETE", f"/api/sessions/{f['id']}")

    print("\n[8] 学习地图 / 首页三卡")
    mp = get(f"/api/learner/map?profile_id={ARGS.profile}")
    print(f"  totals：{mp['totals']}")
    for ch in mp["chapters"][:2]:
        print(f"  第 {ch['index']} 章 {ch['title']}（{ch['progress']}）：" + "，".join(f"{t['number']} {t['title']}={t['status']}" for t in ch["topics"]))
    print(f"  建议：{[(x['kind'], x['topic']['number'], x['detail']) for x in mp['suggestions']]}")
    print(f"  最近：{[(x['label'], x['topic']['number'], x['detail']) for x in mp['recent']]}")
    ov = get(f"/api/learner/overview?profile_id={ARGS.profile}")
    cards = {k: (v["topic"]["number"] + " " + v["topic"]["title"], v["detail"]) if v else None for k, v in ov["cards"].items()}
    print(f"  overview：已掌握 {ov['mastered']} / {ov['total']}  cards={cards}")

    print("\n结果：" + ("通过" if ok else "失败"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
