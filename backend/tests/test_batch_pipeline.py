from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.batch import BatchJobItemRow, BatchJobRow
from app.models.records import Base
from app.services.batch_pipeline import process_policy_bundle
from app.services.batch_xml import extract_cont_no
from app.services.s3_client import FakeS3Storage
from app.services.s3_layout import PolicyBundle


def test_extract_cont_no():
    xml = b"<DATASET><LCCont><ContNo>2026155082668088</ContNo></LCCont></DATASET>"
    assert extract_cont_no(xml) == "2026155082668088"


def test_process_fails_when_xml_contno_mismatch(tmp_path: Path):
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    settings = Settings(
        database_url="sqlite+pysqlite:///:memory:",
        s3_prefix="print-verify/",
        batch_tmp_dir=str(tmp_path / "tmp"),
    )
    fake = FakeS3Storage(prefix="print-verify/")
    fake.put("print-verify/inbound/old-pdf/2026/11/17/PN1.pdf", b"%PDF")
    fake.put("print-verify/inbound/new-pdf/2026/11/17/PN1.pdf", b"%PDF")
    fake.put(
        "print-verify/inbound/xml/2026/11/17/PN1.xml",
        b"<DATASET><LCCont><ContNo>OTHER</ContNo></LCCont></DATASET>",
    )
    now = datetime.now(timezone.utc)
    bundle = PolicyBundle(
        yyyy="2026",
        mm="11",
        dd="17",
        policy_no="PN1",
        old_pdf_key="print-verify/inbound/old-pdf/2026/11/17/PN1.pdf",
        new_pdf_key="print-verify/inbound/new-pdf/2026/11/17/PN1.pdf",
        xml_key="print-verify/inbound/xml/2026/11/17/PN1.xml",
    )
    with Session(engine) as session:
        session.add(
            BatchJobRow(
                id="job1",
                created_at=now,
                updated_at=now,
                trigger="MANUAL",
                status="RUNNING",
                s3_prefix="print-verify/inbound/",
            )
        )
        session.add(
            BatchJobItemRow(
                id="item1",
                job_id="job1",
                policy_no="PN1",
                status="PENDING",
                s3_uri="inbound://2026/11/17/PN1",
                created_at=now,
                updated_at=now,
            )
        )
        session.commit()
        status = process_policy_bundle(
            storage=fake,
            settings=settings,
            session=session,
            job_id="job1",
            item_id="item1",
            bundle=bundle,
        )
        session.commit()
        assert status == "FAILED"
        item = session.get(BatchJobItemRow, "item1")
        assert item is not None
        assert "合同号不一致" in item.error_message
        assert fake.exists("print-verify/failed/2026/11/17/PN1/error.json")
