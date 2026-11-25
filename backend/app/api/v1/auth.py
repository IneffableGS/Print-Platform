from fastapi import APIRouter, Body, Depends, Request, Response
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.api.deps import get_session
from app.models.identity import SessionRow, UserRow
from app.services.auth import login, require_user
from app.services.records import ApiError

router = APIRouter(prefix="/auth")
sessions_router = APIRouter(prefix="/sessions")


@router.post("/login")
def post_login(body: dict = Body(...), session: Session = Depends(get_session)) -> dict:
    username = body.get("username")
    password = body.get("password")
    if not isinstance(username, str) or not isinstance(password, str) or not username.strip() or not password:
        raise ApiError(400, "validation_error", "请填写用户名和密码")
    return {"data": login(session, username.strip(), password)}


@router.get("/me")
def read_me(user: UserRow = Depends(require_user)) -> dict:
    return {"data": {"username": user.username, "role": user.role}}


@sessions_router.post("", status_code=201)
def create_session(body: dict = Body(...), session: Session = Depends(get_session)) -> dict:
    return post_login(body, session)


@sessions_router.get("/current")
def read_current_session(user: UserRow = Depends(require_user)) -> dict:
    return read_me(user)


@sessions_router.delete("/current", status_code=204)
def delete_current_session(request: Request, session: Session = Depends(get_session)) -> Response:
    header = request.headers.get("authorization", "")
    token = header.removeprefix("Bearer ").strip() if header.startswith("Bearer ") else ""
    if token:
        session.execute(delete(SessionRow).where(SessionRow.token == token))
    return Response(status_code=204)
