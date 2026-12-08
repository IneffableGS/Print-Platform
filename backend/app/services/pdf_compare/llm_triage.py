"""Decision 3 guardrailed Batch LLM assist layer (Deterministic-First + LLM-Augmented)."""

from __future__ import annotations

import copy
import hashlib
import json
import logging
import re
import threading
import time
from datetime import datetime, timezone
from typing import Any, Protocol

from app.prompts import render, render_policy_prompt
from app.services.pdf_compare.normalize import normalize_text

logger = logging.getLogger(__name__)

DEFAULT_LLM_ASSIST_CONFIG: dict[str, Any] = {
    "enabled": True,
    "maxBatchSize": 12,
    "maxConcurrency": 2,
    "timeoutSeconds": 8.0,
    "maxRetries": 1,
    "tokenBudget": 6000,
    "allowFallbackExtract": True,
    "allowExternalModel": False,
}

_CANONICAL_KEYS = tuple(DEFAULT_LLM_ASSIST_CONFIG.keys())
_VALID_SUGGESTED_RISKS = frozenset({"low", "medium", "high"})
_ALLOWED_SHORT_FALLBACK_RE = re.compile(r"(?:\d{2,4}[-年/]\d{1,2}|[Vv]\s*\d+(?:\.\d+)+|\d{5,8})")
_LLM_SEMAPHORE_LOCK = threading.Lock()
_LLM_SEMAPHORES: dict[int, threading.BoundedSemaphore] = {}


def _get_concurrency_guard(limit: int) -> threading.BoundedSemaphore:
    n = max(1, min(8, int(limit)))
    with _LLM_SEMAPHORE_LOCK:
        sem = _LLM_SEMAPHORES.get(n)
        if sem is None:
            sem = threading.BoundedSemaphore(n)
            _LLM_SEMAPHORES[n] = sem
        return sem


def _coerce_bool(val: Any, default: bool) -> bool:
    if val is None:
        return default
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return bool(val)
    if isinstance(val, str):
        norm = val.strip().lower()
        if norm in {"false", "0", "no", "off", ""}:
            return False
        if norm in {"true", "1", "yes", "on"}:
            return True
    return default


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
        self.last_trace: dict[str, Any] | None = None
        self.traces: list[dict[str, Any]] = []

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

        called_at = datetime.now(timezone.utc).isoformat()
        t0 = time.monotonic()

        def _invoke() -> tuple[str, dict[str, Any]]:
            return model_scene.complete_with_trace(
                "",
                [{"type": "text", "text": prompt_body}],
                task="audit",
                title=title,
                purpose="llm_triage",
            )

        pool = ThreadPoolExecutor(max_workers=1)
        fut = pool.submit(_invoke)
        try:
            raw, trace = fut.result(timeout=max(0.5, float(timeout_seconds)))
        except FutureTimeout as exc:
            fut.cancel()
            scene = model_scene.scene_config("audit")
            timeout_trace = {
                "callId": f"ai_to_{int(time.time() * 1000) % 1000000:06d}",
                "purpose": "llm_triage",
                "task": "audit",
                "sceneDomain": scene.get("domain") or "",
                "sceneVersion": scene.get("version") or "1.0",
                "model": self.model_name,
                "title": title[:80],
                "calledAt": called_at,
                "elapsedMs": round((time.monotonic() - t0) * 1000.0, 2),
                "ok": False,
                "error": f"LLM assist timeout after {timeout_seconds}s",
                "promptChars": len(prompt_body),
                "requestPreview": model_scene.redact_text(prompt_body),
                "responseChars": 0,
                "rawResponse": "",
            }
            self.last_trace = timeout_trace
            self.traces.append(timeout_trace)
            raise TimeoutError(f"LLM assist timeout after {timeout_seconds}s") from exc
        except Exception as exc:
            err_trace = getattr(exc, "ai_trace", None)
            if isinstance(err_trace, dict):
                self.last_trace = err_trace
                self.traces.append(err_trace)
            raise
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

        self.last_trace = trace
        self.traces.append(trace)
        try:
            parsed = _parse_json(raw)
        except Exception as exc:
            trace["ok"] = False
            trace["error"] = f"JSON 解析失败：{exc}"[:500]
            raise
        if not isinstance(parsed, dict):
            trace["ok"] = False
            trace["error"] = "LLM assist response is not a JSON object"
            raise ValueError("LLM assist response is not a JSON object")
        return parsed


