# Ground Truth Split, Coverage Matrix & Data Quality Gap Report (`gt-v1.0.0`)

## 1. Split Distribution & 14-Family Anti-Leakage Architecture

Corpus totals: **43 document pairs** across **14 template families** (`controlled: 24`, `adversarial: 13`, `real_world: 6`).

No `template_family_id` and no `source_lineage_id` appears in more than one split. `validate_manifest_and_corpus()` in [`schema.py`](file:///d:/Print-Platform/backend/tests/ground_truth/schema.py) enforces pairwise set disjointness across `dev`, `val`, and `blind_test`.

| Split | Total Pairs | Controlled | Adversarial | Real-World | Disjoint Template Families (Count) | Intended Role |
|---|---:|---:|---:|---:|---|---|
| `dev` | 16 | 10 | 4 | 2 | **6**: `TPL-DEV-LIFE-A4`, `TPL-DEV-HEALTH-2COL`, `TPL-DEV-FORM-A4`, `TPL-DEV-LEGACY-FIXTURE`, `TPL-REAL-68P-A`, `TPL-REAL-68P-B` | Development, debugging, threshold inspection |
| `val` | 13 | 7 | 4 | 2 | **4**: `TPL-VAL-ANNUITY-B5L`, `TPL-VAL-GROUP-A4`, `TPL-VAL-ENDORSE-A4`, `TPL-REAL-MANTANGHONG-54P` | Parameter/calibration selection during P0-1..P0-5 |
| `blind_test` | 14 | 7 | 5 | 2 | **4**: `TPL-BLIND-CI-LETTER`, `TPL-BLIND-PENSION-A4`, `TPL-BLIND-SIG-A4`, `TPL-REAL-CHANGQINGSHU-122P` | Held-out final regression gate (zero tuning allowed) |
| **Total** | **43** | **24** | **13** | **6** | **14 (all disjoint)** | Full P0-1..P0-5 evaluation benchmark |

---

## 2. Sample Coverage Matrix

### 2.1 Controlled Tier (24 Pairs: Negative Controls + 15 Mutation Scenarios)

All 15 controlled mutation categories plus dedicated negative controls (`CONSISTENT` with recompression / benign metadata / legacy self-check) are covered across the three splits:

| # | Scenario Category (`scenario_tags`) | Covered Pair ID(s) | Split(s) | Scope | Expected Verdict(s) |
|---:|---|---|---|---|---|
| 0 | Negative controls (`zero_diff_recompression`, `zero_diff_self`) | `CTL-DEV-000`, `CTL-DEV-LEGACY-SAMPLE`, `CTL-VAL-000`, `CTL-BLIND-000` | `dev`, `val`, `blind_test` | `content_and_visual`, `both` | `CONSISTENT` |
| 1 | Amount modification (`modify_amount`) | `CTL-DEV-001`, `CTL-VAL-001`, `CTL-BLIND-001` | `dev`, `val`, `blind_test` | `content_and_visual` | `HAS_DIFFERENCES` |
| 2 | Date modification (`modify_date`) | `CTL-DEV-002`, `CTL-BLIND-002` | `dev`, `blind_test` | `content_and_visual` | `HAS_DIFFERENCES` |
| 3 | Text replacement (`replace_text`) | `CTL-DEV-003`, `CTL-BLIND-002` | `dev`, `blind_test` | `content_and_visual` | `HAS_DIFFERENCES` |
| 4 | Character deletion (`delete_char`) | `CTL-VAL-002` | `val` | `content_and_visual` | `HAS_DIFFERENCES` |
| 5 | Table cell modification (`modify_table_cell`) | `CTL-DEV-004`, `CTL-VAL-003`, `CTL-BLIND-003` | `dev`, `val`, `blind_test` | `content_and_visual` | `HAS_DIFFERENCES` |
| 6 | Row/column reorder (`change_row_col_order`) | `CTL-DEV-005` | `dev` | `content_and_visual` | `NEEDS_REVIEW` |
| 7 | Text block move (`move_text_block`) | `CTL-VAL-004` | `val` | `content_and_visual` | `NEEDS_REVIEW` |
| 8 | Image replacement (`replace_image`) | `CTL-DEV-006` | `dev` | `content_and_visual` | `HAS_DIFFERENCES` |
| 9 | Seal / stamp modification (`modify_seal`) | `CTL-BLIND-004` | `blind_test` | `content_and_visual` | `HAS_DIFFERENCES` |
| 10 | Page insert / delete (`insert_delete_page`) | `CTL-DEV-007` | `dev` | `content_and_visual` | `HAS_DIFFERENCES` |
| 11 | Page split / merge (`split_merge_page`) | `CTL-VAL-005` | `val` | `content_and_visual` | `NEEDS_REVIEW` |
| 12 | Page size / rotation change (`change_page_size_rotation`) | `CTL-BLIND-005` | `blind_test` | `both` | `NEEDS_REVIEW` |
| 13 | AcroForm field modification (`modify_form_field`) | `CTL-DEV-008` | `dev` | `both` | `HAS_DIFFERENCES` |
| 14 | Link / attachment modification (`modify_link_attachment`) | `CTL-VAL-006` | `val` | `pdf_object_and_integrity` | `HAS_DIFFERENCES` |
| 15 | OCG layer / signature modification (`modify_layer_signature`) | `CTL-BLIND-006` | `blind_test` | `both` | `HAS_DIFFERENCES` |

Note on `CTL-DEV-LEGACY-SAMPLE`: references the existing repository fixture [`desensitized_policy_sample.pdf`](file:///d:/Print-Platform/backend/tests/fixtures/pdf_compare_corpus/desensitized_policy_sample.pdf) unmodified for backward compatibility.

### 2.2 Adversarial Tier (13 Pairs: All 13 P0-1..P0-5 Failure Modes)

| # | Adversarial Scenario Tag | Pair ID | Split | Target P0 Problem | Scope | Expected Verdict |
|---:|---|---|---|---|---|---|
| 1 | `adv_same_text_table_rel_changed` | `ADV-DEV-001` | `dev` | P0-3 / Tables | `content_and_visual` | `HAS_DIFFERENCES` |
| 2 | `adv_hidden_text_layer` | `ADV-DEV-002` | `dev` | P0-3 / P0-5 (`Tr=3` invisible overlay) | `content_and_visual` | `HAS_DIFFERENCES` |
| 3 | `adv_page_insert_cascade_mismatch` | `ADV-DEV-003` | `dev` | P0-1 (global page alignment) | `content_and_visual` | `HAS_DIFFERENCES` |
| 4 | `adv_bbox_mask_adjacent_diff` | `ADV-DEV-004` | `dev` | P0-3 (fusion suppression radius) | `content_and_visual` | `HAS_DIFFERENCES` |
| 5 | `adv_global_page_shift` | `ADV-VAL-001` | `val` | P0-2 (registration vs shift traceability) | `content_and_visual` | `NEEDS_REVIEW` |
| 6 | `adv_tounicode_corruption` | `ADV-VAL-002` | `val` | P0-3 / P0-4 (CMap U+FFFF OCR fallback) | `content_and_visual` | `HAS_DIFFERENCES` |
| 7 | `adv_registration_erases_diff` | `ADV-VAL-003` | `val` | P0-2 (dual-channel unaligned vs aligned) | `content_and_visual` | `HAS_DIFFERENCES` |
| 8 | `adv_visual_same_form_changed` | `ADV-VAL-004` | `val` | P0-5 (visual identical, AcroForm `/V` changed) | `pdf_object_and_integrity` | `HAS_DIFFERENCES` |
| 9 | `adv_tiny_digit_in_image` | `ADV-BLIND-001` | `blind_test` | P0-2 / P0-3 (small raster glyph diff) | `content_and_visual` | `HAS_DIFFERENCES` |
| 10 | `adv_similar_template_pages` | `ADV-BLIND-002` | `blind_test` | P0-1 (repetitive schedule page matching) | `content_and_visual` | `HAS_DIFFERENCES` |
| 11 | `adv_fusion_suppresses_diff` | `ADV-BLIND-003` | `blind_test` | P0-3 (high-similarity clause suppression) | `content_and_visual` | `HAS_DIFFERENCES` |
| 12 | `adv_object_renumber_no_diff` | `ADV-BLIND-004` | `blind_test` | P0-5 (canonical object equivalence) | `both` | `CONSISTENT` |
| 13 | `adv_visual_same_sig_invalidated` | `ADV-BLIND-005` | `blind_test` | P0-5 (visual identical, RSA PKCS#7 broken) | `pdf_object_and_integrity` | `HAS_DIFFERENCES` |

### 2.3 Real-World Tier (6 Pairs: In-Place Gitignored References)

All real-world pairs reference files inside gitignored [`oldContracts/`](file:///d:/Print-Platform/oldContracts) and [`newContracts/`](file:///d:/Print-Platform/newContracts) (`external_gitignored = true`), with zero PDF copies and zero PII stored in annotations.

| Pair ID | Split | Template Family | Old -> New Page Count | Scenario Tags Covered | Expected Verdict | Scope |
|---|---|---|---|---|---|---|
| `REAL-DEV-SELF-202611180000798881` | `dev` | `TPL-REAL-68P-A` | 68 -> 68 | `real_ess_pdf_68p`, `real_self_zero_diff`, `real_gm_signature` | `CONSISTENT` | `content_and_visual` |
| `REAL-DEV-SELF-8808128326426688` | `dev` | `TPL-REAL-68P-B` | 68 -> 68 | `real_itext_ess_68p`, `real_self_zero_diff`, `real_gm_signature` | `CONSISTENT` | `content_and_visual` |
| `REAL-VAL-SELF-2026509234238988` | `val` | `TPL-REAL-MANTANGHONG-54P` | 54 -> 54 | `real_old_mantanghong_54p`, `real_self_zero_diff`, `real_gm_signature` | `CONSISTENT` | `content_and_visual` |
| `REAL-VAL-PAIR-2026509234238988` | `val` | `TPL-REAL-MANTANGHONG-54P` | 54 -> 56 | `real_cross_generator_pair`, `real_page_count_diff`, `real_tounicode_uffff`, `real_gm_signature` | `HAS_DIFFERENCES` | `both` |
| `REAL-BLIND-SELF-8808128326495588` | `blind_test` | `TPL-REAL-CHANGQINGSHU-122P` | 122 -> 122 | `real_old_changqingshu_122p`, `real_self_zero_diff`, `real_gm_signature` | `CONSISTENT` | `content_and_visual` |
| `REAL-BLIND-PAIR-8808128326495588` | `blind_test` | `TPL-REAL-CHANGQINGSHU-122P` | 122 -> 122 | `real_cross_generator_pair`, `real_122p_scale`, `real_rotation_270_to_0`, `real_tounicode_uffff`, `real_gm_signature` | `UNCERTAIN` | `both` |

---

## 3. Data Quality & Annotation Gap Report

In accordance with **No Fabricated Data** and **Explicit Uncertainty**:

1. **Controlled & Adversarial Deterministic Provenance**:
   - All 24 controlled pairs (except unmodified legacy fixture self-pair `CTL-DEV-LEGACY-SAMPLE`) and all 13 adversarial pairs were deterministically constructed from scratch by [`build_datasets.py`](file:///d:/Print-Platform/backend/tests/ground_truth/build_datasets.py) and independently audited via PyMuPDF text/object inspection and cryptographic verification (`deterministic_construction_verified`).
   - They represent synthetic/desensitized insurance layouts rather than arbitrary third-party scanning hardware noise, which is mitigated by pairing them with the 6 real-world contract pairs.

2. **Real-World Cross-Pair Annotation Gaps (Explicitly Marked Pending Dual Human Review)**:
   - `REAL-VAL-PAIR-2026509234238988` (`54p` vs `56p`) and `REAL-BLIND-PAIR-8808128326495588` (`122p` vs `122p`) carry verified structural differences on disk (page-count mismatch, cross-generator ESS-PDF/iText rebuild, P53-54 OCR typos `灵任公司`/`夷任公司`, P111-120 `/Rotate` 270->0 geometry shift, `/ToUnicode` `\uffff` CMap corruption, GM SM2 BJCA `/BJCA.pkcs7.detached` multi-revision signatures).
   - **Gap**: Complete line-by-line human business-value reconciliation across all interior clause/table pages of those two real contract pairs has **not** yet been completed offline, and GM SM2 cryptographic signature verification requires BJCA SM2 certificate-chain tooling not assumed present in standard CI. Both records carry `annotation_mode = "structural_verified_plus_pending_dual_human_review"`, empty `pending` human reviewer slots, and non-empty `known_uncertainties`. Specifically, `REAL-BLIND-PAIR-8808128326495588` has `expected_verdict = "UNCERTAIN"` until offline dual human arbitration completes.

3. **Unpaired Real-World Contracts**:
   - `newContracts/202611180000798881.pdf` (68p) and `newContracts/8808128326426688.pdf` (68p) have no `oldContracts/` counterpart in the workspace; they are utilized strictly as real-world negative self-comparison pairs (`REAL-DEV-SELF-*`) to measure false-positive resistance and latency on multi-generator 68-page real contracts.

4. **CI Execution Behavior Without Gitignored Directories**:
   - In clean CI checkouts lacking `oldContracts/` and `newContracts/`, `validate_manifest_and_corpus()` verifies SHA-256 checksums for all tracked `controlled` and `adversarial` PDFs (`external_gitignored = false`) and skips missing `external_gitignored = true` files cleanly without failing schema validation, while local evaluation runs against all 43 pairs including on-disk SHA-256 verification of the 6 real-world pairs.
