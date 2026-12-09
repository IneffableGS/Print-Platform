from __future__ import annotations

import json
import logging
from typing import Any

from app.prompts import render
from app.services.vision import VisionServiceError, configured, complete, ModelSceneError

logger = logging.getLogger(__name__)

DEFAULT_CORE_FIELDS = [
    "ContNo",
    "PrtNo",
    "AppntName",
    "AppntIDNo",
    "InsuredName",
    "InsuredIDNo",
    "RiskName",
    "Amnt",
    "PayIntv",
    "PayYears",
    "Years",
    "ShiftPremAndPrem",
    "CValiDate",
    "AppntBankAccNo",
    "BnfNames",
]

# 强确定性护栏字段：覆盖全部核心保单要素与产品说明书关键条款，禁止 AI 将真实差异静默放行
_HARD_CRITICAL_FIELDS = {
    "ContNo",
    "PrtNo",
    "AppntName",
    "AppntIDNo",
    "InsuredName",
    "InsuredIDNo",
    "InsuredIdTypeValidDate",
    "RiskName",
    "RiderSchedule",
    "Amnt",
    "PayIntv",
    "PayYears",
    "Years",
    "ShiftPremAndPrem",
    "CValiDate",
    "AppntBankAccNo",
    "BnfNames",
    "InsurerName",
    "ProductName",
    "ClauseReference",
    "EligibilityCondition",
    "BenefitScope",
    "Exclusions",
    "PayoutFormula",
    "DisclaimerNote",
    "VersionOrFiling",
}

LEGACY_DEFAULT_CORE_FIELDS = [
    "ContNo",
    "AppntName",
    "AppntIDNo",
    "InsuredName",
    "InsuredIDNo",
    "RiskName",
    "Amnt",
    "PayYears",
    "ShiftPremAndPrem",
    "CValiDate",
]


def parse_core_fields(raw: str | list[str] | None) -> list[str]:
    if raw is None:
        return list(DEFAULT_CORE_FIELDS)
    if isinstance(raw, list):
        return [str(x).strip() for x in raw if str(x).strip()] or list(DEFAULT_CORE_FIELDS)
    parts = [p.strip() for p in str(raw).split(",") if p.strip()]
    return parts or list(DEFAULT_CORE_FIELDS)


def _map_final_verdict(raw: str) -> str | None:
    verdict = raw.strip().upper()
    if verdict in {"PASS", "FAIL", "PENDING_RETEST"}:
        return verdict
    if verdict == "CONSISTENT":
        return "PASS"
    if verdict == "CRITICAL_DIFF":
        return "FAIL"
    if verdict == "MINOR_DIFF":
        return "PENDING_RETEST"
    return None


def _rule_final(checks: list[dict[str, Any]], focus: list[str]) -> dict[str, Any]:
    focused = [c for c in checks if str(c.get("fieldKey") or "") in focus] or checks
    exempted_count = sum(1 for c in focused if bool(c.get("exempted")))
    bad = [
        c
        for c in focused
        if not bool(c.get("exempted"))
        and str(c.get("status") or "")
        not in {"MATCH", "OLD_MATCH_XML_ONLY", "NEW_MATCH_XML_ONLY", "XML_ONLY"}
    ]
    if not bad:
        verdict = "PASS"
        if exempted_count:
            summary = f"规则终验：关注字段 {len(focused)} 项未见阻断差异（含 {exempted_count} 项白名单已豁免）。"
        else:
            summary = f"规则终验：关注字段 {len(focused)} 项未见阻断差异。"
    else:
        verdict = "FAIL"
        labels = [str(c.get("fieldLabel") or c.get("fieldKey") or "?") for c in bad[:8]]
        summary = f"规则终验：关注字段存在差异 — {', '.join(labels)}"
    return {
        "verdict": verdict,
        "summary": summary,
        "focusFields": focus,
        "engine": "rules",
        "verifyEngine": "rule_fallback",
        "aiUsed": False,
        "exemptedCount": exempted_count,
        "fieldFindings": [
            {
                "fieldKey": c.get("fieldKey"),
                "fieldLabel": c.get("fieldLabel"),
                "status": "exempted" if bool(c.get("exempted")) else c.get("status"),
                "exempted": bool(c.get("exempted")),
                "note": c.get("note") or "",
            }
            for c in focused
        ],
    }


