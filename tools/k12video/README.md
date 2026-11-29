# tools/k12video：K12 教学微视频（Remotion）

赛题答题要求 ②"推荐学习材料：教学视频、word、ppt"。这里做 K12 四个学段的配音讲解微视频（每条 60～120 s），放进场景课的"学习资料"。
做法照用户的讲解视频工程 `~/Release/DarkKandaoMaster_Video/`（`_template` + `_tools`）：narration.json → TTS → timeline（动画挂在旁白分句上）→ remotion render → finish（响度）→ 抽帧逐张看。那边只读，用到的模板 / 脚本复制到这里改。

## 产物

- 成片 `packs/k12-ai/videos/<id>.mp4`（不进 git，部署单独同步）、封面 `<id>.jpg`（入 git，≤ 300 KB，无字幕的片头帧）、清单 `index.yaml`（`scripts/build_index.py` 生成，源头是本目录 `videos.yaml`）。
- 规格：1920×1080、30 fps、H.264 yuv420p + AAC 48 kHz 160 kbps，响度 −16 LUFS、真峰值 ≤ −1.5 dBTP；单条 ≤ 15 MB（超了 finish.py 会按码率预算重编码）。中文字幕，不加音效、不加 BGM。
- 配音：OpenAI `gpt-4o-mini-tts`，voice `marin`（和产品里小灯一致），语气 instructions = 课程包 profile 的 `voice_style` + 视频旁白补充一句；p1 加"再慢一点"，p3 / p4 后期 ×1.12（atempo，不变调）。

## 目录

```
videos.yaml                    视频清单（标题、简介、知识点、学段、片头插画、封面帧）
src/Root.tsx  src/registry.ts  每条视频一个 Composition（id = 视频 id = 成片文件名）
src/base/                      theme（kid / teen 两套 token，对齐 frontend/src/app/game.css）、anim、timeline（复制自 _template，加了 vad）、fonts
src/components/                Frame（片头插画 + 小灯讲解员 + 旁白字幕 + 淡出）、Lamp（小灯 SVG，按语音包络张嘴）、Kit（卡片 / 标签 / 显隐 / 箭头 / 彩纸）、Summary（一句话记住）
src/<id>/                      narration.json（旁白定稿）→ narration.generated.ts（tts.py 生成）、check.py → data.generated.ts（数字核对）、timeline.ts、Video.tsx、脚本.md
scripts/tts.py                 配音（密钥由 backend 的 app.config 从 config/.env 读，脚本不读不打印）；签名不变走缓存；只改 tempo 不调接口
scripts/asr_check.py           本机 funasr + MOSS-Transcribe-Diarize（mps / fp32）转写核对配音
scripts/print_timeline.py      打印时间线；scripts/grab_frames.py 抽帧（→ 抽帧/<id>/，含 _总览.jpg）
scripts/finish.py              响度与体积；scripts/build_index.py 封面 + index.yaml（校验知识点对学段可见）
scripts/sync_assets.py         片头插画从课程包复制到 public/img/
scripts/build.sh <id>          render → finish → 抽帧 → 封面与清单
```

`public/fonts/`、`public/audio/`、`public/img/`、`scripts/raw/`、`out/`、`抽帧/`、`node_modules/` 不入 git。

## 准备（换机器）

```bash
cd tools/k12video
pnpm install
mkdir -p public/fonts && cp ~/Release/DarkKandaoMaster_Video/_template/public/fonts/NotoSansSC-VF.ttf public/fonts/   # Windows：C:\Windows\Fonts\NotoSansSC-VF.ttf
python scripts/sync_assets.py
python src/pixels-p1/check.py          # 顺带生成像素视频用的低分辨率图
python scripts/tts.py <id> --no-api    # 没有 public/audio 时去掉 --no-api 重新配音（约 0.02 美元一条）
```

## 新做一条

1. `src/<id>/narration.json`（`profile`、`items[{id, scene, speak, subs[{at, text}]}]`，可选 `voice_note` / `tempo`），`python scripts/tts.py <id>`。
2. 有数字 / 算法步骤就写 `src/<id>/check.py`，核对旁白并生成 `data.generated.ts`，画面只从那里取数。
3. `timeline.ts`（PLAN + K，`p(旁白, 分句开头文字)`）、`Video.tsx`（包在 `VideoFrame` 里），登记到 `src/registry.ts` 和 `videos.yaml`。
4. `pnpm exec tsc --noEmit`，`bash scripts/build.sh <id>`，看 `抽帧/<id>/_总览.jpg` 和单张，再 `python scripts/asr_check.py <id>`。

## 现有视频

| id | 标题 | 学段 | 知识点 |
|---|---|---|---|
| what-is-ai-p1 | 什么是人工智能 | p1, p2 | what-is-ai, ai-around-us |
| pixels-p1 | 图片里的小格子：像素 | p1, p2 | pixels |
| sorting-p2 | 冒泡排序：大的往后冒 | p2 | sorting |
| searching-p2 | 猜数游戏：二分查找 | p2 | searching |
| classify-p3 | 机器怎么学会分类：k 近邻 | p3, p4 | how-machines-learn, features, knn, classification-regression |
| decision-tree-p3 | 决策树：先问哪个问题 | p3, p4 | decision-tree |
| neuron-p4 | 人工神经元：加权求和再激活 | p4 | neuron, perceptron, neural-network |
| llm-p4 | 大模型怎样一个字一个字地说话 | p3, p4 | llm, tokenization, attention |
