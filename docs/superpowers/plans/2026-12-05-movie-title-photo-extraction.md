# Movie-title Photo Extraction Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Evaluate photo title extraction with the existing runner using an explicit image input, a new native YAML dataset, and a separate experiment.

**Architecture:** Add a small input module defining text-or-image inputs and translating local image files into Pydantic AI multimodal content. Extend the existing native dataset/report types and runner to use that module, keeping title output, scoring, variants, cost accounting, and reporting intact. Declare photo instructions and variants in the new experiment module; keep the existing agent factory in its current location to avoid unrelated renames.

**Tech Stack:** Python 3.13+, Pydantic, installed Pydantic AI/Evals, OpenAI-compatible Chat Completions, pytest, httpx2 MockTransport, Ruff, Pyrefly. No new dependencies or image decoding libraries.

**Spec:** [Approved design](../specs/2026-12-05-movie-title-photo-extraction-design.md).

## Global Constraints

- Dataset: `backend/evals/datasets/movies_search_photos_mix.yaml`; first case `search-photo-1`, containing all 20 reference titles verbatim.
- The reference JSON is not loaded at runtime. Expected output is embedded in YAML.
- Photo input shape: `inputs: {image: movie-title-photo-extraction/search-photo-1-input.png}`. Existing text inputs remain strings.
- Paths are relative to `backend/evals/datasets/`, independent of working directory; resolved paths must remain inside that directory, including symlinks.
- Accept case-insensitive `.png` / `image/png`, `.jpg` and `.jpeg` / `image/jpeg`, `.heic` / `image/heic`.
- Send original bytes; do not convert, re-encode, resize, use OCR, filter models, or introduce fallbacks.
- Experiment name: `movie_title_photo_extraction`; initial variants `gpt-4.1-nano` and `claude-haiku-5.5`, both `openai-chat:<model-id>` and prompted output.
- Repeat count: `3`; concurrency: `10`; case timeout: `60.0` seconds. Preserve all existing zero-retry settings.
- Keep `TitleRecall` behavior and the current task/evaluator failure exit policy unchanged. Provider format rejection is a case failure, not a dataset error.
- Reuse existing telemetry, gateway cost accounting, output modes, and reports. Keep production code and existing text experiment declarations untouched.
- Use offline verification only. Do not read or write secrets or load credential files.

## Review Focus

- Uppercase extensions and both JPEG suffixes must produce the correct request media type (Tasks 1 and 2).
- An input object with extra fields or a non-string path must fail fixture validation rather than silently losing information (Task 1).
- Absolute paths, traversal, and symlinks outside the dataset root must fail before image bytes are read (Task 1).
- A rejected HEIC request must not prevent a later case or model variant from running; it must not trigger retries or conversion (Task 2).
- A file removed after preflight must become an isolated case failure when the adapter reads it again, with normal client cleanup and telemetry flushing (Task 2).

---

## File responsibilities

- Create `backend/evals/inputs.py`: typed image input, media types, path validation, and conversion to an agent prompt.
- Modify `backend/evals/harness.py`: shared input types, fixture preflight, and adapter invocation at the agent boundary.
- Modify `backend/evals/evaluators.py` and `backend/evals/costs.py`: input annotations only; no scoring/cost algorithm changes.
- Create `backend/evals/datasets/movies_search_photos_mix.yaml`: authoritative photo case and expected titles.
- Create `backend/evals/experiments/movie_title_photo_extraction.py`: photo instructions, variants, and module entry point.
- Create `backend/tests/unit/evals/test_inputs.py`; extend existing dataset, harness, experiment, and observability tests where their contracts change.
- Modify `backend/evals/README.md`: supported formats, native input shape, failure semantics, and experiment command.

### Task 1: Add the typed image input and prompt adapter

**Files:** Create `backend/evals/inputs.py` and `backend/tests/unit/evals/test_inputs.py`.

**Interfaces:**

- Produce `ImageInput(BaseModel)` with `image: str` and `ConfigDict(strict=True, extra="forbid")`, in `evals.inputs`.
- Produce `ExtractionInput = str | ImageInput` and `prepare_prompt(inputs: ExtractionInput, *, dataset_dir: Path) -> str | list[UserContent]`, using `UserContent` from `pydantic_ai.messages`.
- The adapter accepts a dataset root explicitly; it does not import the harness or read YAML itself.

