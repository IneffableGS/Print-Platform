"""Phase 0-C 基线评测产物防泄漏与核心评估逻辑校验测试。"""

from __future__ import annotations

import json
import re
from pathlib import Path

from tests.ground_truth.baseline_eval import (
    BASELINE_DIR,
    aggregate_split_metrics,
    assert_no_blind_leak,
    compute_engine_fingerprint,
    evaluate_single_pair,
    map_engine_page_relation,
    map_engine_verdict,
    match_pred_to_gt,
)

BLIND_LEAK_RE = re.compile(
    r"(CTL-BLIND-|ADV-BLIND-|REAL-BLIND-|TPL-BLIND-|TPL-REAL-CHANGQINGSHU|8808128326495588)"
)


def test_dev_val_detailed_results_integrity_and_isolation() -> None:
    path = BASELINE_DIR / "dev_val_detailed_results.json"
    assert path.is_file(), f"缺少 dev_val 明细文件: {path}"
    raw_text = path.read_text(encoding="utf-8")
    assert not BLIND_LEAK_RE.search(raw_text), "dev_val_detailed_results.json 不得出现任何 blind_test 标识"

    data = json.loads(raw_text)
    assert data["total_pairs"] == 29
    assert len(data["dev_pairs"]) == 16
    assert len(data["val_pairs"]) == 13
    assert all(p["split"] == "dev" for p in data["dev_pairs"])
    assert all(p["split"] == "val" for p in data["val_pairs"])
    fp_hex = str(data["engine_fingerprint"]["aggregate_sha256"])
    assert len(fp_hex) == 64 and all(ch in "0123456789abcdef" for ch in fp_hex)
    assert len(compute_engine_fingerprint()["aggregate_sha256"]) == 64


def test_blind_test_frozen_aggregate_no_leakage() -> None:
    path = BASELINE_DIR / "blind_test_frozen_aggregate.json"
    assert path.is_file(), f"缺少 blind_test 冻结聚合文件: {path}"
    raw_text = path.read_text(encoding="utf-8")
    assert_no_blind_leak(raw_text, "blind_test_frozen_aggregate.json")
    assert not BLIND_LEAK_RE.search(raw_text)

    data = json.loads(raw_text)
    assert "pairs" not in data
    assert "per_pair" not in data
    summary = data["blind_test_summary"]
    assert summary["total_pairs"] == 14
    assert "pairs" not in summary
    assert "per_pair" not in summary
    assert summary["verdict_evaluation"]["graded_total"] == 13
    for real_perf in summary["performance_and_resources"]["real_world_samples"]:
        assert "document_pair_id" not in real_perf


def test_baseline_evaluation_report_sections_and_no_leak() -> None:
    report_path = BASELINE_DIR / "BASELINE_EVALUATION_REPORT.md"
    assert report_path.is_file(), f"缺少基线评测报告: {report_path}"
    text = report_path.read_text(encoding="utf-8")
    assert not BLIND_LEAK_RE.search(text), "BASELINE_EVALUATION_REPORT.md 发生 blind_test 泄漏"
    for kw in ("页面匹配", "差异检测", "四态裁定", "P0-1", "P0-2", "P0-3", "P0-4", "P0-5", "300s"):
        assert kw in text, f"报告缺少关键章节或指标关键词: {kw}"


def test_verdict_and_page_relation_mappings() -> None:
    assert map_engine_verdict("一致") == "CONSISTENT"
    assert map_engine_verdict("存在异常") == "HAS_DIFFERENCES"
    assert map_engine_verdict("需复核") == "NEEDS_REVIEW"
    assert map_engine_verdict("无法判定") == "INDETERMINATE"

    assert map_engine_page_relation("one_to_one") == "one_to_one"
    assert map_engine_page_relation("missing") == "deleted"
    assert map_engine_page_relation("added") == "inserted"
    assert map_engine_page_relation("split_candidate") == "split_1_to_2"
    assert map_engine_page_relation("merge_candidate") == "merge_2_to_1"
    assert map_engine_page_relation("uncertain") == "uncertain"
    assert map_engine_page_relation("unreadable") == "uncertain"


