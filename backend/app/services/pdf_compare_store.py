from __future__ import annotations

import re
import secrets
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.pdf_compare import PdfCompareTaskRow
from app.services.pdf_compare.engine import compare_pdf_bytes
from app.services.records import ApiError

MAX_BYTES = 40 * 1024 * 1024
TASK_ID = re.compile(r"^PC-[0-9A-F]{8}$")
REVIEW_STATUSES = {"unreviewed", "confirmed", "rejected"}


def new_task_id() -> str:
    return f"PC-{secrets.token_hex(4).upper()}"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _name(raw: str) -> str:
    name = Path(raw or "").name.strip() or "document.pdf"
    return name[:300]


def run_task(
    session: Session,
    settings: Settings,
    *,
    old_name: str,
    new_name: str,
    old_bytes: bytes,
    new_bytes: bytes,
) -> dict:
    if len(old_bytes) > MAX_BYTES or len(new_bytes) > MAX_BYTES:
        raise ApiError(413, "payload_too_large", "单个 PDF 不能超过 40MB")
    if not old_bytes or not new_bytes:
        raise ApiError(400, "validation_error", "旧平台 PDF 和新平台 PDF 都不能为空")

    task_id = new_task_id()
    root = Path(settings.pdf_compare_dir)
    folder = root / task_id
    folder.mkdir(parents=True, exist_ok=True)
    old_path = folder / "old.pdf"
    new_path = folder / "new.pdf"
    old_path.write_bytes(old_bytes)
    new_path.write_bytes(new_bytes)

    now = _now()
    row = PdfCompareTaskRow(
        id=task_id,
        created_at=now,
        updated_at=now,
        finished_at=None,
        status="running",
        verdict="无法判定",
        old_file_name=_name(old_name),
        new_file_name=_name(new_name),
        old_size=len(old_bytes),
        new_size=len(new_bytes),
        old_sha256="",
        new_sha256="",
        old_path=str(old_path),
        new_path=str(new_path),
        error_message="",
        result_json=None,
        reviews_json={},
    )
    session.add(row)
    session.flush()

    try:
        result = compare_pdf_bytes(
            old_bytes,
            new_bytes,
            task_id=task_id,
            old_name=row.old_file_name,
            new_name=row.new_file_name,
            heatmap_dir=folder / "heatmaps",
        )
        row.status = "succeeded"
        row.error_message = ""
    except Exception as exc:
        result = {
            "id": task_id,
            "status": "failed",
            "verdict": "无法判定",
            "statement": "比对过程失败。不能把失败当成两份 PDF 一致。",
            "oldFile": {"name": row.old_file_name, "size": len(old_bytes), "sha256": "", "pageCount": 0, "pdfVersion": ""},
            "newFile": {"name": row.new_file_name, "size": len(new_bytes), "sha256": "", "pageCount": 0, "pdfVersion": ""},
            "summary": {
                "oldPageCount": 0,
                "newPageCount": 0,
                "matchedPages": 0,
                "addedPages": 0,
                "missingPages": 0,
                "splitMergeCandidates": 0,
                "diffCount": 0,
                "highRiskCount": 0,
                "reviewCount": 0,
                "coverage": {
                    "text": "failed",
                    "tables": "failed",
                    "vectors": "failed",
                    "images": "failed",
                    "visual": "failed",
                    "ocr": "failed",
                    "qr": "failed",
                    "notes": [f"引擎异常：{type(exc).__name__}"],
                },
            },
            "pageMatches": [],
            "diffs": [],
            "preflight": {
                "old": {"ok": False, "error": "比对未完成"},
                "new": {"ok": False, "error": "比对未完成"},
            },
            "limitations": [],
            "error": type(exc).__name__,
        }
        row.status = "failed"
        row.error_message = type(exc).__name__
    finished = _now()
    result["status"] = row.status
    result["createdAt"] = now.isoformat()
    result["finishedAt"] = finished.isoformat()
    result["reviews"] = {}
    row.finished_at = finished
    row.updated_at = finished
    row.verdict = str(result.get("verdict") or "无法判定")
    row.old_sha256 = str((result.get("oldFile") or {}).get("sha256") or "")
    row.new_sha256 = str((result.get("newFile") or {}).get("sha256") or "")
    row.result_json = result
    session.flush()
    return _public(row)


def _public(row: PdfCompareTaskRow) -> dict:
    payload = dict(row.result_json or {})
    payload["id"] = row.id
    payload["status"] = row.status
    payload["verdict"] = row.verdict or payload.get("verdict") or "无法判定"
    payload["createdAt"] = row.created_at.isoformat()
    payload["finishedAt"] = row.finished_at.isoformat() if row.finished_at else None
    payload["reviews"] = row.reviews_json or {}
    if row.error_message and not payload.get("error"):
        payload["error"] = row.error_message
    return payload


def _summary(row: PdfCompareTaskRow) -> dict:
    result = row.result_json or {}
    summary = result.get("summary") or {}
    return {
        "id": row.id,
        "status": row.status,
        "verdict": row.verdict,
        "createdAt": row.created_at.isoformat(),
        "finishedAt": row.finished_at.isoformat() if row.finished_at else None,
        "oldFileName": row.old_file_name,
        "newFileName": row.new_file_name,
        "diffCount": summary.get("diffCount") or 0,
        "highRiskCount": summary.get("highRiskCount") or 0,
        "reviewCount": summary.get("reviewCount") or 0,
    }


def get_task(session: Session, task_id: str) -> dict | None:
    if not TASK_ID.match(task_id):
        raise ApiError(400, "validation_error", "任务编号格式不正确")
    row = session.get(PdfCompareTaskRow, task_id)
    if row is None:
        return None
    return _public(row)


def get_heatmap_file(session: Session, settings: Settings, task_id: str, name: str) -> Path:
    if not TASK_ID.match(task_id):
        raise ApiError(400, "validation_error", "任务编号格式不正确")
    safe = Path(name).name
    if not safe.endswith(".png") or ".." in name:
        raise ApiError(400, "validation_error", "热力图文件名不正确")
    row = session.get(PdfCompareTaskRow, task_id)
    if row is None:
        raise ApiError(404, "not_found", "未找到比对任务")
    path = Path(settings.pdf_compare_dir) / task_id / "heatmaps" / safe
    if not path.is_file():
        raise ApiError(404, "not_found", "未找到热力图")
    return path


def list_tasks(session: Session, limit: int = 20) -> list[dict]:
    rows = session.scalars(
        select(PdfCompareTaskRow).order_by(PdfCompareTaskRow.created_at.desc()).limit(limit)
    ).all()
    return [_summary(row) for row in rows]


def set_review(session: Session, task_id: str, diff_id: str, status: str, note: str) -> dict:
    if not TASK_ID.match(task_id):
        raise ApiError(400, "validation_error", "任务编号格式不正确")
    if status not in REVIEW_STATUSES:
        raise ApiError(400, "validation_error", "复核状态只能是 unreviewed、confirmed 或 rejected")
    row = session.get(PdfCompareTaskRow, task_id)
    if row is None:
        raise ApiError(404, "not_found", "未找到比对任务")
    diffs = (row.result_json or {}).get("diffs") or []
    if not any(item.get("id") == diff_id for item in diffs):
        raise ApiError(404, "not_found", "未找到差异条目")
    reviews = dict(row.reviews_json or {})
    reviews[diff_id] = {
        "status": status,
        "note": (note or "")[:500],
        "updatedAt": _now().isoformat(),
    }
    row.reviews_json = reviews
    row.updated_at = _now()
    session.flush()
    return _public(row)
