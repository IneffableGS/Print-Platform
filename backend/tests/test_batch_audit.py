from datetime import datetime, timedelta, timezone
from pathlib import Path
import time

import pymupdf
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.main import create_app
from app.models.batch import BatchJobEventRow, BatchJobFindingRow, BatchJobItemRow, BatchJobRow
from app.models.pdf_compare import PdfCompareTaskRow
from app.models.records import Base
from app.models.workbench_settings import WorkbenchSettingsRow  # noqa: F401
from app.services.batch_audit import (
    InvalidStateTransitionError,
    findings_from_checks,
    recover_interrupted_jobs,
    recover_stale_running_jobs,
    summarize_job,
    transition_item_status,
    transition_job_status,
)
from app.services.batch_runner import resume_batch_job, run_batch
from app.services.s3_client import FakeS3Storage


def _make_pdf_bytes(lines: list[str]) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    y = 72
    for line in lines:
        page.insert_text((60, y), line, fontsize=11, fontname="china-s")
        y += 22
    data = doc.tobytes()
    doc.close()
    return data


def _engine(tmp_path: Path):
    engine = create_engine(f"sqlite+pysqlite:///{(tmp_path / 'audit.db').as_posix()}")
    Base.metadata.create_all(engine)
    return engine


def _settings(tmp_path: Path) -> Settings:
    old = tmp_path / "old"
    old.mkdir()
    return Settings(
        database_url=f"sqlite+pysqlite:///{(tmp_path / 'audit.db').as_posix()}",
        batch_pipeline_mode="legacy_s3_local",
        batch_tmp_dir=str(tmp_path / "tmp"),
        batch_schedule_enabled=False,
        s3_prefix="print-verify/",
        s3_new_pdf_root="ppf/new/",
        old_contract_dir=str(old),
        batch_concurrency=1,
    )


def test_job_is_committed_before_scan_failure(tmp_path, monkeypatch):
    engine = _engine(tmp_path)
    seen: list[str] = []

    def boom(*_args, **_kwargs):
        with Session(engine) as other:
            row = other.scalars(select(BatchJobRow)).one()
            seen.append(row.status)
        raise RuntimeError("scan failed")

    monkeypatch.setattr("app.services.batch_runner.collect_day_artifacts", boom)
    settings = _settings(tmp_path)
    with Session(engine) as session:
        job = run_batch(session, FakeS3Storage(prefix="print-verify/"), settings, trigger="MANUAL")
        status = job.status
        summary = job.error_summary
    assert seen == ["RUNNING"]
    assert status == "FAILED"
    assert "scan failed" in summary


def test_unpaired_contract_is_skipped_and_partial_failure_keeps_success(tmp_path, monkeypatch):
    engine = _engine(tmp_path)
    settings = _settings(tmp_path)
    old = Path(settings.old_contract_dir)
    (old / "PN1.pdf").write_bytes(b"%PDF-1")
    (old / "PN2.pdf").write_bytes(b"%PDF-2")
    fake = FakeS3Storage(prefix="print-verify/")
    fake.put("ppf/new/2026/11/18/09/PN1.pdf", b"%PDF-1")
    fake.put("ppf/new/2026/11/18/09/PN2.pdf", b"%PDF-2")
    fake.put("ppf/new/2026/11/18/09/PN3.pdf", b"%PDF-3")

    def fake_process(**kwargs):
        session = kwargs["session"]
        item = session.get(BatchJobItemRow, kwargs["item_id"])
        assert item is not None
        if kwargs["bundle"].policy_no == "PN2":
            item.status = "FAILED"
            item.error_message = "解析失败"
            session.commit()
            return "FAILED"
        item.status = "SUCCESS"
        session.commit()
        return "SUCCESS"

    monkeypatch.setattr("app.services.batch_runner.process_policy_bundle", fake_process)
    with Session(engine) as session:
        job = run_batch(
            session,
            fake,
            settings,
            trigger="MANUAL",
            prefix="ppf/new/2026/11/18/",
        )
        items = list(session.scalars(select(BatchJobItemRow).where(BatchJobItemRow.job_id == job.id)))
    by_policy = {item.policy_no: item.status for item in items}
    assert by_policy == {"PN1": "SUCCESS", "PN2": "FAILED", "PN3": "SKIPPED"}
    assert job.status == "COMPLETED_WITH_ERRORS"
    skipped = next(item for item in items if item.policy_no == "PN3")
    assert skipped.skip_reason == "MISSING_OLD"


