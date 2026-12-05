# F007: Movie title text extraction in movie search

Date: 2026-12-04

Status: Approved by the project owner on 2026-12-04. Owner selected approach B and kept the single-line composer without paste handling. Calls marked "design call" were made during design and are open to correction.

## Intent

Let a user paste a movie-tracking note (for example [search-note-1.md](../../samples/input/search-note-1.md)) into the Movies search composer and see the movie titles found in it, as in the [output wireframe](../../samples/wireframes/F007-search-movie-title-text-extraction-output.png).

This is a stepping stone. The end goal is a quick way for users to add their existing movies to Lumière, first from pasted notes and later from photos or screenshots of a DVD or digital collection. F007 starts moving the search composer toward multimodal input and introduces the first LLM-backed flow. The later steps (verifying titles against the catalog, actions on results, a dedicated endpoint) are planned separately.

The pasted-note search is its own flow, distinct from typed title search, even though in F007 it shares the endpoint and composer. Build it so that it can diverge without disturbing typed search.

## Goals

- A trimmed Movies query longer than 30 Unicode code points is treated as a pasted note: titles are extracted by an LLM and returned as results.
- Up to the first 20 extracted titles appear as standard movie result rows showing only the title and the poster placeholder, with no action buttons.
- Typed title search (≤ 30 code points) behaves exactly as today: TMDB, at most 7 results, asynchronous persistence, existing deadlines and budgets.
- Extraction is async, behind a port with a Pydantic AI adapter, and accounted for under its own `llm_provider` budgets.

## Non-goals

- Verifying extracted titles against TMDB or any catalog; showing years, posters or overviews for them.
- Any action on extracted results (Add, Seen, Watchlist).
- Persisting extracted titles to `movies` or anywhere else.
- A separate endpoint, a multi-line composer, paste normalization (for example converting line breaks to separators), note chips, file or image input, or paste-triggered submission. Submission stays Enter/Return or the search icon.
- Configurable or versioned agent instructions; changing the eval harness.

## Anti-goals

- Changing the number, order or content of typed-search results, or their persistence.
- Sending extracted titles to `MoviesWriter`.
- Leaking note content into telemetry, logs or error responses.
- Calling a live LLM from automated tests.

## Owner decisions

- Reuse `GET /api/v1/movies/search?query=…`. The backend routes a trimmed query longer than 30 code points to extraction instead of TMDB.
- Orchestrate extraction with Pydantic AI using the OpenAI Chat Completions model (`OpenAIChatModel` / `openai-chat:` models). Model from `LUMIERE_AI_LLM_MODEL` (for example `openai-chat:gpt-4.1-nano`); `base_url` from `LUMIERE_AI_GATEWAY_BASE_URL`; `api_key` from `LUMIERE_AI_GATEWAY_API_KEY`.
- Hardcoded agent instructions, exactly:

  ```
  Extract only movie titles from the supplied note.
  Remove commentary and use conventional title spelling. Return one title per
  movie, in first-occurrence order. Do not use catalog lookups or external tools.
  ```

- `output_type=PromptedOutput(list[str])`.
- Truncate extracted titles to the first 20; these are the results.
- Response `movies` entries meaningfully populate only `title`; other properties are null. Loosening the response contract for this is acceptable for now and will be narrowed when the full flow exists.
- Results render as standard result rows with the poster placeholder and without action buttons.
- Extraction requests are charged as `llm_provider`, with their own daily and total limits via six new settings: `LUMIERE_GLOBAL_LLM_PROVIDER_DAILY`, `LUMIERE_SESSION_LLM_PROVIDER_DAILY`, `LUMIERE_IP_LLM_PROVIDER_DAILY`, `LUMIERE_GLOBAL_LLM_PROVIDER_TOTAL`, `LUMIERE_SESSION_LLM_PROVIDER_TOTAL`, `LUMIERE_IP_LLM_PROVIDER_TOTAL`.
- LLM request deadline: `ModelSettings(request_timeout=30)` (Pydantic AI's whole-request deadline, covering transport retries).
- Frontend deadline for note searches: 40 seconds.
- Extracted results are not persisted as movies.
- Approach B (below).
- The composer stays a single-line field with no paste handling. Browsers drop or flatten line breaks on paste, so the model receives the note on one line; this is accepted for F007. Notes without list markers may extract less reliably, and the multi-line eval datasets do not measure this input. Pasted notes will later appear as chips in a single-line composer; editing a pasted note is not anticipated.

## Approaches

**A. Branch inside the existing `SearchMovies` use case — not selected.** Inject the extractor into `SearchMovies` and branch on query length. Smallest diff, but one class would carry two admission budgets, two deadlines, two result caps and a persistence exception, and every later note-flow step would deepen the tangle and touch typed search again.

**B. Separate `SearchMovieNote` use case, dispatched by the router — selected.** A domain rule decides whether a query is a note; the router sends notes to a new use case and everything else to the unchanged `SearchMovies`. Both return the same domain result type and response schema. Typed search stays essentially untouched, and moving the note flow to its own endpoint later only moves the dispatch.

A separate endpoint now was ruled out by the owner in favor of reusing the existing one.

## Design

### Query policy (domain)

- Movie queries keep trimming and the 1-code-point minimum; their maximum rises from 200 to 2,000 code points for both movie flows. The sample note is ~1,470 characters.
- URL size (design call): a 2,000-code-point note can percent-encode to ~24 KB when non-ASCII (an em dash is 9 bytes; some characters 12), over h11's default 16 KiB request-head limit, which would produce uvicorn's own plain-text `400` outside the empty-`500` contract. Raise it by adding `--h11-max-incomplete-event-size 65536` to the uvicorn `CMD` in `backend/Dockerfile`. Caddy's default header limit (Go's 1 MB) already suffices. Cover with an API test using a 2,000-code-point non-ASCII note.
- New `is_note_query(query) -> bool`: true when the normalized query is longer than 30 code points. This single threshold decides routing on the backend and the deadline on the frontend; the frontend mirrors it in `domain/search.ts` (counting code points, as `normalizeQuery` already does).
- Consequence, accepted for this stepping stone: typed titles longer than 30 code points (for example *The Assassination of Jesse James by the Coward Robert Ford*) no longer reach TMDB and come back as a single unverified title row.

