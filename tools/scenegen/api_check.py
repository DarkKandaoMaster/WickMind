"""用后端真实 app（TestClient，临时 SQLite）把场景接口走一遍：地图、各课场景、素材、配音、活动出产物。

  python tools/scenegen/api_check.py --textbook ys-xxkj-g5 --units u5 [--activity]

--activity：再注册一个临时账号，对每课每个活动调 POST /api/lesson/activity，确认都能直接出产物（不经模型）。
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
_tmp = Path(tempfile.mkdtemp(prefix="scenegen-api-"))
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp / 'check.db'}"   # 不碰本机 / 线上库

import common  # noqa: E402,F401  （把 backend 加进 sys.path）


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--textbook", required=True)
    ap.add_argument("--units", default="")
    ap.add_argument("--activity", action="store_true")
    a = ap.parse_args()
    from fastapi.testclient import TestClient

    from app.main import app

    pack_id = common.PACK_ID
    bad = 0
    with TestClient(app) as c:
        pk = common.pack(fresh=False)
        tb = pk.textbook(a.textbook)
        units = [u for u in tb.units if not a.units or u.id in a.units.split(",")]
        for u in units:
            r = c.get(f"/api/pack/{pack_id}/textbooks/{tb.id}/units/{u.id}/map")
            m = r.json()
            print(f"地图 {u.id}: {r.status_code} auto={m.get('auto')} image={m.get('image_url')} "
                  f"intro_voice={bool((m.get('intro') or {}).get('voice_url'))} levels={[(l['lesson_id'], l['has_scene']) for l in m.get('levels', [])]}")
            if m.get("image_url"):
                rr = c.get(m["image_url"])
                bad += rr.status_code != 200
            for ls in u.lessons:
                r = c.get(f"/api/pack/{pack_id}/textbooks/{tb.id}/lessons/{ls.id}/scene")
                if r.status_code != 200:
                    print(f"  {ls.id}: {r.status_code} {r.text[:200]}")
                    bad += 1
                    continue
                s = r.json()
                lines = [s.get("intro"), s.get("why_hint"), s.get("summary")]
                cards = [cd for act in s["activities"] for cd in act.get("cards") or []]
                voiced = sum(1 for x in lines if x and x.get("voice_url")) + sum(1 for cd in cards if cd.get("voice_url"))
                total = sum(1 for x in lines if x) + len(cards)
                img = c.get(s["image_url"]) if s.get("image_url") else None
                acts = " ".join(f"{x['id']}:{x['kind']}{'*' if x['core'] else ''}" for x in s["activities"])
                print(f"  {ls.id}: default={s['default']} 图={img.status_code if img else '-'} 配音 {voiced}/{total}  {acts}")
                for x in [*lines, *cards]:
                    if x and x.get("voice_url"):
                        vr = c.get(x["voice_url"])
                        if vr.status_code != 200:
                            bad += 1
                            print("    配音取不到：", x["voice_url"])
        if a.activity:
            user = "sg" + uuid.uuid4().hex[:8]
            r = c.post("/api/auth/register", json={"username": user, "password": "check123456", "display_name": "流水线检查",
                                                   "stage_id": tb.stage, "textbook_id": tb.id})
            assert r.status_code in (200, 201), r.text
            for u in units:
                for ls in u.lessons:
                    if not pk.has_scene(tb.id, ls.id):
                        continue
                    s = c.get(f"/api/pack/{pack_id}/textbooks/{tb.id}/lessons/{ls.id}/scene").json()
                    topic = s["lesson"]["topics"][0]["id"]
                    sess = c.post("/api/sessions", json={"topic_id": topic, "textbook_id": tb.id, "lesson_id": ls.id}).json()
                    sid = sess.get("id") or sess.get("session", {}).get("id")
                    outs = []
                    for act in s["activities"]:
                        rr = c.post("/api/lesson/activity", json={"session_id": sid, "activity_id": act["id"],
                                                                  "textbook_id": tb.id, "lesson_id": ls.id})
                        j = rr.json() if rr.status_code == 200 else {}
                        art = j.get("artifact") or {}
                        ok = rr.status_code == 200 and (art or act["kind"] == "notes") and not j.get("fallback")
                        bad += not ok
                        outs.append(f"{act['id']}:{'ok' if ok else rr.status_code}"
                                    + (f"({(art.get('meta') or {}).get('generator')})" if art else ""))
                    print(f"  活动 {ls.id}: {' '.join(outs)}")
    print("问题数：", bad)
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
