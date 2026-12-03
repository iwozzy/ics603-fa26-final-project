# Pydantic AI Evaluations Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Compare movie-title extraction models, generation settings, and instructions against native YAML datasets, with async execution, casefold title recall, terminal comparisons, and Logfire traces.

**Architecture:** Keep a small shared extraction runner in `backend/evals`, outside the production package. Python experiments declare explicit variants; the runner uses typed Pydantic AI output and native Pydantic Evals dataset loading, repetition, concurrency, reporting, and telemetry. A separate observability configuration exports evaluation content through externally configured OTLP.

**Tech Stack:** Python 3.13+, uv 0.13.7+, `pydantic-ai-slim[openai]`, `pydantic-evals`, existing Logfire/OpenTelemetry, pytest-asyncio, HTTPX MockTransport, ruff, pyrefly.

**Spec:** [Approved evaluation design](../specs/2026-12-02-pydantic-ai-evaluations-design.md). Read both documents before executing.

## Global Constraints

- Keep all evaluation implementation in `backend/evals`, outside `backend/src/lumiere`; do not change application startup, content-capture policy, APIs, storage, or quotas.
- Add an opt-in `evals` dependency group; evaluation dependencies must not enter the production wheel or Docker image. Preserve `exclude-newer = "3 days"` and the existing app dependency floors.
- Dataset: `backend/evals/datasets/movie_title_text_extraction.yaml`. Use native Pydantic Evals YAML with embedded note text and expected title strings; retain the original reference files.
- Define only `TitleRecall`: `len({s.casefold() for s in output} & {s.casefold() for s in expected_output}) / len({s.casefold() for s in expected_output})`. Score range `0.0–1.0`; no extra normalization or penalty for extra output titles. Reject empty/missing expected lists before dispatch.
- Variants require their own model and instructions. Use `openai-chat:<model-id>`, `OpenAIChatModel`, and `PromptedOutput(list[str])`; create no `agent.yaml` and no automatic output-mode fallback.
- Defaults: `repeat=1`, `max_concurrency=1`, `case_timeout=60.0`. Zero OpenAI SDK retries, zero Pydantic AI output retries, and no Evals task/evaluator retries.
- No real model calls or telemetry export in automated tests. Runtime authentication is externally configured. Do not read/write secrets, inspect environment files or credential stores, or print environment configuration.
- Record model, instructions, generation settings, run controls, and failures through supported metadata/instrumentation APIs. No provider/client serialization, header capture, or production observability imports.
- Production note/photo extraction, additional custom evaluators, grids, optimization, hosted datasets, custom report files, and live CI evaluations remain out of scope.

## Review Focus

1. Dataset names containing traversal or absolute paths must be rejected before reading outside the dataset directory — Task 1.
2. Caller mutation of a settings dictionary must not change an existing variant or another variant's requests/metadata — Tasks 2 and 4.
3. Boolean/fractional repeat/concurrency values and nonfinite deadlines must fail before dispatch — Task 4.
4. Cancellation while cases are active must close the client, stop pending work, and flush telemetry without returning a success result — Task 4.
5. Importing an experiment must perform no configuration, network calls, or evaluation; only executing its entry point runs it — Task 5.

## File Map and Shared Interfaces

| File | Responsibility |
|---|---|
| `backend/evals/__init__.py`, `backend/evals/experiments/__init__.py` | Side-effect-free module execution/imports |
| `backend/evals/evaluators.py` | `TitleRecall` and native custom-evaluator registration types |
| `backend/evals/harness.py` | Typed dataset loading, `Variant`, client lifecycle, orchestration, native reporting, failure exit decision |
| `backend/evals/movie_title_text_extraction.py` | Baseline instructions, OpenAI client creation, typed extraction-agent factory |
| `backend/evals/observability.py` | Separate OTLP setup, standard Pydantic AI instrumentation, async-friendly flushing |
| `backend/evals/datasets/movie_title_text_extraction.yaml` | Authoritative native dataset, initially one case with 57 expected titles |
| `backend/evals/experiments/movie_title_text_extraction.py` | Explicit baseline declaration and guarded async entry point |
| `backend/evals/README.md` | Setup, command, scoring rules, variants, run controls, telemetry, operator smoke check |
| `backend/tests/unit/evals/test_{datasets,evaluators,agent,observability,harness,experiment}.py` | Offline behavioral tests for the corresponding components |
| `backend/pyproject.toml`, `backend/uv.lock` | Optional dependencies and app/evaluation type-check separation |
| `Makefile`, `.github/workflows/ci.yml`, `README.md` | Lint coverage, offline evaluation checks, documentation entry point |

