"""Phase 0-C Baseline Evaluation 主程序（只测不改引擎，严格防 blind_test 泄漏）。"""

from __future__ import annotations

import argparse
import ctypes
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import tracemalloc
from typing import Any

from tests.ground_truth.schema import DATASET_VERSION, SCHEMA_VERSION, validate_manifest_and_corpus

REPO_ROOT = Path(__file__).resolve().parents[3]
BACKEND_ROOT = REPO_ROOT / "backend"
GT_ROOT = BACKEND_ROOT / "tests" / "ground_truth"
BASELINE_DIR = GT_ROOT / "baseline"
ENGINE_DIR = BACKEND_ROOT / "app" / "services" / "pdf_compare"

SUBPROCESS_TIMEOUT_SEC = 420
BATCH_BUDGET_SEC = 300.0

# 引擎中文四态裁定 -> Ground Truth 标准四态 1:1 映射
VERDICT_MAP: dict[str, str] = {
    "一致": "CONSISTENT",
    "存在异常": "HAS_DIFFERENCES",
    "需复核": "NEEDS_REVIEW",
    "无法判定": "INDETERMINATE",
}

# 引擎 pageMatches.relation -> Ground Truth relation_type 映射
PAGE_RELATION_MAP: dict[str, str] = {
    "one_to_one": "one_to_one",
    "missing": "deleted",
    "added": "inserted",
    "split_candidate": "split_1_to_2",
    "merge_candidate": "merge_2_to_1",
    "uncertain": "uncertain",
    "unreadable": "uncertain",
}

ALL_TARGET_VERDICTS = ("CONSISTENT", "HAS_DIFFERENCES", "NEEDS_REVIEW", "INDETERMINATE")
PAGE_RELATION_CATEGORIES = (
    "one_to_one",
    "reordered_1_to_1",
    "deleted",
    "inserted",
    "split_1_to_2",
    "merge_2_to_1",
)

_INVISIBLE_OBJECT_DIFF_TYPES = {
    "acroform_field",
    "hyperlink",
    "attachment",
    "ocg_layer",
    "metadata",
    "digital_signature",
    "annotation",
}

_OBJECT_SIGNAL_KEYWORDS = (
    "acroform",
    "link",
    "hyperlink",
    "attachment",
    "embedded_file",
    "ocg",
    "layer",
    "metadata",
    "signature",
    "pkcs7",
    "pdf_object",
    "annotation",
)

_PAGE_STRUCT_KIND_HINTS: dict[str, set[str]] = {
    "page_inserted": {"added", "inserted"},
    "page_deleted": {"missing", "deleted"},
    "page_split": {"split", "split_candidate"},
    "page_merged": {"merge", "merge_candidate"},
    "page_reordered": {"reordered", "reorder"},
}


# ---------------------------------------------------------------------------
# Windows 原生进程内存采集（64 位安全）
# ---------------------------------------------------------------------------
class _PROCESS_MEMORY_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("cb", ctypes.c_uint32),
        ("PageFaultCount", ctypes.c_uint32),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]


def get_process_memory_mb() -> tuple[float, float]:
    """返回当前进程的 (WorkingSet MB, PeakWorkingSet MB)。"""
    if os.name != "nt":
        return (0.0, 0.0)
    try:
        from ctypes import wintypes

        kernel32 = ctypes.windll.kernel32
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        fn = getattr(kernel32, "K32GetProcessMemoryInfo", None)
        if fn is None:
            fn = ctypes.windll.psapi.GetProcessMemoryInfo
        fn.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
        fn.restype = wintypes.BOOL

        pmc = _PROCESS_MEMORY_COUNTERS()
        pmc.cb = ctypes.sizeof(pmc)
        ok = fn(kernel32.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb)
        if not ok:
            return (0.0, 0.0)
        mb = 1024.0 * 1024.0
        return (round(pmc.WorkingSetSize / mb, 2), round(pmc.PeakWorkingSetSize / mb, 2))
    except Exception:
        return (0.0, 0.0)


def compute_engine_fingerprint() -> dict[str, Any]:
    """计算引擎目录源码 SHA-256 指纹，用于基线冻结追溯。"""
    files: dict[str, str] = {}
    agg = hashlib.sha256()
    for py_path in sorted(ENGINE_DIR.glob("*.py")):
        rel = py_path.relative_to(REPO_ROOT).as_posix()
        digest = hashlib.sha256(py_path.read_bytes()).hexdigest()
        files[rel] = digest
        agg.update(f"{rel}:{digest}\n".encode("utf-8"))
    return {"aggregate_sha256": agg.hexdigest(), "files": files}


# ---------------------------------------------------------------------------
# 归一化与匹配工具函数
# ---------------------------------------------------------------------------
def map_engine_verdict(verdict: str | None) -> str:
    """将引擎中文四态裁定映射为 Ground Truth 英文标准裁定。"""
    return VERDICT_MAP.get(str(verdict or "").strip(), "INDETERMINATE")


def map_engine_page_relation(relation: str | None) -> str:
    """将引擎 pageMatches.relation 映射为 Ground Truth 页面关系枚举。"""
    return PAGE_RELATION_MAP.get(str(relation or "").strip(), "uncertain")


def _norm_value(val: str | None) -> str:
    s = str(val or "").strip().lower()
    # 全角数字与标点基础归一
    trans = str.maketrans("０１２３４５６７８９，。：；（）％￥", "0123456789.,:;()%¥")
    s = s.translate(trans)
    s = re.sub(r"[\s,，]+", "", s)
    s = s.rstrip("元")
    return s


def _bbox_tuple_from_gt(bbox: dict[str, Any] | None) -> tuple[float, float, float, float] | None:
    if not isinstance(bbox, dict):
        return None
    try:
        x0 = float(bbox["x0"])
        y0 = float(bbox["y0"])
        x1 = float(bbox["x1"])
        y1 = float(bbox["y1"])
        return (x0, y0, x1, y1)
    except (KeyError, TypeError, ValueError):
        return None


def _bbox_tuple_from_pred(pred: dict[str, Any], side: str) -> tuple[float, float, float, float] | None:
    key = "oldBBoxPdf" if side == "old" else "newBBoxPdf"
    box = pred.get(key)
    if not isinstance(box, dict):
        return None
    try:
        x0 = float(box["x0"])
        y0 = float(box["y0"])
        x1 = float(box["x1"])
        y1 = float(box["y1"])
        if x1 <= x0 and y1 <= y0:
            return None
        return (x0, y0, x1, y1)
    except (KeyError, TypeError, ValueError):
        return None


def _box_area(box: tuple[float, float, float, float]) -> float:
    return max(0.0, box[2] - box[0]) * max(0.0, box[3] - box[1])


