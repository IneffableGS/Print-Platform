from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.batch import BatchJobEventRow, BatchJobFindingRow, BatchJobItemRow, BatchJobRow

_LEGACY_STATUS = {
    "SUCCESS": "COMPLETED",
    "PARTIAL": "COMPLETED_WITH_ERRORS",
}
_BLOCKERS = {"ContNo", "AppntName", "AppntIDNo", "InsuredName", "InsuredIDNo", "Amnt"}
_OPEN_STATUSES = {"PENDING", "RUNNING", "CANCELLING"}

JOB_STATUSES = {
    "PENDING",
    "RUNNING",
    "COMPLETED",
    "COMPLETED_WITH_ERRORS",
    "FAILED",
    "CANCELLING",
    "CANCELLED",
    "INTERRUPTED",
}
ITEM_STATUSES = {
    "PENDING",
    "RUNNING",
    "SUCCESS",
    "FAILED",
    "SKIPPED",
    "INTERRUPTED",
}
JOB_TRANSITIONS: dict[str, set[str]] = {
    "PENDING": {"PENDING", "RUNNING", "CANCELLING", "CANCELLED", "FAILED", "INTERRUPTED"},
    "RUNNING": {
        "RUNNING",
        "COMPLETED",
        "COMPLETED_WITH_ERRORS",
        "FAILED",
        "CANCELLING",
        "CANCELLED",
        "INTERRUPTED",
    },
    "CANCELLING": {"CANCELLING", "CANCELLED", "INTERRUPTED"},
    "COMPLETED": {"COMPLETED"},
    "COMPLETED_WITH_ERRORS": {"COMPLETED_WITH_ERRORS", "RUNNING"},
    "FAILED": {"FAILED", "RUNNING"},
    "CANCELLED": {"CANCELLED"},
    "INTERRUPTED": {"INTERRUPTED", "RUNNING"},
}
ITEM_TRANSITIONS: dict[str, set[str]] = {
    "PENDING": {"PENDING", "RUNNING", "SKIPPED", "FAILED", "INTERRUPTED"},
    "RUNNING": {"RUNNING", "SUCCESS", "FAILED", "INTERRUPTED", "SKIPPED"},
    "SUCCESS": {"SUCCESS"},
    "FAILED": {"FAILED", "PENDING", "SKIPPED"},
    "SKIPPED": {"SKIPPED", "PENDING"},
    "INTERRUPTED": {"INTERRUPTED", "PENDING", "SKIPPED"},
}

_SECTION_MAP = {
    "table_data": "保单表格数据",
    "graphic": "印章与图形视觉",
    "qr": "二维码与条码",
    "page_structure": "页面结构与页序",
    "layout": "版式与字体格式",
    "technical": "版式与字体格式",
    "numeric": "正文条款与数值",
    "business_content": "正文条款与数值",
    "text": "正文条款与数值",
    "pdf_object": "PDF 对象与电子签章",
    "acroform": "PDF 对象与电子签章",
    "signature": "PDF 对象与电子签章",
    "integrity": "PDF 对象与电子签章",
    "undetermined": "待确认页面",
}
_MAX_COMPARE_FINDINGS_PER_ITEM = 500


class InvalidStateTransitionError(ValueError):
    """Raised when a job or item status transition violates the lifecycle state machine."""


def public_status(status: str) -> str:
    return _LEGACY_STATUS.get(status or "", status or "")


def stored_statuses(status: str | None) -> list[str] | None:
    if not status:
        return None
    wanted = status.strip()
    aliases = [wanted]
    for old, new in _LEGACY_STATUS.items():
        if new == wanted and old not in aliases:
            aliases.append(old)
    return aliases


def transition_job_status(job: BatchJobRow, target_status: str) -> str:
    if target_status not in JOB_STATUSES:
        raise InvalidStateTransitionError(f"未知任务状态: {target_status}")
    current = public_status(job.status) or "PENDING"
    allowed = JOB_TRANSITIONS.get(current, set())
    if target_status not in allowed:
        raise InvalidStateTransitionError(f"非法任务状态迁移: {current} -> {target_status}")
    job.status = target_status
    return target_status


def transition_item_status(item: BatchJobItemRow, target_status: str) -> str:
    if target_status not in ITEM_STATUSES:
        raise InvalidStateTransitionError(f"未知合同状态: {target_status}")
    current = (item.status or "PENDING").strip()
    allowed = ITEM_TRANSITIONS.get(current, set())
    if target_status not in allowed:
        raise InvalidStateTransitionError(f"非法合同状态迁移: {current} -> {target_status}")
    item.status = target_status
    return target_status


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _new_id(prefix: str) -> str:
    return f"{prefix}-{secrets.token_hex(4)}"


