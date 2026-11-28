#!/bin/bash
set -eu
state="${TMPDIR:-/tmp}/wickmind-dev"
if [[ -s "$state/pids.txt" ]]; then
  read -r b f < "$state/pids.txt"
  for pid in "$b" "$f"; do
    [[ "$pid" =~ ^[1-9][0-9]+$ ]] || exit 1
    kill -TERM -- "-$pid" 2>/dev/null || true
  done
  sleep 1
  for pid in "$b" "$f"; do kill -KILL -- "-$pid" 2>/dev/null || true; done
  : > "$state/pids.txt"
fi
left=$(lsof -nP -iTCP:8000 -iTCP:3000 -sTCP:LISTEN -t | sort -u | wc -l | tr -d ' ')
echo "DOWN remaining=$left"
[[ "$left" == 0 ]]
