#!/bin/bash
# 现场断网兜底：在本机起一套"离线演示版"（mock 后端 = 真实 app + 题库 / 预制场景 / 配音 + 假模型；前端 next dev）。
#
#   bash tools/demo-offline.sh start [--reset] [--open] [--no-warm]   起服务（默认后端 8030 / 前端 3030），预热页面，打印账号与地址
#   bash tools/demo-offline.sh stop                                   停服务
#   bash tools/demo-offline.sh status                                 看是否在跑
#
#   --reset   演示库挪到 _待删除/ 后重建（四个演示账号回到种子进度；不删文件）
#   --open    起好后用默认浏览器打开登录页
#   --no-warm 不预热（预热 = 用演示账号把主要页面各请求一次，让 next dev 先编译好，现场点开不卡）
#   端口可用环境变量改：WM_DEMO_BACKEND_PORT / WM_DEMO_FRONTEND_PORT
#
# 断网行为：后端进程里 OPENAI_BASE_URL 与 HTTP(S)_PROXY 都指向 127.0.0.1:9（不可达），任何漏网的外网调用立刻失败而不是卡住；
# 有网也一样跑离线版（不花钱、不连 OpenAI）。说明见 docs/决赛/现场离线演示.md。
set -u
cd "$(dirname "$0")/.."
ROOT=$(pwd)
BP=${WM_DEMO_BACKEND_PORT:-8030}
FP=${WM_DEMO_FRONTEND_PORT:-3030}
DB="$ROOT/data/wickmind-demo-offline.db"
STATE="${TMPDIR:-/tmp}/wickmind-demo-offline"
STAGES=(primary-low primary-high junior senior)
STAGE_NAMES=(小学低年级 小学高年级 初中 高中)
mkdir -p "$STATE"

PY=$(command -v python || true)
[[ -n "$PY" ]] || { echo "找不到 python（应为 conda myenv）" >&2; exit 1; }
NEXT="$ROOT/frontend/node_modules/.bin/next"

listening() { lsof -nP -iTCP:"$1" -sTCP:LISTEN -t 2>/dev/null | head -1; }

mock_health_ok() {
  local response
  response=$(curl -fsS --noproxy '*' --max-time 2 "http://127.0.0.1:$BP/api/health" 2>/dev/null) || return 1
  [[ "$response" == *'"ok":true'* && "$response" == *'"mock":true'* ]]
}

do_stop() {
  if [[ -s "$STATE/pids.txt" ]]; then
    read -r b f < "$STATE/pids.txt"
    for pid in $b $f; do
      [[ "$pid" =~ ^[1-9][0-9]*$ ]] || continue
      kill -TERM -- "-$pid" 2>/dev/null || kill -TERM "$pid" 2>/dev/null || true
    done
    sleep 1
    for pid in $b $f; do
      [[ "$pid" =~ ^[1-9][0-9]*$ ]] || continue
      kill -KILL -- "-$pid" 2>/dev/null || true
    done
    : > "$STATE/pids.txt"
  fi
  local left=""
  for p in "$BP" "$FP"; do [[ -n "$(listening "$p")" ]] && left="$left $p"; done
  if [[ -n "$left" ]]; then
    echo "DOWN（端口仍被占用：${left}——可能是别的进程，没动它）"; return 1
  fi
  echo "DOWN 离线演示版已停（端口 $BP / $FP 空闲）"
}

do_status() {
  local b f mock=0
  b=$(listening "$BP"); f=$(listening "$FP")
  if mock_health_ok; then
    mock=1; echo "离线后端 :$BP 在跑（pid ${b}）"
  elif [[ -n "$b" ]]; then
    echo "后端端口 :$BP 已被占用（pid ${b}）"
  else
    echo "后端 :$BP 没在跑"
  fi
  if [[ -n "$f" ]]; then echo "前端 :$FP 在跑（pid ${f}）→ http://localhost:$FP/login"; else echo "前端 :$FP 没在跑"; fi
  echo "日志：$STATE/"
  [[ "$mock" == 1 && -n "$f" ]]
}

print_info() {
  echo "================ WickMind 离线演示版 ================"
  echo "  打开：http://localhost:$FP/login   （登录页「演示账号一键进入」点学段即可）"
  for i in "${!STAGES[@]}"; do
    printf '  %-6s demo-%s / demo123456\n' "${STAGE_NAMES[$i]}" "${STAGES[$i]}"
  done
  echo "  演示库：${DB#$ROOT/}    日志：$STATE/"
  echo "  停止：bash tools/demo-offline.sh stop"
  echo "====================================================="
}

