from __future__ import annotations

from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pymupdf

from app.services.pdf_compare.text_diff import _make

RENDER_DPI = 96
SSIM_CONTENT = 0.97
MEAN_ABS_CONTENT = 4.0


def _render_page(doc: pymupdf.Document, page_number: int, dpi: int = RENDER_DPI) -> np.ndarray:
    page = doc[page_number - 1]
    scale = dpi / 72.0
    pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
    image = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
    return cv2.cvtColor(image, cv2.COLOR_RGB2BGR)


def _ssim(left: np.ndarray, right: np.ndarray) -> float:
    if left.shape != right.shape:
        right = cv2.resize(right, (left.shape[1], left.shape[0]), interpolation=cv2.INTER_AREA)
    left_f = left.astype(np.float64)
    right_f = right.astype(np.float64)
    c1 = (0.01 * 255) ** 2
    c2 = (0.03 * 255) ** 2
    mu_x = cv2.GaussianBlur(left_f, (11, 11), 1.5)
    mu_y = cv2.GaussianBlur(right_f, (11, 11), 1.5)
    sigma_x = cv2.GaussianBlur(left_f * left_f, (11, 11), 1.5) - mu_x * mu_x
    sigma_y = cv2.GaussianBlur(right_f * right_f, (11, 11), 1.5) - mu_y * mu_y
    sigma_xy = cv2.GaussianBlur(left_f * right_f, (11, 11), 1.5) - mu_x * mu_y
    numerator = (2 * mu_x * mu_y + c1) * (2 * sigma_xy + c2)
    denominator = (mu_x * mu_x + mu_y * mu_y + c1) * (sigma_x + sigma_y + c2)
    map_ssim = numerator / (denominator + 1e-12)
    return float(np.mean(map_ssim))


def _mean_abs(left: np.ndarray, right: np.ndarray) -> float:
    if left.shape != right.shape:
        right = cv2.resize(right, (left.shape[1], left.shape[0]), interpolation=cv2.INTER_AREA)
    return float(np.mean(cv2.absdiff(left, right)))


def _register(left: np.ndarray, right: np.ndarray) -> tuple[np.ndarray, float, float]:
    """Estimate translation/affine. Keep original for before-registration metrics."""
    if left.shape != right.shape:
        right = cv2.resize(right, (left.shape[1], left.shape[0]), interpolation=cv2.INTER_AREA)
    gray_left = cv2.cvtColor(left, cv2.COLOR_BGR2GRAY)
    gray_right = cv2.cvtColor(right, cv2.COLOR_BGR2GRAY)
    warp = np.eye(2, 3, dtype=np.float32)
    try:
        _, warp = cv2.findTransformECC(
            gray_left,
            gray_right,
            warp,
            cv2.MOTION_TRANSLATION,
            (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 50, 1e-4),
            None,
            1,
        )
    except Exception:
        return right, 0.0, 0.0
    aligned = cv2.warpAffine(
        right,
        warp,
        (left.shape[1], left.shape[0]),
        flags=cv2.INTER_LINEAR + cv2.WARP_INVERSE_MAP,
        borderMode=cv2.BORDER_REPLICATE,
    )
    return aligned, float(warp[0, 2]), float(warp[1, 2])


def _heatmap(left: np.ndarray, right: np.ndarray) -> np.ndarray:
    if left.shape != right.shape:
        right = cv2.resize(right, (left.shape[1], left.shape[0]), interpolation=cv2.INTER_AREA)
    diff = cv2.absdiff(left, right)
    gray = cv2.cvtColor(diff, cv2.COLOR_BGR2GRAY)
    normalized = cv2.normalize(gray, None, 0, 255, cv2.NORM_MINMAX)
    return cv2.applyColorMap(normalized.astype(np.uint8), cv2.COLORMAP_JET)


def _bbox_from_mask(mask: np.ndarray, page_width: float, page_height: float, dpi: int) -> list[float] | None:
    ys, xs = np.where(mask > 0)
    if len(xs) == 0:
        return None
    scale = 72.0 / dpi
    return [
        round(float(xs.min()) * scale, 2),
        round(float(ys.min()) * scale, 2),
        round(float(xs.max()) * scale, 2),
        round(float(ys.max()) * scale, 2),
    ]


