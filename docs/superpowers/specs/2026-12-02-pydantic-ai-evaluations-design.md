# Pydantic AI movie-title extraction evaluations

Date: 2026-12-02

Status: Draft for owner approval. The owner selected the small shared extraction runner. Design calls below are proposals unless identified as owner decisions.

## Intent

Help the developer compare how models, generation settings, and instructions perform when extracting movie titles from user-supplied notes. Start with one known case and make adding cases and experiments straightforward. Photo extraction is a later extension with the same title-list output.

This is evaluation tooling for selecting extraction behavior before the application has a production extraction agent. Today the application searches a single title through TMDB; it has no Pydantic AI dependency or implemented note-extraction flow.

## Owner decisions and constraints

- Use Pydantic AI and Pydantic Evals, with async model calls and evaluation execution.
- Assume OpenAI Chat Completions compatibility for every model being compared.
- Each variant can define its own model; no default agent YAML is required.
- Keep the dataset at `backend/evals/datasets/movie_title_text_extraction.yaml`, using the native Pydantic Evals YAML format.
- Seed it with the supplied `search-note-1-input.md` and `search-note-1-output.json` case.
- Define only one custom evaluator initially: the fraction of expected titles matched by output titles after `casefold()`, ignoring order.
- Use Logfire and standard instrumentation where possible. Evaluation datasets contain synthetic or public data, so capturing their contents is acceptable.
- Keep repository tooling from reading or writing secrets. Runtime authentication is supplied externally through the process environment; do not inspect environment files or credential stores during development.

## Goals, non-goals, and anti-goals

Deliver a small reusable runner, editable experiment declarations, a native typed dataset, a single deterministic scoring rule, terminal reports, and Logfire traces. Results must identify the model, instructions, and settings that produced them. Repeats and concurrency must be explicit and bounded.

Exclude production API/UI extraction, TMDB matching, database access, guest quotas, library mutations, photo input implementation, hosted dataset management, LLM judges, prompt optimization, automatic parameter sweeps, a general task registry, and automated CI execution of paid evaluations. No additional custom evaluators or quality thresholds are included.

Avoid duplicated runners in experiment files, silently changing instructions between models, hidden retry layers, automatic substitution of unsupported generation settings, and coupling the tooling to application startup or production telemetry configuration. One case can validate the setup and reveal differences on that note; it cannot establish broad extraction quality.

## Approaches

1. **Small shared extraction runner — selected by the owner.** Experiment files declare model/instruction/settings variants and dataset names. A shared runner constructs extraction agents and evaluates fixed cases. This keeps the first implementation small and allows later photo inputs without designing unrelated evaluation tasks now.
2. **General evaluation framework — not selected.** Register task factories, input/output types, and datasets for multiple application capabilities. This would support unrelated evaluation tasks sooner, but adds abstractions before there is a second task to justify them.

## Placement and dependencies

Design call: put all evaluation implementation in `backend/evals`, outside `backend/src/lumiere`. The runner is developer tooling, and there is no production extraction agent to reuse yet. When production extraction is designed, decide which agent construction and prompting behavior should move into an outbound AI adapter and be exercised by the evaluations; do not prebuild that adapter now.

Proposed files:

```text
backend/
  evals/
    __init__.py
    harness.py
    movie_title_text_extraction.py
    evaluators.py
    observability.py
    README.md
    datasets/
      movie_title_text_extraction.yaml
      movie-title-text-extraction/
        search-note-1-input.md
        search-note-1-output.json
    experiments/
      __init__.py
      movie_title_text_extraction.py
  tests/unit/evals/
```

Add an opt-in `evals` dependency group in `backend/pyproject.toml`, using `pydantic-ai-slim[openai]` and `pydantic-evals`, plus instrumentation extras only if required by the resolved versions. Reuse the existing Logfire dependency. Resolve and lock compatible versions through uv during implementation, respecting the project's existing package-age policy. Evaluation dependencies must not enter the production wheel or Docker image.

Extend existing lint coverage to include `evals`; keep its tests under the existing `tests` tree. Use module execution from the backend directory, with no `sys.path` manipulation or separately published package:

```sh
uv --directory backend run --group evals python -m evals.experiments.movie_title_text_extraction
```

Design call: ordinary application checks must remain usable without the optional evaluation group. Evaluation tests are skipped with an explicit dependency-unavailable reason when the group is absent; the documented evaluation verification command installs/selects the group and must run those tests without skips. Arrange type-check coverage so app-only checks do not acquire unresolved optional imports, and provide a documented check that covers the evaluation code with its dependencies present.

## Dataset contract

Load the dataset with `Dataset[str, list[str], ...].from_file(...)`, registering `TitleRecall` through `custom_evaluator_types`. Metadata can remain absent; the builder can use an appropriate explicit metadata type without adding required fields.

