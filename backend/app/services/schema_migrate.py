from __future__ import annotations

import logging

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

from app.models.records import Base

logger = logging.getLogger(__name__)

# Lightweight additive migrations for existing DBs (create_all will not ALTER).
_SQLITE_COLUMNS: list[tuple[str, str, str]] = [
    ("verification_records", "source", "VARCHAR(32) NOT NULL DEFAULT 'MANUAL'"),
    ("verification_records", "batch_item_id", "VARCHAR(32)"),
    ("batch_jobs", "name", "VARCHAR(200) NOT NULL DEFAULT ''"),
    ("batch_jobs", "job_type", "VARCHAR(64) NOT NULL DEFAULT 'CONTRACT_COMPARE'"),
    ("batch_jobs", "actor", "VARCHAR(64) NOT NULL DEFAULT 'system'"),
    ("batch_jobs", "source", "VARCHAR(32) NOT NULL DEFAULT 'QINGCLOUD'"),
    ("batch_jobs", "pending_items", "INTEGER NOT NULL DEFAULT 0"),
    ("batch_jobs", "running_items", "INTEGER NOT NULL DEFAULT 0"),
    ("batch_jobs", "skipped_items", "INTEGER NOT NULL DEFAULT 0"),
    ("batch_jobs", "interrupted_items", "INTEGER NOT NULL DEFAULT 0"),
    ("batch_jobs", "diff_count", "INTEGER NOT NULL DEFAULT 0"),
    ("batch_jobs", "issue_count", "INTEGER NOT NULL DEFAULT 0"),
    ("batch_jobs", "progress", "INTEGER NOT NULL DEFAULT 0"),
    ("batch_jobs", "duration_ms", "INTEGER NOT NULL DEFAULT 0"),
    ("batch_jobs", "rules_version", "VARCHAR(64) NOT NULL DEFAULT 'batch-audit-2'"),
    ("batch_jobs", "exec_version", "VARCHAR(64) NOT NULL DEFAULT '1.0.0'"),
    ("batch_jobs", "config_json", "TEXT NOT NULL DEFAULT '{}'"),
    ("batch_jobs", "idempotency_key", "VARCHAR(128)"),
    ("batch_job_items", "started_at", "DATETIME"),
    ("batch_job_items", "duration_ms", "INTEGER NOT NULL DEFAULT 0"),
    ("batch_job_items", "contract_name", "VARCHAR(200) NOT NULL DEFAULT ''"),
    ("batch_job_items", "contract_version", "VARCHAR(120) NOT NULL DEFAULT ''"),
    ("batch_job_items", "old_pdf_name", "VARCHAR(255) NOT NULL DEFAULT ''"),
    ("batch_job_items", "new_pdf_name", "VARCHAR(255) NOT NULL DEFAULT ''"),
    ("batch_job_items", "old_sha256", "VARCHAR(64) NOT NULL DEFAULT ''"),
    ("batch_job_items", "new_sha256", "VARCHAR(64) NOT NULL DEFAULT ''"),
    ("batch_job_items", "old_page_count", "INTEGER NOT NULL DEFAULT 0"),
    ("batch_job_items", "new_page_count", "INTEGER NOT NULL DEFAULT 0"),
    ("batch_job_items", "diff_count", "INTEGER NOT NULL DEFAULT 0"),
    ("batch_job_items", "issue_count", "INTEGER NOT NULL DEFAULT 0"),
    ("batch_job_items", "blocker_count", "INTEGER NOT NULL DEFAULT 0"),
    ("batch_job_items", "major_count", "INTEGER NOT NULL DEFAULT 0"),
    ("batch_job_items", "minor_count", "INTEGER NOT NULL DEFAULT 0"),
    ("batch_job_items", "severity", "VARCHAR(16) NOT NULL DEFAULT 'none'"),
    ("batch_job_items", "skip_reason", "VARCHAR(64) NOT NULL DEFAULT ''"),
    ("batch_job_items", "outcome", "VARCHAR(32) NOT NULL DEFAULT ''"),
    ("batch_job_items", "compare_task_id", "VARCHAR(32)"),
    ("batch_job_findings", "compare_diff_id", "VARCHAR(64) NOT NULL DEFAULT ''"),
    ("batch_job_findings", "old_page", "INTEGER"),
    ("batch_job_findings", "new_page", "INTEGER"),
    ("batch_job_findings", "position_json", "TEXT NOT NULL DEFAULT '{}'"),
    ("batch_job_findings", "is_rule_exception", "INTEGER NOT NULL DEFAULT 0"),
    ("workbench_settings", "alerts_json", "TEXT NOT NULL DEFAULT '{}'"),
    ("workbench_settings", "file_retention_days", "INTEGER NOT NULL DEFAULT 7"),
    ("verification_records", "verify_engine", "VARCHAR(32) NOT NULL DEFAULT 'rule_fallback'"),
    ("verification_records", "deleted_at", "DATETIME"),
    ("verification_records", "deleted_by", "VARCHAR(200)"),
    ("verification_records", "round_no", "INTEGER NOT NULL DEFAULT 1"),
    ("verification_records", "previous_record_id", "VARCHAR(32)"),
    ("verification_records", "compare_task_id", "VARCHAR(32)"),
    ("verification_records", "compare_diffs_snapshot", "TEXT NOT NULL DEFAULT '[]'"),
    ("workbench_settings", "old_source_mode", "VARCHAR(32) NOT NULL DEFAULT 'LOCAL_DIR'"),
    ("workbench_settings", "old_scan_prefix", "VARCHAR(300) NOT NULL DEFAULT ''"),
    ("batch_job_items", "old_source_kind", "VARCHAR(16) NOT NULL DEFAULT 'LOCAL'"),
    ("batch_job_items", "pairing_state", "VARCHAR(32) NOT NULL DEFAULT 'PAIRED'"),
    ("batch_job_items", "repaired_by_job_id", "VARCHAR(32)"),
    ("batch_job_items", "source_fingerprint", "VARCHAR(64) NOT NULL DEFAULT ''"),
    ("verification_records", "document_type", "VARCHAR(64) NOT NULL DEFAULT 'policy_contract'"),
    ("verification_records", "document_key", "VARCHAR(255) NOT NULL DEFAULT ''"),
    ("workbench_settings", "llm_assist_json", "TEXT NOT NULL DEFAULT '{}'"),
    ("batch_job_items", "new_source_kind", "VARCHAR(16) NOT NULL DEFAULT 'S3'"),
    ("batch_job_items", "new_pdf_url", "VARCHAR(2048) NOT NULL DEFAULT ''"),
    ("batch_job_items", "new_pdf_local_path", "VARCHAR(1024) NOT NULL DEFAULT ''"),
    ("batch_job_items", "oracle_match_count", "INTEGER NOT NULL DEFAULT 0"),
    ("batch_job_items", "download_attempts", "INTEGER NOT NULL DEFAULT 0"),
    ("batch_job_items", "download_http_status", "INTEGER"),
    ("workbench_settings", "schedule_interval_minutes", "INTEGER NOT NULL DEFAULT 60"),
    ("batch_job_items", "qingcloud_object_identity", "VARCHAR(64) NOT NULL DEFAULT ''"),
    ("batch_job_items", "qingcloud_local_path", "VARCHAR(1024) NOT NULL DEFAULT ''"),
    ("batch_job_items", "qingcloud_reused", "INTEGER NOT NULL DEFAULT 0"),
]

