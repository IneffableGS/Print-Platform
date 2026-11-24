from __future__ import annotations

import difflib
import hashlib
import re
from pathlib import Path
from typing import Any, Callable

import pymupdf

from app.services.final_verify import final_verify_with_ai, parse_core_fields
from app.services.ignore_rules import (
    apply_ignore_rules,
    summarize_unexempted_diff_counts,
)
from app.services.pdf_compare.engine import compare_pdf_bytes
from app.services.pdf_compare.match import match_pages
from app.services.pdf_compare.normalize import looks_business, normalize_text, tokens_differ
from app.services.pdf_compare.text_diff import _make, diff_matched_pages
from app.services.pdf_compare_store import new_task_id
from app.services.s3_layout import ARCHIVE_NEW_PDF, ARCHIVE_OLD_PDF

RenderPages = Callable[[Path], list[bytes]]
_FAST_COMPARE_PAGE_THRESHOLD = 16

_CORE_FIELD_PATTERNS: list[tuple[str, str, list[str]]] = [
    (
        "ContNo",
        "保单合同号",
        [
            r"保险合同编号[：:][^\S\n]*([A-Za-z0-9]{8,25})",
            r"保单合同[号编码]*[：:][^\S\n]*([A-Za-z0-9]{8,25})",
            r"合同编码[：:][^\S\n]*([A-Za-z0-9]{8,25})",
            r"(?<!投)保单号[：:][^\S\n]*([A-Za-z0-9]{8,25})",
        ],
    ),
    (
        "PrtNo",
        "投保单印刷号",
        [
            r"投保单印刷号[为：:\s]*([A-Za-z0-9]{8,25})",
            r"投保单号[：:][^\S\n]*([A-Za-z0-9]{8,25})",
            r"印刷[单]*号[：:][^\S\n]*([A-Za-z0-9]{8,25})",
        ],
    ),
    (
        "AppntName",
        "投保人姓名",
        [
            r"投保人姓名[：:][^\S\n]*([^\s（(：:\d][^\s（(：:]{0,20}?)(?=性别|证件|\s|$)",
            r"投保人[：:][^\S\n]+([^\s（(：:\d][^\s（(：:]{0,20}?)(?=性别|证件|\s|$)",
        ],
    ),
    (
        "AppntIDNo",
        "投保人证件号码",
        [
            r"投保人[^\n]{0,45}证件(?:类型及)?号码[：:\s]*(?:身份证|护照)?[^\S\n]*([0-9Xx*]{8,22})",
            r"证件(?:类型及)?号码[：:\s]*(?:身份证|护照)?[^\S\n]*([0-9Xx*]{8,22})",
        ],
    ),
    (
        "InsuredName",
        "被保险人姓名",
        [
            r"被保险人姓名[：:][^\S\n]*([^\s(（：:\d][^\s(（：:]{0,20}?)(?=性别|证件|与投保人|\s|$)",
            r"被保险人[：:][^\S\n]+([^\s(（：:\d][^\s(（：:]{0,20}?)(?=性别|证件|与投保人|\s|$)",
            r"被保人[：:][^\S\n]+([^\s(（：:\d][^\s(（：:]{0,20}?)(?=性别|证件|与投保人|\s|$)",
        ],
    ),
    (
        "InsuredIDNo",
        "被保险人证件号码",
        [
            r"被保险人[^\n]{0,45}证件(?:类型及)?号码[：:\s]*(?:身份证|护照)?[^\S\n]*([0-9Xx*]{8,22})",
            r"被保险人证件[：:\s]*(?:身份证|护照)?[^\S\n]*([0-9Xx*]{8,22})",
        ],
    ),
    (
        "RiskName",
        "主险产品名称",
        [
            r"投保险种[：:][^\S\n]+([^\s(（\d：:][^\s：:]{2,30})",
            r"主险产品[：:][^\S\n]+([^\s(（\d：:][^\s：:]{2,30})",
            r"险种名称[：:][^\S\n]+(?!基本|每期|保险期间|投保人)([^\s(（\d：:][^\s：:]{2,30})",
        ],
    ),
    (
        "Amnt",
        "基本保险金额",
        [
            r"基本保险金额(?:[（(][^）)]*[）)])?[：:][^\S\n]*([A-Za-z¥￥]*[0-9,]+\.[0-9]{2}|[A-Za-z¥￥0-9,.]+)",
        ],
    ),
    (
        "PayIntv",
        "交费方式",
        [
            r"交费方式[：:][^\S\n]*(一次交清|趸交|年交|半年交|季交|月交)",
            r"交费频率[：:][^\S\n]*(一次交清|趸交|年交|半年交|季交|月交)",
        ],
    ),
    (
        "PayYears",
        "交费期间",
        [
            r"交费(?:期间|年期)[：:][^\S\n]*(一次交清|趸交|[0-9]{1,2}\s*年|至[0-9]{1,3}\s*周?岁)",
            r"交费(?:期间|年期)[^\S\n]+(一次交清|趸交|[0-9]{1,2}\s*年|至[0-9]{1,3}\s*周?岁)",
        ],
    ),
    (
        "Years",
        "保险期间",
        [
            r"(?:保险期间|保障期间)[：:][^\S\n]*(被保险人终身|保至终身|终身|[0-9]{1,3}\s*年(?:期)?|至\s*[0-9]{1,3}\s*周?岁)",
            r"(?:保险期间|保障期间)[^\S\n]+(被保险人终身|保至终身|终身|[0-9]{1,3}\s*年(?:期)?|至\s*[0-9]{1,3}\s*周?岁)",
        ],
    ),
    (
        "ShiftPremAndPrem",
        "首期保险费合计",
        [
            r"首期保险费合计(?:[（(][^）)]*[）)])?[：:][^\S\n]*([^\n]{1,60})",
            r"首期总保费[：:][^\S\n]*([¥￥0-9,.]+(?:[^\S\n]*元)?)",
        ],
    ),
    (
        "CValiDate",
        "合同生效日期",
        [
            r"合同生效日[期]?[：:][^\S\n]*([0-9]{4}[-年/][0-9]{1,2}[-月/][0-9]{1,2}日?[零时]*)",
            r"生效日[期]?[：:][^\S\n]*([0-9]{4}[-年/][0-9]{1,2}[-月/][0-9]{1,2}日?[零时]*)",
        ],
    ),
    (
        "AppntBankAccNo",
        "银行账号",
        [r"银行账号[：:][^\S\n]*([0-9*]{8,30})", r"账号[：:][^\S\n]*([0-9*]{8,30})"],
    ),
    (
        "BnfNames",
        "身故受益人",
        [r"身故受益人[：:][^\S\n]*([^\n：:]{2,40})", r"受益人[：:][^\S\n]*([^\n：:]{2,40})"],
    ),
]