The YAML stores the note text directly as a block scalar and the expected output directly as a YAML list of strings. Do not introduce file-path inputs, custom YAML tags, or a preprocessing format. The original Markdown/JSON files remain as reference material; the YAML becomes the authoritative evaluation fixture, with no runtime reads of those source files and no ongoing synchronization mechanism.

Illustrative shape; the actual dataset will contain the complete supplied case:

```yaml
name: movie_title_text_extraction
cases:
  - name: search-note-1
    inputs: |-
      > movies ive seen

      - the truman show
      - whiplash — sooo stressful
    expected_output:
      - The Truman Show
      - Whiplash
evaluators:
  - TitleRecall
```

Preserve the supplied note and expected title strings when creating the full fixture. Validate every case before any model dispatch: inputs must be text, expected output must be a nonempty list of strings, and case names must be unique and nonempty. Reject empty datasets. Resolve dataset paths relative to the evaluation package, not the caller's working directory. Dataset selection accepts dataset names within that directory, not arbitrary paths.

### TitleRecall

Use the following semantics without further title cleanup:

```python
expected = {title.casefold() for title in expected_output}
actual = {title.casefold() for title in output}
score = len(expected & actual) / len(expected)
```

Return one float in the range `0.0–1.0` under the evaluator name `TitleRecall`; `1.0` means 100% of the unique expected titles were found. An empty actual list scores zero. Repeated titles in either list count once after casefolding. Output order does not matter. Extra output titles do not lower the score. Whitespace, punctuation, accents, hyphens, and alternative movie names are not normalized.

Design call: reject missing or empty expected lists before dispatch instead of inventing a score for a zero denominator. If a later dataset needs cases with no titles, extend the scoring contract deliberately then. Malformed model output is a task failure, not a valid empty list or a zero-score extraction.

## Variants and extraction agent

Use a small immutable `Variant` value with a unique nonempty `name`, required `model`, required `instructions`, and a model-settings mapping defaulting to empty. Experiment files supply these explicitly, optionally reusing a shared baseline-instructions constant. Do not require or create `agent.yaml`.

Model identifiers use `openai-chat:<model-id>`. Construct `OpenAIChatModel` explicitly so there is no implicit Responses API routing. Use one externally configured OpenAI-compatible endpoint per invocation; variants vary the model ID on that endpoint. Provider authentication and an optional base URL come from standard provider environment configuration, never experiment literals. The implementation must explicitly carry the configured base URL into the provider/client rather than assuming a shorthand model string applies it.

Design call: the initial runnable experiment declares one baseline using `openai-chat:gpt-4.1-nano`, the model suggested by the owner. Its baseline instructions ask for movie titles only, removal of commentary, one title per movie, first-occurrence order, and conventional title spelling. No catalog resolution or external tools are involved. Additional variants are explicit declarations; the README demonstrates changing model, instructions, and settings without making extra live variants run by default. Unsupported settings produce a visible failure rather than being silently dropped.

The task accepts a note string and returns `list[str]` using Pydantic AI's typed output. Preserve the returned strings and duplicates for scoring and inspection; do not improve extraction through a hidden postprocessor.

Design call: use `PromptedOutput(list[str])` consistently across variants initially. Chat Completions compatibility alone does not establish tool-calling or native JSON-schema support. Prompted output makes the fewest endpoint-capability assumptions; its formatting reliability becomes part of the observed behavior. Pydantic AI supplies the shared output-schema instructions in addition to each variant's extraction instructions. Changing output mode later is a new explicit experimental decision, not an automatic per-model fallback.

## Async runner and lifecycle

The shared public entry point is conceptually `await run(variants, datasets=[...], repeat=1, max_concurrency=1, case_timeout=60.0)`. The builder can refine names and typing while preserving these controls and defaults.

1. Validate run controls, variant declarations, and all selected datasets before model dispatch. Require positive repeat/concurrency/deadline values, at least one variant and dataset, and unique variant names.
2. Configure evaluation observability once at the entry point.
3. Open a shared async OpenAI client for the run, reused by all variants and closed on exit. Create a fresh extraction-agent run for every case/repeat, with no shared conversation history.
4. Process datasets and variants sequentially. For each variant/dataset pair, await native `Dataset.evaluate` with its repeat and concurrency controls. This gives a straightforward invocation-wide concurrency bound without a second scheduler.
5. Name each evaluation using the experiment, dataset, and variant. Keep the first variant as the comparison baseline for each dataset, and use native report comparison where supported.
6. Print each report, including per-case scores, durations, and task/evaluator failures. Return reports to a programmatic caller; the experiment entry point exits nonzero if any task/evaluator failures occurred. A valid low recall score is an experimental result and does not cause a nonzero exit.
7. Close the client and flush telemetry on normal exit and failure. Propagate cancellation and keyboard interruption; do not turn them into extraction results.