Use `ExtractionDataset = Dataset[str, list[str], None]` and `ExtractionReport = EvaluationReport[str, list[str], None]` as aliases in `harness.py`. Experiment metadata is separate from case metadata and may use a JSON-compatible mapping. Internal helper names and test fixtures are left to the implementer; public interfaces below are fixed between tasks.

Run commands from the repository root unless stated otherwise. Commands below are instructions for implementation, not evidence that checks have already run. Use a writable uv cache if the sandbox prevents access to its default cache; never change authentication or package-age settings to work around installation failures.

---

### Task 1: Native dataset and TitleRecall

**Files:** Create `backend/evals/__init__.py`, `backend/evals/evaluators.py`, `backend/evals/harness.py`, `backend/evals/datasets/movie_title_text_extraction.yaml`, `backend/tests/unit/evals/test_evaluators.py`, and `backend/tests/unit/evals/test_datasets.py`. Modify `backend/pyproject.toml` and `backend/uv.lock`.

**Interfaces:**
- Consumes: the existing Markdown/JSON reference case; native Pydantic Evals types.
- Produces: `TitleRecall(Evaluator[str, list[str], None])` with `evaluate(self, ctx: EvaluatorContext[str, list[str], None]) -> float`; `load_dataset(name: str) -> ExtractionDataset`; the two report/dataset aliases above.

- [ ] **Step 1: Resolve the optional dependencies.** Run `uv --directory backend add --group evals 'pydantic-ai-slim[openai]' pydantic-evals`. Confirm the resolved release supports typed `from_file`, `evaluate` with `repeat`/metadata/concurrency, prompted output, and native baseline reporting. Preserve the uv package-age policy; do not install product runtime dependencies for evaluation tooling.
- [ ] **Step 2: Write scorer tests before its implementation.** Use a real native `Dataset` with one case and `TitleRecall`, evaluate an in-memory callable, and assert `report.cases[0].scores['TitleRecall'].value`. Parameterize the exact expected/output/score rows below:

```python
(['Parasite', 'Whiplash'], ['WHIPLASH', 'parasite'], 1.0)
(['Parasite', 'Whiplash'], ['PARASITE', 'parasite', 'Extra'], 0.5)
(['Straße'], ['STRASSE'], 1.0)
(['Parasite', 'PARASITE'], ['parasite'], 1.0)
(['Parasite'], [], 0.0)
(['Parasite'], ['Other'], 0.0)
(['Parasite'], [' Parasite '], 0.0)
(['Punch-Drunk Love'], ['Punch Drunk Love'], 0.0)
```

- [ ] **Step 3: Write dataset tests.** `test_native_fixture_matches_reference` asserts one case named `search-note-1`, input equal to the full Markdown reference, expected output equal to the parsed JSON reference, length 57, and exactly one dataset-level `TitleRecall`. `test_dataset_loading_ignores_cwd` changes to a temporary directory and loads by name. Parameterize `test_invalid_dataset_rejected` for empty cases, duplicate/blank case names, missing/empty expected output, non-string expected entries, and non-text input. Test invalid names `../outside`, `/tmp/outside`, `movie_title_text_extraction.yaml`, and an unknown valid name; assert `ValueError` or `FileNotFoundError` as appropriate and no outside-file read. `test_dataset_symlink_escape` points an otherwise valid dataset name outside the dataset directory and asserts rejection before reading its contents. Patch the loader's module-relative dataset directory for temporary native YAML fixtures; do not add a public arbitrary-path option.
- [ ] **Step 4: Run the tests and confirm they fail for missing implementation.** Run `uv --directory backend run --group evals pytest tests/unit/evals/test_evaluators.py tests/unit/evals/test_datasets.py -q`. Expected: missing evaluation modules/functions, not missing third-party dependencies.
- [ ] **Step 5: Implement the scorer and loader.** Use the exact casefold-set formula. Defensively reject a missing/empty expected list in the evaluator too. Use native typed `from_file(..., custom_evaluator_types=[TitleRecall])`, then validate cases before returning. Accept names matching `[A-Za-z0-9_]+` and resolve files under `Path(__file__).resolve().parent / 'datasets'`; reject path escapes, including a symlink resolving outside that directory. Reject empty/duplicate names in the loaded cases; native generated names are acceptable if unique/nonempty. Embed the complete supplied case in YAML with `|-` to preserve its source text; keep the reference files unchanged.
- [ ] **Step 6: Preserve app-only checks.** Add module-level `pytest.importorskip` guards for the two optional packages to each evaluation test module, with an explicit `--group evals` installation reason. Limit any import-order lint exemption to these test files. In `[tool.pyrefly]`, append `evals/**` and `tests/unit/evals/**` to project exclusions while retaining its default exclusions. The explicit-file evaluation type-check command in Task 5 overrides these exclusions, as verified by the locally installed CLI help.
- [ ] **Step 7: Verify and commit.** Rerun the two test files; expected: all pass, no skips. Run `uv --directory backend run --group evals ruff check evals tests/unit/evals` and `uv --directory backend run --group evals pyrefly check evals tests/unit/evals`; expected: no errors. Commit only this task's files as `feat: add movie title evaluation dataset and recall scoring`.

