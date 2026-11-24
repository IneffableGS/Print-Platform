import io
from pathlib import Path

import pymupdf
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.services.pdf_compare.engine import compare_pdf_bytes

SAMPLE_PDF = (
    Path(__file__).resolve().parents[2]
    / "public"
    / "assets"
    / "aistudio"
    / "202611120000654091_dc4c682b.pdf"
)


def _cjk_font() -> str:
    for path in (
        Path(r"C:\Windows\Fonts\simsun.ttc"),
        Path(r"C:\Windows\Fonts\msyh.ttc"),
        Path(r"C:\Windows\Fonts\simhei.ttf"),
    ):
        if path.is_file():
            return str(path)
    pytest.fail("测试机没有可用的中文字体，无法生成可提取中文的真实 PDF")


def _pdf(pages: list[list[dict]]) -> bytes:
    fontfile = None
    doc = pymupdf.open()
    try:
        for spec in pages:
            page = doc.new_page(width=595, height=842)
            if any(item.get("font") == "song" for item in spec) and fontfile is None:
                fontfile = _cjk_font()
                page.insert_font(fontname="song", fontfile=fontfile)
            elif fontfile and any(item.get("font") == "song" for item in spec):
                page.insert_font(fontname="song", fontfile=fontfile)
            for item in spec:
                kind = item.get("kind", "text")
                if kind == "text":
                    fontname = item.get("font") or "helv"
                    kwargs = {"fontname": fontname, "fontsize": item.get("size", 12)}
                    page.insert_text(pymupdf.Point(item.get("x", 72), item.get("y", 80)), item["text"], **kwargs)
                elif kind == "rect":
                    page.draw_rect(
                        pymupdf.Rect(*item["rect"]),
                        color=item.get("color", (0, 0, 0)),
                        width=item.get("width", 1),
                    )
                elif kind == "image":
                    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 8, 8), 0)
                    pix.set_rect(pix.irect, item.get("color", (255, 0, 0)))
                    page.insert_image(pymupdf.Rect(*item["rect"]), pixmap=pix)
                    pix = None
        return doc.tobytes()
    finally:
        doc.close()


def _types(result: dict) -> set[str]:
    return {item["diffType"] for item in result["diffs"]}


def _by_type(result: dict, diff_type: str) -> list[dict]:
    return [item for item in result["diffs"] if item["diffType"] == diff_type]


def test_identical_text_pdf_is_consistent_only_inside_verified_text():
    left = _pdf([[{"text": "Policy No 2026155082668000"}, {"text": "Premium: 100000.00", "y": 120}]])
    right = _pdf([[{"text": "Policy No 2026155082668000"}, {"text": "Premium: 100000.00", "y": 120}]])
    result = compare_pdf_bytes(left, right, task_id="PC-TESTID01", old_name="old.pdf", new_name="new.pdf")

    assert result["verdict"] == "一致"
    assert result["summary"]["diffCount"] == 0
    assert result["summary"]["coverage"]["text"] == "verified"
    assert result["summary"]["matchedPages"] == 1
    assert "实质差异" in result["statement"] or "原生文本" in result["statement"]


def test_amount_date_and_clause_changes_keep_raw_text_and_coordinates():
    left = _pdf(
        [[
            {"text": "Premium: 100000.00", "y": 80},
            {"text": "Effective 2026-09-18", "y": 120},
            {"text": "The waiting period clause remains in force.", "y": 160},
        ]]
    )
    right = _pdf(
        [[
            {"text": "Premium: 100100.00", "y": 80},
            {"text": "Effective 2026-10-01", "y": 120},
        ]]
    )
    result = compare_pdf_bytes(left, right, task_id="PC-TESTID02", old_name="old.pdf", new_name="new.pdf")

    assert result["verdict"] == "存在异常"
    numeric = _by_type(result, "numeric")
    assert {item["oldText"] for item in numeric} >= {"Premium: 100000.00", "Effective 2026-09-18"}
    assert {item["newText"] for item in numeric} >= {"Premium: 100100.00", "Effective 2026-10-01"}
    for item in numeric:
        assert item["oldBBox"]["y"] >= 0
        assert item["oldBBoxPdf"]["y0"] < item["oldBBoxPdf"]["y1"]
        assert item["method"] == "pymupdf-text-block"
        assert item["evidence"]["oldNorm"]
        assert item["risk"] == "high"
    deleted = [item for item in result["diffs"] if item["oldText"].startswith("The waiting period")]
    assert deleted
    assert deleted[0]["newText"] == ""
    assert deleted[0]["oldPage"] == 1
    assert deleted[0]["newPage"] == 1


