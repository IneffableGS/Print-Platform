"""Isolated child-process entry point for per-contract batch verification."""

from __future__ import annotations

import atexit
from datetime import datetime, timezone
import gc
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
    _safe_rss_mb,
    _sqlite_write_guard,
    process_policy_bundle,
    read_batch_item_progress,
    write_batch_item_progress,
)
from app.services.s3_client import BotoS3Storage, DiskS3Storage, S3Storage
from app.services.s3_layout import PolicyBundle


_WORKER_ENGINE_CACHE: dict[tuple[str, int, int, int], Any] = {}

_FEATURE_FLAG_SETTINGS_TO_ENV: tuple[tuple[str, str], ...] = (
    ("pdf_compare_skip_native_dhash", "PDF_COMPARE_SKIP_NATIVE_DHASH"),
    ("pdf_compare_qr_roi_only", "PDF_COMPARE_QR_ROI_ONLY"),
    ("pdf_compare_skip_unchanged_hybrid_ocr", "PDF_COMPARE_SKIP_UNCHANGED_HYBRID_OCR"),
    ("pdf_compare_grayscale_ssim", "PDF_COMPARE_GRAYSCALE_SSIM"),
    ("pdf_compare_logical_flow", "PDF_COMPARE_LOGICAL_FLOW"),
    ("pdf_compare_vector_tsr", "PDF_COMPARE_VECTOR_TSR"),
    ("pdf_compare_visual_mode", "PDF_COMPARE_VISUAL_MODE"),
    ("pdf_compare_char_bbox", "PDF_COMPARE_CHAR_BBOX"),
    ("pdf_compare_layout_health", "PDF_COMPARE_LAYOUT_HEALTH"),
    ("pdf_compare_llm_semantic_fold", "PDF_COMPARE_LLM_SEMANTIC_FOLD"),
    ("batch_worker_rss_recycle_mb", "BATCH_WORKER_RSS_RECYCLE_MB"),
)


def _sync_worker_runtime_env(
    compact_settings: dict[str, Any],
    *,
    effective_concurrency: int,
    cpu_count: int | None = None,
) -> dict[str, str]:
    """Propagate OCR/engine settings and enforce non-oversubscribed CPU thread budgets."""
    applied: dict[str, str] = {}
    cpus = max(1, int(cpu_count) if cpu_count is not None else int(os.cpu_count() or 4))
    conc = max(1, int(effective_concurrency or 1))
    per_worker_cpus = max(1, cpus // conc)

    # 1. Propagate OCR_ENGINE_PREFERENCE from parent Settings (so .env-only configs work in spawn).
    pref = str(compact_settings.get("ocr_engine_preference") or "").strip()
    if pref and not (os.environ.get("OCR_ENGINE_PREFERENCE") or "").strip():
        os.environ["OCR_ENGINE_PREFERENCE"] = pref
        applied["OCR_ENGINE_PREFERENCE"] = pref

    # 2. Propagate Engine v3 feature flags from parent Settings into spawned child env.
    for field_name, env_name in _FEATURE_FLAG_SETTINGS_TO_ENV:
        if field_name not in compact_settings or (os.environ.get(env_name) or "").strip():
            continue
        val = compact_settings[field_name]
        if isinstance(val, bool):
            encoded = "true" if val else "false"
        elif val is not None and str(val).strip() != "":
            encoded = str(val).strip()
        else:
            continue
        os.environ[env_name] = encoded
        applied[env_name] = encoded

    # 3. Allocate balanced OCR threads per worker without letting OMP_NUM_THREADS=1 choke OCR,
    #    and clamp when multiple batch workers run concurrently so 2x4 never oversubscribes 4 cores.
    max_ocr_per_worker = max(2, min(6, per_worker_cpus))
    existing_ocr = (os.environ.get("PADDLE_OCR_CPU_THREADS") or "").strip()
    if not existing_ocr:
        os.environ["PADDLE_OCR_CPU_THREADS"] = str(max_ocr_per_worker)
        applied["PADDLE_OCR_CPU_THREADS"] = str(max_ocr_per_worker)
    elif conc > 1 and existing_ocr.isdigit() and int(existing_ocr) > max_ocr_per_worker:
        os.environ["PADDLE_OCR_CPU_THREADS"] = str(max_ocr_per_worker)
        applied["PADDLE_OCR_CPU_THREADS"] = str(max_ocr_per_worker)

    # 4. Cap internal extract/visual ThreadPoolExecutor workers per batch slot to prevent thrashing.
    worker_threads = max(1, min(4, per_worker_cpus))
    os.environ["PDF_COMPARE_WORKER_THREADS"] = str(worker_threads)
    applied["PDF_COMPARE_WORKER_THREADS"] = str(worker_threads)
    return applied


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
    progress_path_str: str = "",
    effective_concurrency: int | None = None,
) -> str:
    """Execute one contract comparison inside an isolated OS worker process.

    Each worker uses a compact DB pool (pool_size=2, max_overflow=2) and disposes
    its engine on exit, preventing connection fan-out while isolating C++/OCR/PDF
    memory arenas and enabling hard OS process termination on timeout.
    """
    compact_settings = dict(settings_data)
    compact_settings["database_pool_size"] = 2
    compact_settings["database_max_overflow"] = 2
    resolved_conc = max(
        1,
        int(effective_concurrency or compact_settings.get("batch_concurrency") or 1),
    )
    _sync_worker_runtime_env(compact_settings, effective_concurrency=resolved_conc)
    worker_settings = Settings(**compact_settings)
    storage = _rebuild_storage(worker_settings, storage_spec)
    bundle = PolicyBundle(**bundle_data)
    progress_path = Path(progress_path_str) if progress_path_str else None

    engine = _get_or_create_worker_engine(worker_settings)
    try:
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
                write_batch_item_progress(
                    progress_path,
                    stage="hang_test",
                    message="测试挂起等待中...",
                    percent=10,
                    rss_mb=_safe_rss_mb(),
                )
                time.sleep(60.0)

            status = process_policy_bundle(
                storage=storage,
                settings=worker_settings,
                session=worker_session,
                job_id=job_id,
                item_id=item_id,
                bundle=bundle,
                progress_path=progress_path,
            )
            _commit_with_retry(worker_session)
            return status
    finally:
        gc.collect()
        if progress_path is not None:
            snap = read_batch_item_progress(progress_path) or {}
            write_batch_item_progress(
                progress_path,
                stage=str(snap.get("stage") or "done"),
                message=str(snap.get("message") or ""),
                percent=int(snap.get("percent") or 100),
                old_page_count=int(snap.get("oldPageCount") or 0),
                new_page_count=int(snap.get("newPageCount") or 0),
                elapsed_sec=snap.get("elapsedSec"),
                rss_mb=_safe_rss_mb(),
            )
