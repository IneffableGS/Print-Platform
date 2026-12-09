import logging
import mimetypes
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import Session as OrmSession, sessionmaker
from sqlalchemy.pool import StaticPool
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.v1.router import router as v1_router
from app.core.config import Settings
from app.models.audit import AuditLogRow  # noqa: F401 - register tables
from app.models.governance import IgnoreRuleRow  # noqa: F401 - register tables
from app.models.identity import SessionRow, UserRow  # noqa: F401 - register tables
from app.models.batch import (  # noqa: F401 - register tables
    BatchJobItemRow,
    BatchJobRow,
    QingcloudPdfDownloadRow,
)
from app.models.pdf_compare import PdfCompareTaskRow  # noqa: F401 - register tables
from app.models.records import Base, VerificationRecordRow  # noqa: F401 - register tables
from app.models.roadmap import RoadmapEntryRow  # noqa: F401 - register tables
from app.services.auth import ensure_bootstrap_admin
from app.services.records import ApiError
from app.services.schema_migrate import ensure_schema

logger = logging.getLogger(__name__)


def _ensure_mysql_database_exists(url: str, timeout: int = 5) -> None:
    """Best-effort auto-create target MySQL database with utf8mb4 if missing."""
    if not url.startswith("mysql"):
        return
    try:
        parsed = make_url(url)
        db_name = (parsed.database or "").strip()
        if not db_name or not db_name.replace("_", "").replace("-", "").isalnum():
            return
        server_url = parsed.set(database="information_schema")
        probe_engine = create_engine(
            server_url,
            connect_args={"connect_timeout": timeout, "charset": "utf8mb4"},
        )
        try:
            with probe_engine.begin() as conn:
                conn.execute(
                    text(
                        f"CREATE DATABASE IF NOT EXISTS `{db_name}` "
                        "DEFAULT CHARACTER SET utf8mb4 DEFAULT COLLATE utf8mb4_unicode_ci"
                    )
                )
        finally:
            probe_engine.dispose()
    except Exception:
        logger.debug("mysql database auto-create skipped", exc_info=True)


def create_engine_from_settings(settings: Settings) -> Engine:
    url = settings.database_url
    if url.startswith("sqlite"):
        db_path = url.split("sqlite+pysqlite:///", 1)[-1]
        memory = db_path == ":memory:" or "mode=memory" in db_path
        if db_path and not memory and not db_path.startswith("file:"):
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        engine_kwargs: dict = {
            "connect_args": {"check_same_thread": False, "timeout": 30},
        }
        if memory:
            # 内存库必须用 StaticPool，否则每个连接都是空库。
            engine_kwargs["poolclass"] = StaticPool
        engine = create_engine(url, **engine_kwargs)

        @event.listens_for(engine, "connect")
        def _sqlite_on_connect(dbapi_connection, _connection_record):  # noqa: ANN001
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA busy_timeout=30000")
            if not memory:
                cursor.execute("PRAGMA journal_mode=WAL")
            cursor.close()

        return engine
    if url.startswith("mysql"):
        return create_engine(
            url,
            pool_pre_ping=True,
            pool_size=max(2, int(settings.database_pool_size)),
            max_overflow=max(2, int(settings.database_max_overflow)),
            pool_recycle=max(60, int(settings.database_pool_recycle_seconds)),
            connect_args={
                "connect_timeout": settings.database_connect_timeout_seconds,
                "charset": "utf8mb4",
            },
        )
    return create_engine(
        url,
        pool_pre_ping=True,
        connect_args={"connect_timeout": settings.database_connect_timeout_seconds},
    )


def _register_static_mimetypes() -> None:
    """Ensure modern static MIME types work on minimal Linux hosts without /etc/mime.types."""
    mimetypes.add_type("application/javascript", ".mjs")
    mimetypes.add_type("application/wasm", ".wasm")
    mimetypes.add_type("font/woff2", ".woff2")
    mimetypes.add_type("font/woff", ".woff")
    mimetypes.add_type("font/ttf", ".ttf")
    mimetypes.add_type("font/otf", ".otf")
    mimetypes.add_type("text/css", ".css")


def _mount_frontend(app: FastAPI, static_dir: Path) -> None:
    _register_static_mimetypes()
    for sub in ("assets", "fonts", "pdfjs", "tesseract"):
        sub_dir = static_dir / sub
        if sub_dir.is_dir():
            app.mount(f"/{sub}", StaticFiles(directory=sub_dir), name=sub)
    index_file = static_dir / "index.html"
    if not index_file.is_file():
        return

    @app.get("/")
    async def spa_index() -> FileResponse:
        return FileResponse(index_file)

    @app.get("/{full_path:path}")
    async def spa_fallback(full_path: str) -> FileResponse:
        if full_path.startswith("api/") or full_path in {"docs", "openapi.json", "redoc"}:
            raise StarletteHTTPException(status_code=404, detail="Not Found")
        candidate = (static_dir / full_path).resolve()
        try:
            candidate.relative_to(static_dir.resolve())
        except ValueError as exc:
            raise StarletteHTTPException(status_code=404, detail="Not Found") from exc
        if candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(index_file)


