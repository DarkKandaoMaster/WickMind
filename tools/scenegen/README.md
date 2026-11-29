# tools/scenegen：游戏版内容流水线（施工-游戏 §6）

把一本教材的课批量做成"场景课"：场景插画 + 入口热区、讲义卡片、小游戏、绘本、题库、预合成配音，全部写进 `packs/k12-ai/`，
现场点开即得（不经模型）。批量、可重跑、有缓存、经得起长时间无人值守；每写一批 yaml 都跑 `load_pack`，
不通过的课挪回草稿区，课程包始终能加载。

## 用法（Mac，myenv 的 python；仓库根目录下）

```bash
# 一本 / 几本教材全做（--units 不写或写 all = 全书；默认步骤 plan,images,quiz,games,stories,voice，最后 write + check）
python tools/scenegen/run.py --textbook ys-xxkj-g5 --units all --maps
python tools/scenegen/run.py --textbook ys-xxkj-g3,ys-xxkj-ai --maps          # 逗号分隔 = 按顺序一本一本跑
# 只做几课 / 只跑几步 / 忽略缓存重做
python tools/scenegen/run.py --textbook ys-xxkj-g5 --units u5 --lessons u5-1,u5-2 --steps plan,images
python tools/scenegen/run.py --textbook ys-xxkj-g5 --units u5 --steps voice --force
# 全部知识点 × 学段的通用题（不依赖教材；每个（知识点，学段）保证 ≥ 8 道不带 lessons 的题）
python tools/scenegen/run.py --quiz-all [--profiles p1,p2,p3,p4] [--topics privacy,pixels]
# 用真实后端 app（临时 SQLite）把接口走一遍：地图 / 场景 / 图片 / 配音 / 每个活动直接出产物（--units 不写 = 全书）
python tools/scenegen/api_check.py --textbook ys-xxkj-g5 --units u5 --activity
```

参数：`--textbook`（逗号分隔几本）· `--units`（逗号分隔；不写或 `all` = 全书）· `--lessons` · `--steps` · `--force`
· `--maps`（给所选单元画闯关地图，已有的不重画；只有部分课映射、甚至一课都没映射的单元也画，没映射的关卡前端显示为灰）
· `--quiz-topics a,b|all`（教材流水线里顺带给这些知识点补通用题）· `--quiz-all` + `--profiles` / `--topics` · `--no-check`。

OpenAI key 由后端 `app.config.get_settings()` 从 `config/.env` 读，脚本不打印。
**日志**：`data/logs/scenegen-<时间>.json`（每 30 s 自动存一次：每次调用的模型、token / 张数 / 秒数、估算美元，每课各步结果，问题清单）
+ 同名 `.txt`（人看的汇总，跑完也会打印：每课各步 ok / cached / skip / FAIL、问题清单、本次与历次累计花费）。
中间产物：`data/scenegen/<教材>/<课>/`（`plan.json` 策划草稿、`images.json` 看图结果与入口坐标、`scene-try*.png` 原图、
`game.html` 可直接打开玩、`story.json` 绘本草稿（续跑用）、`story-img/`），题库中间结果 `data/scenegen/_quiz/`。
**人审看 `data/scenegen/<教材>/overlays/<课>.png`**（插画 + 1366×768 下入口的实际大小 + 物件文字区（黄框）+ 宝箱 + 禁区 / 顶栏线）。

## 每一步做什么

