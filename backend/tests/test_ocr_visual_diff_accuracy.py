"""Regression tests for OCR noise filtering, visual pixel cross-verification,
maskOnly image-mask suppression, shift-tolerant perceptual image diff, OCR
paragraph/clause structuring, and vertical margin sidebar ribbon detection.

Runs with pure Python 3 stdlib (no native pymupdf/cv2/numpy binary required)
using lightweight in-memory array & OpenCV shims so CI and sandbox environments
can verify all logic deterministically.
"""
from __future__ import annotations

import importlib.util
import math
import sys
import types
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
PDF_COMPARE_DIR = ROOT / "app" / "services" / "pdf_compare"


# ---------------------------------------------------------------------------
# Lightweight pure-Python numpy & cv2 shims (used ONLY when real packages are
# absent in the test container). Supports 2D/3D numeric arrays, slicing,
# absdiff, GaussianBlur (separable box/binomial approx), matchTemplate
# (TM_CCOEFF_NORMED), minMaxLoc, cvtColor, and resize.
# ---------------------------------------------------------------------------
class _FakeArray:
    """Minimal 2D/3D numeric array supporting slicing and arithmetic for unit tests."""

    def __init__(self, data: Any, dtype: Any = float) -> None:
        self._data = data
        self.dtype = dtype
        if isinstance(data, list) and data and isinstance(data[0], list):
            if data[0] and isinstance(data[0][0], list):
                self.shape = (len(data), len(data[0]), len(data[0][0]))
                self.ndim = 3
            else:
                self.shape = (len(data), len(data[0]))
                self.ndim = 2
        elif isinstance(data, list):
            self.shape = (len(data),)
            self.ndim = 1
        else:
            self.shape = ()
            self.ndim = 0
        size = 1
        for dim in self.shape:
            size *= dim
        self.size = size

    def _flat(self) -> list[float]:
        out: list[float] = []

        def _walk(node: Any) -> None:
            if isinstance(node, list):
                for item in node:
                    _walk(item)
            else:
                out.append(float(node))

        _walk(self._data)
        return out

    def astype(self, dtype: Any) -> "_FakeArray":
        def _conv(node: Any) -> Any:
            if isinstance(node, list):
                return [_conv(x) for x in node]
            return int(round(node)) if dtype is int else float(node)

        return _FakeArray(_conv(self._data), dtype=dtype)

    def copy(self) -> "_FakeArray":
        def _cp(node: Any) -> Any:
            if isinstance(node, list):
                return [_cp(x) for x in node]
            return node

        return _FakeArray(_cp(self._data), dtype=self.dtype)

    def __getitem__(self, key: Any) -> Any:
        if isinstance(key, tuple):
            r_key, c_key = key[0], key[1]
            rows = self._data[r_key]
            if isinstance(r_key, slice):
                sliced = [row[c_key] for row in rows]
                return _FakeArray(sliced, dtype=self.dtype)
            val = rows[c_key]
            return _FakeArray(val, dtype=self.dtype) if isinstance(val, list) else val
        val = self._data[key]
        return _FakeArray(val, dtype=self.dtype) if isinstance(val, list) else val

    def __setitem__(self, key: Any, value: Any) -> None:
        if isinstance(key, tuple):
            r_key, c_key = key[0], key[1]
            if isinstance(r_key, slice) and isinstance(c_key, slice):
                r_idx = range(*r_key.indices(self.shape[0]))
                c_idx = range(*c_key.indices(self.shape[1]))
                for ri, r in enumerate(r_idx):
                    for ci, c in enumerate(c_idx):
                        v = value._data[ri][ci] if isinstance(value, _FakeArray) else value
                        self._data[r][c] = list(v) if isinstance(v, list) else v
                return
            self._data[r_key][c_key] = value
            return
        self._data[key] = value

    def _binop(self, other: Any, fn: Any) -> "_FakeArray":
        def _apply(a: Any, b: Any) -> Any:
            if isinstance(a, list):
                if isinstance(b, list):
                    return [_apply(x, y) for x, y in zip(a, b)]
                return [_apply(x, b) for x in a]
            return fn(float(a), float(b))

        b_val = other._data if isinstance(other, _FakeArray) else other
        return _FakeArray(_apply(self._data, b_val), dtype=float)

    def __sub__(self, other: Any) -> "_FakeArray":
        return self._binop(other, lambda a, b: a - b)

    def __add__(self, other: Any) -> "_FakeArray":
        return self._binop(other, lambda a, b: a + b)

    def __mul__(self, other: Any) -> "_FakeArray":
        return self._binop(other, lambda a, b: a * b)

    def __rmul__(self, other: Any) -> "_FakeArray":
        return self._binop(other, lambda a, b: b * a)

    def __truediv__(self, other: Any) -> "_FakeArray":
        return self._binop(other, lambda a, b: a / b)

    def __ge__(self, other: Any) -> "_FakeArray":
        return self._binop(other, lambda a, b: 1 if a >= b else 0)

    def __gt__(self, other: Any) -> "_FakeArray":
        return self._binop(other, lambda a, b: 1 if a > b else 0)


