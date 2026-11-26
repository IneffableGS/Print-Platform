from __future__ import annotations

import re
from typing import Any

import cv2
import pymupdf

from app.services.pdf_compare.graphics import _dhash_hex, enrich_document_graphics, extract_drawings, extract_images
from app.services.pdf_compare.layout import order_blocks_reading
from app.services.pdf_compare.normalize import font_key, normalize_text
from app.services.pdf_compare.session import (
    DocumentSession,
    PdfReadError,
    open_document,
    sha256_hex,
    transform_bbox,
)
from app.services.pdf_compare.tables import collect_page_tables, supplement_pdfplumber

_READABLE_CHAR = re.compile(
    r"[\u4e00-\u9fff0-9A-Za-z，。、；：！？（）()【】《》“”‘’·—\-%/@#.,:;+¥￥]"
)


def readable_character_ratio(value: str) -> float:
    compact = re.sub(r"\s+", "", value or "")
    if not compact:
        return 1.0
    good = len(_READABLE_CHAR.findall(compact))
    return good / len(compact)


def _union_bbox(rects: list[tuple[float, float, float, float]]) -> list[float] | None:
    if not rects:
        return None
    x0 = min(r[0] for r in rects)
    y0 = min(r[1] for r in rects)
    x1 = max(r[2] for r in rects)
    y1 = max(r[3] for r in rects)
    return [round(x0, 2), round(y0, 2), round(x1, 2), round(y1, 2)]


def _span_payload(span: dict[str, Any], rot_mat: Any = None) -> dict[str, Any]:
    bbox = span.get("bbox") or (0, 0, 0, 0)
    text = str(span.get("text") or "")
    return {
        "text": text,
        "bbox": transform_bbox(bbox, rot_mat),
        "font": str(span.get("font") or ""),
        "size": round(float(span.get("size") or 0), 2),
        "color": int(span.get("color") or 0),
        "flags": int(span.get("flags") or 0),
    }


def _clauses_from_block(block_text: str, spans: list[dict[str, Any]], block_bbox: list[float]) -> list[dict[str, Any]]:
    """按句读切分，并把字符区间映回 span，保留原始文字和坐标。"""
    pieces: list[tuple[int, int, dict[str, Any]]] = []
    cursor = 0
    for span in spans:
        raw = span["text"]
        pieces.append((cursor, cursor + len(raw), span))
        cursor += len(raw)
    if cursor == 0:
        return []

    clauses: list[dict[str, Any]] = []
    start = 0
    for index, char in enumerate(block_text):
        if char in "。！？；;\n" or index == len(block_text) - 1:
            end = index + 1
            raw = block_text[start:end]
            clause_start = start
            start = end
            if not normalize_text(raw):
                continue
            used = [span for s0, s1, span in pieces if s1 > clause_start and s0 < end]
            non_ws = [span for span in used if span["text"].strip()] or used
            bbox = _union_bbox([tuple(span["bbox"]) for span in used]) or block_bbox
            fonts = [span["font"] for span in non_ws if span["font"]]
            sizes = [float(span["size"]) for span in non_ws if span["size"]]
            font_keys = sorted({font_key(f) or f.lower() for f in fonts if font_key(f) or f})
            colors = sorted({f"#{int(span.get('color') or 0) & 0xFFFFFF:06x}" for span in non_ws})
            has_bold = any(
                bool(int(span.get("flags") or 0) & 16) or "bold" in str(span.get("font") or "").lower()
                for span in non_ws
            )
            clauses.append(
                {
                    "text": raw,
                    "norm": normalize_text(raw),
                    "bbox": bbox,
                    "font": fonts[0] if fonts else "",
                    "size": sizes[0] if sizes else 0,
                    "fontKeys": font_keys,
                    "sizeMin": min(sizes) if sizes else 0,
                    "sizeMax": max(sizes) if sizes else 0,
                    "colors": colors,
                    "bold": has_bold,
                }
            )
    return clauses


def _box_covered_by_blocks(image_bbox: list[float], blocks: list[dict[str, Any]]) -> bool:
    cx = (image_bbox[0] + image_bbox[2]) / 2.0
    cy = (image_bbox[1] + image_bbox[3]) / 2.0
    for block in blocks:
        b = block.get("bbox")
        if not b:
            continue
        if b[0] - 4 <= cx <= b[2] + 4 and b[1] - 4 <= cy <= b[3] + 4:
            return True
    return False


