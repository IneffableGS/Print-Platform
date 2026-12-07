"""Phase 2 core architecture tests: Chrome stripper, LogicalDocument IR, Logical Flow, Vector TSR, Vector Stamp ROI, and native_roi_fast."""

from __future__ import annotations

import pymupdf

from app.services.pdf_compare.chrome_stripper import annotate_document_chrome
from app.services.pdf_compare.engine import compare_pdf_bytes
from app.services.pdf_compare.extract import extract_document
from app.services.pdf_compare.logical_flow import diff_logical_flow
from app.services.pdf_compare.vector_table import extract_vector_topology_tables


def test_chrome_stripper_identifies_running_headers_and_protects_insurer_entity():
    pages = []
    for pno in range(1, 7):
        pages.append(
            {
                "pageNumber": pno,
                "width": 595.0,
                "height": 842.0,
                "blocks": [
                    {"text": "瑞众人寿保险有限责任公司电子保单", "norm": "瑞众人寿保险有限责任公司电子保单", "bbox": [40.0, 20.0, 320.0, 36.0], "clauses": []},
                    {"text": f"正文条款第{pno}条内容说明", "norm": f"正文条款第{pno}条内容说明", "bbox": [40.0, 220.0, 480.0, 240.0], "clauses": []},
                    {"text": f"{pno}", "norm": f"{pno}", "bbox": [290.0, 810.0, 310.0, 825.0], "clauses": []},
                ],
            }
        )
    by_page = annotate_document_chrome(pages)
    assert len(by_page) == 6
    assert pages[0]["blocks"][0].get("isChrome") is True
    assert pages[0]["blocks"][0].get("chromeProtectedBusiness") is True
    assert not pages[0]["blocks"][1].get("isChrome")
    assert pages[0]["blocks"][2].get("isChrome") is True
    assert pages[0]["blocks"][2].get("chromeRole") == "page_number"


def test_pseudo_bold_double_stroke_deduped_and_marked_bold():
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    # Simulate old print engine double-stroke pseudo-bold (offset by 0.4pt)
    page.insert_text((48, 100), "Policy Contract", fontsize=12)
    page.insert_text((48.4, 100.3), "Policy Contract", fontsize=12)
    data = doc.tobytes()
    doc.close()

    extracted = extract_document(data)
    pg = extracted["pages"][0]
    assert pg["normText"].count("PolicyContract") == 1
    clauses = [cl for blk in pg["blocks"] for cl in (blk.get("clauses") or [])]
    assert clauses and clauses[0]["bold"] is True


def test_vector_topology_table_handles_1_rect_and_non_col0_rowspan():
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    # Draw outer box + grid with col 1 merged across rows 1..2 (rowspan on col 1, NOT col 0!)
    xs = [48, 120, 260, 420]
    ys = [100, 130, 160, 190]
    # Outer rectangle (1 rect -> 4 segments)
    page.draw_rect(pymupdf.Rect(xs[0], ys[0], xs[-1], ys[-1]), width=0.5)
    # Inner vertical lines
    page.draw_line((xs[1], ys[0]), (xs[1], ys[-1]), width=0.5)
    page.draw_line((xs[2], ys[0]), (xs[2], ys[-1]), width=0.5)
    # Horizontal line after header
    page.draw_line((xs[0], ys[1]), (xs[-1], ys[1]), width=0.5)
    # Horizontal line between row 1 and row 2 ONLY in col 0 and col 2 (omitted in col 1 -> rowspan!)
    page.draw_line((xs[0], ys[2]), (xs[1], ys[2]), width=0.5)
    page.draw_line((xs[2], ys[2]), (xs[3], ys[2]), width=0.5)

    page.insert_text((56, 120), "No", fontsize=9)
    page.insert_text((130, 120), "PlanName", fontsize=9)
    page.insert_text((270, 120), "Benefit", fontsize=9)
    page.insert_text((56, 150), "1", fontsize=9)
    page.insert_text((130, 165), "WholeLife", fontsize=9)
    page.insert_text((270, 150), "100000.00", fontsize=9)
    page.insert_text((56, 180), "2", fontsize=9)
    page.insert_text((270, 180), "200000.00", fontsize=9)

    data = doc.tobytes()
    doc.close()

    extracted = extract_document(data)
    doc2 = pymupdf.open(stream=data, filetype="pdf")
    try:
        vtables = extract_vector_topology_tables(doc2[0], extracted["pages"][0]["blocks"])
    finally:
        doc2.close()
    assert len(vtables) == 1
    tbl = vtables[0]
    assert tbl["hasMergedCells"] is True
    assert len(tbl["rows"]) == 2
    assert tbl["rows"][0][1] == "WholeLife"
    assert tbl["rows"][1][1] == "WholeLife"


