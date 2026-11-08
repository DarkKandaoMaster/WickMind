"""用法: python chat.py (--login <用户名:密码> | --register <用户名:密码:姓名[:stage_id]>) <session_id|new|new:<topic_id>> <text|->
；打印事件摘要与完整回复。

new = 新建自由提问会话；new:traversal-recursive = 新建（或复用）该知识点的上课会话。后端地址默认 :8000，环境变量 WICKMIND_BASE 可改。
后端强制登录：--login 用户名:密码（也可用环境变量 WICKMIND_LOGIN）；或 --register 先注册（开放注册，不要邀请码，注册即登录）。
会话属于登录的账号。
"""
import http.cookiejar, json, os, sys, time, urllib.error, urllib.request
sys.stdout.reconfigure(encoding="utf-8")
BASE = os.environ.get("WICKMIND_BASE", "http://127.0.0.1:8000")
argv = sys.argv[1:]
login = os.environ.get("WICKMIND_LOGIN", "")
register = ""
if "--login" in argv:
    i = argv.index("--login")
    login = argv[i + 1]
    del argv[i:i + 2]
if "--register" in argv:
    i = argv.index("--register")
    register = argv[i + 1]
    del argv[i:i + 2]
USAGE = "用法: python chat.py (--login 用户名:密码 | --register 用户名:密码:姓名[:stage_id]) <session_id|new|new:<topic_id>> <文本|->"
if len(argv) != 2 or (":" not in login and register.count(":") < 2):
    sys.exit(USAGE)
sid, text = argv
OPENER = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
JSON = {"Content-Type": "application/json"}
if register:
    parts = register.split(":", 3)
    path, auth_body = "/api/auth/register", dict(zip(("username", "password", "display_name", "stage_id"), parts))
else:
    user, _, pw = login.partition(":")
    path, auth_body = "/api/auth/login", {"username": user, "password": pw}
try:
    OPENER.open(urllib.request.Request(BASE + path, data=json.dumps(auth_body).encode(), headers=JSON))
except urllib.error.HTTPError as e:
    sys.exit(f"{'注册' if register else '登录'}失败：HTTP {e.code} {e.read().decode('utf-8', 'replace')}")
if sid == "new" or sid.startswith("new:"):
    profile = json.load(OPENER.open(BASE + "/api/pack"))["default_profile"]
    body = {"profile_id": profile, **({"topic_id": sid[4:]} if sid.startswith("new:") else {})}
    req = urllib.request.Request(BASE + "/api/sessions", data=json.dumps(body).encode(), headers=JSON)
    sid = json.load(OPENER.open(req))["id"]
    print("SESSION", sid)
body = json.dumps({"session_id": sid, "text": None if text == "-" else text}).encode("utf-8")
req = urllib.request.Request(BASE + "/api/chat", data=body, headers=JSON)
t0 = time.time(); first = None
evs = []
with OPENER.open(req) as r:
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
