from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

import numpy as np
import pymupdf

from app.services.pdf_compare.normalize import normalize_text
from app.services.pdf_compare.tables import _from_blocks
from app.services.pdf_compare.text_diff import _make
from app.services.pdf_compare.visual import _render_page

_OCR = None
_OCR_ERROR = ""
_OCR_LOCK = threading.Lock()
OCR_METHOD = "paddleocr"
OCR_RENDER_DPI = 200


def _vendor_paddle_dir() -> Path:
    return Path(__file__).resolve().parents[3] / "vendor" / "paddleocr"


def _infer_dir(directory: Path) -> Path | None:
    if (directory / "inference.pdmodel").is_file() and (directory / "inference.pdiparams").is_file():
        return directory
    if not directory.is_dir():
        return None
    for child in directory.iterdir():
        if (
            child.is_dir()
            and (child / "inference.pdmodel").is_file()
            and (child / "inference.pdiparams").is_file()
        ):
            return child
    return None


def _ocr_engine():
    global _OCR, _OCR_ERROR
    if _OCR is not None or _OCR_ERROR:
        return _OCR
    with _OCR_LOCK:
        if _OCR is not None or _OCR_ERROR:
            return _OCR
        vendor = _vendor_paddle_dir()
        det_dir = _infer_dir(vendor / "det")
        rec_dir = _infer_dir(vendor / "rec")
        cls_dir = _infer_dir(vendor / "cls")
        keys = vendor / "ppocr_keys_v1.txt"
        # 只用随仓库放好的模型，避免 PaddleOCR 在离线机器上再去下载。
        if not (det_dir and rec_dir and cls_dir and keys.is_file()):
            _OCR_ERROR = "no-local-model"
            return None
        try:
            from paddleocr import PaddleOCR

            _OCR = PaddleOCR(
                use_angle_cls=True,
                lang="ch",
                show_log=False,
                use_gpu=False,
                det_model_dir=str(det_dir),
                rec_model_dir=str(rec_dir),
                cls_model_dir=str(cls_dir),
                rec_char_dict_path=str(keys),
            )
            return _OCR
        except Exception as exc:
            _OCR_ERROR = type(exc).__name__
            return None


def _decode_qr(image_bgr: np.ndarray, dpi: int = OCR_RENDER_DPI) -> list[dict[str, Any]]:
    try:
        import zxingcpp
    except Exception:
        return []
    try:
        results = zxingcpp.read_barcodes(image_bgr)
    except Exception:
        return []
    found: list[dict[str, Any]] = []
    scale = 72.0 / dpi
    for item in results:
        pos = getattr(item, "position", None)
        points = []
        if pos is not None:
            for name in ("top_left", "top_right", "bottom_right", "bottom_left"):
                point = getattr(pos, name, None)
                if point is not None:
                    points.append(point)
            if not points:
                try:
                    points = list(pos)
                except TypeError:
                    points = []
        xs = [float(getattr(point, "x", 0)) for point in points]
        ys = [float(getattr(point, "y", 0)) for point in points]
        bbox = None
        if xs and ys:
            bbox = [
                round(min(xs) * scale, 2),
                round(min(ys) * scale, 2),
                round(max(xs) * scale, 2),
                round(max(ys) * scale, 2),
            ]
        found.append({"text": str(getattr(item, "text", "") or ""), "bbox": bbox})
    return found


