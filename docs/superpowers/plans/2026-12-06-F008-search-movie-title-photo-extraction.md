# F008 Movie Title Photo Extraction Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let a user attach one photo in Movies search, extract its titles with a photo LLM agent, and show the TMDB-validated movies exactly as pasted-note search does.

**Architecture:**
- The note use case is renamed `SearchMovieExtract`. It accepts either note text or a `MoviePhoto`, then shares admission, the TMDB title phase, assembly and persistence.
- A new `POST /api/v1/movies/search` multipart route feeds it.
- `FailureBoundary` gives that route a 60 s upload phase, a 45 s search phase and a 15 MB cap.
- The frontend adds an attachment to the Movies pane state, a system image picker, a chip, and a multipart repository call.

**Tech Stack:** FastAPI + python-multipart, Pydantic AI (`OpenAIChatModel`, `BinaryContent`), Logfire spans, Expo 58 / React Native Web, `expo-image-picker`, Zod (hey-api generated), Jest + Testing Library, Playwright.

**Spec:** [docs/superpowers/specs/2026-12-06-F008-search-movie-title-photo-extraction-design.md](../specs/2026-12-06-F008-search-movie-title-photo-extraction-design.md). Read it alongside this plan.

## Global Constraints

### Limits

- Image cap is `15 * 1024 * 1024` bytes, enforced silently on frontend and backend. No resizing, re-encoding or conversion.
- Request cap at the boundary is `15 * 1024 * 1024 + 64 * 1024` bytes. Caddy adds `request_body { max_size 16MB }`.
- Accepted formats are detected from leading bytes only:
  - JPEG `FF D8 FF` → `image/jpeg`
  - PNG `89 50 4E 47 0D 0A 1A 0A` → `image/png`
  - WebP `RIFF????WEBP` → `image/webp`
  - HEIC: bytes 4–8 `ftyp` with brand at 8–12 in `heic heix mif1 msf1 heim heis` → `image/heic`

### Deadlines

- Photo route: 60 s upload phase, then 45 s search phase from the final body chunk.
- Pasted-note GET stays 35 s, other routes 7 s.
- Frontend photo deadline is 110 s.

### Photo agent

- Model from `LUMIERE_AI_LLM_PHOTO_MODEL`, required, `openai-chat:<model-id>`, no default.
- `request_timeout=30`. Every other setting matches the text agent, which keeps 20 s.
- Photo instructions are exactly this string (identical to `BASELINE_INSTRUCTIONS` in `backend/evals/experiments/movie_title_photo_extraction.py`):
  ```
  "Extract only movie titles visible in the supplied photo.\nRemove commentary and use conventional title spelling. Return one title per\nmovie, in first-occurrence reading order (left to right, top to bottom).\nDo not guess titles from unreadable fragments. Do not use catalog lookups\nor external tools.\n"
  ```

### Route and response

- Route `POST /api/v1/movies/search`, `operation_id="searchMoviesByPhoto"`, form field `image`.
- Photo responses are `Cache-Control: no-store`, `query` absent, `extracted_titles` present.
- Failures are empty `500` `no-store`. Oversize is empty `413` `no-store`.

### Telemetry

- Allowlisted attributes `image_bytes`, `upload_ms`, `image_format ∈ {jpeg, png, webp, heic, unsupported}`.
- Never record image bytes, filenames, notes or titles.

### UI copy and scope

- "Attach image", "Attached image".
- Examples: "Type a movie title", "Paste your movie list note", "Attach a photo or screenshot of your movie collection".
- Web build only. No native picker path. No automated test calls a live LLM or TMDB.

## Review Focus

1. **A phone browser's soft-keyboard Backspace in an empty composer.** Android Chrome often reports `key: 'Unidentified'` / keyCode 229. The user expects the chip to go away. Task 9 handles `Backspace` from `onKeyPress` and adds a manual-check note. Automated tests can't drive a soft keyboard.
2. **A body sent without `Content-Length` (chunked) that grows past the cap.** Expect an empty 413, never a FastAPI 400 or 500. FastAPI wraps form-parse exceptions in `HTTPException(400)`, so the boundary must suppress the app's response once the cap trips. This is tested in Task 6.
3. **A file named `.jpg` that is actually text, or a zero-byte file.** Expect a blank result with no LLM call or charge. Tested in Task 5.
4. **A new photo attached while a search is still loading.** The old results still appear, the new chip stays, and the search button is enabled for the new chip. Tested in Task 8.
5. **A picked photo of exactly 15 MB vs one byte more.** The first attaches and uploads. The second is silently not attached. Tested in Tasks 5 and 8.

---