def compare_visual(
    old_bytes: bytes,
    new_bytes: bytes,
    old_pages: list[dict[str, Any]],
    new_pages: list[dict[str, Any]],
    pairs: list[dict[str, Any]],
    heatmap_dir: Path | None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], str]:
    """Returns diffs, visual page summaries, coverage state."""
    confident = [pair for pair in pairs if pair["relation"] == "one_to_one" and pair.get("confident")]
    if not confident:
        return [], [], "not_present"
    old_map = {int(page["pageNumber"]): page for page in old_pages}
    new_map = {int(page["pageNumber"]): page for page in new_pages}
    if heatmap_dir is not None:
        heatmap_dir.mkdir(parents=True, exist_ok=True)

    diffs: list[dict[str, Any]] = []
    summaries: list[dict[str, Any]] = []
    try:
        old_doc = pymupdf.open(stream=old_bytes, filetype="pdf")
        new_doc = pymupdf.open(stream=new_bytes, filetype="pdf")
    except Exception:
        return [], [], "failed"

    try:
        for pair in confident:
            old_no = int(pair["oldPage"])
            new_no = int(pair["newPage"])
            old_page = old_map[old_no]
            new_page = new_map[new_no]
            try:
                left = _render_page(old_doc, old_no)
                right = _render_page(new_doc, new_no)
            except Exception:
                summaries.append(
                    {
                        "oldPage": old_no,
                        "newPage": new_no,
                        "error": "render_failed",
                    }
                )
                continue

            ssim_before = _ssim(left, right)
            mad_before = _mean_abs(left, right)
            aligned, dx, dy = _register(left, right)
            ssim_after = _ssim(left, aligned)
            mad_after = _mean_abs(left, aligned)

            before_name = f"p{old_no}-{new_no}-before.png"
            after_name = f"p{old_no}-{new_no}-after.png"
            if heatmap_dir is not None:
                cv2.imwrite(str(heatmap_dir / before_name), _heatmap(left, right))
                cv2.imwrite(str(heatmap_dir / after_name), _heatmap(left, aligned))

            summary = {
                "oldPage": old_no,
                "newPage": new_no,
                "ssimBefore": round(ssim_before, 4),
                "ssimAfter": round(ssim_after, 4),
                "meanAbsDiffBefore": round(mad_before, 3),
                "meanAbsDiffAfter": round(mad_after, 3),
                "shiftDx": round(dx, 2),
                "shiftDy": round(dy, 2),
                "heatmapBefore": before_name if heatmap_dir is not None else "",
                "heatmapAfter": after_name if heatmap_dir is not None else "",
            }
            summaries.append(summary)

            content_changed = ssim_after < SSIM_CONTENT or mad_after > MEAN_ABS_CONTENT
            layout_shifted = (abs(dx) > 1.5 or abs(dy) > 1.5) and ssim_after - ssim_before > 0.01

            if content_changed:
                mask = cv2.cvtColor(cv2.absdiff(left, aligned), cv2.COLOR_BGR2GRAY)
                _, binary = cv2.threshold(mask, 18, 255, cv2.THRESH_BINARY)
                bbox = _bbox_from_mask(binary, old_page["width"], old_page["height"], RENDER_DPI)
                diffs.append(
                    _make(
                        "graphic",
                        "high",
                        0.82,
                        True,
                        old_no,
                        new_no,
                        f"SSIM前 {ssim_before:.3f} / 后 {ssim_after:.3f}",
                        f"平均差前 {mad_before:.1f} / 后 {mad_after:.1f}",
                        bbox,
                        bbox,
                        (float(old_page["width"]), float(old_page["height"])),
                        (float(new_page["width"]), float(new_page["height"])),
                        "opencv-visual",
                        {
                            "kind": "visual_content",
                            "ssimBefore": summary["ssimBefore"],
                            "ssimAfter": summary["ssimAfter"],
                            "meanAbsDiffBefore": summary["meanAbsDiffBefore"],
                            "meanAbsDiffAfter": summary["meanAbsDiffAfter"],
                            "heatmapBefore": summary["heatmapBefore"],
                            "heatmapAfter": summary["heatmapAfter"],
                            "note": "配准后仍有像素差，按内容差异报告；配准前指标单独保留。",
                        },
                    )
                )
            elif layout_shifted or (ssim_before < SSIM_CONTENT and ssim_after >= SSIM_CONTENT):
                diffs.append(
                    _make(
                        "layout",
                        "low",
                        0.8,
                        True,
                        old_no,
                        new_no,
                        f"位移前 SSIM {ssim_before:.3f}",
                        f"配准后 SSIM {ssim_after:.3f} dx={dx:.1f} dy={dy:.1f}",
                        None,
                        None,
                        (float(old_page["width"]), float(old_page["height"])),
                        (float(new_page["width"]), float(new_page["height"])),
                        "opencv-visual",
                        {
                            "kind": "visual_shift",
                            "ssimBefore": summary["ssimBefore"],
                            "ssimAfter": summary["ssimAfter"],
                            "shiftDx": summary["shiftDx"],
                            "shiftDy": summary["shiftDy"],
                            "heatmapBefore": summary["heatmapBefore"],
                            "heatmapAfter": summary["heatmapAfter"],
                            "note": "配准前可见整体偏移；配准后内容接近。偏移未被隐藏。",
                        },
                    )
                )
    finally:
        old_doc.close()
        new_doc.close()

    if any(item.get("error") for item in summaries):
        return diffs, summaries, "partial"
    return diffs, summaries, "verified"