def add_event(
    session: Session,
    job_id: str,
    stage: str,
    message: str,
    *,
    item_id: str | None = None,
    level: str = "info",
    detail: str = "",
) -> BatchJobEventRow:
    row = BatchJobEventRow(
        id=_new_id("EV"),
        job_id=job_id,
        item_id=item_id,
        at=_now(),
        level=level,
        stage=stage,
        message=message[:500],
        detail=(detail or "")[:8000],
    )
    session.add(row)
    return row


def _map_compare_diff_type(raw_type: str, kind: str, old_text: str, new_text: str) -> str:
    if kind in {"insert", "added", "added_qr"} or (not old_text.strip() and new_text.strip()):
        return "added"
    if kind in {"delete", "missing", "missing_qr"} or (old_text.strip() and not new_text.strip()):
        return "deleted"
    if raw_type in {"layout", "technical"}:
        return "format"
    if raw_type == "page_structure":
        return "structure"
    return "modified"


def _map_compare_severity(raw_type: str, risk: str) -> str:
    if risk == "high":
        if raw_type in {
            "numeric",
            "business_content",
            "table_data",
            "qr",
            "page_structure",
            "pdf_object",
            "graphic",
        }:
            return "blocker"
        return "major"
    if risk == "medium":
        return "major"
    return "minor"


def _compare_diff_label(diff: dict[str, Any], section: str) -> str:
    evidence = diff.get("evidence") if isinstance(diff.get("evidence"), dict) else {}
    year = evidence.get("year")
    column = evidence.get("column")
    kind = str(evidence.get("kind") or "")
    old_page = diff.get("oldPage")
    new_page = diff.get("newPage")
    if year and column:
        return f"表格差异（第{year}年 · {column}）"[:120]
    if year:
        return f"表格差异（第{year}年）"[:120]
    if kind == "digital_signature":
        return f"数字签章异常（旧P.{old_page or '-'} / 新P.{new_page or '-'}）"
    if kind == "attachment":
        return "嵌入附件差异（文档级）"
    if kind == "acroform_field":
        return f"交互表单域差异（旧P.{old_page or '-'} / 新P.{new_page or '-'}）"
    if kind == "hyperlink":
        return f"超链接差异（旧P.{old_page or '-'} / 新P.{new_page or '-'}）"
    if kind == "ocg_layer":
        return "可选图层（OCG）差异（文档级）"
    if kind == "font_encoding_cmap":
        return f"字体编码 CMap 损坏（旧P.{old_page or '-'} / 新P.{new_page or '-'}）"
    if kind == "page_geometry":
        return f"页面几何盒子异动（旧P.{old_page or '-'} / 新P.{new_page or '-'}）"
    if kind == "missing":
        return f"缺失页面（旧P.{old_page or '-'}）"
    if kind == "added":
        return f"新增页面（新P.{new_page or '-'}）"
    if kind == "reordered":
        return "页面顺序变化"
    if kind == "font":
        return f"字体/字号变化（旧P.{old_page or '-'} / 新P.{new_page or '-'}）"
    if kind in {"position", "visual_shift"}:
        return f"版式位移（旧P.{old_page or '-'} / 新P.{new_page or '-'}）"
    if kind == "visual_content":
        return f"视觉内容差异（旧P.{old_page or '-'} / 新P.{new_page or '-'}）"
    if kind in {"missing_qr", "added_qr"}:
        return f"二维码差异（旧P.{old_page or '-'} / 新P.{new_page or '-'}）"
    return f"{section}差异（旧P.{old_page or '-'} / 新P.{new_page or '-'}）"[:120]


def _compare_diff_basis(diff: dict[str, Any]) -> str:
    evidence = diff.get("evidence") if isinstance(diff.get("evidence"), dict) else {}
    parts = [
        f"引擎方法：{diff.get('method') or 'pdf-compare'}",
        f"置信度：{diff.get('confidence') if diff.get('confidence') is not None else '—'}",
    ]
    if evidence.get("kind"):
        parts.append(f"判定类型：{evidence['kind']}")
    if evidence.get("note"):
        parts.append(str(evidence["note"]))
    elif evidence.get("reason"):
        parts.append(str(evidence["reason"]))
    return "；".join(parts)[:2000]