People search keeps its 200 limit. `normalize_query` is shared today (`domain/search.py`, re-exported by `domain/people.py`, and `frontend/src/domain/search.ts` used by both mappers and hooks), so give movie search its own 2,000 limit without changing People's validation, response schema or contract.

### Backend flow

```
GET /api/v1/movies/search?query=…
  router: normalize → resolve guest → is_note_query?
    no  → SearchMovies.execute       (unchanged: people_provider charge, TMDB, first 7, MoviesWriter)
    yes → SearchMovieNote.execute    (llm_provider charge, extractor, first 20, no persistence)
  → SearchMoviesResult | SearchMovieNoteResult → SearchMoviesResponse (same Cache-Control policy)
```

**`SearchMovieNote` (application use case).** Dependencies: `MovieTitleExtractor` port, `UsageAdmission`, `Clock`. Steps: admit and charge the `llm_provider` budgets once; call `extractor.extract_titles(note)`; on any non-cancellation failure raise `SearchFailed("provider")` (cancellation propagates, charge retained as with TMDB); clean the list (strip each title, drop blanks); take the first 20; return a new domain result, for example `SearchMovieNoteResult(query, titles: tuple[ExtractedMovieTitle, ...])`, where `ExtractedMovieTitle` holds only `title`. Design call: keep `MovieSearchCandidate` unchanged (non-null provider identity) so `MoviesWriter`, watchlist and persistence code never see an identity-less movie; the router maps both result types into the one shared response schema. Duplicates are kept in model order, mirroring typed search's no-dedupe policy (builder's call to revisit if the model repeats titles noticeably). No call to `MoviesPersistenceQueue`.

**`MovieTitleExtractor` (port, `application/ports/`).** `async def extract_titles(self, note: str) -> list[str]` (or tuple). Framework-free.

**`PydanticAIMovieTitleExtractor` (adapter, `adapters/outbound/clients/llm/` or similar).** Builds one `Agent` at startup:

- `OpenAIChatModel(model_id, provider=OpenAIProvider(openai_client=AsyncOpenAI(base_url=…, api_key=…, max_retries=0)))`, where `model_id` is `LUMIERE_AI_LLM_MODEL` with the required `openai-chat:` prefix removed (reject other prefixes at startup, as the eval factory does).
- `output_type=PromptedOutput(list[str])`, the hardcoded instructions, `retries=0`, `model_settings=ModelSettings(request_timeout=30)`.
- An explicit `OpenAIModelProfile(supports_json_object_output=False, supports_json_schema_output=False)` as in `evals/movie_title_text_extraction.py`, so prompted output does not silently switch to provider JSON modes.
- `extract_titles` runs `await agent.run(note)` and returns `result.output`. Output validation failures, timeouts (`ModelRequestTimeout` or equivalent) and HTTP errors surface as exceptions the use case sanitizes.

Rebuild this in the app; the app must not import `evals/`. The eval-only gateway cost capture is not needed. The adapter owns its `AsyncOpenAI` client; construct it in bootstrap and close it on application shutdown alongside the other clients.

**Router.** Dispatches as above. Same `Cache-Control: private, max-age=<configured>` on success, same empty `500` with `no-store` on failure. Quota exhaustion behaves as it does for typed search today.

**Outer HTTP deadline.** `ErrorBoundary`-style middleware in `adapters/inbound/http/errors.py` applies a fixed 7-second deadline to every request. Note searches need 35 seconds (30 s LLM + headroom for guest resolution and admission). Typed searches and all other routes keep 7 seconds. How the middleware picks the deadline (inspecting path and query length, or a per-route mechanism) is the builder's call; it must apply the same `is_note_query` rule.

### Usage accounting