def _ocr_image(image_bgr: np.ndarray, dpi: int = OCR_RENDER_DPI) -> list[dict[str, Any]]:
    engine = _ocr_engine()
    if engine is None:
        return []
    # PaddleOCR 接受 BGR/ndarray；统一转成连续数组并用推理锁保证线程安全。
    image = np.ascontiguousarray(image_bgr)
    try:
        with _OCR_LOCK:
            pages = engine.ocr(image, cls=True)
    except Exception:
        return []
    rows = pages[0] if pages else None
    units: list[dict[str, Any]] = []
    scale = 72.0 / dpi
    for row in rows or []:
        if not row or len(row) < 2:
            continue
        box, payload = row[0], row[1]
        text = str(payload[0] if isinstance(payload, (list, tuple)) else payload or "")
        score = float(payload[1]) if isinstance(payload, (list, tuple)) and len(payload) > 1 else 0.0
        if not normalize_text(text) or score < 0.5:
            continue
        xs = [float(point[0]) for point in box]
        ys = [float(point[1]) for point in box]
        bbox = [
            round(min(xs) * scale, 2),
            round(min(ys) * scale, 2),
            round(max(xs) * scale, 2),
            round(max(ys) * scale, 2),
        ]
        units.append(
            {
                "text": text,
                "norm": normalize_text(text),
                "bbox": bbox,
                "font": "",
                "size": 0,
                "score": score,
                "method": OCR_METHOD,
            }
        )
    return units


def _inside_existing_blocks(bbox: list[float], blocks: list[dict[str, Any]]) -> bool:
    cx = (bbox[0] + bbox[2]) / 2.0
    cy = (bbox[1] + bbox[3]) / 2.0
    for block in blocks:
        b = block.get("bbox")
        if not b or len(b) < 4:
            continue
        if b[0] - 4.0 <= cx <= b[2] + 4.0 and b[1] - 4.0 <= cy <= b[3] + 4.0:
            return True
    return False


def _fill_ocr(page: dict[str, Any], image: np.ndarray, *, hybrid: bool = False) -> None:
    units = _ocr_image(image, dpi=OCR_RENDER_DPI)
    if hybrid:
        existing_blocks = list(page.get("blocks") or [])
        supplemental = [unit for unit in units if not _inside_existing_blocks(unit["bbox"], existing_blocks)]
        page["ocrBlocks"] = supplemental
        if not supplemental:
            if not units and _ocr_engine() is None:
                page["ocrError"] = _OCR_ERROR or "ocr_unavailable"
            return
        ocr_blocks = [
            {
                "text": unit["text"],
                "norm": unit["norm"],
                "bbox": unit["bbox"],
                "spans": [],
                "clauses": [unit],
                "source": "ocr",
            }
            for unit in supplemental
        ]
        merged = existing_blocks + ocr_blocks
        merged.sort(key=lambda item: (item["bbox"][1], item["bbox"][0]))
        page["blocks"] = merged
        page["rawText"] = "\n".join(block["text"] for block in merged)
        page["normText"] = normalize_text(page["rawText"])
        page["charCount"] = len(page["normText"])
        if not page.get("tables"):
            page["tables"] = _from_blocks(merged)
        return

    page["ocrBlocks"] = units
    if not units:
        if _ocr_engine() is None:
            page["ocrError"] = _OCR_ERROR or "ocr_unavailable"
        return
    page["textExtractable"] = True
    page["charCount"] = sum(len(unit["norm"]) for unit in units)
    page["rawText"] = "\n".join(unit["text"] for unit in units)
    page["lineText"] = page["rawText"]
    page["normText"] = normalize_text(page["rawText"])
    page["blocks"] = [
        {
            "text": unit["text"],
            "norm": unit["norm"],
            "bbox": unit["bbox"],
            "spans": [],
            "clauses": [unit],
            "source": "ocr",
        }
        for unit in units
    ]
    if not page.get("tables"):
        page["tables"] = _from_blocks(page["blocks"])


