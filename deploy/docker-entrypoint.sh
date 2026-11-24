#!/bin/sh
# 容器启动：先写诊断，再迁移，最后拉起 API。OCR 缺失不在这里安装。
set -eu
cd /app
python /app/doctor.py pre --profile api --root /app --host 0.0.0.0 --port "${PORT:-8000}"
python /app/doctor.py post --profile api --root /app --python python
if [ -f /app/alembic.ini ]; then
  if ! alembic upgrade head > /tmp/alembic.log 2>&1; then
    python /app/doctor.py append --root /app --title "数据库迁移" --exit-code 1 --severity blocker --log-file /tmp/alembic.log || true
    exit 1
  fi
fi
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"
