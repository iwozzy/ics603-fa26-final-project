# Movie title search

Search's Movies tab submits a single title with Enter/Return or its search icon. Typing and ordinary paste update the draft only; composition cannot submit. Queries are trimmed and keep internal spaces, case, punctuation, and accents. Movie queries accept 1–2,000 Unicode code points; People keeps 1–200. A movie query longer than 30 code points is a pasted note (see [Pasted notes](#pasted-notes)); everything shorter is a typed title.

`SearchScreen` retains two mounted panes on the existing `/` route. Tab/sidebar visits retain the selected tab and independent drafts, submitted queries, results, and phases. Pending searches can finish while hidden. Inactive panes leave keyboard/accessibility navigation and clear People selection/focus restoration. Reload starts fresh on Cast & Crew. There is no search state persistence or additional result cache.

## Request path

`SearchMoviesScreen` → `useSearchMovies` → frontend `SearchMovies` → `HttpMovieSearchRepository` → `GET /api/v1/movies/search?query=…` → backend `SearchMovies` → `TMDBMovieCatalog` → `/3/search/movie`.

The frontend repository shares the existing guest session adapter with People and Following. Its eight-second deadline includes bootstrap, request, and JSON parsing. Cancelling one bootstrap waiter leaves other callers usable. Generations discard late responses after replacement, clear, or unmount; tab/sidebar departure does not abort requests.

The API resolves the guest and validates the query before dispatch. The backend use case admits/charges exactly once through the existing `UsageAdmissionService`, fetches one first page, and selects the first seven valid records in provider order, including duplicate IDs. It then offers that selection to the best-effort `MoviesWriter`, which upserts it into `movies` in the background without delaying or failing search; see [asynchronous movie persistence](search-movies-async-persistence.md). Search never creates or updates person or credit rows; asynchronous usage persistence continues.

The paths below describe typed titles.

The TMDB adapter shares the configured HTTP client, requests only `query`, uses a five-second provider deadline and 1 MiB decompressed response cap, and makes no retries, details requests, or later-page requests. The outer HTTP deadline is seven seconds. Required IDs are strict positive safe integers; title must be nonblank. Missing/malformed date, poster, or overview becomes null, without disqualifying a result. Only exact real `YYYY-MM-DD` dates produce a year. Poster URLs use `https://image.tmdb.org/t/p/w92/` with one joining slash. Complete trimmed overviews remain in the response; rows collapse whitespace and clip the secondary line in layout. Long titles wrap. Posters reserve 46×69 pixels and fall back to a neutral surface.

Every successful API response, including empty results, uses the existing configurable `Cache-Control: private, max-age` lifetime (default 300 seconds), with no cookie Vary or Set-Cookie. Every search-operation failure is an empty `500` with `no-store`. UI errors and empty results are silently blank. Browser HTTP cache hits require no provider allowance. People/movie routes and browser cache entries are independent.

## Pasted notes

F007 lets a user paste a movie-tracking note into the same single-line composer. Browsers flatten pasted line breaks, so the backend receives the note on one line.

`domain/search.py` `is_note_query` (`len > 30` code points after trimming) is the single routing rule. The router applies it after validation and guest resolution and sends notes to `SearchMovieNote` and typed titles to the unchanged `SearchMovies`. `frontend/src/domain/search.ts` `isNoteQuery` mirrors the rule to choose the client deadline. Titles longer than 30 code points therefore return one unverified title row instead of TMDB results.

`SearchMovieNote` admits and charges the `llm_provider` budgets once, then calls the `MovieTitleExtractor` port. Any non-cancellation failure becomes `SearchFailed("provider")`, and the charge is kept. It strips titles and drops blank ones, keeps duplicates in model order, and returns the first 20 as `SearchMovieNoteResult`. These results are never offered to `MoviesWriter` or persisted. The router maps them into the shared `SearchMoviesResponse` with only `title` populated; `provider`, `provider_id`, dates, posters, and overviews are null. `WatchlistMovieResponse` keeps strict catalog identity.

`PydanticAIMovieTitleExtractor` builds one Pydantic AI agent at startup:

- `OpenAIChatModel` over an OpenAI-compatible gateway: `LUMIERE_AI_LLM_MODEL` must be `openai-chat:<model-id>`; also `LUMIERE_AI_GATEWAY_BASE_URL` and `LUMIERE_AI_GATEWAY_API_KEY`.
- Hardcoded instructions and `PromptedOutput(list[str])`.
- An explicit profile that disables provider JSON modes.
- `retries=0`, SDK `max_retries=0`, and `request_timeout=30`.