### Task 2: Explicit variants and typed extraction agents

**Files:** Create `backend/evals/movie_title_text_extraction.py` and `backend/tests/unit/evals/test_agent.py`. Extend `backend/evals/harness.py`.

**Interfaces:**
- Consumes: the typed dataset/report aliases from Task 1; Pydantic AI and the OpenAI async client.
- Produces: frozen `Variant(name: str, model: str, instructions: str, model_settings: ModelSettings = ...)` in `harness.py`; `BASELINE_INSTRUCTIONS: str`, `create_client() -> AsyncOpenAI`, and `build_agent(*, model: str, instructions: str, model_settings: ModelSettings, client: AsyncOpenAI) -> Agent[None, list[str]]` in the extraction module.

- [ ] **Step 1: Write tests with synthetic configuration and HTTPX MockTransport.** `test_chat_request_preserves_variant` records the request and asserts the `/chat/completions` route, unprefixed model ID, supplied instructions, `temperature=0`, `max_tokens=512`, and a note message; assert no tools or required native schema format. Respond with JSON text `['Parasite', 'PARASITE']` encoded as a valid JSON array and assert `result.output == ['Parasite', 'PARASITE']`. `test_separate_runs_have_no_history` runs the same agent twice and asserts the second request has no first-note/first-output messages.
- [ ] **Step 2: Cover failures and isolation.** Parameterize malformed JSON, a JSON object instead of a list, non-string list elements, HTTP 400 for unsupported settings, and HTTP 429. Assert one network request and an exception rather than an empty output. `test_client_uses_explicit_endpoint_and_no_retries` supplies synthetic provider environment values in the test and asserts its configured endpoint, zero retries, and closure. `test_variant_snapshots_settings` mutates the original caller dictionary after construction; assert the variant still contains its original settings and later request metadata uses them. Reject blank variant names/model/instructions, unsupported prefixes, and `openai-chat:` with no model ID. Use optional-package guards as in Task 1.
- [ ] **Step 3: Run the new tests to see them fail.** Run `uv --directory backend run --group evals pytest tests/unit/evals/test_agent.py -q`. Expected: missing `Variant`/agent factory behavior.
- [ ] **Step 4: Implement the value and factories.** Keep `Variant` in the harness and the agent factory independent of `Variant` to avoid a circular import. Defensively copy settings when capturing them and when passing them to agent construction; use a read-only representation/property if needed to preserve the frozen value. Build `OpenAIChatModel` with an `OpenAIProvider` using the shared client. Configure the client with explicit base-URL forwarding from standard OpenAI environment configuration and `max_retries=0`; rely on normal runtime authentication, without dotenv loading or credential discovery. Use `PromptedOutput(list[str])` and zero output retries. If prompted output's profile would otherwise enable optional JSON response-format constraints, disable those constraints so plain Chat Completions remains sufficient.
- [ ] **Step 5: Define the baseline instructions.** Ask for movie titles only, commentary removal, conventional spelling, one title per movie in first-occurrence order, and no catalog lookup/tools. Do not embed the reference answer or normalize results in Python. Preserve variant-specific generation settings; unsupported settings stay visible as failures.
- [ ] **Step 6: Verify and commit.** Run `uv --directory backend run --group evals pytest tests/unit/evals/test_agent.py -q` and both Task 1 lint/type commands. Expected: tests pass without skips, checks clean. Commit as `feat: add explicit extraction variants and async agent factory`.

