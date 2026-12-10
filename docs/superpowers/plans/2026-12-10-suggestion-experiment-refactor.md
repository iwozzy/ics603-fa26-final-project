# Suggestion Experiment Refactor Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Restore the standard experiment layout while preserving working suggestion evaluations.

**Architecture:** The experiment declares instructions, variants, datasets and controls, then calls `harness.run(..., task="suggestions")`. Task-specific typed fixture loading and judge binding live in `evals/movie_suggestions.py`. Extraction and suggestions share the runner's client lifecycle, variant loop, baselines, metadata and report handling.

**Tech Stack:** Python, Pydantic AI, Pydantic Evals, pytest, Ruff, pyrefly.

**Spec:** The user's accepted correction in this conversation: keep experiments declarative and put supporting infrastructure below the experiment layer.

## Global Constraints

- Preserve extraction dataset validation and existing experiment call sites.
- Preserve suggestion variants, fixtures, quality assertions, endpoint binding and cost semantics.
- Preserve cleanup on failure and cancellation; do not run live experiments.
- Do not read or write secrets. Leave unrelated working changes untouched.

## Review Focus

- Invalid fixtures fail before client creation.
- Judge and generator share the configured endpoint and client.
- Shared report baselines reset for each dataset.
- Generation cost excludes judge costs and remains independent of span sampling.
- Task and judge errors fail the command; negative quality verdicts remain report results.

## Task 1: Share orchestration and restore the entry point

- [x] Update suggestion tests to exercise named datasets through the shared runner and verify the entry point forwards controls; run and observe failures.
- [x] Move preference loading and judge setup into `evals/movie_suggestions.py`.
- [x] Add explicit task selection and one typed orchestration loop in `evals/harness.py`; make its cost lifecycle generic without changing extraction behavior.
- [x] Restore the short experiment `main()` and update documentation.
- [x] Run eval tests, formatting, lint and type checks, then the full backend test suite.
- [x] Obtain a fresh review of the complete change and address important findings.

Execution note: this repairs the existing uncommitted work in place; no commit, branch or worktree changes are needed.

Verification: updated suggestion tests first produced 9 failures for missing shared-runner support and bypassed delegation, then all 10 passed. The complete eval suite passed (202 tests), followed by the full backend suite (1,089 passed, 132 skipped). Ruff formatting/checks and pyrefly passed. Fresh review found no Important or Critical issues. No live model calls were made.
