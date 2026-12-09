"""Core-fields-only batch processing report builder.

Business rule:
Batch processing reports focus strictly on core policy fields.
As long as all evaluated core fields are consistent (or explicitly exempted),
the compared electronic policy is judged CONSISTENT regardless of non-core
layout/text/visual/object diffs.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.batch import BatchJobFindingRow, BatchJobItemRow, BatchJobRow
from app.models.records import VerificationRecordRow
from app.services.batch_audit import public_status
from app.services.final_verify import DEFAULT_CORE_FIELDS, parse_core_fields
from app.services.workbench_settings import get_focus_fields

REPORT_VERSION = "1.0"
REPORT_SCOPE = "core_fields_only"
REPORT_SCOPE_RULE = (
    "仅关注核心字段，只要核心字段全部一致（含白名单豁免），即判定该电子保单一致"
)

_CONSISTENT_CHECK_STATUSES = frozenset(
    {"MATCH", "OLD_MATCH_XML_ONLY", "NEW_MATCH_XML_ONLY", "XML_ONLY"}
)

_EXECUTION_VERDICT_LABELS = {
    "FAILED": "执行失败",
    "INTERRUPTED": "已中断",
    "SKIPPED": "已跳过",
    "PENDING": "排队中",
    "RUNNING": "执行中",
}


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def evaluate_core_fields(
    checks_snapshot: list[dict[str, Any]] | None,
    *,
    focus_fields: list[str] | None = None,
) -> dict[str, Any]:
    """Evaluate policy consistency strictly from core fields.

    Returns:
      - consistent: bool (True iff all evaluated core fields match or are exempted)
      - verdict: "CONSISTENT" | "INCONSISTENT"
      - verdictLabel: "一致" | "不一致"
      - focusFields: list[str]
      - coreFieldSummary: { total, matched, exempted, diff }
      - coreFields: list[dict]
      - diffCoreFields: list[dict]
    """
    focus = parse_core_fields(focus_fields) if focus_fields is not None else list(DEFAULT_CORE_FIELDS)
    raw_checks = [c for c in (checks_snapshot or []) if isinstance(c, dict)]

    # Prefer configured focusFields; if none of the snapshot keys overlap, fall back to all core checks.
    focus_set = set(focus)
    selected = [c for c in raw_checks if str(c.get("fieldKey") or "") in focus_set]
    if not selected:
        selected = raw_checks

    core_fields: list[dict[str, Any]] = []
    diff_core_fields: list[dict[str, Any]] = []
    matched_count = 0
    exempted_count = 0

    for check in selected:
        field_key = str(check.get("fieldKey") or "")
        field_label = str(check.get("fieldLabel") or field_key)
        status = str(check.get("status") or "")
        exempted = bool(check.get("exempted"))
        is_match = status in _CONSISTENT_CHECK_STATUSES
        is_consistent = is_match or exempted

        if exempted:
            exempted_count += 1
        elif is_match:
            matched_count += 1

        entry: dict[str, Any] = {
            "fieldKey": field_key,
            "fieldLabel": field_label,
            "oldValue": str(check.get("oldPdfValue") or ""),
            "newValue": str(check.get("newPdfValue") or ""),
            "consistent": is_consistent,
            "status": "EXEMPTED" if exempted else ("MATCH" if is_match else (status or "DIFF")),
            "rawStatus": status,
            "exempted": exempted,
            "oldPage": check.get("oldPage") or check.get("page"),
            "newPage": check.get("newPage") or check.get("page"),
            "note": str(check.get("exemptReason") or check.get("note") or ""),
        }
        core_fields.append(entry)
        if not is_consistent:
            diff_core_fields.append(entry)

    consistent = len(diff_core_fields) == 0
    return {
        "reportScope": REPORT_SCOPE,
        "scopeRule": REPORT_SCOPE_RULE,
        "consistent": consistent,
        "verdict": "CONSISTENT" if consistent else "INCONSISTENT",
        "verdictLabel": "一致" if consistent else "不一致",
        "focusFields": focus,
        "coreFieldSummary": {
            "total": len(core_fields),
            "matched": matched_count,
            "exempted": exempted_count,
            "diff": len(diff_core_fields),
        },
        "coreFields": core_fields,
        "diffCoreFields": diff_core_fields,
    }


def _evaluate_from_core_findings_fallback(
    findings: list[BatchJobFindingRow],
    *,
    focus_fields: list[str],
) -> dict[str, Any]:
    """Fallback when VerificationRecordRow is missing: inspect core-field findings only."""
    focus_set = set(focus_fields)
    core_findings = [
        f
        for f in findings
        if (f.section or "") == "核心保单字段"
        or (isinstance(f.position_json, dict) and f.position_json.get("source") == "core_field_check")
    ]
    if focus_set and any((f.field_key or "") in focus_set for f in core_findings):
        core_findings = [f for f in core_findings if (f.field_key or "") in focus_set]

    core_fields: list[dict[str, Any]] = []
    diff_core_fields: list[dict[str, Any]] = []
    exempted_count = 0

    for f in core_findings:
        exempted = (f.status or "open") == "exempted"
        if exempted:
            exempted_count += 1
        entry: dict[str, Any] = {
            "fieldKey": f.field_key or "",
            "fieldLabel": f.field_label or f.field_key or "",
            "oldValue": f.old_value or "",
            "newValue": f.new_value or "",
            "consistent": exempted,
            "status": "EXEMPTED" if exempted else "DIFF",
            "rawStatus": str(
                (f.position_json or {}).get("status")
                if isinstance(f.position_json, dict)
                else ""
            ),
            "exempted": exempted,
            "oldPage": f.old_page,
            "newPage": f.new_page,
            "note": f.basis or "",
        }
        core_fields.append(entry)
        if not exempted:
            diff_core_fields.append(entry)

    consistent = len(diff_core_fields) == 0
    return {
        "reportScope": REPORT_SCOPE,
        "scopeRule": REPORT_SCOPE_RULE,
        "consistent": consistent,
        "verdict": "CONSISTENT" if consistent else "INCONSISTENT",
        "verdictLabel": "一致" if consistent else "不一致",
        "focusFields": list(focus_fields),
        "coreFieldSummary": {
            "total": len(core_fields),
            "matched": 0,
            "exempted": exempted_count,
            "diff": len(diff_core_fields),
        },
        "coreFields": core_fields,
        "diffCoreFields": diff_core_fields,
    }


def build_single_policy_result_payload(
    record: dict[str, Any],
    *,
    focus_fields: list[str] | None = None,
    ai_result: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Enrich per-policy result.json uploaded to S3 with core-fields-only batch report fields.

    Preserves all existing VerificationRecord keys for backward compatibility while
    adding an explicit `batchReport` block and top-level core-field summary fields.
    """
    evaluation = evaluate_core_fields(
        record.get("checksSnapshot") if isinstance(record.get("checksSnapshot"), list) else [],
        focus_fields=focus_fields,
    )
    enriched = dict(record)
    enriched["reportScope"] = REPORT_SCOPE
    enriched["coreFieldsConsistent"] = evaluation["consistent"]
    enriched["coreFieldsVerdict"] = evaluation["verdict"]
    enriched["coreFieldsVerdictLabel"] = evaluation["verdictLabel"]
    enriched["batchReport"] = {
        "reportVersion": REPORT_VERSION,
        "reportScope": REPORT_SCOPE,
        "scopeRule": REPORT_SCOPE_RULE,
        "policyNo": str(record.get("policyNo") or ""),
        "verificationRecordId": str(record.get("id") or ""),
        "consistent": evaluation["consistent"],
        "verdict": evaluation["verdict"],
        "verdictLabel": evaluation["verdictLabel"],
        "focusFields": evaluation["focusFields"],
        "coreFieldSummary": evaluation["coreFieldSummary"],
        "coreFields": evaluation["coreFields"],
        "diffCoreFields": evaluation["diffCoreFields"],
    }
    if isinstance(ai_result, dict):
        if ai_result.get("llmAssist") is not None:
            enriched["llmAssist"] = ai_result["llmAssist"]
        if ai_result.get("finalVerify") is not None:
            enriched["finalVerify"] = ai_result["finalVerify"]
        if isinstance(ai_result.get("aiTrace"), list):
            enriched["aiTrace"] = ai_result["aiTrace"]
    return enriched


