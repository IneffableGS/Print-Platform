from __future__ import annotations

import hashlib
import json
import logging
import shutil
import threading
import time
import traceback
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from sqlalchemy import delete, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.batch import BatchJobFindingRow, BatchJobItemRow, BatchJobRow
from app.models.pdf_compare import PdfCompareTaskRow
from app.services.batch_audit import (
    add_event,
    apply_finding_counts,
    refresh_job_counts,
    transition_item_status,
    write_findings,
)
from app.services.batch_verify import build_verification_payload_from_files
from app.services.evidence_crop import crop_record_evidence
from app.services.ignore_rules import get_active_ignore_rules
from app.services.records import create_record, normalize_create, update_record_evidence
from app.services.s3_client import S3Storage
from app.services.s3_layout import (
    ARCHIVE_NEW_PDF,
    ARCHIVE_OLD_PDF,
    PolicyBundle,
    build_stage_prefix,
    build_work_prefix,
)

logger = logging.getLogger(__name__)
_SQLITE_WRITE_LOCK = threading.RLock()


def _is_sqlite(session: Session) -> bool:
    try:
        bind = session.get_bind()
        return bind is not None and bind.dialect.name == "sqlite"
    except Exception:
        return False


@contextmanager
def _sqlite_write_guard(session: Session) -> Iterator[None]:
    """Serialize SQLite write transactions across batch worker threads to prevent DEFERRED->WRITE deadlocks."""
    if _is_sqlite(session):
        with _SQLITE_WRITE_LOCK:
            yield
    else:
        yield


def _commit_with_retry(session: Session, *, max_attempts: int = 6) -> None:
    delay = 0.05
    for attempt in range(max_attempts):
        try:
            with _sqlite_write_guard(session):
                session.commit()
            return
        except OperationalError as exc:
            msg = str(exc).lower()
            if ("locked" in msg or "busy" in msg) and attempt + 1 < max_attempts:
                time.sleep(delay)
                delay = min(0.8, delay * 2)
                continue
            raise


def _job_status_fresh(session: Session, job_id: str) -> str:
    """Bypass SQLAlchemy identity-map cache to read committed job status (e.g. CANCELLING)."""
    session.expire_all()
    status = session.scalar(select(BatchJobRow.status).where(BatchJobRow.id == job_id))
    return str(status or "")


def _restore_work_objects_on_cancel(
    storage: S3Storage,
    *,
    work_new_key: str,
    orig_new_key: str,
    old_is_s3: bool,
    work_old_key: str,
    orig_old_key: str,
) -> None:
    """Best-effort rollback of S3 work/ objects back to inbound keys when cancelled mid-flight."""
    try:
        if work_new_key and orig_new_key and work_new_key != orig_new_key and storage.exists(work_new_key):
            storage.move_object(work_new_key, orig_new_key)
    except Exception:
        logger.warning("cancel rollback failed for new key %s", work_new_key, exc_info=True)
    try:
        if old_is_s3 and work_old_key and orig_old_key and work_old_key != orig_old_key and storage.exists(work_old_key):
            storage.move_object(work_old_key, orig_old_key)
    except Exception:
        logger.warning("cancel rollback failed for old key %s", work_old_key, exc_info=True)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _sha256_file(path: Path) -> str:
    if not path.is_file():
        return ""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _tmp_root(settings: Settings) -> Path:
    if settings.batch_tmp_dir:
        return Path(settings.batch_tmp_dir)
    return Path(".data") / "batch-tmp"


def _move_local_staged(
    root: Path,
    src: Path,
    stage: str,
    yyyy: str,
    mm: str,
    dd: str,
    policy_no: str,
    filename: str,
) -> Path | None:
    """Move a drop-folder or failed-stage PDF into {root}/{done|failed}/.../{filename}."""
    root = root.resolve()
    if not src.is_file():
        return None
    src_resolved = src.resolve()
    failed_root = (root / "failed").resolve()
    in_drop = src_resolved.parent == root
    in_failed = src_resolved.is_relative_to(failed_root)
    if not in_drop and not in_failed:
        return None
    dest_dir = root / stage / yyyy / mm / dd / policy_no
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / filename
    if src_resolved == dest.resolve():
        return dest
    if dest.exists():
        dest.unlink()
    shutil.move(str(src_resolved), str(dest))
    return dest


def _move_local_old(
    settings: Settings,
    src: Path,
    stage: str,
    yyyy: str,
    mm: str,
    dd: str,
    policy_no: str,
) -> Path | None:
    """Move a drop-folder PDF into old-contracts/{done|failed}/.../old-platform.pdf."""
    return _move_local_staged(
        Path(settings.old_contract_dir),
        src,
        stage,
        yyyy,
        mm,
        dd,
        policy_no,
        ARCHIVE_OLD_PDF,
    )


