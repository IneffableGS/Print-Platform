from __future__ import annotations

import hashlib
from typing import Any

import pymupdf

from app.services.pdf_compare.graphics import enrich_document_graphics
from app.services.pdf_compare.normalize import font_key, normalize_text
from app.services.pdf_compare.tables import collect_page_tables, supplement_pdfplumber


class PdfReadError(Exception):
    """文件打不开或不是可解析的 PDF。调用方必须记成无法判定，不能当成一致。"""


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def open_document(data: bytes) -> pymupdf.Document:
    if not data or not data.startswith(b"%PDF"):
        raise PdfReadError("文件头不是 %PDF，无法按 PDF 解析")
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise PdfReadError(f"PyMuPDF 无法打开文件：{type(exc).__name__}") from exc
    if doc.is_encrypted and not doc.authenticate(""):
        doc.close()
        raise PdfReadError("PDF 需要打开密码，当前阶段不解密")
    if doc.page_count < 1:
        doc.close()
        raise PdfReadError("PDF 没有页面")
    return doc


def _union_bbox(rects: list[tuple[float, float, float, float]]) -> list[float] | None:
    if not rects:
        return None
    x0 = min(r[0] for r in rects)
    y0 = min(r[1] for r in rects)
    x1 = max(r[2] for r in rects)
    y1 = max(r[3] for r in rects)
    return [round(x0, 2), round(y0, 2), round(x1, 2), round(y1, 2)]


def _span_payload(span: dict[str, Any]) -> dict[str, Any]:
    bbox = span.get("bbox") or (0, 0, 0, 0)
    text = str(span.get("text") or "")
    return {
        "text": text,
        "bbox": [round(float(bbox[0]), 2), round(float(bbox[1]), 2), round(float(bbox[2]), 2), round(float(bbox[3]), 2)],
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
            bbox = _union_bbox([tuple(span["bbox"]) for span in used]) or block_bbox
            fonts = [span["font"] for span in used if span["font"]]
            sizes = [span["size"] for span in used if span["size"]]
            clauses.append(
                {
                    "text": raw,
                    "norm": normalize_text(raw),
                    "bbox": bbox,
                    "font": fonts[0] if fonts else "",
                    "size": sizes[0] if sizes else 0,
                }
            )
    return clauses


def extract_page(page: pymupdf.Page, page_number: int) -> dict[str, Any]:
    error = ""
    try:
        text_dict = page.get_text("dict")
    except Exception as exc:
        text_dict = {"blocks": []}
        error = f"第 {page_number} 页文字提取失败：{type(exc).__name__}"
    try:
        image_count = len(page.get_images(full=True) or [])
    except Exception:
        image_count = 0
        error = error or f"第 {page_number} 页图片枚举失败"
    try:
        drawing_count = len(page.get_drawings() or [])
    except Exception:
        drawing_count = 0
        error = error or f"第 {page_number} 页矢量枚举失败"

    blocks: list[dict[str, Any]] = []
    fonts: set[str] = set()
    for raw in text_dict.get("blocks") or []:
        if int(raw.get("type") or 0) != 0:
            continue
        spans: list[dict[str, Any]] = []
        for line in raw.get("lines") or []:
            for span in line.get("spans") or []:
                payload = _span_payload(span)
                if payload["text"]:
                    spans.append(payload)
                    if payload["font"]:
                        fonts.add(payload["font"])
        if not spans:
            continue
        text = "".join(span["text"] for span in spans)
        if not normalize_text(text):
            continue
        bbox = raw.get("bbox") or spans[0]["bbox"]
        block_bbox = [round(float(bbox[0]), 2), round(float(bbox[1]), 2), round(float(bbox[2]), 2), round(float(bbox[3]), 2)]
        blocks.append(
            {
                "text": text,
                "norm": normalize_text(text),
                "bbox": block_bbox,
                "spans": spans,
                "clauses": _clauses_from_block(text, spans, block_bbox),
            }
        )
    blocks.sort(key=lambda item: (item["bbox"][1], item["bbox"][0]))
    raw_text = "\n".join(block["text"] for block in blocks)
    tables, table_error = collect_page_tables(page, blocks)
    rect = page.rect
    return {
        "pageNumber": page_number,
        "width": round(float(rect.width), 2),
        "height": round(float(rect.height), 2),
        "rotation": int(page.rotation or 0),
        "charCount": len(normalize_text(raw_text)),
        "imageCount": image_count,
        "drawingCount": drawing_count,
        "fonts": sorted(fonts),
        "textExtractable": len(normalize_text(raw_text)) > 0,
        "error": error,
        "blocks": blocks,
        "tables": tables,
        "tableError": table_error,
        "rawText": raw_text,
        "normText": normalize_text(raw_text),
    }


def extract_document(data: bytes) -> dict[str, Any]:
    doc = open_document(data)
    try:
        pages = [extract_page(page, index + 1) for index, page in enumerate(doc)]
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
        doc.close()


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
                "fonts": [font_key(name) or name for name in page.get("fonts") or []],
                "textExtractable": page["textExtractable"],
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
