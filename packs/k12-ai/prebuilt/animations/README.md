# 预生成的演示动画

决赛现场演示不想等 40 秒的模型生成，所以这里放的是**手写**的动画讲解：纯 JS + SVG、自包含、不引任何外链。`tools/seed_demo.py` 会把它们当成 `create_animation` 的产物存进库（存成上课会话里的一条 assistant 消息），前端工作区和 `lesson_state` 的“看动画”步骤跟模型生成的产物一样认。

| 文件 | 学段 / 主题色 | 知识点 | 内容 |
| --- | --- | --- | --- |
| `how-machines-learn.p2.html` | p2 · meadow | how-machines-learn | 6 个猫 / 狗例子逐个“喂”给机器，分界线猜错就挪；最后判断一张新照片 |
| `sorting.p2.html` | p2 · meadow | sorting | 7 根柱子冒泡排序：相邻比较、交换、每轮锁定最大值、一轮没换就提前收工；可打乱 |
| `searching.p4.html` | p4 · graphite | searching | 15 个有序数，顺序查找和二分查找（lo / mid / hi）同步比较次数；滑块或点数字换目标 |
| `ai-can-cannot.p2.html` | p2 · meadow | ai-can-cannot | 四幕：看 1000 张照片 → 认车牌 / 猫 → 刺猬与“墙上画的猫”拿不准 → 三句话总结 |

## 契约（和 `backend/app/agent/templates/generators/animation.md` 一致）

- 顶部 `<script type="application/json" id="widget-config">`：至少有 `topic_id`、`title`、`modality: "animation"`、`profile_id`；种子脚本只读这四个字段（`profile_id + topic_id` 决定种进哪个上课会话）。
- 元素：`#caption`（逐步说明）、`#main-btn`（开始 / 暂停 / 继续 / 重新开始）、`#step-btn`（单步 / 下一幕）、`#reset-btn`；空格 = 开始/暂停，R = 重置。
- 学习事件：第一次点开始或单步时 `parent.postMessage({type:'WIDGET_EVENT', event:'animation_started', topicId}, '*')`，播完发 `animation_finished`（重置后能再发一次）；另外发 `WIDGET_PROGRESS {text}` 给纸面右上角计数。
- 文末保留 `SET_WIDGET_STATE / HIGHLIGHT_ELEMENT` 监听器（searching 的 `target` 变量可被设置）。
- 配色**写死**为对应学段的 hex（种子脚本不注入主题）：纸面底 `#FFFDF8`、墨色 `#221E19`、学段主色 / deep / soft、暖光 `#F5AE39` 只用于“正在比较 / 开始按钮”；不用紫色、靛蓝、渐变。标题与说明用衬线栈，按钮用系统黑体。
- 布局：SVG `viewBox` + `width:100%`，在 480～700 宽的纸面里不溢出；动画全部走 `requestAnimationFrame` 补间；动画进行中再点“单步”会把当前这一步快进到结束。
- 篇幅：每个文件 11～16k 字符。

## 改动后

1. 起个静态服务看效果（别占 8000 / 3000）：`python -m http.server 8123 --directory packs/k12-ai/prebuilt/animations`，
   截图：`python tools/shot_cdp.py --url http://localhost:8123/sorting.p2.html --out data/shots/x.png --width 640 --height 620 --steps "wait:400;click:#main-btn;wait:3000"`。
2. `python tools/seed_demo.py --refresh [--user 用户名]` 把库里已经种过的产物换成新内容。
3. `cd backend; python -m pytest -q tests/test_seed_demo.py`（检查契约字段、幂等与“看动画”步骤）。

新增一段动画：文件名随意（建议 `<topic_id>.<profile_id>.html`），`widget-config` 里写对 `profile_id / topic_id`（该学段必须有这个知识点），再跑种子脚本即可。