### Task 1: Rename `SearchMovieNote` to `SearchMovieExtract` (pure refactor)

**Files:**
- Rename: `backend/src/lumiere/application/use_cases/search_movie_note.py` → `search_movie_extract.py`
- Modify:
  - `backend/src/lumiere/domain/movie_note.py`: `SearchMovieNoteResult` → `SearchMovieExtractResult`
  - `backend/src/lumiere/application/ports/search.py`: `MovieNoteSearch` → `MovieExtractSearch`
  - `backend/src/lumiere/adapters/inbound/http/deps.py`: field `search_movie_note` → `search_movie_extract`
  - `routers/v1/movies.py`, `schemas/movies.py`, `bootstrap.py`
  - `observability.py`: `ObservedMovieNoteSearch` → `ObservedMovieExtractSearch`
- Rename test: `backend/tests/unit/application/test_search_movie_note.py` → `test_search_movie_extract.py`. Update imports in `tests/api/conftest.py` and any other test that references the old names (`grep -rn "MovieNote\|search_movie_note" backend`).

**Interfaces:**
- Produces: `SearchMovieExtract`, `SearchMovieExtractResult`, `MovieExtractSearch`, and `HttpServices.search_movie_extract`. Behavior is identical.
- Unchanged: span name `movies.search_note`, the `domain/movie_note.py` module name and its helpers.

- [ ] **Step 1:** Rename the symbols and files listed. Use `git mv` for the two file renames.
- [ ] **Step 2:** Run `make test` and `make lint`. Expected: all pass with the same test count as before.
- [ ] **Step 3: Commit.** `refactor(search): rename note search to SearchMovieExtract`

### Task 2: Photo domain module

**Files:**
- Create: `backend/src/lumiere/domain/movie_photo.py`
- Test: `backend/tests/unit/domain/test_movie_photo.py`

**Interfaces:**
- Produces:
  - `MAX_PHOTO_BYTES: int = 15 * 1024 * 1024`
  - `ImageFormat = Literal["jpeg", "png", "webp", "heic"]`
  - `MEDIA_TYPES: Mapping[ImageFormat, str]`
  - `detect_image_format(data: bytes) -> ImageFormat | None`
  - `@dataclass(frozen=True) class MoviePhoto: data: bytes; media_type: str`

- [ ] **Step 1: Write the failing tests.**
  - `test_detects_accepted_formats` is parametrized:
    - `b"\xff\xd8\xff\xe0" + pad` → `"jpeg"`
    - `b"\x89PNG\r\n\x1a\n" + pad` → `"png"`
    - `b"RIFF\0\0\0\0WEBP" + pad` → `"webp"`
    - `b"\0\0\0\x18ftypheic" + pad` → `"heic"`, also brands `heix`, `mif1`, `msf1`, `heim`, `heis`
  - `test_rejects_other_bytes` is parametrized: `b""`, `b"hello.jpg"`, `b"GIF89a..."`, `b"\0\0\0\x18ftypavif..."`, `b"RIFF\0\0\0\0WAVE..."`. Each → `None`.
  - `test_media_types`: `MEDIA_TYPES == {"jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp", "heic": "image/heic"}`.
  - `test_cap`: `MAX_PHOTO_BYTES == 15_728_640`.
- [ ] **Step 2:** Run `uv --directory backend run pytest tests/unit/domain/test_movie_photo.py -q`. Expected: FAIL, the module is missing.
- [ ] **Step 3:** Implement `movie_photo.py` per the Interfaces block. Detection is slicing comparisons only, with no image library.
- [ ] **Step 4:** Rerun. Expected: PASS. Also run `make lint`, since `lint-imports` must accept a domain module with no outward imports.
- [ ] **Step 5: Commit.** `feat(search): detect accepted photo formats`

### Task 3: Photo agent, configuration and wiring

**Files:**
- Modify:
  - `backend/src/lumiere/adapters/outbound/clients/llm_titles/extractor.py` and its `__init__.py`
  - `backend/src/lumiere/application/ports/extraction.py`
  - `backend/src/lumiere/config.py`
  - `backend/src/lumiere/bootstrap.py`
  - `compose.yaml`, `compose.test.yaml`, `.env.example`
  - `backend/tests/fakes/movie_note.py`
  - every test that builds `Settings` or the extractor (`grep -rn "LUMIERE_AI_LLM_MODEL\|ai_llm_model\|build_movie_title_extractor" backend/tests`)
- Test: `backend/tests/integration/clients/test_llm_titles.py`, `backend/tests/unit/test_config.py`, `backend/tests/unit/test_note_agent_telemetry.py`

