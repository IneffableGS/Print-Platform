# PDF compare acceptance corpus

Labeled cases used by `tests/test_pdf_compare_metrics.py`.

Each case has:

- `old.pdf` / `new.pdf` generated in the test process
- `expected.json` listing required diff signals (`mustDetect`) and forbidden false positives (`mustNotDetect`)

Metrics:

- Precision / Recall over required detections
- Critical-field accuracy for amount / date / policy-year table cells
