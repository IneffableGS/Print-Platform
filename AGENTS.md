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
   - Maintain strict unidirectional layer dependencies (L5 Runtime → L4 Native Detection → L3 LogicalDocument IR → L2 Deterministic Verdict → L1 Read-Only Audit/Explanation); never introduce full-page vision neural models in the main comparison pipeline (always inspect `pymupdf.table.find_tables` and pass `use_layout=False` so PyMuPDF 1.27+/2.x does not invoke hidden ONNX layout analysis, and keep `pypdfium2` C calls serialized under `_PDFIUM_LOCK` in `session.py`).
   - `native_roi_fast` visual mode (`visual.py`) may skip full-page 96 DPI rasterization ONLY when structural diffs have run and both pages pass `_is_healthy_native_pair` (healthy native text, no garbled font/CMap, no OCR, no large uncovered/uninspected image, no vector-over-text occlusion, no dense non-table vectors, no graphic/QR/layout diff); otherwise escalate to full 96 DPI visual check.
   - Keep flat top-level `diffs[]` backward-compatible alongside additive `diffCards[]`, `noiseTier`, `oldCharBBoxes`/`newCharBBoxes`, and `layoutHealth`; never allow LLM semantic folding (`llm_triage.py`) to touch numeric, date, ID, negation/polarity, entity, table, graphic, QR, signature, or layout-health findings.
8. **Universal document comparison, observability & sidebar UX invariants**:
   - Keep brand and UI naming aligned with the general-purpose comparison platform (`瑞智核芯 • 通用文档比对`, workspace heading `双版文档对比`, document sides `基准文档` / `目标文档`, document type order `自动识别 | 通用文档 | 电子保单 | 产品说明书`) while preserving backward-compatible API keys, routes, and `policy_contract` / `product_manual` specialized plugins.
   - Keep the comparison sidebar search box and category filters (`全部 | 文本 | 表格 | 印章`) visible before a comparison finishes; only gate concrete diff cards behind `shouldShowSidebarDiffPanel`. Do not render the retired sidebar「高亮差异」toggle (canvas highlights stay on in side-by-side mode). Never render unanchored empty ghost diff cards where both `oldText` and `newText` are empty and no PDF bbox exists; ensure blank/image-only/structural page diffs carry human-readable descriptions (`text_diff.py`, `tables.py`, `pdfCompareHelpers.ts`).
   - Hide `metadata` and `page_geometry` diffs for `product_manual` in both policy output and sidebar filtering.
   - Top-level verdict KPI must report pure document consistency states (`一致 / 不一致 / 需复核 / 无法判定`, etc.) rather than release-blocking risk jargon (`严禁上线 · 致命`).
   - Dual-pane canvas toolbar uses clean `-` / `+` zoom buttons without the retired `适应宽度` button.
   - Keep the workspace `JSON 对比结果` (`ComparisonJsonPanel`) and `AI 调用情况` (`AiObservabilityPanel`) panels collapsed by default and independently toggleable without affecting background execution or observability recording; display only real backend execution records (never mock AI calls or token counts).
   - Keep batch email source JSON attachment (`attachSourceJson`) opt-in (default off); when enabled, attach only the backend-generated full source JSON (`batch-report-{jobId}.json`, `application/json; charset=utf-8`), show the pre-send summary card only when enabled, and block sending with explicit audit errors whenever the source JSON is missing, failed, or mismatched with the target batch job ID.
9. **Manual batch windows and product manuals**:
   - Keep manual scan windows validated and persisted in the business timezone with half-open `[start, end)` boundaries; restore the original window and source on resume, including historical jobs without `pipelineMode`. For missing object timestamps, do not claim precise partial-hour or partial-day membership; fail explicitly when it cannot be determined. Preserve both day and `year_month_hour` layouts.
   - Preserve product-manual superscript/subscript, wrapped clauses, cross-page paragraphs and continuation tables without suppressing substantive numeric or text changes. Treat recognition and test fixtures as evidence, not proof of real-document acceptance; verify critical fields and coverage on authorized samples separately.

