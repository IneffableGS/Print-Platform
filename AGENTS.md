# Agent instructions

## Frontend design

`DESIGN.md` is the only frontend design spec for this repository.

1. Read `DESIGN.md` before any frontend UI or UX change.
2. New and modified interface must use its tokens, type scale, spacing, and component rules.
3. If a change introduces a color, type size, spacing step, shadow, radius, motion, or component pattern, update `DESIGN.md` in the same change.
4. If the spec and the code disagree, correct one of them in that change. Do not leave two standards in place.
5. When a rule is retired, delete it from `DESIGN.md` and from the code that implemented it.
6. Do not add a second design-spec file. Product facts belong in `PRODUCT.md`. Visual decisions belong in `DESIGN.md`.

## PDF comparison engine & Fail-Closed invariants

1. **Fail-Closed verdict precedence**: Never emit `CONSISTENT` ("一致") when parsing errors, CMap garbling, OCR runtime/all-low-confidence failures, QR decode failures, uncertain page alignment, or incomplete coverage occur. Always emit `NEEDS_REVIEW` or `INDETERMINATE` with explicit uninspected regions.
2. **Evidence-first & no silent suppression**: `fusion.py` must only link, corroborate, explain, or flag conflicts on immutable `DifferenceEvidence` entries — never silently delete detector findings, use unordered bag-of-words table washing, or use oversized union masks to suppress residual visual diffs.
3. **No decoupled relocation washing**: Cross-page KV relocation suppression (`semantic.py`) must require strict adjacent label–value pairing within a bounded window (`±1` page); never suppress based on independent label/value substrings across distant pages. Order-inverted clauses (`reflow.py`) whose text or numeric tokens changed must still emit substantive diffs.
4. **Numeric & prefix guardrails**: `critical_tokens` (`normalize.py`) must normalize thousands separators before extracting numbers and preserve bare short integers (`1–5` digits) so waiting periods, percentages, and amounts cannot be washed away. List-prefix noise rules (`text_diff.py`) must enforce strict clause/colon boundaries and reject numeric/unit suffixes.
5. **Single source of truth for core checks & deterministic final-verify guardrails**: Authoritative `coreChecks` for both `policy_contract` and `product_manual` come from the backend comparison engine (`engineTask.coreChecks`). LLM verification is read-only assist; `final_verify.py` deterministic guardrails must cover all core policy fields, `RiderSchedule`, and product-manual critical fields, and must never allow AI overrides to `PASS`/`PENDING_RETEST` on `OLD_PLATFORM_DIFF` or both-empty `BOTH_DIFF`.
6. **Coverage honesty**: Keep transparent `/SMask` & alpha compositing on embedded images (`graphics.py`), vector checkbox/stamp/QR checks, and zero-dependency SM2/SM3 cryptographic verification (`objects.py`) honest — never mark unverified CA chains or unsupported algorithms as verified, and keep `calibrationStatus` honest until refit on an independent calibration split.
7. **Engine v3.0 5-layer & native-ROI invariants**:
   - Maintain strict unidirectional layer dependencies (L5 Runtime → L4 Native Detection → L3 LogicalDocument IR → L2 Deterministic Verdict → L1 Read-Only Audit/Explanation); never introduce full-page vision neural models in the main comparison pipeline.
   - `native_roi_fast` visual mode (`visual.py`) may skip full-page 96 DPI rasterization ONLY when structural diffs have run and both pages pass `_is_healthy_native_pair` (healthy native text, no garbled font/CMap, no OCR, no large uncovered/uninspected image, no vector-over-text occlusion, no dense non-table vectors, no graphic/QR/layout diff); otherwise escalate to full 96 DPI visual check.
   - Keep flat top-level `diffs[]` backward-compatible alongside additive `diffCards[]`, `noiseTier`, `oldCharBBoxes`/`newCharBBoxes`, and `layoutHealth`; never allow LLM semantic folding (`llm_triage.py`) to touch numeric, date, ID, negation/polarity, entity, table, graphic, QR, signature, or layout-health findings.
