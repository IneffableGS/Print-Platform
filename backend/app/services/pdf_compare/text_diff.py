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


def _normalized_shift(
    left: list[float] | None,
    right: list[float] | None,
    old_size: tuple[float, float],
    new_size: tuple[float, float],
) -> tuple[float, float]:
    if not left or not right:
        return (0.0, 0.0)
    if (
        old_size[0] > 0
        and new_size[0] > 0
        and old_size[1] > 0
        and new_size[1] > 0
        and (abs(old_size[0] - new_size[0]) > 2.0 or abs(old_size[1] - new_size[1]) > 2.0)
    ):
        dx = abs(left[0] / old_size[0] - right[0] / new_size[0]) * old_size[0]
        dy = abs(left[1] / old_size[1] - right[1] / new_size[1]) * old_size[1]
        return (dx, dy)
    return _shift(left, right)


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


def _units(page: dict[str, Any], *, exclude_tables: bool = True) -> list[dict[str, Any]]:
    tables = [
        t
        for t in (page.get("tables") or [])
        if exclude_tables and not bool(t.get("boundaryUncertain"))
    ]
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
    if not tables:
        return [unit for unit in units if unit.get("norm")]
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


def _reconcile_shifted_exact_units(
    ops: list[tuple[str, int, int]],
    old_units: list[dict[str, Any]],
    new_units: list[dict[str, Any]],
    old_size: tuple[float, float],
    new_size: tuple[float, float],
) -> list[tuple[str, int, int]]:
    """当页面存在整体平移导致短数字/短句跨栏排序重排时，扣除中位平移量将精确相同文本重配为 match。"""
    del_idxs = [idx for idx, (op, _i, _j) in enumerate(ops) if op == "delete"]
    ins_idxs = [idx for idx, (op, _i, _j) in enumerate(ops) if op == "insert"]
    if not del_idxs or not ins_idxs:
        return ops

    dxs: list[float] = []
    dys: list[float] = []
    for op, i, j in ops:
        if op == "match":
            lb = old_units[i].get("bbox")
            rb = new_units[j].get("bbox")
            if lb and rb:
                dxs.append((rb[0] + rb[2]) / 2.0 - (lb[0] + lb[2]) / 2.0)
                dys.append((rb[1] + rb[3]) / 2.0 - (lb[1] + lb[3]) / 2.0)
    if not dxs:
        return ops
    dxs.sort()
    dys.sort()
    med_dx = dxs[len(dxs) // 2]
    med_dy = dys[len(dys) // 2]
    dist_limit = max(36.0, 0.06 * max(old_size[0], old_size[1], new_size[0], new_size[1]))

    matched_ins: set[int] = set()
    repaired_pairs: dict[int, tuple[int, int]] = {}
    for d_pos in del_idxs:
        oi = ops[d_pos][1]
        lu = old_units[oi]
        lb = lu.get("bbox")
        ln = lu.get("norm") or ""
        if not ln or not lb:
            continue
        lcx = (lb[0] + lb[2]) / 2.0 + med_dx
        lcy = (lb[1] + lb[3]) / 2.0 + med_dy
        best_pos = -1
        best_dist = dist_limit + 1.0
        for i_pos in ins_idxs:
            if i_pos in matched_ins:
                continue
            nj = ops[i_pos][2]
            ru = new_units[nj]
            if (ru.get("norm") or "") != ln:
                continue
            rb = ru.get("bbox")
            if not rb:
                continue
            rcx = (rb[0] + rb[2]) / 2.0
            rcy = (rb[1] + rb[3]) / 2.0
            dist = abs(rcx - lcx) + abs(rcy - lcy)
            if dist <= dist_limit and dist < best_dist:
                best_dist = dist
                best_pos = i_pos
        if best_pos >= 0:
            matched_ins.add(best_pos)
            repaired_pairs[d_pos] = (oi, ops[best_pos][2])

    if not repaired_pairs:
        return ops
    out: list[tuple[str, int, int]] = []
    for idx, item in enumerate(ops):
        if idx in matched_ins:
            continue
        if idx in repaired_pairs:
            oi, nj = repaired_pairs[idx]
            out.append(("match", oi, nj))
            continue
        out.append(item)
    return out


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
            aligned_ops = _reconcile_shifted_exact_units(
                _align(old_units, new_units),
                old_units,
                new_units,
                old_size,
                new_size,
            )
            for op, i, j in aligned_ops:
                if op == "match":
                    left = old_units[i]
                    right = new_units[j]
                    dx, dy = _normalized_shift(left.get("bbox"), right.get("bbox"), old_size, new_size)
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
                    old_font_keys = left.get("fontKeys") or ([old_font] if old_font else [])
                    new_font_keys = right.get("fontKeys") or ([new_font] if new_font else [])
                    font_changed = bool(old_font_keys and new_font_keys and old_font_keys != new_font_keys)
                    old_min = float(left.get("sizeMin") or old_size_pt)
                    new_min = float(right.get("sizeMin") or new_size_pt)
                    old_max = float(left.get("sizeMax") or old_size_pt)
                    new_max = float(right.get("sizeMax") or new_size_pt)
                    size_changed = bool(
                        old_size_pt
                        and new_size_pt
                        and max(abs(old_min - new_min), abs(old_max - new_max), abs(old_size_pt - new_size_pt)) >= 0.8
                    )
                    old_colors = list(left.get("colors") or [])
                    new_colors = list(right.get("colors") or [])
                    color_changed = bool(old_colors and new_colors and old_colors != new_colors)
                    bold_changed = bool(
                        old_font_keys and new_font_keys and ("bold" in left or "bold" in right) and bool(left.get("bold")) != bool(right.get("bold"))
                    )
                    if font_changed or size_changed or color_changed or bold_changed:
                        style_kind = "color" if (color_changed and not font_changed and not size_changed and not bold_changed) else "font"
                        is_emphasis_color = color_changed and any(
                            len(c) == 7 and (int(c[1:3], 16) - max(int(c[3:5], 16), int(c[5:7], 16)) >= 60)
                            for c in old_colors + new_colors
                        )
                        diffs.append(
                            _make(
                                "technical",
                                "medium" if is_emphasis_color else "low",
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
                                    "kind": style_kind,
                                    "oldFont": left.get("font") or "",
                                    "newFont": right.get("font") or "",
                                    "oldSize": old_size_pt,
                                    "newSize": new_size_pt,
                                    "oldColors": old_colors,
                                    "newColors": new_colors,
                                    "oldBold": bool(left.get("bold")),
                                    "newBold": bool(right.get("bold")),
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
                    {
                        "kind": "missing",
                        "reason": pair["reason"],
                        "charCount": page.get("charCount") or 0,
                        "imageCount": page.get("imageCount") or 0,
                        "drawingCount": page.get("drawingCount") or 0,
                    },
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
                    {
                        "kind": "added",
                        "reason": pair["reason"],
                        "charCount": page.get("charCount") or 0,
                        "imageCount": page.get("imageCount") or 0,
                        "drawingCount": page.get("drawingCount") or 0,
                    },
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
            if relation in {"split_candidate", "merge_candidate"}:
                # A1-1: diff_tables skips non-1:1 pages, so NEVER drop table-region text on split/merge pages.
                old_stream = [
                    (
                        int(p_no),
                        (float(old_map[int(p_no)]["width"]), float(old_map[int(p_no)]["height"])),
                        unit,
                    )
                    for p_no in (pair.get("oldPages") or [])
                    if int(p_no) in old_map
                    for unit in _units(old_map[int(p_no)], exclude_tables=False)
                ]
                new_stream = [
                    (
                        int(p_no),
                        (float(new_map[int(p_no)]["width"]), float(new_map[int(p_no)]["height"])),
                        unit,
                    )
                    for p_no in (pair.get("newPages") or [])
                    if int(p_no) in new_map
                    for unit in _units(new_map[int(p_no)], exclude_tables=False)
                ]
                for op, i, j in _align([item[2] for item in old_stream], [item[2] for item in new_stream]):
                    if op == "replace":
                        op_no, o_sz, left = old_stream[i]
                        np_no, n_sz, right = new_stream[j]
                        if left["norm"] == right["norm"]:
                            continue
                        diff_type, risk = _classify(left["text"], right["text"])
                        diffs.append(
                            _make(
                                diff_type,
                                risk,
                                0.9,
                                True,
                                op_no,
                                np_no,
                                left["text"],
                                right["text"],
                                left.get("bbox"),
                                right.get("bbox"),
                                o_sz,
                                n_sz,
                                method,
                                {"kind": "replace", "oldNorm": left["norm"], "newNorm": right["norm"], "fromSplitMerge": relation},
                            )
                        )
                    elif op == "delete":
                        op_no, o_sz, left = old_stream[i]
                        diff_type, risk = _classify(left["text"], "")
                        diffs.append(
                            _make(
                                diff_type,
                                risk,
                                0.88,
                                True,
                                op_no,
                                pair.get("newPage"),
                                left["text"],
                                "",
                                left.get("bbox"),
                                None,
                                o_sz,
                                None,
                                method,
                                {"kind": "delete", "oldNorm": left["norm"], "fromSplitMerge": relation},
                            )
                        )
                    elif op == "insert":
                        np_no, n_sz, right = new_stream[j]
                        diff_type, risk = _classify("", right["text"])
                        diffs.append(
                            _make(
                                diff_type,
                                risk,
                                0.88,
                                True,
                                pair.get("oldPage"),
                                np_no,
                                "",
                                right["text"],
                                None,
                                right.get("bbox"),
                                None,
                                n_sz,
                                method,
                                {"kind": "insert", "newNorm": right["norm"], "fromSplitMerge": relation},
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