def test_p05_invisible_object_guard_blocks_visual_false_hit() -> None:
    gt_acro = {
        "difference_id": "D-001",
        "old_page": 1,
        "new_page": 1,
        "difference_type": "acroform_field",
        "severity": "critical",
        "old_value": "BeneficiaryShare=100%",
        "new_value": "BeneficiaryShare=50%",
        "old_bbox": {"x0": 100.0, "y0": 100.0, "x1": 200.0, "y1": 120.0, "page_width": 595.0, "page_height": 842.0, "coord_space": "pdf_pt"},
        "new_bbox": {"x0": 100.0, "y0": 100.0, "x1": 200.0, "y1": 120.0, "page_width": 595.0, "page_height": 842.0, "coord_space": "pdf_pt"},
        "is_visible": False,
        "is_material": True,
        "is_expected_difference": True,
        "is_in_scope": True,
    }
    visual_noise = {
        "id": "DIFF-0001",
        "diffType": "graphic",
        "method": "opencv-visual",
        "oldPage": 1,
        "newPage": 1,
        "oldBBoxPdf": {"x0": 100.0, "y0": 100.0, "x1": 200.0, "y1": 120.0},
        "newBBoxPdf": {"x0": 100.0, "y0": 100.0, "x1": 200.0, "y1": 120.0},
        "oldText": "",
        "newText": "",
    }
    assert match_pred_to_gt(visual_noise, gt_acro) == 0.0

    gt_sig = {
        "difference_id": "D-001",
        "old_page": None,
        "new_page": None,
        "difference_type": "digital_signature",
        "severity": "critical",
        "old_value": "valid",
        "new_value": "invalid",
        "old_bbox": None,
        "new_bbox": None,
        "is_visible": False,
        "is_material": True,
        "is_expected_difference": True,
        "is_in_scope": True,
    }
    assert match_pred_to_gt(visual_noise, gt_sig) == 0.0

    explicit_obj_pred = {
        "id": "DIFF-0002",
        "diffType": "acroform_object",
        "method": "pdf-acroform-audit",
        "oldPage": 1,
        "newPage": 1,
        "oldBBoxPdf": {"x0": 100.0, "y0": 100.0, "x1": 200.0, "y1": 120.0},
        "newBBoxPdf": {"x0": 100.0, "y0": 100.0, "x1": 200.0, "y1": 120.0},
        "oldText": "100%",
        "newText": "50%",
    }
    assert match_pred_to_gt(explicit_obj_pred, gt_acro) > 0.0


def test_confusion_matrix_and_fail_closed_counting() -> None:
    fake_ann = {
        "document_pair_id": "UNIT-PAIR-1",
        "split": "val",
        "dataset_tier": "adversarial",
        "template_family_id": "TPL-UNIT",
        "scenario_tags": ["adv_visual_same_form_changed"],
        "comparison_scope": "pdf_object_and_integrity",
        "old_pdf": {"page_count": 1},
        "new_pdf": {"page_count": 1},
        "expected_verdict": "HAS_DIFFERENCES",
        "page_mapping_ground_truth": [
            {
                "relation_id": "PM-001",
                "relation_type": "one_to_one",
                "old_pages": [1],
                "new_pages": [1],
                "old_page": 1,
                "new_page": 1,
                "annotation_status": "confirmed",
                "notes": "unit",
            }
        ],
        "differences": [
            {
                "difference_id": "D-001",
                "old_page": 1,
                "new_page": 1,
                "difference_type": "acroform_field",
                "severity": "critical",
                "old_value": "A",
                "new_value": "B",
                "old_bbox": None,
                "new_bbox": None,
                "is_material": True,
                "is_expected_difference": True,
                "is_in_scope": True,
                "is_visible": False,
                "related_object_type": "acroform_field",
                "semantic_change_summary": "unit",
                "annotation_status": "confirmed",
                "reviewer": "unit",
                "review_timestamp": "2026-12-01T00:00:00+08:00",
            }
        ],
        "quality_control": {"annotation_mode": "deterministic_construction_verified"},
    }
    fake_exec = {
        "compare_elapsed_sec": 0.1,
        "worker_total_sec": 0.1,
        "peak_rss_mb": 50.0,
        "rss_before_mb": 50.0,
        "rss_after_mb": 50.0,
        "tracemalloc_peak_mb": 1.0,
        "timed_out": False,
        "error": "",
        "result": {
            "verdict": "一致",
            "pageMatches": [{"relation": "one_to_one", "oldPages": [1], "newPages": [1]}],
            "diffs": [],
            "summary": {"coverage": {}},
        },
    }
    evaluated = evaluate_single_pair(fake_ann, fake_exec)
    assert evaluated["fail_closed_violation"] is True
    assert evaluated["diff_detection"]["fn"] == 1
    agg = aggregate_split_metrics([evaluated])
    assert agg["verdict_evaluation"]["fail_closed_violations"] == 1
    assert agg["verdict_evaluation"]["confusion_matrix"]["HAS_DIFFERENCES"]["CONSISTENT"] == 1
