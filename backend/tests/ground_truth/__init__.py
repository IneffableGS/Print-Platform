"""Ground Truth Dataset Foundation for Print-Platform PDF comparison evaluation."""

from tests.ground_truth.schema import (
    ANNOTATION_STATUSES,
    COMPARISON_SCOPES,
    DATASET_VERSION,
    DIFF_TYPES,
    OBJECT_TYPES,
    PAGE_RELATIONS,
    SCHEMA_VERSION,
    SEVERITIES,
    SPLITS,
    TIERS,
    VERDICTS,
    validate_annotation_record,
    validate_manifest_and_corpus,
)

__all__ = [
    "ANNOTATION_STATUSES",
    "COMPARISON_SCOPES",
    "DATASET_VERSION",
    "DIFF_TYPES",
    "OBJECT_TYPES",
    "PAGE_RELATIONS",
    "SCHEMA_VERSION",
    "SEVERITIES",
    "SPLITS",
    "TIERS",
    "VERDICTS",
    "validate_annotation_record",
    "validate_manifest_and_corpus",
]
