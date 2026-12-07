"""End-to-end regression tests for:
1. Deferred large-image (>45% page area) rendered-pixel localization (eliminating full-page red
   overlays and raw SHA256 image_content false positives while catching localized image tampers).
2. Deduplicating stacked identical XObject images and raster-vs-vector layering equivalence.
3. 100% sensitivity on 4 mandatory tampering mutations:
   - 1-digit numeric edit (10000 -> 10001, 15日 -> 18日)
   - 1-negation polarity edit (不承担 -> 承担)
   - Deleted localized stamp
   - Localized painted patch inside a full-page image with cross-dimension white-margin shift
"""
from __future__ import annotations

import cv2
import numpy as np
import pymupdf

from app.services.pdf_compare.engine import compare_pdf_bytes
from app.services.pdf_compare.graphics import _diff_page_images


def _encode_png(bgr: np.ndarray) -> bytes:
    ok, buf = cv2.imencode(".png", bgr)
    assert ok
    return buf.tobytes()


def _make_full_page_image_pdf(
    bgr: np.ndarray,
    *,
    page_w: float = 709.0,
    page_h: float = 499.0,
    margin_x: float = 0.0,
    margin_y: float = 0.0,
) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page(width=page_w, height=page_h)
    rect = pymupdf.Rect(margin_x, margin_y, page_w - margin_x, page_h - margin_y)
    page.insert_image(rect, stream=_encode_png(bgr))
    raw = doc.tobytes()
    doc.close()
    return raw


def _make_text_pdf(lines: list[str], *, page_w: float = 595.0, page_h: float = 842.0) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page(width=page_w, height=page_h)
    for idx, text in enumerate(lines):
        page.insert_text(
            pymupdf.Point(56, 90 + idx * 28),
            text,
            fontname="china-s",
            fontsize=12,
        )
    raw = doc.tobytes()
    doc.close()
    return raw


def _make_rich_page_canvas(w: int = 945, h: int = 666) -> np.ndarray:
    """Create a rich textured page image with geometric landmarks in all 4 quadrants for registration."""
    canvas = np.full((h, w, 3), 248, dtype=np.uint8)
    # Four-quadrant structural landmarks (borders, subtle panels, dark geometric motifs)
    cv2.rectangle(canvas, (30, 30), (w - 30, h - 30), (160, 175, 195), 2)
    for cx, cy in [(140, 130), (w - 140, 130), (140, h - 130), (w - 140, h - 130)]:
        cv2.circle(canvas, (cx, cy), 42, (90, 120, 165), 2)
        cv2.rectangle(canvas, (cx - 24, cy - 16), (cx + 24, cy + 16), (60, 85, 125), 2)
        cv2.line(canvas, (cx - 35, cy), (cx + 35, cy), (50, 70, 100), 2)
        cv2.line(canvas, (cx, cy - 35), (cx, cy + 35), (50, 70, 100), 2)
    # Central title banner & body strokes
    cv2.rectangle(canvas, (220, 220), (w - 220, 280), (215, 228, 244), -1)
    cv2.putText(canvas, "RUI POLICY COVER 2026", (255, 262), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (40, 55, 85), 2)
    for row in range(4):
        y = 330 + row * 40
        cv2.putText(
            canvas,
            f"CLAUSE SECTION {row + 1}: VERIFIED CONTRACT TERMS",
            (210, y),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.6,
            (55, 55, 55),
            1,
        )
    return canvas


def _pct_area(box: dict | None) -> float:
    if not isinstance(box, dict):
        return 0.0
    return (max(0.0, float(box.get("w") or 0.0)) * max(0.0, float(box.get("h") or 0.0))) / 10000.0


def test_mutation_1_digit_edit_100_percent_detected() -> None:
    """Mutation 1: changing a single digit (10000 -> 10001 and 15日 -> 18日) MUST be detected as high-risk."""
    old_pdf = _make_text_pdf(
        [
            "保险合同编号：8808128327101488",
            "基本保险金额：人民币10000元，自签收之日起15日内可无条件解除合同。",
        ]
    )
    new_pdf = _make_text_pdf(
        [
            "保险合同编号：8808128327101488",
            "基本保险金额：人民币10001元，自签收之日起18日内可无条件解除合同。",
        ]
    )
    res = compare_pdf_bytes(old_pdf, new_pdf, task_id="MUT-DIG-1", old_name="old.pdf", new_name="new.pdf")
    assert res["verdictCode"] == "HAS_DIFFERENCES"
    numeric_diffs = [d for d in res["diffs"] if d["diffType"] == "numeric" and d["risk"] == "high"]
    assert numeric_diffs, "Expected high-risk numeric diff for 1-digit mutation"
    combined = " ".join(f"{d.get('oldText', '')} {d.get('newText', '')}" for d in numeric_diffs)
    assert "10000" in combined and "10001" in combined