_MYSQL_COLUMNS: list[tuple[str, str, str]] = [
    ("verification_records", "source", "VARCHAR(32) NOT NULL DEFAULT 'MANUAL'"),
    ("verification_records", "batch_item_id", "VARCHAR(32) NULL"),
    ("batch_jobs", "name", "VARCHAR(200) NOT NULL DEFAULT ''"),
    ("batch_jobs", "job_type", "VARCHAR(64) NOT NULL DEFAULT 'CONTRACT_COMPARE'"),
    ("batch_jobs", "actor", "VARCHAR(64) NOT NULL DEFAULT 'system'"),
    ("batch_jobs", "source", "VARCHAR(32) NOT NULL DEFAULT 'QINGCLOUD'"),
    ("batch_jobs", "pending_items", "INT NOT NULL DEFAULT 0"),
    ("batch_jobs", "running_items", "INT NOT NULL DEFAULT 0"),
    ("batch_jobs", "skipped_items", "INT NOT NULL DEFAULT 0"),
    ("batch_jobs", "interrupted_items", "INT NOT NULL DEFAULT 0"),
    ("batch_jobs", "diff_count", "INT NOT NULL DEFAULT 0"),
    ("batch_jobs", "issue_count", "INT NOT NULL DEFAULT 0"),
    ("batch_jobs", "progress", "INT NOT NULL DEFAULT 0"),
    ("batch_jobs", "duration_ms", "INT NOT NULL DEFAULT 0"),
    ("batch_jobs", "rules_version", "VARCHAR(64) NOT NULL DEFAULT 'batch-audit-2'"),
    ("batch_jobs", "exec_version", "VARCHAR(64) NOT NULL DEFAULT '1.0.0'"),
    ("batch_jobs", "config_json", "JSON NULL"),
    ("batch_jobs", "idempotency_key", "VARCHAR(128) NULL"),
    ("batch_job_items", "started_at", "DATETIME(6) NULL"),
    ("batch_job_items", "duration_ms", "INT NOT NULL DEFAULT 0"),
    ("batch_job_items", "contract_name", "VARCHAR(200) NOT NULL DEFAULT ''"),
    ("batch_job_items", "contract_version", "VARCHAR(120) NOT NULL DEFAULT ''"),
    ("batch_job_items", "old_pdf_name", "VARCHAR(255) NOT NULL DEFAULT ''"),
    ("batch_job_items", "new_pdf_name", "VARCHAR(255) NOT NULL DEFAULT ''"),
    ("batch_job_items", "old_sha256", "VARCHAR(64) NOT NULL DEFAULT ''"),
    ("batch_job_items", "new_sha256", "VARCHAR(64) NOT NULL DEFAULT ''"),
    ("batch_job_items", "old_page_count", "INT NOT NULL DEFAULT 0"),
    ("batch_job_items", "new_page_count", "INT NOT NULL DEFAULT 0"),
    ("batch_job_items", "diff_count", "INT NOT NULL DEFAULT 0"),
    ("batch_job_items", "issue_count", "INT NOT NULL DEFAULT 0"),
    ("batch_job_items", "blocker_count", "INT NOT NULL DEFAULT 0"),
    ("batch_job_items", "major_count", "INT NOT NULL DEFAULT 0"),
    ("batch_job_items", "minor_count", "INT NOT NULL DEFAULT 0"),
    ("batch_job_items", "severity", "VARCHAR(16) NOT NULL DEFAULT 'none'"),
    ("batch_job_items", "skip_reason", "VARCHAR(64) NOT NULL DEFAULT ''"),
    ("batch_job_items", "outcome", "VARCHAR(32) NOT NULL DEFAULT ''"),
    ("batch_job_items", "compare_task_id", "VARCHAR(32) NULL"),
    ("batch_job_findings", "compare_diff_id", "VARCHAR(64) NOT NULL DEFAULT ''"),
    ("batch_job_findings", "old_page", "INT NULL"),
    ("batch_job_findings", "new_page", "INT NULL"),
    ("batch_job_findings", "position_json", "JSON NULL"),
    ("batch_job_findings", "is_rule_exception", "INT NOT NULL DEFAULT 0"),
    ("workbench_settings", "alerts_json", "JSON NULL"),
    ("workbench_settings", "file_retention_days", "INT NOT NULL DEFAULT 7"),
    ("verification_records", "verify_engine", "VARCHAR(32) NOT NULL DEFAULT 'rule_fallback'"),
    ("verification_records", "deleted_at", "DATETIME(6) NULL"),
    ("verification_records", "deleted_by", "VARCHAR(200) NULL"),
    ("verification_records", "round_no", "INT NOT NULL DEFAULT 1"),
    ("verification_records", "previous_record_id", "VARCHAR(32) NULL"),
    ("verification_records", "compare_task_id", "VARCHAR(32) NULL"),
    ("verification_records", "compare_diffs_snapshot", "JSON NULL"),
    ("workbench_settings", "old_source_mode", "VARCHAR(32) NOT NULL DEFAULT 'LOCAL_DIR'"),
    ("workbench_settings", "old_scan_prefix", "VARCHAR(300) NOT NULL DEFAULT ''"),
    ("batch_job_items", "old_source_kind", "VARCHAR(16) NOT NULL DEFAULT 'LOCAL'"),
    ("batch_job_items", "pairing_state", "VARCHAR(32) NOT NULL DEFAULT 'PAIRED'"),
    ("batch_job_items", "repaired_by_job_id", "VARCHAR(32) NULL"),
    ("batch_job_items", "source_fingerprint", "VARCHAR(64) NOT NULL DEFAULT ''"),
    ("verification_records", "document_type", "VARCHAR(64) NOT NULL DEFAULT 'policy_contract'"),
    ("verification_records", "document_key", "VARCHAR(255) NOT NULL DEFAULT ''"),
    ("workbench_settings", "llm_assist_json", "JSON NULL"),
    ("batch_job_items", "new_source_kind", "VARCHAR(16) NOT NULL DEFAULT 'S3'"),
    ("batch_job_items", "new_pdf_url", "VARCHAR(2048) NOT NULL DEFAULT ''"),
    ("batch_job_items", "new_pdf_local_path", "VARCHAR(1024) NOT NULL DEFAULT ''"),
    ("batch_job_items", "oracle_match_count", "INT NOT NULL DEFAULT 0"),
    ("batch_job_items", "download_attempts", "INT NOT NULL DEFAULT 0"),
    ("batch_job_items", "download_http_status", "INT NULL"),
    ("workbench_settings", "schedule_interval_minutes", "INT NOT NULL DEFAULT 60"),
    ("batch_job_items", "qingcloud_object_identity", "VARCHAR(64) NOT NULL DEFAULT ''"),
    ("batch_job_items", "qingcloud_local_path", "VARCHAR(1024) NOT NULL DEFAULT ''"),
    ("batch_job_items", "qingcloud_reused", "INT NOT NULL DEFAULT 0"),
]


