# Persistence tracing implementation plan

> **For agentic workers:** Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox syntax for tracking.

**Goal:** Group movie and people database writes under one span per background batch.

**Architecture:** Inject an observation context into `BatchWriter`, with no telemetry
SDK dependency in the application layer. Bootstrap supplies separate movie and
people observation contexts. Lifecycle queue and retry notifications use logs.

**Tech Stack:** Python, Logfire, OpenTelemetry, SQLAlchemy, pytest.

**Spec:** `docs/superpowers/specs/2026-12-04-persistence-tracing-design.md`

## Global constraints

- Keep bounded best-effort persistence and privacy protections unchanged.
- One span covers retries; final duration includes delays.
- Do not read environment files or credentials.

## Review focus

Cancellation, exhausted retries, concurrent parent contexts, disabled telemetry,
and reporter outages must preserve write behavior and close operation spans.

### Task 1: Trace background operations and wire both writers

**Files:** Application persistence port, shared writer, movie/people writer
constructors, observability, bootstrap, telemetry tests, architecture docs.

**Interfaces:** Add `WriteObservation` with operation outcome, attempt, total
duration and capacity snapshots; `ObserveWrite` is a context factory accepting it.
Both writer constructors accept optional `observe: ObserveWrite`.

- [x] Add parameterized tests for both writers proving one persistence span,
  actual database query parentage, retries, terminal state, concurrency,
  cancellation, disabled telemetry, and export failures.
- [x] Run tests and observe failures before implementing.
- [x] Add the observation port and task-local lifetime to the shared writer;
  implement sanitized contexts and event logs; wire both writers in bootstrap.
- [x] Update architecture documentation for operation spans and notification logs.
- [x] Run focused tests, backend suite, formatting, lint, types and import checks.
- [x] Review the diff and leave changes available for review in the worktree.

## Verification and review

- Regression tests failed before the observation interface was implemented, then
  passed with real exported parent IDs and both writer constructors exercised.
- Independent review found observer factory/entry/exit failures could affect writes
  and attribute failures could skip span closure. Eight additional cases reproduced
  these findings before fixes; all passed afterward.
- Final focused run: 71 passed. Final backend unit, API, and client integration run:
  941 passed, with three existing model-deprecation warnings.
- Ruff lint and format checks passed; Pyrefly reported zero errors; both import
  contracts passed; `git diff --check` passed.
- No runtime deployment made.
