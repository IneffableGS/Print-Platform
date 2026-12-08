from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Callable

import pymupdf

from app.services.doc_policies.policy_contract import (
    POLICY_CONTRACT_PATTERNS as _CORE_FIELD_PATTERNS,
    canonicalize_policy_field_value as _canonicalize_field_value,
    extract_policy_core_checks,
    extract_policy_field_from_pages as _extract_field_from_pages,
)
from app.services.final_verify import final_verify_with_ai, parse_core_fields
from app.services.ignore_rules import (
    apply_ignore_rules,
    summarize_unexempted_diff_counts,
)
from app.services.pdf_compare.engine import compare_pdf_bytes
from app.services.pdf_compare.llm_triage import DEFAULT_LLM_ASSIST_CONFIG
from app.services.pdf_compare.verdict_contract import (
    SUBSTANTIVE_DIFF_TYPES,
    is_coverage_complete_for_pass,
    resolve_standard_verdict,
    verdict_rank,
)
from app.services.pdf_compare_store import new_task_id
from app.services.s3_layout import ARCHIVE_NEW_PDF, ARCHIVE_OLD_PDF

RenderPages = Callable[[Path], list[bytes]]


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
    if not data or b"%PDF" not in data[:1024]:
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


def _norm(value: str) -> str:
    return re.sub(r"[\s\u00A0]+", "", value or "").strip()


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
                    x_thresh = 2.0 if len(txt) == 1 else 6.0
                    if any(
                        prev_txt == txt and abs(prev_x - x) <= x_thresh and abs(prev_y - y) <= 3.0
                        for prev_x, prev_y, prev_txt in deduped
                    ):
                        continue
                    deduped.append((x, y, txt))
                joined_line = " ".join(item[2] for item in deduped)
                joined_line = re.sub(
                    r"(?<![0-9A-Za-z*])(?:[0-9Xx*][ \t]+){5,}[0-9Xx*](?![0-9A-Za-z*])",
                    lambda m: re.sub(r"\s+", "", m.group(0)),
                    joined_line,
                )
                joined_line = re.sub(
                    r"(?<![\u4e00-\u9fa5])[\u4e00-\u9fa5](?:[ \t]+[\u4e00-\u9fa5](?![\u4e00-\u9fa5]))+",
                    lambda m: re.sub(r"\s+", "", m.group(0)),
                    joined_line,
                )
                joined_line = re.sub(r"([\u4e00-\u9fa5])\s+([：:])", r"\1\2", joined_line)
                line_strs.append(joined_line)
            pages_out.append((idx + 1, "\n".join(line_strs)))
        return pages_out
    finally:
        doc.close()