8. **Universal document comparison & sidebar UX invariants**:
   - Keep brand and UI naming aligned with the general-purpose comparison platform (`瑞智核芯 • 通用文档比对`, workspace heading `双版文档对比`, document sides `基准文档` / `目标文档`, document type order `自动识别 | 通用文档 | 电子保单 | 产品说明书`) while preserving backward-compatible API keys, routes, and `policy_contract` / `product_manual` specialized plugins.
   - Keep the comparison sidebar empty before a comparison task finishes (`shouldShowSidebarDiffPanel`). Never render unanchored empty ghost diff cards where both `oldText` and `newText` are empty and no PDF bbox exists; ensure blank/image-only/structural page diffs carry human-readable descriptions (`text_diff.py`, `tables.py`, `pdfCompareHelpers.ts`).
   - Hide `metadata` and `page_geometry` diffs for `product_manual` in both policy output and sidebar filtering.
   - Top-level verdict KPI must report pure document consistency states (`一致 / 不一致 / 需复核 / 无法判定`, etc.) rather than release-blocking risk jargon (`严禁上线 · 致命`), and KPI Cell 4 must never expose concrete AI model names.
   - Dual-pane canvas toolbar uses clean `-` / `+` zoom buttons without the retired `适应宽度` button.
9. **AI foundation model trace observability & secret redaction**:
   - Every foundation model invocation (`model_scene.py`, `llm_triage.py`, `final_verify.py`) must redact `MODEL_CLIENT_SEC`, `MODEL_CLIENT_KEY`, and bearer/scene tokens via `redact_text(...)` before persisting to `aiTrace` / `pdf_compare_tasks.result_json` / S3 `result.json` or emitting `[AI_SCENE_TRACE]` logs (raw I/O logging controlled by `MODEL_LOG_RAW_IO` / `MODEL_LOG_RAW_MAX_CHARS`).
   - Preserve the backward-compatible `model_scene.complete(...) -> str` signature alongside `complete_with_trace(...)` and `capture_ai_traces()`, and persist traces even on malformed-JSON or model-exception fallbacks without weakening deterministic guardrails.
   - Expose unified `/ai-trace` inspection endpoints across manual compare tasks, batch items, and archived verification records, rendered via the shared `DESIGN.md`-compliant `AiTraceViewer` / `AiTraceModal` component.

## Runtime isolation, performance, dependencies & ground truth hygiene

1. **Subprocess, per-slot isolation & batch S3 resilience**: Keep interactive single-document comparison isolated in its `spawn` child process (`COMPARE_USE_SUBPROCESS`, warm-worker reuse/prewarm via `COMPARE_WORKER_REUSE` / `COMPARE_WORKER_PREWARM`, host-aware `COMPARE_MAX_CONCURRENCY`, `COMPARE_WORKER_MAX_TASKS` / `COMPARE_WORKER_RSS_RECYCLE_MB` recycling, timeout/cancel hard-kill, `COMPARE_MAX_PAGES` guard) and batch execution isolated in per-slot single-worker pools so one stuck or crashing PDF only kills its own child PID. Keep S3 connect/read timeout retries, structured network error normalization, and cross-state failure recovery intact in `s3_client.py` and `batch_runner.py`.
2. **4C/8GB performance optimization parity**: Never trade detection recall, evidence fidelity, or Fail-Closed safety for speed. Preserve equivalence and Fail-Closed guards across anchor-based `text_diff._align`, spatial-indexed `graphics._filter_non_table_drawings`, bucketed `vector_table` matching, grid precheck in `tables.py`, bounded compressed render cache eviction in `session.py`, visual-hash hybrid OCR reuse in `extract.py`/`ocr_qr.py`, signature Fail-Closed precheck in `objects.py`, and chunk-parallel OCR visual verification in `visual.py`.
3. **OCR CPU threading & engine fallback**: Never let `OMP_NUM_THREADS=1` choke PaddleOCR to a single thread; configure `PADDLE_OCR_CPU_THREADS` explicitly relative to batch concurrency, honor `OCR_ENGINE_PREFERENCE` (`paddleocr` / `rapidocr`) and `PDF_COMPARE_SKIP_UNCHANGED_HYBRID_OCR`, and preload `libgomp.so.1` consistently in `start.sh` and `ocr_qr.py`.
4. **Explicit dependencies & proxy alignment**: Any third-party package imported directly by backend code (e.g., `scipy`, `pymupdf`, `opencv-python-headless`) must be declared in `backend/pyproject.toml`. Keep upload size and timeout limits aligned between `deploy/nginx.conf` and `backend/app/core/config.py`.
5. **Frozen ground truth immutability**: Never modify frozen files under `backend/tests/ground_truth/baseline/` or fit/tune parameters on `blind_test`. Keep `oldContracts` / real policy files strictly read-only and out of Git.

