from __future__ import annotations

import io
import re
from typing import Any

from rapidfuzz import fuzz

from app.services.pdf_compare.normalize import normalize_text
from app.services.pdf_compare.text_diff import _make

_YEAR = re.compile(
    r"^(?:第|保单年度|年度|year)?0*(\d{1,3})(?:年|年度)?$",
    re.IGNORECASE,
)
_AMOUNT = re.compile(r"^-?\d+(?:\.\d+)?$")
_HEADER_HINT = re.compile(r"年度|现金|金额|数量|保费|保额|year|cash|amount|value", re.IGNORECASE)


def year_key(value: str) -> str | None:
    match = _YEAR.fullmatch(normalize_text(value))
    if not match:
        return None
    number = int(match.group(1))
    if 1 <= number <= 120:
        return str(number)
    return None


def amount_key(value: str) -> str | None:
    text = normalize_text(value).replace(",", "")
    if not _AMOUNT.fullmatch(text):
        return None
    number = float(text)
    rendered = f"{number:.4f}".rstrip("0").rstrip(".")
    return rendered or "0"


def _cells_equal(left: str, right: str) -> bool:
    if normalize_text(left) == normalize_text(right):
        return True
    left_amount = amount_key(left)
    right_amount = amount_key(right)
    return bool(left_amount and right_amount and left_amount == right_amount)


def _bbox_of(rect: Any) -> list[float] | None:
    if not rect or len(rect) < 4:
        return None
    return [round(float(rect[0]), 2), round(float(rect[1]), 2), round(float(rect[2]), 2), round(float(rect[3]), 2)]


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


def _filled(rows: list[list[str]]) -> int:
    return sum(1 for row in rows for cell in row if normalize_text(cell))


def _as_table(rows: list[list[str]], bbox: list[float], cell_boxes: list[list[list[float] | None]], source: str) -> dict[str, Any] | None:
    kept_rows: list[list[str]] = []
    kept_boxes: list[list[list[float] | None]] = []
    for index, row in enumerate(rows):
        cells = ["" if cell is None else str(cell).strip() for cell in row]
        if not any(normalize_text(cell) for cell in cells):
            continue
        kept_rows.append(cells)
        if index < len(cell_boxes):
            kept_boxes.append(cell_boxes[index])
    if len(kept_rows) < 2:
        return None
    width = max(len(row) for row in kept_rows)
    if width < 2:
        return None
    kept_rows = [row + [""] * (width - len(row)) for row in kept_rows]
    header, body = _split_header(kept_rows)
    if not body:
        return None
    body_boxes = kept_boxes[1:] if header and any(normalize_text(cell) for cell in header) else kept_boxes
    return {
        "bbox": bbox,
        "header": header,
        "rows": body,
        "cellBoxes": body_boxes,
        "source": source,
        "keyColumn": _key_column(header, body),
    }


def _split_header(rows: list[list[str]]) -> tuple[list[str], list[list[str]]]:
    first = rows[0]
    hints = sum(1 for cell in first if _HEADER_HINT.search(cell or ""))
    years = sum(1 for cell in first if year_key(cell))
    if hints and years == 0:
        return first, rows[1:]
    return [""] * len(first), rows


def _key_column(header: list[str], rows: list[list[str]]) -> int | None:
    if not rows:
        return None
    best_index = None
    best_hits = 0
    for index in range(len(rows[0])):
        label = header[index] if index < len(header) else ""
        if _HEADER_HINT.search(label) and "年" in label or normalize_text(label).lower() in {"year", "保单年度", "年度"}:
            return index
        hits = sum(1 for row in rows if year_key(row[index] if index < len(row) else ""))
        if hits > best_hits:
            best_hits = hits
            best_index = index
    if best_index is None or best_hits < 2 or best_hits < len(rows) * 0.5:
        return None
    return best_index


def _from_finder(page: Any, strategy: str) -> list[dict[str, Any]]:
    try:
        found = page.find_tables(strategy=strategy)
    except Exception:
        return []
    tables: list[dict[str, Any]] = []
    for table in getattr(found, "tables", None) or []:
        try:
            extracted = table.extract() or []
        except Exception:
            continue
        raw_cells = list(getattr(table, "cells", None) or [])
        width = max((len(row) for row in extracted), default=0)
        boxes: list[list[list[float] | None]] = []
        if width and len(raw_cells) >= len(extracted) * width:
            for row_index in range(len(extracted)):
                boxes.append([_bbox_of(raw_cells[row_index * width + col]) for col in range(width)])
        item = _as_table(extracted, _bbox_of(getattr(table, "bbox", None)) or [0, 0, 0, 0], boxes, f"pymupdf-{strategy}")
        if item and item["bbox"][2] > item["bbox"][0]:
            tables.append(item)
    return tables


