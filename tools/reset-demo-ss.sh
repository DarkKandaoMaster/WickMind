#!/usr/bin/env bash
# 在 ss 上运行。默认只读；--apply 备份后才重置四个 K12 演示账号。
set +x
set -euo pipefail
umask 077

case "${1:-}" in
  ""|--dry-run) apply=0 ;;
  --apply) apply=1 ;;
  *) printf '用法：bash tools/reset-demo-ss.sh [--dry-run|--apply]\n' >&2; exit 2 ;;
esac
if (( $# > 1 )); then
  printf '用法：bash tools/reset-demo-ss.sh [--dry-run|--apply]\n' >&2
  exit 2
fi

backup_dir="$HOME/WickMind-shared/backups"
last_reset="$backup_dir/.reset-demo-initial"
python="$HOME/miniforge3/envs/wickmind/bin/python"
stages=(primary-low primary-high junior senior)
names=$(printf "'demo-%s'," "${stages[@]}")
names=${names%,}

mysql() {
  docker exec -i wickmind-mysql sh -c '
    : "${MYSQL_ROOT_PASSWORD:?容器缺少 MYSQL_ROOT_PASSWORD}"
    MYSQL_PWD="$MYSQL_ROOT_PASSWORD" exec mysql -uroot --batch --raw --skip-column-names wickmind
  '
}

# 同一次重置后，登录本身只新增令牌。课程进度、教材或会话变动则允许重新重置。
snapshot() {
  mysql <<SQL
SELECT u.username, u.id, COALESCE(u.stage_id, '-'), COALESCE(u.pack_id, '-'),
       COALESCE(u.profile_id, '-'), COALESCE(u.textbook_id, '-'),
       (SELECT COUNT(*) FROM learner_events e WHERE e.user_id = u.id),
       (SELECT COUNT(*) FROM mastery m WHERE m.user_id = u.id),
       (SELECT COUNT(*) FROM chat_sessions s WHERE s.user_id = u.id),
       (SELECT COUNT(*) FROM messages m JOIN chat_sessions s ON s.id = m.session_id WHERE s.user_id = u.id),
       COALESCE((SELECT MAX(s.updated_at) FROM chat_sessions s WHERE s.user_id = u.id), '-')
FROM users u WHERE BINARY u.username IN ($names) ORDER BY u.username;
SQL
}

if (( apply )); then
  mkdir -p "$backup_dir"
  exec 9>"$backup_dir/.reset-demo.lock"
  flock -n 9 || { printf '已有重置任务在运行。\n' >&2; exit 1; }
fi

current=$(snapshot)
printf '当前账号（按用户名排序）：\n用户名\t账号 ID\t学段\t课程包\t配置\t教材\t学习事件\t掌握度记录\t会话\t消息\t会话最近更新\n%s\n' "${current:-（四个账号均未创建）}"
if [[ -n "$current" && -f "$last_reset" && "$current" == "$(head -n "${#stages[@]}" "$last_reset")" ]]; then
  printf '四个账号仍处于上次核验的初始状态。\n'
  tail -n "+$(( ${#stages[@]} + 1 ))" "$last_reset"
  exit 0
fi

printf '计划：备份到 %s/wickmind-<时间>.sql.gz，改名留档，再由线上演示接口重建四个账号。\n' "$backup_dir"
if (( ! apply )); then
  printf '只读预览。使用 --apply 才会备份、改名和调用演示接口。\n'
  exit 0
fi

# 使用 ss 本机的线上前端入口，走和公网相同的 /api 转发。
curl --noproxy '*' --fail --silent --show-error --max-time 5 \
  http://127.0.0.1:13000/api/health >/dev/null
[[ -x "$python" ]] || { printf '找不到 WickMind 的 Python：%s\n' "$python" >&2; exit 1; }

# users 的两个用户名列均限 32 字符。最长的前缀加 -old- 后剩 10 位。
archive_stamp=$(date +%s)
while :; do
  archived=$(printf "'demo-%s-old-$archive_stamp'," "${stages[@]}")
  archived=${archived%,}
  taken=$(mysql <<SQL
SELECT id FROM users
WHERE username IN ($archived) OR username_lower IN ($archived)
LIMIT 1;
SQL
)
  stamp=$(date -d "@$archive_stamp" +%Y%m%d-%H%M%S)
  backup="$backup_dir/wickmind-$stamp.sql.gz"
  if [[ -z "$taken" && ! -e "$backup" ]]; then break; fi
  archive_stamp=$((archive_stamp + 1))
done

partial=$(mktemp "$backup_dir/.wickmind-$stamp.XXXXXXXX")
if ! docker exec wickmind-mysql sh -c '
  : "${MYSQL_ROOT_PASSWORD:?容器缺少 MYSQL_ROOT_PASSWORD}"
  MYSQL_PWD="$MYSQL_ROOT_PASSWORD" exec mysqldump -uroot --single-transaction --routines --databases wickmind
' | gzip > "$partial" || ! gzip -t "$partial" || ! mv -n "$partial" "$backup" || [[ -e "$partial" ]]; then
  printf '备份失败，账号未改动。临时文件：%s\n' "$partial" >&2
  exit 1
fi
printf '库已备份：%s\n' "$backup"

# 两列同时改名。学习数据仍引用原来的 user_id。
mysql <<SQL
START TRANSACTION;
UPDATE users
SET username_lower = CONCAT(username, '-old-$archive_stamp'),
    username = CONCAT(username, '-old-$archive_stamp')
WHERE BINARY username IN ($names);
COMMIT;
SELECT CONCAT('已留档：', username)
FROM users
WHERE BINARY username IN ($archived);
SQL

# 为每个学段单独持有登录 Cookie，核对前端同源的教材进度接口。Cookie 不落盘。
if summary=$("$python" - "${stages[@]}" <<'PY'
import json
import sys
from http.cookiejar import CookieJar
from urllib.error import URLError
from urllib.request import HTTPCookieProcessor, ProxyHandler, Request, build_opener

base = "http://127.0.0.1:13000"
failed = False
for stage in sys.argv[1:]:
    username = f"demo-{stage}"
    opener = build_opener(ProxyHandler({}), HTTPCookieProcessor(CookieJar()))
    login = Request(
        f"{base}/api/auth/demo",
        data=json.dumps({"stage_id": stage}).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with opener.open(login, timeout=15) as response:
            user = json.load(response)["user"]
        if user["username"] != username or user["stage_id"] != stage:
            raise ValueError("登录返回的账号或学段不匹配")
        with opener.open(f"{base}/api/learner/textbook", timeout=15) as response:
            progress = json.load(response)
        if progress["textbook"]["id"] != user["textbook_id"]:
            raise ValueError("进度所属教材与账号教材不匹配")
        totals = progress["totals"]
        passed = sum(lesson["passed"] for unit in progress["units"] for lesson in unit["lessons"])
        partial = sum(
            lesson["core_done"] > 0 and not lesson["passed"]
            for unit in progress["units"]
            for lesson in unit["lessons"]
        )
        print(
            f"{username} · {user['textbook_id']} · {totals['stars']}/{totals['stars_max']} ★"
            f" · 过关 {passed}/{totals['lessons']} · 闯关进行中 {partial}"
            f" · 已掌握 {totals['mastered']} 课",
            flush=True,
        )
        if not totals["stars"] or not passed:
            raise ValueError("没有检测到初始闯关种子")
    except (URLError, TimeoutError, ValueError, KeyError, TypeError) as error:
        print(f"{username} 核对失败：{error}", file=sys.stderr)
        failed = True
sys.exit(failed)
PY
)
then
  printf '%s\n' "$summary"
else
  printf '%s\n' "$summary"
  printf '部分账号重建或核对失败。旧记录已留档，恢复服务后可再次运行 --apply。\n' >&2
  exit 1
fi

verified=$(snapshot)
printf '%s\n%s\n' "$verified" "$summary" > "$last_reset"
