#!/usr/bin/env bash
# 停止由 start.sh 拉起的本目录 API 进程。不访问网络。
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

PORT="${PORT:-8001}"
if [ -f "$ROOT/.env" ]; then
  while IFS= read -r line || [ -n "$line" ]; do
    case "$line" in
      PORT=*) PORT="${line#PORT=}"; PORT="${PORT%\"}"; PORT="${PORT#\"}" ;;
    esac
  done < "$ROOT/.env"
fi

stopped=0
if command -v ps >/dev/null 2>&1; then
  while read -r pid args; do
    [ -n "${pid:-}" ] || continue
    case "$args" in
      *"$ROOT/backend"*uvicorn\ app.main:app*|*"$ROOT"*uvicorn\ app.main:app*)
        kill "$pid" 2>/dev/null || true
        stopped=1
        echo "已停止 PID $pid"
        ;;
    esac
  done < <(ps -eo pid,args | awk '/uvicorn app.main:app/ && !/awk/ {print}')
fi

if [ "$stopped" -eq 0 ]; then
  echo "没有发现由本目录启动的 uvicorn app.main:app 进程（端口配置 $PORT）。"
  exit 0
fi
