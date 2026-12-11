#!/bin/sh
# 容器启动：先写诊断，再兼容处理历史库的 Alembic 版本，最后拉起 API。
set -eu
cd /app
python /app/doctor.py pre --profile api --root /app --host 0.0.0.0 --port "${PORT:-8011}"
python /app/doctor.py post --profile api --root /app --python python
if [ -f /app/alembic.ini ]; then
  # 若目标库已由 mysql-schema.sql 或 ensure_schema 创建过表但尚未初始化 alembic_version，
  # 先 stamp head，避免旧迁移脚本尝试重复 CREATE TABLE verification_records 导致启动失败。
  python - <<'PY'
from app.core.config import Settings
from app.main import create_engine_from_settings
from sqlalchemy import inspect, text

engine = create_engine_from_settings(Settings())
try:
    with engine.connect() as conn:
        tables = set(inspect(conn).get_table_names())
        if "verification_records" in tables and "alembic_version" not in tables:
            import subprocess
            subprocess.run(["alembic", "stamp", "head"], check=True)
finally:
    engine.dispose()
PY
  if ! alembic upgrade head > /tmp/alembic.log 2>&1; then
    python /app/doctor.py append --root /app --title "数据库迁移" --exit-code 1 --severity blocker --log-file /tmp/alembic.log || true
    exit 1
  fi
fi
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8011}" --workers 1
