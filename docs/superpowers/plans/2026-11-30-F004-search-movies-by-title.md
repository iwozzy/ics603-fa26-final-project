# F004 Movie Title Search Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let users explicitly search one movie title and recognize up to seven provider-ordered results in a working Movies tab.

**Architecture:** Add a dedicated movie-search endpoint, use case, provider adapter, frontend controller, and compact result view alongside People search. Reuse the existing guest identity/session services, admission instance, TMDB HTTP client, browser-cache policy, and theme. Keep both search panes mounted within the retained Search route so their state survives navigation without introducing a generic search framework.

**Tech Stack:** Existing Python 3.13+/uv, FastAPI/Pydantic/HTTPX, TypeScript/Expo/React Native web/Expo Router, generated OpenAPI/Zod, pytest/Jest/Playwright, and disposable PostgreSQL for integration verification. No new dependencies.

**Spec:** [Approved F004 design](../specs/2026-11-30-F004-search-movies-by-title-design.md). Read it before execution. The owner's edit removes scroll retention; retain selected tab/drafts/submitted queries/results/phases without adding scroll-position management.

## Global Constraints

- Submit only on Enter/Return or activating the search icon. Typing and ordinary text paste do not dispatch requests. Suppress submission during input-method composition.
- Accept 1–200 Unicode code points after trimming; preserve internal whitespace, punctuation, case, and accents.
- Select up to the first seven valid records from the first page. Preserve the sequence without sorting, deduplicating, or adding filters based on popularity, adult flags, dates, overview, or poster completeness.
- Request `/3/search/movie` once with only `query`; no hidden retries, details calls, or later pages.
- Use `https://image.tmdb.org/t/p/w92/` plus the returned `poster_path`, with one joining slash.
- Strict positive safe-integer provider IDs: `1` through `2**53 - 1`; nullable release year is an integer from 1–9999. Missing optional metadata does not disqualify a movie.
- Every successful response, including empty results, uses the existing configurable `private, max-age` header, default 300 seconds. Every search-operation failure returns empty-body `500` with `Cache-Control: no-store`; UI failures and empty results are silently blank.
- Share the existing UsageAdmissionService instance and legacy `people_request`/`people_provider` counters with People search and hydration; no new budgets, migrations, resources, or workers.
- Provider deadline five seconds; decompressed response cap 1 MiB; outer HTTP deadline seven seconds; frontend deadline eight seconds including bootstrap/request/parsing.
- Keep inactive panes inaccessible and unfocusable; background completions never steal focus. Sidebar/tab visits do not automatically search or reset completed results.
- Omit note/photo guidance, attachment controls, Add/Seen/Watchlist state, details/play actions, movie upserts, and catalog writes. Existing usage persistence continues.
- No result cache outside the browser HTTP cache; no persistence of search UI state across reload. Reload defaults to Cast & Crew.
- Preserve ports-and-adapters boundaries, existing People/Following/Timeline contracts, and content-free telemetry. Do not read or write secrets.

## Review Focus

These failure modes need explicit coverage beyond the happy path; their owning tasks include the tests below.

- A 200-emoji query must pass runtime response validation despite JavaScript UTF-16 length semantics (Task 4).
- Duplicate provider IDs must retain both rows and original order; UI keys must not collapse them (Tasks 2 and 5).
- A pending People follow that finishes while Movies is active must not restore focus into the hidden pane (Task 6).
- Cancelling Movies while a shared guest bootstrap is pending must not abort a concurrent People search (Task 4).
- The fixture server must distinguish an identical People/movie query and preserve the existing People counters/cache tests (Task 7).

## File map and execution order

All paths below are repository-relative. Backend production/test shorthand is explicitly expanded in each task; no files outside the listed directories are implied. Execute Tasks 1–7 in order. Each has its own red/green check and commit. Update the approved spec only if implementation reveals a material conflict, and return that conflict to the owner before changing product behavior.

| Task | Files and responsibility |
| --- | --- |
| 1 | `backend/src/lumiere/domain/search.py`, `movie_search.py`; application ports/use case; fake movie catalog and unit tests: shared query validation and movie-search policy. |
| 2 | `backend/src/lumiere/adapters/outbound/clients/tmdb_movies/`: provider DTOs, mapping, bounded HTTP request; provider-fixture tests. |
| 3 | HTTP movies router/schema, bootstrap/deps/main/errors/observability, inert exporter and affected test constructors, `openapi.json`, generated frontend schemas: working API and runtime wiring. |
| 4 | Frontend movie-search domain/use case/repository/mapper/context/bootstrap, neutral query helper and fakes: typed client path. |
| 5 | `useSearchMovies.ts`, `SearchMoviesScreen.tsx`, `MovieSearchRow.tsx`, `MovieSearchResults.tsx` and focused tests: submission state and presentation. |
| 6 | `SearchScreen.tsx`, `SearchTabs.tsx`, existing People screen/action components, route entry and interaction tests: retained tabs and safe focus behavior. |
| 7 | `e2e/support/tmdb-server.ts`, `e2e/Dockerfile`, movie/browser regression tests, PostgreSQL no-write test, README and architecture documentation: full-path behavior and delivery checks. |

