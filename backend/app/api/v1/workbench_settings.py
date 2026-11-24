from fastapi import APIRouter, Body, Depends, Request
from sqlalchemy.orm import Session

from app.api.deps import get_session
from app.core.config import Settings
from app.services.alert_notify import send_test_email
from app.services.workbench_settings import public_settings, time_to_cron, update_settings

router = APIRouter(prefix="/workbench-settings")


def _settings(request: Request) -> Settings:
    return request.app.state.settings


@router.get("")
def read_workbench_settings(
    request: Request,
    session: Session = Depends(get_session),
) -> dict:
    return {"data": {"settings": public_settings(session, _settings(request))}}


@router.put("")
def write_workbench_settings(
    request: Request,
    session: Session = Depends(get_session),
    body: dict = Body(...),
) -> dict:
    row = update_settings(session, _settings(request), body if isinstance(body, dict) else {})
    session.commit()
    apply = getattr(request.app.state, "apply_workbench_schedule", None)
    if callable(apply):
        apply(bool(row.schedule_enabled), time_to_cron(row.schedule_time))
    return {"data": {"settings": public_settings(session, _settings(request))}}


@router.post("/test-email")
def test_workbench_alert_email(
    request: Request,
    session: Session = Depends(get_session),
) -> dict:
    result = send_test_email(session, _settings(request))
    session.commit()
    return {"data": result}