def test_restart_marks_open_job_interrupted_without_marking_success(tmp_path):
    engine = _engine(tmp_path)
    now = datetime.now(timezone.utc)
    with Session(engine) as session:
        session.add(
            BatchJobRow(
                id="job-open",
                created_at=now,
                updated_at=now,
                started_at=now,
                trigger="MANUAL",
                status="RUNNING",
                s3_prefix="ppf/new/",
            )
        )
        session.add(
            BatchJobItemRow(
                id="item-run",
                job_id="job-open",
                policy_no="PN1",
                status="RUNNING",
                created_at=now,
                updated_at=now,
            )
        )
        session.add(
            BatchJobItemRow(
                id="item-ok",
                job_id="job-open",
                policy_no="PN2",
                status="SUCCESS",
                created_at=now,
                updated_at=now,
            )
        )
        session.commit()
        assert recover_interrupted_jobs(session) == 1
        job = session.get(BatchJobRow, "job-open")
        assert job is not None
        assert job.status == "INTERRUPTED"
        assert session.get(BatchJobItemRow, "item-run").status == "INTERRUPTED"
        assert session.get(BatchJobItemRow, "item-ok").status == "SUCCESS"


def test_findings_keep_non_match_checks_only():
    rows = findings_from_checks(
        [
            {
                "fieldKey": "ContNo",
                "fieldLabel": "保单合同号",
                "status": "MATCH",
                "oldPdfValue": "1",
                "newPdfValue": "1",
            },
            {
                "fieldKey": "Amnt",
                "fieldLabel": "基本保险金额",
                "status": "BOTH_DIFF",
                "oldPdfValue": "100",
                "newPdfValue": "200",
                "note": "金额不同",
            },
        ]
    )
    assert len(rows) == 1
    assert rows[0]["fieldKey"] == "Amnt"
    assert rows[0]["oldValue"] == "100"
    assert rows[0]["newValue"] == "200"
    assert rows[0]["diffType"] == "modified"
    assert rows[0]["severity"] == "blocker"
    assert rows[0]["needsReview"] is True


def test_pipeline_persists_finding_and_events(tmp_path, monkeypatch):
    engine = _engine(tmp_path)
    settings = _settings(tmp_path)
    old = Path(settings.old_contract_dir)
    (old / "PN1.pdf").write_bytes(b"%PDF-old")
    fake = FakeS3Storage(prefix="print-verify/")
    fake.put("ppf/new/2026/11/18/09/PN1.pdf", b"%PDF-new")

    def payload(**kwargs):
        from app.services.batch_verify import build_verification_payload_from_files

        built = build_verification_payload_from_files(**kwargs)
        built["checksSnapshot"] = [
            {
                "fieldKey": "Amnt",
                "fieldLabel": "基本保险金额",
                "xmlValue": "",
                "oldPdfValue": "100",
                "newPdfValue": "200",
                "status": "BOTH_DIFF",
                "note": "金额不同",
            }
        ]
        built["verdict"] = "FAIL"
        return built

    monkeypatch.setattr("app.services.batch_pipeline.build_verification_payload_from_files", payload)
    with Session(engine) as session:
        job = run_batch(
            session,
            fake,
            settings,
            trigger="MANUAL",
            prefix="ppf/new/2026/11/18/",
        )
        findings = list(session.scalars(select(BatchJobFindingRow).where(BatchJobFindingRow.job_id == job.id)))
        events = list(session.scalars(select(BatchJobEventRow).where(BatchJobEventRow.job_id == job.id)))
    assert job.status == "COMPLETED"
    assert job.diff_count == 1
    assert len(findings) == 1
    assert findings[0].old_value == "100"
    assert findings[0].new_value == "200"
    stages = [event.stage for event in events]
    assert "create" in stages
    assert "scan" in stages
    assert "item" in stages
    assert "finish" in stages


