"""Track A3 Global Reflow 与跨页逻辑表格缝合独立验证测试套件（engine-v2.0-a3）。"""

from __future__ import annotations

from pathlib import Path

import pymupdf
import pytest

from app.services.pdf_compare.engine import compare_pdf_bytes
from app.services.pdf_compare.extract import extract_document
from app.services.pdf_compare.tables import _compact_sparse_columns, collect_table_coverage


def _cjk_font() -> str:
    for path in (
        Path(r"C:\Windows\Fonts\msyh.ttc"),
        Path(r"C:\Windows\Fonts\simsun.ttc"),
        Path(r"C:\Windows\Fonts\simhei.ttf"),
    ):
        if path.is_file():
            return str(path)
    pytest.fail("测试机缺少可用中文字体，无法构建真实中文 PDF 样本")


def _draw_bordered_table(
    page: pymupdf.Page,
    x0: float,
    y0: float,
    col_widths: list[float],
    row_height: float,
    rows: list[list[str]],
    *,
    font_size: float = 9.5,
) -> None:
    """Draw a real vector-bordered table matching PyMuPDF find_tables(strategy='lines')."""
    total_w = sum(col_widths)
    n_rows = len(rows)
    total_h = n_rows * row_height
    x1 = x0 + total_w
    y1 = y0 + total_h

    for r in range(n_rows + 1):
        ry = y0 + r * row_height
        page.draw_line(pymupdf.Point(x0, ry), pymupdf.Point(x1, ry), color=(0, 0, 0), width=0.6)
    cx = x0
    page.draw_line(pymupdf.Point(cx, y0), pymupdf.Point(cx, y1), color=(0, 0, 0), width=0.6)
    for w in col_widths:
        cx += w
        page.draw_line(pymupdf.Point(cx, y0), pymupdf.Point(cx, y1), color=(0, 0, 0), width=0.6)

    for r_idx, row in enumerate(rows):
        cx = x0
        ty = y0 + (r_idx + 0.72) * row_height
        for c_idx, cell in enumerate(row):
            if cell:
                page.insert_text(pymupdf.Point(cx + 6.0, ty), str(cell), fontname="cjk", fontsize=font_size)
            cx += col_widths[c_idx]


def _build_pdf(pages: list[dict]) -> bytes:
    cjk = _cjk_font()
    doc = pymupdf.open()
    try:
        for spec in pages:
            w = float(spec.get("width", 595.0))
            h = float(spec.get("height", 842.0))
            page = doc.new_page(width=w, height=h)
            page.insert_font(fontname="cjk", fontfile=cjk)
            for item in spec.get("items") or []:
                kind = item.get("kind", "text")
                if kind == "text":
                    page.insert_text(
                        pymupdf.Point(float(item.get("x", 60.0)), float(item.get("y", 80.0))),
                        str(item["text"]),
                        fontname="cjk",
                        fontsize=float(item.get("size", 10.5)),
                    )
                elif kind == "table":
                    _draw_bordered_table(
                        page,
                        float(item["x"]),
                        float(item["y"]),
                        list(item["colWidths"]),
                        float(item.get("rowHeight", 22.0)),
                        list(item["rows"]),
                        font_size=float(item.get("size", 9.5)),
                    )
        return doc.tobytes()
    finally:
        doc.close()


# ---------------------------------------------------------------------------
# A3-1: Global Reflow — Cross-Page Migration Without Ghost False Positives
# ---------------------------------------------------------------------------


