"""Performance audit parity, Fail-Closed safety, and 70-page algorithmic microbenchmark suite.

Runs under both `pytest` (with real dependencies) and stdlib `python3 -m unittest`
(injecting lightweight stubs ONLY for unavailable C-extension modules so pure-Python
logic parity and Fail-Closed guardrails can always be verified).
"""

from __future__ import annotations

import importlib
import sys
import time
import types
import unittest
from pathlib import Path
from typing import Any

_BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(_BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(_BACKEND_ROOT))


def _ensure_optional_stubs() -> None:
    """Install minimal module stubs ONLY when C-extension packages are absent."""
    from difflib import SequenceMatcher

    for mod_name in ("cv2", "numpy", "pymupdf"):
        try:
            importlib.import_module(mod_name)
        except Exception:
            stub = types.ModuleType(mod_name)
            if mod_name == "numpy":
                stub.ndarray = object  # type: ignore[attr-defined]
                stub.uint8 = int  # type: ignore[attr-defined]
                stub.float32 = float  # type: ignore[attr-defined]
                stub.float64 = float  # type: ignore[attr-defined]
                stub.array = lambda x, dtype=None: x  # type: ignore[attr-defined]
                stub.empty = lambda *a, **kw: []  # type: ignore[attr-defined]
            elif mod_name == "pymupdf":
                class _DummyRect:
                    def __init__(self, x0=0.0, y0=0.0, x1=0.0, y1=0.0):
                        self.x0, self.y0, self.x1, self.y1 = float(x0), float(y0), float(x1), float(y1)
                        self.width = max(0.0, self.x1 - self.x0)
                        self.height = max(0.0, self.y1 - self.y0)
                        self.is_empty = self.width <= 0 or self.height <= 0

                    def normalize(self):
                        return self

                stub.Document = object  # type: ignore[attr-defined]
                stub.Page = object  # type: ignore[attr-defined]
                stub.Matrix = object  # type: ignore[attr-defined]
                stub.Rect = _DummyRect  # type: ignore[attr-defined]
                stub.TEXTFLAGS_DICT = 0xFF  # type: ignore[attr-defined]
                stub.TEXT_PRESERVE_IMAGES = 0x01  # type: ignore[attr-defined]
            sys.modules[mod_name] = stub

    try:
        importlib.import_module("rapidfuzz")
    except Exception:
        rf = types.ModuleType("rapidfuzz")
        rf_dist = types.ModuleType("rapidfuzz.distance")
        rf_fuzz = types.ModuleType("rapidfuzz.fuzz")

        class _Lev:
            @staticmethod
            def normalized_similarity(a: str, b: str) -> float:
                if a == b:
                    return 1.0
                if not a or not b:
                    return 0.0
                return SequenceMatcher(None, a, b).ratio()

            @staticmethod
            def normalized_distance(a: str, b: str) -> float:
                return 1.0 - _Lev.normalized_similarity(a, b)

            @staticmethod
            def distance(a: str, b: str) -> int:
                return int(round(_Lev.normalized_distance(a, b) * max(len(a), len(b))))

        rf_dist.Levenshtein = _Lev  # type: ignore[attr-defined]
        rf_fuzz.ratio = lambda a, b: _Lev.normalized_similarity(a, b) * 100.0  # type: ignore[attr-defined]
        rf.distance = rf_dist  # type: ignore[attr-defined]
        rf.fuzz = rf_fuzz  # type: ignore[attr-defined]
        sys.modules["rapidfuzz"] = rf
        sys.modules["rapidfuzz.distance"] = rf_dist
        sys.modules["rapidfuzz.fuzz"] = rf_fuzz


_ensure_optional_stubs()

from rapidfuzz.distance import Levenshtein  # noqa: E402

from app.services.pdf_compare import extract as extract_mod  # noqa: E402
from app.services.pdf_compare import graphics as graphics_mod  # noqa: E402
from app.services.pdf_compare import objects as objects_mod  # noqa: E402
from app.services.pdf_compare import ocr_qr as ocr_qr_mod  # noqa: E402
from app.services.pdf_compare import reflow as reflow_mod  # noqa: E402
from app.services.pdf_compare import session as session_mod  # noqa: E402
from app.services.pdf_compare import tables as tables_mod  # noqa: E402
from app.services.pdf_compare import text_diff as text_diff_mod  # noqa: E402
from app.services.pdf_compare import vector_table as vector_table_mod  # noqa: E402
from app.services.pdf_compare import visual as visual_mod  # noqa: E402


def _make_healthy_native_page(page_no: int = 1) -> dict[str, Any]:
    text = "Policy No: 2026509234238988 Sum Insured: RMB 100,000.00"
    return {
        "pageNumber": page_no,
        "width": 595.0,
        "height": 842.0,
        "rotation": 0,
        "charCount": len(text),
        "textExtractable": True,
        "garbledNativeText": False,
        "needsOcr": False,
        "needsHybridOcr": False,
        "ocrBlocks": [],
        "images": [],
        "drawings": [],
        "tables": [],
        "blocks": [
            {
                "text": text,
                "bbox": [48.0, 92.0, 340.0, 108.0],
                "spans": [
                    {
                        "text": text,
                        "bbox": [48.0, 92.0, 340.0, 108.0],
                        "size": 11.0,
                    }
                ],
            }
        ],
    }


