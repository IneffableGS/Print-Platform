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

# ---------------------------------------------------------------------------
# P0-2 可配置分级配准策略与质量审计阈值（含测试与安全依据）
# ---------------------------------------------------------------------------
REGISTRATION_POLICIES = {"auto", "strict", "conservative", "advanced"}
_POLICY_BOUNDS: dict[str, dict[str, float]] = {
    # Conservative：面向扫描/混排页，仅允许小角度刚体平移与极微缩放，防止跨行错配拉扯
    "conservative": {
        "max_shift_ratio": 0.15,
        "max_rot_deg": 8.0,
        "min_scale": 0.98,
        "max_scale": 1.02,
    },
    # Advanced：仅当版式尺度明确存在差异（如跨纸型缩放）或显式指定时放宽尺度与旋转上限，仍禁 Homography
    "advanced": {
        "max_shift_ratio": 0.35,
        "max_rot_deg": 15.0,
        "min_scale": 0.85,
        "max_scale": 1.18,
    },
}
_MIN_INLIERS = 10
# 重复文本行在 ORB+RANSAC 下天然伴随较多跨行重复点，实测真实有效整页配准内点率约 0.22~0.35；
# 结合 >=0.50 四象限空间覆盖门禁与严格 SSIM 增益验证即可有效拦截单象限欺骗配准。
_MIN_INLIER_RATIO = 0.18
_MIN_QUADRANT_COVERAGE = 0.50
_FEATURE_MAX_SIDE_PX = 960
_BORDER_IGNORE_PX = 4
_MAX_ASPECT_RATIO_MISMATCH = 1.15
_MAX_DIM_SCALE_MISMATCH = 1.25


def _check_geometry_compatibility(
    old_size: tuple[float, float],
    new_size: tuple[float, float],
) -> tuple[bool, str, dict[str, Any]]:
    """Gate out cross-orientation or severely mismatched page dimensions before resize/pixel compare."""
    ow = max(1.0, float(old_size[0] or 1.0))
    oh = max(1.0, float(old_size[1] or 1.0))
    nw = max(1.0, float(new_size[0] or 1.0))
    nh = max(1.0, float(new_size[1] or 1.0))

    old_non_square = abs(ow - oh) / max(ow, oh) > 0.05
    new_non_square = abs(nw - nh) / max(nw, nh) > 0.05
    orientation_flip = old_non_square and new_non_square and ((ow > oh) != (nw > nh))

    ar_old = ow / oh
    ar_new = nw / nh
    ar_ratio = max(ar_old / ar_new, ar_new / ar_old)
    w_ratio = max(ow / nw, nw / ow)
    h_ratio = max(oh / nh, nh / oh)

    meta = {
        "oldSize": [round(ow, 2), round(oh, 2)],
        "newSize": [round(nw, 2), round(nh, 2)],
        "orientationFlip": orientation_flip,
        "aspectRatioRatio": round(ar_ratio, 4),
        "widthRatio": round(w_ratio, 4),
        "heightRatio": round(h_ratio, 4),
    }
    if orientation_flip:
        return False, "orientation_mismatch", meta
    if ar_ratio > _MAX_ASPECT_RATIO_MISMATCH:
        return False, f"aspect_ratio_mismatch({ar_ratio:.3f})", meta
    if w_ratio > _MAX_DIM_SCALE_MISMATCH or h_ratio > _MAX_DIM_SCALE_MISMATCH:
        return False, f"dimension_mismatch(w={w_ratio:.3f},h={h_ratio:.3f})", meta
    return True, "", meta


def _render_page(doc: pymupdf.Document, page_number: int, dpi: int = RENDER_DPI) -> np.ndarray:
    page = doc[page_number - 1]
    scale = dpi / 72.0
    pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
    image = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
    return cv2.cvtColor(image, cv2.COLOR_RGB2BGR)


def _ssim(left: np.ndarray, right: np.ndarray) -> float:
    if left.shape != right.shape:
        right = cv2.resize(right, (left.shape[1], left.shape[0]), interpolation=cv2.INTER_AREA)
    # 采用 float32 计算，内存减半且在保持精度前提下提速 ~2x
    left_f = left.astype(np.float32)
    right_f = right.astype(np.float32)
    c1 = np.float32((0.01 * 255) ** 2)
    c2 = np.float32((0.03 * 255) ** 2)
    mu_x = cv2.GaussianBlur(left_f, (11, 11), 1.5)
    mu_y = cv2.GaussianBlur(right_f, (11, 11), 1.5)
    sigma_x = cv2.GaussianBlur(left_f * left_f, (11, 11), 1.5) - mu_x * mu_x
    sigma_y = cv2.GaussianBlur(right_f * right_f, (11, 11), 1.5) - mu_y * mu_y
    sigma_xy = cv2.GaussianBlur(left_f * right_f, (11, 11), 1.5) - mu_x * mu_y
    numerator = (np.float32(2.0) * mu_x * mu_y + c1) * (np.float32(2.0) * sigma_xy + c2)
    denominator = (mu_x * mu_x + mu_y * mu_y + c1) * (sigma_x + sigma_y + c2)
    map_ssim = numerator / (denominator + np.float32(1e-7))
    return float(np.mean(map_ssim))