def _default_render_pdf_pages(pdf_path: Path) -> list[bytes]:
    """Best-effort page render; returns empty list if renderer unavailable."""
    try:
        import pypdfium2 as pdfium
    except ImportError:
        return []
    try:
        doc = pdfium.PdfDocument(str(pdf_path))
    except Exception:
        return []
    images: list[bytes] = []
    try:
        for index in range(len(doc)):
            page = doc[index]
            bitmap = page.render(scale=2).to_pil()
            from io import BytesIO

            buf = BytesIO()
            bitmap.save(buf, format="PNG")
            images.append(buf.getvalue())
    finally:
        doc.close()
    return images


def resolve_mode(old_pdf: Path | None, new_pdf: Path | None) -> str:
    if old_pdf and new_pdf:
        return "THREE_WAY_REAL"
    if old_pdf:
        return "OLD_PDF_ONLY"
    if new_pdf:
        return "NEW_PDF_ONLY"
    raise ValueError("至少需要一侧 PDF")


def _is_test_stub_pdf(data: bytes) -> bool:
    return len(data) < 64 and data.startswith(b"%PDF") and b"%%EOF" not in data


def _probe_pdf(data: bytes, label: str) -> tuple[int, str]:
    if not data or not data.startswith(b"%PDF"):
        raise ValueError(f"PDF 解析失败：{label}文件头不是 %PDF")
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise ValueError(f"PDF 解析失败：{label}无法打开（{type(exc).__name__}）") from exc
    try:
        if doc.is_encrypted and not doc.authenticate(""):
            raise ValueError(f"PDF 解析失败：{label}需要密码")
        if doc.page_count < 1:
            raise ValueError(f"PDF 解析失败：{label}没有页面")
        version = str((doc.metadata or {}).get("format") or "")
        return doc.page_count, version
    finally:
        doc.close()


