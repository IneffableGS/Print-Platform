import io
import json
import urllib.error

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.services import model_scene, vision
from tests.support import auth_headers


def _configure(monkeypatch):
    monkeypatch.setenv("MODEL_BASE_URL", "http://10.0.131.90/api/domain/call")
    monkeypatch.setenv("MODEL_TOKEN_URL", "http://10.0.131.90/api/getToken")
    monkeypatch.setenv("MODEL_DOMAIN", "scene-print")
    monkeypatch.setenv("MODEL_VERSION", "1.3")
    monkeypatch.setenv("MODEL_APP_ID", "print-platform")
    monkeypatch.setenv("MODEL_CLIENT_KEY", "client-key")
    monkeypatch.setenv("MODEL_CLIENT_SEC", "client-secret")
    monkeypatch.setenv("MODEL_IMAGE_PARAM", "pageImage")
    for key in (
        "DASHSCOPE_API_KEY",
        "ZHIPU_API_KEY",
        "DOUBAO_API_KEY",
        "SILICONFLOW_API_KEY",
        "CUSTOM_VISION_BASE_URL",
        "MODEL_DOMAIN_RECOGNIZE",
        "MODEL_DOMAIN_AUDIT",
        "MODEL_DOMAIN_ONE_CLICK",
        "MODEL_ARTICLE_LIMIT",
        "MODEL_DISABLE_BUILTIN",
    ):
        monkeypatch.delenv(key, raising=False)
    model_scene.clear_token_cache()
    vision._CACHE.clear()


class _Body:
    def __init__(self, payload: dict):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return json.dumps(self.payload).encode()


def test_domain_call_refreshes_token_after_401_and_reads_fenced_json(monkeypatch):
    _configure(monkeypatch)
    calls: list[tuple[str, dict, dict]] = []
    tokens = iter(["expired-token", "fresh-token"])

    def fake_urlopen(request, timeout=0):
        body = json.loads(request.data.decode())
        headers = {key.lower(): value for key, value in request.headers.items()}
        calls.append((request.full_url, body, headers))
        if request.full_url.endswith("/getToken"):
            return _Body({"data": {"token": next(tokens)}})
        if headers.get("token") == "expired-token":
            raise urllib.error.HTTPError(
                request.full_url, 401, "auth", hdrs=None, fp=io.BytesIO(b"denied")
            )
        assert headers.get("token") == "fresh-token"
        assert headers.get("appid") == "print-platform"
        assert request.full_url.endswith("/api/domain/call/scene-print")
        assert body["domainCode"] == "scene-print"
        assert body["version"] == "1.3"
        assert body["userInfo"]["appId"] == "print-platform"
        content_param = next(item for item in body["promptParams"] if item["key"] == "articleContent")
        assert "第 3 页" in content_param["value"]
        image_param = next(item for item in body["promptParams"] if item["key"] == "pageImage")
        assert image_param["value"].startswith("data:image/jpeg;base64,")
        return _Body(
            {
                "code": 1,
                "message": "success",
                "data": {
                    "role": "ASSISTANT",
                    "content": '```json\n{"sectionName":"保险单明细","fullText":"内成亦"}\n```',
                },
            }
        )

    monkeypatch.setattr(model_scene.urllib.request, "urlopen", fake_urlopen)
    raw = model_scene.complete(
        "识别保险合同",
        [
            {"type": "text", "text": "请识别第 3 页"},
            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,QUJD"}},
        ],
    )
    assert "保险单明细" in raw
    assert calls[0][0].endswith("/getToken")
    assert calls[0][1]["clientSec"] == "client-secret"
    assert calls[0][1]["autoFlush"] is True
    assert len(calls) == 4


def test_business_failure_does_not_blind_retry(monkeypatch):
    _configure(monkeypatch)
    monkeypatch.setattr(model_scene, "_TOKEN", "cached-token")
    monkeypatch.setattr(model_scene, "_TOKEN_EXPIRES_AT", None)
    attempts = {"n": 0}

    def fake_urlopen(request, timeout=0):
        attempts["n"] += 1
        return _Body({"code": 0, "message": "scene down", "data": {}})

    monkeypatch.setattr(model_scene.urllib.request, "urlopen", fake_urlopen)
    try:
        model_scene.complete("识别", [{"type": "text", "text": "正文"}])
    except model_scene.ModelSceneError as exc:
        assert "scene down" in str(exc)
        assert "client-secret" not in str(exc)
        assert exc.retryable is False
    else:
        raise AssertionError("expected ModelSceneError")
    assert attempts["n"] == 1


