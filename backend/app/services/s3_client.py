from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timezone
import hashlib
from pathlib import Path
import re
import threading
from typing import Protocol
from urllib.parse import urlparse

from app.core.config import Settings
from app.services.s3_layout import (
    HourlyArtifact,
    PolicyDir,
    _normalize_prefix,
    parse_flexible_pdf_key,
    parse_hourly_artifact,
    parse_policy_dir_key,
    parse_qingcloud_dated_pdf_key,
)


@dataclass(frozen=True)
class S3ObjectMeta:
    key: str
    etag: str
    size: int
    last_modified: str = ""

    @property
    def fingerprint(self) -> str:
        return f"{self.etag}:{self.size}"


def normalize_s3_endpoint_url(raw: str) -> str:
    """Ensure QingCloud/MinIO endpoints carry a scheme; bare hosts break boto3."""
    value = (raw or "").strip()
    if not value:
        return ""
    if "://" not in value:
        value = f"https://{value}"
    parsed = urlparse(value)
    if not parsed.scheme or not parsed.netloc:
        return value
    # Drop trailing slash for boto3 endpoint_url consistency
    return value.rstrip("/")


def s3_config_gaps(settings: Settings) -> list[str]:
    """Return missing/invalid S3 env field names (no secret values)."""
    gaps: list[str] = []
    if not (settings.s3_endpoint_url or "").strip():
        gaps.append("S3_ENDPOINT_URL")
    if not (settings.s3_access_key_id or "").strip():
        gaps.append("S3_ACCESS_KEY_ID")
    if not (settings.s3_secret_access_key or "").strip():
        gaps.append("S3_SECRET_ACCESS_KEY")
    if not (settings.s3_bucket or "").strip():
        gaps.append("S3_BUCKET")
    return gaps


def classify_s3_error(
    exc: BaseException,
    *,
    endpoint: str = "",
    bucket: str = "",
) -> tuple[str, str, bool]:
    """Classify S3/botocore exceptions into (error_code, diagnostic_message, is_connectivity_error).

    Preserves the original exception message (including endpoint URL) while appending
    actionable root-cause diagnostics so operators can distinguish firewall/proxy/DNS/TLS/auth faults.
    """
    raw_msg = str(exc or "").strip()
    exc_name = type(exc).__name__
    lower = f"{exc_name} {raw_msg}".lower()
    ep_hint = f"（endpoint={normalize_s3_endpoint_url(endpoint) or '未配置'}"
    if bucket:
        ep_hint += f", bucket={bucket}"
    ep_hint += "）"

    if "connecttimeout" in lower or "connect timeout" in lower:
        return (
            "S3_CONNECT_TIMEOUT",
            f"青云对象存储连接超时{ep_hint}：请检查网络路由、防火墙/安全组放行或代理配置（必要时开启 S3_BYPASS_PROXY=true）。原始错误：{raw_msg}",
            True,
        )
    if "readtimeout" in lower or "read timeout" in lower or "timed out" in lower:
        return (
            "S3_READ_TIMEOUT",
            f"青云对象存储读取超时{ep_hint}：对象存储响应缓慢或链路抖动，可检查网络质量或调大 S3_READ_TIMEOUT_SECONDS。原始错误：{raw_msg}",
            True,
        )
    if "proxy" in lower:
        return (
            "S3_PROXY_ERROR",
            f"青云对象存储代理连接异常{ep_hint}：请检查系统 HTTP(S)_PROXY/NO_PROXY 或设置 S3_BYPASS_PROXY=true 直连内网对象存储。原始错误：{raw_msg}",
            True,
        )
    if "ssl" in lower or "certificate" in lower or "tls" in lower:
        return (
            "S3_SSL_ERROR",
            f"青云对象存储 TLS/SSL 证书校验失败{ep_hint}：请配置私有 CA 证书路径 S3_CA_BUNDLE 或按需确认 S3_VERIFY_SSL。原始错误：{raw_msg}",
            True,
        )
    if (
        "endpointconnectionerror" in lower
        or "could not connect to the endpoint" in lower
        or "connection refused" in lower
        or "nameresolutionerror" in lower
        or "failed to resolve" in lower
        or "getaddrinfo failed" in lower
        or "network is unreachable" in lower
        or "no route to host" in lower
    ):
        return (
            "S3_ENDPOINT_UNREACHABLE",
            f"青云对象存储地址不可达{ep_hint}：请核对 S3_ENDPOINT_URL、内网 DNS 解析及目标端口连通性。原始错误：{raw_msg}",
            True,
        )
    if (
        "accessdenied" in lower
        or "invalidaccesskeyid" in lower
        or "signaturedoesnotmatch" in lower
        or "forbidden" in lower
        or "(403)" in lower
    ):
        return (
            "S3_AUTH_ERROR",
            f"青云对象存储鉴权失败{ep_hint}：请核对 S3_ACCESS_KEY_ID / S3_SECRET_ACCESS_KEY 及 Bucket 读写权限。原始错误：{raw_msg}",
            False,
        )
    if "nosuchbucket" in lower or "(404)" in lower:
        return (
            "S3_BUCKET_NOT_FOUND",
            f"青云对象存储 Bucket 不存在或路径配置错误{ep_hint}：请核对 S3_BUCKET 与 S3_FORCE_PATH_STYLE。原始错误：{raw_msg}",
            False,
        )
    return (
        "S3_ERROR",
        f"青云对象存储访问异常{ep_hint}：{exc_name}: {raw_msg}" if raw_msg else f"青云对象存储访问异常{ep_hint}：{exc_name}",
        False,
    )