def _persist_compare_task(
    session: Session,
    *,
    compare_result: dict,
    old_name: str,
    new_name: str,
    old_size: int,
    new_size: int,
    old_path: str,
    new_path: str,
    old_sha256: str,
    new_sha256: str,
) -> PdfCompareTaskRow:
    task_id = str(compare_result["id"])
    now = _now()
    row = PdfCompareTaskRow(
        id=task_id,
        created_at=now,
        updated_at=now,
        finished_at=now,
        status=str(compare_result.get("status") or "succeeded"),
        verdict=str(compare_result.get("verdict") or "无法判定"),
        old_file_name=(old_name or ARCHIVE_OLD_PDF)[:300],
        new_file_name=(new_name or ARCHIVE_NEW_PDF)[:300],
        old_size=old_size,
        new_size=new_size,
        old_sha256=old_sha256,
        new_sha256=new_sha256,
        old_path=old_path[:1024],
        new_path=new_path[:1024],
        error_message="",
        result_json=compare_result,
        reviews_json={},
    )
    session.add(row)
    session.flush()
    return row


def process_policy_bundle(
    *,
    storage: S3Storage,
    settings: Settings,
    session: Session,
    job_id: str,
    item_id: str,
    bundle: PolicyBundle,
) -> str:
    """Process one ready policy bundle. Returns SUCCESS, FAILED, or SKIPPED."""
    with _sqlite_write_guard(session):
        item = session.get(BatchJobItemRow, item_id)
        if item is None:
            raise ValueError(f"missing batch item {item_id}")

        live_status = _job_status_fresh(session, job_id)
        item = session.get(BatchJobItemRow, item_id)
        assert item is not None
        if live_status in {"CANCELLING", "CANCELLED"}:
            transition_item_status(item, "SKIPPED")
            item.skip_reason = "CANCELLED"
            item.pairing_state = "PAIRED"
            item.error_message = "任务已取消，该合同未开始"
            item.finished_at = _now()
            item.updated_at = item.finished_at
            add_event(
                session,
                job_id,
                "item",
                f"{bundle.policy_no} 因取消未执行",
                item_id=item_id,
                level="warning",
            )
            refresh_job_counts(session, job_id)
            _commit_with_retry(session)
            return "SKIPPED"

        old_is_s3 = getattr(bundle, "old_source_kind", "LOCAL") == "S3"
        old_source = Path(bundle.old_pdf_key)
        transition_item_status(item, "RUNNING")
        item.started_at = _now()
        item.updated_at = item.started_at
        item.xml_key = ""
        item.old_source_kind = "S3" if old_is_s3 else "LOCAL"
        item.pairing_state = "PAIRED"
        item.old_pdf_key = bundle.old_pdf_key
        item.new_pdf_key = bundle.new_pdf_key
        # Remove any prior findings if this item is being resumed/re-run.
        session.execute(delete(BatchJobFindingRow).where(BatchJobFindingRow.item_id == item_id))
        add_event(session, job_id, "item", f"{bundle.policy_no} 开始比对", item_id=item_id)
        refresh_job_counts(session, job_id)
        _commit_with_retry(session)

    yyyy, mm, dd = bundle.date_parts
    work_key = build_work_prefix(settings.s3_prefix, job_id, bundle.policy_no)
    done_key = build_stage_prefix(settings.s3_prefix, "done", yyyy, mm, dd, bundle.policy_no)
    failed_key = build_stage_prefix(settings.s3_prefix, "failed", yyyy, mm, dd, bundle.policy_no)
    work_dir = _tmp_root(settings) / item_id / bundle.policy_no
    work_dir.mkdir(parents=True, exist_ok=True)
    work_old_key = ""
    work_new_key = ""

    try:
        old_path = work_dir / ARCHIVE_OLD_PDF
        new_path = work_dir / ARCHIVE_NEW_PDF
        if old_is_s3:
            work_old_key = f"{work_key}{ARCHIVE_OLD_PDF}"
            if bundle.old_pdf_key != work_old_key:
                storage.move_object(bundle.old_pdf_key, work_old_key)
            storage.download(work_old_key, old_path)
        else:
            if not old_source.is_file():
                raise FileNotFoundError(f"本地旧合同不存在：{old_source}")
            shutil.copyfile(old_source, old_path)

        work_new_key = f"{work_key}{ARCHIVE_NEW_PDF}"
        if bundle.new_pdf_key != work_new_key:
            storage.move_object(bundle.new_pdf_key, work_new_key)
        storage.download(work_new_key, new_path)

        # Persist work keys and release DB write lock BEFORE long CPU/PDF comparison.
        with _sqlite_write_guard(session):
            live_status = _job_status_fresh(session, job_id)
            item = session.get(BatchJobItemRow, item_id)
            assert item is not None
            if live_status in {"CANCELLING", "CANCELLED"}:
                _restore_work_objects_on_cancel(
                    storage,
                    work_new_key=work_new_key,
                    orig_new_key=bundle.new_pdf_key,
                    old_is_s3=old_is_s3,
                    work_old_key=work_old_key,
                    orig_old_key=bundle.old_pdf_key,
                )
                transition_item_status(item, "SKIPPED")
                item.skip_reason = "CANCELLED"
                item.pairing_state = "PAIRED"
                item.old_pdf_key = bundle.old_pdf_key
                item.new_pdf_key = bundle.new_pdf_key
                item.error_message = "任务已取消，比对未完成"
                item.finished_at = _now()
                item.updated_at = item.finished_at
                add_event(
                    session,
                    job_id,
                    "item",
                    f"{bundle.policy_no} 因取消中止比对",
                    item_id=item_id,
                    level="warning",
                )
                refresh_job_counts(session, job_id)
                _commit_with_retry(session)
                return "SKIPPED"
            if old_is_s3:
                item.old_pdf_key = work_old_key
            item.s3_uri = work_key
            item.new_pdf_key = work_new_key
            old_pdf_name_snap = item.old_pdf_name or ARCHIVE_OLD_PDF
            new_pdf_name_snap = item.new_pdf_name or ARCHIVE_NEW_PDF
            from app.services.workbench_settings import get_focus_fields

            focus_fields = get_focus_fields(session, settings)
            active_rules = get_active_ignore_rules(session)
            _commit_with_retry(session)

        heatmap_root = Path(settings.pdf_compare_dir) if settings.pdf_compare_dir else None
        payload = build_verification_payload_from_files(
            policy_no=bundle.policy_no,
            xml_path=None,
            old_pdf_path=old_path,
            new_pdf_path=new_path,
            batch_item_id=item_id,
            focus_fields=focus_fields,
            heatmap_root=heatmap_root,
            ignore_rules=active_rules,
        )
        old_sha256 = _sha256_file(old_path) if old_path.is_file() else ""
        new_sha256 = _sha256_file(new_path) if new_path.is_file() else ""
        old_size = old_path.stat().st_size if old_path.is_file() else 0
        new_size = new_path.stat().st_size if new_path.is_file() else 0

        # Persist comparison task + record first, then crop evidence outside DB write lock.
        with _sqlite_write_guard(session):
            item = session.get(BatchJobItemRow, item_id)
            assert item is not None
            item.old_sha256 = old_sha256
            item.new_sha256 = new_sha256
            compare_row_id: str | None = None
            compare_result = payload.get("compareResult")
            if isinstance(compare_result, dict) and compare_result.get("id"):
                compare_row = _persist_compare_task(
                    session,
                    compare_result=compare_result,
                    old_name=old_pdf_name_snap,
                    new_name=new_pdf_name_snap,
                    old_size=old_size,
                    new_size=new_size,
                    old_path=str(old_source),
                    new_path=item.new_pdf_key,
                    old_sha256=old_sha256,
                    new_sha256=new_sha256,
                )
                compare_row_id = compare_row.id
                item.compare_task_id = compare_row_id

            item.mode = payload["mode"]
            item.contract_name = str(
                payload.get("contractName") or payload.get("productName") or old_pdf_name_snap or bundle.policy_no
            )[:200]
            item.contract_version = str(payload.get("contractVersion") or "")[:120]
            item.old_page_count = int(payload.get("oldPdfPageCount") or 0)
            item.new_page_count = int(payload.get("newPdfPageCount") or 0)

            record = create_record(session, normalize_create(payload))
            _commit_with_retry(session)

        # Crop evidence images outside DB write lock to avoid blocking sibling workers.
        updated_checks, updated_diffs, _ = crop_record_evidence(
            settings,
            record_id=record["id"],
            old_pdf=old_path,
            new_pdf=new_path,
            checks_snapshot=record.get("checksSnapshot"),
            compare_diffs=record.get("compareDiffsSnapshot"),
        )

        with _sqlite_write_guard(session):
            updated_rec = update_record_evidence(
                session,
                record["id"],
                checks_snapshot=updated_checks,
                compare_diffs_snapshot=updated_diffs,
            )
            if updated_rec is not None:
                record = updated_rec
            item = session.get(BatchJobItemRow, item_id)
            assert item is not None
            item.verification_record_id = record["id"]
            item.outcome = str(record.get("verdict") or "")
            findings = write_findings(
                session,
                job_id=job_id,
                item_id=item_id,
                verification_record_id=record["id"],
                checks=record.get("checksSnapshot"),
                compare_diffs=record.get("compareDiffsSnapshot") or payload.get("compareDiffs"),
            )
            apply_finding_counts(item, findings)
            _commit_with_retry(session)

        # Archive files outside DB write lock.
        result_bytes = json.dumps(record, ensure_ascii=False, indent=2).encode("utf-8")
        archived_local: Path | None = None
        if not old_is_s3:
            archived_local = _move_local_old(settings, old_source, "done", yyyy, mm, dd, bundle.policy_no)
            if archived_local is not None:
                (archived_local.parent / "result.json").write_bytes(result_bytes)
        storage.move_dir(work_key, done_key)
        storage.upload_bytes(f"{done_key}result.json", result_bytes, "application/json")

        with _sqlite_write_guard(session):
            item = session.get(BatchJobItemRow, item_id)
            assert item is not None
            compare_row = session.get(PdfCompareTaskRow, compare_row_id) if compare_row_id else None
            if archived_local is not None:
                item.old_pdf_key = str(archived_local)
                if compare_row is not None:
                    compare_row.old_path = str(archived_local)
            item.new_pdf_key = f"{done_key}{ARCHIVE_NEW_PDF}"
            if old_is_s3:
                item.old_pdf_key = f"{done_key}{ARCHIVE_OLD_PDF}"
                if compare_row is not None:
                    compare_row.old_path = item.old_pdf_key
            if compare_row is not None:
                compare_row.new_path = item.new_pdf_key

            transition_item_status(item, "SUCCESS")
            item.error_message = ""
            item.finished_at = _now()
            item.updated_at = item.finished_at
            if item.started_at is not None:
                item.duration_ms = max(
                    0, int((_as_utc(item.finished_at) - _as_utc(item.started_at)).total_seconds() * 1000)
                )
            add_event(
                session,
                job_id,
                "item",
                f"{bundle.policy_no} 比对完成（{item.outcome or '—'}），差异 {item.diff_count} 条，问题 {item.issue_count} 条",
                item_id=item_id,
            )
            refresh_job_counts(session, job_id)
            _commit_with_retry(session)
        return "SUCCESS"
    except Exception as exc:  # noqa: BLE001 - per-item isolation
        detail_tb = traceback.format_exc()
        try:
            session.rollback()
        except Exception:
            pass
        with _sqlite_write_guard(session):
            item = session.get(BatchJobItemRow, item_id)
            if item is not None and item.status in {"PENDING", "RUNNING"}:
                transition_item_status(item, "FAILED")
                item.error_message = str(exc)[:2000]
                item.finished_at = _now()
                item.updated_at = item.finished_at
                if item.started_at is not None:
                    item.duration_ms = max(
                        0, int((_as_utc(item.finished_at) - _as_utc(item.started_at)).total_seconds() * 1000)
                    )
                add_event(
                    session,
                    job_id,
                    "item",
                    f"{bundle.policy_no} 比对失败：{str(exc)[:180]}",
                    item_id=item_id,
                    level="error",
                    detail=detail_tb,
                )
                refresh_job_counts(session, job_id)
                _commit_with_retry(session)
        try:
            error_bytes = json.dumps(
                {"policyNo": bundle.policy_no, "error": str(exc)},
                ensure_ascii=False,
            ).encode("utf-8")
            archived_fail: Path | None = None
            if not old_is_s3:
                archived_fail = _move_local_old(
                    settings, old_source, "failed", yyyy, mm, dd, bundle.policy_no
                )
                if archived_fail is not None:
                    (archived_fail.parent / "error.json").write_bytes(error_bytes)
            moved_s3 = False
            if storage.list_objects(work_key):
                storage.move_dir(work_key, failed_key)
                storage.upload_bytes(f"{failed_key}error.json", error_bytes, "application/json")
                moved_s3 = True
            with _sqlite_write_guard(session):
                item = session.get(BatchJobItemRow, item_id)
                if item is not None:
                    if archived_fail is not None:
                        item.old_pdf_key = str(archived_fail)
                    if moved_s3:
                        if storage.exists(f"{failed_key}{ARCHIVE_NEW_PDF}"):
                            item.new_pdf_key = f"{failed_key}{ARCHIVE_NEW_PDF}"
                        if old_is_s3 and storage.exists(f"{failed_key}{ARCHIVE_OLD_PDF}"):
                            item.old_pdf_key = f"{failed_key}{ARCHIVE_OLD_PDF}"
                    _commit_with_retry(session)
        except Exception:
            pass
        return "FAILED"
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)