def test_chinese_name_change_is_business_content():
    left = _pdf([[{"text": "投保人姓名：付付", "font": "song", "y": 100}]])
    right = _pdf([[{"text": "投保人姓名：张三", "font": "song", "y": 100}]])
    result = compare_pdf_bytes(left, right, task_id="PC-TESTID03", old_name="old.pdf", new_name="new.pdf")

    assert result["verdict"] == "存在异常"
    business = _by_type(result, "business_content")
    assert business
    assert "付付" in business[0]["oldText"]
    assert "张三" in business[0]["newText"]
    assert business[0]["oldBBox"] is not None
    assert business[0]["newBBox"] is not None


def test_table_like_amounts_are_numeric_but_table_structure_is_not_claimed():
    left = _pdf([[{"text": "Year 1 Cash 74804.00", "y": 90}, {"text": "Year 2 Cash 83915.00", "y": 120}]])
    right = _pdf([[{"text": "Year 1 Cash 80000.00", "y": 90}, {"text": "Year 2 Cash 83915.00", "y": 120}]])
    result = compare_pdf_bytes(left, right, task_id="PC-TESTID04", old_name="old.pdf", new_name="new.pdf")

    assert result["verdict"] == "存在异常"
    numeric = _by_type(result, "numeric")
    assert any("74804.00" in item["oldText"] and "80000.00" in item["newText"] for item in numeric)
    assert result["summary"]["coverage"]["tables"] == "not_present"
    assert "table_data" not in _types(result)


def _grid(headers: list[str], rows: list[list[str]]) -> list[dict]:
    items: list[dict] = [{"text": "现金价值表", "font": "song", "x": 72, "y": 48}]
    for column, header in enumerate(headers):
        items.append({"text": header, "font": "song", "x": 72 + column * 180, "y": 90})
    for row_index, row in enumerate(rows):
        for column, cell in enumerate(row):
            items.append({"text": cell, "font": "song", "x": 72 + column * 180, "y": 124 + row_index * 28})
    return items


def test_cash_value_rows_match_by_policy_year_not_visual_order():
    left = _pdf([[*_grid(["保单年度", "现金价值"], [["1", "74804.00"], ["2", "83915.00"]])]])
    right = _pdf([[*_grid(["保单年度", "现金价值"], [["2", "83915.00"], ["1", "80000.00"]])]])
    result = compare_pdf_bytes(left, right, task_id="PC-TESTID15", old_name="old.pdf", new_name="new.pdf")

    assert result["verdict"] == "存在异常"
    cells = [item for item in _by_type(result, "table_data") if item["evidence"].get("kind") == "cell"]
    assert len(cells) == 1
    assert cells[0]["evidence"]["year"] == "1"
    assert cells[0]["evidence"]["oldRaw"] == "74804.00"
    assert cells[0]["evidence"]["newRaw"] == "80000.00"
    assert cells[0]["method"].endswith("-table")
    assert "numeric" not in _types(result)
    joined = " ".join(item["oldText"] + item["newText"] for item in result["diffs"])
    assert "第2年 / 现金价值：83915" not in joined