### Task 1: Define transient movie-search types and policy

**Files:** Create `backend/src/lumiere/domain/search.py`, `backend/src/lumiere/domain/movie_search.py`, `backend/src/lumiere/application/use_cases/search_movies.py`, `backend/tests/fakes/movie_search.py`, `backend/tests/unit/application/test_search_movies.py`. Modify `backend/src/lumiere/domain/people.py`, `backend/src/lumiere/application/ports/catalog.py`, `backend/src/lumiere/application/ports/search.py`.

**Interfaces:**

- Move `normalize_query(raw_query: str) -> str` unchanged into `domain/search.py`; re-export it from `domain/people.py` so existing callers remain valid. This is a small shared policy helper, not a shared search framework.
- Frozen `MovieSearchCandidate(provider: CatalogProvider, provider_id: int, title: str, release_year: int | None, poster_image_url: str | None, overview: str | None)` and `SearchMoviesResult(query: str, movies: tuple[MovieSearchCandidate, ...])` in `domain/movie_search.py`. Reuse existing `CatalogProvider` and `MAX_PROVIDER_ID`; do not reuse persisted Timeline movie types.
- Extend catalog ports with `MovieCatalog.search_first_page(query: str) -> tuple[MovieSearchCandidate, ...]` (async); extend search ports with `MoviesSearch.execute(raw_query: str, context: GuestContext) -> SearchMoviesResult` (async).
- `SearchMovies(catalog: MovieCatalog, admission: UsageAdmission, clock: Clock).execute(raw_query: str, context: GuestContext) -> SearchMoviesResult` (async). There is no content-persistence port.
- Fake `FakeMovieCatalog(movies: tuple[MovieSearchCandidate, ...] = (), error: BaseException | None = None)` implements the port, records `queries: list[str]`; `sample_movie(provider_id: int = 122906, *, title: str = 'About Time', release_year: int | None = 2013, poster_image_url: str | None = None, overview: str | None = None)` returns a candidate. Reuse existing `FakeAdmission`/`FakeClock`.

- [ ] **Step 1: Write failing policy tests.** Name them `test_movie_order_limit_and_one_charge`, `test_movie_short_empty_and_duplicate_pages`, `test_invalid_movie_query_never_charges_or_dispatches`, `test_movie_rejection_never_dispatches`, and `test_movie_failure_or_cancellation_retains_charge`. Assert ten candidates become exactly the first seven; zero/three candidates stay unchanged; duplicate identity positions remain; invalid blank/201-emoji input causes zero admissions/calls; admission happens before provider entry; provider errors are sanitized to `SearchFailed('provider')`, while cancellation propagates.

```python
# test_movie_order_limit_and_one_charge, after executing ' About Time '
assert result.query == 'About Time'
assert result.movies == candidates[:7]
assert catalog.queries == ['About Time']
assert admission.admissions == 1
```

- [ ] **Step 2: Run red.** `uv --directory backend run pytest tests/unit/application/test_search_movies.py -q`. Expected: collection/import failure because the movie-search types/use case do not exist.
- [ ] **Step 3: Implement the types, fake, helper extraction, ports, and use case above.** Normalize, admit/charge once, await the catalog, and slice to seven. Catch ordinary provider exceptions without catching `CancelledError`. No repository, queue, catalog writes, or post-provider accounting.
- [ ] **Step 4: Run green.** `uv --directory backend run pytest tests/unit/application/test_search_movies.py tests/unit/application/test_search_people.py tests/unit/domain/test_people.py -q`. Expected: all pass, including unchanged People validation.
- [ ] **Step 5: Commit this task's files.** Message: `feat: define movie title search policy`.

### Task 2: Translate and bound TMDB movie search

**Files:** Create `backend/src/lumiere/adapters/outbound/clients/tmdb_movies/__init__.py`, `dto.py`, `mapper.py`, `client.py` in that package, and `backend/tests/integration/clients/test_tmdb_movies.py`. Read `docs/samples/api/tmdb/v3/search/movie.json` unchanged. Reuse current TMDB `nonblank`/`profile_path` helpers from the People mapper, as filmography already does; no provider-wide refactor is required.