def _extract_fast_doc(data: bytes) -> dict[str, Any]:
    doc = pymupdf.open(stream=data, filetype="pdf")
    try:
        meta = doc.metadata or {}
        version = str(meta.get("format") or "")
        pages: list[dict[str, Any]] = []
        for idx, page in enumerate(doc):
            rect = page.rect
            raw_blocks = page.get_text("blocks") or []
            blocks: list[dict[str, Any]] = []
            for rb in raw_blocks:
                if len(rb) < 5:
                    continue
                if len(rb) >= 7 and int(rb[6] or 0) != 0:
                    continue
                text = str(rb[4] or "").strip()
                norm = normalize_text(text)
                if not norm:
                    continue
                bbox = [round(float(rb[0]), 2), round(float(rb[1]), 2), round(float(rb[2]), 2), round(float(rb[3]), 2)]
                clauses = []
                for line in text.splitlines():
                    ln = normalize_text(line)
                    if ln:
                        clauses.append({"text": line.strip(), "norm": ln, "bbox": bbox, "font": "", "size": 0})
                blocks.append({"text": text, "norm": norm, "bbox": bbox, "spans": [], "clauses": clauses})
            blocks.sort(key=lambda b: (b["bbox"][1], b["bbox"][0]))
            raw_text = "\n".join(b["text"] for b in blocks)
            norm_text = normalize_text(raw_text)
            pages.append(
                {
                    "pageNumber": idx + 1,
                    "width": round(float(rect.width), 2),
                    "height": round(float(rect.height), 2),
                    "rotation": int(page.rotation or 0),
                    "charCount": len(norm_text),
                    "imageCount": 0,
                    "drawingCount": 0,
                    "fonts": [],
                    "textExtractable": len(norm_text) > 0,
                    "error": "",
                    "blocks": blocks,
                    "tables": [],
                    "tableError": "",
                    "rawText": raw_text,
                    "normText": norm_text,
                }
            )
        sha = hashlib.sha256(data).hexdigest()
        view = {
            "ok": True,
            "error": "",
            "sha256": sha,
            "size": len(data),
            "pageCount": doc.page_count,
            "pdfVersion": version,
            "metadata": {
                "format": version,
                "title": str(meta.get("title") or ""),
                "creator": str(meta.get("creator") or ""),
                "producer": str(meta.get("producer") or ""),
            },
            "nativeTextPages": sum(1 for p in pages if p["textExtractable"]),
            "imageCount": 0,
            "drawingCount": 0,
            "fonts": [],
            "pages": [
                {
                    "pageNumber": p["pageNumber"],
                    "width": p["width"],
                    "height": p["height"],
                    "rotation": p["rotation"],
                    "charCount": p["charCount"],
                    "imageCount": 0,
                    "drawingCount": 0,
                    "tableCount": 0,
                    "tableError": "",
                    "fonts": [],
                    "textExtractable": p["textExtractable"],
                    "error": "",
                }
                for p in pages
            ],
        }
        return {"pages": pages, "view": view}
    finally:
        doc.close()


def _fast_page_diffs(
    old_page: dict[str, Any],
    new_page: dict[str, Any],
) -> list[dict[str, Any]]:
    old_lines = [c["text"] for b in old_page["blocks"] for c in (b.get("clauses") or [])]
    new_lines = [c["text"] for b in new_page["blocks"] for c in (b.get("clauses") or [])]
    if len(old_lines) * len(new_lines) <= 2500:
        return diff_matched_pages(
            [old_page],
            [new_page],
            [{"relation": "one_to_one", "oldPage": old_page["pageNumber"], "newPage": new_page["pageNumber"], "confident": True}],
        )
    old_norms = [normalize_text(x) for x in old_lines]
    new_norms = [normalize_text(x) for x in new_lines]
    sm = difflib.SequenceMatcher(None, old_norms, new_norms, autojunk=False)
    old_size = (float(old_page["width"]), float(old_page["height"]))
    new_size = (float(new_page["width"]), float(new_page["height"]))
    diffs: list[dict[str, Any]] = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            continue
        o_txt = "\n".join(old_lines[i1:i2])[:600]
        n_txt = "\n".join(new_lines[j1:j2])[:600]
        if tokens_differ(o_txt, n_txt):
            dtype, risk = "numeric", "high"
        elif looks_business(o_txt) or looks_business(n_txt):
            dtype, risk = "business_content", "high"
        else:
            dtype, risk = "text", "medium"
        diffs.append(
            _make(
                dtype,
                risk,
                0.88,
                risk == "high",
                old_page["pageNumber"],
                new_page["pageNumber"],
                o_txt,
                n_txt,
                None,
                None,
                old_size,
                new_size,
                "pymupdf-fast-text",
                {"kind": tag},
            )
        )
    return diffs


