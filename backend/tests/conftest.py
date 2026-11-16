import os

import pytest

# 测试默认走内存 SQLite，不依赖本机 PostgreSQL / Docker。
os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///:memory:")
os.environ.setdefault("BOOTSTRAP_ADMIN_USERNAME", "reviewer")
os.environ.setdefault("BOOTSTRAP_ADMIN_PASSWORD", "reviewer-local")


@pytest.fixture(autouse=True)
def _clear_vision_cache():
    from app.services import vision

    vision._CACHE.clear()
    yield
    vision._CACHE.clear()
