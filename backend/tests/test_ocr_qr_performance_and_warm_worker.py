from __future__ import annotations

from pathlib import Path
import types
from typing import Any

import numpy as np

from app.core.config import Settings
from app.services.pdf_compare.ocr_qr import (
    OCR_RENDER_DPI,
    QR_RENDER_DPI,
    _collect_qr_candidate_boxes,
    _compute_unchanged_hybrid_skip_boxes,
    _decode_qr,
    _fill_ocr,
    _is_clean_embedded_image,
    _ocr_image,
    apply_ocr_and_qr,
    evaluate_qr_coverage,
)
import app.services.pdf_compare.ocr_qr as ocr_qr_mod
from app.services.pdf_compare_store import (
    _WarmCompareSlot,
    _resolve_compare_max_slots,
    shutdown_compare_workers,
)


def test_collect_qr_candidate_boxes_filters_noise_and_merges_overlaps() -> None:
    page = {
        "width": 595.0,
        "height": 842.0,
        "repeatedBgXrefs": [99],
        "images": [
            {"xref": 99, "bbox": [10, 10, 500, 700]},  # repeated bg -> skip
            {"xref": 1, "bbox": [20, 20, 28, 28]},  # tiny <12pt -> skip
            {"xref": 2, "bbox": [20, 40, 520, 56]},  # thin banner (aspect >12) -> skip
            {"xref": 3, "bbox": [40, 100, 120, 180], "maskOnly": True},  # maskOnly -> skip
            {"xref": 4, "bbox": [400, 700, 460, 760]},  # QR tile 1
            {"xref": 5, "bbox": [455, 705, 510, 765]},  # overlapping QR tile 2 -> merged
        ],
    }
    boxes, fallback = _collect_qr_candidate_boxes(page, pad_pt=8.0)
    assert fallback is False
    assert len(boxes) == 1
    assert boxes[0] == [392.0, 692.0, 518.0, 773.0]


def test_ocr_and_qr_pixel_cache_dedups_and_remaps_coordinates(monkeypatch) -> None:
    calls = {"ocr": 0, "qr": 0}

    class _FakeOcr:
        def ocr(self, _img, cls=False):
            calls["ocr"] += 1
            return [[[[[10, 10], [90, 10], [90, 30], [10, 30]], ("保险金额100000元", 0.96)]]]

    monkeypatch.setattr("app.services.pdf_compare.ocr_qr._ocr_engine", lambda: _FakeOcr())

    patch = np.full((120, 240, 3), 240, dtype=np.uint8)
    patch[20:40, 20:100] = 30
    ocr_cache: dict[tuple[str, int, int, int], list[dict[str, Any]]] = {}

    u1 = _ocr_image(patch, dpi=OCR_RENDER_DPI, offset_pt=(10.0, 20.0), ocr_cache=ocr_cache)
    u2 = _ocr_image(patch.copy(), dpi=OCR_RENDER_DPI, offset_pt=(110.0, 220.0), ocr_cache=ocr_cache)
    assert calls["ocr"] == 1
    assert len(u1) == 1 and len(u2) == 1
    assert round(u2[0]["bbox"][0] - u1[0]["bbox"][0], 2) == 100.0
    assert round(u2[0]["bbox"][1] - u1[0]["bbox"][1], 2) == 200.0

    class _Pt:
        def __init__(self, x: float, y: float) -> None:
            self.x = x
            self.y = y

    class _Pos:
        def __init__(self) -> None:
            self.top_left = _Pt(20, 20)
            self.top_right = _Pt(80, 20)
            self.bottom_right = _Pt(80, 80)
            self.bottom_left = _Pt(20, 80)

    class _Hit:
        text = "https://verify.example.com/policy/123"
        position = _Pos()

    fake_zxing = types.SimpleNamespace(
        BarcodeFormat=types.SimpleNamespace(QRCode=1, Code128=2),
        read_barcodes=lambda _img, formats=None: (calls.__setitem__("qr", calls["qr"] + 1) or [_Hit()]),
    )
    monkeypatch.setitem(__import__("sys").modules, "zxingcpp", fake_zxing)
    monkeypatch.setattr("app.services.pdf_compare.ocr_qr._ZXING_FORMATS_INIT", False)

    qr_cache: dict[tuple[str, int, int, int], list[dict[str, Any]]] = {}
    q1 = _decode_qr(patch, dpi=QR_RENDER_DPI, offset_pt=(50.0, 60.0), pad_quiet_zone=True, qr_cache=qr_cache)
    q2 = _decode_qr(patch.copy(), dpi=QR_RENDER_DPI, offset_pt=(150.0, 160.0), pad_quiet_zone=True, qr_cache=qr_cache)
    assert calls["qr"] == 1
    assert len(q1) == 1 and len(q2) == 1
    assert q1[0]["text"] == q2[0]["text"] == "https://verify.example.com/policy/123"
    assert round(q2[0]["bbox"][0] - q1[0]["bbox"][0], 2) == 100.0
    assert round(q2[0]["bbox"][1] - q1[0]["bbox"][1], 2) == 100.0


