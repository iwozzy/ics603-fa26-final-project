# Evaluation Output Mode Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Expose prompted and tool output as independent evaluation variant choices.

**Architecture:** Add an output mode type and validation to the extraction module.
Store the mode on Variant, pass it into build_agent, and record it in metadata.

**Tech Stack:** Python, Pydantic AI/Evals, pytest, HTTP mock transport, Ruff, Pyrefly.

**Spec:** ../specs/2026-12-03-eval-output-mode-design.md

## Global Constraints

- Default mode is `"prompted"`; the other supported value is `"tool"`.
- Preserve existing positional Variant arguments and existing factory callers.
- Preserve zero retries and report cost accounting; no live model calls.
- Do not read or write secrets.

## Review Focus

- Existing declarations retain prompted behavior.
- Invalid modes fail before provider requests.
- Tool responses return lists with spelling, order, and duplicates preserved.
- Tool validation errors and unsupported requests do not retry or fall back.
- Reports identify the actual output mode used for each variant.

### Task 1: Support selectable output mode throughout evaluation

**Files:** Modify `backend/evals/movie_title_text_extraction.py`,
`backend/evals/harness.py`, `backend/evals/experiments/movie_title_text_extraction.py`,
`backend/evals/README.md`, `backend/tests/unit/evals/test_agent.py`, and
`backend/tests/unit/evals/test_harness.py`.

**Interfaces:** `Variant(..., *, output_mode: OutputMode = "prompted")` and
`build_agent(..., output_mode: OutputMode = "prompted")`, where
`OutputMode = Literal["prompted", "tool"]`. Agent results remain `list[str]`.

- [x] Add tests for tool request/response behavior, invalid modes, zero retries,
      and an experiment with both modes and accurate report metadata.
- [x] Run the new tests and confirm failure because output_mode is unsupported.
- [x] Implement mode validation, output selection, Variant storage, runner
      forwarding, and metadata. Keep existing settings validation intact.
- [x] Document paired variants and explicitly label current declarations prompted.
- [x] Run the evaluation tests, Ruff, Pyrefly, and the backend test suite.
- [x] Review the resulting diff and leave the change available in the workspace.

## Verification

- New tests initially failed: 11 failures for missing `output_mode` support.
- Evaluation suite: 138 passed.
- Backend unit/API/client integration suite (including evals): 793 passed.
- Ruff lint and formatting: passed. Pyrefly: 0 errors.
- Independent code review: no findings.
- Commands used `uv --directory backend run --no-sync --group evals` with a
  temporary `UV_CACHE_DIR`, because the default cache is outside sandbox writes.
