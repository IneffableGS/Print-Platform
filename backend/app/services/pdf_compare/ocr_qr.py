from __future__ import annotations

import gc
import logging
import os
import re
import sys
import threading
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pymupdf

from app.services.pdf_compare.layout import order_blocks_reading
from app.services.pdf_compare.normalize import BUSINESS_KV_LABEL_RE, normalize_text
from app.services.pdf_compare.tables import _from_blocks
from app.services.pdf_compare.text_diff import _make
from app.services.pdf_compare.visual import _render_page

logger = logging.getLogger(__name__)

_OCR = None
_OCR_ERROR = ""
_OCR_LOCK = threading.Lock()
OCR_METHOD = "paddleocr"
OCR_RENDER_DPI = 200
QR_RENDER_DPI = 150
_OCR_MAX_SIDE_PX = 2400
_OCR_REC_BATCH_NUM = 6
_OCR_REC_BUCKETS = (8.0, 16.0, 24.0)
_OCR_MAX_CROP_WH = 24.0
_OCR_ASCII_ONLY_RE = re.compile(r"^[A-Za-z._\-]+$")
_OCR_HEADING_START_RE = re.compile(
    r"^(?:第[一二三四五六七八九十百0-9]+[条章节款项]|"
    r"\d+(?:\.\d+)*[.、）)\s]|"
    r"[（(][0-9一二三四五六七八九十]+[）)]|"
    r"[一二三四五六七八九十]+[、.])"
)
_OCR_CLAUSE_SPLIT_RE = re.compile(r"(?<=[。！？；;])")


def _vendor_paddle_dir() -> Path:
    return Path(__file__).resolve().parents[3] / "vendor" / "paddleocr"


def _preload_bundled_runtime_libs() -> None:
    """让最小化 Linux 服务器在缺 libgomp.so.1 时也能加载 paddle。"""
    if not sys.platform.startswith("linux"):
        return
    import ctypes
    import platform

    try:
        ctypes.CDLL("libgomp.so.1", mode=ctypes.RTLD_GLOBAL)
        return
    except OSError:
        pass
    bundled = _vendor_paddle_dir().parent / "syslibs" / (platform.machine() or "x86_64") / "libgomp.so.1"
    if not bundled.is_file():
        logger.warning("系统缺少 libgomp.so.1 且离线包未携带 %s，PaddleOCR 可能无法加载", bundled)
        return
    try:
        ctypes.CDLL(str(bundled), mode=ctypes.RTLD_GLOBAL)
        logger.info("系统缺少 libgomp.so.1，已预加载离线包自带版本：%s", bundled)
    except OSError as exc:
        logger.warning("预加载自带 libgomp 失败：%s", exc)


def _infer_dir(directory: Path) -> Path | None:
    if (directory / "inference.pdmodel").is_file() and (directory / "inference.pdiparams").is_file():
        return directory
    if not directory.is_dir():
        return None
    for pdmodel in sorted(directory.rglob("inference.pdmodel")):
        cand = pdmodel.parent
        if (cand / "inference.pdiparams").is_file():
            return cand
    return None


def _find_keys_file(vendor: Path) -> Path | None:
    direct = vendor / "ppocr_keys_v1.txt"
    if direct.is_file():
        return direct
    if vendor.is_dir():
        for hit in sorted(vendor.rglob("ppocr_keys_v1.txt")):
            if hit.is_file():
                return hit
    try:
        import paddleocr as _pocr_pkg

        pkg_keys = Path(_pocr_pkg.__file__).resolve().parent / "ppocr" / "utils" / "ppocr_keys_v1.txt"
        if pkg_keys.is_file():
            return pkg_keys
    except Exception:
        pass
    return None


def _find_local_paddle_models() -> tuple[Path | None, Path | None, Path | None, Path | None]:
    """Locate offline PaddleOCR models in backend/vendor/paddleocr first, then ~/.paddleocr/whl cache."""
    roots = [_vendor_paddle_dir(), Path.home() / ".paddleocr" / "whl"]
    for root in roots:
        if not root.is_dir():
            continue
        det_dir = _infer_dir(root / "det")
        rec_dir = _infer_dir(root / "rec")
        cls_dir = _infer_dir(root / "cls")
        keys = _find_keys_file(root)
        if det_dir and rec_dir and keys:
            return det_dir, rec_dir, cls_dir, keys
    return None, None, None, None


