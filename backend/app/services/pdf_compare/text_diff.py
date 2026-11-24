from __future__ import annotations

from typing import Any

from rapidfuzz.distance import Levenshtein

from app.services.pdf_compare.normalize import (
    font_key,
    looks_business,
    normalize_text,
    tokens_differ,
)


def _pct(bbox: list[float] | None, width: float, height: float) -> dict[str, float] | None:
    if not bbox or width <= 0 or height <= 0:
        return None
    x0, y0, x1, y1 = bbox
    return {
        "x": round(max(0.0, x0 / width * 100), 2),
        "y": round(max(0.0, y0 / height * 100), 2),
        "w": round(max(0.0, (x1 - x0) / width * 100), 2),
        "h": round(max(0.0, (y1 - y0) / height * 100), 2),
    }


def _pdf_box(bbox: list[float] | None) -> dict[str, float] | None:
    if not bbox:
        return None
    return {"x0": bbox[0], "y0": bbox[1], "x1": bbox[2], "y1": bbox[3]}


def _shift(left: list[float] | None, right: list[float] | None) -> tuple[float, float]:
    if not left or not right:
        return (0.0, 0.0)
    return (abs(left[0] - right[0]), abs(left[1] - right[1]))


def _classify(old_text: str, new_text: str) -> tuple[str, str]:
    if tokens_differ(old_text, new_text):
        return "numeric", "high"
    if looks_business(old_text) or looks_business(new_text):
        return "business_content", "high"
    longer = max(len(normalize_text(old_text)), len(normalize_text(new_text)))
    if longer >= 24:
        return "text", "high"
    if longer >= 8:
        return "text", "medium"
    return "text", "low"


def _make(
    diff_type: str,
    risk: str,
    confidence: float,
    needs_review: bool,
    old_page: int | None,
    new_page: int | None,
    old_text: str,
    new_text: str,
    old_bbox: list[float] | None,
    new_bbox: list[float] | None,
    old_page_size: tuple[float, float] | None,
    new_page_size: tuple[float, float] | None,
    method: str,
    evidence: dict[str, Any],
) -> dict[str, Any]:
    old_pct = _pct(old_bbox, *(old_page_size or (0, 0)))
    new_pct = _pct(new_bbox, *(new_page_size or (0, 0)))
    return {
        "diffType": diff_type,
        "risk": risk,
        "confidence": round(confidence, 2),
        "needsReview": needs_review,
        "oldPage": old_page,
        "newPage": new_page,
        "oldText": old_text,
        "newText": new_text,
        "oldBBox": old_pct,
        "newBBox": new_pct,
        "oldBBoxPdf": _pdf_box(old_bbox),
        "newBBoxPdf": _pdf_box(new_bbox),
        "method": method,
        "evidence": evidence,
    }


def _page_by_number(pages: list[dict[str, Any]]) -> dict[int, dict[str, Any]]:
    return {int(page["pageNumber"]): page for page in pages}


def _inside_table(bbox: list[float] | None, tables: list[dict[str, Any]]) -> bool:
    if not bbox or not tables:
        return False
    cx = (bbox[0] + bbox[2]) / 2
    cy = (bbox[1] + bbox[3]) / 2
    for table in tables:
        box = table.get("bbox")
        if not box:
            continue
        if box[0] - 2 <= cx <= box[2] + 2 and box[1] - 2 <= cy <= box[3] + 2:
            return True
    return False


def _units(page: dict[str, Any]) -> list[dict[str, Any]]:
    tables = page.get("tables") or []
    units: list[dict[str, Any]] = []
    for block in page.get("blocks") or []:
        clauses = block.get("clauses") or []
        if clauses:
            units.extend(clauses)
        else:
            units.append(
                {
                    "text": block.get("text") or "",
                    "norm": block.get("norm") or "",
                    "bbox": block.get("bbox"),
                    "font": "",
                    "size": 0,
                }
            )
    return [unit for unit in units if unit.get("norm") and not _inside_table(unit.get("bbox"), tables)]


