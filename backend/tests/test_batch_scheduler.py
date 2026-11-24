from app.services.batch_scheduler import parse_cron, start_scheduler
from app.core.config import Settings
from fastapi import FastAPI


def test_parse_cron_default():
    trigger = parse_cron("0 8 * * *")
    assert trigger is not None


def test_scheduler_not_started_when_disabled():
    app = FastAPI()
    settings = Settings(batch_schedule_enabled=False)
    result = start_scheduler(app, settings, lambda: None)
    assert result is None