**Interfaces:**
- Consumes: `MoviePhoto` (Task 2).
- Produces:
  - `PHOTO_EXTRACTION_INSTRUCTIONS: str`, the exact string in Global Constraints
  - `PHOTO_REQUEST_TIMEOUT_SECONDS = 30`
  - `build_title_agent(model, client, *, instructions: str = EXTRACTION_INSTRUCTIONS, request_timeout: float = REQUEST_TIMEOUT_SECONDS)`
  - `build_photo_title_agent(model: str, client: AsyncOpenAI) -> Agent[None, list[str]]`
  - `PydanticAIMovieTitleExtractor(agent, photo_agent, client)` with a new method `async extract_titles_from_photo(self, photo: MoviePhoto) -> tuple[str, ...]`
  - `build_movie_title_extractor(model: str, photo_model: str, base_url: str, api_key: str, *, http_client=None)`
  - Port `MovieTitleExtractor` gains `extract_titles_from_photo(self, photo: MoviePhoto) -> tuple[str, ...]`
  - `Settings.ai_llm_photo_model: str`
  - `FakeTitleExtractor` gains `photos: list[MoviePhoto]`, recording calls; it returns `self.titles` or raises `self.error`

- [ ] **Step 1: Write the failing tests** in `test_llm_titles.py`.
  - `test_photo_instructions_match_eval`: `PHOTO_EXTRACTION_INSTRUCTIONS == movie_title_photo_extraction.BASELINE_INSTRUCTIONS` if the evals package is importable in this test group. Otherwise compare against the literal from Global Constraints.
  - `test_photo_agent_uses_photo_instructions_and_settings`: uses `FunctionModel` like the existing test.
    - `info.instructions` starts with the photo instructions
    - `request_timeout == 30`
    - `output_tools == []`
  - `test_text_agent_keeps_20s_timeout`: the existing assertion stays.
  - `test_photo_extractor_posts_image_to_gateway`: `MockTransport` handler, `build_movie_title_extractor("openai-chat:text-model", "openai-chat:photo-model", BASE_URL, "synthetic-key", http_client=...)`.
    - `extract_titles_from_photo(MoviePhoto(JPEG_BYTES, "image/jpeg"))` returns the parsed tuple.
    - The request body's `model == "photo-model"`.
    - The last user message content has an `image_url` part whose URL is `"data:image/jpeg;base64," + base64(JPEG_BYTES)`.
    - There is no `response_format` and no `tools`.
  - `test_photo_extractor_sends_heic_unconverted`: same, with `image/heic`. The data-URL payload equals the original bytes.
  - `test_photo_agent_rejects_non_chat_models`: the parametrized cases from the text test, run through `build_photo_title_agent`.

  In `backend/tests/unit/test_note_agent_telemetry.py`:
  - `test_photo_agent_spans_are_content_free`: follow the pattern of `test_native_agent_and_model_spans_are_nested_and_content_free`.
    - Run the photo extractor over a mock transport with a JPEG.
    - No exported span attribute contains the base64 image, the raw bytes, or the returned titles.

  In `test_config.py`:
  - `test_photo_model_is_required`: missing → `ValidationError`.
  - `test_photo_model_must_be_openai_chat`: `"gpt-4o"` → `ValidationError`.
