from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.services.s3_client import FakeS3Storage


def test_batch_run_scans_hourly_ppf_paths(tmp_path):
    old_dir = tmp_path / "old-contracts"
    old_dir.mkdir()
    (old_dir / "PN1.pdf").write_bytes(b"%PDF-1.4")
    settings = Settings(
        database_url="sqlite+pysqlite:///:memory:",
        batch_tmp_dir=str(tmp_path / "batch-tmp"),
        batch_schedule_enabled=False,
        s3_prefix="print-verify/",
        s3_new_pdf_root="ppf/new/",
        old_contract_dir=str(old_dir),
        batch_concurrency=1,
    )
    app = create_app(settings)
    fake = FakeS3Storage(prefix="print-verify/")
    fake.put("ppf/new/2026/11/18/09/PN1.pdf", b"%PDF-1.4")
    fake.put("ppf/new/2026/11/18/10/PN2.pdf", b"%PDF-1.4")  # 本地没有同号旧合同
    app.state.s3_storage = fake

    with TestClient(app) as client:
        ran = client.post("/api/v1/batch/run", json={"prefix": "ppf/new/2026/11/18/"})
        assert ran.status_code == 200, ran.text
        job = ran.json()["data"]["job"]
        assert job["status"] == "COMPLETED"
        assert job["totalItems"] == 2
        by_policy = {item["policyNo"]: item for item in job["items"]}
        assert by_policy["PN1"]["status"] == "SUCCESS"
        assert by_policy["PN2"]["status"] == "SKIPPED"
        assert by_policy["PN2"]["skipReason"] == "MISSING_OLD"
        assert fake.exists("print-verify/done/2026/11/18/PN1/result.json")
        assert fake.exists("ppf/new/2026/11/18/10/PN2.pdf")


def test_final_verify_endpoint_rules_fallback():
    settings = Settings(
        database_url="sqlite+pysqlite:///:memory:",
        batch_schedule_enabled=False,
    )
    app = create_app(settings)
    with TestClient(app) as client:
        res = client.post(
            "/api/v1/pdf/final-verify",
            json={
                "policyNo": "PN1",
                "focusFields": ["ContNo"],
                "checksSnapshot": [
                    {
                        "fieldKey": "ContNo",
                        "fieldLabel": "保单合同号",
                        "xmlValue": "PN1",
                        "oldPdfValue": "PN1",
                        "newPdfValue": "PN1",
                        "status": "MATCH",
                        "note": "",
                    }
                ],
            },
        )
        assert res.status_code == 200
        body = res.json()["data"]["finalVerify"]
        assert body["verdict"] == "PASS"
        assert body["focusFields"] == ["ContNo"]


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
