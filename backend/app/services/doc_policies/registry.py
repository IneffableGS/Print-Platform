"""Registry for document comparison policies."""

from __future__ import annotations

from app.services.doc_policies.base import BaseDocumentPolicy
from app.services.doc_policies.generic_doc import GenericDocPolicy
from app.services.doc_policies.policy_contract import PolicyContractPolicy
from app.services.doc_policies.product_manual import ProductManualPolicy

_POLICIES: dict[str, BaseDocumentPolicy] = {}


def register_policy(policy: BaseDocumentPolicy) -> None:
    _POLICIES[policy.policy_id] = policy


def get_policy(policy_id: str) -> BaseDocumentPolicy | None:
    return _POLICIES.get(policy_id)


def list_policies() -> list[BaseDocumentPolicy]:
    return list(_POLICIES.values())


def _register_builtin_policies() -> None:
    register_policy(PolicyContractPolicy())
    register_policy(ProductManualPolicy())
    register_policy(GenericDocPolicy())


_register_builtin_policies()
