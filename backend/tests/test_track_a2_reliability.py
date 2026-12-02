"""Track A2 文本重组、对齐可靠性与风险重分级独立测试套件（engine-v2.0-a2）。"""

from __future__ import annotations

from pathlib import Path

import pymupdf
import pytest

from app.services.pdf_compare.engine import compare_pdf_bytes
from app.services.pdf_compare.extract import extract_document
from app.services.pdf_compare.graphics import _diff_page_drawings
from app.services.pdf_compare.normalize import (
    extract_changed_spans,
    normalize_pua_text,
    normalize_text,
)
from app.services.pdf_compare.tables import _as_table
from app.services.pdf_compare.text_diff import _align, _classify_with_evidence


def _cjk_font() -> str:
    for path in (
        Path(r"C:\Windows\Fonts\msyh.ttc"),
        Path(r"C:\Windows\Fonts\simsun.ttc"),
        Path(r"C:\Windows\Fonts\simhei.ttf"),
    ):
        if path.is_file():
            return str(path)
    pytest.fail("测试机缺少可用中文字体，无法构建真实中文 PDF 测试样本")


def _build_pdf(
    pages: list[dict],
) -> bytes:
    """Build real PDF bytes from page specs with optional width/height, lines, filled rects, and bordered tables."""
    cjk = _cjk_font()
    wing = Path(r"C:\Windows\Fonts\wingding.ttf")
    doc = pymupdf.open()
    try:
        for spec in pages:
            w = float(spec.get("width", 595.0))
            h = float(spec.get("height", 842.0))
            page = doc.new_page(width=w, height=h)
            page.insert_font(fontname="cjk", fontfile=cjk)
            if wing.is_file():
                page.insert_font(fontname="wing", fontfile=str(wing))

            for item in spec.get("items") or []:
                kind = item.get("kind", "text")
                if kind == "text":
                    fontname = item.get("font") or "cjk"
                    page.insert_text(
                        pymupdf.Point(float(item.get("x", 60.0)), float(item.get("y", 80.0))),
                        str(item["text"]),
                        fontname=fontname,
                        fontsize=float(item.get("size", 10.5)),
                        color=item.get("color", (0, 0, 0)),
                    )
                elif kind == "rect":
                    r = pymupdf.Rect(*item["rect"])
                    shape = page.new_shape()
                    shape.draw_rect(r)
                    shape.finish(
                        color=item.get("color"),
                        fill=item.get("fill"),
                        width=float(item.get("width", 0.5)),
                    )
                    shape.commit()
                elif kind == "word_table_row":
                    # Draw a 1-row bordered table using Word-style thin filled black rectangles (type='f')
                    x0, y0, x1, y1 = [float(v) for v in item["rect"]]
                    mid_x = float(item.get("midX", (x0 + x1) / 2.0))
                    bar_t = 0.5
                    bars = [
                        (x0, y0, x1, y0 + bar_t),
                        (x0, y1 - bar_t, x1, y1),
                        (x0, y0, x0 + bar_t, y1),
                        (mid_x - bar_t / 2.0, y0, mid_x + bar_t / 2.0, y1),
                        (x1 - bar_t, y0, x1, y1),
                    ]
                    for bx0, by0, bx1, by1 in bars:
                        sh = page.new_shape()
                        sh.draw_rect(pymupdf.Rect(bx0, by0, bx1, by1))
                        sh.finish(color=None, fill=(0.0, 0.0, 0.0), width=0.0)
                        sh.commit()
                    cells = item.get("cells") or ["", ""]
                    page.insert_text(
                        pymupdf.Point(x0 + 10.0, y1 - 4.0),
                        str(cells[0]),
                        fontname="cjk",
                        fontsize=10.5,
                    )
                    page.insert_text(
                        pymupdf.Point(mid_x + 10.0, y1 - 4.0),
                        str(cells[1]),
                        fontname="cjk",
                        fontsize=10.5,
                    )
        return doc.tobytes()
    finally:
        doc.close()


# ---------------------------------------------------------------------------
# A2-1: Adaptive Paragraph Reconstruction
# ---------------------------------------------------------------------------


