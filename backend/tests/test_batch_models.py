from datetime import datetime, timezone

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.models.batch import BatchJobItemRow, BatchJobRow
from app.models.records import Base, VerificationRecordRow


def test_batch_tables_create_and_insert():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    now = datetime.now(timezone.utc)
    with Session(engine) as session:
        job = BatchJobRow(
            id="job1",
            created_at=now,
            updated_at=now,
            trigger="MANUAL",
            status="PENDING",
            s3_prefix="print-verify/incoming/",
            total_items=0,
            success_items=0,
            failed_items=0,
            error_summary="",
        )
        session.add(job)
        item = BatchJobItemRow(
            id="item1",
            job_id="job1",
            policy_no="PN1",
            status="PENDING",
            s3_uri="print-verify/incoming/2026/11/17/PN1/",
            created_at=now,
            updated_at=now,
        )
        session.add(item)
        session.commit()
        assert session.get(BatchJobRow, "job1").trigger == "MANUAL"
        assert session.get(BatchJobItemRow, "item1").policy_no == "PN1"


def test_verification_record_source_default():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    now = datetime.now(timezone.utc)
    with Session(engine) as session:
        row = VerificationRecordRow(
            id="VR-20261117-AAAAAA",
            created_at=now,
            updated_at=now,
            policy_no="PN1",
            mode="OLD_PDF_ONLY",
            verdict="PASS",
            reviewer="tester",
            stats={},
            vision_models_used=[],
            checks_snapshot=[],
            top_diffs_summary=[],
        )
        session.add(row)
        session.commit()
        loaded = session.get(VerificationRecordRow, "VR-20261117-AAAAAA")
        assert loaded.source == "MANUAL"
        assert loaded.batch_item_id is None
