# Gateway Evaluation Cost Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Report the gateway's cost for each evaluation, defaulting absent headers to zero.

**Architecture:** An HTTP response hook captures the header in a request-local ContextVar. A nonstreaming OpenAIChatModel subclass writes the parsed Decimal to response usage before instrumentation finishes. The task carries usage cost into a native CaseLifecycle hook, keeping metrics independent of sampling and retaining zero.

**Tech Stack:** Existing Python, OpenAI SDK, Pydantic AI/Evals, Logfire, pytest.

**Spec:** docs/superpowers/specs/2026-12-03-gateway-eval-cost-design.md

## Global Constraints

- Missing headers mean Decimal zero. Never use catalog estimates.
- No new dependencies, live calls, application instrumentation changes, or credential access.
- Keep the existing model settings, output parsing, scoring and retry policy.
- Existing failures caused by the old dataset name and old experiment declarations are outside this change.

## Review Focus

- Known models must use gateway cost even when the catalog has a different price.
- An absent header following a paid request must produce zero, including concurrent runs.
- Zero must appear in reports and console comparisons rather than as missing; paid cost must remain accurate with trace sampling disabled.
- Invalid headers must fail explicitly, without NaN, infinity or negative accounting.
- Failed/cancelled requests must reset request-local state; SDK calls must not be retried.

### Task 1: Capture gateway costs and preserve zero in native reports

**Files:**
- Create: `backend/evals/costs.py`
- Modify: `backend/evals/movie_title_text_extraction.py`, `backend/evals/harness.py`, `backend/evals/README.md`
- Create: `backend/tests/unit/evals/test_costs.py`

**Interfaces:**
- Consumes: existing `create_client()`, `build_agent(...)`, and `run(...)`.
- Produces: `capture_gateway_cost(response: httpx2.Response) -> None` async HTTP hook;
  `GatewayCostChatModel(OpenAIChatModel)` overriding `request(...) -> ModelResponse`;
  `GatewayCostLifecycle(CaseLifecycle[str, list[str], None])` overriding `prepare_context`.

- [x] Write offline tests using production client construction with an injected MockTransport: paid known/unknown models, scientific notation, absent and zero headers, invalid numeric values, sequential/concurrent isolation, failure/cancellation cleanup, and native runner reports/spans/console output.
- [x] Run `backend/.venv/bin/pytest backend/tests/unit/evals/test_costs.py -q`; confirm failures reflect missing cost behavior.
- [x] Implement the HTTP hook, request-scoped model adapter and lifecycle hook; wire into the factory and runner, and document the cost policy.
- [x] Run the new tests and existing eval suite; distinguish the seven recorded baseline failures from regressions.
- [x] Run `make lint-evals`, the full backend test suite, and `git diff --check`; inspect changes and record results. Leave changes available for review without committing or merging.


## Verification results

- New regression tests: 21 passed, including sampling disabled, interleaved
  response bodies, header validation, and paid/free native reports and spans.
- `UV_NO_SYNC=1 make lint-evals UV='uv --no-cache --offline'`: passed using the
  installed environment; no dependency synchronization or user-cache access.
- Full backend pytest: 774 passed, 130 skipped, seven pre-existing failures:
  - `test_datasets.py::test_native_fixture_matches_reference`
  - `test_datasets.py::test_dataset_loading_ignores_cwd`
  - `test_experiment.py::test_baseline_declaration`
  - `test_experiment.py::test_main_exit_policy[low-0]`
  - `test_experiment.py::test_main_exit_policy[task-1]`
  - `test_experiment.py::test_main_exit_policy[evaluator-1]`
  - `test_observability.py::test_native_spans_capture_evaluation_content`
- `git diff --check`: passed. Independent review's sampling issue was reproduced
  with a failing regression and fixed; numeric boundaries and console assertions
  were strengthened in the same verification pass.
- Existing native task-failure rows still have no metrics field. Model spans
  retain charged completions even when output validation fails. General injected
  clients must install the header hook; the runner uses the configured factory.
- No live gateway or remote Logfire requests made. Changes left uncommitted.
