import importlib.util
import os
import socket
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("startup_doctor", ROOT / "scripts" / "doctor.py")
doctor = importlib.util.module_from_spec(SPEC)
sys.modules["startup_doctor"] = doctor
SPEC.loader.exec_module(doctor)


def test_env_file_parser_strips_quotes():
    parsed = doctor.parse_env_file(
        '# comment\nexport S3_BUCKET="demo"\nS3_SECRET_ACCESS_KEY=\'super-secret-value\'\n\nNOT_A_LINE\n'
    )
    assert parsed["S3_BUCKET"] == "demo"
    assert parsed["S3_SECRET_ACCESS_KEY"] == "super-secret-value"


def test_scrub_hides_assignments_and_urls():
    text = doctor.scrub(
        'S3_SECRET_ACCESS_KEY=super-secret-value\n'
        'DATABASE_URL=postgresql://print:print@db:5432/print_platform\n'
        'MODEL_CLIENT_SEC="another-secret"\n'
    )
    assert "super-secret-value" not in text
    assert "another-secret" not in text
    assert "print@db" not in text
    assert "S3_SECRET_ACCESS_KEY=***" in text
    assert "://" in text and "***@" in text


def test_node_rules():
    blocked, need = doctor.assess_node(None, skip_build=False, dist_exists=False, profile="standalone")
    assert blocked[0].level == "blocker"
    assert need == "1"

    warned, need = doctor.assess_node(None, skip_build=False, dist_exists=True, profile="standalone")
    assert warned[0].level == "warning"
    assert need == "0"

    none, need = doctor.assess_node((22, "v22.18.0"), skip_build=False, dist_exists=False, profile="standalone")
    assert none == []
    assert need == "1"

    skipped, need = doctor.assess_node(None, skip_build=False, dist_exists=False, profile="api")
    assert skipped == []
    assert need == "0"


def test_import_failures_split_blocker_and_warning():
    findings = doctor.classify_import_lines(
        [
            "OK fastapi",
            "FAIL cv2 ImportError",
            "FAIL paddleocr ModuleNotFoundError",
            "FAIL app.main RuntimeError",
        ]
    )
    levels = [(item.level, item.message) for item in findings]
    assert any(level == "blocker" and "cv2" in message for level, message in levels)
    assert any(level == "blocker" and "app.main" in message for level, message in levels)
    assert any(level == "info" and "PaddleOCR" in message for level, message in levels)
    assert not any("fastapi" in message for _, message in levels)


def test_occupied_port_is_blocker():
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    try:
        finding = doctor.port_blocker("127.0.0.1", port)
    finally:
        sock.close()
    assert finding is not None
    assert finding.level == "blocker"
    assert str(port) in finding.message


def test_pre_report_records_keys_without_secret_values(tmp_path: Path):
    env = tmp_path / ".env"
    env.write_text('S3_SECRET_ACCESS_KEY="super-secret-value"\nS3_BUCKET=\n', encoding="utf-8")
    (tmp_path / "dist").mkdir()
    (tmp_path / "dist" / "index.html").write_text("ok", encoding="utf-8")
    code = doctor.main(
        [
            "pre",
            "--root",
            str(tmp_path),
            "--port",
            "0",
            "--host",
            "127.0.0.1",
            "--profile",
            "api",
        ]
    )
    # 端口 0 由系统分配，绑定应成功。
    assert code == 0
    report = (tmp_path / ".data" / "diagnostics" / "latest.txt").read_text(encoding="utf-8")
    assert "super-secret-value" not in report
    assert "S3_SECRET_ACCESS_KEY：已填写" in report
    if not os.environ.get("S3_BUCKET", "").strip():
        assert "S3_BUCKET：未填写" in report
    assert "结论：可启动" in report
    stamped = list((tmp_path / ".data" / "diagnostics").glob("startup-*.txt"))
    assert len(stamped) == 1
    assert "super-secret-value" not in stamped[0].read_text(encoding="utf-8")


def test_append_redacts_log_and_blocks_only_when_asked(tmp_path: Path):
    (tmp_path / ".env").write_text("S3_SECRET_ACCESS_KEY=super-secret-value\n", encoding="utf-8")
    log = tmp_path / "pip.log"
    log.write_text("download failed S3_SECRET_ACCESS_KEY=super-secret-value\n", encoding="utf-8")
    warning = doctor.main(
        [
            "append",
            "--root",
            str(tmp_path),
            "--title",
            "安装 OCR",
            "--exit-code",
            "1",
            "--severity",
            "warning",
            "--log-file",
            str(log),
        ]
    )
    assert warning == 0
    report = (tmp_path / ".data" / "diagnostics" / "latest.txt").read_text(encoding="utf-8")
    assert "super-secret-value" not in report
    assert "安装 OCR 失败" in report
    assert "结论：可启动" in report

    blocked = doctor.main(
        [
            "append",
            "--root",
            str(tmp_path),
            "--title",
            "安装核心依赖",
            "--exit-code",
            "1",
            "--severity",
            "blocker",
            "--log-file",
            str(log),
        ]
    )
    assert blocked == 1
    blocked_report = (tmp_path / ".data" / "diagnostics" / "latest.txt").read_text(encoding="utf-8")
    assert "super-secret-value" not in blocked_report
    assert "结论：已中止" in blocked_report