def apply_ocr_and_qr(
    old_bytes: bytes,
    new_bytes: bytes,
    old_pages: list[dict[str, Any]],
    new_pages: list[dict[str, Any]],
    pairs: list[dict[str, Any]] | None = None,
    *,
    old_session: Any = None,
    new_session: Any = None,
) -> tuple[list[dict[str, Any]], str, str]:
    from app.services.pdf_compare.session import DocumentSession

    own_old = old_session is None
    own_new = new_session is None
    active_old = old_session or DocumentSession(old_bytes)
    active_new = new_session or DocumentSession(new_bytes)
    try:
        _ = active_old.doc
        _ = active_new.doc
    except Exception:
        if own_old:
            active_old.close()
        if own_new:
            active_new.close()
        return [], "failed", "failed"

    ocr_ran = False
    ocr_failed = False
    try:
        for pages, sess in ((old_pages, active_old), (new_pages, active_new)):
            for page in pages:
                needs_full_ocr = not page.get("textExtractable")
                needs_hybrid_ocr = bool(page.get("needsHybridOcr"))
                needs_qr = bool(page.get("imageCount") or needs_full_ocr or needs_hybrid_ocr)
                if not needs_full_ocr and not needs_hybrid_ocr and not needs_qr:
                    page["ocrBlocks"] = []
                    page["qrCodes"] = []
                    continue
                try:
                    image = sess.render_page(int(page["pageNumber"]), OCR_RENDER_DPI)
                except Exception:
                    page["qrCodes"] = []
                    if needs_full_ocr or needs_hybrid_ocr:
                        page["ocrError"] = "render_failed"
                        ocr_failed = True
                    continue
                page["qrCodes"] = _decode_qr(image, dpi=OCR_RENDER_DPI) if needs_qr else []
                if not needs_full_ocr and not needs_hybrid_ocr:
                    page["ocrBlocks"] = []
                    continue
                ocr_ran = True
                _fill_ocr(page, image, hybrid=needs_hybrid_ocr and not needs_full_ocr)
                if page.get("ocrError"):
                    ocr_failed = True

        qr_diffs = diff_qr_pages(old_pages, new_pages, pairs or [])
    finally:
        if own_old:
            active_old.close()
        if own_new:
            active_new.close()

    if ocr_failed and not any(page.get("ocrBlocks") for page in old_pages + new_pages):
        ocr_state = "failed"
    elif ocr_ran:
        pending = [page for page in old_pages + new_pages if page.get("ocrError")]
        ocr_state = "partial" if pending else "verified"
    else:
        ocr_state = "not_needed"

    return qr_diffs, ocr_state, "verified"


def diff_qr_pages(
    old_pages: list[dict[str, Any]],
    new_pages: list[dict[str, Any]],
    pairs: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    if not pairs:
        return []
    old_map = {int(page["pageNumber"]): page for page in old_pages}
    new_map = {int(page["pageNumber"]): page for page in new_pages}
    qr_diffs: list[dict[str, Any]] = []
    for pair in pairs:
        if pair["relation"] == "one_to_one" and pair.get("confident"):
            qr_diffs.extend(_diff_qr(old_map[int(pair["oldPage"])], new_map[int(pair["newPage"])]))
    return qr_diffs


def _diff_qr(old_page: dict[str, Any], new_page: dict[str, Any]) -> list[dict[str, Any]]:
    left = list(old_page.get("qrCodes") or [])
    right = list(new_page.get("qrCodes") or [])
    left_texts = [item.get("text") or "" for item in left]
    right_texts = [item.get("text") or "" for item in right]
    diffs: list[dict[str, Any]] = []
    old_size = (float(old_page["width"]), float(old_page["height"]))
    new_size = (float(new_page["width"]), float(new_page["height"]))
    for index, text in enumerate(left_texts):
        if text in right_texts:
            right_texts.remove(text)
            continue
        bbox = left[index].get("bbox") if index < len(left) else None
        diffs.append(
            _make(
                "qr",
                "high",
                0.9,
                True,
                old_page["pageNumber"],
                new_page["pageNumber"],
                text,
                "",
                bbox,
                None,
                old_size,
                new_size,
                "zxing-cpp",
                {"kind": "missing_qr"},
            )
        )
    remaining = list(right_texts)
    for text in remaining:
        match = next((item for item in right if item.get("text") == text), None)
        diffs.append(
            _make(
                "qr",
                "high",
                0.9,
                True,
                old_page["pageNumber"],
                new_page["pageNumber"],
                "",
                text,
                None,
                (match or {}).get("bbox"),
                old_size,
                new_size,
                "zxing-cpp",
                {"kind": "added_qr"},
            )
        )
    return diffs
