#!/usr/bin/env python3
"""将本地 SQLite（.data/print_platform.db）中的历史业务数据幂等迁移至 MySQL 主库。

用法示例：
    backend\\.venv\\Scripts\\python.exe scripts/migrate_sqlite_to_mysql.py
    backend\\.venv\\Scripts\\python.exe scripts/migrate_sqlite_to_mysql.py --dry-run
    backend\\.venv\\Scripts\\python.exe scripts/migrate_sqlite_to_mysql.py --on-conflict skip-existing
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, Literal

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import create_engine, inspect, select, text  # noqa: E402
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

ConflictMode = Literal["skip-existing", "overwrite", "fail-on-conflict"]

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


def _primary_key_names(model_cls: type[Any]) -> list[str]:
    return [col.name for col in model_cls.__table__.primary_key.columns]


def _row_pk_values(row: Any, pk_names: list[str]) -> tuple[Any, ...]:
    return tuple(getattr(row, name) for name in pk_names)


def migrate_sqlite_to_target(
    sqlite_path: Path,
    target_url: str,
    *,
    dry_run: bool = False,
    allow_non_mysql: bool = False,
    on_conflict: ConflictMode = "skip-existing",
) -> dict[str, dict[str, int]]:
    if not sqlite_path.is_file():
        raise FileNotFoundError(f"未找到源 SQLite 数据库文件：{sqlite_path}")
    if on_conflict not in {"skip-existing", "overwrite", "fail-on-conflict"}:
        raise ValueError(f"不支持的 on_conflict 策略：{on_conflict}")
    if not dry_run and not allow_non_mysql and not target_url.startswith("mysql"):
        raise ValueError(
            f"目标 DATABASE_URL 必须为 mysql+pymysql://...，当前为：{_mask_url(target_url)}"
        )

    src_url = f"sqlite+pysqlite:///{sqlite_path.resolve().as_posix()}"
    src_engine = create_engine(src_url, connect_args={"check_same_thread": False})
    ensure_schema(src_engine)

    stats: dict[str, dict[str, int]] = {}
    if dry_run:
        with Session(src_engine) as src_session:
            for table_name, model_cls in MIGRATION_MODELS:
                rows = list(src_session.scalars(select(model_cls)).all())
                stats[table_name] = {
                    "source": len(rows),
                    "inserted": 0,
                    "updated": 0,
                    "skipped": 0,
                    "conflicts": 0,
                }
        src_engine.dispose()
        return stats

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
                    pk_names = _primary_key_names(model_cls)
                    rows = list(src_session.scalars(select(model_cls)).all())
                    existing_pks: set[tuple[Any, ...]] = set()
                    if pk_names:
                        insp = inspect(dst_engine)
                        if table_name in set(insp.get_table_names()):
                            existing_rows = list(dst_session.scalars(select(model_cls)).all())
                            existing_pks = {_row_pk_values(r, pk_names) for r in existing_rows}

                    inserted = updated = skipped = conflicts = 0
                    conflict_keys: list[str] = []
                    for row in rows:
                        pk = _row_pk_values(row, pk_names)
                        exists = pk in existing_pks
                        src_session.expunge(row)
                        make_transient(row)
                        if exists and on_conflict == "skip-existing":
                            skipped += 1
                            continue
                        if exists and on_conflict == "fail-on-conflict":
                            conflicts += 1
                            conflict_keys.append(repr(pk))
                            continue
                        dst_session.merge(row)
                        if exists:
                            updated += 1
                        else:
                            inserted += 1
                            existing_pks.add(pk)
                    if conflicts:
                        raise RuntimeError(
                            f"表 {table_name} 存在主键冲突（fail-on-conflict）："
                            + ", ".join(conflict_keys[:10])
                            + (" ..." if len(conflict_keys) > 10 else "")
                        )
                    dst_session.flush()
                    stats[table_name] = {
                        "source": len(rows),
                        "inserted": inserted,
                        "updated": updated,
                        "skipped": skipped,
                        "conflicts": conflicts,
                    }
                dst_session.commit()
            finally:
                if is_mysql:
                    dst_session.execute(text("SET FOREIGN_KEY_CHECKS=1"))
                    dst_session.commit()
    finally:
        src_engine.dispose()
        dst_engine.dispose()

    return stats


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
    parser.add_argument(
        "--on-conflict",
        choices=["skip-existing", "overwrite", "fail-on-conflict"],
        default="skip-existing",
        help="主键冲突策略：skip-existing(默认跳过) / overwrite(合并覆盖) / fail-on-conflict(中止)",
    )
    args = parser.parse_args(argv)

    settings = Settings()
    target_url = (args.mysql_url or settings.database_url).strip()
    sqlite_path = Path(args.sqlite_path)

    print(f"源 SQLite：{sqlite_path}")
    print(f"目标主库 ：{_mask_url(target_url)}")
    print(f"冲突策略 ：{args.on_conflict}")
    stats = migrate_sqlite_to_target(
        sqlite_path,
        target_url,
        dry_run=bool(args.dry_run),
        on_conflict=args.on_conflict,  # type: ignore[arg-type]
    )
    total_source = sum(v["source"] for v in stats.values())
    mode_label = "预览统计完成（未写入）" if args.dry_run else "迁移完成"
    print(f"\n{mode_label}，源侧共 {total_source} 行：")
    for table_name, cnt in stats.items():
        print(
            f"  - {table_name:24s}: source={cnt['source']} "
            f"inserted={cnt['inserted']} updated={cnt['updated']} "
            f"skipped={cnt['skipped']} conflicts={cnt['conflicts']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