def test_a3_1_cross_page_content_migration_eliminates_ghost_diffs_and_preserves_real_edit() -> None:
    p1_clauses = [f"第一条 第{i}项 保险期间与基本保障约定保持稳定不变。" for i in range(1, 8)]
    p2_clauses = [
        "第二条 第一款 身故保险金按基本保险金额给付。",
        "第二条 第二款 全残保险金按已交保险费与现金价值较大者给付。",
        "第二条 第三款 受益人可以指定一人或者数人。",
        "第二条 第四款 被保险人豁免条款适用本合同约定。",
    ]
    p3_clauses = [f"第三条 第{i}款 犹豫期与退保手续费按公司统一规定执行。" for i in range(1, 6)]

    def _lines(clauses: list[str], y0: float = 80.0) -> list[dict]:
        return [{"text": txt, "x": 60, "y": y0 + idx * 24.0} for idx, txt in enumerate(clauses)]

    # Old: 3 pages portrait
    old_pdf = _build_pdf(
        [
            {"width": 595, "height": 842, "items": _lines(p1_clauses)},
            {"width": 595, "height": 842, "items": _lines(p2_clauses)},
            {"width": 595, "height": 842, "items": _lines(p3_clauses)},
        ]
    )
    # New: 4 pages landscape — P1 splits into P1..P2 (pulling P2 top clause onto P2), P2 bottom spills onto P3..P4!
    new_clauses_p2_top = p1_clauses[5:] + p2_clauses[:2]
    new_clauses_p3_mid = p2_clauses[2:] + p3_clauses[:2]
    new_pdf_same = _build_pdf(
        [
            {"width": 728, "height": 516, "items": _lines(p1_clauses[:5])},
            {"width": 728, "height": 516, "items": _lines(new_clauses_p2_top)},
            {"width": 728, "height": 516, "items": _lines(new_clauses_p3_mid)},
            {"width": 728, "height": 516, "items": _lines(p3_clauses[2:])},
        ]
    )
    res_same = compare_pdf_bytes(old_pdf, new_pdf_same, task_id="PC-A3-1A", old_name="old.pdf", new_name="new.pdf")
    ghost_content = [
        d for d in res_same["diffs"]
        if d["diffType"] in {"text", "business_content", "numeric"}
    ]
    assert ghost_content == []
    assert res_same["summary"]["globalReflow"]["windowCount"] >= 1

    # Now mutate a real numeric/substantive clause on migrated New P2 -> MUST be caught with exact (oldPage=2, newPage=2)!
    edited_p2_top = list(new_clauses_p2_top)
    edited_p2_top[3] = "第二条 第二款 全残保险金按已交保险费与现金价值较小者给付。"
    new_pdf_edited = _build_pdf(
        [
            {"width": 728, "height": 516, "items": _lines(p1_clauses[:5])},
            {"width": 728, "height": 516, "items": _lines(edited_p2_top)},
            {"width": 728, "height": 516, "items": _lines(new_clauses_p3_mid)},
            {"width": 728, "height": 516, "items": _lines(p3_clauses[2:])},
        ]
    )
    res_edit = compare_pdf_bytes(old_pdf, new_pdf_edited, task_id="PC-A3-1B", old_name="old.pdf", new_name="new.pdf")
    assert res_edit["verdict"] == "存在异常"
    biz = [d for d in res_edit["diffs"] if d["diffType"] == "business_content"]
    assert len(biz) == 1
    assert biz[0]["oldPage"] == 2 and biz[0]["newPage"] == 2
    assert "较大者" in biz[0]["oldText"] and "较小者" in biz[0]["newText"]
    assert biz[0]["oldBBox"] is not None and biz[0]["newBBox"] is not None


# ---------------------------------------------------------------------------
# A3-1: Cross-Page Split Paragraph Stitching & Clause Order Relocation
# ---------------------------------------------------------------------------


def test_a3_1_cross_page_split_paragraph_and_order_relocation() -> None:
    # Old: split 1->2 where sentence breaks mid-clause across Old P1 bottom and Old P2 top vs intact on New P1
    old_pdf = _build_pdf(
        [
            {
                "items": [
                    {"text": "第一条 前导保险条款内容保持稳定一致用于页面锚定匹配。", "x": 60, "y": 90},
                    {"text": "第二条 责任免除条款完整约定范围如下继续保持不变。", "x": 60, "y": 120},
                    {"text": "若被保险人于交费期满日之前身故且已满十八周岁，", "x": 60, "y": 760},
                ]
            },
            {
                "items": [
                    {"text": "我们按以下两项的较大者给付身故保险金同时合同终止。", "x": 60, "y": 80},
                    {"text": "第三条 本合同效力中止期间不承担给付责任。", "x": 60, "y": 120},
                ]
            },
        ]
    )
    new_pdf_same = _build_pdf(
        [
            {
                "items": [
                    {"text": "第一条 前导保险条款内容保持稳定一致用于页面锚定匹配。", "x": 60, "y": 90},
                    {"text": "第二条 责任免除条款完整约定范围如下继续保持不变。", "x": 60, "y": 120},
                    {"text": "若被保险人于交费期满日之前身故且已满十八周岁，我们按以下两项的较大者给付身故保险金同时合同终止。", "x": 60, "y": 160},
                    {"text": "第三条 本合同效力中止期间不承担给付责任。", "x": 60, "y": 200},
                ]
            }
        ]
    )
    res_same = compare_pdf_bytes(old_pdf, new_pdf_same, task_id="PC-A3-1C", old_name="old.pdf", new_name="new.pdf")
    content_diffs = [
        d for d in res_same["diffs"]
        if d["diffType"] in {"text", "business_content", "numeric"}
    ]
    assert content_diffs == []

    # Swap Clause 2 and Clause 3 across pages -> emits relocated_clause (layout), NOT 2 bogus high-risk diffs
    new_pdf_swapped = _build_pdf(
        [
            {
                "items": [
                    {"text": "第一条 前导保险条款内容保持稳定一致用于页面锚定匹配。", "x": 60, "y": 90},
                    {"text": "第三条 本合同效力中止期间不承担给付责任。", "x": 60, "y": 120},
                    {"text": "若被保险人于交费期满日之前身故且已满十八周岁，我们按以下两项的较大者给付身故保险金同时合同终止。", "x": 60, "y": 160},
                    {"text": "第二条 责任免除条款完整约定范围如下继续保持不变。", "x": 60, "y": 200},
                ]
            }
        ]
    )
    res_swap = compare_pdf_bytes(old_pdf, new_pdf_swapped, task_id="PC-A3-1D", old_name="old.pdf", new_name="new.pdf")
    relocated = [d for d in res_swap["diffs"] if (d.get("evidence") or {}).get("kind") == "relocated_clause"]
    assert relocated
    assert all(d["diffType"] == "layout" and d["needsReview"] is True for d in relocated)
    assert all(d["oldPage"] is not None and d["newPage"] is not None for d in relocated)