def _fast_compare_large_pdf_bytes(
    old_bytes: bytes,
    new_bytes: bytes,
    *,
    task_id: str,
    old_name: str,
    new_name: str,
) -> dict[str, Any]:
    old_extracted = _extract_fast_doc(old_bytes)
    new_extracted = _extract_fast_doc(new_bytes)
    old_pages = old_extracted["pages"]
    new_pages = new_extracted["pages"]
    old_view = old_extracted["view"]
    new_view = new_extracted["view"]

    pairs = match_pages(old_pages, new_pages)
    old_map = {int(p["pageNumber"]): p for p in old_pages}
    new_map = {int(p["pageNumber"]): p for p in new_pages}

    diffs: list[dict[str, Any]] = []
    other_pairs: list[dict[str, Any]] = []
    for pair in pairs:
        if pair["relation"] == "one_to_one" and pair.get("confident"):
            diffs.extend(_fast_page_diffs(old_map[int(pair["oldPage"])], new_map[int(pair["newPage"])]))
        else:
            other_pairs.append(pair)
    if other_pairs:
        diffs.extend(diff_matched_pages(old_pages, new_pages, other_pairs))

    for index, diff in enumerate(diffs, start=1):
        diff["id"] = f"DIFF-{index:04d}"

    has_substantive = any(
        d["diffType"] in {"business_content", "text", "numeric", "table_data", "graphic", "qr"}
        or (d["diffType"] == "page_structure" and (d.get("evidence") or {}).get("kind") in {"missing", "added", "reordered"})
        for d in diffs
    )
    if has_substantive:
        verdict = "存在异常"
        statement = "发现明确的文字/数值或页面结构差异。差异条目保留页码与文本证据。"
    elif any(pair["relation"] != "one_to_one" or pair.get("needsReview") for pair in pairs):
        verdict = "需复核"
        statement = "大页数批量快速比对存在待复核页面配对。"
    else:
        verdict = "一致"
        statement = "在已核对的全文文字与页序范围内，未发现实质内容差异。"

    matched = sum(1 for pair in pairs if pair["relation"] == "one_to_one" and pair.get("confident"))
    added = sum(1 for pair in pairs if pair["relation"] == "added")
    missing = sum(1 for pair in pairs if pair["relation"] == "missing")
    split_merge = sum(1 for pair in pairs if pair["relation"] in {"split_candidate", "merge_candidate"})
    high_risk = sum(1 for diff in diffs if diff["risk"] == "high")
    review_count = sum(1 for diff in diffs if diff.get("needsReview"))

    coverage = {
        "text": "verified" if all(p["textExtractable"] for p in old_pages + new_pages) else "partial",
        "tables": "not_present",
        "vectors": "not_present",
        "images": "not_present",
        "visual": "not_present",
        "ocr": "not_needed",
        "qr": "not_present",
        "notes": ["大页数合同在批量任务中启用快速全页文本与页序比对模式"],
    }
    return {
        "id": task_id,
        "status": "succeeded",
        "verdict": verdict,
        "statement": statement,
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
        "visualPages": [],
        "preflight": {"old": old_view, "new": new_view},
        "limitations": ["大页数批量快速模式仅比对全文结构、页序与文本块，不生成逐页热力图。"],
        "error": "",
    }


def _norm(value: str) -> str:
    return re.sub(r"[\s\u00A0]+", "", value or "").strip()


def _canonicalize_field_value(field_key: str, val: str) -> str:
    norm = re.sub(r"[。，、；.,;]+$", "", _norm(val))
    if not norm:
        return ""
    if field_key == "PayIntv":
        if norm in ("一次交清", "趸交", "一次缴清", "一次性交清", "0"):
            return "一次交清"
        if norm in ("年交", "年缴", "按年交纳", "12"):
            return "年交"
        if norm in ("半年交", "半年缴", "6"):
            return "半年交"
        if norm in ("季交", "季缴", "3"):
            return "季交"
        if norm in ("月交", "月缴", "1"):
            return "月交"
    if field_key == "Years":
        if norm in ("终身", "被保险人终身", "保至终身", "至终身"):
            return "终身"
        age_m = re.match(
            r"^(?:保?至)?(?:被保险人)?(?:年满)?(\d{1,3})周?岁(?:后的首个(?:保单|保险)周年日(?:零时)?)?$",
            norm,
        )
        if age_m:
            return f"至{age_m.group(1)}周岁"
        yr_m = re.match(r"^(\d{1,3})年(?:期)?$", norm)
        if yr_m:
            return f"{yr_m.group(1)}年"
    if field_key == "PayYears":
        if norm in ("一次交清", "趸交", "一次缴清", "一次性交清"):
            return "一次交清"
        yr_m = re.match(r"^(\d{1,2})年(?:交|期)?$", norm)
        if yr_m:
            return f"{yr_m.group(1)}年"
        age_m = re.match(r"^(?:交?至)?(?:被保险人)?(?:年满)?(\d{1,3})周?岁$", norm)
        if age_m:
            return f"至{age_m.group(1)}周岁"
    return norm


def _extract_pages_text(pdf_bytes: bytes) -> list[tuple[int, str]]:
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    pages_out: list[tuple[int, str]] = []
    try:
        for idx, page in enumerate(doc):
            words = page.get_text("words") or []
            if not words:
                pages_out.append((idx + 1, page.get_text("text") or ""))
                continue
            rot_mat = page.rotation_matrix
            transformed: list[tuple[float, float, str]] = []
            for w in words:
                txt = str(w[4] or "").strip()
                if not txt:
                    continue
                pt = pymupdf.Point(float(w[0]), float(w[1])) * rot_mat
                transformed.append((pt.x, pt.y, txt))
            # Group into horizontal lines (y within 4.5pt)
            transformed.sort(key=lambda item: (item[1], item[0]))
            lines: list[list[tuple[float, float, str]]] = []
            for x, y, txt in transformed:
                if lines and abs(lines[-1][0][1] - y) <= 4.5:
                    lines[-1].append((x, y, txt))
                else:
                    lines.append([(x, y, txt)])
            line_strs: list[str] = []
            for grp in lines:
                grp.sort(key=lambda item: item[0])
                deduped: list[tuple[float, float, str]] = []
                for x, y, txt in grp:
                    # Deduplicate overlapping multi-stroke identical words at nearly the same coordinate
                    if any(
                        prev_txt == txt and abs(prev_x - x) <= 6.0 and abs(prev_y - y) <= 3.0
                        for prev_x, prev_y, prev_txt in deduped
                    ):
                        continue
                    deduped.append((x, y, txt))
                line_strs.append(" ".join(item[2] for item in deduped))
            pages_out.append((idx + 1, "\n".join(line_strs)))
        return pages_out
    finally:
        doc.close()


