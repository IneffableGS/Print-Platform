from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Body, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.api.deps import get_session
from app.core.config import Settings
from app.models.batch import BatchJobItemRow, BatchJobRow
from app.services.batch_runner import run_batch
from app.services.records import ApiError
from app.services.s3_client import S3Storage, build_s3_storage

router = APIRouter(prefix="/batch")


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_s3_storage(request: Request) -> S3Storage:
    storage = getattr(request.app.state, "s3_storage", None)
    if storage is not None:
        return storage
    return build_s3_storage(request.app.state.settings)


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _job_to_api(job: BatchJobRow, items: list[BatchJobItemRow] | None = None) -> dict:
    payload = {
        "id": job.id,
        "createdAt": _iso(job.created_at),
        "updatedAt": _iso(job.updated_at),
        "startedAt": _iso(job.started_at),
        "finishedAt": _iso(job.finished_at),
        "trigger": job.trigger,
        "status": job.status,
        "s3Prefix": job.s3_prefix,
        "totalItems": job.total_items,
        "successItems": job.success_items,
        "failedItems": job.failed_items,
        "errorSummary": job.error_summary,
    }
    if items is not None:
        payload["items"] = [
            {
                "id": item.id,
                "jobId": item.job_id,
                "policyNo": item.policy_no,
                "status": item.status,
                "s3Uri": item.s3_uri,
                "xmlKey": item.xml_key,
                "oldPdfKey": item.old_pdf_key,
                "newPdfKey": item.new_pdf_key,
                "mode": item.mode,
                "verificationRecordId": item.verification_record_id,
                "errorMessage": item.error_message,
                "createdAt": _iso(item.created_at),
                "updatedAt": _iso(item.updated_at),
                "finishedAt": _iso(item.finished_at),
            }
            for item in items
        ]
    return payload


@router.get("/health")
def batch_health(
    request: Request,
    settings: Settings = Depends(get_settings),
    storage: S3Storage = Depends(get_s3_storage),
) -> dict:
    return {
        "data": {
            "s3Configured": storage.configured(),
            "scheduleEnabled": settings.batch_schedule_enabled,
            "cron": settings.batch_cron,
            "lastScheduledAt": getattr(request.app.state, "last_scheduled_at", None),
            "lastJobId": getattr(request.app.state, "last_job_id", None),
        }
    }


@router.post("/run")
def batch_run(
    request: Request,
    body: dict | None = Body(default=None),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
    storage: S3Storage = Depends(get_s3_storage),
) -> dict:
    if not storage.configured():
        raise ApiError(503, "s3_not_configured", "S3 未配置，无法执行批量任务")
    payload = body or {}
    prefix = payload.get("prefix") if isinstance(payload, dict) else None
    if prefix is not None and not isinstance(prefix, str):
        raise ApiError(400, "validation_error", "prefix 必须为字符串")
    factory = sessionmaker(bind=request.app.state.engine, autoflush=False, autocommit=False)
    job = run_batch(
        session,
        storage,
        settings,
        trigger="MANUAL",
        prefix=prefix,
        session_factory=factory,
    )
    request.app.state.last_job_id = job.id
    items = list(session.scalars(select(BatchJobItemRow).where(BatchJobItemRow.job_id == job.id)).all())
    return {"data": {"job": _job_to_api(job, items)}}


@router.get("/jobs")
def batch_jobs(session: Session = Depends(get_session)) -> dict:
    rows = list(
        session.scalars(select(BatchJobRow).order_by(BatchJobRow.created_at.desc()).limit(100)).all()
    )
    return {"data": {"jobs": [_job_to_api(row) for row in rows]}}


@router.get("/jobs/{job_id}")
def batch_job_detail(job_id: str, session: Session = Depends(get_session)) -> dict:
    job = session.get(BatchJobRow, job_id)
    if job is None:
        raise ApiError(404, "not_found", "未找到批量任务")
    items = list(session.scalars(select(BatchJobItemRow).where(BatchJobItemRow.job_id == job_id)).all())
    return {"data": {"job": _job_to_api(job, items)}}
