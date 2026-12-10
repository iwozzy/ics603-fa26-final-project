# Movie evaluations

Developer tooling for comparing explicit models, instructions, and generation
settings. It runs independently of FastAPI, storage, TMDB, and application
telemetry. Evaluation code and its optional dependencies are excluded from the
production wheel and Docker image.

Experiments compose a task definition with model variants and run controls.
The harness knows only the typed `EvaluationTask` contract; it has no imports
of individual task modules or branches for task names.

```mermaid
flowchart TD
    experiments["experiments/: instructions, variants, controls"] --> harness["harness.py: orchestration and reporting"]
    experiments --> definitions["Sibling tasks: movie_title_text_extraction.py / movie_suggestions.py"]
    harness --> tasks["tasks.py: typed contract and common fixture checks"]
    definitions --> tasks
    harness --> models["models.py: clients, model factories and model validation"]
    definitions --> models
```

`tasks.py` owns dataset path confinement, native loading, and nonempty/unique
case names. Each task supplies only its input schema, scoring rules, prompt
preparation and optional evaluator setup. Model names, settings and output
modes are validated in `models.py`; judges and generators share its model
factory. The common cost lifecycle writes generation cost to the task's chosen
metric. Adding another task requires a definition and an experiment, without
changing the harness.

From the repository root, install and verify without a live endpoint:

```sh
uv --directory backend sync --frozen --group evals
make test-evals
make lint-evals
```

Ordinary application tests/type checks work without this group. Evaluation tests
then skip with an explicit `--group evals` installation reason. Evaluation lint
checks pass explicit paths to pyrefly, covering the code excluded from app-only
checks. CI runs the offline evaluation tests and these checks, never the live
experiment.

## Run and compare

Supply provider authentication externally through the normal process environment.
The OpenAI client uses standard `OPENAI_API_KEY` authentication and explicitly
forwards `OPENAI_BASE_URL` when supplied. Tooling does not load environment files
or discover credentials. Each invocation uses one compatible endpoint; each
variant chooses a model ID on that endpoint.

This command makes live model calls using the variants, datasets, repeat count,
and concurrency configured in `experiments/movie_title_text_extraction.py`:

```sh
uv --directory backend run --group evals python -m evals.experiments.movie_title_text_extraction
```

Run the photo experiment with its own instructions, variants, and dataset:

```sh
uv --directory backend run --group evals python -m evals.experiments.movie_title_photo_extraction
```

It initially uses the same models and run controls as the text experiment. Both
entry points use the shared runner, agent factory, title-list output, costs, and
scoring. The commands make live calls; offline tests do not run these experiments.

Run the movie suggestion experiment:

```sh
uv --directory backend run --group evals python -m evals.experiments.movie_suggestions
```

This entry point declares instructions, variants and controls, then calls the
shared `harness.run(..., task=TASK)`, importing `TASK` from
`movie_suggestions.py`. Its definition selects typed `following`, `watchlist`,
and `seen` inputs, native `LLMJudge` scoring, and gateway judge setup. The common
loader resolves named fixtures such as `movie_suggestions_mix`. Suggestions
have no fixed expected titles. Extraction uses the sibling task definition in
`movie_title_text_extraction.py`, retaining its input and `TitleRecall` rules.
The prompt and rubric require three distinct suggestions, exclude seen and
watchlist movies, and allow discovery beyond the people the user follows.

The judge model is explicit in the YAML and uses the same endpoint, client,
and gateway cost hook as generation. Its output mode is configured separately
from the generator variants:

```yaml
evaluators:
  - LLMJudge:
      model: openai-chat:your-judge-model
      output_mode: prompted
      rubric: Require three distinct, unseen recommendations aligned with the inputs.
      include_input: true
```

`output_mode` accepts `prompted` or `tool`; omission preserves the `tool`
default. Prompted mode requests the native verdict as JSON text without tools
or a response-format constraint. Tool mode requires tool calling. There is no
automatic fallback. A small extension in `evaluators.py` adds the YAML field;
the native judge still performs grading, assertions and serialization.
The shared model factory sets `default_structured_output_mode` on the judge's
profile, and reports record `judge_output_mode`. Change the model in the YAML
to select another judge available on your endpoint. Generator model IDs in
`experiments/movie_suggestions.py` must also be available there.

The current configuration attempts 30 generations (10 variants × 3 cases),
plus one judge evaluation per successful generation. Generations have no SDK
or output retries; the native judge retains its default output-validation retry
and has a 60-second HTTP timeout per request. Generation tasks have a 60-second
deadline. Native Evals task/evaluator retries remain disabled. A rejected quality
assertion is shown in the report and exits successfully; task or judge errors
exit nonzero, consistent with the extraction experiments.

