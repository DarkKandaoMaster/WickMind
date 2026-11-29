#!/usr/bin/env bash
# 从 Mac 把 WickMind 部署到公司服务器 ss（说明见 docs/部署-公司服务器.md）。
#
#   bash tools/deploy-ss.sh              打包 HEAD（git archive，只含已提交内容）→ 传 → 新建发布目录 → 依赖 → next build → 备份库 → 切换 → 重启 → 验证
#   bash tools/deploy-ss.sh --ref <提交>  打包指定提交 / 标签 / 分支
#   bash tools/deploy-ss.sh --worktree   打包当前工作区（含未提交改动，目录名带 -dirty；排除项同老师服务器）
#   bash tools/deploy-ss.sh --index      另外把本机 data/index/（两个课程包的向量索引）传上去覆盖
#   bash tools/deploy-ss.sh --no-audio   这次不同步预合成配音 / 学习资料 / 教学视频（默认每次部署都增量同步，见下）
#   bash tools/deploy-ss.sh --audio-only 只同步配音、学习资料、教学视频到服务器并铺进当前发布目录，不传代码、不重启（内容分批生成时可以先传着）
#   bash tools/deploy-ss.sh --dry-run    只在本机打包并列出体积，不上传
#   bash tools/deploy-ss.sh --rollback   把 ~/WickMind 指回上一个发布目录并重启（不传代码）
#   bash tools/deploy-ss.sh --status     看服务状态与健康检查
#
# 服务器布局：~/WickMind -> ~/WickMind-releases/<时间>-<提交>/（每次发布一个新目录，旧目录留着回退用）；
# 配置、索引、日志、媒体在 ~/WickMind-shared/（发布目录里的 config/.env、config/settings.local.toml、data 是指过去的符号链接）。
# 预合成配音（packs/*/voice/ 与 packs/*/stories/**/*.mp3）、预生成学习资料（packs/*/materials/**/*.docx|pptx）、
# 教学视频（packs/*/videos/*.mp4）都不进 git：单独 rsync 增量传到 ~/WickMind-shared/pack-audio/<pack>/…（目录名沿用），
# 再用硬链接铺进发布目录的 packs/（不占第二份空间）。Mac → ss 链路慢，内容生成期间可以先用 --audio-only 传着。
# 约定：脚本不删任何文件；旧发布目录要清理时手动挪到 ~/_待删除/。
set -euo pipefail

HOST="${WICKMIND_SS_HOST:-ss}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
MODE="deploy"
WITH_INDEX=0
REF="HEAD"
WORKTREE=0
WITH_AUDIO=1
while [ $# -gt 0 ]; do
  a="$1"; shift
  case "$a" in
    --index) WITH_INDEX=1 ;;
    --ref) REF="${1:?--ref 后面要跟提交}"; shift ;;
    --worktree) WORKTREE=1 ;;
    --no-audio) WITH_AUDIO=0 ;;
    --audio-only) MODE="audio" ;;
    --dry-run) MODE="dry" ;;
    --rollback) MODE="rollback" ;;
    --status) MODE="status" ;;
    -h|--help) sed -n 2,19p "$0"; exit 0 ;;
    *) echo "未知参数：$a" >&2; exit 2 ;;
  esac
done

# ---------------------------------------------------------------- 服务器端公共部分
REMOTE_COMMON='
set -euo pipefail
S="$HOME/WickMind-shared"
ENV_BIN="$HOME/miniforge3/envs/wickmind/bin"
export PATH="$ENV_BIN:$PATH"
BACK=18000; FRONT=13000
health() {
  local i
  for i in $(seq 1 60); do
    if curl -fsS --noproxy "*" "http://127.0.0.1:$BACK/api/health" >/dev/null 2>&1; then
      echo "后端 health ok（约 $((i*2)) s）"; break
    fi
    sleep 2
    if [ "$i" = 60 ]; then echo "后端 120 s 内没起来，看 $S/data/logs/backend.log" >&2; return 1; fi
  done
  for i in $(seq 1 30); do
    code=$(curl -s --noproxy "*" -o /dev/null -w "%{http_code}" "http://127.0.0.1:$FRONT/login" || true)
    if [ "$code" = 200 ]; then echo "前端 /login 200"; return 0; fi
    sleep 2
  done
  echo "前端 60 s 内没返回 200，看 $S/data/logs/frontend.log" >&2; return 1
}
'