def _spatial_overlap_score(
    gt_box: tuple[float, float, float, float] | None,
    pred_box: tuple[float, float, float, float] | None,
    page_dims: tuple[float, float] | None = None,
) -> float:
    """计算 pdf_pt 空间框的匹配度；返回 0.0 表示无有效空间重叠。"""
    if gt_box is None or pred_box is None:
        return 0.0
    gx0, gy0, gx1, gy1 = gt_box
    px0, py0, px1, py1 = pred_box
    ga = max(1.0, _box_area(gt_box))
    pa = max(1.0, _box_area(pred_box))

    # 防止局部小 GT 被整页超大异常框吞并导致虚高召回
    if page_dims and page_dims[0] > 0 and page_dims[1] > 0:
        page_area = page_dims[0] * page_dims[1]
        if ga < 0.15 * page_area and pa > 0.65 * page_area:
            return 0.0

    ix0 = max(gx0, px0)
    iy0 = max(gy0, py0)
    ix1 = min(gx1, px1)
    iy1 = min(gy1, py1)
    inter = max(0.0, ix1 - ix0) * max(0.0, iy1 - iy0)
    union = ga + pa - inter
    iou = inter / union if union > 0 else 0.0
    min_ratio = inter / min(ga, pa) if min(ga, pa) > 0 else 0.0

    # 中心落入外扩 12pt 区间内
    gcx, gcy = (gx0 + gx1) / 2.0, (gy0 + gy1) / 2.0
    pcx, pcy = (px0 + px1) / 2.0, (py0 + py1) / 2.0
    gt_in_pred = (px0 - 12.0 <= gcx <= px1 + 12.0) and (py0 - 12.0 <= gcy <= py1 + 12.0)
    pred_in_gt = (gx0 - 12.0 <= pcx <= gx1 + 12.0) and (gy0 - 12.0 <= pcy <= gy1 + 12.0)

    if iou >= 0.15:
        return min(1.0, 0.70 + 0.30 * iou)
    if min_ratio >= 0.35 and (pa <= ga * 25.0 or ga <= pa * 25.0):
        return 0.68
    if (gt_in_pred or pred_in_gt) and (pa <= ga * 25.0 and ga <= pa * 25.0):
        return 0.62
    return 0.0


def _pages_compatible(gt: dict[str, Any], pred: dict[str, Any]) -> bool:
    gt_o = gt.get("old_page")
    gt_n = gt.get("new_page")
    pr_o = pred.get("oldPage")
    pr_n = pred.get("newPage")

    # 文档级 GT（两侧页码均为空）只允许匹配文档级对象差异，绝不匹配单页视觉/文本差异
    if gt_o is None and gt_n is None:
        return pr_o is None and pr_n is None

    if pr_o is None and pr_n is None:
        return False

    if gt_o is not None and pr_o is not None and int(gt_o) != int(pr_o):
        return False
    if gt_n is not None and pr_n is not None and int(gt_n) != int(pr_n):
        return False

    # 若 GT 只在单侧有页（插入/删除），对应单侧不能出现不匹配页码；若 pred 两边都有则拒绝
    if gt_o is None and pr_o is not None:
        return False
    if gt_n is None and pr_n is not None:
        return False

    # 如果 GT 两侧都有页码，至少有一侧与 pred 明确对齐
    if gt_o is not None and gt_n is not None:
        return (pr_o is not None and int(pr_o) == int(gt_o)) or (pr_n is not None and int(pr_n) == int(gt_n))
    return True


def _has_object_signal(pred: dict[str, Any]) -> bool:
    blob = f"{pred.get('diffType', '')} {pred.get('method', '')}".lower()
    return any(kw in blob for kw in _OBJECT_SIGNAL_KEYWORDS)


def _value_tokens_match(gt: dict[str, Any], pred: dict[str, Any]) -> float:
    old_gt = _norm_value(gt.get("old_value"))
    new_gt = _norm_value(gt.get("new_value"))
    old_pr = _norm_value(pred.get("oldText"))
    new_pr = _norm_value(pred.get("newText"))
    ev_str = _norm_value(json.dumps(pred.get("evidence") or {}, ensure_ascii=False))
    pr_all = f"{old_pr} {new_pr} {ev_str}"

    # 抽取有辨识度的非空值（长度>=2）
    targets = [t for t in (old_gt, new_gt) if len(t) >= 2]
    if not targets:
        return 0.0
    hits = 0
    for tok in targets:
        # 对带冒号或整句长值，提取数值或后半关键子串增加鲁棒性
        nums = re.findall(r"\d+(?:\.\d+)?", tok)
        if tok in pr_all or (old_pr and old_pr in tok) or (new_pr and new_pr in tok):
            hits += 1
        elif nums and all(n in pr_all for n in nums if len(n) >= 2):
            hits += 1
    if hits == len(targets):
        return 0.92
    if hits >= 1:
        return 0.72
    return 0.0


def match_pred_to_gt(pred: dict[str, Any], gt: dict[str, Any]) -> float:
    """
    确定性判断单条引擎预测 pred 是否命中单条 Ground Truth gt。
    返回匹配质量分（0.0 表示未命中，(0, 1.0] 表示命中及优先度）。
    """
    diff_type = str(gt.get("difference_type") or "")
    pred_type = str(pred.get("diffType") or "")
    ev = pred.get("evidence") or {}
    ev_kind = str(ev.get("kind") or "").lower()

    # 1. P0-5 不可见对象保护：禁止视觉/文本噪声虚假命中不可见 PDF 对象
    if gt.get("is_visible") is False and diff_type in _INVISIBLE_OBJECT_DIFF_TYPES:
        if not _has_object_signal(pred):
            return 0.0

    # 2. 页码兼容性检查
    if not _pages_compatible(gt, pred):
        return 0.0

    # 文档级不可见对象匹配
    if gt.get("old_page") is None and gt.get("new_page") is None:
        return 0.85 if _has_object_signal(pred) else 0.0

    # 3. 页面结构类（1:0, 0:1, 1:2, 2:1, 重排）
    if diff_type in _PAGE_STRUCT_KIND_HINTS:
        if pred_type != "page_structure":
            return 0.0
        hints = _PAGE_STRUCT_KIND_HINTS[diff_type]
        return 0.95 if ev_kind in hints else 0.75

    # 4. 空间重叠计算（基于 pdf_pt）
    gt_old_box = _bbox_tuple_from_gt(gt.get("old_bbox"))
    gt_new_box = _bbox_tuple_from_gt(gt.get("new_bbox"))
    pr_old_box = _bbox_tuple_from_pred(pred, "old")
    pr_new_box = _bbox_tuple_from_pred(pred, "new")
    gt_old_dims = (
        (float(gt["old_bbox"]["page_width"]), float(gt["old_bbox"]["page_height"]))
        if isinstance(gt.get("old_bbox"), dict)
        else None
    )
    gt_new_dims = (
        (float(gt["new_bbox"]["page_width"]), float(gt["new_bbox"]["page_height"]))
        if isinstance(gt.get("new_bbox"), dict)
        else None
    )
    ov_old = _spatial_overlap_score(gt_old_box, pr_old_box, gt_old_dims)
    ov_new = _spatial_overlap_score(gt_new_box, pr_new_box, gt_new_dims)
    spatial = max(ov_old, ov_new)

    # 5. 版式 / 几何 / 表格顺序结构类
    if diff_type in {"layout_shift", "page_geometry", "table_row_col_order", "table_structure"}:
        if pred_type not in {"layout", "page_structure", "table_data", "graphic"}:
            return 0.0
        if diff_type == "table_row_col_order" and ("order" in ev_kind or pred_type == "table_data"):
            return max(0.85 if "order" in ev_kind else 0.70, spatial)
        if diff_type in {"layout_shift", "page_geometry"} and (
            pred_type in {"layout", "page_structure"} or "shift" in ev_kind or "size" in ev_kind or "rotation" in ev_kind
        ):
            return max(0.80, spatial)
        return spatial

    # 6. P0-5 不可见对象但锚定在页面上的（如 AcroForm / Link / OCG / Annotation）
    if gt.get("is_visible") is False and diff_type in _INVISIBLE_OBJECT_DIFF_TYPES:
        return max(0.85, spatial)

    # 7. ToUnicode CMap 乱码 / OCR 补全类
    if diff_type == "font_encoding_cmap":
        blob = f"{pred_type} {pred.get('method', '')} {ev_kind} {json.dumps(ev, ensure_ascii=False)}".lower()
        val_score = _value_tokens_match(gt, pred)
        if val_score > 0 and (spatial > 0 or pr_old_box is None):
            return max(val_score, spatial)
        if any(k in blob for k in ("garbled", "tounicode", "cmap", "ocr")):
            return max(0.75, spatial)
        return spatial * 0.9 if spatial > 0 else 0.0

    # 8. 图形 / 图片 / 印章 / 矢量类：以空间位置重合为核心，值匹配补充
    if diff_type in {"image_content", "seal_stamp", "vector_graphic"}:
        if pred_type in {"graphic", "qr"} or (pred_type == "text" and "ocr" in str(pred.get("method") or "").lower()):
            return spatial
        return 0.0

    # 9. 二维码类
    if diff_type == "qr_barcode":
        val_score = _value_tokens_match(gt, pred)
        if pred_type == "qr":
            return max(val_score, spatial, 0.85 if val_score > 0 else 0.0)
        if val_score > 0 and spatial > 0:
            return max(val_score, spatial)
        return spatial * 0.85 if spatial > 0 else 0.0

    # 10. 常规文本 / 数值 / 日期 / 单元格 / 隐藏文字类
    val_score = _value_tokens_match(gt, pred)
    if spatial > 0 and val_score > 0:
        return round(min(1.0, 0.5 * spatial + 0.5 * val_score), 4)
    if spatial > 0:
        return round(spatial * 0.85, 4)
    if val_score >= 0.88:
        return round(val_score * 0.82, 4)
    return 0.0


