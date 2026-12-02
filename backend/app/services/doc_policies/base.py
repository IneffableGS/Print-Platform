"""Abstract contract for document-type policies decoupled from the core PDF comparison engine."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class DocumentIdentity:
    document_type: str
    document_key: str
    policy_no: str = ""
    display_title: str = ""
    issuer_code: str = ""
    product_code: str = ""
    version_tag: str = ""
    secondary_keys: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "documentType": self.document_type,
            "documentKey": self.document_key,
            "policyNo": self.policy_no,
            "displayTitle": self.display_title,
            "issuerCode": self.issuer_code,
            "productCode": self.product_code,
            "versionTag": self.version_tag,
            "secondaryKeys": dict(self.secondary_keys),
        }


@dataclass(frozen=True)
class PolicyInfo:
    policy_id: str
    policy_version: str
    display_name: str
    detected_by: str
    detection_confidence: float
    alignment_mode_preference: str = "auto"

    def to_dict(self) -> dict[str, Any]:
        return {
            "policyId": self.policy_id,
            "policyVersion": self.policy_version,
            "displayName": self.display_name,
            "detectedBy": self.detected_by,
            "detectionConfidence": round(float(self.detection_confidence), 4),
            "alignmentModePreference": self.alignment_mode_preference,
        }


@dataclass(frozen=True)
class PolicyDiffContext:
    old_doc: dict[str, Any]
    new_doc: dict[str, Any]
    identity: DocumentIdentity


class BaseDocumentPolicy(ABC):
    """Strategy interface allowing domain-specific rules without modifying core engine algorithms."""

    policy_id: str = "base"
    policy_version: str = "1.0.0"
    display_name: str = "基础文档策略"
    prompt_namespace: str = "generic_doc"
    alignment_mode_preference: str = "auto"

    @abstractmethod
    def detect_confidence(
        self,
        old_doc: dict[str, Any],
        new_doc: dict[str, Any],
        old_name: str = "",
        new_name: str = "",
    ) -> float:
        """Return detection confidence in [0.0, 1.0] for auto-routing."""

    def preferred_alignment_mode(self, geometry_profile: dict[str, Any] | None = None) -> str:
        """Return policy-level alignment hint; physical geometry conflicts still override in core engine."""
        del geometry_profile
        return self.alignment_mode_preference

    @abstractmethod
    def extract_document_identity(
        self,
        old_doc: dict[str, Any],
        new_doc: dict[str, Any],
        old_name: str = "",
        new_name: str = "",
    ) -> DocumentIdentity:
        """Extract canonical identity (e.g. policyNo or issuer:product:version)."""

    @abstractmethod
    def extract_structured_checks(
        self,
        old_page_texts: list[tuple[int, str]],
        new_page_texts: list[tuple[int, str]],
        *,
        policy_no: str = "",
        allow_both_absent_match: bool = False,
        logical_tables: list[dict[str, Any]] | None = None,
    ) -> tuple[list[dict[str, Any]], dict[str, str]]:
        """Extract structured core checks and secondary metadata dict."""

    def adjust_diff_risk(
        self,
        diff: dict[str, Any],
        context: PolicyDiffContext,
    ) -> dict[str, Any] | None:
        """Optional risk adjustment on changed spans. Returning None leaves deterministic diff untouched."""
        del diff, context
        return None

    def get_prompt_bundle(self, task: str = "semantic_diff", version: int = 1) -> dict[str, Any]:
        """Return prompt metadata/hash for the policy namespace."""
        from app.prompts import get_policy_prompt_meta

        return get_policy_prompt_meta(self.prompt_namespace, task=task, version=version)
