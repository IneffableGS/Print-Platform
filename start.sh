#!/usr/bin/env bash
# 一键启动：无需 Docker / 无需独立数据库。
# 依赖：Python 3.11+、Node.js 22+
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"

HOST_ADDRESS="${HOST_ADDRESS:-127.0.0.1}"
PORT="${PORT:-8001}"
SKIP_BUILD="${SKIP_BUILD:-0}"

command -v python3 >/dev/null || { echo "未找到 python3"; exit 1; }
command -v npm >/dev/null || { echo "未找到 npm"; exit 1; }

PY_VER="$(python3 -c 'import sys; print(f"{sys.version_info[0]}.{sys.version_info[1]}")')"
python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)' || {
  echo "需要 Python 3.11 或更高，当前为 ${PY_VER}"
  exit 1
}

mkdir -p "$ROOT/.data"
DB_PATH="$ROOT/.data/print_platform.db"
VENV_PY="$ROOT/backend/.venv/bin/python"

if [[ ! -x "$VENV_PY" ]]; then
  echo "创建 Python 虚拟环境..."
  (cd "$ROOT/backend" && python3 -m venv .venv)
fi

echo "安装后端依赖..."
(cd "$ROOT/backend" && "$VENV_PY" -m pip install -q -e '.[dev]')

if [[ ! -d "$ROOT/node_modules" ]]; then
  echo "安装前端依赖..."
  npm ci
fi

if [[ "$SKIP_BUILD" != "1" || ! -f "$ROOT/dist/index.html" ]]; then
  echo "构建前端..."
  npm run build
fi

export DATABASE_URL="sqlite+pysqlite:///${DB_PATH}"
export STATIC_DIR="$ROOT/dist"
export BOOTSTRAP_ADMIN_USERNAME="${BOOTSTRAP_ADMIN_USERNAME:-reviewer}"
export BOOTSTRAP_ADMIN_PASSWORD="${BOOTSTRAP_ADMIN_PASSWORD:-reviewer-local}"

echo
echo "启动完成："
echo "  打开 http://${HOST_ADDRESS}:${PORT}"
echo "  登录账号 ${BOOTSTRAP_ADMIN_USERNAME} / ${BOOTSTRAP_ADMIN_PASSWORD}"
echo "  数据文件 ${DB_PATH}"
echo "  Ctrl+C 停止"
echo

cd "$ROOT/backend"
exec "$VENV_PY" -m uvicorn app.main:app --host "$HOST_ADDRESS" --port "$PORT"