def is_s3_connectivity_error(exc: BaseException) -> bool:
    """Return True if exc indicates S3 network/timeout/DNS/TLS/proxy unreachability."""
    _, _, is_conn = classify_s3_error(exc)
    return is_conn


class S3Storage(Protocol):
    def configured(self) -> bool: ...

    def list_hourly_artifacts(
        self,
        *,
        channel: str,
        root: str,
        date_prefix: str | None = None,
    ) -> list[HourlyArtifact]: ...

    def list_prefix_keys(self, prefix: str) -> list[str]: ...

    def list_prefix_meta(self, prefix: str) -> dict[str, str]: ...

    def list_prefix_objects(self, prefix: str) -> list[S3ObjectMeta]: ...

    def object_fingerprint(self, key: str) -> str: ...

    def list_policy_dirs(self, stage: str, date_prefix: str | None = None) -> list[PolicyDir]: ...

    def list_objects(self, dir_key: str) -> list[str]: ...

    def download(self, key: str, dest: Path) -> None: ...

    def upload_bytes(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None: ...

    def move_object(self, src_key: str, dst_key: str) -> None: ...

    def move_dir(self, src_dir_key: str, dst_dir_key: str) -> None: ...

    def exists(self, key: str) -> bool: ...


class FakeS3Storage:
    subprocess_capable: bool = False

    def __init__(self, prefix: str = "pdf-verify/", *, configured: bool = True) -> None:
        self.prefix = _normalize_prefix(prefix) or "pdf-verify/"
        self._configured = configured
        self.objects: dict[str, bytes] = {}
        self._modified: dict[str, str] = {}
        self._lock = threading.RLock()

    def configured(self) -> bool:
        return self._configured

    def put(self, key: str, data: bytes, *, last_modified: datetime | None = None) -> None:
        with self._lock:
            key = key.lstrip("/")
            self.objects[key] = data
            self._modified[key] = last_modified.isoformat() if last_modified else ""

    def exists(self, key: str) -> bool:
        with self._lock:
            return key.lstrip("/") in self.objects

    def list_objects(self, dir_key: str) -> list[str]:
        base = dir_key if dir_key.endswith("/") else f"{dir_key}/"
        names: list[str] = []
        with self._lock:
            keys = list(self.objects.keys())
        for key in keys:
            if key.startswith(base):
                rest = key[len(base) :]
                if rest and "/" not in rest:
                    names.append(rest)
        return sorted(names)

    def list_prefix_keys(self, prefix: str) -> list[str]:
        base = _normalize_prefix(prefix)
        with self._lock:
            keys = list(self.objects.keys())
        return sorted(key for key in keys if not base or key.startswith(base))

    def list_prefix_meta(self, prefix: str) -> dict[str, str]:
        return {obj.key: obj.fingerprint for obj in self.list_prefix_objects(prefix)}

    def list_prefix_objects(self, prefix: str) -> list[S3ObjectMeta]:
        base = _normalize_prefix(prefix)
        out: list[S3ObjectMeta] = []
        with self._lock:
            items = [(key, data, self._modified.get(key, "")) for key, data in self.objects.items()]
        for key, data, modified in sorted(items):
            if not base or key.startswith(base):
                out.append(
                    S3ObjectMeta(
                        key=key,
                        etag=hashlib.md5(data).hexdigest(),
                        size=len(data),
                        last_modified=modified,
                    )
                )
        return out

    def object_fingerprint(self, key: str) -> str:
        with self._lock:
            data = self.objects.get(key.lstrip("/"))
        if data is None:
            return ""
        return f"{hashlib.md5(data).hexdigest()}:{len(data)}"

    def list_hourly_artifacts(
        self,
        *,
        channel: str,
        root: str,
        date_prefix: str | None = None,
    ) -> list[HourlyArtifact]:
        root_n = _normalize_prefix(root)
        date_prefix = date_prefix.strip("/") if date_prefix else None
        found: list[HourlyArtifact] = []
        with self._lock:
            items = list(self.objects.items())
        for key, data in items:
            if root_n and not key.startswith(root_n):
                continue
            fp = f"{hashlib.md5(data).hexdigest()}:{len(data)}"
            art = parse_hourly_artifact(key, channel=channel, root=root_n, fingerprint=fp)
            if art is None:
                continue
            if date_prefix and "/".join(art.date_parts) != date_prefix:
                continue
            found.append(art)
        return sorted(found, key=lambda item: item.key)

    def list_policy_dirs(self, stage: str, date_prefix: str | None = None) -> list[PolicyDir]:
        needle = f"{self.prefix}{stage}/"
        if date_prefix:
            date_prefix = date_prefix.strip("/")
            needle = f"{self.prefix}{stage}/{date_prefix}/"
        found: dict[str, PolicyDir] = {}
        with self._lock:
            keys = list(self.objects.keys())
        for key in keys:
            if not key.startswith(needle):
                continue
            parsed = parse_policy_dir_key(key, self.prefix)
            if parsed is None or parsed.stage != stage:
                continue
            found[parsed.dir_key] = parsed
        return sorted(found.values(), key=lambda item: item.dir_key)

    def download(self, key: str, dest: Path) -> None:
        with self._lock:
            data = self.objects.get(key.lstrip("/"))
        if data is None:
            raise FileNotFoundError(key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)

    def upload_bytes(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None:
        del content_type
        self.put(key, data)

    def move_object(self, src_key: str, dst_key: str) -> None:
        src = src_key.lstrip("/")
        dst = dst_key.lstrip("/")
        with self._lock:
            if src not in self.objects:
                raise FileNotFoundError(src)
            self.objects[dst] = self.objects.pop(src)
            self._modified[dst] = self._modified.pop(src, "")

    def move_dir(self, src_dir_key: str, dst_dir_key: str) -> None:
        src = src_dir_key if src_dir_key.endswith("/") else f"{src_dir_key}/"
        dst = dst_dir_key if dst_dir_key.endswith("/") else f"{dst_dir_key}/"
        with self._lock:
            moving = {key: value for key, value in self.objects.items() if key.startswith(src)}
            if not moving:
                raise FileNotFoundError(src)
            for key, value in moving.items():
                suffix = key[len(src) :]
                new_key = f"{dst}{suffix}"
                self.objects[new_key] = value
                self._modified[new_key] = self._modified.pop(key, "")
                del self.objects[key]


class DiskS3Storage:
    """File-backed local S3 storage safe for multi-process ProcessPoolExecutor workers."""

    subprocess_capable: bool = True

    def __init__(
        self,
        root_dir: Path,
        prefix: str = "pdf-verify/",
        *,
        configured: bool = True,
    ) -> None:
        self.root_dir = Path(root_dir).resolve()
        self.root_dir.mkdir(parents=True, exist_ok=True)
        self.prefix = _normalize_prefix(prefix) or "pdf-verify/"
        self._configured = configured

    def configured(self) -> bool:
        return self._configured

    def _file_for_key(self, key: str) -> Path:
        clean = "/".join(part for part in key.lstrip("/").split("/") if part and part != "..")
        return self.root_dir / clean

    def _all_keys(self) -> list[str]:
        if not self.root_dir.is_dir():
            return []
        keys: list[str] = []
        for path in self.root_dir.rglob("*"):
            if path.is_file() and not path.name.endswith(".part"):
                keys.append(path.relative_to(self.root_dir).as_posix())
        return sorted(keys)

    def put(self, key: str, data: bytes) -> None:
        dest = self._file_for_key(key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)

    def exists(self, key: str) -> bool:
        return self._file_for_key(key).is_file()

    def list_objects(self, dir_key: str) -> list[str]:
        base = dir_key.lstrip("/")
        if base and not base.endswith("/"):
            base = f"{base}/"
        names: list[str] = []
        for key in self._all_keys():
            if key.startswith(base):
                rest = key[len(base) :]
                if rest and "/" not in rest:
                    names.append(rest)
        return sorted(names)

    def list_prefix_keys(self, prefix: str) -> list[str]:
        base = _normalize_prefix(prefix)
        return [key for key in self._all_keys() if not base or key.startswith(base)]

    def object_fingerprint(self, key: str) -> str:
        fpath = self._file_for_key(key)
        if not fpath.is_file():
            return ""
        data = fpath.read_bytes()
        return f"{hashlib.md5(data).hexdigest()}:{len(data)}"

    def list_prefix_meta(self, prefix: str) -> dict[str, str]:
        return {obj.key: obj.fingerprint for obj in self.list_prefix_objects(prefix)}

    def list_prefix_objects(self, prefix: str) -> list[S3ObjectMeta]:
        base = _normalize_prefix(prefix)
        out: list[S3ObjectMeta] = []
        for key in self._all_keys():
            if not base or key.startswith(base):
                fpath = self._file_for_key(key)
                if not fpath.is_file():
                    continue
                data = fpath.read_bytes()
                mtime_iso = datetime.fromtimestamp(
                    fpath.stat().st_mtime, tz=timezone.utc
                ).isoformat().replace("+00:00", "Z")
                out.append(
                    S3ObjectMeta(
                        key=key,
                        etag=hashlib.md5(data).hexdigest(),
                        size=len(data),
                        last_modified=mtime_iso,
                    )
                )
        return out

    def list_hourly_artifacts(
        self,
        *,
        channel: str,
        root: str,
        date_prefix: str | None = None,
    ) -> list[HourlyArtifact]:
        root_n = _normalize_prefix(root)
        date_prefix = date_prefix.strip("/") if date_prefix else None
        found: list[HourlyArtifact] = []
        for key in self._all_keys():
            if root_n and not key.startswith(root_n):
                continue
            art = parse_hourly_artifact(
                key,
                channel=channel,
                root=root_n,
                fingerprint=self.object_fingerprint(key),
            )
            if art is None:
                continue
            if date_prefix and "/".join(art.date_parts) != date_prefix:
                continue
            found.append(art)
        return sorted(found, key=lambda item: item.key)

    def list_policy_dirs(self, stage: str, date_prefix: str | None = None) -> list[PolicyDir]:
        needle = f"{self.prefix}{stage}/"
        if date_prefix:
            needle = f"{self.prefix}{stage}/{date_prefix.strip('/')}/"
        found: dict[str, PolicyDir] = {}
        for key in self._all_keys():
            if not key.startswith(needle):
                continue
            parsed = parse_policy_dir_key(key, self.prefix)
            if parsed is not None and parsed.stage == stage:
                found[parsed.dir_key] = parsed
        return sorted(found.values(), key=lambda item: item.dir_key)

    def download(self, key: str, dest: Path) -> None:
        src = self._file_for_key(key)
        if not src.is_file():
            raise FileNotFoundError(key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(src.read_bytes())

    def upload_bytes(
        self, key: str, data: bytes, content_type: str = "application/octet-stream"
    ) -> None:
        del content_type
        self.put(key, data)

    def move_object(self, src_key: str, dst_key: str) -> None:
        src = self._file_for_key(src_key)
        if not src.is_file():
            raise FileNotFoundError(src_key)
        dst = self._file_for_key(dst_key)
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(src.read_bytes())
        src.unlink(missing_ok=True)

    def move_dir(self, src_dir_key: str, dst_dir_key: str) -> None:
        src = src_dir_key.lstrip("/")
        if not src.endswith("/"):
            src = f"{src}/"
        dst = dst_dir_key.lstrip("/")
        if not dst.endswith("/"):
            dst = f"{dst}/"
        keys = [k for k in self._all_keys() if k.startswith(src)]
        if not keys:
            raise FileNotFoundError(src)
        for key in keys:
            suffix = key[len(src) :]
            self.move_object(key, f"{dst}{suffix}")


class BotoS3Storage:
    subprocess_capable: bool = True

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.prefix = _normalize_prefix(settings.s3_prefix) or "pdf-verify/"
        self._client = None
        self._client_lock = threading.Lock()

    def configured(self) -> bool:
        # 青云/私有化对象存储必须有 endpoint + bucket + 密钥，缺一不可。
        return not s3_config_gaps(self.settings)

    def _get_client(self):
        if self._client is not None:
            return self._client
        with self._client_lock:
            if self._client is not None:
                return self._client
            import boto3
            from botocore.config import Config

            endpoint = normalize_s3_endpoint_url(self.settings.s3_endpoint_url)
            cfg_kwargs: dict = {
                "connect_timeout": max(1.0, self.settings.s3_connect_timeout_seconds),
                "read_timeout": max(1.0, self.settings.s3_read_timeout_seconds),
                "retries": {"total_max_attempts": max(1, self.settings.s3_max_attempts), "mode": "standard"},
            }
            if self.settings.s3_force_path_style:
                cfg_kwargs["s3"] = {"addressing_style": "path"}
            kwargs: dict = {
                "service_name": "s3",
                "region_name": self.settings.s3_region or None,
                "aws_access_key_id": self.settings.s3_access_key_id,
                "aws_secret_access_key": self.settings.s3_secret_access_key,
                "config": Config(**cfg_kwargs),
                "verify": self.settings.s3_ca_bundle.strip() or None,
            }
            if endpoint:
                kwargs["endpoint_url"] = endpoint
            self._client = boto3.client(**kwargs)
            return self._client

    def test_connection(self, prefix: str = "") -> dict:
        import time as _time

        endpoint = normalize_s3_endpoint_url(self.settings.s3_endpoint_url)
        probe_prefix = _normalize_prefix(prefix) if prefix else ""
        if not self.configured():
            gaps = s3_config_gaps(self.settings)
            return {
                "ok": False,
                "root": probe_prefix,
                "endpoint": endpoint,
                "bucket": self.settings.s3_bucket,
                "latencyMs": 0,
                "errorCode": "S3_NOT_CONFIGURED",
                "error": f"青云对象存储配置缺失：{', '.join(gaps)}",
                "connectTimeoutSeconds": float(
                    getattr(self.settings, "s3_connect_timeout_seconds", 10.0) or 10.0
                ),
                "maxAttempts": int(getattr(self.settings, "s3_max_attempts", 3) or 3),
            }
        started = _time.monotonic()
        try:
            self._get_client().list_objects_v2(
                Bucket=self.settings.s3_bucket,
                Prefix=probe_prefix,
                MaxKeys=1,
            )
            return {
                "ok": True,
                "root": probe_prefix,
                "endpoint": endpoint,
                "bucket": self.settings.s3_bucket,
                "latencyMs": max(0, int((_time.monotonic() - started) * 1000)),
                "errorCode": "",
                "error": "",
                "connectTimeoutSeconds": float(
                    getattr(self.settings, "s3_connect_timeout_seconds", 10.0) or 10.0
                ),
                "maxAttempts": int(getattr(self.settings, "s3_max_attempts", 3) or 3),
            }
        except Exception as exc:  # noqa: BLE001
            err_code, diag_msg, _ = classify_s3_error(
                exc, endpoint=endpoint, bucket=self.settings.s3_bucket
            )
            return {
                "ok": False,
                "root": probe_prefix,
                "endpoint": endpoint,
                "bucket": self.settings.s3_bucket,
                "latencyMs": max(0, int((_time.monotonic() - started) * 1000)),
                "errorCode": err_code,
                "error": diag_msg[:500],
                "connectTimeoutSeconds": float(
                    getattr(self.settings, "s3_connect_timeout_seconds", 10.0) or 10.0
                ),
                "maxAttempts": int(getattr(self.settings, "s3_max_attempts", 3) or 3),
            }

    def exists(self, key: str) -> bool:
        client = self._get_client()
        try:
            client.head_object(Bucket=self.settings.s3_bucket, Key=key.lstrip("/"))
            return True
        except Exception:
            return False

    def list_objects(self, dir_key: str) -> list[str]:
        client = self._get_client()
        base = dir_key if dir_key.endswith("/") else f"{dir_key}/"
        names: list[str] = []
        token = None
        while True:
            kwargs = {"Bucket": self.settings.s3_bucket, "Prefix": base, "Delimiter": "/"}
            if token:
                kwargs["ContinuationToken"] = token
            resp = client.list_objects_v2(**kwargs)
            for item in resp.get("Contents") or []:
                key = item["Key"]
                rest = key[len(base) :]
                if rest and "/" not in rest:
                    names.append(rest)
            if not resp.get("IsTruncated"):
                break
            token = resp.get("NextContinuationToken")
        return sorted(names)

    def list_prefix_keys(self, prefix: str) -> list[str]:
        return sorted(self.list_prefix_meta(prefix).keys())

    def list_prefix_meta(self, prefix: str) -> dict[str, str]:
        return {obj.key: obj.fingerprint for obj in self.list_prefix_objects(prefix)}

    def list_prefix_objects(self, prefix: str) -> list[S3ObjectMeta]:
        client = self._get_client()
        base = _normalize_prefix(prefix)
        out: list[S3ObjectMeta] = []
        token = None
        while True:
            kwargs = {"Bucket": self.settings.s3_bucket, "Prefix": base}
            if token:
                kwargs["ContinuationToken"] = token
            resp = client.list_objects_v2(**kwargs)
            for item in resp.get("Contents") or []:
                etag = str(item.get("ETag") or "").strip('"')
                size = int(item.get("Size") or 0)
                lm = item.get("LastModified")
                lm_str = (
                    lm.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
                    if isinstance(lm, datetime)
                    else str(lm or "")
                )
                out.append(
                    S3ObjectMeta(
                        key=str(item["Key"]),
                        etag=etag,
                        size=size,
                        last_modified=lm_str,
                    )
                )
            if not resp.get("IsTruncated"):
                break
            token = resp.get("NextContinuationToken")
        out.sort(key=lambda obj: obj.key)
        return out

    def object_fingerprint(self, key: str) -> str:
        client = self._get_client()
        try:
            resp = client.head_object(Bucket=self.settings.s3_bucket, Key=key.lstrip("/"))
            etag = str(resp.get("ETag") or "").strip('"')
            size = int(resp.get("ContentLength") or 0)
            return f"{etag}:{size}"
        except Exception:
            return ""

    def list_hourly_artifacts(
        self,
        *,
        channel: str,
        root: str,
        date_prefix: str | None = None,
    ) -> list[HourlyArtifact]:
        client = self._get_client()
        root_n = _normalize_prefix(root)
        needle = root_n
        if date_prefix:
            needle = f"{root_n}{date_prefix.strip('/')}/"
        found: dict[str, HourlyArtifact] = {}
        token = None
        while True:
            kwargs = {"Bucket": self.settings.s3_bucket, "Prefix": needle}
            if token:
                kwargs["ContinuationToken"] = token
            resp = client.list_objects_v2(**kwargs)
            for item in resp.get("Contents") or []:
                etag = str(item.get("ETag") or "").strip('"')
                size = int(item.get("Size") or 0)
                art = parse_hourly_artifact(
                    item["Key"],
                    channel=channel,
                    root=root_n,
                    fingerprint=f"{etag}:{size}",
                )
                if art is None:
                    continue
                found[art.key] = art
            if not resp.get("IsTruncated"):
                break
            token = resp.get("NextContinuationToken")
        return sorted(found.values(), key=lambda item: item.key)

    def list_policy_dirs(self, stage: str, date_prefix: str | None = None) -> list[PolicyDir]:
        client = self._get_client()
        needle = f"{self.prefix}{stage}/"
        if date_prefix:
            needle = f"{self.prefix}{stage}/{date_prefix.strip('/')}/"
        found: dict[str, PolicyDir] = {}
        token = None
        while True:
            kwargs = {"Bucket": self.settings.s3_bucket, "Prefix": needle}
            if token:
                kwargs["ContinuationToken"] = token
            resp = client.list_objects_v2(**kwargs)
            for item in resp.get("Contents") or []:
                parsed = parse_policy_dir_key(item["Key"], self.prefix)
                if parsed and parsed.stage == stage:
                    found[parsed.dir_key] = parsed
            if not resp.get("IsTruncated"):
                break
            token = resp.get("NextContinuationToken")
        return sorted(found.values(), key=lambda item: item.dir_key)

    def download(self, key: str, dest: Path) -> None:
        dest.parent.mkdir(parents=True, exist_ok=True)
        self._get_client().download_file(self.settings.s3_bucket, key.lstrip("/"), str(dest))

    def upload_bytes(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None:
        self._get_client().put_object(
            Bucket=self.settings.s3_bucket,
            Key=key.lstrip("/"),
            Body=data,
            ContentType=content_type,
        )

    def move_object(self, src_key: str, dst_key: str) -> None:
        client = self._get_client()
        src = src_key.lstrip("/")
        dst = dst_key.lstrip("/")
        client.copy_object(
            Bucket=self.settings.s3_bucket,
            CopySource={"Bucket": self.settings.s3_bucket, "Key": src},
            Key=dst,
        )
        client.delete_object(Bucket=self.settings.s3_bucket, Key=src)

    def move_dir(self, src_dir_key: str, dst_dir_key: str) -> None:
        client = self._get_client()
        src = src_dir_key if src_dir_key.endswith("/") else f"{src_dir_key}/"
        dst = dst_dir_key if dst_dir_key.endswith("/") else f"{dst_dir_key}/"
        token = None
        keys: list[str] = []
        while True:
            kwargs = {"Bucket": self.settings.s3_bucket, "Prefix": src}
            if token:
                kwargs["ContinuationToken"] = token
            resp = client.list_objects_v2(**kwargs)
            for item in resp.get("Contents") or []:
                keys.append(item["Key"])
            if not resp.get("IsTruncated"):
                break
            token = resp.get("NextContinuationToken")
        if not keys:
            raise FileNotFoundError(src)
        for key in keys:
            suffix = key[len(src) :]
            self.move_object(key, f"{dst}{suffix}")


def build_s3_storage(settings: Settings) -> S3Storage:
    return BotoS3Storage(settings)


def _prefix_meta_map(storage: S3Storage, root_n: str) -> dict[str, str]:
    if hasattr(storage, "list_prefix_meta"):
        return storage.list_prefix_meta(root_n)
    return {k: "" for k in storage.list_prefix_keys(root_n)}


def collect_day_artifacts(
    storage: S3Storage,
    settings: Settings,
    date_prefix: str,
    *,
    exclude_prefixes: list[str] | None = None,
) -> list[HourlyArtifact]:
    """List new-contract PDFs on QingCloud (hourly, dated, or flat under s3_new_pdf_root)."""
    root_n = _normalize_prefix(settings.s3_new_pdf_root)
    blocked: list[str] = []
    for raw_ex in [settings.resolved_old_s3_root, settings.s3_prefix, *(exclude_prefixes or [])]:
        ex_n = _normalize_prefix(raw_ex)
        # Only exclude sub-prefixes nested strictly inside root_n (e.g. pdf/old/ under pdf/).
        if ex_n and ex_n != root_n and (not root_n or ex_n.startswith(root_n)):
            if ex_n not in blocked:
                blocked.append(ex_n)

    def _is_excluded(k: str) -> bool:
        norm_k = k.lstrip("/")
        return any(norm_k.startswith(b) for b in blocked)

    hourly = storage.list_hourly_artifacts(
        channel="new-pdf", root=root_n, date_prefix=date_prefix
    )
    by_key = {art.key: art for art in hourly if not _is_excluded(art.key)}
    # Also accept flat / dated keys under pdf/ (or other configured root), not only …/HH/…
    for key, fp in _prefix_meta_map(storage, root_n).items():
        if key in by_key or _is_excluded(key):
            continue
        parsed = parse_flexible_pdf_key(key, root=root_n, channel="new-pdf", fingerprint=fp)
        if parsed is None:
            continue
        if date_prefix and re_has_date(parsed.key, root_n):
            if "/".join(parsed.date_parts) != date_prefix.strip("/"):
                continue
        by_key[parsed.key] = parsed
    return sorted(by_key.values(), key=lambda item: item.key)


def collect_day_old_artifacts(
    storage: S3Storage,
    old_root: str,
    date_prefix: str | None = None,
) -> list[HourlyArtifact]:
    """List old-contract PDFs on QingCloud under old_root (hourly, dated, or flat prefix)."""
    root_n = _normalize_prefix(old_root)
    hourly = storage.list_hourly_artifacts(
        channel="old-pdf", root=root_n, date_prefix=date_prefix
    )
    by_key = {art.key: art for art in hourly}
    # Also scan flat or date-prefixed PDFs under old_root that do not carry /HH/ subdirs.
    for key, fp in _prefix_meta_map(storage, root_n).items():
        if key in by_key:
            continue
        parsed = parse_flexible_pdf_key(key, root=root_n, channel="old-pdf", fingerprint=fp)
        if parsed is None:
            continue
        if date_prefix and re_has_date(parsed.key, root_n):
            if "/".join(parsed.date_parts) != date_prefix.strip("/"):
                continue
        by_key[parsed.key] = parsed
    return sorted(by_key.values(), key=lambda item: item.key)


def re_has_date(key: str, root_n: str) -> bool:
    rel = key[len(root_n) :] if root_n and key.startswith(root_n) else key
    parts = rel.split("/")
    return (
        len(parts) >= 4
        and len(parts[0]) == 4
        and parts[0].isdigit()
        and len(parts[1]) == 2
        and parts[1].isdigit()
        and len(parts[2]) == 2
        and parts[2].isdigit()
    )


def collect_old_platform_pdfs(
    storage: S3Storage,
    root: str,
    date_prefix: str | None = None,
    *,
    exclude_prefixes: list[str] | None = None,
) -> tuple[list[HourlyArtifact], list[str], dict[str, list[HourlyArtifact]]]:
    """List old-platform PDFs on QingCloud and track unreadable/duplicate policy keys.

    Returns (latest_artifacts, unreadable_keys, duplicates_by_policy).
    """
    root_n = _normalize_prefix(root)
    blocked: list[str] = []
    for raw_ex in exclude_prefixes or []:
        ex_n = _normalize_prefix(raw_ex)
        if ex_n and ex_n != root_n and (not root_n or ex_n.startswith(root_n)):
            if ex_n not in blocked:
                blocked.append(ex_n)

    def _is_excluded(k: str) -> bool:
        norm_k = k.lstrip("/")
        return any(norm_k.startswith(b) for b in blocked)

    clean_date = date_prefix.strip("/") if date_prefix else None
    meta_map = _prefix_meta_map(storage, root_n)
    unreadable_keys: list[str] = []
    grouped: dict[str, list[HourlyArtifact]] = {}

    for key, fp in sorted(meta_map.items()):
        if _is_excluded(key):
            continue
        if not key.lower().endswith(".pdf"):
            continue
        parsed = parse_flexible_pdf_key(key, root=root_n, channel="old-pdf", fingerprint=fp)
        if parsed is None:
            # Check if it failed due to unreadable filename (as opposed to ignored system subdir)
            rel = key[len(root_n) :] if root_n and key.startswith(root_n) else key
            rel_parts = [p for p in rel.split("/") if p]
            if rel_parts and not any(
                part.lower() in {"done", "failed", "work", "tmp", "pdf-verify", "print-verify"}
                for part in rel_parts[:-1]
            ):
                unreadable_keys.append(key)
            continue
        if clean_date and re_has_date(parsed.key, root_n):
            if "/".join(parsed.date_parts) != clean_date:
                continue
        grouped.setdefault(parsed.policy_no, []).append(parsed)

    latest: list[HourlyArtifact] = []
    duplicates_by_policy: dict[str, list[HourlyArtifact]] = {}
    for policy_no in sorted(grouped):
        candidates = sorted(
            grouped[policy_no],
            key=lambda art: (art.yyyy, art.mm, art.dd, art.hh, art.key),
        )
        latest.append(candidates[-1])
        if len(candidates) > 1:
            duplicates_by_policy[policy_no] = candidates

    return latest, unreadable_keys, duplicates_by_policy


def _prefix_objects(storage: S3Storage, prefix: str) -> list[S3ObjectMeta]:
    if hasattr(storage, "list_prefix_objects"):
        return list(storage.list_prefix_objects(prefix))
    meta = _prefix_meta_map(storage, prefix)
    out: list[S3ObjectMeta] = []
    for key, fp in sorted(meta.items()):
        etag = ""
        size = 0
        if ":" in fp:
            etag, size_raw = fp.rsplit(":", 1)
            size = int(size_raw) if size_raw.isdigit() else 0
        out.append(S3ObjectMeta(key=key, etag=etag, size=size, last_modified=""))
    return out


def resolve_qingcloud_date_scan_prefix(
    root: str,
    *,
    target_yyyy: str,
    target_mm: str,
    target_dd: str,
    explicit_prefix: str | None = None,
) -> tuple[str, str, str, str]:
    """Resolve effective S3 prefix for scanning QingCloud ppf/new/{mm}/{dd}/ (all subfolders).

    Supports:
    - None / empty -> ``{root}{target_mm}/{target_dd}/``
    - ``mm/dd`` -> ``{root}{mm}/{dd}/``
    - ``yyyy/mm/dd`` or ``yyyy-mm-dd`` -> ``{root}{mm}/{dd}/`` (preserving yyyy)
    - Explicit S3 prefix such as ``ppf/new/12/08/`` or ``ppf/new/12/08/09/`` -> used directly
    """
    root_n = _normalize_prefix(root) or "ppf/new/"
    raw = (explicit_prefix or "").strip()
    if not raw:
        return f"{root_n}{target_mm}/{target_dd}/", target_yyyy, target_mm, target_dd

    stripped = raw.strip("/")
    m_ymd = re.fullmatch(r"(\d{4})[-/](\d{2})[-/](\d{2})", stripped)
    if m_ymd:
        yyyy, mm, dd = m_ymd.group(1), m_ymd.group(2), m_ymd.group(3)
        return f"{root_n}{mm}/{dd}/", yyyy, mm, dd

    m_md = re.fullmatch(r"(\d{2})[-/](\d{2})", stripped)
    if m_md:
        mm, dd = m_md.group(1), m_md.group(2)
        return f"{root_n}{mm}/{dd}/", target_yyyy, mm, dd

    eff = _normalize_prefix(raw)
    yyyy, mm, dd = target_yyyy, target_mm, target_dd
    m_in_ymd = re.search(r"(?:^|/)(\d{4})/(\d{2})/(\d{2})(?:/|$)", eff)
    if m_in_ymd:
        yyyy, mm, dd = m_in_ymd.group(1), m_in_ymd.group(2), m_in_ymd.group(3)
    else:
        m_in_md = re.search(r"(?:^|/)(\d{2})/(\d{2})(?:/|$)", eff)
        if m_in_md and 1 <= int(m_in_md.group(1)) <= 12 and 1 <= int(m_in_md.group(2)) <= 31:
            mm, dd = m_in_md.group(1), m_in_md.group(2)
    return eff, yyyy, mm, dd


def collect_qingcloud_date_pdfs(
    storage: S3Storage,
    root: str,
    *,
    target_yyyy: str,
    target_mm: str,
    target_dd: str,
    explicit_prefix: str | None = None,
    exclude_prefixes: list[str] | None = None,
    cutoff: datetime | None = None,
    date_layout: str = "day",
) -> tuple[list[HourlyArtifact], list[str], dict[str, list[HourlyArtifact]], str]:
    """Recursively scan QingCloud ppf/new/{mm}/{dd}/ and ALL its subfolders for PDFs.

    Returns ``(latest_artifacts, unreadable_keys, duplicates_by_policy, effective_scan_prefix)``.
    """
    root_n = _normalize_prefix(root) or "ppf/new/"
    scan_prefix, eff_yyyy, eff_mm, eff_dd = resolve_qingcloud_date_scan_prefix(
        root_n,
        target_yyyy=target_yyyy,
        target_mm=target_mm,
        target_dd=target_dd,
        explicit_prefix=explicit_prefix,
    )
    full_date = f"{eff_yyyy}/{eff_mm}/{eff_dd}"
    today = cutoff is not None and full_date == cutoff.strftime("%Y/%m/%d")
    scan_prefixes = [scan_prefix]
    if cutoff is not None and scan_prefix == f"{root_n}{eff_mm}/{eff_dd}/":
        if date_layout == "year_month_hour":
            scan_prefix = f"{root_n}{eff_yyyy}/{eff_mm}/"
            scan_prefixes = [scan_prefix]
        else:
            scan_prefixes.append(f"{root_n}{full_date}/")

    blocked: list[str] = []
    for raw_ex in exclude_prefixes or []:
        ex_n = _normalize_prefix(raw_ex)
        if ex_n and ex_n != root_n:
            if ex_n not in blocked:
                blocked.append(ex_n)

    def _is_excluded(k: str) -> bool:
        norm_k = k.lstrip("/")
        return any(norm_k.startswith(b) for b in blocked)

    objects = (obj for prefix in scan_prefixes for obj in _prefix_objects(storage, prefix))
    unreadable_keys: list[str] = []
    grouped: dict[str, list[HourlyArtifact]] = {}

    for obj in objects:
        if _is_excluded(obj.key):
            continue
        if obj.key.endswith("/") or not obj.key.lower().endswith(".pdf"):
            continue
        parse_root = root_n if obj.key.startswith(root_n) else scan_prefix
        parsed = parse_qingcloud_dated_pdf_key(
            obj.key,
            root=parse_root,
            default_yyyy=eff_yyyy,
            default_mm=eff_mm,
            default_dd=eff_dd,
            channel="old-pdf",
            etag=obj.etag,
            file_size=obj.size,
            last_modified=obj.last_modified,
            fingerprint=obj.fingerprint,
        )
        if parsed is None:
            rel = obj.key[len(scan_prefix) :] if obj.key.startswith(scan_prefix) else obj.key
            rel_parts = [p for p in rel.split("/") if p]
            if rel_parts and not any(
                part.lower() in {"done", "failed", "work", "tmp", "pdf-verify", "print-verify"}
                for part in rel_parts[:-1]
            ):
                unreadable_keys.append(obj.key)
            continue
        if cutoff is not None:
            policy_no = obj.key.rsplit("/", 1)[-1][:-4]
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,199}", policy_no):
                unreadable_keys.append(obj.key)
                continue
            if obj.last_modified:
                modified = datetime.fromisoformat(obj.last_modified.replace("Z", "+00:00"))
                if modified > cutoff:
                    continue
                modified_local = modified.astimezone(cutoff.tzinfo)
                relative_key = obj.key.removeprefix(parse_root)
                if not re.match(r"\d{4}/", relative_key) and modified_local.year != int(eff_yyyy):
                    continue
            if date_layout == "year_month_hour":
                hour_dir, _, remainder = obj.key[len(scan_prefix):].partition("/")
                if not re.fullmatch(r"[01]\d|2[0-3]", hour_dir) or not remainder:
                    continue
                if not obj.last_modified:
                    raise ValueError("按月/小时保存的青云对象缺少 LastModified，无法确定所属日期")
                if modified_local.strftime("%Y/%m/%d") != full_date:
                    continue
                parsed = replace(parsed, yyyy=eff_yyyy, mm=eff_mm, dd=eff_dd, hh=hour_dir)
            if "/".join(parsed.date_parts) != full_date or full_date > cutoff.strftime("%Y/%m/%d"):
                continue
            if today and int(parsed.hh) > cutoff.hour:
                continue
            parsed = replace(parsed, policy_no=policy_no)
        grouped.setdefault(parsed.policy_no, []).append(parsed)

    latest: list[HourlyArtifact] = []
    duplicates_by_policy: dict[str, list[HourlyArtifact]] = {}
    for policy_no in sorted(grouped):
        candidates = sorted(
            grouped[policy_no],
            key=lambda art: (art.last_modified, art.yyyy, art.mm, art.dd, art.hh, art.key),
        )
        latest.append(candidates[-1])
        if len(candidates) > 1:
            duplicates_by_policy[policy_no] = candidates

    return latest, unreadable_keys, duplicates_by_policy, scan_prefix
