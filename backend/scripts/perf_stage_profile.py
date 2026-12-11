"""Stage-level profiler for PDF compare (writes progress to --out continuously)."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

# Ensure unbuffered prints for long OCR runs.
sys.stdout.reconfigure(line_buffering=True)  # type: ignore[attr-defined]
sys.stderr.reconfigure(line_buffering=True)  # type: ignore[attr-defined]


def _log(fh, msg: str) -> None:
    line = f"[{time.strftime('%H:%M:%S')}] {msg}"
    print(line, flush=True)
    fh.write(line + "\n")
    fh.flush()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--old", required=True)
    ap.add_argument("--new", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--skip-visual", action="store_true")
    ap.add_argument("--skip-ocr", action="store_true")
    ap.add_argument("--llm-off", action="store_true", default=True)
    args = ap.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    log_path = out / "stage_profile.log"
    fh = log_path.open("w", encoding="utf-8")

    os.environ.setdefault("PERF_EMULATED_CPUS", "4")
    # Keep LLM off for deterministic stage timing unless explicitly needed.
    if args.llm_off:
        os.environ["PDF_COMPARE_LLM_ASSIST"] = "false"

    t_import0 = time.perf_counter()
    from app.services.pdf_compare.session import DocumentSession
    from app.services.pdf_compare.extract import extract_document
    from app.services.pdf_compare.match import match_pages
    from app.services.pdf_compare.ocr_qr import apply_ocr_and_qr
    from app.services.pdf_compare.tables import diff_tables_with_audit
    from app.services.pdf_compare.text_diff import diff_matched_pages
    from app.services.pdf_compare.graphics import diff_graphics
    from app.services.pdf_compare.objects import inspect_pdf_objects
    from app.services.pdf_compare.visual import compare_visual, verify_ocr_diffs_visually
    from app.services.pdf_compare.feature_flags import resolve_feature_flags
    from app.services.pdf_compare.fusion import dedupe_and_cluster_structural_diffs, collect_explained_boxes
    from app.services.pdf_compare.evidence import EvidenceLedger
    from app.services.pdf_compare.semantic import refine_semantic_diffs, apply_calibrated_confidence
    _log(fh, f"imports done in {(time.perf_counter()-t_import0)*1000:.0f}ms flags={resolve_feature_flags()}")

    old_bytes = Path(args.old).read_bytes()
    new_bytes = Path(args.new).read_bytes()
    _log(fh, f"loaded PDFs old={len(old_bytes)} new={len(new_bytes)}")

    stages: dict[str, float] = {}
    page_stats: dict[str, object] = {}
    t_total = time.perf_counter()

    try:
        with DocumentSession(old_bytes) as old_session, DocumentSession(new_bytes) as new_session:
            t0 = time.perf_counter()
            with ThreadPoolExecutor(max_workers=2, thread_name_prefix="pdf-extract") as pool:
                fut_old = pool.submit(extract_document, old_bytes, session=old_session)
                fut_new = pool.submit(extract_document, new_bytes, session=new_session)
                old_doc = fut_old.result()
                new_doc = fut_new.result()
            stages["extractMs"] = round((time.perf_counter() - t0) * 1000, 1)
            _log(
                fh,
                f"extract done {stages['extractMs']}ms oldPages={old_doc['pageCount']} newPages={new_doc['pageCount']}",
            )

            def _ocr_need(pages):
                full = sum(1 for p in pages if not p.get("textExtractable"))
                hybrid = sum(1 for p in pages if p.get("textExtractable") and p.get("needsHybridOcr"))
                return {"fullOcrPages": full, "hybridOcrPages": hybrid, "nativeText": sum(1 for p in pages if p.get("textExtractable"))}

            page_stats["old"] = _ocr_need(old_doc["pages"])
            page_stats["new"] = _ocr_need(new_doc["pages"])
            page_stats["oldDrawings"] = sum(int(p.get("drawingCount") or 0) for p in old_doc["pages"])
            page_stats["newDrawings"] = sum(int(p.get("drawingCount") or 0) for p in new_doc["pages"])
            page_stats["oldImages"] = sum(int(p.get("imageCount") or 0) for p in old_doc["pages"])
            page_stats["newImages"] = sum(int(p.get("imageCount") or 0) for p in new_doc["pages"])
            _log(fh, f"pageStats={json.dumps(page_stats, ensure_ascii=False)}")

            pairs = None
            if not args.skip_ocr:
                t0 = time.perf_counter()
                # Mirror engine: pre-match when skip_unchanged_hybrid_ocr is on.
                flags = resolve_feature_flags()
                pre_pairs = None
                if flags.skip_unchanged_hybrid_ocr and any(
                    p.get("needsHybridOcr") and p.get("textExtractable") for p in old_doc["pages"]
                ) and any(
                    p.get("needsHybridOcr") and p.get("textExtractable") for p in new_doc["pages"]
                ):
                    pre_pairs = match_pages(old_doc["pages"], new_doc["pages"])
                    _log(fh, f"pre_match pairs={len(pre_pairs)} in {(time.perf_counter()-t0)*1000:.0f}ms")

                def progress_callback(stage, message, percent):
                    _log(fh, f"progress {stage} {percent}% {message}")

                t_ocr = time.perf_counter()
                _, ocr_state, qr_state = apply_ocr_and_qr(
                    old_bytes,
                    new_bytes,
                    old_doc["pages"],
                    new_doc["pages"],
                    old_session=old_session,
                    new_session=new_session,
                    progress_callback=progress_callback,
                    pre_pairs=pre_pairs,
                    policy_id="general",
                )
                stages["ocrQrMs"] = round((time.perf_counter() - t_ocr) * 1000, 1)
                page_stats["ocrState"] = ocr_state
                page_stats["qrState"] = qr_state
                page_stats["ocrCacheReused"] = sum(
                    1 for p in old_doc["pages"] + new_doc["pages"] if p.get("ocrCacheReused")
                )
                page_stats["hybridSkippedUnchanged"] = sum(
                    1 for p in old_doc["pages"] + new_doc["pages"] if p.get("hybridOcrSkippedUnchanged")
                )
                _log(
                    fh,
                    f"ocr done {stages['ocrQrMs']}ms state={ocr_state} cacheReused={page_stats['ocrCacheReused']} "
                    f"hybridSkipped={page_stats['hybridSkippedUnchanged']}",
                )
                pairs = pre_pairs if (pre_pairs is not None and ocr_state == "not_needed") else match_pages(
                    old_doc["pages"], new_doc["pages"]
                )
            else:
                pairs = match_pages(old_doc["pages"], new_doc["pages"])
                page_stats["ocrState"] = "skipped_by_profiler"

            t0 = time.perf_counter()
            stages["matchMs"] = round((time.perf_counter() - t0) * 1000, 1)  # match already done above if OCR path
            # Recompute match timing cleanly when OCR skipped path already matched.
            if args.skip_ocr:
                t0 = time.perf_counter()
                pairs = match_pages(old_doc["pages"], new_doc["pages"])
                stages["matchMs"] = round((time.perf_counter() - t0) * 1000, 1)

            t0 = time.perf_counter()
            table_diffs, table_audit = diff_tables_with_audit(old_doc["pages"], new_doc["pages"], pairs)
            diffs = diff_matched_pages(
                old_doc["pages"],
                new_doc["pages"],
                pairs,
                verified_old_table_boxes=table_audit.get("verifiedOldBoxes"),
                verified_new_table_boxes=table_audit.get("verifiedNewBoxes"),
                matched_table_pairs=table_audit.get("matchedPairs"),
            )
            diffs.extend(table_diffs)
            stages["tablesAndTextMs"] = round((time.perf_counter() - t0) * 1000, 1)
            _log(fh, f"tables+text {stages['tablesAndTextMs']}ms diffs={len(diffs)}")

            t0 = time.perf_counter()
            obj_diffs, objects_state, integrity_state, pdf_objects_summary = inspect_pdf_objects(
                old_bytes,
                new_bytes,
                old_doc,
                new_doc,
                pairs,
                old_session=old_session,
                new_session=new_session,
            )
            diffs.extend(diff_graphics(old_doc["pages"], new_doc["pages"], pairs))
            diffs.extend(obj_diffs)
            ledger = EvidenceLedger()
            ledger.record(diffs)
            diffs = dedupe_and_cluster_structural_diffs(
                diffs, old_pages=old_doc["pages"], new_pages=new_doc["pages"], ledger=ledger
            )
            stages["objectsAndGraphicsMs"] = round((time.perf_counter() - t0) * 1000, 1)
            _log(fh, f"objects+graphics {stages['objectsAndGraphicsMs']}ms diffs={len(diffs)}")

            if not args.skip_visual:
                t0 = time.perf_counter()
                visual_reg_cache: dict = {}
                diffs = verify_ocr_diffs_visually(
                    diffs,
                    old_doc["pages"],
                    new_doc["pages"],
                    pairs,
                    old_session=old_session,
                    new_session=new_session,
                    registration_cache=visual_reg_cache,
                )
                stages["visualVerifyMs"] = round((time.perf_counter() - t0) * 1000, 1)
                explained = collect_explained_boxes(diffs)
                t0 = time.perf_counter()
                visual_diffs, visual_pages, visual_state = compare_visual(
                    old_bytes,
                    new_bytes,
                    old_doc["pages"],
                    new_doc["pages"],
                    pairs,
                    None,
                    explained_boxes=explained,
                    only_on_diff=True,
                    old_session=old_session,
                    new_session=new_session,
                    structural_diffs=diffs,
                    registration_cache=visual_reg_cache,
                )
                stages["visualCompareMs"] = round((time.perf_counter() - t0) * 1000, 1)
                diffs.extend(visual_diffs)
                native_fast = sum(1 for vp in visual_pages if vp.get("nativeFastPath"))
                full_raster = sum(
                    1
                    for vp in visual_pages
                    if not vp.get("nativeFastPath")
                    and not vp.get("identicalBytes")
                    and vp.get("visualStatus") != "skipped_by_mode"
                )
                page_stats["visualState"] = visual_state
                page_stats["nativeFastPages"] = native_fast
                page_stats["fullRasterPages"] = full_raster
                page_stats["visualPages"] = len(visual_pages)
                _log(
                    fh,
                    f"visual verify={stages['visualVerifyMs']}ms compare={stages['visualCompareMs']}ms "
                    f"nativeFast={native_fast} fullRaster={full_raster} state={visual_state}",
                )
            else:
                stages["visualVerifyMs"] = 0.0
                stages["visualCompareMs"] = 0.0

            t0 = time.perf_counter()
            diffs = refine_semantic_diffs(diffs, old_doc["pages"], new_doc["pages"])
            apply_calibrated_confidence(diffs, old_doc["pages"], new_doc["pages"], pairs)
            stages["finalizeMs"] = round((time.perf_counter() - t0) * 1000, 1)
            stages["totalMs"] = round((time.perf_counter() - t_total) * 1000, 1)
            page_stats["diffCount"] = len(diffs)
            _log(fh, f"DONE total={stages['totalMs']}ms diffs={len(diffs)} stages={stages}")

            report = {
                "stagesMs": stages,
                "pageStats": page_stats,
                "totalS": round(stages["totalMs"] / 1000.0, 3),
                "oldPageCount": old_doc["pageCount"],
                "newPageCount": new_doc["pageCount"],
            }
            (out / "stage_report.json").write_text(
                json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            return 0
    except Exception:
        _log(fh, "EXCEPTION\n" + traceback.format_exc())
        return 1
    finally:
        fh.close()


if __name__ == "__main__":
    raise SystemExit(main())