### Task 3: Separate evaluation observability

**Files:** Create `backend/evals/observability.py` and `backend/tests/unit/evals/test_observability.py`.

**Interfaces:**
- Consumes: existing installed Logfire/OpenTelemetry SDK, externally supplied OTLP configuration.
- Produces: `configure_observability() -> bool` (returns whether remote export was configured) and `async def flush_observability() -> None`.

- [ ] **Step 1: Write configuration and flush tests.** Mock exporter construction and Logfire calls, never contact a collector. `test_otlp_configuration_uses_standard_instrumentation` asserts service name `lumiere-evals`, `send_to_logfire=False`, `console=False`, explicit empty temporary config/data directories, an OTLP span processor, and one `instrument_pydantic_ai` call. `test_no_export_mode` asserts false return, no exporter, standard instrumentation still enabled, and no credential discovery. `test_flush_does_not_block_event_loop` verifies SDK flushing runs outside the loop and completes before the async helper returns. Add an in-memory exporter test that runs one native eval and checks its input/expected/output/TitleRecall and model spans are represented without duplicate custom evaluation spans; assert no provider headers or environment configuration in serialized attributes. Restore global instrumentation between tests.
- [ ] **Step 2: Run to confirm failure.** Run `uv --directory backend run --group evals pytest tests/unit/evals/test_observability.py -q`. Expected: missing evaluation observability module/functions.
- [ ] **Step 3: Implement the separate setup.** Follow the existing application's OTLP exporter construction pattern without importing its observability/bootstrap modules. Use empty temporary SDK directories to prevent local credential discovery, inspect no arguments automatically, enable content capture through standard Pydantic AI instrumentation, and leave Evals to emit its own spans. Configure no-export mode explicitly when no OTLP endpoint is supplied. Implement async-friendly `force_flush` through `asyncio.to_thread` with a finite SDK timeout; never create an extra scheduler or emit custom copies of native spans. Handle flush/export failure without replacing an in-flight evaluation exception or cancellation.
- [ ] **Step 4: Verify and commit.** Rerun this test file and both lint/type commands. Expected: pass without skips and checks clean. Commit as `feat: instrument extraction evaluations with Logfire`.

### Task 4: Async orchestration, comparison, and failure results

**Files:** Extend `backend/evals/harness.py`; create `backend/tests/unit/evals/test_harness.py`.

**Interfaces:**
- Consumes: `Variant`, `load_dataset`, aliases, `create_client`, `build_agent`, `configure_observability`, `flush_observability` from Tasks 1–3.
- Produces: `async def run(variants: Sequence[Variant], *, datasets: Sequence[str], experiment: str = 'movie_title_text_extraction', repeat: int = 1, max_concurrency: int = 1, case_timeout: float = 60.0) -> list[ExtractionReport]` and `reports_failed(reports: Sequence[ExtractionReport]) -> bool`.

