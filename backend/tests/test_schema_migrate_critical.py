"""Critical schema-migrate invariants: round chains, release meta, SQL/ensure_schema parity."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.orm import Session

from app.models.records import VerificationRecordRow
from app.services.schema_migrate import SCHEMA_RELEASE, ensure_schema


def _insert_vr(
    session: Session,
    *,
    rid: str,
    policy_no: str,
    document_type: str,
    document_key: str,
    created_at: datetime,
) -> None:
    session.add(
        VerificationRecordRow(
            id=rid,
            created_at=created_at,
            updated_at=created_at,
            policy_no=policy_no,
            document_type=document_type,
            document_key=document_key,
            mode="THREE_WAY_REAL",
            verdict="PASS",
            reviewer="t",
            notes="",
            stats={},
            vision_models_used=[],
            checks_snapshot=[],
            top_diffs_summary=[],
            round_no=1,
        )
    )


def test_round_chains_group_by_document_type_and_key(tmp_path):
    db = tmp_path / "rounds.db"
    engine = create_engine(f"sqlite+pysqlite:///{db.as_posix()}")
    ensure_schema(engine)

    with Session(engine) as session:
        _insert_vr(
            session,
            rid="R1",
            policy_no="PN-SAME",
            document_type="policy_contract",
            document_key="PN-SAME",
            created_at=datetime(2026, 1, 1),
        )
        _insert_vr(
            session,
            rid="R2",
            policy_no="PN-SAME",
            document_type="product_manual",
            document_key="PN-SAME",
            created_at=datetime(2026, 1, 2),
        )
        _insert_vr(
            session,
            rid="R3",
            policy_no="PN-SAME",
            document_type="policy_contract",
            document_key="PN-SAME",
            created_at=datetime(2026, 1, 3),
        )
        session.commit()

    ensure_schema(engine)

    with Session(engine) as session:
        rows = {r.id: r for r in session.scalars(select(VerificationRecordRow)).all()}

    assert rows["R1"].round_no == 1
    assert rows["R1"].previous_record_id is None
    assert rows["R3"].round_no == 2
    assert rows["R3"].previous_record_id == "R1"
    # Different document_type must NOT share the same chain despite same policy_no.
    assert rows["R2"].round_no == 1
    assert rows["R2"].previous_record_id is None


def test_round_chains_rewrite_misgrouped_legacy_rows(tmp_path):
    db = tmp_path / "rewrite.db"
    engine = create_engine(f"sqlite+pysqlite:///{db.as_posix()}")
    ensure_schema(engine)

    with Session(engine) as session:
        _insert_vr(
            session,
            rid="A1",
            policy_no="P1",
            document_type="policy_contract",
            document_key="K-A",
            created_at=datetime(2026, 1, 1),
        )
        _insert_vr(
            session,
            rid="B1",
            policy_no="P1",
            document_type="policy_contract",
            document_key="K-B",
            created_at=datetime(2026, 1, 2),
        )
        session.commit()

    with engine.begin() as conn:
        # Simulate old buggy chain that grouped solely by policy_no.
        conn.execute(
            text(
                "UPDATE verification_records SET round_no = 2, previous_record_id = 'A1' WHERE id = 'B1'"
            )
        )

    ensure_schema(engine)
    with Session(engine) as session:
        rows = {r.id: r for r in session.scalars(select(VerificationRecordRow)).all()}

    assert rows["A1"].round_no == 1 and rows["A1"].previous_record_id is None
    assert rows["B1"].round_no == 1 and rows["B1"].previous_record_id is None


def test_ensure_schema_writes_schema_release_meta(tmp_path):
    db = tmp_path / "meta.db"
    engine = create_engine(f"sqlite+pysqlite:///{db.as_posix()}")
    ensure_schema(engine)
    tables = set(inspect(engine).get_table_names())
    assert "pp_schema_meta" in tables
    with engine.connect() as conn:
        release = conn.execute(
            text("SELECT meta_value FROM pp_schema_meta WHERE meta_key = 'schema_release'")
        ).scalar()
    assert release == SCHEMA_RELEASE


def test_migration_sql_carries_release_and_preflight_guards():
    root = Path(__file__).resolve().parents[2]
    migration_sql = (root / "docs" / "mysql-migration-v2.sql").read_text(encoding="utf-8")
    rollback_sql = (root / "docs" / "mysql-migration-v2-rollback.sql").read_text(encoding="utf-8")

    assert SCHEMA_RELEASE in migration_sql
    assert "pp_schema_meta" in migration_sql
    assert "0a. 升级前置检查" in migration_sql
    assert "Duplicate batch_jobs.idempotency_key" in migration_sql
    assert "MODIFY COLUMN config_json JSON NOT NULL" in migration_sql
    assert "USE ppf" in migration_sql
    assert "Target database must be ppf" in migration_sql
    assert "incremental_upgrade_for_existing_ppf" in migration_sql
    assert "CREATE DATABASE IF NOT EXISTS" not in migration_sql
    assert "USE ppf" in rollback_sql
    assert "DROP COLUMN IF EXISTS" not in rollback_sql.upper()
    assert "pp_drop_column_if_exists" not in rollback_sql
    assert "ALTER TABLE" not in rollback_sql.upper()
    assert "mysqldump" in rollback_sql
    assert "ROLLBACK_BLOCKED" in rollback_sql
