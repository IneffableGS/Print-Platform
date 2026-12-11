from __future__ import annotations

import json
from pathlib import Path

from app.services.pdf_compare.extract import extract_document
from app.services.pdf_compare.ocr_qr import (
    _find_full_page_clean_scan_image,
    _is_clean_embedded_image,
    _match_clean_image_for_box,
    _merge_uncovered_boxes,
)
from app.services.pdf_compare.session import DocumentSession


def main() -> None:
    new = Path(r"D:\Print-Platform\.data\perf_samples\new.pdf").read_bytes()
    with DocumentSession(new) as sess:
        doc = extract_document(new, session=sess)
        clean_hit = 0
        clean_miss = 0
        for p in doc["pages"]:
            if not p.get("needsHybridOcr"):
                continue
            boxes = _merge_uncovered_boxes(
                list(p.get("uncoveredImageBoxes") or []),
                float(p["width"]),
                float(p["height"]),
            )
            bg = set(p.get("repeatedBgXrefs") or [])
            matches = []
            for b in boxes:
                img = _match_clean_image_for_box(b, p, repeated_bg=bg)
                if img is None:
                    clean_miss += 1
                    matches.append(None)
                else:
                    clean_hit += 1
                    matches.append(str(img.get("sha256") or "")[:12])
            imgs = []
            for img in p.get("images") or []:
                imgs.append(
                    {
                        "sha": str(img.get("sha256") or "")[:12],
                        "clean": _is_clean_embedded_image(img, p, repeated_bg=bg),
                        "hasSmask": bool(img.get("hasSmask")),
                        "hasMask": bool(img.get("hasMask")),
                        "maskOnly": bool(img.get("maskOnly")),
                        "shaEmpty": not bool(img.get("sha256")),
                    }
                )
            full = _find_full_page_clean_scan_image(p, bg)
            print(
                json.dumps(
                    {
                        "page": p["pageNumber"],
                        "chars": p["charCount"],
                        "drawings": p.get("drawingCount"),
                        "boxes": len(boxes),
                        "matches": matches,
                        "fullScan": None if full is None else str(full.get("sha256") or "")[:12],
                        "imgs": imgs,
                    },
                    ensure_ascii=False,
                )
            )
        print(json.dumps({"clean_hit": clean_hit, "clean_miss": clean_miss}))


if __name__ == "__main__":
    main()
