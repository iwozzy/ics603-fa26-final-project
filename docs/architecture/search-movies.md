# Movie title search

Search's Movies tab submits a single title with Enter/Return or its search icon. Typing and ordinary paste update the draft only; composition cannot submit. Queries are trimmed and keep internal spaces, case, punctuation, and accents. Movie queries accept 1–2,000 Unicode code points; People keeps 1–200. A movie query longer than 30 code points is a pasted note (see [Pasted notes](#pasted-notes)); everything shorter is a typed title.

`SearchScreen` retains two mounted panes on the existing `/` route. Tab/sidebar visits retain the selected tab and independent drafts, submitted queries, results, and phases. Pending searches can finish while hidden. Inactive panes leave keyboard/accessibility navigation and clear People selection/focus restoration. Reload starts fresh on Cast & Crew. There is no search state persistence or additional result cache.

## Request path

`SearchMoviesScreen` → `useSearchMovies` → frontend `SearchMovies` → `HttpMovieSearchRepository` → `GET /api/v1/movies/search?query=…` → backend `SearchMovies` → `TMDBMovieCatalog` → `/3/search/movie`.

The frontend repository shares the existing guest session adapter with People and Following. Its eight-second deadline includes bootstrap, request, and JSON parsing. Cancelling one bootstrap waiter leaves other callers usable. Generations discard late responses after replacement, clear, or unmount; tab/sidebar departure does not abort requests.