**Interfaces:** Consumes Task 1's candidate/catalog contract. Produces strict provider `Envelope(results: list[object])`, `MovieDTO(id: strict safe positive int, title: StrictStr, release_date: object = None, poster_path: object = None, overview: object = None)`, `map_movie(movie: MovieDTO) -> MovieSearchCandidate | None`, and `TMDBMovieCatalog(client: httpx.AsyncClient, max_bytes: int = 1048576, report: Callable[[int, int], None] | None = None).search_first_page(query: str) -> tuple[MovieSearchCandidate, ...]` (async). The adapter returns all usable first-page records; Task 1 owns the seven-result slice. `report` receives selected/invalid counts and cannot fail the operation.

- [ ] **Step 1: Write failing MockTransport tests.** `test_movie_fixture_order_metadata_and_request` loads the fixture relative to `__file__`, asserts only `GET /3/search/movie` with `{'query': 'About Time'}`, exact ordered first-seven IDs below, full overview retention, 2013/1962 release years, and a null poster retained at index 5. Add `test_movie_required_strict_optional_tolerant`, `test_movie_duplicates_preserve_sequence`, `test_movie_invalid_envelope_is_failure`, `test_movie_empty_or_all_invalid_is_success`, `test_movie_failures_are_single_attempt`, and `test_movie_reporter_failure_is_nonfatal`.

```python
assert [m.provider_id for m in movies[:7]] == [122906, 593954, 22494, 1839678, 763957, 1360882, 1624269]
assert movies[0].poster_image_url == 'https://image.tmdb.org/t/p/w92/ls6zswrOZVhCXQBh96DlbnLBajM.jpg'
assert movies[5].poster_image_url is None
```

Strict cases include booleans, strings, zero/negative/fractional/unsafe IDs and missing/nonstring/blank titles. Optional cases include missing/wrong-type fields; valid leap dates versus `2023-02-29`, compact dates, blank dates, and impossible months; safe/unsafe/blank image paths; blank overviews; future dates; extra fields. Put invalid records before seven valid records to prove the application still fills seven slots in provider order. Preserve duplicate IDs, even conflicting display summaries, as separate candidates. Test malformed JSON, non-object/list envelopes, `429`/`5xx`, transport errors, a delayed stream beyond the five-second deadline, and a decompressed body over the configured cap; assert no retry or second page.

- [ ] **Step 2: Run red.** `uv --directory backend run pytest tests/integration/clients/test_tmdb_movies.py -q`. Expected: missing adapter import.
- [ ] **Step 3: Implement the adapter interfaces above.** Follow the People streaming-client pattern: strict envelope/required fields, tolerant optional mapping, per-record validation, fixed image base, exact calendar-date parsing, bounded body and timeout, sanitized errors, and nonfatal reporting. Do not filter on adult flags, date presence, or completeness.
- [ ] **Step 4: Run green.** `uv --directory backend run pytest tests/integration/clients/test_tmdb_movies.py tests/integration/clients/test_tmdb_people.py -q`. Expected: all pass; one upstream attempt per invocation.
- [ ] **Step 5: Commit this task's files.** Message: `feat: add TMDB movie search adapter`.

### Task 3: Expose and wire the movie-search API

**Files:** Create `backend/src/lumiere/adapters/inbound/http/routers/v1/movies.py`, `backend/src/lumiere/adapters/inbound/http/schemas/movies.py`, `backend/tests/api/test_movies.py`, `backend/tests/unit/test_movie_search_runtime.py`. Modify `backend/src/lumiere/adapters/inbound/http/{deps,errors}.py`, `backend/src/lumiere/{main,bootstrap,observability}.py`, `backend/scripts/export_openapi.py`, `backend/tests/api/{conftest,test_openapi}.py`, `backend/tests/unit/{test_accounting_lifecycle,test_people_lifecycle,test_observability,test_filmography_lifecycle}.py`, `openapi.json`, and generated files under `frontend/src/adapters/outbound/api/generated/`.

**Interfaces:** Consumes Tasks 1–2. Add required keyword-only `HttpServices.search_movies: MoviesSearch` to preserve existing positional constructor fields. Produce `movies_router(services: HttpServices) -> APIRouter` and response schemas `MovieSearchCandidateResponse`/`SearchMoviesResponse` with the exact approved snake_case fields, required nullable fields, year bounds, safe IDs, and max seven movies. Expose `GET /api/v1/movies/search` with operation ID `searchMovies`, only the required `query` parameter and documented `200`/`500` statuses. Wire `ObservedMoviesSearch(inner: MoviesSearch)` in `observe_services`; use spans `movies.search` and `http.movies.search`, plus existing safe catalog counts.

