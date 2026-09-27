# tts.py：旁白批量配音（MiniMax T2A v2）

把 `narration.json` 里每条旁白的 `speak`（读法版）送 MiniMax 合成，响度归一化后放进 Remotion 的 `public/audio/`，并生成时长清单。`text`（字幕 / 展示版）只进清单，不送合成。

密钥读取自 `config/.env` 的 `MINIMAX_API_KEY` / `MINIMAX_VOICE_ID`（python-dotenv），日志、清单、缓存里都不会出现它们的值。

## 用法

在 `提交材料/视频/remotion/` 目录下执行，`PY` = `D:\Programs\DevEnvironments\Anaconda\anaconda3\envs\myenv\python.exe`：

```powershell
& $PY scripts/tts.py                                   # 默认读 ../科普版/narration.json，只合成签名变了的条目
& $PY scripts/tts.py --only n03,n07 --force            # 只重做两条
& $PY scripts/tts.py --speed 1.1 --emotion calm        # 调语速 / 指定情绪（会让所有条目签名变化、全部重合成）
& $PY scripts/tts.py --pron scripts/pron.json          # 发音词典，见下
& $PY scripts/tts.py --model speech-2.8-turbo          # 换模型
& $PY scripts/tts.py --narration <临时.json> --test-dir <临时目录>   # 测试模式，不碰正式产物
```

## 产物

| 路径 | 说明 |
|---|---|
| `scripts/raw/<id>.mp3` | API 返回的原始 mp3（32 kHz / 128 kbps / 单声道） |
| `public/audio/<id>.mp3` | loudnorm（I=-16 / TP=-1.5 / LRA=11）后的成片音频，44.1 kHz / 128 kbps / 单声道，结尾不补静音 |
| `scripts/audio-durations.json` | `[{id, text, speak, seconds, frames30}]`，seconds 为 ffprobe 对成片 mp3 的实测值 |
| `src/video/narration.generated.ts` | `NARRATION` / `NARRATION_ORDER` / `FPS`，`src` 相对 `public/`，给 `staticFile()` 用；勿手改 |
| `scripts/tts-cache.json` | 每条的签名 sha1(model + voice_id + speed + speak + emotion + 发音词典) 与时长 |

- 缓存：签名不变且成片 mp3 还在就跳过，不调 API；`--force` 全部重做。
- 校验：原始 mp3 ffprobe 时长 ≤ 0.3 s 或 API 报错时重试，最多 3 次；仍失败的条目不进清单，退出码 1。
- 清单只收录"已有成片音频"的条目，顺序同 narration.json；缺音频的会在最后列出。
- 测试模式 `--test-dir DIR`：原始 mp3、缓存、两份清单都写进 DIR，成片写 `scripts/raw/test-<id>.mp3`。

## MiniMax 文档研究结论（2026-09-27）

来源：
- 同步语音合成 HTTP 接口：https://platform.minimax.cn/docs/api-reference/speech-t2a-http （platform.minimaxi.com 同路径 302 跳到此）
- 模型介绍：https://platform.minimax.cn/docs/guides/models-intro
- Speech 2.8 发布说明：https://www.minimax.cn/news/minimax-speech-28

1. **水印：有开关。** 请求体顶层 `aigc_watermark`（bool，默认 false），作用是在合成音频末尾添加"音频节奏标识"，仅对非流式生效。本工具显式传 `"aigc_watermark": false`。
2. **模型：默认 `speech-2.8-hd`。** 可选 speech-2.8-hd / 2.8-turbo / 2.6-hd / 2.6-turbo / 02-hd / 02-turbo / 01-hd / 01-turbo，2.8 为最新一代。官方描述 2.8-hd"情绪渲染融合语气词，重塑自然听感"，2.8-turbo"极致生成速度，更自然逼真的音频效果"；文档未给出中文效果的量化对比。旁白离线批量合成、不在乎延迟，所以选音质优先的 hd（第三方价目 hd 约 $100 / turbo 约 $60 每百万字符，本片几百字，差价可忽略）。
3. **emotion：支持。** `voice_setting.emotion` ∈ happy / sad / angry / fearful / disgusted / surprised / calm / fluent / whisper；fluent、whisper 仅 speech-2.6 系列，2.8 系列不支持 whisper（工具里做了校验）。不传则模型自动判断，工具不传时请求体里没有这个字段。
4. **pronunciation_dict**：`{"tone": ["原文/替换内容", ...]}`，替换内容可以是纯文本、括号包裹的带声调数字拼音、括号包裹的 IPA。声调 1～4 为四声、5 为轻声。例：
   ```json
   {"tone": ["处理/(chu3)(li3)", "灯芯/(deng1)(xin1)", "WickMind/维克迈恩德"]}
   ```
   `--pron` 也接受直接写字符串数组，工具会包成 `{"tone": [...]}`。
5. **text 长度**：单次 < 10000 字符，> 3000 字符官方建议改用流式；本工具对单条 speak > 3000 字符直接报错，请拆条。

## 实测（2026-09-27，speech-2.8-hd，speed 1，未指定 emotion）

| id | 句子 | 请求耗时 | audio_length | audio_size | ffprobe 原始 | 字数 | 字/秒 |
|---|---|---|---|---|---|---|---|
| test01 | 每一个提问，都是一根等待点亮的灯芯。 | 1.49 s | 3816 ms | 62772 B | 3.750 s，32 kHz，134 kbps，单声道 | 16 | 4.27 |
| test02 | 掌握度到百分之六十，就能解锁下一节。 | 0.68 s | 3420 ms | 56436 B | 3.367 s，32 kHz，134 kbps，单声道 | 16 | 4.75 |

- 字数 = speak 去掉标点与空白后的字符数；**平均约 4.5 字/秒**（32 字 / 7.117 s），即每分钟约 270 字。写旁白时 5 分钟视频的纯旁白上限约 1300 字（还要给转场留白）。
- 原始音频偏轻：volumedetect mean -37.4 / -38.0 dB、max -19.1 / -18.7 dB，积分响度约 -38 LUFS；loudnorm 后 mean -16.7 dB、max -1.9 / -1.8 dB、积分响度 -16.9 / -17.0 LUFS，时长不变。
- API 的 `audio_length` 比 ffprobe 实测多 40～70 ms，清单一律以 ffprobe 为准。
