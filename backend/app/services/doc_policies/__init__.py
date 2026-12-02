"""Document-type policy package (`doc_policies`)."""

from app.services.doc_policies.base import (
    BaseDocumentPolicy,
    DocumentIdentity,
    PolicyDiffContext,
    PolicyInfo,
)
from app.services.doc_policies.detector import resolve_policy
from app.services.doc_policies.generic_doc import GenericDocPolicy
from app.services.doc_policies.policy_contract import (
    POLICY_CONTRACT_PATTERNS,
    PolicyContractPolicy,
    canonicalize_policy_field_value,
    extract_policy_core_checks,
)
from app.services.doc_policies.product_manual import ProductManualPolicy
from app.services.doc_policies.registry import get_policy, list_policies, register_policy

__all__ = [
    "BaseDocumentPolicy",
    "DocumentIdentity",
    "GenericDocPolicy",
    "POLICY_CONTRACT_PATTERNS",
    "PolicyContractPolicy",
    "PolicyDiffContext",
    "PolicyInfo",
    "ProductManualPolicy",
    "canonicalize_policy_field_value",
    "extract_policy_core_checks",
    "get_policy",
    "list_policies",
    "register_policy",
    "resolve_policy",
]
