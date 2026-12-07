"""LogicalDocument Intermediate Representation (IR) decoupling physical page extraction from comparison."""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any

from app.services.pdf_compare.chrome_stripper import ChromeRegion, annotate_document_chrome
from app.services.pdf_compare.normalize import normalize_text

_SECTION_ANCHOR_RE = re.compile(
    r"^(?:"
    r"第[一二三四五六七八九十百零0-9]+[条章节部分款]|"
    r"附表[一二三四五六七八九十0-9]*|"
    r"(?:Article|Section|Clause)\s+\d+(?:\.\d+)*|"
    r"[一二三四五六七八九十]+[、.．]\s*[\u4e00-\u9fff]{2,16}|"
    r"(?:保险责任|责任免除|特别约定|投保提示|重要提示|现金价值表|利益演示表|客户服务指南|受益人)"
    r")",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class PhysicalSegment:
    page_number: int
    page_size: tuple[float, float]
    bbox_pdf: tuple[float, float, float, float]
    char_start: int
    char_end: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "pageNumber": self.page_number,
            "bboxPdf": [round(v, 2) for v in self.bbox_pdf],
            "charRange": [self.char_start, self.char_end],
        }


@dataclass
class LogicalUnit:
    unit_id: str
    text: str
    norm: str
    segments: list[PhysicalSegment]
    font: str = ""
    size: float = 0.0
    font_keys: list[str] = field(default_factory=list)
    colors: list[str] = field(default_factory=list)
    bold: bool = False
    pua_mappings: list[dict[str, Any]] = field(default_factory=list)
    section_anchor: str = ""

    @property
    def first_page(self) -> int:
        return self.segments[0].page_number if self.segments else 0

    @property
    def last_page(self) -> int:
        return self.segments[-1].page_number if self.segments else 0

    @property
    def primary_bbox(self) -> list[float] | None:
        return list(self.segments[0].bbox_pdf) if self.segments else None

    @property
    def primary_page_size(self) -> tuple[float, float]:
        return self.segments[0].page_size if self.segments else (0.0, 0.0)


@dataclass
class LogicalSection:
    section_id: str
    anchor_title: str
    anchor_norm: str
    start_page: int
    end_page: int
    units: list[LogicalUnit] = field(default_factory=list)


@dataclass
class LogicalDocument:
    sha256: str
    page_count: int
    chrome_by_page: dict[int, list[ChromeRegion]]
    sections: list[LogicalSection]
    protected_chrome_units: list[dict[str, Any]] = field(default_factory=list)
    total_body_units: int = 0
    total_chrome_regions: int = 0


def _detect_section_anchor(text: str) -> str:
    stripped = (text or "").strip()
    if not stripped or len(stripped) > 64:
        return ""
    m = _SECTION_ANCHOR_RE.match(stripped)
    if not m:
        return ""
    return stripped[:32]


def _inside_any_box(bbox: list[float] | None, boxes: list[list[float]]) -> bool:
    if not bbox or len(bbox) < 4 or not boxes:
        return False
    cx = (float(bbox[0]) + float(bbox[2])) * 0.5
    cy = (float(bbox[1]) + float(bbox[3])) * 0.5
    for box in boxes:
        if len(box) >= 4 and box[0] - 2.0 <= cx <= box[2] + 2.0 and box[1] - 2.0 <= cy <= box[3] + 2.0:
            return True
    return False


def build_logical_document(
    doc_dict: dict[str, Any],
    *,
    verified_table_boxes: dict[int, list[list[float]]] | None = None,
) -> LogicalDocument:
    """Build a clean LogicalDocument IR separating body sections, chrome regions, and table exclusions."""
    pages = list(doc_dict.get("pages") or [])
    chrome_by_page = annotate_document_chrome(pages)
    vbox_map = verified_table_boxes or {}

    sections: list[LogicalSection] = []
    cur_sec = LogicalSection(
        section_id="SEC-000",
        anchor_title="__DOC_HEAD__",
        anchor_norm="__doc_head__",
        start_page=int(pages[0]["pageNumber"]) if pages else 0,
        end_page=int(pages[0]["pageNumber"]) if pages else 0,
    )
    sections.append(cur_sec)

    protected_chrome: list[dict[str, Any]] = []
    unit_seq = 0

    for page in pages:
        pno = int(page.get("pageNumber") or 0)
        pg_size = (float(page.get("width") or 0.0), float(page.get("height") or 0.0))
        tbl_boxes = vbox_map.get(pno)
        if tbl_boxes is None:
            tbl_boxes = [
                t["bbox"]
                for t in (page.get("tables") or [])
                if t.get("bbox") and not bool(t.get("boundaryUncertain"))
            ]

        for blk in page.get("blocks") or []:
            if blk.get("isChrome"):
                if blk.get("chromeProtectedBusiness"):
                    protected_chrome.append(
                        {
                            "pageNumber": pno,
                            "pageSize": pg_size,
                            "text": str(blk.get("text") or ""),
                            "norm": str(blk.get("norm") or ""),
                            "bbox": blk.get("bbox"),
                            "chromeRole": blk.get("chromeRole") or "header",
                        }
                    )
                continue

            clauses = blk.get("clauses") or []
            items = clauses if clauses else [blk]
            for item in items:
                if item.get("isChrome"):
                    continue
                bbox = item.get("bbox")
                if tbl_boxes and _inside_any_box(bbox, tbl_boxes):
                    continue
                text = str(item.get("text") or "")
                norm = str(item.get("norm") or normalize_text(text))
                if not norm:
                    continue

                anchor = _detect_section_anchor(text)
                if anchor and cur_sec.units:
                    cur_sec = LogicalSection(
                        section_id=f"SEC-{len(sections):03d}",
                        anchor_title=anchor,
                        anchor_norm=normalize_text(anchor),
                        start_page=pno,
                        end_page=pno,
                    )
                    sections.append(cur_sec)

                unit_seq += 1
                seg_box = (
                    (float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3]))
                    if bbox and len(bbox) >= 4
                    else (0.0, 0.0, 0.0, 0.0)
                )
                unit = LogicalUnit(
                    unit_id=f"U-{unit_seq:05d}",
                    text=text,
                    norm=norm,
                    segments=[PhysicalSegment(pno, pg_size, seg_box, 0, len(text))],
                    font=str(item.get("font") or ""),
                    size=float(item.get("size") or 0.0),
                    font_keys=list(item.get("fontKeys") or []),
                    colors=list(item.get("colors") or []),
                    bold=bool(item.get("bold")),
                    pua_mappings=list(item.get("puaMappings") or []),
                    section_anchor=cur_sec.anchor_title,
                )
                cur_sec.units.append(unit)
                cur_sec.end_page = max(cur_sec.end_page, pno)

    total_chrome = sum(len(v) for v in chrome_by_page.values())
    return LogicalDocument(
        sha256=str(doc_dict.get("sha256") or ""),
        page_count=len(pages),
        chrome_by_page=chrome_by_page,
        sections=[s for s in sections if s.units],
        protected_chrome_units=protected_chrome,
        total_body_units=unit_seq,
        total_chrome_regions=total_chrome,
    )