- [x] **Step 1: Add input adapter tests.** Follow the optional-dependency guards used by the existing evaluation tests. Add these assertions:

  - `test_text_prompt_is_preserved`: `prepare_prompt(" Parasite\n", dataset_dir=tmp_path) == " Parasite\n"`.
  - `test_image_prompt_preserves_bytes_and_media_type`, parameterized over `.png`, `.PNG`, `.jpg`, `.jpeg`, `.JPG`, `.JPEG`, `.heic`, `.HEIC`: write nonempty synthetic bytes, call the adapter, and assert a single `BinaryContent` has those exact bytes and the required media type. Use synthetic payloads deliberately: these tests prove transport preparation, not image decoding.
  - `test_image_schema_rejects_malformed_inputs`, parameterized over `{}`, `{"image": 1}`, `{"image": null}`, and `{"image": "x.png", "other": true}`: `ImageInput.model_validate(...)` rejects each object.
  - `test_image_path_rejected_before_read`, parameterized over an absolute image path, `../outside.png`, and a symlink escaping the root: spy on the image-byte read and assert rejection before that read occurs. All files used here are synthetic temporary files.
  - `test_image_fixture_errors`, covering empty/whitespace paths, a directory, a missing file, a `.gif` file, an empty image file, and an `OSError` simulating unreadable content: these fail fixture preparation. Use a mocked permission error rather than platform-dependent permission bits.
  - `test_image_prompt_ignores_cwd`: create an image below a temporary dataset root, change working directory, and assert `prepare_prompt(..., dataset_dir=root)` still reads the correct bytes.

- [x] **Step 2: Run the new tests and confirm the expected failure.**

  Run: `uv --directory backend run --group evals pytest tests/unit/evals/test_inputs.py -q`.

  Expected: new input tests fail because `evals.inputs` or image input handling does not exist; existing text assertions remain the target regression baseline.

- [x] **Step 3: Implement the input module.**

  In `prepare_prompt`, return text unchanged. For `ImageInput`, reject blank/absolute paths, resolve within `dataset_dir.resolve()`, enforce containment before reading, require a regular file and a supported case-insensitive suffix, and read nonempty bytes. Map suffixes explicitly to the three media types rather than relying on host MIME configuration. Return `[BinaryContent(data=original_bytes, media_type=media_type)]`. Do not decode image content; nonempty corrupt files can be rejected by the endpoint as case failures.

  Normalize image preparation errors to `ValueError` with a useful path/reason and preserve the original exception as the cause for I/O failures. The adapter will be used both for preflight and execution in Task 2; no cache is needed.

- [x] **Step 4: Verify input behavior and existing text evaluation.**

  Run: `make test-evals` and `make lint-evals`.

  Expected: all evaluation tests pass and Ruff/Pyrefly exit zero. The new adapter is independently tested; the existing runner is untouched until Task 2.

- [x] **Step 5: Commit the input-contract change.** Stage only this task's files and commit with `feat(evals): add explicit photo dataset inputs`.

### Task 2: Send image content through the shared runner

**Files:** Modify `backend/evals/harness.py`, `backend/evals/evaluators.py`, `backend/evals/costs.py`, `backend/tests/unit/evals/test_datasets.py`, `backend/tests/unit/evals/test_harness.py`, `backend/tests/unit/evals/test_observability.py`, and test callbacks affected by the shared input union.

**Interfaces:** Consume `ExtractionInput`, `ImageInput`, and `prepare_prompt(..., dataset_dir=...)` from Task 1. Define `ExtractionDataset = Dataset[ExtractionInput, list[str], None]` and `ExtractionReport = EvaluationReport[ExtractionInput, list[str], None]`. Preserve `load_dataset(name: str) -> ExtractionDataset`, `run(...) -> list[ExtractionReport]`, `reports_failed(...) -> bool`, all public runner/variant arguments, and all report metadata keys.