- [ ] **Step 1: Write the success-path integration test.** `test_runs_all_variants_repeats_and_dataset_baselines` uses two datasets of two cases, two variants with distinct instructions/settings, and `repeat=2`. Assert 16 requests, all reports named by experiment/dataset/variant, four native reports in dataset-then-variant order, clean case histories, matching request/model/settings metadata, and an independent first-variant baseline for each dataset. Spy only on report printing to assert each later comparison receives its dataset's baseline. Use the native evaluation engine, not a stub of `Dataset.evaluate`.
- [ ] **Step 2: Write boundary tests.** `test_concurrency_bound` blocks requests with events, sets `max_concurrency=2`, and asserts peak active calls is 2 and later variants start after earlier ones finish. `test_preflight_checks_all_inputs` includes an invalid second dataset and asserts zero client creation/requests/configuration. Reject zero/negative/fractional/boolean repeats and concurrency; reject zero/negative/NaN/infinite deadlines, empty variant/dataset selections, duplicate variant names, and blank experiment names. `test_settings_metadata_uses_variant_snapshot` asserts caller mutation cannot alter the request or recorded settings.
- [ ] **Step 3: Write failure/lifecycle tests.** `test_failure_and_low_score_are_distinct` asserts a valid unmatched title yields score `0.0` with `reports_failed(...) is False`; malformed output, provider 400/429, or deadline expiry yields a recorded task failure and `reports_failed(...) is True`, with one request per attempted case. `test_evaluator_failure_affects_exit` makes an evaluator raise and asserts it is detected separately from task failures. `test_cancel_closes_client_and_flushes` cancels with cases active and asserts `CancelledError` propagates, client closed once, no active child request after cleanup, and flushing attempted. Repeat cleanup assertions when evaluation itself raises; do not sleep for the production 60-second timeout in tests.
- [ ] **Step 4: Run the new tests to verify failure.** Run `uv --directory backend run --group evals pytest tests/unit/evals/test_harness.py -q`. Expected: missing `run`/failure helper behavior.
- [ ] **Step 5: Implement preflight and execution.** Validate all controls/variants/datasets before observability setup or client creation. Announce remote-export versus terminal-only mode without printing endpoint/authentication configuration. Open one async client, then traverse datasets/variants sequentially. Bind each agent in its own async callable returning `(await agent.run(note)).output`, with no shared message history. Await native `dataset.evaluate` with name, repeat, max concurrency, metadata, and no retry configuration. Use native `task_timeout=case_timeout` where available; otherwise wrap each task in `asyncio.timeout(case_timeout)` with equivalent recorded-failure behavior. Attach only explicit experiment configuration, including prompted output mode and all zero-retry settings.
- [ ] **Step 6: Implement reporting and lifecycle.** Print native reports with durations and task/evaluator failures, comparing subsequent reports with the first variant for the current dataset. Detect task failures plus per-case/report evaluator failures in `reports_failed`; do not convert exceptions to scores. Return reports even when individual cases failed. Keep validation/top-level failures as exceptions for the entry point. Always close the client and attempt flushing before leaving; preserve cancellation/keyboard interruption. A provider failure can leave other cases scheduled; do not add an endpoint-exhaustion controller.
- [ ] **Step 7: Verify and commit.** Run `uv --directory backend run --group evals pytest tests/unit/evals -q` and both lint/type commands. Expected: all tests pass without skips, checks clean. Commit as `feat: run async extraction experiments with native comparisons`.

### Task 5: Runnable experiment and repository integration

**Files:** Create `backend/evals/experiments/__init__.py`, `backend/evals/experiments/movie_title_text_extraction.py`, `backend/evals/README.md`, `backend/tests/unit/evals/test_experiment.py`. Modify `Makefile`, `.github/workflows/ci.yml`, and root `README.md`. Add `backend/tests/unit/test_eval_packaging.py` for optional-dependency/build isolation checks that do not import evaluation dependencies.

**Interfaces:**
- Consumes: `Variant`, `run`, `reports_failed`, `BASELINE_INSTRUCTIONS` from earlier tasks.
- Produces: `VARIANTS`, `async def main() -> int`, and `if __name__ == '__main__': raise SystemExit(asyncio.run(main()))`; `make test-evals` and `make lint-evals`.

- [ ] **Step 1: Write entry-point tests.** `test_import_has_no_side_effects` imports/reloads the experiment while client/config/run functions fail if called; assert no call. `test_baseline_declaration` asserts exactly one variant named `baseline`, model `openai-chat:gpt-4.1-nano`, and shared baseline instructions. Patch `run` to return native synthetic reports: assert `await main() == 0` for valid low recall and `== 1` for task/evaluator failures. Verify its run arguments use the dataset name, experiment name, one repeat, concurrency one, and a 60.0-second deadline. Top-level configuration exceptions may propagate for a visible nonzero process exit.
- [ ] **Step 2: Write build-isolation tests.** `test_eval_dependencies_are_optional` parses `pyproject.toml` and asserts the two evaluation packages occur only in the `evals` dependency group. `test_production_package_excludes_evals` checks hatch's wheel package selection and the actual existing Docker copy/install directives; assert evaluation source is not copied and `--no-dev` installs also use `--no-group evals` or equivalent explicit exclusion only if necessary for the resolved uv configuration. Verify actual build artifacts in Step 6; do not rely exclusively on text checks or add a Docker dependency to unit tests.
- [ ] **Step 3: Run tests to verify failure.** Run `uv --directory backend run --group evals pytest tests/unit/evals/test_experiment.py tests/unit/test_eval_packaging.py -q`. Expected: missing experiment declarations/entry point; packaging checks should already pass if Task 1 respected optional isolation.
- [ ] **Step 4: Implement the experiment and tooling.** Put configuration and `asyncio.run` behind the module guard; no argparse framework is needed. Add `test-evals` to run `$(UV) --directory backend run --group evals pytest tests/unit/evals -q`. Add `lint-evals` with the Task 1 ruff/type commands. Extend existing ruff invocations in `make lint` and backend CI to include `evals`. Add offline evaluation tests/type checks to backend CI with `--group evals`; these call no live endpoint and do not invoke the experiment module. Keep default application tests/type checks usable when the group is absent.
- [ ] **Step 5: Write usage documentation.** Link `backend/evals/README.md` from the root README. Document the exact module command, explicit variants for model/instructions/settings, fixed casefold recall semantics, the YAML authority/reference distinction, optional installation/check commands, OTLP-configured versus terminal-only mode, captured evaluation content, zero retries, failure exits, repeat/concurrency/deadline arguments, and one-endpoint-per-invocation policy. State that plain Chat Completions is sufficient and output-format failures count as task failures. Include operator instructions for a single live baseline run and Logfire inspection; do not execute that smoke check during implementation. Describe later photos as a future input extension, with no scaffold now.
- [ ] **Step 6: Verify the complete deliverable.** Run the commands below in order. Inspect all results; expected: no failures, no evaluation-test skips with the group enabled, no ruff/type/import errors, no evaluation code in the wheel, and no evaluation packages in the production-only exported requirements.

