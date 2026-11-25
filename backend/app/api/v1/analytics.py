from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_session
from app.services.analytics import build_analytics_overview

router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.get("/overview")
def read_analytics_overview(
    days: int | None = Query(default=None, ge=1, le=3650),
    dedup_by_contract: bool = Query(default=True),
    session: Session = Depends(get_session),
) -> dict:
    payload = build_analytics_overview(
        session,
        days=days,
        dedup_by_contract=dedup_by_contract,
    )
    return {
        "data": payload,
        **payload,
    }
