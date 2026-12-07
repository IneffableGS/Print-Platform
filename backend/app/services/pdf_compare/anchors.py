from __future__ import annotations

from typing import Any


def _collect_text_units(page: dict[str, Any]) -> list[dict[str, Any]]:
    units: list[dict[str, Any]] = []
    for block in page.get("blocks") or []:
        clauses = block.get("clauses") or []
        if clauses:
            units.extend(clauses)
        elif block.get("norm"):
            units.append({"norm": block["norm"], "bbox": block.get("bbox")})
    return units


def _unique_map(units: list[dict[str, Any]]) -> dict[str, list[float]]:
    counts: dict[str, int] = {}
    boxes: dict[str, list[float]] = {}
    for unit in units:
        norm = str(unit.get("norm") or "")
        bbox = unit.get("bbox")
        if len(norm) < 4 or not bbox or len(bbox) < 4:
            continue
        counts[norm] = counts.get(norm, 0) + 1
        boxes[norm] = bbox
    return {norm: box for norm, box in boxes.items() if counts.get(norm) == 1}


def _longest_increasing_subsequence(anchors: list[tuple[float, float, float, float]]) -> list[tuple[float, float, float, float]]:
    """Enforce monotonic vertical correspondence by LIS on new_y_norm."""
    if len(anchors) <= 1:
        return anchors
    n = len(anchors)
    dp = [1] * n
    prev = [-1] * n
    for i in range(n):
        for j in range(i):
            if anchors[j][1] < anchors[i][1] and dp[j] + 1 > dp[i]:
                dp[i] = dp[j] + 1
                prev[i] = j
    best_end = max(range(n), key=lambda idx: dp[idx])
    out: list[tuple[float, float, float, float]] = []
    cur = best_end
    while cur != -1:
        out.append(anchors[cur])
        cur = prev[cur]
    out.reverse()
    return out


def compute_page_anchor_bands(
    old_page: dict[str, Any],
    new_page: dict[str, Any],
) -> list[dict[str, float]]:
    """Extract monotonic content anchors and partition page into local piecewise-shift bands."""
    old_h = max(1.0, float(old_page.get("height") or 1.0))
    new_h = max(1.0, float(new_page.get("height") or 1.0))

    raw_anchors: list[tuple[float, float, float, float]] = []

    old_u = _unique_map(_collect_text_units(old_page))
    new_u = _unique_map(_collect_text_units(new_page))
    for norm, ob in old_u.items():
        nb = new_u.get(norm)
        if nb is None:
            continue
        raw_anchors.append(
            (
                float(ob[1]) / old_h,
                float(nb[1]) / new_h,
                float(nb[0]) - float(ob[0]),
                float(nb[1]) - float(ob[1]),
            )
        )

    old_tables = list(old_page.get("tables") or [])
    new_tables = list(new_page.get("tables") or [])
    if old_tables and new_tables:
        from app.services.pdf_compare.tables import _match_table_pair
    for lt in old_tables:
        best: tuple[float, dict[str, Any] | None] = (0.0, None)
        for rt in new_tables:
            score = _match_table_pair(lt, rt)
            if score >= 0.60 and score > best[0]:
                best = (score, rt)
        if best[1] is not None and lt.get("bbox") and best[1].get("bbox"):
            ob = lt["bbox"]
            nb = best[1]["bbox"]
            raw_anchors.append(
                (
                    float(ob[1]) / old_h,
                    float(nb[1]) / new_h,
                    float(nb[0]) - float(ob[0]),
                    float(nb[1]) - float(ob[1]),
                )
            )

    old_qr = {q.get("text"): q.get("bbox") for q in (old_page.get("qrCodes") or []) if q.get("text") and q.get("bbox")}
    for q in new_page.get("qrCodes") or []:
        ob = old_qr.get(q.get("text"))
        nb = q.get("bbox")
        if ob and nb:
            raw_anchors.append(
                (
                    float(ob[1]) / old_h,
                    float(nb[1]) / new_h,
                    float(nb[0]) - float(ob[0]),
                    float(nb[1]) - float(ob[1]),
                )
            )

    if not raw_anchors:
        return []
    raw_anchors.sort(key=lambda item: (item[0], item[1]))
    mono = _longest_increasing_subsequence(raw_anchors)

    bands: list[dict[str, Any]] = []
    for old_yn, new_yn, dx, dy in mono:
        if not bands:
            bands.append(
                {
                    "oldY0": old_yn,
                    "oldY1": old_yn,
                    "newY0": new_yn,
                    "newY1": new_yn,
                    "dxs": [dx],
                    "dys": [dy],
                }
            )
            continue
        cur = bands[-1]
        mean_dx = sum(cur["dxs"]) / len(cur["dxs"])
        mean_dy = sum(cur["dys"]) / len(cur["dys"])
        if abs(dx - mean_dx) <= 6.0 and abs(dy - mean_dy) <= 6.0:
            cur["oldY1"] = max(cur["oldY1"], old_yn)
            cur["newY1"] = max(cur["newY1"], new_yn)
            cur["dxs"].append(dx)
            cur["dys"].append(dy)
        else:
            bands.append(
                {
                    "oldY0": old_yn,
                    "oldY1": old_yn,
                    "newY0": new_yn,
                    "newY1": new_yn,
                    "dxs": [dx],
                    "dys": [dy],
                }
            )

    return [
        {
            "oldY0": round(b["oldY0"], 4),
            "oldY1": round(b["oldY1"], 4),
            "newY0": round(b["newY0"], 4),
            "newY1": round(b["newY1"], 4),
            "dx": round(sum(b["dxs"]) / len(b["dxs"]), 2),
            "dy": round(sum(b["dys"]) / len(b["dys"]), 2),
            "count": float(len(b["dys"])),
        }
        for b in bands
    ]


def lookup_anchor_shift(
    bands: list[dict[str, float]],
    old_y_pt: float,
    old_height: float,
) -> tuple[float, float]:
    if not bands or old_height <= 0:
        return (0.0, 0.0)
    yn = max(0.0, min(1.0, old_y_pt / old_height))
    for band in bands:
        if band["oldY0"] - 0.03 <= yn <= band["oldY1"] + 0.03:
            return (float(band["dx"]), float(band["dy"]))
    nearest = min(
        bands,
        key=lambda b: min(abs(yn - b["oldY0"]), abs(yn - b["oldY1"])),
    )
    return (float(nearest["dx"]), float(nearest["dy"]))
