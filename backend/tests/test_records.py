from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from tests.support import auth_headers


def test_verification_records_round_trip():
    app = create_app(Settings(database_url="sqlite+pysqlite:///:memory:"))
    with TestClient(app) as client:
        anonymous = client.post("/api/v1/verification-records", json={"policyNo": "PYTEST_POL_PHASE2"})
        assert anonymous.status_code == 401

        headers = auth_headers(client, app)
        rejected = client.post("/api/v1/verification-records", json={"policyNo": " "}, headers=headers)
        assert rejected.status_code == 400
        assert rejected.json()["error"]["code"] == "validation_error"

        created = client.post(
            "/api/v1/verification-records",
            headers=headers,
            json={
                "policyNo": "PYTEST_POL_PHASE2",
                "verdict": "FAIL",
                "mode": "DEMO_BASELINE",
                "reviewer": "测试员",
                "notes": "阶段2",
                "stats": {"blockerCount": 1, "diffCount": "2"},
                "checksSnapshot": [
                    {
                        "fieldKey": "ContNo",
                        "fieldLabel": "保单号",
                        "xmlValue": "PYTEST_POL_PHASE2",
                        "oldPdfValue": "",
                        "newPdfValue": "",
                        "status": "XML_ONLY",
                        "note": "",
                    }
                ],
                "topDiffsSummary": ["[blocker] 保单号"],
            },
        )
        assert created.status_code == 201
        record = created.json()["data"]["record"]
        assert record["policyNo"] == "PYTEST_POL_PHASE2"
        assert record["stats"]["blockerCount"] == 1
        assert record["stats"]["diffCount"] == 2
        assert record["id"].startswith("VR-")

        listed = client.get(
            "/api/v1/verification-records",
            params={"q": "PYTEST_POL_PHASE2", "verdict": "FAIL"},
            headers=headers,
        )
        assert listed.status_code == 200
        body = listed.json()["data"]
        assert body["total"] >= 1
        assert any(item["id"] == record["id"] for item in body["records"])

        patched = client.patch(
            f"/api/v1/verification-records/{record['id']}",
            json={"verdict": "PASS", "notes": "复测通过"},
            headers=headers,
        )
        assert patched.status_code == 200
        assert patched.json()["data"]["record"]["verdict"] == "PASS"

        bad_id = client.get("/api/v1/verification-records/not-an-id", headers=headers)
        assert bad_id.status_code == 400

        deleted = client.delete(f"/api/v1/verification-records/{record['id']}", headers=headers)
        assert deleted.status_code == 200
        missing = client.get(f"/api/v1/verification-records/{record['id']}", headers=headers)
        assert missing.status_code == 404