if [ "$MODE" = "status" ]; then
  ssh "$HOST" "bash -s" <<EOF
$REMOTE_COMMON
echo "当前发布：\$(readlink \$HOME/WickMind)"
systemctl --user --no-pager --plain list-units 'wickmind-*' | head -8
docker ps --filter name=wickmind-mysql --format '{{.Names}} {{.Status}}'
health || true
EOF
  exit 0
fi

if [ "$MODE" = "rollback" ]; then
  ssh "$HOST" "bash -s" <<EOF
$REMOTE_COMMON
cur=\$(readlink "\$HOME/WickMind")
prev=\$(cat "\$S/previous-release" 2>/dev/null || true)
if [ -z "\$prev" ] || [ ! -d "\$prev" ]; then echo "没有记录上一个发布目录（\$S/previous-release）" >&2; exit 1; fi
echo "回退：\$cur -> \$prev"
ln -sfn "\$prev" "\$HOME/WickMind"
echo "\$cur" > "\$S/previous-release"
systemctl --user restart wickmind-backend wickmind-frontend
health
EOF
  exit 0
fi

# Tailscale 走中继时链路会断：上传用 rsync 断点续传 + 重试；服务器端步骤写成脚本在 ss 上 setsid 独立跑，本机只轮询日志
SSH_OPTS=(-o ConnectTimeout=20 -o ServerAliveInterval=15 -o ServerAliveCountMax=4)
retry() { local i; for i in 1 2 3 4 5 6; do "$@" && return 0; echo "（第 $i 次失败，10 s 后重试）" >&2; sleep 10; done; return 1; }
up() { retry rsync -a --partial --timeout=60 -e "ssh ${SSH_OPTS[*]}" "$@"; }

# 不进 git 的课程包大文件：清单 = packs/<pack>/voice/ 下全部文件（mp3 + index.json）、packs/<pack>/stories/ 下的 mp3、
# packs/<pack>/materials/ 下的 docx / pptx（学习资料）、packs/<pack>/videos/ 下的 mp4（教学视频）
AUDIO_LIST="${TMPDIR:-/tmp}/wickmind-audio-list.txt"
sync_audio() {
  (cd "$ROOT/packs" && find . -type f \( -path './*/voice/*' -o \( -path './*/stories/*' -name '*.mp3' \) \
      -o \( -path './*/materials/*' \( -name '*.docx' -o -name '*.pptx' \) \) -o \( -path './*/videos/*' -name '*.mp4' \) \) \
      | sed 's|^\./||' | sort) > "$AUDIO_LIST"
  local n; n=$(wc -l < "$AUDIO_LIST" | tr -d ' ')
  if [ "$n" = 0 ]; then echo "没有配音 / 学习资料 / 视频可传"; return 0; fi
  echo "同步预合成配音、学习资料、教学视频（$n 个文件，增量）…"
  retry ssh "${SSH_OPTS[@]}" "$HOST" 'mkdir -p ~/WickMind-shared/pack-audio'
  up --files-from="$AUDIO_LIST" "$ROOT/packs/" "$HOST:WickMind-shared/pack-audio/"
}
# 服务器端：把 ~/WickMind-shared/pack-audio/ 硬链接铺进某个发布目录的 packs/（已有的同名文件换成新的）
LINK_AUDIO='link_audio() { if [ -d "$S/pack-audio" ] && [ -d "$1/packs" ]; then cp -rlf "$S/pack-audio/." "$1/packs/" && echo "配音 / 资料 / 视频已铺进 $1/packs（$(find "$S/pack-audio" -name "*.mp3" | wc -l) 个 mp3，$(find "$S/pack-audio" \( -name "*.docx" -o -name "*.pptx" \) | wc -l) 份资料，$(find "$S/pack-audio" -name "*.mp4" | wc -l) 个视频）"; fi; }'

if [ "$MODE" = "audio" ]; then
  sync_audio
  ssh "${SSH_OPTS[@]}" "$HOST" "bash -s" <<EOF
$REMOTE_COMMON
$LINK_AUDIO
link_audio "\$(readlink -f \$HOME/WickMind)"
EOF
  exit 0
fi

