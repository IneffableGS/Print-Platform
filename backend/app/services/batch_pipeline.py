from __future__ import annotations

import hashlib
import json
import shutil
import traceback
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import delete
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
    """Process one ready policy bundle. Returns SUCCESS or FAILED."""
    item = session.get(BatchJobItemRow, item_id)
    if item is None:
        raise ValueError(f"missing batch item {item_id}")

    job_row = session.get(BatchJobRow, job_id)
    if job_row is not None and job_row.status in {"CANCELLING", "CANCELLED"}:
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
        session.commit()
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
    session.commit()

    yyyy, mm, dd = bundle.date_parts
    work_key = build_work_prefix(settings.s3_prefix, job_id, bundle.policy_no)
    done_key = build_stage_prefix(settings.s3_prefix, "done", yyyy, mm, dd, bundle.policy_no)
    failed_key = build_stage_prefix(settings.s3_prefix, "failed", yyyy, mm, dd, bundle.policy_no)
    work_dir = _tmp_root(settings) / item_id / bundle.policy_no
    work_dir.mkdir(parents=True, exist_ok=True)

    try:
        old_path = work_dir / ARCHIVE_OLD_PDF
        new_path = work_dir / ARCHIVE_NEW_PDF
        if old_is_s3:
            work_old_key = f"{work_key}{ARCHIVE_OLD_PDF}"
            if bundle.old_pdf_key != work_old_key:
                storage.move_object(bundle.old_pdf_key, work_old_key)
            item.old_pdf_key = work_old_key
            storage.download(work_old_key, old_path)
        else:
            if not old_source.is_file():
                raise FileNotFoundError(f"本地旧合同不存在：{old_source}")
            shutil.copyfile(old_source, old_path)

        work_new_key = f"{work_key}{ARCHIVE_NEW_PDF}"
        if bundle.new_pdf_key != work_new_key:
            storage.move_object(bundle.new_pdf_key, work_new_key)
        item.s3_uri = work_key
        item.new_pdf_key = work_new_key
        storage.download(work_new_key, new_path)
        session.flush()

        job_live = session.get(BatchJobRow, job_id)
        if job_live is not None and job_live.status in {"CANCELLING", "CANCELLED"}:
            transition_item_status(item, "SKIPPED")
            item.skip_reason = "CANCELLED"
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
            session.commit()
            return "SKIPPED"

        from app.services.workbench_settings import get_focus_fields

        focus_fields = get_focus_fields(session, settings)
        active_rules = get_active_ignore_rules(session)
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
        if old_path.is_file():
            item.old_sha256 = _sha256_file(old_path)
        if new_path.is_file():
            item.new_sha256 = _sha256_file(new_path)

        compare_row: PdfCompareTaskRow | None = None
        compare_result = payload.get("compareResult")
        if isinstance(compare_result, dict) and compare_result.get("id"):
            compare_row = _persist_compare_task(
                session,
                compare_result=compare_result,
                old_name=item.old_pdf_name or ARCHIVE_OLD_PDF,
                new_name=item.new_pdf_name or ARCHIVE_NEW_PDF,
                old_size=old_path.stat().st_size if old_path.is_file() else 0,
                new_size=new_path.stat().st_size if new_path.is_file() else 0,
                old_path=str(old_source),
                new_path=item.new_pdf_key,
                old_sha256=item.old_sha256,
                new_sha256=item.new_sha256,
            )
            item.compare_task_id = compare_row.id

        item.mode = payload["mode"]
        item.contract_name = str(
            payload.get("contractName") or payload.get("productName") or item.old_pdf_name or bundle.policy_no
        )[:200]
        item.contract_version = str(payload.get("contractVersion") or "")[:120]
        item.old_page_count = int(payload.get("oldPdfPageCount") or 0)
        item.new_page_count = int(payload.get("newPdfPageCount") or 0)

        record = create_record(session, normalize_create(payload))
        updated_checks, updated_diffs, _ = crop_record_evidence(
            settings,
            record_id=record["id"],
            old_pdf=old_path,
            new_pdf=new_path,
            checks_snapshot=record.get("checksSnapshot"),
            compare_diffs=record.get("compareDiffsSnapshot"),
        )
        updated_rec = update_record_evidence(
            session,
            record["id"],
            checks_snapshot=updated_checks,
            compare_diffs_snapshot=updated_diffs,
        )
        if updated_rec is not None:
            record = updated_rec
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
        session.flush()

        result_bytes = json.dumps(record, ensure_ascii=False, indent=2).encode("utf-8")
        if not old_is_s3:
            archived = _move_local_old(settings, old_source, "done", yyyy, mm, dd, bundle.policy_no)
            if archived is not None:
                item.old_pdf_key = str(archived)
                (archived.parent / "result.json").write_bytes(result_bytes)
                if compare_row is not None:
                    compare_row.old_path = str(archived)
        storage.move_dir(work_key, done_key)
        storage.upload_bytes(f"{done_key}result.json", result_bytes, "application/json")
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
        session.commit()
        return "SUCCESS"
    except Exception as exc:  # noqa: BLE001 - per-item isolation
        detail_tb = traceback.format_exc()
        try:
            session.rollback()
        except Exception:
            pass
        item = session.get(BatchJobItemRow, item_id)
        if item is not None:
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
            session.commit()
        try:
            error_bytes = json.dumps(
                {"policyNo": bundle.policy_no, "error": str(exc)},
                ensure_ascii=False,
            ).encode("utf-8")
            if not old_is_s3:
                archived = _move_local_old(
                    settings, old_source, "failed", yyyy, mm, dd, bundle.policy_no
                )
                if archived is not None and item is not None:
                    item.old_pdf_key = str(archived)
                    (archived.parent / "error.json").write_bytes(error_bytes)
            if storage.list_objects(work_key):
                storage.move_dir(work_key, failed_key)
                storage.upload_bytes(f"{failed_key}error.json", error_bytes, "application/json")
                if item is not None:
                    if storage.exists(f"{failed_key}{ARCHIVE_NEW_PDF}"):
                        item.new_pdf_key = f"{failed_key}{ARCHIVE_NEW_PDF}"
                    if old_is_s3 and storage.exists(f"{failed_key}{ARCHIVE_OLD_PDF}"):
                        item.old_pdf_key = f"{failed_key}{ARCHIVE_OLD_PDF}"
            session.commit()
        except Exception:
            pass
        return "FAILED"
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)
