from fastapi import APIRouter, Body, Depends, File, Form, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy.orm import Session

from app.api.deps import get_session
from app.services.pdf_compare_store import (
    cancel_task,
    enqueue_task,
    get_heatmap_file,
    get_task,
    list_tasks,
    run_task,
    set_review,
)
from app.services.records import ApiError

router = APIRouter(prefix="/pdf-compare")


def _parse_optional_bool(raw: str | None) -> bool | None:
    if raw is None or not str(raw).strip():
        return None
    norm = str(raw).strip().lower()
    if norm in {"1", "true", "yes", "on"}:
        return True
    if norm in {"0", "false", "no", "off"}:
        return False
    return None


@router.post("/tasks", status_code=201)
def create_compare_task(
    request: Request,
    old_pdf: UploadFile = File(...),
    new_pdf: UploadFile = File(...),
    async_mode: bool = Query(default=False, alias="async"),
    document_type_query: str | None = Query(default=None, alias="documentType"),
    document_type_form: str | None = Form(default=None, alias="documentType"),
    document_type_snake: str | None = Form(default=None, alias="document_type"),
    llm_enabled_query: str | None = Query(default=None, alias="llmEnabled"),
    llm_enabled_form: str | None = Form(default=None, alias="llmEnabled"),
    llm_enabled_snake: str | None = Form(default=None, alias="llm_enabled"),
    session: Session = Depends(get_session),
) -> JSONResponse:
    old_bytes = old_pdf.file.read()
    new_bytes = new_pdf.file.read()
    resolved_doc_type = (document_type_form or document_type_snake or document_type_query or "").strip() or None
    if resolved_doc_type is not None and resolved_doc_type not in {"auto", "policy_contract", "product_manual", "generic_doc"}:
        raise ApiError(400, "validation_error", "documentType 必须为 auto / policy_contract / product_manual / generic_doc 之一")
    resolved_llm = _parse_optional_bool(llm_enabled_form or llm_enabled_snake or llm_enabled_query)
    if async_mode:
        task = enqueue_task(
            session,
            request.app.state.engine,
            request.app.state.settings,
            old_name=old_pdf.filename or "old.pdf",
            new_name=new_pdf.filename or "new.pdf",
            old_bytes=old_bytes,
            new_bytes=new_bytes,
            document_type=resolved_doc_type,
            llm_enabled=resolved_llm,
        )
        return JSONResponse(status_code=202, content={"data": {"task": task}})
    task = run_task(
        session,
        request.app.state.settings,
        old_name=old_pdf.filename or "old.pdf",
        new_name=new_pdf.filename or "new.pdf",
        old_bytes=old_bytes,
        new_bytes=new_bytes,
        document_type=resolved_doc_type,
        llm_enabled=resolved_llm,
    )
    return JSONResponse(status_code=201, content={"data": {"task": task}})


@router.get("/tasks")
def read_compare_tasks(
    limit: int = Query(default=20, ge=1, le=50),
    session: Session = Depends(get_session),
) -> dict:
    return {"data": {"tasks": list_tasks(session, limit)}}


@router.get("/tasks/{task_id}")
def read_compare_task(task_id: str, session: Session = Depends(get_session)) -> dict:
    task = get_task(session, task_id)
    if task is None:
        raise ApiError(404, "not_found", "未找到比对任务")
    return {"data": {"task": task}}


@router.get("/tasks/{task_id}/heatmaps/{name}")
def read_compare_heatmap(
    task_id: str,
    name: str,
    request: Request,
    session: Session = Depends(get_session),
) -> FileResponse:
    path = get_heatmap_file(session, request.app.state.settings, task_id, name)
    return FileResponse(path, media_type="image/png")


@router.get("/tasks/{task_id}/report")
def read_compare_report(task_id: str, session: Session = Depends(get_session)) -> dict:
    task = get_task(session, task_id)
    if task is None:
        raise ApiError(404, "not_found", "未找到比对任务")
    summary = task.get("summary") or {}
    return {
        "data": {
            "report": {
                "taskId": task.get("id"),
                "engineVersion": task.get("engineVersion"),
                "documentType": task.get("documentType"),
                "policyInfo": task.get("policyInfo"),
                "documentIdentity": task.get("documentIdentity"),
                "status": task.get("status"),
                "verdict": task.get("verdict"),
                "standardVerdict": task.get("standardVerdict"),
                "statement": task.get("statement"),
                "createdAt": task.get("createdAt"),
                "finishedAt": task.get("finishedAt"),
                "files": {"old": task.get("oldFile"), "new": task.get("newFile")},
                "preflight": task.get("preflight") or {},
                "pageMatches": task.get("pageMatches") or [],
                "diffs": task.get("diffs") or [],
                "coreChecks": task.get("coreChecks") or [],
                "llmAssist": task.get("llmAssist"),
                "finalVerify": task.get("finalVerify"),
                "aiTrace": task.get("aiTrace") or [],
                "visualPages": task.get("visualPages") or [],
                "summary": summary,
                "coverage": summary.get("coverage") or {},
                "reviews": task.get("reviews") or {},
                "limitations": task.get("limitations") or [],
            }
        }
    }


@router.get("/tasks/{task_id}/ai-trace")
def read_compare_ai_trace(task_id: str, session: Session = Depends(get_session)) -> dict:
    task = get_task(session, task_id)
    if task is None:
        raise ApiError(404, "not_found", "未找到比对任务")
    llm_assist = task.get("llmAssist") if isinstance(task.get("llmAssist"), dict) else None
    final_verify = task.get("finalVerify") if isinstance(task.get("finalVerify"), dict) else None
    ai_trace = task.get("aiTrace") if isinstance(task.get("aiTrace"), list) else []
    if not ai_trace:
        derived: list[dict] = []
        if llm_assist and isinstance(llm_assist.get("aiCalls"), list):
            derived.extend(c for c in llm_assist["aiCalls"] if isinstance(c, dict))
        if final_verify and isinstance(final_verify.get("aiTrace"), dict):
            derived.append(final_verify["aiTrace"])
        ai_trace = derived
    return {
        "data": {
            "taskId": task.get("id") or task_id,
            "documentType": task.get("documentType") or "generic_doc",
            "verdict": task.get("verdict") or "",
            "verifyEngine": (final_verify or {}).get("verifyEngine") or "",
            "llmAssist": llm_assist,
            "finalVerify": final_verify,
            "aiTrace": ai_trace,
        }
    }


@router.patch("/tasks/{task_id}/diffs/{diff_id}")
def review_diff(
    task_id: str,
    diff_id: str,
    session: Session = Depends(get_session),
    body: dict = Body(...),
) -> dict:
    task = set_review(
        session,
        task_id,
        diff_id,
        str(body.get("status") or ""),
        str(body.get("note") or ""),
    )
    return {"data": {"task": task}}


@router.post("/tasks/{task_id}/cancellations")
@router.post("/tasks/{task_id}/cancel")
def cancel_compare_task(task_id: str, session: Session = Depends(get_session)) -> dict:
    return {"data": {"task": cancel_task(session, task_id)}}
