"""Pure-deterministic native vector table topology normalizer (zero-model TSR).

Extracts tables directly from PyMuPDF `page.get_drawings()` primitives + text spans:
1. Normalizes 1-rect vs 4-segments, thin filled-rect rules, 0-width hairlines, and collinear dashed lines.
2. Computes exact X/Y grid intersections and uses Union-Find on missing interior edges for arbitrary
   column `rowspan` and `colspan`.
3. Builds 1-3 row hierarchical header paths and supports zebra-striped borderless tables.
4. Enforces a Fail-Closed text conservation check (`boundaryUncertain=True` if any text inside table
   bbox was not captured by cells).
"""

from __future__ import annotations

from bisect import bisect_right
from typing import Any

from app.services.pdf_compare.normalize import normalize_text
from app.services.pdf_compare.session import transform_bbox

_AXIS_TOL = 2.0
_DASH_GAP_TOL = 8.0
_MIN_SEG_LEN = 6.0
_MAX_RULE_THICKNESS = 2.2


def _cluster_coords(vals: list[float], tol: float = _AXIS_TOL) -> list[float]:
    if not vals:
        return []
    ordered = sorted(vals)
    clusters: list[list[float]] = [[ordered[0]]]
    for v in ordered[1:]:
        if v - clusters[-1][-1] <= tol:
            clusters[-1].append(v)
        else:
            clusters.append([v])
    return [round(sum(c) / len(c), 2) for c in clusters]


def _merge_collinear(
    segs: list[tuple[float, float, float]],
    *,
    axis_tol: float = _AXIS_TOL,
    gap_tol: float = _DASH_GAP_TOL,
) -> list[tuple[float, float, float]]:
    """Merge collinear / dashed segments `(axis_coord, start, end)`."""
    if not segs:
        return []
    segs_sorted = sorted(segs, key=lambda s: (s[0], s[1]))
    groups: list[list[tuple[float, float, float]]] = [[segs_sorted[0]]]
    for s in segs_sorted[1:]:
        if abs(s[0] - groups[-1][0][0]) <= axis_tol:
            groups[-1].append(s)
        else:
            groups.append([s])

    merged: list[tuple[float, float, float]] = []
    for grp in groups:
        avg_axis = sum(s[0] for s in grp) / len(grp)
        intervals = sorted((min(s[1], s[2]), max(s[1], s[2])) for s in grp)
        cur_s, cur_e = intervals[0]
        for s0, e0 in intervals[1:]:
            if s0 <= cur_e + gap_tol:
                cur_e = max(cur_e, e0)
            else:
                if cur_e - cur_s >= _MIN_SEG_LEN:
                    merged.append((round(avg_axis, 2), round(cur_s, 2), round(cur_e, 2)))
                cur_s, cur_e = s0, e0
        if cur_e - cur_s >= _MIN_SEG_LEN:
            merged.append((round(avg_axis, 2), round(cur_s, 2), round(cur_e, 2)))
    return merged


