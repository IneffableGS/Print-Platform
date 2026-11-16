import hashlib
import os
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_session
from app.models.identity import SessionRow, UserRow
from app.services.records import ApiError

_ITERATIONS = 120_000


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("ascii"), _ITERATIONS).hex()
    return f"{salt}${digest}"


def verify_password(password: str, stored: str) -> bool:
    salt, _, digest = stored.partition("$")
    if not salt or not digest:
        return False
    check = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("ascii"), _ITERATIONS).hex()
    return secrets.compare_digest(check, digest)


def ensure_user(session: Session, username: str, password: str) -> None:
    existing = session.scalar(select(UserRow).where(UserRow.username == username))
    if existing:
        return
    session.add(UserRow(username=username, password_hash=hash_password(password), role="reviewer"))
    session.flush()


def ensure_bootstrap_admin(session: Session) -> None:
    username = os.environ.get("BOOTSTRAP_ADMIN_USERNAME", "").strip()
    password = os.environ.get("BOOTSTRAP_ADMIN_PASSWORD", "")
    if not username or not password:
        return
    ensure_user(session, username, password)


def login(session: Session, username: str, password: str) -> dict:
    user = session.scalar(select(UserRow).where(UserRow.username == username))
    if user is None or not verify_password(password, user.password_hash):
        raise ApiError(401, "unauthenticated", "用户名或密码不正确")
    token = secrets.token_urlsafe(32)
    session.add(
        SessionRow(
            token=token,
            user_id=user.id,
            expires_at=datetime.now(timezone.utc) + timedelta(hours=12),
        )
    )
    session.flush()
    return {"token": token, "username": user.username, "role": user.role}


def require_user(request: Request, session: Session = Depends(get_session)) -> UserRow:
    header = request.headers.get("authorization", "")
    token = header.removeprefix("Bearer ").strip() if header.startswith("Bearer ") else ""
    if not token:
        raise ApiError(401, "unauthenticated", "请先登录")
    row = session.scalar(
        select(SessionRow).where(
            SessionRow.token == token,
            SessionRow.expires_at > datetime.now(timezone.utc),
        )
    )
    if row is None:
        raise ApiError(401, "unauthenticated", "请先登录")
    user = session.get(UserRow, row.user_id)
    if user is None:
        raise ApiError(401, "unauthenticated", "请先登录")
    return user
