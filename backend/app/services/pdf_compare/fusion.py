from __future__ import annotations

import math
from typing import Any

from app.services.pdf_compare.evidence import EvidenceLedger, EvidenceRelation
from app.services.pdf_compare.normalize import normalize_text

# 仅允许已确认局部语义的紧致逐元素小框参与视觉残差屏蔽，严禁大范围聚类框或缺失/退化整表框误遮视觉异常
_EXPLAINED_ELEMENT_KINDS = {
    "replace",
    "delete",
    "insert",
    "font",
    "color",
    "position",
    "cell",
    "cell_change",
    "missing_row",
    "added_row",
    "missing_column",
    "added_column",
    "row_added",
    "row_deleted",
    "row_order",
    "column_order",
    "table_pagination_shift",
    "missing_drawing",
    "added_drawing",
    "drawing_attr",
    "missing_image",
    "added_image",
    "image_shift",
    "image_changed",
    "image_content",
    "stamp_missing",
    "stamp_added",
    "stamp_changed",
    "vector_checkbox_change",
    "missing_qr",
    "added_qr",
}
_FORBIDDEN_EXPLAINED_KINDS = {
    "global_margin_shift",
    "anchor_band_shift",
    "missing_table",
    "added_table",
    "table_structure_degraded",
    "dense_drawing_mismatch",
}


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


def _boxes_overlap_or_inside(inner: list[float] | None, outer: list[float] | None, pad: float = 4.0) -> bool:
    if not inner or not outer:
        return False
    if _center_inside(inner, outer, pad=pad):
        return True
    ix0 = max(inner[0], outer[0] - pad)
    iy0 = max(inner[1], outer[1] - pad)
    ix1 = min(inner[2], outer[2] + pad)
    iy1 = min(inner[3], outer[3] + pad)
    if ix1 <= ix0 or iy1 <= iy0:
        return False
    inter = (ix1 - ix0) * (iy1 - iy0)
    ia = max(1.0, (inner[2] - inner[0]) * (inner[3] - inner[1]))
    return (inter / ia) >= 0.45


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


def _extract_visual_lines(page: dict[str, Any]) -> list[str]:
    """从对侧页面重建自上而下、从左到右的有序规范化视觉文本行。"""
    spans: list[tuple[float, float, str]] = []
    for block in page.get("blocks") or []:
        block_spans = block.get("spans") or []
        if block_spans:
            for sp in block_spans:
                txt = str(sp.get("text") or "").strip()
                bb = sp.get("bbox")
                if txt and bb and len(bb) >= 4:
                    spans.append((float(bb[0]), float(bb[1]), txt))
        else:
            txt = str(block.get("text") or "").strip()
            bb = block.get("bbox")
            if txt and bb and len(bb) >= 4:
                for sub_idx, line in enumerate(txt.splitlines()):
                    if line.strip():
                        spans.append((float(bb[0]), float(bb[1]) + sub_idx * 10.0, line.strip()))
    if spans:
        spans.sort(key=lambda item: (item[1], item[0]))
        grouped: list[list[tuple[float, float, str]]] = []
        for x, y, txt in spans:
            if grouped and abs(grouped[-1][0][1] - y) <= 5.0:
                grouped[-1].append((x, y, txt))
            else:
                grouped.append([(x, y, txt)])
        out: list[str] = []
        for line in grouped:
            line.sort(key=lambda item: item[0])
            norm = normalize_text(" ".join(item[2] for item in line))
            if norm:
                out.append(norm)
        if out:
            return out

    raw_lines = str(page.get("lineText") or page.get("rawText") or "").splitlines()
    return [normalize_text(line) for line in raw_lines if normalize_text(line)]


def _row_tokens_match_line_in_order(row_tokens: list[str], line_norm: str) -> bool:
    cursor = 0
    line_compact = line_norm.replace(",", "")
    for tok in row_tokens:
        tok_c = tok.replace(",", "")
        pos = line_compact.find(tok_c, cursor)
        if pos < 0:
            return False
        cursor = pos + len(tok_c)
    return True