def _reference_full_dp_align(
    old_units: list[Any],
    new_units: list[Any],
    *,
    old_size: tuple[float, float] | None = None,
    new_size: tuple[float, float] | None = None,
    is_one_to_one: bool = False,
) -> list[tuple[str, int, int]]:
    """Unoptimized O(U1 * U2) reference implementation of text_diff._align for exact parity testing."""
    if not old_units and not new_units:
        return []
    old_meta = [text_diff_mod._extract_unit_fields(unit) for unit in old_units]
    new_meta = [text_diff_mod._extract_unit_fields(unit) for unit in new_units]
    old_footers = [text_diff_mod.is_page_footer(item[0]) for item in old_meta]
    new_footers = [text_diff_mod.is_page_footer(item[0]) for item in new_meta]

    rows = len(old_meta) + 1
    cols = len(new_meta) + 1
    score = [[0.0] * cols for _ in range(rows)]
    back = [[""] * cols for _ in range(rows)]
    for i in range(1, rows):
        score[i][0] = score[i - 1][0] - 0.6
        back[i][0] = "delete"
    for j in range(1, cols):
        score[0][j] = score[0][j - 1] - 0.6
        back[0][j] = "insert"
    for i in range(1, rows):
        ltxt, lnorm, lbox, _lf = old_meta[i - 1]
        for j in range(1, cols):
            rtxt, rnorm, rbox, _rf = new_meta[j - 1]
            if lnorm == rnorm:
                match_gain = 1.0
                diag_op = "match"
            elif old_footers[i - 1] != new_footers[j - 1]:
                match_gain = -1.35
                diag_op = "replace"
            else:
                dist = Levenshtein.normalized_distance(lnorm, rnorm)
                sim = 1.0 - dist
                short_len = min(len(lnorm), len(rnorm))
                long_len = max(len(lnorm), len(rnorm), 1)
                len_ratio = long_len / float(max(1, short_len))
                colocated = is_one_to_one and text_diff_mod._is_spatially_colocated(lbox, rbox, old_size, new_size)
                l_kv = text_diff_mod._extract_kv_label(ltxt)
                r_kv = text_diff_mod._extract_kv_label(rtxt)
                same_kv = bool(l_kv) and l_kv == r_kv
                if (colocated and len_ratio <= 4.0) or same_kv:
                    match_gain = max(-0.40, 0.15 + 0.45 * sim)
                else:
                    min_sim = 0.45 if short_len < 6 else 0.35
                    match_gain = -1.35 if sim < min_sim else (0.55 - dist)
                diag_op = "replace"
            candidates = [
                (score[i - 1][j - 1] + match_gain, diag_op),
                (score[i - 1][j] - 0.6, "delete"),
                (score[i][j - 1] - 0.6, "insert"),
            ]
            best_score, best_op = max(candidates, key=lambda x: x[0])
            score[i][j] = best_score
            back[i][j] = best_op

    ops: list[tuple[str, int, int]] = []
    i, j = len(old_meta), len(new_meta)
    while i > 0 or j > 0:
        op = back[i][j]
        if op in {"match", "replace"}:
            ops.append((op, i - 1, j - 1))
            i -= 1
            j -= 1
        elif op == "delete":
            ops.append(("delete", i - 1, -1))
            i -= 1
        else:
            ops.append(("insert", -1, j - 1))
            j -= 1
    ops.reverse()
    return ops