def _pred_overlaps_any_gt(pred: dict[str, Any], gts: list[dict[str, Any]]) -> bool:
    """判断一条多余预测是否与同页已匹配 GT 属于多通道重复告警。"""
    for gt in gts:
        if match_pred_to_gt(pred, gt) > 0:
            return True
    return False


# ---------------------------------------------------------------------------
# 单样本运行（主进程直调 / 独立子进程 Worker）
# ---------------------------------------------------------------------------
def run_engine_in_process(
    old_path: Path,
    new_path: Path,
    pair_id: str,
    *,
    use_tracemalloc: bool = True,
) -> dict[str, Any]:
    """在当前进程调用真实引擎并采集耗时与内存。"""
    from app.services.pdf_compare.engine import compare_pdf_bytes

    old_bytes = old_path.read_bytes()
    new_bytes = new_path.read_bytes()
    rss_before, _ = get_process_memory_mb()
    if use_tracemalloc:
        tracemalloc.start()
    t0 = time.perf_counter()
    res = compare_pdf_bytes(
        old_bytes,
        new_bytes,
        task_id=f"BL-{pair_id}",
        old_name=old_path.name,
        new_name=new_path.name,
        heatmap_dir=None,
        save_heatmaps_only_on_diff=True,
        render_backend="pymupdf",
        enable_semantic_verify=False,
    )
    elapsed = time.perf_counter() - t0
    py_peak_mb = 0.0
    if use_tracemalloc:
        _cur, py_peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        py_peak_mb = round(py_peak / (1024.0 * 1024.0), 2)
    rss_after, rss_peak = get_process_memory_mb()
    return {
        "timed_out": False,
        "error": "",
        "compare_elapsed_sec": round(elapsed, 4),
        "worker_total_sec": round(elapsed, 4),
        "rss_before_mb": rss_before,
        "rss_after_mb": rss_after,
        "peak_rss_mb": rss_peak,
        "tracemalloc_peak_mb": py_peak_mb,
        "result": res,
    }


def run_engine_in_subprocess(old_path: Path, new_path: Path, pair_id: str, timeout_sec: int = SUBPROCESS_TIMEOUT_SEC) -> dict[str, Any]:
    """在独立子进程运行重型 real_world 样本，精确测得独立 OS 峰值 RSS 与超时风险。"""
    env = dict(os.environ)
    env["PYTHONPATH"] = str(BACKEND_ROOT)
    cmd = [
        sys.executable,
        "-m",
        "tests.ground_truth.baseline_eval",
        "--worker",
        "--old-path",
        str(old_path),
        "--new-path",
        str(new_path),
        "--pair-id",
        pair_id,
    ]
    t0 = time.perf_counter()
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(REPO_ROOT),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=timeout_sec,
            check=False,
        )
    except subprocess.TimeoutExpired:
        wall = round(time.perf_counter() - t0, 4)
        return {
            "timed_out": True,
            "error": f"subprocess timeout after {timeout_sec}s",
            "compare_elapsed_sec": wall,
            "worker_total_sec": wall,
            "rss_before_mb": 0.0,
            "rss_after_mb": 0.0,
            "peak_rss_mb": 0.0,
            "tracemalloc_peak_mb": 0.0,
            "result": {
                "verdict": "无法判定",
                "pageMatches": [],
                "diffs": [],
                "summary": {},
                "visualPages": [],
                "error": f"timeout>{timeout_sec}s",
            },
        }

    wall = round(time.perf_counter() - t0, 4)
    if proc.returncode != 0:
        return {
            "timed_out": False,
            "error": f"worker exit={proc.returncode}: {(proc.stderr or proc.stdout)[-400:]}",
            "compare_elapsed_sec": wall,
            "worker_total_sec": wall,
            "rss_before_mb": 0.0,
            "rss_after_mb": 0.0,
            "peak_rss_mb": 0.0,
            "tracemalloc_peak_mb": 0.0,
            "result": {
                "verdict": "无法判定",
                "pageMatches": [],
                "diffs": [],
                "summary": {},
                "visualPages": [],
                "error": f"worker_failed:{proc.returncode}",
            },
        }
    lines = [ln.strip() for ln in (proc.stdout or "").splitlines() if ln.strip()]
    payload = json.loads(lines[-1])
    payload["worker_total_sec"] = wall
    return payload