def _extract_raw_segments_and_bands(
    page: Any,
    rot_mat: Any = None,
    *,
    raw_drawings: list[dict[str, Any]] | None = None,
) -> tuple[list[tuple[float, float, float]], list[tuple[float, float, float]], list[dict[str, Any]]]:
    """Extract horizontal segments (y, x0, x1), vertical segments (x, y0, y1), and shaded fill bands."""
    h_segs: list[tuple[float, float, float]] = []
    v_segs: list[tuple[float, float, float]] = []
    fill_bands: list[dict[str, Any]] = []

    if raw_drawings is None:
        try:
            raw_drawings = page.get_drawings() or []
        except Exception:
            return h_segs, v_segs, fill_bands
    elif not raw_drawings:
        return h_segs, v_segs, fill_bands

    for d in raw_drawings:
        has_stroke = d.get("color") is not None
        fill = d.get("fill")
        has_fill = fill is not None
        items = d.get("items") or []

        for item in items:
            if not item:
                continue
            op = item[0]
            if op == "l" and len(item) >= 3:
                p1, p2 = item[1], item[2]
                bb = transform_bbox([min(p1.x, p2.x), min(p1.y, p2.y), max(p1.x, p2.x), max(p1.y, p2.y)], rot_mat)
                w = bb[2] - bb[0]
                h = bb[3] - bb[1]
                if h <= _MAX_RULE_THICKNESS and w >= _MIN_SEG_LEN:
                    h_segs.append(((bb[1] + bb[3]) * 0.5, bb[0], bb[2]))
                elif w <= _MAX_RULE_THICKNESS and h >= _MIN_SEG_LEN:
                    v_segs.append(((bb[0] + bb[2]) * 0.5, bb[1], bb[3]))
            elif op == "re" and len(item) >= 2:
                r = item[1]
                bb = transform_bbox([r.x0, r.y0, r.x1, r.y1], rot_mat)
                w = bb[2] - bb[0]
                h = bb[3] - bb[1]
                if w < 1.0 and h < 1.0:
                    continue
                # Thin filled or stroked rect -> single line rule
                if h <= _MAX_RULE_THICKNESS and w >= _MIN_SEG_LEN:
                    h_segs.append(((bb[1] + bb[3]) * 0.5, bb[0], bb[2]))
                elif w <= _MAX_RULE_THICKNESS and h >= _MIN_SEG_LEN:
                    v_segs.append(((bb[0] + bb[2]) * 0.5, bb[1], bb[3]))
                else:
                    if has_stroke:
                        # 1 stroked rect -> 4 boundary segments
                        h_segs.append((bb[1], bb[0], bb[2]))
                        h_segs.append((bb[3], bb[0], bb[2]))
                        v_segs.append((bb[0], bb[1], bb[3]))
                        v_segs.append((bb[2], bb[1], bb[3]))
                    if has_fill and w >= 120.0 and 10.0 <= h <= 46.0:
                        fill_bands.append({"bbox": bb, "fill": tuple(round(float(c), 3) for c in fill) if isinstance(fill, (list, tuple)) else ()})

    return _merge_collinear(h_segs), _merge_collinear(v_segs), fill_bands


def _has_h_edge(h_segs: list[tuple[float, float, float]], y: float, x0: float, x1: float) -> bool:
    span = max(1.0, x1 - x0)
    covered = 0.0
    for hy, hx0, hx1 in h_segs:
        if abs(hy - y) <= _AXIS_TOL + 1.0:
            ov = min(hx1, x1) - max(hx0, x0)
            if ov > 0:
                covered += ov
    return covered / span >= 0.65


def _has_v_edge(v_segs: list[tuple[float, float, float]], x: float, y0: float, y1: float) -> bool:
    span = max(1.0, y1 - y0)
    covered = 0.0
    for vx, vy0, vy1 in v_segs:
        if abs(vx - x) <= _AXIS_TOL + 1.0:
            ov = min(vy1, y1) - max(vy0, y0)
            if ov > 0:
                covered += ov
    return covered / span >= 0.65


def _bucket_segments_by_axis(
    segs: list[tuple[float, float, float]],
    coords: list[float],
    tol: float = _AXIS_TOL + 1.0,
) -> list[list[tuple[float, float, float]]]:
    """Assign each axis-aligned segment to all clustered grid lines within tol for O(1) edge queries."""
    buckets: list[list[tuple[float, float, float]]] = [[] for _ in coords]
    if not coords or not segs:
        return buckets
    n_coords = len(coords)
    for seg in segs:
        axis = seg[0]
        idx = bisect_right(coords, axis)
        # Check neighboring grid lines around insertion point
        lo = idx - 1
        while lo >= 0 and axis - coords[lo] <= tol:
            buckets[lo].append(seg)
            lo -= 1
        hi = idx
        while hi < n_coords and coords[hi] - axis <= tol:
            buckets[hi].append(seg)
            hi += 1
    return buckets


def _find_band_index(coords: list[float], val: float, tol: float = 1.5) -> int:
    """Find first interval r in [0, len(coords)-2] such that coords[r] - tol <= val <= coords[r+1] + tol."""
    n_bands = len(coords) - 1
    if n_bands <= 0:
        return -1
    idx = bisect_right(coords, val + tol) - 1
    # Check candidate and its immediate left neighbor in case of tolerance overlap (preserves first-match order)
    start = max(0, idx - 1)
    end = min(n_bands - 1, idx + 1)
    for r in range(start, end + 1):
        if coords[r] - tol <= val <= coords[r + 1] + tol:
            return r
    return -1


