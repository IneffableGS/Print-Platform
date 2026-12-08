from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

ARCHIVE_XML = "underwriting.xml"
ARCHIVE_OLD_PDF = "old-platform.pdf"
ARCHIVE_NEW_PDF = "new-platform.pdf"
REQUIRED_XML = ARCHIVE_XML
OLD_PDF = ARCHIVE_OLD_PDF
NEW_PDF = ARCHIVE_NEW_PDF
ARCHIVE_STAGES = ("done", "failed")

# ppf/new/2026/11/18/09/xxx.pdf  or ppf/xml/2026/11/18/09/xxx.xml
_HOURLY_FILE_RE = re.compile(
    r"^(?P<root>.+?)/(?P<yyyy>\d{4})/(?P<mm>\d{2})/(?P<dd>\d{2})/(?P<hh>\d{2})/"
    r"(?P<filename>[^/]+)\.(?P<ext>pdf|xml)$",
    re.IGNORECASE,
)

_ARCHIVE_DIR_RE = re.compile(
    r"^(?P<prefix>.*/)?(?P<stage>done|failed)/"
    r"(?P<yyyy>\d{4})/(?P<mm>\d{2})/(?P<dd>\d{2})/(?P<policy>[^/]+)/(?P<file>[^/]+)?$"
)

_POLICY_DIGITS_RE = re.compile(r"(\d{10,25})")


@dataclass(frozen=True)
class HourlyArtifact:
    channel: str  # new-pdf | old-pdf | xml
    yyyy: str
    mm: str
    dd: str
    hh: str
    policy_no: str
    key: str
    filename: str
    fingerprint: str = ""
    etag: str = ""
    file_size: int = 0
    last_modified: str = ""

    @property
    def date_parts(self) -> tuple[str, str, str]:
        return (self.yyyy, self.mm, self.dd)

    @property
    def pair_key(self) -> tuple[str, str, str, str]:
        # Pair by calendar day + policy (across hours within the day).
        return (self.yyyy, self.mm, self.dd, self.policy_no)


@dataclass(frozen=True)
class PolicyBundle:
    yyyy: str
    mm: str
    dd: str
    policy_no: str
    old_pdf_key: str
    new_pdf_key: str
    xml_key: str | None = None
    hour: str = "00"
    old_source_kind: str = "LOCAL"
    new_source_kind: str = "S3"
    new_pdf_url: str = ""
    oracle_match_count: int = 0
    old_fingerprint: str = ""
    qingcloud_object_identity: str = ""
    qingcloud_etag: str = ""
    qingcloud_file_size: int = 0
    qingcloud_last_modified: str = ""
    qingcloud_bucket: str = ""
    qingcloud_local_path: str = ""

    @property
    def date_parts(self) -> tuple[str, str, str]:
        return (self.yyyy, self.mm, self.dd)


@dataclass(frozen=True)
class PolicyDir:
    stage: str
    yyyy: str
    mm: str
    dd: str
    policy_no: str
    dir_key: str

    @property
    def date_parts(self) -> tuple[str, str, str]:
        return (self.yyyy, self.mm, self.dd)


def _normalize_prefix(prefix: str) -> str:
    value = (prefix or "").strip().lstrip("/")
    if not value:
        return ""
    return value if value.endswith("/") else f"{value}/"


def extract_policy_no_from_filename(filename: str) -> str:
    base = (filename or "").replace("\\", "/").rsplit("/", 1)[-1].strip()
    if not base:
        return ""
    stem = base.rsplit(".", 1)[0].strip() if "." in base else base
    if not stem:
        return ""
    # When filename stem itself is an alphanumeric policy ID (e.g. P2026155082668088 or 8808128324379488),
    # keep the exact stem without stripping leading letters.
    if re.fullmatch(r"[A-Za-z0-9]{4,64}", stem):
        return stem
    match = _POLICY_DIGITS_RE.search(stem)
    if match:
        return match.group(1)
    # Fallback: cleaned stem without punctuation/spaces; empty if unreadable
    cleaned = re.sub(r"[^\w\-]+", "", stem).strip("-_")
    return cleaned


