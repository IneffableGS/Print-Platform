"""Compare PaddleOCR vs RapidOCR and render vs embedded-image extract on one page."""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(line_buffering=True)  # type: ignore[attr-defined]


def main() -> int:
    os.environ["PERF_EMULATED_CPUS"] = "4"
    from app.services.pdf_compare.session import DocumentSession
    from app.services.pdf_compare.extract import extract_document
    from app.services.pdf_compare import ocr_qr as ocr
    import numpy as np
    import cv2

    new = Path(r"D:\Print-Platform\.data\perf_samples\new.pdf").read_bytes()
    with DocumentSession(new) as sess:
        doc = extract_document(new, session=sess)
        page = next(p for p in doc["pages"] if p.get("needsHybridOcr") and p["pageNumber"] == 31)
        pno = int(page["pageNumber"])
        img_meta = next(i for i in page["images"] if i.get("sha256") and not i.get("maskOnly"))
        print("page", pno, "sha", str(img_meta["sha256"])[:16], "xref", img_meta["xref"])

        t0 = time.perf_counter()
        rendered = sess.render_page(pno, ocr.OCR_RENDER_DPI, cache=False)
        print(f"render_page { (time.perf_counter()-t0)*1000:.0f}ms shape={rendered.shape}")

        t0 = time.perf_counter()
        # Extract embedded pixmap via pymupdf
        xref = int(img_meta["xref"])
        pix = sess.doc.extract_image(xref)
        raw = pix["image"]
        arr = np.frombuffer(raw, dtype=np.uint8)
        decoded = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        print(f"extract_image { (time.perf_counter()-t0)*1000:.0f}ms shape={None if decoded is None else decoded.shape} ext={pix.get('ext')}")

        def _bench(label: str, prefer: str, image: np.ndarray) -> None:
            ocr._OCR = None
            ocr._OCR_ERROR = ""
            ocr.OCR_METHOD = "paddleocr"
            os.environ["OCR_ENGINE_PREFERENCE"] = prefer
            t0 = time.perf_counter()
            eng = ocr._ocr_engine()
            t_init = time.perf_counter() - t0
            print(f"{label} init {t_init*1000:.0f}ms method={ocr.OCR_METHOD} type={type(eng)}")
            if eng is None:
                print(f"{label} UNAVAILABLE err={ocr._OCR_ERROR}")
                return
            t0 = time.perf_counter()
            units = ocr._ocr_image(image, dpi=ocr.OCR_RENDER_DPI)
            t1 = time.perf_counter() - t0
            t0 = time.perf_counter()
            units2 = ocr._ocr_image(image.copy(), dpi=ocr.OCR_RENDER_DPI)  # bypass pixel cache via copy? still may hash same
            # force uncached by slightly mutating
            mutated = image.copy()
            mutated[0, 0] = (int(mutated[0, 0, 0]) + 1) % 256
            t0 = time.perf_counter()
            units3 = ocr._ocr_image(mutated, dpi=ocr.OCR_RENDER_DPI)
            print(
                f"{label} ocr1={t1*1000:.0f}ms units={len(units)} "
                f"ocr_mutated={(time.perf_counter()-t0)*1000:.0f}ms units3={len(units3)}"
            )

        _bench("paddle", "paddleocr", rendered)
        _bench("rapid", "rapidocr", rendered)
        if decoded is not None:
            _bench("rapid_embedded", "rapidocr", decoded)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