class _RapidOCRAdapter:
    """Offline ONNX PP-OCR fallback adapter compatible with _ocr_image()."""

    def __init__(self, engine: Any) -> None:
        self._engine = engine

    def ocr(self, image: np.ndarray, cls: bool = False) -> list[Any]:
        res = self._engine(image)
        if isinstance(res, tuple):
            items = res[0]
        else:
            boxes = getattr(res, "boxes", None)
            if boxes is not None:
                txts = getattr(res, "txts", None) or []
                scores = getattr(res, "scores", None) or []
                return [[[box, (str(txt), float(sc))] for box, txt, sc in zip(boxes, txts, scores)]]
            items = res
        if not items:
            return [[]]
        rows: list[Any] = []
        for entry in items:
            if not entry or len(entry) < 3:
                continue
            box, text, score = entry[0], entry[1], entry[2]
            rows.append([box, (str(text), float(score))])
        return [rows]


def _try_rapidocr_fallback() -> Any | None:
    """Fallback to bundled-model offline RapidOCR when PaddleOCR or local Paddle models are unavailable."""
    for mod_name in ("rapidocr_onnxruntime", "rapidocr"):
        try:
            mod = __import__(mod_name, fromlist=["RapidOCR"])
            cls = getattr(mod, "RapidOCR", None)
            if cls is None:
                continue
            return _RapidOCRAdapter(cls())
        except Exception as exc:
            logger.debug("RapidOCR fallback via %s unavailable: %s: %s", mod_name, type(exc).__name__, exc)
    return None


def _resolve_ocr_cpu_threads() -> int:
    """Resolve PaddleOCR CPU thread count explicitly.

    Never let `OMP_NUM_THREADS=1` (injected by `import paddleocr` or test harnesses)
    choke PaddleOCR down to a single CPU thread.
    """
    raw = os.environ.get("PADDLE_OCR_CPU_THREADS", "").strip()
    if raw.isdigit() and int(raw) >= 1:
        return min(8, int(raw))
    cpu_n = os.cpu_count() or 4
    return min(4, max(2, cpu_n))


def _ocr_engine():
    global _OCR, _OCR_ERROR
    if _OCR is not None or _OCR_ERROR:
        return _OCR
    with _OCR_LOCK:
        if _OCR is not None or _OCR_ERROR:
            return _OCR
        vendor = _vendor_paddle_dir()
        det_dir, rec_dir, cls_dir, keys = _find_local_paddle_models()
        paddle_err = ""
        # 只用本机离线模型，避免 PaddleOCR 在离线机器上联网下载。
        if not (det_dir and rec_dir and keys):
            paddle_err = "no-local-model"
            logger.warning(
                "PaddleOCR local models missing under %s (det=%s, rec=%s, keys=%s)",
                vendor,
                bool(det_dir),
                bool(rec_dir),
                bool(keys),
            )
        else:
            # Resolve CPU threads BEFORE importing paddleocr (which sets OMP_NUM_THREADS=1 on import).
            cpu_threads = _resolve_ocr_cpu_threads()
            try:
                _preload_bundled_runtime_libs()
                from paddleocr import PaddleOCR
            # paddle 在 CPU 不支持 AVX 时会在 import 阶段直接 sys.exit(1)；SystemExit 不是 Exception，
            # 必须一并捕获，否则整个 API 进程会退出而不是降级到 RapidOCR。
            except (Exception, SystemExit) as exc:
                paddle_err = f"{type(exc).__name__}:{exc}"
                logger.warning("PaddleOCR import failed: %s: %s", type(exc).__name__, exc)
                PaddleOCR = None  # type: ignore[assignment]

            if PaddleOCR is not None:
                disable_mkldnn_env = os.environ.get("PADDLE_OCR_DISABLE_MKLDNN", "").strip().lower() in {
                    "1",
                    "true",
                    "yes",
                }
                mkldnn_attempts = (False,) if disable_mkldnn_env else (True, False)
                base_kwargs: dict[str, Any] = {
                    "use_angle_cls": False,
                    "lang": "ch",
                    "show_log": False,
                    "use_gpu": False,
                    "cpu_threads": cpu_threads,
                    "rec_batch_num": _OCR_REC_BATCH_NUM,
                    "det_model_dir": str(det_dir),
                    "rec_model_dir": str(rec_dir),
                    "rec_char_dict_path": str(keys),
                }
                if cls_dir:
                    base_kwargs["cls_model_dir"] = str(cls_dir)

                last_exc: Exception | None = None
                for use_mkldnn in mkldnn_attempts:
                    try:
                        _OCR = PaddleOCR(enable_mkldnn=use_mkldnn, **base_kwargs)
                        return _OCR
                    except Exception as exc:
                        last_exc = exc
                        logger.warning(
                            "PaddleOCR init failed (enable_mkldnn=%s, cpu_threads=%s): %s: %s",
                            use_mkldnn,
                            cpu_threads,
                            type(exc).__name__,
                            exc,
                        )
                paddle_err = f"{type(last_exc).__name__}:{last_exc}" if last_exc is not None else "init_failed"

        fallback = _try_rapidocr_fallback()
        if fallback is not None:
            logger.info("PaddleOCR unavailable (%s); using offline RapidOCR fallback.", paddle_err)
            _OCR = fallback
            return _OCR

        _OCR_ERROR = paddle_err or "ocr_unavailable"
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