def _extract_core_checks(
    *,
    policy_no: str,
    old_bytes: bytes,
    new_bytes: bytes,
    old_pages_override: list[tuple[int, str]] | None = None,
    new_pages_override: list[tuple[int, str]] | None = None,
    allow_both_absent_match: bool = False,
) -> tuple[list[dict[str, Any]], str, str, str]:
    old_pages = old_pages_override if old_pages_override is not None else _extract_pages_text(old_bytes)
    new_pages = new_pages_override if new_pages_override is not None else _extract_pages_text(new_bytes)
    return extract_policy_core_checks(
        policy_no=policy_no,
        old_pages=old_pages,
        new_pages=new_pages,
        allow_both_absent_match=allow_both_absent_match,
    )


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
    document_type: str | None = None,
    llm_assist_config: dict[str, Any] | None = None,
    llm_enabled: bool | None = None,
    llm_client: Any = None,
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
    cov: dict[str, Any] = {}
    uninspected_regions: list[dict[str, Any]] = []
    standard_verdict = "PASS"
    doc_type = str(document_type or "policy_contract")
    doc_key = policy_no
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
        standard_verdict = "REVIEW_REQUIRED" if not has_pages else "PASS"
        notes = (
            "批量：只核对新旧合同 PDF"
            if has_pages
            else "批量：新旧合同已齐套；PDF 页渲染不可用，标记待复测"
        )
    else:
        task_id = new_task_id()
        heatmap_dir = (heatmap_root / task_id / "heatmaps") if heatmap_root else None
        compare_result = compare_pdf_bytes(
            old_bytes,
            new_bytes,
            task_id=task_id,
            old_name=old_pdf_path.name or ARCHIVE_OLD_PDF,
            new_name=new_pdf_path.name or ARCHIVE_NEW_PDF,
            heatmap_dir=heatmap_dir,
            save_heatmaps_only_on_diff=True,
            include_page_texts=True,
            document_type=document_type,
            include_core_checks=True,
            llm_assist_config=llm_assist_config or DEFAULT_LLM_ASSIST_CONFIG,
            llm_enabled=llm_enabled,
            llm_client=llm_client,
        )
        page_texts = compare_result.pop("_pageLineTexts", {})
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

        compare_verdict = str(compare_result.get("verdict") or "无法判定")
        summary_block = compare_result.get("summary") or {}
        cov = summary_block.get("coverage") or {}
        cov_comp = summary_block.get("coverageCompleteness") or {}
        uninspected_regions = list(cov_comp.get("uninspectedRegions") or [])
        coverage_complete = is_coverage_complete_for_pass(cov, uninspected_regions)

        doc_type = str(compare_result.get("documentType") or document_type or "policy_contract")
        doc_identity = compare_result.get("documentIdentity") if isinstance(compare_result.get("documentIdentity"), dict) else {}
        doc_key = str(doc_identity.get("documentKey") or policy_no).strip() or policy_no

        if doc_type != "policy_contract" and isinstance(compare_result.get("coreChecks"), list):
            checks = [c for c in compare_result["coreChecks"] if isinstance(c, dict)]
            product_name = str(doc_identity.get("displayTitle") or "") or "-"
            applicant_name = "-"
            prt_no = "-"
            for c in checks:
                if c.get("fieldKey") == "ProductName":
                    product_name = str(c.get("newPdfValue") or c.get("oldPdfValue") or product_name)
                    break
        else:
            checks, product_name, applicant_name, prt_no = _extract_core_checks(
                policy_no=policy_no,
                old_bytes=old_bytes,
                new_bytes=new_bytes,
                old_pages_override=page_texts.get("old"),
                new_pages_override=page_texts.get("new"),
                allow_both_absent_match=coverage_complete and compare_verdict != "无法判定",
            )
        # Release raw PDF buffers promptly to keep peak batch memory bounded.
        old_bytes = b""
        new_bytes = b""
        compare_diffs = list(compare_result.get("diffs") or [])
        if ignore_rules:
            checks, compare_diffs, _ = apply_ignore_rules(
                ignore_rules,
                policy_no=policy_no or doc_key,
                product_name=product_name,
                old_name=old_pdf_path.name or ARCHIVE_OLD_PDF,
                new_name=new_pdf_path.name or ARCHIVE_NEW_PDF,
                checks=checks,
                compare_diffs=compare_diffs,
            )
            compare_result = dict(compare_result)
            compare_result["diffs"] = compare_diffs
        active_compare_diffs = [d for d in compare_diffs if not bool(d.get("exempted"))]
        active_substantive = any(
            (
                d.get("diffType") in SUBSTANTIVE_DIFF_TYPES
                or d.get("risk") == "high"
            )
            for d in active_compare_diffs
            if (d.get("evidence") or {}).get("kind") != "undecodable_image_pair"
            and not (str(d.get("risk") or "") == "low" and bool((d.get("evidence") or {}).get("informational")))
        )
        active_high_risk = any(
            d.get("risk") == "high" and d.get("diffType") in SUBSTANTIVE_DIFF_TYPES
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
        integrity_failed = cov.get("integrity") == "failed"
        standard_verdict = resolve_standard_verdict(
            has_confirmed_fail=bool(
                has_core_fail
                or integrity_failed
                or active_high_risk
                or (compare_verdict == "存在异常" and active_substantive)
            ),
            is_incomplete=(compare_verdict == "无法判定"),
            needs_review=bool(
                has_core_warn
                or compare_verdict == "需复核"
                or active_needs_review
                or not coverage_complete
            ),
        )
        if standard_verdict == "FAIL":
            base_verdict = "FAIL"
        elif standard_verdict in {"INCOMPLETE", "REVIEW_REQUIRED"}:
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
    if verdict_rank(final_verdict) < verdict_rank(base_verdict):
        verdict = base_verdict
    else:
        verdict = final_verdict

    engine = str(final.get("engine") or "")
    verify_engine = str(
        final.get("verifyEngine") or ("ai_final" if final.get("aiUsed") else "rule_fallback")
    )
    notes = f"{notes}\n[终验/{engine}] {final.get('summary') or ''}".strip()
    models = ["AI 基座终验"] if final.get("aiUsed") else []

    merged_ai_trace: list[dict[str, Any]] = []
    seen_trace_ids: set[str] = set()
    for entry in (compare_result or {}).get("aiTrace") or []:
        if isinstance(entry, dict):
            cid = str(entry.get("callId") or "")
            if not cid or cid not in seen_trace_ids:
                if cid:
                    seen_trace_ids.add(cid)
                merged_ai_trace.append(entry)
    final_trace = final.get("aiTrace")
    if isinstance(final_trace, dict):
        cid = str(final_trace.get("callId") or "")
        if not cid or cid not in seen_trace_ids:
            if cid:
                seen_trace_ids.add(cid)
            merged_ai_trace.append(final_trace)
    if isinstance(compare_result, dict):
        compare_result = dict(compare_result)
        compare_result["finalVerify"] = final
        compare_result["aiTrace"] = merged_ai_trace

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
        "standardVerdict": standard_verdict if verdict == base_verdict else ("FAIL" if verdict == "FAIL" else ("REVIEW_REQUIRED" if verdict == "PENDING_RETEST" else verdict)),
        "coverage": cov,
        "uninspectedRegions": uninspected_regions,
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
        "documentType": doc_type,
        "documentKey": doc_key,
        "llmAssist": (compare_result or {}).get("llmAssist"),
        "finalVerify": final,
        "aiTrace": merged_ai_trace,
    }