- [ ] **Step 1: Write failing API/runtime/telemetry tests and update fake constructors.** Use Task 1's fake catalog and the shared API guest/session fixtures. `test_movie_response_contract_and_headers` asserts the exact field set and normalized query, safe provider ID, nullable metadata, no app ID, configured cache lifetimes (including nondefault values), no Set-Cookie or cookie Vary, and successful empty lists. Parameterize `test_movie_failures_are_empty_uncached_500` over missing/blank/overlong query, missing guest, quota/storage rejection, upstream failure, malformed provider data, timeout, and unexpected errors; rejection precedes dispatch. Test the outer HTTP deadline with a deliberately short test-only boundary and dependency cancellation that does not immediately finish.

```python
assert set(body['movies'][0]) == {'provider', 'provider_id', 'title', 'release_year', 'poster_image_url', 'overview'}
assert set(document['paths']['/api/v1/movies/search']['get']['responses']) == {'200', '500'}
assert failure.content == b''
assert failure.headers['cache-control'] == 'no-store'
```

In `test_movie_search_runtime.py`, prove bootstrap wires the same `container.admission` and HTTP client into movie and People search while hydration retains its existing dispatcher. Construct settings with `Settings.model_construct` and synthetic values, as lifecycle tests already do, without discovering environment configuration. Add `test_people_movies_and_hydration_share_allowance`: start real `UsageAdmissionService` against `MemoryAccess`, cap global total at 3 with other caps high, execute one People search, one movie search, and one `ProviderDispatch.run` hydration operation under the same controlled clock/context, then assert a fourth movie attempt is rejected before catalog entry. Drain/close the service and assert total-counter value 3 under the existing key. Extend telemetry sentinel tests to cover query/title/overview/image-path/raw-exception non-disclosure, safe categories, count fields, and unchanged success if reporting raises.

- [ ] **Step 2: Run red.** `uv --directory backend run pytest tests/api/test_movies.py tests/unit/test_movie_search_runtime.py tests/unit/test_observability.py -q`. Expected: new route/service/wiring assertions fail.
- [ ] **Step 3: Implement route, schemas, composition, safe telemetry, and error/OpenAPI handling.** Resolve guests and normalize before search; reuse shared admission/client/cache setting with no extra resources. Update every listed HttpServices constructor and the inert exporter with the required keyword. Add movie validation to the existing search `500` mapping and remove autogenerated `422` for this operation. Keep generated code outside core/UI imports. Run `make generate` only after the inert exporter works; commit both OpenAPI and generated frontend artifacts together.
- [ ] **Step 4: Run green.** `uv --directory backend run pytest tests/api tests/unit/test_movie_search_runtime.py tests/unit/test_observability.py tests/unit/test_accounting_lifecycle.py tests/unit/test_people_lifecycle.py tests/unit/test_filmography_lifecycle.py -q`, then `make generate` and `npm --prefix frontend run typecheck`. Expected: all pass, movie OpenAPI has the exact contract, and export remains deterministic/inert.
- [ ] **Step 5: Commit this task's files and generated artifacts.** Message: `feat: expose movie title search API`.

### Task 4: Add the app-owned movie-search client path

**Files:** Create `frontend/src/domain/{search,movie-search}.ts`, `frontend/src/application/ports/movie-search-repository.ts`, `frontend/src/application/use-cases/search-movies.ts`, `frontend/src/adapters/outbound/api/{movie-search-repository,movie-search-mappers}.ts`, `frontend/src/adapters/inbound/ui/MoviesSearchContext.tsx`, `frontend/src/test-utils/fakes/movie-search.ts`, `frontend/src/test-utils/renderMovieSearch.tsx`, `frontend/src/bootstrap/container.test.ts`, and focused `*.test.ts` files alongside the domain/use case/API files. Modify `frontend/src/domain/people.ts`, `frontend/src/bootstrap/container.ts`, and `frontend/src/bootstrap/Providers.tsx`.

**Interfaces:**

