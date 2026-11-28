# tools/scenegen：游戏版内容流水线（施工-游戏 §6）

把一本教材的课批量做成"场景课"：场景插画 + 入口热区、讲义卡片、小游戏、绘本、题库、预合成配音，全部写进 `packs/k12-ai/`，
现场点开即得（不经模型）。批量、可重跑、有缓存；每写一批 yaml 都跑 `load_pack`，不通过就把这批挪回草稿区，课程包始终能加载。

## 用法（Mac，myenv 的 python；仓库根目录下）

```bash
# 一个单元全做（默认步骤 plan,images,quiz,games,stories,voice，最后 write + check）
python tools/scenegen/run.py --textbook ys-xxkj-g5 --units u5
# 只做几课 / 只跑几步 / 忽略缓存重做
python tools/scenegen/run.py --textbook ys-xxkj-g5 --units u5 --lessons u5-1,u5-2 --steps plan,images
python tools/scenegen/run.py --textbook ys-xxkj-g5 --units u5 --steps voice --force
# 顺带给没有地图的单元画闯关地图；题库额外覆盖知识点（all = 本学段全部知识点）
python tools/scenegen/run.py --textbook ys-xxkj-ai --maps --quiz-topics all
# 用真实后端 app（临时 SQLite）把接口走一遍：地图 / 场景 / 图片 / 配音 / 每个活动直接出产物
python tools/scenegen/api_check.py --textbook ys-xxkj-g5 --units u5 --activity
```

OpenAI key 由后端 `app.config.get_settings()` 从 `config/.env` 读，脚本不打印。日志与花费估计：`data/logs/scenegen-<时间>.json`
（每次调用的模型、token / 张数 / 秒数、估算美元，以及问题清单）。中间产物：`data/scenegen/<教材>/<课>/`
（`plan.json` 策划草稿、`images.json` 热区校验、`scene-try*.png` 原图、`game.html` 可直接打开玩、`story-img/`），
**人审看 `data/scenegen/<教材>/overlays/<课>.png`**（插画 + 入口框 + 入口文字 + 禁区着色）。

## 每一步做什么

| 步骤 | 模型 | 产物 | 缓存键 |
|---|---|---|---|
| `plan` 策划 | gpt-6.2-astra（Responses，reasoning low） | `data/scenegen/<tb>/<lesson>/plan.json` | 上下文（课名、知识点、本学段讲义、教材页文字）+ 提示词 + 版本号 |
| `images` 插画 | gpt-image-2.6-sunburst 1536×1024 medium；gpt-6-luna 看图 | `scenes/<tb>/img/<lesson>.webp`（≤400 KB）、卡片小图 `<lesson>-c<k>.webp`；`--maps` 时 `img/map-<unit>.webp` + `maps/<unit>.yaml` | 提示词 + 用到的槽位 |
| `quiz` 题库 | astra 出题，luna 盲答交叉核对 | `quiz_bank/<topic>.yaml` 末尾一段 `sg-<topic>-<profile>-NN`（带 `profiles`） | 已有本学段 sg- 题就跳过 |
| `games` 小游戏 | （配置来自策划）不通过时 astra 修一次 | `games/<topic>.<profile>.<tb>-<lesson>.yaml` | 模板 + 配置 |
| `stories` 绘本（kid） | astra 写故事（后端绘本提示词），sunburst 画 5 页 | `stories/<topic>.<profile>.<tb>-<lesson>/story.json + p<k>.webp + p<k>.mp3` | 提示词输入 |
| `write` 落盘 | — | `scenes/<tb>/lessons/<lesson>.yaml` | 每次都按现有素材重写（手写样板不动） |
| `voice` 配音 | gpt-audio-1.5 marin；gpt-4o-mini-transcribe 核对；兜底 gpt-4o-mini-tts | `voice/<sha1>.mp3` + `voice/index.json` | 文件在且 index 里文字一致就跳过 |
| `check` | — | `load_pack` + 每课 `Pack.scene()` | — |

要点：

