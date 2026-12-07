# Movie-title photo extraction evaluations

Status: Approved by the project owner on 2026-12-05. The owner selected explicit image inputs in the
dataset, embedded expected titles, unrestricted model variants, and unchanged
TitleRecall scoring. PNG, JPEG, and HEIC are required dataset input formats.

## Intent and scope

Compare models' ability to extract movie titles from photos using the existing
evaluation infrastructure. This is a small extension to the shared runner, plus
one dataset and one experiment entry point. The initial case is the supplied DVD
shelf photo and its 20 expected titles.

Reuse agent construction, validated `list[str]` output, variants, output modes,
model settings, reports, cost accounting, telemetry, repeats, concurrency,
timeouts, and zero retries. Existing text datasets and experiments retain their
behavior. Production photo extraction, OCR services, image preprocessing,
additional evaluators, and model capability discovery are outside this change.

## Approaches

1. **Explicit image input in each case — selected by the owner.** Text inputs
   remain strings; photo inputs are objects containing an `image` path. The
   dataset describes its own input type, requiring a small shared input-contract
   extension.
2. **String paths with an experiment-level image mode.** This preserves string
   inputs but makes their interpretation depend on the experiment invocation.
   Rejected in favor of keeping input meaning in the dataset.

## Dataset and input handling

Add `backend/evals/datasets/movies_search_photos_mix.yaml` in native Pydantic Evals
format. Its first case has this shape, with the complete expected list embedded:

```yaml
name: movie search photos - mix
cases:
  - name: search-photo-1
    inputs:
      image: movie-title-photo-extraction/search-photo-1-input.png
    expected_output:
      - Good Will Hunting
      # All 20 titles from the reference JSON, preserved verbatim.
evaluators:
  - TitleRecall
```

The JSON remains reference material and is not loaded at runtime. YAML is the
authoritative expected output, following the existing text-dataset convention.

Design calls: extend the shared typed input contract to accept either a text
string or an explicit image object. Resolve image paths relative to
`backend/evals/datasets/`, independent of the working directory. Require a
nonempty relative path that resolves to a readable file inside that directory,
including after resolving symlinks. Validate image inputs before model dispatch;
accept these formats with case-insensitive filename extensions:

| Format | Extensions | Request media type |
| --- | --- | --- |
| PNG | `.png` | `image/png` |
| JPEG | `.jpg`, `.jpeg` | `image/jpeg` |
| HEIC | `.heic` | `image/heic` |

Reject malformed inputs, missing files, and formats outside this list as
fixture/configuration errors. A model or gateway lacking support for one of these
accepted formats is a case execution failure, not an invalid dataset.

Keep file paths in dataset inputs and reports. At the agent boundary, read and
send the original image bytes as native multimodal content with the media type
above; never send just the filename as text. Do not convert HEIC to JPEG or PNG,
re-encode images, or substitute another format after a rejection. This preserves
the experiment's ability to reveal how each model and gateway handle the supplied
format. Dataset acceptance does not guarantee provider acceptance: for example,
[OpenAI's image-input documentation](https://developers.openai.com/api/docs/guides/images-vision?api-mode=chat)
lists PNG, JPEG, WebP, and non-animated GIF, but not HEIC.

Do not introduce a separate runner, task registry,
or experiment-level input-mode switch. Shared evaluator and lifecycle input
annotations must accommodate image cases without changing their behavior.

## Experiment and extraction behavior

Add `backend/evals/experiments/movie_title_photo_extraction.py`, selecting the new
dataset and using experiment name `movie_title_photo_extraction`. Give it separate
photo instructions. Design call: initially mirror the existing text experiment's
model selections, prompted output mode, repeat count of 3, concurrency of 10, and
60-second case timeout. These remain editable experiment declarations.

The photo instructions ask for movie titles visible in the image, conventional
title spelling, removal of commentary, and one title per movie in reading order
(left to right, top to bottom). They prohibit guessing titles from unreadable
fragments and using catalog lookups or external tools. This evaluates title
extraction and spelling normalization, rather than a verbatim OCR transcript.

Do not filter variants based on image capability. Send the same image input to
every declared model. Provider rejection, malformed output, and timeout remain
ordinary task failures; there is no fallback to another model, OCR, or text-only
input. Existing model-settings and output-mode validation still apply.

Keep TitleRecall unchanged: case-insensitive title matching, ignored order and
duplicates, and no penalty for additional titles. Low recall remains a valid
score, while execution/evaluator failures retain the current nonzero exit policy.
One case starts the comparison; it does not establish general photo quality.

## Verification and implementation discretion

Use offline tests to verify native dataset loading, the complete 20-title fixture,
path validation, original image payloads and correct media types for PNG, JPEG,
and HEIC through mocked HTTP transport, parsed title output, unsupported-format
and unsupported-image provider failures, and existing text behavior. Verify that
HEIC reaches the transport without conversion and that format rejection fails
only its case under the normal evaluation failure policy.
Run the existing evaluation tests and lint/type checks. Do not make paid calls as
part of implementation verification. Update the evaluation README with the new
dataset schema and experiment command.

The implementation plan will choose the precise input type, helper boundaries,
shared module naming, and media-type handling supported by the installed
libraries. Keep those choices small and preserve the existing public behavior.
