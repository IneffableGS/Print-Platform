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


def start_scheduler(app: FastAPI, settings: Settings, run_callable: Callable[[], None]):
    if not settings.batch_schedule_enabled:
        logger.info("batch scheduler disabled")
        return None
    from apscheduler.schedulers.background import BackgroundScheduler

    try:
        from zoneinfo import ZoneInfo

        tz = ZoneInfo(settings.batch_timezone)
    except Exception:
        tz = None
    scheduler = BackgroundScheduler(timezone=tz)
    trigger = parse_cron(settings.batch_cron)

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
    logger.info("batch scheduler started cron=%s tz=%s", settings.batch_cron, settings.batch_timezone)
    return scheduler


def stop_scheduler(app: FastAPI) -> None:
    scheduler = getattr(app.state, "batch_scheduler", None)
    if scheduler is not None:
        scheduler.shutdown(wait=False)
        app.state.batch_scheduler = None