def _backfill_document_identity(conn) -> None:  # noqa: ANN001
    """Idempotently populate document_type and document_key for legacy verification_records rows."""
    conn.execute(
        text(
            "UPDATE verification_records "
            "SET document_type = 'policy_contract' "
            "WHERE document_type IS NULL OR document_type = ''"
        )
    )
    conn.execute(
        text(
            "UPDATE verification_records "
            "SET document_key = policy_no "
            "WHERE (document_key IS NULL OR document_key = '') AND policy_no IS NOT NULL AND policy_no != ''"
        )
    )


def _backfill_round_chains(conn) -> None:  # noqa: ANN001
    """Idempotently populate round_no & previous_record_id for legacy records grouped by policy_no."""
    rows = conn.execute(
        text(
            "SELECT id, policy_no, round_no, previous_record_id "
            "FROM verification_records WHERE deleted_at IS NULL "
            "ORDER BY created_at ASC, id ASC"
        )
    ).fetchall()
    by_policy: dict[str, list[tuple[str, int, str | None]]] = {}
    for rid, policy_no, round_no, prev_id in rows:
        key = str(policy_no or "").strip()
        if not key:
            continue
        by_policy.setdefault(key, []).append((str(rid), int(round_no or 1), prev_id))
    for _policy_no, entries in by_policy.items():
        if len(entries) <= 1:
            continue
        already_chained = any(r_no > 1 or p_id is not None for _rid, r_no, p_id in entries)
        if already_chained:
            continue
        prev_id: str | None = None
        for idx, (rid, _r_no, _p_id) in enumerate(entries, start=1):
            conn.execute(
                text(
                    "UPDATE verification_records "
                    "SET round_no = :round_no, previous_record_id = :prev_id "
                    "WHERE id = :rid"
                ),
                {"round_no": idx, "prev_id": prev_id, "rid": rid},
            )
            prev_id = rid


