"""配音核对：用本机 funasr + MOSS-Transcribe-Diarize（mps / fp32）逐条转写旁白 mp3，和 speak 原文比对（去标点、数字统一成汉字）。
    python scripts/asr_check.py sorting-p2 [更多视频 id ...]     # 结果写 scripts/cache/<id>-asr.json，打印相似度 < 0.9 的条目
"""
import difflib, json, os, re, subprocess, sys
from pathlib import Path

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["MODELSCOPE_OFFLINE"] = "1"
os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")
PROJ = Path(__file__).resolve().parents[1]
MODEL_PATH = str(Path.home() / ".cache/modelscope/models/openmoss--MOSS-Transcribe-Diarize/snapshots/master")
DIG = dict(zip("0123456789", "零一二三四五六七八九"))


def norm(s: str) -> str:
    s = re.sub(r"\[[^\]]*\]", "", s)
    s = re.sub(r"\d+(\.\d+)?", lambda m: "".join(DIG.get(c, c) for c in m.group(0)), s)
    s = s.replace("两", "二")
    return "".join(ch for ch in s if ch.isalnum()).lower()


def main():
    from funasr import AutoModel
    model = AutoModel(model="MOSS-Transcribe-Diarize", model_path=MODEL_PATH, device="mps", dtype="fp32", disable_update=True, max_new_tokens=600)
    for vid in sys.argv[1:]:
        nar = json.loads((PROJ / "src" / vid / "narration.json").read_text(encoding="utf-8"))
        res = {}
        tmp = PROJ / "out" / "asr"
        tmp.mkdir(parents=True, exist_ok=True)
        for it in nar["items"]:
            mp3 = PROJ / "public" / "audio" / vid / f"{it['id']}.mp3"
            wav = tmp / f"{vid}-{it['id']}.wav"
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(mp3), "-ac", "1", "-ar", "16000", str(wav)], check=True)
            r = model.generate(input=str(wav))
            heard = "".join(x.get("text", "") for x in r)
            ratio = difflib.SequenceMatcher(None, norm(it["speak"]), norm(heard), autojunk=False).ratio()
            res[it["id"]] = {"speak": it["speak"], "heard": heard, "ratio": round(ratio, 3)}
            flag = "" if ratio >= 0.9 else "  ← 请核对"
            print(f"{vid}/{it['id']} {ratio:.3f}{flag}" + (f"\n   原文 {it['speak']}\n   听到 {heard}" if flag else ""), flush=True)
        (PROJ / "scripts" / "cache" / f"{vid}-asr.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")


main()
