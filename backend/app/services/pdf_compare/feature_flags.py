"""Engine v3.0 统一特性与灰度回滚开关（零外部依赖，支持环境变量与单测显式覆写）。"""

from __future__ import annotations

from dataclasses import dataclass
import os
from typing import Mapping


def _env_bool(name: str, default: bool, env: Mapping[str, str] | None = None) -> bool:
    src = env if env is not None else os.environ
    raw = src.get(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_str(name: str, default: str, env: Mapping[str, str] | None = None) -> str:
    src = env if env is not None else os.environ
    raw = src.get(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip()


def _env_int(name: str, default: int, env: Mapping[str, str] | None = None) -> int:
    src = env if env is not None else os.environ
    raw = src.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw.strip())
    except ValueError:
        return default


@dataclass(frozen=True)
class PdfCompareFeatureFlags:
    # Phase 1: 快速性能与 P0 精度开关（默认启用，可通过环境变量一键回滚）
    skip_native_dhash: bool = True
    qr_roi_only: bool = True
    skip_unchanged_hybrid_ocr: bool = True
    grayscale_ssim: bool = True
    # Phase 2: 核心架构升级开关（默认启用，可通过环境变量一键回滚）
    logical_flow: bool = True
    vector_tsr: bool = True
    visual_mode: str = "native_roi_fast"  # "strict_full_raster" | "native_roi_fast"
    # Phase 3: 精确定位与智能展示开关（默认启用，可通过环境变量一键回滚）
    char_bbox: bool = True
    layout_health: bool = True
    llm_semantic_fold: bool = True
    # 运行时资源开关
    batch_worker_rss_recycle_mb: int = 0


def resolve_feature_flags(
    *,
    env: Mapping[str, str] | None = None,
    overrides: Mapping[str, object] | None = None,
) -> PdfCompareFeatureFlags:
    """从环境变量与可选覆写字典解析特性开关，未知模式自动安全降级。"""
    visual_mode = _env_str("PDF_COMPARE_VISUAL_MODE", "native_roi_fast", env=env).lower()
    if visual_mode not in {"strict_full_raster", "native_roi_fast"}:
        visual_mode = "strict_full_raster"

    values: dict[str, object] = {
        "skip_native_dhash": _env_bool("PDF_COMPARE_SKIP_NATIVE_DHASH", True, env=env),
        "qr_roi_only": _env_bool("PDF_COMPARE_QR_ROI_ONLY", True, env=env),
        "skip_unchanged_hybrid_ocr": _env_bool("PDF_COMPARE_SKIP_UNCHANGED_HYBRID_OCR", True, env=env),
        "grayscale_ssim": _env_bool("PDF_COMPARE_GRAYSCALE_SSIM", True, env=env),
        "logical_flow": _env_bool("PDF_COMPARE_LOGICAL_FLOW", True, env=env),
        "vector_tsr": _env_bool("PDF_COMPARE_VECTOR_TSR", True, env=env),
        "visual_mode": visual_mode,
        "char_bbox": _env_bool("PDF_COMPARE_CHAR_BBOX", True, env=env),
        "layout_health": _env_bool("PDF_COMPARE_LAYOUT_HEALTH", True, env=env),
        "llm_semantic_fold": _env_bool("PDF_COMPARE_LLM_SEMANTIC_FOLD", True, env=env),
        "batch_worker_rss_recycle_mb": max(
            0,
            _env_int("BATCH_WORKER_RSS_RECYCLE_MB", 0, env=env),
        ),
    }
    if overrides:
        for key, val in overrides.items():
            if key not in values or val is None:
                continue
            if key == "visual_mode":
                mode_s = str(val).strip().lower()
                if mode_s in {"strict_full_raster", "native_roi_fast"}:
                    values[key] = mode_s
            elif key == "batch_worker_rss_recycle_mb":
                values[key] = max(0, int(val))
            else:
                values[key] = bool(val)
    return PdfCompareFeatureFlags(**values)  # type: ignore[arg-type]