def _split_wide_crop(crop: np.ndarray, max_wh: float = _OCR_MAX_CROP_WH) -> list[np.ndarray]:
    """将长宽比超标的文本行沿最小墨迹字缝切分，避免 PP-OCRv4 SVTR 自注意力二次膨胀内存与延时。"""
    if crop is None or crop.size == 0 or crop.ndim < 2:
        return []
    h, w = crop.shape[:2]
    if h <= 0 or w <= 0 or (w / float(h)) <= max_wh:
        return [crop]
    target_w = max(int(h * max_wh), 120)
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY) if crop.ndim == 3 else crop
    ink = (255.0 - gray.astype(np.float32)).mean(axis=0)
    chunks: list[np.ndarray] = []
    start = 0
    while start < w:
        if w - start <= int(target_w * 1.05):
            chunks.append(crop[:, start:w])
            break
        lo = max(start + int(target_w * 0.65), start + 32)
        hi = min(start + target_w, w - 16)
        cut = (lo + int(np.argmin(ink[lo:hi]))) if hi > lo else min(start + target_w, w)
        if cut <= start:
            cut = min(start + target_w, w)
        chunks.append(crop[:, start:cut])
        start = cut
    return chunks


def _normalize_rec_crop(crop: np.ndarray) -> tuple[float, np.ndarray]:
    """将识别片段统一规范化至固定三档纵横比桶 (h=48, w=384/768/1152)，锁定 OneDNN 推理形状。"""
    target_h = 48
    h, w = crop.shape[:2] if crop is not None and crop.size > 0 else (0, 0)
    if h <= 0 or w <= 0:
        b = _OCR_REC_BUCKETS[0]
        return b, np.full((target_h, int(round(target_h * b)), 3), 255, dtype=np.uint8)
    wh = w / float(h)
    bucket = _OCR_REC_BUCKETS[-1]
    for cand in _OCR_REC_BUCKETS:
        if wh <= cand:
            bucket = cand
            break
    target_w = int(round(target_h * bucket))
    scaled_w = max(1, min(target_w, int(round(target_h * wh))))
    resized = cv2.resize(
        crop,
        (scaled_w, target_h),
        interpolation=cv2.INTER_AREA if h > target_h else cv2.INTER_LINEAR,
    )
    if scaled_w < target_w:
        resized = cv2.copyMakeBorder(
            resized,
            0,
            0,
            0,
            target_w - scaled_w,
            cv2.BORDER_CONSTANT,
            value=(255, 255, 255),
        )
    return bucket, resized


def _merge_uncovered_boxes(
    boxes: list[list[float]],
    page_w: float,
    page_h: float,
) -> list[list[float]]:
    """合并相交 ROI 框并在整体覆盖 >=75% 页面时回退单次整页 OCR，避免重叠全页大图重复识别。"""
    if not boxes:
        return []
    page_area = max(1.0, float(page_w) * float(page_h))
    cleaned: list[list[float]] = []
    for box in boxes:
        if not box or len(box) < 4:
            continue
        x0, y0, x1, y1 = float(box[0]), float(box[1]), float(box[2]), float(box[3])
        if x1 <= x0 or y1 <= y0:
            continue
        if ((x1 - x0) * (y1 - y0)) / page_area >= 0.75:
            return []
        cleaned.append([x0, y0, x1, y1])
    if not cleaned:
        return []

    merged = list(cleaned)
    changed = True
    while changed:
        changed = False
        out: list[list[float]] = []
        while merged:
            cur = merged.pop(0)
            i = 0
            while i < len(merged):
                other = merged[i]
                ix0 = max(cur[0], other[0])
                iy0 = max(cur[1], other[1])
                ix1 = min(cur[2], other[2])
                iy1 = min(cur[3], other[3])
                if ix1 > ix0 and iy1 > iy0:
                    cur = [
                        min(cur[0], other[0]),
                        min(cur[1], other[1]),
                        max(cur[2], other[2]),
                        max(cur[3], other[3]),
                    ]
                    merged.pop(i)
                    changed = True
                else:
                    i += 1
            out.append(cur)
        merged = out

    union_area = sum(max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1]) for b in merged)
    if union_area / page_area >= 0.75:
        return []
    return merged


