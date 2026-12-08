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

from contextlib import contextmanager
import contextvars
from datetime import datetime, timezone
import json
import logging
import os
import threading
import time
import urllib.error
import urllib.request
import uuid
from typing import Any, Iterator, Literal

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


_TRACE_COLLECTOR: contextvars.ContextVar[list[dict[str, Any]] | None] = contextvars.ContextVar(
    "model_scene_trace_collector",
    default=None,
)
_DEFAULT_TRACE_MAX_CHARS = 24000
_DEFAULT_LOG_RAW_MAX_CHARS = 4000


def _log_raw_io_enabled() -> bool:
    raw = _raw_env("MODEL_LOG_RAW_IO").lower()
    if raw in {"0", "false", "no", "off"}:
        return False
    return True


def _log_raw_max_chars() -> int:
    raw = _raw_env("MODEL_LOG_RAW_MAX_CHARS")
    if not raw:
        return _DEFAULT_LOG_RAW_MAX_CHARS
    try:
        val = int(raw)
    except ValueError:
        return _DEFAULT_LOG_RAW_MAX_CHARS
    return max(500, min(_DEFAULT_TRACE_MAX_CHARS, val))


def redact_text(text: str, max_chars: int = _DEFAULT_TRACE_MAX_CHARS) -> str:
    """Redact credentials/tokens and bound output length safely."""
    safe = str(text or "")
    for name in ("MODEL_CLIENT_SEC", "MODEL_CLIENT_KEY"):
        secret = _env(name)
        if len(secret) > 3:
            safe = safe.replace(secret, "***")
    if _TOKEN and len(_TOKEN) > 3:
        safe = safe.replace(_TOKEN, "***")
    if max_chars > 0 and len(safe) > max_chars:
        return f"{safe[:max_chars]}\n... [已截断，原文共 {len(safe)} 字符]"
    return safe


def _redact(text: str) -> str:
    return redact_text(text, max_chars=320)


@contextmanager
def capture_ai_traces() -> Iterator[list[dict[str, Any]]]:
    """Collect structured AI call traces emitted in the current execution context."""
    parent = _TRACE_COLLECTOR.get()
    bucket: list[dict[str, Any]] = []
    token = _TRACE_COLLECTOR.set(bucket)
    try:
        yield bucket
    finally:
        _TRACE_COLLECTOR.reset(token)
        if parent is not None and bucket:
            parent.extend(bucket)


def _extract_request_preview(
    system_instruction: str,
    user_parts: list[dict[str, Any]],
    params: list[dict[str, str]] | None = None,
) -> tuple[str, str]:
    """Return (title_value, text_preview_without_base64_images)."""
    if params:
        title_val = ""
        article_val = ""
        image_notes: list[str] = []
        for entry in params:
            k = str(entry.get("key") or "")
            v = str(entry.get("value") or "")
            if k == "title":
                title_val = v
            elif k == "articleContent":
                article_val = v
            elif k not in {"taskType", "articleRefineContentLength"} and v:
                image_notes.append(f"[{k}: len={len(v)}]")
        if image_notes:
            article_val = f"{article_val}\n{' '.join(image_notes)}".strip()
        return title_val[:80], article_val

    texts: list[str] = []
    img_count = 0
    for part in user_parts:
        if part.get("type") == "text" and part.get("text"):
            texts.append(str(part["text"]))
        elif part.get("type") == "image_url":
            img_count += 1
    article = "\n".join(piece for piece in [system_instruction, *texts] if piece).strip()
    if img_count:
        article = f"{article}\n[attached_images={img_count}]".strip()
    first_line = next((line.strip() for line in article.splitlines() if line.strip()), "AI 调用")
    return first_line[:80], article