| 步骤 | 模型 | 产物 | 缓存 |
|---|---|---|---|
| `plan` 策划 | gpt-6.2-astra（Responses，reasoning low） | `data/scenegen/<tb>/<lesson>/plan.json` | **粘性**：已有策划就用（提示词改了也不重做，只提示）；`--force` 重做 |
| `images` 插画 | gpt-image-2.6-sunburst 1536×1024 medium；gpt-6-luna 看图 | `scenes/<tb>/img/<lesson>.webp`（≤400 KB）、卡片小图 `<lesson>-c<k>.webp`；`--maps` 时 `img/map-<unit>.webp` + `maps/<unit>.yaml` | 提示词 + 用到的槽位；入口坐标每次按现行规则从存下的看图结果重算（不调接口） |
| `quiz` 题库 | astra 出题，luna 盲答交叉核对 | `quiz_bank/<topic>.yaml` 末尾本学段一段 `sg-<topic>-<profile>-NN` | **按课**：这课已有 ≥3 道本课题就跳过，不够补差额 |
| `games` 小游戏 | （配置来自策划）不通过时 astra 修一次 | `games/<topic>.<profile>.<tb>-<lesson>.yaml` | 模板 + 配置 |
| `stories` 绘本（kid） | astra 写故事（后端绘本提示词），sunburst 画 5 页 | `stories/<topic>.<profile>.<tb>-<lesson>/story.json + p<k>.webp + p<k>.mp3` | **粘性**：做完的绘本 story_brief 没变就不重做；缺页的续画 |
| `write` 落盘 | — | `scenes/<tb>/lessons/<lesson>.yaml` | 每次按现有素材重拼；内容没变（只差时间戳）不重写（手写样板不动） |
| `voice` 配音 | gpt-audio-1.5 marin；gpt-4o-mini-transcribe 核对；兜底 gpt-4o-mini-tts | `voice/<sha1>.mp3` + `voice/index.json` | 文件在且 index 里文字一致就跳过 |
| `check` | — | `load_pack` + 每课 `Pack.scene()` + 入口间距检查 | — |

## 学习资料（讲义 / 课件 / 习题，`materials.py`，11-29 加）

```bash
python tools/scenegen/materials.py --textbook ys-xxkj-g3,ys-xxkj-g5,ys-xxkj-ai,gz-zj-xb4,gz-pep-xb4   # 默认只做有专属场景的课
python tools/scenegen/materials.py --textbook gz-zj-xb4 --lessons u2-3 [--force | --rebuild] [--all-mapped]
python tools/scenegen/run.py --textbook ys-xxkj-g5 --steps materials                               # 也可以当 run.py 的一步（不在默认步骤里）
```

- 每课：astra 一次写三份内容（讲义 / 课件 / 习题 JSON，依据教材页文字 + 本学段讲义 + 场景卡片；习题前面放题库里本课已核对的题）→
  规则检查（份量、要点字数、选择题答案字母、不许 Markdown / LaTeX / 知识点 id、ref 页码必须在本课页码范围）→ luna 独立复核（逐题做一遍）
  → 有问题 astra 出 JSON 补丁只改那几处 → 排版（`backend/app/agent/generators/material_design.py`，和现场生成同一套版式：
  kid 奶油 + 阳光黄 / teen 夜色 + 琥珀，16:9 课件封面用本课场景插画，讲义 A4 插画横幅）。
- p1（小学低年级）讲义写成"给爸爸妈妈的学习单"、课件是亲子小课件、习题是亲子小练习（文件名 / 卡片名来自 `_defaults.yaml` 的 `materials.profiles.p1`）。
- 产物 `packs/k12-ai/materials/<教材>/<课>/{handout.docx, slides.pptx, exercises.docx}`（**不进 git**，`tools/deploy-ss.sh` 和配音一起同步）
  + `materials.json`（大纲、下载名、页数，入 git）。中间产物 `data/scenegen/<教材>/<课>/materials.json`（内容粘性缓存：有就不再调模型；
  `--force` 重写；`--rebuild` 只按缓存重新排版，改版式用）。实测约 0.1～0.24 美元一课。
- 本机看效果：LibreOffice 转 PDF 再 pdftoppm（Mac 上没有微软雅黑会变方块：给 soffice 用 `-env:UserInstallation=<目录>`，
  把 `提交材料/PPT/v4/build/_fonts/` 的 msyh 字体放进 `<目录>/user/fonts/`）。

## 规则

### 无人值守

- **单课失败不影响别的课**：每步按课 `gather(return_exceptions)`，失败记进问题清单与汇总表（`FAIL：…`），别的课照跑；
  某一步整体出错（例如 load_pack 被别人改坏）也只记问题，接着跑后面的步骤。