def test_apply_ocr_and_qr_uses_clip_render_when_qr_roi_only_enabled(monkeypatch) -> None:
    qr_calls = {"n": 0}

    class _FakeSession:
        def __init__(self) -> None:
            self.doc = object()
            self.render_count = 0
            self.clip_render_count = 0

        def render_page(self, _pno: int, _dpi: int, cache: bool = False) -> np.ndarray:
            self.render_count += 1
            return np.full((300, 300, 3), 255, dtype=np.uint8)

        def render_clip(self, _pno: int, clip_bbox: list[float], _dpi: int):
            self.clip_render_count += 1
            return np.full((80, 80, 3), 250, dtype=np.uint8), (float(clip_bbox[0]), float(clip_bbox[1]))

        def close(self) -> None:
            pass

    def _fake_decode(img, dpi=QR_RENDER_DPI, *, offset_pt=(0.0, 0.0), pad_quiet_zone=False, qr_cache=None, error_out=None):
        qr_calls["n"] += 1
        return [{"text": "QR-SAME", "bbox": [offset_pt[0], offset_pt[1], offset_pt[0] + 40.0, offset_pt[1] + 40.0]}]

    monkeypatch.setenv("PDF_COMPARE_QR_ROI_ONLY", "1")
    monkeypatch.setattr("app.services.pdf_compare.ocr_qr._decode_qr", _fake_decode)

    old_sess = _FakeSession()
    new_sess = _FakeSession()
    old_pages = [
        {
            "pageNumber": 1,
            "width": 595.0,
            "height": 842.0,
            "textExtractable": True,
            "needsHybridOcr": False,
            "repeatedBgXrefs": [],
            "images": [{"xref": 10, "bbox": [420.0, 700.0, 500.0, 780.0]}],
        }
    ]
    new_pages = [
        {
            "pageNumber": 1,
            "width": 595.0,
            "height": 842.0,
            "textExtractable": True,
            "needsHybridOcr": False,
            "repeatedBgXrefs": [],
            "images": [{"xref": 10, "bbox": [420.0, 700.0, 500.0, 780.0]}],
        }
    ]
    pairs = [{"relation": "one_to_one", "confident": True, "oldPage": 1, "newPage": 1}]
    diffs, ocr_state, qr_state = apply_ocr_and_qr(
        b"", b"", old_pages, new_pages, pairs, old_session=old_sess, new_session=new_sess
    )
    assert diffs == []
    assert ocr_state == "not_needed"
    assert qr_state == "verified"
    assert old_sess.render_count == 0 and new_sess.render_count == 0
    assert old_sess.clip_render_count == 1 and new_sess.clip_render_count == 1
    assert qr_calls["n"] == 2