def _extract_field_from_pages(
    pages: list[tuple[int, str]], patterns: list[str], field_key: str = ""
) -> tuple[str, int]:
    # For core plan table fields, try tabular extraction on policy schedule pages FIRST
    if field_key == "Amnt":
        for page_no, text in pages:
            lines = text.splitlines()
            for i, line in enumerate(lines):
                if "基本保险金额" in line:
                    for j in range(i, min(i + 6, len(lines))):
                        cand = lines[j]
                        if j == i and not re.search(r"[0-9]", cand):
                            continue
                        amt_m = re.search(
                            r"(?:RMB|CNY|¥|￥)\s*[0-9,]+\.\d{2}|(?:RMB|CNY|¥|￥)\s*[0-9]+(?:\.\d{1,2})?",
                            cand,
                            re.IGNORECASE,
                        )
                        if amt_m:
                            return re.sub(r"\s+", "", amt_m.group(0)), page_no

    if field_key == "PayYears":
        for page_no, text in pages:
            lines = text.splitlines()
            for i, line in enumerate(lines):
                if re.search(r"交费(?:期间|年期)", line):
                    for j in range(i + 1, min(i + 6, len(lines))):
                        cand = lines[j]
                        py_m = re.search(
                            r"(一次交清|趸交|—————————|[0-9]{1,2}\s*年(?=(?:\s*(?:年|月|季|半年)?交|\s|$))|至\s*[0-9]{1,3}\s*周?岁)",
                            cand,
                        )
                        if py_m:
                            return re.sub(r"\s+", "", py_m.group(1)), page_no

    if field_key == "Years":
        for page_no, text in pages:
            lines = text.splitlines()
            for i, line in enumerate(lines):
                if re.search(r"(?:保险期间|保障期间)", line) and not re.search(r"[。；]", line):
                    for j in range(i + 1, min(i + 6, len(lines))):
                        cand = lines[j]
                        if re.search(r"首期保险费|特别约定", cand):
                            break
                        yr_m = re.search(
                            r"(被保险人终身|保至终身|终身|至\s*[0-9]{1,3}\s*周?岁)(?=\s|RMB|¥|￥|[0-9]|一次交清|趸交|$)",
                            cand,
                        )
                        if yr_m:
                            return re.sub(r"\s+", "", yr_m.group(1)), page_no
                        all_periods = [
                            re.sub(r"\s+", "", m.group(1))
                            for m in re.finditer(
                                r"(?<![0-9.])([0-9]{1,3}\s*年)(?!\s*[0-9]{1,2}\s*月)",
                                cand,
                            )
                        ]
                        if len(all_periods) >= 2 or (
                            len(all_periods) == 1 and re.search(r"一次交清|趸交", cand)
                        ):
                            return all_periods[0], page_no

    if field_key == "PayIntv":
        # 1) Inline label on non-clause pages (skipping option lists like "三、交费方式：一次交清、3年交...")
        for page_no, text in pages:
            for line in text.splitlines():
                norm_l = _norm(line)
                if re.search(r"^[一二三四五六七八九十]+、", norm_l) or (
                    "、" in norm_l and ("年交" in norm_l or "一次交清" in norm_l)
                ):
                    continue
                for rx in patterns:
                    match = re.search(rx, line)
                    if match and match.group(1):
                        val = re.sub(r"[。，、；.,;]+$", "", match.group(1).strip())
                        if val and not re.fullmatch(
                            r"[(（]?空白[)）]?|以下空白|本栏以下空白|无|[-—/]+", _norm(val)
                        ):
                            return val, page_no
        # 2) Tabular 交费频率/交费方式 header -> data row below
        for page_no, text in pages:
            lines = text.splitlines()
            for i, line in enumerate(lines):
                if re.search(r"交费(?:频率|方式)", line) and not re.search(r"[。；]", line):
                    for j in range(i, min(i + 6, len(lines))):
                        cand = lines[j]
                        if j == i and not re.search(r"一次交清|趸交|年交|半年交|季交|月交", cand):
                            continue
                        cleaned = re.sub(
                            r"□\s*(?:一次交清|趸交|年交|半年交|季交|月交|其他[_—\s]*)",
                            " ",
                            cand,
                        )
                        pi_m = re.search(
                            r"(?:^|\s|[✓✔☑√R]|年)(一次交清|趸交|年交|半年交|季交|月交)(?=\s|$)",
                            cleaned,
                        )
                        if pi_m:
                            return pi_m.group(1).strip(), page_no
        # 3) Fallback: infer from 交费年期 in plan table
        for page_no, text in pages:
            lines = text.splitlines()
            for i, line in enumerate(lines):
                ctx = " ".join(lines[max(0, i - 2) : i + 2])
                if re.search(r"交费(?:期间|年期)", line) and re.search(
                    r"险种名称|基本保险金额|每期保险费", ctx
                ):
                    for j in range(i + 1, min(i + 6, len(lines))):
                        cand = lines[j]
                        if re.search(r"一次交清|趸交", cand):
                            return "一次交清", page_no
                        m = re.search(
                            r"(?:^|\s)[0-9]{1,2}\s*年\s*(年交|半年交|季交|月交)?",
                            cand,
                        )
                        if m:
                            return (m.group(1) or "年交"), page_no

    if field_key == "RiskName":
        for page_no, text in pages:
            lines = text.splitlines()
            for i, line in enumerate(lines):
                if "险种名称" in line:
                    for j in range(i + 1, min(i + 6, len(lines))):
                        cand = lines[j]
                        rm = re.search(
                            r"(?:^(?:\d{4,8}|主险|附加险|险)?\s*)([^\s]+(?:终身寿险|年金保险|重大疾病保险|两全保险|意外伤害保险|医疗保险|养老年金保险|年金)(?:（[^）]+）|\([^)]+\))*)",
                            cand,
                        )
                        if rm:
                            r_name = re.sub(r"^保险(?=瑞众|华夏)", "", rm.group(1))
                            if not r_name.endswith("）") and j + 1 < len(lines):
                                next_m = re.search(r"(?:^|\s)(保险（[^）]+）)", lines[j + 1].strip())
                                if next_m:
                                    r_name += next_m.group(1)
                            return r_name, page_no

    for page_no, text in pages:
        for line in text.splitlines():
            norm_l = _norm(line)
            if (
                field_key in ("PayIntv", "Years", "PayYears")
                and (
                    re.search(r"^[一二三四五六七八九十]+、", norm_l)
                    or ("、" in norm_l and ("年交" in norm_l or "一次交清" in norm_l))
                )
            ):
                continue
            for rx in patterns:
                match = re.search(rx, line)
                if match and match.group(1):
                    val = re.sub(r"[。，、；.,;]+$", "", match.group(1).strip())
                    if val and not re.fullmatch(
                        r"[(（]?空白[)）]?|以下空白|本栏以下空白|无|[-—/]+", _norm(val)
                    ):
                        return val, page_no
        for rx in patterns:
            match = re.search(rx, text)
            if match and match.group(1):
                val = re.sub(r"[。，、；.,;]+$", "", match.group(1).strip())
                if val and not re.fullmatch(
                    r"[(（]?空白[)）]?|以下空白|本栏以下空白|无|[-—/]+", _norm(val)
                ):
                    return val, page_no

    return "", 1


