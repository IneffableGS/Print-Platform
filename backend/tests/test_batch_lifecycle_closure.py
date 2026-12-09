"""FastAPI batch lifecycle coverage migrated from the unwired Node harness.

The old tests/batch_lifecycle.test.ts imported a Node server that is not part of
this product. These tests drive the real batch routes, storage fake, and runner.
"""

from __future__ import annotations

import time
from datetime import datetime, timezone
from pathlib import Path

import pymupdf
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.main import create_app
from app.models.batch import BatchJobItemRow, BatchJobRow
from app.services.s3_client import FakeS3Storage


def _pdf(lines: list[str]) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    y = 72
    for line in lines:
        page.insert_text((60, y), line, fontsize=11, fontname="china-s")
        y += 22
    data = doc.tobytes()
    doc.close()
    return data


def _settings(tmp_path: Path) -> Settings:
    old = tmp_path / "old"
    old.mkdir()
    return Settings(
        database_url=f"sqlite+pysqlite:///{(tmp_path / 'life.db').as_posix()}",
        batch_pipeline_mode="legacy_s3_local",
        batch_tmp_dir=str(tmp_path / "tmp"),
        batch_schedule_enabled=False,
        s3_prefix="print-verify/",
        s3_new_pdf_root="ppf/new/",
        old_contract_dir=str(old),
        pdf_compare_dir=str(tmp_path / "pdf-compare"),
        batch_concurrency=1,
    )


def _app(tmp_path: Path, *, configured: bool = True):
    settings = _settings(tmp_path)
    app = create_app(settings)
    app.state.s3_storage = FakeS3Storage(prefix="print-verify/", configured=configured)
    return app, settings


def test_unconfigured_s3_fails_closed_on_health_probe_and_trigger(tmp_path: Path):
    app, _settings_obj = _app(tmp_path, configured=False)
    with TestClient(app) as client:
        health = client.get("/api/v1/batch/health")
        assert health.status_code == 200, health.text
        body = health.json()["data"]
        assert body["batchReady"] is False
        assert body["s3Configured"] is False
        assert body["s3ConnectTimeoutSeconds"] == 10 or body["s3ConnectTimeoutSeconds"] == 10.0

        probe = client.post("/api/v1/batch/connections/check", json={})
        assert probe.status_code == 200, probe.text
        probed = probe.json()["data"]
        assert probed["ready"] is False
        assert probed["s3"]["ok"] is False
        assert probed["s3"]["error"]

        trigger = client.post("/api/v1/batch/jobs", json={})
        assert trigger.status_code == 503
        assert trigger.json()["error"]["code"] == "s3_not_configured"


def test_path_traversal_prefix_is_rejected(tmp_path: Path):
    app, _settings_obj = _app(tmp_path)
    with TestClient(app) as client:
        bad = client.post("/api/v1/batch/jobs", json={"prefix": "../etc/passwd"})
        assert bad.status_code == 400
        assert bad.json()["error"]["code"] == "validation_error"
        listed = client.get("/api/v1/batch/jobs")
        assert listed.json()["data"]["total"] == 0


def test_empty_scan_idempotency_overlap_and_completed_resume(tmp_path: Path):
    app, _settings_obj = _app(tmp_path)
    prefix = "ppf/new/2099/01/01/"
    with TestClient(app) as client:
        first = client.post(
            "/api/v1/batch/jobs",
            json={"prefix": prefix, "async": False},
            headers={"Idempotency-Key": "life-empty-1"},
        )
        assert first.status_code == 200, first.text
        job = first.json()["data"]["job"]
        assert job["totalItems"] == 0
        assert job["status"] in {"COMPLETED", "COMPLETED_WITH_ERRORS", "FAILED"}
        assert job["status"] != "RUNNING"

        second = client.post(
            "/api/v1/batch/jobs",
            json={"prefix": prefix, "async": False},
            headers={"Idempotency-Key": "life-empty-1"},
        )
        assert second.status_code == 200, second.text
        assert second.json()["data"]["job"]["id"] == job["id"]

        now = datetime.now(timezone.utc)
        factory = sessionmaker(bind=app.state.engine, autoflush=False, autocommit=False)
        with factory() as session:
            session.add(
                BatchJobRow(
                    id="BJ-OVERLAP",
                    created_at=now,
                    updated_at=now,
                    started_at=now,
                    trigger="MANUAL",
                    status="RUNNING",
                    s3_prefix=prefix,
                )
            )
            session.commit()

        overlap = client.post("/api/v1/batch/jobs", json={"prefix": prefix, "async": True})
        assert overlap.status_code == 409
        assert overlap.json()["error"]["code"] == "batch_already_running"

        resume = client.post(f"/api/v1/batch/jobs/{job['id']}/resume", json={"async": False})
        assert resume.status_code == 409
        assert resume.json()["error"]["code"] == "invalid_state"


