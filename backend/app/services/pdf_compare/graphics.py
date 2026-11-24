from __future__ import annotations

import hashlib
from typing import Any

import pymupdf

from app.services.pdf_compare.text_diff import _make


def _iou(left: list[float], right: list[float]) -> float:
    x0 = max(left[0], right[0])
    y0 = max(left[1], right[1])
    x1 = min(left[2], right[2])
    y1 = min(left[3], right[3])
    inter = max(0.0, x1 - x0) * max(0.0, y1 - y0)
    if inter <= 0:
        return 0.0
    area_left = max(0.0, left[2] - left[0]) * max(0.0, left[3] - left[1])
    area_right = max(0.0, right[2] - right[0]) * max(0.0, right[3] - right[1])
    union = area_left + area_right - inter
    return inter / union if union else 0.0


def _color_key(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        return ",".join(f"{float(item):.3f}" for item in value[:4])
    return str(value)


def extract_drawings(page: pymupdf.Page) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    try:
        drawings = page.get_drawings() or []
    except Exception:
        return items
    for drawing in drawings:
        rect = drawing.get("rect")
        if not rect:
            continue
        bbox = [round(float(rect.x0), 2), round(float(rect.y0), 2), round(float(rect.x1), 2), round(float(rect.y1), 2)]
        if bbox[2] - bbox[0] < 0.5 and bbox[3] - bbox[1] < 0.5:
            continue
        items.append(
            {
                "bbox": bbox,
                "stroke": _color_key(drawing.get("color")),
                "fill": _color_key(drawing.get("fill")),
                "width": round(float(drawing.get("width") or 0), 3),
                "type": str(drawing.get("type") or ""),
                "items": len(drawing.get("items") or []),
            }
        )
    return items


def extract_images(page: pymupdf.Page, doc: pymupdf.Document) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    try:
        images = page.get_images(full=True) or []
    except Exception:
        return items
    for index, info in enumerate(images):
        xref = int(info[0])
        try:
            rects = page.get_image_rects(xref) or []
        except Exception:
            rects = []
        if not rects:
            continue
        try:
            pix = pymupdf.Pixmap(doc, xref)
            if pix.n > 4:
                pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
            digest = hashlib.sha256(pix.tobytes("png")).hexdigest()
            width, height = pix.width, pix.height
            pix = None
        except Exception:
            digest = ""
            width = height = 0
        for rect in rects:
            bbox = [round(float(rect.x0), 2), round(float(rect.y0), 2), round(float(rect.x1), 2), round(float(rect.y1), 2)]
            items.append(
                {
                    "bbox": bbox,
                    "xref": xref,
                    "sha256": digest,
                    "width": width,
                    "height": height,
                    "index": index,
                }
            )
    return items


def enrich_document_graphics(data: bytes, pages: list[dict[str, Any]]) -> None:
    doc = pymupdf.open(stream=data, filetype="pdf")
    try:
        for page_data in pages:
            page = doc[int(page_data["pageNumber"]) - 1]
            drawings = extract_drawings(page)
            images = extract_images(page, doc)
            page_data["drawings"] = drawings
            page_data["images"] = images
            page_data["drawingCount"] = len(drawings)
            page_data["imageCount"] = len(images)
    finally:
        doc.close()


def _page_size(page: dict[str, Any]) -> tuple[float, float]:
    return (float(page["width"]), float(page["height"]))


def _match_by_iou(left: list[dict[str, Any]], right: list[dict[str, Any]], threshold: float = 0.45) -> tuple[list[tuple[int, int]], list[int], list[int]]:
    candidates: list[tuple[float, int, int]] = []
    for i, item in enumerate(left):
        for j, other in enumerate(right):
            score = _iou(item["bbox"], other["bbox"])
            if score >= threshold:
                candidates.append((score, i, j))
    candidates.sort(reverse=True)
    used_left: set[int] = set()
    used_right: set[int] = set()
    pairs: list[tuple[int, int]] = []
    for _score, i, j in candidates:
        if i in used_left or j in used_right:
            continue
        used_left.add(i)
        used_right.add(j)
        pairs.append((i, j))
    missing = [index for index in range(len(left)) if index not in used_left]
    added = [index for index in range(len(right)) if index not in used_right]
    return pairs, missing, added


def diff_graphics(
    old_pages: list[dict[str, Any]],
    new_pages: list[dict[str, Any]],
    pairs: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    old_map = {int(page["pageNumber"]): page for page in old_pages}
    new_map = {int(page["pageNumber"]): page for page in new_pages}
    diffs: list[dict[str, Any]] = []
    for pair in pairs:
        if pair["relation"] != "one_to_one" or not pair.get("confident"):
            continue
        old_page = old_map[pair["oldPage"]]
        new_page = new_map[pair["newPage"]]
        diffs.extend(_diff_page_drawings(old_page, new_page))
        diffs.extend(_diff_page_images(old_page, new_page))
    return diffs


def _diff_page_drawings(old_page: dict[str, Any], new_page: dict[str, Any]) -> list[dict[str, Any]]:
    left = list(old_page.get("drawings") or [])
    right = list(new_page.get("drawings") or [])
    if not left and not right:
        return []
    # Dense vector pages: region summary instead of thousands of path diffs.
    if len(left) > 80 or len(right) > 80:
        return _dense_drawing_diff(old_page, new_page, left, right)
    pairs, missing, added = _match_by_iou(left, right, 0.4)
    diffs: list[dict[str, Any]] = []
    old_size = _page_size(old_page)
    new_size = _page_size(new_page)
    for index in missing[:40]:
        item = left[index]
        diffs.append(
            _make(
                "graphic",
                "medium",
                0.8,
                True,
                old_page["pageNumber"],
                new_page["pageNumber"],
                f"矢量 {item.get('type') or 'path'} w={item.get('width')}",
                "",
                item["bbox"],
                None,
                old_size,
                new_size,
                "pymupdf-drawing",
                {"kind": "missing_drawing", "stroke": item.get("stroke"), "fill": item.get("fill"), "width": item.get("width")},
            )
        )
    for index in added[:40]:
        item = right[index]
        diffs.append(
            _make(
                "graphic",
                "medium",
                0.8,
                True,
                old_page["pageNumber"],
                new_page["pageNumber"],
                "",
                f"矢量 {item.get('type') or 'path'} w={item.get('width')}",
                None,
                item["bbox"],
                old_size,
                new_size,
                "pymupdf-drawing",
                {"kind": "added_drawing", "stroke": item.get("stroke"), "fill": item.get("fill"), "width": item.get("width")},
            )
        )
    for i, j in pairs:
        left_item = left[i]
        right_item = right[j]
        changed = []
        if left_item.get("stroke") != right_item.get("stroke"):
            changed.append("stroke")
        if left_item.get("fill") != right_item.get("fill"):
            changed.append("fill")
        if abs(float(left_item.get("width") or 0) - float(right_item.get("width") or 0)) > 0.15:
            changed.append("width")
        if not changed:
            continue
        diffs.append(
            _make(
                "graphic",
                "medium",
                0.86,
                True,
                old_page["pageNumber"],
                new_page["pageNumber"],
                f"stroke={left_item.get('stroke')} fill={left_item.get('fill')} w={left_item.get('width')}",
                f"stroke={right_item.get('stroke')} fill={right_item.get('fill')} w={right_item.get('width')}",
                left_item["bbox"],
                right_item["bbox"],
                old_size,
                new_size,
                "pymupdf-drawing",
                {"kind": "drawing_attr", "changed": changed},
            )
        )
    return diffs


def _dense_drawing_diff(old_page, new_page, left, right) -> list[dict[str, Any]]:
    left_box = _union([item["bbox"] for item in left])
    right_box = _union([item["bbox"] for item in right])
    count_delta = abs(len(left) - len(right))
    if count_delta <= max(3, int(0.05 * max(len(left), len(right), 1))) and _iou(left_box or [0, 0, 1, 1], right_box or [0, 0, 1, 1]) >= 0.85:
        return []
    return [
        _make(
            "graphic",
            "medium",
            0.78,
            True,
            old_page["pageNumber"],
            new_page["pageNumber"],
            f"矢量对象 {len(left)} 个",
            f"矢量对象 {len(right)} 个",
            left_box,
            right_box,
            _page_size(old_page),
            _page_size(new_page),
            "pymupdf-drawing-dense",
            {"kind": "dense_drawing_mismatch", "oldCount": len(left), "newCount": len(right)},
        )
    ]


def _union(boxes: list[list[float]]) -> list[float] | None:
    if not boxes:
        return None
    return [
        min(box[0] for box in boxes),
        min(box[1] for box in boxes),
        max(box[2] for box in boxes),
        max(box[3] for box in boxes),
    ]


def _diff_page_images(old_page: dict[str, Any], new_page: dict[str, Any]) -> list[dict[str, Any]]:
    left = list(old_page.get("images") or [])
    right = list(new_page.get("images") or [])
    if not left and not right:
        return []
    pairs, missing, added = _match_by_iou(left, right, 0.35)
    diffs: list[dict[str, Any]] = []
    old_size = _page_size(old_page)
    new_size = _page_size(new_page)
    for index in missing:
        item = left[index]
        diffs.append(
            _make(
                "graphic",
                "high",
                0.88,
                True,
                old_page["pageNumber"],
                new_page["pageNumber"],
                f"图片 {item.get('width')}x{item.get('height')}",
                "",
                item["bbox"],
                None,
                old_size,
                new_size,
                "pymupdf-image",
                {"kind": "missing_image", "sha256": item.get("sha256")},
            )
        )
    for index in added:
        item = right[index]
        diffs.append(
            _make(
                "graphic",
                "high",
                0.88,
                True,
                old_page["pageNumber"],
                new_page["pageNumber"],
                "",
                f"图片 {item.get('width')}x{item.get('height')}",
                None,
                item["bbox"],
                old_size,
                new_size,
                "pymupdf-image",
                {"kind": "added_image", "sha256": item.get("sha256")},
            )
        )
    for i, j in pairs:
        left_item = left[i]
        right_item = right[j]
        if left_item.get("sha256") and right_item.get("sha256") and left_item["sha256"] == right_item["sha256"]:
            continue
        if left_item.get("sha256") == right_item.get("sha256"):
            continue
        diffs.append(
            _make(
                "graphic",
                "high",
                0.9,
                True,
                old_page["pageNumber"],
                new_page["pageNumber"],
                left_item.get("sha256", "")[:12],
                right_item.get("sha256", "")[:12],
                left_item["bbox"],
                right_item["bbox"],
                old_size,
                new_size,
                "pymupdf-image",
                {
                    "kind": "image_content",
                    "oldSha256": left_item.get("sha256"),
                    "newSha256": right_item.get("sha256"),
                },
            )
        )
    return diffs