def normalize_llm_assist_config(raw: dict[str, Any] | None) -> dict[str, Any]:
    src = raw if isinstance(raw, dict) else {}
    cfg: dict[str, Any] = {
        k: src.get(k, DEFAULT_LLM_ASSIST_CONFIG[k])
        for k in _CANONICAL_KEYS
    }
    cfg["enabled"] = _coerce_bool(cfg.get("enabled"), True)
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
    cfg["allowFallbackExtract"] = _coerce_bool(cfg.get("allowFallbackExtract"), True)
    cfg["allowExternalModel"] = _coerce_bool(cfg.get("allowExternalModel"), False)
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
    sem = _get_concurrency_guard(int(cfg["maxConcurrency"]))
    ai_calls: list[dict[str, Any]] = []
    primary_raw_request = ""
    primary_raw_response = ""

    def _safe_redact(text: str) -> str:
        from app.services import model_scene

        return model_scene.redact_text(text)

    def _capture_call_trace(
        *,
        purpose: str,
        title: str,
        prompt_body: str,
        prev_trace_count: int,
        elapsed_ms: float,
        ok: bool,
        parsed_obj: Any = None,
        error_msg: str = "",
    ) -> dict[str, Any]:
        client_traces = getattr(active_client, "traces", None)
        if isinstance(client_traces, list) and len(client_traces) > prev_trace_count:
            tr = dict(client_traces[-1])
            tr["purpose"] = purpose
            ai_calls.append(tr)
            return tr
        raw_resp = (
            json.dumps(parsed_obj, ensure_ascii=False, indent=2)
            if ok and parsed_obj is not None
            else ""
        )
        tr = {
            "callId": f"ai_{purpose}_{len(ai_calls) + 1}",
            "purpose": purpose,
            "task": "audit",
            "sceneDomain": "",
            "sceneVersion": model_ver,
            "model": model_id,
            "title": title[:80],
            "calledAt": datetime.now(timezone.utc).isoformat(),
            "elapsedMs": round(elapsed_ms, 2),
            "ok": ok,
            "error": _safe_redact(error_msg)[:500] if error_msg else "",
            "promptChars": len(prompt_body),
            "requestPreview": _safe_redact(prompt_body),
            "responseChars": len(raw_resp),
            "rawResponse": _safe_redact(raw_resp),
        }
        ai_calls.append(tr)
        return tr

    try:
        if scoped_items:
            try:
                prompt_obj, prompt_hash = render_policy_prompt(
                    policy_id,
                    "triage",
                    version=1,
                    payload=json.dumps({"policyId": policy_id, "diffs": scoped_items}, ensure_ascii=False),
                )
            except FileNotFoundError:
                prompt_obj = render(
                    "triage",
                    payload=json.dumps({"policyId": policy_id, "diffs": scoped_items}, ensure_ascii=False),
                )
                prompt_hash = ""
            primary_raw_request = _safe_redact(prompt_obj.body)
            attempts = 1 + int(cfg["maxRetries"])
            last_exc: Exception | None = None
            for _ in range(attempts):
                call_t0 = time.monotonic()
                prev_cnt = len(getattr(active_client, "traces", []) or [])
                try:
                    with sem:
                        candidate = active_client.run_json_task(
                            title=prompt_obj.title,
                            prompt_body=prompt_obj.body,
                            timeout_seconds=float(cfg["timeoutSeconds"]),
                        )
                    if not isinstance(candidate, dict):
                        raise ValueError("LLM assist response is not a JSON object")
                    tr = _capture_call_trace(
                        purpose="llm_triage",
                        title=prompt_obj.title,
                        prompt_body=prompt_obj.body,
                        prev_trace_count=prev_cnt,
                        elapsed_ms=(time.monotonic() - call_t0) * 1000.0,
                        ok=True,
                        parsed_obj=candidate,
                    )
                    primary_raw_request = str(tr.get("requestPreview") or primary_raw_request)
                    primary_raw_response = str(tr.get("rawResponse") or "")
                    parsed = candidate
                    last_exc = None
                    break
                except TimeoutError as exc:
                    tr = _capture_call_trace(
                        purpose="llm_triage",
                        title=prompt_obj.title,
                        prompt_body=prompt_obj.body,
                        prev_trace_count=prev_cnt,
                        elapsed_ms=(time.monotonic() - call_t0) * 1000.0,
                        ok=False,
                        error_msg=str(exc),
                    )
                    primary_raw_request = str(tr.get("requestPreview") or primary_raw_request)
                    primary_raw_response = str(tr.get("rawResponse") or primary_raw_response)
                    last_exc = exc
                    status = "degraded_timeout"
                except Exception as exc:  # noqa: BLE001
                    tr = _capture_call_trace(
                        purpose="llm_triage",
                        title=prompt_obj.title,
                        prompt_body=prompt_obj.body,
                        prev_trace_count=prev_cnt,
                        elapsed_ms=(time.monotonic() - call_t0) * 1000.0,
                        ok=False,
                        error_msg=str(exc),
                    )
                    primary_raw_request = str(tr.get("requestPreview") or primary_raw_request)
                    primary_raw_response = str(tr.get("rawResponse") or primary_raw_response)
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
                    "rawRequest": primary_raw_request,
                    "rawResponse": primary_raw_response,
                    "parsedPayload": None,
                    "aiCalls": ai_calls,
                }

        old_full_norm = _doc_full_norm(old_doc)
        new_full_norm = _doc_full_norm(new_doc)
        diff_by_id = {str(d.get("id")): d for d in diff_snapshot if d.get("id")}

        raw_clusters = parsed.get("clusters")
        clusters_list = raw_clusters if isinstance(raw_clusters, list) else []
        clusters_out: list[dict[str, Any]] = []
        for raw_c in clusters_list[:20]:
            if not isinstance(raw_c, dict):
                continue
            raw_dids = raw_c.get("diffIds")
            did_list = raw_dids if isinstance(raw_dids, list) else []
            valid_ids = [str(did) for did in did_list[:50] if str(did) in diff_by_id]
            clusters_out.append(
                {
                    "clusterId": str(raw_c.get("clusterId") or f"C{len(clusters_out)+1}")[:24],
                    "theme": str(raw_c.get("theme") or "")[:120],
                    "diffIds": valid_ids,
                    "explanation": str(raw_c.get("explanation") or "")[:400],
                }
            )

        raw_notes = parsed.get("diffNotes")
        notes_dict = raw_notes if isinstance(raw_notes, dict) else {}
        diff_notes: dict[str, str] = {}
        for did, note in list(notes_dict.items())[:len(scoped_items) + 10]:
            if str(did) in diff_by_id and isinstance(note, str) and note.strip():
                diff_notes[str(did)] = note.strip()[:300]

        conflicts: list[dict[str, Any]] = []
        raw_conflicts = parsed.get("conflicts")
        if isinstance(raw_conflicts, list):
            for raw_c in raw_conflicts[:50]:
                if isinstance(raw_c, dict):
                    did = str(raw_c.get("diffId") or "")[:64]
                    conflicts.append(
                        {
                            "diffId": did,
                            "llmClaim": str(raw_c.get("claim") or raw_c.get("reason") or "")[:240],
                            "deterministicRisk": (diff_by_id.get(did) or {}).get("risk"),
                            "resolution": "deterministic_authoritative",
                        }
                    )
        raw_dismiss = parsed.get("dismissDiffIds")
        if isinstance(raw_dismiss, list):
            for did in raw_dismiss[:50]:
                s_did = str(did)
                if s_did in diff_by_id and len(conflicts) < 50:
                    conflicts.append(
                        {
                            "diffId": s_did,
                            "llmClaim": "suggested_dismiss",
                            "deterministicRisk": diff_by_id[s_did].get("risk"),
                            "resolution": "deterministic_authoritative",
                        }
                    )

        suggestions: list[dict[str, Any]] = []
        raw_suggestions = parsed.get("suggestions")
        if isinstance(raw_suggestions, list):
            for raw_s in raw_suggestions[:20]:
                if not isinstance(raw_s, dict):
                    continue
                quote = str(raw_s.get("quote") or "").strip()
                side = str(raw_s.get("side") or "new").lower()
                target_norm = old_full_norm if side == "old" else new_full_norm
                q_norm = normalize_text(quote)
                quote_verified = bool(q_norm and len(q_norm) >= 6 and q_norm in target_norm)
                raw_risk = str(raw_s.get("suggestedRisk") or "medium").lower().strip()
                safe_risk = raw_risk if raw_risk in _VALID_SUGGESTED_RISKS else "medium"
                suggestions.append(
                    {
                        "status": "LLM_SUGGESTION",
                        "claim": str(raw_s.get("claim") or "")[:240],
                        "quote": quote[:200],
                        "side": side if side in {"old", "new"} else "new",
                        "suggestedRisk": safe_risk,
                        "quoteVerified": quote_verified,
                        "authoritative": False,
                    }
                )

        # Optional fallback extraction on missing coreChecks using exact-quote validation
        extracted_candidates: list[dict[str, Any]] = []
        missing_key_set = {str(c.get("fieldKey") or "") for c in missing_checks if c.get("fieldKey")}
        if cfg.get("allowFallbackExtract", True) and missing_checks and status == "completed":
            try:
                old_snip = "\n".join(str(p.get("lineText") or p.get("rawText") or "") for p in (old_doc.get("pages") or [])[:4])[:2200]
                new_snip = "\n".join(str(p.get("lineText") or p.get("rawText") or "") for p in (new_doc.get("pages") or [])[:4])[:2200]
                old_snip_norm = normalize_text(old_snip)
                new_snip_norm = normalize_text(new_snip)
                try:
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
                except FileNotFoundError:
                    ext_prompt = None
                if ext_prompt is not None:
                    ext_t0 = time.monotonic()
                    ext_prev_cnt = len(getattr(active_client, "traces", []) or [])
                    try:
                        with sem:
                            ext_parsed = active_client.run_json_task(
                                title=ext_prompt.title,
                                prompt_body=ext_prompt.body,
                                timeout_seconds=float(cfg["timeoutSeconds"]),
                            )
                        _capture_call_trace(
                            purpose="extract_fallback",
                            title=ext_prompt.title,
                            prompt_body=ext_prompt.body,
                            prev_trace_count=ext_prev_cnt,
                            elapsed_ms=(time.monotonic() - ext_t0) * 1000.0,
                            ok=True,
                            parsed_obj=ext_parsed,
                        )
                    except Exception as ext_exc:
                        _capture_call_trace(
                            purpose="extract_fallback",
                            title=ext_prompt.title,
                            prompt_body=ext_prompt.body,
                            prev_trace_count=ext_prev_cnt,
                            elapsed_ms=(time.monotonic() - ext_t0) * 1000.0,
                            ok=False,
                            error_msg=str(ext_exc),
                        )
                        raise
                    raw_findings = ext_parsed.get("findings") if isinstance(ext_parsed, dict) else []
                    if isinstance(raw_findings, list):
                        for item in raw_findings[:20]:
                            if not isinstance(item, dict):
                                continue
                            f_key = str(item.get("fieldKey") or "")[:64]
                            if missing_key_set and f_key not in missing_key_set:
                                continue
                            quote = str(item.get("quote") or "").strip()
                            side = str(item.get("side") or "new").lower()
                            q_norm = normalize_text(quote)
                            snip_norm = old_snip_norm if side == "old" else new_snip_norm
                            min_len_ok = len(q_norm) >= 4 or bool(_ALLOWED_SHORT_FALLBACK_RE.search(quote))
                            verified = bool(q_norm and min_len_ok and q_norm in snip_norm)
                            extracted_candidates.append(
                                {
                                    "fieldKey": f_key,
                                    "side": side if side in {"old", "new"} else "new",
                                    "quote": quote[:160],
                                    "quoteVerified": verified,
                                    "status": "VERIFIED_QUOTE_CANDIDATE" if verified else "LLM_SUGGESTION",
                                }
                            )
            except Exception as exc:  # noqa: BLE001
                logger.warning("LLM fallback core-check extraction skipped: %s", exc)

        summary_val = parsed.get("summary")
        safe_summary = summary_val[:500] if isinstance(summary_val, str) else str(summary_val or "")[:500]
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
            "summary": safe_summary,
            "diffNotes": diff_notes,
            "suggestions": suggestions,
            "extractedCheckCandidates": extracted_candidates,
            "conflicts": conflicts,
            "fallbackReason": fallback_reason,
            "rawRequest": primary_raw_request,
            "rawResponse": primary_raw_response,
            "parsedPayload": parsed if parsed else None,
            "aiCalls": ai_calls,
        }
    except Exception as exc:  # noqa: BLE001
        logger.warning("LLM batch assist failed safely: %s", exc, exc_info=True)
        elapsed_ms = round((time.monotonic() - t0) * 1000.0, 2)
        return {
            "enabled": True,
            "status": "degraded_error",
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
            "fallbackReason": f"LLM 辅助分析异常降级（{type(exc).__name__}），已完整保留确定性比对结果",
            "rawRequest": primary_raw_request,
            "rawResponse": primary_raw_response,
            "parsedPayload": None,
            "aiCalls": ai_calls,
        }


