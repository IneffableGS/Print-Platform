from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.services.s3_client import FakeS3Storage


def test_batch_run_processes_ready_bundle_without_xml(tmp_path):
    settings = Settings(
        database_url="sqlite+pysqlite:///:memory:",
        batch_tmp_dir=str(tmp_path / "batch-tmp"),
        batch_schedule_enabled=False,
        s3_prefix="print-verify/",
        batch_concurrency=1,
    )
    app = create_app(settings)
    fake = FakeS3Storage(prefix="print-verify/")
    fake.put("print-verify/inbound/old-pdf/2026/11/17/PN1.pdf", b"%PDF-1.4")
    fake.put("print-verify/inbound/new-pdf/2026/11/17/PN1.pdf", b"%PDF-1.4")
    # Incomplete: only old pdf for PN2 — should not enter the batch
    fake.put("print-verify/inbound/old-pdf/2026/11/17/PN2.pdf", b"%PDF-1.4")
    app.state.s3_storage = fake

    with TestClient(app) as client:
        health = client.get("/api/v1/batch/health")
        assert health.status_code == 200
        assert health.json()["data"]["s3Configured"] is True

        ran = client.post("/api/v1/batch/run", json={"prefix": "inbound/2026/11/17/"})
        assert ran.status_code == 200, ran.text
        job = ran.json()["data"]["job"]
        assert job["totalItems"] == 1
        assert job["status"] in {"SUCCESS", "PARTIAL"}
        assert job["items"][0]["status"] == "SUCCESS"
        assert job["items"][0]["verificationRecordId"]
        assert job["items"][0]["policyNo"] == "PN1"

        listed = client.get("/api/v1/batch/jobs")
        assert listed.status_code == 200
        assert any(row["id"] == job["id"] for row in listed.json()["data"]["jobs"])

        detail = client.get(f"/api/v1/batch/jobs/{job['id']}")
        assert detail.status_code == 200

        assert fake.exists("print-verify/done/2026/11/17/PN1/old-platform.pdf")
        assert fake.exists("print-verify/done/2026/11/17/PN1/new-platform.pdf")
        assert fake.exists("print-verify/done/2026/11/17/PN1/result.json")
        # Incomplete PN2 remains inbound
        assert fake.exists("print-verify/inbound/old-pdf/2026/11/17/PN2.pdf")


def test_batch_run_returns_503_when_s3_not_configured():
    settings = Settings(
        database_url="sqlite+pysqlite:///:memory:",
        batch_schedule_enabled=False,
    )
    app = create_app(settings)
    app.state.s3_storage = FakeS3Storage(configured=False)
    with TestClient(app) as client:
        response = client.post("/api/v1/batch/run", json={})
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "s3_not_configured"