def test_a2_1_double_spaced_cross_block_wrap_produces_zero_false_positives_and_catches_real_edit() -> None:
    # Old PDF: A4 width, double-spaced (~13pt vertical gap between 10.5pt lines) across 3 wrapped blocks
    old_items = [
        {"text": "在本合同有效期间内，若被保险人于交费期满日之前身故，", "x": 60, "y": 100},
        {"text": "我们按以下约定承担给付身故保险金", "x": 60, "y": 124},
        {"text": "的责任：", "x": 60, "y": 148},
    ]
    # Note: make line 1 & line 2 reach right margin clearly by padding realistic clause length
    old_lines_clean = [
        {"text": "一、若被保险人于交费期满日之前（不含交费期满日）身故，且被保险人身故时已满十八周岁，我", "x": 60, "y": 100},
        {"text": "们按以下两项的较大者给付身故保险金，同时本合同效力正式终止并退还相关剩余个人账户价值。", "x": 80, "y": 124},
        {"text": "二、你在犹豫期后解除合同可能会遭受一定损失，请您充分考虑退保成本及未来长期保障权益。", "x": 60, "y": 152},
    ]
    # New PDF: wider landscape page, wraps the exact same paragraph in 2 lines with double spacing (dy=24pt)
    new_lines_same = [
        {"text": "一、若被保险人于交费期满日之前（不含交费期满日）身故，且被保险人身故时已满十八周岁，我们按以下两项的较大者给", "x": 60, "y": 100},
        {"text": "付身故保险金，同时本合同效力正式终止并退还相关剩余个人账户价值。", "x": 80, "y": 124},
        {"text": "二、你在犹豫期后解除合同可能会遭受一定损失，请您充分考虑退保成本及未来长期保障权益。", "x": 60, "y": 152},
    ]
    old_pdf = _build_pdf([{"width": 595, "height": 842, "items": old_lines_clean}])
    new_pdf = _build_pdf([{"width": 728, "height": 516, "items": new_lines_same}])

    res_same = compare_pdf_bytes(old_pdf, new_pdf, task_id="PC-A2-1A", old_name="old.pdf", new_name="new.pdf")
    text_diffs = [
        d for d in res_same["diffs"]
        if d["diffType"] in {"text", "business_content", "numeric"}
    ]
    assert text_diffs == []

    # Mutate substantive word inside the reconstructed paragraph -> must STILL be caught (0 FN)
    new_lines_edited = [
        {"text": "一、若被保险人于交费期满日之前（不含交费期满日）身故，且被保险人身故时已满十八周岁，我们按以下两项的较小者给", "x": 60, "y": 100},
        {"text": "付身故保险金，同时本合同效力正式终止并退还相关剩余个人账户价值。", "x": 80, "y": 124},
        {"text": "二、你在犹豫期后解除合同可能会遭受一定损失，请您充分考虑退保成本及未来长期保障权益。", "x": 60, "y": 152},
    ]
    edited_pdf = _build_pdf([{"width": 728, "height": 516, "items": new_lines_edited}])
    res_edited = compare_pdf_bytes(old_pdf, edited_pdf, task_id="PC-A2-1B", old_name="old.pdf", new_name="new.pdf")
    biz_diffs = [d for d in res_edited["diffs"] if d["diffType"] == "business_content"]
    assert biz_diffs
    assert any("较大者" in d["oldText"] and "较小者" in d["newText"] for d in biz_diffs)


