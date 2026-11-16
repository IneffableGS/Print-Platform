from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.services.auth import ensure_user


def auth_headers(client: TestClient, app) -> dict[str, str]:
    factory = sessionmaker(bind=app.state.engine)
    with factory() as session:
        ensure_user(session, "pytest", "pytest-pass")
        session.commit()
    logged = client.post(
        "/api/v1/auth/login",
        json={"username": "pytest", "password": "pytest-pass"},
    )
    assert logged.status_code == 200
    return {"Authorization": f"Bearer {logged.json()['data']['token']}"}
