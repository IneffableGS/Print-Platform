"""Single HTTP boundary for AI base authentication and core matrix audit."""

from __future__ import annotations

from collections import deque
from contextlib import contextmanager
import contextvars
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
from http.client import HTTPException
import json
import math
import logging
import multiprocessing
from multiprocessing.managers import BaseManager
import os
import re
import secrets
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit
from typing import Any, Iterator, Literal

from app.prompts import render
from app.services.ai_matrix import MatrixInput, PRIVATE_POLICY_FIELDS

SceneTask = Literal["recognize", "audit"]

logger = logging.getLogger(__name__)

_TOKEN: str | None = None
_TOKEN_EXPIRES_AT: float | None = None
_TOKEN_LOCK = threading.Lock()
_TOKEN_GENERATION = 0
_REQUEST_SLOTS = threading.BoundedSemaphore(2)
_RATE_LOCK = threading.Lock()
_NEXT_REQUEST_AT = 0.0
_RATE_INTERVAL_SECONDS = 0.2
_CIRCUIT_FAILURES = 0
_CIRCUIT_OPEN_UNTIL = 0.0
_CIRCUIT_COOLDOWN_SECONDS = 30
_MAX_RESPONSE_BYTES = 512 * 1024
_GATEWAY_LOCK = threading.Lock()
_gateway_server = None
_worker_gateway: tuple[tuple[str, int], bytes] | None = None
_DEFAULT_TOKEN_TTL_SECONDS = 86400
# 平台侧历史默认约 9999；可用 MODEL_ARTICLE_LIMIT 提高（建议 12000–32000）
_DEFAULT_CONTENT_LIMIT = 16000
_MIN_CONTENT_LIMIT = 4000
_MAX_CONTENT_LIMIT = 48000

_TASK_ENV = {
    "audit": ("MODEL_DOMAIN_AUDIT", "MODEL_VERSION_AUDIT"),
}

_TASK_LABEL = {
    "recognize": "页图识别",
    "audit": "文本裁定",
}

_STAGE_LABELS = {
    "matrix_review": "核心矩阵 AI 复核",
    "diff_triage": "差异语义分诊",
    "fallback_extract": "缺失核心字段补抽",
    "semantic_verify": "单条语义核验",
    "page_recognize": "页图视觉识别",
    "page_audit": "逐页AI语义核对",
    "final_verify": "终验AI裁决",
    "model_scene_call": "AI基座通用调用",
}

_TRACE_BUFFER_VAR: contextvars.ContextVar[list[dict[str, Any]] | None] = contextvars.ContextVar(
    "model_scene_trace_buffer",
    default=None,
)
_HTTP_ATTEMPTS: contextvars.ContextVar[int] = contextvars.ContextVar("ai_http_attempts", default=0)
_RECENT_LOCK = threading.Lock()
_RECENT_INVOCATIONS: deque[dict[str, Any]] = deque(maxlen=500)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _new_trace_id() -> str:
    return f"ai-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{secrets.token_hex(4)}"


def _stage_label(stage: str, task: str) -> str:
    if stage in _STAGE_LABELS:
        return _STAGE_LABELS[stage]
    return _TASK_LABEL.get(task, stage or "AI基座调用")


def _extract_token_usage(payload: dict[str, Any]) -> dict[str, Any]:
    """Parse token usage honestly from response payload; never fabricate counts."""
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    usage = None
    for candidate in (data.get("usage"), payload.get("usage"), data.get("tokenUsage"), payload.get("tokenUsage")):
        if isinstance(candidate, dict):
            usage = candidate
            break
    if not isinstance(usage, dict):
        return {
            "promptTokens": None,
            "completionTokens": None,
            "totalTokens": None,
            "supported": False,
            "note": "当前模型平台接口未返回 Token 用量统计",
        }

    def _pick_int(*keys: str) -> int | None:
        for key in keys:
            val = usage.get(key)
            if type(val) is int and val >= 0:
                return val
            if type(val) is float and val >= 0 and val.is_integer():
                return int(val)
            if isinstance(val, str) and re.fullmatch(r"[0-9]{1,18}", val.strip()):
                return int(val.strip())
        return None

    prompt_tokens = _pick_int("prompt_tokens", "promptTokens", "input_tokens", "inputTokens")
    completion_tokens = _pick_int("completion_tokens", "completionTokens", "output_tokens", "outputTokens")
    total_tokens = _pick_int("total_tokens", "totalTokens")
    if total_tokens is None and prompt_tokens is not None and completion_tokens is not None:
        total_tokens = prompt_tokens + completion_tokens
    supported = any(v is not None for v in (prompt_tokens, completion_tokens, total_tokens))
    return {
        "promptTokens": prompt_tokens,
        "completionTokens": completion_tokens,
        "totalTokens": total_tokens,
        "supported": supported,
        "note": "" if supported else "模型平台返回 usage 对象但未包含有效计数字段",
    }