def test_async_trigger_returns_before_slow_scan(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    import app.services.batch_runner as runner

    original = runner._scan_and_execute_job

    def slow(*args, **kwargs):
        time.sleep(0.8)
        return original(*args, **kwargs)

    monkeypatch.setattr(runner, "_scan_and_execute_job", slow)
    app, _settings_obj = _app(tmp_path)
    with TestClient(app) as client:
        started = time.perf_counter()
        response = client.post(
            "/api/v1/batch/jobs",
            json={"prefix": "ppf/new/2099/01/02/", "async": True},
        )
        elapsed = time.perf_counter() - started
        assert response.status_code == 200, response.text
        job = response.json()["data"]["job"]
        assert job["status"] in {"PENDING", "RUNNING"}
        assert elapsed < 0.6

        deadline = time.perf_counter() + 8
        status = job["status"]
        while status in {"PENDING", "RUNNING"} and time.perf_counter() < deadline:
            time.sleep(0.1)
            polled = client.get(f"/api/v1/batch/jobs/{job['id']}")
            status = polled.json()["data"]["job"]["status"]
        assert status not in {"PENDING", "RUNNING"}


def test_cancel_running_job_skips_pending_items(tmp_path: Path):
    app, _settings_obj = _app(tmp_path)
    now = datetime.now(timezone.utc)
    factory = sessionmaker(bind=app.state.engine, autoflush=False, autocommit=False)
    with TestClient(app) as client:
        with factory() as session:
            session.add(
                BatchJobRow(
                    id="BJ-CANCEL-LIFE",
                    created_at=now,
                    updated_at=now,
                    started_at=now,
                    trigger="MANUAL",
                    status="RUNNING",
                    s3_prefix="ppf/new/2099/03/03/",
                )
            )
            session.flush()
            session.add(
                BatchJobItemRow(
                    id="BI-CANCEL-LIFE",
                    job_id="BJ-CANCEL-LIFE",
                    policy_no="PN-CANCEL",
                    status="PENDING",
                    created_at=now,
                    updated_at=now,
                )
            )
            session.commit()
        cancelled = client.post("/api/v1/batch/jobs/BJ-CANCEL-LIFE/cancel")
        assert cancelled.status_code == 200, cancelled.text
        job = cancelled.json()["data"]["job"]
        assert job["status"] == "CANCELLED"
        assert job["items"][0]["status"] == "SKIPPED"
        assert job["items"][0]["skipReason"] == "CANCELLED"


def test_scan_failure_resumes_on_same_job_and_links_record(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    import app.services.batch_runner as runner

    app, settings = _app(tmp_path)
    storage = app.state.s3_storage
    policy = "PN-LIFE-1"
    old_pdf = _pdf(["PolicyNo: PN-LIFE-1", "Amnt: 100000.00"])
    new_pdf = _pdf(["PolicyNo: PN-LIFE-1", "Amnt: 200000.00"])
    Path(settings.old_contract_dir, f"{policy}.pdf").write_bytes(old_pdf)
    storage.put(f"ppf/new/2026/12/09/09/{policy}.pdf", new_pdf)

    original = runner.collect_day_artifacts
    state = {"calls": 0}

    def flaky(*args, **kwargs):
        state["calls"] += 1
        if state["calls"] == 1:
            raise RuntimeError("Connect timeout on endpoint URL: https://s3.example/dispatch")
        return original(*args, **kwargs)

    monkeypatch.setattr(runner, "collect_day_artifacts", flaky)
    with TestClient(app) as client:
        failed = client.post("/api/v1/batch/jobs", json={"prefix": "ppf/new/2026/12/09/", "async": False})
        assert failed.status_code == 200, failed.text
        job = failed.json()["data"]["job"]
        assert job["status"] == "FAILED"
        assert job["totalItems"] == 0
        assert "Connect timeout" in job["errorSummary"]

        resumed = client.post(f"/api/v1/batch/jobs/{job['id']}/resume", json={"async": False})
        assert resumed.status_code == 200, resumed.text
        again = resumed.json()["data"]["job"]
        assert again["id"] == job["id"]
        assert again["status"] in {"COMPLETED", "COMPLETED_WITH_ERRORS"}
        assert again["totalItems"] == 1
        item = again["items"][0]
        assert item["policyNo"] == policy
        assert item["compareTaskId"]
        assert item["verificationRecordId"]

        detail = client.get(f"/api/v1/batch/items/{item['id']}")
        assert detail.status_code == 200
        payload = detail.json()["data"]
        assert payload["compareTask"]["id"] == item["compareTaskId"]
        verdict = payload["compareTask"]["verdict"]
        assert verdict != "一致"
        record = payload["verificationRecord"]
        assert record["compareTaskId"] == item["compareTaskId"]
        assert record["source"] == "BATCH_S3"

        task = client.get(f"/api/v1/pdf-compare/tasks/{item['compareTaskId']}")
        assert task.status_code == 200
        assert task.json()["data"]["task"]["verdict"] == verdict

        downloads = client.get("/api/v1/batch/downloads", params={"policyNo": policy})
        assert downloads.status_code == 200
        assert "downloads" in downloads.json()["data"]


def test_corrupt_pdf_does_not_fail_the_sibling(tmp_path: Path):
    app, settings = _app(tmp_path)
    storage = app.state.s3_storage
    good = _pdf(["PolicyNo: PN-OK", "Clause: same text"])
    bad = b"NOT-A-VALID-PDF"
    Path(settings.old_contract_dir, "PN-OK.pdf").write_bytes(good)
    Path(settings.old_contract_dir, "PN-BAD.pdf").write_bytes(bad)
    storage.put("ppf/new/2026/12/09/10/PN-OK.pdf", good)
    storage.put("ppf/new/2026/12/09/10/PN-BAD.pdf", good)
    with TestClient(app) as client:
        ran = client.post("/api/v1/batch/jobs", json={"prefix": "ppf/new/2026/12/09/10/", "async": False})
        assert ran.status_code == 200, ran.text
        job = ran.json()["data"]["job"]
        by_policy = {item["policyNo"]: item for item in job["items"]}
        assert job["status"] == "COMPLETED_WITH_ERRORS"
        assert by_policy["PN-OK"]["status"] == "SUCCESS"
        assert by_policy["PN-BAD"]["status"] == "FAILED"
        assert "PDF" in by_policy["PN-BAD"]["errorMessage"]