def _table_rows_strictly_paired_on_opposite(
    page: dict[str, Any],
    table_bbox: list[float] | None,
    opposite_page: dict[str, Any],
) -> tuple[bool, str, str]:
    """
    严格校验单侧表格的行序与同行键值配对是否在对侧页逐行一致：
    - 仅当 >=2 个非空行在对侧各自落入同一视觉水平行、行内顺序与整表行序严格一致时返回 (True, "strict_row_order", reason)；
    - 若字面子串均存在但发生行序打乱或键值跨行错位（如两行金额互换），返回 (False, "conflict", reason) 阻止洗白。
    """
    opposite_norm = str(opposite_page.get("normText") or "").replace(",", "")
    if not opposite_norm or not table_bbox:
        return False, "missing", "对侧缺少可用于核对的文本"

    matched_tbl = None
    for tbl in page.get("tables") or []:
        tb = tbl.get("bbox")
        if not tb:
            continue
        if abs(float(tb[0]) - table_bbox[0]) <= 2.0 and abs(float(tb[1]) - table_bbox[1]) <= 2.0:
            matched_tbl = tbl
            break
    if not matched_tbl:
        return False, "missing", "未定位到原始表格对象"

    raw_rows = [list(matched_tbl.get("header") or [])] + [list(r) for r in (matched_tbl.get("rows") or [])]
    non_empty_rows: list[list[str]] = []
    all_tokens: list[str] = []
    for row in raw_rows:
        toks = [normalize_text(str(cell or "")) for cell in row]
        toks = [t for t in toks if t]
        if toks:
            non_empty_rows.append(toks)
            all_tokens.extend(toks)

    if len(non_empty_rows) < 2 or len(all_tokens) < 2:
        return False, "insufficient", "表格有效行列不足，拒绝结构退化降级"

    opp_lines = _extract_visual_lines(opposite_page)
    opp_idx = 0
    matched_rows = 0
    for row_toks in non_empty_rows:
        found_at = -1
        consumed = 1
        for k in range(opp_idx, len(opp_lines)):
            if _row_tokens_match_line_in_order(row_toks, opp_lines[k]):
                found_at = k
                consumed = 1
                break
            # Support multi-line wrapped table cells spanning 2-3 consecutive visual lines
            if k + 1 < len(opp_lines) and _row_tokens_match_line_in_order(row_toks, opp_lines[k] + opp_lines[k + 1]):
                found_at = k
                consumed = 2
                break
            if k + 2 < len(opp_lines) and _row_tokens_match_line_in_order(
                row_toks, opp_lines[k] + opp_lines[k + 1] + opp_lines[k + 2]
            ):
                found_at = k
                consumed = 3
                break
        if found_at < 0:
            all_present_unordered = all(tok.replace(",", "") in opposite_norm for tok in all_tokens)
            if all_present_unordered:
                return False, "conflict", "对侧虽包含相同单元格子串，但行序或同行键值配对不一致，疑为跨行互换/篡改"
            return False, "missing", "对侧视觉文本行未能严格匹配该表格所有有序行"
        matched_rows += 1
        opp_idx = found_at + consumed

    if matched_rows == len(non_empty_rows):
        return True, "strict_row_order", "行序与同行键值配对严格一致，确认属于单侧框线缺失的结构退化"
    return False, "missing", "表格行序匹配不完整"


