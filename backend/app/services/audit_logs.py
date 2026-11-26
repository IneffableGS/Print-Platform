from __future__ import annotations

import secrets
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.audit import AuditLogRow

AUDIT_ACTIONS = (
    "ARCHIVE_RECORD",
    "UPDATE_RECORD",
    "SOFT_DELETE_RECORD",
    "RESTORE_RECORD",
    "TRIGGER_BATCH",
    "RESUME_BATCH",
    "CANCEL_BATCH",
    "UPDATE_SETTINGS",
    "CREATE_IGNORE_RULE",
    "UPDATE_IGNORE_RULE",
    "DELETE_IGNORE_RULE",
    "EXPORT_RECORDS",
    "CLEANUP_FILES",
    "ALERT_EMAIL",
)


def _new_audit_id(now: datetime) -> str:
    stamp = now.astimezone(timezone.utc).strftime("%Y%m%d")
    return f"AL-{stamp}-{secrets.token_hex(4).upper()}"


def _iso(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def to_api(row: AuditLogRow) -> dict[str, Any]:
    return {
        "id": row.id,
        "operator": row.operator,
        "action": row.action,
        "targetType": row.target_type,
        "targetId": row.target_id,
        "detail": row.detail if isinstance(row.detail, dict) else {},
        "createdAt": _iso(row.created_at),
    }


def record_audit_log(
    session: Session,
    *,
    operator: str,
    action: str,
    target_type: str,
    target_id: str,
    detail: dict[str, Any] | None = None,
) -> AuditLogRow:
    now = datetime.now(timezone.utc)
    row = AuditLogRow(
        id=_new_audit_id(now),
        operator=(operator or "未署名复核人").strip()[:200] or "未署名复核人",
        action=(action or "UNKNOWN").strip()[:64],
        target_type=(target_type or "").strip()[:64],
        target_id=(target_id or "-").strip()[:200] or "-",
        detail=detail if isinstance(detail, dict) else {},
        created_at=now,
    )
    session.add(row)
    session.flush()
    return row


def list_audit_logs(
    session: Session,
    *,
    action: str | None = None,
    operator: str | None = None,
    query: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[dict[str, Any]], int]:
    stmt = select(AuditLogRow)
    if action and action.strip() and action != "ALL":
        stmt = stmt.where(AuditLogRow.action == action.strip())
    if operator and operator.strip():
        op_needle = f"%{operator.strip()}%"
        stmt = stmt.where(AuditLogRow.operator.ilike(op_needle))
    if query and query.strip():
        needle = f"%{query.strip()}%"
        stmt = stmt.where(
            or_(
                AuditLogRow.id.ilike(needle),
                AuditLogRow.operator.ilike(needle),
                AuditLogRow.action.ilike(needle),
                AuditLogRow.target_type.ilike(needle),
                AuditLogRow.target_id.ilike(needle),
            )
        )
    total = int(session.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    clamped = max(1, min(int(limit), 200))
    safe_offset = max(0, int(offset))
    rows = session.scalars(
        stmt.order_by(AuditLogRow.created_at.desc(), AuditLogRow.id.desc())
        .limit(clamped)
        .offset(safe_offset)
    ).all()
    return [to_api(row) for row in rows], total