def _align(old_units: list[dict[str, Any]], new_units: list[dict[str, Any]]) -> list[tuple[str, int, int]]:
    """阅读顺序上的条款对齐。返回 (equal|replace|delete|insert, old_index, new_index)。"""
    if not old_units and not new_units:
        return []
    old_norms = [unit["norm"] for unit in old_units]
    new_norms = [unit["norm"] for unit in new_units]
    # 短文本用编辑距离矩阵，避免整页拼接后丢掉位置。
    rows = len(old_norms) + 1
    cols = len(new_norms) + 1
    score = [[0.0] * cols for _ in range(rows)]
    back = [[""] * cols for _ in range(rows)]
    for i in range(1, rows):
        score[i][0] = score[i - 1][0] - 0.6
        back[i][0] = "delete"
    for j in range(1, cols):
        score[0][j] = score[0][j - 1] - 0.6
        back[0][j] = "insert"
    for i in range(1, rows):
        for j in range(1, cols):
            if old_norms[i - 1] == new_norms[j - 1]:
                match_gain = 1.0
            else:
                dist = Levenshtein.normalized_distance(old_norms[i - 1], new_norms[j - 1])
                match_gain = 0.55 - dist
            choices = [
                (score[i - 1][j - 1] + match_gain, "match" if old_norms[i - 1] == new_norms[j - 1] else "replace"),
                (score[i - 1][j] - 0.6, "delete"),
                (score[i][j - 1] - 0.6, "insert"),
            ]
            best_score, best_op = max(choices, key=lambda item: item[0])
            score[i][j] = best_score
            back[i][j] = best_op
    ops: list[tuple[str, int, int]] = []
    i, j = len(old_norms), len(new_norms)
    while i > 0 or j > 0:
        op = back[i][j] or ("delete" if i else "insert")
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


