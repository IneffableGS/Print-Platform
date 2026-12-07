"""Phase 1 P0 false-negative & high-ROI performance regression tests."""

from __future__ import annotations

import pymupdf

from app.services.pdf_compare.engine import compare_pdf_bytes
from app.services.pdf_compare.extract import _detect_garbled_font_regions
from app.services.pdf_compare.normalize import is_margin_sidebar_text, is_page_footer
from app.services.pdf_compare.reflow import select_reflow_windows
from app.services.pdf_compare.semantic import run_semantic_verification
from app.services.pdf_compare.tables import _diff_one_table
from app.services.pdf_compare.text_diff import _classify_with_evidence


def _make_table_pdf(header_unit: str) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    xs = [48, 160, 320, 520]
    top_y = 100
    row_h = 24
    rows = 5
    for r in range(rows + 1):
        page.draw_line((xs[0], top_y + r * row_h), (xs[-1], top_y + r * row_h), width=0.5)
    for x in xs:
        page.draw_line((x, top_y), (x, top_y + rows * row_h), width=0.5)
    headers = ["PolicyYear", f"CashValue({header_unit})", "PaidUp"]
    for c, txt in enumerate(headers):
        page.insert_text((xs[c] + 6, top_y + 16), txt, fontsize=10)
    for r in range(1, rows):
        vals = [str(r), f"{r * 1000:.2f}", f"{r * 500:.2f}"]
        for c, val in enumerate(vals):
            page.insert_text((xs[c] + 6, top_y + r * row_h + 16), val, fontsize=10)
    data = doc.tobytes()
    doc.close()
    return data


def test_p0_table_header_unit_change_detected_as_high_risk():
    old_pdf = _make_table_pdf("YUAN")
    new_pdf = _make_table_pdf("WAN")
    res = compare_pdf_bytes(
        old_pdf,
        new_pdf,
        task_id="P1-HDR-UNIT",
        old_name="old.pdf",
        new_name="new.pdf",
    )
    assert res["verdictCode"] == "HAS_DIFFERENCES"
    hdr_diffs = [
        d for d in res["diffs"]
        if d.get("diffType") == "table_data" and (d.get("evidence") or {}).get("kind") == "header_change"
    ]
    assert hdr_diffs, f"Expected header_change diff, got: {res['diffs']}"
    assert hdr_diffs[0]["risk"] == "high"
    assert "YUAN" in hdr_diffs[0]["oldText"]
    assert "WAN" in hdr_diffs[0]["newText"]


def test_p0_unkeyed_hungarian_fallback_does_not_skip_key_column_diff():
    # Duplicate key '1' forces unkeyed Hungarian fallback; row 1 changes key '10' -> '11' while other cols match.
    left_tbl = {
        "header": ["保单年度", "现金价值", "身故给付"],
        "rows": [
            ["1", "1000.00", "50000.00"],
            ["1", "1000.00", "50000.00"],
            ["10", "25000.00", "50000.00"],
        ],
        "keyColumn": 0,
        "bbox": [40.0, 100.0, 540.0, 220.0],
        "cellBoxes": [],
        "source": "pymupdf-lines",
    }
    right_tbl = {
        **left_tbl,
        "rows": [
            ["1", "1000.00", "50000.00"],
            ["1", "1000.00", "50000.00"],
            ["11", "25000.00", "50000.00"],
        ],
    }
    page_stub = {"pageNumber": 1, "width": 595.0, "height": 842.0}
    diffs = _diff_one_table(page_stub, page_stub, left_tbl, right_tbl)
    cell_diffs = [d for d in diffs if (d.get("evidence") or {}).get("kind") == "cell"]
    assert any("10" in d["oldText"] and "11" in d["newText"] for d in cell_diffs), diffs


