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


def _coarse_feature_register(gray_left: np.ndarray, gray_right: np.ndarray) -> np.ndarray | None:
    """Estimate coarse 2D similarity (rotation + scale + translation) via ORB with SIFT fallback."""
    h, w = gray_left.shape[:2]
    detectors: list[tuple[Any, int]] = []
    if hasattr(cv2, "ORB_create"):
        detectors.append((cv2.ORB_create(nfeatures=800), cv2.NORM_HAMMING))
    if hasattr(cv2, "SIFT_create"):
        detectors.append((cv2.SIFT_create(nfeatures=600), cv2.NORM_L2))
    for detector, norm_type in detectors:
        try:
            kp1, des1 = detector.detectAndCompute(gray_left, None)
            kp2, des2 = detector.detectAndCompute(gray_right, None)
            if des1 is None or des2 is None or len(kp1) < 12 or len(kp2) < 12:
                continue
            matches = cv2.BFMatcher(norm_type).knnMatch(des2, des1, k=2)
            good = [m for pair in matches if len(pair) == 2 for m, n in [pair] if m.distance < 0.78 * n.distance]
            if len(good) < 10:
                continue
            pts_right = np.float32([kp2[m.queryIdx].pt for m in good]).reshape(-1, 1, 2)
            pts_left = np.float32([kp1[m.trainIdx].pt for m in good]).reshape(-1, 1, 2)
            matrix, inliers = cv2.estimateAffinePartial2D(
                pts_right,
                pts_left,
                method=cv2.RANSAC,
                ransacReprojThreshold=3.0,
            )
            if matrix is None or inliers is None or int(np.sum(inliers)) < 8:
                continue
            a, b = float(matrix[0, 0]), float(matrix[1, 0])
            scale = float(np.hypot(a, b))
            angle_deg = float(abs(np.degrees(np.arctan2(b, a))))
            if not (0.85 <= scale <= 1.18) or angle_deg > 15.0:
                continue
            if abs(float(matrix[0, 2])) > 0.35 * w or abs(float(matrix[1, 2])) > 0.35 * h:
                continue
            return matrix.astype(np.float32)
        except Exception:
            continue
    return None


def _register(left: np.ndarray, right: np.ndarray) -> tuple[np.ndarray, float, float, float, float]:
    """Two-stage cascade: ORB/SIFT RANSAC similarity -> ECC Euclidean/Translation sub-pixel refinement."""
    if left.shape != right.shape:
        right = cv2.resize(right, (left.shape[1], left.shape[0]), interpolation=cv2.INTER_AREA)
    h, w = left.shape[:2]
    gray_left = cv2.cvtColor(left, cv2.COLOR_BGR2GRAY)
    gray_right = cv2.cvtColor(right, cv2.COLOR_BGR2GRAY)

    ssim_id = _ssim(left, right)
    coarse_m = _coarse_feature_register(gray_left, gray_right)
    base_right = right
    base_gray = gray_right
    base_mat = np.array([[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]], dtype=np.float64)
    best_ssim = ssim_id
    if coarse_m is not None:
        warped_coarse = cv2.warpAffine(
            right,
            coarse_m,
            (w, h),
            flags=cv2.INTER_LINEAR,
            borderMode=cv2.BORDER_REPLICATE,
        )
        ssim_coarse = _ssim(left, warped_coarse)
        if ssim_coarse > ssim_id + 0.005:
            base_right = warped_coarse
            base_gray = cv2.cvtColor(warped_coarse, cv2.COLOR_BGR2GRAY)
            base_mat = coarse_m.astype(np.float64)
            best_ssim = ssim_coarse

    criteria = (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 50, 1e-4)
    ecc_warp: np.ndarray | None = None
    for motion in (cv2.MOTION_EUCLIDEAN, cv2.MOTION_TRANSLATION):
        candidate = np.eye(2, 3, dtype=np.float32)
        try:
            _, candidate = cv2.findTransformECC(
                gray_left,
                base_gray,
                candidate,
                motion,
                criteria,
                None,
                1,
            )
            ecc_warp = candidate
            break
        except Exception:
            continue

    final_aligned = base_right
    final_mat = base_mat
    if ecc_warp is not None:
        ecc_aligned = cv2.warpAffine(
            base_right,
            ecc_warp,
            (w, h),
            flags=cv2.INTER_LINEAR + cv2.WARP_INVERSE_MAP,
            borderMode=cv2.BORDER_REPLICATE,
        )
        if _ssim(left, ecc_aligned) >= best_ssim:
            final_aligned = ecc_aligned
            ecc_inv = cv2.invertAffineTransform(ecc_warp.astype(np.float64))
            m_base_3 = np.vstack([base_mat, [0.0, 0.0, 1.0]])
            m_ecc_3 = np.vstack([ecc_inv, [0.0, 0.0, 1.0]])
            final_mat = (m_ecc_3 @ m_base_3)[:2, :]

    dx = float(final_mat[0, 2])
    dy = float(final_mat[1, 2])
    rot_deg = float(np.degrees(np.arctan2(final_mat[1, 0], final_mat[0, 0])))
    scale_ratio = float(np.hypot(final_mat[0, 0], final_mat[1, 0]))
    return final_aligned, dx, dy, rot_deg, scale_ratio


