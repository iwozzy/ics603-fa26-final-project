# F007 Refinement 1: Validated Note Titles Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A pasted-note movie search returns up to 7 real TMDB movies, one top match for each of the first 7 extracted titles, in LLM order and deduplicated. The rows carry the standard Add + / Seen? actions, and the first 20 raw titles are returned in an optional `extracted_titles` field.

**Architecture:** `ProviderDispatch` becomes the one generic, FIFO TMDB gate (10 starts per second, 10 in flight, 429 cooldown) behind a `ProviderGate` port. Typed People search, typed Movie search, note title searches and filmography hydration all go through it. `SearchMovieNote` extracts titles, runs the first 7 title searches concurrently through the gate within a 10 s phase, and assembles rows with a pure domain function. It saves only the returned rows. The frontend drops the first iteration's unverified-row types.

**Tech Stack:** Python 3.13, FastAPI, Pydantic, httpx, Pydantic AI, pytest; Expo/React Native Web, TypeScript, Zod, Jest; Playwright.

**Spec:** `docs/superpowers/specs/2026-12-04-F007-validated-note-titles-design.md`. It builds on `docs/superpowers/specs/2026-12-04-F007-search-movie-title-text-extraction-design.md`.

## Global Constraints

- Note detection is unchanged: trimmed movie query **longer than 30** code points.
- Titles searched per note: the first **7** cleaned titles. `extracted_titles`: the first **20** cleaned titles. No backfill past title 7.
- Rows: the top result of each successful, non-empty page, in title order, deduplicated by `(provider, provider_id)`, first wins. At most **7**.
- A title drops out when it fails `normalize_movie_query`, its search raises, admission rejects it (quota/storage), the gate refuses it at shutdown, its page is empty, or it is still pending when the **10 s** title phase ends.
- Only an LLM-side failure (LLM quota, extraction error/timeout) makes a note search fail (empty `500`). All titles dropping out is a `200` with `movies: []`.
- The gate is one shared instance with **10** starts per rolling second and **10** in flight. Waiting is **strict FIFO** with no priorities. Quota is checked and charged (`people_provider`) only at start, in the same event-loop turn as the provider call.
- Any TMDB `429` (movie search, people search, filmography) starts the gate's cooldown: at least **60 s**, or `Retry-After` if longer.
- LLM `request_timeout`: **20** s. The server deadline (35 s note, 7 s otherwise) and the frontend deadlines (40 s note, 8 s otherwise) are unchanged.
- Saving: typed People and Movie search save their first 7, as today. A note search enqueues exactly its returned rows (one batch, only if non-empty).
- Response: `movies` has at most 7 items, each with **non-null** `provider` and `provider_id`. `extracted_titles` is optional (not in the schema's `required` list), at most 20 non-blank strings, present on note responses (even `[]`) and absent on typed responses. Other null fields (`release_date`, `poster_image_url`, `overview`) still serialize as `null`.
- No note content or titles in telemetry. No live LLM or TMDB in tests.

## Review Focus

- A typed search that arrives during a 429 cooldown must wait and then fail at its deadline with no charge and no TMDB call, not hang or charge. Test: Task 3.
- A guest with quota for only some of the 7 title searches gets those rows (first come, first served) and a `200`, not a `500`. Test: Task 5.
- The client disconnecting, or the outer deadline firing, during the title phase must cancel every outstanding title search and enqueue nothing. No task may be left running. Test: Task 5.
- An LLM title that fails movie-query validation (over 2,000 code points) must be skipped without a TMDB call or charge, and must not fail the request. Test: Task 5.
- A gate shutdown during a note search must drop the refused titles and still return `200` with the rest. It must not surface as a cancelled request. Test: Task 5.

---

### Task 1: Provider-neutral throttle signal and 429 reporting from search adapters

**Files:**
- Modify: `backend/src/lumiere/domain/errors.py`
- Modify: `backend/src/lumiere/adapters/outbound/clients/tmdb_movies/client.py`
- Modify: `backend/src/lumiere/adapters/outbound/clients/tmdb_people/client.py`
- Test: `backend/tests/integration/clients/test_tmdb_movies.py`, `backend/tests/integration/clients/test_tmdb_people.py`, `backend/tests/unit/domain/test_errors.py` (create if absent)

**Interfaces:**
- Produces:
  - `class ProviderThrottled(Exception)`, carrying `retry_after_seconds: float | None` and `received_at_monotonic: float | None` (initially `None`).
  - `HydrationThrottled(HydrationFailed, ProviderThrottled)`: same constructor and behavior as today (`category="provider_throttled"`, `retryable=True`).
  - `class SearchThrottled(SearchFailed, ProviderThrottled)` with `SearchThrottled(retry_after_seconds: float | None)`, `category == "provider_throttled"`.
  - `TMDBMovieCatalog(client, max_bytes=…, report=…, *, clock: Clock | None = None, on_throttle: Callable[[ProviderThrottled], None] | None = None)`, and the same two keyword-only parameters on `TMDBPeopleCatalog`.

- [ ] **Step 1: Write the failing tests**

```python
# test_errors.py
def test_throttle_types_share_provider_base():
    h, s = HydrationThrottled(3.0), SearchThrottled(None)
    assert isinstance(h, ProviderThrottled) and isinstance(h, HydrationFailed)
    assert h.category == "provider_throttled" and h.retryable is True
    assert isinstance(s, ProviderThrottled) and isinstance(s, SearchFailed)
    assert s.category == "provider_throttled" and s.retry_after_seconds is None
    assert s.received_at_monotonic is None

# test_tmdb_movies.py (mirror in test_tmdb_people.py for /3/search/person)
async def test_movie_search_429_reports_throttle_and_fails():
    seen: list[ProviderThrottled] = []
    transport = httpx.MockTransport(lambda r: httpx.Response(429, headers={"Retry-After": "120"}))
    async with httpx.AsyncClient(base_url="https://catalog.test", transport=transport) as client:
        with pytest.raises(SearchThrottled) as raised:
            await TMDBMovieCatalog(client, on_throttle=seen.append).search_first_page("Whiplash")
    assert seen == [raised.value]
    assert raised.value.retry_after_seconds == 120

async def test_movie_search_500_still_provider_response():
    # status 500 → SearchFailed("provider_response"), on_throttle not called
```

- [ ] **Step 2: Run to verify failure**

Run: `uv --directory backend run pytest tests/unit/domain/test_errors.py tests/integration/clients/test_tmdb_movies.py tests/integration/clients/test_tmdb_people.py -q`
Expected: FAIL (ImportError for `ProviderThrottled` / `SearchThrottled`).

- [ ] **Step 3: Implement**

Add the types to `domain/errors.py`. Use cooperative `__init__` so both bases set their attributes. In both search adapters, check `response.status_code == 429` before `raise_for_status()`:
- build `SearchThrottled(parse_retry_after(response.headers.get("Retry-After"), now))`, where `now` is `clock.now()` or `datetime.now(UTC)` when `clock` is `None`;
- call `on_throttle` if given;
- raise.

Import `parse_retry_after` from `lumiere.adapters.outbound.clients.tmdb_filmography.retry_after`. `SearchThrottled` must not be swallowed by the existing `except (httpx.HTTPError, …)`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv --directory backend run pytest tests/unit tests/integration/clients -q`
Expected: PASS. Existing filmography/hydration tests are unchanged and green.

- [ ] **Step 5: Commit**

```bash
git add backend/src/lumiere/domain/errors.py backend/src/lumiere/adapters/outbound/clients/tmdb_movies backend/src/lumiere/adapters/outbound/clients/tmdb_people backend/tests
git commit -m "feat(tmdb): report search 429s through a provider-neutral throttle signal"
```

---

### Task 2: Generic FIFO TMDB gate

**Files:**
- Create: `backend/src/lumiere/application/ports/provider_gate.py`
- Modify: `backend/src/lumiere/application/provider_dispatch.py`
- Create: `backend/tests/fakes/gate.py`
- Test: `backend/tests/unit/application/test_provider_dispatch.py`

**Interfaces:**
- Consumes: `ProviderThrottled` (Task 1).
- Produces:
  - `class ProviderGate(Protocol)` with `async def run[T](self, context: GuestContext, operation: Callable[[], Awaitable[T]]) -> T`.
  - `class ProviderGateClosed(asyncio.CancelledError)` in `provider_dispatch.py`. Raised when a start is refused after `stop_at`. Subclassing `CancelledError` keeps hydration shutdown behavior identical.
  - `ProviderDispatch.run[T](context, operation) -> T` (satisfies `ProviderGate`). `ProviderDispatch.observe_throttle(error: ProviderThrottled) -> None`. Constructor and `stop_at` are unchanged.
  - `tests/fakes/gate.py`: `class AdmittingGate` with `AdmittingGate(admission: UsageAdmission, clock: Clock = FakeClock())`. It calls `admission.admit_and_charge(context, clock.now())` and then `await operation()`. Its `runs: int` counts calls to `run`, and an optional `error: BaseException | None` is raised instead of admitting when set.

- [ ] **Step 1: Write the failing tests** (in `test_provider_dispatch.py`, using `ControlledHydrationClock` and `RecordingAdmission`)

```python
async def test_run_is_generic_over_result_type():
    dispatch = ProviderDispatch(RecordingAdmission(), ControlledHydrationClock())
    async def page() -> tuple[int, ...]: return (1, 2)
    assert await dispatch.run(CONTEXT, page) == (1, 2)

async def test_waiters_start_in_arrival_order():
    # Fill 10 in-flight slots with operations blocked on an Event.
    # Then create waiters A, B, C (in that order) that append their name on start.
    # Release in-flight slots one at a time with clock advances between.
    # Assert starts == ["A", "B", "C"].

async def test_later_waiter_cannot_overtake_rate_window_waiter():
    # rate_limit=1: start one call; create waiter A; advance 0.5 s; create waiter B
    # Advance to 1.0 s: only A starts. Advance to 2.0 s: B starts. Assert order ["A", "B"].

async def test_search_throttle_from_operation_starts_cooldown():
    # operation raises SearchThrottled(None); the next run waits ≥ 60 s of clock time before starting

async def test_refused_start_after_stop_is_gate_closed():
    # dispatch.stop_at(loop.time()); with pytest.raises(ProviderGateClosed) as e: await dispatch.run(...)
    # assert isinstance(e.value, asyncio.CancelledError); admission not called
```

- [ ] **Step 2: Run to verify failure**

Run: `uv --directory backend run pytest tests/unit/application/test_provider_dispatch.py -q`
Expected: the new tests FAIL (FIFO order / `ProviderGateClosed` / `SearchThrottled` not handled).

- [ ] **Step 3: Implement**

- Make `run` generic.
- Hold one `asyncio.Lock` (FIFO-fair) around: availability wait, shutdown check, admission, start bookkeeping. Release it before awaiting `operation()`.
- Keep "admission never yields: checks, charge and provider entry in one event-loop turn".
- Catch `ProviderThrottled` instead of `HydrationThrottled`.
- Raise `ProviderGateClosed` where `CancelledError` is raised today.
- Write the `AdmittingGate` fake.

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv --directory backend run pytest tests/unit tests/integration/clients -q`
Expected: PASS, including the existing dispatch, hydration and filmography lifecycle tests, unchanged.

- [ ] **Step 5: Commit**

```bash
git add backend/src/lumiere/application backend/tests
git commit -m "feat(dispatch): make the TMDB gate generic and strictly first come, first served"
```

---

### Task 3: Route typed People and Movie search through the shared gate

**Files:**
- Modify: `backend/src/lumiere/application/use_cases/search_people.py`, `backend/src/lumiere/application/use_cases/search_movies.py`
- Modify: `backend/src/lumiere/bootstrap.py`
- Modify: `backend/tests/unit/test_architecture_contracts.py`
- Modify (constructor call sites): every `SearchPeople(` / `SearchMovies(` in `backend/tests` (find them with `grep -rn "SearchPeople(\|SearchMovies(" backend/tests`)
- Test: `backend/tests/unit/application/test_search_people.py`, `test_search_movies.py`, `backend/tests/unit/test_movie_search_runtime.py`

**Interfaces:**
- Consumes: `ProviderGate`, `AdmittingGate`, `ProviderDispatch` (Task 2). The adapters' `clock` and `on_throttle` (Task 1).
- Produces: `SearchPeople(catalog: PeopleCatalog, gate: ProviderGate, people_queue: PeoplePersistenceQueue)` and `SearchMovies(catalog: MovieCatalog, gate: ProviderGate, movies_queue: MoviesPersistenceQueue)`. The `admission` and `clock` parameters are removed. Results, the 7-row cap and saving are unchanged.

- [ ] **Step 1: Write the failing tests**

```python
async def test_movie_search_admits_through_gate(context):
    admission = FakeAdmission(); gate = AdmittingGate(admission)
    result = await SearchMovies(FakeMovieCatalog((sample_movie(),)), gate, FakeMoviesQueue()).execute("Title", context)
    assert gate.runs == 1 and admission.budgets == ["people_provider"] and len(result.movies) == 1

async def test_gate_quota_keeps_its_category_and_skips_catalog(context):
    catalog = FakeMovieCatalog()
    with pytest.raises(SearchFailed, match="quota"):
        await SearchMovies(catalog, AdmittingGate(FakeAdmission(error=SearchFailed("quota"))), FakeMoviesQueue()).execute("T", context)
    assert catalog.queries == []

async def test_catalog_failure_is_still_provider(context):
    # FakeMovieCatalog(error=SearchThrottled(None)) → SearchFailed category "provider", __cause__ None

async def test_typed_search_waits_through_cooldown_then_times_out_uncharged():   # Review Focus
    # Real ProviderDispatch + RecordingAdmission + ControlledHydrationClock;
    # dispatch.observe_throttle(SearchThrottled(None)) to start a cooldown.
    # with pytest.raises(TimeoutError): async with asyncio.timeout(0.05): await search.execute("T", context)
    # assert admission calls == 0 and catalog.queries == []

async def test_searches_and_hydration_share_one_in_flight_cap():   # test_movie_search_runtime.py
    # One ProviderDispatch; hold 10 hydration operations in flight;
    # a SearchMovies.execute does not call the catalog until one hydration completes.
```

Mirror the first three tests for `SearchPeople`. Rewrite `test_people_movies_and_hydration_share_allowance` to build all three users on one `ProviderDispatch`.

Architecture test, in `test_architecture_contracts.py`:

```python
def test_tmdb_use_cases_depend_on_the_gate():
    # For every class in lumiere.application.use_cases.*: if any __init__ parameter's
    # type hint is PeopleCatalog, MovieCatalog or FilmographyCatalog, then another
    # parameter's hint is ProviderGate or ProviderDispatch.
```

- [ ] **Step 2: Run to verify failure**

Run: `uv --directory backend run pytest tests/unit/application/test_search_movies.py tests/unit/application/test_search_people.py tests/unit/test_movie_search_runtime.py tests/unit/test_architecture_contracts.py -q`
Expected: FAIL (constructor signature / architecture test).

- [ ] **Step 3: Implement**

- Use cases: call `gate.run(context, fetch)`, where `fetch` awaits the catalog and converts any non-cancellation exception to `SearchFailed("provider") from None`. Exceptions from the gate itself propagate unchanged.
- `bootstrap.py`: build the one `ProviderDispatch` before the catalogs. Pass `clock=clock, on_throttle=dispatch.observe_throttle` to `TMDBPeopleCatalog` and `TMDBMovieCatalog`, and pass `dispatch` to `SearchPeople` and `SearchMovies`.
- Test call sites: replace `admission, clock` with `AdmittingGate(admission)`. Persistence integration tests that use a real `UsageAdmissionService` wrap it the same way.

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv --directory backend run pytest tests/unit tests/api tests/integration/clients -q && make test-integration && make lint`
Expected: PASS, lint clean.

- [ ] **Step 5: Commit**

```bash
git add backend
git commit -m "feat(search): send typed people and movie searches through the shared TMDB gate"
```

---

### Task 4: Note row assembly (domain)

**Files:**
- Modify: `backend/src/lumiere/domain/movie_note.py`
- Test: `backend/tests/unit/domain/test_movie_note.py`

**Interfaces:**
- Produces: `MAX_SEARCHED_TITLES = 7` and `assemble_note_movies(pages: Sequence[tuple[MovieSearchCandidate, ...] | None]) -> tuple[MovieSearchCandidate, ...]`. `None` means the title dropped out. The function returns the first item of each non-empty page in order, deduplicated by `(provider, provider_id)` with the first occurrence kept. Existing names stay unchanged in this task.

- [ ] **Step 1: Write the failing tests**

```python
def test_assemble_keeps_order_top_result_and_drops_misses():
    a, b, c = sample_movie(1, title="A"), sample_movie(2, title="B"), sample_movie(3, title="C")
    assert assemble_note_movies([(a, b), None, (), (c,)]) == (a, c)

def test_assemble_dedupes_by_provider_id_first_wins():
    first, again = sample_movie(5, title="Whiplash"), sample_movie(5, title="Whiplash (dup)")
    other = sample_movie(6)
    assert assemble_note_movies([(first,), (other,), (again,)]) == (first, other)

def test_assemble_empty():
    assert assemble_note_movies([]) == () and assemble_note_movies([None, ()]) == ()
```

- [ ] **Step 2: Run to verify failure**

Run: `uv --directory backend run pytest tests/unit/domain/test_movie_note.py -q`
Expected: FAIL (ImportError).

- [ ] **Step 3: Implement `assemble_note_movies` in `domain/movie_note.py`**

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv --directory backend run pytest tests/unit/domain/test_movie_note.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/src/lumiere/domain/movie_note.py backend/tests/unit/domain/test_movie_note.py
git commit -m "feat(domain): assemble validated note rows in title order without duplicates"
```

---

### Task 5: Validated note search end to end in the backend

**Files:**
- Modify: `backend/src/lumiere/domain/movie_note.py` (result type, cleaning return type)
- Modify: `backend/src/lumiere/application/use_cases/search_movie_note.py`
- Modify: `backend/src/lumiere/adapters/outbound/clients/llm_titles/extractor.py` (`REQUEST_TIMEOUT_SECONDS = 20`)
- Modify: `backend/src/lumiere/adapters/inbound/http/schemas/movies.py`, `backend/src/lumiere/adapters/inbound/http/routers/v1/movies.py`
- Modify: `backend/src/lumiere/observability.py`
- Modify: `backend/src/lumiere/bootstrap.py`
- Modify: `backend/tests/fakes/movie_search.py` (per-query pages), `backend/tests/api/conftest.py`, and the other `SearchMovieNote(` call sites in `backend/tests`
- Modify: `openapi.json` (regenerated)
- Test: `backend/tests/unit/application/test_search_movie_note.py`, `backend/tests/api/test_movie_note.py`, `backend/tests/api/test_openapi.py`, `backend/tests/unit/test_observability.py`, `backend/tests/integration/clients/test_llm_titles.py`

**Interfaces:**
- Consumes: `ProviderGate`, `ProviderGateClosed`, `AdmittingGate` (Task 2); `assemble_note_movies`, `MAX_SEARCHED_TITLES` (Task 4); `MovieCatalog`, `MoviesPersistenceQueue`.
- Produces:
  - `clean_extracted_titles(raw: Iterable[str]) -> tuple[str, ...]`: the same cleaning and 20 cap, but it returns strings. `ExtractedMovieTitle` is deleted.
  - `SearchMovieNoteResult(query: str, movies: tuple[MovieSearchCandidate, ...], extracted_titles: tuple[str, ...])`.
  - `SearchMovieNote(extractor, admission, clock, catalog: MovieCatalog, gate: ProviderGate, movies_queue: MoviesPersistenceQueue, *, title_phase_timeout: float = 10)`.
  - `FakeMovieCatalog(movies=(), error=None, *, pages: dict[str, tuple[MovieSearchCandidate, ...]] | None = None, errors: dict[str, BaseException] | None = None)`: a per-query page or error, falling back to `movies` / `error`.
  - Schema: `MAX_MOVIE_ROWS = 7`. `MovieSearchCandidateResponse.provider: CatalogProvider` and `provider_id: strict int` are non-null. `SearchMoviesResponse.extracted_titles: Annotated[list[Nonblank], Field(max_length=20)] | None = None`. `note_response(result) -> SearchMoviesResponse` sets `extracted_titles`.
  - Span `movies.search_note`: `selected_count = len(result.movies)` plus a new allowlisted `extracted_count = len(result.extracted_titles)`.

- [ ] **Step 1: Write the failing use-case tests** (`test_search_movie_note.py`, rewriting the existing file; keep its LLM-quota, invalid-query, extractor-failure and cancellation tests, adapted to the new constructor)

```python
def note_search(extractor, catalog, *, gate=None, queue=None, admission=None, timeout=10):
    admission = admission or FakeAdmission()
    return SearchMovieNote(extractor, admission, FakeClock(), catalog, gate or AdmittingGate(admission),
                           queue or FakeMoviesQueue(), title_phase_timeout=timeout)

async def test_first_seven_titles_searched_rows_in_title_order():
    titles = tuple(f"T{i}" for i in range(25))
    catalog = FakeMovieCatalog(pages={f"T{i}": (sample_movie(i + 1, title=f"T{i}"), sample_movie(100 + i)) for i in range(25)})
    queue = FakeMoviesQueue()
    result = await note_search(FakeTitleExtractor(titles), catalog, queue=queue).execute(NOTE, CONTEXT)
    assert sorted(catalog.queries) == sorted(titles[:7])
    assert [m.provider_id for m in result.movies] == [1, 2, 3, 4, 5, 6, 7]
    assert result.extracted_titles == titles[:20]
    assert queue.batches == [result.movies]          # only the displayed rows are saved

async def test_failures_empties_and_duplicates_drop_out():
    # pages: A → (m1,), B → (), C errors RuntimeError, D → (m1 again,), E → (m2,)
    # rows == (m1, m2); status is a normal result

async def test_out_of_order_completion_keeps_title_order():
    # catalog whose first title's search awaits an Event released after the others finish; rows still in title order

async def test_all_titles_drop_out_is_empty_result_with_titles():
    # every page empty → movies == (), extracted_titles populated, nothing enqueued

async def test_partial_quota_keeps_admitted_rows():                     # Review Focus
    # AdmittingGate over a FakeAdmission subclass that raises SearchFailed("quota") from its 4th admission on
    # → rows for titles 1-3 only (with the real ProviderDispatch FIFO these are the first three titles)

async def test_phase_timeout_drops_stragglers():
    # one title's search never completes; timeout=0.05 → that title is dropped and the others are returned

async def test_cancellation_cancels_all_title_searches_and_enqueues_nothing():   # Review Focus
    # searches block on an Event; cancel the execute task; assert every catalog call observed CancelledError,
    # queue.batches == [], and no task created by the use case is still pending (asyncio.all_tasks())

async def test_invalid_title_is_skipped_without_search():               # Review Focus
    # titles ("é" * 2001, "Whiplash") → catalog.queries == ["Whiplash"]; admission charged once for llm + once for Whiplash

async def test_gate_closed_drops_title_not_request():                    # Review Focus
    # AdmittingGate(error=ProviderGateClosed()) → result is a normal empty-movies result, no CancelledError
```

- [ ] **Step 2: Write the failing API, schema and adapter tests**

`test_movie_note.py`: rewrite `test_note_query_returns_title_only_rows` as `test_note_query_returns_validated_rows`. Give `api.movies` per-title pages, and assert:
- the body's `movies` are full catalog rows with non-null `provider`/`provider_id`, at most 7, in title order;
- `body["extracted_titles"]` is the first 20 titles;
- `api.movies_queue.batches` holds one batch equal to the returned rows;
- `api.admission.budgets == ["llm_provider"] + ["people_provider"] * 7`.

Also:
- `test_empty_extraction_is_empty_200` now expects `{"query": NOTE, "movies": [], "extracted_titles": []}`.
- `test_typed_search_omits_extracted_titles`: `"extracted_titles" not in body`, and a movie with `release_date=None` still has `"release_date": None`.
- `test_threshold_routes` note branch: `api.movies.queries` holds the extracted titles (`[]` when the fake extracts none).
- `test_openapi.py`: `"extracted_titles" not in schema["SearchMoviesResponse"]["required"]`, `movies.maxItems == 7`, and `provider_id` is not nullable.
- `test_llm_titles.py`: `request_timeout == 20`.
- `test_observability.py`: the note span has `selected_count` = rows and `extracted_count` = titles, and no title text appears in any attribute.

- [ ] **Step 3: Run to verify failure**

Run: `uv --directory backend run pytest tests/unit tests/api tests/integration/clients -q`
Expected: the new and rewritten tests FAIL.

- [ ] **Step 4: Implement**

This algorithm is not determined by the signature:

```python
titles = clean_extracted_titles(raw)                        # ≤ 20
tasks = [asyncio.create_task(self._search(t, context)) for t in titles[:MAX_SEARCHED_TITLES]]
try:
    done = (await asyncio.wait(tasks, timeout=self.title_phase_timeout))[0] if tasks else set()
finally:
    for task in tasks:
        task.cancel()                                        # no-op for finished tasks
    await asyncio.gather(*tasks, return_exceptions=True)
pages = [t.result() if t in done and not t.cancelled() else None for t in tasks]
```

- `_search(title, context) -> tuple[MovieSearchCandidate, ...] | None` returns `None` in these cases:
  - `normalize_movie_query(title)` raises `SearchFailed`;
  - `gate.run` raises `ProviderGateClosed` (catch it explicitly, before anything else);
  - any other non-cancellation exception occurs.
- Then `rows = assemble_note_movies(pages)`. Enqueue `rows` once if non-empty (an enqueue error never gates). Return `SearchMovieNoteResult(query, rows, titles)`.
- Router: decorate the route with `response_model_exclude_unset=True`. A typed result never sets `extracted_titles`, while the from-attributes candidate fields stay set and serialize as `null`. The tests above pin this. If FastAPI doesn't honor it for the returned objects, return an explicit `SearchMoviesResponse` for typed results built without `extracted_titles`.
- `bootstrap.py`: `SearchMovieNote(title_extractor, admission, clock, movie_catalog, dispatch, movies_writer)`, sharing the same `TMDBMovieCatalog` and `ProviderDispatch` instances as `SearchMovies`.
- Regenerate the OpenAPI file: `uv --directory backend run python scripts/export_openapi.py`.

- [ ] **Step 5: Run tests to verify they pass**

Run: `uv --directory backend run pytest tests/unit tests/api tests/integration/clients -q && make lint`
Expected: PASS, lint clean. Frontend typecheck is not run in this task.

- [ ] **Step 6: Commit**

```bash
git add backend openapi.json
git commit -m "feat(search): validate pasted-note titles against TMDB and return extracted titles"
```

---

### Task 6: Frontend returns to catalog-only movie rows

**Files:**
- Modify: `frontend/src/adapters/outbound/api/generated/*` (regenerated)
- Modify: `frontend/src/domain/movie-search.ts`, `frontend/src/adapters/outbound/api/movie-search-mappers.ts`, `frontend/src/adapters/inbound/ui/MovieSearchResults.tsx`, `frontend/src/adapters/inbound/ui/MovieSearchRow.tsx`, `frontend/src/adapters/inbound/ui/useSearchMovies.ts`, `frontend/src/test-utils/fakes/movie-search.ts`
- Test: `frontend/src/adapters/outbound/api/movie-search-mappers.test.ts`, `frontend/src/domain/movie-search.test.ts`, `frontend/src/adapters/inbound/ui/MovieSearchResults.test.tsx`

**Interfaces:**
- Consumes: the regenerated `zSearchMoviesResponse` (Task 5 contract).
- Produces: `MovieSearchResult { query: string; movies: readonly MovieSearchCandidate[] }`. `ExtractedMovieTitle`, `MovieSearchItem`, `isCatalogMovie` and the `extractedTitle` fake are deleted. These were introduced in commits `450f195` and `5f45584`. Keep `isNoteQuery` and the 40 s deadline from those commits.

- [ ] **Step 1: Regenerate and write the failing tests**

Run `npm --prefix frontend run generate:api`. In `movie-search-mappers.test.ts`, replace the null-identity test with:

```ts
test('note response maps catalog rows and ignores extracted titles', () => {
  const result = mapMovieSearchResult({ query: 'q', movies: [row(1)], extracted_titles: ['Whiplash'] });
  expect(result).toEqual({ query: 'q', movies: [expect.objectContaining({ providerId: 1 })] });
});
test('typed response without extracted_titles parses', () => {
  expect(mapMovieSearchResult({ query: 'q', movies: [row(1)] }).movies).toHaveLength(1);
});
test('a row without provider identity is rejected', () => {
  expect(() => mapMovieSearchResult({ query: 'q', movies: [{ ...row(1), provider_id: null }] })).toThrow();
});
```

Delete the `isCatalogMovie` test and the "extracted titles render without actions" results test.

- [ ] **Step 2: Run to verify failure**

Run: `npm --prefix frontend run typecheck`
Expected: FAIL (`null` comparisons against the now non-null generated types; removed imports).

- [ ] **Step 3: Implement** by removing the union, the null branch, the no-action branch and its comment, and narrowing the types back to `MovieSearchCandidate`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `npm --prefix frontend test -- --runInBand && npm --prefix frontend run typecheck && npm --prefix frontend run lint`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add frontend
git commit -m "feat(web): show validated note results as standard movie rows"
```

---

### Task 7: End-to-end coverage, test caps and architecture notes

**Files:**
- Modify: `compose.test.yaml` (`LUMIERE_SESSION_PROVIDER_DAILY: 10`, `LUMIERE_SESSION_PROVIDER_TOTAL: 10`)
- Modify: `e2e/tests/search-people.spec.ts` (quota test: 10 succeed, the 11th is `500`, `count == 10`; rename it to "…before an eleventh provider dispatch")
- Modify: `e2e/tests/search-movie-note.spec.ts`
- Modify: `docs/architecture/search-movies.md`, `docs/architecture/search-people.md`

**Interfaces:**
- Consumes: the fixture server's `movieScenarios[query].results` / `.empty` / `.status` and `__counts.moviesByQuery` (existing `e2e/support/tmdb-server.ts`). `noteTitles` (the LLM fixture's default output) begins with The Truman Show, Whiplash, Parasite, Knives Out, Get Out, Interstellar, Black Swan.

- [ ] **Step 1: Rewrite the note e2e tests**

`pasted note shows validated rows with actions`:
- Scenarios:
  - Truman Show, Whiplash, Parasite and Black Swan each return one distinct movie object, built from `movieFixture`'s first result with its `id`, `title` and `release_date` overridden.
  - Knives Out returns `empty: true`.
  - Get Out returns `status: 500`.
  - Interstellar returns Whiplash's movie object (duplicate id).
- Assert:
  - The response is `200` with `movies` titles `['The Truman Show', 'Whiplash', 'Parasite', 'Black Swan']`.
  - `extracted_titles` equals `noteTitles.slice(0, 20)`.
  - Rows 0–3 contain those titles, and row 4 is absent.
  - Row 0 shows the `Add +` and `Seen?` buttons.
  - Adding row 0 (after waiting for persistence, following `save-movies.spec.ts`'s `persisted` pattern) shows `Added`.
  - Counts are `llmTotal: 1` and `movieTotal: 7`, with no `moviesByQuery` entry for `Prisoners` (title 10).

For the existing tests:
- The 2,000-code-point and slow-extraction tests add a `Whiplash` / `Parasite` scenario and assert with `toContainText`.
- The typed-search and gateway-failure tests stay as they are.

- [ ] **Step 2: Run e2e**

Run: `make test-e2e`
Expected: PASS, including `search-people.spec.ts` with the raised caps.

- [ ] **Step 3: Update the architecture notes**

- `search-movies.md`: the note flow (extract, then the first 7 searched through the shared gate within a 10 s phase, then top-result/order/dedupe, then rows saved) and the optional `extracted_titles`.
- `search-people.md`: searches now pass the shared TMDB gate (10/s, 10 in flight, FIFO, 429 cooldown).

- [ ] **Step 4: Commit**

```bash
git add compose.test.yaml e2e docs/architecture
git commit -m "test(e2e): cover validated note titles and document the shared TMDB gate"
```
