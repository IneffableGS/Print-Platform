import secrets
import urllib.parse
from collections.abc import Iterator

from fastapi import Request
from sqlalchemy.orm import Session, sessionmaker

from app.services.records import ApiError


def get_session(request: Request) -> Iterator[Session]:
    factory = sessionmaker(bind=request.app.state.engine, expire_on_commit=False)
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_operator(request: Request, fallback: str = "") -> str:
    raw = request.headers.get("X-Operator-Name", "").strip()
    if raw:
        try:
            decoded = urllib.parse.unquote(raw).strip()
        except Exception:
            decoded = raw
        if decoded:
            return decoded[:200]
    cleaned = (fallback or "").strip()
    return cleaned[:200] if cleaned else "未署名复核人"


def require_admin_access(request: Request) -> None:
    settings = request.app.state.settings
    expected = (getattr(settings, "admin_access_token", "") or "").strip()
    if not expected:
        return
    provided = request.headers.get("X-Admin-Token", "").strip()
    if not provided:
        auth_header = request.headers.get("Authorization", "").strip()
        if auth_header.lower().startswith("bearer "):
            provided = auth_header[7:].strip()
    if not provided or not secrets.compare_digest(provided, expected):
        raise ApiError(
            401,
            "admin_token_required",
            "已开启访问口令校验，请在右上角身份设置中输入有效口令",
        )
