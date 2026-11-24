# Alert Email Push Implementation Plan

> **For agentic workers:** Implement task-by-task. Steps use checkbox syntax.

**Goal:** Settings-page SMTP + multi-recipient alerts for batch failures, blockers, and schedule trigger failures.

**Architecture:** Extend `workbench_settings` with an `alerts_json` blob; `smtplib` sends mail; batch finish and schedule skip hook into a small `alert_notify` service.

**Tech Stack:** FastAPI, SQLAlchemy JSON column, stdlib `smtplib`, React settings panel

**Spec:** `docs/superpowers/specs/2026-11-24-alert-email-push-design.md`

## Global Constraints

- Password never returned in GET; blank PUT password keeps existing
- Alert send failures must not fail the batch job
- Reuse `.wb-chip` / `.wb-input` / `.wb-btn-*`; update PRODUCT.md + DESIGN.md changelog

## Tasks

1. Model + migrate + settings public/update + unit tests
2. `alert_notify` send + test-email endpoint + tests
3. Hook batch finish + schedule S3 skip
4. Settings UI section
5. Docs + verify tests
