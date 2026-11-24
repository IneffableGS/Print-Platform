# PDF Compare Phases 3–5 Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Finish vector/image/visual compare, OCR+QR supplement, and labeled corpus metrics, then factually verify.

**Architecture:** Keep `/api/v1/pdf-compare` sync path. Add `graphics.py`, `visual.py`, `ocr_qr.py`, corpus under `backend/tests/fixtures/pdf_compare_corpus/`. Heatmaps live in task folder and are served by API. No global registration-only verdict; keep before/after registration metrics.

**Tech:** OpenCV headless + NumPy for visual/SSIM/heatmap; RapidOCR (Windows-practical OCR, method recorded) with optional Paddle later; zxing-cpp for QR. Do not invent diffs. OCR never sole authority when native text exists.

## Tasks

1. Extract drawings/images detail in `extract.py`; compare in `graphics.py`; wire coverage.
2. Render pages, SSIM before/after ECC, heatmaps in `visual.py`; API heatmap route; enable UI toggle.
3. OCR only on no-native-text pages; QR decode; coverage + verdict updates.
4. Corpus + Precision/Recall script/tests; update docs; full pytest + typecheck + factual report.
