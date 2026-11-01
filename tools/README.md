# 开发小工具（无人值守验证用）

- `dev-up.ps1`：与 `start.bat` 相同的两条命令（uvicorn :8000 + pnpm dev :3000），但隐藏窗口、等健康检查通过；`-Mock [-Fast]` 用 mock_server.py 代替真后端；日志与 PID 在 `%TEMP%\wickmind-dev\`。
- `dev-down.ps1`：按端口 8000/3000 杀进程树。
- `shot.ps1 -Url ... -Out x.png [-Budget 20000 -W 1600 -H 1000]`：Edge 无头截图（`--virtual-time-budget`，注意 CDN 脚本在虚拟时间里可能不执行；`-Out` 路径别带中文，Edge 收不到）。
- `shot_cdp.py --url ... --out x.png [--steps "..."]`：**能交互**的无头截图（Edge `--remote-debugging-port` + CDP）。支持 `wait/hover/click/xy/clickxy/frameclick/eval/scroll`，以及 `goto`（同一浏览器换页，cookie 保留）/ `type` / `key:Enter` / `shot:<中途截图>` / `until:<js 条件>` / `pdf:<path>`（`Page.printToPDF`，按页面 `@page` 尺寸出 PDF）/ `media:print`（模拟打印媒体）/ `frameeval:<js>`（在产物 iframe 里求值，独立进程的 sandbox iframe 也行，可按 `#widget-config` 的答案自动答题）；`--steps-file` 一行一步（JS 里可带分号），`--profile <dir>` 用固定浏览器目录跨次保留登录态；`click:text=学习记录` 按可见文本找元素，`clickxy:` 按绝对坐标点，可以点进 sandbox iframe 里的产物。它按真实时间跑。
- `mock_server.py [--port 8000] [--fast] [--db data/xxx.db]`：离线 mock 后端——复用真实 app（路由 / 数据库 / 题库 / labs / C 运行器），只把模型调用换成假的，检索用 `data/index/<pack>/` 的真实分块做词面匹配（不调 embedding），数据默认在 `data/wickmind-mock-ds.db`。`/api/code/run|submit` 照样走真编译器（`config/settings.local.toml` 的 `gcc_dir`）。
  - 自由提问的关键词：**"演示 / 动画"** → 这一轮给了 `create_stage_demo` 就走它（参数 `{request: 原话, context: 节标题}`，规则命中出确定性剧本，没命中走 mock 的预置剧本）；否则 `create_algo_demo`（按话里的知识点挑该节 syllabus 的 demos，话里点名"层次 / 非递归 / 哈夫曼……"就挑对应追踪器；该节没配 demos 就中序遍历教材树 `ABD##E##C#F##`，话里有"先序 / 后序"换次序）；**"出…题 / 练习 / 考"** → `create_quiz`（题库优先，题库不够时假模型补 2 道合法题）；**"编程 / 代码"** → `create_codelab`（labs 题库优先，没有题的节由假模型出一道"统计结点个数"）；**"讲义 / 习题 / PPT / 课件"** → `create_material`；其它 → 一段中序遍历讲解（带 C 代码块）。知识点按节标题的二字词重合度猜，猜不出用 5.5。
  - 上课会话按系统提示里的"当前步骤：X（kind）"走：讲解 → 数据结构口径的讲解；演示 / 练习 / 编程 → 一句话 + 调对应生成器（配了 demos 的演示步骤由编排器直出，假模型只说两三句）；小结 → 小结文字（含编程成绩）。带着工作区问"这题 / 第 n 题 / 答案 / 报错 / 我的代码 / 确认"时先引导、再给答案（编程题的参考代码只有编排器放进系统提示时才给得出）。
  - `/api/health` 返回 `{"ok": true, "mock": true}`。
  - 强制登录与邀请码照真实后端（阶段三）。启动时（`seed_invites`，幂等）：库里没有能用的老师码就建一个；确保有演示老师账号 `mock_teacher / mock123456` 和他名下的班级"演示班"、该班一个能用的学生码；把老师码、演示老师账号、学生码打印到 stdout（前端联调注册、`lesson_smoke --register` 用）。