def test_p0_body_fraction_and_heading_not_downgraded_as_page_footer():
    # Body area (y=300..315 on 842pt page): beneficiary share 1/2 -> 1/3 must stay numeric/high
    dt, risk, ev = _classify_with_evidence(
        "1/2",
        "1/3",
        old_bbox=[200.0, 300.0, 240.0, 315.0],
        new_bbox=[200.0, 300.0, 240.0, 315.0],
        old_page_size=(595.0, 842.0),
        new_page_size=(595.0, 842.0),
    )
    assert dt == "numeric"
    assert risk == "high"
    assert ev["riskReason"] == "numeric_token_change"

    # Marginal footer area (y=800..815 on 842pt page): 1/128 -> 2/128 is a page footer
    dt_m, risk_m, ev_m = _classify_with_evidence(
        "1/128",
        "2/128",
        old_bbox=[260.0, 800.0, 320.0, 815.0],
        new_bbox=[260.0, 800.0, 320.0, 815.0],
        old_page_size=(595.0, 842.0),
        new_page_size=(595.0, 842.0),
    )
    assert (dt_m, risk_m) == ("text", "low")
    assert ev_m["riskReason"] == "page_number_footer"

    # Bare section heading in page body must not be treated as margin sidebar
    assert not is_margin_sidebar_text("保险单", bbox=[200.0, 180.0, 360.0, 210.0], page_size=(595.0, 842.0))
    assert not is_page_footer("现金价值表", bbox=[200.0, 180.0, 360.0, 210.0], page_size=(595.0, 842.0))
    # 100+ page sidebar counter & space-separated Chinese footer
    assert is_margin_sidebar_text("105/128保险条款")
    assert is_page_footer("第 15 页 共 128 页")


def test_p0_reflow_absorbs_adjacent_uncertain_page_with_spillover():
    p1_old = {"pageNumber": 1, "width": 595, "height": 842, "blocks": [{"text": "甲条款内容延续到下一页的完整长句子示例", "norm": "甲条款内容延续到下一页的完整长句子示例", "bbox": [40, 700, 500, 720], "clauses": []}]}
    p2_old = {"pageNumber": 2, "width": 595, "height": 842, "blocks": [{"text": "乙条款内容在第二页开头继续展开说明细节信息", "norm": "乙条款内容在第二页开头继续展开说明细节信息", "bbox": [40, 80, 500, 100], "clauses": []}]}
    p1_new = {"pageNumber": 1, "width": 595, "height": 842, "blocks": [{"text": "甲条款内容延续到下一页的完整长句子示例", "norm": "甲条款内容延续到下一页的完整长句子示例", "bbox": [40, 650, 500, 670], "clauses": []}, {"text": "乙条款内容在第二页开头继续展开说明细节信息", "norm": "乙条款内容在第二页开头继续展开说明细节信息", "bbox": [40, 700, 500, 720], "clauses": []}]}
    p2_new = {"pageNumber": 2, "width": 595, "height": 842, "blocks": [{"text": "丙条款独立内容", "norm": "丙条款独立内容", "bbox": [40, 80, 500, 100], "clauses": []}]}
    pairs = [
        {"relation": "split_candidate", "oldPages": [1], "newPages": [1], "oldPage": 1, "newPage": 1, "confident": False},
        {"relation": "uncertain", "oldPages": [2], "newPages": [2], "oldPage": 2, "newPage": 2, "confident": False},
    ]
    windows = select_reflow_windows([p1_old, p2_old], [p1_new, p2_new], pairs)
    assert len(windows) == 1
    assert 2 in windows[0]["oldPages"]
    assert 2 in windows[0]["newPages"]


def test_p0_partial_font_cmap_corruption_detected():
    blocks = [
        {
            "spans": [
                {"text": "本保险合同由保险单及所附条款组成，投保人应如实告知。", "font": "SimSun", "bbox": [40, 100, 500, 120]},
                {"text": "\ufffd\ufffd\ufffd\ufffd", "font": "BadSubsetFont", "bbox": [40, 140, 120, 160]},
            ]
        }
    ]
    regions = _detect_garbled_font_regions(blocks)
    assert len(regions) == 1
    assert regions[0]["font"] == "BadSubsetFont"
    assert regions[0]["hasReplacementChar"] is True


def test_p0_semantic_verification_blocks_negation_flip():
    class _AlwaysEquivalentVerifier:
        name = "fake-llm"
        called = 0

        def verify_diff(self, diff):
            self.called += 1
            return {"judgment": "equivalent_phrasing", "explanation": "同义"}

    verifier = _AlwaysEquivalentVerifier()
    diffs = [
        {
            "diffType": "business_content",
            "risk": "high",
            "oldText": "酒后驾驶导致身故本公司不承担给付保险金责任",
            "newText": "酒后驾驶导致身故本公司承担给付保险金责任",
            "evidence": {},
        }
    ]
    run_semantic_verification(diffs, verifier=verifier)
    assert verifier.called == 0
    assert not diffs[0]["evidence"].get("suggestedEquivalent")