- [ ] **Step 2:** Run `uv --directory backend run pytest tests/integration/clients/test_llm_titles.py tests/unit/test_config.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement.**
  - The photo agent runs `photo_agent.run([BinaryContent(data=photo.data, media_type=photo.media_type)])`, with no text part.
  - One `AsyncOpenAI` client is shared by both agents, and `aclose` closes it once.
  - Extend the config validator to `@field_validator("ai_llm_model", "ai_llm_photo_model")`.
  - `bootstrap.py` passes `settings.ai_llm_photo_model`.
  - `compose.yaml`: `LUMIERE_AI_LLM_PHOTO_MODEL: ${LUMIERE_AI_LLM_PHOTO_MODEL:?supply an openai-chat:<model-id> photo model}`
  - `compose.test.yaml`: `LUMIERE_AI_LLM_PHOTO_MODEL: openai-chat:fixture-photo-model`
  - `.env.example`: `LUMIERE_AI_LLM_PHOTO_MODEL=openai-chat:<model-id>`
  - Add a keep-in-step comment above `PHOTO_EXTRACTION_INSTRUCTIONS` naming the eval file.
- [ ] **Step 4:** Rerun the tests above, then `make test` and `make lint`. Expected: PASS.
- [ ] **Step 5: Commit.** `feat(search): add the photo title extraction agent`

### Task 4: Use case accepts a photo; spans by input

**Files:**
- Modify:
  - `backend/src/lumiere/application/use_cases/search_movie_extract.py`
  - `backend/src/lumiere/domain/movie_note.py`: `SearchMovieExtractResult.query: str | None`
  - `backend/src/lumiere/application/ports/search.py`
  - `backend/src/lumiere/observability.py`
- Test: `backend/tests/unit/application/test_search_movie_extract.py`, `backend/tests/unit/test_observability.py`

**Interfaces:**
- Consumes: `MoviePhoto`, and `MovieTitleExtractor.extract_titles_from_photo` (Tasks 2–3).
- Produces:
  - `SearchMovieExtract.execute(self, source: str | MoviePhoto, context: GuestContext) -> SearchMovieExtractResult`, and the same signature on `MovieExtractSearch`
  - For a photo, `result.query is None`
- Spans: `ObservedMovieExtractSearch` opens `movies.search_note` for `str` and `movies.search_photo` for `MoviePhoto`. Both carry the same counts and failure attributes.

- [ ] **Step 1: Write the failing tests.**
  - `test_photo_runs_the_shared_title_phase`: `FakeTitleExtractor(titles=("Whiplash","Parasite"))`, with pages for both titles.
    - `execute(MoviePhoto(b"\xff\xd8\xff..", "image/jpeg"), ctx)` returns rows in title order.
    - `extractor.photos == [photo]` and `extractor.notes == []`.
    - `admission.budgets == ["llm_provider", "people_provider", "people_provider"]`.
    - `result.query is None`.
  - `test_photo_extraction_failure_is_provider_failure`: an extractor error → `SearchFailed("provider")`, and the `llm_provider` charge is kept.
  - `test_note_text_still_normalized`: the existing note tests pass unchanged.
  - In `test_observability.py`, `test_photo_search_span_name_and_counts`: the observed wrapper over a fake produces a `movies.search_photo` span with `selected_count` and `extracted_count`, and no attribute holding bytes.
- [ ] **Step 2:** Run the two test files. Expected: FAIL.
- [ ] **Step 3: Implement.** The `str` path is today's code. The `MoviePhoto` path skips normalization, calls `extract_titles_from_photo`, and shares everything after extraction.
- [ ] **Step 4:** Rerun, then `make test` and `make lint`. Expected: PASS.
- [ ] **Step 5: Commit.** `feat(search): extract titles from a photo through the shared note flow`

### Task 5: `POST /api/v1/movies/search` route and response schema

**Files:**
- Modify:
  - `backend/pyproject.toml`: add `python-multipart`. Run `uv --directory backend add python-multipart`.
  - `backend/src/lumiere/adapters/inbound/http/routers/v1/movies.py`
  - `backend/src/lumiere/adapters/inbound/http/schemas/movies.py`
  - `backend/src/lumiere/observability.py`: `HttpTelemetry`, `_ALLOWED`, `_CATEGORIES`
- Test: `backend/tests/api/test_movie_photo.py` (new), `backend/tests/api/test_openapi.py`, `backend/tests/unit/test_observability.py`

**Interfaces:**
- Consumes: `detect_image_format`, `MEDIA_TYPES`, `MAX_PHOTO_BYTES`, `MoviePhoto`, `services.search_movie_extract`.
- Produces:
  - `SearchMoviesResponse.query` becomes `Annotated[str, Field(min_length=1, max_length=MAX_MOVIE_QUERY_LENGTH)] | None = None`
  - `note_response(result)` omits `query` when `result.query is None`, so the field stays unset
  - The route writes `request.state.image_bytes: int` and `request.state.image_format: str` (`jpeg`/`png`/`webp`/`heic`/`unsupported`) once it has read the file
  - `HttpTelemetry`:
    - names `POST /api/v1/movies/search` `http.movies.search_photo`
    - copies `upload_ms`, `image_bytes` and `image_format` from `scope["state"]` when present
    - allowlists those three attributes
    - adds `payload_too_large` to `_CATEGORIES`

- [ ] **Step 1: Write the failing tests** in `test_movie_photo.py`, using the `api` fixture and `files={"image": ("x.jpg", data, "image/jpeg")}`.
  - `test_photo_returns_validated_rows`:
    - status 200 and `cache-control == "no-store"`
    - `"query" not in body`, and `body["extracted_titles"]` equals the cleaned titles
    - movies in title order
    - `api.extractor.photos[0].media_type == "image/jpeg"`, and its data equals the uploaded bytes
    - budgets `["llm_provider", "people_provider", ...]`
  - `test_photo_media_type_comes_from_bytes`: PNG bytes uploaded as `("x.jpg", png, "image/jpeg")` → the extractor sees `image/png`.
  - `test_unsupported_or_empty_image_is_blank_failure`, parametrized `b""` and `b"not an image"`:
    - status 500, `no-store`, empty body
    - `api.extractor.photos == []`
    - `api.admission.budgets == []`
  - `test_missing_image_part_is_failure`: POST with no files → 500, empty.
  - `test_cross_site_photo_post_is_rejected`: header `sec-fetch-site: cross-site` → 500, and the extractor is not called.
  - `test_image_at_cap_is_accepted_and_over_cap_is_413`: a JPEG header padded to exactly `MAX_PHOTO_BYTES` → 200. One byte more → 413, `no-store`, empty body.
  - `test_get_typed_and_note_responses_still_carry_query`: a regression check on the existing GET.
  - In `test_openapi.py`: the contract has `post` on `/api/v1/movies/search` with operationId `searchMoviesByPhoto`, a `multipart/form-data` body with required `image` (binary), and `query` is no longer required in `SearchMoviesResponse`.
  - In `test_observability.py`, `test_http_span_records_photo_attributes`: a stub app sets `scope["state"]` values, and the `http.movies.search_photo` span carries `upload_ms`, `image_bytes` and `image_format`. An unknown key set on state is not exported.
- [ ] **Step 2:** Run `uv --directory backend run pytest tests/api/test_movie_photo.py tests/api/test_openapi.py tests/unit/test_observability.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement the route** `search_photo(request, response, image: Annotated[UploadFile, File()])`. Order:
  1. `check_origin`.
  2. Resolve the guest, as GET does.
  3. `data = await image.read(MAX_PHOTO_BYTES + 1)`.
  4. Set `request.state.image_bytes`.
  5. If over the cap, return `Response(status_code=413, headers={"Cache-Control": "no-store"})` and set `request.state.failure_category = "payload_too_large"`.
  6. Detect the format, set `request.state.image_format`, and raise `SearchFailed("invalid_query")` if the data is empty or the format is unsupported.
  7. Call `execute(MoviePhoto(data, MEDIA_TYPES[fmt]), context)`.
  8. Set `Cache-Control: no-store` and return `note_response(result)`.

  Use `response_model=SearchMoviesResponse`, `response_model_exclude_unset=True`, and `responses={413: ..., 500: ...}`.