def test_logical_flow_stitches_cross_page_drift_with_zero_false_positives():
    # Old: 2 pages; New: paragraph shifts across page boundary with identical business content
    old_pages = [
        {
            "pageNumber": 1,
            "width": 595.0,
            "height": 842.0,
            "blocks": [
                {"text": "第一条 保险责任说明", "norm": "第一条保险责任说明", "bbox": [48, 80, 300, 100], "clauses": []},
                {"text": "被保险人于合同生效之日起身故的，本公司按基本保险金额", "norm": "被保险人于合同生效之日起身故的,本公司按基本保险金额", "bbox": [48, 760, 520, 780], "clauses": []},
            ],
        },
        {
            "pageNumber": 2,
            "width": 595.0,
            "height": 842.0,
            "blocks": [
                {"text": "给付身故保险金，合同终止。", "norm": "给付身故保险金,合同终止.", "bbox": [48, 80, 300, 100], "clauses": []},
            ],
        },
    ]
    new_pages = [
        {
            "pageNumber": 1,
            "width": 595.0,
            "height": 842.0,
            "blocks": [
                {"text": "第一条 保险责任说明", "norm": "第一条保险责任说明", "bbox": [48, 80, 300, 100], "clauses": []},
                {"text": "被保险人于合同生效之日起身故的，本公司按基本保险金额给付身故保险金，合同终止。", "norm": "被保险人于合同生效之日起身故的,本公司按基本保险金额给付身故保险金,合同终止.", "bbox": [48, 700, 520, 740], "clauses": []},
            ],
        },
    ]
    diffs, audit = diff_logical_flow(old_pages, new_pages)
    assert diffs == []
    assert audit["oldCrossPageStitches"] == 1


def test_vector_stamp_roi_detects_vector_stamp_content_tampering():
    def _build_pdf(inner_radius: float) -> bytes:
        doc = pymupdf.open()
        page = doc.new_page(width=595, height=842)
        page.insert_text((48, 80), "Policy Contract Seal Test", fontsize=11)
        # Red vector stamp (outer circle + inner emblem with differing geometry)
        page.draw_circle((450, 700), 40, color=(0.85, 0.08, 0.08), width=2.0)
        page.draw_circle((450, 700), inner_radius, color=(0.85, 0.08, 0.08), fill=(0.85, 0.08, 0.08), width=1.0)
        data = doc.tobytes()
        doc.close()
        return data

    res = compare_pdf_bytes(
        _build_pdf(8.0),
        _build_pdf(22.0),
        task_id="P2-VEC-STAMP",
        old_name="old.pdf",
        new_name="new.pdf",
    )
    assert res["verdictCode"] == "HAS_DIFFERENCES"
    stamp_diffs = [
        d for d in res["diffs"]
        if d.get("method") == "pymupdf-stamp" and (d.get("evidence") or {}).get("kind") == "stamp_changed"
    ]
    assert stamp_diffs, f"Expected vector stamp_changed diff, got: {res['diffs']}"
    assert (stamp_diffs[0].get("evidence") or {}).get("vectorRoiVerified") is True


def test_native_roi_fast_skips_full_raster_on_clean_native_pages_and_escalates_on_occlusion():
    def _build_native(with_red_slash: bool) -> bytes:
        doc = pymupdf.open()
        page = doc.new_page(width=595, height=842)
        page.insert_text((48, 100), "Policy No: 2026509234238988 Sum Insured: RMB 100,000.00", fontsize=11)
        if with_red_slash:
            page.draw_line((48, 92), (320, 108), color=(0.9, 0.05, 0.05), width=2.5)
        data = doc.tobytes()
        doc.close()
        return data

    # Identical content, 1-byte metadata difference via distinct save
    p1 = _build_native(False)
    doc_b = pymupdf.open(stream=p1, filetype="pdf")
    doc_b.set_metadata({"producer": "NewPrintPlatform"})
    p2 = doc_b.tobytes()
    doc_b.close()

    res_clean = compare_pdf_bytes(p1, p2, task_id="P2-NATIVE-CLEAN", old_name="old.pdf", new_name="new.pdf")
    assert res_clean["visualAuditMode"] == "native_roi_fast"
    assert res_clean["summary"]["visualAudit"]["nativeRoiVerifiedPages"] == 1
    assert res_clean["summary"]["visualAudit"]["fullRasterPages"] == 0
    assert res_clean["summary"]["coverage"]["visual"] == "verified"

    # With red cancellation slash over text -> must escalate and FAIL
    p_slash = _build_native(True)
    res_slash = compare_pdf_bytes(p1, p_slash, task_id="P2-NATIVE-SLASH", old_name="old.pdf", new_name="new.pdf")
    assert res_slash["verdictCode"] == "HAS_DIFFERENCES"
    assert res_slash["summary"]["visualAudit"]["fullRasterPages"] == 1