def test_row_order_with_equal_amounts_is_layout_not_table_data():
    left = _pdf([[*_grid(["保单年度", "现金价值"], [["1", "74804.00"], ["2", "83915.00"]])]])
    right = _pdf([[*_grid(["保单年度", "现金价值"], [["2", "83915"], ["1", "74804"]])]])
    result = compare_pdf_bytes(left, right, task_id="PC-TESTID16", old_name="old.pdf", new_name="new.pdf")

    assert result["verdict"] == "需复核"
    assert "table_data" not in _types(result)
    assert any(item["evidence"].get("kind") == "row_order" for item in _by_type(result, "layout"))
    assert result["summary"]["coverage"]["tables"] == "verified"


def test_missing_policy_year_is_table_data():
    left = _pdf([[*_grid(["保单年度", "现金价值"], [["1", "74804.00"], ["2", "83915.00"]])]])
    right = _pdf([[*_grid(["保单年度", "现金价值"], [["1", "74804.00"]])]])
    result = compare_pdf_bytes(left, right, task_id="PC-TESTID17", old_name="old.pdf", new_name="new.pdf")

    assert result["verdict"] == "存在异常"
    missing = [item for item in _by_type(result, "table_data") if item["evidence"].get("kind") == "missing_row"]
    assert missing
    assert missing[0]["evidence"]["year"] == "2"
    assert "83915.00" in missing[0]["oldText"]


def test_column_order_with_equal_values_is_layout():
    left = _pdf([[*_grid(["保单年度", "现金价值"], [["1", "74804.00"], ["2", "83915.00"]])]])
    right = _pdf([[*_grid(["现金价值", "保单年度"], [["74804.00", "1"], ["83915.00", "2"]])]])
    result = compare_pdf_bytes(left, right, task_id="PC-TESTID18", old_name="old.pdf", new_name="new.pdf")

    assert result["verdict"] == "需复核"
    assert "table_data" not in _types(result)
    assert any(item["evidence"].get("kind") == "column_order" for item in _by_type(result, "layout"))


def test_added_missing_and_reordered_pages_are_structural():
    page_a = [{"text": "SECTION-ALPHA-UNIQUE-BODY-1001", "y": 80}]
    page_b = [{"text": "SECTION-BETA-UNIQUE-BODY-2002", "y": 80}]
    page_c = [{"text": "SECTION-GAMMA-UNIQUE-BODY-3003", "y": 80}]
    added = compare_pdf_bytes(
        _pdf([page_a, page_b]),
        _pdf([page_a, page_b, page_c]),
        task_id="PC-TESTID05",
        old_name="old.pdf",
        new_name="new.pdf",
    )
    assert added["verdict"] == "存在异常"
    assert added["summary"]["addedPages"] == 1
    assert any(item["evidence"].get("kind") == "added" and "GAMMA" in item["newText"] for item in added["diffs"])

    missing = compare_pdf_bytes(
        _pdf([page_a, page_b, page_c]),
        _pdf([page_a, page_c]),
        task_id="PC-TESTID06",
        old_name="old.pdf",
        new_name="new.pdf",
    )
    assert missing["verdict"] == "存在异常"
    assert missing["summary"]["missingPages"] == 1
    assert any(item["evidence"].get("kind") == "missing" and "BETA" in item["oldText"] for item in missing["diffs"])

    reordered = compare_pdf_bytes(
        _pdf([page_a, page_b, page_c]),
        _pdf([page_a, page_c, page_b]),
        task_id="PC-TESTID07",
        old_name="old.pdf",
        new_name="new.pdf",
    )
    assert reordered["verdict"] == "存在异常"
    assert any(item["evidence"].get("kind") == "reordered" for item in reordered["diffs"])
    assert "text" not in _types(reordered)
    assert "numeric" not in _types(reordered)