def create_app(settings: Settings | None = None) -> FastAPI:
    resolved = settings or Settings()
    engine = create_engine_from_settings(resolved)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        _ensure_mysql_database_exists(
            resolved.database_url, resolved.database_connect_timeout_seconds
        )
        ensure_schema(engine)
        with OrmSession(engine) as session:
            try:
                from app.services.batch_audit import recover_interrupted_jobs
                from app.services.pdf_compare_store import recover_interrupted_compare_tasks

                recover_interrupted_jobs(session)
                recover_interrupted_compare_tasks(session)
            except Exception:
                session.rollback()
                logger.warning("batch recovery skipped", exc_info=True)
        with OrmSession(engine) as session:
            try:
                os.environ.setdefault(
                    "BOOTSTRAP_ADMIN_USERNAME", resolved.bootstrap_admin_username
                )
                os.environ.setdefault(
                    "BOOTSTRAP_ADMIN_PASSWORD", resolved.bootstrap_admin_password
                )
                ensure_bootstrap_admin(session)
                session.commit()
            except Exception:
                session.rollback()
                logger.warning("bootstrap admin skipped")
        with OrmSession(engine) as session:
            try:
                from app.services.roadmap import ensure_seed_roadmap_entries

                ensure_seed_roadmap_entries(session)
                session.commit()
            except Exception:
                session.rollback()
                logger.warning("roadmap seed skipped", exc_info=True)

        def _scheduled_run() -> None:
            from sqlalchemy.orm import sessionmaker

            from app.services.batch_runner import run_batch
            from app.services.oracle_client import build_oracle_provider
            from app.services.pub_email_client import build_pub_email_provider
            from app.services.s3_client import build_s3_storage
            from app.services.workbench_settings import ensure_settings

            storage = getattr(_app.state, "s3_storage", None) or build_s3_storage(resolved)
            oracle_provider = getattr(_app.state, "oracle_provider", None) or build_oracle_provider(resolved)
            pub_email_provider = getattr(_app.state, "pub_email_provider", None) or build_pub_email_provider(
                resolved, engine=engine
            )
            factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
            if not storage.configured():
                logger.warning("scheduled batch skipped: S3 not configured")
                try:
                    from app.services.alert_notify import notify_schedule_trigger_failed

                    with factory() as session:
                        notify_schedule_trigger_failed(
                            session, resolved, "青云对象存储未配置，定时批量未能启动"
                        )
                except Exception:
                    logger.warning("schedule failure alert skipped", exc_info=True)
                return
            pipeline_mode = (
                str(getattr(resolved, "batch_pipeline_mode", "qingcloud_mysql") or "qingcloud_mysql")
                .strip()
                .lower()
            )
            if pipeline_mode == "qingcloud_mysql" and (
                not pub_email_provider.configured() or not pub_email_provider.driver_available()
            ):
                logger.warning("scheduled batch skipped: MySQL pub_email_send not configured or driver missing")
                try:
                    from app.services.alert_notify import notify_schedule_trigger_failed

                    with factory() as session:
                        notify_schedule_trigger_failed(
                            session,
                            resolved,
                            "MySQL pub_email_send 数据源未配置完整或缺少 pymysql 驱动，定时批量未能启动",
                        )
                except Exception:
                    logger.warning("schedule failure alert skipped", exc_info=True)
                return
            if pipeline_mode == "qingcloud_oracle" and (
                not oracle_provider.configured() or not oracle_provider.driver_available()
            ):
                logger.warning("scheduled batch skipped: Oracle not configured or driver missing")
                try:
                    from app.services.alert_notify import notify_schedule_trigger_failed

                    with factory() as session:
                        notify_schedule_trigger_failed(
                            session, resolved, "Oracle 数据库未配置完整或缺少驱动，定时批量未能启动"
                        )
                except Exception:
                    logger.warning("schedule failure alert skipped", exc_info=True)
                return
            with factory() as session:
                try:
                    stored = ensure_settings(session, resolved)
                    prefix = stored.scan_prefix or None
                    job = run_batch(
                        session,
                        storage,
                        resolved,
                        trigger="SCHEDULE",
                        prefix=prefix,
                        session_factory=factory,
                        actor="scheduler",
                        oracle_provider=oracle_provider,
                        pub_email_provider=pub_email_provider,
                    )
                    _app.state.last_job_id = job.id
                except ApiError as api_exc:
                    if api_exc.code == "batch_already_running":
                        logger.info("scheduled batch skipped: %s", api_exc.message)
                        try:
                            session.rollback()
                        except Exception:
                            pass
                        return
                    logger.warning("scheduled batch failed: %s", api_exc.message)
                    try:
                        session.rollback()
                    except Exception:
                        pass
                    try:
                        from app.services.alert_notify import notify_schedule_trigger_failed

                        notify_schedule_trigger_failed(
                            session, resolved, f"定时批量执行异常：{api_exc.message}"[:500]
                        )
                    except Exception:
                        logger.warning("schedule failure alert skipped", exc_info=True)
                except Exception as exc:
                    logger.warning("scheduled batch failed: %s", exc, exc_info=True)
                    try:
                        session.rollback()
                    except Exception:
                        pass
                    try:
                        from app.services.alert_notify import notify_schedule_trigger_failed

                        notify_schedule_trigger_failed(
                            session, resolved, f"定时批量执行异常：{exc}"[:500]
                        )
                    except Exception:
                        logger.warning("schedule failure alert skipped", exc_info=True)

        def _apply_schedule(
            enabled: bool,
            cron: str,
            interval_minutes: int | None = None,
            schedule_time: str | None = None,
        ) -> None:
            from app.services.batch_scheduler import apply_schedule

            apply_schedule(
                _app,
                enabled,
                cron,
                resolved.batch_timezone,
                _scheduled_run,
                schedule_time=schedule_time,
                interval_minutes=interval_minutes,
            )

        _app.state.apply_workbench_schedule = _apply_schedule

        def _scheduled_cleanup() -> None:
            from sqlalchemy.orm import sessionmaker

            from app.services.audit_logs import record_audit_log
            from app.services.file_cleanup import cleanup_expired_local_files
            from app.services.workbench_settings import ensure_settings

            factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
            with factory() as session:
                stored = ensure_settings(session, resolved)
                days = int(getattr(stored, "file_retention_days", 7) or 0)
                if days <= 0:
                    return
                result = cleanup_expired_local_files(resolved, retention_days=days)
                _app.state.last_cleanup_result = result
                if result["deletedFiles"] > 0 or result["deletedDirs"] > 0:
                    record_audit_log(
                        session,
                        operator="scheduler",
                        action="CLEANUP_FILES",
                        target_type="system_files",
                        target_id=f"{days}d",
                        detail={
                            "retentionDays": days,
                            "deletedFiles": result["deletedFiles"],
                            "deletedDirs": result["deletedDirs"],
                            "freedBytes": result["freedBytes"],
                        },
                    )
                    session.commit()

        def _apply_cleanup_schedule(retention_days: int) -> None:
            from app.services.batch_scheduler import apply_cleanup_schedule

            apply_cleanup_schedule(
                _app,
                int(retention_days),
                resolved.batch_timezone,
                _scheduled_cleanup,
            )

        _app.state.apply_cleanup_schedule = _apply_cleanup_schedule
        _app.state.last_cleanup_result = None
        try:
            from app.services.workbench_settings import ensure_settings, time_to_cron

            with OrmSession(engine) as session:
                stored = ensure_settings(session, resolved)
                session.commit()
                enabled = bool(stored.schedule_enabled)
                sched_time = stored.schedule_time
                cron = time_to_cron(sched_time)
                interval_minutes = int(getattr(stored, "schedule_interval_minutes", 60) or 60)
                retention_days = int(getattr(stored, "file_retention_days", 7) or 0)
            _apply_schedule(enabled, cron, interval_minutes, sched_time)
            _apply_cleanup_schedule(retention_days)
        except Exception:
            logger.warning("batch scheduler not started", exc_info=True)

        try:
            from app.services.pdf_compare_store import prewarm_compare_worker_async

            prewarm_compare_worker_async(resolved)
        except Exception:
            logger.debug("compare worker prewarm skipped", exc_info=True)

        yield

        try:
            from app.services.batch_scheduler import stop_cleanup_scheduler, stop_scheduler

            stop_cleanup_scheduler(_app)
            stop_scheduler(_app)
        except Exception:
            pass
        try:
            from app.services.pdf_compare_store import shutdown_compare_workers

            shutdown_compare_workers()
        except Exception:
            pass
        engine.dispose()

    app = FastAPI(
        title="瑞智核芯 · 通用文档比对工作台 API",
        version=resolved.service_version,
        docs_url="/docs",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )
    app.state.settings = resolved
    app.state.engine = engine
    # 供 API / 测试通过 app.state.session_factory 获取会话（3cd9a4e 测试与后续路由依赖此属性）
    app.state.session_factory = sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://127.0.0.1:3000",
            "http://localhost:3000",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(v1_router, prefix="/api/v1")

    @app.exception_handler(ApiError)
    async def api_error(_request: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": exc.code,
                    "message": exc.message,
                    "details": exc.details,
                }
            },
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": "http_error",
                    "message": str(exc.detail),
                    "details": [],
                }
            },
        )

    @app.exception_handler(Exception)
    async def unhandled_error(_request: Request, exc: Exception) -> JSONResponse:
        logger.error("unhandled error: %s", type(exc).__name__)
        return JSONResponse(
            status_code=500,
            content={
                "error": {
                    "code": "internal_error",
                    "message": "服务内部错误",
                    "details": [],
                }
            },
        )

    static_dir = Path(resolved.static_dir)
    if static_dir.is_dir() and (static_dir / "index.html").is_file():
        _mount_frontend(app, static_dir)

    return app


app = create_app()
