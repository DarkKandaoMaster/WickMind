# 开发小工具（无人值守验证用）

- `dev-up.ps1`：与 `start.bat` 相同的两条命令（uvicorn :8000 + pnpm dev :3000），但隐藏窗口、等健康检查通过；`-Mock [-Fast]` 用 mock_server.py 代替真后端；日志与 PID 在 `%TEMP%\wickmind-dev\`。
- `dev-down.ps1`：按端口 8000/3000 杀进程树。
- `shot.ps1 -Url ... -Out x.png [-Budget 20000 -W 1600 -H 1000]`：Edge 无头截图（`--virtual-time-budget`，注意 CDN 脚本在虚拟时间里可能不执行；`-Out` 路径别带中文，Edge 收不到）。
- `shot_cdp.py --url ... --out x.png [--steps "..."]`：**能交互**的无头截图（Edge `--remote-debugging-port` + CDP）。支持 `wait/hover/click/xy/clickxy/frameclick/eval/scroll`，以及 `goto`（同一浏览器换页，cookie 保留）/ `type` / `key:Enter` / `shot:<中途截图>` / `until:<js 条件>` / `pdf:<path>`（`Page.printToPDF`，按页面 `@page` 尺寸出 PDF）/ `media:print`（模拟打印媒体）/ `frameeval:<js>`（在产物 iframe 里求值，独立进程的 sandbox iframe 也行，可按 `#widget-config` 的答案自动答题）；`--steps-file` 一行一步（JS 里可带分号），`--profile <dir>` 用固定浏览器目录跨次保留登录态；`click:text=学习记录` 按可见文本找元素，`clickxy:` 按绝对坐标点，可以点进 sandbox iframe 里的产物。它按真实时间跑。Mac 上没装 Edge 时自动用 Chrome（依赖 `websocket-client`）。`--browser-arg` 可重复，给浏览器加启动参数——实时通话截图用 `--browser-arg=--use-fake-ui-for-media-stream --browser-arg=--use-fake-device-for-media-stream`，要让假麦克风念一段录音再加 `--browser-arg=--use-file-for-fake-audio-capture=<wav> --browser-arg=--no-sandbox`（无头沙箱读不到文件）。
- `demo-offline.sh start [--reset] [--open] [--no-warm] | stop | status`（Mac / Linux）：**决赛现场断网兜底**——mock 后端 :8030 + `next dev` :3030（`WM_DEMO_BACKEND_PORT / WM_DEMO_FRONTEND_PORT` 可改），独立库 `data/wickmind-demo-offline.db`（`--reset` 把旧库挪到 `_待删除/`），后端进程的 `OPENAI_BASE_URL` 与 HTTP(S) 代理指向不可达的 127.0.0.1:9（漏网外网请求立即失败）；起好后用演示账号预热主要页面并打印四个演示账号。说明见 `docs/决赛/现场离线演示.md`。
- `mock_server.py [--port 8000] [--fast] [--db data/xxx.db]`：离线 mock 后端——复用真实 app（路由 / 数据库 / 题库 / labs / C 运行器），只把模型调用换成假的，检索用 `data/index/<pack>/` 的真实分块做词面匹配（不调 embedding），数据默认在 `data/wickmind-mock-ds.db`。`/api/code/run|submit` 照样走真编译器（`config/settings.local.toml` 的 `gcc_dir`）。
  - 自由提问的关键词：**"演示 / 动画"** → 这一轮给了 `create_stage_demo` 就走它（参数 `{request: 原话, context: 节标题}`，规则命中出确定性剧本，没命中走 mock 的预置剧本）；否则 `create_algo_demo`（按话里的知识点挑该节 syllabus 的 demos，话里点名"层次 / 非递归 / 哈夫曼……"就挑对应追踪器；该节没配 demos 就中序遍历教材树 `ABD##E##C#F##`，话里有"先序 / 后序"换次序）；**"出…题 / 练习 / 考"** → `create_quiz`（题库优先，题库不够时假模型补 2 道合法题）；**"编程 / 代码"** → `create_codelab`（labs 题库优先，没有题的节由假模型出一道"统计结点个数"）；**"故事 / 绘本"** → `create_storybook`（K12：知识点有预生成绘本 `packs/<pack>/stories/<topic>.<profile>.*` 就直接用；猜到的知识点没有绘本时换成本学段有绘本的第一个知识点；都没有才出离线占位绘本）；**"讲义 / 习题 / PPT / 课件"** → `create_material`；其它 → 一段中序遍历讲解（带 C 代码块）。知识点按节标题的二字词重合度猜，猜不出用 5.5（K12 包先去掉"什么 / 怎么"等虚词，标题对不上时取真实索引分块词面匹配最高的块所属知识点；K12 讲解正文取本学段讲义开头几段，最多 360 字）。
  - 上课会话按系统提示里的"当前步骤：X（kind）"走：讲解 → 数据结构口径的讲解；演示 / 练习 / 编程 → 一句话 + 调对应生成器（配了 demos 的演示步骤由编排器直出，假模型只说两三句）；小结 → 小结文字（含编程成绩）。带着工作区问"这题 / 第 n 题 / 答案 / 报错 / 我的代码 / 确认"时先引导、再给答案（编程题的参考代码只有编排器放进系统提示时才给得出）。
  - `/api/health` 返回 `{"ok": true, "mock": true}`。
  - 强制登录照真实后端（开放注册，不要邀请码）。启动时（`seed_demo_accounts`，幂等）按五个学段各建（或复用）一个演示账号 `demo-<stage_id> / demo123456`（`auth.service.ensure_demo_user`，课程包加载得了的学段顺带种一份演示学习记录），把账号密码打印到 stdout；前端"演示账号一键进入"走 `POST /api/auth/demo {stage_id}`。