def final_verify_with_ai(
    *,
    checks_snapshot: list[dict[str, Any]],
    focus_fields: list[str] | None = None,
    policy_no: str = "",
    document_type: str = "policy_contract",
    document_key: str = "",
    notes: str = "",
) -> dict[str, Any]:
    """Final verification focusing on selected core fields.

    Prefer AI base audit scene; fall back to deterministic rule check.
    """
    checks = [c for c in checks_snapshot if isinstance(c, dict)]
    if document_type != "policy_contract":
        if isinstance(focus_fields, list) and focus_fields:
            focus = [str(f).strip() for f in focus_fields if isinstance(f, str) and f.strip()]
        else:
            focus = [str(c.get("fieldKey") or "") for c in checks if c.get("fieldKey")]
    else:
        focus = parse_core_fields(focus_fields)
    effective_key = (document_key or policy_no).strip()
    focused = [c for c in checks if str(c.get("fieldKey") or "") in focus] or checks
    active_focused = [c for c in focused if not bool(c.get("exempted"))]
    exempted_count = len(focused) - len(active_focused)

    if not configured():
        return _rule_final(checks, focus)

    if not active_focused or all(
        str(c.get("status") or "")
        in {"MATCH", "OLD_MATCH_XML_ONLY", "NEW_MATCH_XML_ONLY", "XML_ONLY"}
        for c in active_focused
    ):
        return _rule_final(checks, focus)

    payload = {
        "documentType": document_type,
        "documentKey": effective_key,
        "policyNo": policy_no,
        "focusFields": focus,
        "checks": active_focused,
        "exemptedCount": exempted_count,
        "notes": notes,
    }
    rendered = render(
        "final_verify",
        policy_no=effective_key or "未编号",
        payload=json.dumps(payload, ensure_ascii=False),
    )
    from datetime import datetime, timezone
    import time as time_mod
    from app.services import model_scene

    called_at = datetime.now(timezone.utc).isoformat()
    t0 = time_mod.monotonic()
    raw = ""
    captured_trace: dict[str, Any] | None = None
    trace_bucket: list[dict[str, Any]] = []
    try:
        with model_scene.capture_ai_traces() as traces:
            trace_bucket = traces
            raw = complete(
                "",
                [{"type": "text", "text": rendered.body}],
                task="audit",
                title=rendered.title,
            )
            if traces:
                captured_trace = dict(traces[-1])
                captured_trace["purpose"] = "final_verify"
        from app.services.vision import _parse_json, _unwrap_scene_fields

        parsed = _unwrap_scene_fields(_parse_json(raw))
    except (ModelSceneError, VisionServiceError, ValueError, json.JSONDecodeError, Exception) as exc:
        logger.warning("AI final verify unavailable, falling back to rules: %s", exc)
        elapsed_ms = round((time_mod.monotonic() - t0) * 1000.0, 2)
        if captured_trace is None and trace_bucket:
            captured_trace = dict(trace_bucket[-1])
        if captured_trace is None:
            captured_trace = getattr(exc, "ai_trace", None)
        if not isinstance(captured_trace, dict):
            scene = model_scene.scene_config("audit")
            captured_trace = {
                "callId": f"ai_fv_{int(time_mod.time() * 1000) % 1000000:06d}",
                "purpose": "final_verify",
                "task": "audit",
                "sceneDomain": scene.get("domain") or "",
                "sceneVersion": scene.get("version") or "1.0",
                "model": model_scene.model_name(),
                "title": rendered.title[:80],
                "calledAt": called_at,
                "elapsedMs": elapsed_ms,
                "ok": False,
                "error": model_scene.redact_text(str(exc), max_chars=500),
                "promptChars": len(rendered.body),
                "requestPreview": model_scene.redact_text(rendered.body),
                "responseChars": len(raw),
                "rawResponse": model_scene.redact_text(raw),
            }
        else:
            captured_trace = {
                **captured_trace,
                "purpose": "final_verify",
                "ok": False,
                "error": model_scene.redact_text(str(exc), max_chars=500),
            }
        fallback = _rule_final(checks, focus)
        fallback["summary"] = f"AI 终验不可用，已降级规则终验：{exc}"
        fallback["engine"] = "rules-fallback"
        fallback["verifyEngine"] = "rule_fallback"
        fallback["aiError"] = str(exc)[:500]
        fallback["model"] = str(captured_trace.get("model") or model_scene.model_name())
        fallback["calledAt"] = str(captured_trace.get("calledAt") or called_at)
        fallback["elapsedMs"] = float(captured_trace.get("elapsedMs") or elapsed_ms)
        fallback["rawRequest"] = str(captured_trace.get("requestPreview") or model_scene.redact_text(rendered.body))
        fallback["rawResponse"] = str(captured_trace.get("rawResponse") or model_scene.redact_text(raw))
        fallback["aiTrace"] = captured_trace
        return fallback

    elapsed_ms = round((time_mod.monotonic() - t0) * 1000.0, 2)
    if captured_trace is None:
        scene = model_scene.scene_config("audit")
        captured_trace = {
            "callId": f"ai_fv_{int(time_mod.time() * 1000) % 1000000:06d}",
            "purpose": "final_verify",
            "task": "audit",
            "sceneDomain": scene.get("domain") or "",
            "sceneVersion": scene.get("version") or "1.0",
            "model": model_scene.model_name(),
            "title": rendered.title[:80],
            "calledAt": called_at,
            "elapsedMs": elapsed_ms,
            "ok": True,
            "error": "",
            "promptChars": len(rendered.body),
            "requestPreview": model_scene.redact_text(rendered.body),
            "responseChars": len(raw),
            "rawResponse": model_scene.redact_text(raw),
        }

    data = parsed if isinstance(parsed, dict) else {}
    verdict = _map_final_verdict(str(data.get("verdict") or ""))
    if verdict is None:
        fallback = _rule_final(checks, focus)
        fallback["summary"] = "AI 终验未返回有效结论，已降级规则终验。"
        fallback["engine"] = "rules-fallback"
        fallback["verifyEngine"] = "rule_fallback"
        fallback["aiUsed"] = False
        fallback["aiError"] = "AI 返回 JSON 缺少有效 verdict 字段"
        fallback["model"] = str(captured_trace.get("model") or model_scene.model_name())
        fallback["calledAt"] = str(captured_trace.get("calledAt") or called_at)
        fallback["elapsedMs"] = float(captured_trace.get("elapsedMs") or elapsed_ms)
        fallback["rawRequest"] = str(captured_trace.get("requestPreview") or model_scene.redact_text(rendered.body))
        fallback["rawResponse"] = str(captured_trace.get("rawResponse") or model_scene.redact_text(raw))
        fallback["parsedPayload"] = data
        fallback["aiTrace"] = {**captured_trace, "ok": False, "error": fallback["aiError"]}
        return fallback
    summary = str(data.get("summary") or "AI 终验完成")
    if verdict in {"PASS", "PENDING_RETEST"} and any(
        str(c.get("fieldKey") or "") in _HARD_CRITICAL_FIELDS
        and (
            (
                str(c.get("status") or "") in {"NEW_PLATFORM_ERR", "BOTH_DIFF", "OLD_PLATFORM_DIFF"}
                and (str(c.get("oldPdfValue") or "").strip() or str(c.get("newPdfValue") or "").strip())
                and str(c.get("oldPdfValue") or "").strip() != str(c.get("newPdfValue") or "").strip()
            )
            or (
                str(c.get("status") or "") == "BOTH_DIFF"
                and not str(c.get("oldPdfValue") or "").strip()
                and not str(c.get("newPdfValue") or "").strip()
            )
        )
        for c in active_focused
    ):
        verdict = "FAIL"
        summary = f"{summary}（确定性护栏：核心业务字段不一致或双侧抽取缺失，禁止 AI 静默放行）"
    return {
        "verdict": verdict,
        "summary": summary,
        "focusFields": focus,
        "engine": "ai-audit",
        "verifyEngine": "ai_final",
        "aiUsed": True,
        "model": str(captured_trace.get("model") or model_scene.model_name()),
        "calledAt": str(captured_trace.get("calledAt") or called_at),
        "elapsedMs": float(captured_trace.get("elapsedMs") or elapsed_ms),
        "rawRequest": str(captured_trace.get("requestPreview") or model_scene.redact_text(rendered.body)),
        "rawResponse": str(captured_trace.get("rawResponse") or model_scene.redact_text(raw)),
        "parsedPayload": data,
        "aiTrace": captured_trace,
        "fieldFindings": data.get("fieldFindings")
        if isinstance(data.get("fieldFindings"), list)
        else [],
    }