def _uncovered_image_stats(
    images: list[dict[str, Any]],
    blocks: list[dict[str, Any]],
    page_width: float,
    page_height: float,
) -> tuple[float, float]:
    page_area = max(1.0, page_width * page_height)
    uncovered_area = 0.0
    largest_single = 0.0
    for item in images:
        bbox = item.get("bbox")
        if not bbox or len(bbox) < 4:
            continue
        w = max(0.0, float(bbox[2]) - float(bbox[0]))
        h = max(0.0, float(bbox[3]) - float(bbox[1]))
        if w < 12.0 or h < 12.0:
            continue
        if not _box_covered_by_blocks(bbox, blocks):
            area = w * h
            uncovered_area += area
            if w >= 100.0 and h >= 80.0 and area > largest_single:
                largest_single = area
    return min(1.0, uncovered_area / page_area), min(1.0, largest_single / page_area)


def _uncovered_image_ratio(
    images: list[dict[str, Any]],
    blocks: list[dict[str, Any]],
    page_width: float,
    page_height: float,
) -> float:
    return _uncovered_image_stats(images, blocks, page_width, page_height)[0]


def _build_line_text(blocks: list[dict[str, Any]]) -> str:
    """Construct horizontal reading lines ordered top-to-bottom, left-to-right for field extraction."""
    spans: list[tuple[float, float, str]] = []
    for block in blocks:
        for span in block.get("spans") or []:
            txt = str(span.get("text") or "").strip()
            bbox = span.get("bbox")
            if txt and bbox:
                spans.append((float(bbox[0]), float(bbox[1]), txt))
    if not spans:
        return "\n".join(str(b.get("text") or "") for b in blocks)
    spans.sort(key=lambda item: (item[1], item[0]))
    lines: list[list[tuple[float, float, str]]] = []
    for x, y, txt in spans:
        if lines and abs(lines[-1][0][1] - y) <= 4.5:
            lines[-1].append((x, y, txt))
        else:
            lines.append([(x, y, txt)])
    out_lines: list[str] = []
    for grp in lines:
        grp.sort(key=lambda item: item[0])
        out_lines.append(" ".join(item[2] for item in grp))
    return "\n".join(out_lines)