The `generation_cost` metric records successful generation cost in USD, excluding
judge calls. Both generation and judge model spans record gateway costs; native
Evals also derives its `cost` metric from sampled spans, so it is sampling
dependent. Use model spans to inspect judge charges separately.

Edit `experiments/movie_title_text_extraction.py` to add explicit variants, for
example (these additional variants are not enabled by default):

```python
from evals.harness import Variant
from evals.movie_title_text_extraction import BASELINE_INSTRUCTIONS

VARIANTS = [
    Variant("baseline", "openai-chat:gpt-4.1-nano", BASELINE_INSTRUCTIONS),
    Variant(
        "alternate",
        "openai-chat:another-model-on-your-endpoint",
        BASELINE_INSTRUCTIONS + "\nPay close attention to titles within commentary.",
        model_settings={"temperature": 0, "max_tokens": 512},
    ),
]
```

Model, instructions, and settings are required/explicit choices, with settings
snapshotted when a variant is constructed. The runner passes settings through;
unsupported settings fail visibly. Known unsupported adapter settings are rejected
before dispatch. Nonzero retry overrides, variant headers, tool-only controls, and
raw `extra_body` overrides of standard Chat request fields are rejected too;
provider-specific extension fields can use `extra_body` without overriding model,
messages, generation settings, or output controls.

Output mode is a separate `Variant` field, independent of `model_settings`.
It defaults to `"prompted"`; select `"tool"` to compare output mechanisms while
keeping the model, instructions, and generation settings fixed:

```python
VARIANTS = [
    Variant(
        "nano-prompted",
        "openai-chat:gpt-4.1-nano",
        BASELINE_INSTRUCTIONS,
        model_settings={"temperature": 0},
        output_mode="prompted",
    ),
    Variant(
        "nano-tool",
        "openai-chat:gpt-4.1-nano",
        BASELINE_INSTRUCTIONS,
        model_settings={"temperature": 0},
        output_mode="tool",
    ),
]
```

Prompted mode uses `PromptedOutput(list[str])` with plain Chat Completions and no
tools or response-format constraint. Pydantic AI adds schema instructions to the
prompt. Tool mode uses `ToolOutput(list[str])`, requesting a `final_result` tool
call with the titles in its arguments; the model and gateway must support tool
calling. There is no automatic fallback between modes. Invalid mode values are
rejected before dispatch, and reports record each variant's selected mode.

In the locked version both modes use the JSON shape
`{"response": ["Parasite", "Whiplash"]}`, as text in prompted mode and as tool
arguments in tool mode. The native parser returns `list[str]`. Bare arrays and
other malformed responses count as task failures. Returned title spelling,
whitespace, order, and duplicates are preserved.

Call the shared async runner to select datasets and controls:

```python
from evals.harness import run
from evals.movie_title_text_extraction import TASK

reports = await run(
    VARIANTS,
    task=TASK,
    datasets=[
        "movie_search_notes_mix",
        "movie_search_notes_2026",
        "movie_search_notes_misspelled",
    ],
    experiment="movie_title_text_extraction",
    repeat=1,
    max_concurrency=1,
    case_timeout=60.0,
)
```

Repeats and concurrency must be positive integers; each task has a positive,
finite deadline (60 seconds by default). All declarations/datasets are checked
before dispatch. Datasets and variants run sequentially; native Evals bounds
case concurrency, and each case/repeat starts without conversation history.
The first variant is the independent native comparison baseline for each dataset.
Reports include durations, scores, task errors, and evaluator errors. Metadata
records model, instructions, generation settings, controls, output mode, and retry
policy. The programmatic runner returns the native reports.

Costs come exclusively from the gateway's `x-litellm-response-cost` response
header, in USD. A missing header means zero (some free models omit it); an
explicit zero is also retained in reports and comparisons. Finite, nonnegative
decimal values, including scientific notation, are accepted. Invalid values
fail the case. Costs are isolated per request, including concurrent cases.
The cost is supplied to Pydantic AI's response usage before instrumentation
emits `operation.cost`, so Logfire and the console use the same value without
falling back to catalog prices. This applies to the runner's nonstreaming
requests; use `models.create_client()` when building agents to install the header hook.
The runner also copies usage cost directly into case metrics, so trace sampling
does not change the console's cost. Native Evals task-failure rows have no metrics
field: if a charged response fails output validation, its cost remains on the
model span but is excluded from native case metrics.

The OpenAI SDK, Pydantic AI output validation, and Evals task/evaluator retries
are all zero. A repeat represents one attempted generation. HTTP 400/429,
malformed output, and deadlines are failures; the command exits nonzero for task
or evaluator failures. A valid low recall score, including zero, exits successfully.
Configuration/top-level errors also exit nonzero. Other scheduled cases may still
run after a provider error; stop a budget-exhausted endpoint explicitly. There is
no endpoint substitution or automatic exhaustion controller. Cancellation
propagates after pending cases are stopped, the client is closed, and telemetry
flushing is attempted.