def parse_hourly_artifact(
    key: str,
    *,
    channel: str,
    root: str,
    fingerprint: str = "",
) -> HourlyArtifact | None:
    raw = (key or "").lstrip("/")
    root_n = _normalize_prefix(root).rstrip("/")
    if root_n and not raw.startswith(root_n + "/") and raw != root_n:
        return None
    # Match from root onward
    relative = raw
    match = _HOURLY_FILE_RE.match(relative)
    if not match:
        return None
    # Ensure matched root aligns with configured root (allow exact root path)
    matched_root = match.group("root").rstrip("/")
    if root_n and matched_root != root_n:
        return None
    filename = f"{match.group('filename')}.{match.group('ext')}"
    ext = match.group("ext").lower()
    if channel in {"new-pdf", "old-pdf"} and ext != "pdf":
        return None
    if channel == "xml" and ext != "xml":
        return None
    policy_no = extract_policy_no_from_filename(filename)
    return HourlyArtifact(
        channel=channel,
        yyyy=match.group("yyyy"),
        mm=match.group("mm"),
        dd=match.group("dd"),
        hh=match.group("hh"),
        policy_no=policy_no,
        key=raw,
        filename=filename,
        fingerprint=fingerprint,
    )


def build_verify_result_prefix(
    prefix: str,
    yyyy: str,
    mm: str,
    dd: str,
    policy_no: str,
) -> str:
    """Build S3 output directory prefix for comparison results (e.g. pdf-verify/2026/11/27/{policy}/)."""
    base = _normalize_prefix(prefix) or "pdf-verify/"
    return f"{base}{yyyy}/{mm}/{dd}/{policy_no}/"


def build_stage_prefix(
    prefix: str,
    stage: str,
    yyyy: str,
    mm: str,
    dd: str,
    policy_no: str,
) -> str:
    if stage not in ARCHIVE_STAGES and stage not in {"incoming", "processing", "done", "failed"}:
        raise ValueError(f"unknown stage: {stage}")
    base = _normalize_prefix(prefix)
    return f"{base}{stage}/{yyyy}/{mm}/{dd}/{policy_no}/"


def build_work_prefix(prefix: str, job_id: str, policy_no: str) -> str:
    base = _normalize_prefix(prefix)
    return f"{base}work/{job_id}/{policy_no}/"


def parse_policy_dir_key(key: str, prefix: str = "") -> PolicyDir | None:
    del prefix
    raw = (key or "").lstrip("/")
    match = _ARCHIVE_DIR_RE.match(raw)
    if not match:
        dir_candidate = raw if raw.endswith("/") else f"{raw}/"
        match = _ARCHIVE_DIR_RE.match(f"{dir_candidate}{ARCHIVE_OLD_PDF}")
        if not match:
            return None
    stage = match.group("stage")
    yyyy = match.group("yyyy")
    mm = match.group("mm")
    dd = match.group("dd")
    policy_no = match.group("policy")
    prefix_part = match.group("prefix") or ""
    dir_key = f"{prefix_part}{stage}/{yyyy}/{mm}/{dd}/{policy_no}/"
    return PolicyDir(
        stage=stage,
        yyyy=yyyy,
        mm=mm,
        dd=dd,
        policy_no=policy_no,
        dir_key=dir_key,
    )


@dataclass(frozen=True)
class LocalOldPdf:
    """旧合同只存在本地投递目录，不进入对象存储。"""

    policy_no: str
    path: str
    filename: str
    mtime: float


def scan_local_old_pdfs(directory: Path) -> list[LocalOldPdf]:
    """Read-only scan of PDFs in the local directory (including subdirectories)."""
    if not directory.exists():
        try:
            directory.mkdir(parents=True, exist_ok=True)
        except OSError:
            return []
    found: dict[str, LocalOldPdf] = {}
    for entry in sorted(directory.rglob("*.pdf")):
        if not entry.is_file() or entry.suffix.lower() != ".pdf":
            continue
        rel_parts = {p.lower() for p in entry.relative_to(directory).parts[:-1]}
        if rel_parts & {"done", "failed", "work", "tmp", "pdf-verify", "print-verify"}:
            continue
        policy_no = extract_policy_no_from_filename(entry.name)
        if not policy_no:
            continue
        item = LocalOldPdf(
            policy_no=policy_no,
            path=str(entry.resolve()),
            filename=entry.name,
            mtime=entry.stat().st_mtime,
        )
        prev = found.get(policy_no)
        if prev is None or item.mtime >= prev.mtime:
            found[policy_no] = item
    return sorted(found.values(), key=lambda item: item.policy_no)


