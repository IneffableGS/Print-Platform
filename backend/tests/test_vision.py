from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.services import vision
from tests.support import auth_headers


def test_recognize_page_returns_503_when_no_provider_is_configured(monkeypatch):
    for key in (
        "DASHSCOPE_API_KEY",
        "ZHIPU_API_KEY",
        "DOUBAO_API_KEY",
        "SILICONFLOW_API_KEY",
        "CUSTOM_VISION_BASE_URL",
        "MODEL_BASE_URL",
        "MODEL_TOKEN_URL",
        "MODEL_DOMAIN",
        "MODEL_VERSION",
        "MODEL_APP_ID",
        "MODEL_CLIENT_KEY",
        "MODEL_CLIENT_SEC",
    ):
        monkeypatch.delenv(key, raising=False)
    vision._CACHE.clear()
    with TestClient(create_app(Settings())) as client:
        response = client.post(
            "/api/v1/pdf/recognize-page",
            headers=auth_headers(client, client.app),
            json={"pageNumber": 35, "imageBase64": "ZmFrZQ=="},
        )
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "vision_unavailable"
    assert "DASHSCOPE_API_KEY" not in response.text or "请至少配置" in response.json()["error"]["message"]


def test_public_cloud_keys_do_not_call_external_models(monkeypatch):
    monkeypatch.setenv("MODEL_DISABLE_BUILTIN", "1")
    monkeypatch.setenv("DASHSCOPE_API_KEY", "dash-test")
    monkeypatch.setenv("ZHIPU_API_KEY", "zhipu-test")
    monkeypatch.setenv("DOUBAO_API_KEY", "doubao-test")
    monkeypatch.setenv("SILICONFLOW_API_KEY", "silicon-test")
    monkeypatch.setenv("CUSTOM_VISION_BASE_URL", "http://127.0.0.1:9/v1")
    for key in (
        "MODEL_BASE_URL",
        "MODEL_TOKEN_URL",
        "MODEL_DOMAIN",
        "MODEL_VERSION",
        "MODEL_APP_ID",
        "MODEL_CLIENT_KEY",
        "MODEL_CLIENT_SEC",
    ):
        monkeypatch.delenv(key, raising=False)
    vision._CACHE.clear()

    def fail_if_called(*_args, **_kwargs):
        raise AssertionError("不应访问外部大模型")

    monkeypatch.setattr("urllib.request.urlopen", fail_if_called)
    with TestClient(create_app(Settings())) as client:
        response = client.post(
            "/api/v1/pdf/recognize-page",
            headers=auth_headers(client, client.app),
            json={"pageNumber": 35, "imageBase64": "ZmFrZS1mYWlsb3Zlcg=="},
        )
    assert response.status_code == 503
    assert "外部大模型" in response.json()["error"]["message"]