def test_split_candidate_is_review_not_a_forced_page_pair():
    left = _pdf(
        [[
            {"text": "PART-ALPHA-CONTENT-ONE-UNIQUE-XXXX-1111", "y": 80},
            {"text": "PART-BETA-CONTENT-TWO-UNIQUE-YYYY-2222", "y": 140},
        ]]
    )
    right = _pdf(
        [
            [{"text": "PART-ALPHA-CONTENT-ONE-UNIQUE-XXXX-1111", "y": 80}],
            [{"text": "PART-BETA-CONTENT-TWO-UNIQUE-YYYY-2222", "y": 80}],
        ]
    )
    result = compare_pdf_bytes(left, right, task_id="PC-TESTID08", old_name="old.pdf", new_name="new.pdf")

    assert result["verdict"] == "需复核"
    assert result["summary"]["splitMergeCandidates"] == 1
    assert result["summary"]["matchedPages"] == 0
    kinds = {item["evidence"].get("kind") for item in result["diffs"]}
    assert "split_candidate" in kinds
    assert "text" not in kinds


def test_position_shift_is_layout_and_not_hidden():
    left = _pdf([[{"text": "Insured address line stays the same", "y": 100}]])
    right = _pdf([[{"text": "Insured address line stays the same", "y": 220}]])
    result = compare_pdf_bytes(left, right, task_id="PC-TESTID09", old_name="old.pdf", new_name="new.pdf")

    assert result["verdict"] == "需复核"
    layout = _by_type(result, "layout")
    assert layout
    assert layout[0]["evidence"]["dy"] > 15
    assert layout[0]["oldBBox"]["y"] != layout[0]["newBBox"]["y"]
    assert "text" not in _types(result)
    assert result["verdict"] != "一致"


def test_font_change_is_technical_not_consistency():
    left = _pdf([[{"text": "Service phone 95300", "y": 100, "font": "helv", "size": 12}]])
    right = _pdf([[{"text": "Service phone 95300", "y": 100, "font": "tiro", "size": 18}]])
    result = compare_pdf_bytes(left, right, task_id="PC-TESTID10", old_name="old.pdf", new_name="new.pdf")

    assert result["verdict"] == "需复核"
    technical = _by_type(result, "technical")
    assert technical
    assert technical[0]["evidence"]["oldSize"] != technical[0]["evidence"]["newSize"]
    assert result["summary"]["coverage"]["text"] == "verified"


def test_drawings_different_positions_are_graphic():
    text = [{"text": "Same clause text", "y": 80}]
    left = _pdf([text + [{"kind": "rect", "rect": (72, 200, 200, 260)}]])
    right = _pdf([text + [{"kind": "rect", "rect": (300, 400, 420, 480)}]])
    result = compare_pdf_bytes(left, right, task_id="PC-TESTID11", old_name="old.pdf", new_name="new.pdf")

    assert result["verdict"] == "存在异常"
    assert result["summary"]["coverage"]["vectors"] == "verified"
    assert "graphic" in _types(result)
    assert "text" not in _types(result)


def test_image_only_pages_with_different_pixels_are_graphic():
    left = _pdf([[{"kind": "image", "rect": (80, 80, 180, 180), "color": (255, 0, 0)}]])
    right = _pdf([[{"kind": "image", "rect": (80, 80, 180, 180), "color": (0, 0, 255)}]])
    result = compare_pdf_bytes(left, right, task_id="PC-TESTID12", old_name="old.pdf", new_name="new.pdf")

    assert result["verdict"] == "存在异常"
    assert result["summary"]["coverage"]["images"] == "verified"
    assert "graphic" in _types(result)
    assert result["verdict"] != "一致"


def test_visual_shift_keeps_before_and_after_metrics(tmp_path):
    left = _pdf([[{"text": "Insured address line stays the same", "y": 100}]])
    right = _pdf([[{"text": "Insured address line stays the same", "y": 220}]])
    result = compare_pdf_bytes(
        left,
        right,
        task_id="PC-TESTID19",
        old_name="old.pdf",
        new_name="new.pdf",
        heatmap_dir=tmp_path / "heat",
    )
    assert result["visualPages"]
    page = result["visualPages"][0]
    assert page["heatmapBefore"] and page["heatmapAfter"]
    assert (tmp_path / "heat" / page["heatmapBefore"]).is_file()
    assert (tmp_path / "heat" / page["heatmapAfter"]).is_file()
    assert any(
        item["diffType"] == "layout"
        or item["evidence"].get("kind") in {"visual_shift", "visual_content"}
        for item in result["diffs"]
    )