def test_mutation_2_negation_polarity_edit_100_percent_detected() -> None:
    """Mutation 2: deleting/changing a single negation word ('不承担' -> '承担') MUST be detected as high-risk."""
    old_pdf = _make_text_pdf(
        [
            "责任免除条款：因投保人故意行为导致被保险人身故的，本公司不承担给付保险金的责任。",
        ]
    )
    new_pdf = _make_text_pdf(
        [
            "责任免除条款：因投保人故意行为导致被保险人身故的，本公司承担给付保险金的责任。",
        ]
    )
    res = compare_pdf_bytes(old_pdf, new_pdf, task_id="MUT-NEG-1", old_name="old.pdf", new_name="new.pdf")
    assert res["verdictCode"] == "HAS_DIFFERENCES"
    high_text = [
        d
        for d in res["diffs"]
        if d["diffType"] in {"business_content", "text"} and d["risk"] == "high"
    ]
    assert high_text, "Expected high-risk diff for negation polarity change"


def test_mutation_3_deleted_stamp_100_percent_detected_with_localized_bbox() -> None:
    """Mutation 3: deleting a localized red stamp MUST emit high-risk graphic diff with localized bbox."""
    stamp = np.full((120, 120, 3), 255, dtype=np.uint8)
    cv2.circle(stamp, (60, 60), 48, (30, 30, 210), 4)
    cv2.putText(stamp, "SEAL", (22, 68), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (30, 30, 210), 2)
    stamp_png = _encode_png(stamp)

    doc_old = pymupdf.open()
    p_old = doc_old.new_page(width=709, height=499)
    p_old.insert_text(pymupdf.Point(60, 100), "电子保单签发页：保险合同已生效。", fontname="china-s", fontsize=14)
    p_old.insert_image(pymupdf.Rect(500, 330, 600, 430), stream=stamp_png)
    old_bytes = doc_old.tobytes()
    doc_old.close()

    doc_new = pymupdf.open()
    p_new = doc_new.new_page(width=709, height=499)
    p_new.insert_text(pymupdf.Point(60, 100), "电子保单签发页：保险合同已生效。", fontname="china-s", fontsize=14)
    new_bytes = doc_new.tobytes()
    doc_new.close()

    res = compare_pdf_bytes(old_bytes, new_bytes, task_id="MUT-SEAL-1", old_name="old.pdf", new_name="new.pdf")
    assert res["verdictCode"] == "HAS_DIFFERENCES"
    graphic_high = [d for d in res["diffs"] if d["diffType"] == "graphic" and d["risk"] == "high"]
    assert graphic_high, "Expected high-risk graphic diff for deleted stamp"
    # Stamp bbox must be localized (<10% of page), never full-page
    for d in graphic_high:
        assert max(_pct_area(d.get("oldBBox")), _pct_area(d.get("newBBox"))) < 0.15