## Runtime isolation, dependencies & ground truth hygiene

1. **Subprocess & per-slot isolation**: Keep interactive single-document comparison isolated in its `spawn` child process (`COMPARE_USE_SUBPROCESS`, warm-worker reuse/prewarm via `COMPARE_WORKER_REUSE` / `COMPARE_WORKER_PREWARM`, host-aware `COMPARE_MAX_CONCURRENCY`, `COMPARE_WORKER_MAX_TASKS` / `COMPARE_WORKER_RSS_RECYCLE_MB` recycling, timeout/cancel hard-kill, `COMPARE_MAX_PAGES` guard) and batch execution isolated in per-slot single-worker pools so one stuck or crashing PDF only kills its own child PID.
2. **OCR CPU threading & engine fallback**: Never let `OMP_NUM_THREADS=1` choke PaddleOCR to a single thread; configure `PADDLE_OCR_CPU_THREADS` explicitly relative to batch concurrency, honor `OCR_ENGINE_PREFERENCE` (`paddleocr` / `rapidocr`) and `PDF_COMPARE_SKIP_UNCHANGED_HYBRID_OCR`, and preload `libgomp.so.1` consistently in `start.sh` and `ocr_qr.py`.
3. **Explicit dependencies & proxy alignment**: Any third-party package imported directly by backend code (e.g., `scipy`, `pymupdf`, `opencv-python-headless`) must be declared in `backend/pyproject.toml`. Keep upload size and timeout limits aligned between `deploy/nginx.conf` and `backend/app/core/config.py`.
4. **Frozen ground truth immutability**: Never modify frozen files under `backend/tests/ground_truth/baseline/` or fit/tune parameters on `blind_test`. Keep `oldContracts` / real policy files strictly read-only and out of Git.
5. **Windows RapidOCR memory and worker recycling**: Preserve the CPU arena initialization hook for the existing Windows RapidOCR ONNX path and restore the library options factory after construction. Read the actual worker working set on Windows and honor `COMPARE_WORKER_RSS_RECYCLE_MB`. Include worker rotation and reinitialization in performance measurements.

## Matrix-Only AI and release verification

1. Route scene requests and explicit AI diagnostics through `model_scene.review_matrix()`. Use the authoritative backend core matrix, keep sensitive field masking and policy identity checks, and validate the response reference, field set and statuses. Page OCR stays local. Keep the retired page-AI routes as compatibility endpoints with unverified responses.
2. Share Token refresh, concurrent slots, rate limiting, retries and circuit state within one API process. Comparison workers and batch slots share that state through the owning process. Account for independent API replicas separately during capacity and acceptance checks.
3. Keep `OFFLINE_READY` as a record of offline verification. Record internal service, native target and real-policy acceptance only when their own checks run. Use [the intranet acceptance checklist](docs/INTRANET_ACCEPTANCE_1.0.0.md) for this release, and store authorized evidence outside Git.
4. Preserve the `ai-studio-import` asset exclusions. Leave `public/fonts` out of new changes on that branch and keep deployment archives, credentials and real-policy evidence out of Git.

## PDF performance verification

1. Compare the same authorized, hashed real PDFs with the same hardware budget, recognition configuration, and task entry point. On Windows, include the API and its worker tree in the Job Object, and verify membership, CPU affinity, and memory limits. For the 4-core, 8-GiB and 30-second objective, retain at least three complete consecutive runs per version and require each timed run to meet the target.
2. Measure elapsed time from submission through receipt of the complete terminal result. Preserve raw timings, stage and resource logs, and page coverage records. Report engine-only timing, warm-worker state, and actual model execution with their own boundaries. Use a contemporaneous control when host performance varies.
3. Verify input page participation, uninspected regions, findings, original evidence, core fields, and Fail-Closed before accepting a speedup. Compare OCR output and thresholds when changing batching or runtime settings. Keep exported real-document evidence outside Git and roll back candidates that regress quality or fail to deliver verified end-to-end benefit. Do not use cached final results or reduced detector coverage to satisfy the performance target.
