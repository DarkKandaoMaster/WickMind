"""用法: python chat.py <session_id|new|new:<topic_id>> <text|-> ；打印事件摘要与完整回复。

new = 新建自由提问会话；new:traversal-recursive = 新建（或复用）该知识点的上课会话。后端地址默认 :8000，环境变量 WICKMIND_BASE 可改。
"""
import json, os, sys, time, urllib.request
sys.stdout.reconfigure(encoding="utf-8")
BASE = os.environ.get("WICKMIND_BASE", "http://127.0.0.1:8000")
sid, text = sys.argv[1], sys.argv[2]
if sid == "new" or sid.startswith("new:"):
    profile = json.load(urllib.request.urlopen(BASE + "/api/pack"))["default_profile"]
    body = {"profile_id": profile, **({"topic_id": sid[4:]} if sid.startswith("new:") else {})}
    req = urllib.request.Request(BASE + "/api/sessions", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    sid = json.load(urllib.request.urlopen(req))["id"]
    print("SESSION", sid)
body = json.dumps({"session_id": sid, "text": None if text == "-" else text}).encode("utf-8")
req = urllib.request.Request(BASE + "/api/chat", data=body, headers={"Content-Type": "application/json"})
t0 = time.time(); first = None
evs = []
with urllib.request.urlopen(req) as r:
    buf = b""
    while True:
        chunk = r.read(1)
        if not chunk: break
        buf += chunk
        while b"\n\n" in buf:
            line, buf = buf.split(b"\n\n", 1)
            if line.startswith(b"data: "):
                ev = json.loads(line[6:].decode("utf-8"))
                if first is None and ev["type"] == "delta": first = time.time() - t0
                evs.append(ev)
types = [e["type"] for e in evs]
print("EVENTS", len(evs), "first_delta=%.1fs total=%.1fs" % (first or -1, time.time() - t0), {t: types.count(t) for t in set(types)})
for e in evs:
    if e["type"] == "citation": c = e["citation"]; print("CIT", c["score"], c["title"], ">", c["heading"])
    if e["type"] == "artifact": a = e["artifact"]; print("ART", a["kind"], a["title"], len(a.get("html") or ""), "chars")
    if e["type"] == "error": print("ERR", e["message"])
print("---")
print("".join(e["text"] for e in evs if e["type"] == "delta"))
