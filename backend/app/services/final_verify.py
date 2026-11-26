from __future__ import annotations

import json
import logging
from typing import Any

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

# 上一版默认关注字段。库里仍是这份清单时，升级到上面的新默认。
_HARD_CRITICAL_FIELDS = {
    "ContNo",
    "PrtNo",
    "AppntIDNo",
    "InsuredIDNo",
    "Amnt",
    "ShiftPremAndPrem",
    "CValiDate",
    "AppntBankAccNo",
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
    notes: str = "",
) -> dict[str, Any]:
    """Final verification focusing on selected core fields.

    Prefer AI base audit scene; fall back to deterministic rule check.
    """
    focus = parse_core_fields(focus_fields)
    checks = [c for c in checks_snapshot if isinstance(c, dict)]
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
        "policyNo": policy_no,
        "focusFields": focus,
        "checks": active_focused,
        "exemptedCount": exempted_count,
        "notes": notes,
    }
    prompt = (
        "你是保险电子保单终验质检专家。请只针对 focusFields 列出的核心字段做最终裁定。\n"
        "输入为规则比对后的 checks（含 xml/old/new 与 status）。\n"
        "若关注字段存在合同号/投保人/被保人/保额/保费/险种等关键冲突 → verdict=FAIL；\n"
        "仅措辞类轻微差异 → verdict=PENDING_RETEST；全部关注字段可接受 → verdict=PASS。\n"
        "严格输出 JSON："
        '{"verdict":"PASS|FAIL|PENDING_RETEST","summary":"","fieldFindings":[{"fieldKey":"","result":"","note":""}]}\n'
        f"输入：\n{json.dumps(payload, ensure_ascii=False)}"
    )
    system_instruction = (
        "只根据输入 checks 判断，不得编造数值。重点核对 focusFields。"
        "只输出 JSON，不要 Markdown。"
    )
    try:
        raw = complete(system_instruction, [{"type": "text", "text": prompt}], task="audit")
    except (ModelSceneError, VisionServiceError, Exception) as exc:
        logger.warning("AI final verify unavailable, falling back to rules: %s", exc)
        fallback = _rule_final(checks, focus)
        fallback["summary"] = f"AI 终验不可用，已降级规则终验：{exc}"
        fallback["engine"] = "rules-fallback"
        fallback["verifyEngine"] = "rule_fallback"
        fallback["aiError"] = str(exc)[:500]
        return fallback

    from app.services.vision import _parse_json, _unwrap_scene_fields

    parsed = _unwrap_scene_fields(_parse_json(raw))
    data = parsed if isinstance(parsed, dict) else {}
    verdict = str(data.get("verdict") or "").upper()
    if verdict not in {"PASS", "FAIL", "PENDING_RETEST"}:
        # Map scene-style verdicts
        if verdict in {"CONSISTENT"}:
            verdict = "PASS"
        elif verdict in {"CRITICAL_DIFF", "FAIL"}:
            verdict = "FAIL"
        elif verdict in {"MINOR_DIFF"}:
            verdict = "PENDING_RETEST"
        else:
            verdict = _rule_final(checks, focus)["verdict"]
    summary = str(data.get("summary") or "AI 终验完成")
    if verdict in {"PASS", "PENDING_RETEST"} and any(
        str(c.get("fieldKey") or "") in _HARD_CRITICAL_FIELDS
        and str(c.get("status") or "") in {"NEW_PLATFORM_ERR", "BOTH_DIFF"}
        and (str(c.get("oldPdfValue") or "").strip() or str(c.get("newPdfValue") or "").strip())
        and str(c.get("oldPdfValue") or "").strip() != str(c.get("newPdfValue") or "").strip()
        for c in active_focused
    ):
        verdict = "FAIL"
        summary = f"{summary}（确定性护栏：核心数值/编号字段不一致，禁止 AI 静默放行）"
    return {
        "verdict": verdict,
        "summary": summary,
        "focusFields": focus,
        "engine": "ai-audit",
        "verifyEngine": "ai_final",
        "aiUsed": True,
        "fieldFindings": data.get("fieldFindings")
        if isinstance(data.get("fieldFindings"), list)
        else [],
    }
