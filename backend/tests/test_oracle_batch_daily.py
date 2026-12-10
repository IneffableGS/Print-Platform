from datetime import datetime, timedelta, timezone
import os
from time import monotonic, sleep
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import Settings
from app.main import create_app
from app.models.batch import BatchJobRow
from app.services.batch_scheduler import build_daily_interval_trigger
from app.services.oracle_client import FakeOraclePolicyProvider
from app.services.s3_client import DiskS3Storage, FakeS3Storage, collect_qingcloud_date_pdfs


def test_daily_listing_includes_late_uploads_and_ignores_future_hours():
    storage = FakeS3Storage()
    storage.put("ppf/new/2026/12/10/00/P-0001.pdf", b"first")
    storage.put("ppf/new/12/10/09/P0002.pdf", b"future")
    storage.put("ppf/new/2026/12/09/08/P0003.pdf", b"yesterday")
    now = datetime(2026, 12, 10, 8, tzinfo=ZoneInfo("Asia/Shanghai"))

    def scan(cutoff):
        artifacts, _, _, _ = collect_qingcloud_date_pdfs(
            storage, "ppf/new/", target_yyyy="2026", target_mm="12", target_dd="10",
            cutoff=cutoff,
        )
        return {artifact.policy_no for artifact in artifacts}

    assert scan(now) == {"P-0001"}
    storage.put("ppf/new/12/10/01/P0004.PDF", b"late")
    assert scan(now.replace(hour=9)) == {"P-0001", "P0002", "P0004"}


def test_month_hour_layout_uses_object_timestamp_to_distinguish_days(tmp_path):
    storage = DiskS3Storage(tmp_path)
    cutoff = datetime(2026, 12, 10, 9, 30, tzinfo=ZoneInfo("Asia/Shanghai"))
    for filename, modified in (
        ("P0001.pdf", cutoff - timedelta(hours=1)),
        ("P0002.pdf", cutoff - timedelta(days=1)),
        ("P0003.pdf", cutoff + timedelta(minutes=1)),
    ):
        key = f"ppf/new/2026/12/08/{filename}"
        storage.put(key, b"pdf")
        os.utime(tmp_path / key, (modified.timestamp(), modified.timestamp()))
    artifacts, _, _, _ = collect_qingcloud_date_pdfs(
        storage, "ppf/new/", target_yyyy="2026", target_mm="12", target_dd="10",
        cutoff=cutoff, date_layout="year_month_hour",
    )
    assert [(a.policy_no, a.date_parts, a.hh) for a in artifacts] == [("P0001", ("2026", "12", "10"), "08")]


def test_yearless_day_paths_exclude_previous_year_objects(tmp_path):
    storage = DiskS3Storage(tmp_path)
    cutoff = datetime(2026, 12, 10, 9, 30, tzinfo=ZoneInfo("Asia/Shanghai"))
    for policy, modified in (("P0001", cutoff), ("P0002", cutoff.replace(year=2025))):
        key = f"ppf/new/12/10/08/{policy}.pdf"
        storage.put(key, b"pdf")
        os.utime(tmp_path / key, (modified.timestamp(), modified.timestamp()))
    artifacts, _, _, _ = collect_qingcloud_date_pdfs(
        storage, "ppf/new/", target_yyyy="2026", target_mm="12", target_dd="10", cutoff=cutoff,
    )
    assert [a.policy_no for a in artifacts] == ["P0001"]


def test_scheduler_can_coalesce_due_slots_without_skipping_the_latest():
    trigger = build_daily_interval_trigger("08:00", 60, "Asia/Shanghai")
    zone = ZoneInfo("Asia/Shanghai")
    previous = datetime(2026, 12, 10, 8, tzinfo=zone)
    now = previous.replace(hour=10, minute=2)
    assert trigger.get_next_fire_time(previous, now) == previous.replace(hour=9)


def test_scheduler_creates_and_finishes_batch_job(tmp_path):
    settings = Settings(
        database_url=f"sqlite+pysqlite:///{tmp_path / 'batch.db'}",
        batch_pipeline_mode="qingcloud_oracle", batch_schedule_enabled=True,
        bootstrap_admin_password="", file_retention_days=0,
    )
    app = create_app(settings)
    app.state.s3_storage = FakeS3Storage()
    app.state.oracle_provider = FakeOraclePolicyProvider()
    with TestClient(app):
        app.state.batch_scheduler.modify_job(
            "batch-daily", next_run_time=datetime.now(timezone.utc) + timedelta(milliseconds=50),
        )
        deadline = monotonic() + 5
        while monotonic() < deadline:
            with app.state.session_factory() as session:
                job = session.scalar(select(BatchJobRow).where(BatchJobRow.trigger == "SCHEDULE"))
                if job is not None and job.finished_at is not None:
                    assert job.status == "COMPLETED"
                    return
            sleep(0.05)
        raise AssertionError("scheduler did not finish the batch job")
