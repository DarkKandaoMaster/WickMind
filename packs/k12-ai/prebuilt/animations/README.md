# 预生成的演示动画

决赛现场演示不想等 40 秒的模型生成，所以这里放的是**手写**的讲解动画：纯 JS + SVG、自包含、不引任何外链。syllabus 的 `demos[].prebuilt` 引用它们，上课走到"演示"步骤时编排器 `prebuilt_artifact()` 直接读文件出产物（不调模型），前端工作区和 `lesson_state` 的"看演示"步骤跟模型生成的产物一样认。

| 文件 | 学段 | 知识点 | 内容 |
| --- | --- | --- | --- |
| `how-machines-learn.p2.html` | p2 | how-machines-learn | 6 个猫 / 狗例子逐个“喂”给机器，分界线猜错就挪；最后判断一张新照片；14 拍约 100 s |
| `sorting.p2.html` | p2 | sorting | 7 根柱子冒泡排序：相邻比较、交换、每轮锁定最大值、一轮没换就提前收工；22 拍约 85 s，控件条上可"打乱" |
| `searching.p4.html` | p4 | searching | 15 个有序数，顺序查找和二分查找（lo / mid / hi）一轮一拍同步比较；7 拍约 65 s，控件条上的滑块或点数字换目标 |
| `ai-can-cannot.p2.html` | p2 | ai-can-cannot | 四幕：看 1000 张照片 → 认车牌 / 猫 → 刺猬与“墙上画的猫”拿不准 → 三句话总结；12 拍约 90 s |

2026-11-29 改成游戏风两套画风（`<html data-style="kid|teen">`，文件里写的是缺省，出产物时 `prebuilt_artifact()` 按观看学段的 `scene_style` 改写——同一段动画 p2 看是 kid、p3 / p4 看是 teen），旧版是方格纸配色；2026-11-10 改到共享播放器 WMPlayer 上（打开自动讲、一拍一句旁白），截图在 `docs/决赛/截图-比赛版/预制动画-<名>.png`，旧版留底在仓库根 `_待删除/prebuilt-旧版/`。

## 契约（和 `backend/app/agent/templates/generators/animation.md` 的新规范一致）

- 顶部 `<script type="application/json" id="widget-config">`：至少有 `topic_id`、`title`、`modality: "animation"`、`profile_id`，`description` / `steps` 写全（小灯看不到画面，靠它们和实时状态知道演示了什么）。
- body 从上到下：字幕 `#cap`（空）→ 舞台 `#stage`（SVG `viewBox`，`flex:1`）→ 控件条 `#bar`（空），然后一行占位 `<!--WM_PLAYER-->`，再是页面脚本。`prebuilt_artifact()` 用 `inject_player()` 把共享播放器 `backend/app/agent/templates/generators/_player/wm_player.js` 内联到占位处（接口见该文件顶部注释）。没有播放器时（直接双击打开）页面只显示一行"要由 WickMind 加载"的提示。
- 讲解拆成"拍"：每拍 = 一句旁白（字幕 + 朗读，适合朗读、一句一个意思）+ 若干关键帧（状态 → 状态的补间，`WMPlayer.tween`）；`render(i, {animate:false})` 同步画出第 i 拍结束时的静态快照（上一步 / 跳转 / `#step=N` 截图都走这条），`animate` 时从上一拍补间过来。拍长交给播放器（读完旁白 + 动作做完）。不写开始 / 单步按钮、不写自己的字幕区和计时器。
- `WM.create({… doneEvent:'animation_finished', donePayload:{topicId}, widget:'animation', onStep})`：播完最后一拍播放器发一次 `WIDGET_EVENT animation_finished`；每拍 `WIDGET_PROGRESS`（"3 / 22"）由播放器发，页面自己在 `onStep` 里发 `WIDGET_STATE {summary, detail}`。页面自己的控件（打乱、目标滑块）经 `extraControls` 挂到控件条末尾。
- 文末保留 `SET_WIDGET_STATE / HIGHLIGHT_ELEMENT` 监听器（searching 的 `target` 可被设置）。
- 游戏风：`:root[data-style="kid"]` / `[data-style="teen"]` 重定义下面这些同名 token（另加 `--on-amber` 琥珀底上的字、`--hue / --hue-soft` 第二种彩色、`--g-*` 页面底与卡片框），body 是带白边（kid）/ 玻璃（teen）的卡片、舞台是点阵底的内框；WMPlayer 的字幕与控件条在 data-style 下自带游戏风。四个文件里这一段 CSS 是同一份，改要一起改。
- 配色：`:root` 里写方格纸 token（名字与 `frontend/src/app/globals.css` 一致：`--panel --bg --ink --ink-2 --line --line-soft --btn-line --chip --track --amber --amber-soft --amber-deep`），CSS 用 `var(--…)`，SVG 里的颜色由脚本 `getComputedStyle` 读这些变量（补间里要用 hex 做 `WMPlayer.mix`）。墨色 = 正文 / 已完成，琥珀是唯一彩色（当前 / 正在比较），琥珀浅底 + 深字 = 二分的 mid、猜错、“不擅长 / 拿不准”；**不用红绿**。字体只用系统黑体栈 + 等宽。
- 首屏按 600 × 520 设计：字幕 2 行 + 舞台 + 控件条都能看全。

## 改动后

1. 生成可直接用浏览器打开的预览（播放器内联后写到别处，不改源文件）：
   ```powershell
   cd backend
   & $PY -c "from pathlib import Path; from app.agent.generators.player import inject_player as f; o=Path(r'..\data\shots\prebuilt'); o.mkdir(parents=True, exist_ok=True); [(o/p.name).write_text(f(p.read_text(encoding='utf-8')), encoding='utf-8') for p in Path(r'..\packs\k12-ai\prebuilt\animations').glob('*.html')]"
   ```
   打开 `data/shots/prebuilt/<名>.html`，地址后加 `#step=5` 看第 5 拍的静态快照、`#autoplay=0` 不自动播。截图：`python tools/shot_cdp.py --url file:///…/sorting.p2.html#step=3 --out x.png --width 600 --height 520`（控制台报错会打成 `!!` 行）。
2. `cd backend; python -m pytest -q tests/test_textbook.py`（契约字段、播放器内联、没有旧按钮）。

新增一段动画：文件名随意（建议 `<topic_id>.<profile_id>.html`），`widget-config` 里写对 `profile_id / topic_id`（该学段必须有这个知识点），再在 `syllabus.yaml` 该知识点的 `demos` 里加 `{prebuilt: animations/<文件名>, profiles: [<学段>]}`。