def _install_shims_if_needed() -> None:
    if "rapidfuzz" not in sys.modules:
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
                la, lb = len(a), len(b)
                dp = list(range(lb + 1))
                for i in range(1, la + 1):
                    prev = dp[0]
                    dp[0] = i
                    for j in range(1, lb + 1):
                        tmp = dp[j]
                        dp[j] = prev if a[i - 1] == b[j - 1] else 1 + min(prev, dp[j], dp[j - 1])
                        prev = tmp
                return 1.0 - dp[lb] / float(max(la, lb))

        rf_dist.Levenshtein = _Lev  # type: ignore[attr-defined]
        rf_fuzz.ratio = lambda a, b: _Lev.normalized_similarity(a, b) * 100.0  # type: ignore[attr-defined]
        rf.distance = rf_dist  # type: ignore[attr-defined]
        rf.fuzz = rf_fuzz  # type: ignore[attr-defined]
        sys.modules["rapidfuzz"] = rf
        sys.modules["rapidfuzz.distance"] = rf_dist
        sys.modules["rapidfuzz.fuzz"] = rf_fuzz

    try:
        import numpy  # noqa: F401
        import cv2  # noqa: F401
        import pymupdf  # noqa: F401
        return
    except ImportError:
        pass

    np_mod = types.ModuleType("numpy")
    np_mod.ndarray = _FakeArray  # type: ignore[attr-defined]
    np_mod.float32 = float  # type: ignore[attr-defined]
    np_mod.float64 = float  # type: ignore[attr-defined]
    np_mod.uint8 = int  # type: ignore[attr-defined]
    np_mod.ceil = math.ceil  # type: ignore[attr-defined]
    np_mod.isfinite = math.isfinite  # type: ignore[attr-defined]
    np_mod.ascontiguousarray = lambda a: a  # type: ignore[attr-defined]
    np_mod.array = lambda data, dtype=float: _FakeArray(data, dtype=dtype)  # type: ignore[attr-defined]
    np_mod.full = lambda shape, val, dtype=int: _FakeArray(  # type: ignore[attr-defined]
        [
            [[val] * shape[2] for _ in range(shape[1])]
            if len(shape) == 3
            else [val] * shape[1]
            for _ in range(shape[0])
        ],
        dtype=dtype,
    )
    np_mod.mean = lambda a: (sum(a._flat()) / max(1, len(a._flat()))) if isinstance(a, _FakeArray) else float(a)  # type: ignore[attr-defined]
    np_mod.max = lambda a: max(a._flat()) if isinstance(a, _FakeArray) else float(a)  # type: ignore[attr-defined]
    np_mod.var = lambda a: (lambda vals: (lambda mu: sum((x - mu) ** 2 for x in vals) / max(1, len(vals)))(sum(vals) / max(1, len(vals))))(a._flat())  # type: ignore[attr-defined]
    np_mod.std = lambda a: math.sqrt(np_mod.var(a))  # type: ignore[attr-defined]
    np_mod.abs = lambda a: a._binop(0.0, lambda x, _y: abs(x))  # type: ignore[attr-defined]
    np_mod.clip = lambda a, lo, hi: (  # type: ignore[attr-defined]
        a._binop(0.0, lambda x, _y: min(hi, max(lo, x)))
        if isinstance(a, _FakeArray)
        else min(hi, max(lo, float(a)))
    )
    np_mod.maximum = lambda a, val: a._binop(val, lambda x, y: max(x, y))  # type: ignore[attr-defined]
    np_mod.count_nonzero = lambda a: sum(1 for x in a._flat() if x != 0)  # type: ignore[attr-defined]
    sys.modules["numpy"] = np_mod

    cv2_mod = types.ModuleType("cv2")
    cv2_mod.COLOR_BGR2GRAY = 6  # type: ignore[attr-defined]
    cv2_mod.COLOR_RGB2GRAY = 7  # type: ignore[attr-defined]
    cv2_mod.INTER_AREA = 3  # type: ignore[attr-defined]
    cv2_mod.TM_CCOEFF_NORMED = 5  # type: ignore[attr-defined]

    def _cvt_color(arr: _FakeArray, _code: int) -> _FakeArray:
        if arr.ndim == 2:
            return arr.copy()
        h, w, _ = arr.shape
        out = [
            [round(0.299 * arr._data[y][x][0] + 0.587 * arr._data[y][x][1] + 0.114 * arr._data[y][x][2], 2) for x in range(w)]
            for y in range(h)
        ]
        return _FakeArray(out, dtype=float)

    def _absdiff(a: _FakeArray, b: _FakeArray) -> _FakeArray:
        return a._binop(b, lambda x, y: abs(x - y))

    def _gaussian_blur(arr: _FakeArray, ksize: tuple[int, int], _sigma: float) -> _FakeArray:
        h, w = arr.shape[:2]
        ky, kx = ksize[1] // 2, ksize[0] // 2
        out = [[0.0] * w for _ in range(h)]
        for y in range(h):
            y0, y1 = max(0, y - ky), min(h, y + ky + 1)
            for x in range(w):
                x0, x1 = max(0, x - kx), min(w, x + kx + 1)
                s = 0.0
                cnt = 0
                for yy in range(y0, y1):
                    row = arr._data[yy]
                    for xx in range(x0, x1):
                        s += float(row[xx])
                        cnt += 1
                out[y][x] = s / max(1, cnt)
        return _FakeArray(out, dtype=float)

    def _match_template(img: _FakeArray, tmpl: _FakeArray, _method: int) -> _FakeArray:
        ih, iw = img.shape[:2]
        th, tw = tmpl.shape[:2]
        rh, rw = ih - th + 1, iw - tw + 1
        t_vals = [float(tmpl._data[y][x]) for y in range(th) for x in range(tw)]
        t_mean = sum(t_vals) / max(1, len(t_vals))
        t_zero = [v - t_mean for v in t_vals]
        t_norm = math.sqrt(sum(v * v for v in t_zero))
        out = [[0.0] * rw for _ in range(rh)]
        for y in range(rh):
            for x in range(rw):
                p_vals = [float(img._data[y + dy][x + dx]) for dy in range(th) for dx in range(tw)]
                p_mean = sum(p_vals) / max(1, len(p_vals))
                p_zero = [v - p_mean for v in p_vals]
                p_norm = math.sqrt(sum(v * v for v in p_zero))
                if t_norm < 1e-6 or p_norm < 1e-6:
                    out[y][x] = 0.0
                else:
                    dot = sum(a * b for a, b in zip(t_zero, p_zero))
                    out[y][x] = dot / (t_norm * p_norm)
        return _FakeArray(out, dtype=float)

    def _min_max_loc(res: _FakeArray) -> tuple[float, float, tuple[int, int], tuple[int, int]]:
        best_min = float("inf")
        best_max = float("-inf")
        min_loc = (0, 0)
        max_loc = (0, 0)
        for y, row in enumerate(res._data):
            for x, val in enumerate(row):
                v = float(val)
                if v < best_min:
                    best_min = v
                    min_loc = (x, y)
                if v > best_max:
                    best_max = v
                    max_loc = (x, y)
        return best_min, best_max, min_loc, max_loc

    def _resize(arr: _FakeArray, dsize: tuple[int, int], interpolation: int = 3) -> _FakeArray:
        dw, dh = dsize
        sh, sw = arr.shape[:2]
        if arr.ndim == 3:
            out = [
                [
                    list(arr._data[min(sh - 1, int(y * sh / dh))][min(sw - 1, int(x * sw / dw))])
                    for x in range(dw)
                ]
                for y in range(dh)
            ]
        else:
            out = [
                [arr._data[min(sh - 1, int(y * sh / dh))][min(sw - 1, int(x * sw / dw))] for x in range(dw)]
                for y in range(dh)
            ]
        return _FakeArray(out, dtype=arr.dtype)

    cv2_mod.cvtColor = _cvt_color  # type: ignore[attr-defined]
    cv2_mod.absdiff = _absdiff  # type: ignore[attr-defined]
    cv2_mod.GaussianBlur = _gaussian_blur  # type: ignore[attr-defined]
    cv2_mod.matchTemplate = _match_template  # type: ignore[attr-defined]
    cv2_mod.minMaxLoc = _min_max_loc  # type: ignore[attr-defined]
    cv2_mod.resize = _resize  # type: ignore[attr-defined]
    sys.modules["cv2"] = cv2_mod

    fitz_mod = types.ModuleType("pymupdf")
    fitz_mod.Page = object  # type: ignore[attr-defined]
    fitz_mod.Matrix = object  # type: ignore[attr-defined]
    fitz_mod.Rect = object  # type: ignore[attr-defined]
    sys.modules["pymupdf"] = fitz_mod


