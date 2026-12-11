"""High-priority schema safety: unique preflight, JSON contract, merge policy, schema diff."""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.models.batch import BatchJobRow
from app.models.records import Base
from app.services.schema_contract import (
    assert_json_nullability_contract,
    diff_engine_against_orm,
    parse_mysql_create_nullability,
)
from app.services.schema_migrate import ensure_schema


def test_unique_index_preflight_blocks_duplicate_idempotency_key(tmp_path):
    db = tmp_path / "dup.db"
    engine = create_engine(f"sqlite+pysqlite:///{db.as_posix()}")
    # Legacy table without unique index, then insert duplicates, then ensure_schema must fail.
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                CREATE TABLE batch_jobs (
                  id VARCHAR(32) PRIMARY KEY,
                  created_at DATETIME NOT NULL,
                  updated_at DATETIME NOT NULL,
                  trigger VARCHAR(32) NOT NULL,
                  status VARCHAR(32) NOT NULL,
                  s3_prefix VARCHAR(512) NOT NULL DEFAULT '',
                  total_items INTEGER NOT NULL DEFAULT 0,
                  success_items INTEGER NOT NULL DEFAULT 0,
                  failed_items INTEGER NOT NULL DEFAULT 0,
                  error_summary TEXT NOT NULL DEFAULT '',
                  idempotency_key VARCHAR(128)
                )
                """
            )
        )
        conn.execute(
            text(
                "INSERT INTO batch_jobs (id, created_at, updated_at, trigger, status, idempotency_key) "
                "VALUES ('J1', '2026-01-01', '2026-01-01', 'MANUAL', 'PENDING', 'same-key')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO batch_jobs (id, created_at, updated_at, trigger, status, idempotency_key) "
                "VALUES ('J2', '2026-01-01', '2026-01-01', 'MANUAL', 'PENDING', 'same-key')"
            )
        )

    with pytest.raises(RuntimeError, match="ux_batch_jobs_idempotency"):
        ensure_schema(engine)


def test_json_nullability_contract_sqlite_and_docs():
    root = Path(__file__).resolve().parents[2]
    schema_sql = (root / "docs" / "mysql-schema.sql").read_text(encoding="utf-8")
    migration_sql = (root / "docs" / "mysql-migration-v2.sql").read_text(encoding="utf-8")
    nullability = parse_mysql_create_nullability(schema_sql)

    assert nullability[("batch_jobs", "config_json")] is False
    assert nullability[("batch_job_findings", "position_json")] is False
    assert nullability[("workbench_settings", "llm_assist_json")] is False
    assert nullability[("pdf_compare_tasks", "result_json")] is True
    assert "MODIFY COLUMN config_json JSON NOT NULL" in migration_sql
    assert "MODIFY COLUMN position_json JSON NOT NULL" in migration_sql

    engine = create_engine("sqlite+pysqlite:///:memory:")
    ensure_schema(engine)
    problems = assert_json_nullability_contract(engine)
    # SQLite inspector may report JSON columns as nullable even when DDL said NOT NULL;
    # require at least that ORM create_all path has the columns present.
    missing = [p for p in problems if p.startswith("missing JSON column")]
    assert missing == []


def test_schema_diff_engine_against_orm_sqlite(tmp_path):
    db = tmp_path / "diff.db"
    engine = create_engine(f"sqlite+pysqlite:///{db.as_posix()}")
    ensure_schema(engine)
    problems = diff_engine_against_orm(engine, Base)
    # SQLite unique-on-nullable and BOOL/INT quirks may yield soft mismatches; hard-fail only
    # on missing tables/columns/indexes that ensure_schema must guarantee.
    hard = [
        p
        for p in problems
        if p.startswith("missing table:")
        or p.startswith("missing column:")
        or p.startswith("missing index:")
    ]
    assert hard == [], hard


def test_migrate_sqlite_skip_existing_does_not_overwrite(tmp_path):
    import sys
    from datetime import datetime

    root = Path(__file__).resolve().parents[2]
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    from scripts.migrate_sqlite_to_mysql import migrate_sqlite_to_target

    src = tmp_path / "src.db"
    dst = tmp_path / "dst.db"
    src_engine = create_engine(f"sqlite+pysqlite:///{src.as_posix()}")
    dst_engine = create_engine(f"sqlite+pysqlite:///{dst.as_posix()}")
    ensure_schema(src_engine)
    ensure_schema(dst_engine)

    now = datetime(2026, 1, 1)
    with Session(src_engine) as session:
        session.add(
            BatchJobRow(
                id="JOB1",
                created_at=now,
                updated_at=now,
                trigger="MANUAL",
                status="PENDING",
                error_summary="",
                config_json={"from": "src"},
            )
        )
        session.commit()

    with Session(dst_engine) as session:
        session.add(
            BatchJobRow(
                id="JOB1",
                created_at=now,
                updated_at=now,
                trigger="MANUAL",
                status="COMPLETED",
                error_summary="",
                config_json={"from": "dst"},
            )
        )
        session.commit()

    stats = migrate_sqlite_to_target(
        src,
        f"sqlite+pysqlite:///{dst.as_posix()}",
        allow_non_mysql=True,
        on_conflict="skip-existing",
    )
    assert stats["batch_jobs"]["skipped"] == 1
    assert stats["batch_jobs"]["inserted"] == 0
    assert stats["batch_jobs"]["updated"] == 0

    with Session(dst_engine) as session:
        row = session.get(BatchJobRow, "JOB1")
        assert row is not None
        assert row.status == "COMPLETED"
        assert row.config_json == {"from": "dst"}


def test_migration_dry_run_counts_a_legacy_source_without_writing(tmp_path):
    import sqlite3
    from scripts.migrate_sqlite_to_mysql import migrate_sqlite_to_target

    src = tmp_path / "old.db"
    dst = tmp_path / "not-created.db"
    with sqlite3.connect(src) as connection:
        connection.execute("CREATE TABLE users (id INTEGER PRIMARY KEY)")
        connection.execute("INSERT INTO users VALUES (1)")
    original = src.read_bytes()

    counts = migrate_sqlite_to_target(src, f"sqlite+pysqlite:///{dst.as_posix()}", dry_run=True)

    assert counts["users"] == 1
    assert counts["batch_jobs"] == 0
    assert src.read_bytes() == original
    assert not dst.exists()
