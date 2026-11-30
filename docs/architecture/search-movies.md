# Movie title search

Search's Movies tab submits a single title with Enter/Return or its search icon. Typing and ordinary paste update the draft only; composition cannot submit. Both searches accept 1–200 Unicode code points after trimming, preserving internal spaces, case, punctuation, and accents.

`SearchScreen` retains two mounted panes on the existing `/` route. Tab/sidebar visits retain the selected tab and independent drafts, submitted queries, results, and phases. Pending searches can finish while hidden. Inactive panes leave keyboard/accessibility navigation and clear People selection/focus restoration. Reload starts fresh on Cast & Crew. There is no search state persistence or additional result cache.

## Request path

`SearchMoviesScreen` → `useSearchMovies` → frontend `SearchMovies` → `HttpMovieSearchRepository` → `GET /api/v1/movies/search?query=…` → backend `SearchMovies` → `TMDBMovieCatalog` → `/3/search/movie`.

The frontend repository shares the existing guest session adapter with People and Following. Its eight-second deadline includes bootstrap, request, and JSON parsing. Cancelling one bootstrap waiter leaves other callers usable. Generations discard late responses after replacement, clear, or unmount; tab/sidebar departure does not abort requests.

The API resolves the guest and validates the query before dispatch. The backend use case admits/charges exactly once through the existing `UsageAdmissionService`, fetches one first page, and selects the first seven valid records in provider order, including duplicate IDs. It then offers that selection to the best-effort `MoviesWriter`, which upserts it into `movies` in the background without delaying or failing search; see [asynchronous movie persistence](search-movies-async-persistence.md). Search never creates or updates person or credit rows; asynchronous usage persistence continues.

The TMDB adapter shares the configured HTTP client, requests only `query`, uses a five-second provider deadline and 1 MiB decompressed response cap, and makes no retries, details requests, or later-page requests. The outer HTTP deadline is seven seconds. Required IDs are strict positive safe integers; title must be nonblank. Missing/malformed date, poster, or overview becomes null, without disqualifying a result. Only exact real `YYYY-MM-DD` dates produce a year. Poster URLs use `https://image.tmdb.org/t/p/w92/` with one joining slash. Complete trimmed overviews remain in the response; rows collapse whitespace and clip the secondary line in layout. Long titles wrap. Posters reserve 46×69 pixels and fall back to a neutral surface.

Every successful API response, including empty results, uses the existing configurable `Cache-Control: private, max-age` lifetime (default 300 seconds), with no cookie Vary or Set-Cookie. Every search-operation failure is an empty `500` with `no-store`. UI errors and empty results are silently blank. Browser HTTP cache hits require no provider allowance. People/movie routes and browser cache entries are independent.

## Shared controls and boundaries

People search, movie search, and filmography hydration share global/guest/IP request, daily, and total allowances. Stored keys retain the legacy names `people_request` and `people_provider`; these are shared provider budgets. F004 added no new budgets; movie persistence later added migration `0011`, the `movie_writer` pool, and `MoviesWriter`. Hydration retains its separate dispatch scheduler; movie search calls its catalog directly. Admitted provider errors and cancellations retain their charges.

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

Run `make test`, `make lint`, `make generate`, `npm --prefix frontend run export:web`, `npm --prefix e2e run typecheck`, and `make test-integration`. Browser coverage is in `search-movies.spec.ts`, `search-tabs.spec.ts`, and `cache.spec.ts`, alongside People/following/navigation regressions. `make test-cache-expiry` uses the existing opt-in ten-second lifetime and a real twelve-second expiry wait. Fixtures and disposable Postgres require no live provider access. Movie fixture scenarios/counters are independent of People and filmography controls, including identical query strings.
