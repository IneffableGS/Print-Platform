from __future__ import annotations

import hashlib
import json
import logging
import os
import secrets
import shutil
import threading
import time
import traceback
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.batch import (
    BatchJobFindingRow,
    BatchJobItemRow,
    BatchJobRow,
    QingcloudPdfDownloadRow,
)
from app.models.pdf_compare import PdfCompareTaskRow
from app.services.batch_audit import (
    add_event,
    apply_finding_counts,
    refresh_job_counts,
    transition_item_status,
    write_findings,
)
from app.services.batch_report import build_single_policy_result_payload
from app.services.batch_verify import build_verification_payload_from_files
from app.services.evidence_crop import crop_record_evidence
from app.services.ignore_rules import get_active_ignore_rules
from app.services.pdf_downloader import (
    PdfDownloadError,
    build_new_pdf_storage_path,
    build_qingcloud_pdf_storage_path,
    download_pdf_from_url,
    redact_url,
    require_valid_pdf_file,
    validate_pdf_file,
)
from app.services.records import create_record, normalize_create, update_record_evidence
from app.services.s3_client import S3Storage, is_s3_connectivity_error
from app.services.s3_layout import (
    ARCHIVE_NEW_PDF,
    ARCHIVE_OLD_PDF,
    PolicyBundle,
    build_verify_result_prefix,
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


def _compute_bundle_fingerprint(
    storage: S3Storage,
    bundle: PolicyBundle,
    local_old_sha256: str,
) -> str:
    new_kind = str(getattr(bundle, "new_source_kind", "S3") or "S3")
    qc_obj_id = str(getattr(bundle, "qingcloud_object_identity", "") or "")
    if new_kind == "MYSQL_URL" and qc_obj_id:
        old_sig = f"QC:{qc_obj_id}"
        new_sig = f"MYSQL:{bundle.policy_no}:{getattr(bundle, 'new_pdf_url', '')}"
        return hashlib.sha256(f"{old_sig}||{new_sig}".encode("utf-8")).hexdigest()

    old_is_s3 = getattr(bundle, "old_source_kind", "LOCAL") == "S3"
    if old_is_s3:
        old_fp = getattr(bundle, "old_fingerprint", "") or (
            storage.object_fingerprint(bundle.old_pdf_key)
            if hasattr(storage, "object_fingerprint")
            else ""
        )
        old_sig = f"S3:{bundle.old_pdf_key}:{old_fp}"
    else:
        old_sig = f"LOCAL:{bundle.old_pdf_key}:{local_old_sha256}"
    if new_kind == "ORACLE_URL":
        new_sig = f"ORACLE:{bundle.policy_no}:{getattr(bundle, 'new_pdf_url', '')}"
    elif new_kind == "MYSQL_URL":
        new_sig = f"MYSQL:{bundle.policy_no}:{getattr(bundle, 'new_pdf_url', '')}"
    else:
        new_fp = (
            storage.object_fingerprint(bundle.new_pdf_key)
            if hasattr(storage, "object_fingerprint")
            else ""
        )
        new_sig = f"S3:{bundle.new_pdf_key}:{new_fp}"
    return hashlib.sha256(f"{old_sig}||{new_sig}".encode("utf-8")).hexdigest()


def _upsert_qingcloud_download_record(
    session: Session,
    *,
    job_id: str,
    bundle: PolicyBundle,
    local_path: Path,
    sha256: str,
    page_count: int,
    file_size: int,
) -> None:
    obj_id = str(getattr(bundle, "qingcloud_object_identity", "") or "").strip()
    if not obj_id:
        return
    now = _now()
    key_hash = hashlib.sha256((bundle.old_pdf_key or "").encode("utf-8")).hexdigest()
    scan_date = f"{bundle.yyyy}-{bundle.mm}-{bundle.dd}"
    file_name = Path(bundle.old_pdf_key).name or f"{bundle.policy_no}.pdf"
    bucket = str(getattr(bundle, "qingcloud_bucket", "") or "")
    etag = str(getattr(bundle, "qingcloud_etag", "") or "")
    last_mod = str(getattr(bundle, "qingcloud_last_modified", "") or "")
    size_val = int(getattr(bundle, "qingcloud_file_size", 0) or file_size or 0)

    def _apply() -> None:
        existing = session.scalar(
            select(QingcloudPdfDownloadRow).where(
                QingcloudPdfDownloadRow.object_identity == obj_id
            )
        )
        if existing is not None:
            existing.local_path = str(local_path)
            existing.sha256 = sha256 or existing.sha256
            existing.page_count = int(page_count or existing.page_count or 0)
            existing.file_size = size_val or existing.file_size
            existing.status = "DOWNLOADED"
            existing.last_job_id = job_id
            existing.error_message = ""
            existing.downloaded_at = existing.downloaded_at or now
            existing.updated_at = now
        else:
            session.add(
                QingcloudPdfDownloadRow(
                    id=f"QD-{secrets.token_hex(4)}",
                    object_identity=obj_id,
                    bucket=bucket[:128],
                    object_key=bundle.old_pdf_key[:1024],
                    object_key_hash=key_hash,
                    etag=etag[:128],
                    file_size=size_val,
                    last_modified=last_mod[:64],
                    file_name=file_name[:255],
                    policy_no=bundle.policy_no[:200],
                    scan_date=scan_date[:10],
                    local_path=str(local_path)[:1024],
                    sha256=sha256[:64],
                    page_count=int(page_count or 0),
                    status="DOWNLOADED",
                    first_job_id=job_id,
                    last_job_id=job_id,
                    error_message="",
                    created_at=now,
                    updated_at=now,
                    downloaded_at=now,
                )
            )
        _commit_with_retry(session)

    try:
        with _sqlite_write_guard(session):
            _apply()
    except IntegrityError:
        session.rollback()
        with _sqlite_write_guard(session):
            _apply()


def _download_s3_with_retry(
    storage: S3Storage,
    key: str,
    dest: Path,
    *,
    max_attempts: int = 3,
    backoff_seconds: float = 0.5,
) -> None:
    attempts = max(1, int(max_attempts))
    for attempt in range(1, attempts + 1):
        try:
            storage.download(key, dest)
            return
        except FileNotFoundError:
            raise
        except Exception as exc:  # noqa: BLE001
            if attempt >= attempts:
                raise RuntimeError(f"从青云对象存储拉取基准文档失败（已重试 {attempt} 次）：{exc}") from exc
            time.sleep(max(0.0, backoff_seconds) * (2 ** (attempt - 1)))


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
        new_source_kind = str(getattr(bundle, "new_source_kind", "S3") or "S3")
        new_is_url = new_source_kind in {"ORACLE_URL", "MYSQL_URL"}
        qc_obj_id = str(getattr(bundle, "qingcloud_object_identity", "") or "").strip()
        old_source = Path(bundle.old_pdf_key)
        transition_item_status(item, "RUNNING")
        item.started_at = _now()
        item.updated_at = item.started_at
        item.xml_key = ""
        item.old_source_kind = "S3" if old_is_s3 else "LOCAL"
        item.new_source_kind = new_source_kind
        item.new_pdf_url = bundle.new_pdf_url if new_is_url else ""
        item.oracle_match_count = int(getattr(bundle, "oracle_match_count", 0) or 0)
        item.pairing_state = "PAIRED"
        item.old_pdf_key = bundle.old_pdf_key
        item.new_pdf_key = bundle.new_pdf_key
        if qc_obj_id:
            item.qingcloud_object_identity = qc_obj_id
        # Remove any prior findings if this item is being resumed/re-run.
        session.execute(delete(BatchJobFindingRow).where(BatchJobFindingRow.item_id == item_id))
        add_event(session, job_id, "item", f"{bundle.policy_no} 开始比对", item_id=item_id)
        refresh_job_counts(session, job_id)
        _commit_with_retry(session)

    yyyy, mm, dd = bundle.date_parts
    result_prefix = build_verify_result_prefix(settings.s3_prefix, yyyy, mm, dd, bundle.policy_no)
    work_dir = _tmp_root(settings) / item_id / bundle.policy_no
    work_dir.mkdir(parents=True, exist_ok=True)

    try:
        old_path = work_dir / ARCHIVE_OLD_PDF
        new_path = work_dir / ARCHIVE_NEW_PDF
        # 只读下载/拷贝源 PDF 到临时计算目录，绝不移动或删除 Linux 与青云对象存储原路径下的 PDF
        qc_reused = False
        qc_saved_path: Path | None = None
        if old_is_s3:
            cached_candidate_str = str(getattr(bundle, "qingcloud_local_path", "") or "").strip()
            if qc_obj_id and cached_candidate_str:
                cached_candidate = Path(cached_candidate_str)
                if cached_candidate.is_file():
                    try:
                        cached_val = validate_pdf_file(cached_candidate, label="基准文档")
                        shutil.copyfile(cached_candidate, old_path)
                        qc_reused = True
                        qc_saved_path = cached_candidate
                        _upsert_qingcloud_download_record(
                            session,
                            job_id=job_id,
                            bundle=bundle,
                            local_path=cached_candidate,
                            sha256=cached_val.sha256,
                            page_count=cached_val.page_count,
                            file_size=cached_val.file_size,
                        )
                        with _sqlite_write_guard(session):
                            item = session.get(BatchJobItemRow, item_id)
                            if item is not None:
                                item.qingcloud_object_identity = qc_obj_id
                                item.qingcloud_local_path = str(cached_candidate)
                                item.qingcloud_reused = 1
                                item.updated_at = _now()
                            add_event(
                                session,
                                job_id,
                                "download",
                                f"{bundle.policy_no} 复用青云本地缓存基准文档（0 次 S3 下载，{cached_val.page_count} 页）",
                                item_id=item_id,
                            )
                            _commit_with_retry(session)
                    except Exception:
                        qc_reused = False
                        qc_saved_path = None

            if not qc_reused:
                _download_s3_with_retry(storage, bundle.old_pdf_key, old_path)
                if qc_obj_id:
                    old_val = require_valid_pdf_file(old_path, label="基准文档")
                    qc_dest = build_qingcloud_pdf_storage_path(
                        Path(settings.downloaded_qingcloud_pdf_dir),
                        yyyy=yyyy,
                        mm=mm,
                        dd=dd,
                        object_identity=qc_obj_id,
                        policy_no=bundle.policy_no,
                    )
                    qc_dest.parent.mkdir(parents=True, exist_ok=True)
                    part_qc = qc_dest.with_name(f".{qc_dest.name}.{os.getpid()}.part")
                    try:
                        shutil.copyfile(old_path, part_qc)
                        os.replace(part_qc, qc_dest)
                    finally:
                        part_qc.unlink(missing_ok=True)
                    qc_saved_path = qc_dest
                    _upsert_qingcloud_download_record(
                        session,
                        job_id=job_id,
                        bundle=bundle,
                        local_path=qc_dest,
                        sha256=old_val.sha256,
                        page_count=old_val.page_count,
                        file_size=old_val.file_size,
                    )
                    with _sqlite_write_guard(session):
                        item = session.get(BatchJobItemRow, item_id)
                        if item is not None:
                            item.qingcloud_object_identity = qc_obj_id
                            item.qingcloud_local_path = str(qc_dest)
                            item.qingcloud_reused = 0
                            item.updated_at = _now()
                        add_event(
                            session,
                            job_id,
                            "download",
                            f"{bundle.policy_no} 已从青云获取并缓存基准文档（{old_val.page_count} 页，{old_val.file_size} 字节）",
                            item_id=item_id,
                        )
                        _commit_with_retry(session)
        else:
            if not old_source.is_file():
                raise FileNotFoundError(f"本地旧合同不存在：{old_source}")
            shutil.copyfile(old_source, old_path)

        if new_is_url:
            if not qc_obj_id:
                old_val = require_valid_pdf_file(old_path, label="基准文档")
                with _sqlite_write_guard(session):
                    add_event(
                        session,
                        job_id,
                        "download",
                        f"{bundle.policy_no} 已从青云获取基准文档（{old_val.page_count} 页，{old_val.file_size} 字节）",
                        item_id=item_id,
                    )
                    _commit_with_retry(session)

            saved_new_path = build_new_pdf_storage_path(
                Path(settings.downloaded_new_pdf_dir),
                yyyy=yyyy,
                mm=mm,
                dd=dd,
                job_id=job_id,
                policy_no=bundle.policy_no,
            )
            try:
                dl_res = download_pdf_from_url(
                    bundle.new_pdf_url,
                    saved_new_path,
                    timeout_seconds=float(getattr(settings, "pdf_download_timeout_seconds", 30.0)),
                    max_retries=int(getattr(settings, "pdf_download_max_retries", 3)),
                    retry_backoff_seconds=float(
                        getattr(settings, "pdf_download_retry_backoff_seconds", 1.0)
                    ),
                    max_size_mb=int(getattr(settings, "pdf_download_max_size_mb", 100)),
                    verify_ssl=bool(getattr(settings, "pdf_download_verify_ssl", True)),
                )
            except PdfDownloadError as dl_exc:
                with _sqlite_write_guard(session):
                    item = session.get(BatchJobItemRow, item_id)
                    if item is not None:
                        item.download_attempts = dl_exc.attempts
                        item.download_http_status = dl_exc.http_status
                        item.updated_at = _now()
                    add_event(
                        session,
                        job_id,
                        "download",
                        f"{bundle.policy_no} 目标文档下载/校验失败：{str(dl_exc)[:220]}",
                        item_id=item_id,
                        level="error",
                        detail="\n".join(dl_exc.attempt_errors)
                        + f"\nURL: {redact_url(bundle.new_pdf_url)}",
                    )
                    _commit_with_retry(session)
                raise

            actual_new_path = dl_res.saved_path
            with _sqlite_write_guard(session):
                item = session.get(BatchJobItemRow, item_id)
                if item is not None:
                    item.download_attempts = dl_res.attempts
                    item.download_http_status = dl_res.http_status
                    item.new_pdf_local_path = str(actual_new_path)
                    item.new_pdf_key = str(actual_new_path)
                    item.new_pdf_name = actual_new_path.name
                    item.updated_at = _now()
                add_event(
                    session,
                    job_id,
                    "download",
                    f"{bundle.policy_no} 目标文档下载并校验成功（HTTP {dl_res.http_status}，尝试 {dl_res.attempts} 次，{dl_res.page_count} 页）",
                    item_id=item_id,
                    detail=f"URL: {dl_res.url}\nSaved: {actual_new_path}\nSHA256: {dl_res.sha256}",
                )
                _commit_with_retry(session)
        else:
            storage.download(bundle.new_pdf_key, new_path)
            actual_new_path = new_path

        # Release DB write lock BEFORE long CPU/PDF comparison.
        with _sqlite_write_guard(session):
            live_status = _job_status_fresh(session, job_id)
            item = session.get(BatchJobItemRow, item_id)
            assert item is not None
            if live_status in {"CANCELLING", "CANCELLED"}:
                transition_item_status(item, "SKIPPED")
                item.skip_reason = "CANCELLED"
                item.pairing_state = "PAIRED"
                item.old_pdf_key = bundle.old_pdf_key
                item.new_pdf_key = str(actual_new_path) if new_is_url else bundle.new_pdf_key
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
            item.s3_uri = result_prefix
            item.old_pdf_key = bundle.old_pdf_key
            item.new_pdf_key = str(actual_new_path) if new_is_url else bundle.new_pdf_key
            old_pdf_name_snap = item.old_pdf_name or Path(bundle.old_pdf_key).name or ARCHIVE_OLD_PDF
            new_pdf_name_snap = (
                actual_new_path.name
                if new_is_url
                else (item.new_pdf_name or Path(bundle.new_pdf_key).name or ARCHIVE_NEW_PDF)
            )
            from app.services.workbench_settings import get_focus_fields, get_llm_assist_config

            focus_fields = get_focus_fields(session, settings)
            llm_assist_cfg = get_llm_assist_config(session, settings)
            active_rules = get_active_ignore_rules(session)
            if new_is_url:
                add_event(
                    session,
                    job_id,
                    "compare",
                    f"{bundle.policy_no} 送入 PDF 比对引擎执行差异识别",
                    item_id=item_id,
                )
            _commit_with_retry(session)

        heatmap_root = Path(settings.pdf_compare_dir) if settings.pdf_compare_dir else None
        payload = build_verification_payload_from_files(
            policy_no=bundle.policy_no,
            xml_path=None,
            old_pdf_path=old_path,
            new_pdf_path=actual_new_path,
            batch_item_id=item_id,
            focus_fields=focus_fields,
            heatmap_root=heatmap_root,
            ignore_rules=active_rules,
            llm_assist_config=llm_assist_cfg,
        )
        compare_result_for_hash = payload.get("compareResult") if isinstance(payload.get("compareResult"), dict) else {}
        old_sha256 = (
            str((compare_result_for_hash.get("oldFile") or {}).get("sha256") or "")
            or (_sha256_file(old_path) if old_path.is_file() else "")
        )
        new_sha256 = (
            str((compare_result_for_hash.get("newFile") or {}).get("sha256") or "")
            or (_sha256_file(actual_new_path) if actual_new_path.is_file() else "")
        )
        old_size = old_path.stat().st_size if old_path.is_file() else 0
        new_size = actual_new_path.stat().st_size if actual_new_path.is_file() else 0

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
                    old_path=str(qc_saved_path) if qc_saved_path is not None else bundle.old_pdf_key,
                    new_path=str(actual_new_path) if new_is_url else bundle.new_pdf_key,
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
            new_pdf=actual_new_path,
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

        # 仅将对比结果 JSON 写入青云对象存储 /pdf-verify/{yyyy}/{mm}/{dd}/{policyNo}/result.json，不复制或移动任何源 PDF
        if bool(getattr(settings, "s3_upload_result_json", True)):
            result_payload = build_single_policy_result_payload(
                record,
                focus_fields=focus_fields,
                ai_result={
                    "llmAssist": payload.get("llmAssist"),
                    "finalVerify": payload.get("finalVerify"),
                    "aiTrace": payload.get("aiTrace") or [],
                },
            )
            result_bytes = json.dumps(result_payload, ensure_ascii=False, indent=2).encode("utf-8")
            try:
                storage.upload_bytes(f"{result_prefix}result.json", result_bytes, "application/json")
            except Exception as upload_exc:  # noqa: BLE001
                if not new_is_url:
                    raise
                logger.warning("result.json upload warning policy=%s: %s", bundle.policy_no, upload_exc)
                with _sqlite_write_guard(session):
                    add_event(
                        session,
                        job_id,
                        "finish",
                        f"{bundle.policy_no} 比对已入库，但上传 result.json 到青云失败（不影响本地报告）：{str(upload_exc)[:160]}",
                        item_id=item_id,
                        level="warning",
                    )
                    _commit_with_retry(session)

        computed_fp = _compute_bundle_fingerprint(storage, bundle, old_sha256)

        with _sqlite_write_guard(session):
            item = session.get(BatchJobItemRow, item_id)
            assert item is not None
            item.s3_uri = result_prefix
            item.old_pdf_key = bundle.old_pdf_key
            item.new_pdf_key = str(actual_new_path) if new_is_url else bundle.new_pdf_key
            if qc_saved_path is not None:
                item.qingcloud_local_path = str(qc_saved_path)
            if not getattr(item, "source_fingerprint", ""):
                item.source_fingerprint = computed_fp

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
                item.s3_uri = result_prefix
                item.old_pdf_key = bundle.old_pdf_key
                item.new_pdf_key = (
                    item.new_pdf_local_path or bundle.new_pdf_key
                )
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
        if bool(getattr(settings, "s3_upload_result_json", True)) and not is_s3_connectivity_error(exc):
            try:
                error_bytes = json.dumps(
                    {
                        "policyNo": bundle.policy_no,
                        "jobId": job_id,
                        "itemId": item_id,
                        "oldPdfKey": bundle.old_pdf_key,
                        "newPdfKey": bundle.new_pdf_key,
                        "newPdfUrl": redact_url(getattr(bundle, "new_pdf_url", "")),
                        "error": str(exc),
                    },
                    ensure_ascii=False,
                    indent=2,
                ).encode("utf-8")
                storage.upload_bytes(f"{result_prefix}error.json", error_bytes, "application/json")
            except Exception:
                pass
        return "FAILED"
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)