def test_a2_1_guard_does_not_merge_numbered_clauses_kv_fields_or_footers() -> None:
    pdf_bytes = _build_pdf(
        [
            {
                "width": 595,
                "height": 842,
                "items": [
                    {"text": "保单合同号：8809110001    被保险人姓名：周校验", "x": 60, "y": 72},
                    {"text": "年领年金标准：18,000.00元", "x": 60, "y": 88},
                    {"text": "投保人姓名：张三", "x": 60, "y": 106},
                    {"text": "被保险人姓名：李四", "x": 60, "y": 130},
                    {"text": "1. 被保险人身故时本合同的已交保险费", "x": 60, "y": 156},
                    {"text": "2. 被保险人身故时本合同的现金价值", "x": 60, "y": 180},
                    {"text": "第1页,共4页", "x": 270, "y": 810, "size": 9.0},
                ],
            }
        ]
    )
    doc = extract_document(pdf_bytes)
    page = doc["pages"][0]
    merged_blocks = [b for b in page["blocks"] if b.get("mergedSoftWrap")]
    assert merged_blocks == []
    clause_texts = [cl["text"].strip() for b in page["blocks"] for cl in b["clauses"]]
    assert any("保单合同号：8809110001" in t and "年领年金标准" not in t for t in clause_texts)
    assert "年领年金标准：18,000.00元" in clause_texts
    assert "投保人姓名：张三" in clause_texts
    assert "被保险人姓名：李四" in clause_texts
    assert any(t.startswith("1.") for t in clause_texts)
    assert any(t.startswith("2.") for t in clause_texts)


# ---------------------------------------------------------------------------
# A2-2: Text Alignment Similarity & Co-Location Gate
# ---------------------------------------------------------------------------


def test_a2_2_align_blocks_footer_to_value_forced_replace_and_keeps_colocated_short_edit() -> None:
    old_split = [
        {"text": "第1页,共4页 ", "norm": "第1页,共4页", "bbox": [274.0, 799.0, 324.0, 809.0]},
        {"text": "一、保险责任保持不变。", "norm": "一、保险责任保持不变.", "bbox": [60.0, 120.0, 260.0, 132.0]},
    ]
    new_split = [
        {"text": "100% ", "norm": "100%", "bbox": [310.0, 220.0, 345.0, 232.0]},
        {"text": "一、保险责任保持不变。", "norm": "一、保险责任保持不变.", "bbox": [60.0, 120.0, 260.0, 132.0]},
    ]
    ops = _align(old_split, new_split, is_one_to_one=False)
    replace_ops = [(op, i, j) for op, i, j in ops if op == "replace"]
    assert replace_ops == []
    assert any(op == "delete" and i == 0 for op, i, _j in ops)
    assert any(op == "insert" and j == 0 for op, _i, j in ops)

    # Displaced completely unrelated sentences on split page must NOT become replace (0 dropped text)
    ops_unrel = _align(
        [{"text": "完全无关的旧条款甲", "norm": "完全无关的旧条款甲", "bbox": [60.0, 100.0, 200.0, 112.0]}],
        [{"text": "新增附表乙说明文字", "norm": "新增附表乙说明文字", "bbox": [60.0, 300.0, 200.0, 312.0]}],
        is_one_to_one=False,
    )
    assert sorted(op for op, _i, _j in ops_unrel) == ["delete", "insert"]

    # 1:1 co-located short field edit (张三 -> 李四) STILL pairs cleanly as replace
    ops_coloc = _align(
        [{"text": "张三", "norm": "张三", "bbox": [210.0, 140.0, 240.0, 152.0]}],
        [{"text": "李四", "norm": "李四", "bbox": [211.0, 141.0, 241.0, 153.0]}],
        old_size=(595.0, 842.0),
        new_size=(595.0, 842.0),
        is_one_to_one=True,
    )
    assert ops_coloc == [("replace", 0, 0)]


# ---------------------------------------------------------------------------
# A2-3: PUA Font Normalization + Raw Text & Evidence Preservation
# ---------------------------------------------------------------------------