- **重试**：所有 OpenAI 调用走 `common.api()`：超时 / 连接错误 / 429 限速 / 5xx 指数退避（5 s 起 × 2.5，最长 2 分钟，共 6 次），
  SDK 自己另有 2 次快速重试。**额度用完 / key 无效（401/403）= 致命错误**：不再发请求，已完成的照常落盘，汇总里写明，退出码 3。
- **续跑**：中途被打断（Ctrl-C、断网、关机）重跑同一条命令即可：策划 / 插画 / 小游戏 / 绘本（含写好故事、画了一半的）/
  题库（出完题还没写进题库的也有缓存）/ 配音都按缓存续上。
- **写回安全**：场景 yaml 整批写完 load_pack 不通过 → 整批撤回，再一课一课写、每课 load_pack，只把坏的那课挪到
  `data/scenegen/<tb>/rejected/`。题库写回前重新读文件、同步写完，几个协程写同一个文件不会互相覆盖。
- **并行度**（和样板时一样）：文字模型 6 路、生图 4 路、配音 6 路、Chrome 3 路。**不要同时跑两个 run.py**
  （`voice/index.json`、`quiz_bank/*.yaml` 是共享文件），一条命令里多本教材是串行的。
- 暂未收录（没有映射知识点）的课：策划 / 插画 / 题库 / 小游戏 / 绘本都跳过（汇总里记 `skip：暂未收录`），
  前端用 `_defaults` 通用场景；voice 步骤会给它的通用开场白配音。

### 题目带课（`lessons`）

- 教材流水线的 quiz 步骤给**每一课**出自己的题：kid 4 道、teen 5 道，依据本课教材页文字 + 本学段讲义，写
  `lessons: ["<教材>/<课>"]`（例 `ys-xxkj-g5/u5-1`），存进这课"考考你"用的那个知识点的题库（场景 quiz 活动的 topic，
  缺省 = 本课第一个知识点）。同一知识点被几本教材、几课映射时，每课各有各的题。
- 缓存按课：这课已有 ≥ 3 道本课题就跳过；不够就补到 4 / 5 道（已有的算数）。`--force` 只重出这课的流水线题。
- **通用题**（`--quiz-all`、`--quiz-topics`）不写 `lessons`，只按讲义 `docs/<topic>.md` 的 `## <profile>` 小节出；
  本学段可见、不带 lessons 的题（含手写的）都算数，不够 8 道才补差额。p1 题干 ≤30 字、选项 ≤8 字、fill 最多 1 道且只填数字。
- 后端抽题顺序：本课题 → 通用题 → 同知识点别的课的题（`quizbank.pick_for_lesson`）。
- 题号：本段最大号 + 1，已有题号不变（学习记录里的 item_id 不会错位）。样板的 35 道 sg- 题已按中间产物补上 lessons。

### 入口间距（`layouts.py` 末尾）

按前端 `frontend/src/app/game.css` 的实际尺寸，在 1366×768、1920×1080、1280×720、1440×900、1536×864、1280×800、1024×768
下逐一换算成插画像素检查：kid 气泡直径 clamp(104px, 9.2vw, 140px)（1366 下 ≈ 插画宽 9.2% / 高 13.8%），
teen 药丸 ≈ 80px + 文字宽 × 60px；任意两个入口（含过关后出现的宝箱）之间留 16px（竖直方向再扣漂浮的 12px），
大约相当于同一行气泡中心横向 ≥ 10.5%、同一列纵向 ≥ 18%；气泡不压物件热区（整框）和物件文字、不压小灯、
上沿钻到顶栏下面不超过 10px（kid 气泡中心 y ≥ 21.9%）。
挑位置 = 在看图判定空旷的候选点里按优先级找一组互不冲突的（每个构图 10 个候选点）；不够就用不空旷的点（算不合格、重画一次）；
还不够就少放一个非核心入口（story / code）并记问题。check 步骤对所有场景（含手写样板）再查一遍。

