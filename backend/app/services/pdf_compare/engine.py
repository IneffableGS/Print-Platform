from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from app.services.pdf_compare.extract import (
    PdfReadError,
    extract_document,
    failed_document,
    preflight_view,
)
from app.services.pdf_compare.graphics import diff_graphics
from app.services.pdf_compare.match import match_pages
from app.services.pdf_compare.ocr_qr import apply_ocr_and_qr
from app.services.pdf_compare.tables import diff_tables
from app.services.pdf_compare.text_diff import diff_matched_pages
from app.services.pdf_compare.visual import compare_visual

LIMITATIONS = [
    "表格按线条、文字坐标或 pdfplumber 重建。带保单年度的表按年度对齐，不按视觉行序硬比。",
    "矢量按对象或稠密区域比较；嵌入图片按位置和内容摘要比较。",
    "视觉比较保留配准前与配准后的 SSIM/像素差和热力图。配准不会单独取消版式偏移。",
    "OCR（PaddleOCR）只补没有原生文字的页，不是唯一判定依据。PaddleOCR 与 RapidOCR 在可选扩展 ocr 中；扩展未装上时扫描页不补文字，服务仍可启动。RapidOCR 当前不调用。",
    "二维码用 zxing-cpp 解码后比较内容。",
]

_CONTENT_TYPES = {"business_content", "text", "numeric", "table_data", "graphic", "qr"}


def _load(data: bytes) -> dict[str, Any]:
    try:
        return extract_document(data)
    except PdfReadError as exc:
        return failed_document(data, str(exc))


def _blank(page: dict[str, Any]) -> bool:
    return not page.get("textExtractable") and not page.get("imageCount") and not page.get("drawingCount")


def _table_coverage(
    old_pages: list[dict[str, Any]],
    new_pages: list[dict[str, Any]],
    pairs: list[dict[str, Any]],
    notes: list[str],
) -> str:
    confident_old = {
        int(pair["oldPage"])
        for pair in pairs
        if pair["relation"] == "one_to_one" and pair.get("confident") and pair.get("oldPage")
    }
    confident_new = {
        int(pair["newPage"])
        for pair in pairs
        if pair["relation"] == "one_to_one" and pair.get("confident") and pair.get("newPage")
    }
    tagged = [(page, confident_old) for page in old_pages] + [(page, confident_new) for page in new_pages]
    table_pages = [(page, confident) for page, confident in tagged if page.get("tables")]
    errored = [page for page, _confident in tagged if page.get("tableError")]
    if not table_pages and not errored:
        return "not_present"
    if errored and not table_pages:
        notes.append("表格提取失败，不能把表格区域当成已核对")
        return "failed"
    uncovered = [page for page, confident in table_pages if int(page["pageNumber"]) not in confident]
    if errored or uncovered:
        notes.append("有表格没有落在确信配对的页面上，或表格提取不完整")
        return "partial"
    return "verified"


def _asset_coverage(
    old_pages: list[dict[str, Any]],
    new_pages: list[dict[str, Any]],
    pairs: list[dict[str, Any]],
    key: str,
    count_key: str,
    label: str,
    notes: list[str],
) -> str:
    confident_old = {
        int(pair["oldPage"])
        for pair in pairs
        if pair["relation"] == "one_to_one" and pair.get("confident") and pair.get("oldPage")
    }
    confident_new = {
        int(pair["newPage"])
        for pair in pairs
        if pair["relation"] == "one_to_one" and pair.get("confident") and pair.get("newPage")
    }
    tagged = [(page, confident_old) for page in old_pages] + [(page, confident_new) for page in new_pages]
    present = [(page, confident) for page, confident in tagged if page.get(count_key)]
    if not present:
        return "not_present"
    uncovered = [page for page, confident in present if int(page["pageNumber"]) not in confident]
    if uncovered:
        notes.append(f"有{label}没有落在确信配对页面上")
        return "partial"
    return "verified"