def _make_pua_bullet_pdf(bullet_unicode_hex: str, bullet_basefont: str | None, line1: str, line2: str) -> bytes:
    """Create a real PDF containing a symbol glyph whose ToUnicode maps cleanly to bullet_unicode_hex."""
    sym_font = r"C:\Windows\Fonts\msyh.ttc"
    body_font = r"C:\Windows\Fonts\simsun.ttc"
    assert Path(sym_font).is_file() and Path(body_font).is_file()
    doc = pymupdf.open()
    try:
        page = doc.new_page(width=595, height=842)
        page.insert_font(fontname="symbullet", fontfile=sym_font)
        page.insert_font(fontname="cjkbody", fontfile=body_font)
        page.insert_text(pymupdf.Point(60, 100), "*", fontname="symbullet", fontsize=12)
        page.insert_text(pymupdf.Point(67, 100), line1, fontname="cjkbody", fontsize=10.5)
        page.insert_text(pymupdf.Point(60, 130), "*", fontname="symbullet", fontsize=12)
        page.insert_text(pymupdf.Point(67, 130), line2, fontname="cjkbody", fontsize=10.5)
        raw = doc.tobytes()
    finally:
        doc.close()

    import re

    reopened = pymupdf.open(stream=raw, filetype="pdf")
    try:
        for xref in range(1, reopened.xref_length()):
            obj = reopened.xref_object(xref)
            if "/Subtype /Type0" in obj and "YaHei" in obj and "/ToUnicode" in obj:
                tu_match = re.search(r"/ToUnicode\s+(\d+)\s+0\s+R", obj)
                if not tu_match:
                    continue
                tu_xref = int(tu_match.group(1))
                cmap = (
                    "/CIDInit /ProcSet findresource begin\n"
                    "12 dict begin\n"
                    "begincmap\n"
                    "/CIDSystemInfo <</Registry(Adobe)/Ordering(UCS)/Supplement 0>> def\n"
                    "/CMapName /Adobe-Identity-UCS def\n"
                    "/CMapType 2 def\n"
                    "1 begincodespacerange\n"
                    "<0000> <FFFF>\n"
                    "endcodespacerange\n"
                    "1 beginbfchar\n"
                    f"<0010> <{bullet_unicode_hex}>\n"
                    "endbfchar\n"
                    "endcmap\n"
                    "CMapName currentdict /CMap defineresource pop\n"
                    "end\n"
                    "end\n"
                ).encode("ascii")
                reopened.update_stream(tu_xref, cmap)
                if bullet_basefont:
                    reopened.update_object(
                        xref,
                        re.sub(r"/BaseFont\s+/\S+", f"/BaseFont /{bullet_basefont}", obj),
                    )
                    desc_match = re.search(r"/DescendantFonts\s*\[\s*(\d+)\s+0\s+R", obj)
                    if desc_match:
                        cid_xref = int(desc_match.group(1))
                        cid_obj = reopened.xref_object(cid_xref)
                        reopened.update_object(
                            cid_xref,
                            re.sub(r"/BaseFont\s+/\S+", f"/BaseFont /{bullet_basefont}", cid_obj),
                        )
                        fd_match = re.search(r"/FontDescriptor\s+(\d+)\s+0\s+R", cid_obj)
                        if fd_match:
                            fd_xref = int(fd_match.group(1))
                            fd_obj = reopened.xref_object(fd_xref)
                            reopened.update_object(
                                fd_xref,
                                re.sub(r"/FontName\s+/\S+", f"/FontName /{bullet_basefont}", fd_obj),
                            )
                break
        return reopened.tobytes()
    finally:
        reopened.close()


def test_a2_3_pua_bullet_normalization_preserves_raw_text_and_audit_trail_and_guards_garbled_cmap() -> None:
    # Old uses canonical Unicode bullet ➢ (U+27A2); New uses Wingdings \uf0d8 (U+F0D8) bullet for equivalent lines
    old_pdf = _make_pua_bullet_pdf(
        "27A2",
        None,
        " 投保范围：零周岁至七十五周岁。",
        " 保险期间：终身保证续保。",
    )
    new_pdf = _make_pua_bullet_pdf(
        "F0D8",
        "Wingdings-Regular",
        " 投保范围：零周岁至七十五周岁。",
        " 保险期间：二十年定期。",
    )
    res = compare_pdf_bytes(old_pdf, new_pdf, task_id="PC-A2-3A", old_name="old.pdf", new_name="new.pdf")
    pua_sum = res["summary"].get("puaNormalizations") or {}
    assert pua_sum["newCount"] >= 2
    assert any(m["codepoint"] == "U+F0D8" and m["mapped"] == "➢" for m in pua_sum["newMappings"])

    content_diffs = [
        d for d in res["diffs"]
        if d["diffType"] in {"text", "business_content", "numeric"}
    ]
    # Identical 投保范围 line produces NO false PUA diff; edited 保险期间 line is detected with raw \uf0d8 preserved!
    assert all("投保范围" not in (d["oldText"] + d["newText"]) for d in content_diffs)
    period_diffs = [d for d in content_diffs if "保险期间" in d["oldText"]]
    assert len(period_diffs) == 1
    assert "\uf0d8" in period_diffs[0]["newText"]
    assert "➢" in period_diffs[0]["oldText"]
    assert period_diffs[0]["evidence"].get("puaNormalizations", {}).get("new")

    # Guard: multi-char non-symbol PUA stream (corrupted CMap) MUST NOT be normalized
    garbled = "\ue012\ue034\ue056\ue078\ue09a\ue0bc\ue0de\ue0f1\ue102\ue103\ue104\ue105"
    norm_out, mappings = normalize_pua_text(garbled, fonts=["SimSun"])
    assert norm_out == garbled
    assert mappings == []


