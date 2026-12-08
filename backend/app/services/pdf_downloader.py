from __future__ import annotations

import hashlib
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import httpx
import pymupdf

_SENSITIVE_QUERY_KEYS = {
    "token",
    "sig",
    "signature",
    "key",
    "secret",
    "auth",
    "access_key",
    "password",
    "pwd",
    "ak",
    "sk",
    "x-amz-signature",
    "x-amz-credential",
    "x-amz-security-token",
}
_RETRYABLE_STATUS_CODES = {408, 429, 500, 502, 503, 504}
_NON_PDF_CONTENT_PREFIXES = ("text/html", "application/json", "text/plain", "application/xml", "text/xml")
_SAFE_SEGMENT_RE = re.compile(r"[^A-Za-z0-9._-]+")


class PdfDownloadError(RuntimeError):
    def __init__(
        self,
        message: str,
        *,
        error_code: str,
        attempts: int = 1,
        http_status: int | None = None,
        attempt_errors: list[str] | None = None,
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.attempts = attempts
        self.http_status = http_status
        self.attempt_errors = list(attempt_errors or [])
        self.retryable = retryable


@dataclass(frozen=True)
class PdfValidationResult:
    file_size: int
    sha256: str
    page_count: int
    pdf_version: str


@dataclass(frozen=True)
class DownloadResult:
    url: str
    final_url: str
    saved_path: Path
    attempts: int
    http_status: int
    content_type: str
    file_size: int
    sha256: str
    page_count: int
    pdf_version: str
    elapsed_ms: int
    attempt_errors: list[str] = field(default_factory=list)


def redact_url(url: str) -> str:
    """Strip credentials and sensitive query tokens from URLs for safe logs/API responses."""
    raw = (url or "").strip()
    if not raw:
        return ""
    try:
        parsed = urlparse(raw)
    except Exception:
        return raw[:200]
    netloc = parsed.netloc
    if "@" in netloc:
        userinfo, hostpart = netloc.rsplit("@", 1)
        if ":" in userinfo:
            user, _pwd = userinfo.split(":", 1)
            netloc = f"{user}:***@{hostpart}"
        else:
            netloc = f"***@{hostpart}"
    query = parsed.query
    if query:
        redacted_pairs: list[tuple[str, str]] = []
        for k, v in parse_qsl(query, keep_blank_values=True):
            if k.strip().lower() in _SENSITIVE_QUERY_KEYS:
                redacted_pairs.append((k, "***"))
            else:
                redacted_pairs.append((k, v))
        query = urlencode(redacted_pairs)
    return urlunparse((parsed.scheme, netloc, parsed.path, parsed.params, query, ""))


def validate_http_url(url: str) -> str:
    cleaned = (url or "").strip()
    if not cleaned:
        raise PdfDownloadError(
            "EDOR_URL 为空",
            error_code="EMPTY_URL",
            attempts=0,
            retryable=False,
        )
    parsed = urlparse(cleaned)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        raise PdfDownloadError(
            f"EDOR_URL 协议或域名无效：{redact_url(cleaned)}",
            error_code="INVALID_URL",
            attempts=0,
            retryable=False,
        )
    return cleaned


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate_pdf_file(
    path: Path,
    *,
    label: str = "PDF",
    max_size_bytes: int = 0,
) -> PdfValidationResult:
    if not path.is_file():
        raise ValueError(f"{label}校验失败：文件不存在（{path}）")
    size = path.stat().st_size
    if size <= 0:
        raise ValueError(f"{label}校验失败：文件为空（0 字节）")
    if max_size_bytes > 0 and size > max_size_bytes:
        raise ValueError(
            f"{label}校验失败：文件体积 {size} 字节超过上限 {max_size_bytes} 字节"
        )
    with path.open("rb") as handle:
        head = handle.read(1024)
    if b"%PDF" not in head:
        raise ValueError(f"{label}校验失败：文件头不包含 %PDF 标识")
    try:
        doc = pymupdf.open(str(path))
    except Exception as exc:
        raise ValueError(f"{label}校验失败：PDF 结构损坏无法打开（{type(exc).__name__}）") from exc
    try:
        if doc.is_encrypted and not doc.authenticate(""):
            raise ValueError(f"{label}校验失败：PDF 已加密需要密码")
        if doc.page_count < 1:
            raise ValueError(f"{label}校验失败：PDF 页数为 0")
        try:
            doc.load_page(0)
        except Exception as exc:
            raise ValueError(f"{label}校验失败：首页加载失败（{type(exc).__name__}）") from exc
        version = str((doc.metadata or {}).get("format") or "")
        page_count = int(doc.page_count)
    finally:
        doc.close()
    return PdfValidationResult(
        file_size=size,
        sha256=_sha256_file(path),
        page_count=page_count,
        pdf_version=version,
    )


def require_valid_pdf_file(
    path: Path,
    *,
    label: str = "PDF",
    max_size_bytes: int = 0,
) -> PdfValidationResult:
    return validate_pdf_file(path, label=label, max_size_bytes=max_size_bytes)


def _safe_segment(raw: str, *, fallback: str) -> str:
    cleaned = _SAFE_SEGMENT_RE.sub("_", (raw or "").strip()).strip("._")
    if not cleaned or cleaned in {".", ".."}:
        return fallback
    return cleaned[:120]


def build_new_pdf_storage_path(
    base_dir: Path,
    *,
    yyyy: str,
    mm: str,
    dd: str,
    job_id: str,
    policy_no: str,
) -> Path:
    root = Path(base_dir).resolve()
    safe_yyyy = _safe_segment(yyyy, fallback="0000")
    safe_mm = _safe_segment(mm, fallback="00")
    safe_dd = _safe_segment(dd, fallback="00")
    safe_job = _safe_segment(job_id, fallback="job")
    safe_policy = _safe_segment(policy_no, fallback="policy")
    candidate = (root / safe_yyyy / safe_mm / safe_dd / safe_job / f"{safe_policy}.pdf").resolve()
    if not candidate.is_relative_to(root):
        raise ValueError(f"非法的本地存储路径：{candidate}")
    return candidate


def build_qingcloud_pdf_storage_path(
    base_dir: Path,
    *,
    yyyy: str,
    mm: str,
    dd: str,
    object_identity: str,
    policy_no: str,
) -> Path:
    """Build deterministic local cache path for a downloaded QingCloud PDF, named {policy_no}.pdf."""
    root = Path(base_dir).resolve()
    safe_yyyy = _safe_segment(yyyy, fallback="0000")
    safe_mm = _safe_segment(mm, fallback="00")
    safe_dd = _safe_segment(dd, fallback="00")
    safe_id = _safe_segment((object_identity or "")[:12], fallback="obj")
    safe_policy = _safe_segment(policy_no, fallback="policy")
    candidate = (root / safe_yyyy / safe_mm / safe_dd / safe_id / f"{safe_policy}.pdf").resolve()
    if not candidate.is_relative_to(root):
        raise ValueError(f"非法的青云本地缓存路径：{candidate}")
    return candidate


def _is_non_pdf_content_type(content_type: str) -> bool:
    ctype = (content_type or "").split(";", 1)[0].strip().lower()
    return any(ctype.startswith(prefix) for prefix in _NON_PDF_CONTENT_PREFIXES)


def download_pdf_from_url(
    url: str,
    dest_path: Path,
    *,
    timeout_seconds: float = 30.0,
    max_retries: int = 3,
    retry_backoff_seconds: float = 1.0,
    max_size_mb: int = 100,
    verify_ssl: bool = True,
    client: httpx.Client | None = None,
    sleep_fn: Callable[[float], None] | None = None,
) -> DownloadResult:
    """Download a PDF via HTTP(S), validate it atomically, and persist to dest_path."""
    validated_url = validate_http_url(url)
    safe_url = redact_url(validated_url)
    attempts_limit = max(1, int(max_retries or 1))
    max_size_bytes = max(1, int(max_size_mb or 100)) * 1024 * 1024
    sleeper = sleep_fn or time.sleep
    dest_path = Path(dest_path)
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    part_path = dest_path.with_name(f".{dest_path.name}.{os.getpid()}.part")

    attempt_errors: list[str] = []
    last_http_status: int | None = None
    started_all = time.monotonic()

    owns_client = client is None
    active_client = client or httpx.Client(
        timeout=httpx.Timeout(float(timeout_seconds or 30.0)),
        follow_redirects=True,
        verify=verify_ssl,
    )

    try:
        for attempt in range(1, attempts_limit + 1):
            part_path.unlink(missing_ok=True)
            try:
                with active_client.stream("GET", validated_url) as resp:
                    last_http_status = int(resp.status_code)
                    content_type = str(resp.headers.get("content-type") or "")

                    if last_http_status != 200:
                        retryable = last_http_status in _RETRYABLE_STATUS_CODES
                        msg = f"下载失败（HTTP {last_http_status}）：{safe_url}"
                        attempt_errors.append(f"第{attempt}次: HTTP {last_http_status}")
                        if not retryable or attempt >= attempts_limit:
                            raise PdfDownloadError(
                                msg,
                                error_code="HTTP_ERROR",
                                attempts=attempt,
                                http_status=last_http_status,
                                attempt_errors=attempt_errors,
                                retryable=retryable,
                            )
                        sleeper(max(0.0, float(retry_backoff_seconds)) * (2 ** (attempt - 1)))
                        continue

                    content_len_raw = resp.headers.get("content-length")
                    expected_len: int | None = None
                    if content_len_raw and content_len_raw.strip().isdigit():
                        expected_len = int(content_len_raw.strip())
                        if expected_len > max_size_bytes:
                            raise PdfDownloadError(
                                f"文件大小超限（{expected_len} 字节 > {max_size_bytes} 字节）：{safe_url}",
                                error_code="FILE_TOO_LARGE",
                                attempts=attempt,
                                http_status=last_http_status,
                                attempt_errors=attempt_errors + [f"第{attempt}次: 文件大小超限"],
                                retryable=False,
                            )

                    written = 0
                    with part_path.open("wb") as handle:
                        for chunk in resp.iter_bytes(chunk_size=65536):
                            if not chunk:
                                continue
                            written += len(chunk)
                            if written > max_size_bytes:
                                raise PdfDownloadError(
                                    f"下载流超过大小上限（>{max_size_bytes} 字节）：{safe_url}",
                                    error_code="FILE_TOO_LARGE",
                                    attempts=attempt,
                                    http_status=last_http_status,
                                    attempt_errors=attempt_errors + [f"第{attempt}次: 流大小超限"],
                                    retryable=False,
                                )
                            handle.write(chunk)

                    if expected_len is not None and written != expected_len:
                        err_txt = f"第{attempt}次: 传输不完整（预期 {expected_len} 字节，实际 {written} 字节）"
                        attempt_errors.append(err_txt)
                        if attempt >= attempts_limit:
                            raise PdfDownloadError(
                                f"PDF 下载不完整：{err_txt}",
                                error_code="TRUNCATED_DOWNLOAD",
                                attempts=attempt,
                                http_status=last_http_status,
                                attempt_errors=attempt_errors,
                                retryable=True,
                            )
                        sleeper(max(0.0, float(retry_backoff_seconds)) * (2 ** (attempt - 1)))
                        continue

                    try:
                        validation = validate_pdf_file(
                            part_path,
                            label="目标文档",
                            max_size_bytes=max_size_bytes,
                        )
                    except ValueError as val_exc:
                        non_pdf_page = _is_non_pdf_content_type(content_type)
                        err_txt = f"第{attempt}次: {val_exc}"
                        attempt_errors.append(err_txt)
                        if non_pdf_page or attempt >= attempts_limit:
                            raise PdfDownloadError(
                                str(val_exc),
                                error_code="NON_PDF_RESPONSE" if non_pdf_page else "INVALID_PDF",
                                attempts=attempt,
                                http_status=last_http_status,
                                attempt_errors=attempt_errors,
                                retryable=not non_pdf_page,
                            ) from val_exc
                        sleeper(max(0.0, float(retry_backoff_seconds)) * (2 ** (attempt - 1)))
                        continue

                    os.replace(part_path, dest_path)
                    elapsed_ms = max(0, int((time.monotonic() - started_all) * 1000))
                    return DownloadResult(
                        url=safe_url,
                        final_url=redact_url(str(resp.url)),
                        saved_path=dest_path,
                        attempts=attempt,
                        http_status=last_http_status,
                        content_type=content_type,
                        file_size=validation.file_size,
                        sha256=validation.sha256,
                        page_count=validation.page_count,
                        pdf_version=validation.pdf_version,
                        elapsed_ms=elapsed_ms,
                        attempt_errors=attempt_errors,
                    )

            except PdfDownloadError:
                part_path.unlink(missing_ok=True)
                raise
            except (httpx.TimeoutException, httpx.TransportError) as net_exc:
                part_path.unlink(missing_ok=True)
                err_txt = f"第{attempt}次: {type(net_exc).__name__}: {str(net_exc)[:200]}"
                attempt_errors.append(err_txt)
                if attempt >= attempts_limit:
                    raise PdfDownloadError(
                        f"下载目标文档网络异常（已重试 {attempt} 次）：{err_txt}",
                        error_code="NETWORK_ERROR",
                        attempts=attempt,
                        http_status=last_http_status,
                        attempt_errors=attempt_errors,
                        retryable=True,
                    ) from net_exc
                sleeper(max(0.0, float(retry_backoff_seconds)) * (2 ** (attempt - 1)))
    finally:
        part_path.unlink(missing_ok=True)
        if owns_client:
            active_client.close()

    raise PdfDownloadError(
        "下载目标文档失败",
        error_code="DOWNLOAD_FAILED",
        attempts=attempts_limit,
        http_status=last_http_status,
        attempt_errors=attempt_errors,
        retryable=False,
    )