- Move `normalizeQuery(raw: string): string` unchanged to `domain/search.ts` and re-export it from `people.ts`, keeping existing People imports valid.
- `MovieSearchCandidate { readonly provider: 'tmdb'; readonly providerId: number; readonly title: string; readonly releaseYear: number | null; readonly posterImageUrl: string | null; readonly overview: string | null }`; `MovieSearchResult { readonly query: string; readonly movies: readonly MovieSearchCandidate[] }` in `domain/movie-search.ts`.
- `MovieSearchRepository.search(query: string, signal: AbortSignal): Promise<MovieSearchResult>`; `SearchMovies(repository: MovieSearchRepository).execute(rawQuery: string, signal: AbortSignal): Promise<MovieSearchResult>` normalizes before delegation and owns no view state/timer.
- `HttpMovieSearchRepository(fetchImpl: typeof fetch, sessions: GuestSessionRepository)` implements the port, using `withDeadline` and `credentials: 'same-origin'`; `mapMovieSearchResult(value: unknown): MovieSearchResult` validates generated `zSearchMoviesResponse`, then maps app-owned types.
- `MoviesSearchContext` exposes `{ searchMovies: SearchMovies }`; container adds `searchMovies` using its existing `sessions` instance and Providers installs the context. `DeferredMovieRepository` records `{ query, signal, resolve, reject }` like the People fake; `movieResult(query: string): MovieSearchResult` and `moviePortsWrapper(repository)` support hook/UI tests without real bootstrap.

- [ ] **Step 1: Write failing domain/use-case/adapter tests.** `test_movie_query_codepoint_bounds` accepts 200 emoji and rejects 201, preserving Unicode/punctuation/internal spaces; `test_movie_use_case_validates_before_delegating` proves invalid input never reaches the repository. `movie-search-repository.test.ts` verifies one encoded request after bootstrap, failure invalidation, no redispatch, cancellation and an eight-second deadline using fake timers including a pending JSON body. `movie-search-mappers.test.ts` asserts exact snake/camel mapping, nulls, max-seven enforcement, strict IDs and years (reject strings/fractions/out-of-range values), provider literal, required nullable fields, and malformed response rejection.

```typescript
// test_movie_200_emoji_query_survives_generated_response_validation
expect(mapMovieSearchResult({ query: '😀'.repeat(200), movies: [] }).query).toBe('😀'.repeat(200));
// test_movie_query_encoded_once, using "Timothée O'Neil & 李😀"
expect(url).toBe('/api/v1/movies/search?query=' + encodeURIComponent(query));
expect(options.credentials).toBe('same-origin');
```

For shared bootstrap cancellation, instantiate both HTTP repositories with one real `HttpGuestSessionRepository` and a deferred fake fetcher. Start both searches, abort only Movies, resolve bootstrap, and assert one bootstrap, successful People request, no movie dispatch, and no automatic retry. In `container.test.ts`, use `createContainer(fetcher)` and concurrently execute its two search use cases with a delayed bootstrap response; assert exactly one bootstrap and successful requests to both search endpoints. This verifies session sharing through observable behavior rather than private-field inspection.

- [ ] **Step 2: Run red.** `npm --prefix frontend test -- --runInBand --runTestsByPath src/domain/movie-search.test.ts src/application/use-cases/search-movies.test.ts src/adapters/outbound/api/movie-search-repository.test.ts src/adapters/outbound/api/movie-search-mappers.test.ts`. Expected: missing modules/exports.
- [ ] **Step 3: Implement the interfaces above.** Preserve the People repository's cancellation/invalidation behavior. Override the generated query string validator using the same code-point-aware refinement pattern as existing `api/mappers.ts`; retain generated validation for other fields. No extra cache layer, retries, provider selection, or dependencies.
- [ ] **Step 4: Run green.** Repeat Step 2's command, then `npm --prefix frontend run typecheck`. Expected: all targeted tests and types pass; existing People domain/adapter tests still pass when run with the full frontend suite in Task 7.
- [ ] **Step 5: Commit this task's files.** Message: `feat: add movie search client use case and adapter`.

### Task 5: Implement movie submission state and compact results

**Files:** Create `frontend/src/adapters/inbound/ui/useSearchMovies.ts`, `SearchMoviesScreen.tsx`, `MovieSearchRow.tsx`, `MovieSearchResults.tsx`, and colocated tests for the hook/screen/row/results. Use Task 4's test utilities.

**Interfaces:** `MovieSearchState { draft: string; submittedQuery: string; phase: 'initial' | 'loading' | 'results' | 'blank'; movies: readonly MovieSearchCandidate[] }`; `useSearchMovies(): MovieSearchState & { setDraft(value: string): void; submit(): Promise<void>; reset(): void }`. `SearchMoviesScreen({ active = true }: { active?: boolean })` owns the hook and renders the movie pane (no separate heading; Task 6 provides shared tabs). `MovieSearchResults({ movies, resultSetKey }: { movies: readonly MovieSearchCandidate[]; resultSetKey: string })` renders ordered rows with keys/test IDs based on result set and position, never provider identity alone; `MovieSearchRow({ movie }: { movie: MovieSearchCandidate })` renders display-only content.