def _extract_request_id(payload: dict[str, Any]) -> str:
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    for container in (payload, data):
        for key in ("requestId", "request_id", "traceId", "trace_id", "callId", "id"):
            val = container.get(key)
            if isinstance(val, str) and re.fullmatch(r"[a-zA-Z0-9_.:-]{1,120}", val.strip()):
                return _redact(val.strip())
    return ""


def _record_trace(record: dict[str, Any]) -> dict[str, Any]:
    buf = _TRACE_BUFFER_VAR.get()
    if buf is not None:
        buf.append(record)
    with _RECENT_LOCK:
        _RECENT_INVOCATIONS.append(dict(record))
    return record


def record_ai_event(
    *,
    stage: str,
    scene_task: SceneTask = "audit",
    status: str,
    input_summary: str = "",
    output_summary: str = "",
    recognition_result: str = "",
    verdict_conclusion: str = "",
    error_code: str = "",
    error_message: str = "",
    elapsed_ms: float = 0.0,
    adopted: bool | None = None,
    adoption_reason: str = "",
    prompt_hash: str = "",
    model: str | None = None,
    request_id: str = "",
    http_status: int | None = None,
    token_usage: dict[str, Any] | None = None,
    retry_count: int = 0,
    request_attempts: int = 0,
) -> dict[str, Any]:
    """Record a non-HTTP AI lifecycle event (e.g., degraded_unconfigured, skipped, cached)."""
    now = _utc_now_iso()
    scene = scene_config(scene_task) if scene_task in _TASK_ENV else {"domain": "", "version": ""}
    record = {
        "traceId": _new_trace_id(),
        "requestId": request_id,
        "stage": stage or "model_scene_call",
        "stageLabel": _stage_label(stage, scene_task),
        "sceneTask": scene_task,
        "provider": "AI 基座平台",
        "model": model if model is not None else model_name(),
        "domainCode": scene.get("domain") or "",
        "sceneVersion": scene.get("version") or "",
        "startedAt": now,
        "finishedAt": now,
        "elapsedMs": round(max(0.0, float(elapsed_ms)), 2),
        "httpStatus": http_status,
        "status": status,
        "retryCount": retry_count,
        "requestAttempts": request_attempts,
        "tokenUsage": token_usage or {
            "promptTokens": None,
            "completionTokens": None,
            "totalTokens": None,
            "supported": False,
            "note": "本次未发起远程场景请求" if not request_attempts else "当前模型平台接口未返回 Token 用量统计",
        },
        "inputSummary": _redact(input_summary)[:240],
        "outputSummary": _redact(output_summary)[:320],
        "recognitionResult": recognition_result[:240],
        "verdictConclusion": verdict_conclusion[:240],
        "errorCode": error_code[:64],
        "errorMessage": _redact(error_message)[:320],
        "promptHash": prompt_hash[:64],
        "adopted": adopted,
        "adoptionReason": adoption_reason[:240],
    }
    return _record_trace(record)


@contextmanager
def capture_ai_traces() -> Iterator[list[dict[str, Any]]]:
    """Capture all AI invocation traces emitted within the current execution context."""
    parent = _TRACE_BUFFER_VAR.get()
    local_buf: list[dict[str, Any]] = []
    token = _TRACE_BUFFER_VAR.set(local_buf)
    try:
        yield local_buf
    finally:
        _TRACE_BUFFER_VAR.reset(token)
        if parent is not None and local_buf:
            parent.extend(local_buf)