# ---------------------------------------------------------------------------
# A3-2: Sparse Column Compaction & Cross-Page Logical Table Stitching
# ---------------------------------------------------------------------------


def test_a3_2_compact_sparse_columns_preserves_distinct_empty_named_columns() -> None:
    hdr = ["保单年度末", "保单年度末", "现金价值", "备注"]
    body = [["1", "", "100,000", ""], ["2", "", "200,000", ""]]
    comp_h, comp_b, _ = _compact_sparse_columns(hdr, body, [[], []])
    # Duplicate spacer column 1 drops; distinct named column '备注' is PRESERVED!
    assert comp_h == ["保单年度末", "现金价值", "备注"]
    assert comp_b == [["1", "100,000", ""], ["2", "200,000", ""]]


def test_a3_2_cross_page_logical_table_1row_tail_and_headless_benefit_table_verification() -> None:
    # Old:
    #   P1: intro + Table 1 head (header + 2 rows) at bottom
    #   P2: Table 1 1-row tail (['61 周岁及以上', '120%']) at top + Table 2 head (header + years 1, 2) at bottom
    #   P3: Table 2 continuation WITH REPEATED HEADER + years 3, 4
    #   P4: Benefit table (header + years 1, 2, 3)
    # New (landscape / reflowed):
    #   P1: intro
    #   P2: full Table 1 (3 rows) + Table 2 (years 1, 2, 3, 4)
    #   P3: Benefit table split: part 1 (header + years 1, 2)
    #   P4: Benefit table part 2 HEADLESS (year 3)
    t1_head = [["身故时的到达年龄", "给付比例"], ["18-40 周岁", "160%"], ["41-60 周岁", "140%"]]
    t1_tail = [["61 周岁及以上", "120%"]]
    t1_full = t1_head + t1_tail

    t2_p1 = [["保单年度", "基本保险金额"], ["1", "100,000"], ["2", "200,000"]]
    t2_p2_rep = [["保单年度", "基本保险金额"], ["3", "300,000"], ["4", "400,000"]]
    t2_full = t2_p1 + t2_p2_rep[1:]

    ben_hdr = ["保单年度末", "当年保险费", "现金价值"]
    ben_rows = [["1", "10,000", "8,000"], ["2", "10,000", "17,500"], ["3", "0", "25,000"]]

    old_pdf = _build_pdf(
        [
            {
                "width": 595,
                "height": 842,
                "items": [
                    {"text": "【保险责任说明】本合同约定的身故保险金及现金价值规则如下表所示。", "x": 60, "y": 80},
                    {"kind": "table", "x": 80, "y": 730, "colWidths": [180, 140], "rowHeight": 22, "rows": t1_head},
                ],
            },
            {
                "width": 595,
                "height": 842,
                "items": [
                    {"kind": "table", "x": 80, "y": 72, "colWidths": [180, 140], "rowHeight": 22, "rows": t1_tail},
                    {"kind": "table", "x": 80, "y": 730, "colWidths": [180, 140], "rowHeight": 22, "rows": t2_p1},
                ],
            },
            {
                "width": 595,
                "height": 842,
                "items": [
                    {"kind": "table", "x": 80, "y": 72, "colWidths": [180, 140], "rowHeight": 22, "rows": t2_p2_rep},
                ],
            },
            {
                "width": 595,
                "height": 842,
                "items": [
                    {"kind": "table", "x": 80, "y": 100, "colWidths": [140, 140, 140], "rowHeight": 22, "rows": [ben_hdr] + ben_rows},
                ],
            },
        ]
    )

    def _make_new(t1_rows, t2_rows, ben_tail_rows):
        return _build_pdf(
            [
                {
                    "width": 728,
                    "height": 516,
                    "items": [
                        {"text": "【保险责任说明】本合同约定的身故保险金及现金价值规则如下表所示。", "x": 60, "y": 80},
                        {"kind": "table", "x": 80, "y": 140, "colWidths": [180, 140], "rowHeight": 22, "rows": t1_rows},
                        {"kind": "table", "x": 80, "y": 280, "colWidths": [180, 140], "rowHeight": 22, "rows": t2_rows},
                    ],
                },
                {
                    "width": 728,
                    "height": 516,
                    "items": [
                        {"kind": "table", "x": 80, "y": 120, "colWidths": [140, 140, 140], "rowHeight": 22, "rows": [ben_hdr] + ben_rows[:2]},
                    ],
                },
                {
                    "width": 728,
                    "height": 516,
                    "items": [
                        {"kind": "table", "x": 80, "y": 72, "colWidths": [140, 140, 140], "rowHeight": 22, "rows": ben_tail_rows},
                    ],
                },
            ]
        )

    new_same = _make_new(t1_full, t2_full, [ben_rows[2]])
    res_same = compare_pdf_bytes(old_pdf, new_same, task_id="PC-A3-2A", old_name="old.pdf", new_name="new.pdf")
    assert res_same["summary"]["coverage"]["tables"] == "verified"
    assert [d for d in res_same["diffs"] if d["diffType"] == "table_data"] == []

    # Mutate 1-row continuation tail value (120% -> 130%) AND headless benefit tail year 3 (25,000 -> 26,000)!
    t1_full_edit = t1_head + [["61 周岁及以上", "130%"]]
    ben_tail_edit = [["3", "0", "26,000"]]
    new_edited = _make_new(t1_full_edit, t2_full, ben_tail_edit)
    res_edit = compare_pdf_bytes(old_pdf, new_edited, task_id="PC-A3-2B", old_name="old.pdf", new_name="new.pdf")
    assert res_edit["verdict"] == "存在异常"
    tdiffs = [d for d in res_edit["diffs"] if d["diffType"] == "table_data"]
    assert len(tdiffs) == 2
    assert any("120%" in d["oldText"] and "130%" in d["newText"] and d["oldPage"] == 2 and d["newPage"] == 1 for d in tdiffs)
    assert any("25,000" in d["oldText"] and "26,000" in d["newText"] and d["oldPage"] == 4 and d["newPage"] == 3 for d in tdiffs)


