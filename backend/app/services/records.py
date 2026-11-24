import re
import secrets
from datetime import datetime, timezone

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models.records import VerificationRecordRow

VERDICTS = ("PASS", "FAIL", "PENDING_RETEST")
MODES = ("THREE_WAY_REAL", "OLD_PDF_ONLY", "NEW_PDF_ONLY", "DEMO_BASELINE")
SOURCES = ("MANUAL", "BATCH_S3")
STATUSES = (
    "MATCH",
    "OLD_MATCH_XML_ONLY",
    "NEW_MATCH_XML_ONLY",
    "NEW_PLATFORM_ERR",
    "OLD_PLATFORM_DIFF",
    "BOTH_DIFF",
    "XML_ONLY",
)
RECORD_ID = re.compile(r"^VR-\d{8}-[0-9A-F]{4,12}$")

SHORT = 200
NOTES = 4000
SNAPSHOT_ROWS = 500
SNAPSHOT_CELL = 2000
SUMMARY_ITEMS = 50
SUMMARY_ITEM = 1000
MODELS = 20


class ApiError(Exception):
    def __init__(self, status_code: int, code: str, message: str, details: list[str] | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details or []


def _clip(value: object, limit: int) -> str:
    if value is None:
        return ""
    return str(value)[:limit]


def _nonneg(value: object) -> int:
    try:
        number = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0
    return number if number > 0 else 0


def _string_list(value: object, max_items: int, max_len: int) -> list[str]:
    if not isinstance(value, list):
        return []
    items: list[str] = []
    for entry in value:
        if not isinstance(entry, str) or entry.strip() == "":
            continue
        items.append(entry[:max_len])
        if len(items) >= max_items:
            break
    return items


def _stats(value: object) -> dict[str, int]:
    raw = value if isinstance(value, dict) else {}
    keys = (
        "totalChecks",
        "matchedCount",
        "diffCount",
        "blockerCount",
        "majorCount",
        "minorCount",
        "recognizedPages",
        "totalPages",
    )
    return {key: _nonneg(raw.get(key)) for key in keys}


def _checks(value: object) -> list[dict[str, str]]:
    if not isinstance(value, list):
        return []
    rows: list[dict[str, str]] = []
    for entry in value:
        if not isinstance(entry, dict):
            continue
        status = entry.get("status")
        rows.append(
            {
                "fieldKey": _clip(entry.get("fieldKey"), SHORT),
                "fieldLabel": _clip(entry.get("fieldLabel"), SHORT),
                "xmlValue": _clip(entry.get("xmlValue"), SNAPSHOT_CELL),
                "oldPdfValue": _clip(entry.get("oldPdfValue"), SNAPSHOT_CELL),
                "newPdfValue": _clip(entry.get("newPdfValue"), SNAPSHOT_CELL),
                "status": status if isinstance(status, str) and status in STATUSES else "XML_ONLY",
                "note": _clip(entry.get("note"), SNAPSHOT_CELL),
            }
        )
        if len(rows) >= SNAPSHOT_ROWS:
            break
    return rows


def normalize_create(payload: object) -> dict:
    if not isinstance(payload, dict):
        raise ApiError(400, "validation_error", "请求参数不合法", ["请求体必须为 JSON 对象"])
    errors: list[str] = []
    policy_no = _clip(payload.get("policyNo"), SHORT).strip()
    if not policy_no:
        errors.append("policyNo 不能为空")
    verdict = payload.get("verdict")
    if verdict not in VERDICTS:
        errors.append(f"verdict 必须为 {' / '.join(VERDICTS)} 之一")
    mode = payload.get("mode")
    if mode not in MODES:
        errors.append(f"mode 必须为 {' / '.join(MODES)} 之一")
    if errors:
        raise ApiError(400, "validation_error", f"请求参数不合法：{'；'.join(errors)}", errors)
    reviewer = _clip(payload.get("reviewer"), SHORT).strip() or "质检工程师"
    source = payload.get("source", "MANUAL")
    if source not in SOURCES:
        errors.append(f"source 必须为 {' / '.join(SOURCES)} 之一")
        raise ApiError(400, "validation_error", f"请求参数不合法：{'；'.join(errors)}", errors)
    batch_item_id = payload.get("batchItemId")
    if batch_item_id is not None and not isinstance(batch_item_id, str):
        raise ApiError(400, "validation_error", "请求参数不合法", ["batchItemId 必须为字符串"])
    return {
        "policy_no": policy_no,
        "prt_no": _clip(payload.get("prtNo"), SHORT),
        "product_name": _clip(payload.get("productName"), SHORT),
        "applicant_name": _clip(payload.get("applicantName"), SHORT),
        "mode": mode,
        "xml_file_name": _clip(payload.get("xmlFileName"), SHORT),
        "old_pdf_file_name": _clip(payload.get("oldPdfFileName"), SHORT),
        "old_pdf_page_count": _nonneg(payload.get("oldPdfPageCount")),
        "new_pdf_file_name": _clip(payload.get("newPdfFileName"), SHORT),
        "new_pdf_page_count": _nonneg(payload.get("newPdfPageCount")),
        "verdict": verdict,
        "reviewer": reviewer,
        "notes": _clip(payload.get("notes"), NOTES),
        "source": source,
        "batch_item_id": _clip(batch_item_id, 32) if batch_item_id else None,
        "stats": _stats(payload.get("stats")),
        "vision_models_used": _string_list(payload.get("visionModelsUsed"), MODELS, SHORT),
        "checks_snapshot": _checks(payload.get("checksSnapshot")),
        "top_diffs_summary": _string_list(payload.get("topDiffsSummary"), SUMMARY_ITEMS, SUMMARY_ITEM),
    }


def normalize_patch(payload: object) -> dict:
    if not isinstance(payload, dict):
        raise ApiError(400, "validation_error", "请求参数不合法", ["请求体必须为 JSON 对象"])
    errors: list[str] = []
    patch: dict = {}
    if "verdict" in payload:
        if payload["verdict"] not in VERDICTS:
            errors.append(f"verdict 必须为 {' / '.join(VERDICTS)} 之一")
        else:
            patch["verdict"] = payload["verdict"]
    if "reviewer" in payload:
        if not isinstance(payload["reviewer"], str):
            errors.append("reviewer 必须为字符串")
        else:
            patch["reviewer"] = payload["reviewer"][:SHORT]
    if "notes" in payload:
        if not isinstance(payload["notes"], str):
            errors.append("notes 必须为字符串")
        else:
            patch["notes"] = payload["notes"][:NOTES]
    if errors:
        raise ApiError(400, "validation_error", f"请求参数不合法：{'；'.join(errors)}", errors)
    if not patch:
        raise ApiError(400, "validation_error", "请求参数不合法", ["至少需要提供 verdict、reviewer 或 notes 之一"])
    return patch


def assert_record_id(record_id: str) -> None:
    if not RECORD_ID.match(record_id):
        raise ApiError(400, "validation_error", "记录编号格式不正确")


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def to_api(row: VerificationRecordRow) -> dict:
    return {
        "id": row.id,
        "createdAt": _iso(row.created_at),
        "updatedAt": _iso(row.updated_at),
        "policyNo": row.policy_no,
        "prtNo": row.prt_no,
        "productName": row.product_name,
        "applicantName": row.applicant_name,
        "mode": row.mode,
        "xmlFileName": row.xml_file_name,
        "oldPdfFileName": row.old_pdf_file_name,
        "oldPdfPageCount": row.old_pdf_page_count,
        "newPdfFileName": row.new_pdf_file_name,
        "newPdfPageCount": row.new_pdf_page_count,
        "verdict": row.verdict,
        "reviewer": row.reviewer,
        "notes": row.notes,
        "source": getattr(row, "source", None) or "MANUAL",
        "batchItemId": getattr(row, "batch_item_id", None),
        "stats": row.stats,
        "visionModelsUsed": row.vision_models_used,
        "checksSnapshot": row.checks_snapshot,
        "topDiffsSummary": row.top_diffs_summary,
    }


def _new_id(existing: set[str], now: datetime) -> str:
    date_part = now.astimezone(timezone.utc).strftime("%Y%m%d")
    while True:
        record_id = f"VR-{date_part}-{secrets.token_hex(3).upper()}"
        if record_id not in existing:
            return record_id


def create_record(session: Session, payload: dict) -> dict:
    now = datetime.now(timezone.utc)
    existing = set(session.scalars(select(VerificationRecordRow.id)).all())
    row = VerificationRecordRow(id=_new_id(existing, now), created_at=now, updated_at=now, **payload)
    session.add(row)
    session.flush()
    return to_api(row)


def list_records(session: Session, *, verdict: str | None, query: str | None, limit: int, offset: int) -> tuple[list[dict], int]:
    if verdict and verdict != "ALL" and verdict not in VERDICTS:
        raise ApiError(400, "validation_error", f"verdict 筛选必须为 ALL 或 {' / '.join(VERDICTS)}")
    stmt = select(VerificationRecordRow)
    if verdict and verdict != "ALL":
        stmt = stmt.where(VerificationRecordRow.verdict == verdict)
    if query:
        needle = f"%{query.strip().lower()}%"
        stmt = stmt.where(
            or_(
                VerificationRecordRow.id.ilike(needle),
                VerificationRecordRow.policy_no.ilike(needle),
                VerificationRecordRow.prt_no.ilike(needle),
                VerificationRecordRow.product_name.ilike(needle),
                VerificationRecordRow.applicant_name.ilike(needle),
                VerificationRecordRow.xml_file_name.ilike(needle),
                VerificationRecordRow.old_pdf_file_name.ilike(needle),
                VerificationRecordRow.new_pdf_file_name.ilike(needle),
                VerificationRecordRow.reviewer.ilike(needle),
                VerificationRecordRow.notes.ilike(needle),
            )
        )
    total = len(session.scalars(stmt).all())
    rows = session.scalars(
        stmt.order_by(VerificationRecordRow.created_at.desc()).limit(limit).offset(offset)
    ).all()
    return [to_api(row) for row in rows], total


def get_record(session: Session, record_id: str) -> dict | None:
    row = session.get(VerificationRecordRow, record_id)
    return to_api(row) if row else None


def update_record(session: Session, record_id: str, patch: dict) -> dict | None:
    row = session.get(VerificationRecordRow, record_id)
    if row is None:
        return None
    for key, value in patch.items():
        setattr(row, key, value)
    row.updated_at = datetime.now(timezone.utc)
    session.flush()
    return to_api(row)


def delete_record(session: Session, record_id: str) -> bool:
    row = session.get(VerificationRecordRow, record_id)
    if row is None:
        return False
    session.delete(row)
    session.flush()
    return True
