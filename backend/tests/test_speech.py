import wave


def test_tts_text_cleaning():
    from app.speech.tts import to_speech_text

    md = "## 什么是算法\n\n**算法**就是`一步一步`的做法：\n\n- 第一步\n- 第二步\n\n```python\nprint(1)\n```\n\n看[这里](http://x)。$x^2$ 完 |表| \n\n（已在工作区展示：动画）"
    out = to_speech_text(md)
    assert "**" not in out and "`" not in out and "#" not in out and "print(1)" not in out
    assert "这里有一段代码" in out and "看这里。" in out and "已在工作区展示" not in out
    assert out.startswith("什么是算法\n算法就是一步一步的做法：\n第一步\n第二步")
    assert to_speech_text("先看" + r"\(x^2\)" + "和$x^3$。" + "\\[\nx^4\n\\]\n$$\nx^5\n$$\n**再试试**。") == "先看和。\n再试试。"


def test_asr_clean_and_transcribe_endpoint(client, monkeypatch, tmp_path):
    from app.speech import asr

    assert asr.clean_text("<|zh|><|NEUTRAL|><|Speech|><|withitn|>你好  小灯。") == "你好 小灯。"

    # 假模型：不下载 funasr，只验证 ffmpeg 转码 + 接口链路
    class Fake:
        def generate(self, **kw):
            assert kw["input"].endswith(".wav")
            return [{"text": "<|zh|><|HAPPY|>我想听一个故事"}]

    monkeypatch.setattr(asr, "_model", Fake())
    wav = tmp_path / "a.wav"
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\x00\x00" * 16000)  # 1 s 静音
    r = client.post("/api/speech/asr", files={"file": ("a.wav", wav.read_bytes(), "audio/wav")})
    assert r.status_code == 200, r.text
    assert r.json() == {"text": "我想听一个故事", "duration": 1.0, "language": "zh"}
    assert client.get("/api/speech/status").json()["ready"] is True
    assert client.post("/api/speech/asr", files={"file": ("b.webm", b"xx", "audio/webm")}).status_code == 400


def test_tts_split_segments():
    from app.speech.tts import split_segments

    text = "第一句。第二句很长很长很长很长很长很长很长很长很长很长很长很长很长很长很长很长很长很长很长很长很长很长很长很长很长很长！第三句？第四句。"
    segs = split_segments(text, 40)
    assert segs[0] == "第一句。" and "".join(segs) == text
    assert all(len(x) <= 60 for x in segs)  # 单句超长不切
    assert split_segments("没有标点的一句话", 40) == ["没有标点的一句话"]


def test_tts_stream_and_cache(client, monkeypatch, tmp_path):
    from app.speech import tts

    calls = []

    class Resp:
        def __init__(self, text):
            self.text = text

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def iter_bytes(self, n):
            yield f"[{self.text}]".encode()
            yield b"#"

    class Speech:
        class with_streaming_response:
            @staticmethod
            def create(**kw):
                calls.append(kw)
                return Resp(kw["input"])

    class Client:
        class audio:
            speech = Speech()

    monkeypatch.setattr(tts.llm, "get_client", lambda: Client())
    monkeypatch.setattr(tts, "TTS_DIR", tmp_path / "tts")
    monkeypatch.setattr(tts, "_jobs", {})
    body = {"text": "**你好**，我是小灯。今天我们学中序遍历：先遍历左子树，再访问根结点，最后遍历右子树，每个结点恰好访问一次！准备好了吗？", "profile_id": "undergrad"}
    r1 = client.post("/api/speech/tts", json=body).json()
    assert r1["cached"] is False and r1["url"].startswith("/api/speech/tts/") and r1["segments"] >= 2
    audio = client.get(r1["url"]).content
    # 各段按顺序拼接，内容 = 洗过 markdown 的口语文本
    assert audio == b"[\xe4\xbd\xa0\xe5\xa5\xbd\xef\xbc\x8c\xe6\x88\x91\xe6\x98\xaf\xe5\xb0\x8f\xe7\x81\xaf\xe3\x80\x82]#" + b"".join(f"[{c['input']}]#".encode() for c in calls[1:])
    assert "".join(c["input"] for c in calls) == "你好，我是小灯。今天我们学中序遍历：先遍历左子树，再访问根结点，最后遍历右子树，每个结点恰好访问一次！准备好了吗？"
    assert all("**" not in c["input"] for c in calls) and calls[0]["voice"] == "marin"
    # 落盘后同样文本命中缓存 → 静态 URL
    r2 = client.post("/api/speech/tts", json=body).json()
    assert r2["cached"] is True and r2["url"].startswith("/api/media/tts/") and r2["url"].endswith(".mp3")
    assert (tmp_path / "tts" / r2["url"].rsplit("/", 1)[-1]).read_bytes() == audio
    assert client.post("/api/speech/tts", json={"text": "   "}).status_code == 400
    assert client.get("/api/speech/tts/nope.mp3").status_code == 404


def test_asr_status_fields(client, monkeypatch):
    """status 的 ready / loading / error / device 组合；不能触发 torch 导入（device 用 _device_known）。"""
    from app.speech import asr

    monkeypatch.setattr(asr, "_model", None)
    monkeypatch.setattr(asr, "_load_error", None)
    monkeypatch.setattr(asr, "_loading_started", False)
    monkeypatch.setattr(asr, "_device_cache", None)
    monkeypatch.setattr(asr, "_device", lambda: (_ for _ in ()).throw(AssertionError("status 不应触发 _device()")))

    # 没在加载
    s = client.get("/api/speech/status").json()
    assert s["ready"] is False and s["loading"] is False and s["error"] is None

    # 预加载线程已启动、还没完成
    monkeypatch.setattr(asr, "_loading_started", True)
    s = client.get("/api/speech/status").json()
    assert s["ready"] is False and s["loading"] is True and s["error"] is None

    # 加载失败
    monkeypatch.setattr(asr, "_load_error", "RuntimeError: boom")
    s = client.get("/api/speech/status").json()
    assert s["ready"] is False and s["loading"] is False and s["error"] == "RuntimeError: boom"

    # 加载完成：ready，且设备用的是缓存值
    monkeypatch.setattr(asr, "_load_error", None)
    monkeypatch.setattr(asr, "_model", object())
    monkeypatch.setattr(asr, "_device_cache", "cpu")
    s = client.get("/api/speech/status").json()
    assert s["ready"] is True and s["loading"] is False and s["device"] == "cpu"
    assert "tts_engine" in s


def test_asr_preload_not_gated_by_voice_modality(monkeypatch):
    """main.py 预加载只看 settings.speech.asr_preload，不看学段有没有开 voice。"""
    import inspect

    from app import main

    src = inspect.getsource(main.lifespan)
    assert "settings.speech.asr_preload" in src
    assert '"voice" in p.modalities' not in src
