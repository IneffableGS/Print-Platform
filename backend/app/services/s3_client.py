from __future__ import annotations

import hashlib
from pathlib import Path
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
)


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
        self._lock = threading.RLock()

    def configured(self) -> bool:
        return self._configured

    def put(self, key: str, data: bytes) -> None:
        with self._lock:
            self.objects[key.lstrip("/")] = data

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
        base = _normalize_prefix(prefix)
        meta: dict[str, str] = {}
        with self._lock:
            items = list(self.objects.items())
        for key, data in sorted(items):
            if not base or key.startswith(base):
                meta[key] = f"{hashlib.md5(data).hexdigest()}:{len(data)}"
        return meta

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

    def move_dir(self, src_dir_key: str, dst_dir_key: str) -> None:
        src = src_dir_key if src_dir_key.endswith("/") else f"{src_dir_key}/"
        dst = dst_dir_key if dst_dir_key.endswith("/") else f"{dst_dir_key}/"
        with self._lock:
            moving = {key: value for key, value in self.objects.items() if key.startswith(src)}
            if not moving:
                raise FileNotFoundError(src)
            for key, value in moving.items():
                suffix = key[len(src) :]
                self.objects[f"{dst}{suffix}"] = value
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
        base = _normalize_prefix(prefix)
        meta: dict[str, str] = {}
        for key in self._all_keys():
            if not base or key.startswith(base):
                meta[key] = self.object_fingerprint(key)
        return meta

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
            kwargs: dict = {
                "service_name": "s3",
                "region_name": self.settings.s3_region or None,
                "aws_access_key_id": self.settings.s3_access_key_id,
                "aws_secret_access_key": self.settings.s3_secret_access_key,
            }
            if endpoint:
                kwargs["endpoint_url"] = endpoint
            if self.settings.s3_force_path_style:
                kwargs["config"] = Config(s3={"addressing_style": "path"})
            self._client = boto3.client(**kwargs)
            return self._client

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
        client = self._get_client()
        base = _normalize_prefix(prefix)
        meta: dict[str, str] = {}
        token = None
        while True:
            kwargs = {"Bucket": self.settings.s3_bucket, "Prefix": base}
            if token:
                kwargs["ContinuationToken"] = token
            resp = client.list_objects_v2(**kwargs)
            for item in resp.get("Contents") or []:
                etag = str(item.get("ETag") or "").strip('"')
                size = int(item.get("Size") or 0)
                meta[item["Key"]] = f"{etag}:{size}"
            if not resp.get("IsTruncated"):
                break
            token = resp.get("NextContinuationToken")
        return meta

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
