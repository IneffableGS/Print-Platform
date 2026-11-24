from __future__ import annotations

from pathlib import Path
from typing import Protocol

from app.core.config import Settings
from app.services.s3_layout import (
    InboundArtifact,
    PolicyDir,
    parse_inbound_key,
    parse_policy_dir_key,
)


class S3Storage(Protocol):
    def configured(self) -> bool: ...

    def list_inbound_artifacts(self, date_prefix: str | None = None) -> list[InboundArtifact]: ...

    def list_policy_dirs(self, stage: str, date_prefix: str | None = None) -> list[PolicyDir]: ...

    def list_objects(self, dir_key: str) -> list[str]: ...

    def download(self, key: str, dest: Path) -> None: ...

    def upload_bytes(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None: ...

    def move_object(self, src_key: str, dst_key: str) -> None: ...

    def move_dir(self, src_dir_key: str, dst_dir_key: str) -> None: ...

    def exists(self, key: str) -> bool: ...


class FakeS3Storage:
    def __init__(self, prefix: str = "print-verify/", *, configured: bool = True) -> None:
        self.prefix = prefix if prefix.endswith("/") else f"{prefix}/"
        self._configured = configured
        self.objects: dict[str, bytes] = {}

    def configured(self) -> bool:
        return self._configured

    def put(self, key: str, data: bytes) -> None:
        self.objects[key.lstrip("/")] = data

    def exists(self, key: str) -> bool:
        return key.lstrip("/") in self.objects

    def list_objects(self, dir_key: str) -> list[str]:
        base = dir_key if dir_key.endswith("/") else f"{dir_key}/"
        names: list[str] = []
        for key in self.objects:
            if key.startswith(base):
                rest = key[len(base) :]
                if rest and "/" not in rest:
                    names.append(rest)
        return sorted(names)

    def list_inbound_artifacts(self, date_prefix: str | None = None) -> list[InboundArtifact]:
        needle = f"{self.prefix}inbound/"
        date_prefix = date_prefix.strip("/") if date_prefix else None
        found: list[InboundArtifact] = []
        for key in self.objects:
            if not key.startswith(needle):
                continue
            art = parse_inbound_key(key, self.prefix)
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
        for key in self.objects:
            if not key.startswith(needle):
                continue
            parsed = parse_policy_dir_key(key, self.prefix)
            if parsed is None or parsed.stage != stage:
                continue
            found[parsed.dir_key] = parsed
        return sorted(found.values(), key=lambda item: item.dir_key)

    def download(self, key: str, dest: Path) -> None:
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
        if src not in self.objects:
            raise FileNotFoundError(src)
        self.objects[dst] = self.objects.pop(src)

    def move_dir(self, src_dir_key: str, dst_dir_key: str) -> None:
        src = src_dir_key if src_dir_key.endswith("/") else f"{src_dir_key}/"
        dst = dst_dir_key if dst_dir_key.endswith("/") else f"{dst_dir_key}/"
        moving = {key: value for key, value in self.objects.items() if key.startswith(src)}
        if not moving:
            raise FileNotFoundError(src)
        for key, value in moving.items():
            suffix = key[len(src) :]
            self.objects[f"{dst}{suffix}"] = value
            del self.objects[key]


class BotoS3Storage:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.prefix = settings.s3_prefix if settings.s3_prefix.endswith("/") else f"{settings.s3_prefix}/"
        self._client = None

    def configured(self) -> bool:
        return bool(
            self.settings.s3_bucket
            and self.settings.s3_access_key_id
            and self.settings.s3_secret_access_key
        )

    def _get_client(self):
        if self._client is not None:
            return self._client
        import boto3
        from botocore.config import Config

        kwargs: dict = {
            "service_name": "s3",
            "region_name": self.settings.s3_region or None,
            "aws_access_key_id": self.settings.s3_access_key_id,
            "aws_secret_access_key": self.settings.s3_secret_access_key,
        }
        if self.settings.s3_endpoint_url:
            kwargs["endpoint_url"] = self.settings.s3_endpoint_url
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

    def list_inbound_artifacts(self, date_prefix: str | None = None) -> list[InboundArtifact]:
        client = self._get_client()
        needle = f"{self.prefix}inbound/"
        found: dict[str, InboundArtifact] = {}
        token = None
        while True:
            kwargs = {"Bucket": self.settings.s3_bucket, "Prefix": needle}
            if token:
                kwargs["ContinuationToken"] = token
            resp = client.list_objects_v2(**kwargs)
            for item in resp.get("Contents") or []:
                art = parse_inbound_key(item["Key"], self.prefix)
                if art is None:
                    continue
                if date_prefix and "/".join(art.date_parts) != date_prefix.strip("/"):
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
