#!/usr/bin/env python3
"""将本地 SQLite（.data/print_platform.db）中的历史业务数据幂等迁移至 MySQL 主库。

用法示例：
    backend\\.venv\\Scripts\\python.exe scripts/migrate_sqlite_to_mysql.py
    backend\\.venv\\Scripts\\python.exe scripts/migrate_sqlite_to_mysql.py --dry-run
    backend\\.venv\\Scripts\\python.exe scripts/migrate_sqlite_to_mysql.py --sqlite-path .data/print_platform.db
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import create_engine, select, text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.orm import Session, make_transient  # noqa: E402

from app.core.config import Settings  # noqa: E402
from app.main import _ensure_mysql_database_exists, create_engine_from_settings  # noqa: E402
from app.models.audit import AuditLogRow  # noqa: E402
from app.models.batch import (  # noqa: E402
    BatchJobEventRow,
    BatchJobFindingRow,
    BatchJobItemRow,
    BatchJobRow,
    QingcloudPdfDownloadRow,
)
from app.models.governance import IgnoreRuleRow  # noqa: E402
from app.models.identity import SessionRow, UserRow  # noqa: E402
from app.models.pdf_compare import PdfCompareTaskRow  # noqa: E402
from app.models.records import VerificationRecordRow  # noqa: E402
from app.models.roadmap import RoadmapEntryRow  # noqa: E402
from app.models.workbench_settings import WorkbenchSettingsRow  # noqa: E402
from app.services.schema_migrate import ensure_schema  # noqa: E402

MIGRATION_MODELS: list[tuple[str, type[Any]]] = [
    ("users", UserRow),
    ("sessions", SessionRow),
    ("workbench_settings", WorkbenchSettingsRow),
    ("ignore_rules", IgnoreRuleRow),
    ("roadmap_entries", RoadmapEntryRow),
    ("pdf_compare_tasks", PdfCompareTaskRow),
    ("verification_records", VerificationRecordRow),
    ("batch_jobs", BatchJobRow),
    ("batch_job_items", BatchJobItemRow),
    ("batch_job_events", BatchJobEventRow),
    ("batch_job_findings", BatchJobFindingRow),
    ("qingcloud_pdf_downloads", QingcloudPdfDownloadRow),
    ("audit_logs", AuditLogRow),
]


def _mask_url(raw_url: str) -> str:
    try:
        return make_url(raw_url).render_as_string(hide_password=True)
    except Exception:
        return "<invalid-url>"


def migrate_sqlite_to_target(
    sqlite_path: Path,
    target_url: str,
    *,
    dry_run: bool = False,
    allow_non_mysql: bool = False,
) -> dict[str, int]:
    if not sqlite_path.is_file():
        raise FileNotFoundError(f"未找到源 SQLite 数据库文件：{sqlite_path}")
    if not dry_run and not allow_non_mysql and not target_url.startswith("mysql"):
        raise ValueError(
            f"目标 DATABASE_URL 必须为 mysql+pymysql://...，当前为：{_mask_url(target_url)}"
        )

    src_url = f"sqlite+pysqlite:///{sqlite_path.resolve().as_posix()}"
    src_engine = create_engine(src_url, connect_args={"check_same_thread": False})
    ensure_schema(src_engine)

    counts: dict[str, int] = {}
    if dry_run:
        with Session(src_engine) as src_session:
            for table_name, model_cls in MIGRATION_MODELS:
                rows = list(src_session.scalars(select(model_cls)).all())
                counts[table_name] = len(rows)
        src_engine.dispose()
        return counts

    _ensure_mysql_database_exists(target_url, timeout=8)
    dst_settings = Settings(database_url=target_url)
    dst_engine = create_engine_from_settings(dst_settings)
    ensure_schema(dst_engine)

    is_mysql = dst_engine.dialect.name == "mysql"
    try:
        with Session(src_engine) as src_session, Session(dst_engine) as dst_session:
            if is_mysql:
                dst_session.execute(text("SET FOREIGN_KEY_CHECKS=0"))
            try:
                for table_name, model_cls in MIGRATION_MODELS:
                    rows = list(src_session.scalars(select(model_cls)).all())
                    counts[table_name] = len(rows)
                    for row in rows:
                        src_session.expunge(row)
                        make_transient(row)
                        dst_session.merge(row)
                    dst_session.flush()
                dst_session.commit()
            finally:
                if is_mysql:
                    dst_session.execute(text("SET FOREIGN_KEY_CHECKS=1"))
                    dst_session.commit()
    finally:
        src_engine.dispose()
        dst_engine.dispose()

    return counts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="将本地 SQLite 历史数据幂等迁移至 MySQL 主库")
    parser.add_argument(
        "--sqlite-path",
        default=str(REPO_ROOT / ".data" / "print_platform.db"),
        help="源 SQLite 文件路径（默认 .data/print_platform.db）",
    )
    parser.add_argument(
        "--mysql-url",
        default="",
        help="目标 MySQL URL（留空则读取 .env / Settings().database_url）",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="仅统计源 SQLite 各表记录数，不连接或写入目标库",
    )
    args = parser.parse_args(argv)

    settings = Settings()
    target_url = (args.mysql_url or settings.database_url).strip()
    sqlite_path = Path(args.sqlite_path)

    print(f"源 SQLite：{sqlite_path}")
    print(f"目标主库 ：{_mask_url(target_url)}")
    counts = migrate_sqlite_to_target(
        sqlite_path,
        target_url,
        dry_run=bool(args.dry_run),
    )
    total_rows = sum(counts.values())
    mode_label = "预览统计完成（未写入）" if args.dry_run else "幂等迁移完成"
    print(f"\n{mode_label}，共处理 {total_rows} 行记录：")
    for table_name, cnt in counts.items():
        print(f"  - {table_name:24s}: {cnt}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
