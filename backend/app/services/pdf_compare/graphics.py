from __future__ import annotations

import hashlib
from typing import Any

import cv2
import numpy as np
import pymupdf

from app.services.pdf_compare.anchors import compute_page_anchor_bands, lookup_anchor_shift
from app.services.pdf_compare.session import norm_iou, raw_iou, transform_bbox
from app.services.pdf_compare.text_diff import _make


def _iou(left: list[float], right: list[float]) -> float:
    return raw_iou(left, right)


def _color_key(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        return ",".join(f"{float(item):.3f}" for item in value[:4])
    return str(value)


def _dhash_hex(rgb_img: np.ndarray) -> str:
    gray = cv2.cvtColor(rgb_img, cv2.COLOR_RGB2GRAY)
    resized = cv2.resize(gray, (9, 8), interpolation=cv2.INTER_AREA)
    diff = resized[:, 1:] > resized[:, :-1]
    value = 0
    for bit in diff.flatten():
        value = (value << 1) | int(bool(bit))
    return f"{value:016x}"


def _thumb_ssim(left_thumb: np.ndarray, right_thumb: np.ndarray) -> float:
    left_g = cv2.cvtColor(left_thumb, cv2.COLOR_RGB2GRAY).astype(np.float64)
    right_g = cv2.cvtColor(right_thumb, cv2.COLOR_RGB2GRAY).astype(np.float64)
    c1 = (0.01 * 255) ** 2
    c2 = (0.03 * 255) ** 2
    mu_x = cv2.GaussianBlur(left_g, (5, 5), 1.0)
    mu_y = cv2.GaussianBlur(right_g, (5, 5), 1.0)
    sigma_x = cv2.GaussianBlur(left_g * left_g, (5, 5), 1.0) - mu_x * mu_x
    sigma_y = cv2.GaussianBlur(right_g * right_g, (5, 5), 1.0) - mu_y * mu_y
    sigma_xy = cv2.GaussianBlur(left_g * right_g, (5, 5), 1.0) - mu_x * mu_y
    num = (2 * mu_x * mu_y + c1) * (2 * sigma_xy + c2)
    den = (mu_x * mu_x + mu_y * mu_y + c1) * (sigma_x + sigma_y + c2)
    return float(np.mean(num / (den + 1e-12)))


_THUMB_SIZE = 128


def _images_perceptually_similar(left_item: dict[str, Any], right_item: dict[str, Any]) -> bool:
    l_sha = left_item.get("sha256") or ""
    r_sha = right_item.get("sha256") or ""
    if l_sha and l_sha == r_sha:
        return True
    if not l_sha and not r_sha:
        # Both sides are undecodable/mask-only xrefs (no RGB samples); defer visual verification to compare_visual.
        return True
    l_dhash = left_item.get("dhash")
    r_dhash = right_item.get("dhash")
    l_thumb = left_item.get("thumb")
    r_thumb = right_item.get("thumb")
    if not (l_dhash and r_dhash and isinstance(l_thumb, np.ndarray) and isinstance(r_thumb, np.ndarray)):
        return False
    if l_thumb.shape != r_thumb.shape:
        r_thumb = cv2.resize(r_thumb, (l_thumb.shape[1], l_thumb.shape[0]), interpolation=cv2.INTER_AREA)
    hamming = (int(l_dhash, 16) ^ int(r_dhash, 16)).bit_count()
    if hamming > 6:
        return False
    abs_diff = cv2.absdiff(l_thumb, r_thumb)
    mad = float(np.mean(abs_diff))
    if mad > 6.0:
        return False
    # Guard against localized text/number/stamp changes inside large embedded images
    # that get diluted in global mean/SSIM: inspect blurred local-patch peak delta.
    gray_diff = cv2.cvtColor(abs_diff, cv2.COLOR_RGB2GRAY)
    local_peak = float(np.max(cv2.GaussianBlur(gray_diff.astype(np.float32), (5, 5), 1.0)))
    if local_peak >= 16.0:
        return False
    strong_ratio = float(np.count_nonzero(gray_diff >= 24)) / float(max(1, gray_diff.size))
    if strong_ratio >= 0.0015:
        return False
    return _thumb_ssim(l_thumb, r_thumb) >= 0.96


def extract_drawings(
    page: pymupdf.Page,
    rot_mat: pymupdf.Matrix | None = None,
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    try:
        drawings = page.get_drawings() or []
    except Exception:
        return items
    for drawing in drawings:
        rect = drawing.get("rect")
        if not rect:
            continue
        bbox = transform_bbox((rect.x0, rect.y0, rect.x1, rect.y1), rot_mat)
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


def extract_images(
    page: pymupdf.Page,
    doc: pymupdf.Document,
    rot_mat: pymupdf.Matrix | None = None,
    *,
    image_cache: dict[int, dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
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
        cached = image_cache.get(xref) if image_cache is not None else None
        if cached is not None:
            digest = cached["sha256"]
            dhash = cached["dhash"]
            thumb = cached["thumb"]
            width = cached["width"]
            height = cached["height"]
        else:
            try:
                pix = pymupdf.Pixmap(doc, xref)
                if pix.colorspace is None:
                    # Image mask without colorspace: skip raw colorspace conversion; visual layer verifies rendered output.
                    pix = None
                    digest = ""
                    dhash = ""
                    thumb = None
                    width = height = 0
                else:
                    if pix.alpha:
                        pix = pymupdf.Pixmap(pix, 0)
                    if pix.colorspace is not None and pix.n != 3:
                        pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
                    width, height = pix.width, pix.height
                    samples = pix.samples
                    digest = hashlib.sha256(f"{width}x{height}:".encode("ascii") + samples).hexdigest()
                    rgb = np.frombuffer(samples, dtype=np.uint8).reshape(height, width, 3)
                    thumb = cv2.resize(rgb, (_THUMB_SIZE, _THUMB_SIZE), interpolation=cv2.INTER_AREA).copy()
                    dhash = _dhash_hex(rgb)
                    pix = None
            except Exception:
                digest = ""
                dhash = ""
                thumb = None
                width = height = 0
            if image_cache is not None:
                image_cache[xref] = {
                    "sha256": digest,
                    "dhash": dhash,
                    "thumb": thumb,
                    "width": width,
                    "height": height,
                }
        for rect in rects:
            bbox = transform_bbox((rect.x0, rect.y0, rect.x1, rect.y1), rot_mat)
            items.append(
                {
                    "bbox": bbox,
                    "xref": xref,
                    "sha256": digest,
                    "dhash": dhash,
                    "thumb": thumb,
                    "width": width,
                    "height": height,
                    "index": index,
                }
            )
    return items


def enrich_document_graphics(data: bytes, pages: list[dict[str, Any]]) -> None:
    pending = [p for p in pages if "drawings" not in p or "images" not in p]
    if not pending:
        return
    doc = pymupdf.open(stream=data, filetype="pdf")
    cache: dict[int, dict[str, Any]] = {}
    try:
        for page_data in pending:
            page = doc[int(page_data["pageNumber"]) - 1]
            rot_mat = page.rotation_matrix if (int(page.rotation or 0) % 360 != 0) else None
            drawings = extract_drawings(page, rot_mat=rot_mat)
            images = extract_images(page, doc, rot_mat=rot_mat, image_cache=cache)
            page_data["drawings"] = drawings
            page_data["images"] = images
            page_data["drawingCount"] = len(drawings)
            page_data["imageCount"] = len(images)
    finally:
        doc.close()


def _page_size(page: dict[str, Any]) -> tuple[float, float]:
    return (float(page["width"]), float(page["height"]))


def _pad_degenerate_box(bbox: list[float], min_span: float = 3.0) -> list[float]:
    """Ensure 1D hairline horizontal/vertical rules have non-zero area for IoU matching."""
    x0, y0, x1, y1 = float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3])
    if x1 - x0 < min_span:
        cx = (x0 + x1) / 2.0
        x0, x1 = cx - min_span / 2.0, cx + min_span / 2.0
    if y1 - y0 < min_span:
        cy = (y0 + y1) / 2.0
        y0, y1 = cy - min_span / 2.0, cy + min_span / 2.0
    return [x0, y0, x1, y1]


def _box_match_score(
    left_box: list[float],
    right_box: list[float],
    old_size: tuple[float, float] | None,
    new_size: tuple[float, float] | None,
) -> float:
    score = norm_iou(left_box, right_box, old_size, new_size)
    if score >= 0.45:
        return score
    # Degenerate 1D lines (0-height/0-width hairlines) have 0 area in raw IoU.
    if (
        (left_box[2] - left_box[0]) < 2.5
        or (left_box[3] - left_box[1]) < 2.5
        or (right_box[2] - right_box[0]) < 2.5
        or (right_box[3] - right_box[1]) < 2.5
    ):
        padded_score = norm_iou(
            _pad_degenerate_box(left_box),
            _pad_degenerate_box(right_box),
            old_size,
            new_size,
        )
        score = max(score, padded_score)
        max_delta = max(
            abs(left_box[0] - right_box[0]),
            abs(left_box[1] - right_box[1]),
            abs(left_box[2] - right_box[2]),
            abs(left_box[3] - right_box[3]),
        )
        if max_delta <= 2.0:
            score = max(score, 0.98 - max_delta * 0.02)
    return score


def _match_by_iou(
    left: list[dict[str, Any]],
    right: list[dict[str, Any]],
    threshold: float = 0.45,
    *,
    old_size: tuple[float, float] | None = None,
    new_size: tuple[float, float] | None = None,
    anchor_bands: list[dict[str, float]] | None = None,
) -> tuple[list[tuple[int, int]], list[int], list[int]]:
    has_band_shift = bool(
        anchor_bands and any(abs(b["dy"]) >= 6.0 or abs(b["dx"]) >= 6.0 for b in anchor_bands)
    )
    candidates: list[tuple[float, int, int]] = []
    for i, item in enumerate(left):
        l_box = item["bbox"]
        shifted_box = None
        if has_band_shift and anchor_bands and old_size:
            cy = (l_box[1] + l_box[3]) / 2.0
            dx, dy = lookup_anchor_shift(anchor_bands, cy, old_size[1])
            if abs(dx) >= 6.0 or abs(dy) >= 6.0:
                shifted_box = [l_box[0] + dx, l_box[1] + dy, l_box[2] + dx, l_box[3] + dy]
        for j, other in enumerate(right):
            score = _box_match_score(l_box, other["bbox"], old_size, new_size)
            if shifted_box is not None:
                score = max(score, _box_match_score(shifted_box, other["bbox"], old_size, new_size))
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
        bands = compute_page_anchor_bands(old_page, new_page)
        diffs.extend(_diff_page_drawings(old_page, new_page, anchor_bands=bands))
        diffs.extend(_diff_page_images(old_page, new_page, anchor_bands=bands))
    return diffs


def _inside_tables(bbox: list[float], tables: list[dict[str, Any]]) -> bool:
    if not tables:
        return False
    cx = (bbox[0] + bbox[2]) / 2.0
    cy = (bbox[1] + bbox[3]) / 2.0
    for table in tables:
        tb = table.get("bbox")
        if not tb or len(tb) < 4:
            continue
        if tb[0] - 3.0 <= cx <= tb[2] + 3.0 and tb[1] - 3.0 <= cy <= tb[3] + 3.0:
            return True
    return False


def _diff_page_drawings(
    old_page: dict[str, Any],
    new_page: dict[str, Any],
    *,
    anchor_bands: list[dict[str, float]] | None = None,
) -> list[dict[str, Any]]:
    left_raw = list(old_page.get("drawings") or [])
    right_raw = list(new_page.get("drawings") or [])
    old_tables = list(old_page.get("tables") or [])
    new_tables = list(new_page.get("tables") or [])
    # 当两侧均存在已识别表格时，表格框线由 TableComparator 负责，避免在矢量层重复报边框线差异
    if old_tables and new_tables:
        left = [item for item in left_raw if not _inside_tables(item["bbox"], old_tables)]
        right = [item for item in right_raw if not _inside_tables(item["bbox"], new_tables)]
    else:
        left = left_raw
        right = right_raw
    if not left and not right:
        return []
    # Dense vector pages: region summary instead of thousands of path diffs.
    if len(left) > 80 or len(right) > 80:
        return _dense_drawing_diff(old_page, new_page, left, right)
    old_size = _page_size(old_page)
    new_size = _page_size(new_page)
    pairs, missing, added = _match_by_iou(
        left,
        right,
        0.4,
        old_size=old_size,
        new_size=new_size,
        anchor_bands=anchor_bands,
    )
    diffs: list[dict[str, Any]] = []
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
    if (
        count_delta <= max(3, int(0.05 * max(len(left), len(right), 1)))
        and norm_iou(left_box or [0, 0, 1, 1], right_box or [0, 0, 1, 1], _page_size(old_page), _page_size(new_page)) >= 0.85
    ):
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


def _diff_page_images(
    old_page: dict[str, Any],
    new_page: dict[str, Any],
    *,
    anchor_bands: list[dict[str, float]] | None = None,
) -> list[dict[str, Any]]:
    left = list(old_page.get("images") or [])
    right = list(new_page.get("images") or [])
    if not left and not right:
        return []
    old_size = _page_size(old_page)
    new_size = _page_size(new_page)
    pairs, missing, added = _match_by_iou(
        left,
        right,
        0.35,
        old_size=old_size,
        new_size=new_size,
        anchor_bands=anchor_bands,
    )
    has_band_shift = bool(
        anchor_bands and any(abs(b["dy"]) >= 6.0 or abs(b["dx"]) >= 6.0 for b in anchor_bands)
    )
    diffs: list[dict[str, Any]] = []

    # Pair vertically/anchor-shifted identical-content images instead of emitting missing + added.
    shifted_left: set[int] = set()
    shifted_right: set[int] = set()
    for i in missing:
        l_item = left[i]
        lb = l_item["bbox"]
        for j in added:
            if j in shifted_right:
                continue
            r_item = right[j]
            if not _images_perceptually_similar(l_item, r_item):
                continue
            rb = r_item["bbox"]
            x_overlap = min(lb[2], rb[2]) - max(lb[0], rb[0])
            min_w = max(1.0, min(lb[2] - lb[0], rb[2] - rb[0]))
            if has_band_shift or x_overlap >= 0.4 * min_w:
                shifted_left.add(i)
                shifted_right.add(j)
                diffs.append(
                    _make(
                        "layout",
                        "low",
                        0.86,
                        True,
                        old_page["pageNumber"],
                        new_page["pageNumber"],
                        f"图片 {l_item.get('width')}x{l_item.get('height')}",
                        f"图片位移 dy={round(rb[1] - lb[1], 1)}pt",
                        lb,
                        rb,
                        old_size,
                        new_size,
                        "pymupdf-image",
                        {
                            "kind": "image_shift",
                            "dx": round(rb[0] - lb[0], 2),
                            "dy": round(rb[1] - lb[1], 2),
                        },
                    )
                )
                break

    for index in missing:
        if index in shifted_left:
            continue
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
        if index in shifted_right:
            continue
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
        if _images_perceptually_similar(left_item, right_item):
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
                    "oldDhash": left_item.get("dhash"),
                    "newDhash": right_item.get("dhash"),
                },
            )
        )
    return diffs