# ---------------------------------------------------------------- 本机打包
OUT="${TMPDIR:-/tmp}/wickmind-deploy"
mkdir -p "$OUT"
# 排除项与老师服务器那份一致；data/ 整个不带（服务器上是指向 ~/WickMind-shared/data 的链接）
EXCLUDES=(.git .claude _待删除 data docs reference 提交材料 通知 课堂素材 笔记.txt 提示词.txt AGENTS.md CLAUDE.md
  frontend/node_modules frontend/.next frontend/tsconfig.tsbuildinfo config/.env config/settings.local.toml)
if [ "$WORKTREE" = 1 ]; then
  SHA="$(git -C "$ROOT" rev-parse --short HEAD)"
  DIRTY=""
  if [ -n "$(git -C "$ROOT" status --porcelain --untracked-files=no)" ]; then DIRTY="-dirty"; fi
  REL="$(date +%Y%m%d-%H%M%S)-$SHA$DIRTY"
  TAR="$OUT/wickmind-$REL.tar.gz"
  # 清单 = 已跟踪 + 未跟踪但没被 .gitignore 忽略的文件，再去掉排除项（只按根目录下的路径前缀匹配，
  # 不能用 tar --exclude：bsdtar 的模式不锚定根目录，会把 packs/*/docs 也排除掉）
  LIST="$OUT/filelist-$REL.txt"
  (cd "$ROOT" && git ls-files -z --cached --others --exclude-standard) | while IFS= read -r -d '' f; do
    skip=0
    for e in "${EXCLUDES[@]}"; do case "$f" in "$e"|"$e"/*) skip=1; break ;; esac; done
    case "$f" in *.mp4|*.mkv|*.mov|*.pyc|*/__pycache__/*|*.DS_Store) skip=1 ;; esac
    if [ "$skip" = 0 ] && [ -f "$ROOT/$f" ]; then printf '%s\0' "$f"; fi
  done > "$LIST"
  COPYFILE_DISABLE=1 tar --no-xattrs --no-mac-metadata -czf "$TAR" -C "$ROOT" --null -T "$LIST"
else
  SHA="$(git -C "$ROOT" rev-parse --short "$REF^{commit}")"
  DIRTY=""
  REL="$(date +%Y%m%d-%H%M%S)-$SHA"
  TAR="$OUT/wickmind-$REL.tar.gz"
  PS=(); for e in "${EXCLUDES[@]}"; do PS+=(":(exclude)$e"); done
  PS+=(":(exclude,glob)**/*.mp4" ":(exclude,glob)**/*.mkv" ":(exclude,glob)**/*.mov")
  git -C "$ROOT" archive --format=tar.gz -o "$TAR" "$SHA" -- . "${PS[@]}"
fi
echo "打包：${TAR}（$(du -h "$TAR" | cut -f1)，$(tar -tzf "$TAR" | grep -vc '/$') 个文件）提交 $SHA$DIRTY"
if [ "$MODE" = "dry" ]; then
  tar -tvzf "$TAR" | sort -k5 -n -r | head -10
  exit 0
fi


RSCRIPT="$OUT/remote-$REL.sh"
cat > "$RSCRIPT" <<EOF
$REMOTE_COMMON
$LINK_AUDIO
REL="\$1"
LOG="\$HOME/WickMind-deploy/deploy-\$REL.log"
trap 'echo DEPLOY_FAIL' ERR
D="\$HOME/WickMind-releases/\$REL"
TAR="\$HOME/WickMind-deploy/wickmind-\$REL.tar.gz"
mkdir -p "\$D"
tar -xzf "\$TAR" -C "\$D"
ln -sfn "\$S/config/.env" "\$D/config/.env"
ln -sfn "\$S/config/settings.local.toml" "\$D/config/settings.local.toml"
ln -sfn "\$S/data" "\$D/data"
link_audio "\$D"

PX="http://127.0.0.1:7890"
# 后端依赖：requirements 与当前发布不同才装
CUR="\$(readlink "\$HOME/WickMind" || true)"
if [ -z "\$CUR" ] || ! cmp -s "\$CUR/backend/requirements.txt" "\$D/backend/requirements.txt"; then
  echo "安装后端依赖…"
  https_proxy=\$PX http_proxy=\$PX "\$ENV_BIN/python" -m pip install -q -r "\$D/backend/requirements.txt" -c "\$S/config/constraints.txt"