```sh
uv --directory backend run --group evals pytest tests/unit/evals tests/unit/test_eval_packaging.py -q
make lint-evals
uv --directory backend run --group evals pytest tests/unit tests/api tests/integration/clients -q
uv --directory backend run --group evals ruff check src tests scripts migrations evals
uv --directory backend run --group evals pyrefly check
uv --directory backend run --group evals lint-imports
uv --directory backend build --wheel --out-dir /tmp/lumiere-evals-wheel
uv --directory backend export --frozen --no-dev --no-group evals --no-emit-project --format requirements-txt --output-file /tmp/lumiere-production-requirements.txt
```

Inspect the built wheel with Python's `zipfile`: assert no `evals/` entries and no `Requires-Dist` for `pydantic-evals` or `pydantic-ai-slim`. Inspect the production-only export for the absence of both packages and `openai`. These generated files contain package metadata, never runtime configuration. If the existing runtime graph independently needs one of these packages, diagnose rather than weakening the evaluation-dependency assertion without evidence.

- [ ] **Step 7: Verify app-only operation and commit.** Run `uv --directory backend sync --frozen --no-group evals`, then the existing backend pytest command with `-rs`, ruff over `src tests scripts migrations evals`, plain `pyrefly check`, and `lint-imports`. Expected: application checks pass and evaluation modules report explicit optional-dependency skips. Restore the evaluation group with `uv --directory backend sync --frozen --group evals`, then rerun `make test-evals` and `make lint-evals`; expected: pass with no skips. Commit this task as `feat: expose movie title evaluation experiment and offline checks`. Use scoped staging; do not stage runtime/environment files or unrelated work.

## Self-Review and Handoff

The five tasks cover native fixtures/scoring, variant and provider behavior, observability, async lifecycle/reporting, and runnable tooling with production isolation. Review Focus conditions each have a named test above. Shared types/signatures are defined before consumers, and the agent factory does not import the harness. The plan deliberately uses native timeout/metadata/comparison APIs where the resolved version supports them, matching the approved preference for standard behavior.

Before execution, verify this checkout is an isolated feature worktree using the execution skill; do not create another worktree unnecessarily. Preserve any unrelated user changes. Follow the selected execution workflow, including its review gates. No paid smoke evaluation, merge, push, or deployment is part of these tasks.

## API References

- [Native dataset/evaluation API](https://pydantic.dev/docs/ai/api/pydantic_evals/dataset/): loading, repeats, concurrency, metadata, and task timeouts; confirm against the locked version.
- [Native reports](https://pydantic.dev/docs/ai/api/pydantic_evals/reporting/): baseline comparisons and task/evaluator failure fields.
- [Prompted structured output](https://pydantic.dev/docs/ai/core-concepts/output/), [OpenAI-compatible provider](https://pydantic.dev/docs/ai/models/openai/), and [Logfire integration](https://pydantic.dev/docs/ai/evals/how-to/logfire-integration/).
