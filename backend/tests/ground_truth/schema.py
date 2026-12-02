"""Schema definitions and strict validation for the Ground Truth dataset."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "1.0.0"
DATASET_VERSION = "gt-v1.0.0"

TIERS = {"controlled", "real_world", "adversarial"}
SPLITS = {"dev", "val", "blind_test"}
VERDICTS = {"CONSISTENT", "HAS_DIFFERENCES", "NEEDS_REVIEW", "INDETERMINATE", "UNCERTAIN"}
COMPARISON_SCOPES = {"content_and_visual", "pdf_object_and_integrity", "both"}
PAGE_RELATIONS = {
    "one_to_one",
    "deleted",
    "inserted",
    "split_1_to_2",
    "merge_2_to_1",
    "reordered_1_to_1",
    "uncertain",
}
SEVERITIES = {"critical", "major", "minor", "info"}
ANNOTATION_STATUSES = {
    "confirmed",
    "uncertain",
    "conflict_pending_arbitration",
    "pending_dual_human_review",
}
DIFF_TYPES = {
    "amount",
    "date",
    "identifier",
    "text_replace",
    "text_delete",
    "text_insert",
    "clause_critical",
    "table_cell",
    "table_row_col_order",
    "table_structure",
    "layout_shift",
    "page_inserted",
    "page_deleted",
    "page_split",
    "page_merged",
    "page_reordered",
    "page_geometry",
    "image_content",
    "seal_stamp",
    "qr_barcode",
    "vector_graphic",
    "hidden_text_layer",
    "font_encoding_cmap",
    "acroform_field",
    "annotation",
    "hyperlink",
    "attachment",
    "ocg_layer",
    "metadata",
    "digital_signature",
}
OBJECT_TYPES = {
    "text_run",
    "table_cell",
    "table",
    "image_xobject",
    "vector_path",
    "seal_stamp",
    "qr_code",
    "page",
    "acroform_field",
    "annotation",
    "link",
    "embedded_file",
    "ocg_layer",
    "page_box",
    "metadata",
    "digital_signature",
    "font_cmap",
}

REQUIRED_DIFF_FIELDS = {
    "difference_id",
    "old_page",
    "new_page",
    "difference_type",
    "severity",
    "old_value",
    "new_value",
    "old_bbox",
    "new_bbox",
    "is_material",
    "is_expected_difference",
    "is_in_scope",
    "is_visible",
    "related_object_type",
    "semantic_change_summary",
    "annotation_status",
    "reviewer",
    "review_timestamp",
}

REQUIRED_PDF_META_FIELDS = {
    "path",
    "sha256",
    "page_count",
    "external_gitignored",
    "source_type",
    "desensitization_status",
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _validate_bbox(bbox: Any, label: str) -> None:
    if bbox is None:
        return
    if not isinstance(bbox, dict):
        raise ValueError(f"{label} must be a dict or None")
    for k in ("x0", "y0", "x1", "y1", "page_width", "page_height", "coord_space"):
        if k not in bbox:
            raise ValueError(f"{label} missing key {k}")
    if bbox["coord_space"] != "pdf_pt":
        raise ValueError(f"{label}.coord_space must be 'pdf_pt', got {bbox['coord_space']!r}")
    x0 = float(bbox["x0"])
    y0 = float(bbox["y0"])
    x1 = float(bbox["x1"])
    y1 = float(bbox["y1"])
    pw = float(bbox["page_width"])
    ph = float(bbox["page_height"])
    if not (0.0 <= x0 < x1 <= pw + 1.0):
        raise ValueError(f"{label} x coordinates out of bounds: ({x0}, {x1}) vs width {pw}")
    if not (0.0 <= y0 < y1 <= ph + 1.0):
        raise ValueError(f"{label} y coordinates out of bounds: ({y0}, {y1}) vs height {ph}")


def validate_annotation_record(record: dict[str, Any]) -> None:
    """Validate one per-pair Ground Truth annotation dictionary."""
    required_top = {
        "schema_version",
        "dataset_version",
        "document_pair_id",
        "dataset_tier",
        "split",
        "template_family_id",
        "source_lineage_id",
        "scenario_tags",
        "old_pdf",
        "new_pdf",
        "old_pdf_hash",
        "new_pdf_hash",
        "generation_or_modification_process",
        "expected_verdict",
        "comparison_scope",
        "page_mapping_ground_truth",
        "differences",
        "quality_control",
    }
    missing = sorted(required_top - set(record.keys()))
    if missing:
        raise ValueError(f"{record.get('document_pair_id', '?')} missing top-level keys: {missing}")

    pair_id = str(record["document_pair_id"])
    if record["schema_version"] != SCHEMA_VERSION:
        raise ValueError(f"{pair_id}: invalid schema_version {record['schema_version']!r}")
    if record["dataset_version"] != DATASET_VERSION:
        raise ValueError(f"{pair_id}: invalid dataset_version {record['dataset_version']!r}")
    if record["dataset_tier"] not in TIERS:
        raise ValueError(f"{pair_id}: invalid dataset_tier {record['dataset_tier']!r}")
    if record["split"] not in SPLITS:
        raise ValueError(f"{pair_id}: invalid split {record['split']!r}")
    if record["expected_verdict"] not in VERDICTS:
        raise ValueError(f"{pair_id}: invalid expected_verdict {record['expected_verdict']!r}")
    if record["comparison_scope"] not in COMPARISON_SCOPES:
        raise ValueError(f"{pair_id}: invalid comparison_scope {record['comparison_scope']!r}")
    if not isinstance(record["scenario_tags"], list) or not record["scenario_tags"]:
        raise ValueError(f"{pair_id}: scenario_tags must be a non-empty list")

    for side in ("old_pdf", "new_pdf"):
        meta = record[side]
        if not isinstance(meta, dict):
            raise ValueError(f"{pair_id}: {side} must be a dict")
        m_miss = sorted(REQUIRED_PDF_META_FIELDS - set(meta.keys()))
        if m_miss:
            raise ValueError(f"{pair_id}: {side} missing keys {m_miss}")
        if not isinstance(meta["page_count"], int) or meta["page_count"] < 1:
            raise ValueError(f"{pair_id}: {side}.page_count must be >= 1")
        if len(str(meta["sha256"])) != 64:
            raise ValueError(f"{pair_id}: {side}.sha256 must be 64 hex chars")

    if record["old_pdf_hash"] != record["old_pdf"]["sha256"]:
        raise ValueError(f"{pair_id}: old_pdf_hash mismatch with old_pdf.sha256")
    if record["new_pdf_hash"] != record["new_pdf"]["sha256"]:
        raise ValueError(f"{pair_id}: new_pdf_hash mismatch with new_pdf.sha256")

    # Validate page mapping completeness for all pages in both PDFs
    old_seen: set[int] = set()
    new_seen: set[int] = set()
    mappings = record["page_mapping_ground_truth"]
    if not isinstance(mappings, list) or not mappings:
        raise ValueError(f"{pair_id}: page_mapping_ground_truth must be non-empty")
    for idx, item in enumerate(mappings):
        if not isinstance(item, dict):
            raise ValueError(f"{pair_id}: page_mapping[{idx}] must be dict")
        for key in (
            "relation_id",
            "relation_type",
            "old_pages",
            "new_pages",
            "old_page",
            "new_page",
            "annotation_status",
            "notes",
        ):
            if key not in item:
                raise ValueError(f"{pair_id}: page_mapping[{idx}] missing {key}")
        if item["relation_type"] not in PAGE_RELATIONS:
            raise ValueError(f"{pair_id}: invalid page relation_type {item['relation_type']!r}")
        if item["annotation_status"] not in ANNOTATION_STATUSES:
            raise ValueError(f"{pair_id}: invalid page annotation_status {item['annotation_status']!r}")
        for p in item["old_pages"]:
            old_seen.add(int(p))
        for p in item["new_pages"]:
            new_seen.add(int(p))

    expected_old = set(range(1, record["old_pdf"]["page_count"] + 1))
    expected_new = set(range(1, record["new_pdf"]["page_count"] + 1))
    if old_seen != expected_old:
        raise ValueError(
            f"{pair_id}: page_mapping old_pages {sorted(expected_old - old_seen)} missing or extra {sorted(old_seen - expected_old)}"
        )
    if new_seen != expected_new:
        raise ValueError(
            f"{pair_id}: page_mapping new_pages {sorted(expected_new - new_seen)} missing or extra {sorted(new_seen - expected_new)}"
        )

    # Validate differences
    diffs = record["differences"]
    if not isinstance(diffs, list):
        raise ValueError(f"{pair_id}: differences must be a list")
    seen_diff_ids: set[str] = set()
    for idx, diff in enumerate(diffs):
        if not isinstance(diff, dict):
            raise ValueError(f"{pair_id}: difference[{idx}] must be a dict")
        d_miss = sorted(REQUIRED_DIFF_FIELDS - set(diff.keys()))
        if d_miss:
            raise ValueError(f"{pair_id}: difference[{idx}] missing {d_miss}")
        did = str(diff["difference_id"])
        if did in seen_diff_ids:
            raise ValueError(f"{pair_id}: duplicate difference_id {did}")
        seen_diff_ids.add(did)
        if diff["difference_type"] not in DIFF_TYPES:
            raise ValueError(f"{pair_id}.{did}: invalid difference_type {diff['difference_type']!r}")
        if diff["severity"] not in SEVERITIES:
            raise ValueError(f"{pair_id}.{did}: invalid severity {diff['severity']!r}")
        if diff["related_object_type"] not in OBJECT_TYPES:
            raise ValueError(f"{pair_id}.{did}: invalid related_object_type {diff['related_object_type']!r}")
        if diff["annotation_status"] not in ANNOTATION_STATUSES:
            raise ValueError(f"{pair_id}.{did}: invalid annotation_status {diff['annotation_status']!r}")
        for bool_k in ("is_material", "is_expected_difference", "is_in_scope", "is_visible"):
            if not isinstance(diff[bool_k], bool):
                raise ValueError(f"{pair_id}.{did}: {bool_k} must be bool")
        _validate_bbox(diff["old_bbox"], f"{pair_id}.{did}.old_bbox")
        _validate_bbox(diff["new_bbox"], f"{pair_id}.{did}.new_bbox")

    # Validate quality_control
    qc = record["quality_control"]
    if not isinstance(qc, dict):
        raise ValueError(f"{pair_id}: quality_control must be dict")
    for k in ("annotation_mode", "raw_annotations", "arbitration_record", "known_uncertainties"):
        if k not in qc:
            raise ValueError(f"{pair_id}: quality_control missing {k}")
    if not isinstance(qc["raw_annotations"], list) or not qc["raw_annotations"]:
        raise ValueError(f"{pair_id}: quality_control.raw_annotations must be non-empty")


def validate_manifest_and_corpus(repo_root: Path) -> dict[str, Any]:
    """Validate manifest.json, all annotations, split isolation, and on-disk PDF hashes."""
    gt_root = repo_root / "backend" / "tests" / "ground_truth"
    manifest_path = gt_root / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Missing manifest: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    for key in ("manifest_version", "dataset_version", "created_at", "splits_summary", "pairs"):
        if key not in manifest:
            raise ValueError(f"manifest.json missing key {key}")
    if manifest["dataset_version"] != DATASET_VERSION:
        raise ValueError(f"manifest dataset_version mismatch: {manifest['dataset_version']!r}")

    pairs = manifest["pairs"]
    if not isinstance(pairs, list) or not pairs:
        raise ValueError("manifest.pairs must be a non-empty list")

    split_templates: dict[str, set[str]] = {s: set() for s in SPLITS}
    split_lineages: dict[str, set[str]] = {s: set() for s in SPLITS}
    seen_pair_ids: set[str] = set()

    for entry in pairs:
        pid = str(entry["document_pair_id"])
        if pid in seen_pair_ids:
            raise ValueError(f"Duplicate document_pair_id in manifest: {pid}")
        seen_pair_ids.add(pid)
        ann_path = repo_root / entry["annotation_path"]
        if not ann_path.is_file():
            raise FileNotFoundError(f"Missing annotation file: {ann_path}")
        record = json.loads(ann_path.read_text(encoding="utf-8"))
        validate_annotation_record(record)
        if record["document_pair_id"] != pid:
            raise ValueError(f"Pair ID mismatch: manifest {pid} vs annotation {record['document_pair_id']}")
        if record["dataset_tier"] != entry["dataset_tier"] or record["split"] != entry["split"]:
            raise ValueError(f"Tier/split mismatch for {pid}")

        split = record["split"]
        split_templates[split].add(record["template_family_id"])
        split_lineages[split].add(record["source_lineage_id"])

        for side in ("old_pdf", "new_pdf"):
            meta = record[side]
            pdf_path = repo_root / meta["path"]
            if not meta["external_gitignored"]:
                if not pdf_path.is_file():
                    raise FileNotFoundError(f"Missing managed PDF for {pid} {side}: {pdf_path}")
            if pdf_path.is_file():
                actual_sha = sha256_file(pdf_path)
                if actual_sha != meta["sha256"]:
                    raise ValueError(
                        f"SHA-256 mismatch for {pid} {side} ({pdf_path}): {actual_sha} != {meta['sha256']}"
                    )

    # Strict anti-leakage check across dev / val / blind_test
    split_list = sorted(SPLITS)
    for i in range(len(split_list)):
        for j in range(i + 1, len(split_list)):
            s1, s2 = split_list[i], split_list[j]
            overlap_tpl = split_templates[s1] & split_templates[s2]
            if overlap_tpl:
                raise ValueError(f"Template family leakage between {s1} and {s2}: {sorted(overlap_tpl)}")
            overlap_lin = split_lineages[s1] & split_lineages[s2]
            if overlap_lin:
                raise ValueError(f"Source lineage leakage between {s1} and {s2}: {sorted(overlap_lin)}")

    return manifest
