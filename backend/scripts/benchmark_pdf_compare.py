"""Phase 0 长保单性能、渲染次数与峰值 RSS 基准剖析脚本。

用法示例（在 backend 目录执行）：
    .\\.venv\\Scripts\\python.exe scripts/benchmark_pdf_compare.py --pages 80
"""

from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import sys
import time
from typing import Any

import cv2
import numpy as np
import pymupdf

_BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(_BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(_BACKEND_ROOT))

from app.services.pdf_compare import engine as engine_mod  # noqa: E402
from app.services.pdf_compare.session import DocumentSession  # noqa: E402


def _current_and_peak_rss_mb() -> tuple[float, float]:
    """跨平台获取当前进程 RSS 与峰值 RSS（MB）。"""
    if os.name == "nt":
        class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        counters = PROCESS_MEMORY_COUNTERS()
        counters.cb = ctypes.sizeof(PROCESS_MEMORY_COUNTERS)
        k32 = ctypes.windll.kernel32
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        k32.K32GetProcessMemoryInfo.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(PROCESS_MEMORY_COUNTERS),
            wintypes.DWORD,
        ]
        k32.K32GetProcessMemoryInfo.restype = wintypes.BOOL
        handle = k32.GetCurrentProcess()
        if k32.K32GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
            return (
                round(counters.WorkingSetSize / (1024 * 1024), 2),
                round(counters.PeakWorkingSetSize / (1024 * 1024), 2),
            )
        return 0.0, 0.0

    import resource

    peak_kb = float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    cur_mb = 0.0
    try:
        with open("/proc/self/statm", "r", encoding="utf-8") as fh:
            parts = fh.read().split()
            if len(parts) >= 2:
                cur_mb = int(parts[1]) * os.sysconf("SC_PAGE_SIZE") / (1024 * 1024)
    except Exception:
        pass
    return round(cur_mb, 2), round(peak_kb / 1024.0, 2)


def _make_small_logo_png() -> bytes:
    """生成模拟电子保单页眉企业小 Logo（面积远小于 25% 页面积）。"""
    arr = np.full((48, 160, 3), 255, dtype=np.uint8)
    cv2.rectangle(arr, (4, 4), (44, 44), (30, 50, 190), -1)
    cv2.rectangle(arr, (54, 14), (152, 34), (180, 60, 30), -1)
    ok, buf = cv2.imencode(".png", arr)
    assert ok
    return bytes(buf)