def test_failed_ocr_and_qr_errors_are_never_cached_and_fail_closed(monkeypatch) -> None:
    attempts = {"ocr": 0}

    class _FailOcr:
        def ocr(self, _img, cls=False):
            attempts["ocr"] += 1
            raise RuntimeError("boom")

    monkeypatch.setattr("app.services.pdf_compare.ocr_qr._ocr_engine", lambda: _FailOcr())
    cache: dict[tuple[str, int, int, int], list[dict[str, Any]]] = {}
    img = np.full((100, 100, 3), 255, dtype=np.uint8)
    page1 = {"pageNumber": 1, "width": 595.0, "height": 842.0, "textExtractable": False, "blocks": [], "tables": []}
    page2 = {"pageNumber": 2, "width": 595.0, "height": 842.0, "textExtractable": False, "blocks": [], "tables": []}
    _fill_ocr(page1, img, hybrid=False, ocr_cache=cache)
    _fill_ocr(page2, img, hybrid=False, ocr_cache=cache)
    assert attempts["ocr"] == 2
    assert cache == {}
    assert str(page1.get("ocrError") or "").startswith("ocr_runtime_error:")
    assert str(page2.get("ocrError") or "").startswith("ocr_runtime_error:")

    qr_state, uninsp = evaluate_qr_coverage(
        [{"pageNumber": 1, "qrError": "qr_runtime_error:RuntimeError"}],
        [{"pageNumber": 1}],
        [{"relation": "one_to_one", "confident": True, "oldPage": 1, "newPage": 1}],
    )
    assert qr_state == "failed"
    assert any(r.get("blocking") and r.get("module") == "qr" for r in uninsp)


def test_warm_compare_slot_lifecycle_and_hard_kill(tmp_path: Path) -> None:
    slot = _WarmCompareSlot(99)
    try:
        slot.ensure_started()
        assert slot.is_alive()
        first_pid = slot.proc.pid
        slot.ensure_started()
        assert slot.proc.pid == first_pid  # reused without respawning

        slot.kill_and_reset()
        assert not slot.is_alive()
        slot.ensure_started()
        assert slot.is_alive()
        assert slot.proc.pid != first_pid  # recovered with fresh process
    finally:
        slot.close(graceful=True)
        shutdown_compare_workers()
    assert not slot.is_alive()
    assert Settings().compare_worker_reuse is True


def test_is_clean_embedded_image_rejects_text_image_and_interior_vector_occlusion() -> None:
    img = {"xref": 7, "sha256": "abc123", "bbox": [100.0, 100.0, 200.0, 200.0]}
    clean_page = {
        "width": 595.0,
        "height": 842.0,
        "images": [img],
        "blocks": [{"bbox": [20.0, 20.0, 80.0, 40.0], "text": "Header"}],
        "drawings": [{"bbox": [98.0, 98.0, 202.0, 202.0], "fill": ""}],  # unfilled outer border allowed
    }
    assert _is_clean_embedded_image(img, clean_page) is True

    text_occluded = {
        **clean_page,
        "blocks": [{"bbox": [110.0, 120.0, 190.0, 150.0], "text": "Overlay"}],
    }
    assert _is_clean_embedded_image(img, text_occluded) is False

    img_occluded = {
        **clean_page,
        "images": [img, {"xref": 8, "sha256": "def456", "bbox": [140.0, 140.0, 220.0, 220.0]}],
    }
    assert _is_clean_embedded_image(img, img_occluded) is False

    vector_occluded = {
        **clean_page,
        "drawings": [{"bbox": [120.0, 120.0, 180.0, 180.0], "fill": "#ff0000"}],
    }
    assert _is_clean_embedded_image(img, vector_occluded) is False