- `lesson_smoke.py (--login 用户名:密码 | --register 用户名:密码:姓名:邀请码) [--base http://127.0.0.1:8000] [--topic traversal-recursive] [--lang c|cpp|py] [--keep]`（后端强制登录，两个登录参数必须给一个，之后的请求都带 Cookie；第一次用 mock 打印的学生码 `--register`，以后 `--login`；`--lang` 提交对应语言版本的参考答案，题库没有该版本就提示并退回主语言）：直连后端走完一节课（讲 → 演 → 练 → 编 → 结）：演示直出 1 s 内到达且 `meta.auto`、`demo_done`、按 widget-config 作答并记 `quiz_result`、取 `packs/<pack>/labs/<topic>/<lab_id>.yaml` 的参考答案 `POST /api/code/submit` 全部通过、`intent=summary` 小结、`lesson_summary` 事件、自由提问的 `lesson_hint`、学习地图本节状态。按本节 steps 自动跳过没有的步骤；mock 与真实后端都能跑（真实后端会花模型费用）。
- `chat.py --login 用户名:密码 <session_id|new|new:<topic_id>> <文本|->`：先登录，再直连后端发消息、打印事件统计 / 引用 / 产物与全文（`-` = 让智能体开场；环境变量 `WICKMIND_BASE` 改后端地址，`WICKMIND_LOGIN=用户名:密码` 可代替 `--login`；会话属于登录的账号）。
- `coderun_probe.py`：C 运行器选型验证（编译 / 运行 / 超时 / 内存 / 输出上限 / 黑名单）。
- `algoviz_check.mjs`：`node tools/algoviz_check.mjs`，算法演示 JS 追踪器与 Python `ds/tree.py` 对拍。

比赛版的录屏 / 剪辑 / 预置动画工具（`record_demo.py`、`cut_demo.py`、`seed_demo.py`）已移到 `_待删除/tools-k12-20261025/`；要看用 `git checkout k12-competition-final`。

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File tools\dev-up.ps1 -Mock -Fast
& $PY tools\lesson_smoke.py --register smoke_stu:secret123:冒烟同学:<mock 打印的学生码>   # 以后用 --login smoke_stu:secret123
& $PY tools\chat.py --login smoke_stu:secret123 new "演示一下层次遍历"
powershell -NoProfile -ExecutionPolicy Bypass -File tools\shot.ps1 -Url http://localhost:3000/ -Out shot.png
powershell -NoProfile -ExecutionPolicy Bypass -File tools\dev-down.ps1
```

## 课堂版（2026-10-25）

### mock 后端用 8010 端口

8000 / 3000 上常有正在用的服务（真后端或别人起的 mock），自测课堂功能时另起一套，互不打扰：

```powershell
& $PY tools\mock_server.py --port 8010 --fast --db data\wickmind-mock-8010.db   # 独立库；启动时打印老师码、mock_teacher / mock123456、"演示班"学生码
$env:BACKEND_URL="http://127.0.0.1:8010"; pnpm dev --port 3010                    # 要看前端时（frontend/ 下；next.config.ts 与透传 Route Handler 都读 BACKEND_URL）
```

下面各脚本加 `--base http://127.0.0.1:8010` 指过去；用完关掉 8010 / 3010 的进程（`dev-down.ps1` 只管 8000 / 3000）。mock 里课堂的"小灯出题"固定返回一道"结点的度"选择题、closed 后的分析固定一句话（替换 `live.service._model`，不联网）。

### `live_smoke.py`：课堂接口冒烟 + 小并发压测

```powershell
& $PY tools\live_smoke.py --base http://127.0.0.1:8010 --login mock_teacher:mock123456 --students 30
```

老师开课（再调一次应返回同一个）→ 手写一题（+ 小灯出一题，`--no-generate` 跳过）→ 发题 → N 个学生并发轮询 `current` / 作答 → 统计 → 结束，打印每一步耗时与学生请求的 p50 / p95 / 最大值。参数：`--login 用户名:密码` 或 `--register 用户名:密码:姓名:老师邀请码`（二选一）、`--students 30`、`--class <班级 id 或名字>`（默认老师的第一个班，没有就建"课堂冒烟班"）、`--student-code`（默认用老师接口找 / 建一个）、`--prefix live_s`（学生账号 `live_s001…`，先登录、登不上再注册）、`--student-password`、`--seconds 30`、`--polls 5`。对真实后端也能跑（出题与分析各调一次模型）。

### 课堂控制台（浮窗）的无头截图入口