def _spans_from_blocks(blocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for blk in blocks:
        for sp in blk.get("spans") or []:
            txt = str(sp.get("text") or "").strip()
            bb = sp.get("bbox")
            if txt and bb and len(bb) >= 4:
                out.append(sp)
    return out


def _cluster_grid_components(
    h_segs: list[tuple[float, float, float]],
    v_segs: list[tuple[float, float, float]],
) -> list[tuple[list[tuple[float, float, float]], list[tuple[float, float, float]]]]:
    """Split page segments into connected table bounding components."""
    if len(h_segs) < 3 or len(v_segs) < 2:
        return []
    # Build bounding boxes for every segment and connect intersecting/near-touching segments
    n_h = len(h_segs)
    n_v = len(v_segs)
    total = n_h + n_v
    parent = list(range(total))

    def _find(a: int) -> int:
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def _union(a: int, b: int) -> None:
        ra, rb = _find(a), _find(b)
        if ra != rb:
            parent[ra] = rb

    tol = 4.0
    for hi, (hy, hx0, hx1) in enumerate(h_segs):
        for vi, (vx, vy0, vy1) in enumerate(v_segs):
            if (hx0 - tol <= vx <= hx1 + tol) and (vy0 - tol <= hy <= vy1 + tol):
                _union(hi, n_h + vi)

    comp_h: dict[int, list[tuple[float, float, float]]] = {}
    comp_v: dict[int, list[tuple[float, float, float]]] = {}
    for hi, seg in enumerate(h_segs):
        comp_h.setdefault(_find(hi), []).append(seg)
    for vi, seg in enumerate(v_segs):
        comp_v.setdefault(_find(n_h + vi), []).append(seg)

    out: list[tuple[list[tuple[float, float, float]], list[tuple[float, float, float]]]] = []
    for root in sorted(set(comp_h.keys()) & set(comp_v.keys())):
        hs = comp_h[root]
        vs = comp_v[root]
        if len(hs) >= 3 and len(vs) >= 2:
            out.append((hs, vs))
    return out


def extract_vector_topology_tables(
    page: Any,
    blocks: list[dict[str, Any]],
    rot_mat: Any = None,
    *,
    raw_drawings: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Build exact-topology tables from native PDF drawings with Union-Find rowspan/colspan & text conservation."""
    from app.services.pdf_compare.tables import _as_table

    h_segs, v_segs, fill_bands = _extract_raw_segments_and_bands(
        page,
        rot_mat=rot_mat,
        raw_drawings=raw_drawings,
    )
    all_spans = _spans_from_blocks(blocks)
    if not all_spans:
        return []

    tables_out: list[dict[str, Any]] = []

    # 1. Bordered / dashed / 0-width / 1-rect vector grids
    for hs, vs in _cluster_grid_components(h_segs, v_segs):
        ys = _cluster_coords([s[0] for s in hs])
        xs = _cluster_coords([s[0] for s in vs])
        if len(ys) < 3 or len(xs) < 3:
            continue
        n_rows = len(ys) - 1
        n_cols = len(xs) - 1
        if n_rows < 2 or n_cols < 2 or n_rows > 120 or n_cols > 24:
            continue

        # Pre-bucket segments by clustered grid lines so edge checks are O(1) instead of O(len(segs))
        h_buckets = _bucket_segments_by_axis(hs, ys)
        v_buckets = _bucket_segments_by_axis(vs, xs)

        # Union-Find on atomic grid cells (r, c) for missing interior borders -> exact rowspan/colspan
        parent = list(range(n_rows * n_cols))

        def _uf_find(a: int) -> int:
            while parent[a] != a:
                parent[a] = parent[parent[a]]
                a = parent[a]
            return a

        def _uf_union(a: int, b: int) -> None:
            ra, rb = _uf_find(a), _uf_find(b)
            if ra != rb:
                parent[max(ra, rb)] = min(ra, rb)

        for r in range(n_rows):
            y_top, y_bot = ys[r], ys[r + 1]
            h_next_bucket = h_buckets[r + 1] if r + 1 < n_rows else None
            for c in range(n_cols):
                idx = r * n_cols + c
                if c + 1 < n_cols and not _has_v_edge(v_buckets[c + 1], xs[c + 1], y_top, y_bot):
                    _uf_union(idx, r * n_cols + (c + 1))
                if h_next_bucket is not None and not _has_h_edge(h_next_bucket, y_bot, xs[c], xs[c + 1]):
                    _uf_union(idx, (r + 1) * n_cols + c)

        # Compute bounding box for each merged logical cell
        merged_bounds: dict[int, list[int]] = {}
        for r in range(n_rows):
            for c in range(n_cols):
                root = _uf_find(r * n_cols + c)
                if root not in merged_bounds:
                    merged_bounds[root] = [r, c, r, c]
                else:
                    b = merged_bounds[root]
                    b[0] = min(b[0], r)
                    b[1] = min(b[1], c)
                    b[2] = max(b[2], r)
                    b[3] = max(b[3], c)

        tbl_bbox = [xs[0], ys[0], xs[-1], ys[-1]]
        inside_spans = [
            sp
            for sp in all_spans
            if tbl_bbox[0] - 2.0 <= (sp["bbox"][0] + sp["bbox"][2]) * 0.5 <= tbl_bbox[2] + 2.0
            and tbl_bbox[1] - 2.0 <= (sp["bbox"][1] + sp["bbox"][3]) * 0.5 <= tbl_bbox[3] + 2.0
        ]
        if not inside_spans:
            continue

        # Assign spans into their merged logical cells
        cell_spans: dict[int, list[dict[str, Any]]] = {}
        captured_count = 0
        for sp in inside_spans:
            cx = (float(sp["bbox"][0]) + float(sp["bbox"][2])) * 0.5
            cy = (float(sp["bbox"][1]) + float(sp["bbox"][3])) * 0.5
            r_hit = _find_band_index(ys, cy, 1.5)
            c_hit = _find_band_index(xs, cx, 1.5)
            if r_hit >= 0 and c_hit >= 0:
                root = _uf_find(r_hit * n_cols + c_hit)
                cell_spans.setdefault(root, []).append(sp)
                captured_count += 1

        cell_texts: dict[int, str] = {}
        for root, sps in cell_spans.items():
            sps_sorted = sorted(sps, key=lambda s: (round(float(s["bbox"][1]) / 4.0), float(s["bbox"][0])))
            cell_texts[root] = "".join(str(s.get("text") or "").strip() for s in sps_sorted)

        # Build canonical dense grid propagating arbitrary-column rowspan/colspan cleanly
        raw_rows: list[list[str | None]] = []
        cell_boxes: list[list[list[float] | None]] = []
        has_merged = any((b[2] > b[0] or b[3] > b[1]) for b in merged_bounds.values())
        for r in range(n_rows):
            row_vals: list[str | None] = []
            row_boxes: list[list[float] | None] = []
            for c in range(n_cols):
                root = _uf_find(r * n_cols + c)
                r0, c0, r1, c1 = merged_bounds[root]
                txt = cell_texts.get(root, "")
                # Propagate vertical rowspan text into all spanned body rows (every column, not only col 0!)
                if r == r0 and c == c0:
                    row_vals.append(txt)
                elif r > r0 and c == c0:
                    row_vals.append(txt)
                elif c > c0:
                    # Horizontal colspan: preserve None on first rows so multi-row header folding works,
                    # and empty string on body rows to avoid duplicating amounts horizontally.
                    row_vals.append(None if r <= 2 else "")
                else:
                    row_vals.append("")
                row_boxes.append([xs[c0], ys[r0], xs[c1 + 1], ys[r1 + 1]])
            raw_rows.append(row_vals)
            cell_boxes.append(row_boxes)

        item = _as_table(raw_rows, tbl_bbox, cell_boxes, "vector-topology")
        if item:
            item["hasMergedCells"] = bool(item.get("hasMergedCells") or has_merged)
            # Fail-Closed text conservation check: if any text inside bbox was missed, mark boundaryUncertain
            if captured_count < len(inside_spans):
                item["boundaryUncertain"] = True
            tables_out.append(item)

    # 2. Zebra-striped borderless tables (stacked horizontal fill bands)
    if len(fill_bands) >= 3:
        zb_tables = _extract_zebra_band_tables(fill_bands, all_spans, tables_out)
        tables_out.extend(zb_tables)

    return tables_out


def _extract_zebra_band_tables(
    fill_bands: list[dict[str, Any]],
    all_spans: list[dict[str, Any]],
    existing_tables: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Reconstruct borderless zebra-striped tables from alternating shaded horizontal bands."""
    from app.services.pdf_compare.tables import _as_table, _same_table_region

    bands = sorted(fill_bands, key=lambda b: float(b["bbox"][1]))
    # Group bands with consistent x0/x1 width
    runs: list[list[dict[str, Any]]] = []
    for b in bands:
        bb = b["bbox"]
        placed = False
        for run in runs:
            rbb = run[-1]["bbox"]
            if (
                abs(bb[0] - rbb[0]) <= 8.0
                and abs(bb[2] - rbb[2]) <= 8.0
                and -2.0 <= (bb[1] - rbb[3]) <= 48.0
            ):
                run.append(b)
                placed = True
                break
        if not placed:
            runs.append([b])

    out: list[dict[str, Any]] = []
    for run in runs:
        if len(run) < 3:
            continue
        x0 = min(b["bbox"][0] for b in run)
        x1 = max(b["bbox"][2] for b in run)
        y0 = min(b["bbox"][1] for b in run)
        y1 = max(b["bbox"][3] for b in run)
        tbl_bbox = [round(x0, 2), round(y0, 2), round(x1, 2), round(y1, 2)]
        if any(_same_table_region(tbl_bbox, t["bbox"]) for t in existing_tables):
            continue

        # Collect spans inside [x0, x1] x [y0 - 30, y1] (including an unshaded header row right above band 0)
        cand_spans = [
            sp
            for sp in all_spans
            if x0 - 4.0 <= (sp["bbox"][0] + sp["bbox"][2]) * 0.5 <= x1 + 4.0
            and y0 - 30.0 <= (sp["bbox"][1] + sp["bbox"][3]) * 0.5 <= y1 + 4.0
        ]
        if len(cand_spans) < 6:
            continue

        # Cluster spans into visual rows (4.5pt baseline tolerance)
        visual_rows: list[list[dict[str, Any]]] = []
        for sp in sorted(cand_spans, key=lambda s: (float(s["bbox"][1]), float(s["bbox"][0]))):
            sy = float(sp["bbox"][1])
            if visual_rows and abs(float(visual_rows[-1][0]["bbox"][1]) - sy) <= 4.5:
                visual_rows[-1].append(sp)
            else:
                visual_rows.append([sp])

        if len(visual_rows) < 3:
            continue

        # Discover column X centers via gap-separated span projection (works for left/right/center aligned cols!)
        col_anchors: list[tuple[float, float]] = []
        for row in visual_rows:
            row.sort(key=lambda s: float(s["bbox"][0]))
            for sp in row:
                sx0, sx1 = float(sp["bbox"][0]), float(sp["bbox"][2])
                hit = next((i for i, (ax0, ax1) in enumerate(col_anchors) if min(sx1, ax1) - max(sx0, ax0) >= -4.0), -1)
                if hit >= 0:
                    ax0, ax1 = col_anchors[hit]
                    col_anchors[hit] = (min(ax0, sx0), max(ax1, sx1))
                else:
                    col_anchors.append((sx0, sx1))
        col_anchors.sort(key=lambda a: a[0])
        if len(col_anchors) < 2 or len(col_anchors) > 16:
            continue

        raw_rows: list[list[str]] = []
        cell_boxes: list[list[list[float] | None]] = []
        for row in visual_rows:
            rvals = ["" for _ in col_anchors]
            rboxes: list[list[float] | None] = [None for _ in col_anchors]
            for sp in row:
                cx = (float(sp["bbox"][0]) + float(sp["bbox"][2])) * 0.5
                c_idx = min(range(len(col_anchors)), key=lambda i: abs(cx - (col_anchors[i][0] + col_anchors[i][1]) * 0.5))
                txt = str(sp.get("text") or "").strip()
                rvals[c_idx] = (rvals[c_idx] + " " + txt).strip() if rvals[c_idx] else txt
                sb = list(sp["bbox"])
                if rboxes[c_idx] is None:
                    rboxes[c_idx] = sb
                else:
                    prev = rboxes[c_idx]
                    assert prev is not None
                    rboxes[c_idx] = [min(prev[0], sb[0]), min(prev[1], sb[1]), max(prev[2], sb[2]), max(prev[3], sb[3])]
            if any(normalize_text(v) for v in rvals):
                raw_rows.append(rvals)
                cell_boxes.append(rboxes)

        if len(raw_rows) >= 3:
            item = _as_table(raw_rows, tbl_bbox, cell_boxes, "vector-zebra")
            if item:
                out.append(item)
    return out