def test_idempotency_key_returns_the_same_job(tmp_path):
    settings = _settings(tmp_path)
    app = create_app(settings)
    old = Path(settings.old_contract_dir)
    (old / "PN1.pdf").write_bytes(b"%PDF-1.4")
    fake = FakeS3Storage(prefix="print-verify/")
    fake.put("ppf/new/2026/11/18/09/PN1.pdf", b"%PDF-1.4")
    app.state.s3_storage = fake
    with TestClient(app) as client:
        first = client.post(
            "/api/v1/batch/run",
            json={"prefix": "ppf/new/2026/11/18/"},
            headers={"Idempotency-Key": "same-key"},
        )
        second = client.post(
            "/api/v1/batch/run",
            json={"prefix": "ppf/new/2026/11/18/"},
            headers={"Idempotency-Key": "same-key"},
        )
        assert first.status_code == 200
        assert second.status_code == 200
        assert first.json()["data"]["job"]["id"] == second.json()["data"]["job"]["id"]
        listed = client.get("/api/v1/batch/jobs")
        assert listed.json()["data"]["total"] == 1


def test_stale_running_job_marked_interrupted(tmp_path):
    engine = _engine(tmp_path)
    old_time = datetime.now(timezone.utc) - timedelta(minutes=180)
    fresh_time = datetime.now(timezone.utc) - timedelta(minutes=5)
    with Session(engine) as session:
        session.add(
            BatchJobRow(
                id="job-stale",
                created_at=old_time,
                updated_at=old_time,
                started_at=old_time,
                trigger="MANUAL",
                status="RUNNING",
                s3_prefix="ppf/new/",
            )
        )
        session.add(
            BatchJobItemRow(
                id="item-stale",
                job_id="job-stale",
                policy_no="PN-STALE",
                status="RUNNING",
                created_at=old_time,
                updated_at=old_time,
            )
        )
        session.add(
            BatchJobRow(
                id="job-fresh",
                created_at=fresh_time,
                updated_at=fresh_time,
                started_at=fresh_time,
                trigger="MANUAL",
                status="RUNNING",
                s3_prefix="ppf/new/",
            )
        )
        session.commit()
        assert recover_stale_running_jobs(session, stale_minutes=120) == 1
        assert session.get(BatchJobRow, "job-stale").status == "INTERRUPTED"
        assert session.get(BatchJobItemRow, "item-stale").status == "INTERRUPTED"
        assert session.get(BatchJobRow, "job-fresh").status == "RUNNING"


def test_invalid_state_transition_rejected():
    now = datetime.now(timezone.utc)
    job = BatchJobRow(
        id="job-term",
        created_at=now,
        updated_at=now,
        trigger="MANUAL",
        status="COMPLETED",
        s3_prefix="",
    )
    with pytest.raises(InvalidStateTransitionError):
        transition_job_status(job, "RUNNING")

    item = BatchJobItemRow(
        id="item-term",
        job_id="job-term",
        policy_no="PN1",
        status="SKIPPED",
        created_at=now,
        updated_at=now,
    )
    with pytest.raises(InvalidStateTransitionError):
        transition_item_status(item, "RUNNING")