def build_synthetic_policy_pair(
    pages: int = 80,
    *,
    mutate_header_unit: bool = True,
    mutate_amount: bool = True,
    cross_engine_shift_pt: float = 0.6,
) -> tuple[bytes, bytes]:
    """构造逼真的 60-128 页原生电子保单测试对（含页眉小 Logo、多页现金价值表、条款正文）。"""
    logo_png = _make_small_logo_png()

    def _build_one(is_new: bool) -> bytes:
        doc = pymupdf.open()
        dx = cross_engine_shift_pt if is_new else 0.0
        for pno in range(1, pages + 1):
            page = doc.new_page(width=595, height=842)
            # 重复页眉小 Logo（每页均出现，面积 < 2% 页面积，复现现网 QR 误触发陷阱）
            page.insert_image(pymupdf.Rect(36, 20, 116, 44), stream=logo_png)
            page.insert_text((130 + dx, 36), "RUIZHONG LIFE INSURANCE POLICY CONTRACT", fontsize=9)
            page.insert_text((260 + dx, 820), f"Page {pno} of {pages}", fontsize=8)

            if pno == 1:
                page.insert_text((48 + dx, 80), "Policy No: 2026509234238988", fontsize=12)
                amt = "100,010.00" if (is_new and mutate_amount) else "100,000.00"
                page.insert_text((48 + dx, 110), f"Sum Insured: RMB {amt}", fontsize=11)
                page.insert_text((48 + dx, 136), "Effective Date: 2026-03-01", fontsize=11)
                page.insert_text((48 + dx, 162), "Beneficiary Share: 1/2", fontsize=11)
            elif 2 <= pno <= min(10, pages):
                # 多页现金价值表（带矢量边框）
                unit = "WAN" if (is_new and mutate_header_unit and pno == 2) else "YUAN"
                headers = ["PolicyYear", "Age", f"CashValue({unit})", "PaidUp"]
                xs = [48, 150, 250, 410, 540]
                top_y = 72
                row_h = 22
                rows_per_page = 28
                for r in range(rows_per_page + 1):
                    y = top_y + r * row_h
                    page.draw_line((xs[0], y), (xs[-1], y), width=0.5)
                for x in xs:
                    page.draw_line((x, top_y), (x, top_y + rows_per_page * row_h), width=0.5)
                for c, htxt in enumerate(headers):
                    page.insert_text((xs[c] + 6 + dx, top_y + 15), htxt, fontsize=9)
                base_yr = (pno - 2) * (rows_per_page - 1)
                for r in range(1, rows_per_page):
                    yr = base_yr + r
                    y = top_y + r * row_h + 15
                    vals = [str(yr), str(30 + yr), f"{yr * 1250 + 5000:,.2f}", f"{yr * 800:,.2f}"]
                    for c, val in enumerate(vals):
                        page.insert_text((xs[c] + 6 + dx, y), val, fontsize=9)
            else:
                # 密集条款正文页（含数字年份与小数，模拟现网正文页触发 _looks_tabular 的场景）
                page.insert_text((48 + dx, 80), f"Article {pno}.1 Insurance Coverage and Waiting Period", fontsize=11)
                y = 110
                for ln in range(28):
                    txt = (
                        f"Clause {pno}.{ln + 1}: Within 90 days waiting period or age 65, "
                        f"benefit ratio is 100.00% with base rate 3.50% per policy year {ln + 1}."
                    )
                    page.insert_text((48 + dx, y), txt, fontsize=9)
                    y += 22
        data = doc.tobytes(garbage=3, deflate=True)
        doc.close()
        return data

    return _build_one(False), _build_one(True)


def _diff_fingerprint(diff: dict[str, Any]) -> tuple[Any, ...]:
    return (
        str(diff.get("diffType") or diff.get("type") or ""),
        str(diff.get("risk") or ""),
        diff.get("oldPage"),
        diff.get("newPage"),
        str(diff.get("oldText") or "").strip()[:80],
        str(diff.get("newText") or "").strip()[:80],
    )


def _compare_against_baseline(current_result: dict[str, Any], baseline_path: Path) -> dict[str, Any]:
    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
    base_diffs = baseline.get("diffs") or []
    cur_diffs = current_result.get("diffs") or []
    base_fp = {_diff_fingerprint(d) for d in base_diffs}
    cur_fp = {_diff_fingerprint(d) for d in cur_diffs}
    base_high = {_diff_fingerprint(d) for d in base_diffs if d.get("risk") == "high"}
    cur_high = {_diff_fingerprint(d) for d in cur_diffs if d.get("risk") == "high"}
    missing_high = sorted(base_high - cur_high)
    empty_unanchored = [
        d.get("id")
        for d in cur_diffs
        if not str(d.get("oldText") or "").strip()
        and not str(d.get("newText") or "").strip()
        and not d.get("oldBbox")
        and not d.get("newBbox")
    ]
    return {
        "baselineVerdict": baseline.get("verdictCode"),
        "currentVerdict": current_result.get("verdictCode"),
        "verdictMatch": baseline.get("verdictCode") == current_result.get("verdictCode"),
        "baselineDiffCount": len(base_diffs),
        "currentDiffCount": len(cur_diffs),
        "baselineHighRiskCount": len(base_high),
        "currentHighRiskCount": len(cur_high),
        "missingFromCurrentCount": len(base_fp - cur_fp),
        "addedInCurrentCount": len(cur_fp - base_fp),
        "missingHighRiskCount": len(missing_high),
        "missingHighRiskSamples": [list(x) for x in missing_high[:5]],
        "unanchoredEmptyDiffs": empty_unanchored,
        "parityOk": (
            baseline.get("verdictCode") == current_result.get("verdictCode")
            and len(missing_high) == 0
            and len(empty_unanchored) == 0
        ),
    }