def test_corrupt_file_is_undetermined_and_records_the_reason():
    result = compare_pdf_bytes(b"not-a-pdf", _pdf([[{"text": "Still a real pdf"}]]), task_id="PC-TESTID13", old_name="bad.pdf", new_name="new.pdf")

    assert result["status"] == "succeeded"
    assert result["verdict"] == "无法判定"
    assert "不是 %PDF" in result["preflight"]["old"]["error"]
    assert result["diffs"] == []
    assert result["verdict"] != "一致"


def test_repository_sample_compared_with_itself_has_no_invented_text_diff():
    assert SAMPLE_PDF.is_file()
    data = SAMPLE_PDF.read_bytes()
    result = compare_pdf_bytes(data, data, task_id="PC-TESTID14", old_name=SAMPLE_PDF.name, new_name=SAMPLE_PDF.name)

    assert result["oldFile"]["pageCount"] > 0
    seen_old = {page for pair in result["pageMatches"] for page in pair["oldPages"]}
    seen_new = {page for pair in result["pageMatches"] for page in pair["newPages"]}
    assert seen_old == set(range(1, result["oldFile"]["pageCount"] + 1))
    assert seen_new == set(range(1, result["newFile"]["pageCount"] + 1))
    assert _CONTENT_FREE(result)
    assert result["verdict"] != "一致"


def _CONTENT_FREE(result: dict) -> bool:
    return not any(item["diffType"] in {"business_content", "text", "numeric", "table_data"} for item in result["diffs"])


def test_api_stores_task_report_and_review_without_changing_verdict(tmp_path: Path):
    settings = Settings(
        database_url="sqlite+pysqlite:///:memory:",
        pdf_compare_dir=str(tmp_path),
        static_dir=str(tmp_path / "missing-dist"),
    )
    app = create_app(settings)
    old = _pdf([[{"text": "Premium: 100000.00"}]])
    new = _pdf([[{"text": "Premium: 99000.00"}]])
    with TestClient(app) as client:
        created = client.post(
            "/api/v1/pdf-compare/tasks",
            files={
                "old_pdf": ("old-platform.pdf", io.BytesIO(old), "application/pdf"),
                "new_pdf": ("new-platform.pdf", io.BytesIO(new), "application/pdf"),
            },
        )
        assert created.status_code == 201
        task = created.json()["data"]["task"]
        assert task["verdict"] == "存在异常"
        task_id = task["id"]
        diff_id = task["diffs"][0]["id"]

        fetched = client.get(f"/api/v1/pdf-compare/tasks/{task_id}")
        assert fetched.status_code == 200
        assert fetched.json()["data"]["task"]["oldFile"]["name"] == "old-platform.pdf"

        report = client.get(f"/api/v1/pdf-compare/tasks/{task_id}/report")
        body = report.json()["data"]["report"]
        assert body["files"]["new"]["name"] == "new-platform.pdf"
        assert body["diffs"]
        assert body["coverage"]["text"] == "verified"
        assert body["limitations"]

        reviewed = client.patch(
            f"/api/v1/pdf-compare/tasks/{task_id}/diffs/{diff_id}",
            json={"status": "confirmed", "note": "金额确实不同"},
        )
        assert reviewed.status_code == 200
        saved = reviewed.json()["data"]["task"]
        assert saved["verdict"] == "存在异常"
        assert saved["reviews"][diff_id]["status"] == "confirmed"
        assert saved["reviews"][diff_id]["note"] == "金额确实不同"

        listing = client.get("/api/v1/pdf-compare/tasks")
        assert listing.status_code == 200
        assert listing.json()["data"]["tasks"][0]["id"] == task_id

    stored = list((tmp_path / task_id).iterdir())
    assert {"old.pdf", "new.pdf"} <= {path.name for path in stored}