def parse_flexible_pdf_key(
    key: str,
    *,
    root: str,
    channel: str,
    fingerprint: str = "",
) -> HourlyArtifact | None:
    """Parse hourly {root}/{yyyy}/{mm}/{dd}/{hh}/{file}.pdf or dated/flat {root}/[yyyy/mm/dd/]{file}.pdf."""
    hourly = parse_hourly_artifact(key, channel=channel, root=root, fingerprint=fingerprint)
    if hourly is not None:
        return hourly
    raw = (key or "").lstrip("/")
    root_n = _normalize_prefix(root)
    if root_n and not raw.startswith(root_n):
        return None
    if not raw.lower().endswith(".pdf"):
        return None
    rel = raw[len(root_n) :] if root_n else raw
    rel_parts = [p for p in rel.split("/") if p]
    if not rel_parts:
        return None
    if any(
        part.lower() in {"done", "failed", "work", "tmp", "pdf-verify", "print-verify"}
        for part in rel_parts[:-1]
    ):
        return None
    filename = rel_parts[-1]
    policy_no = extract_policy_no_from_filename(filename)
    if not policy_no:
        return None
    date_match = re.match(r"^(?P<yyyy>\d{4})/(?P<mm>\d{2})/(?P<dd>\d{2})/", rel)
    if date_match:
        yyyy, mm, dd = date_match.group("yyyy"), date_match.group("mm"), date_match.group("dd")
    else:
        today = datetime.now()
        yyyy, mm, dd = f"{today.year:04d}", f"{today.month:02d}", f"{today.day:02d}"
    return HourlyArtifact(
        channel=channel,
        yyyy=yyyy,
        mm=mm,
        dd=dd,
        hh="00",
        policy_no=policy_no,
        key=raw,
        filename=filename,
        fingerprint=fingerprint,
    )


def compute_qingcloud_object_identity(
    *,
    bucket: str,
    object_key: str,
    etag: str = "",
    file_size: int = 0,
) -> str:
    """Compute a reliable SHA-256 identity for a QingCloud S3 object (never filename alone)."""
    clean_bucket = (bucket or "").strip()
    clean_key = (object_key or "").lstrip("/")
    clean_etag = (etag or "").strip().strip('"')
    size_val = max(0, int(file_size or 0))
    raw = f"{clean_bucket}|{clean_key}|{clean_etag}|{size_val}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def parse_qingcloud_dated_pdf_key(
    key: str,
    *,
    root: str,
    default_yyyy: str,
    default_mm: str,
    default_dd: str,
    channel: str = "old-pdf",
    etag: str = "",
    file_size: int = 0,
    last_modified: str = "",
    fingerprint: str = "",
) -> HourlyArtifact | None:
    """Parse PDF keys under {root}{mm}/{dd}/<any subfolders>/<file>.pdf (or {root}{yyyy}/{mm}/{dd}/...)."""
    raw = (key or "").lstrip("/")
    if not raw or raw.endswith("/") or not raw.lower().endswith(".pdf"):
        return None
    root_n = _normalize_prefix(root)
    if root_n and not raw.startswith(root_n):
        return None
    rel = raw[len(root_n) :] if root_n else raw
    rel_parts = [p for p in rel.split("/") if p]
    if not rel_parts:
        return None
    if any(
        part.lower() in {"done", "failed", "work", "tmp", "pdf-verify", "print-verify"}
        for part in rel_parts[:-1]
    ):
        return None
    filename = rel_parts[-1]
    policy_no = extract_policy_no_from_filename(filename)
    if not policy_no:
        return None

    yyyy, mm, dd, hh = default_yyyy, default_mm, default_dd, "00"
    dir_parts = rel_parts[:-1]
    if (
        len(dir_parts) >= 3
        and len(dir_parts[0]) == 4
        and dir_parts[0].isdigit()
        and len(dir_parts[1]) == 2
        and dir_parts[1].isdigit()
        and len(dir_parts[2]) == 2
        and dir_parts[2].isdigit()
    ):
        yyyy, mm, dd = dir_parts[0], dir_parts[1], dir_parts[2]
        if len(dir_parts) >= 4 and len(dir_parts[3]) == 2 and dir_parts[3].isdigit():
            hh = dir_parts[3]
    elif (
        len(dir_parts) >= 2
        and len(dir_parts[0]) == 2
        and dir_parts[0].isdigit()
        and len(dir_parts[1]) == 2
        and dir_parts[1].isdigit()
        and 1 <= int(dir_parts[0]) <= 12
        and 1 <= int(dir_parts[1]) <= 31
    ):
        mm, dd = dir_parts[0], dir_parts[1]
        if len(dir_parts) >= 3 and len(dir_parts[2]) == 2 and dir_parts[2].isdigit():
            hh = dir_parts[2]

    clean_etag = (etag or "").strip().strip('"')
    fp = fingerprint or (f"{clean_etag}:{int(file_size or 0)}" if clean_etag or file_size else "")
    return HourlyArtifact(
        channel=channel,
        yyyy=yyyy,
        mm=mm,
        dd=dd,
        hh=hh,
        policy_no=policy_no,
        key=raw,
        filename=filename,
        fingerprint=fp,
        etag=clean_etag,
        file_size=max(0, int(file_size or 0)),
        last_modified=(last_modified or "").strip(),
    )


