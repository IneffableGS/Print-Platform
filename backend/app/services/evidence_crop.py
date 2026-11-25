from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

import pymupdf
from PIL import Image, ImageDraw

from app.core.config import Settings

logger = logging.getLogger(__name__)

_SAFE_RECORD_ID = re.compile(r"^VR-\d{8}-[0-9A-F]{4,12}$")
_SAFE_FILENAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,120}\.(webp|png)$", re.IGNORECASE)
_MAX_CROPS_PER_RECORD = 60
_RENDER_SCALE = 2.0
_MAX_IMAGE_WIDTH = 1100


def _evidence_root(settings: Settings) -> Path:
    return Path(settings.evidence_dir)


def resolve_evidence_file(settings: Settings, record_id: str, filename: str) -> Path | None:
    if not _SAFE_RECORD_ID.match(record_id or ""):
        return None
    if not _SAFE_FILENAME.match(filename or ""):
        return None
    root = (_evidence_root(settings) / record_id).resolve()
    candidate = (root / filename).resolve()
    if candidate.is_symlink() or not candidate.is_relative_to(root):
        return None
    if not candidate.is_file():
        return None
    return candidate


def _open_pdf(source: bytes | Path | None) -> pymupdf.Document | None:
    if source is None:
        return None
    try:
        if isinstance(source, Path):
            if not source.is_file():
                return None
            return pymupdf.open(str(source))
        if isinstance(source, (bytes, bytearray)) and len(source) > 0:
            return pymupdf.open(stream=bytes(source), filetype="pdf")
    except Exception:
        logger.warning("evidence crop failed to open PDF", exc_info=True)
    return None


def _rect_from_diff_side(
    page: pymupdf.Page,
    *,
    bbox_pdf: dict[str, Any] | None,
    bbox_pct: dict[str, Any] | None,
    search_hints: list[str],
) -> tuple[pymupdf.Rect, bool]:
    page_rect = page.rect
    pw = max(1.0, float(page_rect.width))
    ph = max(1.0, float(page_rect.height))

    if isinstance(bbox_pdf, dict):
        try:
            x0 = float(bbox_pdf["x0"])
            y0 = float(bbox_pdf["y0"])
            x1 = float(bbox_pdf["x1"])
            y1 = float(bbox_pdf["y1"])
            if x1 > x0 and y1 > y0:
                return pymupdf.Rect(x0, y0, x1, y1), True
        except (KeyError, TypeError, ValueError):
            pass

    if isinstance(bbox_pct, dict):
        try:
            x = float(bbox_pct["x"])
            y = float(bbox_pct["y"])
            w = float(bbox_pct["w"])
            h = float(bbox_pct["h"])
            rx0 = pw * max(0.0, min(100.0, x)) / 100.0
            ry0 = ph * max(0.0, min(100.0, y)) / 100.0
            rx1 = pw * max(0.0, min(100.0, x + max(w, 1.0))) / 100.0
            ry1 = ph * max(0.0, min(100.0, y + max(h, 1.0))) / 100.0
            if rx1 > rx0 and ry1 > ry0:
                return pymupdf.Rect(rx0, ry0, rx1, ry1), True
        except (KeyError, TypeError, ValueError):
            pass

    for raw_hint in search_hints:
        hint = (raw_hint or "").strip()
        if len(hint) < 2:
            continue
        for variant in (hint, hint[:48]):
            try:
                hits = page.search_for(variant)
            except Exception:
                hits = []
            if hits:
                rect = pymupdf.Rect(hits[0])
                if int(page.rotation or 0) % 360 != 0:
                    rect = rect * page.rotation_matrix
                    rect.normalize()
                return rect, True

    return pymupdf.Rect(0, 0, pw, min(ph, pw * 0.72)), False