def test_configured_accepts_scene_domain_without_global_domain(monkeypatch):
    for key in (
        "MODEL_BASE_URL",
        "MODEL_TOKEN_URL",
        "MODEL_DOMAIN",
        "MODEL_DOMAIN_RECOGNIZE",
        "MODEL_VERSION",
        "MODEL_APP_ID",
        "MODEL_CLIENT_KEY",
        "MODEL_CLIENT_SEC",
    ):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("MODEL_BASE_URL", "http://10.0.131.90/api/domain/call/")
    monkeypatch.setenv("MODEL_TOKEN_URL", "http://10.0.131.90/api/getToken")
    monkeypatch.setenv("MODEL_VERSION", "1.0")
    monkeypatch.setenv("MODEL_APP_ID", "print-platform")
    monkeypatch.setenv("MODEL_CLIENT_KEY", "client-key")
    monkeypatch.setenv("MODEL_CLIENT_SEC", "client-secret")
    monkeypatch.setenv("MODEL_DOMAIN_RECOGNIZE", "scene-recognize")
    model_scene.clear_token_cache()
    assert model_scene.configured() is True
    assert model_scene.scene_config("recognize")["domain"] == "scene-recognize"
    assert model_scene.scene_config("audit")["domain"] == ""


def test_empty_image_param_disables_images(monkeypatch):
    _configure(monkeypatch)
    monkeypatch.setenv("MODEL_IMAGE_PARAM", "")
    params = model_scene.prompt_params(
        "识别",
        [
            {"type": "text", "text": "正文"},
            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,QUJD"}},
        ],
        task="recognize",
    )
    assert not any(item["key"].startswith("pageImage") for item in params)


def test_clip_article_keeps_head_and_tail(monkeypatch):
    monkeypatch.delenv("MODEL_ARTICLE_LIMIT", raising=False)
    long_text = "HEAD-" + ("X" * 20000) + "-TAIL-END"
    clipped = model_scene._clip_article(long_text, limit=4000)
    assert clipped.startswith("HEAD-")
    assert clipped.endswith("-TAIL-END")
    assert "中间已截断" in clipped
    assert len(clipped) <= 4000


def test_recognize_page_uses_private_model_platform(monkeypatch):
    _configure(monkeypatch)
    monkeypatch.setenv("MODEL_NAME", "GLM-5.3-Flash")
    seen_image = {"ok": False}

    def fake_urlopen(request, timeout=0):
        if request.full_url.endswith("/getToken"):
            return _Body({"data": {"token": "platform-token"}})
        body = json.loads(request.data.decode())
        image_param = next(item for item in body["promptParams"] if item["key"] == "pageImage")
        assert image_param["value"].startswith("data:image/")
        seen_image["ok"] = True
        return _Body(
            {
                "code": 1,
                "message": "success",
                "data": {
                    "content": json.dumps(
                        {"articleRefineContent": "合同编号 2026509234063588", "refineTitle": "保险单"}
                    )
                },
            }
        )

    monkeypatch.setattr(model_scene.urllib.request, "urlopen", fake_urlopen)
    with TestClient(create_app(Settings())) as client:
        response = client.post(
            "/api/v1/pdf/recognize-page",
            headers=auth_headers(client, client.app),
            json={
                "pageNumber": 5,
                "imageBase64": "cGFnZQ==",
                "sectionHint": "保险单明细",
                "engine": "model_scene",
            },
        )
    assert response.status_code == 200
    result = response.json()["data"]["result"]
    assert seen_image["ok"] is True
    assert result["sectionName"] == "保险单"
    assert "2026509234063588" in result["fullText"]
    assert result["providerUsed"] == "AI 基座平台"
    assert result["modelUsed"] == "GLM-5.3-Flash"
    assert "client-secret" not in response.text


def test_recognize_page_fails_without_grok_fallback(monkeypatch):
    _configure(monkeypatch)
    monkeypatch.setenv("MODEL_NAME", "GLM-5.3-Flash")
    vision._CACHE.clear()

    def fake_scene(request, timeout=0):
        if request.full_url.endswith("/getToken"):
            return _Body({"data": {"token": "platform-token"}})
        return _Body({"code": 0, "message": "scene cannot see image", "data": {}})

    monkeypatch.setattr(model_scene.urllib.request, "urlopen", fake_scene)
    with TestClient(create_app(Settings())) as client:
        response = client.post(
            "/api/v1/pdf/recognize-page",
            headers=auth_headers(client, client.app),
            json={"pageNumber": 2, "imageBase64": "cGFnZQ==", "engine": "model_scene"},
        )
    assert response.status_code == 502
    assert "scene cannot see image" in response.json()["error"]["message"]