def ensure_schema(engine: Engine) -> None:
    # 导入后表才注册到 Base.metadata。
    from app.models.audit import AuditLogRow  # noqa: F401
    from app.models.batch import (  # noqa: F401
        BatchJobEventRow,
        BatchJobFindingRow,
        QingcloudPdfDownloadRow,
    )
    from app.models.governance import IgnoreRuleRow  # noqa: F401
    from app.models.pdf_compare import PdfCompareTaskRow  # noqa: F401
    from app.models.roadmap import RoadmapEntryRow  # noqa: F401
    from app.models.workbench_settings import WorkbenchSettingsRow  # noqa: F401

    Base.metadata.create_all(bind=engine)
    dialect = engine.dialect.name
    specs = _SQLITE_COLUMNS if dialect == "sqlite" else _MYSQL_COLUMNS
    with engine.begin() as conn:
        insp = inspect(conn)
        tables = set(insp.get_table_names())
        existing_by_table = {
            table: {col["name"] for col in insp.get_columns(table)}
            for table in tables
        }
        for table, column, ddl in specs:
            if table not in tables:
                continue
            existing = existing_by_table[table]
            if column in existing:
                continue
            sql = f"ALTER TABLE {table} ADD COLUMN {column} {ddl}"
            logger.info("schema migrate: %s", sql)
            conn.execute(text(sql))
            existing.add(column)
        if dialect == "sqlite":
            if "batch_jobs" in tables:
                conn.execute(
                    text(
                        "CREATE UNIQUE INDEX IF NOT EXISTS ux_batch_jobs_idempotency "
                        "ON batch_jobs (idempotency_key)"
                    )
                )
                conn.execute(
                    text(
                        "CREATE INDEX IF NOT EXISTS ix_batch_jobs_created_at "
                        "ON batch_jobs (created_at)"
                    )
                )
            if "verification_records" in tables:
                conn.execute(
                    text(
                        "CREATE INDEX IF NOT EXISTS ix_verification_records_deleted_at "
                        "ON verification_records (deleted_at)"
                    )
                )
                conn.execute(
                    text(
                        "CREATE INDEX IF NOT EXISTS ix_verification_records_previous_record_id "
                        "ON verification_records (previous_record_id)"
                    )
                )
                conn.execute(
                    text(
                        "CREATE INDEX IF NOT EXISTS ix_verification_records_document_type "
                        "ON verification_records (document_type)"
                    )
                )
                conn.execute(
                    text(
                        "CREATE INDEX IF NOT EXISTS ix_verification_records_document_key "
                        "ON verification_records (document_key)"
                    )
                )
                _backfill_document_identity(conn)
                _backfill_round_chains(conn)
            if "batch_job_items" in tables:
                conn.execute(
                    text(
                        "CREATE INDEX IF NOT EXISTS ix_batch_job_items_pairing_state "
                        "ON batch_job_items (pairing_state)"
                    )
                )
                conn.execute(
                    text(
                        "CREATE INDEX IF NOT EXISTS ix_batch_job_items_qc_identity "
                        "ON batch_job_items (qingcloud_object_identity)"
                    )
                )
            if "qingcloud_pdf_downloads" in tables:
                conn.execute(
                    text(
                        "CREATE UNIQUE INDEX IF NOT EXISTS ux_qingcloud_pdf_downloads_identity "
                        "ON qingcloud_pdf_downloads (object_identity)"
                    )
                )
                conn.execute(
                    text(
                        "CREATE INDEX IF NOT EXISTS ix_qingcloud_pdf_downloads_key_hash "
                        "ON qingcloud_pdf_downloads (object_key_hash)"
                    )
                )
                conn.execute(
                    text(
                        "CREATE INDEX IF NOT EXISTS ix_qingcloud_pdf_downloads_policy_no "
                        "ON qingcloud_pdf_downloads (policy_no)"
                    )
                )
                conn.execute(
                    text(
                        "CREATE INDEX IF NOT EXISTS ix_qingcloud_pdf_downloads_scan_date "
                        "ON qingcloud_pdf_downloads (scan_date)"
                    )
                )
                conn.execute(
                    text(
                        "CREATE INDEX IF NOT EXISTS ix_qingcloud_pdf_downloads_status "
                        "ON qingcloud_pdf_downloads (status)"
                    )
                )
            if "ignore_rules" in tables:
                conn.execute(
                    text(
                        "CREATE INDEX IF NOT EXISTS ix_ignore_rules_rule_type "
                        "ON ignore_rules (rule_type)"
                    )
                )
                conn.execute(
                    text(
                        "CREATE INDEX IF NOT EXISTS ix_ignore_rules_enabled "
                        "ON ignore_rules (enabled)"
                    )
                )
            if "audit_logs" in tables:
                conn.execute(
                    text(
                        "CREATE INDEX IF NOT EXISTS ix_audit_logs_created_at "
                        "ON audit_logs (created_at)"
                    )
                )
                conn.execute(
                    text(
                        "CREATE INDEX IF NOT EXISTS ix_audit_logs_action "
                        "ON audit_logs (action)"
                    )
                )
            if "roadmap_entries" in tables:
                conn.execute(
                    text(
                        "CREATE INDEX IF NOT EXISTS ix_roadmap_entries_entry_date "
                        "ON roadmap_entries (entry_date)"
                    )
                )
        else:
            if "batch_jobs" in tables:
                idx_names = {idx["name"] for idx in insp.get_indexes("batch_jobs")}
                if "ux_batch_jobs_idempotency" not in idx_names:
                    conn.execute(
                        text(
                            "CREATE UNIQUE INDEX ux_batch_jobs_idempotency "
                            "ON batch_jobs (idempotency_key)"
                        )
                    )
                if "ix_batch_jobs_created_at" not in idx_names:
                    conn.execute(
                        text("CREATE INDEX ix_batch_jobs_created_at ON batch_jobs (created_at)")
                    )
            if "qingcloud_pdf_downloads" in tables:
                idx_names = {idx["name"] for idx in insp.get_indexes("qingcloud_pdf_downloads")}
                if "ux_qingcloud_pdf_downloads_identity" not in idx_names:
                    conn.execute(
                        text(
                            "CREATE UNIQUE INDEX ux_qingcloud_pdf_downloads_identity "
                            "ON qingcloud_pdf_downloads (object_identity)"
                        )
                    )
            for table_name, index_name, col_name in (
                ("verification_records", "ix_verification_records_deleted_at", "deleted_at"),
                (
                    "verification_records",
                    "ix_verification_records_previous_record_id",
                    "previous_record_id",
                ),
                ("verification_records", "ix_verification_records_document_type", "document_type"),
                ("verification_records", "ix_verification_records_document_key", "document_key"),
                ("batch_job_items", "ix_batch_job_items_pairing_state", "pairing_state"),
                ("batch_job_items", "ix_batch_job_items_qc_identity", "qingcloud_object_identity"),
                ("qingcloud_pdf_downloads", "ix_qingcloud_pdf_downloads_key_hash", "object_key_hash"),
                ("qingcloud_pdf_downloads", "ix_qingcloud_pdf_downloads_policy_no", "policy_no"),
                ("qingcloud_pdf_downloads", "ix_qingcloud_pdf_downloads_scan_date", "scan_date"),
                ("qingcloud_pdf_downloads", "ix_qingcloud_pdf_downloads_status", "status"),
                ("ignore_rules", "ix_ignore_rules_rule_type", "rule_type"),
                ("ignore_rules", "ix_ignore_rules_enabled", "enabled"),
                ("audit_logs", "ix_audit_logs_created_at", "created_at"),
                ("audit_logs", "ix_audit_logs_action", "action"),
                ("roadmap_entries", "ix_roadmap_entries_entry_date", "entry_date"),
            ):
                if table_name not in tables:
                    continue
                idx_names = {idx["name"] for idx in insp.get_indexes(table_name)}
                if index_name not in idx_names:
                    conn.execute(
                        text(f"CREATE INDEX {index_name} ON {table_name} ({col_name})")
                    )
            if "verification_records" in tables:
                _backfill_document_identity(conn)
                _backfill_round_chains(conn)
