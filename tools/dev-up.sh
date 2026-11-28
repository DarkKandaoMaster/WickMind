#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
mock=0
fast=0
for arg in "$@"; do
  case "$arg" in
    --mock|-Mock) mock=1 ;;
    --fast|-Fast) fast=1 ;;
    *) echo "用法：bash tools/dev-up.sh [--mock] [--fast]" >&2; exit 2 ;;
  esac
done
state="${TMPDIR:-/tmp}/wickmind-dev"
mkdir -p "$state"
for port in 8000 3000; do
  if lsof -nP -iTCP:"$port" -sTCP:LISTEN >/dev/null; then
    echo "端口 $port 已占用" >&2; exit 1
  fi
done
export PYTHONIOENCODING=utf-8
if (( mock )); then
  export PYTHON_DOTENV_DISABLED=1
  backend=(tools/mock_server.py --port 8000)
  if (( fast )); then backend+=(--fast); fi
else
  backend=(-m uvicorn app.main:app --app-dir backend --port 8000)
fi
# 各服务及其子进程独占一个进程组，退出 SSH 后仍可运行。
python - "$state" "${backend[@]}" <<'PY'
from pathlib import Path
import subprocess
import sys
state = Path(sys.argv[1])
with (state / "backend.out.log").open("w") as out, (state / "backend.err.log").open("w") as err:
    backend = subprocess.Popen([sys.executable, *sys.argv[2:]], stdin=subprocess.DEVNULL,
                               stdout=out, stderr=err, start_new_session=True)
try:
    with (state / "frontend.log").open("w") as log:
        frontend = subprocess.Popen(["npm", "run", "dev"], cwd="frontend", stdin=subprocess.DEVNULL,
                                    stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
except OSError:
    backend.terminate()
    raise
(state / "pids.txt").write_text(f"{backend.pid} {frontend.pid}\n")
PY
read -r b f < "$state/pids.txt"
for ((i=0; i<60; i++)); do
  if ! kill -0 "$b" "$f" 2>/dev/null; then break; fi
  if curl -fsS --max-time 2 http://127.0.0.1:8000/api/health 2>/dev/null |
     python -c 'import json,sys; sys.exit(json.load(sys.stdin).get("ok") is not True)' 2>/dev/null &&
     [[ $(curl -Ls --max-time 5 -o /dev/null -w '%{http_code}' http://localhost:3000/) == 200 ]]; then
    echo "UP backend=$b frontend=$f"; exit 0
  fi
  sleep 1
done
echo "TIMEOUT，日志目录 $state" >&2
bash tools/dev-down.sh
exit 1