The API resolves the guest and validates the query before dispatch. The backend use case runs its one first-page request through the shared TMDB gate (see [Shared controls and boundaries](#shared-controls-and-boundaries)), which admits and charges exactly once through the existing `UsageAdmissionService` when the request starts. It selects the first seven valid records in provider order, including duplicate IDs. It then offers that selection to the best-effort `MoviesWriter`, which upserts it into `movies` in the background without delaying or failing search; see [asynchronous movie persistence](search-movies-async-persistence.md). Search never creates or updates person or credit rows; asynchronous usage persistence continues.

The paths below describe typed titles.

The TMDB adapter shares the configured HTTP client, requests only `query`, uses a five-second provider deadline and 1 MiB decompressed response cap, and makes no retries, details requests, or later-page requests. The outer HTTP deadline is seven seconds. Required IDs are strict positive safe integers; title must be nonblank. Missing/malformed date, poster, or overview becomes null, without disqualifying a result. Only exact real `YYYY-MM-DD` dates produce a year. Poster URLs use `https://image.tmdb.org/t/p/w92/` with one joining slash. Complete trimmed overviews remain in the response; rows collapse whitespace and clip the secondary line in layout. Long titles wrap. Posters reserve 46×69 pixels and fall back to a neutral surface.

Every successful API response, including empty results, uses the existing configurable `Cache-Control: private, max-age` lifetime (default 300 seconds), with no cookie Vary or Set-Cookie. Every search-operation failure is an empty `500` with `no-store`. UI errors and empty results are silently blank. Browser HTTP cache hits require no provider allowance. People/movie routes and browser cache entries are independent.

## Pasted notes

F007 lets a user paste a movie-tracking note into the same single-line composer. Browsers flatten pasted line breaks, so the backend receives the note on one line.

`domain/search.py` `is_note_query` (`len > 30` code points after trimming) is the single routing rule. The router applies it after validation and guest resolution and sends notes to `SearchMovieNote` and typed titles to the unchanged `SearchMovies`. `frontend/src/domain/search.ts` `isNoteQuery` mirrors the rule to choose the client deadline. Titles longer than 30 code points are therefore treated as notes, not searched directly.

`SearchMovieNote` admits and charges the `llm_provider` budgets once, then calls the `MovieTitleExtractor` port. Any non-cancellation extraction failure becomes `SearchFailed("provider")`, and the charge is kept. It strips titles and drops blank ones, keeping duplicates in model order. The first 20 become `extracted_titles`.

Refinement 1 validates the first seven titles against TMDB:

1. Each of the first seven titles passes `normalize_movie_query`; a title it rejects drops out without a TMDB call.
2. The searches run concurrently, each through the shared TMDB gate, which charges `people_provider` when the search starts. Title eight onward is never searched (no backfill).
3. The whole title phase is bounded at 10 s. Searches still waiting at the gate or in flight are then cancelled and drop out.
4. A title also drops out when its search fails, admission rejects it (quota), the gate refuses it during shutdown, or its page is empty. A dropped title never fails the request; only an LLM-side failure does.
5. `assemble_note_movies` (`domain/movie_note.py`) keeps the top result of each remaining page in title order and removes repeated `(provider, provider_id)` pairs, keeping the first.
6. Those rows (at most seven) are offered to `MoviesWriter` as one batch, only if non-empty. The rest of each page is not saved.

Cancelling the request, or the outer deadline, cancels every outstanding title search and enqueues nothing. The result is `SearchMovieNoteResult(query, movies, extracted_titles)`. The router maps it into the shared `SearchMoviesResponse`: `movies` are ordinary catalog rows with non-null `provider`/`provider_id`, so the frontend renders them with the standard **Add +** / **Seen?** actions. The optional `extracted_titles` field (at most 20 non-blank strings) is present on note responses, even when empty, and absent on typed responses (`response_model_exclude_unset`). The frontend accepts it but does not use it yet. `WatchlistMovieResponse` keeps strict catalog identity.

`PydanticAIMovieTitleExtractor` builds one Pydantic AI agent at startup:

- `OpenAIChatModel` over an OpenAI-compatible gateway: `LUMIERE_AI_LLM_MODEL` must be `openai-chat:<model-id>`; also `LUMIERE_AI_GATEWAY_BASE_URL` and `LUMIERE_AI_GATEWAY_API_KEY`.
- Hardcoded instructions and `PromptedOutput(list[str])`.
- An explicit profile that disables provider JSON modes.
- `retries=0`, SDK `max_retries=0`, and `request_timeout=20`, which leaves the 10 s title phase inside the 35 s outer deadline.

With runtime telemetry enabled and an exporter configured, `movies.search_note`
contains Pydantic AI's native agent-run span and its model-request child spans.
They record model identity, latency, and usage without note text, extracted titles,
binary content, serialized model-request parameters, or exception messages and
stack traces. Disabling telemetry or failing instrumentation initialization clears
the native agent instrumentation default. Evals use a separate configuration.

The container closes its client on shutdown. The app never imports `evals/`;
runtime and evaluation telemetry are configured independently.

Deadlines and size limits:

| Limit | Value |
| --- | --- |
| LLM request timeout | 20 s |
| TMDB title phase for note searches | 10 s |
| Outer HTTP deadline (`FailureBoundary`) for note searches | 35 s, judged on the `query` value FastAPI binds (the last one) |
| Outer HTTP deadline for every other request | 7 s |
| Frontend deadline for note queries | 40 s (8 s for typed titles) |
| Request-head limits | uvicorn `--h11-max-incomplete-event-size 65536` and Caddy `servers { max_header_size 64KB }`, for 2,000-code-point notes that percent-encode to ~24 KB. Without them, uvicorn returns a plain `400` above 16 KiB and Caddy returns `431` above ~20 KB. |

LLM failures, timeouts, malformed model output, and `llm_provider` quota rejection return the same empty `500` with `no-store` as typed search. An empty extraction returns `200` with `movies: []` and `extracted_titles: []`. When every title drops out the response is `200` with `movies: []` and the extracted titles. A note result where any title dropped out for a transient reason (provider failure, quota, gate refusal, or the phase deadline) is sent with `Cache-Control: no-store`, so a retry after TMDB recovers is not served from the browser cache. Empty pages and invalid titles are deterministic misses and stay cacheable.

One note search charges 1 `llm_provider` unit and up to 7 `people_provider` units, and up to 8 units of the guest's per-minute request limit. Small guest caps produce fewer rows rather than errors.

## Shared controls and boundaries

People search, movie search, and filmography hydration share global/guest/IP request, daily, and total allowances. Stored keys retain the legacy names `people_request` and `people_provider`; these are shared provider budgets. Pasted-note searches pass the same per-minute `people_request` limit but charge separate `llm_provider` daily and total budgets (`LUMIERE_{GLOBAL,SESSION,IP}_LLM_PROVIDER_{DAILY,TOTAL}`), so exhausting either provider budget never blocks the other. The existing counter flush function needed no migration. F004 added no new budgets; movie persistence later added migration `0011`, the `movie_writer` pool, and `MoviesWriter`. Admitted provider errors and cancellations retain their charges.

Every TMDB request passes one shared gate: `ProviderDispatch` (`application/provider_dispatch.py`), behind the `ProviderGate` port. This covers typed People search, typed Movie search, note title searches and filmography hydration, across all guests and background work. The single instance is built in `bootstrap.py`:

- At most 10 request starts per rolling second and 10 in flight.
- One strict first-come line with no priorities. An `asyncio.Lock` is held while the head of the line waits.
- Quota is checked and charged (`people_provider`) only at start, in the same event-loop turn as the provider call. A caller cancelled while waiting is never charged.
- Any TMDB `429` (movie search, people search, filmography) is reported through the provider-neutral `ProviderThrottled` signal (`SearchThrottled`, `HydrationThrottled`). It pauses every start for at least 60 s, or `Retry-After` if longer. Typed searches that arrive during a cooldown fail at their 7 s deadline without a charge; note searches lose their rows to the 10 s title phase.
- On shutdown the hydrator's `stop_at` refuses new starts with `ProviderGateClosed`. For a note title this is a drop-out, not request cancellation.
- `test_tmdb_use_cases_depend_on_the_gate` requires every use case that takes a TMDB catalog port to also take the gate.

Core domain/application modules have no React, HTTP, provider DTO, SQLAlchemy, or generated-contract imports. The inert OpenAPI exporter generates the committed contract and private TypeScript/Zod transport definitions. `movie-search-mappers.ts` maps them into app-owned camelCase types and overrides only query validation to count Unicode code points. Safe `movies.search`, `http.movies.search`, and catalog spans expose only allowlisted counts, categories, and durations.

## Code and verification

| Responsibility | Module |
| --- | --- |
| Transient candidates and query policy | `backend/src/lumiere/domain/movie_search.py`, `domain/search.py` |
| Gated first page, first-seven policy, persistence offer | `backend/src/lumiere/application/use_cases/search_movies.py` |
| Shared TMDB gate | `backend/src/lumiere/application/provider_dispatch.py`, `application/ports/provider_gate.py` |
| Background movie persistence | `backend/src/lumiere/application/movies_writer.py`, `batch_writer.py`, `adapters/outbound/persistence/movies_repository.py` |
| TMDB translation and response limits | `backend/src/lumiere/adapters/outbound/clients/tmdb_movies/` |
| API response and cache policy | `backend/src/lumiere/adapters/inbound/http/routers/v1/movies.py`, `schemas/movies.py` |
| App-owned client path | `frontend/src/application/use-cases/search-movies.ts`, `adapters/outbound/api/movie-search-*.ts` |
| Retained tabs and presentation | `frontend/src/adapters/inbound/ui/SearchScreen.tsx`, `SearchTabs.tsx`, `SearchMoviesScreen.tsx`, `MovieSearchRow.tsx` |
| Note policy, title cleaning, row assembly | `backend/src/lumiere/domain/movie_note.py`, `domain/search.py` |
| Note admission, extraction, title phase, persistence offer | `backend/src/lumiere/application/use_cases/search_movie_note.py`, `application/ports/extraction.py` |
| Pydantic AI title extractor | `backend/src/lumiere/adapters/outbound/clients/llm_titles/` |
| Note deadline | `backend/src/lumiere/adapters/inbound/http/errors.py` (`FailureBoundary`) |

Run `make test`, `make lint`, `make generate`, `npm --prefix frontend run export:web`, `npm --prefix e2e run typecheck`, and `make test-integration`. Browser coverage is in `search-movies.spec.ts`, `search-movie-note.spec.ts`, `search-tabs.spec.ts`, and `cache.spec.ts`, alongside People/following/navigation regressions. `make test-cache-expiry` uses the existing opt-in ten-second lifetime and a real twelve-second expiry wait. Fixtures and disposable Postgres require no live provider access. Movie fixture scenarios/counters are independent of People and filmography controls, including identical query strings. The fixture server also serves an OpenAI-compatible `POST /v1/chat/completions`. By default it replies with the eval dataset's `search-note-1-output.json`; the `llm` control can script a delay, status, or titles, and `/__counts` reports `llmTotal` and `llmLastUserContent`. Per-title movie scenarios (`results`, `empty`, `status`) and `moviesByQuery` let the note test assert the miss, failure and duplicate paths. `compose.test.yaml` sets the session `people_provider` caps to 10 so a seven-title note search fits. No test calls a live LLM.
