"""GenericDocPolicy: domain-neutral fallback strategy preserving core A3 behavior."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from app.services.doc_policies.base import BaseDocumentPolicy, DocumentIdentity


class GenericDocPolicy(BaseDocumentPolicy):
    """Domain-neutral fallback policy with zero alterations to deterministic diffs or verdicts."""

    policy_id = "generic_doc"
    policy_version = "1.0.0"
    display_name = "通用文档"
    prompt_namespace = "generic_doc"
    alignment_mode_preference = "auto"

    def detect_confidence(
        self,
        old_doc: dict[str, Any],
        new_doc: dict[str, Any],
        old_name: str = "",
        new_name: str = "",
    ) -> float:
        del old_doc, new_doc, old_name, new_name
        return 0.1

    def extract_document_identity(
        self,
        old_doc: dict[str, Any],
        new_doc: dict[str, Any],
        old_name: str = "",
        new_name: str = "",
    ) -> DocumentIdentity:
        raw_stem = Path(new_name or old_name or "document").stem.strip()
        clean_stem = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9._-]+", "-", raw_stem).strip("-")
        old_sha = str(old_doc.get("sha256") or "")[:8]
        new_sha = str(new_doc.get("sha256") or "")[:8]
        key = clean_stem[:160] if clean_stem else (new_sha or old_sha or "generic-doc")
        return DocumentIdentity(
            document_type=self.policy_id,
            document_key=key,
            policy_no="",
            display_title=raw_stem or key,
            secondary_keys={
                k: v
                for k, v in (("oldShaPrefix", old_sha), ("newShaPrefix", new_sha))
                if v
            },
        )

    def extract_structured_checks(
        self,
        old_page_texts: list[tuple[int, str]],
        new_page_texts: list[tuple[int, str]],
        *,
        policy_no: str = "",
        allow_both_absent_match: bool = False,
        logical_tables: list[dict[str, Any]] | None = None,
    ) -> tuple[list[dict[str, Any]], dict[str, str]]:
        del old_page_texts, new_page_texts, policy_no, allow_both_absent_match, logical_tables
        return [], {}