# ---------------------------------------------------------------------------
# 单样本评估 & 指标聚合
# ---------------------------------------------------------------------------
def evaluate_single_pair(ann: dict[str, Any], exec_out: dict[str, Any]) -> dict[str, Any]:
    """对单个文档对评测页面匹配、差异召回/精准度、四态裁定及性能指标。"""
    result = exec_out.get("result") or {}
    pred_verdict_raw = str(result.get("verdict") or "无法判定")
    pred_verdict = map_engine_verdict(pred_verdict_raw)
    expected_verdict = str(ann["expected_verdict"])

    # 1. 页面匹配评测
    pm_gt_all = list(ann.get("page_mapping_ground_truth") or [])
    pred_matches = list(result.get("pageMatches") or [])

    confirmed_page_rels: list[dict[str, Any]] = []
    unconfirmed_page_rels = 0
    for rel in pm_gt_all:
        if rel.get("annotation_status") == "confirmed":
            confirmed_page_rels.append(rel)
        else:
            unconfirmed_page_rels += 1

    # 索引引擎输出的页面关系
    pred_by_pages: dict[tuple[tuple[int, ...], tuple[int, ...]], dict[str, Any]] = {}
    pred_rel_uncertain_list: list[dict[str, Any]] = []
    for pm in pred_matches:
        mapped_rel = map_engine_page_relation(pm.get("relation"))
        o_pages = tuple(int(p) for p in (pm.get("oldPages") or []))
        n_pages = tuple(int(p) for p in (pm.get("newPages") or []))
        pred_by_pages[(o_pages, n_pages)] = {"mapped_relation": mapped_rel, "raw": pm}
        if mapped_rel == "uncertain":
            pred_rel_uncertain_list.append({"oldPages": list(o_pages), "newPages": list(n_pages), "raw_relation": pm.get("relation")})

    page_rel_stats: dict[str, dict[str, int]] = {
        cat: {"total": 0, "matched": 0} for cat in PAGE_RELATION_CATEGORIES
    }
    page_misses: list[dict[str, Any]] = []
    uncertain_gt_breakdown: dict[str, int] = {}

    for gt_rel in confirmed_page_rels:
        rtype = str(gt_rel["relation_type"])
        o_t = tuple(int(p) for p in gt_rel["old_pages"])
        n_t = tuple(int(p) for p in gt_rel["new_pages"])
        if rtype in page_rel_stats:
            page_rel_stats[rtype]["total"] += 1

        pm_hit = pred_by_pages.get((o_t, n_t))
        is_ok = False
        if pm_hit is not None:
            pr_rel = pm_hit["mapped_relation"]
            if rtype == "reordered_1_to_1":
                is_ok = pr_rel == "one_to_one"
            else:
                is_ok = pr_rel == rtype
        if is_ok:
            if rtype in page_rel_stats:
                page_rel_stats[rtype]["matched"] += 1
        else:
            page_misses.append(
                {
                    "relation_id": gt_rel.get("relation_id"),
                    "gt_relation": rtype,
                    "gt_old_pages": list(o_t),
                    "gt_new_pages": list(n_t),
                    "pred_found": pm_hit["mapped_relation"] if pm_hit else "not_paired_exact",
                }
            )

    # 统计引擎输出的 uncertain 对应到什么 GT 关系
    for u_item in pred_rel_uncertain_list:
        u_o = set(u_item["oldPages"])
        u_n = set(u_item["newPages"])
        matched_gt_type = "unmapped"
        for gt_rel in pm_gt_all:
            if (u_o and (u_o & set(gt_rel["old_pages"]))) or (u_n and (u_n & set(gt_rel["new_pages"]))):
                matched_gt_type = str(gt_rel["relation_type"])
                break
        uncertain_gt_breakdown[matched_gt_type] = uncertain_gt_breakdown.get(matched_gt_type, 0) + 1

    # 2. 差异检测评测（贪心最优 1-to-1 二分匹配）
    qc_mode = str((ann.get("quality_control") or {}).get("annotation_mode") or "")
    is_partial_real_world = qc_mode == "structural_verified_plus_pending_dual_human_review"

    gt_diffs_target = [
        d
        for d in (ann.get("differences") or [])
        if d.get("annotation_status") == "confirmed"
        and d.get("is_expected_difference") is True
        and d.get("is_in_scope") is True
    ]
    pred_diffs = list(result.get("diffs") or [])

    candidate_edges: list[tuple[float, int, int]] = []
    for gi, gt in enumerate(gt_diffs_target):
        for pi, pr in enumerate(pred_diffs):
            score = match_pred_to_gt(pr, gt)
            if score > 0.0:
                candidate_edges.append((score, gi, pi))
    candidate_edges.sort(key=lambda x: x[0], reverse=True)

    matched_gt_idx: set[int] = set()
    matched_pred_idx: set[int] = set()
    matched_pairs_detail: list[dict[str, Any]] = []
    tp_confidences: list[float] = []
    for score, gi, pi in candidate_edges:
        if gi in matched_gt_idx or pi in matched_pred_idx:
            continue
        matched_gt_idx.add(gi)
        matched_pred_idx.add(pi)
        tp_confidences.append(float(pred_diffs[pi].get("confidence") or 0.0))
        matched_pairs_detail.append(
            {
                "difference_id": gt_diffs_target[gi]["difference_id"],
                "difference_type": gt_diffs_target[gi]["difference_type"],
                "pred_id": pred_diffs[pi].get("id"),
                "pred_diffType": pred_diffs[pi].get("diffType"),
                "match_score": score,
            }
        )

    matched_gt_objs = [gt_diffs_target[i] for i in matched_gt_idx]
    missed_gt_objs = [gt_diffs_target[i] for i in range(len(gt_diffs_target)) if i not in matched_gt_idx]

    duplicate_on_matched = 0
    fp_preds: list[dict[str, Any]] = []
    fp_confidences: list[float] = []
    ungraded_real_world_preds = 0

    for pi, pr in enumerate(pred_diffs):
        if pi in matched_pred_idx:
            continue
        if _pred_overlaps_any_gt(pr, matched_gt_objs):
            duplicate_on_matched += 1
            continue
        if is_partial_real_world:
            ungraded_real_world_preds += 1
            continue
        fp_confidences.append(float(pr.get("confidence") or 0.0))
        fp_preds.append(
            {
                "pred_id": pr.get("id"),
                "diffType": pr.get("diffType"),
                "risk": pr.get("risk"),
                "confidence": pr.get("confidence"),
                "oldPage": pr.get("oldPage"),
                "newPage": pr.get("newPage"),
                "oldText": str(pr.get("oldText") or "")[:120],
                "newText": str(pr.get("newText") or "")[:120],
                "method": pr.get("method"),
            }
        )

    critical_total = sum(1 for d in gt_diffs_target if d.get("severity") == "critical")
    critical_missed = sum(1 for d in missed_gt_objs if d.get("severity") == "critical")
    material_total = sum(1 for d in gt_diffs_target if d.get("is_material") is True)
    material_missed = sum(1 for d in missed_gt_objs if d.get("is_material") is True)

    fail_closed_violation = (
        expected_verdict in {"HAS_DIFFERENCES", "NEEDS_REVIEW", "UNCERTAIN"}
        and pred_verdict == "CONSISTENT"
    )
    negative_control_pass = (
        (expected_verdict == "CONSISTENT" and pred_verdict == "CONSISTENT" and len(pred_diffs) == 0)
        if expected_verdict == "CONSISTENT"
        else None
    )

    return {
        "document_pair_id": ann["document_pair_id"],
        "split": ann["split"],
        "dataset_tier": ann["dataset_tier"],
        "template_family_id": ann["template_family_id"],
        "scenario_tags": ann["scenario_tags"],
        "comparison_scope": ann["comparison_scope"],
        "old_page_count": ann["old_pdf"]["page_count"],
        "new_page_count": ann["new_pdf"]["page_count"],
        "expected_verdict": expected_verdict,
        "pred_verdict": pred_verdict,
        "pred_verdict_raw": pred_verdict_raw,
        "verdict_correct": pred_verdict == expected_verdict,
        "fail_closed_violation": fail_closed_violation,
        "negative_control_pass": negative_control_pass,
        "is_partial_real_world": is_partial_real_world,
        "timing_and_resources": {
            "compare_elapsed_sec": exec_out["compare_elapsed_sec"],
            "worker_total_sec": exec_out["worker_total_sec"],
            "peak_rss_mb": exec_out["peak_rss_mb"],
            "rss_before_mb": exec_out["rss_before_mb"],
            "rss_after_mb": exec_out["rss_after_mb"],
            "tracemalloc_peak_mb": exec_out["tracemalloc_peak_mb"],
            "exceeds_300s_budget": float(exec_out["compare_elapsed_sec"]) > BATCH_BUDGET_SEC,
            "timed_out": bool(exec_out["timed_out"]),
            "error": exec_out["error"],
        },
        "page_matching": {
            "confirmed_gt_relations": len(confirmed_page_rels),
            "unconfirmed_gt_relations": unconfirmed_page_rels,
            "by_category": page_rel_stats,
            "engine_total_page_matches": len(pred_matches),
            "engine_uncertain_or_unreadable": len(pred_rel_uncertain_list),
            "uncertain_gt_breakdown": uncertain_gt_breakdown,
            "misses": page_misses,
        },
        "diff_detection": {
            "gt_confirmed_count": len(gt_diffs_target),
            "pred_total_count": len(pred_diffs),
            "tp": len(matched_gt_idx),
            "fn": len(missed_gt_objs),
            "fp": len(fp_preds),
            "duplicate_on_matched_gt": duplicate_on_matched,
            "ungraded_real_world_preds": ungraded_real_world_preds,
            "critical_total": critical_total,
            "critical_missed": critical_missed,
            "material_total": material_total,
            "material_missed": material_missed,
            "tp_confidences": tp_confidences,
            "fp_confidences": fp_confidences,
            "matched_details": matched_pairs_detail,
            "missed_details": [
                {
                    "difference_id": d["difference_id"],
                    "difference_type": d["difference_type"],
                    "severity": d["severity"],
                    "is_material": d["is_material"],
                    "is_visible": d["is_visible"],
                    "old_page": d["old_page"],
                    "new_page": d["new_page"],
                    "old_value": d["old_value"],
                    "new_value": d["new_value"],
                    "summary": d["semantic_change_summary"],
                }
                for d in missed_gt_objs
            ],
            "fp_details": fp_preds,
        },
        "engine_coverage": (result.get("summary") or {}).get("coverage") or {},
    }


