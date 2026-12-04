import gc
import os
import sys
from pathlib import Path

import pytest

# 限制 OpenBLAS/OMP/MKL 线程数，避免 Windows 下多进程/长跑 pytest 内存池膨胀导致内存分配失败。
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")
os.environ.setdefault("NUMEXPR_NUM_THREADS", "1")
os.environ.setdefault("VECLIB_MAXIMUM_THREADS", "1")

# 确保无论从仓库根目录还是 backend/ 目录运行 pytest，都能导入 app 和 tests。
_BACKEND_DIR = str(Path(__file__).resolve().parents[1])
if _BACKEND_DIR not in sys.path:
    sys.path.insert(0, _BACKEND_DIR)

# 测试默认走内存 SQLite，不依赖本机 PostgreSQL / Docker。
os.environ.setdefault("MODEL_DISABLE_BUILTIN", "1")
os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///:memory:")
os.environ.setdefault("BOOTSTRAP_ADMIN_USERNAME", "reviewer")
os.environ.setdefault("BOOTSTRAP_ADMIN_PASSWORD", "reviewer-local")


def _release_native_caches() -> None:
    try:
        pymupdf_mod = sys.modules.get("pymupdf") or sys.modules.get("fitz")
        if pymupdf_mod is not None and hasattr(pymupdf_mod, "TOOLS"):
            pymupdf_mod.TOOLS.store_shrink(100)
    except Exception:
        pass
    gc.collect()


@pytest.fixture(autouse=True)
def _clear_vision_cache():
    from app.services import vision

    vision._CACHE.clear()
    yield
    vision._CACHE.clear()
    _release_native_caches()
