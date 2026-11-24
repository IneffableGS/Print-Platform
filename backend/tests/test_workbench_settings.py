from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def test_settings_roundtrip_and_rejects_unknown_field(tmp_path):
    app = create_app(
        Settings(
            database_url=f"sqlite+pysqlite:///{tmp_path / 'settings.db'}",
            static_dir=str(tmp_path / "missing-dist"),
            batch_schedule_enabled=False,
            batch_cron="15 9 * * *",
        )
    )
    with TestClient(app) as client:
        loaded = client.get("/api/v1/workbench-settings")
        assert loaded.status_code == 200
        body = loaded.json()["data"]["settings"]
        assert body["scheduleEnabled"] is False
        assert body["scheduleTime"] == "09:15"
        assert "ContNo" in body["focusFields"]

        saved = client.put(
            "/api/v1/workbench-settings",
            json={
                "focusFields": ["ContNo", "AppntName"],
                "scheduleEnabled": False,
                "scheduleTime": "18:30",
                "scanPrefix": "ppf/new/2026/11/19",
            },
        )
        assert saved.status_code == 200
        stored = saved.json()["data"]["settings"]
        assert stored["focusFields"] == ["ContNo", "AppntName"]
        assert stored["scheduleTime"] == "18:30"
        assert stored["scheduleCron"] == "30 18 * * *"
        assert stored["scanPrefix"] == "ppf/new/2026/11/19"

        again = client.get("/api/v1/workbench-settings")
        assert again.json()["data"]["settings"]["focusFields"] == ["ContNo", "AppntName"]

        rejected = client.put(
            "/api/v1/workbench-settings",
            json={"focusFields": ["NotAField"]},
        )
        assert rejected.status_code == 400