def test_compare_page_uses_ai_base_platform(monkeypatch):
    _configure(monkeypatch)
    monkeypatch.setenv("MODEL_NAME", "GLM-5.3-Flash")

    def fake_urlopen(request, timeout=0):
        if request.full_url.endswith("/getToken"):
            return _Body({"data": {"token": "platform-token"}})
        body = json.loads(request.data.decode())
        content_param = next(item for item in body["promptParams"] if item["key"] == "articleContent")
        assert "语义核对" in content_param["value"] or "第 5 页" in content_param["value"]
        assert not any(item["key"].startswith("pageImage") for item in body["promptParams"])
        return _Body(
            {
                "code": 1,
                "message": "success",
                "data": {
                    "content": json.dumps(
                        {
                            "pageNumber": 5,
                            "verdict": "CRITICAL_DIFF",
                            "summary": "新旧版关键字段不一致",
                            "keyFindings": ["保单号不同"],
                            "templateFixSuggestion": "核对 XPath",
                        },
                        ensure_ascii=False,
                    )
                },
            }
        )

    monkeypatch.setattr(model_scene.urllib.request, "urlopen", fake_urlopen)
    with TestClient(create_app(Settings())) as client:
        response = client.post(
            "/api/v1/pdf/compare-page",
            headers=auth_headers(client, client.app),
            json={
                "pageNumber": 5,
                "engine": "model_scene",
                "useAiAudit": True,
                "oldElements": {"fullText": "夏龙燕", "keyValues": []},
                "newElements": {"fullText": "内成亦", "keyValues": []},
            },
        )
    assert response.status_code == 200
    audit = response.json()["data"]["aiAudit"]
    assert audit["providerUsed"] == "AI 基座平台"
    assert audit["modelUsed"] == "GLM-5.3-Flash"
    assert audit["verdict"] == "CRITICAL_DIFF"
    assert audit["summary"] == "新旧版关键字段不一致"
    assert "client-secret" not in response.text


def test_vision_health_reports_model_platform(monkeypatch):
    _configure(monkeypatch)
    monkeypatch.setenv("MODEL_NAME", "GLM-5.3-Flash")
    monkeypatch.setenv("MODEL_DOMAIN_RECOGNIZE", "scene-recognize")
    monkeypatch.setenv("MODEL_DOMAIN_AUDIT", "scene-audit")
    monkeypatch.setenv("MODEL_DOMAIN_ONE_CLICK", "scene-one-click")
    with TestClient(create_app(Settings())) as client:
        response = client.get("/api/v1/pdf/vision-health")
    body = response.json()["data"]
    assert body["modelPlatformConfigured"] is True
    assert body["modelPlatformModel"] == "GLM-5.3-Flash"
    assert body["modelPlatformName"] == "AI 基座平台"
    assert body["visionConfigured"] is True
    assert body["recognizePrefer"] == "model_scene"
    assert body["recognizeFallback"] == "none"
    assert body["sceneButtons"]["recognize"] == "本页 AI 识别"
    assert body["sceneButtons"]["audit"] == "本页 AI 语义核对"
    assert body["sceneButtons"]["one_click"] == "一键核对"
    assert body["scenes"]["recognize"]["domain"] == "scene-recognize"
    assert body["scenes"]["audit"]["domain"] == "scene-audit"
    assert body["scenes"]["one_click"]["domain"] == "scene-one-click"
    assert "grokConfigured" not in body


