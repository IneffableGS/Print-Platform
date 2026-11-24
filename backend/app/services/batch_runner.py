from __future__ import annotations

import logging
import secrets
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

logger = logging.getLogger(__name__)

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.models.batch import BatchJobItemRow, BatchJobRow
from app.services.batch_pipeline import process_policy_bundle
from app.services.s3_client import S3Storage
from app.services.s3_layout import PolicyBundle, assemble_policy_bundles


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _new_id(prefix: str) -> str:
    return f"{prefix}-{secrets.token_hex(4)}"


def _resolve_scan_date_prefix(prefix_hint: str | None) -> str | None:
    if not prefix_hint:
        return None
    raw = prefix_hint.strip().strip("/")
    parts = raw.split("/")
    for marker in ("inbound", "incoming"):
        if marker in parts:
            idx = parts.index(marker)
            # inbound/old-pdf/2026/11/17 or inbound/2026/11/17
            rest = parts[idx + 1 :]
            if rest and rest[0] in {"xml", "old-pdf", "new-pdf"}:
                rest = rest[1:]
            if len(rest) >= 3 and rest[0].isdigit():
                return "/".join(rest[:3])
    if len(parts) >= 3 and parts[0].isdigit():
        return "/".join(parts[:3])
    return None


def run_batch(
    session: Session,
    storage: S3Storage,
    settings: Settings,
    *,
    trigger: str,
    prefix: str | None = None,
    session_factory: sessionmaker | None = None,
) -> BatchJobRow:
    if not storage.configured():
        raise RuntimeError("S3 未配置")

    now = _now()
    job = BatchJobRow(
        id=_new_id("BJ"),
        created_at=now,
        updated_at=now,
        started_at=now,
        trigger=trigger,
        status="RUNNING",
        s3_prefix=prefix or f"{settings.s3_prefix}inbound/",
        total_items=0,
        success_items=0,
        failed_items=0,
        error_summary="",
    )
    session.add(job)
    session.flush()

    date_prefix = _resolve_scan_date_prefix(prefix)
    if date_prefix is None:
        date_prefix = now.astimezone().strftime("%Y/%m/%d")

    artifacts = storage.list_inbound_artifacts(date_prefix)
    bundles = assemble_policy_bundles(artifacts)

    items: list[tuple[BatchJobItemRow, PolicyBundle]] = []
    for bundle in bundles:
        item = BatchJobItemRow(
            id=_new_id("BI"),
            job_id=job.id,
            policy_no=bundle.policy_no,
            status="PENDING",
            s3_uri=(
                f"inbound://{bundle.yyyy}/{bundle.mm}/{bundle.dd}/{bundle.policy_no}"
            ),
            xml_key=bundle.xml_key or "",
            old_pdf_key=bundle.old_pdf_key,
            new_pdf_key=bundle.new_pdf_key,
            created_at=now,
            updated_at=now,
        )
        session.add(item)
        items.append((item, bundle))
    job.total_items = len(items)
    session.flush()
    session.commit()

    factory = session_factory
    job_id = job.id

    def _run_one(item_id: str, bundle: PolicyBundle) -> str:
        if factory is None:
            return process_policy_bundle(
                storage=storage,
                settings=settings,
                session=session,
                job_id=job_id,
                item_id=item_id,
                bundle=bundle,
            )
        with factory() as worker_session:
            status = process_policy_bundle(
                storage=storage,
                settings=settings,
                session=worker_session,
                job_id=job_id,
                item_id=item_id,
                bundle=bundle,
            )
            worker_session.commit()
            return status

    if factory is None or settings.batch_concurrency <= 1 or len(items) <= 1:
        for item, bundle in items:
            _run_one(item.id, bundle)
    else:
        with ThreadPoolExecutor(max_workers=settings.batch_concurrency) as pool:
            futures = [pool.submit(_run_one, item.id, bundle) for item, bundle in items]
            for future in as_completed(futures):
                future.result()

    session.expire_all()
    job = session.get(BatchJobRow, job_id)
    assert job is not None
    refreshed = list(
        session.scalars(select(BatchJobItemRow).where(BatchJobItemRow.job_id == job.id)).all()
    )
    success = sum(1 for row in refreshed if row.status == "SUCCESS")
    failed = sum(1 for row in refreshed if row.status == "FAILED")
    job.success_items = success
    job.failed_items = failed
    job.total_items = len(refreshed)
    if failed == 0:
        job.status = "SUCCESS"
    elif success == 0 and failed > 0:
        job.status = "FAILED"
    elif failed > 0 and success > 0:
        job.status = "PARTIAL"
    else:
        job.status = "SUCCESS"
    job.finished_at = _now()
    job.updated_at = job.finished_at
    try:
        from app.services.alert_notify import notify_batch_job_finished

        notify_batch_job_finished(session, settings, job, refreshed)
    except Exception:  # noqa: BLE001
        logger.warning("batch alert notify skipped", exc_info=True)
    session.commit()
    return job


def ensure_tmp_dir(settings: Settings) -> Path:
    root = Path(settings.batch_tmp_dir) if settings.batch_tmp_dir else Path(".data") / "batch-tmp"
    root.mkdir(parents=True, exist_ok=True)
    return root