def test_real_pdf_deep_compare_extracts_fields_and_diffs(tmp_path):
    engine = _engine(tmp_path)
    settings = _settings(tmp_path)
    settings.pdf_compare_dir = str(tmp_path / "pdf-compare")
    old = Path(settings.old_contract_dir)

    old_pdf = _make_pdf_bytes(
        [
            "PolicyNo: 202611200001",
            "ContNo: 202611200001",
            "AppntName: ZhangSan",
            "Amnt: 100000.00",
            "Clause: Standard death benefit applies.",
        ]
    )
    new_pdf = _make_pdf_bytes(
        [
            "PolicyNo: 202611200001",
            "ContNo: 202611200001",
            "AppntName: ZhangSan",
            "Amnt: 200000.00",
            "Clause: Updated death benefit applies.",
        ]
    )
    (old / "202611200001.pdf").write_bytes(old_pdf)
    fake = FakeS3Storage(prefix="print-verify/")
    fake.put("ppf/new/2026/11/20/09/202611200001.pdf", new_pdf)

    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    with factory() as session:
        job = run_batch(
            session,
            fake,
            settings,
            trigger="MANUAL",
            prefix="ppf/new/2026/11/20/",
            session_factory=factory,
        )
        items = list(session.scalars(select(BatchJobItemRow).where(BatchJobItemRow.job_id == job.id)))
        findings = list(session.scalars(select(BatchJobFindingRow).where(BatchJobFindingRow.job_id == job.id)))
        compare_tasks = list(session.scalars(select(PdfCompareTaskRow)))

    assert job.status == "COMPLETED"
    assert job.progress == 100
    assert job.diff_count > 0
    assert len(items) == 1
    assert items[0].status == "SUCCESS"
    assert items[0].outcome == "FAIL"
    assert items[0].old_page_count == 1
    assert items[0].new_page_count == 1
    assert items[0].compare_task_id is not None
    assert items[0].verification_record_id is not None
    assert len(compare_tasks) == 1
    assert len(findings) > 0
    assert any(f.compare_diff_id for f in findings)


def test_corrupt_pdf_fails_single_item_while_other_continues(tmp_path):
    engine = _engine(tmp_path)
    settings = _settings(tmp_path)
    settings.pdf_compare_dir = str(tmp_path / "pdf-compare")
    old = Path(settings.old_contract_dir)

    valid_pdf = _make_pdf_bytes(["Policy: PN_OK", "Clause: identical content."])
    corrupt_pdf = b"NOT-A-VALID-PDF-FILE-" + (b"X" * 100)

    (old / "PN_OK.pdf").write_bytes(valid_pdf)
    (old / "PN_BAD.pdf").write_bytes(corrupt_pdf)

    fake = FakeS3Storage(prefix="print-verify/")
    fake.put("ppf/new/2026/11/20/09/PN_OK.pdf", valid_pdf)
    fake.put("ppf/new/2026/11/20/09/PN_BAD.pdf", valid_pdf)

    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    with factory() as session:
        job = run_batch(
            session,
            fake,
            settings,
            trigger="MANUAL",
            prefix="ppf/new/2026/11/20/",
            session_factory=factory,
        )
        items = list(session.scalars(select(BatchJobItemRow).where(BatchJobItemRow.job_id == job.id)))

    by_policy = {item.policy_no: item for item in items}
    assert job.status == "COMPLETED_WITH_ERRORS"
    assert job.success_items == 1
    assert job.failed_items == 1
    assert by_policy["PN_OK"].status == "SUCCESS"
    assert by_policy["PN_BAD"].status == "FAILED"
    assert "PDF 解析失败" in by_policy["PN_BAD"].error_message