def _load_pkg_module(name: str, filename: str) -> Any:
    full_name = f"app.services.pdf_compare.{name}"
    if full_name in sys.modules:
        return sys.modules[full_name]
    for pkg in ("app", "app.services", "app.services.pdf_compare"):
        if pkg not in sys.modules:
            m = types.ModuleType(pkg)
            m.__path__ = [str(PDF_COMPARE_DIR if pkg.endswith("pdf_compare") else ROOT)]  # type: ignore[attr-defined]
            sys.modules[pkg] = m
    spec = importlib.util.spec_from_file_location(full_name, PDF_COMPARE_DIR / filename)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[full_name] = mod
    spec.loader.exec_module(mod)
    return mod


_install_shims_if_needed()
import numpy as np  # noqa: E402

_normalize = _load_pkg_module("normalize", "normalize.py")
_layout = _load_pkg_module("layout", "layout.py")
_reflow = _load_pkg_module("reflow", "reflow.py")
_text_diff = _load_pkg_module("text_diff", "text_diff.py")
_visual = _load_pkg_module("visual", "visual.py")
_graphics = _load_pkg_module("graphics", "graphics.py")
_semantic = _load_pkg_module("semantic", "semantic.py")

# tables.py imports pdfplumber optionally; stub tables._from_blocks before loading ocr_qr.py
if "app.services.pdf_compare.tables" not in sys.modules:
    _tables_stub = types.ModuleType("app.services.pdf_compare.tables")
    _tables_stub._from_blocks = lambda _blocks: []  # type: ignore[attr-defined]
    sys.modules["app.services.pdf_compare.tables"] = _tables_stub