def test_qr_sha256_dedup_renders_repeated_header_logo_once_across_all_pages(monkeypatch) -> None:
    qr_calls = {"n": 0}

    class _FakeSession:
        def __init__(self) -> None:
            self.doc = object()
            self.render_count = 0
            self.clip_render_count = 0

        def render_page(self, _pno: int, _dpi: int, cache: bool = False) -> np.ndarray:
            self.render_count += 1
            return np.full((300, 300, 3), 255, dtype=np.uint8)

        def render_clip(self, _pno: int, clip_bbox: list[float], _dpi: int):
            self.clip_render_count += 1
            return np.full((80, 80, 3), 250, dtype=np.uint8), (float(clip_bbox[0]), float(clip_bbox[1]))

        def close(self) -> None:
            pass

    def _fake_decode(img, dpi=QR_RENDER_DPI, *, offset_pt=(0.0, 0.0), pad_quiet_zone=False, qr_cache=None, error_out=None):
        qr_calls["n"] += 1
        return [
            {
                "text": "QR-LOGO",
                "bbox": [offset_pt[0] + 10.0, offset_pt[1] + 10.0, offset_pt[0] + 50.0, offset_pt[1] + 50.0],
            }
        ]

    monkeypatch.setenv("PDF_COMPARE_QR_ROI_ONLY", "1")
    monkeypatch.setattr("app.services.pdf_compare.ocr_qr._decode_qr", _fake_decode)

    def _mk_page(pno: int, x0: float) -> dict[str, Any]:
        return {
            "pageNumber": pno,
            "width": 595.0,
            "height": 842.0,
            "textExtractable": True,
            "needsHybridOcr": False,
            "repeatedBgXrefs": [],
            "blocks": [],
            "drawings": [],
            "images": [{"xref": 10 + pno, "sha256": "same-logo-sha", "bbox": [x0, 20.0, x0 + 80.0, 100.0]}],
        }

    old_pages = [_mk_page(1, 40.0), _mk_page(2, 60.0), _mk_page(3, 80.0)]
    new_pages = [_mk_page(1, 40.0), _mk_page(2, 60.0), _mk_page(3, 80.0)]
    pairs = [
        {"relation": "one_to_one", "confident": True, "oldPage": i, "newPage": i}
        for i in (1, 2, 3)
    ]
    old_sess, new_sess = _FakeSession(), _FakeSession()
    diffs, ocr_state, qr_state = apply_ocr_and_qr(
        b"", b"", old_pages, new_pages, pairs, old_session=old_sess, new_session=new_sess
    )
    assert diffs == []
    assert ocr_state == "not_needed"
    assert qr_state == "verified"
    assert old_sess.render_count == 0 and new_sess.render_count == 0
    assert old_sess.clip_render_count == 1 and new_sess.clip_render_count == 0
    assert qr_calls["n"] == 1
    assert new_pages[2]["qrCodes"][0]["text"] == "QR-LOGO"
    assert round(new_pages[2]["qrCodes"][0]["bbox"][0], 1) == 90.0


def test_skip_unchanged_hybrid_ocr_skips_identical_images_but_runs_changed_and_protected(monkeypatch) -> None:
    ocr_calls: list[tuple[int, float]] = []
    qr_calls = {"n": 0}

    class _FakeSession:
        def __init__(self) -> None:
            self.doc = object()
            self.render_count = 0
            self.clip_render_count = 0

        def render_page(self, _pno: int, _dpi: int, cache: bool = False) -> np.ndarray:
            self.render_count += 1
            return np.full((300, 300, 3), 255, dtype=np.uint8)

        def render_clip(self, pno: int, clip_bbox: list[float], _dpi: int):
            self.clip_render_count += 1
            return np.full((120, 120, 3), 240, dtype=np.uint8), (float(clip_bbox[0]), float(clip_bbox[1]))

        def close(self) -> None:
            pass

    def _fake_ocr(img, dpi=OCR_RENDER_DPI, *, offset_pt=(0.0, 0.0), ocr_cache=None, error_out=None):
        ocr_calls.append((dpi, offset_pt[0]))
        return [
            {
                "text": "图表文字",
                "norm": "图表文字",
                "bbox": [offset_pt[0] + 5.0, offset_pt[1] + 5.0, offset_pt[0] + 80.0, offset_pt[1] + 25.0],
                "font": "",
                "size": 0,
                "score": 0.95,
                "method": "paddleocr",
                "source": "ocr",
            }
        ]

    def _fake_decode(img, dpi=QR_RENDER_DPI, *, offset_pt=(0.0, 0.0), pad_quiet_zone=False, qr_cache=None, error_out=None):
        qr_calls["n"] += 1
        return []

    monkeypatch.setenv("PDF_COMPARE_QR_ROI_ONLY", "1")
    monkeypatch.setenv("PDF_COMPARE_SKIP_UNCHANGED_HYBRID_OCR", "1")
    monkeypatch.setattr("app.services.pdf_compare.ocr_qr._ocr_image", _fake_ocr)
    monkeypatch.setattr("app.services.pdf_compare.ocr_qr._decode_qr", _fake_decode)

    def _mk_hybrid_page(pno: int, sha: str, char_count: int = 120) -> dict[str, Any]:
        box = [60.0, 160.0, 360.0, 420.0]
        return {
            "pageNumber": pno,
            "width": 595.0,
            "height": 842.0,
            "textExtractable": True,
            "needsHybridOcr": True,
            "garbledNativeText": False,
            "charCount": char_count,
            "repeatedBgXrefs": [],
            "blocks": [{"bbox": [40.0, 40.0, 500.0, 90.0], "text": "正文" * 40}],
            "drawings": [],
            "tables": [],
            "images": [{"xref": 20 + pno, "sha256": sha, "bbox": list(box)}],
            "uncoveredImageBoxes": [list(box)],
        }

    # Page 1: identical clean image -> skipped (general policy)
    # Page 2: changed clean image -> MUST run OCR on both sides
    old_pages = [_mk_hybrid_page(1, "same-diagram-sha"), _mk_hybrid_page(2, "old-diagram-sha")]
    new_pages = [_mk_hybrid_page(1, "same-diagram-sha"), _mk_hybrid_page(2, "new-diagram-sha")]
    pre_pairs = [
        {"relation": "one_to_one", "confident": True, "oldPage": 1, "newPage": 1},
        {"relation": "one_to_one", "confident": True, "oldPage": 2, "newPage": 2},
    ]

    # policy_contract protects pages <= 2 from skipping
    policy_skip = _compute_unchanged_hybrid_skip_boxes(old_pages, new_pages, pre_pairs, policy_id="policy_contract")
    assert ("old", 1) not in policy_skip

    # general policy skips page 1 unchanged image, keeps page 2 changed image
    old_sess, new_sess = _FakeSession(), _FakeSession()
    _, ocr_state, _ = apply_ocr_and_qr(
        b"", b"", old_pages, new_pages,
        old_session=old_sess, new_session=new_sess, pre_pairs=pre_pairs, policy_id="general",
    )
    assert ocr_state == "verified"
    assert old_pages[0].get("hybridOcrSkippedUnchanged") is True
    assert new_pages[0].get("hybridOcrSkippedUnchanged") is True
    assert len(ocr_calls) == 2  # only page 2 old & new ran OCR
    assert qr_calls["n"] >= 1  # QR check still ran (deduped via sha256)