浮窗（Document PiP）要真实用户点击才能打开，无头浏览器里尺寸也不对，所以控制台另有一个调试入口：`/teacher/live?console=inline[&size=mini|mid|large][&tab=ask|issue|overview][&w=320&h=520]` 把控制台按指定尺寸画在课堂页左下角一个固定框里（`w/h` 模拟老师把小窗拖成任意大小；框里的"迷你 / 中 / 大"切的是框的大小）。配合 `shot_cdp.py --profile <目录>`，第一步用 `eval:fetch('/api/auth/login',…)` 登录 `mock_teacher`，再 `goto:` 这个地址；框的选择器 `[aria-label="课堂控制台（调试框）"]`，标签栏 `nav[aria-label="课堂控制台"]`。验收截图在 `docs/归档/截图-v2/live-console-*.png`、`live-quiz-*.png`、`live-overview.png`、`live-join.png`、`live-student-quiz-*.png`。课前小测要有 draft：mock 加 `--seed-live-drafts`（演示班开一堂课并录 5 道 draft；`live_smoke` 会把它下课重开，跑完冒烟要重启 mock）。

### 老师课件快速入库 + 随堂题草稿（方案 §G，在 `backend/` 下执行）

老师录课前才给课件时的分钟级管线：入库（检索出处"本次课课件 · 第 12 页"）→ 每 N 页出一道随堂题草稿 → 老师改 yaml → 录进课堂的"固定题"。

```powershell
# 1. 入库：python-pptx 逐页抽文字（标题 + 正文 + 备注），每页一块（kind=slides，id = slides:<title>:<页>），增量写 data/index/<pack>/
& $PY -m scripts.ingest_slides --pptx <课件.pptx> --title "本次课课件" --chapter 5 --dry-run   # 每页字数 + 挂到的知识点，不调 embedding
& $PY -m scripts.ingest_slides --pptx <课件.pptx> --title "本次课课件" --chapter 5             # 真写；同 id 同文本复用旧向量，[--force] 全部重算
# 2. 草稿：每 N 页的文字做上下文，走 live.service 的出题提示词 / 模型 / 校验，写成 yaml（每题几秒、几分钱）
& $PY -m scripts.live_drafts --pptx <课件.pptx> --pages 2-29 --every 5 --dry-run               # 只看分组
& $PY -m scripts.live_drafts --pptx <课件.pptx> --pages 2-29 --every 5 --chapter 5 --limit 2   # 先试 2 道；去掉 --limit 出全部 → data/live_drafts.yaml
& $PY -m scripts.live_drafts --pptx <课件.pptx> --every 5 --fake --out data\live_drafts-fake.yaml   # 假模型占位题，走通流程用
# 3. 录入：课堂要先开（课堂页开课或 POST /api/live），题目进去是 draft，老师在"固定题"里挑着发
& $PY -m scripts.live_import --file data\live_drafts.yaml --dry-run                               # 按接口规则校验（choice 答案必须在选项里等）
& $PY -m scripts.live_import --live <课堂 id> --file data\live_drafts.yaml --login mock_teacher:mock123456 --base http://127.0.0.1:8010
& $PY -m scripts.live_import --live <课堂 id> --file data\live_drafts.yaml --db <数据库 URL>       # 不经 HTTP，直接写库
```

- `ingest_slides` 知识点：给了 `--chapter` 就默认挂章级（如 `ch5`），再按 `sources.yaml` 同章课件的 `slides[].topics` 页区间逐页比文本相似度（2-gram Jaccard）挂节；对不上的看页首行首的小节号（"5.5.1 …"，不认"算法 5.2"）、再看前后页，都不行就章级。不给 `--chapter` 不挂知识点。
- 同一个 `--title` 再跑会整体替换上次的块（课件删了的页也从索引里去掉），其它块不动；**之后跑 `scripts.ingest` 重建索引会把这些块丢掉**，要再跑一次 `ingest_slides`。后端进程缓存了索引，写完要重启后端（老师机器 `Restart-Service WickMindBackend -Force`）。
- `live_drafts` 的 yaml 每项 = `POST /api/live/{id}/questions` 的请求体（kind / stem / options / answer / explanation / book_page / source: ai）+ `slides: [起, 止]`；`--prompt` 改出题要求，后面的题会带上已出过的题干防重复；`--chapter` 给了会把每组主知识点的标题与要点放进上下文。
- `live_import` 单题不合格（422）打印原因接着录下一题；401 / 403 / 404 / 409（没登录、不是老师、课堂不存在或不是你的、课堂已结束）直接停；有失败退出码 1。