_ocr_qr = _load_pkg_module("ocr_qr", "ocr_qr.py")


def _make_canvas(h: int, w: int, bg: int = 230) -> Any:
    return np.full((h, w, 3), bg, dtype=np.uint8)


def _draw_rect(img: Any, x0: int, y0: int, x1: int, y1: int, color: list[int]) -> None:
    h, w = img.shape[:2]
    for y in range(max(0, y0), min(h, y1)):
        for x in range(max(0, x0), min(w, x1)):
            img[y, x] = list(color)


def _draw_rui_pattern(img: Any, ox: int, oy: int, fg: list[int]) -> None:
    """Draw a distinct 'RUI' block glyph pattern at (ox, oy) within ~44x20 px."""
    # 'R'
    _draw_rect(img, ox + 0, oy + 0, ox + 3, oy + 16, fg)
    _draw_rect(img, ox + 3, oy + 0, ox + 10, oy + 3, fg)
    _draw_rect(img, ox + 8, oy + 3, ox + 11, oy + 8, fg)
    _draw_rect(img, ox + 3, oy + 7, ox + 10, oy + 9, fg)
    _draw_rect(img, ox + 7, oy + 9, ox + 11, oy + 16, fg)
    # 'U'
    _draw_rect(img, ox + 16, oy + 0, ox + 19, oy + 16, fg)
    _draw_rect(img, ox + 25, oy + 0, ox + 28, oy + 16, fg)
    _draw_rect(img, ox + 19, oy + 13, ox + 25, oy + 16, fg)
    # 'I'
    _draw_rect(img, ox + 34, oy + 0, ox + 38, oy + 16, fg)