def list_recent_ai_invocations(
    *,
    limit: int = 100,
    stage: str | None = None,
    status: str | None = None,
) -> list[dict[str, Any]]:
    safe_limit = max(1, min(500, int(limit or 100)))
    with _RECENT_LOCK:
        items = list(_RECENT_INVOCATIONS)
    items.reverse()
    if stage:
        items = [it for it in items if it.get("stage") == stage]
    if status:
        items = [it for it in items if it.get("status") == status]
    return items[:safe_limit]


class ModelSceneError(RuntimeError):
    def __init__(
        self,
        message: str,
        http_status: int | None = None,
        retryable: bool = False,
        auth_expired: bool = False,
        error_code: str = "",
    ):
        super().__init__(message)
        self.http_status = http_status
        self.retryable = retryable
        self.auth_expired = auth_expired or http_status in {401, 403}
        self.error_code = error_code or (f"http_{http_status}" if http_status else "model_scene_error")


def clear_token_cache() -> None:
    global _TOKEN, _TOKEN_EXPIRES_AT
    with _TOKEN_LOCK:
        _TOKEN = None
        _TOKEN_EXPIRES_AT = None


# 仅保留非敏感默认参数。内网基座地址与凭证必须通过环境变量 / .env 注入，禁止硬编码在源码中。
_BUILTIN = {
    "MODEL_VERSION": "1.0",
    "MODEL_NAME": "GLM-5.3-Flash",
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


def configured() -> bool:
    """凭证与入口齐全，且文本裁定场景已配置。"""
    required = (
        "MODEL_BASE_URL",
        "MODEL_TOKEN_URL",
        "MODEL_APP_ID",
        "MODEL_CLIENT_KEY",
        "MODEL_CLIENT_SEC",
    )
    scene = scene_config("audit")
    return all(_env(name) for name in required) and bool(scene["domain"] and scene["version"])


def _content_limit() -> int:
    raw = _raw_env("MODEL_ARTICLE_LIMIT")
    if not raw:
        return _DEFAULT_CONTENT_LIMIT
    try:
        value = int(raw)
    except ValueError:
        return _DEFAULT_CONTENT_LIMIT
    return max(_MIN_CONTENT_LIMIT, min(_MAX_CONTENT_LIMIT, value))


def model_name() -> str:
    return _env("MODEL_NAME") or "GLM-5.3-Flash"


def platform_label() -> str:
    return model_name()


def scene_config(task: SceneTask) -> dict[str, str]:
    if task == "recognize":
        return {"task": task, "label": _TASK_LABEL[task], "domain": "", "version": "", "domainEnv": "", "versionEnv": ""}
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
        "imageEnabled": False,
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
        raise ModelSceneError("MODEL_USER_INFO 不是合法 JSON", error_code="invalid_user_info") from exc
    if (not isinstance(parsed, dict) or set(parsed) != {"userId", "appId", "businessId", "orgId", "channelId"}
            or parsed["appId"] != app_id
            or any(type(parsed[k]) is not int or parsed[k] < 1 for k in parsed if k != "appId")):
        raise ModelSceneError("MODEL_USER_INFO 的身份字段无效", error_code="invalid_user_info")
    return parsed


def _call_url(domain: str) -> str:
    base = _env("MODEL_BASE_URL")
    if not base.endswith("/"):
        base += "/"
    return base + domain.lstrip("/")


def audit_configuration() -> dict[str, str | int]:
    """Validate local text-scene configuration before transmitting credentials."""
    if not configured():
        raise ModelSceneError("AI 基座文本场景未配置", error_code="unconfigured")
    scene = scene_config("audit")
    try:
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", scene["domain"]):
            raise ValueError
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", scene["version"]):
            raise ValueError
        for raw in (_env("MODEL_BASE_URL"), _env("MODEL_TOKEN_URL")):
            url = urlsplit(raw)
            if url.scheme not in {"http", "https"} or not url.hostname or url.username is not None or url.query or url.fragment:
                raise ValueError
            _ = url.port
    except ValueError as exc:
        raise ModelSceneError("AI 基座地址、场景编号或版本无效", error_code="invalid_scene_config") from exc
    _user_info(_env("MODEL_APP_ID"))
    limit = _content_limit()
    return {"version": scene["version"], "maxChars": limit, "maxUtf8Bytes": limit * 3}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


_HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())


