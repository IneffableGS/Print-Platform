from fastapi import APIRouter, Body, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_session
from app.models.identity import UserRow
from app.services.auth import login, require_user
from app.services.records import ApiError

router = APIRouter(prefix="/auth")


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