def _mean_abs(left: np.ndarray, right: np.ndarray) -> float:
    if left.shape != right.shape:
        right = cv2.resize(right, (left.shape[1], left.shape[0]), interpolation=cv2.INTER_AREA)
    return float(np.mean(cv2.absdiff(left, right)))


def _select_registration_policy(
    old_page: dict[str, Any],
    new_page: dict[str, Any],
    requested_policy: str,
) -> str:
    req = (requested_policy or "auto").strip().lower()
    if req in {"strict", "conservative", "advanced"}:
        return req
    ow = max(1.0, float(old_page.get("width") or 1.0))
    oh = max(1.0, float(old_page.get("height") or 1.0))
    nw = max(1.0, float(new_page.get("width") or 1.0))
    nh = max(1.0, float(new_page.get("height") or 1.0))
    if abs(ow - nw) / ow > 0.02 or abs(oh - nh) / oh > 0.02:
        return "advanced"
    is_pure_digital = all(
        bool(p.get("textExtractable"))
        and not bool(p.get("ocrBlocks"))
        and not bool(p.get("garbledNativeText"))
        and float(p.get("uncoveredImageRatio") or 0.0) < 0.25
        for p in (old_page, new_page)
    )
    return "strict" if is_pure_digital else "conservative"


def _quadrant_coverage(points_xy: np.ndarray, width: int, height: int) -> float:
    if len(points_xy) == 0 or width <= 0 or height <= 0:
        return 0.0
    mid_x = width / 2.0
    mid_y = height / 2.0
    quads = {
        (1 if float(pt[0]) >= mid_x else 0, 1 if float(pt[1]) >= mid_y else 0)
        for pt in points_xy
    }
    return round(len(quads) / 4.0, 2)


def _matrix_within_bounds(mat_2x3: np.ndarray, width: int, height: int, policy: str) -> tuple[bool, str]:
    bounds = _POLICY_BOUNDS.get(policy, _POLICY_BOUNDS["conservative"])
    dx = float(mat_2x3[0, 2])
    dy = float(mat_2x3[1, 2])
    a, b = float(mat_2x3[0, 0]), float(mat_2x3[1, 0])
    scale = float(np.hypot(a, b))
    rot_deg = float(abs(np.degrees(np.arctan2(b, a))))
    if not (bounds["min_scale"] <= scale <= bounds["max_scale"]):
        return False, f"scale_out_of_bounds({scale:.3f})"
    if rot_deg > bounds["max_rot_deg"]:
        return False, f"rotation_out_of_bounds({rot_deg:.2f}deg)"
    if abs(dx) > bounds["max_shift_ratio"] * width or abs(dy) > bounds["max_shift_ratio"] * height:
        return False, f"translation_out_of_bounds(dx={dx:.1f},dy={dy:.1f})"
    return True, ""


def _coarse_feature_register(
    gray_left: np.ndarray,
    gray_right: np.ndarray,
    *,
    policy: str,
) -> tuple[np.ndarray | None, dict[str, Any]]:
    """降采样粗配准 + RANSAC 内点率及四象限空间覆盖度审计。"""
    h, w = gray_left.shape[:2]
    max_side = max(h, w)
    ds_scale = min(1.0, _FEATURE_MAX_SIDE_PX / float(max(1, max_side)))
    if ds_scale < 0.99:
        sw, sh = max(32, int(round(w * ds_scale))), max(32, int(round(h * ds_scale)))
        g1 = cv2.resize(gray_left, (sw, sh), interpolation=cv2.INTER_AREA)
        g2 = cv2.resize(gray_right, (sw, sh), interpolation=cv2.INTER_AREA)
    else:
        g1, g2 = gray_left, gray_right
        sw, sh = w, h

    detectors: list[tuple[Any, int]] = []
    if hasattr(cv2, "ORB_create"):
        detectors.append((cv2.ORB_create(nfeatures=800), cv2.NORM_HAMMING))
    if hasattr(cv2, "SIFT_create"):
        detectors.append((cv2.SIFT_create(nfeatures=600), cv2.NORM_L2))

    last_diag: dict[str, Any] = {
        "inlierRatio": None,
        "quadrantCoverage": None,
        "rejectReason": "insufficient_keypoints",
    }
    for detector, norm_type in detectors:
        try:
            kp1, des1 = detector.detectAndCompute(g1, None)
            kp2, des2 = detector.detectAndCompute(g2, None)
            if des1 is None or des2 is None or len(kp1) < 12 or len(kp2) < 12:
                continue
            matches = cv2.BFMatcher(norm_type).knnMatch(des2, des1, k=2)
            good = [
                m
                for pair in matches
                if len(pair) == 2
                for m, n in [pair]
                if m.distance < 0.78 * n.distance
            ]
            if len(good) < _MIN_INLIERS:
                last_diag = {"inlierRatio": 0.0, "quadrantCoverage": 0.0, "rejectReason": "too_few_good_matches"}
                continue
            pts_right = np.float32([kp2[m.queryIdx].pt for m in good]).reshape(-1, 1, 2)
            pts_left = np.float32([kp1[m.trainIdx].pt for m in good]).reshape(-1, 1, 2)
            matrix, inliers = cv2.estimateAffinePartial2D(
                pts_right,
                pts_left,
                method=cv2.RANSAC,
                ransacReprojThreshold=3.0,
            )
            if matrix is None or inliers is None:
                last_diag = {"inlierRatio": 0.0, "quadrantCoverage": 0.0, "rejectReason": "ransac_failed"}
                continue
            inlier_mask = inliers.ravel().astype(bool)
            inlier_count = int(np.sum(inlier_mask))
            inlier_ratio = round(inlier_count / float(len(good)), 3)
            quad_cov = _quadrant_coverage(pts_left.reshape(-1, 2)[inlier_mask], sw, sh)
            if inlier_count < _MIN_INLIERS or inlier_ratio < _MIN_INLIER_RATIO:
                last_diag = {
                    "inlierRatio": inlier_ratio,
                    "quadrantCoverage": quad_cov,
                    "rejectReason": f"low_inlier_ratio({inlier_ratio:.2f})",
                }
                continue
            if quad_cov < _MIN_QUADRANT_COVERAGE:
                last_diag = {
                    "inlierRatio": inlier_ratio,
                    "quadrantCoverage": quad_cov,
                    "rejectReason": f"poor_quadrant_coverage({quad_cov:.2f})",
                }
                continue

            full_mat = matrix.astype(np.float64)
            if ds_scale < 0.99:
                full_mat[0, 2] /= ds_scale
                full_mat[1, 2] /= ds_scale
            ok_bounds, bound_reason = _matrix_within_bounds(full_mat, w, h, policy)
            if not ok_bounds:
                last_diag = {
                    "inlierRatio": inlier_ratio,
                    "quadrantCoverage": quad_cov,
                    "rejectReason": bound_reason,
                }
                continue
            return full_mat, {
                "inlierRatio": inlier_ratio,
                "quadrantCoverage": quad_cov,
                "rejectReason": "",
            }
        except Exception:
            continue
    return None, last_diag