- `lesson_smoke.py (--login 用户名:密码 | --register 用户名:密码:姓名[:stage_id]) [--base http://127.0.0.1:8000] [--topic traversal-recursive] [--lang c|cpp|py] [--keep]`（后端强制登录，两个登录参数必须给一个，之后的请求都带 Cookie；第一次 `--register`（不要邀请码），以后 `--login`；也可以直接 `--login demo-university:demo123456`；`--lang` 提交对应语言版本的参考答案，题库没有该版本就提示并退回主语言）：直连后端走完一节课（讲 → 演 → 练 → 编 → 结）：演示直出 1 s 内到达且 `meta.auto`、`demo_done`、按 widget-config 作答并记 `quiz_result`、取 `packs/<pack>/labs/<topic>/<lab_id>.yaml` 的参考答案 `POST /api/code/submit` 全部通过、`intent=summary` 小结、`lesson_summary` 事件、自由提问的 `lesson_hint`、学习地图本节状态。按本节 steps 自动跳过没有的步骤；mock 与真实后端都能跑（真实后端会花模型费用）。
- `chat.py (--login 用户名:密码 | --register 用户名:密码:姓名[:stage_id]) <session_id|new|new:<topic_id>> <文本|->`：先登录，再直连后端发消息、打印事件统计 / 引用 / 产物与全文（`-` = 让智能体开场；环境变量 `WICKMIND_BASE` 改后端地址，`WICKMIND_LOGIN=用户名:密码` 可代替 `--login`；会话属于登录的账号）。
- `coderun_probe.py --gcc-dir <w64devkitin> [--repeat 5] [--json 结果.json]`：C 运行器机器验收（编译 / 运行 / 超时 / 内存 / 输出上限 / 黑名单）。
- `algoviz_check.mjs`：`node tools/algoviz_check.mjs`，算法演示 JS 追踪器与 Python `ds/*.py` 对拍。
- `stage_check.mjs`：`node tools/stage_check.mjs`，舞台动画 `stage/_core.js` 解释器与 `stage_scripts.simulate` / `ds/tree.py` 对拍（Python 默认 myenv，环境变量 `PY` 可覆盖）。

初赛 K12 版的录屏 / 剪辑 / 预置动画工具（`record_demo.py`、`cut_demo.py`、`seed_demo.py`）已移到 `_待删除/tools-k12-20261025/`；要看用 `git checkout k12-competition-final`。

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File tools\dev-up.ps1 -Mock -Fast
& $PY tools\lesson_smoke.py --register smoke_stu:secret123:冒烟同学:university   # 以后用 --login smoke_stu:secret123
& $PY tools\chat.py --login smoke_stu:secret123 new "演示一下层次遍历"
powershell -NoProfile -ExecutionPolicy Bypass -File tools\shot.ps1 -Url http://localhost:3000/ -Out shot.png
powershell -NoProfile -ExecutionPolicy Bypass -File tools\dev-down.ps1
```

## 课堂版

课堂版已移除（2026-11-06），文件在 `_待删除/比赛版-课堂与老师端/`。

## 公司服务器演示账号重置

在 **ss** 上，进入含该脚本的仓库根目录运行：

```bash
bash tools/reset-demo-ss.sh           # 默认只读预览，也可显式传 --dry-run
bash tools/reset-demo-ss.sh --apply   # 备份、留档、重建并核对
```

应用前请结束正在进行的演示。脚本沿用 `wickmind-mysql` 容器内的连接环境，备份整个 `wickmind` 库到 `~/WickMind-shared/backups/wickmind-<时间>.sql.gz`。备份失败即退出。账号改名仅涉及 `demo-primary-low`、`demo-primary-high`、`demo-junior`、`demo-senior`；旧账号和学习数据按原 ID 留档。用户名上限为 32 字符，归档后缀使用 10 位 Unix 时间戳。

重建走 ss 本机线上前端的 `POST /api/auth/demo`，按学段调用一次，随后打印各教材的星星、过关数和已掌握课数。演示登录接口会按现有逻辑清理过期登录令牌。初始状态快照未变时重复执行会沿用上次核对结果。如果部分账号重建失败，旧数据依然留档，线上服务恢复后可重新运行 `--apply`。重置后从登录页重新点学段卡，旧会话仍关联留档账号。
