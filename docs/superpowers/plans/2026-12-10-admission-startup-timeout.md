# Admission Startup Timeout Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans to implement this plan. Steps use checkbox syntax for tracking.

**Goal:** Let a cold database initialize admission within 30 seconds without changing write deadlines.

**Architecture:** Separate initialization and flush deadlines in the existing admission service. Keep initialization synchronous with application startup and log elapsed initialization time.

**Tech Stack:** Python 3.13, asyncio, logging, pytest.

**Spec:** `docs/superpowers/specs/2026-12-10-admission-startup-timeout-design.md`

## Global Constraints

- Default `startup_timeout=30`; retain `flush_timeout=5` and existing retries.
- Load counters before accepting searches; preserve cleanup and cancellation.
- No new dependencies or environment settings; logs contain timing only.
- Work in the current checkout and leave changes uncommitted for review.

## Review Focus

- A slow database must not reset persisted quotas.
- Timeout and cancellation must release the startup transaction.
- No startup failure may enable admission or start its writer.
- The startup override must not extend background flush attempts.
- Success and timeout diagnostics must contain no database or exception details.

### Task 1: Separate startup deadline and add diagnostics

**Files:** Modify `backend/src/lumiere/application/use_cases/usage_admission.py`, `backend/src/lumiere/main.py`, `backend/tests/fakes/accounting.py`, `backend/tests/unit/application/test_memory_accounting.py`, `backend/tests/unit/test_runtime_app.py`, and `README.md`.

**Interfaces:** `UsageAdmissionService(..., *, startup_timeout: float = 30, ...)`; existing callers need no changes.

- [x] Write regressions for slow startup with a shorter flush deadline, retained quotas, startup timeout, cancellation, positive-bound validation, and timing logs. Reuse in-memory persistence with events to control initialization.
- [x] Run `uv --directory backend run pytest tests/unit/application/test_memory_accounting.py -q`; confirm new behavior tests fail before implementation.
- [x] Implement the separate deadline and safe timing diagnostics; update the README. Review added finite-bound validation and a fresh-process production logging regression.
- [x] Rerun focused tests, then `uv --directory backend run pytest -q`, Ruff, type checks, and import contracts. Result: 44 focused tests passed; 887 backend tests passed, 140 skipped, three model-deprecation warnings. Ruff, formatting, type checks, and import contracts passed. Commands used the installed `.venv` tools directly after dependency setup.
- [x] Review the diff and leave changes ready for the user's review. Independent review findings addressed with failing-then-passing regressions for production logging and finite timeout bounds.