# ---------------------------------------------------------------------------
# Phase 3: Controlled read-only semantic equivalence fold hint with content-hash cache
# ---------------------------------------------------------------------------
_SEMANTIC_FOLD_CACHE: dict[str, dict[str, Any]] = {}
_SEMANTIC_FOLD_CACHE_MAX = 1024
_EQUIVALENT_HINT_RE = re.compile(r"语义等价|表述等价|含义一致|同义|仅格式|无实质差异|equivalent", re.IGNORECASE)


def is_eligible_for_semantic_fold(diff: dict[str, Any]) -> bool:
    """Strict red-line gate: NEVER allow semantic folding on numeric/date/ID/negation/entity/table/graphic/sig diffs."""
    from app.services.pdf_compare.semantic import _has_protected_semantic_change

    if diff.get("diffType") not in {"text", "business_content"}:
        return False
    if diff.get("risk") not in {"medium", "low"}:
        return False
    old_text = str(diff.get("oldText") or "")
    new_text = str(diff.get("newText") or "")
    if not old_text.strip() or not new_text.strip():
        return False
    if _has_protected_semantic_change(old_text, new_text):
        return False
    return True


def annotate_controlled_semantic_hints(
    diffs: list[dict[str, Any]],
    diff_cards: list[dict[str, Any]],
    *,
    llm_assist: dict[str, Any] | None,
    policy_id: str,
) -> None:
    """Attach read-only `llmSemanticHint` onto eligible medium/low non-numeric diffs & cards.

    Strictly read-only: NEVER mutates `risk`, `needsReview`, `diffType`, or deterministic `verdict`.
    """
    if not isinstance(llm_assist, dict) or llm_assist.get("status") != "completed":
        return
    notes = llm_assist.get("diffNotes") if isinstance(llm_assist.get("diffNotes"), dict) else {}
    diff_by_id = {str(d.get("id") or ""): d for d in diffs}

    for d in diffs:
        did = str(d.get("id") or "")
        if not is_eligible_for_semantic_fold(d):
            continue
        cache_key = hashlib.sha256(
            f"{policy_id}|{normalize_text(str(d.get('oldText') or ''))}|{normalize_text(str(d.get('newText') or ''))}".encode("utf-8")
        ).hexdigest()
        cached_val = _SEMANTIC_FOLD_CACHE.get(cache_key)
        if cached_val is not None:
            d["llmSemanticHint"] = {**cached_val, "cached": True}
            continue
        note_text = str(notes.get(did) or "").strip()
        if not note_text:
            continue
        label = "SEMANTIC_EQUIVALENT" if _EQUIVALENT_HINT_RE.search(note_text) else "SUBSTANTIVE"
        hint = {
            "label": label,
            "rationale": note_text[:160],
            "authoritative": False,
            "cached": False,
        }
        if len(_SEMANTIC_FOLD_CACHE) >= _SEMANTIC_FOLD_CACHE_MAX:
            _SEMANTIC_FOLD_CACHE.clear()
        _SEMANTIC_FOLD_CACHE[cache_key] = hint
        d["llmSemanticHint"] = hint

    for card in diff_cards:
        primary = diff_by_id.get(str(card.get("primaryDiffId") or ""))
        if primary and primary.get("llmSemanticHint"):
            card["llmSemanticHint"] = dict(primary["llmSemanticHint"])