class TestPdfComparePerfAudit(unittest.TestCase):
    # ------------------------------------------------------------------
    # 1. Visual native_roi_fast Fail-Closed matrix
    # ------------------------------------------------------------------
    def test_healthy_native_pair_passes_and_escalates_fail_closed(self) -> None:
        old_p = _make_healthy_native_page(1)
        new_p = _make_healthy_native_page(1)

        ok, reason = visual_mod._is_healthy_native_pair(old_p, new_p, [])
        self.assertTrue(ok, reason)

        # Metadata-only diff must NOT force raster escalation
        ok_meta, _ = visual_mod._is_healthy_native_pair(old_p, new_p, [{"diffType": "metadata"}])
        self.assertTrue(ok_meta)

        # Red cancellation slash drawn over text MUST escalate
        slash_p = _make_healthy_native_page(1)
        slash_p["drawings"] = [
            {"bbox": [48.0, 92.0, 320.0, 108.0], "stroke": "0.9,0.05,0.05", "fill": "", "width": 2.5, "items": 1}
        ]
        ok_slash, reason_slash = visual_mod._is_healthy_native_pair(old_p, slash_p, [])
        self.assertFalse(ok_slash)
        self.assertIn("vector_over_text_occlusion", reason_slash)

        # Garbled CMap MUST escalate
        garbled_p = _make_healthy_native_page(1)
        garbled_p["garbledNativeText"] = True
        ok_g, reason_g = visual_mod._is_healthy_native_pair(old_p, garbled_p, [])
        self.assertFalse(ok_g)
        self.assertIn("garbled_native_text", reason_g)

        # OCR or hybrid OCR MUST escalate
        ocr_p = _make_healthy_native_page(1)
        ocr_p["needsHybridOcr"] = True
        ok_o, reason_o = visual_mod._is_healthy_native_pair(old_p, ocr_p, [])
        self.assertFalse(ok_o)
        self.assertIn("ocr_active", reason_o)

        # Large embedded image (>= 8% area) MUST escalate
        img_p = _make_healthy_native_page(1)
        img_p["images"] = [{"bbox": [40.0, 120.0, 340.0, 360.0], "sha256": "deadbeef"}]
        ok_img, reason_img = visual_mod._is_healthy_native_pair(old_p, img_p, [])
        self.assertFalse(ok_img)
        self.assertIn("large_embedded_image", reason_img)

        # Uncovered image box MUST escalate even if small
        small_img_p = _make_healthy_native_page(1)
        small_img_p["uncoveredImageBoxes"] = [[40.0, 20.0, 120.0, 44.0]]
        ok_simg, reason_simg = visual_mod._is_healthy_native_pair(old_p, small_img_p, [])
        self.assertFalse(ok_simg)
        self.assertIn("uncovered_or_deferred_image", reason_simg)

        # Uninspected image (missing sha256 or decodeFailed) MUST escalate
        bad_img_p = _make_healthy_native_page(1)
        bad_img_p["images"] = [{"bbox": [40.0, 20.0, 90.0, 44.0], "decodeFailed": True}]
        ok_bimg, reason_bimg = visual_mod._is_healthy_native_pair(old_p, bad_img_p, [])
        self.assertFalse(ok_bimg)
        self.assertIn("uninspected_image", reason_bimg)

        # Dense non-table vector graphics (>80) MUST escalate
        dense_p = _make_healthy_native_page(1)
        dense_p["drawings"] = [
            {"bbox": [10.0, 400.0 + i * 2.0, 50.0, 401.0 + i * 2.0], "stroke": "0,0,0", "fill": "", "width": 0.5, "items": 1}
            for i in range(85)
        ]
        ok_dense, reason_dense = visual_mod._is_healthy_native_pair(old_p, dense_p, [])
        self.assertFalse(ok_dense)
        self.assertIn("dense_non_table_vectors", reason_dense)

        # Graphic / QR / layout / signature structural diffs MUST escalate
        for diff_type in ("graphic", "qr", "layout", "page_structure", "digital_signature", "font_encoding_cmap", "ocg_layer"):
            ok_d, reason_d = visual_mod._is_healthy_native_pair(old_p, new_p, [{"diffType": diff_type}])
            self.assertFalse(ok_d)
            self.assertIn(diff_type, reason_d)

    # ------------------------------------------------------------------
    # 2. text_diff._align exact equivalence + 70-page microbenchmark
    # ------------------------------------------------------------------
    def test_text_diff_align_exact_equivalence_and_speedup(self) -> None:
        def _u(text: str, idx: int) -> dict[str, Any]:
            return {
                "text": text,
                "norm": text_diff_mod.normalize_text(text),
                "bbox": [48.0, 80.0 + idx * 14.0, 520.0, 92.0 + idx * 14.0],
                "pageWidth": 595.0,
                "pageHeight": 842.0,
            }

        base_lines = [f"第{i}条 保险责任与等待期约定：等待期为90日，基本保险金额为{i * 1000}.00元。" for i in range(1, 51)]
        cases = [
            (base_lines, list(base_lines)),
            (base_lines, base_lines[:24] + ["第25条 保险责任与等待期约定：等待期为180日，基本保险金额为25000.00元。"] + base_lines[25:]),
            (
                ["保单号：20260001", "基本保险金额：100,000.00元"] + base_lines[:20] + ["第 1 页 共 70 页"],
                ["保单号：20260001", "基本保险金额：100,010.00元", "新增特别约定：测试条款"] + base_lines[:18] + [base_lines[19], "第 1 页 共 70 页"],
            ),
            (base_lines[:15], ["变更开头条款A"] + base_lines[1:14] + ["变更结尾条款Z"]),
        ]
        for old_list, new_list in cases:
            ou = [_u(t, i) for i, t in enumerate(old_list)]
            nu = [_u(t, i) for i, t in enumerate(new_list)]
            expected = _reference_full_dp_align(ou, nu, old_size=(595.0, 842.0), new_size=(595.0, 842.0), is_one_to_one=True)
            actual = text_diff_mod._align(ou, nu, old_size=(595.0, 842.0), new_size=(595.0, 842.0), is_one_to_one=True)
            self.assertEqual(actual, expected)

        # 70-page microbenchmark (62 unchanged pages + 8 edited pages, 45 units/page)
        pages_old = [[_u(f"条款第{p}.{i}款：等待期90天，给付比例100.00%，年度保费{p * 100 + i}.00元。", i) for i in range(45)] for p in range(70)]
        pages_new = [list(pg) for pg in pages_old]
        for p in (0, 5, 14, 23, 35, 48, 59, 69):
            pages_new[p] = list(pages_old[p])
            pages_new[p][22] = _u(f"条款第{p}.22款：等待期180天，给付比例100.00%，年度保费{p * 100 + 99}.00元。", 22)

        t0 = time.perf_counter()
        ref_ops = [_reference_full_dp_align(o, n, is_one_to_one=True) for o, n in zip(pages_old, pages_new)]
        ref_ms = (time.perf_counter() - t0) * 1000.0

        t1 = time.perf_counter()
        opt_ops = [text_diff_mod._align(o, n, is_one_to_one=True) for o, n in zip(pages_old, pages_new)]
        opt_ms = (time.perf_counter() - t1) * 1000.0

        self.assertEqual(opt_ops, ref_ops)
        self.assertLess(opt_ms, ref_ms)
        print(f"\n[BENCH 70p text_diff._align] before={ref_ms:.1f}ms -> after={opt_ms:.1f}ms ({ref_ms / max(opt_ms, 0.01):.1f}x)")

    # ------------------------------------------------------------------
    # 3. graphics.py O(D) spatial index & _match_by_iou exact equivalence
    # ------------------------------------------------------------------
    def test_graphics_spatial_index_and_match_iou_equivalence(self) -> None:
        border_regions = [{"bbox": [48.0, 70.0, 540.0, 730.0]}]
        drawings: list[dict[str, Any]] = []
        for r in range(31):
            y = 70.0 + r * 22.0
            for c in range(5):
                x0 = 48.0 + c * 98.4
                x1 = x0 + 98.4
                drawings.append({
                    "bbox": [x0, y, x1, y + 0.5],
                    "type": "f",
                    "stroke": "",
                    "fill": "0.0,0.0,0.0",
                    "width": 0.5,
                    "items": 1,
                })
        for c in range(6):
            x = 48.0 + c * 98.4
            for r in range(30):
                y0 = 70.0 + r * 22.0
                drawings.append({
                    "bbox": [x, y0, x + 0.5, y0 + 22.0],
                    "type": "f",
                    "stroke": "",
                    "fill": "0.0,0.0,0.0",
                    "width": 0.5,
                    "items": 1,
                })
        red_seal = {
            "bbox": [420.0, 620.0, 490.0, 690.0],
            "type": "f",
            "stroke": "0.88,0.08,0.08",
            "fill": "0.88,0.08,0.08",
            "width": 1.2,
            "items": 12,
        }
        drawings.append(red_seal)

        t0 = time.perf_counter()
        ref_filtered = []
        for _ in range(15):
            ref_filtered = [
                item
                for item in drawings
                if not (
                    graphics_mod._inside_tables(item["bbox"], border_regions)
                    and graphics_mod._is_table_grid_line(item, tables=border_regions, all_drawings=drawings, thin_index=None)
                )
            ]
        ref_ms = (time.perf_counter() - t0) * 1000.0

        t1 = time.perf_counter()
        opt_filtered = []
        for _ in range(15):
            opt_filtered = graphics_mod._filter_non_table_drawings(drawings, border_regions)
        opt_ms = (time.perf_counter() - t1) * 1000.0

        self.assertEqual(opt_filtered, ref_filtered)
        self.assertEqual(len(opt_filtered), 1)
        self.assertEqual(opt_filtered[0], red_seal)
        self.assertLess(opt_ms, ref_ms)
        print(f"[BENCH 15p graphics._filter_non_table_drawings] before={ref_ms:.1f}ms -> after={opt_ms:.1f}ms ({ref_ms / max(opt_ms, 0.01):.1f}x)")

        left_items = [{"bbox": [10.0 + i * 3.0, 20.0 + i * 4.0, 30.0 + i * 3.0, 40.0 + i * 4.0]} for i in range(60)]
        right_items = list(left_items[:55]) + [{"bbox": [10.5 + i * 3.0, 20.5 + i * 4.0, 30.5 + i * 3.0, 40.5 + i * 4.0]} for i in range(55, 60)]
        pairs, ul, ur = graphics_mod._match_by_iou(left_items, right_items, old_size=(595.0, 842.0), new_size=(595.0, 842.0))
        self.assertEqual(len(pairs), 60)
        self.assertEqual(ul, [])
        self.assertEqual(ur, [])

    # ------------------------------------------------------------------
    # 4. vector_table.py axis bucketing & bisect exact equivalence
    # ------------------------------------------------------------------
    def test_vector_table_bucketing_and_band_bisect_equivalence(self) -> None:
        xs = [48.0 + c * 50.0 for c in range(11)]
        ys = [72.0 + r * 12.0 for r in range(61)]
        h_segs = [(y, xs[0], xs[-1]) for y in ys]
        v_segs = [(x, ys[0], ys[-1]) for x in xs]

        for val in (70.0, 72.0, 73.2, 78.0, 84.0, 400.5, 791.5, 793.0, 820.0):
            expected = -1
            for r in range(len(ys) - 1):
                if ys[r] - 1.5 <= val <= ys[r + 1] + 1.5:
                    expected = r
                    break
            self.assertEqual(vector_table_mod._find_band_index(ys, val, tol=1.5), expected)

        t0 = time.perf_counter()
        ref_edges = 0
        for _ in range(15):
            for r in range(len(ys) - 1):
                for c in range(len(xs) - 1):
                    if vector_table_mod._has_h_edge(h_segs, ys[r], xs[c], xs[c + 1]):
                        ref_edges += 1
                    if vector_table_mod._has_v_edge(v_segs, xs[c], ys[r], ys[r + 1]):
                        ref_edges += 1
        ref_ms = (time.perf_counter() - t0) * 1000.0

        t1 = time.perf_counter()
        opt_edges = 0
        for _ in range(15):
            hb = vector_table_mod._bucket_segments_by_axis(h_segs, ys)
            vb = vector_table_mod._bucket_segments_by_axis(v_segs, xs)
            for r in range(len(ys) - 1):
                for c in range(len(xs) - 1):
                    if vector_table_mod._has_h_edge(hb[r], ys[r], xs[c], xs[c + 1]):
                        opt_edges += 1
                    if vector_table_mod._has_v_edge(vb[c], xs[c], ys[r], ys[r + 1]):
                        opt_edges += 1
        opt_ms = (time.perf_counter() - t1) * 1000.0

        self.assertEqual(opt_edges, ref_edges)
        self.assertLess(opt_ms, ref_ms)
        print(f"[BENCH 15p vector_table 60x10 edge grid] before={ref_ms:.1f}ms -> after={opt_ms:.1f}ms ({ref_ms / max(opt_ms, 0.01):.1f}x)")

    # ------------------------------------------------------------------
    # 5. tables._has_grid_drawings rejects non-intersecting page chrome
    # ------------------------------------------------------------------
    def test_tables_has_grid_drawings_rejects_prose_chrome_accepts_real_grid(self) -> None:
        prose_chrome = [
            {"bbox": [48.0, 52.0, 540.0, 52.5]},
            {"bbox": [48.0, 56.0, 540.0, 56.5]},
            {"bbox": [48.0, 790.0, 540.0, 790.5]},
            {"bbox": [24.0, 120.0, 24.5, 680.0]},
            {"bbox": [570.0, 120.0, 570.5, 680.0]},
        ]
        self.assertFalse(tables_mod._has_grid_drawings(prose_chrome))

        real_grid = [
            {"bbox": [48.0, 100.0, 540.0, 100.5]},
            {"bbox": [48.0, 130.0, 540.0, 130.5]},
            {"bbox": [48.0, 160.0, 540.0, 160.5]},
            {"bbox": [48.0, 100.0, 48.5, 160.5]},
            {"bbox": [540.0, 100.0, 540.5, 160.5]},
        ]
        self.assertTrue(tables_mod._has_grid_drawings(real_grid))

    # ------------------------------------------------------------------
    # 6. ocr_qr clean full-page scan SHA256 cache & Fail-Closed guards
    # ------------------------------------------------------------------
    def test_ocr_clean_full_page_image_guard_and_sha_cache(self) -> None:
        clean_scan = {
            "width": 595.0,
            "height": 842.0,
            "rotation": 0,
            "garbledNativeText": False,
            "blocks": [],
            "drawings": [],
            "images": [{"bbox": [0.0, 0.0, 595.0, 842.0], "sha256": "abc123", "width": 1200, "height": 1700}],
        }
        self.assertIsNotNone(ocr_qr_mod._match_clean_full_page_image(clean_scan))

        for mut_name, mutator in (
            ("garbledNativeText", lambda p: p.update({"garbledNativeText": True})),
            ("nativeBlocks", lambda p: p.update({"blocks": [{"text": "hello"}]})),
            ("multiImage", lambda p: p["images"].append({"bbox": [10, 10, 80, 80], "sha256": "def"})),
            ("smallImage", lambda p: p["images"][0].update({"bbox": [100.0, 100.0, 300.0, 300.0]})),
            ("vectorOverlay", lambda p: p.update({"drawings": [{"bbox": [40.0, 40.0, 200.0, 200.0]}]})),
        ):
            bad = {
                **clean_scan,
                "images": [dict(clean_scan["images"][0])],
                "drawings": [],
                "blocks": [],
            }
            mutator(bad)
            self.assertIsNone(ocr_qr_mod._match_clean_full_page_image(bad), f"Expected reject for {mut_name}")

        # End-to-end SHA256 cache hit test: 2 identical scanned pages -> render & OCR called ONLY ONCE
        render_calls = 0
        ocr_calls = 0

        class _StubSession:
            doc = object()

            def render_page(self, page_no: int, dpi: int, **kwargs: Any) -> Any:
                nonlocal render_calls
                render_calls += 1
                return "FAKE_BGR_IMAGE"

            def close(self) -> None:
                pass

        orig_fill = ocr_qr_mod._fill_ocr
        orig_qr = ocr_qr_mod._decode_qr
        orig_downscale = ocr_qr_mod._downscale_for_qr
        try:
            def _fake_fill(
                page: dict[str, Any],
                image: Any,
                *,
                hybrid: bool = False,
                ocr_cache: Any = None,
                rec_crop_cache: Any = None,
            ) -> None:
                nonlocal ocr_calls
                ocr_calls += 1
                units = [{"text": "扫描保单号20260001", "norm": "扫描保单号20260001", "bbox": [10.0, 20.0, 200.0, 40.0], "confidence": 0.96}]
                ocr_qr_mod._apply_full_ocr_units(page, units, [])

            ocr_qr_mod._fill_ocr = _fake_fill  # type: ignore[assignment]
            ocr_qr_mod._downscale_for_qr = lambda img, dpi: (img, dpi)  # type: ignore[assignment]
            ocr_qr_mod._decode_qr = lambda img, **kw: []  # type: ignore[assignment]

            old_scan_page = {
                "pageNumber": 1,
                "width": 595.0,
                "height": 842.0,
                "rotation": 0,
                "needsOcr": True,
                "needsHybridOcr": False,
                "garbledNativeText": False,
                "textExtractable": False,
                "blocks": [],
                "drawings": [],
                "images": [{"bbox": [0.0, 0.0, 595.0, 842.0], "sha256": "same_scan_sha", "width": 1200, "height": 1700}],
            }
            new_scan_page = {
                **old_scan_page,
                "images": [dict(old_scan_page["images"][0])],
                "blocks": [],
                "drawings": [],
            }
            _, ocr_state, _ = ocr_qr_mod.apply_ocr_and_qr(
                b"%PDF-old",
                b"%PDF-new",
                [old_scan_page],
                [new_scan_page],
                old_session=_StubSession(),
                new_session=_StubSession(),
            )
            self.assertEqual(ocr_state, "verified")
            self.assertEqual(render_calls, 1)
            self.assertEqual(ocr_calls, 1)
            self.assertEqual(old_scan_page["ocrBlocks"], new_scan_page["ocrBlocks"])
            self.assertEqual(old_scan_page["normText"], new_scan_page["normText"])
        finally:
            ocr_qr_mod._fill_ocr = orig_fill  # type: ignore[assignment]
            ocr_qr_mod._decode_qr = orig_qr  # type: ignore[assignment]
            ocr_qr_mod._downscale_for_qr = orig_downscale  # type: ignore[assignment]

    # ------------------------------------------------------------------
    # 7. objects._collect_signatures Fail-Closed precheck
    # ------------------------------------------------------------------
    def test_objects_collect_signatures_fail_closed_precheck(self) -> None:
        class _FakeDoc:
            page_count = 0

            def __init__(self, xrefs: dict[int, dict[str, tuple[str, str]]]):
                self._xrefs = xrefs
                self.ft_calls = 0
                self.type_calls = 0

            def pdf_catalog(self) -> int:
                return 0

            def xref_length(self) -> int:
                return len(self._xrefs) + 1

            def xref_is_stream(self, xr: int) -> bool:
                return False

            def xref_get_key(self, xr: int, key: str) -> tuple[str, str]:
                if key == "Type":
                    self.type_calls += 1
                elif key == "FT":
                    self.ft_calls += 1
                return self._xrefs.get(xr, {}).get(key, ("null", "null"))

        # Case A: Neither /Sig nor /ObjStm in raw bytes -> 0 xref lookups!
        doc_a = _FakeDoc({1: {"Type": ("name", "/Page")}, 2: {"Type": ("name", "/Font")}})
        res_a = objects_mod._collect_signatures(doc_a, b"%PDF-1.4\n1 0 obj << /Type /Page >> endobj\n")
        self.assertEqual(res_a["count"], 0)
        self.assertEqual(doc_a.type_calls, 0)
        self.assertEqual(doc_a.ft_calls, 0)

        # Case B: /ObjStm present -> MUST scan xrefs, but skips redundant FT lookup on /Page /Font /XObject
        doc_b = _FakeDoc({
            1: {"Type": ("name", "/Page")},
            2: {"Type": ("name", "/Font")},
            3: {"Type": ("name", "/XObject")},
            4: {"Type": ("name", "/Annot"), "FT": ("name", "/Tx")},
        })
        res_b = objects_mod._collect_signatures(doc_b, b"%PDF-1.5\n<< /Type /ObjStm >>\n")
        self.assertEqual(res_b["count"], 0)
        self.assertEqual(doc_b.type_calls, 4)
        self.assertEqual(doc_b.ft_calls, 1)

    # ------------------------------------------------------------------
    # 8. Round-2: DocumentSession compressed PNG render cache & LRU eviction
    # ------------------------------------------------------------------
    def test_session_compressed_render_cache_and_eviction(self) -> None:
        class _FakeArr:
            def __init__(self, h: int, w: int, tag: bytes):
                self.shape = (h, w, 3)
                self.size = h * w * 3
                self.nbytes = len(tag)
                self._tag = tag

            def tobytes(self) -> bytes:
                return self._tag

            def copy(self) -> "_FakeArr":
                return _FakeArr(self.shape[0], self.shape[1], self._tag)

        orig_imencode = getattr(session_mod.cv2, "imencode", None)
        orig_imdecode = getattr(session_mod.cv2, "imdecode", None)
        orig_resize = getattr(session_mod.cv2, "resize", None)
        orig_imread_color = getattr(session_mod.cv2, "IMREAD_COLOR", None)
        orig_inter_area = getattr(session_mod.cv2, "INTER_AREA", None)
        orig_frombuffer = getattr(session_mod.np, "frombuffer", None)

        resize_calls: list[tuple[int, int]] = []
        try:
            session_mod.cv2.IMREAD_COLOR = 1  # type: ignore[attr-defined]
            session_mod.cv2.INTER_AREA = 3  # type: ignore[attr-defined]
            session_mod.cv2.resize = lambda arr, dsize, interpolation=None: (  # type: ignore[attr-defined]
                resize_calls.append(dsize) or _FakeArr(dsize[1], dsize[0], arr._tag)
            )
            session_mod.cv2.imencode = lambda ext, arr, params=None: (True, arr)  # type: ignore[attr-defined]
            session_mod.cv2.imdecode = lambda buf, flags=1: _FakeArr(150, 100, bytes(buf))  # type: ignore[attr-defined]
            session_mod.np.frombuffer = lambda b, dtype=None: b  # type: ignore[attr-defined]

            sess = session_mod.DocumentSession(b"%PDF-1.4", max_compressed_bytes=120)
            raster_calls = 0

            def _fake_raster(pno: int, dpi: int) -> Any:
                nonlocal raster_calls
                raster_calls += 1
                return _FakeArr(dpi, dpi, f"rast-{pno}-{dpi}".encode())

            sess._rasterize_bgr = _fake_raster  # type: ignore[method-assign]

            img_200 = _FakeArr(200, 140, b"A" * 50)
            self.assertTrue(sess.store_downscaled_render(1, img_200, 200, 150))
            self.assertEqual(sess._compressed_bytes, 50)

            # Exact 150 DPI hit -> 0 rasterize calls
            got_150 = sess.render_page(1, 150, cache=False, copy=False)
            self.assertEqual(got_150._tag, b"A" * 50)
            self.assertEqual(raster_calls, 0)
            self.assertEqual(sess.cache_hits, 1)

            # Lower 96 DPI hit -> decoded from 150 DPI and downscaled -> 0 rasterize calls
            got_96 = sess.render_page(1, 96, cache=False, copy=False)
            self.assertEqual(got_96.shape[:2], (96, 64))
            self.assertEqual(raster_calls, 0)
            self.assertEqual(sess.cache_hits, 2)

            # LRU eviction when byte cap (120B) exceeded
            self.assertTrue(sess.store_downscaled_render(2, _FakeArr(200, 140, b"B" * 50), 200, 150))
            self.assertTrue(sess.store_downscaled_render(3, _FakeArr(200, 140, b"C" * 50), 200, 150))
            self.assertLessEqual(sess._compressed_bytes, 120)
            self.assertNotIn((1, 150, "pymupdf"), sess._compressed_renders)
            self.assertIn((2, 150, "pymupdf"), sess._compressed_renders)
            self.assertIn((3, 150, "pymupdf"), sess._compressed_renders)

            # Explicit page release frees bytes immediately
            sess.release_compressed_page(2)
            self.assertNotIn((2, 150, "pymupdf"), sess._compressed_renders)
            self.assertEqual(sess._compressed_bytes, 50)

            sess.close()
            self.assertEqual(sess._compressed_bytes, 0)
            self.assertEqual(len(sess._compressed_renders), 0)
        finally:
            for obj, attr, val in (
                (session_mod.cv2, "imencode", orig_imencode),
                (session_mod.cv2, "imdecode", orig_imdecode),
                (session_mod.cv2, "resize", orig_resize),
                (session_mod.cv2, "IMREAD_COLOR", orig_imread_color),
                (session_mod.cv2, "INTER_AREA", orig_inter_area),
                (session_mod.np, "frombuffer", orig_frombuffer),
            ):
                if val is None and hasattr(obj, attr):
                    delattr(obj, attr)
                elif val is not None:
                    setattr(obj, attr, val)

    # ------------------------------------------------------------------
    # 9. Round-2: extract._page_visual_hash skips 72 DPI render on hybrid-OCR pages
    # ------------------------------------------------------------------
    def test_extract_page_visual_hash_hybrid_ocr_reuse(self) -> None:
        class _CountingSession:
            def __init__(self) -> None:
                self.dhash_calls = 0

            def render_dhash(self, pno: int, dpi: int = 72) -> str:
                self.dhash_calls += 1
                return "rendered72dhash00"

        images = [
            # Repeated giant watermark (MUST be ignored because xref=2 is in repeated_bg_xrefs)
            {"xref": 2, "bbox": [0.0, 0.0, 708.0, 498.0], "dhash": "watermark_hash_00", "maskOnly": False},
            # Dominant CCITT clause body image covering ~88% of page
            {"xref": 55, "bbox": [20.0, 15.0, 680.0, 480.0], "dhash": "body_ccitt_hash1", "maskOnly": False},
        ]
        sess = _CountingSession()
        # Hybrid-OCR page with 10 sidebar chars -> MUST reuse body image dHash with 0 render_dhash calls!
        h_hybrid = extract_mod._page_visual_hash(
            16,
            images,
            708.0,
            498.0,
            sess,
            text_extractable=True,
            needs_hybrid_ocr=True,
            char_count=10,
            repeated_bg_xrefs={2},
        )
        self.assertEqual(h_hybrid, "body_ccitt_hash1")
        self.assertEqual(sess.dhash_calls, 0)

        # Page with substantial native text (>= 60 chars) MUST still render_dhash so native text affects fingerprint
        h_dense = extract_mod._page_visual_hash(
            16,
            images,
            708.0,
            498.0,
            sess,
            text_extractable=True,
            needs_hybrid_ocr=True,
            char_count=120,
            repeated_bg_xrefs={2},
        )
        self.assertEqual(h_dense, "rendered72dhash00")
        self.assertEqual(sess.dhash_calls, 1)

    # ------------------------------------------------------------------
    # 10. Round-2: OCR 4-bucket layout & exact-pixel rec_crop_cache parity
    # ------------------------------------------------------------------
    def test_ocr_rec_buckets_and_crop_cache_parity(self) -> None:
        self.assertEqual(ocr_qr_mod._OCR_REC_BUCKETS, (4.0, 8.0, 16.0, 24.0))

        class _Crop(bytearray):
            def __init__(self, tag: bytes, h: int = 48, w: int = 192) -> None:
                super().__init__(tag.ljust(h * w, b"\x00")[: h * w])
                self.shape = (h, w, 3)
                self.size = h * w * 3
                self.ndim = 3

        class _Box:
            def __init__(self, y: float, x: float, tag: bytes):
                self._y = y
                self._x = x
                self._tag = tag

            def astype(self, _dt: Any) -> "_Box":
                return self

            def __getitem__(self, key: Any) -> list[float]:
                return [self._y] if key == (slice(None), 1) else [self._x]

        rec_invocations = 0
        rec_real_crops = 0

        class _FakeEngine:
            def text_detector(self, image: Any) -> tuple[list[_Box], float]:
                return image, 0.0

            def text_recognizer(self, batch: list[Any]) -> tuple[list[tuple[str, float]], float]:
                nonlocal rec_invocations, rec_real_crops
                rec_invocations += 1
                out: list[tuple[str, float]] = []
                for item in batch:
                    if isinstance(item, _Crop):
                        rec_real_crops += 1
                        txt = bytes(item).split(b"\x00", 1)[0].decode("utf-8")
                        out.append((txt, 0.98))
                    else:
                        out.append(("", 0.0))
                return out, 0.0

        # Stub paddleocr.tools.infer.utility.get_rotate_crop_image + numpy helpers
        fake_util = types.ModuleType("paddleocr.tools.infer.utility")
        fake_util.get_rotate_crop_image = lambda _img, box: _Crop(box._tag)  # type: ignore[attr-defined]
        fake_paddle_mods = {
            "paddleocr": types.ModuleType("paddleocr"),
            "paddleocr.tools": types.ModuleType("paddleocr.tools"),
            "paddleocr.tools.infer": types.ModuleType("paddleocr.tools.infer"),
            "paddleocr.tools.infer.utility": fake_util,
        }
        orig_mods = {k: sys.modules.get(k) for k in fake_paddle_mods}
        orig_split = ocr_qr_mod._split_wide_crop
        orig_norm = ocr_qr_mod._normalize_rec_crop
        orig_min = getattr(ocr_qr_mod.np, "min", None)
        orig_ascontig = getattr(ocr_qr_mod.np, "ascontiguousarray", None)
        orig_full = getattr(ocr_qr_mod.np, "full", None)
        try:
            sys.modules.update(fake_paddle_mods)
            ocr_qr_mod._split_wide_crop = lambda crop, max_wh=24.0: [crop]  # type: ignore[assignment]
            ocr_qr_mod._normalize_rec_crop = lambda crop: (4.0, crop)  # type: ignore[assignment]
            ocr_qr_mod.np.min = lambda arr: min(arr)  # type: ignore[attr-defined]
            ocr_qr_mod.np.ascontiguousarray = lambda arr: arr  # type: ignore[attr-defined]
            ocr_qr_mod.np.full = lambda shape, val, dtype=None: "DUMMY"  # type: ignore[attr-defined]

            eng = _FakeEngine()
            page1 = [_Box(10.0, 10.0, b"SIP UAT Only"), _Box(30.0, 10.0, b"clause-A"), _Box(50.0, 10.0, b"header-1")]
            page2 = [_Box(10.0, 10.0, b"SIP UAT Only"), _Box(30.0, 10.0, b"clause-B"), _Box(50.0, 10.0, b"header-1")]

            # Uncached reference
            ref1 = ocr_qr_mod._run_bucketed_ocr(eng, page1, rec_crop_cache=None)
            ref2 = ocr_qr_mod._run_bucketed_ocr(eng, page2, rec_crop_cache=None)
            self.assertEqual(rec_real_crops, 6)

            # With rec_crop_cache: page2 only runs recognizer on 1 unique crop ("clause-B"), saving 2 crops!
            rec_invocations = 0
            rec_real_crops = 0
            cache: dict[tuple[float, int, int, str], tuple[str, float]] = {}
            opt1 = ocr_qr_mod._run_bucketed_ocr(eng, page1, rec_crop_cache=cache)
            opt2 = ocr_qr_mod._run_bucketed_ocr(eng, page2, rec_crop_cache=cache)
            self.assertEqual(rec_real_crops, 4)
            self.assertEqual([r[1] for r in opt1 or []], [r[1] for r in ref1 or []])
            self.assertEqual([r[1] for r in opt2 or []], [r[1] for r in ref2 or []])
        finally:
            ocr_qr_mod._split_wide_crop = orig_split  # type: ignore[assignment]
            ocr_qr_mod._normalize_rec_crop = orig_norm  # type: ignore[assignment]
            for attr, val in (("min", orig_min), ("ascontiguousarray", orig_ascontig), ("full", orig_full)):
                if val is None and hasattr(ocr_qr_mod.np, attr):
                    delattr(ocr_qr_mod.np, attr)
                elif val is not None:
                    setattr(ocr_qr_mod.np, attr, val)
            for k, old_m in orig_mods.items():
                if old_m is None:
                    sys.modules.pop(k, None)
                else:
                    sys.modules[k] = old_m

    # ------------------------------------------------------------------
    # 11. Round-2: reflow.py bisect inversions, overlap cache & relocation parity
    # ------------------------------------------------------------------
    def test_reflow_inversions_and_relocation_parity(self) -> None:
        anchors = [(0, 0), (4, 5), (9, 10), (15, 16), (22, 24)]
        ops = [("match", ao, an) for ao, an in anchors] + [("delete", 2, -1), ("insert", -1, 12)]
        relocated_pairs = [
            (2, 12),   # idx 0: crosses (4, 5) and (9, 10) -> inverted!
            (6, 7),    # idx 1: between (4,5) and (9,10) -> NOT inverted
            (18, 3),   # idx 2: crosses (4,5), (9,10), (15,16) -> inverted!
            (25, 28),  # idx 3: after all anchors -> NOT inverted
            (1, 2),    # idx 4: before (4,5) -> NOT inverted
        ]
        matched_del_ins = [
            (idx, oi, idx, ni, ("replace", oi, ni))
            for idx, (oi, ni) in enumerate(relocated_pairs)
        ]
        # Reference brute-force O(R * A)
        ref_inv = {
            idx
            for idx, (oi, ni) in enumerate(relocated_pairs)
            if any((oi < ao and ni > an) or (oi > ao and ni < an) for ao, an in anchors)
        }
        self.assertEqual(reflow_mod._find_order_inversions(matched_del_ins, ops), ref_inv)

        # Verify diff_reflow_window preserves critical numeric changes even under reflow relocation
        def _mk_page(pno: int, lines: list[str]) -> dict[str, Any]:
            blocks = [
                {
                    "text": line,
                    "norm": text_diff_mod.normalize_text(line),
                    "bbox": [48.0, 80.0 + idx * 18.0, 500.0, 94.0 + idx * 18.0],
                    "spans": [{"text": line, "bbox": [48.0, 80.0 + idx * 18.0, 500.0, 94.0 + idx * 18.0], "size": 10.5}],
                    "clauses": [{"text": line, "norm": text_diff_mod.normalize_text(line), "bbox": [48.0, 80.0 + idx * 18.0, 500.0, 94.0 + idx * 18.0]}],
                }
                for idx, line in enumerate(lines)
            ]
            raw = "\n".join(lines)
            return {
                "pageNumber": pno,
                "width": 595.0,
                "height": 842.0,
                "blocks": blocks,
                "tables": [],
                "rawText": raw,
                "normText": text_diff_mod.normalize_text(raw),
            }

        old_p1 = _mk_page(1, ["第一条 保险合同构成与生效条件。", "第二条 等待期为90日，自合同生效日起算。", "第三条 基本保险金额约定条款。"])
        old_p2 = _mk_page(2, ["第四条 保险费交纳与宽限期条款。", "第五条 责任免除事项详见条款正文。"])
        # Relocate 第三条 onto page 2 AND mutate 等待期 90日 -> 180日 (MUST NOT be washed away!)
        new_p1 = _mk_page(1, ["第一条 保险合同构成与生效条件。", "第二条 等待期为180日，自合同生效日起算。"])
        new_p2 = _mk_page(2, ["第三条 基本保险金额约定条款。", "第四条 保险费交纳与宽限期条款。", "第五条 责任免除事项详见条款正文。"])

        diffs, _audit = reflow_mod.diff_reflow_window(
            {1: old_p1, 2: old_p2},
            {1: new_p1, 2: new_p2},
            {"oldPages": [1, 2], "newPages": [1, 2], "reason": "test_reflow"},
        )
        numeric_diffs = [d for d in diffs if "90" in str(d.get("oldText")) or "180" in str(d.get("newText"))]
        self.assertTrue(numeric_diffs, "Waiting-period 90->180 change MUST be emitted in reflow diff")

    # ------------------------------------------------------------------
    # 12. Round-2: verify_ocr_diffs_visually chunked parallel execution parity
    # ------------------------------------------------------------------
    def test_verify_ocr_diffs_visually_chunk_parallel_parity(self) -> None:
        import threading

        class _Img:
            shape = (842, 595, 3)
            size = 842 * 595 * 3

        main_tid = threading.get_ident()
        render_tids: list[int] = []

        class _StubSession:
            def render_page(self, pno: int, dpi: int, **kw: Any) -> _Img:
                render_tids.append(threading.get_ident())
                return _Img()

        pages = [
            {
                "pageNumber": p,
                "width": 595.0,
                "height": 842.0,
                "ocrBlocks": [{"text": f"p{p}"}],
                "textExtractable": True,
            }
            for p in range(1, 6)
        ]
        pairs = [{"oldPage": p, "newPage": p, "relation": "one_to_one", "confident": True} for p in range(1, 6)]
        diffs = [
            {
                "diffType": "text",
                "oldPage": p,
                "newPage": p,
                "oldText": f"条款{p}",
                "newText": f"条款{p}改",
                "oldBBoxPdf": {"x0": 40, "y0": 100, "x1": 240, "y1": 130},
                "newBBoxPdf": {"x0": 40, "y0": 100, "x1": 240, "y1": 130},
                "evidence": {"hasOcrSource": True, "oldSource": "ocr", "newSource": "ocr"},
            }
            for p in range(1, 6)
        ]

        orig_align = visual_mod._align_page_pair_for_ocr
        orig_cmp = visual_mod._compare_visual_region_tiled
        try:
            visual_mod._align_page_pair_for_ocr = lambda l, r, osz, nsz, **kw: (r, None, False)  # type: ignore[assignment]
            # Suppress odd pages, keep even pages
            visual_mod._compare_visual_region_tiled = lambda s, t, box, **kw: (  # type: ignore[assignment]
                (True, {"blurNcc": 0.99}) if kw.get("strict_critical_tokens") is False else (False, {"blurNcc": 0.4})
            )
            # Mark page 2 & 4 with numeric difference so strict_critical_tokens=True -> kept
            diffs[1]["oldText"], diffs[1]["newText"] = "等待期90日", "等待期180日"
            diffs[3]["oldText"], diffs[3]["newText"] = "保额1000元", "保额2000元"

            sup_out: list[dict[str, Any]] = []
            kept = visual_mod.verify_ocr_diffs_visually(
                diffs,
                pages,
                pages,
                pairs,
                old_session=_StubSession(),
                new_session=_StubSession(),
                suppressed_out=sup_out,
            )
            self.assertEqual([d["oldPage"] for d in kept], [2, 4])
            self.assertEqual([s["oldPage"] for s in sup_out], [1, 3, 5])
            # Every render_page MUST happen on the main thread (PyMuPDF thread-safety invariant)
            self.assertTrue(all(tid == main_tid for tid in render_tids))
            self.assertTrue(all(d["evidence"].get("visualPatchVerified") for d in kept))
        finally:
            visual_mod._align_page_pair_for_ocr = orig_align  # type: ignore[assignment]
            visual_mod._compare_visual_region_tiled = orig_cmp  # type: ignore[assignment]


if __name__ == "__main__":
    unittest.main(verbosity=2)
