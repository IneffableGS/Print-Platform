"""Isolated child-process entry point for per-contract batch verification."""

from __future__ import annotations

import atexit
from datetime import datetime, timezone
import os
from pathlib import Path
import time
from typing import Any

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")
os.environ.setdefault("NUMEXPR_NUM_THREADS", "1")

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.main import create_engine_from_settings
from app.models.batch import BatchJobItemRow, BatchJobRow
from app.services.batch_audit import add_event, refresh_job_counts, transition_item_status
from app.services.batch_pipeline import (
    _commit_with_retry,
    _sqlite_write_guard,
    process_policy_bundle,
)
from app.services.s3_client import BotoS3Storage, DiskS3Storage, S3Storage
from app.services.s3_layout import PolicyBundle


_WORKER_ENGINE_CACHE: dict[tuple[str, int, int, int], Any] = {}


def _get_or_create_worker_engine(worker_settings: Settings) -> Any:
    """Reuse SQLAlchemy Engine across contracts handled by the same worker process."""
    key = (
        str(worker_settings.database_url),
        int(worker_settings.database_pool_size),
        int(worker_settings.database_max_overflow),
        int(worker_settings.database_pool_recycle_seconds),
    )
    cached = _WORKER_ENGINE_CACHE.get(key)
    if cached is not None:
        return cached
    eng = create_engine_from_settings(worker_settings)
    _WORKER_ENGINE_CACHE[key] = eng
    return eng


def _dispose_worker_engines() -> None:
    for eng in list(_WORKER_ENGINE_CACHE.values()):
        try:
            eng.dispose()
        except Exception:
            pass
    _WORKER_ENGINE_CACHE.clear()


atexit.register(_dispose_worker_engines)


def _rebuild_storage(settings: Settings, storage_spec: dict[str, Any]) -> S3Storage:
    kind = str(storage_spec.get("kind") or "boto").lower()
    if kind == "disk":
        return DiskS3Storage(
            Path(str(storage_spec["root_dir"])),
            prefix=str(storage_spec.get("prefix") or settings.s3_prefix),
            configured=bool(storage_spec.get("configured", True)),
        )
    return BotoS3Storage(settings)


def run_policy_bundle_in_subprocess(
    settings_data: dict[str, Any],
    storage_spec: dict[str, Any],
    job_id: str,
    item_id: str,
    bundle_data: dict[str, Any],
) -> str:
    """Execute one contract comparison inside an isolated OS worker process.

    Each worker uses a compact DB pool (pool_size=2, max_overflow=2) and disposes
    its engine on exit, preventing connection fan-out while isolating C++/OCR/PDF
    memory arenas and enabling hard OS process termination on timeout.
    """
    compact_settings = dict(settings_data)
    compact_settings["database_pool_size"] = 2
    compact_settings["database_max_overflow"] = 2
    # Allocate balanced PaddleOCR CPU threads per worker so OMP_NUM_THREADS=1 does not throttle OCR to 1 core
    if not (os.environ.get("PADDLE_OCR_CPU_THREADS") or "").strip():
        concurrency = max(1, int(compact_settings.get("batch_concurrency") or 2))
        ocr_threads = max(2, min(6, (os.cpu_count() or 4) // concurrency))
        os.environ["PADDLE_OCR_CPU_THREADS"] = str(ocr_threads)
    worker_settings = Settings(**compact_settings)
    storage = _rebuild_storage(worker_settings, storage_spec)
    bundle = PolicyBundle(**bundle_data)

    engine = _get_or_create_worker_engine(worker_settings)
    with Session(
        engine,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    ) as worker_session:
        job = worker_session.get(BatchJobRow, job_id)
        if job is not None and job.status in {"CANCELLING", "CANCELLED"}:
            with _sqlite_write_guard(worker_session):
                row = worker_session.get(BatchJobItemRow, item_id)
                if row is not None and row.status == "PENDING":
                    now = datetime.now(timezone.utc)
                    transition_item_status(row, "SKIPPED")
                    row.skip_reason = "CANCELLED"
                    row.pairing_state = "PAIRED"
                    row.error_message = "任务已取消，该合同未开始"
                    row.finished_at = now
                    row.updated_at = now
                    add_event(
                        worker_session,
                        job_id,
                        "item",
                        f"{row.policy_no} 因取消未执行",
                        item_id=item_id,
                        level="warning",
                    )
                    refresh_job_counts(worker_session, job_id)
                    _commit_with_retry(worker_session)
            return "SKIPPED"

        # Deterministic hook used only by timeout hard-kill integration tests.
        hang_pol = (os.environ.get("BATCH_TEST_HANG_POLICY") or "").strip()
        if bundle.xml_key == "__SUBPROCESS_HANG_TEST__" or (
            hang_pol and bundle.policy_no == hang_pol
        ):
            with _sqlite_write_guard(worker_session):
                row = worker_session.get(BatchJobItemRow, item_id)
                if row is not None and row.status == "PENDING":
                    now = datetime.now(timezone.utc)
                    transition_item_status(row, "RUNNING")
                    row.started_at = now
                    row.updated_at = now
                    _commit_with_retry(worker_session)
            time.sleep(60.0)

        status = process_policy_bundle(
            storage=storage,
            settings=worker_settings,
            session=worker_session,
            job_id=job_id,
            item_id=item_id,
            bundle=bundle,
        )
        _commit_with_retry(worker_session)
        return status