def _estimate_phase_shift(gray_left: np.ndarray, gray_right: np.ndarray) -> tuple[float, float]:
    """采用 phaseCorrelate 快速估测整页刚体平移（供 Strict 模式 Original Channel 取证）。"""
    try:
        win = cv2.createHanningWindow((gray_left.shape[1], gray_left.shape[0]), cv2.CV_32F)
        (dx, dy), response = cv2.phaseCorrelate(gray_right.astype(np.float32), gray_left.astype(np.float32), win)
        if response < 0.12 or not (np.isfinite(dx) and np.isfinite(dy)):
            return 0.0, 0.0
        if abs(dx) > 0.30 * gray_left.shape[1] or abs(dy) > 0.30 * gray_left.shape[0]:
            return 0.0, 0.0
        return float(dx), float(dy)
    except Exception:
        return 0.0, 0.0


def _register_with_audit(
    left: np.ndarray,
    right: np.ndarray,
    *,
    policy: str = "conservative",
    ssim_before: float | None = None,
) -> tuple[np.ndarray, np.ndarray, float, float, float, float, dict[str, Any]]:
    """
    分级配准并返回：(对齐图, final_mat(right->left 2x3), dx, dy, rot_deg, scale_ratio, registrationAudit)。
    """
    lh, lw = left.shape[:2]
    rh, rw = right.shape[:2]
    identity_mat = np.array([[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]], dtype=np.float64)
    geom_ok, geom_reason, geom_meta = _check_geometry_compatibility((float(lw), float(lh)), (float(rw), float(rh)))
    if not geom_ok:
        audit = {
            "policy": "blocked_geometry_mismatch",
            "transformType": "none",
            "transformMatrix": None,
            "inlierRatio": None,
            "quadrantCoverage": None,
            "correlationBefore": None,
            "correlationAfter": None,
            "accepted": False,
            "fallbackReason": geom_reason,
            "geometryCheck": geom_meta,
            "registrationFailed": True,
        }
        return right, identity_mat, 0.0, 0.0, 0.0, 1.0, audit

    if left.shape != right.shape:
        right = cv2.resize(right, (left.shape[1], left.shape[0]), interpolation=cv2.INTER_AREA)
    h, w = left.shape[:2]
    gray_left = cv2.cvtColor(left, cv2.COLOR_BGR2GRAY)
    gray_right = cv2.cvtColor(right, cv2.COLOR_BGR2GRAY)
    ssim_id = float(ssim_before) if ssim_before is not None else _ssim(left, right)

    if policy == "strict":
        est_dx, est_dy = _estimate_phase_shift(gray_left, gray_right)
        audit = {
            "policy": "strict",
            "transformType": "identity",
            "transformMatrix": [[round(float(v), 5) for v in row] for row in identity_mat.tolist()],
            "inlierRatio": None,
            "quadrantCoverage": None,
            "correlationBefore": round(ssim_id, 4),
            "correlationAfter": round(ssim_id, 4),
            "accepted": False,
            "fallbackReason": "strict_native_digital_policy",
            "estimatedShiftDx": round(est_dx, 2),
            "estimatedShiftDy": round(est_dy, 2),
        }
        return right, identity_mat, 0.0, 0.0, 0.0, 1.0, audit

    coarse_m, coarse_diag = _coarse_feature_register(gray_left, gray_right, policy=policy)
    est_dx, est_dy = _estimate_phase_shift(gray_left, gray_right)
    base_right = right
    base_gray = gray_right
    base_mat = identity_mat.copy()
    best_ssim = ssim_id
    coarse_accepted = False
    fallback_reason = coarse_diag.get("rejectReason") or ""

    if coarse_m is not None:
        warped_coarse = cv2.warpAffine(
            right,
            coarse_m.astype(np.float32),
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
            coarse_accepted = True
        else:
            fallback_reason = fallback_reason or "coarse_no_ssim_gain"

    # A1-2 ECC hard gate: require valid coarse feature support (inlierRatio > min & quadrantCoverage >= min)
    inlier_ratio_val = coarse_diag.get("inlierRatio")
    quad_cov_val = coarse_diag.get("quadrantCoverage")
    feature_quality_ok = (
        inlier_ratio_val is not None
        and float(inlier_ratio_val) > 0.0
        and float(inlier_ratio_val) >= _MIN_INLIER_RATIO
        and quad_cov_val is not None
        and float(quad_cov_val) >= _MIN_QUADRANT_COVERAGE
    )

    criteria = (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 30, 1e-4)
    ecc_warp: np.ndarray | None = None
    if feature_quality_ok:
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
    elif not fallback_reason:
        fallback_reason = "ecc_rejected_insufficient_inliers"

    final_aligned = base_right
    final_mat = base_mat
    ecc_accepted = False
    if ecc_warp is not None and feature_quality_ok:
        ecc_aligned = cv2.warpAffine(
            base_right,
            ecc_warp,
            (w, h),
            flags=cv2.INTER_LINEAR + cv2.WARP_INVERSE_MAP,
            borderMode=cv2.BORDER_REPLICATE,
        )
        ecc_inv = cv2.invertAffineTransform(ecc_warp.astype(np.float64))
        m_base_3 = np.vstack([base_mat, [0.0, 0.0, 1.0]])
        m_ecc_3 = np.vstack([ecc_inv, [0.0, 0.0, 1.0]])
        comb_mat = (m_ecc_3 @ m_base_3)[:2, :]
        ok_bounds, bound_reason = _matrix_within_bounds(comb_mat, w, h, policy)
        if ok_bounds:
            ssim_ecc = _ssim(left, ecc_aligned)
            if ssim_ecc >= best_ssim + (0.002 if not coarse_accepted else 0.0) and ssim_ecc >= 0.75:
                final_aligned = ecc_aligned
                final_mat = comb_mat
                best_ssim = ssim_ecc
                ecc_accepted = True
        elif not coarse_accepted:
            fallback_reason = fallback_reason or bound_reason

    accepted = coarse_accepted or ecc_accepted
    if not accepted:
        final_aligned = right
        final_mat = identity_mat
        best_ssim = ssim_id
        fallback_reason = fallback_reason or "no_registration_improvement"
    else:
        fallback_reason = ""

    dx = float(final_mat[0, 2])
    dy = float(final_mat[1, 2])
    rot_deg = float(np.degrees(np.arctan2(final_mat[1, 0], final_mat[0, 0])))
    scale_ratio = float(np.hypot(final_mat[0, 0], final_mat[1, 0]))
    if accepted:
        transform_type = (
            "similarity"
            if abs(scale_ratio - 1.0) >= 0.015
            else ("euclidean" if abs(rot_deg) >= 0.1 else "translation")
        )
    else:
        transform_type = "identity"

    audit = {
        "policy": policy,
        "transformType": transform_type,
        "transformMatrix": [[round(float(v), 5) for v in row] for row in final_mat.tolist()],
        "inlierRatio": coarse_diag.get("inlierRatio"),
        "quadrantCoverage": coarse_diag.get("quadrantCoverage"),
        "correlationBefore": round(ssim_id, 4),
        "correlationAfter": round(best_ssim, 4),
        "accepted": accepted,
        "fallbackReason": fallback_reason,
        "estimatedShiftDx": round(est_dx, 2),
        "estimatedShiftDy": round(est_dy, 2),
    }
    return final_aligned, final_mat, dx, dy, rot_deg, scale_ratio, audit


def _register(left: np.ndarray, right: np.ndarray) -> tuple[np.ndarray, float, float, float, float]:
    """保留旧版签名的兼容封装，内部路由至受审计的 conservative 配准。"""
    aligned, _mat, dx, dy, rot_deg, scale_ratio, _audit = _register_with_audit(
        left, right, policy="conservative"
    )
    return aligned, dx, dy, rot_deg, scale_ratio


def _transform_points_affine(pts: np.ndarray, mat_2x3: np.ndarray) -> np.ndarray:
    """将 Nx2 坐标点经 2x3 仿射矩阵变换：p' = mat * [x, y, 1]^T。"""
    ones = np.ones((pts.shape[0], 1), dtype=np.float64)
    hom = np.hstack([pts.astype(np.float64), ones])
    return hom @ mat_2x3.T


def _map_pdf_box_forward(
    box_pdf: list[float],
    src_size: tuple[float, float] | None,
    px_shape: tuple[int, int],
    mat_2x3: np.ndarray,
    dpi: int,
) -> np.ndarray:
    """将新页已解释框 (pdf_pt) 经配准前向矩阵变换为左图像素四边形，消除旋转/缩放掩码偏移。"""
    h, w = px_shape
    px_per_pt = dpi / 72.0
    sx = (w / src_size[0]) if (src_size and src_size[0] > 0) else px_per_pt
    sy = (h / src_size[1]) if (src_size and src_size[1] > 0) else px_per_pt
    x0, y0, x1, y1 = [float(v) for v in box_pdf[:4]]
    corners_px = np.array(
        [
            [x0 * sx, y0 * sy],
            [x1 * sx, y0 * sy],
            [x1 * sx, y1 * sy],
            [x0 * sx, y1 * sy],
        ],
        dtype=np.float64,
    )
    return _transform_points_affine(corners_px, mat_2x3)


def _map_pdf_box_inverse(
    box_left_pdf: list[float],
    old_size: tuple[float, float],
    new_size: tuple[float, float],
    px_shape: tuple[int, int],
    inv_mat_2x3: np.ndarray,
    dpi: int,
) -> list[float]:
    """将左图 (old_pt) 残差框经逆仿射矩阵映射回右图 (new_pt)，精确落回新页物理位置。"""
    h, w = px_shape
    px_per_pt = dpi / 72.0
    sx_old = (w / old_size[0]) if old_size[0] > 0 else px_per_pt
    sy_old = (h / old_size[1]) if old_size[1] > 0 else px_per_pt
    pt_per_px_new_x = (new_size[0] / w) if (new_size[0] > 0 and w > 0) else (72.0 / dpi)
    pt_per_px_new_y = (new_size[1] / h) if (new_size[1] > 0 and h > 0) else (72.0 / dpi)

    x0, y0, x1, y1 = [float(v) for v in box_left_pdf[:4]]
    corners_left_px = np.array(
        [
            [x0 * sx_old, y0 * sy_old],
            [x1 * sx_old, y0 * sy_old],
            [x1 * sx_old, y1 * sy_old],
            [x0 * sx_old, y1 * sy_old],
        ],
        dtype=np.float64,
    )
    corners_right_px = _transform_points_affine(corners_left_px, inv_mat_2x3)
    rx0 = max(0.0, min(new_size[0], float(np.min(corners_right_px[:, 0])) * pt_per_px_new_x))
    ry0 = max(0.0, min(new_size[1], float(np.min(corners_right_px[:, 1])) * pt_per_px_new_y))
    rx1 = max(0.0, min(new_size[0], float(np.max(corners_right_px[:, 0])) * pt_per_px_new_x))
    ry1 = max(0.0, min(new_size[1], float(np.max(corners_right_px[:, 1])) * pt_per_px_new_y))
    if rx1 <= rx0:
        rx1 = min(new_size[0], rx0 + 1.0)
    if ry1 <= ry0:
        ry1 = min(new_size[1], ry0 + 1.0)
    return [round(rx0, 2), round(ry0, 2), round(rx1, 2), round(ry1, 2)]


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
    transform_matrix: np.ndarray | None = None,
    ignore_border_px: int = 0,
    unshifted_right: np.ndarray | None = None,
    min_area_px: int = 25,
    pixel_threshold: int = 22,
) -> tuple[list[list[float]], float, float]:
    """构建残差二值掩码（剔除抗锯齿微噪与双向精确仿射屏蔽的已解释区域），输出局部残差框。"""
    mask_gray = cv2.cvtColor(cv2.absdiff(left, aligned), cv2.COLOR_BGR2GRAY)
    if unshifted_right is not None and unshifted_right.shape == left.shape:
        # Strict 模式临时平移校验时，用配准前差异支撑集剔除静止页眉/页脚被全局平移拖拽产生的幽灵边
        before_gray = cv2.cvtColor(cv2.absdiff(left, unshifted_right), cv2.COLOR_BGR2GRAY)
        before_support = cv2.dilate(
            (before_gray > pixel_threshold).astype(np.uint8) * 255,
            np.ones((5, 5), np.uint8),
        )
        mask_gray = cv2.bitwise_and(mask_gray, before_support)
    _, binary = cv2.threshold(mask_gray, pixel_threshold, 255, cv2.THRESH_BINARY)
    opened = cv2.morphologyEx(binary, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))

    h, w = opened.shape
    if ignore_border_px > 0 and h > 2 * ignore_border_px and w > 2 * ignore_border_px:
        opened[:ignore_border_px, :] = 0
        opened[-ignore_border_px:, :] = 0
        opened[:, :ignore_border_px] = 0
        opened[:, -ignore_border_px:] = 0
        mask_gray[:ignore_border_px, :] = 0
        mask_gray[-ignore_border_px:, :] = 0
        mask_gray[:, :ignore_border_px] = 0
        mask_gray[:, -ignore_border_px:] = 0

    px_per_pt = dpi / 72.0
    pad_px = 8
    sx_old = (w / old_size[0]) if (old_size and old_size[0] > 0) else px_per_pt
    sy_old = (h / old_size[1]) if (old_size and old_size[1] > 0) else px_per_pt

    for box in explained_old:
        x0 = max(0, int(box[0] * sx_old) - pad_px)
        y0 = max(0, int(box[1] * sy_old) - pad_px)
        x1 = min(w, int(np.ceil(box[2] * sx_old)) + pad_px)
        y1 = min(h, int(np.ceil(box[3] * sy_old)) + pad_px)
        if x1 > x0 and y1 > y0:
            opened[y0:y1, x0:x1] = 0
            mask_gray[y0:y1, x0:x1] = 0

    mat = (
        transform_matrix
        if transform_matrix is not None
        else np.array([[1.0, 0.0, shift_dx], [0.0, 1.0, shift_dy]], dtype=np.float64)
    )
    for box in explained_new:
        pts = _map_pdf_box_forward(box, new_size, (h, w), mat, dpi)
        # 对仿射变换后的四边形适当外扩 pad_px，确保完整覆盖抗锯齿与重采样边缘
        cx = float(np.mean(pts[:, 0]))
        cy = float(np.mean(pts[:, 1]))
        padded = []
        for px_v, py_v in pts:
            vx = px_v - cx
            vy = py_v - cy
            norm = max(1e-6, float(np.hypot(vx, vy)))
            padded.append([px_v + pad_px * (vx / norm), py_v + pad_px * (vy / norm)])
        poly = np.round(np.array(padded, dtype=np.float64)).astype(np.int32)
        cv2.fillConvexPoly(opened, poly, 0)
        cv2.fillConvexPoly(mask_gray, poly, 0)

    residual_ratio = float(np.count_nonzero(opened)) / float(max(1, opened.size))
    blurred_peak = (
        float(np.max(cv2.GaussianBlur(mask_gray.astype(np.float32), (9, 9), 2.0)))
        if mask_gray.size
        else 0.0
    )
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
    registration_policy: str = "auto",
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], str]:
    """P0-2 安全双通道视觉比对：并行输出 Original（原始位移/缩放）与 Registered（配准残差）证据。"""
    from app.services.pdf_compare.session import DocumentSession

    confident = [pair for pair in pairs if pair["relation"] == "one_to_one" and pair.get("confident")]
    non_one_to_one = [
        pair
        for pair in pairs
        if pair.get("relation") in {"split_candidate", "merge_candidate", "uncertain", "unreadable"}
    ]
    if not confident:
        return [], [], ("skipped_by_mode" if non_one_to_one else "not_present")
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
            old_size = (float(old_page["width"]), float(old_page["height"]))
            new_size = (float(new_page["width"]), float(new_page["height"]))
            geom_ok, geom_reason, geom_meta = _check_geometry_compatibility(old_size, new_size)
            if not geom_ok:
                summaries.append(
                    {
                        "oldPage": old_no,
                        "newPage": new_no,
                        "visualStatus": "skipped_by_mode",
                        "skippedReason": geom_reason,
                        "ssimBefore": None,
                        "ssimAfter": None,
                        "meanAbsDiffBefore": None,
                        "meanAbsDiffAfter": None,
                        "shiftDx": 0.0,
                        "shiftDy": 0.0,
                        "rotationDeg": 0.0,
                        "scaleRatio": 1.0,
                        "heatmapBefore": "",
                        "heatmapAfter": "",
                        "registrationAudit": {
                            "policy": "blocked_geometry_mismatch",
                            "transformType": "none",
                            "transformMatrix": None,
                            "inlierRatio": None,
                            "quadrantCoverage": None,
                            "correlationBefore": None,
                            "correlationAfter": None,
                            "accepted": False,
                            "fallbackReason": geom_reason,
                            "geometryCheck": geom_meta,
                            "registrationFailed": True,
                        },
                    }
                )
                continue

            # 传入 cache=False, copy=False 以防百页长文档反复污染渲染缓存与复制大图矩阵
            try:
                left = active_old.render_page(old_no, RENDER_DPI, cache=False, copy=False)
                right = active_new.render_page(new_no, RENDER_DPI, cache=False, copy=False)
            except Exception:
                summaries.append(
                    {
                        "oldPage": old_no,
                        "newPage": new_no,
                        "visualStatus": "failed",
                        "error": "render_failed",
                    }
                )
                continue

            explained_old, explained_new = (explained_boxes or {}).get((old_no, new_no), ([], []))
            page_policy = _select_registration_policy(old_page, new_page, registration_policy)
            identity_mat = np.array([[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]], dtype=np.float64)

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
                final_mat = identity_mat
                dx = dy = rotation_deg = 0.0
                scale_ratio = 1.0
                ssim_after = 1.0
                mad_after = mad_before
                audit = {
                    "policy": page_policy,
                    "transformType": "identity",
                    "transformMatrix": [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]],
                    "inlierRatio": None,
                    "quadrantCoverage": None,
                    "correlationBefore": 1.0,
                    "correlationAfter": 1.0,
                    "accepted": False,
                    "fallbackReason": "fast_identical_short_circuit",
                }
                _annotate_box_corroboration(left, aligned, diffs_by_pair.get((old_no, new_no), []), RENDER_DPI)
                residual_boxes, residual_ratio, peak_residual = [], 0.0, 0.0
                strict_shift_verified = False
                strict_est_dx = strict_est_dy = 0.0
                strict_shifted_ssim = 1.0
            else:
                ssim_before = _ssim(left, right)
                mad_before = _mean_abs(left, right)
                strict_shift_verified = False
                strict_est_dx = strict_est_dy = 0.0
                strict_shifted_ssim = ssim_before

                # 高相关性像素近一致直接跳过昂贵特征配准，仍执行完整残差局部扫描
                if ssim_before >= 0.992 and left.shape == right.shape:
                    aligned = right
                    final_mat = identity_mat
                    dx = dy = rotation_deg = 0.0
                    scale_ratio = 1.0
                    ssim_after = ssim_before
                    mad_after = mad_before
                    audit = {
                        "policy": page_policy,
                        "transformType": "identity",
                        "transformMatrix": [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]],
                        "inlierRatio": None,
                        "quadrantCoverage": None,
                        "correlationBefore": round(ssim_before, 4),
                        "correlationAfter": round(ssim_before, 4),
                        "accepted": False,
                        "fallbackReason": "high_initial_similarity_skip",
                    }
                else:
                    aligned, final_mat, dx, dy, rotation_deg, scale_ratio, audit = _register_with_audit(
                        left,
                        right,
                        policy=page_policy,
                        ssim_before=ssim_before,
                    )
                    ssim_after = float(audit["correlationAfter"]) if audit["accepted"] else ssim_before
                    mad_after = _mean_abs(left, aligned) if audit["accepted"] else mad_before

                # Strict 模式下检查 phaseCorrelate 估测的纯整页平移，保护纯平移不被误报为满屏 graphic，同时不漏平移动作下的局部篡改
                residual_src = aligned
                residual_mat = final_mat
                if page_policy == "strict":
                    est_dx = float(audit.get("estimatedShiftDx") or 0.0)
                    est_dy = float(audit.get("estimatedShiftDy") or 0.0)
                    if abs(est_dx) > 1.5 or abs(est_dy) > 1.5:
                        h_l, w_l = left.shape[:2]
                        t_mat = np.array([[1.0, 0.0, est_dx], [0.0, 1.0, est_dy]], dtype=np.float64)
                        tmp_shifted = cv2.warpAffine(
                            right,
                            t_mat.astype(np.float32),
                            (w_l, h_l),
                            flags=cv2.INTER_LINEAR,
                            borderMode=cv2.BORDER_REPLICATE,
                        )
                        s_shifted = _ssim(left, tmp_shifted)
                        if s_shifted - ssim_before > 0.015 and s_shifted >= 0.96:
                            strict_shift_verified = True
                            strict_est_dx, strict_est_dy = est_dx, est_dy
                            strict_shifted_ssim = s_shifted
                            residual_src = tmp_shifted
                            residual_mat = t_mat

                _annotate_box_corroboration(left, residual_src, diffs_by_pair.get((old_no, new_no), []), RENDER_DPI)
                residual_boxes, residual_ratio, peak_residual = _residual_bboxes(
                    left,
                    residual_src,
                    explained_old,
                    explained_new,
                    RENDER_DPI,
                    old_size=old_size,
                    new_size=new_size,
                    transform_matrix=residual_mat,
                    ignore_border_px=_BORDER_IGNORE_PX if (audit["accepted"] or strict_shift_verified) else 0,
                    unshifted_right=right if strict_shift_verified else None,
                )

            # 双通道判定彼此完全独立：Registered 与 Original 互不抑制、并行留证
            metric_triggered = (ssim_after < SSIM_CONTENT or mad_after > MEAN_ABS_CONTENT) and (
                not strict_shift_verified
            )
            if strict_shift_verified:
                metric_triggered = strict_shifted_ssim < SSIM_CONTENT
            same_dimensions = (
                left.shape == right.shape
                and abs(old_size[0] - new_size[0]) <= 2.0
                and abs(old_size[1] - new_size[1]) <= 2.0
            )
            is_shifted_or_warped = bool(audit["accepted"] or strict_shift_verified)
            localized_high_contrast = (
                same_dimensions
                and bool(residual_boxes)
                and residual_ratio >= (0.00015 if is_shifted_or_warped else 0.00012)
                and peak_residual >= (32.0 if is_shifted_or_warped else 28.0)
            )
            has_registered_visual = (
                (metric_triggered and bool(residual_boxes) and residual_ratio >= 0.0002)
                or localized_high_contrast
            )

            eff_dx = strict_est_dx if strict_shift_verified else dx
            eff_dy = strict_est_dy if strict_shift_verified else dy
            eff_ssim_after = strict_shifted_ssim if strict_shift_verified else ssim_after
            has_original_shift = (
                (
                    abs(eff_dx) > 1.5
                    or abs(eff_dy) > 1.5
                    or abs(rotation_deg) >= 0.35
                    or abs(scale_ratio - 1.0) >= 0.015
                )
                and (eff_ssim_after - ssim_before > 0.01)
            ) or (audit["accepted"] and ssim_before < SSIM_CONTENT and ssim_after >= SSIM_CONTENT)

            before_name = f"p{old_no}-{new_no}-before.png"
            after_name = f"p{old_no}-{new_no}-after.png"
            write_heatmaps = heatmap_dir is not None and (
                not only_on_diff
                or has_registered_visual
                or has_original_shift
                or ssim_before < SSIM_CONTENT
                or bool(explained_old or explained_new)
            )
            if write_heatmaps and heatmap_dir is not None:
                cv2.imwrite(str(heatmap_dir / before_name), _heatmap(left, right))
                cv2.imwrite(str(heatmap_dir / after_name), _heatmap(left, aligned))

            fb_reason = str(audit.get("fallbackReason") or "")
            est_dx_val = float(audit.get("estimatedShiftDx") or 0.0)
            est_dy_val = float(audit.get("estimatedShiftDy") or 0.0)
            reg_failure_signal = (
                "out_of_bounds" in fb_reason
                or "poor_quadrant_coverage" in fb_reason
                or "low_inlier_ratio" in fb_reason
                or "ransac_failed" in fb_reason
                or "too_few_good_matches" in fb_reason
                or "insufficient_keypoints" in fb_reason
                or "ecc_rejected" in fb_reason
                or "mismatch" in fb_reason
            )
            visual_degraded = (
                (not fast_identical)
                and (page_policy != "strict")
                and (not bool(audit.get("accepted")))
                and (not strict_shift_verified)
                and (
                    bool(audit.get("registrationFailed"))
                    or (
                        ssim_before < SSIM_CONTENT
                        and (
                            reg_failure_signal
                            or ssim_before < 0.90
                            or abs(est_dx_val) > 2.0
                            or abs(est_dy_val) > 2.0
                        )
                    )
                )
            )
            summary = {
                "oldPage": old_no,
                "newPage": new_no,
                "visualStatus": "degraded" if visual_degraded else "verified",
                "degradedReason": (fb_reason or "registration_failed_low_ssim") if visual_degraded else "",
                "ssimBefore": round(ssim_before, 4),
                "ssimAfter": round(ssim_after, 4),
                "meanAbsDiffBefore": round(mad_before, 3),
                "meanAbsDiffAfter": round(mad_after, 3),
                "shiftDx": round(eff_dx, 2),
                "shiftDy": round(eff_dy, 2),
                "rotationDeg": round(rotation_deg, 3),
                "scaleRatio": round(scale_ratio, 4),
                "heatmapBefore": before_name if write_heatmaps else "",
                "heatmapAfter": after_name if write_heatmaps else "",
                "registrationAudit": audit,
            }
            summaries.append(summary)

            # Channel 1（Original Channel）：独立输出未配准原始整页偏移/旋转/缩放证据，绝不吞噬或覆盖
            if has_original_shift:
                diffs.append(
                    _make(
                        "layout",
                        "low",
                        0.82,
                        True,
                        old_no,
                        new_no,
                        f"位移前 SSIM {ssim_before:.3f}",
                        f"配准校验 SSIM {eff_ssim_after:.3f} dx={eff_dx:.1f} dy={eff_dy:.1f} rot={rotation_deg:.2f}° scale={scale_ratio:.3f}",
                        None,
                        None,
                        old_size,
                        new_size,
                        "opencv-visual",
                        {
                            "kind": "visual_shift",
                            "channel": "original",
                            "ssimBefore": summary["ssimBefore"],
                            "ssimAfter": round(eff_ssim_after, 4),
                            "shiftDx": summary["shiftDx"],
                            "shiftDy": summary["shiftDy"],
                            "rotationDeg": summary["rotationDeg"],
                            "scaleRatio": summary["scaleRatio"],
                            "registrationAudit": audit,
                            "heatmapBefore": summary["heatmapBefore"],
                            "heatmapAfter": summary["heatmapAfter"],
                            "note": "Original Channel 保留未配准前的整页位移/旋转/缩放证据，未被配准吞没。",
                        },
                    )
                )

            # Channel 2（Registered Channel）：独立输出局部残差内容证据，双向仿射逆映射精确回投 newBBoxPdf
            if has_registered_visual:
                inv_source_mat = residual_mat if strict_shift_verified else final_mat
                inv_mat = cv2.invertAffineTransform(inv_source_mat.astype(np.float64))
                px_shape = left.shape[:2]
                for bbox in residual_boxes:
                    new_bbox = _map_pdf_box_inverse(
                        bbox,
                        old_size,
                        new_size,
                        px_shape,
                        inv_mat,
                        RENDER_DPI,
                    )
                    diffs.append(
                        _make(
                            "graphic",
                            "high",
                            0.84,
                            True,
                            old_no,
                            new_no,
                            f"SSIM前 {ssim_before:.3f} / 后 {eff_ssim_after:.3f}",
                            f"平均差前 {mad_before:.1f} / 后 {mad_after:.1f}",
                            bbox,
                            new_bbox,
                            old_size,
                            new_size,
                            "opencv-visual",
                            {
                                "kind": "visual_content",
                                "channel": "registered",
                                "ssimBefore": summary["ssimBefore"],
                                "ssimAfter": summary["ssimAfter"],
                                "meanAbsDiffBefore": summary["meanAbsDiffBefore"],
                                "meanAbsDiffAfter": summary["meanAbsDiffAfter"],
                                "residualRatio": round(residual_ratio, 5),
                                "peakResidual": round(peak_residual, 2),
                                "registrationAudit": audit,
                                "heatmapBefore": summary["heatmapBefore"],
                                "heatmapAfter": summary["heatmapAfter"],
                                "note": "Registered Channel 在安全配准并双向仿射屏蔽已解释区后仍检出局部残差，已使用逆变换精确映射坐标。",
                            },
                        )
                    )
    finally:
        if own_old:
            active_old.close()
        if own_new:
            active_new.close()

    failed_items = [item for item in summaries if item.get("error") or item.get("visualStatus") == "failed"]
    degraded_items = [item for item in summaries if item.get("visualStatus") == "degraded"]
    skipped_items = [item for item in summaries if item.get("visualStatus") == "skipped_by_mode"]
    verified_items = [item for item in summaries if item.get("visualStatus") == "verified"]

    if failed_items and not verified_items and not degraded_items:
        return diffs, summaries, "failed"
    if failed_items or degraded_items:
        return diffs, summaries, "degraded"
    if skipped_items and not verified_items:
        return diffs, summaries, "skipped_by_mode"
    if skipped_items or non_one_to_one:
        return diffs, summaries, "partially_verified" if verified_items else "skipped_by_mode"
    return diffs, summaries, "verified"
