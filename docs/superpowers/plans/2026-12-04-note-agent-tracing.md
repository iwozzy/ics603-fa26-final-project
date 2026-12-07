# Note agent tracing implementation plan

> **For agentic workers:** Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Include native Pydantic AI spans beneath `movies.search_note`.

**Architecture:** Enable content-free Pydantic AI instrumentation alongside the
runtime exporter, resetting the default instrumentation on disable or failure.

**Tech Stack:** Python, Logfire, Pydantic AI, pytest, in-memory OpenTelemetry export.

**Spec:** `docs/superpowers/specs/2026-12-04-note-agent-tracing-design.md`

## Global constraints

Preserve runtime telemetry opt-in, application privacy exclusions, and separate
evaluation instrumentation. No live provider calls or environment-file reads.

## Review focus

Provider errors and invalid output must not leak content. Disabling telemetry,
missing export configuration, or an instrumentation initialization failure must
leave the application functional and native tracing disabled.
Agent-only initialization failures preserve boundary spans. Actual runtime
processor setup must export each native and boundary span once.

### Task 1: Enable and verify runtime agent tracing

**Files:** `backend/src/lumiere/observability.py`,
`backend/tests/unit/test_note_agent_telemetry.py`, `README.md`,
`docs/architecture/search-movies.md`.

- [x] Add failing tests using the real title extractor and a mock gateway,
  asserting native parent IDs, model usage, content redaction and disabled tracing.
- [x] Enable Logfire's Pydantic AI integration with content, binary content and
  model-request parameter capture disabled; clear defaults on disable or failure.
- [x] Document the additional native spans and verify the backend suite, lint,
  formatting, type checking, and import contracts.
- [x] Obtain independent review and resolve important findings.

## Verification and review

- Three native-span cases failed before enabling instrumentation and passed
  afterward: success, malformed output, and provider failure. They verify actual
  exported parent IDs and exclude content from attributes, events, and statuses.
- Independent review identified loss of existing boundary spans on agent-only
  initialization failure, plus duplicate OTLP export registration. Tests reproduced
  both issues before fixes and passed afterward; actual runtime processor setup
  now exports each agent, model, and boundary span once.
- Final targeted tests: 7 passed. Full backend unit, API and client integration
  suite: 948 passed, with three existing model-deprecation warnings.
- Ruff lint/format checks, Pyrefly (zero errors), both import contracts, and
  `git diff --check` passed. No runtime restart or deployment was performed.