def _safe_div(num: float, den: float) -> float | None:
    return round(num / den, 4) if den > 0 else None


def _summarize_diff_slice(items: list[dict[str, Any]]) -> dict[str, Any]:
    tp = sum(x["diff_detection"]["tp"] for x in items)
    fn = sum(x["diff_detection"]["fn"] for x in items)
    fp = sum(x["diff_detection"]["fp"] for x in items)
    dup = sum(x["diff_detection"]["duplicate_on_matched_gt"] for x in items)
    ungraded = sum(x["diff_detection"]["ungraded_real_world_preds"] for x in items)
    crit_tot = sum(x["diff_detection"]["critical_total"] for x in items)
    crit_miss = sum(x["diff_detection"]["critical_missed"] for x in items)
    mat_tot = sum(x["diff_detection"]["material_total"] for x in items)
    mat_miss = sum(x["diff_detection"]["material_missed"] for x in items)

    prec_strict = _safe_div(tp, tp + fp + dup)
    prec_dedup = _safe_div(tp, tp + fp)
    rec = _safe_div(tp, tp + fn)
    f1_strict = (
        round(2 * prec_strict * rec / (prec_strict + rec), 4)
        if (prec_strict is not None and rec is not None and (prec_strict + rec) > 0)
        else (0.0 if (tp + fn + fp) > 0 else None)
    )
    f1_dedup = (
        round(2 * prec_dedup * rec / (prec_dedup + rec), 4)
        if (prec_dedup is not None and rec is not None and (prec_dedup + rec) > 0)
        else (0.0 if (tp + fn + fp) > 0 else None)
    )
    return {
        "pairs": len(items),
        "gt_confirmed_diffs": tp + fn,
        "tp": tp,
        "fn": fn,
        "fp": fp,
        "duplicate_on_matched_gt": dup,
        "ungraded_real_world_preds": ungraded,
        "precision_strict": prec_strict,
        "precision_dedup_compat": prec_dedup,
        "recall": rec,
        "f1_strict": f1_strict,
        "f1_dedup_compat": f1_dedup,
        "critical_total": crit_tot,
        "critical_missed": crit_miss,
        "critical_miss_rate": _safe_div(crit_miss, crit_tot),
        "material_total": mat_tot,
        "material_missed": mat_miss,
        "material_miss_rate": _safe_div(mat_miss, mat_tot),
    }


def _confidence_summary(values: list[float]) -> dict[str, Any]:
    if not values:
        return {"count": 0, "mean": None, "min": None, "max": None}
    return {
        "count": len(values),
        "mean": round(sum(values) / len(values), 4),
        "min": round(min(values), 4),
        "max": round(max(values), 4),
    }