## Fixtures and scoring

`datasets/movie_search_notes_mix.yaml` is an authoritative native Pydantic Evals
fixture containing mixed notes, including one complete note with 57 expected
titles. That case's embedded note and title list were copied from the originals in
`datasets/movie-title-text-extraction/`. Those originals remain reference material;
they are not read or synchronized at runtime. Add native cases with unique,
nonempty names, text or image inputs, and a nonempty list of expected strings. Add datasets
as YAML under `datasets/` and select by name without paths or extensions. Each
case must receive exactly one `TitleRecall`, declared at dataset or case scope.
Other case evaluators and report evaluators are rejected before dispatch, including
LLM judges.

Text cases store their input as a string. Image cases use an explicit object:

```yaml
name: movie search photos - mix
cases:
  - name: search-photo-1
    inputs:
      image: movie-title-photo-extraction/search-photo-1-input.png
    expected_output:
      - Good Will Hunting
      # Include every expected title in the dataset YAML.
evaluators:
  - TitleRecall
```

`datasets/movies_search_photos_mix.yaml` contains the supplied shelf photo case
with all 20 expected titles embedded. Its reference JSON is not read at runtime.
Image paths resolve relative to `datasets/`, independent of the working directory.
Paths must be relative and resolve to readable, nonempty files inside that
directory, including through symlinks. Inputs and reports keep the source path;
the runner reads the file and sends its original bytes as image content.

Supported filename extensions are case-insensitive:

| Format | Extensions | Request media type |
| --- | --- | --- |
| PNG | `.png` | `image/png` |
| JPEG | `.jpg`, `.jpeg` | `image/jpeg` |
| HEIC | `.heic` | `image/heic` |

Fixture preflight rejects invalid paths, unsupported extensions, and empty or
unreadable files before dispatch. The adapter uses the extension for the media
type and does not decode, convert, resize, or re-encode the image. A nonempty
corrupt image can therefore reach the endpoint and fail there. Each case reads
the image again when it executes; a file removed after preflight fails that case.
Keep fixtures unchanged during a comparison.

Models are not filtered by image or format capability. HEIC dataset acceptance
does not guarantee endpoint acceptance. Provider rejection becomes an ordinary
case failure, with no retry, conversion, or fallback; later scheduled cases and
variants still run under the existing reporting policy.

`TitleRecall` is the only custom evaluator:

```python
expected = {title.casefold() for title in expected_output}
actual = {title.casefold() for title in output}
score = len(expected & actual) / len(expected)
```

Scores range from zero to one. Duplicates count once, order is ignored, and extra
output titles incur no penalty. Empty actual output scores zero. No trimming,
punctuation/accent/hyphen normalization, or alternative-title matching occurs.
Missing/empty expected lists are rejected before dispatch. Photo and text cases
use this same evaluator. A single photo can reveal differences on that case;
it does not establish broad photo extraction quality.

## Telemetry and operator smoke check

With externally configured `OTEL_EXPORTER_OTLP_ENDPOINT` or
`OTEL_EXPORTER_OTLP_TRACES_ENDPOINT`, the process announces OTLP export and uses
service `lumiere-evals`. Logfire owns the single standard OTLP trace exporter; standard OTLP exporter
configuration applies, including disabling export with `OTEL_TRACES_EXPORTER=none`. Without an
endpoint it announces terminal-only mode. Logfire local credential discovery and
direct Logfire sending are disabled. Standard Pydantic Evals and Pydantic AI
instrumentation captures the text or image-path input, expected/actual titles, model messages,
timing, usage, scores, and failures; datasets must contain synthetic/public data.
Binary image content is excluded from telemetry to keep trace batches small;
model requests still receive the original image bytes.
Content scrubbing is disabled for evals so titles and evaluation reasons are
preserved verbatim.
Provider headers and environment configuration are not captured. Only the parsed
gateway cost is recorded as usage, span cost, and case metrics, with absent headers
treated as zero. Production telemetry policy is separate.

After offline checks, an operator can supply the endpoint/authentication and OTLP
destination externally and run the live command above once. Confirm the terminal
baseline report has the expected case and score. In the Logfire destination fed by
your OTLP collector, filter service `lumiere-evals` and open the experiment trace;
inspect its native case/evaluator and agent/model spans, captured content, metadata,
usage, and failures. If export is absent, check the announced mode and externally
managed collector configuration. Only then add variants or increase repeats.
Implementation verification does not run this paid smoke check.