### 绘本插图不画数字

插图提示词只描述场景和角色的动作、情绪，并硬性禁止数字、点数、骰子点、带内容的卡片 / 牌子 / 黑板 / 屏幕 / 纸、文字；
故事模型写的每页 scene / characters 先过 `stories.scene_problems`（数字、数量词、card / sign / board / screen 之类），
有就让 astra 改写（排队、比高矮、举手……）。已生成的 5 本样板绘本没重画。

### 学段（p1 / p3）

- **p1（小学低年级，ys-xxkj-g3）**：kid 画风，另加一档"低年级"规则：讲义卡片 3～4 张、正文 ≤40 字、一句 ≤15 字、多用比喻；
  台词 ≤50 字、口语化；小游戏更小（classify 2 篮 ≤6 卡、sequence 4 步、pair-match ≤3 对、path-pick ≤5 点、pixel-paint ≤5×5、
  不用 split-pick，每项文字 ≤8 字）；必有绘本（每页 ≤60 字）。
- **p3（初中，ys-xxkj-ai）**：teen 画风，规则同 p4（不放绘本；知识点没有 labs 就不放编程）。
- 其余策划规则（`plan.py` 的 `check_plan`，不合格贴回去让模型改，最多 3 次）：notes 必有且放 obj1，obj1 / obj2 都要用上；
  animation 只在知识点 syllabus 有 demos 且演示内容和这课相符时放；kid 必有 story、teen 不放；code 只在知识点有 labs 时放；
  play 的配置必须过 `app.agent.games.validate_config`；只许 `**加粗**`；visual 只能 chips / bubble-demo / image（整课最多 1 张）/ null。
  core = notes / animation / play / quiz（story、code 不设 core）。
- **小游戏**：渲染后用 `tools/game_check.py` 的 `autosolve`（无头 Chrome `#autosolve`，要求 3 星通关；Chrome 自己出错会再跑一次）；
  不过就让 astra 按报错改一次，还不过就不写 yaml，场景里也不放"玩一玩"。
- **配音**：文件名 = 后端 `app.speech.tts.voice_key(text, profile)`，和接口算 `voice_url` 的是同一个函数；台词文字按 `Pack.scene()` 解析后的取。
  合成用 gpt-audio-1.5 + marin + 语气指令（kid = 05 号样音那段，teen = 沉稳版），转写相似度 ≥ 0.9 合格，不合格重做 ≤ 3 次，再改 gpt-4o-mini-tts。
- **手写样板不覆盖**：场景 / 地图 / 题库文件第一行是 `# scenegen 生成` 的才是流水线写的；要手改就删掉这行。手写样板课（第19课）只补配音。
- **不删文件**：脚本里没有删除操作；要换掉的旧绘本挪到仓库根 `_待删除/`，坏的场景 yaml 挪到 `data/scenegen/<tb>/rejected/`。

## 全量铺内容（主会话照这个敲）

**前提**：只跑这一个进程；后端 quizbank 已认 `lessons` 字段（verify_bank 会核对课存在且映射了该知识点）。
每条命令跑完看最后的汇总（或 `data/logs/scenegen-*.txt`）：`FAIL` 的课重跑同一条命令即可补上；看 overlays 抽查插画。

```bash
cd ~/Release/WickMind
# 1) 五年级剩余全部课（第五单元已做：只会给 u5 每课补到 4 道本课题、补画其它 7 个单元的地图）
python tools/scenegen/run.py --textbook ys-xxkj-g5 --units all --maps
python tools/scenegen/api_check.py --textbook ys-xxkj-g5 --activity
# 2) 三年级（小学低年级 p1 唯一教材；30 课里 12 课有映射，其余用通用场景；8 个单元都画地图）
python tools/scenegen/run.py --textbook ys-xxkj-g3 --units all --maps
python tools/scenegen/api_check.py --textbook ys-xxkj-g3 --activity
# 3) 人工智能专册（初中 p3）
python tools/scenegen/run.py --textbook ys-xxkj-ai --units all --maps
python tools/scenegen/api_check.py --textbook ys-xxkj-ai --activity
# 4) 浙教版选必 4 剩余（第二章 2.3 / 2.4 已做）
python tools/scenegen/run.py --textbook gz-zj-xb4 --units all --maps
python tools/scenegen/api_check.py --textbook gz-zj-xb4 --activity
# 5) 人教版选必 4
python tools/scenegen/run.py --textbook gz-pep-xb4 --units all --maps
python tools/scenegen/api_check.py --textbook gz-pep-xb4 --activity
# 6) 全部知识点 × 学段的通用题（138 个（知识点，学段），约 1100 道）
python tools/scenegen/run.py --quiz-all
```