def test_three_scene_domains_routed_by_button_task(monkeypatch):
    _configure(monkeypatch)
    monkeypatch.setenv("MODEL_DOMAIN_RECOGNIZE", "scene-recognize")
    monkeypatch.setenv("MODEL_DOMAIN_AUDIT", "scene-audit")
    monkeypatch.setenv("MODEL_DOMAIN_ONE_CLICK", "scene-one-click")
    monkeypatch.setenv("MODEL_VERSION_RECOGNIZE", "1.0")
    monkeypatch.setenv("MODEL_VERSION_AUDIT", "1.0")
    monkeypatch.setenv("MODEL_VERSION_ONE_CLICK", "1.0")
    seen: list[str] = []

    def fake_urlopen(request, timeout=0):
        if request.full_url.endswith("/getToken"):
            return _Body({"data": {"token": "platform-token", "ttl": 86400}})
        body = json.loads(request.data.decode())
        seen.append(body["domainCode"])
        assert body["domainCode"] in {
            "scene-recognize",
            "scene-audit",
            "scene-one-click",
        }
        task = next(p["value"] for p in body["promptParams"] if p["key"] == "taskType")
        if body["domainCode"] == "scene-recognize":
            assert task == "recognize"
            assert any(p["key"] == "pageImage" for p in body["promptParams"])
            return _Body(
                {
                    "code": 1,
                    "data": {
                        "content": json.dumps(
                            {"sectionName": "封面", "fullText": "识别结果"},
                            ensure_ascii=False,
                        )
                    },
                }
            )
        if body["domainCode"] == "scene-audit":
            assert task == "audit"
            assert not any(p["key"].startswith("pageImage") for p in body["promptParams"])
            return _Body(
                {
                    "code": 1,
                    "data": {
                        "content": json.dumps(
                            {
                                "pageNumber": 1,
                                "verdict": "CONSISTENT",
                                "summary": "一致",
                                "keyFindings": [],
                                "templateFixSuggestion": "",
                            },
                            ensure_ascii=False,
                        )
                    },
                }
            )
        assert task == "one_click"
        return _Body(
            {
                "code": 1,
                "data": {
                    "content": json.dumps(
                        {
                            "oldRecognition": {
                                "sectionName": "封面",
                                "fullText": "旧",
                            },
                            "newRecognition": {
                                "sectionName": "封面",
                                "fullText": "新",
                            },
                            "audit": {
                                "pageNumber": 1,
                                "verdict": "MINOR_DIFF",
                                "summary": "措辞差异",
                                "keyFindings": ["用词不同"],
                                "templateFixSuggestion": "",
                            },
                        },
                        ensure_ascii=False,
                    )
                },
            }
        )

    monkeypatch.setattr(model_scene.urllib.request, "urlopen", fake_urlopen)
    with TestClient(create_app(Settings())) as client:
        headers = auth_headers(client, client.app)
        r1 = client.post(
            "/api/v1/pdf/recognize-page",
            headers=headers,
            json={"pageNumber": 1, "imageBase64": "YQ==", "engine": "model_scene"},
        )
        r2 = client.post(
            "/api/v1/pdf/compare-page",
            headers=headers,
            json={
                "pageNumber": 1,
                "useAiAudit": True,
                "engine": "model_scene",
                "oldElements": {"fullText": "旧", "keyValues": []},
                "newElements": {"fullText": "新", "keyValues": []},
            },
        )
        r3 = client.post(
            "/api/v1/pdf/one-click-page",
            headers=headers,
            json={
                "pageNumber": 1,
                "oldImageBase64": "YQ==",
                "newImageBase64": "Yg==",
                "engine": "model_scene",
            },
        )
    assert r1.status_code == 200
    assert r2.status_code == 200
    assert r3.status_code == 200
    assert r3.json()["data"]["aiAudit"]["verdict"] == "MINOR_DIFF"
    assert r3.json()["data"]["sceneTask"] == "one_click"
    assert seen == ["scene-recognize", "scene-audit", "scene-one-click"]


def test_scene_is_unconfigured_without_credentials(monkeypatch):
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
    assert model_scene.configured() is False


def test_proactive_ttl_expiry_refreshes_token_before_domain_call(monkeypatch):
    _configure(monkeypatch)
    monkeypatch.setattr(model_scene, "_TOKEN", "stale-token")
    monkeypatch.setattr(model_scene, "_TOKEN_EXPIRES_AT", 10.0)
    monkeypatch.setattr(model_scene.time, "monotonic", lambda: 25.0)
    seen: list[tuple[str, str | None]] = []

    def fake_urlopen(request, timeout=0):
        headers = {key.lower(): value for key, value in request.headers.items()}
        seen.append((request.full_url, headers.get("token")))
        if request.full_url.endswith("/getToken"):
            return _Body({"data": {"token": "renewed-token", "ttl": 86400}})
        assert headers.get("token") == "renewed-token"
        return _Body({"code": 1, "message": "success", "data": {"content": "{}"}})

    monkeypatch.setattr(model_scene.urllib.request, "urlopen", fake_urlopen)
    assert model_scene.complete("识别", [{"type": "text", "text": "正文"}]) == "{}"
    assert seen[0][0].endswith("/getToken")
    assert seen[1][0].endswith("/api/domain/call/scene-print")
    assert seen[1][1] == "renewed-token"


def test_http_200_token_expired_business_code_clears_cache_and_refreshes(monkeypatch):
    _configure(monkeypatch)
    tokens = iter(["old-24h-token", "fresh-24h-token"])
    calls: list[tuple[str, str | None]] = []

    def fake_urlopen(request, timeout=0):
        headers = {key.lower(): value for key, value in request.headers.items()}
        calls.append((request.full_url, headers.get("token")))
        if request.full_url.endswith("/getToken"):
            return _Body({"data": {"token": next(tokens), "ttl": 86400}})
        if headers.get("token") == "old-24h-token":
            return _Body({"code": 0, "message": "token已过期，请重新获取", "data": {}})
        assert headers.get("token") == "fresh-24h-token"
        return _Body({"code": 1, "message": "success", "data": {"content": '{"ok":true}'}})

    monkeypatch.setattr(model_scene.urllib.request, "urlopen", fake_urlopen)
    out = model_scene.complete("识别", [{"type": "text", "text": "正文"}])
    assert out == '{"ok":true}'
    assert [u.endswith("/getToken") for u, _ in calls] == [True, False, True, False]
