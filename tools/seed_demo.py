"""演示课预生成：把手写的动画讲解作为产物种进库，决赛现场不用等模型生成。

packs/<pack>/prebuilt/animations/*.html 每个文件的 #widget-config 里有 profile_id + topic_id：
按 (账号, 课程包, 学段, 知识点) 找或建上课会话（与 POST /api/sessions 带 topic_id 的逻辑一致），
插入一条 assistant 消息 + 一个 animation 产物（meta.generator = create_animation、meta.modality = animation、
meta.prebuilt = true），前端工作区与 lesson_state 的"看动画"步骤都认它。幂等：会话里已有同一文件的
预生成产物就跳过（--refresh 则用文件的新内容覆盖它的 html / title）。

用法（在项目根目录）：
  python tools/seed_demo.py                                  # 用 config/.env 的 DATABASE_URL，种给未登录用户
  python tools/seed_demo.py --user demo                      # 种给已注册账号 demo（账号要先在页面上注册）
  python tools/seed_demo.py --db sqlite:///D:/tmp/demo.db    # 指定库（SQLite / MySQL 连接串都行）
  python tools/seed_demo.py --refresh                        # 改了动画 HTML 后，覆盖库里已种的内容
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

MESSAGE = "右边是这一节的动画，点「开始」看看 →"
_CONFIG = re.compile(r'<script[^>]*id="widget-config"[^>]*>(.*?)</script>', re.S)


def read_animation(path: Path) -> dict:
    """读一个预生成动画：返回 {file, html, profile_id, topic_id, title}；缺字段抛 ValueError。"""
    html = path.read_text(encoding="utf-8")
    m = _CONFIG.search(html)
    if not m:
        raise ValueError(f"{path.name} 没有 #widget-config")
    cfg = json.loads(m.group(1))
    for k in ("profile_id", "topic_id", "title"):
        if not cfg.get(k):
            raise ValueError(f"{path.name} 的 widget-config 缺 {k}")
    if cfg.get("modality", "animation") != "animation":
        raise ValueError(f"{path.name} 的 modality 不是 animation")
    return {"file": path.name, "html": html, "profile_id": cfg["profile_id"], "topic_id": cfg["topic_id"], "title": cfg["title"]}


def _artifact_id(session_id: str, file: str) -> str:
    return "pb" + hashlib.sha1(f"{session_id}:{file}".encode()).hexdigest()[:10]


def _artifact(session_id: str, anim: dict) -> dict:
    """与 agent/generators/base.Artifact.to_dict() 同构（id / kind / title / meta / html）。"""
    return {
        "id": _artifact_id(session_id, anim["file"]),
        "kind": "html",
        "title": anim["title"],
        "meta": {
            "generator": "create_animation",
            "modality": "animation",
            "topic_id": anim["topic_id"],
            "prebuilt": True,
            "prebuilt_file": anim["file"],
        },
        "html": anim["html"],
    }


def _find_prebuilt(session, file: str):
    for m in session.messages:
        for i, a in enumerate(m.artifacts or []):
            meta = a.get("meta") or {}
            if meta.get("prebuilt") and meta.get("prebuilt_file") == file:
                return m, i
    return None, None


def seed(db, pack, anim_dir: Path, user_id: str | None = None, refresh: bool = False) -> list[dict]:
    """把 anim_dir 下的动画种进库，返回每个文件的处理结果 {file, session_id, created_session, action}。"""
    from app.db.models import ChatSession, Message
    from app.learner import lesson as lessons

    results = []
    for path in sorted(anim_dir.glob("*.html")):
        anim = read_animation(path)
        pid, tid = anim["profile_id"], anim["topic_id"]
        if not pack.has_topic(pid, tid):
            raise ValueError(f"{path.name}：课程包 {pack.id} 的学段 {pid} 没有知识点 {tid}")
        now = datetime.now(timezone.utc)
        session = lessons.find_lesson_session(db, pack.id, pid, tid, user_id)
        created = session is None
        if created:
            session = ChatSession(user_id=user_id, pack_id=pack.id, profile_id=pid, topic_id=tid, title=pack.topic(tid).title)
            db.add(session)
            db.flush()
        msg, idx = _find_prebuilt(session, anim["file"])
        if msg is not None:
            if refresh:
                arts = [dict(a) for a in msg.artifacts]
                arts[idx] = {**arts[idx], "title": anim["title"], "html": anim["html"]}
                msg.artifacts = arts  # JSON 列要整体赋值才会被标记为已修改
                action = "refreshed"
            else:
                action = "skipped"
        else:
            seq = (session.messages[-1].seq + 1) if session.messages else 0
            m = Message(session_id=session.id, seq=seq, role="assistant", content=MESSAGE,
                        artifacts=[_artifact(session.id, anim)])
            db.add(m)
            session.messages.append(m)
            session.updated_at = now
            action = "inserted"
        db.commit()
        results.append({"file": anim["file"], "session_id": session.id, "profile_id": pid, "topic_id": tid,
                        "created_session": created, "action": action})
    return results


def main() -> int:
    ap = argparse.ArgumentParser(description="把手写的演示动画种进库（幂等）")
    ap.add_argument("--db", default="", help="数据库连接串，如 sqlite:///D:/x.db；不填用 config/.env 的 DATABASE_URL")
    ap.add_argument("--user", default="", help="种给哪个账号（用户名）；不填 = 本机未登录用户")
    ap.add_argument("--pack", default="", help="课程包 id；不填用 settings.toml 的 active_pack")
    ap.add_argument("--dir", default="", help="动画目录；不填用 packs/<pack>/prebuilt/animations")
    ap.add_argument("--refresh", action="store_true", help="已种过的用文件的新内容覆盖")
    a = ap.parse_args()

    if a.db:
        os.environ["DATABASE_URL"] = a.db  # 必须在导入 app.config 之前；环境变量优先于 .env
    from app.auth.service import find_user
    from app.config import get_settings
    from app.db import base as dbbase
    from app.packs.loader import load_pack

    pack = load_pack(a.pack or get_settings().active_pack)
    anim_dir = Path(a.dir) if a.dir else pack.dir / "prebuilt" / "animations"
    dbbase.init_db()
    db = dbbase.get_session_factory()()
    try:
        user_id = None
        if a.user.strip():
            u = find_user(db, a.user.strip())
            if u is None:
                print(f"账号 {a.user} 不存在：先在页面上注册，再跑这个脚本。", file=sys.stderr)
                return 2
            user_id = u.id
        rows = seed(db, pack, anim_dir, user_id=user_id, refresh=a.refresh)
    finally:
        db.close()
    who = a.user.strip() or "未登录用户"
    print(f"课程包 {pack.id} · 账号 {who} · {anim_dir}")
    for r in rows:
        sess = "新建会话" if r["created_session"] else "已有会话"
        print(f"  {r['file']:<28} {r['profile_id']}/{r['topic_id']:<20} {sess} {r['session_id']}  {r['action']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