def test_near_fullpage_hybrid_reuses_sha_cache_across_repeated_bitmaps(monkeypatch) -> None:
    """Hybrid pages whose uncovered image covers >=75% must escalate to one full-page OCR
    and reuse SHA-256 results for later pages with the same embedded bitmap — including when
    the xref is marked repeatedBg and soft-mask siblings / native chrome text are present.
    """
    ocr_calls = {"n": 0}
    render_calls = {"n": 0}

    class _FakeSession:
        def __init__(self) -> None:
            self.doc = object()

        def render_page(self, _pno: int, _dpi: int, cache: bool = False) -> np.ndarray:
            render_calls["n"] += 1
            return np.full((200, 200, 3), 245, dtype=np.uint8)

        def render_clip(self, _pno: int, clip_bbox: list[float], _dpi: int):
            render_calls["n"] += 1
            return np.full((200, 200, 3), 245, dtype=np.uint8), (float(clip_bbox[0]), float(clip_bbox[1]))

        def close(self) -> None:
            pass

    def _fake_ocr(img, dpi=OCR_RENDER_DPI, *, offset_pt=(0.0, 0.0), ocr_cache=None, error_out=None):
        ocr_calls["n"] += 1
        return [
            {
                "text": f"SCAN-{ocr_calls['n']}",
                "norm": f"SCAN-{ocr_calls['n']}",
                "bbox": [offset_pt[0] + 10.0, offset_pt[1] + 10.0, offset_pt[0] + 120.0, offset_pt[1] + 40.0],
                "font": "",
                "size": 0,
                "score": 0.97,
                "method": "paddleocr",
                "source": "ocr",
            }
        ]

    monkeypatch.setenv("PDF_COMPARE_QR_ROI_ONLY", "1")
    monkeypatch.setenv("PDF_COMPARE_SKIP_UNCHANGED_HYBRID_OCR", "0")
    monkeypatch.setattr("app.services.pdf_compare.ocr_qr._ocr_image", _fake_ocr)
    monkeypatch.setattr("app.services.pdf_compare.ocr_qr._decode_qr", lambda *a, **k: [])

    def _mk_page(pno: int) -> dict[str, Any]:
        return {
            "pageNumber": pno,
            "width": 700.0,
            "height": 500.0,
            "textExtractable": True,
            "needsHybridOcr": True,
            "garbledNativeText": False,
            "charCount": 10,
            "drawingCount": 1,
            "repeatedBgXrefs": [100],  # content xref incorrectly classified as template bg
            "blocks": [{"bbox": [12.0, 200.0, 24.0, 260.0], "text": "侧栏"}],
            "drawings": [{"bbox": [6.0, 280.0, 30.0, 280.0], "fill": "", "stroke": "0,0,0", "type": "s"}],
            "tables": [],
            "images": [
                {
                    "xref": 100,
                    "sha256": "shared-scan-sha",
                    "bbox": [0.0, 0.0, 700.0, 500.0],
                    "maskOnly": False,
                },
                {
                    "xref": 200,
                    "sha256": "",
                    "bbox": [-2.0, 0.0, 698.0, 500.0],
                    "maskOnly": True,
                },
            ],
            # >=75% coverage => _merge_uncovered_boxes returns [] and escalates to full-page OCR
            "uncoveredImageBoxes": [[0.0, 0.0, 700.0, 500.0]],
        }

    old_pages = [_mk_page(1), _mk_page(2), _mk_page(3)]
    new_pages = [_mk_page(1), _mk_page(2), _mk_page(3)]
    old_sess, new_sess = _FakeSession(), _FakeSession()
    _, ocr_state, _ = apply_ocr_and_qr(
        b"",
        b"",
        old_pages,
        new_pages,
        old_session=old_sess,
        new_session=new_sess,
        policy_id="general",
    )
    assert ocr_state == "verified"
    assert ocr_calls["n"] == 1, f"expected 1 OCR for shared SHA, got {ocr_calls['n']}"
    # One real render for the first unique SHA; a 1-ahead prefetch may render the next page
    # before the SHA cache is populated, then that future is cancelled on cache hit.
    assert 1 <= render_calls["n"] <= 2, f"expected 1-2 renders, got {render_calls['n']}"
    reused = sum(1 for p in old_pages + new_pages if p.get("ocrCacheReused"))
    assert reused == 5
    assert any("SCAN-1" in str(p.get("rawText") or "") for p in old_pages + new_pages)


