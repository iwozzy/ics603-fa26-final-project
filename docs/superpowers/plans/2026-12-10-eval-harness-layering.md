# Eval Harness Layering Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make extraction and suggestions sibling task definitions built on shared validation and model infrastructure.

**Architecture:** `models.py` owns gateway clients, model creation, settings and output validation. `tasks.py` defines the typed task contract and performs common fixture loading, path checks and case-name checks. The two task modules supply their input types, fixture policy, prompt preparation and evaluator setup. The harness accepts an explicit task definition and owns one orchestration loop, with no imports of either task implementation.

**Tech Stack:** Python, Pydantic AI/Evals, pytest, Ruff, pyrefly.

**Spec:** The user's architecture request in this conversation: extraction and suggestions are siblings, supported by shared infrastructure, with checks implemented once and dependencies building in layers.

## Global Constraints

- Preserve current dataset, model, retry, scoring, cost and exit behavior.
- Preserve clean experiment files and existing extraction entry points.
- No peer-task imports or task-name switches in shared orchestration.
- No live model calls, credential access, dependency changes or unrelated edits.

## Review Focus

- Both tasks share path confinement and unique/nonempty case-name validation.
- Suggestion judges use the same gateway model factory as generators.
- A third typed task works without modifying the harness.
- All fixtures preflight before opening clients; cancellation closes resources.
- Generation costs remain independent of trace sampling and exclude judge calls.

## Task 1: Establish and verify shared layers

- [x] Add a failing test for a third typed task and migrate suggestion tests to explicit task definitions.
- [x] Extract common model helpers and fixture validation; make task modules siblings.
- [x] Replace task-specific runner branches with the typed task contract; migrate existing callers to explicit tasks.
- [x] Migrate cost recording to the common lifecycle and update documentation/imports.
- [x] Run eval tests, full backend tests, formatting, lint and type checks.
- [x] Obtain a fresh architectural review and resolve important findings.

Execution: continue the existing authorized uncommitted changes in place; no branch or commit operations are needed.

Ruling: choose explicit task selection over an extraction compatibility default. This keeps the harness independent of task implementations and removes overload/dispatch boilerplate. Migrate all existing experiment call sites while preserving their module commands and run controls.

Verification: the initial contract tests failed (10 failures, one pass), then the third typed task and suggestion tests passed. Final eval suite: 203 passed. Full backend suite: 1,090 passed, 132 skipped. Ruff formatting/checks and pyrefly passed. Fresh architectural review found no important issues and independently ran 96 relevant tests. No live model calls were made.

## Follow-up: Dataset-configured judge output mode

The user requested `output_mode` under the YAML `LLMJudge` evaluator. Register a
small dataclass extension of the native evaluator with `prompted` and `tool`
modes (default `tool` for compatibility). Apply it through the common model
profile, keep native grading unchanged, validate during fixture loading, and
record the selected mode in report metadata. Configure the supplied suggestion
fixture for prompted judging.

- [x] Observe failing tests for YAML parsing, both HTTP output shapes and serialization.
- [x] Extend native evaluator configuration and common model profile setup.
- [x] Verify omitted mode retains tool requests and invalid modes fail preflight.
- [x] Run eval/backend suites, lint/type checks and focused review.

Follow-up verification: 217 eval tests passed; full backend suite passed with
1,104 passed and 132 skipped. Ruff and pyrefly passed. Focused review found no
important issues. The dataset's selected judge model was preserved; no live
model calls were made.
