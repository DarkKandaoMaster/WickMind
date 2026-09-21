# 开发小工具（无人值守验证用）

- `dev-up.ps1`：与 `start.bat` 相同的两条命令（uvicorn :8000 + pnpm dev :3000），但隐藏窗口、等健康检查通过；`-Mock [-Fast]` 用 mock_server.py 代替真后端；日志与 PID 在 `%TEMP%\wickmind-dev\`。
- `dev-down.ps1`：按端口 8000/3000 杀进程树。
- `shot.ps1 -Url ... -Out x.png [-Budget 20000 -W 1600 -H 1000]`：Edge 无头截图（`--virtual-time-budget`，注意 CDN 脚本在虚拟时间里可能不执行）。
- `mock_server.py [--port 8000] [--fast]`：离线 mock 后端——复用真实 app，只把模型 / 检索 / 生图配音换成假的，数据在 `data/wickmind-mock.db`。没有 API 额度或没网时用它起 8000，再 `pnpm dev`。
- `chat.py <session_id|new:p2> <文本|->`：直连 8000 发消息、打印事件统计/引用/产物与全文（`-` = 让智能体开场）。

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File tools\dev-up.ps1
& $PY tools\chat.py new:p2 -
powershell -NoProfile -ExecutionPolicy Bypass -File tools\shot.ps1 -Url http://localhost:3000/ -Out shot.png
powershell -NoProfile -ExecutionPolicy Bypass -File tools\dev-down.ps1
```