# ---------------------------------------------------------------------------
# A2-4: Table Tail Footnote & Single-Row Continuation Boundary
# ---------------------------------------------------------------------------


def test_a2_4_single_row_continuation_filters_word_borders_only_and_detects_cell_edit() -> None:
    common_header = {"text": "第二页续表及说明内容保持完整可读", "x": 60, "y": 40}
    old_table_row = {"kind": "word_table_row", "rect": (120.0, 71.0, 464.0, 87.5), "midX": 292.0, "cells": ["61 周岁及以上", "120%"]}
    new_table_row_same = {"kind": "word_table_row", "rect": (120.0, 71.0, 464.0, 87.5), "midX": 292.0, "cells": ["61 周岁及以上", "120%"]}
    new_table_row_edited = {"kind": "word_table_row", "rect": (120.0, 71.0, 464.0, 87.5), "midX": 292.0, "cells": ["61 周岁及以上", "130%"]}
    red_stamp = {"kind": "rect", "rect": (420.0, 220.0, 490.0, 290.0), "color": (0.85, 0.1, 0.1), "fill": None, "width": 2.2}

    # Test border filtering when one side omits borders OR table is single-row continuation near top
    old_doc = extract_document(_build_pdf([{"items": [common_header, old_table_row]}]))
    # Right side has same text without Word table rectangle borders, plus a real red stamp drawing
    new_doc_no_border_with_stamp = extract_document(
        _build_pdf(
            [
                {
                    "items": [
                        common_header,
                        {"text": "61 周岁及以上", "x": 130.0, "y": 83.5},
                        {"text": "120%", "x": 302.0, "y": 83.5},
                        red_stamp,
                    ]
                }
            ]
        )
    )
    assert len(old_doc["pages"][0]["singleRowTableRegions"]) == 1
    drw_diffs = _diff_page_drawings(old_doc["pages"][0], new_doc_no_border_with_stamp["pages"][0])
    # Zero Word thin-border false positives from Old single-row table; real red stamp is STILL detected!
    missing_neutral_borders = [d for d in drw_diffs if d["evidence"].get("kind") == "missing_drawing"]
    added_red_stamps = [d for d in drw_diffs if d["evidence"].get("kind") == "added_drawing"]
    assert missing_neutral_borders == []
    assert len(added_red_stamps) == 1

    # Editing text inside the 1-row continuation table (120% -> 130%) MUST still be detected (0 FN!)
    old_pdf = _build_pdf([{"items": [common_header, old_table_row]}])
    edited_pdf = _build_pdf([{"items": [common_header, new_table_row_edited]}])
    res_edit = compare_pdf_bytes(old_pdf, edited_pdf, task_id="PC-A2-4A", old_name="old.pdf", new_name="new.pdf")
    assert res_edit["verdict"] == "存在异常"
    assert any("120%" in d["oldText"] and "130%" in d["newText"] for d in res_edit["diffs"])