def _page_visual_hash(
    page_number: int,
    images: list[dict[str, Any]],
    page_width: float,
    page_height: float,
    session: DocumentSession | None,
) -> str:
    page_area = max(1.0, page_width * page_height)
    dominant: list[tuple[float, str]] = []
    for img in images:
        bbox = img.get("bbox")
        dhash = img.get("dhash") or ""
        if not bbox or len(bbox) < 4 or not dhash:
            continue
        area = max(0.0, float(bbox[2]) - float(bbox[0])) * max(0.0, float(bbox[3]) - float(bbox[1]))
        if area / page_area >= 0.35:
            dominant.append((area, str(dhash)))
    if dominant:
        dominant.sort(reverse=True)
        return dominant[0][1]
    if session is None:
        return ""
    try:
        bgr = session.render_page(page_number, 72)
        return _dhash_hex(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
    except Exception:
        return ""


def _join_block_lines(raw_lines: list[dict[str, Any]], rot_mat: Any, fonts: set[str], block_bbox: list[float]) -> tuple[str, list[dict[str, Any]]]:
    kept_lines: list[tuple[str, list[float], list[dict[str, Any]]]] = []
    for line in raw_lines:
        last_kept: dict[str, Any] | None = None
        line_spans: list[dict[str, Any]] = []
        for span in line.get("spans") or []:
            payload = _span_payload(span, rot_mat=rot_mat)
            if not payload["text"]:
                continue
            # 消除老打印引擎双描边伪粗体产生的重叠重复文字
            if (
                last_kept is not None
                and payload["text"].strip()
                and payload["text"].strip() == last_kept["text"].strip()
                and abs(payload["bbox"][0] - last_kept["bbox"][0]) <= 2.0
                and abs(payload["bbox"][1] - last_kept["bbox"][1]) <= 2.0
            ):
                continue
            line_spans.append(payload)
            last_kept = payload
            if payload["font"]:
                fonts.add(payload["font"])
        if not line_spans:
            continue
        line_txt = "".join(s["text"] for s in line_spans)
        lbox = _union_bbox([tuple(s["bbox"]) for s in line_spans]) or block_bbox
        kept_lines.append((line_txt, lbox, line_spans))

    if not kept_lines:
        return "", []

    block_x0 = float(block_bbox[0])
    block_w = max(0.0, float(block_bbox[2]) - block_x0)
    spans_out: list[dict[str, Any]] = []
    text_parts: list[str] = []
    for idx, (ltxt, lbox, lspans) in enumerate(kept_lines):
        if idx > 0:
            prev_txt, prev_box, prev_spans = kept_lines[idx - 1]
            prev_stripped = prev_txt.rstrip()
            line_size = max([float(s.get("size") or 0) for s in prev_spans] or [10.0])
            v_gap = float(lbox[1]) - float(prev_box[3])
            is_wrapped_prose = (
                block_w >= 160.0
                and float(prev_box[2]) >= block_x0 + 0.82 * block_w
                and bool(prev_stripped)
                and prev_stripped[-1] not in "。！？；;：:)"
                and v_gap <= max(6.0, 0.6 * line_size)
            )
            if not is_wrapped_prose and spans_out:
                spans_out[-1] = {**spans_out[-1], "text": spans_out[-1]["text"] + "\n"}
                text_parts.append("\n")
        text_parts.append(ltxt)
        spans_out.extend(lspans)
    return "".join(text_parts), spans_out


def extract_page(
    page: pymupdf.Page,
    page_number: int,
    doc: pymupdf.Document | None = None,
    session: DocumentSession | None = None,
) -> dict[str, Any]:
    error = ""
    rot_mat = page.rotation_matrix if (int(page.rotation or 0) % 360 != 0) else None
    try:
        text_dict = page.get_text("dict")
    except Exception as exc:
        text_dict = {"blocks": []}
        error = f"第 {page_number} 页文字提取失败：{type(exc).__name__}"

    drawings: list[dict[str, Any]] = []
    images: list[dict[str, Any]] = []
    try:
        drawings = extract_drawings(page, rot_mat=rot_mat)
        drawing_count = len(drawings)
    except Exception:
        drawing_count = 0
        error = error or f"第 {page_number} 页矢量枚举失败"
    try:
        if doc is not None:
            img_cache = session.image_cache if session is not None else None
            images = extract_images(page, doc, rot_mat=rot_mat, image_cache=img_cache)
            image_count = len(images)
        else:
            image_count = len(page.get_images(full=True) or [])
    except Exception:
        image_count = 0
        error = error or f"第 {page_number} 页图片枚举失败"

    rect = page.rect
    page_width = round(float(rect.width), 2)
    page_height = round(float(rect.height), 2)

    blocks: list[dict[str, Any]] = []
    fonts: set[str] = set()
    for raw in text_dict.get("blocks") or []:
        if int(raw.get("type") or 0) != 0:
            continue
        raw_bbox = raw.get("bbox")
        if raw_bbox:
            block_bbox = transform_bbox(raw_bbox, rot_mat)
        else:
            block_bbox = [0.0, 0.0, 0.0, 0.0]
        text, spans = _join_block_lines(raw.get("lines") or [], rot_mat, fonts, block_bbox)
        if not spans or not normalize_text(text):
            continue
        if not raw_bbox:
            block_bbox = spans[0]["bbox"]
        blocks.append(
            {
                "text": text,
                "norm": normalize_text(text),
                "bbox": block_bbox,
                "spans": spans,
                "clauses": _clauses_from_block(text, spans, block_bbox),
            }
        )

    blocks, column_count = order_blocks_reading(blocks, page_width, page_height)
    raw_text = "\n".join(block["text"] for block in blocks)
    compact_len = len(re.sub(r"\s+", "", raw_text))
    readable_ratio = readable_character_ratio(raw_text)
    garbled_native = compact_len >= 20 and readable_ratio < 0.65

    if garbled_native:
        # 损坏 ToUnicode/CMap 的乱码原生层不可采信，置空后强制交由 PaddleOCR 兜底
        blocks = []
        raw_text = ""
        norm_text = ""
        line_text = ""
        char_count = 0
        text_extractable = False
        column_count = 1
        tables: list[dict[str, Any]] = []
        table_error = ""
    else:
        norm_text = normalize_text(raw_text)
        line_text = _build_line_text(blocks) if blocks else ""
        char_count = len(norm_text)
        text_extractable = char_count > 0
        tables, table_error = collect_page_tables(page, blocks, rot_mat=rot_mat)

    uncovered_ratio, largest_uncovered = _uncovered_image_stats(
        images, blocks, float(rect.width), float(rect.height)
    )
    needs_hybrid_ocr = bool(
        text_extractable
        and (
            (uncovered_ratio >= 0.30 and char_count < 120)
            or (uncovered_ratio >= 0.28 and largest_uncovered >= 0.18)
        )
    )
    visual_hash = ""
    if not text_extractable and (image_count > 0 or drawing_count > 0):
        visual_hash = _page_visual_hash(page_number, images, float(rect.width), float(rect.height), session)

    return {
        "pageNumber": page_number,
        "width": page_width,
        "height": page_height,
        "rotation": int(page.rotation or 0),
        "charCount": char_count,
        "imageCount": image_count,
        "drawingCount": drawing_count,
        "drawings": drawings,
        "images": images,
        "fonts": sorted(fonts),
        "columnCount": column_count,
        "textExtractable": text_extractable,
        "garbledNativeText": garbled_native,
        "readableRatio": round(readable_ratio, 4),
        "uncoveredImageRatio": round(uncovered_ratio, 4),
        "needsHybridOcr": needs_hybrid_ocr,
        "pageVisualHash": visual_hash,
        "error": error,
        "blocks": blocks,
        "tables": tables,
        "tableError": table_error,
        "rawText": raw_text,
        "lineText": line_text,
        "normText": norm_text,
    }


def _fast_line_text(page: pymupdf.Page) -> str:
    words = page.get_text("words") or []
    if not words:
        return page.get_text("text") or ""
    rot_mat = page.rotation_matrix
    transformed: list[tuple[float, float, str]] = []
    for w in words:
        txt = str(w[4] or "").strip()
        if not txt:
            continue
        pt = pymupdf.Point(float(w[0]), float(w[1])) * rot_mat
        transformed.append((pt.x, pt.y, txt))
    transformed.sort(key=lambda item: (item[1], item[0]))
    lines: list[list[tuple[float, float, str]]] = []
    for x, y, txt in transformed:
        if lines and abs(lines[-1][0][1] - y) <= 4.5:
            lines[-1].append((x, y, txt))
        else:
            lines.append([(x, y, txt)])
    out: list[str] = []
    for grp in lines:
        grp.sort(key=lambda item: item[0])
        deduped: list[tuple[float, float, str]] = []
        for x, y, txt in grp:
            if any(
                prev_txt == txt and abs(prev_x - x) <= 6.0 and abs(prev_y - y) <= 3.0
                for prev_x, prev_y, prev_txt in deduped
            ):
                continue
            deduped.append((x, y, txt))
        out.append(" ".join(item[2] for item in deduped))
    return "\n".join(out)


def extract_identical_fast(
    data: bytes,
    *,
    session: DocumentSession | None = None,
    include_page_texts: bool = False,
) -> dict[str, Any]:
    """Lightweight preflight+text extraction for byte-identical multi-page PDFs (skips table/pixmap work)."""
    own_session = session is None
    active_session = session or DocumentSession(data)
    try:
        doc = active_session.doc
        pages: list[dict[str, Any]] = []
        for idx, page in enumerate(doc):
            page_no = idx + 1
            rect = page.rect
            line_text = _fast_line_text(page) if include_page_texts else (page.get_text("text") or "")
            raw_text = line_text
            norm_text = normalize_text(raw_text)
            char_count = len(norm_text)
            compact_len = len(re.sub(r"\s+", "", raw_text))
            readable_ratio = readable_character_ratio(raw_text)
            garbled_native = compact_len >= 20 and readable_ratio < 0.65
            try:
                image_count = len(page.get_images(full=True) or [])
            except Exception:
                image_count = 0
            pages.append(
                {
                    "pageNumber": page_no,
                    "width": round(float(rect.width), 2),
                    "height": round(float(rect.height), 2),
                    "rotation": int(page.rotation or 0),
                    "charCount": 0 if garbled_native else char_count,
                    "imageCount": image_count,
                    "drawingCount": 0,
                    "drawings": [],
                    "images": [],
                    "fonts": [],
                    "columnCount": 1,
                    "textExtractable": (not garbled_native) and char_count > 0,
                    "garbledNativeText": garbled_native,
                    "readableRatio": round(readable_ratio, 4),
                    "uncoveredImageRatio": 0.0,
                    "needsHybridOcr": False,
                    "pageVisualHash": "",
                    "error": "",
                    "blocks": [],
                    "tables": [],
                    "tableError": "",
                    "rawText": "" if garbled_native else raw_text,
                    "lineText": "" if garbled_native else line_text,
                    "normText": "" if garbled_native else norm_text,
                    "ocrBlocks": [],
                    "qrCodes": [],
                }
            )
        meta = doc.metadata or {}
        version = str(meta.get("format") or "")
        return {
            "ok": True,
            "error": "",
            "sha256": sha256_hex(data),
            "size": len(data),
            "pageCount": doc.page_count,
            "pdfVersion": version,
            "metadata": {
                "format": version,
                "title": str(meta.get("title") or ""),
                "creator": str(meta.get("creator") or ""),
                "producer": str(meta.get("producer") or ""),
            },
            "pages": pages,
        }
    finally:
        if own_session:
            active_session.close()


def extract_document(data: bytes, *, session: DocumentSession | None = None) -> dict[str, Any]:
    own_session = session is None
    active_session = session or DocumentSession(data)
    try:
        doc = active_session.doc
        pages = [extract_page(page, index + 1, doc, session=active_session) for index, page in enumerate(doc)]
        supplement_pdfplumber(data, pages)
        enrich_document_graphics(data, pages)
        meta = doc.metadata or {}
        version = str(meta.get("format") or "")
        return {
            "ok": True,
            "error": "",
            "sha256": sha256_hex(data),
            "size": len(data),
            "pageCount": doc.page_count,
            "pdfVersion": version,
            "metadata": {
                "format": version,
                "title": str(meta.get("title") or ""),
                "creator": str(meta.get("creator") or ""),
                "producer": str(meta.get("producer") or ""),
            },
            "pages": pages,
        }
    finally:
        if own_session:
            active_session.close()


def preflight_view(document: dict[str, Any]) -> dict[str, Any]:
    pages = document.get("pages") or []
    font_names = sorted({font_key(name) or name for page in pages for name in page.get("fonts") or []})
    return {
        "ok": True,
        "error": "",
        "sha256": document.get("sha256") or "",
        "size": document.get("size") or 0,
        "pageCount": document.get("pageCount") or 0,
        "pdfVersion": document.get("pdfVersion") or "",
        "metadata": document.get("metadata") or {},
        "nativeTextPages": sum(1 for page in pages if page.get("textExtractable")),
        "imageCount": sum(int(page.get("imageCount") or 0) for page in pages),
        "drawingCount": sum(int(page.get("drawingCount") or 0) for page in pages),
        "fonts": font_names,
        "pages": [
            {
                "pageNumber": page["pageNumber"],
                "width": page["width"],
                "height": page["height"],
                "rotation": page["rotation"],
                "charCount": page["charCount"],
                "imageCount": page["imageCount"],
                "drawingCount": page["drawingCount"],
                "tableCount": len(page.get("tables") or []),
                "tableError": page.get("tableError") or "",
                "columnCount": int(page.get("columnCount") or 1),
                "fonts": [font_key(name) or name for name in page.get("fonts") or []],
                "textExtractable": page["textExtractable"],
                "garbledNativeText": bool(page.get("garbledNativeText")),
                "needsHybridOcr": bool(page.get("needsHybridOcr")),
                "error": page.get("error") or "",
            }
            for page in pages
        ],
    }


def failed_document(data: bytes, reason: str) -> dict[str, Any]:
    return {
        "ok": False,
        "error": reason,
        "sha256": sha256_hex(data) if data else "",
        "size": len(data),
        "pageCount": 0,
        "pdfVersion": "",
        "metadata": {},
        "pages": [],
    }
