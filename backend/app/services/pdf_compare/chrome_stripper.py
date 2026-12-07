"""Zero-model multi-page normalized-coordinate chrome stripper (headers, footers, page numbers, sidebars).

Purely deterministic O(P * B) clustering across 4..300+ pages:
- Only inspects marginal zones (top/bottom 11%, left/right 10%); body content is NEVER stripped.
- Protects business entities / policy numbers appearing inside headers via `protectedBusiness=True`
  so cross-version header tampering is NEVER silently swallowed.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
import re
from typing import Any

from app.services.pdf_compare.normalize import (
    INSURER_ENTITY_RE,
    critical_tokens,
    is_margin_sidebar_text,
    is_marginal_chrome_box,
    is_page_footer,
    normalize_text,
)

_NUM_PLACEHOLDER_RE = re.compile(r"\d+")
_PURE_PAGE_NUM_RE = re.compile(r"^\s*(?:[-—–·(\[]\s*)?\d{1,4}(?:\s*[-—–·)\]])?\s*$")


@dataclass(frozen=True)
class ChromeRegion:
    role: str  # "header" | "footer" | "page_number" | "margin_sidebar"
    cluster_id: str
    page_number: int
    bbox_pdf: tuple[float, float, float, float]
    raw_text: str
    norm_text: str
    doc_frequency: int
    protected_business: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "role": self.role,
            "clusterId": self.cluster_id,
            "pageNumber": self.page_number,
            "bboxPdf": [round(v, 2) for v in self.bbox_pdf],
            "rawText": self.raw_text,
            "normText": self.norm_text,
            "docFrequency": self.doc_frequency,
            "protectedBusiness": self.protected_business,
        }


def _zone_of_box(
    bbox: list[float] | tuple[float, float, float, float] | None,
    page_size: tuple[float, float],
) -> str:
    if not bbox or len(bbox) < 4:
        return ""
    pw, ph = page_size
    if pw <= 0 or ph <= 0:
        return ""
    x0, y0, x1, y1 = float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3])
    if (y1 / ph) <= 0.11:
        return "top"
    if (y0 / ph) >= 0.89:
        return "bottom"
    if (x1 / pw) <= 0.10:
        return "left"
    if (x0 / pw) >= 0.90:
        return "right"
    return ""


def _template_sig(norm_text: str) -> str:
    if not norm_text:
        return ""
    return _NUM_PLACEHOLDER_RE.sub("#", norm_text)[:48]


def _is_protected_business_chrome(raw_text: str, norm_text: str, role: str) -> bool:
    """Running headers containing insurer name or long policy/contract IDs remain protected against silent tampering."""
    if role == "page_number":
        return False
    if INSURER_ENTITY_RE.search(norm_text):
        return True
    toks = critical_tokens(raw_text)
    if toks.get("ids") or toks.get("amounts"):
        return True
    return False


def identify_document_chrome(pages: list[dict[str, Any]]) -> dict[int, list[ChromeRegion]]:
    """Identify repeating marginal headers/footers/page-numbers/sidebars across a document."""
    page_count = len(pages)
    if page_count == 0:
        return {}

    # Collect marginal candidate observations: cluster_key -> list[(page_no, block_idx, zone, bbox, text, norm)]
    clusters: dict[tuple[str, int, int, int, str], list[tuple[int, int, str, tuple[float, float, float, float], str, str]]] = {}
    explicit_hits: list[tuple[int, int, str, tuple[float, float, float, float], str, str]] = []

    for page in pages:
        pno = int(page.get("pageNumber") or 0)
        pw = float(page.get("width") or 0.0)
        ph = float(page.get("height") or 0.0)
        if pw <= 0 or ph <= 0:
            continue
        pg_size = (pw, ph)
        for b_idx, blk in enumerate(page.get("blocks") or []):
            bbox = blk.get("bbox")
            text = str(blk.get("text") or "").strip()
            norm = str(blk.get("norm") or normalize_text(text))
            if not bbox or len(bbox) < 4 or not norm or len(norm) > 80:
                continue
            zone = _zone_of_box(bbox, pg_size)
            if not zone:
                continue
            box_t = (float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3]))
            if is_page_footer(norm, bbox=bbox, page_size=pg_size) or is_margin_sidebar_text(norm, bbox=bbox, page_size=pg_size):
                explicit_hits.append((pno, b_idx, zone, box_t, text, norm))
            sig = _template_sig(norm)
            if not sig:
                continue
            key = (
                zone,
                int(round((box_t[0] / pw) * 20.0)),
                int(round((box_t[1] / ph) * 25.0)),
                int(round((box_t[3] / ph) * 25.0)),
                sig,
            )
            clusters.setdefault(key, []).append((pno, b_idx, zone, box_t, text, norm))

    min_freq = max(3, int(math.ceil(0.25 * page_count))) if page_count >= 4 else page_count + 1
    results: dict[int, list[ChromeRegion]] = {}
    marked: set[tuple[int, int]] = set()

    # 1. Multi-page normalized coordinate frequency clusters
    cluster_seq = 0
    for key, obs in clusters.items():
        distinct_pages = sorted({o[0] for o in obs})
        freq = len(distinct_pages)
        # Also accept >=3 consecutive pages of monotonically incrementing bare numbers in top/bottom zone
        is_seq_page_num = False
        if freq >= 3 and key[0] in {"top", "bottom"} and all(_PURE_PAGE_NUM_RE.fullmatch(o[4]) for o in obs):
            nums = [int(re.findall(r"\d+", o[4])[0]) for o in sorted(obs, key=lambda x: x[0])]
            is_seq_page_num = all(nums[k] == nums[k - 1] + 1 for k in range(1, len(nums)))

        if freq < min_freq and not is_seq_page_num:
            continue
        cluster_seq += 1
        cid = f"CHROME-{cluster_seq:03d}"
        zone = key[0]
        for pno, b_idx, _z, box_t, text, norm in obs:
            if (pno, b_idx) in marked:
                continue
            marked.add((pno, b_idx))
            if is_seq_page_num or is_page_footer(norm, bbox=box_t, page_size=(1.0, 1.0)):
                role = "margin_sidebar" if zone in {"left", "right"} else "page_number"
            elif zone == "top":
                role = "header"
            elif zone == "bottom":
                role = "footer"
            else:
                role = "margin_sidebar"
            region = ChromeRegion(
                role=role,
                cluster_id=cid,
                page_number=pno,
                bbox_pdf=box_t,
                raw_text=text,
                norm_text=norm,
                doc_frequency=freq,
                protected_business=_is_protected_business_chrome(text, norm, role),
            )
            results.setdefault(pno, []).append(region)

    # 2. Explicit marginal page-number / sidebar hits (covers <4-page docs or unique marginal counters)
    for pno, b_idx, zone, box_t, text, norm in explicit_hits:
        if (pno, b_idx) in marked:
            continue
        marked.add((pno, b_idx))
        role = "margin_sidebar" if zone in {"left", "right"} or is_margin_sidebar_text(norm) else "page_number"
        region = ChromeRegion(
            role=role,
            cluster_id="CHROME-EXPLICIT",
            page_number=pno,
            bbox_pdf=box_t,
            raw_text=text,
            norm_text=norm,
            doc_frequency=1,
            protected_business=False,
        )
        results.setdefault(pno, []).append(region)

    return results


def annotate_document_chrome(pages: list[dict[str, Any]]) -> dict[int, list[ChromeRegion]]:
    """Annotate pages, blocks, and clauses in-place with non-destructive chrome metadata."""
    by_page = identify_document_chrome(pages)
    for page in pages:
        pno = int(page.get("pageNumber") or 0)
        regions = by_page.get(pno) or []
        page["chromeRegions"] = [r.to_dict() for r in regions]
        if not regions:
            continue
        reg_boxes = [(r.bbox_pdf, r) for r in regions]
        pw = float(page.get("width") or 0.0)
        ph = float(page.get("height") or 0.0)
        for blk in page.get("blocks") or []:
            bb = blk.get("bbox")
            if not bb or len(bb) < 4 or not is_marginal_chrome_box(bb, (pw, ph)):
                continue
            bx0, by0, bx1, by1 = float(bb[0]), float(bb[1]), float(bb[2]), float(bb[3])
            matched_reg: ChromeRegion | None = None
            for rbox, reg in reg_boxes:
                if (
                    abs(bx0 - rbox[0]) <= 3.0
                    and abs(by0 - rbox[1]) <= 3.0
                    and abs(bx1 - rbox[2]) <= 3.0
                    and abs(by1 - rbox[3]) <= 3.0
                ):
                    matched_reg = reg
                    break
            if matched_reg is not None:
                blk["isChrome"] = True
                blk["chromeRole"] = matched_reg.role
                blk["chromeProtectedBusiness"] = matched_reg.protected_business
                for cl in blk.get("clauses") or []:
                    cl["isChrome"] = True
                    cl["chromeRole"] = matched_reg.role
                    cl["chromeProtectedBusiness"] = matched_reg.protected_business
    return by_page