def aggregate_split_metrics(items: list[dict[str, Any]], *, anonymize_real_perf: bool = False) -> dict[str, Any]:
    """聚合一组样本（如 dev / val / blind_test）的全面基线指标。"""
    # 1. 页面匹配聚合
    pm_by_cat = {cat: {"total": 0, "matched": 0, "accuracy": None} for cat in PAGE_RELATION_CATEGORIES}
    pm_confirmed_total = 0
    pm_confirmed_matched = 0
    pm_unconfirmed_total = 0
    engine_pm_total = 0
    engine_pm_uncertain = 0
    uncertain_gt_dist: dict[str, int] = {}

    for it in items:
        pm = it["page_matching"]
        pm_unconfirmed_total += pm["unconfirmed_gt_relations"]
        engine_pm_total += pm["engine_total_page_matches"]
        engine_pm_uncertain += pm["engine_uncertain_or_unreadable"]
        for k, v in pm["uncertain_gt_breakdown"].items():
            uncertain_gt_dist[k] = uncertain_gt_dist.get(k, 0) + v
        for cat in PAGE_RELATION_CATEGORIES:
            c_tot = pm["by_category"][cat]["total"]
            c_hit = pm["by_category"][cat]["matched"]
            pm_by_cat[cat]["total"] += c_tot
            pm_by_cat[cat]["matched"] += c_hit
            pm_confirmed_total += c_tot
            pm_confirmed_matched += c_hit

    for cat in PAGE_RELATION_CATEGORIES:
        pm_by_cat[cat]["accuracy"] = _safe_div(pm_by_cat[cat]["matched"], pm_by_cat[cat]["total"])

    # 2. 差异检测总体 + 按 scope / tier 分片
    diff_overall = _summarize_diff_slice(items)
    by_scope: dict[str, Any] = {}
    for scope in ("content_and_visual", "pdf_object_and_integrity", "both"):
        sub = [x for x in items if x["comparison_scope"] == scope]
        if sub:
            by_scope[scope] = _summarize_diff_slice(sub)
    by_tier: dict[str, Any] = {}
    for tier in ("controlled", "adversarial", "real_world"):
        sub = [x for x in items if x["dataset_tier"] == tier]
        if sub:
            by_tier[tier] = _summarize_diff_slice(sub)

    neg_items = [x for x in items if x["expected_verdict"] == "CONSISTENT"]
    neg_pass = sum(1 for x in neg_items if x["negative_control_pass"] is True)

    # 3. 四态裁定混淆矩阵与 Fail-Closed
    gt_verdict_rows = ("CONSISTENT", "HAS_DIFFERENCES", "NEEDS_REVIEW", "INDETERMINATE", "UNCERTAIN")
    confusion: dict[str, dict[str, int]] = {
        gv: {pv: 0 for pv in ALL_TARGET_VERDICTS} for gv in gt_verdict_rows
    }
    for it in items:
        gv = it["expected_verdict"]
        pv = it["pred_verdict"]
        confusion.setdefault(gv, {pv2: 0 for pv2 in ALL_TARGET_VERDICTS})[pv] += 1

    graded_verdict_items = [x for x in items if x["expected_verdict"] in ALL_TARGET_VERDICTS]
    verdict_exact_match = sum(1 for x in graded_verdict_items if x["verdict_correct"])
    fail_closed_violations = sum(1 for x in items if x["fail_closed_violation"])
    has_diff_items = [x for x in items if x["expected_verdict"] == "HAS_DIFFERENCES"]
    has_diff_not_consistent = sum(1 for x in has_diff_items if x["pred_verdict"] != "CONSISTENT")

    tp_confs = [c for x in items for c in x["diff_detection"]["tp_confidences"]]
    fp_confs = [c for x in items for c in x["diff_detection"]["fp_confidences"]]

    # 4. 性能与资源统计
    timings = [x["timing_and_resources"]["compare_elapsed_sec"] for x in items]
    real_perf: list[dict[str, Any]] = []
    for idx, it in enumerate(items):
        if it["dataset_tier"] != "real_world":
            continue
        tr = it["timing_and_resources"]
        pages_max = max(it["old_page_count"], it["new_page_count"])
        mode = "identical_bytes_fast_path" if it["expected_verdict"] == "CONSISTENT" else "full_cross_version"
        entry: dict[str, Any] = {
            "scale_label": f"real_world_{it['old_page_count']}p_vs_{it['new_page_count']}p_{mode}",
            "old_page_count": it["old_page_count"],
            "new_page_count": it["new_page_count"],
            "mode": mode,
            "compare_elapsed_sec": tr["compare_elapsed_sec"],
            "worker_total_sec": tr["worker_total_sec"],
            "sec_per_page": round(tr["compare_elapsed_sec"] / max(1, pages_max), 4),
            "peak_rss_mb": tr["peak_rss_mb"],
            "exceeds_300s_budget": tr["exceeds_300s_budget"],
            "timed_out": tr["timed_out"],
        }
        if not anonymize_real_perf:
            entry["document_pair_id"] = it["document_pair_id"]
        else:
            entry["anon_slot"] = f"real_sample_{idx}"
        real_perf.append(entry)

    return {
        "total_pairs": len(items),
        "page_matching": {
            "confirmed_gt_total": pm_confirmed_total,
            "confirmed_gt_matched": pm_confirmed_matched,
            "overall_accuracy": _safe_div(pm_confirmed_matched, pm_confirmed_total),
            "unconfirmed_gt_relations": pm_unconfirmed_total,
            "by_category": pm_by_cat,
            "engine_total_page_matches": engine_pm_total,
            "engine_uncertain_or_unreadable": engine_pm_uncertain,
            "engine_uncertain_ratio": _safe_div(engine_pm_uncertain, engine_pm_total),
            "engine_uncertain_gt_breakdown": uncertain_gt_dist,
        },
        "diff_detection": {
            "overall": diff_overall,
            "by_comparison_scope": by_scope,
            "by_dataset_tier": by_tier,
            "negative_controls": {
                "total": len(neg_items),
                "zero_fp_consistent": neg_pass,
                "zero_fp_rate": _safe_div(neg_pass, len(neg_items)),
            },
        },
        "verdict_evaluation": {
            "graded_total": len(graded_verdict_items),
            "exact_match_count": verdict_exact_match,
            "exact_match_accuracy": _safe_div(verdict_exact_match, len(graded_verdict_items)),
            "has_differences_non_consistent_rate": _safe_div(has_diff_not_consistent, len(has_diff_items)),
            "fail_closed_violations": fail_closed_violations,
            "confusion_matrix": confusion,
            "confidence_distribution": {
                "tp": _confidence_summary(tp_confs),
                "fp": _confidence_summary(fp_confs),
            },
        },
        "performance_and_resources": {
            "total_compare_sec": round(sum(timings), 2),
            "mean_compare_sec": round(sum(timings) / len(timings), 3) if timings else 0.0,
            "max_compare_sec": round(max(timings), 3) if timings else 0.0,
            "exceeds_300s_count": sum(1 for x in items if x["timing_and_resources"]["exceeds_300s_budget"]),
            "timed_out_count": sum(1 for x in items if x["timing_and_resources"]["timed_out"]),
            "real_world_samples": real_perf,
        },
    }


# ---------------------------------------------------------------------------
# P0-1 至 P0-5 缺陷归因（仅允许用于 dev + val）
# ---------------------------------------------------------------------------
def build_p0_attribution(dev_val_items: list[dict[str, Any]]) -> dict[str, Any]:
    """仅对 dev + val 样本按 P0-1 至 P0-5 拆解通过率、漏报、误报与原因。"""

    def _collect(name: str, subset: list[dict[str, Any]], check_fn: Any) -> dict[str, Any]:
        passed = 0
        failed_ids: list[str] = []
        fn_total = 0
        fp_total = 0
        for it in subset:
            ok = bool(check_fn(it))
            if ok:
                passed += 1
            else:
                failed_ids.append(it["document_pair_id"])
            fn_total += it["diff_detection"]["fn"]
            fp_total += it["diff_detection"]["fp"]
        return {
            "dimension": name,
            "sample_count": len(subset),
            "passed_samples": passed,
            "failed_samples": len(subset) - passed,
            "failed_pair_ids": failed_ids,
            "fn_diffs": fn_total,
            "fp_diffs": fp_total,
        }

    p01_items = [
        x
        for x in dev_val_items
        if any(
            t in x["scenario_tags"]
            for t in (
                "insert_delete_page",
                "split_merge_page",
                "adv_page_insert_cascade_mismatch",
                "real_page_count_diff",
            )
        )
    ]
    p02_items = [
        x
        for x in dev_val_items
        if any(
            t in x["scenario_tags"]
            for t in (
                "zero_diff_recompression",
                "replace_image",
                "move_text_block",
                "adv_global_page_shift",
                "adv_registration_erases_diff",
            )
        )
    ]
    p03_items = [
        x
        for x in dev_val_items
        if any(
            t in x["scenario_tags"]
            for t in (
                "replace_text",
                "delete_char",
                "modify_table_cell",
                "change_row_col_order",
                "adv_same_text_table_rel_changed",
                "adv_hidden_text_layer",
                "adv_bbox_mask_adjacent_diff",
                "adv_tounicode_corruption",
                "real_tounicode_uffff",
            )
        )
    ]
    p05_items = [
        x
        for x in dev_val_items
        if x["comparison_scope"] in {"pdf_object_and_integrity", "both"}
    ]

    return {
        "P0-1_global_page_matching": _collect(
            "P0-1 全局页面匹配",
            p01_items,
            lambda it: it["diff_detection"]["fn"] == 0 and all(
                v["matched"] == v["total"] for v in it["page_matching"]["by_category"].values()
            ),
        ),
        "P0-2_dual_channel_registration": _collect(
            "P0-2 安全双通道图像配准",
            p02_items,
            lambda it: it["verdict_correct"] and it["diff_detection"]["fn"] == 0 and it["diff_detection"]["fp"] == 0,
        ),
        "P0-3_evidence_and_fusion": _collect(
            "P0-3 不可变证据与安全融合",
            p03_items,
            lambda it: it["verdict_correct"] and it["diff_detection"]["fn"] == 0 and it["diff_detection"]["fp"] == 0,
        ),
        "P0-4_confidence_and_verdict": _collect(
            "P0-4 置信度校准与四态裁定",
            dev_val_items,
            lambda it: it["verdict_correct"] and not it["fail_closed_violation"],
        ),
        "P0-5_pdf_object_integrity": _collect(
            "P0-5 PDF 对象级检查",
            p05_items,
            lambda it: it["diff_detection"]["fn"] == 0 and it["verdict_correct"],
        ),
    }