def _remaining(deadline: float) -> float:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise ModelSceneError("AI 基座请求超出时间预算", error_code="timeout")
    return remaining


def _reserve_request(deadline: float) -> None:
    global _NEXT_REQUEST_AT
    while True:
        with _RATE_LOCK:
            now = time.monotonic()
            if now < _CIRCUIT_OPEN_UNTIL:
                raise ModelSceneError("AI 基座暂时熔断", error_code="circuit_open")
            delay = _NEXT_REQUEST_AT - now
            if delay <= 0:
                _remaining(deadline)
                _NEXT_REQUEST_AT = now + _RATE_INTERVAL_SECONDS
                return
        if delay >= _remaining(deadline):
            raise ModelSceneError("AI 基座限流等待超出时间预算", error_code="rate_limited")
        time.sleep(delay)


def _record_transport_outcome(error: ModelSceneError | None, attempts: int) -> None:
    global _CIRCUIT_FAILURES, _CIRCUIT_OPEN_UNTIL
    with _RATE_LOCK:
        if error is None:
            _CIRCUIT_FAILURES = 0
            _CIRCUIT_OPEN_UNTIL = 0.0
        elif error.http_status != 429 and (error.retryable or (attempts and error.error_code == "timeout")):
            _CIRCUIT_FAILURES += 1
            if _CIRCUIT_FAILURES >= 3:
                _CIRCUIT_OPEN_UNTIL = time.monotonic() + _CIRCUIT_COOLDOWN_SECONDS
                _CIRCUIT_FAILURES = 0


def _post_json(
    *, deadline: float, matrix: MatrixInput | None = None, token: str | None = None,
    matrix_ref: str | None = None,
) -> tuple[dict[str, Any], int]:
    """Build the only two allowed envelopes immediately before serializing each attempt."""
    app_id = _env("MODEL_APP_ID")
    if matrix is None and token is None and matrix_ref is None:
        url = _env("MODEL_TOKEN_URL")
        body = {"clientKey": _env("MODEL_CLIENT_KEY"), "clientSec": _env("MODEL_CLIENT_SEC"), "autoFlush": True}
        headers = {}
    elif type(matrix) is MatrixInput and token and matrix_ref:
        scene = scene_config("audit")
        url = _call_url(scene["domain"])
        body = {
            "domainCode": scene["domain"], "version": scene["version"] or "1.0",
            "promptParams": _matrix_params(matrix, matrix_ref), "userInfo": _user_info(app_id),
        }
        headers = {"token": token, "appId": app_id}
    else:
        raise ModelSceneError("仅允许核心矩阵文本进入 AI 基座", error_code="matrix_required")

    _reserve_request(deadline)
    try:
        request = urllib.request.Request(
            url, data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json", **headers}, method="POST",
        )
        timeout = _remaining(deadline)
        if matrix is not None:
            _HTTP_ATTEMPTS.set(_HTTP_ATTEMPTS.get() + 1)
        with _HTTP.open(request, timeout=timeout) as response:
            http_status = response.status
            chunks = bytearray()
            while len(chunks) <= _MAX_RESPONSE_BYTES:
                _remaining(deadline)
                chunk = response.read1(min(65536, _MAX_RESPONSE_BYTES + 1 - len(chunks)))
                if not chunk:
                    break
                chunks.extend(chunk)
            raw = bytes(chunks)
        _remaining(deadline)
    except urllib.error.HTTPError as exc:
        status_code = exc.code
        if status_code == 429:
            global _NEXT_REQUEST_AT
            retry_after = (exc.headers.get("Retry-After") or "").strip() if exc.headers else ""
            try:
                delay = max(1, min(120, int(retry_after)))
            except ValueError:
                delay = 1
            with _RATE_LOCK:
                _NEXT_REQUEST_AT = max(_NEXT_REQUEST_AT, time.monotonic() + delay)
        exc.close()
        raise ModelSceneError(f"AI 基座 HTTP {status_code}", status_code,
                              retryable=(status_code == 429 or status_code >= 500)) from exc
    except TimeoutError as exc:
        raise ModelSceneError("AI 基座请求超时", error_code="timeout") from exc
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, TimeoutError):
            raise ModelSceneError("AI 基座请求超时", error_code="timeout") from exc
        raise ModelSceneError("AI 基座网络连接失败", retryable=True, error_code="network_error") from exc
    except HTTPException as exc:
        raise ModelSceneError("AI 基座 HTTP 响应不完整", retryable=True, error_code="transport_error") from exc
    except (ValueError, OSError) as exc:
        raise ModelSceneError("AI 基座传输失败", error_code="transport_error") from exc
    try:
        if len(raw) > _MAX_RESPONSE_BYTES:
            raise ModelSceneError("AI 基座响应超出大小限制", http_status, error_code="response_too_large")
        payload = json.loads(raw, object_pairs_hook=_unique_json_object)
    except (ValueError, RecursionError) as exc:
        raise ModelSceneError("AI 基座返回无效 JSON", http_status, error_code="invalid_json") from exc
    if not isinstance(payload, dict):
        raise ModelSceneError("AI 基座返回的不是 JSON 对象", http_status, error_code="invalid_json")
    return payload, http_status


