import os
import sys
from pathlib import Path

import pytest

# 确保无论从仓库根目录还是 backend/ 目录运行 pytest，都能导入 app 和 tests。
_BACKEND_DIR = str(Path(__file__).resolve().parents[1])
if _BACKEND_DIR not in sys.path:
    sys.path.insert(0, _BACKEND_DIR)

# 测试默认走内存 SQLite，不依赖本机 PostgreSQL / Docker。
os.environ.setdefault("MODEL_DISABLE_BUILTIN", "1")
os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///:memory:")
os.environ.setdefault("BOOTSTRAP_ADMIN_USERNAME", "reviewer")
os.environ.setdefault("BOOTSTRAP_ADMIN_PASSWORD", "reviewer-local")


@pytest.fixture(autouse=True)
def _clear_vision_cache():
    from app.services import vision

    vision._CACHE.clear()
    yield
    vision._CACHE.clear()
