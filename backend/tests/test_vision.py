import io
import json
import urllib.error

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


def test_recognize_page_fails_over_after_http_429(monkeypatch):
    monkeypatch.setenv("DASHSCOPE_API_KEY", "dash-test")
    monkeypatch.setenv("ZHIPU_API_KEY", "zhipu-test")
    monkeypatch.delenv("DOUBAO_API_KEY", raising=False)
    monkeypatch.delenv("SILICONFLOW_API_KEY", raising=False)
    monkeypatch.delenv("CUSTOM_VISION_BASE_URL", raising=False)
    for key in (
        "MODEL_BASE_URL",
        "MODEL_TOKEN_URL",
        "MODEL_DOMAIN",
        "MODEL_CLIENT_KEY",
        "MODEL_CLIENT_SEC",
    ):
        monkeypatch.delenv(key, raising=False)
    vision._CACHE.clear()
    seen: list[str] = []

    class _Body:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self):
            return json.dumps(
                {
                    "choices": [
                        {
                            "message": {
                                "content": json.dumps(
                                    {"sectionName": "客户服务指南", "fullText": "95535"}
                                )
                            }
                        }
                    ]
                }
            ).encode()

    def fake_urlopen(request, timeout=0):
        payload = json.loads(request.data.decode())
        seen.append(payload["model"])
        if payload["model"] == "qwen-vl-max":
            raise urllib.error.HTTPError(
                request.full_url,
                429,
                "rate",
                hdrs=None,
                fp=io.BytesIO(b"limited"),
            )
        return _Body()

    monkeypatch.setattr(vision.urllib.request, "urlopen", fake_urlopen)
    with TestClient(create_app(Settings())) as client:
        response = client.post(
            "/api/v1/pdf/recognize-page",
            headers=auth_headers(client, client.app),
            json={"pageNumber": 35, "imageBase64": "ZmFrZS1mYWlsb3Zlcg=="},
        )
    assert response.status_code == 200
    result = response.json()["data"]["result"]
    assert result["sectionName"] == "客户服务指南"
    assert seen[0] == "qwen-vl-max"
    assert "qwen2.5-vl-7b-instruct" in seen
    assert result["modelUsed"] == "qwen2.5-vl-7b-instruct"