warm() {
  # 用小学高年级 / 高中演示账号把主要页面请求一遍（next dev 首次编译每个路由要几秒）
  local jar="$STATE/warm-cookies.txt" base="http://localhost:$FP" st code
  for st in primary-high senior; do
    : > "$jar"
    curl -s --noproxy '*' -c "$jar" -o /dev/null -X POST -H 'Content-Type: application/json' \
      -d "{\"stage_id\":\"$st\"}" "$base/api/auth/demo" --max-time 30
    for path in / /course /graph /progress /report /course/free; do
      code=$(curl -s --noproxy '*' -b "$jar" -o /dev/null -w '%{http_code}' --max-time 120 "$base$path")
      echo "  预热 [$st] $path → $code"
    done
  done
  # 场景课页（动态路由）：取高年级账号教材里第一节映射了知识点的课
  : > "$jar"
  curl -s --noproxy '*' -c "$jar" -o /dev/null -X POST -H 'Content-Type: application/json' \
    -d '{"stage_id":"primary-high"}' "$base/api/auth/demo" --max-time 30
  local href
  href=$(curl -s --noproxy '*' -b "$jar" "$base/api/catalog" --max-time 30 | "$PY" -c '
import json, sys, urllib.request
cat = json.load(sys.stdin)
tb = cat["default"]["textbook"]
st = next(s for s in cat["stages"] if any(t["id"] == tb for t in s["textbooks"]))
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
url = "http://127.0.0.1:" + sys.argv[1] + "/api/pack/" + st["pack"] + "/textbooks/" + tb
t = json.load(opener.open(url, timeout=20))
for u in t["units"]:
    for l in u["lessons"]:
        if l.get("topics"):
            print("/course/" + l["topics"][0]["id"] + "?tb=" + tb + "&lesson=" + l["id"]); sys.exit()
' "$BP" 2>/dev/null)
  if [[ -n "$href" ]]; then
    code=$(curl -s --noproxy '*' -b "$jar" -o /dev/null -w '%{http_code}' --max-time 120 "$base$href")
    echo "  预热 场景课 $href → $code"
  fi
}

do_start() {
  local reset=0 open=0 dowarm=1
  local b f p pid
  for a in "$@"; do
    case "$a" in
      --reset) reset=1 ;;
      --open) open=1 ;;
      --no-warm) dowarm=0 ;;
      *) echo "未知参数：$a" >&2; exit 2 ;;
    esac
  done
  if [[ -s "$STATE/pids.txt" ]] && read -r b f < "$STATE/pids.txt" &&
    [[ -n "$b" && "$b" == "$(listening "$BP")" && -n "$(listening "$FP")" ]] && mock_health_ok; then
    echo "已经在跑了。"; print_info; exit 0
  fi
  for p in "$BP" "$FP"; do
    pid=$(listening "$p")
    if [[ -n "$pid" ]]; then
      echo "端口 $p 已被占用（pid $pid）。换端口示例：WM_DEMO_BACKEND_PORT=8071 WM_DEMO_FRONTEND_PORT=3071 bash tools/demo-offline.sh start" >&2
      exit 1
    fi
  done
  [[ -x "$NEXT" ]] || { echo "缺少 frontend/node_modules（在 frontend/ 下 pnpm install，要联网，赛前装好）" >&2; exit 1; }
  if (( reset )) && [[ -e "$DB" ]]; then
    local dest="$ROOT/_待删除/demo-offline-db/$(date +%Y%m%d-%H%M%S)"
    mkdir -p "$dest" && mv "$DB" "$dest/" && echo "旧演示库已挪到 ${dest#$ROOT/}/"
  fi
  local nvoice
  nvoice=$(find packs/k12-ai/voice -name '*.mp3' 2>/dev/null | wc -l | tr -d ' ')
  (( nvoice > 0 )) || echo "警告：packs/k12-ai/voice/ 下没有配音 mp3（不进 git），场景课将没有小灯配音" >&2

  # 断网模拟 / 防卡：OpenAI 与一切走代理的请求都指向不可达端口，立即失败
  local dead="http://127.0.0.1:9"
  (
    export PYTHONIOENCODING=utf-8 PYTHON_DOTENV_DISABLED=1
    export OPENAI_API_KEY=offline-demo OPENAI_BASE_URL="$dead/v1"
    export HTTP_PROXY="$dead" HTTPS_PROXY="$dead" ALL_PROXY="$dead" http_proxy="$dead" https_proxy="$dead" all_proxy="$dead"
    export NO_PROXY="127.0.0.1,localhost" no_proxy="127.0.0.1,localhost"
    export HF_HUB_OFFLINE=1 MODELSCOPE_OFFLINE=1
    "$PY" - "$STATE" "$PY" "$BP" "$FP" "$DB" "$NEXT" <<'PY'
import subprocess, sys
from pathlib import Path
state, py, bp, fp, db, nxt = Path(sys.argv[1]), *sys.argv[2:]
import os
fe_env = dict(os.environ, BACKEND_URL=f"http://127.0.0.1:{bp}", NEXT_TELEMETRY_DISABLED="1", PORT=fp)
with (state / "backend.log").open("w") as out:
    b = subprocess.Popen([py, "tools/mock_server.py", "--port", bp, "--fast", "--db", db],
                         stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
with (state / "frontend.log").open("w") as out:
    f = subprocess.Popen([nxt, "dev", "--turbopack", "--port", fp], cwd="frontend", env=fe_env,
                         stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
(state / "pids.txt").write_text(f"{b.pid} {f.pid}\n")
PY
  )
  read -r b f < "$STATE/pids.txt"
  echo "启动中（后端 pid ${b}，前端 pid ${f}）……"
  local i ok=0
  for ((i = 0; i < 90; i++)); do
    if ! kill -0 "$b" 2>/dev/null || ! kill -0 "$f" 2>/dev/null; then break; fi
    if [[ "$b" == "$(listening "$BP")" ]] && mock_health_ok &&
      [[ $(curl -s --noproxy '*' -o /dev/null -w '%{http_code}' --max-time 60 "http://localhost:$FP/login") == 200 ]]; then
      ok=1; break
    fi
    sleep 1
  done
  if (( ! ok )); then
    echo "启动失败，看日志：$STATE/backend.log、$STATE/frontend.log" >&2
    tail -n 20 "$STATE/backend.log" >&2
    do_stop; exit 1
  fi
  (( dowarm )) && { echo "预热页面（首次约 1～2 分钟）……"; warm; }
  print_info
  (( open )) && open "http://localhost:$FP/login"
  exit 0
}

case "${1:-}" in
  start) shift; do_start "$@" ;;
  stop) do_stop ;;
  status) do_status ;;
  *) sed -n 2,13p "$0"; exit 2 ;;
esac