def findings_from_checks(
    checks: list[dict[str, Any]] | None,
    compare_diffs: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for check in checks or []:
        if not isinstance(check, dict):
            continue
        status = str(check.get("status") or "")
        if status in {"MATCH", "OLD_MATCH_XML_ONLY", "NEW_MATCH_XML_ONLY", "XML_ONLY"}:
            continue
        new_value = str(check.get("newPdfValue") or "")
        old_value = str(check.get("oldPdfValue") or "")
        if "FORMAT" in status:
            diff_type = "format"
        elif not new_value.strip() and old_value.strip():
            diff_type = "missing"
        elif not old_value.strip() and new_value.strip():
            diff_type = "added"
        else:
            diff_type = "modified"
        field_key = str(check.get("fieldKey") or "")
        exempted = bool(check.get("exempted"))
        severity = "blocker" if field_key in _BLOCKERS else "major"
        exempt_name = str(check.get("exemptRuleName") or "白名单")
        exempt_reason = str(check.get("exemptReason") or "")
        rows.append(
            {
                "compareDiffId": "",
                "fieldKey": field_key,
                "fieldLabel": str(check.get("fieldLabel") or field_key),
                "section": "核心保单字段",
                "oldValue": old_value,
                "newValue": new_value,
                "xmlValue": str(check.get("xmlValue") or ""),
                "diffType": diff_type,
                "severity": severity,
                "oldPage": check.get("oldPage") or check.get("page"),
                "newPage": check.get("newPage") or check.get("page"),
                "positionJson": {
                    "source": "core_field_check",
                    "fieldKey": field_key,
                    "status": status,
                    "exempted": exempted,
                    "exemptRuleId": check.get("exemptRuleId"),
                    "exemptRuleName": check.get("exemptRuleName"),
                    "exemptReason": check.get("exemptReason"),
                    "evidenceOldPath": check.get("evidenceOldPath"),
                    "evidenceNewPath": check.get("evidenceNewPath"),
                },
                "isRuleException": not exempted,
                "needsReview": not exempted,
                "basis": (
                    f"[白名单豁免：{exempt_name}] {exempt_reason}"
                    if exempted
                    else str(check.get("note") or status)
                ),
                "status": "exempted" if exempted else "open",
            }
        )

    if compare_diffs:
        from app.services.ignore_rules import _diff_overlaps_check, is_blocking_check

        active_checks = [
            c for c in (checks or []) if isinstance(c, dict) and is_blocking_check(c)
        ]
        rank = {"high": 0, "medium": 1, "low": 2}
        ordered = sorted(
            (d for d in compare_diffs if isinstance(d, dict)),
            key=lambda d: (rank.get(str(d.get("risk") or "low"), 3), str(d.get("id") or "")),
        )
        for diff in ordered[:_MAX_COMPARE_FINDINGS_PER_ITEM]:
            exempted = bool(diff.get("exempted"))
            if not exempted and active_checks and any(_diff_overlaps_check(diff, c) for c in active_checks):
                continue
            raw_type = str(diff.get("diffType") or "text")
            risk = str(diff.get("risk") or "low")
            evidence = diff.get("evidence") if isinstance(diff.get("evidence"), dict) else {}
            kind = str(evidence.get("kind") or "")
            old_text = str(diff.get("oldText") or "")
            new_text = str(diff.get("newText") or "")
            section = _SECTION_MAP.get(raw_type, "合同正文")
            diff_type = _map_compare_diff_type(raw_type, kind, old_text, new_text)
            severity = _map_compare_severity(raw_type, risk)
            is_rule_exc = not exempted and (
                raw_type in {"numeric", "business_content", "table_data", "qr", "page_structure", "pdf_object"}
                or (raw_type == "graphic" and risk == "high")
            )
            basis_text = _compare_diff_basis(diff)
            if exempted:
                exempt_name = str(diff.get("exemptRuleName") or "白名单")
                exempt_reason = str(diff.get("exemptReason") or "")
                basis_text = f"[白名单豁免：{exempt_name}] {exempt_reason}；{basis_text}"[:2000]
            rows.append(
                {
                    "compareDiffId": str(diff.get("id") or ""),
                    "fieldKey": str(diff.get("id") or raw_type)[:64],
                    "fieldLabel": _compare_diff_label(diff, section),
                    "section": section,
                    "oldValue": old_text[:2000],
                    "newValue": new_text[:2000],
                    "xmlValue": "",
                    "diffType": diff_type,
                    "severity": severity,
                    "oldPage": diff.get("oldPage"),
                    "newPage": diff.get("newPage"),
                    "positionJson": {
                        "source": "pdf_compare_engine",
                        "engineDiffType": raw_type,
                        "risk": risk,
                        "method": diff.get("method"),
                        "confidence": diff.get("confidence"),
                        "oldBBox": diff.get("oldBBox"),
                        "newBBox": diff.get("newBBox"),
                        "evidence": evidence,
                        "exempted": exempted,
                        "exemptRuleId": diff.get("exemptRuleId"),
                        "exemptRuleName": diff.get("exemptRuleName"),
                        "exemptReason": diff.get("exemptReason"),
                        "evidenceOldPath": diff.get("evidenceOldPath"),
                        "evidenceNewPath": diff.get("evidenceNewPath"),
                    },
                    "isRuleException": is_rule_exc,
                    "needsReview": False if exempted else bool(diff.get("needsReview", True)),
                    "basis": basis_text,
                    "status": "exempted" if exempted else "open",
                }
            )
    return rows


def write_findings(
    session: Session,
    *,
    job_id: str,
    item_id: str,
    verification_record_id: str | None,
    checks: list[dict[str, Any]] | None,
    compare_diffs: list[dict[str, Any]] | None = None,
) -> list[BatchJobFindingRow]:
    written: list[BatchJobFindingRow] = []
    for finding in findings_from_checks(checks, compare_diffs):
        row = BatchJobFindingRow(
            id=_new_id("FD"),
            job_id=job_id,
            item_id=item_id,
            verification_record_id=verification_record_id,
            compare_diff_id=finding["compareDiffId"],
            field_key=finding["fieldKey"],
            field_label=finding["fieldLabel"],
            section=finding["section"],
            old_value=finding["oldValue"],
            new_value=finding["newValue"],
            xml_value=finding["xmlValue"],
            diff_type=finding["diffType"],
            severity=finding["severity"],
            old_page=finding["oldPage"],
            new_page=finding["newPage"],
            position_json=finding["positionJson"],
            is_rule_exception=1 if finding["isRuleException"] else 0,
            needs_review=1 if finding["needsReview"] else 0,
            basis=finding["basis"],
            status=str(finding.get("status") or "open"),
        )
        session.add(row)
        written.append(row)
    return written


def apply_finding_counts(item: BatchJobItemRow, findings: list[BatchJobFindingRow]) -> None:
    active = [row for row in findings if (row.status or "open") != "exempted"]
    item.diff_count = len(active)
    item.blocker_count = sum(1 for row in active if row.severity == "blocker")
    item.major_count = sum(1 for row in active if row.severity == "major")
    item.minor_count = sum(1 for row in active if row.severity == "minor")
    item.issue_count = item.blocker_count + item.major_count
    if item.blocker_count:
        item.severity = "blocker"
    elif item.major_count:
        item.severity = "major"
    elif item.minor_count:
        item.severity = "minor"
    else:
        item.severity = "none"


def summarize_counts_only(job: BatchJobRow, items: list[BatchJobItemRow]) -> None:
    job.success_items = sum(1 for row in items if row.status == "SUCCESS")
    job.failed_items = sum(1 for row in items if row.status == "FAILED")
    job.skipped_items = sum(1 for row in items if row.status == "SKIPPED")
    job.interrupted_items = sum(1 for row in items if row.status == "INTERRUPTED")
    job.pending_items = sum(1 for row in items if row.status == "PENDING")
    job.running_items = sum(1 for row in items if row.status == "RUNNING")
    job.total_items = len(items)
    job.diff_count = sum(int(row.diff_count or 0) for row in items)
    job.issue_count = sum(int(row.issue_count or 0) for row in items)
    terminal = job.success_items + job.failed_items + job.skipped_items + job.interrupted_items
    job.progress = 100 if not items else int(terminal * 100 / len(items))
    if not job.error_summary:
        first_err = next(
            (row.error_message for row in items if row.status in {"FAILED", "INTERRUPTED"} and row.error_message),
            "",
        )
        if first_err:
            job.error_summary = first_err[:2000]


def refresh_job_counts(session: Session, job_id: str) -> BatchJobRow | None:
    job = session.get(BatchJobRow, job_id)
    if job is None:
        return None
    items = list(session.scalars(select(BatchJobItemRow).where(BatchJobItemRow.job_id == job_id)).all())
    summarize_counts_only(job, items)
    now = _now()
    job.updated_at = now
    if job.started_at is not None and job.finished_at is None:
        job.duration_ms = max(0, int((now - _as_utc(job.started_at)).total_seconds() * 1000))
    return job


def summarize_job(job: BatchJobRow, items: list[BatchJobItemRow]) -> None:
    summarize_counts_only(job, items)
    now = _now()
    current_pub = public_status(job.status)
    if current_pub in {"CANCELLING", "CANCELLED"}:
        transition_job_status(job, "CANCELLED")
    elif current_pub == "INTERRUPTED":
        # Preserve INTERRUPTED if stale-job recovery raced with a finishing worker.
        pass
    elif job.failed_items or job.interrupted_items:
        transition_job_status(job, "COMPLETED_WITH_ERRORS")
    else:
        transition_job_status(job, "COMPLETED")
    job.finished_at = now
    job.updated_at = now
    if job.started_at is not None:
        job.duration_ms = max(0, int((now - _as_utc(job.started_at)).total_seconds() * 1000))


def recover_interrupted_jobs(session: Session, *, settings: Any | None = None) -> int:
    """Mark jobs that were still open when the process stopped. Do not call them successful."""
    jobs = list(
        session.scalars(select(BatchJobRow).where(BatchJobRow.status.in_(_OPEN_STATUSES))).all()
    )
    recovered = 0
    now = _now()
    for job in jobs:
        items = list(
            session.scalars(select(BatchJobItemRow).where(BatchJobItemRow.job_id == job.id)).all()
        )
        for item in items:
            if item.status in {"PENDING", "RUNNING"}:
                transition_item_status(item, "INTERRUPTED")
                item.error_message = item.error_message or "服务重启时该合同尚未完成，未自动重跑"
                item.updated_at = now
                item.finished_at = item.finished_at or now
        transition_job_status(job, "INTERRUPTED")
        job.error_summary = job.error_summary or "服务重启时任务仍在执行，已标为中断，未当作成功"
        job.finished_at = job.finished_at or now
        job.updated_at = now
        summarize_counts_only(job, items)
        if job.started_at is not None:
            job.duration_ms = max(0, int((now - _as_utc(job.started_at)).total_seconds() * 1000))
        add_event(
            session,
            job.id,
            "recover",
            "服务重启，未完成的任务标为中断",
            level="warning",
        )
        recovered += 1
    if recovered:
        try:
            from app.core.config import Settings
            from app.services.alert_notify import notify_jobs_interrupted

            notify_jobs_interrupted(session, settings or Settings(), jobs)
        except Exception:  # noqa: BLE001
            # 告警失败不影响中断标记落库
            pass
        session.commit()
    return recovered


def recover_stale_running_jobs(session: Session, stale_minutes: int) -> int:
    """Mark open jobs that have not updated past stale_minutes as INTERRUPTED."""
    if stale_minutes <= 0:
        return 0
    now = _now()
    cutoff = now - timedelta(minutes=stale_minutes)
    jobs = list(
        session.scalars(select(BatchJobRow).where(BatchJobRow.status.in_(_OPEN_STATUSES))).all()
    )
    recovered = 0
    for job in jobs:
        last_touch = _as_utc(job.updated_at or job.created_at)
        if last_touch >= cutoff:
            continue
        items = list(
            session.scalars(select(BatchJobItemRow).where(BatchJobItemRow.job_id == job.id)).all()
        )
        for item in items:
            if item.status in {"PENDING", "RUNNING"}:
                transition_item_status(item, "INTERRUPTED")
                item.error_message = item.error_message or f"合同执行超过 {stale_minutes} 分钟未更新，已标记为中断"
                item.updated_at = now
                item.finished_at = item.finished_at or now
        transition_job_status(job, "INTERRUPTED")
        job.error_summary = job.error_summary or f"任务超过 {stale_minutes} 分钟未更新，已标记为中断"
        job.finished_at = job.finished_at or now
        job.updated_at = now
        summarize_counts_only(job, items)
        if job.started_at is not None:
            job.duration_ms = max(0, int((now - _as_utc(job.started_at)).total_seconds() * 1000))
        add_event(
            session,
            job.id,
            "recover",
            f"任务超过 {stale_minutes} 分钟未响应，已标记为中断",
            level="warning",
        )
        recovered += 1
    if recovered:
        session.commit()
    return recovered
