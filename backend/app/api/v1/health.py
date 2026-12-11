import logging
from datetime import timezone

from apscheduler.schedulers.base import STATE_RUNNING
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

logger = logging.getLogger(__name__)
router = APIRouter()


def batch_scheduler_state(request: Request) -> dict:
    state = request.app.state
    scheduler = getattr(state, "batch_scheduler", None)
    running = scheduler is not None and scheduler.state == STATE_RUNNING
    job = scheduler.get_job("batch-daily") if running else None
    next_run = getattr(job, "next_run_time", None)
    return {
        "scheduleEnabled": getattr(state, "batch_schedule_enabled", False),
        "schedulerRunning": running and job is not None,
        "nextScheduledAt": next_run.astimezone(timezone.utc).isoformat() if next_run else None,
        "lastScheduledAt": getattr(state, "last_scheduled_at", None),
        "lastFailureCode": getattr(state, "last_batch_schedule_failure_code", None),
    }


@router.get("/health")
def health(request: Request) -> JSONResponse:
    settings = request.app.state.settings
    engine = request.app.state.engine
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        logger.error("database health check failed: %s", type(exc).__name__)
        return JSONResponse(
            status_code=503,
            content={
                "error": {
                    "code": "database_unavailable",
                    "message": "数据库不可用",
                    "details": [],
                }
            },
        )

    scheduler = batch_scheduler_state(request)
    return JSONResponse(
        status_code=200,
        content={
            "data": {
                "ok": True,
                "service": settings.service_name,
                "version": settings.service_version,
                "database": "up",
                "databaseDialect": engine.dialect.name,
                **({"batchScheduler": scheduler}
                   if scheduler["scheduleEnabled"] or scheduler["lastFailureCode"] else {}),
            }
        },
    )