def _heatmap(left: np.ndarray, right: np.ndarray) -> np.ndarray:
    if left.shape != right.shape:
        right = cv2.resize(right, (left.shape[1], left.shape[0]), interpolation=cv2.INTER_AREA)
    diff = cv2.absdiff(left, right)
    gray = cv2.cvtColor(diff, cv2.COLOR_BGR2GRAY)
    normalized = cv2.normalize(gray, None, 0, 255, cv2.NORM_MINMAX)
    return cv2.applyColorMap(normalized.astype(np.uint8), cv2.COLORMAP_JET)


def _residual_bboxes(
    left: np.ndarray,
    aligned: np.ndarray,
    explained_old: list[list[float]],
    explained_new: list[list[float]],
    dpi: int,
    *,
    old_size: tuple[float, float] | None = None,
    new_size: tuple[float, float] | None = None,
    shift_dx: float = 0.0,
    shift_dy: float = 0.0,
    min_area_px: int = 25,
    pixel_threshold: int = 22,
) -> tuple[list[list[float]], float, float]:
    """构建残差二值掩码（剔除抗锯齿微噪与已被结构化比较器解释的区域），输出局部连通域框列表、残差占比和峰值灰度差。"""
    mask_gray = cv2.cvtColor(cv2.absdiff(left, aligned), cv2.COLOR_BGR2GRAY)
    _, binary = cv2.threshold(mask_gray, pixel_threshold, 255, cv2.THRESH_BINARY)
    opened = cv2.morphologyEx(binary, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))

    h, w = opened.shape
    px_per_pt = dpi / 72.0
    pad_px = 8
    sx_old = (w / old_size[0]) if (old_size and old_size[0] > 0) else px_per_pt
    sy_old = (h / old_size[1]) if (old_size and old_size[1] > 0) else px_per_pt
    sx_new = (w / new_size[0]) if (new_size and new_size[0] > 0) else sx_old
    sy_new = (h / new_size[1]) if (new_size and new_size[1] > 0) else sy_old

    for box in explained_old:
        x0 = max(0, int(box[0] * sx_old) - pad_px)
        y0 = max(0, int(box[1] * sy_old) - pad_px)
        x1 = min(w, int(np.ceil(box[2] * sx_old)) + pad_px)
        y1 = min(h, int(np.ceil(box[3] * sy_old)) + pad_px)
        if x1 > x0 and y1 > y0:
            opened[y0:y1, x0:x1] = 0
            mask_gray[y0:y1, x0:x1] = 0

    for box in explained_new:
        x0 = max(0, int(box[0] * sx_new + shift_dx) - pad_px)
        y0 = max(0, int(box[1] * sy_new + shift_dy) - pad_px)
        x1 = min(w, int(np.ceil(box[2] * sx_new + shift_dx)) + pad_px)
        y1 = min(h, int(np.ceil(box[3] * sy_new + shift_dy)) + pad_px)
        if x1 > x0 and y1 > y0:
            opened[y0:y1, x0:x1] = 0
            mask_gray[y0:y1, x0:x1] = 0

    residual_ratio = float(np.count_nonzero(opened)) / float(max(1, opened.size))
    # 9x9 Gaussian blur suppresses 1px font anti-aliasing halos from cross-dimension scaling
    # while preserving real 2D localized diffs (stamps, digits, patches).
    blurred_peak = float(np.max(cv2.GaussianBlur(mask_gray.astype(np.float32), (9, 9), 2.0))) if mask_gray.size else 0.0
    grouped = cv2.morphologyEx(opened, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    num_labels, _labels, stats, _centroids = cv2.connectedComponentsWithStats(grouped, connectivity=8)

    pt_per_px_x = (old_size[0] / w) if (old_size and old_size[0] > 0 and w > 0) else (72.0 / dpi)
    pt_per_px_y = (old_size[1] / h) if (old_size and old_size[1] > 0 and h > 0) else (72.0 / dpi)
    regions: list[tuple[int, list[float]]] = []
    for label in range(1, num_labels):
        x, y, cw, ch, area = [int(v) for v in stats[label]]
        if area < min_area_px:
            continue
        regions.append(
            (
                area,
                [
                    round(x * pt_per_px_x, 2),
                    round(y * pt_per_px_y, 2),
                    round((x + cw) * pt_per_px_x, 2),
                    round((y + ch) * pt_per_px_y, 2),
                ],
            )
        )
    regions.sort(key=lambda item: item[0], reverse=True)
    return [box for _area, box in regions[:8]], residual_ratio, blurred_peak


def _annotate_box_corroboration(
    left: np.ndarray,
    aligned: np.ndarray,
    page_diffs: list[dict[str, Any]],
    dpi: int,
) -> None:
    if not page_diffs:
        return
    abs_gray = cv2.cvtColor(cv2.absdiff(left, aligned), cv2.COLOR_BGR2GRAY)
    h, w = abs_gray.shape
    scale = dpi / 72.0
    for diff in page_diffs:
        if diff.get("method") != "pymupdf-text-block":
            continue
        box_pdf = diff.get("oldBBoxPdf") or diff.get("newBBoxPdf")
        if not isinstance(box_pdf, dict):
            continue
        try:
            x0 = max(0, int(float(box_pdf["x0"]) * scale) - 2)
            y0 = max(0, int(float(box_pdf["y0"]) * scale) - 2)
            x1 = min(w, int(np.ceil(float(box_pdf["x1"]) * scale)) + 2)
            y1 = min(h, int(np.ceil(float(box_pdf["y1"]) * scale)) + 2)
        except (KeyError, TypeError, ValueError):
            continue
        if x1 <= x0 or y1 <= y0:
            continue
        patch = abs_gray[y0:y1, x0:x1]
        ev = diff.setdefault("evidence", {})
        max_delta = int(np.max(patch)) if patch.size else 0
        if max_delta <= 3:
            ev["visualCorroboration"] = 0.4
            ev["hiddenTextLayerCandidate"] = True
        else:
            ev["visualCorroboration"] = 1.0


def compare_visual(
    old_bytes: bytes,
    new_bytes: bytes,
    old_pages: list[dict[str, Any]],
    new_pages: list[dict[str, Any]],
    pairs: list[dict[str, Any]],
    heatmap_dir: Path | None,
    *,
    explained_boxes: dict[tuple[int, int], tuple[list[list[float]], list[list[float]]]] | None = None,
    only_on_diff: bool = False,
    old_session: Any = None,
    new_session: Any = None,
    structural_diffs: list[dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], str]:
    """Returns diffs, visual page summaries, coverage state."""
    from app.services.pdf_compare.session import DocumentSession

    confident = [pair for pair in pairs if pair["relation"] == "one_to_one" and pair.get("confident")]
    if not confident:
        return [], [], "not_present"
    old_map = {int(page["pageNumber"]): page for page in old_pages}
    new_map = {int(page["pageNumber"]): page for page in new_pages}
    if heatmap_dir is not None:
        heatmap_dir.mkdir(parents=True, exist_ok=True)

    own_old = old_session is None
    own_new = new_session is None
    active_old = old_session or DocumentSession(old_bytes)
    active_new = new_session or DocumentSession(new_bytes)
    try:
        _ = active_old.doc
        _ = active_new.doc
    except Exception:
        if own_old:
            active_old.close()
        if own_new:
            active_new.close()
        return [], [], "failed"

    diffs_by_pair: dict[tuple[int, int], list[dict[str, Any]]] = {}
    for item in structural_diffs or []:
        op = item.get("oldPage")
        np_no = item.get("newPage")
        if op and np_no:
            diffs_by_pair.setdefault((int(op), int(np_no)), []).append(item)

    diffs: list[dict[str, Any]] = []
    summaries: list[dict[str, Any]] = []
    try:
        for pair in confident:
            old_no = int(pair["oldPage"])
            new_no = int(pair["newPage"])
            old_page = old_map[old_no]
            new_page = new_map[new_no]
            try:
                left = active_old.render_page(old_no, RENDER_DPI)
                right = active_new.render_page(new_no, RENDER_DPI)
            except Exception:
                summaries.append(
                    {
                        "oldPage": old_no,
                        "newPage": new_no,
                        "error": "render_failed",
                    }
                )
                continue

            old_size = (float(old_page["width"]), float(old_page["height"]))
            new_size = (float(new_page["width"]), float(new_page["height"]))
            explained_old, explained_new = (explained_boxes or {}).get((old_no, new_no), ([], []))

            # Fast short-circuit for pixel-identical or near-identical pages: avoids expensive ORB+ECC registration.
            fast_identical = False
            if left.shape == right.shape:
                if np.array_equal(left, right):
                    fast_identical = True
                    mad_before = 0.0
                else:
                    abs_quick = cv2.absdiff(left, right)
                    mad_before = float(np.mean(abs_quick))
                    if mad_before < 0.35 and int(np.max(abs_quick)) < 12:
                        fast_identical = True

            if fast_identical:
                ssim_before = 1.0
                aligned = right
                dx = dy = rotation_deg = 0.0
                scale_ratio = 1.0
                ssim_after = 1.0
                mad_after = mad_before
                _annotate_box_corroboration(left, aligned, diffs_by_pair.get((old_no, new_no), []), RENDER_DPI)
                residual_boxes, residual_ratio, peak_residual = [], 0.0, 0.0
            else:
                ssim_before = _ssim(left, right)
                mad_before = _mean_abs(left, right)
                aligned, dx, dy, rotation_deg, scale_ratio = _register(left, right)
                ssim_after = _ssim(left, aligned)
                mad_after = _mean_abs(left, aligned)
                _annotate_box_corroboration(left, aligned, diffs_by_pair.get((old_no, new_no), []), RENDER_DPI)
                residual_boxes, residual_ratio, peak_residual = _residual_bboxes(
                    left,
                    aligned,
                    explained_old,
                    explained_new,
                    RENDER_DPI,
                    old_size=old_size,
                    new_size=new_size,
                    shift_dx=dx,
                    shift_dy=dy,
                )

            metric_triggered = ssim_after < SSIM_CONTENT or mad_after > MEAN_ABS_CONTENT
            page_has_layout_shift = any(
                d.get("diffType") == "layout"
                for d in diffs_by_pair.get((old_no, new_no), [])
            )
            # Also catch localized high-contrast unexplained changes (e.g. modified digit/stamp inside large page)
            # that get diluted in full-page SSIM/MAD averages, on unshifted same-dimension pages only.
            localized_high_contrast = (
                left.shape == right.shape
                and not page_has_layout_shift
                and abs(dx) <= 1.5
                and abs(dy) <= 1.5
                and abs(rotation_deg) < 0.35
                and bool(residual_boxes)
                and residual_ratio >= 0.00012
                and peak_residual >= 28.0
            )
            has_unexplained_visual = (
                (metric_triggered and bool(residual_boxes) and residual_ratio >= 0.0002)
                or localized_high_contrast
            )
            layout_shifted = (
                abs(dx) > 1.5
                or abs(dy) > 1.5
                or abs(rotation_deg) >= 0.35
                or abs(scale_ratio - 1.0) >= 0.015
            ) and ssim_after - ssim_before > 0.01

            before_name = f"p{old_no}-{new_no}-before.png"
            after_name = f"p{old_no}-{new_no}-after.png"
            write_heatmaps = heatmap_dir is not None and (
                not only_on_diff
                or has_unexplained_visual
                or layout_shifted
                or ssim_before < SSIM_CONTENT
                or bool(explained_old or explained_new)
            )
            if write_heatmaps and heatmap_dir is not None:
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
                "rotationDeg": round(rotation_deg, 3),
                "scaleRatio": round(scale_ratio, 4),
                "heatmapBefore": before_name if write_heatmaps else "",
                "heatmapAfter": after_name if write_heatmaps else "",
            }
            summaries.append(summary)

            if has_unexplained_visual:
                rx_scale = (new_size[0] / old_size[0]) if old_size[0] > 0 else 1.0
                ry_scale = (new_size[1] / old_size[1]) if old_size[1] > 0 else 1.0
                for bbox in residual_boxes:
                    new_bbox = [
                        round(max(0.0, min(new_size[0], bbox[0] * rx_scale)), 2),
                        round(max(0.0, min(new_size[1], bbox[1] * ry_scale)), 2),
                        round(max(0.0, min(new_size[0], bbox[2] * rx_scale)), 2),
                        round(max(0.0, min(new_size[1], bbox[3] * ry_scale)), 2),
                    ]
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
                            new_bbox,
                            old_size,
                            new_size,
                            "opencv-visual",
                            {
                                "kind": "visual_content",
                                "ssimBefore": summary["ssimBefore"],
                                "ssimAfter": summary["ssimAfter"],
                                "meanAbsDiffBefore": summary["meanAbsDiffBefore"],
                                "meanAbsDiffAfter": summary["meanAbsDiffAfter"],
                                "heatmapBefore": summary["heatmapBefore"],
                                "heatmapAfter": summary["heatmapAfter"],
                                "residualRatio": round(residual_ratio, 5),
                                "note": "配准并屏蔽已检出文本/表格/图元区域后仍有残差像素差，按独立局部区域报告；配准前指标单独保留。",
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
                        f"配准后 SSIM {ssim_after:.3f} dx={dx:.1f} dy={dy:.1f} rot={rotation_deg:.2f}°",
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
                            "rotationDeg": summary["rotationDeg"],
                            "scaleRatio": summary["scaleRatio"],
                            "heatmapBefore": summary["heatmapBefore"],
                            "heatmapAfter": summary["heatmapAfter"],
                            "note": "配准前可见整体偏移/旋转；配准后内容接近。偏移未被隐藏。",
                        },
                    )
                )
    finally:
        if own_old:
            active_old.close()
        if own_new:
            active_new.close()

    if any(item.get("error") for item in summaries):
        return diffs, summaries, "partial"
    return diffs, summaries, "verified"
