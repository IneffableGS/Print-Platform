# Ground Truth Dataset Annotation & Schema Specification (`gt-v1.0.0`)

## 1. Purpose and Versioning

This document defines the canonical schema, coordinate system, page-alignment semantics, object-level annotation rules, quality-control protocol, and anti-leakage constraints for Print-Platform's PDF Comparison Engine Ground Truth corpus (`dataset_version = "gt-v1.0.0"`, `schema_version = "1.0.0"`).

All machine-checkable schema and integrity invariants are enforced by [`schema.py`](file:///d:/Print-Platform/backend/tests/ground_truth/schema.py).

- **Dataset Tiers (`TIERS`)**: `controlled`, `real_world`, `adversarial`
- **Dataset Splits (`SPLITS`)**: `dev`, `val`, `blind_test`
- **Top-Level Verdicts (`VERDICTS`)**: `CONSISTENT`, `HAS_DIFFERENCES`, `NEEDS_REVIEW`, `INDETERMINATE`, `UNCERTAIN`
  - Note: Production engine four-state verdict targets (`CONSISTENT`, `HAS_DIFFERENCES`, `NEEDS_REVIEW`, `INDETERMINATE`) are augmented at the Ground Truth level with `UNCERTAIN` where full page-by-page human ground-truthing of interior real-world contract pages is explicitly incomplete (`REAL-BLIND-PAIR-8808128326495588`).
- **Comparison Scopes (`COMPARISON_SCOPES`)**:
  - `content_and_visual`: Visible text, tables, layout, vector graphics, raster images, seals/stamps, QR/barcodes, and hidden text layer visibility conflicts.
  - `pdf_object_and_integrity`: Non-visual or structural PDF objects (AcroForm `/V`, annotations, link URIs, attachments, OCG state, XMP/Info metadata, ToUnicode CMap, digital signatures).
  - `both`: Both visible content and PDF internal object/integrity verification are in scope.

---

## 2. Coordinate System Specification (`pdf_pt`)

Every spatial bounding box (`old_bbox`, `new_bbox`) uses:

- `coord_space`: `"pdf_pt"` (mandatory exact literal).
- **Origin & Axes**: Top-left `(0, 0)` of the **rendered / rotation-applied visual page frame** (matching PyMuPDF `page.rect` dimensions after `/Rotate` is taken into account), with `+x` rightward and `+y` downward in standard PDF points (`1 pt = 1/72 inch`).
- **Required Keys**: `x0`, `y0`, `x1`, `y1`, `page_width`, `page_height`, `coord_space`.
- **Bounds Invariant**:
  - `0.0 <= x0 < x1 <= page_width + 1.0`
  - `0.0 <= y0 < y1 <= page_height + 1.0`
- **Nullability**: `old_bbox` or `new_bbox` is `null` for whole-document metadata/signature differences (`related_object_type` in `{"metadata", "digital_signature", "embedded_file", "ocg_layer"}` when unanchored) or the absent side of a `page_inserted` / `page_deleted` / `text_insert` / `text_delete` event.

---

## 3. Top-Level Record & PDF Asset Contract

Each pair lives at `backend/tests/ground_truth/annotations/<tier>/<document_pair_id>.json` and is indexed in [`manifest.json`](file:///d:/Print-Platform/backend/tests/ground_truth/manifest.json).

Required top-level fields:
1. `schema_version` (`"1.0.0"`)
2. `dataset_version` (`"gt-v1.0.0"`)
3. `document_pair_id` (unique identifier)
4. `dataset_tier` (`controlled` | `real_world` | `adversarial`)
5. `split` (`dev` | `val` | `blind_test`)
6. `template_family_id` (used for strict split anti-leakage)
7. `source_lineage_id` (used for strict split anti-leakage)
8. `scenario_tags` (non-empty list of scenario identifiers)
9. `old_pdf`, `new_pdf` (`path`, `sha256`, `page_count`, `external_gitignored`, `source_type`, `desensitization_status`)
10. `old_pdf_hash`, `new_pdf_hash` (64-char SHA-256 hex digest matching `old_pdf.sha256` / `new_pdf.sha256` and verified against bytes on disk)
11. `generation_or_modification_process`
12. `expected_verdict`
13. `comparison_scope`
14. `page_mapping_ground_truth`
15. `differences`
16. `quality_control`

---

## 4. Difference Item Schema (18 Required Fields)

Every entry in `differences` MUST contain all 18 fields defined in `REQUIRED_DIFF_FIELDS` in [`schema.py`](file:///d:/Print-Platform/backend/tests/ground_truth/schema.py):

| # | Field | Type / Vocabulary | Semantics |
|---|-------|-------------------|-----------|
| 1 | `difference_id` | `str` (unique per pair, e.g., `D-001`) | Stable per-pair item ID |
| 2 | `old_page` | `int \| null` | 1-based page index in old PDF (`null` for inserted new page or doc-level object) |
| 3 | `new_page` | `int \| null` | 1-based page index in new PDF (`null` for deleted old page or doc-level object) |
| 4 | `difference_type` | `DIFF_TYPES` (30 values) | Fine-grained diff category |
| 5 | `severity` | `critical \| major \| minor \| info` | Business/compliance severity |
| 6 | `old_value` | `str` | Canonical representation before change |
| 7 | `new_value` | `str` | Canonical representation after change |
| 8 | `old_bbox` | `pdf_pt dict \| null` | Bounding box in old PDF visual frame |
| 9 | `new_bbox` | `pdf_pt dict \| null` | Bounding box in new PDF visual frame |
| 10 | `is_material` | `bool` | Whether difference affects legal/business/integrity semantics |
| 11 | `is_expected_difference` | `bool` | Whether difference is an intentional ground-truth mutation (`true`) vs incidental noise |
| 12 | `is_in_scope` | `bool` | Whether difference falls inside `comparison_scope` for grading |
| 13 | `is_visible` | `bool` | `true` for page-rendered content; `false` for invisible/object-level changes (e.g., `/V`, `/ToUnicode`, hidden text layer `Tr=3`, doc metadata, broken PKCS#7 digest) |
| 14 | `related_object_type` | `OBJECT_TYPES` (17 values) | Underlying structural or visual entity |
| 15 | `semantic_change_summary` | `str` | Concise human-readable description without PII |
| 16 | `annotation_status` | `ANNOTATION_STATUSES` | `confirmed`, `uncertain`, `conflict_pending_arbitration`, `pending_dual_human_review` |
| 17 | `reviewer` | `str` | Attribution string (`deterministic-ground-truth-audit` or verified offline reviewer ID) |
| 18 | `review_timestamp` | ISO-8601 `str` | Timestamp of verification/arbitration |

Allowed vocabularies in [`schema.py`](file:///d:/Print-Platform/backend/tests/ground_truth/schema.py):
- `DIFF_TYPES`: `amount`, `date`, `identifier`, `text_replace`, `text_delete`, `text_insert`, `clause_critical`, `table_cell`, `table_row_col_order`, `table_structure`, `layout_shift`, `page_inserted`, `page_deleted`, `page_split`, `page_merged`, `page_reordered`, `page_geometry`, `image_content`, `seal_stamp`, `qr_barcode`, `vector_graphic`, `hidden_text_layer`, `font_encoding_cmap`, `acroform_field`, `annotation`, `hyperlink`, `attachment`, `ocg_layer`, `metadata`, `digital_signature`.
- `OBJECT_TYPES`: `text_run`, `table_cell`, `table`, `image_xobject`, `vector_path`, `seal_stamp`, `qr_code`, `page`, `acroform_field`, `annotation`, `link`, `embedded_file`, `ocg_layer`, `page_box`, `metadata`, `digital_signature`, `font_cmap`.

---

## 5. Page Mapping Ground Truth Contract

`page_mapping_ground_truth` is mandatory for all pairs, including negative controls (`CONSISTENT`).

Required fields per entry:
- `relation_id` (`str`, e.g., `PM-001`)
- `relation_type`: `one_to_one`, `deleted`, `inserted`, `split_1_to_2`, `merge_2_to_1`, `reordered_1_to_1`, `uncertain`
- `old_pages`: `list[int]` (1-based page numbers on old side)
- `new_pages`: `list[int]` (1-based page numbers on new side)
- `old_page`: `int | null` (primary old page)
- `new_page`: `int | null` (primary new page)
- `annotation_status`: `ANNOTATION_STATUSES`
- `notes`: `str`

**Completeness Invariant**: The union of all `old_pages` MUST equal `{1, ..., old_pdf.page_count}`, and the union of all `new_pages` MUST equal `{1, ..., new_pdf.page_count}`.

---

## 6. PDF Object-Level & Integrity Annotation Rules

To address P0-5 and visually identical tampering:
1. Pairs whose page rasters at standard DPI are visually identical while internal PDF state differs (`ADV-VAL-004` AcroForm `/V` override, `ADV-BLIND-005` detached RSA-2048 PKCS#7 invalidation via single-byte Producer modification, `CTL-VAL-006` hyperlink/attachment differences, `CTL-BLIND-006` `/OCG` default state & signature differences) MUST set `comparison_scope` to `"pdf_object_and_integrity"` or `"both"`.
2. Hidden/internal mutations set `is_visible = false` and use specific `related_object_type` values (`acroform_field`, `link`, `embedded_file`, `ocg_layer`, `font_cmap`, `metadata`, `digital_signature`, or `text_run` for PDF render mode `Tr=3` invisible overlay).
3. Benign cross-build structural churn (`ADV-BLIND-004` object renumbering, stream recompression, benign `CreationDate`/`ModDate` timestamp differences in `CTL-*-000` negative controls) MUST NOT be labeled as material differences (`expected_verdict = "CONSISTENT"`, `differences = []`).

---

## 7. Quality Control, Provenance & Explicit Uncertainty

Every record carries a `quality_control` block (`annotation_mode`, `raw_annotations`, `arbitration_record`, `known_uncertainties`):

- **Controlled & Adversarial pairs**: Use `annotation_mode = "deterministic_construction_verified"`. All mutations are deterministically injected by [`build_datasets.py`](file:///d:/Print-Platform/backend/tests/ground_truth/build_datasets.py) and independently audited via PyMuPDF text/object/crypto inspection (`deterministic-recipe-builder` + `independent-pymupdf-audit` -> `deterministic-ground-truth-audit`). No fabricated human reviewer names are used.
- **Real-world self-pairs**: Self-comparison against identical file hashes verifies zero false-positive stability across real production formatting (68p ESS-PDF, 54p legacy, 122p rotated legacy) with `expected_verdict = "CONSISTENT"`.
- **Real-world cross-version pairs (`REAL-VAL-PAIR-2026509234238988`, `REAL-BLIND-PAIR-8808128326495588`)**: Structural and non-PII facts (page counts, page insertions, PageSize/Rotate geometry changes, `/ToUnicode` `\uffff` corruption counts, OCR/digital generation shifts, GM SM2 signature headers) are verified directly on disk and marked `confirmed`, while unverified interior business values carry `annotation_mode = "structural_verified_plus_pending_dual_human_review"`, explicit `pending` reviewer slots (`human-reviewer-slot-1`, `human-reviewer-slot-2`, `human-arbitrator-slot`), and non-empty `known_uncertainties`.

---

## 8. Anti-Leakage & Privacy Rules

1. **Strict Split Disjointness**: No `template_family_id` and no `source_lineage_id` may appear in more than one split (`dev`, `val`, `blind_test`). Enforced automatically by `validate_manifest_and_corpus()`.
2. **Real Contract Isolation**: Gitignored directories [`oldContracts/`](file:///d:/Print-Platform/oldContracts) and [`newContracts/`](file:///d:/Print-Platform/newContracts) are referenced in-place via repo-relative paths (`external_gitignored = true`). They MUST NOT be copied, moved, committed, or have customer PII serialized into JSON, markdown, or test files.
3. **Engine Independence**: Neither [`schema.py`](file:///d:/Print-Platform/backend/tests/ground_truth/schema.py) nor [`build_datasets.py`](file:///d:/Print-Platform/backend/tests/ground_truth/build_datasets.py) may import `app.services.pdf_compare`. Ground truth bboxes and diffs come directly from construction geometry and independent PyMuPDF/cryptography/zxing inspection, never from the engine under test.
