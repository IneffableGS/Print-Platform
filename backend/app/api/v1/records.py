from fastapi import APIRouter, Body, Depends, Query
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.api.deps import get_session
from app.models.identity import UserRow
from app.services.auth import require_user
from app.services.records import (
    ApiError,
    assert_record_id,
    create_record,
    delete_record,
    get_record,
    list_records,
    normalize_create,
    normalize_patch,
    update_record,
)

router = APIRouter(prefix="/verification-records")


@router.get("")
def list_verification_records(
    verdict: str | None = None,
    q: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_session),
    _user: UserRow = Depends(require_user),
) -> dict:
    records, total = list_records(session, verdict=verdict, query=q, limit=limit, offset=offset)
    return {"data": {"records": records, "total": total}}


@router.get("/{record_id}")
def read_verification_record(
    record_id: str,
    session: Session = Depends(get_session),
    _user: UserRow = Depends(require_user),
) -> dict:
    assert_record_id(record_id)
    record = get_record(session, record_id)
    if record is None:
        raise ApiError(404, "not_found", "未找到指定验证记录")
    return {"data": {"record": record}}


@router.post("", status_code=201)
def post_verification_record(
    request_body: dict = Body(...),
    session: Session = Depends(get_session),
    _user: UserRow = Depends(require_user),
) -> JSONResponse:
    record = create_record(session, normalize_create(request_body))
    return JSONResponse(status_code=201, content={"data": {"record": record}})


@router.patch("/{record_id}")
def patch_verification_record(
    record_id: str,
    request_body: dict = Body(...),
    session: Session = Depends(get_session),
    _user: UserRow = Depends(require_user),
) -> dict:
    assert_record_id(record_id)
    record = update_record(session, record_id, normalize_patch(request_body))
    if record is None:
        raise ApiError(404, "not_found", "未找到指定验证记录")
    return {"data": {"record": record}}


@router.delete("/{record_id}")
def remove_verification_record(
    record_id: str,
    session: Session = Depends(get_session),
    _user: UserRow = Depends(require_user),
) -> dict:
    assert_record_id(record_id)
    if not delete_record(session, record_id):
        raise ApiError(404, "not_found", "未找到指定验证记录")
    return {"data": {"deleted": True}}
