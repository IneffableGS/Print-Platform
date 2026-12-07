"""On-demand character-level BBox projection via localized PyMuPDF `rawdict(clip=...)`.

Zero extra baseline RAM: normal document extraction keeps lightweight `dict` spans;
only the small set of emitted text/numeric diffs invoke `page.get_text("rawdict", clip=bbox)`
to pinpoint exact modified characters (e.g. highlighting a single changed digit inside a clause).
"""

from __future__ import annotations

from typing import Any

import pymupdf

from app.services.pdf_compare.normalize import normalize_text_with_pua
from app.services.pdf_compare.session import DocumentSession, transform_bbox
from app.services.pdf_compare.text_diff import _pct, _pdf_box

_RAWDICT_FLAGS = pymupdf.TEXTFLAGS_RAWDICT & ~pymupdf.TEXT_PRESERVE_IMAGES


def _extract_clipped_char_boxes(
    session: DocumentSession | None,
    page_number: int | None,
    bbox_pdf: dict[str, float] | None,
    page_size: tuple[float, float],
) -> list[tuple[str, list[float]]]:
    """Extract ordered (char, bbox_pdf_list) strictly inside a single diff block's clip rect."""
    if session is None or not page_number or not bbox_pdf:
        return []
    try:
        page = session.doc[int(page_number) - 1]
    except Exception:
        return []
    rot_mat = page.rotation_matrix if (int(page.rotation or 0) % 360 != 0) else None
    # Note: bbox_pdf is already in rotated display space; invert if rotated to build unrotated clip
    rect = pymupdf.Rect(
        float(bbox_pdf["x0"]) - 2.0,
        float(bbox_pdf["y0"]) - 2.0,
        float(bbox_pdf["x1"]) + 2.0,
        float(bbox_pdf["y1"]) + 2.0,
    )
    if rot_mat is not None:
        try:
            rect = rect * page.derotation_matrix
        except Exception:
            pass
    rect = rect & page.rect
    if rect.is_empty:
        return []
    try:
        raw = page.get_text("rawdict", clip=rect, flags=_RAWDICT_FLAGS)
    except Exception:
        return []

    chars_out: list[tuple[str, list[float]]] = []
    for blk in raw.get("blocks") or []:
        if int(blk.get("type") or 0) != 0:
            continue
        for line in blk.get("lines") or []:
            for span in line.get("spans") or []:
                for ch_obj in span.get("chars") or []:
                    c = str(ch_obj.get("c") or "")
                    cb = ch_obj.get("bbox")
                    if not c or not cb or len(cb) < 4:
                        continue
                    tbox = transform_bbox(cb, rot_mat)
                    if tbox[2] > tbox[0] and tbox[3] > tbox[1]:
                        chars_out.append((c, tbox))
    del page_size
    return chars_out


def _merge_same_line_boxes(boxes: list[list[float]]) -> list[list[float]]:
    if not boxes:
        return []
    ordered = sorted(boxes, key=lambda b: (round(b[1] / 5.0), b[0]))
    merged: list[list[float]] = [list(ordered[0])]
    for b in ordered[1:]:
        prev = merged[-1]
        same_line = abs(b[1] - prev[1]) <= 4.5 and abs(b[3] - prev[3]) <= 4.5
        close_x = b[0] <= prev[2] + 4.0
        if same_line and close_x:
            prev[0] = min(prev[0], b[0])
            prev[1] = min(prev[1], b[1])
            prev[2] = max(prev[2], b[2])
            prev[3] = max(prev[3], b[3])
        else:
            merged.append(list(b))
    return [[round(v, 2) for v in b] for b in merged]


