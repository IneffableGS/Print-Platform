from __future__ import annotations

import math
from typing import Any


from app.services.pdf_compare.normalize import normalize_text
from app.services.pdf_compare.text_diff import _make


def _box_tuple(box_pdf: dict[str, Any] | None) -> list[float] | None:
    if not isinstance(box_pdf, dict):
        return None
    try:
        x0 = float(box_pdf["x0"])
        y0 = float(box_pdf["y0"])
        x1 = float(box_pdf["x1"])
        y1 = float(box_pdf["y1"])
    except (KeyError, TypeError, ValueError):
        return None
    if x1 <= x0 and y1 <= y0:
        return None
    return [x0, y0, x1, y1]


def _center_inside(inner: list[float] | None, outer: list[float] | None, pad: float = 3.0) -> bool:
    if not inner or not outer:
        return False
    cx = (inner[0] + inner[2]) / 2.0
    cy = (inner[1] + inner[3]) / 2.0
    return outer[0] - pad <= cx <= outer[2] + pad and outer[1] - pad <= cy <= outer[3] + pad


def _union_pct(boxes: list[dict[str, Any] | None]) -> dict[str, float] | None:
    valid = [b for b in boxes if isinstance(b, dict)]
    if not valid:
        return None
    x0 = min(float(b["x"]) for b in valid)
    y0 = min(float(b["y"]) for b in valid)
    x1 = max(float(b["x"]) + float(b["w"]) for b in valid)
    y1 = max(float(b["y"]) + float(b["h"]) for b in valid)
    return {
        "x": round(x0, 2),
        "y": round(y0, 2),
        "w": round(max(0.0, x1 - x0), 2),
        "h": round(max(0.0, y1 - y0), 2),
    }


def _union_pdf(boxes: list[dict[str, Any] | None]) -> dict[str, float] | None:
    valid = [_box_tuple(b) for b in boxes]
    pts = [b for b in valid if b is not None]
    if not pts:
        return None
    return {
        "x0": round(min(b[0] for b in pts), 2),
        "y0": round(min(b[1] for b in pts), 2),
        "x1": round(max(b[2] for b in pts), 2),
        "y1": round(max(b[3] for b in pts), 2),
    }


def _stddev(values: list[float]) -> float:
    if len(values) <= 1:
        return 0.0
    mean = sum(values) / len(values)
    var = sum((v - mean) ** 2 for v in values) / len(values)
    return math.sqrt(var)


def _table_cells_present_on_opposite(
    page: dict[str, Any],
    table_bbox: list[float] | None,
    opposite_page: dict[str, Any],
) -> bool:
    opposite_norm = str(opposite_page.get("normText") or "")
    if not opposite_norm or not table_bbox:
        return False
    matched_tbl = None
    for tbl in page.get("tables") or []:
        tb = tbl.get("bbox")
        if not tb:
            continue
        if abs(tb[0] - table_bbox[0]) <= 2.0 and abs(tb[1] - table_bbox[1]) <= 2.0:
            matched_tbl = tbl
            break
    if not matched_tbl:
        return False
    tokens: list[str] = []
    for row in [matched_tbl.get("header") or []] + list(matched_tbl.get("rows") or []):
        for cell in row:
            norm = normalize_text(str(cell or ""))
            if norm:
                tokens.append(norm)
    if len(tokens) < 2:
        return False
    return all(tok in opposite_norm for tok in tokens)