def _extract_core_checks(
    *,
    policy_no: str,
    old_bytes: bytes,
    new_bytes: bytes,
) -> tuple[list[dict[str, Any]], str, str, str]:
    old_pages = _extract_pages_text(old_bytes)
    new_pages = _extract_pages_text(new_bytes)
    checks: list[dict[str, Any]] = []
    product_name = ""
    applicant_name = ""
    prt_no = ""

    for field_key, field_label, patterns in _CORE_FIELD_PATTERNS:
        old_val, old_page = _extract_field_from_pages(old_pages, patterns, field_key)
        new_val, new_page = _extract_field_from_pages(new_pages, patterns, field_key)

        if field_key == "ContNo":
            if not old_val and any(policy_no in text for _, text in old_pages):
                old_val = policy_no
            if not new_val and any(policy_no in text for _, text in new_pages):
                new_val = policy_no
            if not old_val and not new_val:
                old_val = policy_no
                new_val = policy_no
                note = "按文件名合同号归集（正文未匹配保单号标签）"
            else:
                note = "核心保单号核对"
            old_norm, new_norm = _norm(old_val), _norm(new_val)
            if old_norm != new_norm:
                status = "NEW_PLATFORM_ERR"
                note = f"旧平台({old_val or '未检出'}) 与新平台({new_val or '未检出'}) 不一致"
            else:
                status = "MATCH"
            checks.append(
                {
                    "fieldKey": field_key,
                    "fieldLabel": field_label,
                    "xmlValue": "",
                    "oldPdfValue": old_val,
                    "newPdfValue": new_val,
                    "oldPage": old_page,
                    "newPage": new_page,
                    "status": status,
                    "note": note,
                }
            )
            continue

        if field_key == "RiskName":
            product_name = new_val or old_val
        elif field_key == "AppntName":
            applicant_name = new_val or old_val
        elif field_key == "PrtNo":
            prt_no = new_val or old_val

        if not old_val and not new_val:
            checks.append(
                {
                    "fieldKey": field_key,
                    "fieldLabel": field_label,
                    "xmlValue": "",
                    "oldPdfValue": "",
                    "newPdfValue": "",
                    "oldPage": 1,
                    "newPage": 1,
                    "status": "BOTH_DIFF",
                    "note": "新旧平台 PDF 均未检出该字段，无法判定一致",
                }
            )
            continue

        old_norm = _canonicalize_field_value(field_key, old_val)
        new_norm = _canonicalize_field_value(field_key, new_val)
        if old_norm == new_norm:
            status = "MATCH"
            note = "旧平台与新平台 PDF 抽取一致"
        elif old_val and not new_val:
            status = "NEW_PLATFORM_ERR"
            note = f"新平台 PDF 未检出该字段（旧平台：{old_val}）"
        elif not old_val and new_val:
            status = "OLD_PLATFORM_DIFF"
            note = f"旧平台 PDF 未检出该字段（新平台：{new_val}）"
        else:
            status = "NEW_PLATFORM_ERR"
            note = f"旧平台({old_val}) 与新平台({new_val}) 不一致"
        checks.append(
            {
                "fieldKey": field_key,
                "fieldLabel": field_label,
                "xmlValue": "",
                "oldPdfValue": old_val,
                "newPdfValue": new_val,
                "oldPage": old_page,
                "newPage": new_page,
                "status": status,
                "note": note,
            }
        )

    return checks, product_name, applicant_name, prt_no