def _coverage(
    old_doc: dict[str, Any],
    new_doc: dict[str, Any],
    pairs: list[dict[str, Any]],
    *,
    visual_state: str,
    ocr_state: str,
    qr_state: str,
) -> dict[str, Any]:
    pages = list(old_doc.get("pages") or []) + list(new_doc.get("pages") or [])
    notes: list[str] = []
    if not old_doc.get("ok") or not new_doc.get("ok"):
        notes.append(old_doc.get("error") or new_doc.get("error") or "预检失败")
        text_state = "failed"
    elif any(page.get("error") for page in pages):
        notes.append("至少一页原生解析失败")
        text_state = "partial"
    elif any(
        pair["relation"] != "one_to_one" or not pair.get("confident") or pair.get("needsReview")
        for pair in pairs
    ):
        notes.append("存在未确信配对的页面，这些页面没有做逐块文字判定")
        text_state = "partial"
    elif pages and all(page.get("textExtractable") or _blank(page) for page in pages):
        text_state = "verified"
    elif not any(page.get("textExtractable") for page in pages):
        if pages and all(
            _blank(page) or page.get("imageCount") or page.get("drawingCount") for page in pages
        ):
            text_state = "not_needed"
            notes.append("页面没有原生文字，改用图片、矢量和视觉比较")
        else:
            text_state = "failed"
            notes.append("两侧都没有提取到可用文字")
    elif any(page.get("textExtractable") for page in pages):
        text_state = "partial"
        notes.append("部分页面没有可提取的原生或 OCR 文字")
    else:
        text_state = "failed"
        notes.append("两侧都没有提取到可用文字")

    table_state = _table_coverage(old_doc.get("pages") or [], new_doc.get("pages") or [], pairs, notes)
    vector_state = _asset_coverage(
        old_doc.get("pages") or [], new_doc.get("pages") or [], pairs, "drawings", "drawingCount", "矢量", notes
    )
    image_state = _asset_coverage(
        old_doc.get("pages") or [], new_doc.get("pages") or [], pairs, "images", "imageCount", "图片", notes
    )
    if any(not page.get("textExtractable") and (page.get("imageCount") or page.get("drawingCount")) for page in pages):
        if ocr_state not in {"verified", "not_needed"}:
            notes.append("无原生文字但含图片或矢量的页面，OCR 覆盖不足")
    return {
        "text": text_state,
        "tables": table_state,
        "vectors": vector_state,
        "images": image_state,
        "visual": visual_state,
        "ocr": ocr_state,
        "qr": qr_state,
        "notes": notes,
    }


def _substantive(diff: dict[str, Any]) -> bool:
    if diff["diffType"] in _CONTENT_TYPES:
        return True
    if diff["diffType"] != "page_structure":
        return False
    kind = (diff.get("evidence") or {}).get("kind")
    if kind == "reordered":
        return True
    if kind in {"missing", "added"}:
        return int((diff.get("evidence") or {}).get("charCount") or 0) > 0
    return False


def _page_covered(page: dict[str, Any], coverage: dict[str, Any], ocr_state: str) -> bool:
    if page.get("textExtractable") or _blank(page):
        return True
    if page.get("imageCount") and coverage["images"] == "verified":
        return True
    if page.get("drawingCount") and coverage["vectors"] == "verified":
        return True
    if ocr_state == "verified":
        return True
    return False