def parse_old_s3_pdf_key(key: str, *, root: str, fingerprint: str = "") -> HourlyArtifact | None:
    """Backward-compatible alias for old-pdf channel flexible parsing."""
    return parse_flexible_pdf_key(key, root=root, channel="old-pdf", fingerprint=fingerprint)


@dataclass(frozen=True)
class ContractIntake:
    """One discovered contract, including a side that cannot be compared."""

    policy_no: str
    yyyy: str
    mm: str
    dd: str
    old_pdf_key: str
    new_pdf_key: str
    old_name: str
    new_name: str
    skip_reason: str
    hour: str = "00"
    old_source_kind: str = "LOCAL"
    old_fingerprint: str = ""
    new_fingerprint: str = ""
    new_source_kind: str = "S3"
    new_pdf_url: str = ""
    oracle_match_count: int = 0
    oracle_warning: str = ""
    duplicate_old_keys: tuple[str, ...] = ()


def _latest_by_policy(artifacts: list[HourlyArtifact], channel: str) -> dict[str, HourlyArtifact]:
    latest: dict[str, HourlyArtifact] = {}
    for art in artifacts:
        if art.channel != channel:
            continue
        prev = latest.get(art.policy_no)
        if prev is None or (art.yyyy, art.mm, art.dd, art.hh) >= (
            prev.yyyy,
            prev.mm,
            prev.dd,
            prev.hh,
        ):
            latest[art.policy_no] = art
    return latest


def intake_contracts(
    new_artifacts: list[HourlyArtifact],
    local_olds: list[LocalOldPdf],
    *,
    s3_olds: list[HourlyArtifact] | None = None,
    old_source_kind: str = "LOCAL",
) -> list[ContractIntake]:
    """Every scanned new or old file becomes one intake row. A missing side is skip_reason."""
    latest_new = _latest_by_policy(new_artifacts, "new-pdf")
    old_entries: dict[str, tuple[str, str, str]] = {}
    if old_source_kind == "S3":
        for art in _latest_by_policy(s3_olds or [], "old-pdf").values():
            old_entries[art.policy_no] = (art.key, art.filename, art.fingerprint)
    else:
        old_by_policy: dict[str, LocalOldPdf] = {}
        for old in local_olds:
            prev = old_by_policy.get(old.policy_no)
            if prev is None or old.mtime >= prev.mtime:
                old_by_policy[old.policy_no] = old
        for pol, old in old_by_policy.items():
            old_entries[pol] = (old.path, old.filename, "")

    today = datetime.now()
    rows: list[ContractIntake] = []
    for policy_no in sorted(set(latest_new) | set(old_entries)):
        new = latest_new.get(policy_no)
        old_entry = old_entries.get(policy_no)
        if new is not None:
            yyyy, mm, dd, hour = new.yyyy, new.mm, new.dd, new.hh
        else:
            yyyy, mm, dd, hour = f"{today.year:04d}", f"{today.month:02d}", f"{today.day:02d}", "00"
        if new is None:
            reason = "MISSING_NEW"
        elif old_entry is None:
            reason = "MISSING_OLD"
        else:
            reason = ""
        rows.append(
            ContractIntake(
                policy_no=policy_no,
                yyyy=yyyy,
                mm=mm,
                dd=dd,
                old_pdf_key=old_entry[0] if old_entry else "",
                new_pdf_key=new.key if new else "",
                old_name=old_entry[1] if old_entry else "",
                new_name=new.filename if new else "",
                skip_reason=reason,
                hour=hour,
                old_source_kind=old_source_kind,
                old_fingerprint=old_entry[2] if old_entry else "",
                new_fingerprint=new.fingerprint if new else "",
            )
        )
    return rows