# ---------------------------------------------------------------------------
# 主控流程与防泄漏校验
# ---------------------------------------------------------------------------
_FORBIDDEN_BLIND_LEAK_RE = re.compile(
    r"(CTL-BLIND-|ADV-BLIND-|REAL-BLIND-|TPL-BLIND-|TPL-REAL-CHANGQINGSHU|8808128326495588)"
)


def assert_no_blind_leak(text: str, label: str) -> None:
    """强制校验 blind_test 产生物不含任何样本 ID 或模板族标识。"""
    m = _FORBIDDEN_BLIND_LEAK_RE.search(text)
    if m:
        raise AssertionError(f"检测到 blind_test 泄漏风险 ({label}): 命中禁用标识 {m.group(0)!r}")


def run_baseline_evaluation(*, only_dev_val: bool = False, output_filename: str = "dev_val_detailed_results.json") -> tuple[dict[str, Any], dict[str, Any] | None]:
    """执行基线/阶段评测；only_dev_val=True 时严格跳过 blind_test，避免泄露且不覆盖 Phase 0-C 冻结文件。"""
    manifest = validate_manifest_and_corpus(REPO_ROOT)
    BASELINE_DIR.mkdir(parents=True, exist_ok=True)
    fingerprint = compute_engine_fingerprint()
    manifest_sha256 = hashlib.sha256((GT_ROOT / "manifest.json").read_bytes()).hexdigest()

    dev_indexed: list[tuple[int, dict[str, Any]]] = []
    val_indexed: list[tuple[int, dict[str, Any]]] = []
    blind_indexed: list[tuple[int, dict[str, Any]]] = []

    # 先执行独立子进程 real_world 样本，避免父进程先加载 PaddleOCR 常驻内存造成宿主机页面换页抖动；完成后按 orig_idx 还原顺序
    scheduled = sorted(
        enumerate(manifest["pairs"]),
        key=lambda item: (0 if str(item[1].get("dataset_tier")) == "real_world" else 1, item[0]),
    )

    for orig_idx, entry in scheduled:
        pid = str(entry["document_pair_id"])
        split = str(entry["split"])
        if only_dev_val and split == "blind_test":
            continue
        tier = str(entry["dataset_tier"])
        ann_path = REPO_ROOT / entry["annotation_path"]
        ann = json.loads(ann_path.read_text(encoding="utf-8"))
        old_path = REPO_ROOT / ann["old_pdf"]["path"]
        new_path = REPO_ROOT / ann["new_pdf"]["path"]

        # real_world 均通过独立子进程执行，准确捕获 OS 峰值内存与 300s/420s 超时情况
        if tier == "real_world":
            exec_out = run_engine_in_subprocess(old_path, new_path, pid)
        else:
            exec_out = run_engine_in_process(old_path, new_path, pid)

        item_eval = evaluate_single_pair(ann, exec_out)
        if split == "dev":
            dev_indexed.append((orig_idx, item_eval))
            print(
                f"[dev] {pid}: gt={item_eval['expected_verdict']} pred={item_eval['pred_verdict']} "
                f"tp={item_eval['diff_detection']['tp']} fn={item_eval['diff_detection']['fn']} "
                f"fp={item_eval['diff_detection']['fp']} time={item_eval['timing_and_resources']['compare_elapsed_sec']}s",
                flush=True,
            )
        elif split == "val":
            val_indexed.append((orig_idx, item_eval))
            print(
                f"[val] {pid}: gt={item_eval['expected_verdict']} pred={item_eval['pred_verdict']} "
                f"tp={item_eval['diff_detection']['tp']} fn={item_eval['diff_detection']['fn']} "
                f"fp={item_eval['diff_detection']['fp']} time={item_eval['timing_and_resources']['compare_elapsed_sec']}s",
                flush=True,
            )
        elif split == "blind_test":
            blind_indexed.append((orig_idx, item_eval))
            # 严格遵守防泄漏：不打印任何 blind_test 样本 ID 或逐样本错误明细
        else:
            raise ValueError(f"未知 split: {split!r}")

    dev_items = [item for _, item in sorted(dev_indexed, key=lambda pair: pair[0])]
    val_items = [item for _, item in sorted(val_indexed, key=lambda pair: pair[0])]
    blind_items = [item for _, item in sorted(blind_indexed, key=lambda pair: pair[0])]

    now_iso = datetime.now(timezone(timedelta(hours=8))).isoformat()
    dev_val_payload = {
        "schema_version": SCHEMA_VERSION,
        "dataset_version": DATASET_VERSION,
        "generated_at": now_iso,
        "manifest_sha256": manifest_sha256,
        "engine_fingerprint": fingerprint,
        "total_pairs": len(dev_items) + len(val_items),
        "dev_summary": aggregate_split_metrics(dev_items, anonymize_real_perf=False),
        "val_summary": aggregate_split_metrics(val_items, anonymize_real_perf=False),
        "dev_plus_val_summary": aggregate_split_metrics(dev_items + val_items, anonymize_real_perf=False),
        "p0_attribution": build_p0_attribution(dev_items + val_items),
        "dev_pairs": dev_items,
        "val_pairs": val_items,
    }

    dev_val_json_str = json.dumps(dev_val_payload, ensure_ascii=False, indent=2) + "\n"
    assert_no_blind_leak(dev_val_json_str, output_filename)
    (BASELINE_DIR / output_filename).write_text(dev_val_json_str, encoding="utf-8")

    if only_dev_val:
        print("[only-dev-val] 严格遵守防泄漏规则：已跳过 blind_test，Phase 0-C 冻结基线未受影响。")
        return dev_val_payload, None

    print(f"[blind_test] 已完成 {len(blind_items)} 组盲测样本聚合评测（按防泄漏规范隐去逐样本明细）。")
    blind_payload = {
        "schema_version": SCHEMA_VERSION,
        "dataset_version": DATASET_VERSION,
        "frozen_at": now_iso,
        "manifest_sha256": manifest_sha256,
        "engine_fingerprint": fingerprint,
        "anti_leakage_policy": "frozen_aggregate_only_no_per_sample_details",
        "blind_test_summary": aggregate_split_metrics(blind_items, anonymize_real_perf=True),
    }

    blind_json_str = json.dumps(blind_payload, ensure_ascii=False, indent=2) + "\n"
    assert_no_blind_leak(blind_json_str, "blind_test_frozen_aggregate.json")
    (BASELINE_DIR / "blind_test_frozen_aggregate.json").write_text(blind_json_str, encoding="utf-8")
    return dev_val_payload, blind_payload


