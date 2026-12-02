"""Decision 3 guardrailed Batch LLM assist layer (Deterministic-First + LLM-Augmented)."""

from __future__ import annotations

import copy
import json
import logging
import time
from datetime import datetime, timezone
from typing import Any, Protocol

from app.prompts import render_policy_prompt
from app.services.pdf_compare.normalize import normalize_text

logger = logging.getLogger(__name__)

DEFAULT_LLM_ASSIST_CONFIG: dict[str, Any] = {
    "enabled": True,
    "maxBatchSize": 12,
    "maxConcurrency": 2,
    "timeoutSeconds": 8.0,
    "maxRetries": 1,
    "tokenBudget": 6000,
    "allowExternalModel": False,
}


class BatchLlmClient(Protocol):
    model_name: str
    model_version: str

    def is_available(self) -> bool:
        ...

    def run_json_task(
        self,
        *,
        title: str,
        prompt_body: str,
        timeout_seconds: float,
    ) -> dict[str, Any]:
        ...


class ModelSceneBatchLlmClient:
    """Default client backed by the internal model platform (model_scene audit)."""

    def __init__(self) -> None:
        from app.services import model_scene

        self.model_name = model_scene.model_name()
        self.model_version = "1.0"

    def is_available(self) -> bool:
        from app.services import model_scene

        return bool(model_scene.configured())

    def run_json_task(
        self,
        *,
        title: str,
        prompt_body: str,
        timeout_seconds: float,
    ) -> dict[str, Any]:
        from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
        from app.services import model_scene
        from app.services.vision import _parse_json

        def _invoke() -> str:
            return model_scene.complete(
                "",
                [{"type": "text", "text": prompt_body}],
                task="audit",
                title=title,
            )

        with ThreadPoolExecutor(max_workers=1) as pool:
            fut = pool.submit(_invoke)
            try:
                raw = fut.result(timeout=max(0.5, float(timeout_seconds)))
            except FutureTimeout as exc:
                raise TimeoutError(f"LLM assist timeout after {timeout_seconds}s") from exc
        parsed = _parse_json(raw)
        if not isinstance(parsed, dict):
            raise ValueError("LLM assist response is not a JSON object")
        return parsed


def normalize_llm_assist_config(raw: dict[str, Any] | None) -> dict[str, Any]:
    cfg = {**DEFAULT_LLM_ASSIST_CONFIG, **(raw or {})}
    cfg["enabled"] = bool(cfg.get("enabled", True))
    try:
        cfg["maxBatchSize"] = max(1, min(50, int(cfg.get("maxBatchSize") or 12)))
    except (TypeError, ValueError):
        cfg["maxBatchSize"] = 12
    try:
        cfg["maxConcurrency"] = max(1, min(8, int(cfg.get("maxConcurrency") or 2)))
    except (TypeError, ValueError):
        cfg["maxConcurrency"] = 2
    try:
        cfg["timeoutSeconds"] = max(1.0, min(60.0, float(cfg.get("timeoutSeconds") or 8.0)))
    except (TypeError, ValueError):
        cfg["timeoutSeconds"] = 8.0
    try:
        cfg["maxRetries"] = max(0, min(3, int(cfg.get("maxRetries") if cfg.get("maxRetries") is not None else 1)))
    except (TypeError, ValueError):
        cfg["maxRetries"] = 1
    try:
        cfg["tokenBudget"] = max(500, min(32000, int(cfg.get("tokenBudget") or 6000)))
    except (TypeError, ValueError):
        cfg["tokenBudget"] = 6000
    cfg["allowExternalModel"] = bool(cfg.get("allowExternalModel", False))
    return cfg


def _doc_full_norm(doc: dict[str, Any]) -> str:
    return "".join(
        normalize_text(str(p.get("lineText") or p.get("rawText") or ""))
        for p in (doc.get("pages") or [])
    )