- [ ] **Step 1: Write failing state/presentation tests.** Mirror People hook tests with `test_movie_latest_submission_wins_after_old_success_or_failure`, `test_movie_clear_unmount_invalidates_completion`, `test_movie_duplicate_pending_is_ignored`, and `test_movie_invalid_submission_clears_without_dispatch`. Assert draft edits retain completed results, superseding aborts old signal, initial/loading guidance, blank success/failure, composition guards, duplicate-spinner/edited-search action states, and focus only from active user submission. Screen copy is exactly `Search for movie titles`, input label `Search movies`, button label `Search`, `Example searches:`, and `Type a movie title`; note/photo and Add/Seen/play/detail actions are absent.

For rows, use a 46×69 logical-pixel poster slot, theme surface fallback, unlimited title wrapping, and one secondary `Text` with `numberOfLines={1}`/tail ellipsis. Assert all four year/overview combinations, whitespace collapsing, no dangling separator, complete data retained, URL failure fallback, and seven ordered rendered rows. `test_duplicate_movie_ids_have_separate_rows` passes duplicate IDs and asserts both positions remain, using test IDs `movie-search-result-0`, `movie-search-result-1`.

```typescript
expect(screen.getByTestId('movie-search-result-0')).toHaveTextContent('About Time');
expect(screen.getByTestId('movie-search-result-1')).toHaveTextContent('About Time');
expect(screen.getByText('2013 · First line second line').props.numberOfLines).toBe(1);
expect(screen.queryByText(/Add|Seen|Attach photo|movie list note/)).toBeNull();
```

- [ ] **Step 2: Run red.** `npm --prefix frontend test -- --runInBand --runTestsByPath src/adapters/inbound/ui/useSearchMovies.test.tsx src/adapters/inbound/ui/SearchMoviesScreen.test.tsx src/adapters/inbound/ui/MovieSearchRow.test.tsx src/adapters/inbound/ui/MovieSearchResults.test.tsx`. Expected: missing UI modules.
- [ ] **Step 3: Implement the dedicated controller and views.** Follow the existing hook's ref/generation/abort lifecycle without extracting a shared search framework. Use the existing theme, field shape, and responsive width (maximum 880). Keep movies informational and posters decorative. Background responses update state only and never focus inputs. Task 6 supplies shared page top spacing and tabs; this pane retains its own ScrollView and field/results layout.
- [ ] **Step 4: Run green.** Repeat Step 2's command and `npm --prefix frontend run typecheck`. Expected: all targeted tests and types pass, including duplicate IDs and silent errors.
- [ ] **Step 5: Commit this task's files.** Message: `feat: render movie title search results`.

### Task 6: Integrate retained People/Movies tabs safely

**Files:** Create `frontend/src/adapters/inbound/ui/{SearchScreen,SearchTabs}.tsx` and their tests. Modify `frontend/src/app/index.tsx`, `frontend/src/adapters/inbound/ui/{SearchPeopleScreen,SearchResults,PersonActionList,PersonActionRow}.tsx`, existing tests for those changed components, and add a combined wrapper in `frontend/src/test-utils/renderMovieSearch.tsx`. Keep `_layout.tsx`'s retained/singular `index` route and sidebar URLs unchanged.

**Interfaces:** `SearchTab = 'people' | 'movies'`; `SearchTabs({ selected, onSelect }: { selected: SearchTab; onSelect(tab: SearchTab): void })`. `SearchScreen()` owns only selected-tab state, renders shared tabs plus two permanently mounted pane wrappers, defaults to People, and passes `active` to each pane. Add optional `active?: boolean` defaulting to true to `SearchPeopleScreen`, `SearchResults`, `PersonActionList`, and `PersonActionRow`; propagate it only in the Search subtree so Following's defaults remain intact.

- [ ] **Step 1: Write failing integration/focus tests.** `test_search_tabs_retain_independent_completed_and_pending_state` drives both fake repositories, switches tabs/sidebar focus, resolves a pending response while hidden, and asserts retained drafts/submitted queries/results/phases and exactly one call per submitted query. `test_clear_one_search_leaves_the_other_unchanged` and `test_search_unmount_aborts_both_pending_requests` prove isolation/lifecycle. `test_people_tab_departure_clears_touch_and_action_focus` asserts People transient selections/hover/gesture state reset while following membership/results persist. `test_background_follow_cannot_restore_focus_in_hidden_people_pane` resolves a pending Follow while Movies is active and asserts no hidden action/input focus call and no new provider search. Existing Follow/Following tests continue to pass.