def dedupe_and_cluster_structural_diffs(
    diffs: list[dict[str, Any]],
    *,
    old_pages: list[dict[str, Any]] | None = None,
    new_pages: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """1) 抑制单侧退化表格区域内的重复文本告警；2) 聚合连续段落偏移与整页边距偏移。"""
    old_map = {int(p["pageNumber"]): p for p in (old_pages or [])}
    new_map = {int(p["pageNumber"]): p for p in (new_pages or [])}

    degraded_table_boxes: dict[tuple[str, int], list[tuple[list[float], str]]] = {}
    working_diffs: list[dict[str, Any]] = []
    for diff in diffs:
        ev = diff.get("evidence") or {}
        kind = ev.get("kind")
        if (
            diff.get("diffType") == "table_data"
            and kind == "missing_table"
            and diff.get("oldPage")
            and diff.get("newPage")
            and old_map
            and new_map
        ):
            op = old_map.get(int(diff["oldPage"]))
            np_pg = new_map.get(int(diff["newPage"]))
            box = _box_tuple(diff.get("oldBBoxPdf"))
            if op and np_pg and box and _table_cells_present_on_opposite(op, box, np_pg):
                degraded_table_boxes.setdefault(("old", int(diff["oldPage"])), []).append(
                    (box, str(np_pg.get("normText") or ""))
                )
                working_diffs.append(
                    {
                        **diff,
                        "diffType": "layout",
                        "risk": "low",
                        "needsReview": True,
                        "evidence": {
                            **ev,
                            "kind": "table_structure_degraded",
                            "note": "仅一侧识别到表格框，对侧页面包含相同单元格文本内容；已降级为结构退化提示。",
                        },
                    }
                )
                continue
        if (
            diff.get("diffType") == "table_data"
            and kind == "added_table"
            and diff.get("oldPage")
            and diff.get("newPage")
            and old_map
            and new_map
        ):
            op = old_map.get(int(diff["oldPage"]))
            np_pg = new_map.get(int(diff["newPage"]))
            box = _box_tuple(diff.get("newBBoxPdf"))
            if op and np_pg and box and _table_cells_present_on_opposite(np_pg, box, op):
                degraded_table_boxes.setdefault(("new", int(diff["newPage"])), []).append(
                    (box, str(op.get("normText") or ""))
                )
                working_diffs.append(
                    {
                        **diff,
                        "diffType": "layout",
                        "risk": "low",
                        "needsReview": True,
                        "evidence": {
                            **ev,
                            "kind": "table_structure_degraded",
                            "note": "仅一侧识别到表格框，对侧页面包含相同单元格文本内容；已降级为结构退化提示。",
                        },
                    }
                )
                continue
        working_diffs.append(diff)

    missing_table_boxes: dict[int, list[list[float]]] = {}
    added_table_boxes: dict[int, list[list[float]]] = {}
    for diff in working_diffs:
        ev = diff.get("evidence") or {}
        kind = ev.get("kind")
        if diff.get("diffType") == "table_data" and kind == "missing_table" and diff.get("oldPage"):
            box = _box_tuple(diff.get("oldBBoxPdf"))
            if box:
                missing_table_boxes.setdefault(int(diff["oldPage"]), []).append(box)
        elif diff.get("diffType") == "table_data" and kind == "added_table" and diff.get("newPage"):
            box = _box_tuple(diff.get("newBBoxPdf"))
            if box:
                added_table_boxes.setdefault(int(diff["newPage"]), []).append(box)

    filtered: list[dict[str, Any]] = []
    pos_groups: dict[tuple[int | None, int | None], list[tuple[int, dict[str, Any]]]] = {}

    for diff in working_diffs:
        ev = diff.get("evidence") or {}
        kind = ev.get("kind")
        if diff.get("method") == "pymupdf-text-block":
            if kind == "delete" and diff.get("oldPage"):
                box = _box_tuple(diff.get("oldBBoxPdf"))
                if any(_center_inside(box, tb) for tb in missing_table_boxes.get(int(diff["oldPage"]), [])):
                    continue
                old_norm = str(ev.get("oldNorm") or normalize_text(str(diff.get("oldText") or "")))
                if any(
                    _center_inside(box, tb) and (not old_norm or old_norm in opp_norm)
                    for tb, opp_norm in degraded_table_boxes.get(("old", int(diff["oldPage"])), [])
                ):
                    continue
            elif kind == "insert" and diff.get("newPage"):
                box = _box_tuple(diff.get("newBBoxPdf"))
                if any(_center_inside(box, tb) for tb in added_table_boxes.get(int(diff["newPage"]), [])):
                    continue
                new_norm = str(ev.get("newNorm") or normalize_text(str(diff.get("newText") or "")))
                if any(
                    _center_inside(box, tb) and (not new_norm or new_norm in opp_norm)
                    for tb, opp_norm in degraded_table_boxes.get(("new", int(diff["newPage"])), [])
                ):
                    continue

        idx = len(filtered)
        filtered.append(diff)
        if diff.get("diffType") == "layout" and kind == "position":
            key = (diff.get("oldPage"), diff.get("newPage"))
            pos_groups.setdefault(key, []).append((idx, diff))

    drop_indices: set[int] = set()
    replacements: dict[int, dict[str, Any]] = {}
    for _key, items in pos_groups.items():
        if len(items) < 4:
            continue
        ordered_items = sorted(
            items,
            key=lambda pair: float((_box_tuple(pair[1].get("oldBBoxPdf")) or [0, 0, 0, 0])[1]),
        )
        runs: list[list[tuple[int, dict[str, Any]]]] = []
        for idx, d in ordered_items:
            dx = float((d.get("evidence") or {}).get("dx") or 0.0)
            dy = float((d.get("evidence") or {}).get("dy") or 0.0)
            if not runs:
                runs.append([(idx, d)])
                continue
            cur = runs[-1]
            cur_dxs = [float((x.get("evidence") or {}).get("dx") or 0.0) for _, x in cur]
            cur_dys = [float((x.get("evidence") or {}).get("dy") or 0.0) for _, x in cur]
            mean_dx = sum(cur_dxs) / len(cur_dxs)
            mean_dy = sum(cur_dys) / len(cur_dys)
            if abs(dx - mean_dx) <= 4.0 and abs(dy - mean_dy) <= 4.0:
                cur.append((idx, d))
            else:
                runs.append([(idx, d)])

        is_single_global = len(runs) == 1 and len(runs[0]) >= 5
        for run in runs:
            if len(run) < 4:
                continue
            dxs = [float((d.get("evidence") or {}).get("dx") or 0.0) for _, d in run]
            dys = [float((d.get("evidence") or {}).get("dy") or 0.0) for _, d in run]
            if _stddev(dxs) > 2.5 or _stddev(dys) > 2.5:
                continue
            mean_dx = round(sum(dxs) / len(dxs), 2)
            mean_dy = round(sum(dys) / len(dys), 2)
            first_idx, first = run[0]
            for idx, _d in run[1:]:
                drop_indices.add(idx)
            cluster_kind = "global_margin_shift" if is_single_global else "anchor_band_shift"
            replacements[first_idx] = {
                **first,
                "risk": "medium" if max(mean_dx, mean_dy) > 15 else "low",
                "oldText": (
                    f"整页 {len(run)} 处文本整体偏移"
                    if is_single_global
                    else f"局部区段 {len(run)} 处文本锚点顺延"
                ),
                "newText": f"dx≈{mean_dx}pt dy≈{mean_dy}pt",
                "oldBBox": _union_pct([d.get("oldBBox") for _, d in run]),
                "newBBox": _union_pct([d.get("newBBox") for _, d in run]),
                "oldBBoxPdf": _union_pdf([d.get("oldBBoxPdf") for _, d in run]),
                "newBBoxPdf": _union_pdf([d.get("newBBoxPdf") for _, d in run]),
                "evidence": {
                    "kind": cluster_kind,
                    "dx": mean_dx,
                    "dy": mean_dy,
                    "count": len(run),
                    "note": "同区段内容呈现一致位移，已按内容锚点聚类为单条版式差异。",
                },
            }

    out: list[dict[str, Any]] = []
    for idx, diff in enumerate(filtered):
        if idx in drop_indices:
            continue
        out.append(replacements.get(idx, diff))
    return out


def collect_explained_boxes(
    diffs: list[dict[str, Any]],
) -> dict[tuple[int, int], tuple[list[list[float]], list[list[float]]]]:
    """收集已被文本/表格/图元/二维码/版式引擎解释的 PDF 坐标框，供视觉层残差屏蔽去重。"""
    explained: dict[tuple[int, int], tuple[list[list[float]], list[list[float]]]] = {}
    for diff in diffs:
        if diff.get("method") == "opencv-visual":
            continue
        old_page = diff.get("oldPage")
        new_page = diff.get("newPage")
        if not old_page or not new_page:
            continue
        key = (int(old_page), int(new_page))
        old_list, new_list = explained.setdefault(key, ([], []))
        old_box = _box_tuple(diff.get("oldBBoxPdf"))
        new_box = _box_tuple(diff.get("newBBoxPdf"))
        if old_box:
            old_list.append(old_box)
        if new_box:
            new_list.append(new_box)
        ev = diff.get("evidence")
        if isinstance(ev, dict):
            for entry in ev.get("explainedContinuationBoxes") or []:
                if not isinstance(entry, dict):
                    continue
                ep_o = entry.get("oldPage")
                ep_n = entry.get("newPage")
                if not ep_o or not ep_n:
                    continue
                eo_list, en_list = explained.setdefault((int(ep_o), int(ep_n)), ([], []))
                eo_box = _box_tuple(entry.get("oldBBoxPdf"))
                en_box = _box_tuple(entry.get("newBBoxPdf"))
                if eo_box:
                    eo_list.append(eo_box)
                if en_box:
                    en_list.append(en_box)
    return explained