- [ ] **Step 4:** Rerun, then `make test` and `make lint`. Expected: PASS.
- [ ] **Step 5: Commit.** `feat(search): accept photo searches over multipart POST`

### Task 6: `FailureBoundary` upload phase, body cap and `upload_ms`; Caddy limit

**Files:**
- Modify: `backend/src/lumiere/adapters/inbound/http/errors.py`, `deploy/caddy/Caddyfile`, `deploy/caddy/Caddyfile.test`
- Test: `backend/tests/api/test_movie_photo.py`, using the boundary test pattern of `test_movie_note.py:172-260` (a bare ASGI app wrapped directly)

**Interfaces:**
- Consumes: `MAX_PHOTO_BYTES`.
- Produces:
  - `FailureBoundary(app, deadline=7, note_search_deadline=35, photo_upload_deadline=60, photo_search_deadline=45)`
  - `MAX_PHOTO_REQUEST_BYTES = MAX_PHOTO_BYTES + 64 * 1024`
  - On the photo route (`POST` and `MOVIE_SEARCH_PATH`), it writes `scope["state"]["upload_ms"]: int`

**Required behavior for the photo route only:**

1. **Declared length over the cap.** A `content-length` larger than `MAX_PHOTO_REQUEST_BYTES` gets an immediate empty 413 `no-store`, and the app is never invoked. Set state `failure_category="payload_too_large"`.
2. **Wrapped `receive`.** It counts `http.request` body bytes.
   - When the count passes the cap, set a `too_large` flag and raise.
   - From then on, `tracked_send` drops every app message. This is needed because FastAPI turns form-parse errors into a 400.
   - Once the operation ends, send the 413 yourself if no response has started.
3. **Upload timing.** On the first message with `more_body` false, record `upload_ms` (monotonic time since the boundary began handling the request, rounded to an int) and mark the upload as done.
4. **Deadlines.** Wait for the operation or the upload to finish, up to `photo_upload_deadline`. If the upload hasn't finished, treat it as a deadline (`TimeoutError` → existing 500 path). Once the upload has finished, wait for the operation with a fresh `photo_search_deadline` measured from the final chunk.
5. **Everything else.** GET deadlines and every other route keep their current code path.

