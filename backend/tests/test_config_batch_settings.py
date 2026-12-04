from app.core.config import Settings
from app.main import create_engine_from_settings


def test_mysql_is_default_database_and_process_pool_is_default_executor(monkeypatch):
    for key in (
        "DATABASE_URL",
        "DATABASE_POOL_SIZE",
        "DATABASE_MAX_OVERFLOW",
        "DATABASE_POOL_RECYCLE_SECONDS",
        "BATCH_EXECUTOR_MODE",
        "BATCH_WORKER_MAX_TASKS_PER_CHILD",
        "BATCH_ITEM_TIMEOUT_SECONDS",
    ):
        monkeypatch.delenv(key, raising=False)
    s = Settings()
    assert s.database_url.startswith("mysql+pymysql://")
    assert "charset=utf8mb4" in s.database_url
    assert s.batch_executor_mode == "process"
    assert s.batch_worker_max_tasks_per_child == 8
    assert s.batch_item_timeout_seconds == 300

    mysql_engine = create_engine_from_settings(s)
    try:
        assert mysql_engine.dialect.name == "mysql"
        assert mysql_engine.pool.size() == 10
    finally:
        mysql_engine.dispose()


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
    assert s.s3_prefix == "pdf-verify/"
    assert s.batch_cron == "0 8 * * *"
    assert s.batch_timezone == "Asia/Shanghai"
    assert s.batch_concurrency == 2
    assert s.batch_schedule_enabled is False
    assert s.batch_item_stale_minutes == 120
    assert s.s3_force_path_style is True
    assert s.s3_new_pdf_root == "pdf/"
    assert s.s3_old_pdf_root == "pdf/old/"
    assert s.old_contract_dir.replace("\\", "/") == "/tmp/pdf"
    assert s.batch_pipeline_mode == "qingcloud_oracle"
    assert s.oracle_host == "10.0.15.115"
    assert s.oracle_port == 1521
    assert s.oracle_service_name == "dev4"
    assert s.oracle_schema == "PUBDATA"
    assert s.oracle_table == "PUB_EMAIL_SEND"
    assert s.oracle_policy_no_column == "BUSINESS_NO"
    assert s.oracle_edor_url_column == "EDOR_URL"
    assert s.oracle_user == ""
    assert s.oracle_password == ""