也可以一条命令串起来（中途某本出错不影响下一本；致命错误会停）：
`python tools/scenegen/run.py --textbook ys-xxkj-g5,ys-xxkj-g3,ys-xxkj-ai,gz-zj-xb4,gz-pep-xb4 --units all --maps --quiz-all`，
但分开跑每本之后能先看汇总、跑 api_check，更稳。

**预计**（按样板与下面试跑实测外推；单价是 `common.PRICES` 里的估算）：

| 命令 | 新做的课 | 花费 | 耗时 |
|---|---|---|---|
| 1 ys-xxkj-g5（p2 kid） | 25 课 + 7 张地图（u5 只补题） | ≈ 28 美元 | 40～50 分钟 |
| 2 ys-xxkj-g3（p1 kid） | 11 课 + 7 张地图 + 18 课通用场景开场白配音 | ≈ 13 美元 | 20～25 分钟 |
| 3 ys-xxkj-ai（p3 teen） | 29 课 + 5 张地图 | ≈ 16 美元 | 25～30 分钟 |
| 4 gz-zj-xb4（p4 teen） | 20 课 + 4 张地图 | ≈ 11 美元 | 20 分钟 |
| 5 gz-pep-xb4（p4 teen） | 20 课 + 4 张地图 | ≈ 11 美元 | 20 分钟 |
| 6 --quiz-all | 约 135 个（知识点，学段）× 8～10 道 | ≈ 8 美元 | 10～15 分钟 |
| 合计 | 105 课、27 张地图、约 1100 道通用题 + 约 500 道本课题 | **≈ 85～90 美元** | **约 2.5～3 小时** |

一课的量级：kid ≈ 1.0～1.1 美元（场景图 + 卡片小图 0.2、绘本 5 图 0.5、配音约 18 句 0.18、策划 + 题 + 看图 0.15），
teen ≈ 0.5 美元；一张地图 ≈ 0.11 美元；一个（知识点，学段）通用题 ≈ 0.06 美元。最慢的是生图（每张 30～40 s，并发 4）。

## 试跑与估算（2026-11-28）

| 试跑 | 结果 | 花费 / 用时 |
|---|---|---|
| ys-xxkj-g3 第28课 初识人工智能（p1，全流程 + 第八单元地图） | 策划一次过（4 张卡，正文都 ≤40 字）；场景图热区一次通过；本课题 5 道；pair-match 3 星；绘本 5 页（每页 33～55 字，插图无数字）；配音 18 句，17 句一次合格，1 句（"请它画一画……滑雪的熊猫"）gpt-audio 3 次不合格、改用 mini-tts 仍 0.87，需人听；地图 4 个台子全检出 | 1.17 美元 / 4 分钟 |
| ys-xxkj-ai 第16课 决策树与智能推理（p3，全流程 + 第四单元地图） | 策划一次过（t-glass-tablet，p3 决策树没有演示 → 不放看动画）；热区一次通过；本课题 6 道；split-pick 3 星；配音 14 句全部合格；地图 5 个台子全检出 | 0.64 美元 / 2.6 分钟 |
| `--quiz-all --profiles p1,p3 --topics privacy` | 各写入 10 道通用题（p1 choice 6 / truefalse 3 / match 1；p3 五种题型都有），交叉核对 0 丢 | 0.12 美元 / 32 s |
| 重跑第28课同一条命令 | 全部 cached，场景 yaml 没有重写 | 0 美元 / 2 s |