Assert one visible tablist, two tabs labeled `Cast & Crew`/`Movies`, correct selected state, tab/panel associations, inactive panel inaccessible and unfocusable, roving focus, and ArrowLeft/Right/Home/End selection with focus staying on the selected tab. Enter/Space activation also works. Remove obsolete assertions that Movies is absent, while preserving assertions that future movie actions/guidance are absent. Rehome the People heading assertion into SearchScreen tests; individual panes no longer own the heading.

- [ ] **Step 2: Run red.** `npm --prefix frontend test -- --runInBand --runTestsByPath src/adapters/inbound/ui/SearchScreen.test.tsx src/adapters/inbound/ui/SearchTabs.test.tsx src/adapters/inbound/ui/SearchPeopleScreen.test.tsx src/adapters/inbound/ui/SearchResults.test.tsx`. Expected: new composition/active-state tests fail.
- [ ] **Step 3: Implement composition and explicit activity handling.** Parent supplies shared responsive top spacing (56 below 600px, otherwise 120) and the tab header in place of the People-only heading. Both child ScrollViews remain mounted; hide inactive wrapper with `display: 'none'`, `aria-hidden`, and native accessibility hiding props so it has no layout/focus targets. The parent content/panels must have bounded flex sizing rather than stacking two full-height pages. Active changes never reset search hooks or abort requests. Clear People row selection/restoration and per-row hover/focus/gesture state when inactive, skip hidden document-event/focus-restoration handlers, and keep Following's behavior through default `active=true`. Do not add scroll-state machinery.

Use stable tab/panel IDs, tab roles/selected state/controls linkage, 44px touch targets, visible keyboard focus and one roving tab stop. Implement web keyboard events in the UI adapter using the project's existing DOM interop pattern; core/application code remains platform-free. No new navigator, browser URL mode, automatic input focus, or persistence.

- [ ] **Step 4: Run green.** Repeat Step 2's command, include `src/adapters/inbound/ui/FollowingScreen.test.tsx` and `src/adapters/inbound/ui/useSearchPeople.test.tsx`, then run `npm --prefix frontend run typecheck` and `npm --prefix frontend run lint`. Expected: new tab behaviors and existing following/retention behavior pass.
- [ ] **Step 5: Commit this task's files.** Message: `feat: add retained Movies search tab`.

### Task 7: Prove the full flow, cache, and no movie writes

**Files:** Modify `e2e/support/tmdb-server.ts`, `e2e/Dockerfile`, `e2e/tests/{search-people,cache,sidebar-navigation}.spec.ts`, `README.md`, and `docs/architecture/search-people.md`. Create `e2e/tests/search-movies.spec.ts`, `e2e/tests/search-tabs.spec.ts`, `backend/tests/integration/persistence/test_movie_search.py`, and `docs/architecture/search-movies.md`. Preserve the supplied JSON/wireframes and existing Compose database/service isolation.

**Interfaces:** Extend fixture control with independent `movieScenarios?: Record<string, MovieScenario>`, where `MovieScenario` supports delay/empty/status/title-prefix and optional explicit `results: object[]` for missing-metadata/duplicate cases. Keep existing `scenarios`, `filmographies`, and People `total`/`completed`/`byQuery` semantics unchanged. Add `movieTotal`, `movieCompleted`, `moviesByQuery` counters under `/__counts`. Route `/3/search/movie` to the movie fixture. Read `LUMIERE_TEST_MOVIE_FIXTURE_PATH` with a repo-relative fallback; copy `movie.json` from the existing Docker `fixture` context to `/app/movie-fixture.json` and set that test-only path in `e2e/Dockerfile`. Capture per-request control/counter objects before any test delay, matching existing reset isolation.

- [ ] **Step 1: Write failing browser and no-write tests.** `search-movies.spec.ts` covers real browser→API→fixture dispatch, exact ordered first-seven IDs, metadata and null-poster fallback, explicit Enter/icon submission, ordinary paste with no dispatch, silent empty/upstream failure, delayed overlapping queries/clear, Unicode queries, and no forbidden actions/guidance. At 375px and desktop, assert no horizontal overflow, long title wrapping, and computed secondary-text clipping/one-line layout; component props alone do not prove browser ellipsis. Assert duplicate IDs render in order using the explicit fixture override.

