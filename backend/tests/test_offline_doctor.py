import json
import subprocess
import sys
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pymupdf
import pytest

from app.core.config import Settings
from app.services.oracle_client import OracleDBPolicyProvider
from app.services.s3_client import FakeS3Storage


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import doctor  # noqa: E402


def test_diagnose_oracle_login_reports_thick_mode_hint(monkeypatch, capsys):
    import doctor_diagnose

    oracledb = pytest.importorskip("oracledb")
    settings = Settings(oracle_user="reader", oracle_password="test-password")
    provider = OracleDBPolicyProvider(settings)

    def connect(**kwargs):
        raise oracledb.OperationalError("DPY-6005: test-connection-id\nDPY-3010: unsupported")

    monkeypatch.setattr(oracledb, "connect", connect)
    monkeypatch.setattr(oracledb, "is_thin_mode", lambda: True)
    monkeypatch.setattr(doctor_diagnose, "_network", lambda *args, **kwargs: None)

    report = doctor_diagnose.Report()
    doctor_diagnose._oracle(report, provider, settings, None, None)

    output = capsys.readouterr().out
    assert report.failed
    assert "FAIL oracle.login DPY-3010" in output
    assert "ORACLE_CLIENT_MODE=thick" in output
    assert "test-connection-id" not in output
    assert "test-password" not in output


def test_diagnose_oracle_login_reports_actual_connection_mode(monkeypatch, capsys):
    import doctor_diagnose

    oracledb = pytest.importorskip("oracledb")
    settings = Settings(
        oracle_user="reader", oracle_password="test-password", oracle_client_mode="thick",
    )
    provider = OracleDBPolicyProvider(settings)
    connection = Mock(thin=False)
    monkeypatch.setattr(oracledb, "connect", Mock(return_value=connection))
    monkeypatch.setattr(oracledb, "is_thin_mode", lambda: False)
    monkeypatch.setattr(doctor_diagnose, "_network", lambda *args, **kwargs: None)

    report = doctor_diagnose.Report()
    doctor_diagnose._oracle(report, provider, settings, None, None)

    output = capsys.readouterr().out
    assert not report.failed
    assert "PASS oracle.login read-only SELECT succeeded (mode=thick)" in output
    assert "PASS oracle.table" in output


def test_diagnose_service_is_read_only_and_reports_scheduler(monkeypatch, capsys):
    requests = []

    class HealthHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            requests.append(self.path)
            body = json.dumps({"data": {"ok": True, "batchScheduler": {
                "scheduleEnabled": True,
                "schedulerRunning": False,
                "lastFailureCode": "private-token",
            }}}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), HealthHandler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            status = doctor.main([
                "diagnose", "--check", "service", "--api-url",
                f"http://127.0.0.1:{server.server_port}",
            ])
        finally:
            server.shutdown()
            thread.join()

    assert status == 1
    assert requests == ["/api/v1/health"]
    report = capsys.readouterr().out
    assert "PASS service.application" in report
    assert "FAIL service.scheduler" in report
    assert "private-token" not in report


def test_diagnose_local_subprocess_has_no_network_probes(tmp_path):
    env_file = tmp_path / "offline.env"
    env_file.write_text("ORACLE_PASSWORD=private-secret\n", encoding="utf-8")
    completed = subprocess.run([
        sys.executable, str(ROOT / "scripts" / "doctor.py"), "diagnose",
        "--env-file", str(env_file),
    ], check=False, capture_output=True, text=True, encoding="utf-8")
    assert completed.returncode in (0, 1), completed.stderr
    assert "local.python" in completed.stdout
    assert "SKIP qingcloud" in completed.stdout
    assert "SKIP oracle" in completed.stdout
    assert "SKIP mysql" in completed.stdout
    assert "private-secret" not in completed.stdout + completed.stderr
    assert list(tmp_path.iterdir()) == [env_file]


def test_diagnose_qingcloud_runs_signed_list(monkeypatch, tmp_path, capsys):
    import doctor_diagnose
    from app.services import s3_client

    storage = FakeS3Storage()
    prefixes = []

    def test_connection(prefix):
        prefixes.append(prefix)
        return {"ok": True}

    monkeypatch.setattr(storage, "test_connection", test_connection, raising=False)
    monkeypatch.setattr(s3_client, "build_s3_storage", lambda _: storage)
    monkeypatch.setattr(doctor_diagnose, "_network", lambda *args, **kwargs: None)
    monkeypatch.setenv("S3_ENDPOINT_URL", "https://s3.example.invalid")
    monkeypatch.setenv("S3_BUCKET", "test-bucket")
    monkeypatch.setenv("S3_ACCESS_KEY_ID", "test-key")
    monkeypatch.setenv("S3_SECRET_ACCESS_KEY", "test-secret")
    monkeypatch.setenv("S3_QINGCLOUD_SCAN_ROOT", "test/new/")
    env_file = tmp_path / "offline.env"
    env_file.touch()

    status = doctor.main(["diagnose", "--check", "qingcloud", "--env-file", str(env_file)])

    report = capsys.readouterr().out
    assert status == 0, report
    assert prefixes == ["test/new/"]
    assert "PASS qingcloud.signed-list" in report


def test_diagnose_policy_uses_anonymous_files_and_real_engine(monkeypatch, tmp_path, capsys):
    from app.services import oracle_client, s3_client

    policy_no = "PRIVATE-POLICY-01"
    source_key = f"test/new/12/10/03/{policy_no}.pdf"
    private_url = "https://example.invalid/protected?token=secret"
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((60, 60), "Private synthetic PDF content for offline tests")
        pdf = doc.tobytes()
    storage = FakeS3Storage()
    storage.put(source_key, pdf, last_modified=datetime(2026, 12, 10, tzinfo=timezone.utc))
    destinations = []
    download = storage.download

    def download_baseline(key, dest):
        destinations.append(dest)
        download(key, dest)

    def download_target(url, dest, **_):
        assert url == private_url
        destinations.append(dest)
        dest.write_bytes(pdf)

    monkeypatch.setattr(storage, "download", download_baseline)
    monkeypatch.setattr(s3_client, "build_s3_storage", lambda _: storage)
    monkeypatch.setattr(oracle_client, "build_oracle_provider", lambda _: SimpleNamespace(
        lookup_policies=lambda policies: {
            policy_no: SimpleNamespace(status="FOUND", edor_url=private_url, matched_row_count=1)
        } if policies == [policy_no] else {},
    ))
    from app.services import pdf_downloader
    monkeypatch.setattr(pdf_downloader, "download_pdf_from_url", download_target)

    policy_file = tmp_path / "policy.txt"
    policy_file.write_text(policy_no, encoding="utf-8")
    env_file = tmp_path / "offline.env"
    env_file.write_text("S3_QINGCLOUD_SCAN_ROOT=test/new/\n", encoding="utf-8")
    status = doctor.main([
        "diagnose", "--check", "policy", "--date", "2026-12-10",
        "--policy-file", str(policy_file), "--env-file", str(env_file),
    ])
    captured = capsys.readouterr()
    assert status == 0, captured.out
    assert "PASS policy.compare" in captured.out
    assert "oldPages=1 newPages=1" in captured.out
    assert all(value not in captured.out + captured.err for value in (
        policy_no, source_key, private_url, "Private synthetic PDF content",
    ))
    assert [dest.name for dest in destinations] == ["baseline.pdf", "target.pdf"]
    assert not any(dest.exists() or dest.parent.exists() for dest in destinations)