def _merge_evidence_ids(existing: Any, extra: list[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for src in (existing or []), extra:
        for eid in src:
            s = str(eid)
            if s and s not in seen:
                seen.add(s)
                out.append(s)
    return out


def dedupe_and_cluster_structural_diffs(
    diffs: list[dict[str, Any]],
    *,
    old_pages: list[dict[str, Any]] | None = None,
    new_pages: list[dict[str, Any]] | None = None,
    ledger: EvidenceLedger | None = None,
) -> list[dict[str, Any]]:
    """
    P0-3 安全多源融合：
    1) 先将全部原始差异写入不可变 EvidenceLedger；
    2) 仅在行序与同行键值严格一致时才标记结构退化 EXPLAINS，键值跨行错位记录 CONFLICTS_WITH；
    3) 批注对象新增/删除解释同位置矢量图标，并保留被归并条目的 evidenceIds；
    4) 聚合同向平移片段并保留紧致 memberBoxes，供后续细粒度屏蔽。
    """
    if ledger is not None:
        ledger.record(diffs)

    old_map = {int(p["pageNumber"]): p for p in (old_pages or [])}
    new_map = {int(p["pageNumber"]): p for p in (new_pages or [])}

    degraded_table_boxes: dict[tuple[str, int], list[tuple[list[float], dict[str, Any]]]] = {}
    working_diffs: list[dict[str, Any]] = []
    for diff in diffs:
        ev = diff.get("evidence") or {}
        kind = ev.get("kind")
        if (
            diff.get("diffType") == "table_data"
            and kind in {"missing_table", "added_table"}
            and diff.get("oldPage")
            and diff.get("newPage")
            and old_map
            and new_map
        ):
            is_missing = kind == "missing_table"
            op = old_map.get(int(diff["oldPage"]))
            np_pg = new_map.get(int(diff["newPage"]))
            box = _box_tuple(diff.get("oldBBoxPdf") if is_missing else diff.get("newBBoxPdf"))
            src_page = op if is_missing else np_pg
            opp_page = np_pg if is_missing else op
            if src_page and opp_page and box:
                ok, status, reason = _table_rows_strictly_paired_on_opposite(src_page, box, opp_page)
                if ok:
                    side_key = ("old", int(diff["oldPage"])) if is_missing else ("new", int(diff["newPage"]))
                    upgraded = {
                        **diff,
                        "diffType": "layout",
                        "risk": "low",
                        "needsReview": True,
                        "evidence": {
                            **ev,
                            "kind": "table_structure_degraded",
                            "verificationMode": status,
                            "note": f"仅一侧识别到表格框，但对侧页面{reason}；已降级为结构退化提示。",
                        },
                    }
                    degraded_table_boxes.setdefault(side_key, []).append((box, upgraded))
                    working_diffs.append(upgraded)
                    continue
                if status == "conflict":
                    # 存在跨行错位/金额互换冲突：绝不降级，也不抑制相关文本差异，并在账本记录冲突边
                    if ledger is not None:
                        for eid in diff.get("evidenceIds") or []:
                            ledger.add_edge(eid, eid, EvidenceRelation.CONFLICTS_WITH, reason)
                    working_diffs.append(
                        {
                            **diff,
                            "risk": "high",
                            "needsReview": True,
                            "evidence": {
                                **ev,
                                "verificationMode": "row_order_conflict",
                                "note": reason,
                            },
                        }
                    )
                    continue
        working_diffs.append(diff)

    missing_table_diffs: dict[int, list[tuple[list[float], dict[str, Any]]]] = {}
    added_table_diffs: dict[int, list[tuple[list[float], dict[str, Any]]]] = {}
    annot_diffs_by_page: dict[tuple[str, int], list[tuple[list[float], dict[str, Any]]]] = {}
    for diff in working_diffs:
        ev = diff.get("evidence") or {}
        kind = ev.get("kind")
        if diff.get("diffType") == "table_data" and kind == "missing_table" and diff.get("oldPage"):
            box = _box_tuple(diff.get("oldBBoxPdf"))
            if box:
                missing_table_diffs.setdefault(int(diff["oldPage"]), []).append((box, diff))
        elif diff.get("diffType") == "table_data" and kind == "added_table" and diff.get("newPage"):
            box = _box_tuple(diff.get("newBBoxPdf"))
            if box:
                added_table_diffs.setdefault(int(diff["newPage"]), []).append((box, diff))
        elif diff.get("diffType") == "pdf_object" and kind == "annotation":
            if diff.get("oldPage") and diff.get("oldBBoxPdf"):
                ab = _box_tuple(diff.get("oldBBoxPdf"))
                if ab:
                    annot_diffs_by_page.setdefault(("old", int(diff["oldPage"])), []).append((ab, diff))
            if diff.get("newPage") and diff.get("newBBoxPdf"):
                ab = _box_tuple(diff.get("newBBoxPdf"))
                if ab:
                    annot_diffs_by_page.setdefault(("new", int(diff["newPage"])), []).append((ab, diff))

    filtered: list[dict[str, Any]] = []
    pos_groups: dict[tuple[int | None, int | None], list[tuple[int, dict[str, Any]]]] = {}

    for diff in working_diffs:
        ev = diff.get("evidence") or {}
        kind = ev.get("kind")
        # 批注对象的绘制图标在 PDF 中体现为同位矢量绘制：由批注对象 EXPLAINS 归并，保留原始矢量 evidenceId
        if diff.get("method") == "pymupdf-drawing" and kind in {"missing_drawing", "added_drawing", "drawing_attr"}:
            explained_by_annot = None
            if diff.get("oldPage") and diff.get("oldBBoxPdf"):
                db = _box_tuple(diff.get("oldBBoxPdf"))
                for ab, adiff in annot_diffs_by_page.get(("old", int(diff["oldPage"])), []):
                    if _boxes_overlap_or_inside(db, ab):
                        explained_by_annot = adiff
                        break
            if explained_by_annot is None and diff.get("newPage") and diff.get("newBBoxPdf"):
                db = _box_tuple(diff.get("newBBoxPdf"))
                for ab, adiff in annot_diffs_by_page.get(("new", int(diff["newPage"])), []):
                    if _boxes_overlap_or_inside(db, ab):
                        explained_by_annot = adiff
                        break
            if explained_by_annot is not None:
                d_eids = list(diff.get("evidenceIds") or [])
                a_eids = list(explained_by_annot.get("evidenceIds") or [])
                explained_by_annot["evidenceIds"] = _merge_evidence_ids(a_eids, d_eids)
                if ledger is not None and a_eids and d_eids:
                    for de in d_eids:
                        ledger.add_edge(a_eids[0], de, EvidenceRelation.EXPLAINS, "PDF 批注对象图标绘制解释对应矢量路径")
                continue

        if diff.get("method") == "pymupdf-text-block":
            if kind == "delete" and diff.get("oldPage"):
                box = _box_tuple(diff.get("oldBBoxPdf"))
                matched_tbl = next(
                    (td for tb, td in missing_table_diffs.get(int(diff["oldPage"]), []) if _center_inside(box, tb)),
                    None,
                )
                if matched_tbl is not None:
                    d_eids = list(diff.get("evidenceIds") or [])
                    t_eids = list(matched_tbl.get("evidenceIds") or [])
                    matched_tbl["evidenceIds"] = _merge_evidence_ids(t_eids, d_eids)
                    if ledger is not None and t_eids and d_eids:
                        for de in d_eids:
                            ledger.add_edge(de, t_eids[0], EvidenceRelation.DUPLICATE_OF, "缺失整表区域覆盖同一文本删除告警")
                    continue
                matched_deg = next(
                    (
                        td
                        for tb, td in degraded_table_boxes.get(("old", int(diff["oldPage"])), [])
                        if _center_inside(box, tb)
                    ),
                    None,
                )
                if matched_deg is not None:
                    d_eids = list(diff.get("evidenceIds") or [])
                    t_eids = list(matched_deg.get("evidenceIds") or [])
                    matched_deg["evidenceIds"] = _merge_evidence_ids(t_eids, d_eids)
                    if ledger is not None and t_eids and d_eids:
                        for de in d_eids:
                            ledger.add_edge(t_eids[0], de, EvidenceRelation.EXPLAINS, "严格行序校验一致的退化表格解释同位删除文本块")
                    continue
                # 对侧有新增表框而本侧无表框时：仅当该旧侧文本内容已存在于对侧表内才解释去重（修改值绝不抑制）
                old_norm_c = str(ev.get("oldNorm") or normalize_text(str(diff.get("oldText") or ""))).replace(",", "")
                new_pno_pair = diff.get("newPage")
                if old_norm_c and new_pno_pair and new_pno_pair in new_map:
                    opp_tbl_norm = str(new_map[int(new_pno_pair)].get("normText") or "").replace(",", "")
                    opp_added = next(
                        (
                            td
                            for tb, td in added_table_diffs.get(int(new_pno_pair), [])
                            if _center_inside(box, tb, pad=18.0) and old_norm_c in opp_tbl_norm
                        ),
                        None,
                    )
                    if opp_added is not None:
                        d_eids = list(diff.get("evidenceIds") or [])
                        t_eids = list(opp_added.get("evidenceIds") or [])
                        opp_added["evidenceIds"] = _merge_evidence_ids(t_eids, d_eids)
                        if ledger is not None and t_eids and d_eids:
                            for de in d_eids:
                                ledger.add_edge(t_eids[0], de, EvidenceRelation.EXPLAINS, "对侧对应表格已包含该未变更单元格，消除单侧无框伪删除告警")
                        continue
            elif kind == "insert" and diff.get("newPage"):
                box = _box_tuple(diff.get("newBBoxPdf"))
                matched_tbl = next(
                    (td for tb, td in added_table_diffs.get(int(diff["newPage"]), []) if _center_inside(box, tb)),
                    None,
                )
                if matched_tbl is not None:
                    d_eids = list(diff.get("evidenceIds") or [])
                    t_eids = list(matched_tbl.get("evidenceIds") or [])
                    matched_tbl["evidenceIds"] = _merge_evidence_ids(t_eids, d_eids)
                    if ledger is not None and t_eids and d_eids:
                        for de in d_eids:
                            ledger.add_edge(de, t_eids[0], EvidenceRelation.DUPLICATE_OF, "新增整表区域覆盖同一文本新增告警")
                    continue
                matched_deg = next(
                    (
                        td
                        for tb, td in degraded_table_boxes.get(("new", int(diff["newPage"])), [])
                        if _center_inside(box, tb)
                    ),
                    None,
                )
                if matched_deg is not None:
                    d_eids = list(diff.get("evidenceIds") or [])
                    t_eids = list(matched_deg.get("evidenceIds") or [])
                    matched_deg["evidenceIds"] = _merge_evidence_ids(t_eids, d_eids)
                    if ledger is not None and t_eids and d_eids:
                        for de in d_eids:
                            ledger.add_edge(t_eids[0], de, EvidenceRelation.EXPLAINS, "严格行序校验一致的退化表格解释同位新增文本块")
                    continue
                # 本侧扫描/OCR 页失真丢表框而旧侧同位存在 missing_table 时：仅当该新侧文字已存在于旧侧同表内才归并（如 '保单年度'/'现金价值' 等未改表头）
                new_norm_c = str(ev.get("newNorm") or normalize_text(str(diff.get("newText") or ""))).replace(",", "")
                old_pno_pair = diff.get("oldPage")
                if new_norm_c and old_pno_pair and old_pno_pair in old_map:
                    opp_tbl_norm = str(old_map[int(old_pno_pair)].get("normText") or "").replace(",", "")
                    opp_missing = next(
                        (
                            td
                            for tb, td in missing_table_diffs.get(int(old_pno_pair), [])
                            if _center_inside(box, tb, pad=18.0) and new_norm_c in opp_tbl_norm
                        ),
                        None,
                    )
                    if opp_missing is not None:
                        d_eids = list(diff.get("evidenceIds") or [])
                        t_eids = list(opp_missing.get("evidenceIds") or [])
                        opp_missing["evidenceIds"] = _merge_evidence_ids(t_eids, d_eids)
                        if ledger is not None and t_eids and d_eids:
                            for de in d_eids:
                                ledger.add_edge(t_eids[0], de, EvidenceRelation.EXPLAINS, "旧侧对应表格已包含该未变更单元格，消除OCR无框伪新增告警")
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
            best_cluster: list[tuple[int, dict[str, Any]]] | None = None
            best_dist = 1e9
            for cluster in runs:
                c_dxs = [float((x.get("evidence") or {}).get("dx") or 0.0) for _, x in cluster]
                c_dys = [float((x.get("evidence") or {}).get("dy") or 0.0) for _, x in cluster]
                mean_dx = sum(c_dxs) / len(c_dxs)
                mean_dy = sum(c_dys) / len(c_dys)
                ddx = abs(dx - mean_dx)
                ddy = abs(dy - mean_dy)
                if ddx <= 4.0 and ddy <= 4.0 and (ddx + ddy) < best_dist:
                    best_dist = ddx + ddy
                    best_cluster = cluster
            if best_cluster is not None:
                best_cluster.append((idx, d))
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
            merged_ids = list(first.get("evidenceIds") or [])
            leader_id = merged_ids[0] if merged_ids else ""
            member_boxes: list[dict[str, Any]] = [
                {
                    "oldBBoxPdf": first.get("oldBBoxPdf"),
                    "newBBoxPdf": first.get("newBBoxPdf"),
                }
            ]
            for idx, member_diff in run[1:]:
                drop_indices.add(idx)
                m_eids = list(member_diff.get("evidenceIds") or [])
                merged_ids = _merge_evidence_ids(merged_ids, m_eids)
                member_boxes.append(
                    {
                        "oldBBoxPdf": member_diff.get("oldBBoxPdf"),
                        "newBBoxPdf": member_diff.get("newBBoxPdf"),
                    }
                )
                if ledger is not None and leader_id and m_eids:
                    for me in m_eids:
                        ledger.add_edge(me, leader_id, EvidenceRelation.DUPLICATE_OF, "同区段一致位移聚类归并")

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
                "evidenceIds": merged_ids,
                "evidence": {
                    "kind": cluster_kind,
                    "dx": mean_dx,
                    "dy": mean_dy,
                    "count": len(run),
                    "memberBoxes": member_boxes,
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
    """
    收集紧致逐元素差异坐标框供视觉层局部去重：
    - 严禁把聚类大框（global_margin_shift / anchor_band_shift）或整表框（missing_table / added_table / table_structure_degraded）及不可见 PDF 对象送入视觉屏蔽；
    - 聚类平移仅允许将其内含的紧致单块成员框 memberBoxes 送入屏蔽，防止误遮相邻印章/数字/文字篡改。
    """
    explained: dict[tuple[int, int], tuple[list[list[float]], list[list[float]]]] = {}
    for diff in diffs:
        if diff.get("method") == "opencv-visual":
            continue
        ev = diff.get("evidence") or {}
        kind = str(ev.get("kind") or "")
        if diff.get("diffType") in {"page_structure", "undetermined"}:
            continue
        if diff.get("diffType") == "pdf_object":
            # 仅可见批注对象 (annotation) 的小图标框可解释同位视觉便签残差；不可见对象（表单/超链接/附件/图层/签章/字体）严禁屏蔽视觉
            if kind == "annotation":
                paired = ev.get("pairedPage")
                if diff.get("oldPage") and diff.get("newPage"):
                    key = (int(diff["oldPage"]), int(diff["newPage"]))
                elif diff.get("newPage"):
                    key = (int(paired) if paired else int(diff["newPage"]), int(diff["newPage"]))
                elif diff.get("oldPage"):
                    key = (int(diff["oldPage"]), int(paired) if paired else int(diff["oldPage"]))
                else:
                    continue
                old_list, new_list = explained.setdefault(key, ([], []))
                ob = _box_tuple(diff.get("oldBBoxPdf"))
                nb = _box_tuple(diff.get("newBBoxPdf"))
                if ob:
                    old_list.append(ob)
                if nb:
                    new_list.append(nb)
            continue
        old_page = diff.get("oldPage")
        new_page = diff.get("newPage")
        if not old_page or not new_page:
            continue

        key = (int(old_page), int(new_page))

        if kind in {"global_margin_shift", "anchor_band_shift"}:
            # 严禁使用并集大框；仅登记构成该聚类的紧致单块 memberBoxes
            member_boxes = ev.get("memberBoxes") or []
            if member_boxes:
                old_list, new_list = explained.setdefault(key, ([], []))
                for mb in member_boxes:
                    if not isinstance(mb, dict):
                        continue
                    ob = _box_tuple(mb.get("oldBBoxPdf"))
                    nb = _box_tuple(mb.get("newBBoxPdf"))
                    if ob:
                        old_list.append(ob)
                    if nb:
                        new_list.append(nb)
            continue

        if kind in _FORBIDDEN_EXPLAINED_KINDS:
            continue
        if kind and kind not in _EXPLAINED_ELEMENT_KINDS:
            continue

        old_list, new_list = explained.setdefault(key, ([], []))
        old_box = _box_tuple(diff.get("oldBBoxPdf"))
        new_box = _box_tuple(diff.get("newBBoxPdf"))
        if old_box:
            old_list.append(old_box)
        if new_box:
            new_list.append(new_box)
        if kind == "table_pagination_shift":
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