`search-tabs.spec.ts` proves default People/reload, keyboard/pointer tabs, inactive DOM focus exclusion, state isolation, pending completion on tab/sidebar departure, selected-tab retention after Back/Forward and sidebar visits, and People touch/follow regression including no focus stolen by hidden completion. DOM identity markers prove panes stayed mounted. No new scroll-position requirement is tested.

Extend `cache.spec.ts` with `test_movie_real_browser_private_cache_reuse` using an unrouted fresh browser context, repeated identical submitted query, real headers and movie counters. Add a movie variant to the existing 10-second `@cache-expiry` test using the existing test-only lifetime command and real 12-second expiry wait. `test_identical_people_movie_query_uses_independent_routes_and_caches` submits the same text on both tabs and expects one dispatch per provider endpoint despite repeat submissions. Update the old People end-to-end assertion that Movies is absent to assert the working tab exists; keep all existing People/cache expectations.

```typescript
expect(body.movies.map((movie: { provider_id: number }) => movie.provider_id))
  .toEqual([122906, 593954, 22494, 1839678, 763957, 1360882, 1624269]);
expect(counts.movieTotal).toBe(1);
expect(counts.total).toBe(1); // only the People call; movie calls are separate
```

In `test_movie_search.py`, add `test_movie_search_leaves_catalog_rows_unchanged` using the existing disposable `uows` fixture and real admission backed by it, plus TMDB MockTransport. Snapshot mapped movie/credit/person row values, execute movie search twice, drain usage, and assert all catalog snapshots unchanged while the existing provider counter totals increased by two. Include a preexisting movie matching a returned provider ID and verify title/overview/hydration fields stay unchanged; a new result must not create a row. This is a regression test for accidental writer wiring, not a new catalog service.

- [ ] **Step 2: Run red.** `npm --prefix e2e test -- tests/search-movies.spec.ts tests/search-tabs.spec.ts tests/cache.spec.ts` and `make test-integration`. Expected: new browser movie searches fail against the provider stub's absent route; the new persistence test either exposes incorrect wiring or passes immediately if Tasks 1–3 already guarantee no writes (record that evidence; do not invent product changes to force a failure).
- [ ] **Step 3: Extend the fixture server/Docker packaging and document the delivered path.** Implement the interfaces above, retaining existing People/filmography reset/count behavior. Document direct title submission, optional metadata/first-seven policy, shared legacy-named allowance counters, no movie upserts, independent retained tabs, cache/failure semantics, module map, and relevant test commands. Amend existing architecture notes only where Movies tabs/shared allowances make the old description inaccurate.
- [ ] **Step 4: Run delivery verification.** Run `make test`, `make lint`, `npm --prefix e2e run typecheck`, `npm --prefix frontend run export:web`, `make test-integration`, `npm --prefix e2e test -- tests/search-movies.spec.ts tests/search-tabs.spec.ts tests/search-people.spec.ts tests/sidebar-navigation.spec.ts tests/follow-people.spec.ts tests/unfollow-people.spec.ts tests/cache.spec.ts tests/timeline-navigation.spec.ts`, and `make test-cache-expiry`. Expected: all commands exit zero with no skipped new persistence/browser coverage. Run `make generate` again and compare generated bytes to the saved Task 3 artifacts; no regeneration drift. Run `git diff --check`. If required local infrastructure is unavailable, report the exact unrun check and reason rather than claiming success or silently skipping it.
- [ ] **Step 5: Commit this task's files after verification.** Message: `test: verify movie title search across application boundaries`. Follow the selected execution workflow's final review and integration handoff; do not merge, deploy, or publish as part of this plan.

## Self-review and handoff

Checked against the approved spec: Tasks 1–2 own query/eligibility/order/provider boundaries; Task 3 owns contract/cache/failure/admission/observability; Task 4 owns bootstrap/encoding/runtime validation/deadlines; Task 5 owns lifecycle/presentation; Task 6 owns tabs/retention/People focus safety; Task 7 owns real browser layout/cache, shared fixture isolation, catalog non-persistence, documentation, and regressions. All five Review Focus items have a named owning test. Domain/API/frontend names and nullable types above are consistent; no future feature scaffolding or scroll management is included.

Plan is ready for owner review. No execution method has been selected and no product implementation is authorized by this plan-writing turn. Recommend **Native** execution because these seven tasks mostly extend one sequential contract across backend/client/UI, so retaining context is useful; the alternative is a fresh implementer/reviewer per task through subagent-driven development. Wait for plan review and an execution-method choice before implementation.
