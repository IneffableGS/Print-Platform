from __future__ import annotations

from pathlib import Path
from typing import Callable

from app.services.batch_xml import extract_cont_no
from app.services.s3_layout import ARCHIVE_NEW_PDF, ARCHIVE_OLD_PDF, ARCHIVE_XML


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


def build_verification_payload_from_files(
    *,
    policy_no: str,
    xml_path: Path | None,
    old_pdf_path: Path,
    new_pdf_path: Path,
    batch_item_id: str,
    reviewer: str = "batch-worker",
    render_pdf_pages: RenderPages | None = None,
) -> dict:
    cont_no = policy_no
    if xml_path is not None:
        cont_no = extract_cont_no(xml_path.read_bytes()) or policy_no
    mode = resolve_mode(old_pdf_path, new_pdf_path)
    renderer = render_pdf_pages or _default_render_pdf_pages

    old_pages = renderer(old_pdf_path)
    new_pages = renderer(new_pdf_path)
    page_count = max(len(old_pages), len(new_pages), 1)

    has_xml = xml_path is not None
    checks = [
        {
            "fieldKey": "ContNo",
            "fieldLabel": "保单号",
            "xmlValue": cont_no if has_xml else "",
            "oldPdfValue": policy_no,
            "newPdfValue": policy_no,
            "status": "MATCH" if (not has_xml or cont_no == policy_no) else "BOTH_DIFF",
            "note": "batch auto",
        }
    ]
    has_pages = bool(old_pages or new_pages)
    if checks[0]["status"] != "MATCH":
        verdict = "FAIL"
    else:
        verdict = "PENDING_RETEST" if not has_pages else "PASS"
    notes = (
        "批量：无 XML；已校验双侧 PDF 齐套"
        if not has_xml and has_pages
        else (
            "批量：已校验文件齐套；PDF 页渲染不可用，标记待复测"
            if not has_pages
            else "批量自动核对完成（最小闭环）"
        )
    )
    return {
        "policyNo": policy_no,
        "prtNo": "",
        "productName": "",
        "applicantName": "",
        "mode": mode,
        "xmlFileName": ARCHIVE_XML if has_xml else "",
        "oldPdfFileName": ARCHIVE_OLD_PDF,
        "oldPdfPageCount": len(old_pages),
        "newPdfFileName": ARCHIVE_NEW_PDF,
        "newPdfPageCount": len(new_pages),
        "verdict": verdict,
        "reviewer": reviewer,
        "notes": notes,
        "source": "BATCH_S3",
        "batchItemId": batch_item_id,
        "stats": {
            "totalChecks": len(checks),
            "matchedCount": 1 if checks[0]["status"] == "MATCH" else 0,
            "diffCount": 0 if checks[0]["status"] == "MATCH" else 1,
            "blockerCount": 0 if checks[0]["status"] == "MATCH" else 1,
            "majorCount": 0,
            "minorCount": 0,
            "recognizedPages": len(old_pages) + len(new_pages),
            "totalPages": page_count,
        },
        "visionModelsUsed": [],
        "checksSnapshot": checks,
        "topDiffsSummary": [],
    }