- **构图模板**（`layouts.py`）：kid `k-sign-board`（室外：左木告示牌 + 右画架黑板）、`k-poster-screen`（室内：左墙海报 + 右墙电视）、
  `k-sign-right`（室外镜像：右告示牌 + 左小黑板）；teen `t-glass-tablet`（实验室：左磨砂玻璃板 + 右下平板）、`t-board-monitor`（教室：左黑板 + 右显示器）。
  物件写字面的位置写进插画提示词；模型只写"中间主体"。气泡位每个构图 7 个候选点（天空 / 墙面上方）。
- **热区校验**：luna 看图返回物件写字面的实际框与各气泡候选点是否空旷。物件找到了就用检测框（夹到合法范围：y 18～88、
  不压左下角小灯区 x<30 且 y>65）；找不到 / 框不能用 / 空旷气泡点不够 → 重画一次；再不行记问题、坐标按模板。
- **策划规则**（`plan.py` 的 `check_plan`，不合格贴回去让模型改，最多 3 次）：notes 必有且放 obj1，obj1 / obj2 都要用上；
  animation 只在知识点 syllabus 有 demos 且演示内容和这课相符时放；kid 必有 story、teen 不放；code 只在知识点有 labs 时放；
  play 的配置必须过 `app.agent.games.validate_config`；讲义卡片 3～5 张，kid 正文 ≤60 字、teen ≤120 字，只许 `**加粗**`，
  visual 只能 chips / bubble-demo / image（整课最多 1 张）/ null。core = notes / animation / play / quiz（story、code 不设 core）。
- **小游戏**：渲染后用 `tools/game_check.py` 的 `autosolve`（无头 Chrome `#autosolve`，要求 3 星通关）；不过就让 astra 按报错改一次，
  还不过就不写 yaml，场景里也不放"玩一玩"。
- **题库**：每个（知识点，学段）出 12 题、分摊到本教材讲这个知识点的各课；规则校验用 `quizbank.validate_item`（严格模式）；
  luna 不看答案独立作答（配对、步骤打乱后给它），和标准答案不一致的题丢掉。写成文件末尾带标记行的一段，
  **手写条目的文字和格式一个字不动**；`--force` 只整段替换本学段的 sg- 题。最后跑 `scripts.verify_bank`。
- **配音**：文件名 = 后端 `app.speech.tts.voice_key(text, profile)`（= sha1(tts_voice + 学段朗读语气 profile.voice_style + 文本)），
  和接口算 `voice_url` 的是同一个函数；台词文字按 `Pack.scene()` 解析后的取（卡片用 `SceneCard.speech()`），保证查得到。
  实际合成用 gpt-audio-1.5 + marin + 语气指令：kid = 用户选定的 05 号样音那段（`docs/决赛/游戏版原型/voice/gen_voices.py` 的 KID），
  teen = 沉稳版（`voice.py` 的 TEEN），system 要求原样朗读。转写去标点、数字转汉字后字符相似度 ≥ 0.9 算合格，不合格重做 ≤ 3 次，
  再不合格改 gpt-4o-mini-tts（marin + 同一段语气）。`index.json` 每条记 `text / seconds / model / sim / tries / log`。
- **手写样板不覆盖**：场景 / 地图 / 题库文件第一行是 `# scenegen 生成` 的才是流水线写的；要手改就删掉这行，流水线以后不再动它。
  手写样板课（如第19课）只补配音；它引用的绘本目录可以重生成（旧目录先挪到 `_待删除/`）。
- **不删文件**：脚本里没有删除操作；load_pack 不通过时新写的 yaml 挪到 `data/scenegen/<tb>/rejected/`。

- `--force` 对所有选中的步骤生效（包括 voice：会把这些课的台词全部重配）；只想重做某一步就配合 `--steps`、`--lessons` 缩小范围。
- **不要并行跑两个 run.py**：`voice/index.json`、`quiz_bank/<topic>.yaml` 是共享文件，按教材一本一本串行跑。

## 样板单元结果（2026-11-28，Mac）

