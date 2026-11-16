"""Private AI model platform client.

Protocol: get a token, then POST /api/domain/call/{domainCode}.
Secrets stay in environment variables and are stripped from errors.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any

_TOKEN: str | None = None
_CONTENT_LIMIT = 9999


class ModelSceneError(RuntimeError):
    def __init__(self, message: str, http_status: int | None = None, retryable: bool = False):
        super().__init__(message)
        self.http_status = http_status
        self.retryable = retryable


def clear_token_cache() -> None:
    global _TOKEN
    _TOKEN = None


def _env(name: str) -> str:
    return os.environ.get(name, "").strip()


def configured() -> bool:
    required = (
        "MODEL_BASE_URL",
        "MODEL_TOKEN_URL",
        "MODEL_DOMAIN",
        "MODEL_VERSION",
        "MODEL_APP_ID",
        "MODEL_CLIENT_KEY",
        "MODEL_CLIENT_SEC",
    )
    return all(_env(name) for name in required)


def model_name() -> str:
    return _env("MODEL_NAME") or "GLM-5.3-Flash"


def platform_label() -> str:
    return model_name()


def status() -> dict[str, Any]:
    return {
        "configured": configured(),
        "model": model_name(),
        "domain": _env("MODEL_DOMAIN"),
        "version": _env("MODEL_VERSION"),
        "name": "AI 基座平台",
    }


def _timeout_seconds() -> int:
    raw = _env("MODEL_TIMEOUT_MS") or _env("VISION_TIMEOUT_MS")
    try:
        milliseconds = int(raw) if raw else 30000
    except ValueError:
        milliseconds = 30000
    return max(5, min(120, milliseconds // 1000 or 30))


def _redact(text: str) -> str:
    for name in ("MODEL_CLIENT_SEC", "MODEL_CLIENT_KEY"):
        secret = _env(name)
        if len(secret) > 3:
            text = text.replace(secret, "***")
    if _TOKEN and len(_TOKEN) > 3:
        text = text.replace(_TOKEN, "***")
    return text[:320]


def _user_info(app_id: str) -> dict[str, Any]:
    raw = _env("MODEL_USER_INFO")
    if not raw:
        return {
            "userId": 1,
            "appId": app_id,
            "businessId": 1,
            "orgId": 1,
            "channelId": 1,
        }
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ModelSceneError("MODEL_USER_INFO 不是合法 JSON") from exc
    if not isinstance(parsed, dict):
        raise ModelSceneError("MODEL_USER_INFO 必须是 JSON 对象")
    return parsed


def _call_url() -> str:
    base = _env("MODEL_BASE_URL")
    if not base.endswith("/"):
        base += "/"
    return base + _env("MODEL_DOMAIN").lstrip("/")


def _post(url: str, body: dict[str, Any], headers: dict[str, str]) -> dict[str, Any]:
    request = urllib.request.Request(
        url,
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=_timeout_seconds()) as response:
            raw = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        detail = _redact(exc.read().decode("utf-8", errors="replace"))
        status = exc.code
        retryable = status in {401, 403, 429} or status >= 500
        raise ModelSceneError(f"HTTP {status}: {detail}", status, retryable) from exc
    except TimeoutError as exc:
        raise ModelSceneError(f"模型平台请求超时（{_timeout_seconds()}s）", None, True) from exc
    except urllib.error.URLError as exc:
        raise ModelSceneError(f"模型平台网络错误：{_redact(str(exc.reason))}", None, True) from exc
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ModelSceneError("模型平台返回的不是 JSON", None, True) from exc
    if not isinstance(payload, dict):
        raise ModelSceneError("模型平台返回的不是 JSON 对象", None, True)
    return payload


def _fetch_token() -> str:
    global _TOKEN
    payload = _post(
        _env("MODEL_TOKEN_URL"),
        {"clientKey": _env("MODEL_CLIENT_KEY"), "clientSec": _env("MODEL_CLIENT_SEC")},
        {},
    )
    token = payload.get("data", {}).get("token") if isinstance(payload.get("data"), dict) else None
    if not isinstance(token, str) or not token.strip():
        raise ModelSceneError("模型平台未返回 data.token", None, True)
    _TOKEN = token.strip()
    return _TOKEN


def _ensure_token() -> str:
    if _TOKEN:
        return _TOKEN
    return _fetch_token()


def prompt_params(system_instruction: str, user_parts: list[dict[str, Any]]) -> list[dict[str, str]]:
    texts: list[str] = []
    images: list[str] = []
    for part in user_parts:
        if part.get("type") == "text" and part.get("text"):
            texts.append(str(part["text"]))
        image = part.get("image_url") if part.get("type") == "image_url" else None
        url = image.get("url") if isinstance(image, dict) else None
        if isinstance(url, str) and url:
            images.append(url)
    article = "\n".join(piece for piece in [system_instruction, *texts] if piece).strip()
    title = next((line.strip() for line in article.splitlines() if line.strip()), "保险合同页面")
    params = [
        {"key": "title", "value": title[:80]},
        {"key": "articleContent", "value": article[:_CONTENT_LIMIT]},
        {
            "key": "articleRefineContentLength",
            "value": _env("MODEL_CONTENT_LENGTH") or "200",
        },
    ]
    image_key = os.environ.get("MODEL_IMAGE_PARAM", "pageImage")
    if image_key:
        for index, image in enumerate(images):
            key = image_key if index == 0 else f"{image_key}{index + 1}"
            params.append({"key": key, "value": image})
    return params


def _invoke(token: str, params: list[dict[str, str]]) -> str:
    app_id = _env("MODEL_APP_ID")
    domain = _env("MODEL_DOMAIN")
    payload = _post(
        _call_url(),
        {
            "domainCode": domain,
            "version": _env("MODEL_VERSION"),
            "promptParams": params,
            "userInfo": _user_info(app_id),
        },
        {"token": token, "appId": app_id},
    )
    code = payload.get("code")
    if code not in {1, "1"}:
        message = payload.get("message") or "模型平台业务失败"
        raise ModelSceneError(f"模型平台业务失败：{_redact(str(message))}", None, True)
    data = payload.get("data")
    content = data.get("content") if isinstance(data, dict) else None
    if not isinstance(content, str) or not content.strip():
        raise ModelSceneError("模型平台响应缺少 data.content", None, True)
    return content


def complete(system_instruction: str, user_parts: list[dict[str, Any]]) -> str:
    if not configured():
        raise ModelSceneError("私有化模型平台未配置")
    params = prompt_params(system_instruction, user_parts)
    token = _ensure_token()
    try:
        return _invoke(token, params)
    except ModelSceneError as first:
        if first.http_status in {401, 403}:
            clear_token_cache()
            return _invoke(_ensure_token(), params)
        if not first.retryable:
            raise
        try:
            return _invoke(_ensure_token(), params)
        except ModelSceneError as second:
            if second.http_status in {401, 403}:
                clear_token_cache()
                return _invoke(_ensure_token(), params)
            raise