- [ ] **Step 1: Write the failing tests.**
  - `test_photo_declared_oversize_is_413_without_invoking_app`: header `content-length: MAX_PHOTO_REQUEST_BYTES + 1` → 413, and the app call count is 0.
  - `test_photo_streamed_oversize_is_413_even_if_app_answers_400`: a fake app reads `receive` until done and catches errors by sending 400. Stream chunks totalling cap + 1 with no content-length → client sees 413.
  - `test_photo_upload_deadline`: `photo_upload_deadline=0.05` and a `receive` that stalls → 500 `no-store`, with `failure_category == "deadline"`.
  - `test_photo_search_clock_starts_after_upload`: `photo_upload_deadline=0.5`, `photo_search_deadline=0.2`. The body takes 0.3 s to arrive and the app then takes 0.15 s → 200, even though the total time exceeds 0.2 s plus the GET deadline.
  - `test_photo_search_deadline_after_upload`: same, but the app takes 0.3 s after the body → 500.
  - `test_photo_upload_ms_recorded`: the body is delivered after about 0.1 s → `scope["state"]["upload_ms"] >= 100`.
  - `test_get_note_deadline_unchanged`: the existing tests still pass.
- [ ] **Step 2:** Run the file. Expected: FAIL.
- [ ] **Step 3:** Implement per the rules above. In both Caddyfiles, add `request_body { max_size 16MB }` inside `handle /api/* { ... }` before `reverse_proxy`.
- [ ] **Step 4:** Rerun, then `make test` and `make lint`. Expected: PASS.
- [ ] **Step 5: Commit.** `feat(search): give photo uploads their own deadline and size cap`

### Task 7: Contract, frontend domain, repository and use case

**Files:**
- Regenerate: `openapi.json`, `frontend/src/adapters/outbound/api/generated/*` (`make generate`)
- Create: `frontend/src/domain/movie-photo.ts`
- Modify:
  - `frontend/src/domain/movie-search.ts`: `query?: string`
  - `frontend/src/application/ports/movie-search-repository.ts`
  - `frontend/src/application/use-cases/search-movies.ts`
  - `frontend/src/adapters/outbound/api/movie-search-mappers.ts`
  - `frontend/src/adapters/outbound/api/movie-search-repository.ts`
  - `frontend/src/test-utils/fakes/movie-search.ts`
- Test: `movie-search-mappers.test.ts`, `movie-search-repository.test.ts`, and a use-case test next to the existing ones

**Interfaces:**
- Produces:
  - `MAX_PHOTO_BYTES = 15 * 1024 * 1024` in `domain/movie-photo.ts`
  - `MovieSearchRepository.searchPhoto(image: Blob, signal: AbortSignal): Promise<MovieSearchResult>`
  - `SearchMovies.executePhoto(image: Blob, signal: AbortSignal): Promise<MovieSearchResult>`. It throws `InvalidQuery` for `size === 0` or `size > MAX_PHOTO_BYTES` without calling the repository.
  - `DeferredMovieRepository` records photo calls in `photoCalls: { image: Blob; signal; resolve; reject }[]`

- [ ] **Step 1: Write the failing tests.**
  - The mapper accepts a body without `query` and returns `query: undefined`. It still rejects a `query` that isn't normalized.
  - The repository's `searchPhoto`:
    - calls `fetch('/api/v1/movies/search', { method: 'POST', body: FormData, credentials: 'same-origin', signal })`
    - puts the blob under form key `image`
    - sets no manual `Content-Type`
    - uses a 110 000 ms deadline (fake timers: 109 999 ms → still pending, 110 000 → `SearchFailed`)
    - invalidates the session on a non-abort failure
  - `executePhoto` rejects empty and `MAX_PHOTO_BYTES + 1` blobs and passes a blob of exactly `MAX_PHOTO_BYTES`.
- [ ] **Step 2:** Run `npm --prefix frontend test -- movie-search`. Expected: FAIL.
- [ ] **Step 3:** Run `make generate`, then implement. Add `PHOTO_SEARCH_DEADLINE_MS = 110_000` next to the existing constants.
- [ ] **Step 4:** Run `npm --prefix frontend test -- --runInBand` and `make lint`. Expected: PASS.
- [ ] **Step 5: Commit.** `feat(web): send photo searches as multipart requests`

### Task 8: Movies pane state for an attachment (`useSearchMovies`)

**Files:**
- Modify: `frontend/src/adapters/inbound/ui/useSearchMovies.ts`
- Test: `frontend/src/adapters/inbound/ui/useSearchMovies.test.tsx`

**Interfaces:**
- Consumes: `SearchMovies.executePhoto`, `MAX_PHOTO_BYTES`.
- Produces:
  - `MovieAttachment { readonly id: number; readonly image: Blob }`
  - `MovieSearchState` adds `attachment: MovieAttachment | null` and `submittedAttachmentId: number | null`
  - The hook adds `attach(image: Blob): void` and `removeAttachment(): void`
  - `resultSetKey` helper: `submittedAttachmentId !== null ? 'photo:' + id : submittedQuery`

