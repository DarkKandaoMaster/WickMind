# 预生成的演示动画

决赛现场演示不想等 40 秒的模型生成，所以这里放的是**手写**的动画讲解：纯 JS + SVG、自包含、不引任何外链。`tools/seed_demo.py` 会把它们当成 `create_animation` 的产物存进库（存成上课会话里的一条 assistant 消息），前端工作区和 `lesson_state` 的“看动画”步骤跟模型生成的产物一样认。

| 文件 | 学段 | 知识点 | 内容 |
| --- | --- | --- | --- |
| `how-machines-learn.p2.html` | p2 | how-machines-learn | 6 个猫 / 狗例子逐个“喂”给机器，分界线猜错就挪；最后判断一张新照片 |
| `sorting.p2.html` | p2 | sorting | 7 根柱子冒泡排序：相邻比较、交换、每轮锁定最大值、一轮没换就提前收工；可打乱 |
| `searching.p4.html` | p4 | searching | 15 个有序数，顺序查找和二分查找（lo / mid / hi）同步比较次数；滑块或点数字换目标 |
| `ai-can-cannot.p2.html` | p2 | ai-can-cannot | 四幕：看 1000 张照片 → 认车牌 / 猫 → 刺猬与“墙上画的猫”拿不准 → 三句话总结 |

四段都已改成方格纸配色（2026-11-06），截图在 `docs/决赛/截图-比赛版/预制动画-<名>.png`。

## 契约（和 `backend/app/agent/templates/generators/animation.md` 一致）

- 顶部 `<script type="application/json" id="widget-config">`：至少有 `topic_id`、`title`、`modality: "animation"`、`profile_id`；种子脚本只读这四个字段（`profile_id + topic_id` 决定种进哪个上课会话）。
- 元素：`#caption`（逐步说明）、`#main-btn`（开始 / 暂停 / 继续 / 重新开始）、`#step-btn`（单步 / 下一幕）、`#reset-btn`；空格 = 开始/暂停，R = 重置。
- 学习事件：第一次点开始或单步时 `parent.postMessage({type:'WIDGET_EVENT', event:'animation_started', topicId}, '*')`，播完发 `animation_finished`（重置后能再发一次）；另外发 `WIDGET_PROGRESS {text}` 给纸面右上角计数。
- 文末保留 `SET_WIDGET_STATE / HIGHLIGHT_ELEMENT` 监听器（searching 的 `target` 变量可被设置）。
- 配色**写死** hex（演示直出不经 `__THEME__` 注入），但只用方格纸 token（`frontend/src/app/globals.css`，与 `backend/app/agent/generators/base.py` 的 `THEME_COLORS / GLOW / PAPER` 一致），不发明新色：
  - 页面底白 `#FFFFFF`（= `--panel`，与 algoviz 等模板一样，嵌在白色面板里）；浅灰块 / 说明框底 `#F4F6F9`（`--bg`）；卡片描边 `#D9DEE7`（`--line`）、分隔线 `#EEF1F5`（`--line-soft`）；浅底 `#F0F3F8`（`--chip`）、轨道 / 未处理柱子 `#E6EAF1`（`--track`）；次按钮边与“已排除”淡字 `#C7CED9`（`--btn-line`）。
  - 墨色 `#16213B`（`--ink`）：正文、主按钮、“已排好 / 已找到 / 擅长”这类已完成元素；次文字 `#5A6478`（`--ink-2`）。
  - 琥珀 `#D9962B`（`--amber`）是唯一彩色：正在比较 / 当前元素；琥珀浅底 `#FBEFD6` + 深字 `#7A4F0A`（`--amber-soft / --amber-deep`）用于二分的 mid、猜错提示、“不擅长 / 拿不准”。琥珀底上只放墨色或深字。
  - **不用红绿**（这些不是练习结算）：原来的绿 = 墨色，原来的红 = 琥珀深字或次文字；猫 / 狗两类 = 墨色 / 琥珀；动物插画改成浅灰（`#F0F3F8` 毛色、`#C7CED9` 耳朵）。
  - 按钮：高 40、圆角 6；`.glow`（开始）= 墨色实心白字，`.ink`（暂停 / 单步）= 白底墨色描边，`.ghost` = 白底 `#C7CED9` 描边。说明框圆角 8 + 1px 描边。
  - 字体只用系统黑体栈 `"Noto Sans SC","PingFang SC","Microsoft YaHei",system-ui,sans-serif` + 等宽 `ui-monospace,Consolas,"Cascadia Mono",monospace`；不用衬线、不引 Google Fonts 等任何外链（SVG 里残留的 `class:'serif'` 现在也映射到黑体）。
- 布局：SVG `viewBox` + `width:100%`，在 480～700 宽的纸面里不溢出；动画全部走 `requestAnimationFrame` 补间；动画进行中再点“单步”会把当前这一步快进到结束。
- 篇幅：每个文件 11～16k 字符。

## 改动后

1. 起个静态服务看效果（别占 8000 / 3000）：`python -m http.server 8123 --directory packs/k12-ai/prebuilt/animations`，
   截图：`python tools/shot_cdp.py --url http://localhost:8123/sorting.p2.html --out data/shots/x.png --width 640 --height 620 --steps "wait:400;click:#main-btn;wait:3000"`。
   也可以直接用无头 Edge 截静态首屏：`msedge --headless=new --user-data-dir=<临时目录> --screenshot=x.png --window-size=1200,800 file:///.../sorting.p2.html`（不带 `--user-data-dir` 时可能不出图；`--virtual-time-budget` 下 rAF 补间和按钮 transition 常停在半路，看播放中的状态以真浏览器为准）。
2. `python tools/seed_demo.py --refresh [--user 用户名]` 把库里已经种过的产物换成新内容。
3. `cd backend; python -m pytest -q tests/test_seed_demo.py`（检查契约字段、幂等与“看动画”步骤）。

新增一段动画：文件名随意（建议 `<topic_id>.<profile_id>.html`），`widget-config` 里写对 `profile_id / topic_id`（该学段必须有这个知识点），再跑种子脚本即可。