def test_cancel_and_query_apis(tmp_path):
    settings = _settings(tmp_path)
    settings.pdf_compare_dir = str(tmp_path / "pdf-compare")
    app = create_app(settings)
    old = Path(settings.old_contract_dir)
    valid_old = _make_pdf_bytes(["Amnt: 1000.00"])
    valid_new = _make_pdf_bytes(["Amnt: 2000.00"])
    (old / "202611200099.pdf").write_bytes(valid_old)
    fake = FakeS3Storage(prefix="print-verify/")
    fake.put("ppf/new/2026/11/20/09/202611200099.pdf", valid_new)
    fake.put("ppf/new/2026/11/20/09/202611200088.pdf", valid_new)
    app.state.s3_storage = fake

    with TestClient(app) as client:
        ran = client.post("/api/v1/batch/run", json={"prefix": "ppf/new/2026/11/20/"})
        assert ran.status_code == 200
        job_id = ran.json()["data"]["job"]["id"]

        # Search jobs by policy_no
        by_policy = client.get("/api/v1/batch/jobs", params={"q": "202611200099"})
        assert by_policy.status_code == 200
        assert by_policy.json()["data"]["total"] == 1

        items_res = client.get(f"/api/v1/batch/jobs/{job_id}/items")
        assert items_res.status_code == 200
        items_data = items_res.json()["data"]["items"]
        assert len(items_data) == 2
        ok_item = next(i for i in items_data if i["policyNo"] == "202611200099")

        item_detail = client.get(f"/api/v1/batch/items/{ok_item['id']}")
        assert item_detail.status_code == 200
        detail_data = item_detail.json()["data"]
        assert detail_data["item"]["policyNo"] == "202611200099"
        assert detail_data["verificationRecord"] is not None
        assert detail_data["compareTask"] is not None
        assert len(detail_data["findings"]) > 0

        # Create a PENDING job directly in DB and cancel it
        now = datetime.now(timezone.utc)
        factory = sessionmaker(bind=app.state.engine, autoflush=False, autocommit=False)
        with factory() as s:
            s.add(
                BatchJobRow(
                    id="BJ-CANCEL1",
                    created_at=now,
                    updated_at=now,
                    trigger="MANUAL",
                    status="RUNNING",
                    s3_prefix="ppf/new/",
                )
            )
            s.flush()
            s.add(
                BatchJobItemRow(
                    id="BI-CANCEL1",
                    job_id="BJ-CANCEL1",
                    policy_no="PN-WAIT",
                    status="PENDING",
                    created_at=now,
                    updated_at=now,
                )
            )
            s.commit()

        cancelled = client.post("/api/v1/batch/jobs/BJ-CANCEL1/cancel")
        assert cancelled.status_code == 200
        cjob = cancelled.json()["data"]["job"]
        assert cjob["status"] == "CANCELLED"
        assert cjob["items"][0]["status"] == "SKIPPED"
        assert cjob["items"][0]["skipReason"] == "CANCELLED"


def _job(job_id: str, status: str, when: datetime | None = None) -> BatchJobRow:
    now = when or datetime.now(timezone.utc)
    return BatchJobRow(
        id=job_id,
        created_at=now,
        updated_at=now,
        started_at=now,
        trigger="MANUAL",
        status=status,
        s3_prefix="ppf/new/2026/11/18/",
        config_json={"pipelineMode": "legacy_s3_local", "datePrefix": "2026/11/18"},
    )


def _item(item_id: str, job_id: str, policy_no: str, status: str, when: datetime | None = None) -> BatchJobItemRow:
    now = when or datetime.now(timezone.utc)
    return BatchJobItemRow(
        id=item_id,
        job_id=job_id,
        policy_no=policy_no,
        status=status,
        created_at=now,
        updated_at=now,
    )


def test_summarize_fail_closes_open_items_and_promotes_finished_interrupt():
    now = datetime.now(timezone.utc)
    running = _job("job-open-seal", "RUNNING", now)
    ok = _item("item-ok", running.id, "PN-OK", "SUCCESS", now)
    hung = _item("item-hung", running.id, "PN-HUNG", "RUNNING", now)
    summarize_job(running, [ok, hung])
    assert hung.status == "FAILED"
    assert "未记为成功" in hung.error_message
    assert running.status == "COMPLETED_WITH_ERRORS"
    assert ok.status == "SUCCESS"

    finished = _job("job-raced", "INTERRUPTED", now)
    done = _item("item-done", finished.id, "PN-DONE", "SUCCESS", now)
    summarize_job(finished, [done])
    assert done.status == "SUCCESS"
    assert finished.status == "COMPLETED"


def test_recover_finished_job_writes_terminal_status_and_cancel_stays_cancelled(tmp_path):
    engine = _engine(tmp_path)
    old = datetime.now(timezone.utc) - timedelta(minutes=180)
    with Session(engine) as session:
        session.add(_job("job-done", "RUNNING", old))
        session.add(_item("item-done", "job-done", "PN-DONE", "SUCCESS", old))
        session.add(_job("job-cancel", "CANCELLING", old))
        session.add(_item("item-cancel", "job-cancel", "PN-CANCEL", "RUNNING", old))
        session.commit()

        assert recover_interrupted_jobs(session) == 2
        done = session.get(BatchJobRow, "job-done")
        cancel = session.get(BatchJobRow, "job-cancel")
        assert done is not None and done.status == "COMPLETED"
        assert done.progress == 100
        assert session.get(BatchJobItemRow, "item-done").status == "SUCCESS"
        assert cancel is not None and cancel.status == "CANCELLED"
        skipped = session.get(BatchJobItemRow, "item-cancel")
        assert skipped.status == "SKIPPED"
        assert skipped.skip_reason == "CANCELLED"

        assert recover_stale_running_jobs(session, stale_minutes=120) == 0


