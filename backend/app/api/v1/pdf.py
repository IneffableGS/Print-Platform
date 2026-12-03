from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.api.deps import get_session
from app.services.final_verify import final_verify_with_ai
from app.services.ignore_rules import apply_ignore_rules, get_active_ignore_rules
from app.services.vision import (
    VisionServiceError,
    audit_page,
    one_click_verify_page,
    recognize_batch,
    recognize_page,
    vision_health,
)

router = APIRouter(prefix="/pdf")


def _vision_error(exc: VisionServiceError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": {
                "code": "vision_unavailable" if exc.status_code == 503 else "vision_failed",
                "message": str(exc),
                "details": [],
                "isQuotaExhausted": exc.is_quota_exhausted,
                "attempts": exc.attempts,
            }
        },
    )


@router.get("/vision-health")
def read_vision_health() -> dict:
    return {"data": vision_health()}


@router.post("/page-recognitions")
@router.post("/recognize-page")
def recognize_one(body: dict = Body(...)) -> JSONResponse:
    page_number = body.get("pageNumber")
    image = body.get("imageBase64")
    if not page_number or not image:
        return JSONResponse(
            status_code=400,
            content={"error": {"code": "validation_error", "message": "缺少必要参数 pageNumber 或 imageBase64", "details": []}},
        )
    try:
        result = recognize_page(
            int(page_number),
            str(image),
            body.get("mimeType"),
            str(body.get("vectorTextHint") or ""),
            str(body.get("sectionHint") or ""),
            str(body.get("engine") or "") or None,
        )
    except VisionServiceError as exc:
        return _vision_error(exc)
    return JSONResponse(content={"data": {"result": result}})


@router.post("/page-recognition-batches")
@router.post("/recognize-batch")
def recognize_many(body: dict = Body(...)) -> JSONResponse:
    pages = body.get("pages")
    if not isinstance(pages, list) or not pages:
        return JSONResponse(
            status_code=400,
            content={"error": {"code": "validation_error", "message": "缺少必要参数 pages 列表", "details": []}},
        )
    try:
        payload = recognize_batch(pages)
    except VisionServiceError as exc:
        return _vision_error(exc)
    return JSONResponse(content={"data": payload})


@router.post("/page-comparisons")
@router.post("/compare-page")
def compare_page(body: dict = Body(...)) -> JSONResponse:
    page_number = body.get("pageNumber")
    if not page_number:
        return JSONResponse(
            status_code=400,
            content={"error": {"code": "validation_error", "message": "缺少参数 pageNumber", "details": []}},
        )
    if not body.get("useAiAudit"):
        return JSONResponse(
            content={"data": {"aiAudit": None}},
        )
    try:
        audit = audit_page(
            int(page_number),
            body.get("oldElements") if isinstance(body.get("oldElements"), dict) else None,
            body.get("newElements") if isinstance(body.get("newElements"), dict) else None,
            body.get("xmlSummary") if isinstance(body.get("xmlSummary"), dict) else None,
            str(body.get("engine") or "") or None,
        )
    except VisionServiceError as exc:
        return _vision_error(exc)
    return JSONResponse(content={"data": {"aiAudit": audit}})


@router.post("/page-audits")
@router.post("/one-click-page")
def one_click_page(body: dict = Body(...)) -> JSONResponse:
    """兼容入口：单页识别 + 语义核对，串联 recognize 与 audit。"""
    page_number = body.get("pageNumber")
    old_image = body.get("oldImageBase64")
    new_image = body.get("newImageBase64")
    if not page_number:
        return JSONResponse(
            status_code=400,
            content={
                "error": {
                    "code": "validation_error",
                    "message": "缺少参数 pageNumber",
                    "details": [],
                }
            },
        )
    if not old_image and not new_image:
        return JSONResponse(
            status_code=400,
            content={
                "error": {
                    "code": "validation_error",
                    "message": "缺少 oldImageBase64 或 newImageBase64",
                    "details": [],
                }
            },
        )
    try:
        payload = one_click_verify_page(
            int(page_number),
            str(old_image) if old_image else None,
            str(new_image) if new_image else None,
            body.get("mimeType"),
            body.get("oldElements") if isinstance(body.get("oldElements"), dict) else None,
            body.get("newElements") if isinstance(body.get("newElements"), dict) else None,
            body.get("xmlSummary") if isinstance(body.get("xmlSummary"), dict) else None,
            str(body.get("sectionHint") or ""),
            str(body.get("engine") or "") or None,
        )
    except VisionServiceError as exc:
        return _vision_error(exc)
    return JSONResponse(content={"data": payload})


@router.post("/final-verifications")
@router.post("/final-verify")
def final_verify(
    body: dict = Body(...),
    session: Session = Depends(get_session),
) -> JSONResponse:
    """核心字段终验：规则快照 + 白名单豁免 + 可选 AI 裁定。"""
    checks = body.get("checksSnapshot")
    if not isinstance(checks, list):
        return JSONResponse(
            status_code=400,
            content={
                "error": {
                    "code": "validation_error",
                    "message": "缺少 checksSnapshot 数组",
                    "details": [],
                }
            },
        )
    focus = body.get("focusFields")
    policy_no = str(body.get("policyNo") or "")
    document_type = str(body.get("documentType") or "policy_contract").strip() or "policy_contract"
    document_key = str(body.get("documentKey") or policy_no).strip()
    rules = get_active_ignore_rules(session)
    filtered_checks, _, _ = apply_ignore_rules(
        rules,
        policy_no=policy_no or document_key,
        product_name=str(body.get("productName") or ""),
        old_name=str(body.get("oldPdfFileName") or ""),
        new_name=str(body.get("newPdfFileName") or ""),
        checks=[c for c in checks if isinstance(c, dict)],
    )
    result = final_verify_with_ai(
        checks_snapshot=filtered_checks,
        focus_fields=focus if isinstance(focus, list) else None,
        policy_no=policy_no,
        document_type=document_type,
        document_key=document_key,
        notes=str(body.get("notes") or ""),
    )
    return JSONResponse(content={"data": {"finalVerify": result}})
