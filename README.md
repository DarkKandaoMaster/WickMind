# WickMind 本地开发

在仓库根目录启动。前端使用 3000 端口，后端使用 8000 端口。

| 操作 | Windows PowerShell | macOS（myenv） |
| --- | --- | --- |
| 正常启动 | `.\tools\dev-up.ps1` | `bash tools/dev-up.sh` |
| 离线 mock | `.\tools\dev-up.ps1 -Mock -Fast` | `bash tools/dev-up.sh --mock --fast` |
| 停止 | `.\tools\dev-down.ps1` | `bash tools/dev-down.sh` |

`-Fast` / `--fast` 缩短 mock 的生成等待。mock 使用 SQLite 文件 `data/wickmind-mock-ds.db`。Mac 启动脚本用 `npm run dev` 执行前端已有的 dev 命令，日志在 `$TMPDIR/wickmind-dev/`。手动运行后端可用 `python -m uvicorn app.main:app --app-dir backend --reload --port 8000`。

普通模式使用 `DATABASE_URL` 指定的数据库，未指定时使用 `data/wickmind.db`。Mac 上希望用默认 SQLite 并跳过密钥文件时，可运行 `PYTHON_DOTENV_DISABLED=1 DATABASE_URL='' bash tools/dev-up.sh`。真实模型调用需要相应凭据。更多开发与测试命令见 AGENTS.md。