def test_resume_of_interrupted_item_without_files_fails_closed(tmp_path):
    engine = _engine(tmp_path)
    settings = _settings(tmp_path)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    now = datetime.now(timezone.utc)
    with factory() as session:
        session.add(_job("job-resume", "INTERRUPTED", now))
        session.add(
            _item("item-resume", "job-resume", "PN-MISS", "INTERRUPTED", now)
        )
        session.commit()
        job = resume_batch_job(
            session,
            FakeS3Storage(prefix="print-verify/"),
            settings,
            job_id="job-resume",
            session_factory=factory,
            actor="resume-test",
        )
        item = session.get(BatchJobItemRow, "item-resume")
    assert item is not None
    assert item.status == "FAILED"
    assert "续跑定位失败" in item.error_message
    assert job.status == "COMPLETED_WITH_ERRORS"


def test_zero_item_resume_does_not_hold_trigger_lock(tmp_path, monkeypatch):
    import app.services.batch_runner as runner_mod

    engine = _engine(tmp_path)
    settings = _settings(tmp_path)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    now = datetime.now(timezone.utc)
    seen = {}

    def probe(session, storage, settings, **kwargs):
        acquired = runner_mod._BATCH_TRIGGER_LOCK.acquire(blocking=False)
        seen["acquired"] = acquired
        if acquired:
            runner_mod._BATCH_TRIGGER_LOCK.release()
        return session.get(BatchJobRow, kwargs["job_id"])

    monkeypatch.setattr(runner_mod, "_scan_and_execute_job", probe)
    with factory() as session:
        session.add(_job("job-empty", "FAILED", now))
        session.commit()
        resume_batch_job(
            session,
            FakeS3Storage(prefix="print-verify/"),
            settings,
            job_id="job-empty",
            session_factory=factory,
        )
    assert seen["acquired"] is True


def test_single_item_run_heartbeats_and_lost_final_write_is_recovered(tmp_path, monkeypatch):
    import app.services.batch_runner as runner_mod
    from app.services.batch_audit import summarize_job as real_summarize

    engine = _engine(tmp_path)
    settings = _settings(tmp_path)
    old = Path(settings.old_contract_dir)
    (old / "PN1.pdf").write_bytes(b"%PDF-1.4")
    fake = FakeS3Storage(prefix="print-verify/")
    fake.put("ppf/new/2026/11/18/09/PN1.pdf", b"%PDF-1.4")
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    monkeypatch.setattr(runner_mod, "_HEARTBEAT_INTERVAL_SECONDS", 0.05)
    samples: list[tuple[datetime, datetime]] = []

    def slow(**kwargs):
        with factory() as probe:
            before = probe.scalars(select(BatchJobRow)).one().updated_at
        time.sleep(0.35)
        with factory() as probe:
            after = probe.scalars(select(BatchJobRow)).one().updated_at
        samples.append((before, after))
        session = kwargs["session"]
        item = session.get(BatchJobItemRow, kwargs["item_id"])
        assert item is not None
        item.status = "SUCCESS"
        session.commit()
        return "SUCCESS"

    calls = {"n": 0}

    def flaky(job, items):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("finish write failed")
        return real_summarize(job, items)

    monkeypatch.setattr(runner_mod, "process_policy_bundle", slow)
    monkeypatch.setattr(runner_mod, "summarize_job", flaky)
    with factory() as session:
        job = run_batch(
            session,
            fake,
            settings,
            trigger="MANUAL",
            prefix="ppf/new/2026/11/18/",
            session_factory=factory,
        )
        item = session.scalars(select(BatchJobItemRow).where(BatchJobItemRow.job_id == job.id)).one()
    assert samples and samples[0][1] > samples[0][0]
    assert calls["n"] >= 2
    assert item.status == "SUCCESS"
    assert job.status == "COMPLETED"
