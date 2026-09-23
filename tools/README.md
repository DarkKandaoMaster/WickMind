# 开发小工具（无人值守验证用）

- `dev-up.ps1`：与 `start.bat` 相同的两条命令（uvicorn :8000 + pnpm dev :3000），但隐藏窗口、等健康检查通过；`-Mock [-Fast]` 用 mock_server.py 代替真后端；日志与 PID 在 `%TEMP%\wickmind-dev\`。
- `dev-down.ps1`：按端口 8000/3000 杀进程树。
- `shot.ps1 -Url ... -Out x.png [-Budget 20000 -W 1600 -H 1000]`：Edge 无头截图（`--virtual-time-budget`，注意 CDN 脚本在虚拟时间里可能不执行；`-Out` 路径别带中文，Edge 收不到）。
- `shot_cdp.py --url ... --out x.png [--steps "..."]`：**能交互**的无头截图（Edge `--remote-debugging-port` + CDP）。支持 `wait/hover/click/xy/clickxy/frameclick/eval/scroll`，以及 `goto`（同一浏览器换页，cookie 保留）/ `type` / `key:Enter` / `shot:<中途截图>` / `until:<js 条件>` / `pdf:<path>`（`Page.printToPDF`，按页面 `@page` 尺寸出 PDF）/ `media:print`（模拟打印媒体）/ `frameeval:<js>`（在产物 iframe 里求值，独立进程的 sandbox iframe 也行，可按 `#widget-config` 的答案自动答题）；`--steps-file` 一行一步（JS 里可带分号），`--profile <dir>` 用固定浏览器目录跨次保留登录态；`click:text=学习记录` 按可见文本找元素，`clickxy:` 按绝对坐标点，可以点进 sandbox iframe 里的产物。它按真实时间跑，所以 CDN 脚本（Pyodide）会真的加载完；`docs/截图/` 全部用它截。
- `mock_server.py [--port 8000] [--fast]`：离线 mock 后端——复用真实 app，只把模型 / 检索 / 生图配音换成假的，数据在 `data/wickmind-mock.db`。没有 API 额度或没网时用它起 8000，再 `pnpm dev`。
- `chat.py <session_id|new:p2> <文本|->`：直连 8000 发消息、打印事件统计/引用/产物与全文（`-` = 让智能体开场）。
- `record_demo.py`：**自动录演示视频**。按 `docs/演示视频脚本.md` 的流程驱动无头 Edge（CDP `Page.startScreencast` 录屏 + 页面内可见光标 + 逐字打字），产出 `docs/视频/demo-<backend>.mp4`（1920×1080、30 fps、H.264 yuv420p、faststart）和同名 `.srt`（每一幕的旁白要点，时间是实际录制时刻，不烧进画面，给配音 / 剪辑软件用）。流程是脚本顶部的 `STEPS` 列表（每步 `op` + 目标 + 可选 `wait` / `optional`），改流程只改数据；`--list` 打印步骤表。
  - **mock（默认）**：`& $PY tools\record_demo.py`。8000/3000 没起就自己 `dev-up -Mock -Fast`，录完 `dev-down`；开录前备份 `data/wickmind-mock.db`（`.bak-时间戳`）并清空会话与学习记录（`--keep-db` 跳过）。p1 用假麦克风"按住说话"（mock ASR 固定返回"我想听一个关于排序的故事"）。全程约 4:45。
  - **真实后端**：先 `start.bat`（或 `dev-up.ps1` 不带 `-Mock`）并确认 8000/3000 都起来了，再 `& $PY tools\record_demo.py --backend real`。真实生成慢（动画 40 s 起、绘本 25 s 起），每步等待上限自动放大（`real_timeout`，其余步骤 × `--real-factor 5`），所以成片会超过 5 分钟、要剪掉等待段；real 下**默认不动真实库**（不删会话、不重置学习记录），加 `--reset-real` 才重置各学段学习记录，重置前先导出到 `%TEMP%\wickmind-rec-backup-*\mastery-backup.json`；复用已起的服务时会核对 `/api/health` 的 `mock` 标记与 `--backend` 是否一致，不一致直接退出；p1 默认打字（假麦克风只有嘀声，识别不出字），想自己说话就另外手录，或 `--voice on` 试试。
  - 真实语音：`--mic-wav data/media/demo-voice/ask.wav`（PowerShell `System.Speech` 中文 Huihui 合成的 wav，须在 `data/media/` 下）把页面的 `getUserMedia` 换成播放这段 wav 的音频流，按住麦克风直到播完，走真实 funasr；`--no-start --keep-db` 用已起好的服务并自己预置学习记录；`--timeline x.json` 输出每步起止时刻（剪等待段用）；环境变量 `WICKMIND_FFMPEG` 指定 ffmpeg。
  - 其它：`--speed 1.2` 整体加快停顿/鼠标/打字；`--headed` 有头窗口看着录；`--keep-servers` 录完不关服务；`--keep-frames` 保留原始帧目录（`%TEMP%\wickmind-rec-*`）；`--only-scene s7` 只跑某一幕调试。
  - 坑：前端是 dev 模式，Next.js 开发指示器靠注入 CSS（`nextjs-portal{display:none}`）隐藏；产物 iframe 是独立进程（OOPIF），靠 `Target.setAutoAttach(flatten)` 进去定位元素；`dev-up.ps1` 的输出不能用管道收（子进程继承句柄，管道等不到 EOF）；帧合成不用 concat demuxer（<0.04 s 的帧会被抬长，总时长越拼越长），改为按时间戳硬链接成 30 fps 序列。

- `seed_demo.py [--db <连接串>] [--user <用户名>] [--refresh]`：**演示课预生成**。把 `packs/<pack>/prebuilt/animations/*.html`（手写动画，见该目录 README）按 `widget-config` 的 `profile_id + topic_id` 种进对应的上课会话（没有就建），每节插一条 assistant 消息 + 一个 animation 产物（`meta.prebuilt = true`），前端工作区和本节“看动画”步骤都认。幂等（再跑跳过，`--refresh` 覆盖成文件新内容）；不带 `--db` 用 `config/.env` 的 `DATABASE_URL`；`--user` 不填 = 未登录用户，填了账号必须已注册。例：`& $PY tools\seed_demo.py --user demo`、`& $PY tools\seed_demo.py --db sqlite:///D:/tmp/demo.db`。

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File tools\dev-up.ps1
& $PY tools\chat.py new:p2 -
powershell -NoProfile -ExecutionPolicy Bypass -File tools\shot.ps1 -Url http://localhost:3000/ -Out shot.png
powershell -NoProfile -ExecutionPolicy Bypass -File tools\dev-down.ps1
```