def diff_matched_pages(
    old_pages: list[dict[str, Any]],
    new_pages: list[dict[str, Any]],
    pairs: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    old_map = _page_by_number(old_pages)
    new_map = _page_by_number(new_pages)
    diffs: list[dict[str, Any]] = []
    method = "pymupdf-text-block"

    for pair in pairs:
        relation = pair["relation"]
        if relation == "one_to_one" and pair.get("confident"):
            old_page = old_map[pair["oldPage"]]
            new_page = new_map[pair["newPage"]]
            old_size = (float(old_page["width"]), float(old_page["height"]))
            new_size = (float(new_page["width"]), float(new_page["height"]))
            old_units = _units(old_page)
            new_units = _units(new_page)
            for op, i, j in _align(old_units, new_units):
                if op == "match":
                    left = old_units[i]
                    right = new_units[j]
                    dx, dy = _shift(left.get("bbox"), right.get("bbox"))
                    limit = max(8.0, 0.015 * max(old_size[1], new_size[1]))
                    if dx > limit or dy > limit:
                        diffs.append(
                            _make(
                                "layout",
                                "medium" if max(dx, dy) > 15 else "low",
                                0.86,
                                True,
                                old_page["pageNumber"],
                                new_page["pageNumber"],
                                left["text"],
                                right["text"],
                                left.get("bbox"),
                                right.get("bbox"),
                                old_size,
                                new_size,
                                method,
                                {
                                    "kind": "position",
                                    "dx": round(dx, 2),
                                    "dy": round(dy, 2),
                                    "note": "配准前的文字坐标。本阶段不做图像配准，位移不会被抹平。",
                                },
                            )
                        )
                    old_font = font_key(str(left.get("font") or ""))
                    new_font = font_key(str(right.get("font") or ""))
                    old_size_pt = float(left.get("size") or 0)
                    new_size_pt = float(right.get("size") or 0)
                    font_changed = bool(old_font and new_font and old_font != new_font)
                    size_changed = abs(old_size_pt - new_size_pt) >= 0.8 and old_size_pt and new_size_pt
                    if font_changed or size_changed:
                        diffs.append(
                            _make(
                                "technical",
                                "low",
                                0.8,
                                True,
                                old_page["pageNumber"],
                                new_page["pageNumber"],
                                left["text"],
                                right["text"],
                                left.get("bbox"),
                                right.get("bbox"),
                                old_size,
                                new_size,
                                method,
                                {
                                    "kind": "font",
                                    "oldFont": left.get("font") or "",
                                    "newFont": right.get("font") or "",
                                    "oldSize": old_size_pt,
                                    "newSize": new_size_pt,
                                },
                            )
                        )
                    continue
                if op == "replace":
                    left = old_units[i]
                    right = new_units[j]
                    if left["norm"] == right["norm"]:
                        continue
                    diff_type, risk = _classify(left["text"], right["text"])
                    diffs.append(
                        _make(
                            diff_type,
                            risk,
                            0.9,
                            risk == "high",
                            old_page["pageNumber"],
                            new_page["pageNumber"],
                            left["text"],
                            right["text"],
                            left.get("bbox"),
                            right.get("bbox"),
                            old_size,
                            new_size,
                            method,
                            {"kind": "replace", "oldNorm": left["norm"], "newNorm": right["norm"]},
                        )
                    )
                    continue
                if op == "delete":
                    left = old_units[i]
                    diff_type, risk = _classify(left["text"], "")
                    diffs.append(
                        _make(
                            diff_type,
                            risk,
                            0.88,
                            True,
                            old_page["pageNumber"],
                            new_page["pageNumber"],
                            left["text"],
                            "",
                            left.get("bbox"),
                            None,
                            old_size,
                            new_size,
                            method,
                            {"kind": "delete", "oldNorm": left["norm"]},
                        )
                    )
                    continue
                right = new_units[j]
                diff_type, risk = _classify("", right["text"])
                diffs.append(
                    _make(
                        diff_type,
                        risk,
                        0.88,
                        True,
                        old_page["pageNumber"],
                        new_page["pageNumber"],
                        "",
                        right["text"],
                        None,
                        right.get("bbox"),
                        old_size,
                        new_size,
                        method,
                        {"kind": "insert", "newNorm": right["norm"]},
                    )
                )
            continue

        if relation == "missing":
            page = old_map[pair["oldPage"]]
            diffs.append(
                _make(
                    "page_structure",
                    "high",
                    0.93,
                    True,
                    page["pageNumber"],
                    None,
                    (page.get("rawText") or "")[:2000],
                    "",
                    None,
                    None,
                    (float(page["width"]), float(page["height"])),
                    None,
                    "pymupdf-page-match",
                    {"kind": "missing", "reason": pair["reason"], "charCount": page.get("charCount") or 0},
                )
            )
        elif relation == "added":
            page = new_map[pair["newPage"]]
            diffs.append(
                _make(
                    "page_structure",
                    "high",
                    0.93,
                    True,
                    None,
                    page["pageNumber"],
                    "",
                    (page.get("rawText") or "")[:2000],
                    None,
                    None,
                    None,
                    (float(page["width"]), float(page["height"])),
                    "pymupdf-page-match",
                    {"kind": "added", "reason": pair["reason"], "charCount": page.get("charCount") or 0},
                )
            )
        elif relation in {"uncertain", "split_candidate", "merge_candidate", "unreadable"}:
            diffs.append(
                _make(
                    "undetermined" if relation == "uncertain" else "page_structure",
                    "medium",
                    round(float(pair.get("score") or 0.5), 2),
                    True,
                    pair.get("oldPage"),
                    pair.get("newPage"),
                    "",
                    "",
                    None,
                    None,
                    None,
                    None,
                    "pymupdf-page-match",
                    {
                        "kind": relation,
                        "reason": pair["reason"],
                        "oldPages": pair.get("oldPages") or [],
                        "newPages": pair.get("newPages") or [],
                        "score": pair.get("score"),
                    },
                )
            )

    confident = [pair for pair in pairs if pair["relation"] == "one_to_one" and pair.get("confident")]
    ordered = sorted(confident, key=lambda pair: pair["oldPage"] or 0)
    new_order = [pair["newPage"] for pair in ordered]
    # 插页或删页会改变页码，但保留的对应页仍然递增。只有对应新页不再按旧页顺序递增，才记顺序变化。
    if new_order and new_order != sorted(new_order):
        diffs.append(
            _make(
                "page_structure",
                "medium",
                0.9,
                True,
                ordered[0]["oldPage"],
                ordered[0]["newPage"],
                "",
                "",
                None,
                None,
                None,
                None,
                "pymupdf-page-match",
                {
                    "kind": "reordered",
                    "mapping": [
                        {"oldPage": pair["oldPage"], "newPage": pair["newPage"]} for pair in ordered
                    ],
                },
            )
        )
    return diffs