def _save_cropped_pixmap(
    page: pymupdf.Page,
    target_rect: pymupdf.Rect,
    *,
    has_box: bool,
    out_dir: Path,
    stem: str,
) -> str | None:
    page_rect = page.rect
    if has_box:
        pad_x = max(36.0, float(target_rect.width) * 0.25)
        pad_y = max(28.0, float(target_rect.height) * 0.45)
        clip = pymupdf.Rect(
            max(page_rect.x0, target_rect.x0 - pad_x),
            max(page_rect.y0, target_rect.y0 - pad_y),
            min(page_rect.x1, target_rect.x1 + pad_x),
            min(page_rect.y1, target_rect.y1 + pad_y),
        )
    else:
        clip = pymupdf.Rect(
            max(page_rect.x0, target_rect.x0),
            max(page_rect.y0, target_rect.y0),
            min(page_rect.x1, target_rect.x1),
            min(page_rect.y1, target_rect.y1),
        )
    if clip.width < 4 or clip.height < 4:
        return None

    pix = page.get_pixmap(
        matrix=pymupdf.Matrix(_RENDER_SCALE, _RENDER_SCALE),
        clip=clip,
        alpha=False,
    )
    img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)

    if has_box:
        draw = ImageDraw.Draw(img)
        bx0 = int((target_rect.x0 - clip.x0) * _RENDER_SCALE)
        by0 = int((target_rect.y0 - clip.y0) * _RENDER_SCALE)
        bx1 = int((target_rect.x1 - clip.x0) * _RENDER_SCALE)
        by1 = int((target_rect.y1 - clip.y0) * _RENDER_SCALE)
        bx0 = max(1, min(img.width - 2, bx0))
        by0 = max(1, min(img.height - 2, by0))
        bx1 = max(bx0 + 2, min(img.width - 2, bx1))
        by1 = max(by0 + 2, min(img.height - 2, by1))
        draw.rectangle([bx0, by0, bx1, by1], outline=(220, 38, 38), width=3)

    if img.width > _MAX_IMAGE_WIDTH:
        ratio = _MAX_IMAGE_WIDTH / float(img.width)
        img = img.resize((_MAX_IMAGE_WIDTH, max(1, int(img.height * ratio))), Image.LANCZOS)

    out_dir.mkdir(parents=True, exist_ok=True)
    webp_path = out_dir / f"{stem}.webp"
    try:
        img.save(webp_path, format="WEBP", quality=85, method=4)
        return f"{out_dir.name}/{webp_path.name}"
    except Exception:
        png_path = out_dir / f"{stem}.png"
        img.save(png_path, format="PNG", optimize=True)
        return f"{out_dir.name}/{png_path.name}"


def _crop_one_side(
    doc: pymupdf.Document | None,
    *,
    page_num: int | None,
    bbox_pdf: dict[str, Any] | None,
    bbox_pct: dict[str, Any] | None,
    search_hints: list[str],
    out_dir: Path,
    stem: str,
    cache: dict[tuple[Any, ...], str | None],
) -> str | None:
    if doc is None or doc.page_count < 1:
        return None
    resolved_page = int(page_num or 1)
    if resolved_page < 1 or resolved_page > doc.page_count:
        resolved_page = min(max(1, resolved_page), doc.page_count)
    page = doc[resolved_page - 1]
    target_rect, has_box = _rect_from_diff_side(
        page,
        bbox_pdf=bbox_pdf,
        bbox_pct=bbox_pct,
        search_hints=search_hints,
    )
    if not has_box and not search_hints and bbox_pdf is None and bbox_pct is None:
        return None
    cache_key = (
        stem.split("_")[-1],
        resolved_page,
        round(target_rect.x0, 1),
        round(target_rect.y0, 1),
        round(target_rect.x1, 1),
        round(target_rect.y1, 1),
    )
    if cache_key in cache:
        return cache[cache_key]
    saved = _save_cropped_pixmap(
        page,
        target_rect,
        has_box=has_box,
        out_dir=out_dir,
        stem=stem,
    )
    cache[cache_key] = saved
    return saved