def _compute_expires_at(data: dict[str, Any]) -> float:
    """Compute monotonic deadline with a proactive refresh safety buffer."""
    ttl_seconds = float(_DEFAULT_TOKEN_TTL_SECONDS)
    for key in ("ttl", "expiresIn", "expires_in", "expire"):
        raw = data.get(key)
        if type(raw) not in (str, int, float):
            continue
        try:
            parsed = float(raw)
        except (ValueError, OverflowError):
            continue
        if math.isfinite(parsed) and parsed > 0:
            ttl_seconds = parsed
            break
    buffer_seconds = (
        min(1800.0, max(60.0, ttl_seconds * 0.1))
        if ttl_seconds > 120.0
        else max(0.0, ttl_seconds * 0.2)
    )
    return time.monotonic() + max(1.0, ttl_seconds - buffer_seconds)


def _fetch_token(deadline: float) -> str:
    global _TOKEN, _TOKEN_EXPIRES_AT, _TOKEN_GENERATION
    payload, status_code = _post_json(deadline=deadline)
    if payload.get("code") not in (1, "1", None) or isinstance(payload.get("code"), bool):
        raise ModelSceneError("AI 基座获取 Token 失败", status_code, error_code="token_rejected")
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    token = data.get("token")
    if not isinstance(token, str) or not re.fullmatch(r"[!-~]{1,8192}", token.strip()):
        raise ModelSceneError("模型平台未返回 data.token", None, True, error_code="missing_token")
    _TOKEN = token.strip()
    _TOKEN_EXPIRES_AT = _compute_expires_at(data)
    _TOKEN_GENERATION += 1
    return _TOKEN


def _token_usable() -> bool:
    if not _TOKEN:
        return False
    if _TOKEN_EXPIRES_AT is None:
        return True
    return time.monotonic() < _TOKEN_EXPIRES_AT


def _ensure_token(deadline: float, failed_generation: int | None = None) -> tuple[str, int]:
    global _TOKEN, _TOKEN_EXPIRES_AT
    if not _TOKEN_LOCK.acquire(timeout=_remaining(deadline)):
        raise ModelSceneError("等待 AI Token 超时", error_code="timeout")
    try:
        if failed_generation == _TOKEN_GENERATION:
            _TOKEN = None
            _TOKEN_EXPIRES_AT = None
        if _token_usable() and _TOKEN is not None:
            return _TOKEN, _TOKEN_GENERATION
        return _fetch_token(deadline), _TOKEN_GENERATION
    finally:
        _TOKEN_LOCK.release()