def _run_bucketed_ocr(engine: Any, image: np.ndarray) -> list[Any] | None:
    """使用 text_detector + 字缝切分 + 三桶定形批处理调用 text_recognizer；不满足时返回 None 回退默认路径。"""
    if not (hasattr(engine, "text_detector") and hasattr(engine, "text_recognizer")):
        return None
    try:
        from paddleocr.tools.infer.utility import get_rotate_crop_image
    except Exception:
        return None

    dt_boxes, _ = engine.text_detector(image)
    if dt_boxes is None or len(dt_boxes) == 0:
        return []

    boxes = sorted(
        (box.astype(np.float32) for box in dt_boxes),
        key=lambda b: (round(float(np.min(b[:, 1])) / 10.0) * 10.0, float(np.min(b[:, 0]))),
    )

    by_bucket: dict[float, list[tuple[int, int, np.ndarray]]] = {}
    for bi, box in enumerate(boxes):
        crop = get_rotate_crop_image(image, box)
        parts = _split_wide_crop(crop)
        for ci, part in enumerate(parts):
            bucket, norm_crop = _normalize_rec_crop(part)
            by_bucket.setdefault(bucket, []).append((bi, ci, norm_crop))

    grouped: dict[int, list[tuple[int, str, float]]] = {}
    for bucket, items in by_bucket.items():
        if not items:
            continue
        real_n = len(items)
        batch_inputs = [it[2] for it in items]
        rem = real_n % _OCR_REC_BATCH_NUM
        if rem != 0:
            pad_n = _OCR_REC_BATCH_NUM - rem
            dummy = np.full(
                (48, int(round(48 * bucket)), 3),
                255,
                dtype=np.uint8,
            )
            batch_inputs.extend([dummy] * pad_n)
        rec_res, _ = engine.text_recognizer(batch_inputs)
        for (bi, ci, _), payload in zip(items, (rec_res or [])[:real_n]):
            txt = str(payload[0] if isinstance(payload, (list, tuple)) else payload or "")
            sc = float(payload[1]) if isinstance(payload, (list, tuple)) and len(payload) > 1 else 0.0
            grouped.setdefault(bi, []).append((ci, txt, sc))

    rows: list[Any] = []
    for bi, box in enumerate(boxes):
        parts = grouped.get(bi)
        if not parts:
            continue
        parts.sort(key=lambda item: item[0])
        full_text = "".join(item[1] for item in parts)
        total_w = sum(max(1, len(item[1])) for item in parts)
        avg_score = sum(item[2] * max(1, len(item[1])) for item in parts) / float(max(1, total_w))
        rows.append([box, (full_text, avg_score)])
    return rows


def _ocr_image(
    image_bgr: np.ndarray,
    dpi: int = OCR_RENDER_DPI,
    *,
    offset_pt: tuple[float, float] = (0.0, 0.0),
) -> list[dict[str, Any]]:
    engine = _ocr_engine()
    if engine is None or image_bgr.size == 0:
        return []
    h, w = image_bgr.shape[:2]
    max_side = max(h, w)
    eff_dpi = float(dpi)
    if max_side > _OCR_MAX_SIDE_PX:
        ratio = _OCR_MAX_SIDE_PX / float(max_side)
        resized = cv2.resize(
            image_bgr,
            (max(1, int(round(w * ratio))), max(1, int(round(h * ratio)))),
            interpolation=cv2.INTER_AREA,
        )
        eff_dpi = dpi * ratio
        image = np.ascontiguousarray(resized)
    else:
        image = np.ascontiguousarray(image_bgr)
    rows: list[Any] | None = None
    try:
        with _OCR_LOCK:
            try:
                rows = _run_bucketed_ocr(engine, image)
            except Exception as exc:
                logger.warning("Bucketed OCR failed, falling back to engine.ocr: %s: %s", type(exc).__name__, exc)
                rows = None
            if rows is None:
                pages = engine.ocr(image, cls=False)
                rows = pages[0] if pages else None
    except Exception as exc:
        logger.warning("OCR inference failed: %s: %s", type(exc).__name__, exc)
        return []
    units: list[dict[str, Any]] = []
    scale = 72.0 / eff_dpi
    ox, oy = offset_pt
    for row in rows or []:
        if not row or len(row) < 2:
            continue
        box, payload = row[0], row[1]
        text = str(payload[0] if isinstance(payload, (list, tuple)) else payload or "")
        score = float(payload[1]) if isinstance(payload, (list, tuple)) and len(payload) > 1 else 0.0
        norm = normalize_text(text)
        if not norm or score < 0.55:
            continue
        # 过滤 PaddleOCR 对纯色几何矩形产生的单符号幻觉（如 '■'、'□'）
        if len(norm) < 3 and not re.search(r"[\u4e00-\u9fffA-Za-z0-9]", norm):
            continue
        # 过滤低置信度的短英文/装饰性封面浮雕文字（如封面 3D 浮雕 RUI 误识为 RUF/RU）
        if len(norm) <= 4 and _OCR_ASCII_ONLY_RE.fullmatch(norm) and score < 0.78:
            continue
        # 过滤低置信度的单字背景噪点（保留清晰单字如 '男'/'女'/'是'/'否'）
        if len(norm) == 1 and re.search(r"[\u4e00-\u9fff]", norm) and score < 0.68:
            continue
        xs = [float(point[0]) for point in box]
        ys = [float(point[1]) for point in box]
        bbox = [
            round(ox + min(xs) * scale, 2),
            round(oy + min(ys) * scale, 2),
            round(ox + max(xs) * scale, 2),
            round(oy + max(ys) * scale, 2),
        ]
        units.append(
            {
                "text": text,
                "norm": norm,
                "bbox": bbox,
                "font": "",
                "size": 0,
                "score": round(score, 4),
                "method": OCR_METHOD,
                "source": "ocr",
            }
        )
    return units