def crop_record_evidence(
    settings: Settings,
    *,
    record_id: str,
    old_pdf: bytes | Path | None,
    new_pdf: bytes | Path | None,
    checks_snapshot: list[dict[str, Any]] | None,
    compare_diffs: list[dict[str, Any]] | None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int]:
    """Crop context-padded WebP/PNG evidence images for record defects into .data/evidence/{record_id}/."""
    checks = [dict(c) for c in (checks_snapshot or []) if isinstance(c, dict)]
    diffs = [dict(d) for d in (compare_diffs or []) if isinstance(d, dict)]

    old_doc = _open_pdf(old_pdf)
    new_doc = _open_pdf(new_pdf)
    if old_doc is None and new_doc is None:
        return checks, diffs, 0

    out_dir = _evidence_root(settings) / record_id
    cache: dict[tuple[Any, ...], str | None] = {}
    crops_taken = 0

    try:
        # 1. Crop compare engine diffs (already carry precise bbox/page)
        for idx, diff in enumerate(diffs, start=1):
            if crops_taken >= _MAX_CROPS_PER_RECORD:
                break
            diff_id = re.sub(r"[^A-Za-z0-9_-]+", "", str(diff.get("id") or f"D{idx}")) or f"D{idx}"
            old_text = str(diff.get("oldText") or "").strip()
            new_text = str(diff.get("newText") or "").strip()
            old_path = _crop_one_side(
                old_doc,
                page_num=diff.get("oldPage"),
                bbox_pdf=diff.get("oldBBoxPdf") if isinstance(diff.get("oldBBoxPdf"), dict) else None,
                bbox_pct=diff.get("oldBBox") if isinstance(diff.get("oldBBox"), dict) else None,
                search_hints=[old_text] if old_text else [],
                out_dir=out_dir,
                stem=f"diff_{diff_id}_old",
                cache=cache,
            )
            new_path = _crop_one_side(
                new_doc,
                page_num=diff.get("newPage"),
                bbox_pdf=diff.get("newBBoxPdf") if isinstance(diff.get("newBBoxPdf"), dict) else None,
                bbox_pct=diff.get("newBBox") if isinstance(diff.get("newBBox"), dict) else None,
                search_hints=[new_text] if new_text else [],
                out_dir=out_dir,
                stem=f"diff_{diff_id}_new",
                cache=cache,
            )
            if old_path:
                diff["evidenceOldPath"] = old_path
                crops_taken += 1
            if new_path:
                diff["evidenceNewPath"] = new_path
                crops_taken += 1

        # 2. Crop non-MATCH core field checks
        for idx, check in enumerate(checks, start=1):
            if crops_taken >= _MAX_CROPS_PER_RECORD:
                break
            status = str(check.get("status") or "")
            if status in {"MATCH", "XML_ONLY"}:
                continue
            fk = re.sub(r"[^A-Za-z0-9_-]+", "", str(check.get("fieldKey") or f"F{idx}")) or f"F{idx}"
            old_val = str(check.get("oldPdfValue") or "").strip()
            new_val = str(check.get("newPdfValue") or "").strip()
            label = str(check.get("fieldLabel") or "").strip()
            old_hints = [x for x in (old_val, label) if x]
            new_hints = [x for x in (new_val, label) if x]
            if not check.get("evidenceOldPath"):
                old_path = _crop_one_side(
                    old_doc,
                    page_num=check.get("oldPage") or check.get("page") or 1,
                    bbox_pdf=None,
                    bbox_pct=check.get("oldBBox") if isinstance(check.get("oldBBox"), dict) else None,
                    search_hints=old_hints,
                    out_dir=out_dir,
                    stem=f"field_{fk}_old",
                    cache=cache,
                )
                if old_path:
                    check["evidenceOldPath"] = old_path
                    crops_taken += 1
            if not check.get("evidenceNewPath"):
                new_path = _crop_one_side(
                    new_doc,
                    page_num=check.get("newPage") or check.get("page") or 1,
                    bbox_pdf=None,
                    bbox_pct=check.get("newBBox") if isinstance(check.get("newBBox"), dict) else None,
                    search_hints=new_hints,
                    out_dir=out_dir,
                    stem=f"field_{fk}_new",
                    cache=cache,
                )
                if new_path:
                    check["evidenceNewPath"] = new_path
                    crops_taken += 1
    finally:
        if old_doc is not None:
            old_doc.close()
        if new_doc is not None:
            new_doc.close()

    return checks, diffs, crops_taken