def test_a2_4_trailing_multi_row_and_ghost_duplicate_footnote_trimmed_cleanly() -> None:
    rows = [
        ["保单年度", "现金价值"],
        ["1", "100,000"],
        ["2", "205,000"],
        [
            "注：1.假设保费交纳发生于保单年度初。\n2.上述利益演示仅供参考，请以《瑞众传家宝终身寿险条款》为准。",
            "假设保费交纳发生于保单年度初。",
        ],
        ["上述利益演示仅供参考，请以《瑞众传家宝终身寿险条款》为准。", ""],
        ["条款为准。", ""],
    ]
    cell_boxes = [
        [[50.0, 100.0, 200.0, 120.0], [200.0, 100.0, 400.0, 120.0]],
        [[50.0, 120.0, 200.0, 140.0], [200.0, 120.0, 400.0, 140.0]],
        [[50.0, 140.0, 200.0, 160.0], [200.0, 140.0, 400.0, 160.0]],
        [[50.0, 160.0, 400.0, 210.0], [200.0, 160.0, 400.0, 180.0]],
        [[50.0, 210.0, 400.0, 230.0], None],
        [[50.0, 230.0, 400.0, 250.0], None],
    ]
    tbl = _as_table(rows, [50.0, 100.0, 400.0, 250.0], cell_boxes, "pymupdf-lines")
    assert tbl is not None
    assert tbl["rows"] == [["1", "100,000"], ["2", "205,000"]]
    assert tbl["bbox"][3] == 160.0
    assert tbl["boundaryUncertain"] is False


# ---------------------------------------------------------------------------
# A2-5: Changed-Substring Risk Reclassification
# ---------------------------------------------------------------------------


def test_a2_5_changed_substring_risk_reclassification() -> None:
    # 1. Insurer company rename -> business_content / high with changedSpans
    dt1, r1, ev1 = _classify_with_evidence("华夏人寿保险股份有限公司 ", "瑞众人寿保险有限责任公司 ")
    assert (dt1, r1) == ("business_content", "high")
    assert ev1["riskReason"] == "insurer_entity_change"
    assert any(sp["old"] == "华夏" and sp["new"] == "瑞众" for sp in ev1["changedSpans"])

    # 2. Trivial non-substantive 1-char wording change inside long business sentence -> text / low (NOT inflated!)
    dt2, r2, ev2 = _classify_with_evidence(
        "在本合同有效期间内，我们按照以下约定承担保险责任。",
        "在本合同有效期间内，我们按以下约定承担保险责任。",
    )
    assert (dt2, r2) == ("text", "low")
    assert ev2["changedChars"] == 1
    assert ev2["riskReason"] == "minor_non_substantive_edit"

    # 3. Negation change inside the same business sentence -> business_content / high
    dt3, r3, ev3 = _classify_with_evidence(
        "在本合同有效期间内，我们按照以下约定承担保险责任。",
        "在本合同有效期间内，我们按照以下约定不承担保险责任。",
    )
    assert (dt3, r3) == ("business_content", "high")
    assert ev3["riskReason"] == "negation_or_polarity_change"

    # 4. Business KV field value change -> business_content / high
    dt4, r4, _ = _classify_with_evidence("投保人姓名：付付", "投保人姓名：张三")
    assert (dt4, r4) == ("business_content", "high")

    # 5. Quoted product title inside long sentence -> business_content / high
    dt5, r5, ev5 = _classify_with_evidence(
        "2.上述利益演示仅供参考，具体的保险责任以《华夏传家宝（瑞众一号版）终身寿险条款》为准。",
        "2.上述利益演示仅供参考，具体的保险责任以《瑞众传家宝（瑞众一号版）终身寿险条款》为准。",
    )
    assert (dt5, r5) == ("business_content", "high")
    assert ev5["riskReason"] == "quoted_title_change"

    # 6. Pure page-number footer -> text / low
    dt6, r6, ev6 = _classify_with_evidence("第1页,共4页 ", "")
    assert (dt6, r6) == ("text", "low")
    assert ev6["riskReason"] == "page_number_footer"

    # 7. Extract changed spans helper sanity
    spans = extract_changed_spans("被保险人：华先生", "被保险人：陈先生")
    assert spans == [{"op": "replace", "old": "华", "new": "陈", "oldSpan": [5, 6], "newSpan": [5, 6]}]