def test_ocr_engine_preference_rapidocr_and_4c8g_auto_concurrency(monkeypatch) -> None:
    calls = {"rapid": 0, "paddle": 0}

    class _FakeRapid:
        def ocr(self, _img, cls=False):
            return []

    monkeypatch.setenv("OCR_ENGINE_PREFERENCE", "rapidocr")
    monkeypatch.setattr(ocr_qr_mod, "_OCR", None)
    monkeypatch.setattr(ocr_qr_mod, "_OCR_ERROR", "")
    monkeypatch.setattr(ocr_qr_mod, "OCR_METHOD", "paddleocr")
    monkeypatch.setattr(
        ocr_qr_mod,
        "_try_rapidocr_fallback",
        lambda: (calls.__setitem__("rapid", calls["rapid"] + 1) or _FakeRapid()),
    )
    engine = ocr_qr_mod._ocr_engine()
    assert isinstance(engine, _FakeRapid)
    assert calls["rapid"] == 1
    assert ocr_qr_mod.OCR_METHOD == "rapidocr_onnx"

    # Reset singleton for downstream tests
    monkeypatch.setattr(ocr_qr_mod, "_OCR", None)
    monkeypatch.setattr(ocr_qr_mod, "_OCR_ERROR", "")
    monkeypatch.setattr(ocr_qr_mod, "OCR_METHOD", "paddleocr")

    monkeypatch.delenv("COMPARE_MAX_CONCURRENCY", raising=False)
    assert _resolve_compare_max_slots(0, cpu_count=4, mem_gib=8.0) == 1
    assert _resolve_compare_max_slots(0, cpu_count=8, mem_gib=8.0) == 1
    assert _resolve_compare_max_slots(0, cpu_count=8, mem_gib=16.0) == 2
    assert _resolve_compare_max_slots(2, cpu_count=4, mem_gib=8.0) == 2
    assert Settings().compare_worker_rss_recycle_mb == 2048