def _is_auth_error_payload(code: Any, message: str) -> bool:
    if code in (401, 403, "401", "403", -401):
        return True
    lowered = message.lower()
    if "token" in lowered and any(
        kw in lowered for kw in ("过期", "无效", "失效", "expired", "invalid")
    ):
        return True
    return any(kw in message for kw in ("鉴权失败", "未登录", "登录已过期", "认证失败"))


def complete(*args: Any, **kwargs: Any) -> str:
    """Reject legacy free-form calls, including page images."""
    raise ModelSceneError("仅允许核心矩阵文本进入 AI 基座", error_code="matrix_required")


def _matrix_params(matrix: MatrixInput, matrix_ref: str) -> list[dict[str, str]]:
    try:
        matrix.validate()
    except (ValueError, TypeError) as exc:
        raise ModelSceneError("AI 核心矩阵输入校验失败", error_code="invalid_matrix") from exc
    if not re.fullmatch(r"[a-f0-9]{24}", matrix_ref):
        raise ModelSceneError("核心矩阵请求关联无效", error_code="invalid_matrix_ref")
    payload = _matrix_payload(matrix) | {"matrixRef": matrix_ref}
    prompt = render("final_verify", payload=json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
    article = prompt.body
    if len(article) > _content_limit() or len(article.encode("utf-8")) > _content_limit() * 3:
        raise ModelSceneError("核心矩阵提示词超出模型输入预算", error_code="input_budget_exceeded")
    output_limit = _env("MODEL_CONTENT_LENGTH") or "8000"
    if not output_limit.isascii() or not output_limit.isdecimal() or len(output_limit) > 5 or not 0 < int(output_limit) <= 32000:
        raise ModelSceneError("AI 基座输出预算配置无效", error_code="invalid_output_budget")
    return [
        {"key": "taskType", "value": "audit"},
        {"key": "title", "value": prompt.title},
        {"key": "articleContent", "value": article},
        {"key": "articleRefineContentLength", "value": output_limit},
    ]


def _matrix_payload(matrix: MatrixInput) -> dict[str, Any]:
    checks = []
    for row in matrix.rows:
        exported = asdict(row)
        if matrix.document_type == "policy_contract" and row.fieldKey in PRIVATE_POLICY_FIELDS:
            exported["oldPdfValue"] = "[已脱敏 A]" if row.oldPdfValue else ""
            exported["newPdfValue"] = (
                ("[已脱敏 A]" if not row.oldPdfValue or row.oldPdfValue == row.newPdfValue else "[已脱敏 B]")
                if row.newPdfValue else ""
            )
        checks.append(exported)
    return {"documentType": matrix.document_type, "checks": checks}


def _unique_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate JSON keys")
    return result


def matrix_prompt(matrix: MatrixInput, matrix_ref: str, max_rows: int, max_chars: int) -> tuple[str, str]:
    params = _matrix_params(matrix, matrix_ref)
    title, article = params[1]["value"], params[2]["value"]
    if len(matrix.rows) > max_rows or len(article) > max_chars:
        raise ModelSceneError("核心矩阵超出任务输入预算", error_code="input_budget_exceeded")
    return title, article


def _validate_output(content: Any, matrix: MatrixInput, matrix_ref: str) -> dict[str, Any]:
    try:
        if not isinstance(content, str) or not content.strip():
            raise ValueError
        text = content.strip()
        if text.startswith("```"):
            fenced = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", text, re.I | re.S)
            if not fenced:
                raise ValueError
            text = fenced[1]
        result = json.loads(text, object_pairs_hook=_unique_json_object)
        if isinstance(result, dict) and "verdict" not in result and isinstance(result.get("articleRefineContent"), str):
            result = json.loads(result["articleRefineContent"], object_pairs_hook=_unique_json_object)
        if not isinstance(result, dict) or set(result) != {"matrixRef", "verdict", "summary", "fieldFindings"}:
            raise ValueError
        if result["matrixRef"] != matrix_ref:
            raise ValueError
        if result["verdict"] not in ("PASS", "FAIL", "PENDING_RETEST"):
            raise ValueError
        if not isinstance(result["summary"], str) or not result["summary"].strip():
            raise ValueError
        expected = {row.fieldKey: row.status for row in matrix.rows}
        findings = result["fieldFindings"]
        if not isinstance(findings, list) or len(findings) != len(expected):
            raise ValueError
        for finding in findings:
            if not isinstance(finding, dict) or set(finding) != {"fieldKey", "result", "note"}:
                raise ValueError
            field = finding["fieldKey"]
            if not isinstance(field, str) or field not in expected or finding["result"] != expected.pop(field):
                raise ValueError
            if not isinstance(finding["note"], str):
                raise ValueError
        return result
    except (ValueError, RecursionError) as exc:
        raise ModelSceneError("AI 返回的字段、状态或请求关联校验失败", error_code="invalid_scene_response") from exc


def _invoke(token: str, matrix: MatrixInput, matrix_ref: str, deadline: float) -> tuple[dict[str, Any], dict[str, Any]]:
    payload, http_status = _post_json(deadline=deadline, matrix=matrix, matrix_ref=matrix_ref, token=token)
    code = payload.get("code")
    if code not in (1, "1") or isinstance(code, bool):
        message = payload.get("message")
        auth_expired = _is_auth_error_payload(code, message if isinstance(message, str) else "")
        raise ModelSceneError(
            "AI 基座场景鉴权失效" if auth_expired else "AI 基座场景业务失败",
            http_status, auth_expired=auth_expired,
            error_code="auth_expired" if auth_expired else "scene_rejected",
        )
    data = payload.get("data")
    content = data.get("content") if isinstance(data, dict) else None
    try:
        result = _validate_output(content, matrix, matrix_ref)
    except ModelSceneError as exc:
        exc.http_status = http_status
        exc.response_meta = {"requestId": _extract_request_id(payload), "tokenUsage": _extract_token_usage(payload)}
        raise
    return result, {
        "requestId": _extract_request_id(payload),
        "httpStatus": http_status,
        "tokenUsage": _extract_token_usage(payload),
    }


def review_matrix(
    matrix: MatrixInput, *, stage: Literal["matrix_review", "final_verify"],
    timeout_seconds: float | None = None, max_retries: int = 1,
    max_rows: int = 50, max_chars: int = _MAX_CONTENT_LIMIT,
) -> dict[str, Any]:
    """Run the same contract and request budget for every business entry."""
    if stage not in ("matrix_review", "final_verify") or type(matrix) is not MatrixInput:
        raise ModelSceneError("仅允许核心矩阵文本进入 AI 基座", error_code="matrix_required")
    if _worker_gateway is not None:
        return _call_gateway(matrix, stage, timeout_seconds, max_retries, max_rows, max_chars)
    if multiprocessing.parent_process() is not None:
        raise ModelSceneError("AI 请求未接入所属 API 进程", error_code="gateway_unavailable")
    return _review_locally(matrix, stage, timeout_seconds, max_retries, max_rows, max_chars)


class _Gateway:
    def review(self, matrix: MatrixInput, stage: str, deadline: float, max_retries: int,
               max_rows: int, max_chars: int) -> tuple:
        result = None
        error = None
        with capture_ai_traces() as traces:
            try:
                if stage not in ("matrix_review", "final_verify") or type(matrix) is not MatrixInput:
                    raise ModelSceneError("仅允许核心矩阵文本进入 AI 基座", error_code="matrix_required")
                result = _review_locally(matrix, stage, _remaining(deadline), max_retries, max_rows, max_chars)
            except ModelSceneError as exc:
                error = (str(exc), exc.http_status, False, False, exc.error_code)
        return result, error, traces


_gateway = _Gateway()


class _GatewayManager(BaseManager):
    pass


_GatewayManager.register("gateway", callable=lambda: _gateway, exposed=("review",))


def gateway_for_worker() -> tuple[tuple[str, int], bytes] | None:
    """Use the API process's HTTP state while keeping PDF workers killable."""
    global _gateway_server
    if not configured():
        return None
    with _GATEWAY_LOCK:
        if _gateway_server is None:
            authkey = secrets.token_bytes(32)
            server = _GatewayManager(address=("127.0.0.1", 0), authkey=authkey).get_server()
            # Run the manager server in this process so workers and API handlers use the same token and limiters.
            threading.Thread(target=server.serve_forever, name="ai-matrix-gateway", daemon=True).start()
            _gateway_server = (server.address, authkey)
        return _gateway_server


def use_worker_gateway(connection: tuple[tuple[str, int], bytes] | None) -> None:
    global _worker_gateway
    _worker_gateway = connection


def _call_gateway(matrix: MatrixInput, stage: str, timeout_seconds: float | None, max_retries: int,
                  max_rows: int, max_chars: int) -> dict[str, Any]:
    assert _worker_gateway is not None
    address, authkey = _worker_gateway
    deadline = time.monotonic() + min(float(_timeout_seconds()), timeout_seconds or float("inf"))
    try:
        manager = _GatewayManager(address=address, authkey=authkey)
        manager.connect()
        result, error, traces = manager.gateway().review(matrix, stage, deadline, max_retries, max_rows, max_chars)
    except (EOFError, OSError, multiprocessing.AuthenticationError) as exc:
        raise ModelSceneError("AI 网关连接失败", error_code="gateway_unavailable") from exc
    buffer = _TRACE_BUFFER_VAR.get()
    if buffer is not None:
        buffer.extend(traces)
    if error:
        raise ModelSceneError(*error)
    return result


def _review_locally(
    matrix: MatrixInput, stage: str, timeout_seconds: float | None, max_retries: int,
    max_rows: int, max_chars: int,
) -> dict[str, Any]:
    started = time.monotonic()
    deadline = started + min(float(_timeout_seconds()), timeout_seconds or float("inf"))
    retry_count = 0
    transient_retries = 0
    refreshed = False
    trace_status = "failed"
    meta: dict[str, Any] = {}
    error: ModelSceneError | None = None
    result: dict[str, Any] = {}
    prompt_hash = ""
    acquired = False
    attempts_token = _HTTP_ATTEMPTS.set(0)
    try:
        audit_configuration()
        matrix_ref = secrets.token_hex(12)
        _, article = matrix_prompt(matrix, matrix_ref, max_rows, max_chars)
        prompt_hash = hashlib.sha256(article.encode("utf-8")).hexdigest()[:16]
        if not _REQUEST_SLOTS.acquire(timeout=_remaining(deadline)):
            raise ModelSceneError("等待 AI 基座并发槽超时", error_code="timeout")
        acquired = True
        token, generation = _ensure_token(deadline)
        while True:
            try:
                result, meta = _invoke(token, matrix, matrix_ref, deadline)
                trace_status = "succeeded"
                return result
            except ModelSceneError as exc:
                if exc.auth_expired and not refreshed:
                    refreshed = True
                    retry_count += 1
                    token, generation = _ensure_token(deadline, failed_generation=generation)
                elif not exc.auth_expired and exc.retryable and transient_retries < min(2, max(0, max_retries)):
                    transient_retries += 1
                    retry_count += 1
                    token, generation = _ensure_token(deadline)
                else:
                    raise
    except ModelSceneError as exc:
        error = exc
        meta = getattr(exc, "response_meta", {})
        trace_status = "timeout" if exc.error_code == "timeout" else "failed"
        raise
    finally:
        attempts = _HTTP_ATTEMPTS.get()
        _HTTP_ATTEMPTS.reset(attempts_token)
        if acquired:
            if error is not None or trace_status == "succeeded":
                _record_transport_outcome(error, attempts)
            _REQUEST_SLOTS.release()
        record_ai_event(
            stage=stage, status=trace_status,
            input_summary=f"核心矩阵 {len(matrix.rows) if isinstance(matrix.rows, tuple) else 0} 项",
            elapsed_ms=(time.monotonic() - started) * 1000,
            error_code=error.error_code if error else "",
            error_message=str(error) if error else "",
            prompt_hash=prompt_hash,
            verdict_conclusion=str(result.get("verdict") or ""),
            adopted=False, adoption_reason="AI 仅提供核心字段复核建议",
            request_id=meta.get("requestId", ""),
            http_status=meta.get("httpStatus") if error is None else error.http_status,
            token_usage=meta.get("tokenUsage"),
            retry_count=retry_count,
            request_attempts=attempts,
        )
