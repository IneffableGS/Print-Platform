from __future__ import annotations

import re
from typing import Any

from app.services.pdf_compare.normalize import normalize_text

_PROSE_PUNCT = re.compile(r"[。；，,.：:]")


def _is_spanning_block(block: dict[str, Any], page_width: float) -> bool:
    bbox = block.get("bbox") or [0, 0, 0, 0]
    bw = float(bbox[2]) - float(bbox[0])
    if bw > 0.58 * page_width:
        return True
    return float(bbox[0]) < 0.44 * page_width and float(bbox[2]) > 0.56 * page_width and bw > 0.32 * page_width


def _cluster_x_columns(segment: list[dict[str, Any]], gap_tol: float) -> list[list[dict[str, Any]]]:
    sorted_x = sorted(segment, key=lambda b: (float(b["bbox"][0]), float(b["bbox"][1])))
    groups: list[tuple[float, float, list[dict[str, Any]]]] = []
    for blk in sorted_x:
        x0, _y0, x1, _y1 = [float(v) for v in blk["bbox"]]
        if not groups or x0 - groups[-1][1] >= gap_tol:
            groups.append((x0, x1, [blk]))
        else:
            prev_x0, prev_x1, items = groups[-1]
            items.append(blk)
            groups[-1] = (min(prev_x0, x0), max(prev_x1, x1), items)
    return [items for _x0, _x1, items in groups]


def _looks_like_aligned_kv_grid(columns: list[list[dict[str, Any]]]) -> bool:
    if len(columns) < 2:
        return False
    col0, col1 = columns[0], columns[1]
    if len(col0) != len(col1) or not col0:
        return False
    paired = 0
    for blk in col0:
        y0 = float(blk["bbox"][1])
        h = float(blk["bbox"][3]) - y0
        if h >= 18.0:
            continue
        if any(abs(float(other["bbox"][1]) - y0) <= 3.5 and (float(other["bbox"][3]) - float(other["bbox"][1])) < 18.0 for other in col1):
            paired += 1
    if paired != len(col0):
        return False
    all_texts = " ".join(str(b.get("text") or "") for col in columns for b in col)
    return not bool(_PROSE_PUNCT.search(all_texts))


def order_blocks_reading(
    blocks: list[dict[str, Any]],
    page_width: float,
    page_height: float,
) -> tuple[list[dict[str, Any]], int]:
    """Order blocks in natural reading sequence via recursive XY-Cut column segmentation."""
    del page_height
    base = sorted(blocks, key=lambda item: (round(float(item["bbox"][1]), 1), float(item["bbox"][0])))
    if len(base) < 4 or page_width <= 0:
        return base, 1

    segments: list[tuple[bool, list[dict[str, Any]]]] = []
    current_band: list[dict[str, Any]] = []
    for blk in base:
        if _is_spanning_block(blk, page_width):
            if current_band:
                segments.append((False, current_band))
                current_band = []
            segments.append((True, [blk]))
        else:
            current_band.append(blk)
    if current_band:
        segments.append((False, current_band))

    gap_tol = max(14.0, 0.025 * page_width)
    ordered: list[dict[str, Any]] = []
    max_cols = 1

    for is_span, seg in segments:
        if is_span or len(seg) < 4:
            ordered.extend(sorted(seg, key=lambda b: (float(b["bbox"][1]), float(b["bbox"][0]))))
            continue
        columns = _cluster_x_columns(seg, gap_tol)
        if not (2 <= len(columns) <= 3):
            ordered.extend(sorted(seg, key=lambda b: (float(b["bbox"][1]), float(b["bbox"][0]))))
            continue
        valid_cols = all(
            len(col) >= 2 and sum(len(normalize_text(b.get("text") or "")) for b in col) >= 24
            for col in columns
        )
        if not valid_cols or _looks_like_aligned_kv_grid(columns):
            ordered.extend(sorted(seg, key=lambda b: (float(b["bbox"][1]), float(b["bbox"][0]))))
            continue
        max_cols = max(max_cols, len(columns))
        for col in columns:
            ordered.extend(sorted(col, key=lambda b: (float(b["bbox"][1]), float(b["bbox"][0]))))

    return ordered, max_cols
