"""Microbench: PaddleOCR vs RapidOCR on one rendered page + hybrid SHA uniqueness."""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(line_buffering=True)  # type: ignore[attr-defined]


def main() -> int:
    os.environ.setdefault("PERF_EMULATED_CPUS", "4")
    from app.services.pdf_compare.session import DocumentSession
    from app.services.pdf_compare.extract import extract_document
    from app.services.pdf_compare import ocr_qr as ocr

    old = Path(r"D:\Print-Platform\.data\perf_samples\old.pdf").read_bytes()
    new = Path(r"D:\Print-Platform\.data\perf_samples\new.pdf").read_bytes()

    with DocumentSession(old) as osess, DocumentSession(new) as nsess:
        old_doc = extract_document(old, session=osess)
        new_doc = extract_document(new, session=nsess)

        # Collect hybrid image sha uniqueness across both sides.
        sha_counts: dict[str, int] = {}
        hybrid_pages = 0
        for side, pages in (("old", old_doc["pages"]), ("new", new_doc["pages"])):
            for page in pages:
                if not (page.get("needsHybridOcr") or not page.get("textExtractable")):
                    continue
                hybrid_pages += 1
                for img in page.get("images") or []:
                    sha = str(img.get("sha256") or "")
                    if sha:
                        sha_counts[sha] = sha_counts.get(sha, 0) + 1

        print(
            json.dumps(
                {
                    "hybridOrFullPages": hybrid_pages,
                    "uniqueImageShas": len(sha_counts),
                    "repeatedShas": sum(1 for c in sha_counts.values() if c > 1),
                    "topRepeated": sorted(sha_counts.values(), reverse=True)[:10],
                },
                ensure_ascii=False,
            ),
            flush=True,
        )

        # Find first full-OCR page on old.
        full_page = next(p for p in old_doc["pages"] if not p.get("textExtractable"))
        pno = int(full_page["pageNumber"])
        img = osess.render_page(pno, ocr.OCR_RENDER_DPI, cache=False)
        print(f"render page={pno} shape={img.shape} dpi={ocr.OCR_RENDER_DPI}", flush=True)

        # Warm + time current default engine (paddle).
        t0 = time.perf_counter()
        engine = ocr._ocr_engine()
        t_init = time.perf_counter() - t0
        print(f"default engine init {t_init*1000:.0f}ms method={ocr.OCR_METHOD} eng={type(engine)}", flush=True)

        t0 = time.perf_counter()
        units = ocr._ocr_image(img, dpi=ocr.OCR_RENDER_DPI, offset_pt=(0.0, 0.0))
        t_run = time.perf_counter() - t0
        print(f"default OCR run {t_run*1000:.0f}ms units={len(units)}", flush=True)

        # Force RapidOCR path by resetting singleton and preference.
        ocr._OCR_ENGINE = None  # type: ignore[attr-defined]
        ocr._OCR_ERROR = ""  # type: ignore[attr-defined]
        os.environ["OCR_ENGINE_PREFERENCE"] = "rapidocr"
        t0 = time.perf_counter()
        engine2 = ocr._ocr_engine()
        t_init2 = time.perf_counter() - t0
        print(f"rapid engine init {t_init2*1000:.0f}ms method={ocr.OCR_METHOD} eng={type(engine2)}", flush=True)
        t0 = time.perf_counter()
        units2 = ocr._ocr_image(img, dpi=ocr.OCR_RENDER_DPI, offset_pt=(0.0, 0.0))
        t_run2 = time.perf_counter() - t0
        print(f"rapid OCR run {t_run2*1000:.0f}ms units={len(units2)}", flush=True)

        # Second run (cache / warmed).
        t0 = time.perf_counter()
        units3 = ocr._ocr_image(img, dpi=ocr.OCR_RENDER_DPI, offset_pt=(0.0, 0.0))
        print(f"rapid OCR 2nd { (time.perf_counter()-t0)*1000:.0f}ms units={len(units3)} (dhash cache expected)", flush=True)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