def pair_new_pdfs_with_local_old(
    new_artifacts: list[HourlyArtifact],
    local_olds: list[LocalOldPdf],
) -> list[PolicyBundle]:
    """Pair QingCloud new PDFs with local old PDFs by policy number.

    Same-day duplicate hours keep the latest hour. Duplicate local files keep
    the newest mtime. XML is not part of the pair. A side missing either file
    is left in place.
    """
    latest: dict[tuple[str, str, str, str], HourlyArtifact] = {}
    for art in new_artifacts:
        if art.channel != "new-pdf":
            continue
        prev = latest.get(art.pair_key)
        if prev is None or art.hh >= prev.hh:
            latest[art.pair_key] = art

    old_by_policy: dict[str, LocalOldPdf] = {}
    for old in local_olds:
        prev = old_by_policy.get(old.policy_no)
        if prev is None or old.mtime >= prev.mtime:
            old_by_policy[old.policy_no] = old

    bundles: list[PolicyBundle] = []
    for (yyyy, mm, dd, policy_no), new in sorted(latest.items()):
        old = old_by_policy.get(policy_no)
        if old is None:
            continue
        bundles.append(
            PolicyBundle(
                yyyy=yyyy,
                mm=mm,
                dd=dd,
                policy_no=policy_no,
                old_pdf_key=old.path,
                new_pdf_key=new.key,
                xml_key=None,
                hour=new.hh,
            )
        )
    return bundles


def assemble_policy_bundles(artifacts: list[HourlyArtifact]) -> list[PolicyBundle]:
    """Require both old+new PDFs for same day+policyNo. XML optional.

    If multiple hours exist for a side, pick the latest hour's object.
    Batch discovery no longer uses this for inbound files; new PDFs come from
    QingCloud and old PDFs come from the local drop folder.
    """
    grouped: dict[tuple[str, str, str, str], dict[str, HourlyArtifact]] = {}
    for art in artifacts:
        bucket = grouped.setdefault(art.pair_key, {})
        prev = bucket.get(art.channel)
        if prev is None or art.hh >= prev.hh:
            bucket[art.channel] = art

    bundles: list[PolicyBundle] = []
    for (yyyy, mm, dd, policy_no), channels in sorted(grouped.items()):
        old = channels.get("old-pdf")
        new = channels.get("new-pdf")
        if not old or not new:
            continue
        xml = channels.get("xml")
        hour = max(old.hh, new.hh)
        bundles.append(
            PolicyBundle(
                yyyy=yyyy,
                mm=mm,
                dd=dd,
                policy_no=policy_no,
                old_pdf_key=old.key,
                new_pdf_key=new.key,
                xml_key=xml.key if xml else None,
                hour=hour,
            )
        )
    return bundles


def validate_policy_match(dir_policy_no: str, xml_cont_no: str) -> bool:
    left = (dir_policy_no or "").strip()
    right = (xml_cont_no or "").strip()
    return bool(left) and left == right


# Backward-compatible aliases used by older tests/helpers
InboundArtifact = HourlyArtifact


def parse_inbound_key(key: str, prefix: str = "") -> HourlyArtifact | None:
    """Legacy helper — prefer parse_hourly_artifact with explicit root/channel."""
    del prefix
    for channel, marker in (
        ("new-pdf", "/new/"),
        ("old-pdf", "/old/"),
        ("xml", "/xml/"),
    ):
        if marker in f"/{key}":
            # Infer root as everything before /yyyy/
            match = re.search(
                r"^(?P<root>.+)/(?P<yyyy>\d{4})/(?P<mm>\d{2})/(?P<dd>\d{2})/(?P<hh>\d{2})/",
                key.lstrip("/"),
            )
            if not match:
                return None
            return parse_hourly_artifact(key, channel=channel, root=match.group("root") + "/")
    return None