def _scoped_diff_items(diffs: list[dict[str, Any]], max_items: int, char_budget: int) -> list[dict[str, Any]]:
    # Prioritize complex / non-trivial diffs first; never transmit full PDF
    ranked = sorted(
        diffs,
        key=lambda d: (
            0 if str(d.get("risk") or "") == "high" else (1 if str(d.get("risk") or "") == "medium" else 2),
            0 if str(d.get("diffType") or "") in {"business_content", "text", "numeric", "table_data"} else 1,
        ),
    )
    items: list[dict[str, Any]] = []
    used_chars = 0
    for d in ranked[:max_items]:
        entry = {
            "id": d.get("id"),
            "diffType": d.get("diffType"),
            "risk": d.get("risk"),
            "oldPage": d.get("oldPage"),
            "newPage": d.get("newPage"),
            "oldText": str(d.get("oldText") or "")[:360],
            "newText": str(d.get("newText") or "")[:360],
            "policyCategory": (d.get("evidence") or {}).get("policyCategory"),
        }
        est = len(json.dumps(entry, ensure_ascii=False))
        if used_chars + est > char_budget and items:
            break
        used_chars += est
        items.append(entry)
    return items


def run_batch_llm_assist(
    diffs: list[dict[str, Any]],
    *,
    policy_id: str,
    old_doc: dict[str, Any],
    new_doc: dict[str, Any],
    core_checks: list[dict[str, Any]] | None = None,
    config: dict[str, Any] | None = None,
    task_override: bool | None = None,
    client: BatchLlmClient | None = None,
) -> dict[str, Any]:
    """
    Execute read-only auxiliary Batch LLM triage & fallback extraction.

    Strict invariants:
    - Takes deep snapshots only; NEVER mutates deterministic diffs, risks, evidence, coverage, confidence, or verdict.
    - Unverified claims remain tagged `LLM_SUGGESTION` and never enter `diffs`.
    - Disagreements are logged in `conflicts` with `resolution='deterministic_authoritative'`.
    - Any unavailability / timeout / malformed output degrades gracefully with zero impact on deterministic output.
    """
    cfg = normalize_llm_assist_config(config)
    called_at = datetime.now(timezone.utc).isoformat()
    diff_snapshot = copy.deepcopy(diffs)

    if not cfg["enabled"]:
        return {
            "enabled": False,
            "status": "disabled_by_setting",
            "model": "",
            "modelVersion": "",
            "calledAt": called_at,
            "elapsedMs": 0.0,
            "inputScope": {"diffCountSent": 0, "diffCountTotal": len(diff_snapshot)},
            "promptHash": "",
            "clusters": [],
            "summary": "",
            "diffNotes": {},
            "suggestions": [],
            "extractedCheckCandidates": [],
            "conflicts": [],
            "fallbackReason": "系统设置已关闭 Batch LLM 辅助分析，仅运行确定性引擎",
        }
    if task_override is False:
        return {
            "enabled": False,
            "status": "disabled_by_task",
            "model": "",
            "modelVersion": "",
            "calledAt": called_at,
            "elapsedMs": 0.0,
            "inputScope": {"diffCountSent": 0, "diffCountTotal": len(diff_snapshot)},
            "promptHash": "",
            "clusters": [],
            "summary": "",
            "diffNotes": {},
            "suggestions": [],
            "extractedCheckCandidates": [],
            "conflicts": [],
            "fallbackReason": "当前比对任务已关闭 Batch LLM 辅助分析，仅运行确定性引擎",
        }

    active_client = client or ModelSceneBatchLlmClient()
    model_id = str(getattr(active_client, "model_name", "GLM-5.3-Flash") or "GLM-5.3-Flash")
    model_ver = str(getattr(active_client, "model_version", "1.0") or "1.0")

    if not active_client.is_available():
        return {
            "enabled": True,
            "status": "degraded_unconfigured",
            "model": model_id,
            "modelVersion": model_ver,
            "calledAt": called_at,
            "elapsedMs": 0.0,
            "inputScope": {"diffCountSent": 0, "diffCountTotal": len(diff_snapshot)},
            "promptHash": "",
            "clusters": [],
            "summary": "",
            "diffNotes": {},
            "suggestions": [],
            "extractedCheckCandidates": [],
            "conflicts": [],
            "fallbackReason": "未配置内网大模型入口或凭证，已自动降级为纯确定性引擎",
        }

    # Privacy & scope control: never send full PDFs; skip LLM if 0 diffs & 0 missing core checks
    missing_checks = [
        chk for chk in (core_checks or [])
        if str(chk.get("status") or "") in {"XML_ONLY"} or (not chk.get("oldPdfValue") and not chk.get("newPdfValue"))
    ]
    scoped_items = _scoped_diff_items(
        diff_snapshot,
        max_items=int(cfg["maxBatchSize"]),
        char_budget=int(cfg["tokenBudget"]) * 2,
    )
    if not scoped_items and not missing_checks:
        return {
            "enabled": True,
            "status": "skipped_no_complex_diffs",
            "model": model_id,
            "modelVersion": model_ver,
            "calledAt": called_at,
            "elapsedMs": 0.0,
            "inputScope": {"diffCountSent": 0, "diffCountTotal": len(diff_snapshot)},
            "promptHash": "",
            "clusters": [],
            "summary": "确定性引擎未发现需要语义辅助分诊的复杂差异。",
            "diffNotes": {},
            "suggestions": [],
            "extractedCheckCandidates": [],
            "conflicts": [],
            "fallbackReason": "",
        }

    t0 = time.monotonic()
    prompt_hash = ""
    fallback_reason = ""
    status = "completed"
    parsed: dict[str, Any] = {}

    if scoped_items:
        prompt_obj, prompt_hash = render_policy_prompt(
            policy_id,
            "triage",
            version=1,
            payload=json.dumps({"policyId": policy_id, "diffs": scoped_items}, ensure_ascii=False),
        )
        attempts = 1 + int(cfg["maxRetries"])
        last_exc: Exception | None = None
        for _ in range(attempts):
            try:
                parsed = active_client.run_json_task(
                    title=prompt_obj.title,
                    prompt_body=prompt_obj.body,
                    timeout_seconds=float(cfg["timeoutSeconds"]),
                )
                last_exc = None
                break
            except TimeoutError as exc:
                last_exc = exc
                status = "degraded_timeout"
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
                status = "degraded_error"
        if last_exc is not None:
            fallback_reason = f"LLM 辅助分诊失败（{type(last_exc).__name__}），已完整保留确定性比对结果"
            elapsed_ms = round((time.monotonic() - t0) * 1000.0, 2)
            return {
                "enabled": True,
                "status": status,
                "model": model_id,
                "modelVersion": model_ver,
                "calledAt": called_at,
                "elapsedMs": elapsed_ms,
                "inputScope": {
                    "diffCountSent": len(scoped_items),
                    "diffCountTotal": len(diff_snapshot),
                    "policyId": policy_id,
                },
                "promptHash": prompt_hash,
                "clusters": [],
                "summary": "",
                "diffNotes": {},
                "suggestions": [],
                "extractedCheckCandidates": [],
                "conflicts": [],
                "fallbackReason": fallback_reason,
            }

    old_full_norm = _doc_full_norm(old_doc)
    new_full_norm = _doc_full_norm(new_doc)
    diff_by_id = {str(d.get("id")): d for d in diff_snapshot if d.get("id")}

    clusters_out: list[dict[str, Any]] = []
    for raw_c in parsed.get("clusters") or []:
        if not isinstance(raw_c, dict):
            continue
        valid_ids = [str(did) for did in (raw_c.get("diffIds") or []) if str(did) in diff_by_id]
        clusters_out.append(
            {
                "clusterId": str(raw_c.get("clusterId") or f"C{len(clusters_out)+1}")[:24],
                "theme": str(raw_c.get("theme") or "")[:120],
                "diffIds": valid_ids,
                "explanation": str(raw_c.get("explanation") or "")[:400],
            }
        )

    diff_notes: dict[str, str] = {}
    for did, note in (parsed.get("diffNotes") or {}).items():
        if str(did) in diff_by_id and isinstance(note, str) and note.strip():
            diff_notes[str(did)] = note.strip()[:300]

    conflicts: list[dict[str, Any]] = []
    # Record any attempt by LLM to suppress/dismiss a deterministic diff
    for raw_c in parsed.get("conflicts") or []:
        if isinstance(raw_c, dict):
            did = str(raw_c.get("diffId") or "")
            conflicts.append(
                {
                    "diffId": did,
                    "llmClaim": str(raw_c.get("claim") or raw_c.get("reason") or "")[:240],
                    "deterministicRisk": (diff_by_id.get(did) or {}).get("risk"),
                    "resolution": "deterministic_authoritative",
                }
            )
    for did in parsed.get("dismissDiffIds") or []:
        s_did = str(did)
        if s_did in diff_by_id:
            conflicts.append(
                {
                    "diffId": s_did,
                    "llmClaim": "suggested_dismiss",
                    "deterministicRisk": diff_by_id[s_did].get("risk"),
                    "resolution": "deterministic_authoritative",
                }
            )

    suggestions: list[dict[str, Any]] = []
    for raw_s in parsed.get("suggestions") or []:
        if not isinstance(raw_s, dict):
            continue
        quote = str(raw_s.get("quote") or "").strip()
        side = str(raw_s.get("side") or "new").lower()
        target_norm = old_full_norm if side == "old" else new_full_norm
        q_norm = normalize_text(quote)
        quote_verified = bool(q_norm and len(q_norm) >= 4 and q_norm in target_norm)
        suggestions.append(
            {
                "status": "LLM_SUGGESTION",
                "claim": str(raw_s.get("claim") or "")[:240],
                "quote": quote[:200],
                "side": side if side in {"old", "new"} else "new",
                "suggestedRisk": str(raw_s.get("suggestedRisk") or "medium"),
                "quoteVerified": quote_verified,
                "authoritative": False,
            }
        )

    # Optional fallback extraction on missing coreChecks using exact-quote validation
    extracted_candidates: list[dict[str, Any]] = []
    if missing_checks and status == "completed":
        try:
            old_snip = "\n".join(str(p.get("lineText") or p.get("rawText") or "") for p in (old_doc.get("pages") or [])[:4])[:2200]
            new_snip = "\n".join(str(p.get("lineText") or p.get("rawText") or "") for p in (new_doc.get("pages") or [])[:4])[:2200]
            ext_prompt, _ = render_policy_prompt(
                policy_id,
                "extract_fallback",
                version=1,
                payload=json.dumps(
                    {
                        "missingFieldKeys": [c.get("fieldKey") for c in missing_checks],
                        "oldSnippet": old_snip,
                        "newSnippet": new_snip,
                    },
                    ensure_ascii=False,
                ),
            )
            ext_parsed = active_client.run_json_task(
                title=ext_prompt.title,
                prompt_body=ext_prompt.body,
                timeout_seconds=float(cfg["timeoutSeconds"]),
            )
            for item in ext_parsed.get("findings") or []:
                if not isinstance(item, dict):
                    continue
                quote = str(item.get("quote") or "").strip()
                side = str(item.get("side") or "new").lower()
                q_norm = normalize_text(quote)
                target_norm = old_full_norm if side == "old" else new_full_norm
                verified = bool(q_norm and len(q_norm) >= 2 and q_norm in target_norm)
                extracted_candidates.append(
                    {
                        "fieldKey": str(item.get("fieldKey") or ""),
                        "side": side if side in {"old", "new"} else "new",
                        "quote": quote[:160],
                        "quoteVerified": verified,
                        "status": "VERIFIED_QUOTE_CANDIDATE" if verified else "LLM_SUGGESTION",
                    }
                )
        except Exception as exc:  # noqa: BLE001
            logger.warning("LLM fallback core-check extraction skipped: %s", exc)

    elapsed_ms = round((time.monotonic() - t0) * 1000.0, 2)
    return {
        "enabled": True,
        "status": status,
        "model": model_id,
        "modelVersion": model_ver,
        "calledAt": called_at,
        "elapsedMs": elapsed_ms,
        "inputScope": {
            "diffCountSent": len(scoped_items),
            "diffCountTotal": len(diff_snapshot),
            "policyId": policy_id,
            "scopedDiffIds": [item["id"] for item in scoped_items],
        },
        "promptHash": prompt_hash,
        "clusters": clusters_out,
        "summary": str(parsed.get("summary") or "")[:500],
        "diffNotes": diff_notes,
        "suggestions": suggestions,
        "extractedCheckCandidates": extracted_candidates,
        "conflicts": conflicts,
        "fallbackReason": fallback_reason,
    }