def _verdict(
    diffs: list[dict[str, Any]],
    coverage: dict[str, Any],
    old_doc: dict[str, Any],
    new_doc: dict[str, Any],
) -> str:
    pages = list(old_doc.get("pages") or []) + list(new_doc.get("pages") or [])
    uncovered = any(not _page_covered(page, coverage, coverage["ocr"]) for page in pages)
    if not old_doc.get("ok") or not new_doc.get("ok") or coverage["text"] == "failed":
        return "无法判定"
    if any(_substantive(diff) for diff in diffs):
        return "存在异常"
    if any(page.get("error") for page in pages) or uncovered or coverage["tables"] == "failed":
        return "无法判定"
    if (
        coverage["text"] not in {"verified", "not_needed"}
        or coverage["tables"] not in {"not_present", "verified"}
        or coverage["images"] not in {"not_present", "verified"}
        or coverage["vectors"] not in {"not_present", "verified"}
        or coverage["visual"] not in {"not_present", "verified"}
        or coverage["ocr"] not in {"not_needed", "verified"}
        or any(diff.get("needsReview") for diff in diffs)
    ):
        return "需复核"
    return "一致"


def _statement(verdict: str, coverage: dict[str, Any], diffs: list[dict[str, Any]]) -> str:
    kinds = {diff["diffType"] for diff in diffs}
    if verdict == "一致":
        return "在已核对的文本、表格、矢量、图片和视觉范围内，确信配对页面没有实质差异。该结论只覆盖上述范围。"
    if verdict == "存在异常":
        labels = []
        if kinds & {"text", "business_content", "numeric"}:
            labels.append("文字/数值")
        if "table_data" in kinds:
            labels.append("表格数据")
        if "graphic" in kinds:
            labels.append("图形/视觉")
        if "qr" in kinds:
            labels.append("二维码")
        if "page_structure" in kinds:
            labels.append("页面结构")
        found = "、".join(labels) if labels else "内容"
        return f"发现明确的{found}差异。差异条目保留原始证据和坐标。"
    if verdict == "需复核":
        return "发现版式偏移、字体变化或覆盖尚不完整的项目。这些差异需要人工复核，机器结论不是一致。"
    return "解析失败、页面无法确信配对，或检测覆盖不足。不能把本次结果当作两份 PDF 一致。"


