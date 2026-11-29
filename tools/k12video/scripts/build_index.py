"""按 videos.yaml 生成封面与清单：
  - 封面 packs/k12-ai/videos/<id>.jpg：remotion still 渲染 poster 帧（不带字幕），1280×720，JPEG 质量从 88 往下调到 ≤ 300 KB；
  - 清单 packs/k12-ai/videos/index.yaml：videos: [{id, title, summary, topics, profiles, file, poster, duration_s}]，
    只收已有成片的条目；topics 必须在 syllabus 里存在且对所列每个学段可见（用后端 loader 校验）。
    python scripts/build_index.py
"""
import io, json, subprocess, sys
from pathlib import Path

import yaml
from PIL import Image

PROJ = Path(__file__).resolve().parents[1]
ROOT = PROJ.parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.packs.loader import get_pack  # noqa: E402

DEST = ROOT / "packs" / "k12-ai" / "videos"
cfg = yaml.safe_load((PROJ / "videos.yaml").read_text(encoding="utf-8"))
pack = get_pack("k12-ai")
out = []
problems = []
for v in cfg["videos"]:
    mp4 = DEST / f"{v['id']}.mp4"
    for pid in v["profiles"]:
        visible = {t.id for _, t in pack.topics_for(pid)}
        for tid in v["topics"]:
            if tid not in visible:
                problems.append(f"{v['id']}: 知识点 {tid} 对学段 {pid} 不可见或不存在")
    if not mp4.exists():
        print(f"跳过 {v['id']}（还没有成片）")
        continue
    info = json.loads(subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", str(mp4)],
                                     capture_output=True, text=True).stdout)
    dur = round(float(info["format"]["duration"]), 1)
    png = PROJ / "out" / f"{v['id']}-poster.png"
    r = subprocess.run(["npx", "remotion", "still", "src/index.ts", v["id"], str(png), f"--frame={v['poster']}",
                        '--props={"poster":true}', "--log=error"], cwd=PROJ, capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(f"{v['id']} 封面渲染失败：{r.stderr[-400:]}")
    im = Image.open(png).convert("RGB").resize((1280, 720), Image.LANCZOS)
    for q in range(88, 40, -4):
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=q, optimize=True, progressive=True)
        if buf.tell() <= 300_000:
            break
    (DEST / f"{v['id']}.jpg").write_bytes(buf.getvalue())
    out.append({"id": v["id"], "title": v["title"], "summary": v["summary"], "topics": v["topics"], "profiles": v["profiles"],
                "file": f"{v['id']}.mp4", "poster": f"{v['id']}.jpg", "duration_s": dur})
    print(f"{v['id']}: {dur}s，{mp4.stat().st_size / 1e6:.2f} MB，封面 {buf.tell() // 1024} KB（q{q}）")
if problems:
    print("\n".join(problems))
    sys.exit(1)
head = ("# K12 教学微视频清单（tools/k12video/scripts/build_index.py 生成，勿手改；源头是 tools/k12video/videos.yaml）。\n"
        "# mp4 不进 git（部署单独同步），封面 jpg 入 git。topics = syllabus 知识点 id，profiles = 适用学段。\n")
(DEST / "index.yaml").write_text(head + yaml.safe_dump({"videos": out}, allow_unicode=True, sort_keys=False, width=200), encoding="utf-8")
print(f"index.yaml：{len(out)} 条")