**Rules:**
- **`attach`:**
  - Ignores blobs over `MAX_PHOTO_BYTES`.
  - Otherwise sets a new attachment with an incrementing id and clears the draft.
  - It does not abort or bump the generation, and it does not change `phase` or `movies`.
- **`setDraft('')`:** resets only when there is no attachment.
- **`removeAttachment`:** clears the attachment. If the draft is empty, it calls `reset()` (cancel in flight, back to `initial`). Otherwise it keeps the results.
- **`submit`:**
  - With an attachment, it runs `executePhoto`, sets `submittedAttachmentId`, and ignores the draft.
  - Without one, it runs today's text path.
- **Duplicate guard:** keyed by `'photo:' + id` or by the normalized query.

- [ ] **Step 1: Write the failing tests**, using `DeferredMovieRepository`.
  - `attach clears draft and does not search`: after `setDraft('x')` then `attach(blob)` → `draft === ''`, `attachment.id === 1`, 0 calls.
  - `oversized attach is ignored`: `attach(new Blob([new Uint8Array(MAX_PHOTO_BYTES + 1)]))` → attachment stays null and the draft is kept. A blob of exactly `MAX_PHOTO_BYTES` attaches.
  - `submit with attachment and text sends only the photo`: one photo call, no text call.
  - `attach during loading does not cancel`:
    - A photo search is pending, then `attach(blob2)`.
    - The first call's signal is not aborted.
    - Resolving it shows its movies with `phase === 'results'`, and `attachment.id === 2`.
    - The duplicate guard lets id 2 submit, and its later result replaces the first.
  - `removeAttachment with empty draft resets`: after photo results, `removeAttachment()` → `phase === 'initial'`, `movies` empty, and a pending call's signal is aborted.
  - `removeAttachment with text keeps results`.
  - `clearing text keeps the chip`: with an attachment, `setDraft('a')` then `setDraft('')` → the attachment is kept and the phase is unchanged.
  - `plain search after chip removed`: text submit goes to `search`, not `searchPhoto`.
- [ ] **Step 2:** Run `npm --prefix frontend test -- useSearchMovies`. Expected: FAIL.
- [ ] **Step 3:** Implement per the rules.
- [ ] **Step 4:** Rerun, then run the full frontend tests. Expected: PASS.
- [ ] **Step 5: Commit.** `feat(web): hold a photo attachment in movie search state`

### Task 9: Picker, chip and keyboard removal in `SearchMoviesScreen`

**Files:**
- Modify: `frontend/package.json` (`npx expo install expo-image-picker`), `frontend/src/adapters/inbound/ui/SearchMoviesScreen.tsx`
- Test: `frontend/src/adapters/inbound/ui/SearchMoviesScreen.test.tsx` (mock `expo-image-picker` with `jest.mock`)

**Interfaces:**
- Consumes: `attach`, `removeAttachment`, `attachment`, `submittedAttachmentId` (Task 8).
- Produces the UI only.

**Rules:**
- The examples row shows "Example searches:" with **Attach image** right-aligned: a `Pressable` with `accessibilityRole="button"` and `accessibilityLabel="Attach image"`, plus an icon drawn with Views. Under it are the three example lines from Global Constraints. All of it shows only when `phase` is `initial` or `loading`.
- Pressing **Attach image** calls `ImagePicker.launchImageLibraryAsync({ mediaTypes: ['images'], allowsMultipleSelection: false })`.
  - If the result is not cancelled and `assets[0].file` exists, call `attach(assets[0].file)`.
  - Then focus the input.
- The chip is a non-focusable `View` with `accessibilityLabel="Attached image"`. It shows the text "Attached image" and an icon, and sits before the `TextInput` inside `styles.field`. It renders only when `attachment` is set.
- Track the selection with `onSelectionChange`. In `onKeyPress`:
  - `Backspace` with selection `{start: 0, end: 0}` → `removeAttachment()`
  - `Delete` with an empty draft → `removeAttachment()`
- The duplicate spinner shows when busy and the current key (attachment or trimmed draft) equals the submitted key.
- `MovieSearchResults` gets `resultSetKey={resultSetKey(state)}`.