- [x] **Step 1: Add image execution tests using MockTransport.** Extend the existing harness test environment rather than introducing another runner or client factory.

  - `test_image_dataset_loads_without_mutating_input`: create a temporary native YAML dataset with an image object, change working directory, and assert its loaded input equals `ImageInput(image="photo.png")`; it does not become bytes or an absolute path. Include a text case to prove a native mixed-input dataset loads correctly.
  - `test_native_dataset_rejects_malformed_image_inputs`: load native fixtures containing the malformed object shapes from Task 1, boolean scalars, and numeric scalars; assert rejection rather than coercion or ignored fields.
  - Extend preflight coverage so a bad image in a later selected dataset fails before `create_client()` is called, as existing text fixture validation does.
  - `test_photo_requests_preserve_format_bytes_and_output`, parameterized over PNG, both JPEG suffixes, HEIC, and both `prompted`/`tool` output modes: load a temporary photo dataset, run it through the real agent and mocked HTTP transport, then decode the request's `image_url` data URI. Assert its MIME type and decoded bytes match the fixture, with exactly one user message and no filename-only text payload. Return the existing `completion()` or `tool_completion()` mock and assert parsed titles, `TitleRecall == 1.0`, source-path case inputs, and normal output-mode metadata.
  - Give the mock client the existing `capture_gateway_cost` response hook and return `x-litellm-response-cost: 0.25`; assert the successful image case's `metrics["cost"] == 0.25`. This verifies reuse of actual gateway cost handling, not a patched cost value.
  - `test_image_rejection_does_not_filter_or_retry_variants`: run HEIC and PNG cases against a first variant that returns HTTP 400 for HEIC and a second arbitrary variant that accepts both. Use concurrency `1`, repeat `1`; assert exactly four HTTP requests, identical HEIC bytes/MIME on both variants, one failure in the first report, both successes in the second, and `reports_failed(reports)` true. Do not select variants from a capability registry.
  - `test_image_removed_after_preflight_is_case_failure`: remove one temporary image when the client is created after dataset loading; preserve a second valid image. Assert the first case fails locally, the second reaches transport, only one HTTP request occurs, and the client closes and observability flushes.
  - `test_native_spans_capture_photo_case_content`: extend the in-memory span pattern already in `test_observability.py`. Assert the native evaluation trace captures the case name, source path, expected/actual titles, and `TitleRecall`, with one experiment root. Avoid asserting large serialized image payloads or adding custom spans.

- [x] **Step 2: Run the image execution tests and observe failure.**

  Run: `uv --directory backend run --group evals pytest tests/unit/evals/test_datasets.py tests/unit/evals/test_harness.py tests/unit/evals/test_observability.py -q`.

  Expected: new image cases fail because the native loader still requires text inputs and the runner does not prepare multimodal content.

- [x] **Step 3: Extend native dataset types and adapt the existing extraction closure.**

  In `load_dataset`, retain name, expected-output, and scoring validation; accept `str` or `ImageInput`, and preflight image cases by calling `prepare_prompt`. Discard the prepared prompt so native case inputs remain paths. Execution deliberately reads/revalidates the file again, detecting changes after preflight.

  Change only the input generics of `TitleRecall` and `GatewayCostLifecycle` to `ExtractionInput`. Update test callbacks/evaluator annotations to accept the union where the new dataset/report types require it; narrow known text inputs before passing them directly to `agent.run`. Do not weaken types to `Any` or add casts around actual image handling.

  In `run`, change the closure input to `ExtractionInput`; call `prepare_prompt(inputs, dataset_dir=_DATASET_DIR)` and pass its result to the bound agent's `run`. Preserve the bound-agent default argument, usage-cost attribute, return value, evaluation lifecycle, client lifetime, report metadata, and zero retries. Agent construction remains in `evals.movie_title_text_extraction`; it already supports multimodal prompts through the installed adapter. Add no automatic image conversion capability or model filtering.

- [x] **Step 4: Verify mixed inputs, failure isolation, cost, and telemetry.**

  Run: `make test-evals` and `make lint-evals`.

  Expected: all evaluation tests pass, existing text request bodies remain unchanged, and Ruff/Pyrefly exit zero. HTTP rejection and post-preflight file removal produce native case failures while cleanup completes.

- [x] **Step 5: Commit the runner change.** Stage only this task's files and commit with `feat(evals): send photo inputs through the shared runner`.

### Task 3: Add the photo fixture, experiment, and usage documentation

**Files:** Create `backend/evals/datasets/movies_search_photos_mix.yaml` and `backend/evals/experiments/movie_title_photo_extraction.py`. Modify `backend/tests/unit/evals/test_datasets.py`, `backend/tests/unit/evals/test_experiment.py`, and `backend/evals/README.md`.

**Interfaces:** Consume unchanged `Variant`, `run`, `reports_failed`, and the image input schema. Produce experiment-level `BASELINE_INSTRUCTIONS: str`, `VARIANTS: list[Variant]`, and `async def main() -> int`, with the standard `if __name__ == "__main__"` guard.

