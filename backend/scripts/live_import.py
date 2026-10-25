"""把随堂题草稿 yaml（scripts.live_drafts 生成、老师改过）批量录成某个课堂的 draft 题（课堂版方案 §G）。

用法（在 backend/ 目录下）：
  python -m scripts.live_import --live <课堂 id> --file data/live_drafts.yaml --login 用户名:密码 [--base http://127.0.0.1:8000]
  python -m scripts.live_import --live <课堂 id> --file data/live_drafts.yaml --db sqlite:///D:/…/xxx.db   # 直接写库（不经 HTTP）
  python -m scripts.live_import --file data/live_drafts.yaml --dry-run                                    # 只按接口规则校验每题

- HTTP 方式（默认）：先 POST /api/auth/login（老师账号），再逐题 POST /api/live/{id}/questions（与课堂页"手写"同一个接口），
  打印每题 id；单题不合格（422）打印原因、接着录下一题，最后有失败就退出码 1。
- --db 方式：不登录，直接用 app.live.service.add_question 写进该库（服务器上没开后端、或批量修数据时用）。
- 课堂要先开（课堂页"开始上课"或 POST /api/live），录入后题目是 draft，老师在"固定题"里挑着发；
  已经结束的课堂（closed）不能再录题（409）。
- yaml 每项的字段：kind / stem / options / answer / explanation / book_page / source（缺省 ai）；slides 只是备注，不上传。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml

from app.live import service as live_service

BODY_FIELDS = ("kind", "stem", "options", "answer", "explanation", "book_page", "source")


def load_items(path: Path) -> list[dict]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if isinstance(raw, dict):
        raw = raw.get("questions") or []
    if not isinstance(raw, list):
        raise SystemExit(f"{path} 应该是一个题目列表")
    return [x for x in raw if isinstance(x, dict)]


def to_body(item: dict) -> dict:
    body = {k: item[k] for k in BODY_FIELDS if k in item and item[k] is not None}
    if body.get("answer") is not None:
        body["answer"] = str(body["answer"])  # yaml 里 answer: 15 是 int，接口要字符串
    if isinstance(body.get("options"), list):
        body["options"] = [str(o) for o in body["options"]]
    body.setdefault("source", "ai")
    return body


def _where(i: int, item: dict) -> str:
    s = item.get("slides")
    pages = f" 第 {s[0]}～{s[1]} 页" if isinstance(s, list) and len(s) == 2 else ""
    return f"#{i}{pages}"


def check_local(body: dict) -> str | None:
    """按服务端同一套规则先校验，返回错误原因或 None。"""
    try:
        live_service.normalize_question(body.get("kind"), body.get("stem"), body.get("options"), body.get("answer"),
                                        body.get("explanation"), body.get("book_page"))
    except live_service.LiveError as e:
        return e.message
    return None


def import_http(client, live_id: str, items: list[dict]) -> tuple[list[str], int]:
    """client 需要有 .post(path, json=…)（httpx.Client(base_url=…) 或 FastAPI TestClient），且已登录老师账号。"""
    ids: list[str] = []
    failed = 0
    for i, item in enumerate(items, 1):
        body = to_body(item)
        r = client.post(f"/api/live/{live_id}/questions", json=body)
        if r.status_code != 200:
            try:
                why = r.json().get("detail")
            except Exception:  # noqa: BLE001
                why = r.text[:200]
            print(f"  ✗ {_where(i, item)}  HTTP {r.status_code}：{why}")
            failed += 1
            if r.status_code in (401, 403, 404, 409):  # 没登录 / 不是老师 / 课堂不存在或不是你的 / 课堂已结束：后面也不会成
                break
            continue
        q = r.json()
        ids.append(q["id"])
        print(f"  ✓ {_where(i, item)}  {q['id']}  [{q['kind']}] {q['stem'][:40]}")
    return ids, failed


def import_db(db, live_id: str, items: list[dict]) -> tuple[list[str], int]:
    from app.db.models import LiveSession

    live = db.get(LiveSession, live_id)
    if live is None:
        raise SystemExit(f"库里没有课堂 {live_id}")
    ids: list[str] = []
    failed = 0
    for i, item in enumerate(items, 1):
        body = to_body(item)
        try:
            q = live_service.add_question(db, live, body, source=body.get("source") or "ai")
        except live_service.LiveError as e:
            print(f"  ✗ {_where(i, item)}  {e.message}")
            failed += 1
            if e.status == 409:
                break
            continue
        ids.append(q.id)
        print(f"  ✓ {_where(i, item)}  {q.id}  [{q.kind}] {q.stem[:40]}")
    return ids, failed


def _login(client, spec: str) -> None:
    user, sep, pw = spec.partition(":")
    if not sep or not user or not pw:
        raise SystemExit("--login 的格式是 用户名:密码")
    r = client.post("/api/auth/login", json={"username": user, "password": pw})
    if r.status_code != 200:
        raise SystemExit(f"登录失败：HTTP {r.status_code} {r.text[:200]}")
    role = (r.json().get("user") or {}).get("role")
    if role != "teacher":
        raise SystemExit(f"{user} 不是老师账号（role = {role}），录不了课堂题")


def run(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m scripts.live_import", description="随堂题草稿 yaml → 课堂 draft 题")
    ap.add_argument("--live", help="课堂 id（课堂页地址或 POST /api/live 的回包里有）")
    ap.add_argument("--file", required=True, help="草稿 yaml（scripts.live_drafts 的输出）")
    ap.add_argument("--login", metavar="用户名:密码", help="老师账号（HTTP 方式）")
    ap.add_argument("--base", default="http://127.0.0.1:8000", help="后端地址（HTTP 方式，默认 http://127.0.0.1:8000）")
    ap.add_argument("--db", help="数据库 URL：直接写库，不经 HTTP")
    ap.add_argument("--dry-run", action="store_true", help="只校验每题，不录入")
    args = ap.parse_args(argv)

    path = Path(args.file)
    if not path.exists():
        raise SystemExit(f"找不到 {path}")
    items = load_items(path)
    print(f"{path}：{len(items)} 道题")
    bad = 0
    for i, item in enumerate(items, 1):
        why = check_local(to_body(item))
        if why:
            bad += 1
            print(f"  ! {_where(i, item)}  不合格：{why}")
    if args.dry_run:
        print(f"校验完：{len(items) - bad} 道合格，{bad} 道不合格（dry-run，未录入）")
        return 1 if bad else 0
    if not args.live:
        raise SystemExit("要 --live <课堂 id>")

    if args.db:
        from app.config import get_settings
        from app.db import base as dbbase

        get_settings().database_url = args.db
        dbbase.init_db()
        with dbbase.get_session_factory()() as db:
            ids, failed = import_db(db, args.live, items)
    else:
        if not args.login:
            raise SystemExit("HTTP 方式要 --login 用户名:密码（或者用 --db 直接写库）")
        import httpx

        with httpx.Client(base_url=args.base.rstrip("/"), timeout=httpx.Timeout(30.0, connect=10.0)) as c:
            _login(c, args.login)
            ids, failed = import_http(c, args.live, items)
    print(f"录入 {len(ids)} 道 draft 题（失败 {failed}）→ 课堂 {args.live}")
    return 1 if failed else 0


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    raise SystemExit(run())


if __name__ == "__main__":
    main()
