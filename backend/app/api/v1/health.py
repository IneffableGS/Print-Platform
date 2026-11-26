import logging

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

logger = logging.getLogger(__name__)
router = APIRouter()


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

    return JSONResponse(
        status_code=200,
        content={
            "data": {
                "ok": True,
                "service": settings.service_name,
                "version": settings.service_version,
                "database": "up",
                "databaseDialect": engine.dialect.name,
            }
        },
    )
