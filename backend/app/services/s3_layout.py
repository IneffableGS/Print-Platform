from __future__ import annotations

import re
from dataclasses import dataclass

INBOUND_CHANNELS = ("xml", "old-pdf", "new-pdf")
ARCHIVE_STAGES = ("done", "failed")
WORK_STAGE = "work"

ARCHIVE_XML = "underwriting.xml"
ARCHIVE_OLD_PDF = "old-platform.pdf"
ARCHIVE_NEW_PDF = "new-platform.pdf"

# Backward-compatible aliases used by verify/pipeline archive naming
REQUIRED_XML = ARCHIVE_XML
OLD_PDF = ARCHIVE_OLD_PDF
NEW_PDF = ARCHIVE_NEW_PDF

_INBOUND_FILE_RE = re.compile(
    r"^(?P<prefix>.*/)?inbound/(?P<channel>xml|old-pdf|new-pdf)/"
    r"(?P<yyyy>\d{4})/(?P<mm>\d{2})/(?P<dd>\d{2})/"
    r"(?P<policy>[^/]+)\.(?P<ext>xml|pdf)$",
    re.IGNORECASE,
)

_ARCHIVE_DIR_RE = re.compile(
    r"^(?P<prefix>.*/)?(?P<stage>done|failed)/"
    r"(?P<yyyy>\d{4})/(?P<mm>\d{2})/(?P<dd>\d{2})/(?P<policy>[^/]+)/(?P<file>[^/]+)?$"
)


@dataclass(frozen=True)
class InboundArtifact:
    channel: str
    yyyy: str
    mm: str
    dd: str
    policy_no: str
    key: str

    @property
    def date_parts(self) -> tuple[str, str, str]:
        return (self.yyyy, self.mm, self.dd)

    @property
    def pair_key(self) -> tuple[str, str, str, str]:
        return (self.yyyy, self.mm, self.dd, self.policy_no)


@dataclass(frozen=True)
class PolicyBundle:
    """A ready-to-run contract: both PDFs present; XML optional."""

    yyyy: str
    mm: str
    dd: str
    policy_no: str
    old_pdf_key: str
    new_pdf_key: str
    xml_key: str | None = None

    @property
    def date_parts(self) -> tuple[str, str, str]:
        return (self.yyyy, self.mm, self.dd)


@dataclass(frozen=True)
class PolicyDir:
    """Archive/work directory under done|failed|legacy incoming."""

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


def parse_inbound_key(key: str, prefix: str = "") -> InboundArtifact | None:
    del prefix  # keys are absolute under logical layout
    raw = (key or "").lstrip("/")
    match = _INBOUND_FILE_RE.match(raw)
    if not match:
        return None
    channel = match.group("channel").lower()
    ext = match.group("ext").lower()
    if channel == "xml" and ext != "xml":
        return None
    if channel in {"old-pdf", "new-pdf"} and ext != "pdf":
        return None
    return InboundArtifact(
        channel=channel,
        yyyy=match.group("yyyy"),
        mm=match.group("mm"),
        dd=match.group("dd"),
        policy_no=match.group("policy"),
        key=raw,
    )


def build_inbound_key(
    prefix: str,
    channel: str,
    yyyy: str,
    mm: str,
    dd: str,
    policy_no: str,
) -> str:
    if channel not in INBOUND_CHANNELS:
        raise ValueError(f"unknown inbound channel: {channel}")
    base = _normalize_prefix(prefix)
    ext = "xml" if channel == "xml" else "pdf"
    return f"{base}inbound/{channel}/{yyyy}/{mm}/{dd}/{policy_no}.{ext}"


def build_work_prefix(prefix: str, job_id: str, policy_no: str) -> str:
    base = _normalize_prefix(prefix)
    return f"{base}work/{job_id}/{policy_no}/"


def build_stage_prefix(
    prefix: str,
    stage: str,
    yyyy: str,
    mm: str,
    dd: str,
    policy_no: str,
) -> str:
    if stage not in ARCHIVE_STAGES and stage != "processing":
        # processing kept for backward-compatible tests/helpers
        if stage not in {"incoming", "processing", "done", "failed"}:
            raise ValueError(f"unknown stage: {stage}")
    base = _normalize_prefix(prefix)
    return f"{base}{stage}/{yyyy}/{mm}/{dd}/{policy_no}/"


def parse_policy_dir_key(key: str, prefix: str = "") -> PolicyDir | None:
    """Parse done/failed (or legacy incoming) directory keys."""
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


def assemble_policy_bundles(artifacts: list[InboundArtifact]) -> list[PolicyBundle]:
    """Keep only contracts that have both old and new PDFs. XML is optional."""
    grouped: dict[tuple[str, str, str, str], dict[str, str]] = {}
    for art in artifacts:
        bucket = grouped.setdefault(art.pair_key, {})
        bucket[art.channel] = art.key
    bundles: list[PolicyBundle] = []
    for (yyyy, mm, dd, policy_no), channels in sorted(grouped.items()):
        old_key = channels.get("old-pdf")
        new_key = channels.get("new-pdf")
        if not old_key or not new_key:
            continue
        bundles.append(
            PolicyBundle(
                yyyy=yyyy,
                mm=mm,
                dd=dd,
                policy_no=policy_no,
                old_pdf_key=old_key,
                new_pdf_key=new_key,
                xml_key=channels.get("xml"),
            )
        )
    return bundles


def validate_policy_match(dir_policy_no: str, xml_cont_no: str) -> bool:
    left = (dir_policy_no or "").strip()
    right = (xml_cont_no or "").strip()
    return bool(left) and left == right