两课的 `api_check.py --activity` 问题数都是 0；`verify_bank` 通过（后端已认 `lessons`）。

## 已知问题

1. ~~题库按知识点分、不按课分~~：已改成题目带 `lessons`（见上）。
2. **小游戏台词的配音前端用不上**：intro / praise / hints 已合成进 `voice/`，但游戏 iframe 发 `NARRATE {text}` 时父页面不会按文字找预合成 mp3。
   需要后端在 play 产物里带 `{文字: voice_url}`，或前端 narration 走 `voice_key` / `voice_by_text` 查找。
3. 绘本插图的数量：新生成的绘本已禁止画数字 / 卡片（见上）；样板 5 本没重画，冒泡排序那几本仍可能有点数对不上的卡片。
4. **地图关卡顺序**由看图模型按路径排，弯路多时可能排错（台子多的单元建议人看一眼 `overlays/map-<unit>.png`）。
5. **配音文件名依赖学段语气**：`voice_key` 里含 profile.voice_style，改 pack.yaml 的 voice_style 后所有台词都要重配（约 0.016 美元 / 句）；
   旧文件不会自动清理（留在 `voice/`，index 里也还在）。
6. 转写核对有同音字误识（桶→统、小鸭→小丫），所以用"两份转写都对不上的连续字 ≥ 4 才算漏读"的规则；仍建议人抽听。
7. 通用场景（`_defaults`）台词带课名，voice 步骤会给所选课里没有专属场景的课（含暂未收录的课）也配上开场 / 提示 / 小结。
8. 策划是粘性缓存：改了策划提示词（如 p1 规则）不会自动重做已有的课；要按新规则重做某几课用 `--lessons … --force`
   （会连带重画插画、重写绘本、重配台词）。

## 编程题库（`labgen.py`，11-29 补）

K12 的 Python 编程题 `packs/k12-ai/labs/<topic>/<lab>.yaml`（schema 见 `backend/app/agent/labbank.py`；题目可写 `profiles: [p4]`
限定学段，不写 = 该知识点所有学段都能用）。题目想法（知识点 × 学段 × 模式 × 一句话想法）写在 `labgen.py` 的 `IDEAS` 里，是人定的；
题面、代码、用例由 gpt-6.2-astra 起草，本地规则检查 + 后端运行器真跑参考答案出 expected（starter 不能原样通过、fix 题 starter 要能跑完），
再让 gpt-6-luna 只看题面 + 可见样例写一份答案跑全部用例交叉核对，对不上贴回去改题（最多 3 次修改），还不过不入库。

```bash
python tools/scenegen/labgen.py [--only knn,neuron] [--profiles p4] [--limit 3] [--force] [--dry]
cd backend && PYTHONIOENCODING=utf-8 python -m scripts.verify_labs --pack k12-ai      # 入库后必跑
```

缓存 `data/scenegen/_labs/<知识点>.<学段>.<模式>.<序号>.json`（起草稿、核对记录）；yaml 已写过的跳过。
syllabus 里各知识点的 `labs: [...]` 定推荐顺序（complete → fix → write），场景课"写代码"出第一道没通过的题。

**场景课的"写代码"入口**：teen 场景（p3 / p4）落盘（write 步骤）时，策划里没放 code、本课某个知识点有本学段能用的编程题，
就自动补一个"写代码"气泡（非核心，`assemble.code_activity`）：已有入口不动，在构图的气泡候选点里找一个和所有入口 / 宝箱 / 小灯 / 顶栏
都不冲突的点；找不到就不放并记一条说明。插画不重画、不调接口，所以加了题以后只要重跑 write：
`python tools/scenegen/run.py --textbook gz-zj-xb4,gz-pep-xb4,ys-xxkj-ai --steps ""`（空步骤 = 只做 write + check）。
后端另有兜底：专属场景里写了 code、但知识点没有本学段的题 → 运行时去掉该入口；通用场景同理（`Pack.has_labs`）。