def build_batch_report(
    session: Session,
    job: BatchJobRow,
    *,
    items: list[BatchJobItemRow] | None = None,
    settings: Settings | None = None,
    focus_fields: list[str] | None = None,
) -> dict[str, Any]:
    """Build the standardized core-fields-only JSON report for a batch job."""
    resolved_items = (
        list(items)
        if items is not None
        else list(
            session.scalars(
                select(BatchJobItemRow)
                .where(BatchJobItemRow.job_id == job.id)
                .order_by(BatchJobItemRow.policy_no)
            ).all()
        )
    )

    if focus_fields is not None:
        resolved_focus = parse_core_fields(focus_fields)
    else:
        resolved_focus = get_focus_fields(session, settings or Settings())

    record_ids = [
        item.verification_record_id
        for item in resolved_items
        if item.verification_record_id
    ]
    records_by_id: dict[str, VerificationRecordRow] = {}
    if record_ids:
        rec_rows = list(
            session.scalars(
                select(VerificationRecordRow).where(VerificationRecordRow.id.in_(record_ids))
            ).all()
        )
        records_by_id = {row.id: row for row in rec_rows}

    item_ids_without_record = [
        item.id
        for item in resolved_items
        if item.status == "SUCCESS"
        and (not item.verification_record_id or item.verification_record_id not in records_by_id)
    ]
    findings_by_item: dict[str, list[BatchJobFindingRow]] = {}
    if item_ids_without_record:
        finding_rows = list(
            session.scalars(
                select(BatchJobFindingRow).where(
                    BatchJobFindingRow.item_id.in_(item_ids_without_record)
                )
            ).all()
        )
        for row in finding_rows:
            findings_by_item.setdefault(row.item_id, []).append(row)

    policies: list[dict[str, Any]] = []
    consistent_policies = 0
    inconsistent_policies = 0
    failed_policies = 0
    interrupted_policies = 0
    skipped_policies = 0
    pending_policies = 0
    total_core_checked = 0
    total_core_matched = 0
    total_core_exempted = 0
    total_core_diff = 0

    for item in resolved_items:
        exec_status = str(item.status or "PENDING")
        if exec_status == "SUCCESS":
            rec = records_by_id.get(item.verification_record_id or "")
            if rec is not None and isinstance(rec.checks_snapshot, list):
                ev = evaluate_core_fields(rec.checks_snapshot, focus_fields=resolved_focus)
            else:
                ev = _evaluate_from_core_findings_fallback(
                    findings_by_item.get(item.id, []),
                    focus_fields=resolved_focus,
                )
            if ev["consistent"]:
                consistent_policies += 1
            else:
                inconsistent_policies += 1
            summary_cf = ev["coreFieldSummary"]
            total_core_checked += int(summary_cf["total"])
            total_core_matched += int(summary_cf["matched"])
            total_core_exempted += int(summary_cf["exempted"])
            total_core_diff += int(summary_cf["diff"])

            policies.append(
                {
                    "policyNo": item.policy_no,
                    "itemId": item.id,
                    "verificationRecordId": item.verification_record_id,
                    "contractName": getattr(item, "contract_name", "") or "",
                    "executionStatus": exec_status,
                    "consistent": ev["consistent"],
                    "verdict": ev["verdict"],
                    "verdictLabel": ev["verdictLabel"],
                    "coreFieldSummary": summary_cf,
                    "coreFields": ev["coreFields"],
                    "diffCoreFields": ev["diffCoreFields"],
                    "oldPdfName": item.old_pdf_name or "",
                    "newPdfName": item.new_pdf_name or "",
                    "oldPageCount": int(getattr(item, "old_page_count", 0) or 0),
                    "newPageCount": int(getattr(item, "new_page_count", 0) or 0),
                    "durationMs": int(item.duration_ms or 0),
                    "pairingState": getattr(item, "pairing_state", None) or "PAIRED",
                    "skipReason": item.skip_reason or "",
                    "errorMessage": item.error_message or "",
                }
            )
        else:
            if exec_status == "FAILED":
                failed_policies += 1
                consistent_val: bool | None = False
            elif exec_status == "INTERRUPTED":
                interrupted_policies += 1
                consistent_val = False
            elif exec_status == "SKIPPED":
                skipped_policies += 1
                consistent_val = None
            else:
                pending_policies += 1
                consistent_val = None

            policies.append(
                {
                    "policyNo": item.policy_no,
                    "itemId": item.id,
                    "verificationRecordId": item.verification_record_id,
                    "contractName": getattr(item, "contract_name", "") or "",
                    "executionStatus": exec_status,
                    "consistent": consistent_val,
                    "verdict": exec_status,
                    "verdictLabel": _EXECUTION_VERDICT_LABELS.get(exec_status, exec_status),
                    "coreFieldSummary": {
                        "total": 0,
                        "matched": 0,
                        "exempted": 0,
                        "diff": 0,
                    },
                    "coreFields": [],
                    "diffCoreFields": [],
                    "oldPdfName": item.old_pdf_name or "",
                    "newPdfName": item.new_pdf_name or "",
                    "oldPageCount": int(getattr(item, "old_page_count", 0) or 0),
                    "newPageCount": int(getattr(item, "new_page_count", 0) or 0),
                    "durationMs": int(item.duration_ms or 0),
                    "pairingState": getattr(item, "pairing_state", None) or "PAIRED",
                    "skipReason": item.skip_reason or "",
                    "errorMessage": item.error_message or "",
                }
            )

    compared_policies = consistent_policies + inconsistent_policies
    consistency_rate = (
        round((consistent_policies / compared_policies) * 100.0, 2)
        if compared_policies > 0
        else 0.0
    )

    return {
        "reportVersion": REPORT_VERSION,
        "reportScope": REPORT_SCOPE,
        "scopeRule": REPORT_SCOPE_RULE,
        "generatedAt": _iso(datetime.now(timezone.utc)),
        "job": {
            "id": job.id,
            "name": job.name or job.id,
            "status": public_status(job.status),
            "trigger": job.trigger,
            "source": job.source or "",
            "actor": job.actor or "",
            "createdAt": _iso(job.created_at),
            "startedAt": _iso(job.started_at),
            "finishedAt": _iso(job.finished_at),
            "durationMs": int(job.duration_ms or 0),
            "rulesVersion": job.rules_version or "",
            "execVersion": getattr(job, "exec_version", "") or "1.0.0",
            "s3Prefix": job.s3_prefix or "",
        },
        "focusFields": resolved_focus,
        "summary": {
            "totalPolicies": len(resolved_items),
            "comparedPolicies": compared_policies,
            "consistentPolicies": consistent_policies,
            "inconsistentPolicies": inconsistent_policies,
            "failedPolicies": failed_policies,
            "interruptedPolicies": interrupted_policies,
            "skippedPolicies": skipped_policies,
            "pendingPolicies": pending_policies,
            "consistencyRate": consistency_rate,
            "totalCoreFieldsChecked": total_core_checked,
            "matchedCoreFields": total_core_matched,
            "exemptedCoreFields": total_core_exempted,
            "diffCoreFields": total_core_diff,
        },
        "policies": policies,
    }