ys-xxkj-g5 第五单元（p2，kid）：u5-1 / u5-2 / u5-3 / u5-5 全流程生成，u5-4（手写样板）只补配音 + 重做绘本；
另试跑 teen：gz-zj-xb4 第二章 u2-3、u2-4（p4）+ 第二章闯关地图。`api_check.py --activity` 两个单元问题数 0，`verify_bank` 通过。

| 项目 | 结果 |
|---|---|
| 场景图 | 6 张（kid 4、teen 2），热区校验全部一次通过；卡片小插图 2 张；teen 地图 1 张（8 个台子全部检测到） |
| 题库 | sorting.p2 12 题（0 丢）、heuristic-search.p4 12 题、decision-tree.p4 11 题（丢 1：核对模型把 4.5 cm 换算错，题本身是对的——宁可错杀） |
| 小游戏 | 6 个（sequence×2、sort-swap、classify、path-pick、split-pick），自动通关全部 3 星 |
| 绘本 | 5 本 × 5 页（含 u5-4 重做；旧的 3 页版挪到 `_待删除/stories-sorting.p2-*`） |
| 配音 | 在用 114 句（kid 87 + teen 27）；index 共 139 条（含绘本改短前的旧台词）里 132 条 gpt-audio 一次合格（95%），6 条重做后合格，1 句短句（"对啦！接着看下一对。"）3 次都读成"对了"，改用 gpt-4o-mini-tts |

**花费（估算，单价未逐项核实，见 common.py 的 PRICES）**：样板单元全部（含调试重跑）≈ 7.4 美元，teen 试跑 2 课 + 地图 ≈ 1.4 美元，合计 ≈ 8.9 美元。
一课的量级：kid ≈ 1.1 美元（策划 0.09、场景图 0.1～0.2、绘本 5 图 0.5、配音约 20 句 0.33、题库摊到每课很少），
teen ≈ 0.5 美元（没有绘本）；一张地图 ≈ 0.12 美元；一个（知识点，学段）题库 ≈ 0.06 美元。
**耗时**：策划 30～50 s / 课（并行）；场景图 25～35 s / 张（并发 4）；绘本 40～80 s / 本；配音约 0.4 s / 句（并发 6）。
一个 5 课的 kid 单元从零跑完约 5 分钟。

## 已知问题

1. **题库按知识点分、不按课分**：同一知识点的几课共用 `quiz_bank/<topic>.yaml`（第五单元 5 课全是 sorting），
   "考考你"可能抽到别的课的题（例如第16课抽到冒泡排序、甚至第27课网页排名的题）。需要后端支持按课筛题（题目加 `lessons` 字段或活动里写题目 id / tags）。
2. **小游戏台词的配音前端用不上**：intro / praise / hints 已合成进 `voice/`，但游戏 iframe 发 `NARRATE {text}` 时父页面不会按文字找预合成 mp3。
   需要后端在 play 产物里带 `{文字: voice_url}`，或前端 narration 走 `voice_key` / `voice_by_text` 查找。
3. **绘本插图里的数量对不上**：讲数字的故事（如冒泡排序 5、2、4、1），插图模型会把卡片画成点数，点数和正文不一致；提示词里已禁止，但模型不总听。
   插图只当装饰看；要求严格的话这类故事改用不出现卡片的画面。
4. **地图关卡顺序**由看图模型按路径排，弯路多时可能排错（gz-zj-xb4 第二章的 2.4～2.7 建议人看一眼 `overlays/map-u2.png`）。
5. **配音文件名依赖学段语气**：`voice_key` 里含 profile.voice_style，改 pack.yaml 的 voice_style 后所有台词都要重配（约 0.016 美元 / 句）；
   旧文件不会自动清理（留在 `voice/`，index 里也还在）。
6. 转写核对有同音字误识（桶→统、小鸭→小丫），所以用"两份转写都对不上的连续字 ≥ 4 才算漏读"的规则；仍建议人抽听。
7. 通用场景（`_defaults`）台词带课名，voice 步骤会给所选课里没有专属场景的课也配上开场 / 提示 / 小结。
