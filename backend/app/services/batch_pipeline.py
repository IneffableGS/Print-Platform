from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.batch import BatchJobItemRow
from app.services.batch_verify import build_verification_payload_from_files
from app.services.batch_xml import extract_cont_no
from app.services.records import create_record, normalize_create
from app.services.s3_client import S3Storage
from app.services.s3_layout import (
    ARCHIVE_NEW_PDF,
    ARCHIVE_OLD_PDF,
    ARCHIVE_XML,
    PolicyBundle,
    build_stage_prefix,
    build_work_prefix,
    validate_policy_match,
)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _tmp_root(settings: Settings) -> Path:
    if settings.batch_tmp_dir:
        return Path(settings.batch_tmp_dir)
    return Path(".data") / "batch-tmp"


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

    item.status = "RUNNING"
    item.updated_at = _now()
    item.xml_key = bundle.xml_key or ""
    item.old_pdf_key = bundle.old_pdf_key
    item.new_pdf_key = bundle.new_pdf_key
    session.flush()

    yyyy, mm, dd = bundle.date_parts
    work_key = build_work_prefix(settings.s3_prefix, job_id, bundle.policy_no)
    done_key = build_stage_prefix(settings.s3_prefix, "done", yyyy, mm, dd, bundle.policy_no)
    failed_key = build_stage_prefix(settings.s3_prefix, "failed", yyyy, mm, dd, bundle.policy_no)
    work_dir = _tmp_root(settings) / item_id / bundle.policy_no
    work_dir.mkdir(parents=True, exist_ok=True)

    try:
        # Claim inbound → work with standardized names
        storage.move_object(bundle.old_pdf_key, f"{work_key}{ARCHIVE_OLD_PDF}")
        storage.move_object(bundle.new_pdf_key, f"{work_key}{ARCHIVE_NEW_PDF}")
        if bundle.xml_key:
            storage.move_object(bundle.xml_key, f"{work_key}{ARCHIVE_XML}")

        item.s3_uri = work_key
        item.old_pdf_key = f"{work_key}{ARCHIVE_OLD_PDF}"
        item.new_pdf_key = f"{work_key}{ARCHIVE_NEW_PDF}"
        item.xml_key = f"{work_key}{ARCHIVE_XML}" if bundle.xml_key else ""
        session.flush()

        old_path = work_dir / ARCHIVE_OLD_PDF
        new_path = work_dir / ARCHIVE_NEW_PDF
        storage.download(f"{work_key}{ARCHIVE_OLD_PDF}", old_path)
        storage.download(f"{work_key}{ARCHIVE_NEW_PDF}", new_path)

        xml_path: Path | None = None
        if bundle.xml_key:
            xml_path = work_dir / ARCHIVE_XML
            storage.download(f"{work_key}{ARCHIVE_XML}", xml_path)
            cont_no = extract_cont_no(xml_path.read_bytes())
            if not validate_policy_match(bundle.policy_no, cont_no):
                raise RuntimeError(
                    f"合同号不一致：文件名={bundle.policy_no} XML ContNo={cont_no or '(空)'}"
                )

        payload = build_verification_payload_from_files(
            policy_no=bundle.policy_no,
            xml_path=xml_path,
            old_pdf_path=old_path,
            new_pdf_path=new_path,
            batch_item_id=item_id,
        )
        item.mode = payload["mode"]
        record = create_record(session, normalize_create(payload))
        item.verification_record_id = record["id"]
        item.status = "SUCCESS"
        item.error_message = ""
        item.finished_at = _now()
        item.updated_at = item.finished_at
        session.flush()

        storage.move_dir(work_key, done_key)
        storage.upload_bytes(
            f"{done_key}result.json",
            json.dumps(record, ensure_ascii=False, indent=2).encode("utf-8"),
            "application/json",
        )
        return "SUCCESS"
    except Exception as exc:  # noqa: BLE001 - per-item isolation
        item.status = "FAILED"
        item.error_message = str(exc)[:2000]
        item.finished_at = _now()
        item.updated_at = item.finished_at
        session.flush()
        try:
            # Move whatever is already in work; if claim failed mid-way, move remaining inbound keys.
            if storage.list_objects(work_key):
                storage.move_dir(work_key, failed_key)
            else:
                leftovers = [
                    (bundle.old_pdf_key, ARCHIVE_OLD_PDF),
                    (bundle.new_pdf_key, ARCHIVE_NEW_PDF),
                ]
                if bundle.xml_key:
                    leftovers.append((bundle.xml_key, ARCHIVE_XML))
                for src, name in leftovers:
                    try:
                        if storage.exists(src):
                            storage.move_object(src, f"{failed_key}{name}")
                    except Exception:
                        pass
            storage.upload_bytes(
                f"{failed_key}error.json",
                json.dumps(
                    {"policyNo": bundle.policy_no, "error": str(exc)},
                    ensure_ascii=False,
                ).encode("utf-8"),
                "application/json",
            )
        except Exception:
            pass
        return "FAILED"
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)