def _record_ai_trace(
    *,
    task: SceneTask,
    purpose: str,
    title: str,
    request_text: str,
    raw_response: str,
    ok: bool,
    error: str,
    elapsed_ms: float,
    called_at: str,
) -> dict[str, Any]:
    scene = scene_config(task) if task in _TASK_ENV else {"domain": "", "version": ""}
    safe_req = redact_text(request_text, max_chars=_DEFAULT_TRACE_MAX_CHARS)
    safe_resp = redact_text(raw_response, max_chars=_DEFAULT_TRACE_MAX_CHARS)
    safe_err = redact_text(error, max_chars=500) if error else ""
    trace: dict[str, Any] = {
        "callId": f"ai_{uuid.uuid4().hex[:10]}",
        "purpose": purpose or task,
        "task": task,
        "sceneDomain": scene.get("domain") or "",
        "sceneVersion": scene.get("version") or "1.0",
        "model": model_name(),
        "title": title[:80],
        "calledAt": called_at,
        "elapsedMs": round(float(elapsed_ms), 2),
        "ok": bool(ok),
        "error": safe_err,
        "promptChars": len(request_text),
        "requestPreview": safe_req,
        "responseChars": len(raw_response),
        "rawResponse": safe_resp,
    }
    collector = _TRACE_COLLECTOR.get()
    if collector is not None:
        collector.append(trace)

    log_cap = _log_raw_max_chars()
    if ok:
        if _log_raw_io_enabled():
            logger.info(
                "[AI_SCENE_TRACE] callId=%s task=%s purpose=%s domain=%s model=%s ok=true elapsedMs=%.1f promptChars=%d responseChars=%d title=%s\n--- REQUEST ---\n%s\n--- RESPONSE ---\n%s",
                trace["callId"],
                task,
                trace["purpose"],
                trace["sceneDomain"],
                trace["model"],
                trace["elapsedMs"],
                trace["promptChars"],
                trace["responseChars"],
                trace["title"],
                redact_text(request_text, max_chars=log_cap),
                redact_text(raw_response, max_chars=log_cap),
            )
        else:
            logger.info(
                "[AI_SCENE_TRACE] callId=%s task=%s purpose=%s domain=%s model=%s ok=true elapsedMs=%.1f promptChars=%d responseChars=%d",
                trace["callId"],
                task,
                trace["purpose"],
                trace["sceneDomain"],
                trace["model"],
                trace["elapsedMs"],
                trace["promptChars"],
                trace["responseChars"],
            )
    else:
        logger.warning(
            "[AI_SCENE_TRACE] callId=%s task=%s purpose=%s domain=%s model=%s ok=false elapsedMs=%.1f promptChars=%d error=%s",
            trace["callId"],
            task,
            trace["purpose"],
            trace["sceneDomain"],
            trace["model"],
            trace["elapsedMs"],
            trace["promptChars"],
            safe_err,
        )
    return trace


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
    *,
    purpose: str | None = None,
) -> str:
    called_at = datetime.now(timezone.utc).isoformat()
    t0 = time.monotonic()
    if not configured():
        raise ModelSceneError("私有化模型平台未配置")
    if task not in _TASK_ENV:
        raise ModelSceneError(f"未知场景任务：{task}")
    params = prompt_params(system_instruction, user_parts, task, title=title)
    title_val, req_preview = _extract_request_preview(system_instruction, user_parts, params)
    effective_purpose = (purpose or task).strip() or task

    def _run_with_retry() -> str:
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

    try:
        content = _run_with_retry()
    except Exception as exc:
        _record_ai_trace(
            task=task,
            purpose=effective_purpose,
            title=title or title_val,
            request_text=req_preview,
            raw_response="",
            ok=False,
            error=str(exc),
            elapsed_ms=(time.monotonic() - t0) * 1000.0,
            called_at=called_at,
        )
        raise

    _record_ai_trace(
        task=task,
        purpose=effective_purpose,
        title=title or title_val,
        request_text=req_preview,
        raw_response=content,
        ok=True,
        error="",
        elapsed_ms=(time.monotonic() - t0) * 1000.0,
        called_at=called_at,
    )
    return content


def complete_with_trace(
    system_instruction: str,
    user_parts: list[dict[str, Any]],
    task: SceneTask = "recognize",
    title: str | None = None,
    *,
    purpose: str | None = None,
) -> tuple[str, dict[str, Any]]:
    """Invoke complete() and return (content, redacted_trace_dict).

    On error, attaches `ai_trace` onto the raised exception before re-raising.
    """
    called_at = datetime.now(timezone.utc).isoformat()
    t0 = time.monotonic()
    title_val, req_preview = _extract_request_preview(system_instruction, user_parts)
    effective_purpose = (purpose or task).strip() or task

    with capture_ai_traces() as traces:
        try:
            try:
                content = complete(
                    system_instruction,
                    user_parts,
                    task=task,
                    title=title,
                    purpose=effective_purpose,
                )
            except TypeError:
                # Compatible with tests that monkeypatch complete() without `purpose` kwarg
                content = complete(
                    system_instruction,
                    user_parts,
                    task=task,
                    title=title,
                )
        except Exception as exc:
            trace = (
                traces[-1]
                if traces
                else _record_ai_trace(
                    task=task,
                    purpose=effective_purpose,
                    title=title or title_val,
                    request_text=req_preview,
                    raw_response="",
                    ok=False,
                    error=str(exc),
                    elapsed_ms=(time.monotonic() - t0) * 1000.0,
                    called_at=called_at,
                )
            )
            try:
                setattr(exc, "ai_trace", trace)
            except Exception:  # noqa: BLE001
                pass
            raise

    trace = (
        traces[-1]
        if traces
        else _record_ai_trace(
            task=task,
            purpose=effective_purpose,
            title=title or title_val,
            request_text=req_preview,
            raw_response=content,
            ok=True,
            error="",
            elapsed_ms=(time.monotonic() - t0) * 1000.0,
            called_at=called_at,
        )
    )
    return content, trace
