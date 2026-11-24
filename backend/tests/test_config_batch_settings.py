from app.core.config import Settings


def test_batch_and_s3_settings_defaults():
    s = Settings(database_url="sqlite+pysqlite:///:memory:")
    assert s.s3_prefix == "print-verify/"
    assert s.batch_cron == "0 8 * * *"
    assert s.batch_timezone == "Asia/Shanghai"
    assert s.batch_concurrency == 2
    assert s.batch_schedule_enabled is False
    assert s.batch_item_stale_minutes == 120
    assert s.s3_force_path_style is True
    assert s.s3_new_pdf_root == "ppf/new/"
    assert s.s3_old_pdf_root == "ppf/old/"
    assert s.old_contract_dir.replace("\\", "/").endswith("oldContracts")
