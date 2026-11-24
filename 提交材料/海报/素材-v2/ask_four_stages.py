# -*- coding: utf-8 -*-
"""海报 v2 素材："同一个问题，四种讲法"。

用四个 K12 学段的演示账号（POST /api/auth/demo）各开一个自由提问会话（按账号的学段与默认教材），
问同一个问题，把 SSE 事件原样存成 JSON（含 citation / delta 全文 / done），供海报排版引用。

用法：python ask_four_stages.py [--base http://127.0.0.1:8020] [--run 1] [--stages primary-low,junior] 问题
"""
from __future__ import annotations

import argparse
import http.cookiejar
import json
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "四种讲法"
JSON_H = {"Content-Type": "application/json"}
STAGES = ["primary-low", "primary-high", "junior", "senior"]


def ask(base: str, stage: str, question: str, run: int, textbook: str | None = None, tag: str = "") -> dict:
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    me = json.load(op.open(urllib.request.Request(base + "/api/auth/demo", data=json.dumps({"stage_id": stage}).encode(),
                                                  headers=JSON_H)))
    me = me.get("user", me) if isinstance(me, dict) else me
    if textbook:   # 换成该学段的另一本教材（PATCH /api/auth/me，和前端"学段 · 教材"面板同一个接口）
        req = urllib.request.Request(base + "/api/auth/me", data=json.dumps({"textbook_id": textbook}).encode(),
                                     headers=JSON_H, method="PATCH")
        me = json.load(op.open(req))
        me = me.get("user", me) if isinstance(me, dict) else me
    sess = json.load(op.open(urllib.request.Request(base + "/api/sessions", data=b"{}", headers=JSON_H)))
    body = json.dumps({"session_id": sess["id"], "text": question}).encode("utf-8")
    t0 = time.time()
    evs = []
    with op.open(urllib.request.Request(base + "/api/chat", data=body, headers=JSON_H), timeout=300) as r:
        buf = b""
        while True:
            chunk = r.read(256)
            if not chunk:
                break
            buf += chunk
            while b"\n\n" in buf:
                line, buf = buf.split(b"\n\n", 1)
                if line.startswith(b"data: "):
                    evs.append(json.loads(line[6:].decode("utf-8")))
    text = "".join(e.get("text", "") for e in evs if e["type"] == "delta")
    rec = {
        "question": question, "stage_id": stage, "run": run, "time": time.strftime("%Y-%m-%d %H:%M:%S"),
        "seconds": round(time.time() - t0, 1), "user": me, "session": sess,
        "citations": [e["citation"] for e in evs if e["type"] == "citation"],
        "answer": text, "events": evs,
    }
    OUT.mkdir(exist_ok=True)
    (OUT / f"{tag}{stage}-run{run}.json").write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
    (OUT / f"{tag}{stage}-run{run}.md").write_text(
        f"# {stage} run{run}\n\n问：{question}\n\n账号：{me.get('username')} 学段 {me.get('stage_id')} "
        f"profile {me.get('profile_id')} 教材 {me.get('textbook_id')}\n\n## 回答（原文）\n\n{text}\n\n## 出处\n\n"
        + "\n".join(json.dumps(c, ensure_ascii=False) for c in rec["citations"]) + "\n", encoding="utf-8")
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8020")
    ap.add_argument("--run", type=int, default=1)
    ap.add_argument("--stages", default=",".join(STAGES))
    ap.add_argument("--tb", default="", help="学段=教材,… 例如 primary-high=ys-xxkj-g6")
    ap.add_argument("--tag", default="", help="输出文件名前缀")
    ap.add_argument("question")
    a = ap.parse_args()
    for st in a.stages.split(","):
        tbs = dict(x.split("=", 1) for x in a.tb.split(",") if x)
        rec = ask(a.base, st, a.question, a.run, tbs.get(st), a.tag)
        tbc = [c for c in rec["citations"] if c.get("kind") == "textbook" and "textbook" in c]
        print(f"== {st} ({rec['user'].get('textbook_id')}) {rec['seconds']}s, {len(rec['answer'])} 字")
        print("   出处:", [(c["textbook"], c["lesson"], c["page"]) for c in tbc])
        errs = [e for e in rec["events"] if e["type"] == "error"]
        if errs:
            print("   ERROR:", errs)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