- `UsagePolicy` gains `global_llm_provider_daily`, `session_llm_provider_daily`, `ip_llm_provider_daily`, `global_llm_provider_total`, `session_llm_provider_total`, `ip_llm_provider_total`; `Settings` gains the matching required positive `LUMIERE_*_LLM_PROVIDER_*` fields, wired like the existing provider caps.
- Admission takes which provider budget to charge. Typed movie search, People search and filmography hydration keep charging `people_provider`; `SearchMovieNote` charges `llm_provider` daily and total for global/guest/IP. Both still pass the shared per-minute `people_request` limit.
- `PostgresUsageRepository.load_counts` and `flush_charges` accept both `people_provider` and `llm_provider`. The `lumiere_flush_charges` database function is already feature-agnostic; no migration is expected (builder to confirm against migration `0004`'s admission function if it is still in use).

### Configuration and dependencies

- New settings: `LUMIERE_AI_LLM_MODEL`, `LUMIERE_AI_GATEWAY_BASE_URL`, `LUMIERE_AI_GATEWAY_API_KEY` (secret, `SecretStr`), plus the six cap settings. Add placeholders to `.env.example`, required entries to `compose.yaml`, and synthetic values to `compose.test.yaml` (`compose.release.yaml` only overrides images and needs no change).
- Move `pydantic-ai-slim[openai]` from the `evals` group into runtime `dependencies` (the backend image must include it). Keep `pydantic-evals` in `evals`.
- Add `pydantic_ai` and `openai` to the import-linter "Framework-free core" forbidden list.

### API contract

`SearchMoviesResponse` / `MovieSearchCandidateResponse` change:

- `provider`, `provider_id`, `release_date`, `poster_image_url`, `overview`: nullable (`provider` and `provider_id` are newly nullable).
- `movies` max length: 20 (was 7). Typed search still returns at most 7 because the use case enforces it.
- `query` max length: 2,000 code points.

Regenerate `openapi.json` and the frontend's generated TypeScript/Zod definitions. The backend domain types stay strict (see `SearchMovieNoteResult` above); only the HTTP schema is loosened.

### Frontend

- `domain/search.ts`: max 2,000 code points; add `isNoteQuery`.
- `HttpMovieSearchRepository`: deadline 40 s when `isNoteQuery(query)`, else the existing 8 s (still covering bootstrap, request and JSON parsing).
- Mappers and app-owned types (design call): the mapper turns a response row with null `provider_id` into a distinct app type (for example a discriminated union of catalog candidate and extracted title) rather than making `MovieSearchCandidate.providerId` nullable. Watchlist `movieKey`/save code keeps receiving only catalog candidates.
- `MovieSearchResults` / `MovieSearchRow`: extracted-title rows render with the poster placeholder, title only, and no action group. React keys for them must not rely on `providerId` (use index or index+title). Typed results look and behave as today.
- No new loading copy; the existing spinner covers the longer wait.

Sketch:

```text
              Cast & Crew   Movies
                            ------
  [> movies ive seen - the truman show - whiplash — sooo…  (Search)]

  [▢] The Truman Show
  [▢] Whiplash
  [▢] Parasite
  ...up to 20 titles in note order, no buttons
```

### Failure and empty behavior

Same as typed search: extraction failure, LLM timeout, malformed model output, quota exhaustion and outer deadline all yield an empty `500` with `no-store`, and the UI stays silently blank. An empty extraction returns `200` with no movies (blank UI). Admitted extractions that fail keep their charge.

### Observability

The app's telemetry policy forbids request content in spans. Do not enable `logfire.instrument_pydantic_ai()` in the app, because it records prompts (the user's note) and outputs. Add a safe boundary span for the note flow (for example `movies.search_note`) exposing only allowlisted attributes: `selected_count`, `failure_category`, `duration_ms`, and so on. A new allowlisted count (for example extracted-before-truncation) is the builder's call. LLM-specific Logfire tracing with content scrubbing can be a later decision.

### Testing

- Unit: `is_note_query` boundary (30 vs 31 code points, multi-byte characters); `SearchMovieNote` with a fake extractor (truncation to 20, blank cleanup, `llm_provider` charge, failure sanitization, no persistence enqueue); admission charging the right features and caps; config parsing of the new settings; the adapter built with Pydantic AI's `TestModel`/`FunctionModel` to confirm prompted output, instructions and settings.
- API: routing by length; typed search still capped at 7 and still persisting; note response shape with nulls; cache headers; 500 on extractor failure.
- Frontend: deadline selection; rows without `providerId` show placeholder, title and no actions; mapper accepts null IDs.
- E2E: extend the fixture server (or add one) with an OpenAI-compatible `/chat/completions` fixture returning prompted-output JSON for the sample note; point `LUMIERE_AI_GATEWAY_BASE_URL` at it in `compose.test.yaml`. Assert the first rows match the wireframe (The Truman Show, Whiplash, Parasite…), with 20 rows and no action buttons.
- Update `docs/architecture/search-movies.md` (or add a sibling note) to describe the dispatch.

## Left to the builder

- Module names and exact placement of the port, adapter and safe span.
- How the outer-deadline middleware selects 35 s for note searches.
- How admission is parameterized by provider feature (argument, separate method, or policy object), as long as existing callers keep charging `people_provider`.
- Whether to dedupe extracted titles (default: keep model output as-is).
- Fixture-server implementation for the fake LLM gateway.