- [ ] **Step 1: Write the failing tests.** Update the existing first test: it currently asserts the absence of "Attach photo" and "movie list note", so change it to assert that the three example lines and **Attach image** are present.
  - `attach image picks one image and shows chip`:
    - The mock resolves `{ canceled: false, assets: [{ file: new File([jpeg], 'a.jpg') }] }`.
    - The picker was called with `{ mediaTypes: ['images'], allowsMultipleSelection: false }`.
    - The "Attached image" label is present, and the input value is `''`.
  - `cancelled pick changes nothing`.
  - `backspace at start removes chip; backspace mid-text does not`.
  - `delete removes chip only when empty`.
  - `attach control hidden with results and returns after removing chip with empty composer`.
  - `submit with chip calls searchPhoto`.
- [ ] **Step 2:** Run `npm --prefix frontend test -- SearchMoviesScreen`. Expected: FAIL.
- [ ] **Step 3:** Implement per the rules. Then confirm that `asset.file` is a `File` on the web in the installed `expo-image-picker` types (`ImagePickerAsset.file`). If the field is named differently, use the installed name and note it in the commit message.
- [ ] **Step 4:** Run the full frontend tests, `make lint`, and `npm --prefix frontend run export:web`. Expected: PASS and a successful export.
- [ ] **Step 5: Manual check (record the result in the commit body).** Run `make dev` and open the Movies tab on a phone browser. Attach a photo and confirm the platform picker offers camera, library and files. Then confirm the soft-keyboard Backspace in an empty composer removes the chip.
- [ ] **Step 6: Commit.** `feat(web): attach a photo to movie search`

### Task 10: End-to-end photo search

**Files:**
- Modify: `e2e/support/tmdb-server.ts`, `e2e/support/movies.ts`
- Create: `e2e/tests/search-movie-photo.spec.ts`

**Interfaces:**
- Fixture `/__counts` adds `llmLastModel: string | null` and `llmLastImageMediaTypes: string[]`. The media types are parsed from `image_url.url` data-URL prefixes in the last user message, and the bytes are never stored.
- `controlMovies(request, scenarios, llm)` is unchanged. A photo reply uses `llm.titles`.
- Helper `attachPhoto(page, file: string | { name; mimeType; buffer })`:
  1. `page.waitForEvent('filechooser')`
  2. click **Attach image**
  3. `chooser.setFiles(file)`

- [ ] **Step 1: Write the specs.**
  - `photo shows validated rows with actions`:
    - Script LLM titles `["The Little Mermaid", "The Incredibles", "The Jungle Book"]` and movie scenarios for each.
    - Attach `docs/samples/input/search-photo-6-dvd-public.jpg`, press Enter, and wait for the POST response.
    - Expect status 200 and three rows, each with **Add +** and **Seen?**.
    - Counts: `llmTotal === 1`, `llmLastModel === 'fixture-photo-model'`, `llmLastImageMediaTypes` equals `['image/jpeg']`.
  - `photo wins over typed text`: attach, type "Whiplash", press Enter → one POST and no GET with `query=Whiplash`.
  - `oversized photo is not attached`: `setFiles({ name: 'big.jpg', mimeType: 'image/jpeg', buffer: Buffer.alloc(15 * 1024 * 1024 + 1, 0xff) })` → no "Attached image", and `llmTotal === 0`.
  - `removing the chip returns to plain search`: attach, focus input, press Backspace → the chip is gone. Type a title and press Enter → GET request.
  - `photo results survive tab switch`: switch to Cast & Crew and back → the chip and rows are still shown.
- [ ] **Step 2:** Run `npm --prefix e2e run typecheck`, then `make test-e2e`. Expected: the new specs pass, and the existing note, typed, tabs and cache specs still pass.
- [ ] **Step 3: Commit.** `test(e2e): cover photo movie search`

### Task 11: Architecture documentation and full verification

**Files:**
- Modify: `docs/architecture/search-movies.md`

- [ ] **Step 1: Add a "Photos" section** after "Pasted notes" covering:
  - the request path
  - `SearchMovieExtract`
  - formats and detection
  - the 15 MB caps (frontend, route, boundary, Caddy)
  - the deadlines: 60 s upload, 45 s search, 110 s frontend
  - the photo agent: model variable, instructions source, 30 s timeout
  - the telemetry attributes
  - `no-store`
  - the absent `query`

  Then:
  - Add the photo deadline rows to the deadlines table.
  - Rename `SearchMovieNote` references.
  - Add module rows for `domain/movie_photo.py` and `search_movie_extract.py`.
  - Add `search-movie-photo.spec.ts` to the browser coverage list.
- [ ] **Step 2: Run the full verification.** `make test`, `make lint`, `make generate` (the diff must be empty), `npm --prefix frontend run export:web`, `npm --prefix e2e run typecheck`, `make test-integration`, `make test-e2e`. Expected: all pass, and there are no uncommitted generated changes.
- [ ] **Step 3: Commit.** `docs: describe photo movie search`