fi

echo "前端依赖与构建…"
cd "\$D/frontend"
# pnpm 对被忽略的构建脚本（unrs-resolver）可能以退出码 1 结束，依赖其实已装好，下面检查 next 在不在
https_proxy=\$PX http_proxy=\$PX pnpm install --frozen-lockfile --reporter=append-only > "\$HOME/WickMind-deploy/pnpm-\$REL.log" 2>&1 || true
[ -f node_modules/next/dist/bin/next ] || { echo "pnpm install 失败，见 ~/WickMind-deploy/pnpm-\$REL.log"; echo DEPLOY_FAIL; exit 1; }
if ! BACKEND_URL="http://127.0.0.1:\$BACK" NEXT_TELEMETRY_DISABLED=1 node node_modules/next/dist/bin/next build --turbopack > "\$HOME/WickMind-deploy/build-\$REL.log" 2>&1; then
  tail -30 "\$HOME/WickMind-deploy/build-\$REL.log"; echo "next build 失败，未切换"; echo DEPLOY_FAIL; exit 1
fi
echo "next build 成功"

# 备份库（容器里的 root 密码不出容器）
TS=\$(date +%Y%m%d-%H%M%S)
if docker exec wickmind-mysql sh -c 'exec mysqldump -uroot -p"\$MYSQL_ROOT_PASSWORD" --single-transaction --routines --databases wickmind 2>/dev/null' | gzip > "\$S/backups/wickmind-\$TS.sql.gz"; then
  echo "库已备份：\$S/backups/wickmind-\$TS.sql.gz（\$(du -h "\$S/backups/wickmind-\$TS.sql.gz" | cut -f1)）"
else
  echo "警告：库备份失败（继续部署）"
fi

if [ -n "\$CUR" ]; then echo "\$CUR" > "\$S/previous-release"; fi
ln -sfn "\$D" "\$HOME/WickMind"
echo "切换：\$HOME/WickMind -> \$D"
systemctl --user restart wickmind-backend wickmind-frontend
if health; then echo DEPLOY_OK; else echo "新版本没起来；回退：bash tools/deploy-ss.sh --rollback"; echo DEPLOY_FAIL; exit 1; fi
EOF

retry ssh "${SSH_OPTS[@]}" "$HOST" 'mkdir -p ~/WickMind-deploy'
up "$TAR" "$RSCRIPT" "$HOST:WickMind-deploy/"
if [ "$WITH_AUDIO" = 1 ]; then sync_audio; fi
if [ "$WITH_INDEX" = 1 ]; then
  echo "上传索引（data/index + coderun-cache.json，约 $(du -sh "$ROOT/data/index" | cut -f1)）…"
  up "$ROOT/data/index" "$HOST:WickMind-shared/data/"
  [ -f "$ROOT/data/coderun-cache.json" ] && up "$ROOT/data/coderun-cache.json" "$HOST:WickMind-shared/data/"
fi

# ---------------------------------------------------------------- 服务器端（独立进程，断线不影响）
retry ssh "${SSH_OPTS[@]}" "$HOST" "setsid nohup bash ~/WickMind-deploy/remote-$REL.sh '$REL' > ~/WickMind-deploy/deploy-$REL.log 2>&1 < /dev/null & echo 已在服务器后台开始，日志 ~/WickMind-deploy/deploy-$REL.log"
seen=0
for _ in $(seq 1 120); do
  sleep 10
  out=$(ssh "${SSH_OPTS[@]}" "$HOST" "cat ~/WickMind-deploy/deploy-$REL.log" 2>/dev/null) || continue
  total=$(printf '%s\n' "$out" | wc -l)
  if [ "$total" -gt "$seen" ]; then printf '%s\n' "$out" | tail -n +"$((seen+1))"; seen=$total; fi
  if printf '%s' "$out" | grep -q DEPLOY_OK; then echo "完成：$REL"; exit 0; fi
  if printf '%s' "$out" | grep -q DEPLOY_FAIL; then echo "失败：$REL" >&2; exit 1; fi
done
echo "20 分钟没等到结果，去 ss 上看 ~/WickMind-deploy/deploy-$REL.log" >&2
exit 1
