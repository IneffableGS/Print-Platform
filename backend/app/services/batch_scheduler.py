from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Callable

from fastapi import FastAPI

from app.core.config import Settings

logger = logging.getLogger(__name__)


def parse_cron(cron: str):
    from apscheduler.triggers.cron import CronTrigger

    parts = cron.split()
    if len(parts) != 5:
        raise ValueError(f"invalid cron (need 5 fields): {cron}")
    minute, hour, day, month, day_of_week = parts
    return CronTrigger(
        minute=minute,
        hour=hour,
        day=day,
        month=month,
        day_of_week=day_of_week,
    )


def apply_schedule(
    app: FastAPI,
    enabled: bool,
    cron: str,
    timezone_name: str,
    run_callable: Callable[[], None],
):
    stop_scheduler(app)
    if not enabled:
        logger.info("batch scheduler disabled")
        return None
    return _start(app, cron, timezone_name, run_callable)


def start_scheduler(app: FastAPI, settings: Settings, run_callable: Callable[[], None]):
    return apply_schedule(
        app,
        bool(settings.batch_schedule_enabled),
        settings.batch_cron,
        settings.batch_timezone,
        run_callable,
    )


def _start(app: FastAPI, cron: str, timezone_name: str, run_callable: Callable[[], None]):
    from apscheduler.schedulers.background import BackgroundScheduler

    try:
        from zoneinfo import ZoneInfo

        tz = ZoneInfo(timezone_name)
    except Exception:
        tz = None
    scheduler = BackgroundScheduler(timezone=tz)
    trigger = parse_cron(cron)

    def _wrapped() -> None:
        app.state.last_scheduled_at = (
            datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        )
        try:
            run_callable()
        except Exception:
            logger.exception("scheduled batch run failed")

    scheduler.add_job(_wrapped, trigger=trigger, id="batch-daily", replace_existing=True)
    scheduler.start()
    app.state.batch_scheduler = scheduler
    logger.info("batch scheduler started cron=%s tz=%s", cron, timezone_name)
    return scheduler


def stop_scheduler(app: FastAPI) -> None:
    scheduler = getattr(app.state, "batch_scheduler", None)
    if scheduler is not None:
        scheduler.shutdown(wait=False)
        app.state.batch_scheduler = None


def apply_cleanup_schedule(
    app: FastAPI,
    retention_days: int,
    timezone_name: str,
    cleanup_callable: Callable[[], None],
    *,
    cron: str = "30 3 * * *",
):
    stop_cleanup_scheduler(app)
    if int(retention_days) <= 0:
        logger.info("ttl file cleanup scheduler disabled (retention_days=%s)", retention_days)
        return None
    try:
        from apscheduler.schedulers.background import BackgroundScheduler
    except ImportError:
        import threading
        import time

        stop_event = threading.Event()

        def _fallback_loop() -> None:
            while not stop_event.wait(timeout=86400.0):
                try:
                    cleanup_callable()
                except Exception:
                    logger.exception("scheduled ttl cleanup failed")

        thread = threading.Thread(
            target=_fallback_loop,
            name="ttl-cleanup-fallback",
            daemon=True,
        )
        thread.start()
        app.state.cleanup_scheduler_stop = stop_event
        logger.info("ttl file cleanup fallback loop started retention_days=%s", retention_days)
        return thread

    try:
        from zoneinfo import ZoneInfo

        tz = ZoneInfo(timezone_name)
    except Exception:
        tz = None
    scheduler = BackgroundScheduler(timezone=tz)
    trigger = parse_cron(cron)

    def _wrapped_cleanup() -> None:
        try:
            cleanup_callable()
        except Exception:
            logger.exception("scheduled ttl cleanup failed")

    scheduler.add_job(_wrapped_cleanup, trigger=trigger, id="ttl-cleanup-daily", replace_existing=True)
    scheduler.start()
    app.state.cleanup_scheduler = scheduler
    logger.info(
        "ttl file cleanup scheduler started retention_days=%s cron=%s tz=%s",
        retention_days,
        cron,
        timezone_name,
    )
    return scheduler


def stop_cleanup_scheduler(app: FastAPI) -> None:
    stop_event = getattr(app.state, "cleanup_scheduler_stop", None)
    if stop_event is not None:
        stop_event.set()
        app.state.cleanup_scheduler_stop = None
    scheduler = getattr(app.state, "cleanup_scheduler", None)
    if scheduler is not None:
        scheduler.shutdown(wait=False)
        app.state.cleanup_scheduler = None