The container closes its client on shutdown. The app never imports `evals/` and never calls `logfire.instrument_pydantic_ai()`. Prompts carry the user's note, so only the `movies.search_note` span records allowlisted counts and categories.

Deadlines and size limits:

| Limit | Value |
| --- | --- |
| Outer HTTP deadline (`FailureBoundary`) for note searches | 35 s, judged on the `query` value FastAPI binds (the last one) |
| Outer HTTP deadline for every other request | 7 s |
| Frontend deadline for note queries | 40 s (8 s for typed titles) |
| Request-head limits | uvicorn `--h11-max-incomplete-event-size 65536` and Caddy `servers { max_header_size 64KB }`, for 2,000-code-point notes that percent-encode to ~24 KB. Without them, uvicorn returns a plain `400` above 16 KiB and Caddy returns `431` above ~20 KB. |

Failures, timeouts, malformed model output, and quota rejection return the same empty `500` with `no-store` as typed search. An empty extraction returns `200` with no movies.

## Shared controls and boundaries

People search, movie search, and filmography hydration share global/guest/IP request, daily, and total allowances. Stored keys retain the legacy names `people_request` and `people_provider`; these are shared provider budgets. Pasted-note searches pass the same per-minute `people_request` limit but charge separate `llm_provider` daily and total budgets (`LUMIERE_{GLOBAL,SESSION,IP}_LLM_PROVIDER_{DAILY,TOTAL}`), so exhausting either provider budget never blocks the other. The existing counter flush function needed no migration. F004 added no new budgets; movie persistence later added migration `0011`, the `movie_writer` pool, and `MoviesWriter`. Hydration retains its separate dispatch scheduler; movie search calls its catalog directly. Admitted provider errors and cancellations retain their charges.

Core domain/application modules have no React, HTTP, provider DTO, SQLAlchemy, or generated-contract imports. The inert OpenAPI exporter generates the committed contract and private TypeScript/Zod transport definitions. `movie-search-mappers.ts` maps them into app-owned camelCase types and overrides only query validation to count Unicode code points. Safe `movies.search`, `http.movies.search`, and catalog spans expose only allowlisted counts, categories, and durations.

## Code and verification

| Responsibility | Module |
| --- | --- |
| Transient candidates and query policy | `backend/src/lumiere/domain/movie_search.py`, `domain/search.py` |
| Admission, first-seven policy, persistence offer | `backend/src/lumiere/application/use_cases/search_movies.py` |
| Background movie persistence | `backend/src/lumiere/application/movies_writer.py`, `batch_writer.py`, `adapters/outbound/persistence/movies_repository.py` |
| TMDB translation and response limits | `backend/src/lumiere/adapters/outbound/clients/tmdb_movies/` |
| API response and cache policy | `backend/src/lumiere/adapters/inbound/http/routers/v1/movies.py`, `schemas/movies.py` |
| App-owned client path | `frontend/src/application/use-cases/search-movies.ts`, `adapters/outbound/api/movie-search-*.ts` |
| Retained tabs and presentation | `frontend/src/adapters/inbound/ui/SearchScreen.tsx`, `SearchTabs.tsx`, `SearchMoviesScreen.tsx`, `MovieSearchRow.tsx` |
| Note policy and extracted titles | `backend/src/lumiere/domain/movie_note.py`, `domain/search.py` |
| Note admission, extraction, first-twenty policy | `backend/src/lumiere/application/use_cases/search_movie_note.py`, `application/ports/extraction.py` |
| Pydantic AI title extractor | `backend/src/lumiere/adapters/outbound/clients/llm_titles/` |
| Note deadline | `backend/src/lumiere/adapters/inbound/http/errors.py` (`FailureBoundary`) |
| Extracted-title rows without actions | `frontend/src/domain/movie-search.ts` (`isCatalogMovie`), `adapters/inbound/ui/MovieSearchResults.tsx` |

Run `make test`, `make lint`, `make generate`, `npm --prefix frontend run export:web`, `npm --prefix e2e run typecheck`, and `make test-integration`. Browser coverage is in `search-movies.spec.ts`, `search-movie-note.spec.ts`, `search-tabs.spec.ts`, and `cache.spec.ts`, alongside People/following/navigation regressions. `make test-cache-expiry` uses the existing opt-in ten-second lifetime and a real twelve-second expiry wait. Fixtures and disposable Postgres require no live provider access. Movie fixture scenarios/counters are independent of People and filmography controls, including identical query strings. The fixture server also serves an OpenAI-compatible `POST /v1/chat/completions`. By default it replies with the eval dataset's `search-note-1-output.json`; the `llm` control can script a delay, status, or titles, and `/__counts` reports `llmTotal` and `llmLastUserContent`. No test calls a live LLM.