def test_a3_2_unmatched_table_on_split_page_stays_uninspected() -> None:
    old_pages = [
        {
            "pageNumber": 1,
            "width": 595.0,
            "height": 842.0,
            "tables": [
                {"bbox": [50, 100, 500, 220], "header": ["A", "B"], "rows": [["1", "2"]]},
                {"bbox": [50, 300, 500, 420], "header": ["C", "D"], "rows": [["3", "4"]]},
            ],
        }
    ]
    new_pages = [
        {"pageNumber": 1, "width": 595.0, "height": 842.0, "tables": []},
        {"pageNumber": 2, "width": 595.0, "height": 842.0, "tables": []},
    ]
    pairs = [
        {
            "relation": "split_candidate",
            "oldPages": [1],
            "newPages": [1, 2],
            "oldPage": 1,
            "newPage": 1,
            "confident": False,
        }
    ]
    # Table (1, 0) verified, Table (1, 1) unmatched -> MUST report partially_verified & keep (1, 1) in uninspected
    cov, uninsp, _ = collect_table_coverage(
        old_pages,
        new_pages,
        pairs,
        verified_old_tables={(1, 0)},
        verified_new_tables=set(),
    )
    assert cov == "partially_verified"
    assert len(uninsp) == 1
    assert uninsp[0]["tableIndex"] == 1
