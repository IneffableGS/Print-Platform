from app.core.config import Settings


def test_batch_and_s3_settings_defaults(monkeypatch):
    for key in (
        "S3_PREFIX",
        "S3_NEW_PDF_ROOT",
        "S3_OLD_PDF_ROOT",
        "OLD_CONTRACT_DIR",
        "BATCH_CRON",
        "BATCH_TIMEZONE",
        "BATCH_CONCURRENCY",
        "BATCH_SCHEDULE_ENABLED",
        "BATCH_ITEM_STALE_MINUTES",
        "S3_FORCE_PATH_STYLE",
    ):
        monkeypatch.delenv(key, raising=False)
    s = Settings(database_url="sqlite+pysqlite:///:memory:")
    assert s.s3_prefix == "print-verify/"
    assert s.batch_cron == "0 8 * * *"
    assert s.batch_timezone == "Asia/Shanghai"
    assert s.batch_concurrency == 2
    assert s.batch_schedule_enabled is False
    assert s.batch_item_stale_minutes == 120
    assert s.s3_force_path_style is True
    assert s.s3_new_pdf_root == "pdf/"
    assert s.s3_old_pdf_root == "pdf/old/"
    assert s.old_contract_dir.replace("\\", "/") == "/tmp/pdf"