def _should_merge_ocr_lines(
    prev_lines: list[dict[str, Any]],
    curr: dict[str, Any],
    page_width: float,
) -> bool:
    if not prev_lines:
        return False
    prev = prev_lines[-1]
    pb = prev["bbox"]
    cb = curr["bbox"]
    ph = max(4.0, pb[3] - pb[1])
    ch = max(4.0, cb[3] - cb[1])
    if max(ph, ch) / min(ph, ch) > 1.65:
        return False
    v_gap = cb[1] - pb[3]
    if v_gap < -0.35 * min(ph, ch) or v_gap > max(12.0, 0.95 * max(ph, ch)):
        return False
    # Must overlap horizontally and share the same column band.
    x_overlap = min(pb[2], cb[2]) - max(pb[0], cb[0])
    min_w = max(8.0, min(pb[2] - pb[0], cb[2] - cb[0]))
    if x_overlap < 0.25 * min_w:
        return False
    col_x0 = min(item["bbox"][0] for item in prev_lines)
    if abs(cb[0] - col_x0) > max(32.0, 2.6 * ch):
        return False
    prev_text = str(prev.get("text") or "").strip()
    curr_text = str(curr.get("text") or "").strip()
    if not prev_text or not curr_text:
        return False
    prev_w = max(1.0, pb[2] - pb[0])
    curr_w = max(1.0, cb[2] - cb[0])
    prev_norm = str(prev.get("norm") or "")
    # Never merge short decorative/title lines, colon-terminated salutations/headings,
    # KV form rows, or standalone numbered headings into the following paragraph.
    if len(prev_norm) < 6 and prev_w < 0.22 * max(page_width, 1.0):
        return False
    if prev_text.endswith(("：", ":")):
        return False
    if _OCR_HEADING_START_RE.match(curr_text) or BUSINESS_KV_LABEL_RE.match(curr_text):
        return False
    if BUSINESS_KV_LABEL_RE.match(prev_text) and len(prev_norm) <= 28:
        return False
    if (
        len(prev_lines) == 1
        and _OCR_HEADING_START_RE.match(prev_text)
        and not prev_text.endswith(("，", ",", "、"))
        and prev_w < 0.78 * max(curr_w, 0.45 * max(page_width, 1.0))
    ):
        return False
    if (
        len(prev_lines) == 1
        and len(prev_norm) <= 14
        and not prev_text.endswith(("，", ",", "、"))
        and prev_w < 0.58 * curr_w
    ):
        return False
    # If previous line ended cleanly with a sentence terminator and is noticeably shorter than
    # column/next-line width, treat as paragraph boundary (even when prev_lines has only 1 line).
    col_max_x1 = max(item["bbox"][2] for item in prev_lines)
    col_w = max(1.0, col_max_x1 - col_x0, curr_w)
    prev_ratio = prev_w / col_w
    if prev_text.endswith(("。", "！", "？", "；", ";")) and prev_ratio < 0.85:
        return False
    return True