def _worker_main(old_path: Path, new_path: Path, pair_id: str) -> None:
    out = run_engine_in_process(old_path, new_path, pair_id, use_tracemalloc=False)
    # 精简不必要的超大行文本字段，保留完整的裁定/匹配/差异/覆盖度
    res = out["result"]
    slim_res = {
        "verdict": res.get("verdict"),
        "pageMatches": res.get("pageMatches") or [],
        "diffs": res.get("diffs") or [],
        "summary": res.get("summary") or {},
        "error": res.get("error") or "",
    }
    out["result"] = slim_res
    print(json.dumps(out, ensure_ascii=False))


def main() -> None:
    parser = argparse.ArgumentParser(description="Print-Platform Phase 0-C / 阶段回归评测")
    parser.add_argument("--worker", action="store_true", help="子进程单样本评测模式")
    parser.add_argument("--old-path", type=str, default="")
    parser.add_argument("--new-path", type=str, default="")
    parser.add_argument("--pair-id", type=str, default="")
    parser.add_argument("--only-dev-val", action="store_true", help="仅评测 dev 与 val，绝不运行 blind_test")
    parser.add_argument("--output-name", type=str, default="round1_dev_val_results.json", help="--only-dev-val 输出文件名")
    parser.add_argument("--round2-dev-val", action="store_true", help="Round 2 仅评测 dev 与 val（输出 round2_dev_val_results.json）")
    parser.add_argument("--round2-final", action="store_true", help="Round 2 最终冻结：执行 blind_test 唯一一次聚合评测（输出 round2_blind_test_aggregate.json）")
    args = parser.parse_args()

    if args.worker:
        _worker_main(Path(args.old_path), Path(args.new_path), args.pair_id)
        return

    if args.only_dev_val or args.round2_dev_val:
        out_name = "round2_dev_val_results.json" if args.round2_dev_val else args.output_name
        dev_val_payload, _ = run_baseline_evaluation(only_dev_val=True, output_filename=out_name)
        ds = dev_val_payload["dev_summary"]
        vs = dev_val_payload["val_summary"]
        print("\n=== Round dev+val 评测摘要（已排除 blind_test） ===")
        print(
            f"dev (n={ds['total_pairs']}): page_acc={ds['page_matching']['overall_accuracy']} "
            f"verdict_acc={ds['verdict_evaluation']['exact_match_accuracy']} "
            f"recall={ds['diff_detection']['overall']['recall']} "
            f"prec_strict={ds['diff_detection']['overall']['precision_strict']} "
            f"fail_closed={ds['verdict_evaluation']['fail_closed_violations']}"
        )
        print(
            f"val (n={vs['total_pairs']}): page_acc={vs['page_matching']['overall_accuracy']} "
            f"verdict_acc={vs['verdict_evaluation']['exact_match_accuracy']} "
            f"recall={vs['diff_detection']['overall']['recall']} "
            f"prec_strict={vs['diff_detection']['overall']['precision_strict']} "
            f"fail_closed={vs['verdict_evaluation']['fail_closed_violations']}"
        )
        return

    if args.round2_final:
        # 严格保护 Phase 0-C 冻结基线不被覆盖：仅运行唯一一次 blind_test 聚合评测，输出至独立文件 round2_blind_test_aggregate.json
        manifest = validate_manifest_and_corpus(REPO_ROOT)
        blind_indexed: list[tuple[int, dict[str, Any]]] = []
        blind_scheduled = sorted(
            [(idx, e) for idx, e in enumerate(manifest["pairs"]) if e.get("split") == "blind_test"],
            key=lambda item: (0 if str(item[1].get("dataset_tier")) == "real_world" else 1, item[0]),
        )
        for orig_idx, entry in blind_scheduled:
            pid = str(entry["document_pair_id"])
            tier = str(entry["dataset_tier"])
            ann = json.loads((REPO_ROOT / entry["annotation_path"]).read_text(encoding="utf-8"))
            old_path = REPO_ROOT / ann["old_pdf"]["path"]
            new_path = REPO_ROOT / ann["new_pdf"]["path"]
            exec_out = (
                run_engine_in_subprocess(old_path, new_path, pid)
                if tier == "real_world"
                else run_engine_in_process(old_path, new_path, pid)
            )
            blind_indexed.append((orig_idx, evaluate_single_pair(ann, exec_out)))
        blind_items = [item for _, item in sorted(blind_indexed, key=lambda pair: pair[0])]
        blind_payload = {
            "schema_version": SCHEMA_VERSION,
            "dataset_version": DATASET_VERSION,
            "frozen_at": datetime.now(timezone(timedelta(hours=8))).isoformat(),
            "manifest_sha256": hashlib.sha256((GT_ROOT / "manifest.json").read_bytes()).hexdigest(),
            "engine_fingerprint": compute_engine_fingerprint(),
            "anti_leakage_policy": "frozen_aggregate_only_no_per_sample_details",
            "blind_test_summary": aggregate_split_metrics(blind_items, anonymize_real_perf=True),
        }
        blind_json_str = json.dumps(blind_payload, ensure_ascii=False, indent=2) + "\n"
        assert_no_blind_leak(blind_json_str, "round2_blind_test_aggregate.json")
        (BASELINE_DIR / "round2_blind_test_aggregate.json").write_text(blind_json_str, encoding="utf-8")
        bs = blind_payload["blind_test_summary"]
        print(f"\n=== Round 2 最终冻结 blind_test 聚合摘要 (n={bs['total_pairs']}) ===")
        print(
            f"blind: page_acc={bs['page_matching']['overall_accuracy']} "
            f"verdict_acc={bs['verdict_evaluation']['exact_match_accuracy']} "
            f"recall={bs['diff_detection']['overall']['recall']} "
            f"prec_strict={bs['diff_detection']['overall']['precision_strict']} "
            f"fail_closed={bs['verdict_evaluation']['fail_closed_violations']}"
        )
        return

    dev_val_payload, blind_payload = run_baseline_evaluation()
    assert blind_payload is not None
    ds = dev_val_payload["dev_summary"]
    vs = dev_val_payload["val_summary"]
    bs = blind_payload["blind_test_summary"]
    print("\n=== Phase 0-C 基线聚合摘要 ===")
    print(
        f"dev  (n={ds['total_pairs']}): verdict_acc={ds['verdict_evaluation']['exact_match_accuracy']} "
        f"recall={ds['diff_detection']['overall']['recall']} "
        f"prec_strict={ds['diff_detection']['overall']['precision_strict']} "
        f"fail_closed={ds['verdict_evaluation']['fail_closed_violations']}"
    )
    print(
        f"val  (n={vs['total_pairs']}): verdict_acc={vs['verdict_evaluation']['exact_match_accuracy']} "
        f"recall={vs['diff_detection']['overall']['recall']} "
        f"prec_strict={vs['diff_detection']['overall']['precision_strict']} "
        f"fail_closed={vs['verdict_evaluation']['fail_closed_violations']}"
    )
    print(
        f"blind(n={bs['total_pairs']}): verdict_acc={bs['verdict_evaluation']['exact_match_accuracy']} "
        f"recall={bs['diff_detection']['overall']['recall']} "
        f"prec_strict={bs['diff_detection']['overall']['precision_strict']} "
        f"fail_closed={bs['verdict_evaluation']['fail_closed_violations']}"
    )


if __name__ == "__main__":
    main()