- [x] **Step 1: Add fixture and experiment declaration tests.**

  - `test_photo_fixture_matches_reference`: load `movies_search_photos_mix`, assert exactly one case named `search-photo-1`, the exact relative image path, and expected output equal to the existing reference JSON with length `20`. Assert exactly one dataset-level `TitleRecall`. Reading the reference JSON here is test-only.
  - Add the new dataset to `test_dataset_loading_ignores_cwd`.
  - Extend experiment import-side-effect, declaration, exit-policy, and top-level-error tests to the photo entry point. Assert exact dataset/experiment names, model IDs `openai-chat:gpt-4.1-nano` and `openai-chat:claude-haiku-5.5`, unique variant names, prompted output, and identical photo instructions across variants.
  - Assert `main()` passes repeat `3`, max concurrency `10`, and timeout `60.0`; returns `0` for low recall and `1` for task/evaluator failures. Mock the shared runner so these tests never make live calls.

- [x] **Step 2: Confirm new fixture/experiment tests fail.**

  Run: `uv --directory backend run --group evals pytest tests/unit/evals/test_datasets.py tests/unit/evals/test_experiment.py -q`.

  Expected: missing fixture/module failures for the new cases before implementation.

- [x] **Step 3: Add the YAML and experiment declarations.**

  Copy all expected title strings from `search-photo-1-output.json` into the YAML, preserving their order and spelling. Use the approved image input path and `TitleRecall` declaration. Do not add runtime JSON loading.

  Define the following photo instructions in the new experiment module:

  ```text
  Extract only movie titles visible in the supplied photo.
  Remove commentary and use conventional title spelling. Return one title per
  movie, in first-occurrence reading order (left to right, top to bottom).
  Do not guess titles from unreadable fragments. Do not use catalog lookups
  or external tools.
  ```

  Mirror the text experiment's variant declarations and `main` structure using the new instructions, dataset/experiment names, and exact controls above. Keep imports free of side effects. Use `int(reports_failed(reports))` for the exit code.

- [x] **Step 4: Update the evaluation README.**

  Replace outdated claims that inputs are text-only and photos are future work. Explain string versus image-object inputs, dataset-root-relative paths, PNG/JPEG/HEIC MIME handling, original-byte submission, unsupported-format case failures, and unchanged recall limitations. Correct the stale authoritative text fixture name to the existing `movie_search_notes_mix.yaml` while updating that paragraph.

  Document the new opt-in command using externally supplied endpoint/authentication:

  ```sh
  uv --directory backend run --group evals python -m evals.experiments.movie_title_photo_extraction
  ```

  State that HEIC dataset acceptance does not guarantee endpoint acceptance. Do not run the documented live command during implementation verification.

- [x] **Step 5: Run final offline verification and inspect scope.**

  Run: `make test-evals`, `make lint-evals`, `uv --directory backend run --group evals pytest tests/unit/test_eval_packaging.py -q`, and `git diff --check`.

  Expected: all tests pass without skip-only results for the evaluation suite; formatting, lint, types, and whitespace checks exit zero; packaging checks still exclude evaluation code/data from production artifacts. Inspect the diff to confirm production code, dependency manifests, existing image/JSON references, text experiment controls, and scoring/cost algorithms have not changed.

- [x] **Step 6: Commit the experiment and documentation.** Stage only this task's files and commit with `feat(evals): add movie title photo extraction experiment`.

## Execution handoff

Tasks are sequential: the runner consumes the input contract, then the concrete
experiment consumes the runner. Native execution is recommended for this small,
tightly connected change. Review the plan and choose execution before beginning
implementation. Live model evaluation remains a separate operator action.

## Execution result

Completed with native execution on `eval/E002-movie-title-photo-extraction`.
All 191 evaluation tests and 3 packaging tests passed; Ruff/Pyrefly passed. The
full backend suite passed with 1,000 tests, 132 skips, and 3 model-deprecation
warnings in existing client tests. A fresh reviewer found no blocking issues.

Deferred minor: the experiment import-side-effect test should eventually use an
isolated first import; its current reload can leave a stale mock binding.

Verification used installed dependencies with `UV_NO_SYNC=1` after normal sync
could not reach PyPI. Fresh dependency installation remains unverified; no
dependency files changed. Live provider acceptance and extraction quality remain
a separate operator check, as required by the approved offline scope.