class _DummySession:
    def __init__(self, pages: dict[int, Any]) -> None:
        self._pages = pages

    def render_page(self, page_no: int, dpi: int = 150, cache: bool = False, copy: bool = False) -> Any:
        return self._pages[page_no]


class TestOcrAndVisualDiffAccuracy(unittest.TestCase):
    # ------------------------------------------------------------------
    # 1. Broadened outer-margin vertical ribbon detection
    # ------------------------------------------------------------------
    def test_product_margin_sidebar_ribbon_recognized(self) -> None:
        self.assertTrue(_normalize.is_margin_sidebar_text(". 福 0 临 版 门 少 儿 3 01/24"))
        self.assertTrue(_normalize.is_margin_sidebar_text("福临门少儿3.0版 12/24"))
        self.assertTrue(_normalize.is_margin_sidebar_text("08/22 电子投保单"))
        self.assertTrue(_normalize.is_page_footer(". 福 0 临 版 门 少 儿 3 01/24"))

        # Must NOT match real business KV pairs, dates, or amounts
        self.assertFalse(_normalize.is_margin_sidebar_text("投保产品：瑞众福临门少儿3.0版"))
        self.assertFalse(_normalize.is_margin_sidebar_text("保险合同编号：8808128327101488"))
        self.assertFalse(_normalize.is_margin_sidebar_text("2024/01/24 生效"))
        self.assertFalse(_normalize.is_margin_sidebar_text("保费金额 10000元"))

        # Narrow vertical outer-edge ribbon detected by geometry
        self.assertTrue(
            _normalize.is_outer_margin_ribbon(
                "自定义产品页签 03/18",
                {"x0": 678.0, "y0": 120.0, "x1": 698.0, "y1": 310.0},
                (709.0, 499.0),
            )
        )
        self.assertFalse(
            _normalize.is_outer_margin_ribbon(
                "第03/18项责任说明",
                {"x0": 100.0, "y0": 120.0, "x1": 420.0, "y1": 140.0},
                (709.0, 499.0),
            )
        )

    # ------------------------------------------------------------------
    # 2. OCR paragraph reconstruction & sentence clause splitting
    # ------------------------------------------------------------------
    def test_ocr_structure_blocks_reconstructs_paragraphs_and_clauses(self) -> None:
        ocr_units = [
            {
                "text": "本合同自本公司同意承保、收取首期保险费",
                "norm": _normalize.normalize_text("本合同自本公司同意承保、收取首期保险费"),
                "bbox": [40.0, 100.0, 320.0, 114.0],
                "score": 0.96,
                "method": "paddleocr",
                "source": "ocr",
            },
            {
                "text": "并签发保险单开始生效。本合同生效日载明于保险单上。",
                "norm": _normalize.normalize_text("并签发保险单开始生效。本合同生效日载明于保险单上。"),
                "bbox": [40.0, 118.0, 310.0, 132.0],
                "score": 0.94,
                "method": "paddleocr",
                "source": "ocr",
            },
            # Separate numbered heading should NOT merge into previous paragraph
            {
                "text": "1.2 保险期间",
                "norm": _normalize.normalize_text("1.2 保险期间"),
                "bbox": [40.0, 136.0, 140.0, 150.0],
                "score": 0.97,
                "method": "paddleocr",
                "source": "ocr",
            },
        ]
        blocks = _ocr_qr._structure_ocr_blocks(ocr_units, 709.0, 499.0)
        self.assertEqual(len(blocks), 2)
        self.assertEqual(blocks[0]["source"], "ocr")
        self.assertEqual(len(blocks[0]["clauses"]), 2)
        self.assertEqual(
            blocks[0]["clauses"][0]["text"],
            "本合同自本公司同意承保、收取首期保险费并签发保险单开始生效。",
        )
        self.assertEqual(blocks[0]["clauses"][1]["text"], "本合同生效日载明于保险单上。")
        self.assertEqual(blocks[0]["clauses"][0]["source"], "ocr")
        self.assertEqual(blocks[1]["clauses"][0]["text"], "1.2 保险期间")

    # ------------------------------------------------------------------
    # 3. OCR provenance preserved in text_diff evidence
    # ------------------------------------------------------------------
    def test_text_diff_preserves_ocr_provenance(self) -> None:
        left = {"text": "RUI", "norm": "RUI", "bbox": [100.0, 200.0, 260.0, 280.0], "source": "ocr", "score": 0.72, "method": "paddleocr"}
        right = {"text": "RUF", "norm": "RUF", "bbox": [102.0, 202.0, 262.0, 282.0], "source": "ocr", "score": 0.68, "method": "paddleocr"}
        diff = _text_diff._build_text_op_diff("replace", left, right, 1, 1, (709.0, 499.0), (729.0, 516.0), "pymupdf-text-block")
        ev = diff["evidence"]
        self.assertTrue(ev["hasOcrSource"])
        self.assertEqual(ev["oldSource"], "ocr")
        self.assertEqual(ev["newSource"], "ocr")
        self.assertAlmostEqual(ev["oldOcrScore"], 0.72, places=3)
        self.assertAlmostEqual(ev["newOcrScore"], 0.68, places=3)

    # ------------------------------------------------------------------
    # 4. maskOnly stencil masks NEVER emit HIGH risk missing/added image diffs
    # ------------------------------------------------------------------
    def test_mask_only_images_never_emit_missing_or_added_diffs(self) -> None:
        old_page = {
            "pageNumber": 1,
            "width": 709.0,
            "height": 499.0,
            "images": [
                {"bbox": [0.0, 0.0, 595.0, 499.0], "maskOnly": True, "sha256": "", "width": 0, "height": 0},
                {"bbox": [20.0, 20.0, 120.0, 120.0], "maskOnly": False, "sha256": "abc123", "width": 100, "height": 100},
            ],
        }
        new_page = {
            "pageNumber": 1,
            "width": 729.0,
            "height": 516.0,
            "images": [
                {"bbox": [21.0, 21.0, 123.0, 123.0], "maskOnly": False, "sha256": "abc123", "width": 100, "height": 100},
            ],
        }
        diffs = _graphics._diff_page_images(old_page, new_page)
        self.assertEqual(diffs, [])
        self.assertEqual(len(old_page.get("uninspectedImageRegions") or []), 1)
        self.assertTrue(old_page["uninspectedImageRegions"][0]["maskOnly"])

        # Genuine missing raster image (maskOnly=False) MUST still emit HIGH risk missing_image
        old_page_real_missing = {
            "pageNumber": 2,
            "width": 709.0,
            "height": 499.0,
            "images": [
                {"bbox": [40.0, 40.0, 160.0, 160.0], "maskOnly": False, "sha256": "realstamp999", "width": 120, "height": 120},
            ],
        }
        new_page_empty = {"pageNumber": 2, "width": 709.0, "height": 499.0, "images": []}
        real_diffs = _graphics._diff_page_images(old_page_real_missing, new_page_empty)
        self.assertEqual(len(real_diffs), 1)
        self.assertEqual(real_diffs[0]["risk"], "high")
        self.assertEqual(real_diffs[0]["evidence"]["kind"], "missing_image")

    # ------------------------------------------------------------------
    # 5. Shift-tolerant perceptual image check absorbs 2px crop shift
    #    while catching localized stamp/content edits
    # ------------------------------------------------------------------
    def test_perceptual_image_similarity_tolerates_small_shift_but_catches_localized_edit(self) -> None:
        left_thumb = _make_canvas(32, 32, bg=220)
        _draw_rect(left_thumb, 8, 8, 22, 22, [60, 80, 120])

        # Identical graphic shifted by (2, 1) px (simulates 709x499 vs 729x516 margin crop)
        right_shifted = _make_canvas(32, 32, bg=220)
        _draw_rect(right_shifted, 10, 9, 24, 23, [60, 80, 120])

        left_item = {"sha256": "aaa", "dhash": "00000000000000ff", "thumb": left_thumb}
        right_item = {"sha256": "bbb", "dhash": "00000000000000fe", "thumb": right_shifted}
        self.assertTrue(_graphics._images_perceptually_similar(left_item, right_item))

        # Now add a localized red stamp inside the shifted image -> MUST return False!
        right_edited = right_shifted.copy()
        _draw_rect(right_edited, 12, 11, 18, 17, [220, 20, 20])
        right_edited_item = {"sha256": "ccc", "dhash": "00000000000000fe", "thumb": right_edited}
        self.assertFalse(_graphics._images_perceptually_similar(left_item, right_edited_item))

    # ------------------------------------------------------------------
    # 6. Visual Pixel Cross-Verification Gate:
    #    - Suppresses RUI vs RUF, RUI vs RU, single-sided OCR miss on identical pixels
    #    - Preserves real visual edits (altered glyph / changed digit)
    #    - Never touches pure native-vs-native text diffs
    # ------------------------------------------------------------------
    def test_visual_patch_gate_suppresses_ocr_hallucinations_and_keeps_real_edits(self) -> None:
        left_img = _make_canvas(100, 140, bg=225)
        right_img = _make_canvas(100, 140, bg=227)  # +2 exposure tint difference
        # Draw identical 'RUI' artwork on both sides, shifted by 2px on right!
        _draw_rui_pattern(left_img, 20, 20, fg=[185, 145, 140])
        _draw_rui_pattern(right_img, 22, 21, fg=[187, 147, 142])

        # Draw a DIFFERENT digit/box at y=60 (real edit: extra bar on right!)
        _draw_rect(left_img, 20, 62, 55, 76, [30, 30, 30])
        _draw_rect(right_img, 20, 62, 35, 76, [30, 30, 30])
        _draw_rect(right_img, 46, 62, 58, 76, [220, 20, 20])

        old_pages = [{"pageNumber": 1, "width": 140.0, "height": 100.0, "ocrBlocks": [{"text": "RUI"}]}]
        new_pages = [{"pageNumber": 1, "width": 140.0, "height": 100.0, "ocrBlocks": [{"text": "RUF"}]}]
        pairs = [{"relation": "one_to_one", "confident": True, "oldPage": 1, "newPage": 1}]

        diffs = [
            # False positive 1: RUI vs RUF (visually identical pixels!)
            {
                "diffType": "text",
                "risk": "low",
                "oldPage": 1,
                "newPage": 1,
                "oldText": "RUI",
                "newText": "RUF",
                "oldBBoxPdf": {"x0": 18.0, "y0": 18.0, "x1": 62.0, "y1": 38.0},
                "newBBoxPdf": {"x0": 20.0, "y0": 19.0, "x1": 64.0, "y1": 39.0},
                "evidence": {"kind": "replace", "hasOcrSource": True, "oldSource": "ocr", "newSource": "ocr", "oldOcrScore": 0.71, "newOcrScore": 0.65},
            },
            # False positive 2: RUI vs RU (truncated OCR bbox on right, visually identical full RUI!)
            {
                "diffType": "text",
                "risk": "low",
                "oldPage": 1,
                "newPage": 1,
                "oldText": "RUI",
                "newText": "RU",
                "oldBBoxPdf": {"x0": 18.0, "y0": 18.0, "x1": 62.0, "y1": 38.0},
                "newBBoxPdf": {"x0": 20.0, "y0": 19.0, "x1": 50.0, "y1": 39.0},
                "evidence": {"kind": "replace", "hasOcrSource": True, "oldSource": "ocr", "newSource": "ocr"},
            },
            # Real edit: pixels genuinely differ at y=62..76 (1000 vs 2000) -> MUST be kept!
            {
                "diffType": "numeric",
                "risk": "high",
                "oldPage": 1,
                "newPage": 1,
                "oldText": "1000元",
                "newText": "2000元",
                "oldBBoxPdf": {"x0": 18.0, "y0": 60.0, "x1": 60.0, "y1": 78.0},
                "newBBoxPdf": {"x0": 18.0, "y0": 60.0, "x1": 60.0, "y1": 78.0},
                "evidence": {"kind": "replace", "hasOcrSource": True, "oldSource": "ocr", "newSource": "native"},
            },
            # Pure native-vs-native diff at the RUI coords -> MUST NEVER be touched!
            {
                "diffType": "text",
                "risk": "medium",
                "oldPage": 1,
                "newPage": 1,
                "oldText": "条款A",
                "newText": "条款B",
                "oldBBoxPdf": {"x0": 18.0, "y0": 18.0, "x1": 62.0, "y1": 38.0},
                "newBBoxPdf": {"x0": 20.0, "y0": 19.0, "x1": 64.0, "y1": 39.0},
                "evidence": {"kind": "replace", "oldSource": "native", "newSource": "native"},
            },
        ]

        suppressed: list[dict[str, Any]] = []
        kept = _visual.verify_ocr_diffs_visually(
            diffs,
            old_pages,
            new_pages,
            pairs,
            old_session=_DummySession({1: left_img}),
            new_session=_DummySession({1: right_img}),
            suppressed_out=suppressed,
        )

        self.assertEqual(len(suppressed), 2)
        self.assertEqual({(s["oldText"], s["newText"]) for s in suppressed}, {("RUI", "RUF"), ("RUI", "RU")})
        self.assertEqual(len(kept), 2)
        self.assertEqual({(d["oldText"], d["newText"]) for d in kept}, {("1000元", "2000元"), ("条款A", "条款B")})
        real_num = next(d for d in kept if d["oldText"] == "1000元")
        self.assertTrue(real_num["evidence"].get("visualPatchVerified"))

    # ------------------------------------------------------------------
    # 7. Semantic refinement: outer-margin ribbon & non-1:1 OCR noise guard
    # ------------------------------------------------------------------
    def test_semantic_refinement_handles_product_margin_and_unverified_ocr_noise(self) -> None:
        old_pages = [{"pageNumber": 31, "width": 709.0, "height": 499.0, "rawText": ""}]
        new_pages = [{"pageNumber": 31, "width": 729.0, "height": 516.0, "rawText": ""}]
        diffs = [
            # Product vertical margin ribbon -> downgraded to informational layout
            {
                "diffType": "text",
                "risk": "medium",
                "needsReview": True,
                "oldPage": 31,
                "newPage": 31,
                "oldText": ". 福 0 临 版 门 少 儿 3 01/24",
                "newText": "",
                "oldBBoxPdf": {"x0": 680.0, "y0": 110.0, "x1": 700.0, "y1": 300.0},
                "evidence": {"kind": "delete"},
            },
            # Unverified OCR punctuation-only jitter on reflow page -> suppressed
            {
                "diffType": "text",
                "risk": "low",
                "oldPage": 31,
                "newPage": 31,
                "oldText": "本合同生效，自零时起。",
                "newText": "本合同生效。自零时起，",
                "evidence": {"kind": "replace", "hasOcrSource": True},
            },
            # Unverified low-confidence tiny ASCII cover-art fragment -> suppressed
            {
                "diffType": "text",
                "risk": "low",
                "oldPage": 1,
                "newPage": 1,
                "oldText": "RUI",
                "newText": "RUF",
                "evidence": {"kind": "replace", "hasOcrSource": True, "oldOcrScore": 0.72, "newOcrScore": 0.68},
            },
            # Real negation/substantive OCR diff -> MUST be preserved!
            {
                "diffType": "business_content",
                "risk": "high",
                "oldPage": 31,
                "newPage": 31,
                "oldText": "本公司承担保险责任。",
                "newText": "本公司不承担保险责任。",
                "evidence": {"kind": "replace", "hasOcrSource": True},
            },
        ]
        refined = _semantic.refine_semantic_diffs(diffs, old_pages, new_pages)
        self.assertEqual(len(refined), 2)
        margin_item = next(d for d in refined if "01/24" in d["oldText"])
        self.assertEqual(margin_item["diffType"], "layout")
        self.assertEqual(margin_item["risk"], "low")
        self.assertTrue(margin_item["evidence"]["informational"])
        self.assertEqual(margin_item["evidence"]["riskReason"], "margin_sidebar_chrome")

        substantive = next(d for d in refined if "承担保险责任" in d["oldText"])
        self.assertEqual(substantive["risk"], "high")


if __name__ == "__main__":
    unittest.main()