def compare_pdf_bytes(
    old_bytes: bytes,
    new_bytes: bytes,
    *,
    task_id: str,
    old_name: str,
    new_name: str,
    heatmap_dir: str | Path | None = None,
) -> dict[str, Any]:
    old_doc = _load(old_bytes)
    new_doc = _load(new_bytes)
    empty_view = {
        "ok": False,
        "error": "预检失败",
        "sha256": "",
        "size": 0,
        "pageCount": 0,
        "pdfVersion": "",
        "metadata": {},
        "nativeTextPages": 0,
        "imageCount": 0,
        "drawingCount": 0,
        "fonts": [],
        "pages": [],
    }
    old_view = preflight_view(old_doc) if old_doc.get("ok") else {**empty_view, "error": old_doc.get("error") or "预检失败", "sha256": old_doc.get("sha256") or "", "size": old_doc.get("size") or 0}
    new_view = preflight_view(new_doc) if new_doc.get("ok") else {**empty_view, "error": new_doc.get("error") or "预检失败", "sha256": new_doc.get("sha256") or "", "size": new_doc.get("size") or 0}

    pairs: list[dict[str, Any]] = []
    diffs: list[dict[str, Any]] = []
    visual_pages: list[dict[str, Any]] = []
    visual_state = "not_present"
    ocr_state = "not_run"
    qr_state = "not_implemented"

    if old_doc.get("ok") and new_doc.get("ok"):
        identical = hashlib.sha256(old_bytes).digest() == hashlib.sha256(new_bytes).digest()
        if identical:
            ocr_state = "not_needed"
            qr_state = "verified"
            qr_diffs = []
            for page in old_doc["pages"] + new_doc["pages"]:
                page.setdefault("ocrBlocks", [])
                page.setdefault("qrCodes", [])
        else:
            _, ocr_state, qr_state = apply_ocr_and_qr(
                old_bytes, new_bytes, old_doc["pages"], new_doc["pages"], []
            )
        pairs = match_pages(old_doc["pages"], new_doc["pages"])
        if not identical:
            from app.services.pdf_compare.ocr_qr import _diff_qr

            old_map = {int(page["pageNumber"]): page for page in old_doc["pages"]}
            new_map = {int(page["pageNumber"]): page for page in new_doc["pages"]}
            qr_diffs = []
            for pair in pairs:
                if pair["relation"] == "one_to_one" and pair.get("confident"):
                    qr_diffs.extend(_diff_qr(old_map[int(pair["oldPage"])], new_map[int(pair["newPage"])]))
        diffs = diff_matched_pages(old_doc["pages"], new_doc["pages"], pairs)
        diffs.extend(diff_tables(old_doc["pages"], new_doc["pages"], pairs))
        if identical:
            # 同一文件字节级相同：图形和视觉差分为零。
            visual_diffs, visual_pages, visual_state = [], [], "verified"
            confident = [
                pair for pair in pairs if pair["relation"] == "one_to_one" and pair.get("confident")
            ]
            visual_pages = [
                {
                    "oldPage": int(pair["oldPage"]),
                    "newPage": int(pair["newPage"]),
                    "ssimBefore": 1.0,
                    "ssimAfter": 1.0,
                    "meanAbsDiffBefore": 0.0,
                    "meanAbsDiffAfter": 0.0,
                    "shiftDx": 0.0,
                    "shiftDy": 0.0,
                    "heatmapBefore": "",
                    "heatmapAfter": "",
                    "identicalBytes": True,
                }
                for pair in confident
            ]
        else:
            diffs.extend(diff_graphics(old_doc["pages"], new_doc["pages"], pairs))
            heat_path = Path(heatmap_dir) if heatmap_dir else None
            visual_diffs, visual_pages, visual_state = compare_visual(
                old_bytes,
                new_bytes,
                old_doc["pages"],
                new_doc["pages"],
                pairs,
                heat_path,
            )
        diffs.extend(visual_diffs)
        diffs.extend(qr_diffs)

    for index, diff in enumerate(diffs, start=1):
        diff["id"] = f"DIFF-{index:04d}"

    coverage = _coverage(
        old_doc,
        new_doc,
        pairs,
        visual_state=visual_state,
        ocr_state=ocr_state,
        qr_state=qr_state,
    )
    verdict = _verdict(diffs, coverage, old_doc, new_doc)
    matched = sum(1 for pair in pairs if pair["relation"] == "one_to_one" and pair.get("confident"))
    added = sum(1 for pair in pairs if pair["relation"] == "added")
    missing = sum(1 for pair in pairs if pair["relation"] == "missing")
    split_merge = sum(1 for pair in pairs if pair["relation"] in {"split_candidate", "merge_candidate"})
    high_risk = sum(1 for diff in diffs if diff["risk"] == "high")
    review_count = sum(1 for diff in diffs if diff.get("needsReview"))

    return {
        "id": task_id,
        "status": "succeeded",
        "verdict": verdict,
        "statement": _statement(verdict, coverage, diffs),
        "oldFile": {
            "name": old_name,
            "size": len(old_bytes),
            "sha256": old_view["sha256"],
            "pageCount": old_view["pageCount"],
            "pdfVersion": old_view["pdfVersion"],
        },
        "newFile": {
            "name": new_name,
            "size": len(new_bytes),
            "sha256": new_view["sha256"],
            "pageCount": new_view["pageCount"],
            "pdfVersion": new_view["pdfVersion"],
        },
        "summary": {
            "oldPageCount": old_view["pageCount"],
            "newPageCount": new_view["pageCount"],
            "matchedPages": matched,
            "addedPages": added,
            "missingPages": missing,
            "splitMergeCandidates": split_merge,
            "diffCount": len(diffs),
            "highRiskCount": high_risk,
            "reviewCount": review_count,
            "coverage": coverage,
        },
        "pageMatches": pairs,
        "diffs": diffs,
        "visualPages": visual_pages,
        "preflight": {"old": old_view, "new": new_view},
        "limitations": list(LIMITATIONS),
        "error": "",
    }