def _project_span_ranges_to_char_boxes(
    clipped_chars: list[tuple[str, list[float]]],
    target_norm_ranges: list[tuple[int, int]],
    expected_norm: str,
) -> list[list[float]]:
    """Map normalized character offset ranges back to exact PDF char boxes."""
    if not clipped_chars or not target_norm_ranges:
        return []
    # Build normalized string + index map back to raw clipped_chars indices
    norm_to_raw: list[int] = []
    norm_chars: list[str] = []
    for raw_idx, (ch, _bb) in enumerate(clipped_chars):
        n_ch, _ = normalize_text_with_pua(ch)
        for nc in n_ch:
            norm_chars.append(nc)
            norm_to_raw.append(raw_idx)
    clipped_norm = "".join(norm_chars)
    if not clipped_norm:
        return []

    # Locate expected_norm inside clipped_norm (handles multi-sentence single-span blocks)
    base_offset = 0
    if expected_norm and expected_norm in clipped_norm:
        base_offset = clipped_norm.index(expected_norm)
    elif expected_norm and len(expected_norm) >= 6:
        head = expected_norm[:6]
        if head in clipped_norm:
            base_offset = clipped_norm.index(head)

    hit_boxes: list[list[float]] = []
    n_len = len(norm_to_raw)
    for start, end in target_norm_ranges:
        s = base_offset + int(start)
        e = base_offset + int(end)
        if e <= s:
            continue
        s = max(0, min(n_len, s))
        e = max(0, min(n_len, e))
        for k in range(s, e):
            hit_boxes.append(clipped_chars[norm_to_raw[k]][1])
    return _merge_same_line_boxes(hit_boxes)


def attach_char_level_bboxes(
    diffs: list[dict[str, Any]],
    old_pages: list[dict[str, Any]],
    new_pages: list[dict[str, Any]],
    *,
    old_session: DocumentSession | None,
    new_session: DocumentSession | None,
    max_diffs: int = 120,
) -> int:
    """Attach precise `oldCharBBoxes`/`newCharBBoxes` on-demand for text/numeric diffs."""
    if old_session is None and new_session is None:
        return 0
    old_sizes = {int(p["pageNumber"]): (float(p["width"]), float(p["height"])) for p in old_pages}
    new_sizes = {int(p["pageNumber"]): (float(p["width"]), float(p["height"])) for p in new_pages}

    enriched = 0
    for diff in diffs:
        if enriched >= max_diffs:
            break
        if diff.get("diffType") not in {"text", "numeric", "business_content"}:
            continue
        ev = diff.get("evidence") or {}
        spans = ev.get("changedSpans") or []
        if not spans:
            continue

        old_ranges = [tuple(sp["oldSpan"]) for sp in spans if sp.get("old") and sp.get("oldSpan")]
        new_ranges = [tuple(sp["newSpan"]) for sp in spans if sp.get("new") and sp.get("newSpan")]

        projected_any = False
        if old_ranges and old_session is not None and diff.get("oldPage") and diff.get("oldBBoxPdf"):
            opno = int(diff["oldPage"])
            osize = old_sizes.get(opno, (0.0, 0.0))
            clipped = _extract_clipped_char_boxes(old_session, opno, diff["oldBBoxPdf"], osize)
            exp_norm = str(ev.get("oldNorm") or normalize_text_with_pua(str(diff.get("oldText") or ""))[0])
            cboxes = _project_span_ranges_to_char_boxes(clipped, old_ranges, exp_norm)
            if cboxes:
                diff["oldCharBBoxesPdf"] = [_pdf_box(b) for b in cboxes]
                diff["oldCharBBoxes"] = [_pct(b, *osize) for b in cboxes if _pct(b, *osize)]
                projected_any = True

        if new_ranges and new_session is not None and diff.get("newPage") and diff.get("newBBoxPdf"):
            npno = int(diff["newPage"])
            nsize = new_sizes.get(npno, (0.0, 0.0))
            clipped = _extract_clipped_char_boxes(new_session, npno, diff["newBBoxPdf"], nsize)
            exp_norm = str(ev.get("newNorm") or normalize_text_with_pua(str(diff.get("newText") or ""))[0])
            cboxes = _project_span_ranges_to_char_boxes(clipped, new_ranges, exp_norm)
            if cboxes:
                diff["newCharBBoxesPdf"] = [_pdf_box(b) for b in cboxes]
                diff["newCharBBoxes"] = [_pct(b, *nsize) for b in cboxes if _pct(b, *nsize)]
                projected_any = True

        if projected_any:
            enriched += 1
    return enriched
