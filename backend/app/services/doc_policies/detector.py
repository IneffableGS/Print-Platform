"""Automatic and explicit document-type detection and policy resolution."""

from __future__ import annotations

from typing import Any

from app.services.doc_policies.base import BaseDocumentPolicy, PolicyInfo
from app.services.doc_policies.generic_doc import GenericDocPolicy
from app.services.doc_policies.registry import get_policy, list_policies


def resolve_policy(
    document_type: str | None,
    old_doc: dict[str, Any],
    new_doc: dict[str, Any],
    old_name: str = "",
    new_name: str = "",
) -> tuple[BaseDocumentPolicy, PolicyInfo]:
    """Resolve active document policy either explicitly or via document-feature confidence."""
    requested = str(document_type or "").strip()
    if requested and requested.lower() != "auto":
        explicit = get_policy(requested)
        if explicit is not None:
            conf = explicit.detect_confidence(old_doc, new_doc, old_name, new_name)
            return explicit, PolicyInfo(
                policy_id=explicit.policy_id,
                policy_version=explicit.policy_version,
                display_name=explicit.display_name,
                detected_by="explicit",
                detection_confidence=max(conf, 1.0 if explicit.policy_id != "generic_doc" else conf),
                alignment_mode_preference=explicit.alignment_mode_preference,
            )

    scored: list[tuple[float, BaseDocumentPolicy]] = []
    for policy in list_policies():
        if policy.policy_id == "generic_doc":
            continue
        score = float(policy.detect_confidence(old_doc, new_doc, old_name, new_name))
        scored.append((score, policy))
    scored.sort(key=lambda item: item[0], reverse=True)

    if scored:
        best_score, best_policy = scored[0]
        threshold = 0.45 if best_policy.policy_id == "policy_contract" else 0.60
        if best_score >= threshold:
            return best_policy, PolicyInfo(
                policy_id=best_policy.policy_id,
                policy_version=best_policy.policy_version,
                display_name=best_policy.display_name,
                detected_by="auto",
                detection_confidence=best_score,
                alignment_mode_preference=best_policy.alignment_mode_preference,
            )

    fallback = get_policy("generic_doc") or GenericDocPolicy()
    return fallback, PolicyInfo(
        policy_id=fallback.policy_id,
        policy_version=fallback.policy_version,
        display_name=fallback.display_name,
        detected_by="fallback",
        detection_confidence=fallback.detect_confidence(old_doc, new_doc, old_name, new_name),
        alignment_mode_preference=fallback.alignment_mode_preference,
    )