def _spans(blocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    spans: list[dict[str, Any]] = []
    for block in blocks:
        for span in block.get("spans") or []:
            text = str(span.get("text") or "").strip()
            bbox = span.get("bbox")
            if text and bbox:
                spans.append({"text": text, "bbox": bbox})
    spans.sort(key=lambda item: (item["bbox"][1], item["bbox"][0]))
    return spans


def _from_blocks(blocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """没有表格线时，用同一行上的文字坐标把年度和金额还原成表。"""
    spans = _spans(blocks)
    if len(spans) < 4:
        return []
    rows: list[list[dict[str, Any]]] = []
    for span in spans:
        if rows and abs(rows[-1][0]["bbox"][1] - span["bbox"][1]) <= 3.5:
            rows[-1].append(span)
        else:
            rows.append([span])
    rows = [sorted(row, key=lambda item: item["bbox"][0]) for row in rows if len(row) >= 2]
    if len(rows) < 2:
        return []
    tables: list[dict[str, Any]] = []
    group: list[list[dict[str, Any]]] = []
    for row in rows:
        if not group or len(row) == len(group[-1]):
            group.append(row)
            continue
        tables.extend(_grid_group(group))
        group = [row]
    tables.extend(_grid_group(group))
    return tables


def _aligned_grid(rows: list[list[dict[str, Any]]]) -> bool:
    anchors = [cell["bbox"][0] for cell in rows[0]]
    if len(anchors) < 2:
        return False
    for row in rows:
        if len(row) != len(anchors):
            return False
        for cell, anchor in zip(row, anchors):
            if abs(cell["bbox"][0] - anchor) > 12:
                return False
        for previous, cell in zip(row, row[1:]):
            if cell["bbox"][0] - previous["bbox"][2] < 8:
                return False
    return True


def _grid_is_data(table: dict[str, Any]) -> bool:
    header = " ".join(table.get("header") or [])
    if table.get("keyColumn") is not None and _HEADER_HINT.search(header):
        return True
    years = 0
    amounts = 0
    for row in table["rows"]:
        for cell in row:
            if year_key(cell):
                years += 1
            if amount_key(cell):
                amounts += 1
    return years >= 2 and amounts >= 2


def _grid_group(rows: list[list[dict[str, Any]]]) -> list[dict[str, Any]]:
    if len(rows) < 2 or not _aligned_grid(rows):
        return []
    matrix = [[cell["text"] for cell in row] for row in rows]
    boxes = [[cell["bbox"] for cell in row] for row in rows]
    flat = [box for row in boxes for box in row]
    bbox = [
        min(box[0] for box in flat),
        min(box[1] for box in flat),
        max(box[2] for box in flat),
        max(box[3] for box in flat),
    ]
    item = _as_table(matrix, [round(v, 2) for v in bbox], boxes, "text-grid")
    if not item or not _grid_is_data(item):
        return []
    return [item]


def _merge(found: list[dict[str, Any]]) -> list[dict[str, Any]]:
    kept: list[dict[str, Any]] = []
    for table in sorted(found, key=_filled_rows, reverse=True):
        if any(_iou(table["bbox"], previous["bbox"]) > 0.5 for previous in kept):
            continue
        kept.append(table)
    kept.sort(key=lambda item: (item["bbox"][1], item["bbox"][0]))
    return kept


def _filled_rows(table: dict[str, Any]) -> int:
    return _filled([table.get("header") or []] + list(table.get("rows") or []))


def collect_page_tables(page: Any, blocks: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], str]:
    try:
        found = _from_finder(page, "lines")
        for grid in _from_blocks(blocks):
            if not any(_iou(grid["bbox"], item["bbox"]) > 0.5 for item in found):
                found.append(grid)
        text_blocks = [block for block in blocks if block.get("norm")]
        if not found and len(text_blocks) >= 4:
            found = _from_finder(page, "text")
        return _merge(found), ""
    except Exception as exc:
        return [], type(exc).__name__


def supplement_pdfplumber(data: bytes, pages: list[dict[str, Any]]) -> None:
    """PyMuPDF 没建出表、但文字像表格时，再用 pdfplumber 补一次。"""
    pending = [page for page in pages if not page.get("tables") and _looks_tabular(page)]
    if not pending:
        return
    try:
        import pdfplumber
    except Exception as exc:
        for page in pending:
            page["tableError"] = page.get("tableError") or type(exc).__name__
        return
    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            for page in pending:
                index = int(page["pageNumber"]) - 1
                if index < 0 or index >= len(pdf.pages):
                    continue
                extracted = pdf.pages[index].find_tables() or []
                found: list[dict[str, Any]] = []
                for table in extracted:
                    rows = table.extract() or []
                    item = _as_table(rows, _bbox_of(table.bbox) or [0, 0, 0, 0], [], "pdfplumber")
                    if item and item["bbox"][2] > item["bbox"][0]:
                        found.append(item)
                page["tables"] = _merge(found)
    except Exception as exc:
        for page in pending:
            page["tableError"] = page.get("tableError") or type(exc).__name__


def _looks_tabular(page: dict[str, Any]) -> bool:
    spans = _spans(page.get("blocks") or [])
    years = sum(1 for span in spans if year_key(span["text"]))
    amounts = sum(1 for span in spans if amount_key(span["text"]))
    return years >= 2 and amounts >= 2


def _column_name(table: dict[str, Any], index: int) -> str:
    header = table.get("header") or []
    if index < len(header) and normalize_text(header[index]):
        return str(header[index]).strip()
    return f"列{index + 1}"


def _match_columns(left: dict[str, Any], right: dict[str, Any]) -> tuple[list[tuple[int, int]], list[int], list[int], bool]:
    left_headers = [normalize_text(cell) for cell in left.get("header") or []]
    right_headers = [normalize_text(cell) for cell in right.get("header") or []]
    left_count = len(left["rows"][0])
    right_count = len(right["rows"][0])
    usable = any(left_headers) and any(right_headers)
    pairs: list[tuple[int, int]] = []
    if usable:
        used_right: set[int] = set()
        candidates: list[tuple[float, int, int]] = []
        for i, name in enumerate(left_headers):
            if not name:
                continue
            for j, other in enumerate(right_headers):
                if not other:
                    continue
                candidates.append((fuzz.ratio(name, other) / 100.0, i, j))
        for score, i, j in sorted(candidates, reverse=True):
            if score < 0.72 or i in {pair[0] for pair in pairs} or j in used_right:
                continue
            pairs.append((i, j))
            used_right.add(j)
    if len(pairs) < min(left_count, right_count):
        pairs = [(index, index) for index in range(min(left_count, right_count))]
        order_changed = False
    else:
        order_changed = [pair[1] for pair in sorted(pairs)] != [pair[0] for pair in sorted(pairs)]
    paired_left = {i for i, _j in pairs}
    paired_right = {j for _i, j in pairs}
    return (
        pairs,
        [index for index in range(left_count) if index not in paired_left],
        [index for index in range(right_count) if index not in paired_right],
        order_changed,
    )


def _row_label(table: dict[str, Any], row: list[str], row_index: int) -> str:
    key_at = table.get("keyColumn")
    if key_at is not None and key_at < len(row):
        year = year_key(row[key_at])
        if year:
            return f"第{year}年"
        if normalize_text(row[key_at]):
            return row[key_at].strip()
    return f"第{row_index + 1}行"


def _match_rows(left: dict[str, Any], right: dict[str, Any]) -> tuple[list[tuple[int, int]], list[int], list[int], bool]:
    left_rows = left["rows"]
    right_rows = right["rows"]
    left_keys = [_row_key(left, row, index) for index, row in enumerate(left_rows)]
    right_keys = [_row_key(right, row, index) for index, row in enumerate(right_rows)]
    keyed = (
        bool(left_keys)
        and all(not key.startswith("#") for key in left_keys + right_keys)
        and len(set(left_keys)) == len(left_keys)
        and len(set(right_keys)) == len(right_keys)
    )
    pairs: list[tuple[int, int]] = []
    used_right: set[int] = set()
    if keyed:
        right_at = {key: index for index, key in enumerate(right_keys)}
        for index, key in enumerate(left_keys):
            found = right_at.get(key)
            if found is None or found in used_right:
                continue
            pairs.append((index, found))
            used_right.add(found)
    else:
        signatures = {}
        for index, row in enumerate(right_rows):
            signatures.setdefault(_signature(row), []).append(index)
        for index, row in enumerate(left_rows):
            bucket = signatures.get(_signature(row)) or []
            if not bucket:
                continue
            found = bucket.pop(0)
            pairs.append((index, found))
            used_right.add(found)
    paired_left = {i for i, _j in pairs}
    missing = [index for index in range(len(left_rows)) if index not in paired_left]
    added = [index for index in range(len(right_rows)) if index not in used_right]
    order_changed = [right for _left, right in pairs] != sorted(right for _left, right in pairs)
    return pairs, missing, added, order_changed and not missing and not added


def _row_key(table: dict[str, Any], row: list[str], index: int) -> str:
    key_at = table.get("keyColumn")
    if key_at is not None and key_at < len(row):
        year = year_key(row[key_at])
        if year:
            return f"year:{year}"
        text = normalize_text(row[key_at])
        if text:
            return f"key:{text}"
    return f"#{index}"


def _signature(row: list[str]) -> str:
    return "|".join(amount_key(cell) or normalize_text(cell) for cell in row)


def _cell_box(table: dict[str, Any], row_index: int, column_index: int) -> list[float] | None:
    boxes = table.get("cellBoxes") or []
    if row_index < len(boxes) and column_index < len(boxes[row_index]) and boxes[row_index][column_index]:
        return boxes[row_index][column_index]
    return table.get("bbox")


def _table_fingerprint(table: dict[str, Any]) -> str:
    header = "|".join(normalize_text(cell) for cell in table.get("header") or [])
    body = "||".join(_signature(row) for row in table["rows"])
    return f"{header}##{body}"


def _match_table_pair(left: dict[str, Any], right: dict[str, Any]) -> float:
    if _table_fingerprint(left) == _table_fingerprint(right):
        return 1.0
    scores: list[float] = []
    left_name = normalize_text(" ".join(left.get("header") or []))
    right_name = normalize_text(" ".join(right.get("header") or []))
    if left_name and right_name:
        scores.append(fuzz.token_sort_ratio(left_name, right_name) / 100.0)
    left_rows = {_signature(row) for row in left["rows"]}
    right_rows = {_signature(row) for row in right["rows"]}
    if left_rows and right_rows:
        scores.append(len(left_rows & right_rows) / len(left_rows | right_rows))
    left_years = {year_key(row[left["keyColumn"]]) for row in left["rows"] if left.get("keyColumn") is not None}
    right_years = {year_key(row[right["keyColumn"]]) for row in right["rows"] if right.get("keyColumn") is not None}
    left_years.discard(None)
    right_years.discard(None)
    if left_years and right_years:
        scores.append(len(left_years & right_years) / len(left_years | right_years))
    return max(scores) if scores else 0.0


def diff_tables(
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
        diffs.extend(_diff_page_tables(old_page, new_page))
    return diffs


def _diff_page_tables(old_page: dict[str, Any], new_page: dict[str, Any]) -> list[dict[str, Any]]:
    left_tables = list(old_page.get("tables") or [])
    right_tables = list(new_page.get("tables") or [])
    candidates: list[tuple[float, int, int]] = []
    for i, left in enumerate(left_tables):
        for j, right in enumerate(right_tables):
            score = _match_table_pair(left, right)
            if score >= 0.55:
                candidates.append((score, i, j))
    candidates.sort(reverse=True)
    used_left: set[int] = set()
    used_right: set[int] = set()
    diffs: list[dict[str, Any]] = []
    for _score, i, j in candidates:
        if i in used_left or j in used_right:
            continue
        used_left.add(i)
        used_right.add(j)
        diffs.extend(_diff_one_table(old_page, new_page, left_tables[i], right_tables[j]))
    for i, table in enumerate(left_tables):
        if i in used_left:
            continue
        diffs.append(_table_presence(old_page, new_page, table, None, "missing_table"))
    for j, table in enumerate(right_tables):
        if j in used_right:
            continue
        diffs.append(_table_presence(old_page, new_page, None, table, "added_table"))
    return diffs


def _page_size(page: dict[str, Any]) -> tuple[float, float]:
    return (float(page["width"]), float(page["height"]))


def _table_presence(old_page, new_page, left, right, kind: str) -> dict[str, Any]:
    table = left or right
    text = " | ".join(cell for row in table["rows"][:8] for cell in row if cell)
    return _make(
        "table_data",
        "high",
        0.84,
        True,
        old_page["pageNumber"],
        new_page["pageNumber"],
        text if kind == "missing_table" else "",
        text if kind == "added_table" else "",
        table["bbox"] if left else None,
        table["bbox"] if right else None,
        _page_size(old_page),
        _page_size(new_page),
        f"{table['source']}-table",
        {"kind": kind, "source": table["source"], "header": table.get("header") or []},
    )


def _diff_one_table(old_page, new_page, left: dict[str, Any], right: dict[str, Any]) -> list[dict[str, Any]]:
    diffs: list[dict[str, Any]] = []
    method = f"{left['source']}-table"
    columns, missing_cols, added_cols, column_order = _match_columns(left, right)
    rows, missing_rows, added_rows, row_order = _match_rows(left, right)
    old_size = _page_size(old_page)
    new_size = _page_size(new_page)
    key_columns = {left.get("keyColumn"), right.get("keyColumn")}

    for index in missing_cols:
        diffs.append(
            _make(
                "table_data",
                "medium",
                0.8,
                True,
                old_page["pageNumber"],
                new_page["pageNumber"],
                _column_name(left, index),
                "",
                left["bbox"],
                right["bbox"],
                old_size,
                new_size,
                method,
                {"kind": "missing_column", "column": _column_name(left, index), "source": left["source"]},
            )
        )
    for index in added_cols:
        diffs.append(
            _make(
                "table_data",
                "medium",
                0.8,
                True,
                old_page["pageNumber"],
                new_page["pageNumber"],
                "",
                _column_name(right, index),
                left["bbox"],
                right["bbox"],
                old_size,
                new_size,
                method,
                {"kind": "added_column", "column": _column_name(right, index), "source": right["source"]},
            )
        )
    if column_order and not missing_cols and not added_cols:
        diffs.append(
            _make(
                "layout",
                "low",
                0.86,
                True,
                old_page["pageNumber"],
                new_page["pageNumber"],
                " | ".join(_column_name(left, i) for i, _j in sorted(columns)),
                " | ".join(_column_name(right, j) for _i, j in sorted(columns, key=lambda item: item[1])),
                left["bbox"],
                right["bbox"],
                old_size,
                new_size,
                method,
                {"kind": "column_order", "source": left["source"], "note": "列顺序变化。单元格数值另按列名比较。"},
            )
        )

    for index in missing_rows:
        row = left["rows"][index]
        label = _row_label(left, row, index)
        diffs.append(
            _make(
                "table_data",
                "high",
                0.9,
                True,
                old_page["pageNumber"],
                new_page["pageNumber"],
                f"{label}：" + " | ".join(cell for cell in row if cell),
                "",
                _cell_box(left, index, left.get("keyColumn") or 0),
                None,
                old_size,
                new_size,
                method,
                {"kind": "missing_row", "row": label, "year": year_key(row[left["keyColumn"]]) if left.get("keyColumn") is not None else None, "source": left["source"]},
            )
        )
    for index in added_rows:
        row = right["rows"][index]
        label = _row_label(right, row, index)
        diffs.append(
            _make(
                "table_data",
                "high",
                0.9,
                True,
                old_page["pageNumber"],
                new_page["pageNumber"],
                "",
                f"{label}：" + " | ".join(cell for cell in row if cell),
                None,
                _cell_box(right, index, right.get("keyColumn") or 0),
                old_size,
                new_size,
                method,
                {"kind": "added_row", "row": label, "year": year_key(row[right["keyColumn"]]) if right.get("keyColumn") is not None else None, "source": right["source"]},
            )
        )
    if row_order:
        diffs.append(
            _make(
                "layout",
                "low",
                0.84,
                True,
                old_page["pageNumber"],
                new_page["pageNumber"],
                " / ".join(_row_label(left, left["rows"][i], i) for i, _j in rows),
                " / ".join(_row_label(right, right["rows"][j], j) for _i, j in rows),
                left["bbox"],
                right["bbox"],
                old_size,
                new_size,
                method,
                {"kind": "row_order", "source": left["source"], "note": "行顺序变化。年度数据已按保单年度对齐，不按行号硬比。"},
            )
        )

    for left_index, right_index in rows:
        for left_col, right_col in columns:
            if left_col in key_columns and right_col in key_columns and left.get("keyColumn") == left_col:
                continue
            old_value = left["rows"][left_index][left_col]
            new_value = right["rows"][right_index][right_col]
            if _cells_equal(old_value, new_value):
                continue
            label = _row_label(left, left["rows"][left_index], left_index)
            column = _column_name(left, left_col)
            year = None
            if left.get("keyColumn") is not None:
                year = year_key(left["rows"][left_index][left["keyColumn"]])
            numeric = amount_key(old_value) or amount_key(new_value)
            diffs.append(
                _make(
                    "table_data",
                    "high" if numeric or year else "medium",
                    0.92,
                    True,
                    old_page["pageNumber"],
                    new_page["pageNumber"],
                    f"{label} / {column}：{old_value}",
                    f"{label} / {column}：{new_value}",
                    _cell_box(left, left_index, left_col),
                    _cell_box(right, right_index, right_col),
                    old_size,
                    new_size,
                    method,
                    {
                        "kind": "cell",
                        "row": label,
                        "column": column,
                        "year": year,
                        "oldRaw": old_value,
                        "newRaw": new_value,
                        "source": left["source"],
                    },
                )
            )
    return diffs