Design calls: default to one request at a time and one repeat. Apply a 60-second deadline around each agent task, configurable per invocation. Use zero OpenAI SDK retries, zero Pydantic AI output retries, and no Evals task/evaluator retries initially, so each repeat represents one attempted model generation. In particular, a gateway `429` must not enter an automatic retry loop. Terminal provider errors are recorded as failures; remaining scheduled cases may still run. Users stop a run explicitly if the endpoint budget is exhausted. Keep this policy explicit in the README.

## Reports and Logfire

Use a separate evaluation entry point and service name such as `lumiere-evals`. Do not invoke the application's `configure_observability` or start FastAPI, persistence, or quota services.

Configure Logfire before evaluations and enable `logfire.instrument_pydantic_ai()`. Rely on Pydantic Evals' standard OpenTelemetry experiment/case/evaluator spans and Pydantic AI's standard agent/model spans. Avoid custom spans that duplicate these and avoid HTTP header/body capture. Capture evaluation inputs, expected outputs, actual outputs, model messages, timing, usage, and scores through standard instrumentation. Cost is available only where provider/model pricing information supports it; do not promise cost accounting for every compatible endpoint.

Design call: retain the repository's externally configured OTLP export pattern for this process. Export when an OTLP endpoint is configured; otherwise print reports without remote telemetry and clearly identify that mode. Do not discover local Logfire credentials. The implementation may extract a small neutral exporter-configuration helper if useful, but must not change the production content-capture policy. Detailed evaluation content is deliberately allowed only in this evaluation process.

Attach experiment/dataset/variant names and the resolved non-secret model, instructions, settings, repeat/concurrency/deadline, output mode, and retry policy to evaluation metadata through supported APIs. Do not serialize provider clients or environment configuration. Use normal SDK handling for model usage and native Evals handling for failures and scores.

Terminal report sketch, not a custom report format requirement:

```text
movie_title_text_extraction / baseline
case            TitleRecall   duration   failures
search-note-1   0.98          ...        0

additional variants: native comparison against baseline
```

No custom report files, database persistence, dashboards, or hosted datasets in the initial version. Terminal output and Logfire provide the initial feedback loop.

## Verification and acceptance

All automated evaluation-tooling tests run without a live provider or telemetry exporter. Use Pydantic AI test/function models or an HTTP mock at the OpenAI boundary, as appropriate. Verify behavior rather than reproducing helper implementations.

- Cover TitleRecall for casefolding (including a Unicode example), order, duplicates, extra titles, partial/no matches, whitespace/punctuation differences, and empty actual output.
- Verify native YAML loading and custom evaluator registration; confirm the initial YAML case matches the supplied reference fixtures. Reject missing/empty expected outputs before any dispatch.
- Exercise the async harness with at least two variants and repeats: independent histories, intended model/instructions/settings, bounded concurrency, and correct per-dataset baseline selection.
- Verify malformed output/provider failure/deadline behavior, absence of automatic retries, client cleanup, and the nonzero failure exit policy. Verify a low recall score still permits a successful process exit.
- Verify evaluation observability setup uses standard instrumentation, supports no-export mode, and does not call application bootstrap or credential discovery.
- Run evaluation-specific tests and lint/type checks with the optional group enabled, and verify existing app-only checks remain usable without it. Confirm production dependency/build isolation using package/build configuration checks.

A live smoke evaluation is an explicit operator action after implementation, using an externally configured provider and telemetry destination. Run the single baseline once, verify the terminal report and Logfire trace, then add variants or increase repeats. Do not make paid calls as part of implementation verification by default.

## Calls left to the builder

Choose exact compatible dependency versions, low-level type annotations, native report-print options, test doubles, metadata attachment APIs, and minor helper boundaries. These decisions must preserve the contracts above. Photo inputs, alternative output modes, empty-reference cases, production-agent reuse, and broader task abstractions require a later design rather than speculative scaffolding now.

## References

- [Project architecture: AI boundaries and observability](2026-11-09-application-architecture-design.md)
- [Supplied generic runner guide](../../samples/guides/pydantic-ai-evaluation-runner-architecture-guide.md)
- [Pydantic Evals dataset management](https://pydantic.dev/docs/ai/evals/how-to/dataset-management/)
- [Pydantic Evals custom evaluators](https://pydantic.dev/docs/ai/evals/evaluators/custom/)
- [Concurrency and async evaluation](https://pydantic.dev/docs/ai/evals/how-to/concurrency/)
- [Repeated evaluations](https://pydantic.dev/docs/ai/evals/how-to/multi-run/)
- [Pydantic AI output modes](https://pydantic.dev/docs/ai/core-concepts/output/)
- [OpenAI-compatible model/provider configuration and retries](https://pydantic.dev/docs/ai/models/openai/)
- [Pydantic Evals Logfire integration](https://pydantic.dev/docs/ai/evals/how-to/logfire-integration/)