def run_benchmark(
    pages: int,
    *,
    old_path: Path | None = None,
    new_path: Path | None = None,
    visual_mode: str = "native_roi_fast",
    save_json: Path | None = None,
    baseline_json: Path | None = None,
    save_heatmaps_only_on_diff: bool = True,
) -> dict[str, Any]:
    if old_path and new_path:
        old_bytes = old_path.read_bytes()
        new_bytes = new_path.read_bytes()
        old_name = old_path.name
        new_name = new_path.name
        synthetic = False
    else:
        old_bytes, new_bytes = build_synthetic_policy_pair(pages=pages)
        old_name = "old_policy.pdf"
        new_name = "new_policy.pdf"
        synthetic = True

    rss_before, _ = _current_and_peak_rss_mb()
    cpu_start = time.process_time()
    t_start = time.perf_counter()
    result = engine_mod.compare_pdf_bytes(
        old_bytes,
        new_bytes,
        task_id="BENCH-001",
        old_name=old_name,
        new_name=new_name,
        save_heatmaps_only_on_diff=save_heatmaps_only_on_diff,
        visual_mode=visual_mode,
    )
    wall_s = max(1e-6, time.perf_counter() - t_start)
    cpu_s = max(0.0, time.process_time() - cpu_start)
    rss_after, rss_peak = _current_and_peak_rss_mb()

    if save_json is not None:
        save_json.parent.mkdir(parents=True, exist_ok=True)
        save_json.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    summary = result.get("summary") or {}
    perf = summary.get("performance") or {}
    diffs = result.get("diffs") or []
    report: dict[str, Any] = {
        "source": "synthetic" if synthetic else "real_pdf",
        "oldFile": old_name,
        "newFile": new_name,
        "oldPages": summary.get("oldPageCount"),
        "newPages": summary.get("newPageCount"),
        "visualMode": result.get("visualAuditMode"),
        "totalMs": round(wall_s * 1000.0, 2),
        "cpuMs": round(cpu_s * 1000.0, 2),
        "avgCpuCoresUsed": round(cpu_s / wall_s, 2),
        "stageTimingsMs": perf.get("stageTimingsMs") or {},
        "renderTotals": {
            "renderCount": perf.get("renderCount", 0),
            "clipRenderCount": perf.get("clipRenderCount", 0),
            "dhashRenderCount": perf.get("dhashRenderCount", 0),
            "cacheHits": perf.get("cacheHits", 0),
        },
        "visualAudit": summary.get("visualAudit") or {},
        "rssMb": {"before": rss_before, "after": rss_after, "peak": rss_peak},
        "verdict": result.get("verdictCode"),
        "diffCount": len(diffs),
        "highRiskCount": summary.get("highRiskCount", 0),
        "coverage": summary.get("coverage"),
    }
    if synthetic:
        header_unit_hit = any(
            "WAN" in str(d.get("newText") or "") or "YUAN" in str(d.get("oldText") or "")
            for d in diffs
        )
        amount_hit = any(
            "100,010.00" in str(d.get("newText") or "") or "100,000.00" in str(d.get("oldText") or "")
            for d in diffs
        )
        report["probes"] = {"amountHit": amount_hit, "tableHeaderUnitHit": header_unit_hit}
    if baseline_json is not None and baseline_json.exists():
        report["baselineParity"] = _compare_against_baseline(result, baseline_json)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Benchmark pdf_compare on real business PDFs or synthetic long policies."
    )
    parser.add_argument("--old", type=Path, default=None, help="Path to baseline/old PDF file")
    parser.add_argument("--new", type=Path, default=None, help="Path to target/new PDF file")
    parser.add_argument("--pages", type=int, default=70, help="Pages per synthetic PDF side (default: 70)")
    parser.add_argument(
        "--visual-mode",
        choices=["native_roi_fast", "strict_full_raster"],
        default="native_roi_fast",
        help="Visual comparison mode (default: native_roi_fast)",
    )
    parser.add_argument("--save-json", type=Path, default=None, help="Save full compare result JSON for parity diffing")
    parser.add_argument("--baseline-json", type=Path, default=None, help="Verify diff parity against saved baseline JSON")
    args = parser.parse_args()
    report = run_benchmark(
        args.pages,
        old_path=args.old,
        new_path=args.new,
        visual_mode=args.visual_mode,
        save_json=args.save_json,
        baseline_json=args.baseline_json,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