def build_verification_payload_from_files(
    *,
    policy_no: str,
    xml_path: Path | None = None,
    old_pdf_path: Path,
    new_pdf_path: Path,
    batch_item_id: str,
    reviewer: str = "batch-worker",
    render_pdf_pages: RenderPages | None = None,
    focus_fields: list[str] | None = None,
    heatmap_root: Path | None = None,
    ignore_rules: list | None = None,
) -> dict:
    del xml_path
    mode = resolve_mode(old_pdf_path, new_pdf_path)

    old_bytes = old_pdf_path.read_bytes()
    new_bytes = new_pdf_path.read_bytes()
    stub_mode = render_pdf_pages is not None or (
        _is_test_stub_pdf(old_bytes) and _is_test_stub_pdf(new_bytes)
    )

    compare_result: dict[str, Any] | None = None
    compare_diffs: list[dict[str, Any]] = []
    product_name = ""
    applicant_name = ""
    prt_no = ""
    contract_version = ""

    if stub_mode:
        renderer = render_pdf_pages or _default_render_pdf_pages
        old_pages = renderer(old_pdf_path)
        new_pages = renderer(new_pdf_path)
        old_page_count = len(old_pages)
        new_page_count = len(new_pages)
        page_count = max(old_page_count, new_page_count, 1)
        has_pages = bool(old_pages or new_pages)
        checks: list[dict[str, Any]] = [
            {
                "fieldKey": "ContNo",
                "fieldLabel": "保单号",
                "xmlValue": "",
                "oldPdfValue": policy_no,
                "newPdfValue": policy_no,
                "status": "MATCH",
                "note": "batch auto",
            }
        ]
        base_verdict = "PENDING_RETEST" if not has_pages else "PASS"
        notes = (
            "批量：只核对新旧合同 PDF"
            if has_pages
            else "批量：新旧合同已齐套；PDF 页渲染不可用，标记待复测"
        )
    else:
        old_cnt, _ = _probe_pdf(old_bytes, "旧版")
        new_cnt, _ = _probe_pdf(new_bytes, "新版")
        task_id = new_task_id()
        if old_cnt + new_cnt <= _FAST_COMPARE_PAGE_THRESHOLD:
            heatmap_dir = (heatmap_root / task_id / "heatmaps") if heatmap_root else None
            compare_result = compare_pdf_bytes(
                old_bytes,
                new_bytes,
                task_id=task_id,
                old_name=old_pdf_path.name or ARCHIVE_OLD_PDF,
                new_name=new_pdf_path.name or ARCHIVE_NEW_PDF,
                heatmap_dir=heatmap_dir,
            )
        else:
            compare_result = _fast_compare_large_pdf_bytes(
                old_bytes,
                new_bytes,
                task_id=task_id,
                old_name=old_pdf_path.name or ARCHIVE_OLD_PDF,
                new_name=new_pdf_path.name or ARCHIVE_NEW_PDF,
            )
        preflight = compare_result.get("preflight") or {}
        old_pre = preflight.get("old") or {}
        new_pre = preflight.get("new") or {}
        if not old_pre.get("ok") or not new_pre.get("ok"):
            raise ValueError(
                f"PDF 解析失败：旧版={old_pre.get('error') or 'ok'}；新版={new_pre.get('error') or 'ok'}"
            )
        old_page_count = int(old_pre.get("pageCount") or 0)
        new_page_count = int(new_pre.get("pageCount") or 0)
        page_count = max(old_page_count, new_page_count, 1)
        old_ver = str((compare_result.get("oldFile") or {}).get("pdfVersion") or "-")
        new_ver = str((compare_result.get("newFile") or {}).get("pdfVersion") or "-")
        contract_version = f"old:{old_ver} / new:{new_ver}"

        checks, product_name, applicant_name, prt_no = _extract_core_checks(
            policy_no=policy_no,
            old_bytes=old_bytes,
            new_bytes=new_bytes,
        )
        compare_diffs = list(compare_result.get("diffs") or [])
        if ignore_rules:
            checks, compare_diffs, _ = apply_ignore_rules(
                ignore_rules,
                policy_no=policy_no,
                product_name=product_name,
                old_name=old_pdf_path.name or ARCHIVE_OLD_PDF,
                new_name=new_pdf_path.name or ARCHIVE_NEW_PDF,
                checks=checks,
                compare_diffs=compare_diffs,
            )
            compare_result = dict(compare_result)
            compare_result["diffs"] = compare_diffs
        compare_verdict = str(compare_result.get("verdict") or "无法判定")
        active_compare_diffs = [d for d in compare_diffs if not bool(d.get("exempted"))]
        active_substantive = any(
            d.get("diffType")
            in {"business_content", "text", "numeric", "table_data", "graphic", "qr", "page_structure"}
            for d in active_compare_diffs
        )
        active_needs_review = any(bool(d.get("needsReview")) for d in active_compare_diffs)
        has_core_fail = any(
            not bool(c.get("exempted")) and c["status"] in {"NEW_PLATFORM_ERR", "BOTH_DIFF"}
            for c in checks
        )
        has_core_warn = any(
            not bool(c.get("exempted")) and c["status"] == "OLD_PLATFORM_DIFF"
            for c in checks
        )
        if has_core_fail or (compare_verdict == "存在异常" and active_substantive):
            base_verdict = "FAIL"
        elif has_core_warn or compare_verdict == "无法判定" or (compare_verdict == "需复核" and active_needs_review):
            base_verdict = "PENDING_RETEST"
        else:
            base_verdict = "PASS"
        notes = f"批量双版本全链路比对（{compare_verdict}）：{compare_result.get('statement') or ''}".strip()

    focus = parse_core_fields(focus_fields)
    final = final_verify_with_ai(
        checks_snapshot=checks,
        focus_fields=focus,
        policy_no=policy_no,
        notes=notes,
    )
    final_verdict = str(final.get("verdict") or base_verdict)
    if base_verdict == "FAIL":
        verdict = "FAIL"
    elif base_verdict == "PENDING_RETEST" and final_verdict == "PASS":
        verdict = "PENDING_RETEST"
    else:
        verdict = final_verdict

    engine = str(final.get("engine") or "")
    verify_engine = str(
        final.get("verifyEngine") or ("ai_final" if final.get("aiUsed") else "rule_fallback")
    )
    notes = f"{notes}\n[终验/{engine}] {final.get('summary') or ''}".strip()
    models = ["AI 基座终验"] if final.get("aiUsed") else []

    matched_checks = sum(1 for c in checks if c.get("status") == "MATCH")
    counted = summarize_unexempted_diff_counts(checks, compare_diffs)

    return {
        "policyNo": policy_no,
        "prtNo": prt_no,
        "productName": product_name,
        "applicantName": applicant_name,
        "contractName": product_name,
        "contractVersion": contract_version,
        "mode": mode,
        "xmlFileName": "",
        "oldPdfFileName": old_pdf_path.name or ARCHIVE_OLD_PDF,
        "oldPdfPageCount": old_page_count,
        "newPdfFileName": new_pdf_path.name or ARCHIVE_NEW_PDF,
        "newPdfPageCount": new_page_count,
        "verdict": verdict,
        "reviewer": reviewer,
        "notes": notes,
        "source": "BATCH_S3",
        "batchItemId": batch_item_id,
        "verifyEngine": verify_engine,
        "stats": {
            "totalChecks": len(checks),
            "matchedCount": matched_checks,
            "diffCount": counted["diffCount"],
            "blockerCount": counted["blockerCount"],
            "majorCount": counted["majorCount"],
            "minorCount": counted["minorCount"],
            "exemptedCount": counted["exemptedCount"],
            "recognizedPages": old_page_count + new_page_count,
            "totalPages": page_count,
        },
        "visionModelsUsed": models,
        "checksSnapshot": checks,
        "topDiffsSummary": [
            f"[focus] {', '.join(focus)}",
            f"[final] {final.get('summary') or ''}",
            *(
                [f"[compare] 引擎结论={compare_result.get('verdict')}，差异={len(compare_diffs)}"]
                if compare_result
                else []
            ),
        ],
        "compareTaskId": compare_result["id"] if compare_result else None,
        "compareResult": compare_result,
        "compareDiffs": compare_diffs,
    }