def _build_ocr_clauses(lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Split a merged OCR paragraph into sentence clauses matching extract.py:_clauses_from_block."""
    if len(lines) == 1:
        line = lines[0]
        parts = [p.strip() for p in _OCR_CLAUSE_SPLIT_RE.split(line["text"]) if p and p.strip()]
        if len(parts) <= 1:
            return [line]
        out: list[dict[str, Any]] = []
        for part in parts:
            pn = normalize_text(part)
            if pn:
                out.append({**line, "text": part, "norm": pn})
        return out or [line]

    # Map each character index in joined paragraph text back to its constituent OCR line.
    joined_parts: list[str] = []
    char_line_idx: list[int] = []
    for idx, line in enumerate(lines):
        seg = str(line.get("text") or "").strip()
        if not seg:
            continue
        if joined_parts:
            prev_ch = joined_parts[-1][-1]
            cur_ch = seg[0]
            if prev_ch.isascii() and prev_ch.isalnum() and cur_ch.isascii() and cur_ch.isalnum():
                joined_parts.append(" ")
                char_line_idx.append(idx)
        joined_parts.append(seg)
        char_line_idx.extend([idx] * len(seg))
    full_text = "".join(joined_parts)
    if not full_text:
        return lines

    clauses: list[dict[str, Any]] = []
    cursor = 0
    for segment in _OCR_CLAUSE_SPLIT_RE.split(full_text):
        seg_len = len(segment)
        start = cursor
        end = cursor + seg_len
        cursor = end
        cleaned = segment.strip()
        norm = normalize_text(cleaned)
        if not norm:
            continue
        touched = sorted({char_line_idx[pos] for pos in range(start, min(end, len(char_line_idx)))})
        src_lines = [lines[i] for i in touched] if touched else lines
        bbox = [
            round(min(item["bbox"][0] for item in src_lines), 2),
            round(min(item["bbox"][1] for item in src_lines), 2),
            round(max(item["bbox"][2] for item in src_lines), 2),
            round(max(item["bbox"][3] for item in src_lines), 2),
        ]
        total_w = sum(max(1, len(item.get("norm") or "")) for item in src_lines)
        avg_score = sum(float(item.get("score") or 0.0) * max(1, len(item.get("norm") or "")) for item in src_lines) / float(max(1, total_w))
        min_score = min(float(item.get("score") or 0.0) for item in src_lines)
        clauses.append(
            {
                "text": cleaned,
                "norm": norm,
                "bbox": bbox,
                "font": "",
                "size": 0,
                "score": round(avg_score, 4),
                "minScore": round(min_score, 4),
                "method": OCR_METHOD,
                "source": "ocr",
            }
        )
    return clauses or lines


def _structure_ocr_blocks(
    units: list[dict[str, Any]],
    page_width: float,
    page_height: float,
) -> list[dict[str, Any]]:
    """Order OCR line units in multi-column reading order, merge soft-wrapped prose lines,
    and split paragraphs into sentence clauses aligned with native vector text extraction."""
    if not units:
        return []
    raw_items = [
        {
            "text": u["text"],
            "norm": u["norm"],
            "bbox": u["bbox"],
            "unit": u,
        }
        for u in units
    ]
    ordered, _cols = order_blocks_reading(raw_items, page_width or 1.0, page_height or 1.0)
    ordered_units = [item["unit"] for item in ordered]

    groups: list[list[dict[str, Any]]] = []
    for unit in ordered_units:
        if groups and _should_merge_ocr_lines(groups[-1], unit, page_width or 1.0):
            groups[-1].append(unit)
        else:
            groups.append([unit])

    blocks: list[dict[str, Any]] = []
    for grp in groups:
        clauses = _build_ocr_clauses(grp)
        text = "".join(c["text"] for c in clauses) if len(clauses) > 1 else clauses[0]["text"]
        bbox = [
            round(min(u["bbox"][0] for u in grp), 2),
            round(min(u["bbox"][1] for u in grp), 2),
            round(max(u["bbox"][2] for u in grp), 2),
            round(max(u["bbox"][3] for u in grp), 2),
        ]
        blocks.append(
            {
                "text": text,
                "norm": normalize_text(text),
                "bbox": bbox,
                "spans": [],
                "clauses": clauses,
                "source": "ocr",
            }
        )
    return blocks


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
    from app.services.pdf_compare.extract import refresh_page_features

    if hybrid:
        uncovered_boxes = _merge_uncovered_boxes(
            list(page.get("uncoveredImageBoxes") or []),
            float(page.get("width") or 0.0),
            float(page.get("height") or 0.0),
        )
        units: list[dict[str, Any]] = []
        if uncovered_boxes:
            ih, iw = image.shape[:2]
            px_scale = OCR_RENDER_DPI / 72.0
            pad_px = 8
            for ubox in uncovered_boxes:
                x0_px = max(0, int(float(ubox[0]) * px_scale) - pad_px)
                y0_px = max(0, int(float(ubox[1]) * px_scale) - pad_px)
                x1_px = min(iw, int(np.ceil(float(ubox[2]) * px_scale)) + pad_px)
                y1_px = min(ih, int(np.ceil(float(ubox[3]) * px_scale)) + pad_px)
                if x1_px - x0_px < 16 or y1_px - y0_px < 16:
                    continue
                roi = image[y0_px:y1_px, x0_px:x1_px]
                units.extend(
                    _ocr_image(
                        roi,
                        dpi=OCR_RENDER_DPI,
                        offset_pt=(x0_px * 72.0 / OCR_RENDER_DPI, y0_px * 72.0 / OCR_RENDER_DPI),
                    )
                )
        else:
            units = _ocr_image(image, dpi=OCR_RENDER_DPI)
        existing_blocks = list(page.get("blocks") or [])
        supplemental = [unit for unit in units if not _inside_existing_blocks(unit["bbox"], existing_blocks)]
        page["ocrBlocks"] = supplemental
        if not supplemental:
            if not units and _ocr_engine() is None:
                page["ocrError"] = _OCR_ERROR or "ocr_unavailable"
            return
        pw = float(page.get("width") or 0.0)
        ph = float(page.get("height") or 0.0)
        ocr_blocks = _structure_ocr_blocks(supplemental, pw, ph)
        merged, _cols = order_blocks_reading(existing_blocks + ocr_blocks, pw or 1.0, ph or 1.0)
        page["blocks"] = merged
        page["rawText"] = "\n".join(block["text"] for block in merged)
        page["normText"] = normalize_text(page["rawText"])
        page["charCount"] = len(page["normText"])
        if not page.get("tables"):
            page["tables"] = _from_blocks(merged)
        refresh_page_features(page)
        return

    units = _ocr_image(image, dpi=OCR_RENDER_DPI)
    page["ocrBlocks"] = units
    if not units:
        if _ocr_engine() is None:
            page["ocrError"] = _OCR_ERROR or "ocr_unavailable"
        return
    pw = float(page.get("width") or 0.0)
    ph = float(page.get("height") or 0.0)
    blocks = _structure_ocr_blocks(units, pw, ph)
    page["textExtractable"] = True
    page["blocks"] = blocks
    page["rawText"] = "\n".join(block["text"] for block in blocks)
    page["lineText"] = page["rawText"]
    page["normText"] = normalize_text(page["rawText"])
    page["charCount"] = len(page["normText"])
    if not page.get("tables"):
        page["tables"] = _from_blocks(page["blocks"])
    refresh_page_features(page)


def apply_ocr_and_qr(
    old_bytes: bytes,
    new_bytes: bytes,
    old_pages: list[dict[str, Any]],
    new_pages: list[dict[str, Any]],
    pairs: list[dict[str, Any]] | None = None,
    *,
    old_session: Any = None,
    new_session: Any = None,
    progress_callback: Any = None,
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
    rendered_pages = 0
    total_ocr_pages = sum(
        1
        for pages in (old_pages, new_pages)
        for page in pages
        if (not page.get("textExtractable")) or bool(page.get("needsHybridOcr"))
    )
    done_ocr_pages = 0
    if progress_callback is not None and total_ocr_pages > 0:
        try:
            progress_callback("ocr", f"正在执行 OCR 与二维码识别（0/{total_ocr_pages} 页）...", 15)
        except Exception:
            pass
    try:
        for pages, sess in ((old_pages, active_old), (new_pages, active_new)):
            for page in pages:
                needs_full_ocr = not page.get("textExtractable")
                needs_hybrid_ocr = bool(page.get("needsHybridOcr"))
                repeated_bg = set(page.get("repeatedBgXrefs") or [])
                page_area = max(1.0, float(page.get("width") or 1.0) * float(page.get("height") or 1.0))
                has_local_qr_candidate = any(
                    int(img.get("xref") or 0) not in repeated_bg
                    and (
                        (max(0.0, float(img["bbox"][2]) - float(img["bbox"][0]))
                         * max(0.0, float(img["bbox"][3]) - float(img["bbox"][1]))) / page_area
                        < 0.75
                    )
                    for img in (page.get("images") or [])
                    if img.get("bbox")
                )
                needs_qr = bool(needs_full_ocr or needs_hybrid_ocr or has_local_qr_candidate)
                if not needs_full_ocr and not needs_hybrid_ocr and not needs_qr:
                    page["ocrBlocks"] = []
                    page["qrCodes"] = []
                    continue
                target_dpi = OCR_RENDER_DPI if (needs_full_ocr or needs_hybrid_ocr) else QR_RENDER_DPI
                try:
                    image = sess.render_page(int(page["pageNumber"]), target_dpi, cache=False)
                except Exception:
                    page["qrCodes"] = []
                    if needs_full_ocr or needs_hybrid_ocr:
                        page["ocrError"] = "render_failed"
                        ocr_failed = True
                    continue
                try:
                    if needs_qr:
                        if target_dpi > QR_RENDER_DPI and image.shape[0] > 0 and image.shape[1] > 0:
                            qr_scale = QR_RENDER_DPI / float(target_dpi)
                            qr_img = cv2.resize(
                                image,
                                (max(1, int(round(image.shape[1] * qr_scale))), max(1, int(round(image.shape[0] * qr_scale)))),
                                interpolation=cv2.INTER_AREA,
                            )
                            page["qrCodes"] = _decode_qr(qr_img, dpi=QR_RENDER_DPI)
                        else:
                            page["qrCodes"] = _decode_qr(image, dpi=target_dpi)
                    else:
                        page["qrCodes"] = []
                    if not needs_full_ocr and not needs_hybrid_ocr:
                        page["ocrBlocks"] = []
                    else:
                        ocr_ran = True
                        _fill_ocr(page, image, hybrid=needs_hybrid_ocr and not needs_full_ocr)
                        if page.get("ocrError"):
                            ocr_failed = True
                        done_ocr_pages += 1
                        if progress_callback is not None and total_ocr_pages > 0:
                            pct = min(72, 15 + int(57 * done_ocr_pages / total_ocr_pages))
                            try:
                                progress_callback(
                                    "ocr",
                                    f"正在执行 OCR 与二维码识别（{done_ocr_pages}/{total_ocr_pages} 页）...",
                                    pct,
                                )
                            except Exception:
                                pass
                finally:
                    del image
                    rendered_pages += 1
                    if rendered_pages % 8 == 0:
                        gc.collect()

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
        ocr_state = "degraded" if pending else "verified"
    else:
        ocr_state = "not_needed"

    if pairs:
        qr_state, _ = evaluate_qr_coverage(old_pages, new_pages, pairs)
    else:
        qr_state = "not_run"
    return qr_diffs, ocr_state, qr_state


def evaluate_qr_coverage(
    old_pages: list[dict[str, Any]],
    new_pages: list[dict[str, Any]],
    pairs: list[dict[str, Any]],
) -> tuple[str, list[dict[str, Any]]]:
    """Honest A1-4 QR coverage accounting: non-1:1 / unconfident pages never report verified."""
    if not pairs:
        if not old_pages and not new_pages:
            return "not_present", []
        return "skipped_by_mode", [
            {
                "side": "pair",
                "module": "qr",
                "reason": "qr_skipped_no_page_pairs",
                "blocking": False,
            }
        ]

    uninspected: list[dict[str, Any]] = []
    seen: set[tuple[str, int]] = set()
    confident_count = 0
    for pair in pairs:
        rel = str(pair.get("relation") or "uncertain")
        conf = bool(pair.get("confident"))
        if rel == "one_to_one" and conf:
            confident_count += 1
            continue
        if rel in {"missing", "added"}:
            continue
        is_blk = rel in {"uncertain", "unreadable"} or (rel == "one_to_one" and not conf)
        for pno in pair.get("oldPages") or ([pair["oldPage"]] if pair.get("oldPage") is not None else []):
            key = ("old", int(pno))
            if key not in seen:
                seen.add(key)
                uninspected.append(
                    {
                        "side": "old",
                        "page": int(pno),
                        "module": "qr",
                        "reason": f"qr_skipped_on_{rel}",
                        "blocking": is_blk,
                    }
                )
        for pno in pair.get("newPages") or ([pair["newPage"]] if pair.get("newPage") is not None else []):
            key = ("new", int(pno))
            if key not in seen:
                seen.add(key)
                uninspected.append(
                    {
                        "side": "new",
                        "page": int(pno),
                        "module": "qr",
                        "reason": f"qr_skipped_on_{rel}",
                        "blocking": is_blk,
                    }
                )

    if uninspected:
        return ("skipped_by_mode" if confident_count == 0 else "partially_verified"), uninspected
    return "verified", []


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