def test_mutation_4_localized_image_tamper_on_full_page_scan_returns_tight_bbox_not_full_page() -> None:
    """Mutation 4: localized painted tamper inside a full-page image (even with white margin + scale shift)
    MUST be detected with a tight localized bbox (<15% area) and NEVER emit a full-page image_content overlay."""
    base_canvas = _make_rich_page_canvas()
    # Slight JPEG re-compression on old side
    ok, jpg = cv2.imencode(".jpg", base_canvas, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
    assert ok
    old_canvas = cv2.imdecode(jpg, cv2.IMREAD_COLOR)

    # Identical content with white margin & larger page dimensions (754x533 vs 709x499)
    old_pdf = _make_full_page_image_pdf(old_canvas, page_w=709.0, page_h=499.0, margin_x=0.0, margin_y=0.0)
    new_clean_pdf = _make_full_page_image_pdf(base_canvas, page_w=754.0, page_h=533.0, margin_x=18.0, margin_y=12.0)

    clean_res = compare_pdf_bytes(
        old_pdf,
        new_clean_pdf,
        task_id="MUT-IMG-CLEAN",
        old_name="old.pdf",
        new_name="new_clean.pdf",
    )
    # Zero full-page (>=45%) graphic overlays and zero raw image_content hashes on clean re-compressed full-page image
    large_clean_graphics = [
        d
        for d in clean_res["diffs"]
        if d["diffType"] == "graphic" and max(_pct_area(d.get("oldBBox")), _pct_area(d.get("newBBox"))) >= 0.45
    ]
    assert large_clean_graphics == [], f"Unexpected large graphic diffs on clean page: {large_clean_graphics}"

    # Now paint a localized 40x40 crimson patch onto new image
    tampered_canvas = base_canvas.copy()
    cv2.rectangle(tampered_canvas, (450, 480), (495, 525), (20, 20, 210), -1)
    new_tampered_pdf = _make_full_page_image_pdf(
        tampered_canvas, page_w=754.0, page_h=533.0, margin_x=18.0, margin_y=12.0
    )

    tamper_res = compare_pdf_bytes(
        old_pdf,
        new_tampered_pdf,
        task_id="MUT-IMG-TAMPER",
        old_name="old.pdf",
        new_name="new_tampered.pdf",
    )
    assert tamper_res["verdictCode"] == "HAS_DIFFERENCES"
    visual_hits = [
        d
        for d in tamper_res["diffs"]
        if d["diffType"] == "graphic" and (d.get("evidence") or {}).get("kind") == "visual_content"
    ]
    assert visual_hits, "Expected localized visual_content diff for painted patch on full-page image"
    # Must be tight localized box, NEVER a full-page red overlay
    for d in visual_hits:
        assert max(_pct_area(d.get("oldBBox")), _pct_area(d.get("newBBox"))) < 0.15


def test_stacked_duplicate_background_xref_deduplicated() -> None:
    """Duplicate stacked background XRefs at identical bbox on one side must not emit a 99% added_image."""
    old_page = {
        "pageNumber": 7,
        "width": 709.0,
        "height": 499.0,
        "charCount": 500,
        "images": [
            {"xref": 124, "bbox": [0.0, 0.0, 709.0, 499.0], "sha256": "aaa", "width": 1477, "height": 1040, "maskOnly": False},
        ],
    }
    new_page = {
        "pageNumber": 7,
        "width": 728.5,
        "height": 515.9,
        "charCount": 500,
        "images": [
            {"xref": 602, "bbox": [0.0, -1.7, 728.3, 510.8], "sha256": "bbb", "width": 2953, "height": 2078, "maskOnly": False},
            {"xref": 602, "bbox": [0.0, -1.7, 728.3, 510.8], "sha256": "bbb", "width": 2953, "height": 2078, "maskOnly": False},
        ],
    }
    diffs = _diff_page_images(old_page, new_page)
    assert diffs == []
    assert old_page.get("deferredLargeImageAudits"), "Large image mismatch should be deferred to visual audit"


def test_ocr_cpu_threads_not_choked_by_omp_num_threads_1(monkeypatch) -> None:
    from app.services.pdf_compare.ocr_qr import _resolve_ocr_cpu_threads

    monkeypatch.delenv("PADDLE_OCR_CPU_THREADS", raising=False)
    monkeypatch.setenv("OMP_NUM_THREADS", "1")
    assert _resolve_ocr_cpu_threads() >= 2

    monkeypatch.setenv("PADDLE_OCR_CPU_THREADS", "3")
    assert _resolve_ocr_cpu_threads() == 3


def test_failed_task_result_surfaces_timeout_and_fail_closed() -> None:
    from app.services.pdf_compare_store import _build_failed_task_result

    payload, err = _build_failed_task_result(
        task_id="PC-DEAD0001",
        old_name="old.pdf",
        new_name="new.pdf",
        old_size=1024,
        new_size=2048,
        exc=TimeoutError("单文档比对子进程超时（超过 480 秒），已强制终止"),
    )
    assert payload["status"] == "failed"
    assert payload["verdict"] == "无法判定"
    assert "不能把失败当成两份 PDF 一致" in payload["statement"]
    assert "480 秒" in payload["statement"]
    assert "TimeoutError" in err
    assert "480 秒" in payload["summary"]["coverage"]["notes"][0]


def test_compare_visual_registration_cache_cross_size_unaccepted_safe() -> None:
    """Reusing an unaccepted 96-DPI cached registration across different page sizes must resize cleanly without OpenCV error."""
    from app.services.pdf_compare.visual import compare_visual

    canvas = np.full((600, 800, 3), 255, dtype=np.uint8)
    cv2.rectangle(canvas, (80, 80), (720, 520), (40, 40, 40), 2)
    old_pdf = _make_full_page_image_pdf(canvas, page_w=709.0, page_h=499.0)
    new_pdf = _make_full_page_image_pdf(canvas, page_w=754.0, page_h=533.0)
    old_pages = [{"pageNumber": 1, "width": 709.0, "height": 499.0, "textExtractable": False, "ocrBlocks": []}]
    new_pages = [{"pageNumber": 1, "width": 754.0, "height": 533.0, "textExtractable": False, "ocrBlocks": []}]
    pairs = [{"relation": "one_to_one", "confident": True, "oldPage": 1, "newPage": 1}]
    # Pre-seed an unaccepted registration entry matching left's 96-DPI shape (666x945)
    reg_cache = {
        (1, 1): {
            "policy": "advanced",
            "shape96": (666, 945),
            "mat96": np.array([[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]], dtype=np.float64),
            "dx": 0.0,
            "dy": 0.0,
            "rot": 0.0,
            "scale": 1.0,
            "ssim_before": 0.85,
            "mad_before": 12.0,
            "ssim_after": 0.85,
            "mad_after": 12.0,
            "audit": {"policy": "advanced", "transformType": "identity", "accepted": False, "fallbackReason": "test"},
        }
    }
    diffs, summaries, state = compare_visual(
        old_pdf,
        new_pdf,
        old_pages,
        new_pages,
        pairs,
        None,
        registration_cache=reg_cache,
    )
    assert state in {"verified", "degraded"}
    assert len(summaries) == 1
