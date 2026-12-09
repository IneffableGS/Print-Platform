"""Private AI model platform client (瑞博士场景接口).

Protocol per handbook:
1) POST getToken with clientKey / clientSec / autoFlush
2) POST /api/domain/call/{domainCode} with token + appId headers

Workbench AI uses two scenes only:
- recognize  → 页图结构化识别
- audit      → 纯文本裁定（页级核对 / 终验 / 可选措辞复核）

「本页核对」「全部页核对」由本系统编排 recognize + audit，不再单独建合包场景。
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
import urllib.error
import urllib.request
from typing import Any, Literal

SceneTask = Literal["recognize", "audit"]

logger = logging.getLogger(__name__)

_TOKEN: str | None = None
_TOKEN_EXPIRES_AT: float | None = None
_TOKEN_LOCK = threading.Lock()
_DEFAULT_TOKEN_TTL_SECONDS = 86400
# 平台侧历史默认约 9999；可用 MODEL_ARTICLE_LIMIT 提高（建议 12000–32000）
_DEFAULT_CONTENT_LIMIT = 16000
_MIN_CONTENT_LIMIT = 4000
_MAX_CONTENT_LIMIT = 48000

_TASK_ENV = {
    "recognize": ("MODEL_DOMAIN_RECOGNIZE", "MODEL_VERSION_RECOGNIZE"),
    "audit": ("MODEL_DOMAIN_AUDIT", "MODEL_VERSION_AUDIT"),
}

_TASK_LABEL = {
    "recognize": "页图识别",
    "audit": "文本裁定",
}


class ModelSceneError(RuntimeError):
    def __init__(
        self,
        message: str,
        http_status: int | None = None,
        retryable: bool = False,
        auth_expired: bool = False,
    ):
        super().__init__(message)
        self.http_status = http_status
        self.retryable = retryable
        self.auth_expired = auth_expired or http_status in {401, 403}


def clear_token_cache() -> None:
    global _TOKEN, _TOKEN_EXPIRES_AT
    with _TOKEN_LOCK:
        _TOKEN = None
        _TOKEN_EXPIRES_AT = None


def _invalidate_token(failed_token: str) -> None:
    """Only invalidate the cached token if another thread has not already refreshed it."""
    global _TOKEN, _TOKEN_EXPIRES_AT
    with _TOKEN_LOCK:
        if _TOKEN == failed_token:
            _TOKEN = None
            _TOKEN_EXPIRES_AT = None


# 仅保留非敏感默认参数。内网基座地址与凭证必须通过环境变量 / .env 注入，禁止硬编码在源码中。
_BUILTIN = {
    "MODEL_VERSION": "1.0",
    "MODEL_NAME": "GLM-5.3-Flash",
    "MODEL_IMAGE_PARAM": "pageImage",
}


def _raw_env(name: str) -> str:
    return os.environ.get(name, "").strip()


def builtin_disabled() -> bool:
    return _raw_env("MODEL_DISABLE_BUILTIN").lower() in {"1", "true", "yes"}


def _env(name: str) -> str:
    value = _raw_env(name)
    if value:
        return value
    if builtin_disabled():
        return ""
    return _BUILTIN.get(name, "")


def _has_any_domain() -> bool:
    if _env("MODEL_DOMAIN"):
        return True
    return any(_env(domain_key) for domain_key, _version_key in _TASK_ENV.values())


def configured() -> bool:
    """凭证与入口齐全，且至少一个场景 domain（总 DOMAIN 或分场景 DOMAIN_*）已配置。"""
    required = (
        "MODEL_BASE_URL",
        "MODEL_TOKEN_URL",
        "MODEL_VERSION",
        "MODEL_APP_ID",
        "MODEL_CLIENT_KEY",
        "MODEL_CLIENT_SEC",
    )
    return all(_env(name) for name in required) and _has_any_domain()


def _content_limit() -> int:
    raw = _raw_env("MODEL_ARTICLE_LIMIT")
    if not raw:
        return _DEFAULT_CONTENT_LIMIT
    try:
        value = int(raw)
    except ValueError:
        return _DEFAULT_CONTENT_LIMIT
    return max(_MIN_CONTENT_LIMIT, min(_MAX_CONTENT_LIMIT, value))


def _clip_article(article: str, limit: int | None = None) -> str:
    """截断过长正文：保留头部指令与尾部上下文，避免静默砍掉 JSON 尾部关键字段。"""
    cap = limit if limit is not None else _content_limit()
    if len(article) <= cap:
        return article
    marker = "\n\n【注意：上下文过长，中间已截断】\n\n"
    budget = max(64, cap - len(marker))
    head = int(budget * 0.72)
    tail = budget - head
    clipped = article[:head] + marker + article[-tail:]
    logger.warning(
        "articleContent truncated from %s to %s chars (limit=%s)",
        len(article),
        len(clipped),
        cap,
    )
    return clipped


def _image_param_key() -> str | None:
    """Return image promptParams key. Explicit empty MODEL_IMAGE_PARAM disables images."""
    if "MODEL_IMAGE_PARAM" in os.environ:
        value = os.environ.get("MODEL_IMAGE_PARAM", "").strip()
        return value or None
    if builtin_disabled():
        return None
    return _BUILTIN.get("MODEL_IMAGE_PARAM") or "pageImage"


def model_name() -> str:
    return _env("MODEL_NAME") or "GLM-5.3-Flash"


def platform_label() -> str:
    return model_name()


def scene_config(task: SceneTask) -> dict[str, str]:
    domain_key, version_key = _TASK_ENV[task]
    domain = _env(domain_key) or _env("MODEL_DOMAIN")
    version = _env(version_key) or _env("MODEL_VERSION")
    return {
        "task": task,
        "label": _TASK_LABEL[task],
        "domain": domain,
        "version": version,
        "domainEnv": domain_key if _env(domain_key) else "MODEL_DOMAIN",
        "versionEnv": version_key if _env(version_key) else "MODEL_VERSION",
    }


def status() -> dict[str, Any]:
    scenes = {task: scene_config(task) for task in ("recognize", "audit")}
    return {
        "configured": configured(),
        "model": model_name(),
        "domain": _env("MODEL_DOMAIN"),
        "version": _env("MODEL_VERSION"),
        "name": "AI 基座平台",
        "scenes": scenes,
    }


def _timeout_seconds() -> int:
    """MODEL_TIMEOUT_MS / VISION_TIMEOUT_MS：毫秒；过小值按最小值 5s，避免误写成 500 变成 0s。"""
    raw = _raw_env("MODEL_TIMEOUT_MS") or _raw_env("VISION_TIMEOUT_MS")
    try:
        milliseconds = int(raw) if raw else 30000
    except ValueError:
        milliseconds = 30000
    if milliseconds < 1000:
        # 兼容误把「秒」写进 *_MS：小于 1000 时按秒解释
        seconds = max(5, min(120, milliseconds if milliseconds > 0 else 30))
        return seconds
    return max(5, min(120, milliseconds // 1000))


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


def _call_url(domain: str) -> str:
    base = _env("MODEL_BASE_URL")
    if not base.endswith("/"):
        base += "/"
    return base + domain.lstrip("/")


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


def _compute_expires_at(data: dict[str, Any]) -> float:
    """Compute monotonic deadline with a proactive refresh safety buffer."""
    ttl_seconds = float(_DEFAULT_TOKEN_TTL_SECONDS)
    for key in ("ttl", "expiresIn", "expires_in", "expire"):
        raw = data.get(key)
        if isinstance(raw, (int, float)) and raw > 0:
            ttl_seconds = float(raw)
            break
        if isinstance(raw, str) and raw.strip():
            try:
                parsed = float(raw.strip())
                if parsed > 0:
                    ttl_seconds = parsed
                    break
            except ValueError:
                pass
    buffer_seconds = (
        min(1800.0, max(60.0, ttl_seconds * 0.1))
        if ttl_seconds > 120.0
        else max(0.0, ttl_seconds * 0.2)
    )
    return time.monotonic() + max(1.0, ttl_seconds - buffer_seconds)


def _fetch_token() -> str:
    global _TOKEN, _TOKEN_EXPIRES_AT
    payload = _post(
        _env("MODEL_TOKEN_URL"),
        {
            "clientKey": _env("MODEL_CLIENT_KEY"),
            "clientSec": _env("MODEL_CLIENT_SEC"),
            "autoFlush": True,
        },
        {},
    )
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    token = data.get("token")
    if not isinstance(token, str) or not token.strip():
        raise ModelSceneError("模型平台未返回 data.token", None, True)
    _TOKEN = token.strip()
    _TOKEN_EXPIRES_AT = _compute_expires_at(data)
    return _TOKEN


def _token_usable() -> bool:
    if not _TOKEN:
        return False
    if _TOKEN_EXPIRES_AT is None:
        return True
    return time.monotonic() < _TOKEN_EXPIRES_AT


def _ensure_token() -> str:
    with _TOKEN_LOCK:
        if _token_usable() and _TOKEN is not None:
            return _TOKEN
        return _fetch_token()


def _is_auth_error_payload(code: Any, message: str) -> bool:
    if code in {401, 403, "401", "403", -401}:
        return True
    lowered = message.lower()
    if "token" in lowered and any(
        kw in lowered for kw in ("过期", "无效", "失效", "expired", "invalid")
    ):
        return True
    return any(kw in message for kw in ("鉴权失败", "未登录", "登录已过期", "认证失败"))


def prompt_params(
    system_instruction: str,
    user_parts: list[dict[str, Any]],
    task: SceneTask = "recognize",
    title: str | None = None,
) -> list[dict[str, str]]:
    """Build promptParams; keys must match scene template {paramname}.

    ``title`` is the short label substituted into ``{title}``. When omitted, the
    first line of the article is used so older callers keep working.
    """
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
    title_value = (title or "").strip()
    if not title_value:
        title_value = next(
            (line.strip() for line in article.splitlines() if line.strip()),
            "保险合同页面",
        )
    params = [
        {"key": "taskType", "value": task},
        {"key": "title", "value": title_value[:80]},
        {"key": "articleContent", "value": _clip_article(article)},
        {
            "key": "articleRefineContentLength",
            "value": _env("MODEL_CONTENT_LENGTH") or "8000",
        },
    ]
    # Audit scene is text-only; skip images unless explicitly allowed.
    image_key = _image_param_key()
    if task != "audit" and image_key:
        for index, image in enumerate(images):
            key = image_key if index == 0 else f"{image_key}{index + 1}"
            params.append({"key": key, "value": image})
    return params


def _invoke(token: str, params: list[dict[str, str]], task: SceneTask) -> str:
    app_id = _env("MODEL_APP_ID")
    scene = scene_config(task)
    domain = scene["domain"]
    if not domain:
        raise ModelSceneError(f"场景 {task} 未配置 domainCode")
    payload = _post(
        _call_url(domain),
        {
            "domainCode": domain,
            "version": scene["version"] or "1.0",
            "promptParams": params,
            "userInfo": _user_info(app_id),
        },
        {"token": token, "appId": app_id},
    )
    code = payload.get("code")
    if code not in {1, "1"}:
        message = str(payload.get("message") or "模型平台业务失败")
        auth_expired = _is_auth_error_payload(code, message)
        # 仅鉴权类业务失败可重试；参数/场景错误不盲重试
        raise ModelSceneError(
            f"模型平台业务失败：{_redact(message)}",
            None,
            auth_expired,
            auth_expired=auth_expired,
        )
    data = payload.get("data")
    content = data.get("content") if isinstance(data, dict) else None
    if not isinstance(content, str) or not content.strip():
        # 偶发空 content 允许重试一次
        raise ModelSceneError("模型平台响应缺少 data.content", None, True)
    return content


def complete(
    system_instruction: str,
    user_parts: list[dict[str, Any]],
    task: SceneTask = "recognize",
    title: str | None = None,
) -> str:
    if not configured():
        raise ModelSceneError("私有化模型平台未配置")
    if task not in _TASK_ENV:
        raise ModelSceneError(f"未知场景任务：{task}")
    params = prompt_params(system_instruction, user_parts, task, title=title)
    token = _ensure_token()
    try:
        return _invoke(token, params, task)
    except ModelSceneError as first:
        if first.auth_expired:
            _invalidate_token(token)
            token = _ensure_token()
            return _invoke(token, params, task)
        if not first.retryable:
            raise
        try:
            token = _ensure_token()
            return _invoke(token, params, task)
        except ModelSceneError as second:
            if second.auth_expired:
                _invalidate_token(token)
                return _invoke(_ensure_token(), params, task)
            raise
