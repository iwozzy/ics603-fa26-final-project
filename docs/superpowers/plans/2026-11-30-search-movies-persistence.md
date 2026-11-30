# Movie Search Persistence Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Persist the up-to-seven movies selected by each backend Movies title search into the existing `movies` table, asynchronously and best-effort, exactly as people search persists people.

**Architecture:** Extract the bounded queue/dispatch/retry/shutdown machinery from `PeopleWriter` into a generic `BatchWriter`; people and movies each get an instance, a named pool, and a telemetry span. `SearchMovies` enqueues its selection; a Postgres repository upserts each batch in one `INSERT … ON CONFLICT (tmdb_id) DO UPDATE`. `movies.release_date` becomes nullable and the Timeline excludes undated movies.

**Tech Stack:** Python 3.13, FastAPI, async SQLAlchemy + psycopg, Alembic, PostgreSQL, pytest, ruff, pyrefly, import-linter.

**Spec:** `docs/superpowers/specs/2026-11-30-search-movies-persistence-design.md`

## Global Constraints

- Search never waits for, or fails because of, a movie write; enqueue exceptions are swallowed.
- Movie writer bounds equal people: 1,024 outstanding batches, 10 concurrent, 5 s attempt timeout, 3 attempts, 1 s retry delay, 5 s shutdown drain.
- `movie_writer` pool: 5 connections + 5 overflow, instrumented like the other pools.
- One SQL statement per batch. On conflict overwrite `title`, `overview`, `tmdb_poster_path`, `release_date` from `EXCLUDED` (nulls included). Never write `id` or `tmdb_last_credits_hydration`. Dedupe by TMDB ID keeping the first in provider order; sort by `tmdb_id`.
- Stored poster is the bare path from `tmdb_people.mapper.profile_path()` (e.g. `"/abc123.jpg"`) or null — never a host or size prefix.
- Stored `release_date` is the exact real `YYYY-MM-DD` date when valid, otherwise null.
- Movie search HTTP response bodies, headers, quotas, deadlines, and OpenAPI stay byte-identical; `make generate` produces no diff.
- Search writes only `movies`; never `people` or `credits`.
- Telemetry span `movies.persistence` carries only `event_kind`, `outstanding`, `in_flight`, `attempt`, `duration_ms`.
- `lumiere.domain` / `lumiere.application` import no SQLAlchemy, HTTP, or provider DTO modules (`lint-imports`).
- Run commands from the repo root. Unit: `uv --directory backend run pytest <paths> -q`. Persistence integration needs `make test-integration` (disposable Postgres); a single file can be run with `LUMIERE_RUN_PERSISTENCE=1` while that compose service is up.

## Review Focus

1. A search returns a hydrated movie with a missing/malformed date → stored date becomes null and the movie leaves every Timeline (owner-accepted); existing credits still reference the row. Pinned in Task 4 (repository) and Task 2 (Timeline).
2. Two concurrent batches containing the same TMDB IDs in opposite provider order → both commit without deadlock and IDs stay stable. Pinned in Task 4.
3. Movie writer full, stopped, or raising → search still returns its results unchanged. Pinned in Task 5.
4. Shutdown with movie batches in flight → container waits for the movie writer before disposing pools; one writer's close error doesn't skip the others. Pinned in Task 5.
5. A burst of movie batches saturating the movie writer → people writes still accepted (independent capacity). Pinned in Task 1.

---

### Task 1: Extract a generic `BatchWriter` from `PeopleWriter`

**Files:**
- Create: `backend/src/lumiere/application/batch_writer.py`
- Create: `backend/src/lumiere/application/ports/persistence.py`
- Modify: `backend/src/lumiere/application/people_writer.py` (whole file becomes a thin subclass)
- Modify: `backend/src/lumiere/application/ports/people.py:29-35` (`PeopleWriteEvent`)
- Test: `backend/tests/unit/application/test_batch_writer.py`

**Interfaces:**
- Produces:
  - `ports/persistence.py`: `@dataclass(frozen=True) class WriteEvent` with exactly today's `PeopleWriteEvent` fields (`kind: Literal['accepted','dropped','started','succeeded','retry','failed']`, `outstanding: int`, `in_flight: int`, `attempt: int = 0`, `duration_ms: int = 0`); `class BatchUnitOfWork(Protocol)` with `__aenter__ -> Self`, `__aexit__(...) -> None`, `async commit() -> None`.
  - `ports/people.py`: `PeopleWriteEvent = WriteEvent` (alias, so existing imports keep working).
  - `batch_writer.py`: `class BatchWriter[T, U: BatchUnitOfWork]` with `__init__(self, uow_factory: Callable[[], U], persist: Callable[[U, tuple[T, ...]], Awaitable[None]], *, name: str, max_pending: int = 1024, max_concurrent: int = 10, attempt_timeout: float = 5, max_attempts: int = 3, retry_delay: float = 1, shutdown_timeout: float = 5, report: Callable[[WriteEvent], None] | None = None)`. Public surface identical to today's `PeopleWriter`: `uow_factory` attribute, `outstanding`, `in_flight`, `start()`, `enqueue(batch: tuple[T, ...]) -> bool`, `drain()`, `close()`. Task names `f'{name}-dispatcher'`, `f'{name}-batch'`, `f'{name}-close'`; bounds error `ValueError(f'{name} writer bounds must be positive')`. Each attempt: `async with uow_factory() as uow: await persist(uow, batch); await uow.commit()`.
  - `people_writer.py`: `class PeopleWriter(BatchWriter[PersonSummary, PeopleUnitOfWork])` whose `__init__` keeps today's exact keyword parameters and defaults (`test_people_writer.py:81` inspects `signature(PeopleWriter)`), and passes `name='people'` and a persist that calls `uow.people.upsert_batch(batch)`.

- [ ] **Step 1: Write the failing tests** in `test_batch_writer.py`, using a small in-file fake unit-of-work factory (records attempts/commits; its persist can block on an `asyncio.Event` or raise queued errors):

```python
async def test_task_names_follow_writer_name() -> None:
    # writer = BatchWriter(fake, persist_blocking, name='sample', shutdown_timeout=.01)
    # while one batch is blocked inside persist:
    names = {t.get_name() for t in asyncio.all_tasks()}
    assert {'sample-dispatcher', 'sample-batch'} <= names
    # after await writer.close():
    assert not [t for t in asyncio.all_tasks() if t.get_name().startswith('sample-')]

async def test_independent_writers_do_not_share_capacity() -> None:
    # a = BatchWriter(..., name='a', max_pending=1), b = BatchWriter(..., name='b', max_pending=1); both started
    # a's single batch blocked in persist
    assert not a.enqueue((2,))
    assert b.enqueue((1,))

async def test_each_attempt_uses_fresh_unit_of_work_and_persist() -> None:
    # persist raises RuntimeError once, then succeeds; retry_delay=0
    await writer.drain()
    assert fake.attempts == 2 and fake.commits == 1
    assert persisted_batches == [(1, 2), (1, 2)]

def test_bounds_error_names_writer() -> None:
    with pytest.raises(ValueError, match='sample writer bounds must be positive'):
        BatchWriter(fake, persist, name='sample', max_pending=0)
```

- [ ] **Step 2: Run to verify failure**

Run: `uv --directory backend run pytest tests/unit/application/test_batch_writer.py -q`
Expected: FAIL — `ModuleNotFoundError: lumiere.application.batch_writer`.

- [ ] **Step 3: Implement** `ports/persistence.py`, `batch_writer.py` (move the body of today's `PeopleWriter` verbatim, replacing the people-specific line with `persist` and the literal names with `name`), the `PeopleWriter` subclass, and the `PeopleWriteEvent` alias.

- [ ] **Step 4: Run new and existing people tests**

Run: `uv --directory backend run pytest tests/unit/application/test_batch_writer.py tests/unit/application/test_people_writer.py tests/unit/test_people_lifecycle.py tests/unit/test_observability.py -q`
Expected: PASS with no edits to the existing people test files.

- [ ] **Step 5: Lint**

Run: `make lint`
Expected: ruff, pyrefly, lint-imports all clean.

- [ ] **Step 6: Commit**

```bash
git add backend/src/lumiere/application/batch_writer.py backend/src/lumiere/application/ports/persistence.py backend/src/lumiere/application/people_writer.py backend/src/lumiere/application/ports/people.py backend/tests/unit/application/test_batch_writer.py
git commit -m "refactor: extract generic background batch writer from PeopleWriter"
```

---

### Task 2: Nullable `movies.release_date` and dated-only Timeline

**Files:**
- Create: `backend/migrations/versions/0011_nullable_movie_release_date.py`
- Modify: `backend/src/lumiere/adapters/outbound/persistence/models.py:84` (`MovieRow.release_date`)
- Modify: `backend/src/lumiere/adapters/outbound/persistence/timeline_repository.py:16-23` (`_ELIGIBLE`)
- Test: `backend/tests/integration/persistence/test_movies_migration.py`, `backend/tests/integration/persistence/test_timeline.py`

**Interfaces:**
- Produces: revision `"0011_nullable_movie_release_date"` (down revision `"0010_movies_credits"`); `MovieRow.release_date: Mapped[date | None]` (`nullable=True`). Timeline domain types are unchanged.

- [ ] **Step 1: Write the failing tests**

In `test_movies_migration.py`:

```python
async def test_release_date_nullable_roundtrip(uows) -> None:
    # load revision "0011_nullable_movie_release_date"; assert down_revision == "0010_movies_credits"
    # at head (sync, via session.run_sync / Operations.context like the existing roundtrip test):
    #   INSERT INTO movies(tmdb_id, title) VALUES (1, 'Undated') succeeds; column 'release_date' nullable is True
    #   inside connection.begin_nested(): revision.module.downgrade() raises IntegrityError (NOT NULL violation); roll back the savepoint
    #   undated row still present (downgrade never deletes data)
    #   DELETE the undated row; downgrade() succeeds; column nullable is False
    #   upgrade() again; column nullable is True
```

In `test_timeline.py` (reuse `seed_owners`, `seed_movies`, `PAST`, `FUTURE`):

```python
async def test_undated_followed_movie_never_enters_windows_or_flags(timeline_uows) -> None:
    # seed owner; dated = seed_movies(uow, PAST); add MovieRow(tmdb_id=99, title='Undated', release_date=None)
    # with CreditRow credited to followed person 1; flush
    window = await uow.timeline.read(owner.profile_id, TimelineSelection('initial', 20))
    assert [m.id for m in window.items] == dated
    assert not window.has_newer and not window.has_older
    window = await uow.timeline.read(owner.profile_id, TimelineSelection('future_boundary', 20, boundary_date=PAST))
    assert list(window.items) == []
```

- [ ] **Step 2: Run to verify failure**

Run: `make test-integration`
Expected: the new migration test fails (revision missing); the Timeline test fails on insert (`NOT NULL` violation).

- [ ] **Step 3: Implement** the migration (`op.alter_column("movies", "release_date", nullable=True)`; downgrade sets `nullable=False` and is allowed to fail — no deletes), the model change, and prefix `_ELIGIBLE` with `movies.release_date IS NOT NULL AND` so every scan and availability probe inherits it.

- [ ] **Step 4: Run to verify pass**

Run: `make test-integration`
Expected: PASS, including all existing Timeline, filmography, and migration tests.

- [ ] **Step 5: Commit**

```bash
git add backend/migrations/versions/0011_nullable_movie_release_date.py backend/src/lumiere/adapters/outbound/persistence/models.py backend/src/lumiere/adapters/outbound/persistence/timeline_repository.py backend/tests/integration/persistence/test_movies_migration.py backend/tests/integration/persistence/test_timeline.py
git commit -m "feat: allow undated movies and keep them off the timeline"
```

---

### Task 3: Carry the exact release date and poster path on search candidates

**Files:**
- Modify: `backend/src/lumiere/domain/movie_search.py`
- Modify: `backend/src/lumiere/adapters/outbound/clients/tmdb_movies/mapper.py`
- Modify: `backend/tests/fakes/movie_search.py` (`sample_movie`)
- Modify: `backend/tests/api/conftest.py:57` (sample includes storage fields)
- Test: `backend/tests/integration/clients/test_tmdb_movies.py`

**Interfaces:**
- Produces: `MovieSearchCandidate` gains, appended after `overview`, `release_date: date | None = None` and `provider_poster_path: str | None = None` (mirrors `PersonSummary.provider_profile_path`). `release_year` and `poster_image_url` remain and must equal `release_date.year` / `"https://image.tmdb.org/t/p/w92" + provider_poster_path` when present. `sample_movie(...)` gains keyword args `release_date` and `provider_poster_path` (default `None`).

- [ ] **Step 1: Extend the client tests**

```python
# test_movie_fixture_order_metadata_and_request: add
assert movies[0].release_date == date(2013, 6, 27)
assert movies[0].provider_poster_path == '/ls6zswrOZVhCXQBh96DlbnLBajM.jpg'
assert movies[5].provider_poster_path is None

# test_movie_required_strict_optional_tolerant: parametrize with the expected date too
# ('2024-02-29', 2024, date(2024, 2, 29)), ('9999-12-31', 9999, date(9999, 12, 31)), every invalid case -> None
assert all(m.release_date == want_date and m.provider_poster_path is None for m in result.movies)

# test_movie_optional_poster_and_overview: add a parametrized `stored` column
# '/a.jpg','a.jpg','//a.jpg' -> '/a.jpg'; every rejected case -> None
assert movies[0].provider_poster_path == stored
```

In `tests/api/conftest.py`, build the API sample with `release_date=date(2013, 6, 27), provider_poster_path='/a.jpg'` so the existing key-set assertion in `tests/api/test_movies.py::test_success_and_empty_success_headers` proves storage fields never reach the response.

- [ ] **Step 2: Run to verify failure**

Run: `uv --directory backend run pytest tests/integration/clients/test_tmdb_movies.py tests/api/test_movies.py -q`
Expected: FAIL — unknown fields `release_date` / `provider_poster_path`.

- [ ] **Step 3: Implement** the two domain fields and in the mapper parse the date once (same exact-round-trip rule as today's `release_year`) and the path once via `profile_path()`, deriving year and URL from them.

- [ ] **Step 4: Run to verify pass, and contract unchanged**

Run: `uv --directory backend run pytest tests/integration/clients/test_tmdb_movies.py tests/api tests/unit -q && make generate && git status --porcelain`
Expected: tests PASS; `git status` lists only this task's files (no generated OpenAPI/TypeScript changes).

- [ ] **Step 5: Commit**

```bash
git add backend/src/lumiere/domain/movie_search.py backend/src/lumiere/adapters/outbound/clients/tmdb_movies/mapper.py backend/tests/fakes/movie_search.py backend/tests/api/conftest.py backend/tests/integration/clients/test_tmdb_movies.py
git commit -m "feat: retain exact release date and poster path on movie candidates"
```

---

### Task 4: Movie persistence ports and single-statement Postgres upsert

**Files:**
- Create: `backend/src/lumiere/application/ports/movies.py`
- Create: `backend/src/lumiere/adapters/outbound/persistence/movies_repository.py`
- Create: `backend/src/lumiere/adapters/outbound/persistence/movies_unit_of_work.py`
- Modify: `backend/tests/integration/persistence/conftest.py` (add `movies_uows` fixture like `people_uows`)
- Test: `backend/tests/integration/persistence/test_movies.py`

**Interfaces:**
- Consumes: `MovieSearchCandidate.release_date`, `.provider_poster_path` (Task 3); nullable `MovieRow.release_date` (Task 2).
- Produces (`ports/movies.py`, mirroring `ports/people.py`): `MoviesRepository.upsert_batch(movies: tuple[MovieSearchCandidate, ...]) -> None`; `MoviesUnitOfWork` (attribute `movies: MoviesRepository`, async context manager, `commit`, `rollback`); `MoviesUnitOfWorkFactory.__call__() -> MoviesUnitOfWork`; `MoviesPersistenceQueue.enqueue(movies: tuple[MovieSearchCandidate, ...]) -> bool`. Adapters: `PostgresMoviesRepository(session)`, `PostgresMoviesUnitOfWork(PostgresUnitOfWork)` binding `self.movies` in `__aenter__`.

- [ ] **Step 1: Write the failing tests** (model on `test_people.py`; use `sample_movie` from Task 3):

```python
async def test_batch_is_one_insert_statement_sorted_and_deduplicated(movies_uows) -> None:
    # capture before_cursor_execute as test_people.py does
    # upsert (sample_movie(2, title='First'), sample_movie(1), sample_movie(2, title='Second'))
    assert len(statements) == 1 and 'INSERT INTO movies' in statements[0]
    # rows: tmdb_id 1 and 2; tmdb_id 2 title == 'First'

async def test_conflict_overwrites_every_summary_field_including_nulls(movies_uows) -> None:
    # seed MovieRow(tmdb_id=122906, title='Old', overview='Old', tmdb_poster_path='/old.jpg',
    #   release_date=date(2013, 6, 27), tmdb_last_credits_hydration=stamp) + a person + CreditRow on it
    # upsert sample_movie(122906, title='New', overview=None, release_date=None, provider_poster_path=None)
    # row id unchanged; title == 'New'; overview, tmdb_poster_path, release_date all None
    # tmdb_last_credits_hydration == stamp; credit still references the same movie id

async def test_insert_stores_bare_path_and_exact_date(movies_uows) -> None:
    # upsert sample_movie(7, release_date=date(2024, 2, 29), provider_poster_path='/a.jpg')
    # stored tmdb_poster_path == '/a.jpg'; release_date == date(2024, 2, 29)

async def test_overlapping_batches_in_opposite_order_both_commit(movies_uows) -> None:
    # two concurrent uows: (1, 2, 3) and (3, 2, 1); asyncio.gather both upsert+commit
    # exactly three rows, no exception

async def test_empty_batch_issues_no_statement(movies_uows) -> None: ...

async def test_non_tmdb_provider_is_rejected(movies_uows) -> None:
    # ValueError('unsupported provider') for a candidate whose provider is not TMDB
```

- [ ] **Step 2: Run to verify failure**

Run: `make test-integration`
Expected: FAIL — missing `movies_uows` / modules.

- [ ] **Step 3: Implement** ports and adapters. Use SQLAlchemy `insert(MovieRow).values([...]).on_conflict_do_update(index_elements=[MovieRow.tmdb_id], set_={...from excluded})` as `people_repository.py` does (or a `jsonb_to_recordset` text statement); `set_` contains exactly `title`, `overview`, `tmdb_poster_path`, `release_date`.

- [ ] **Step 4: Run to verify pass**

Run: `make test-integration && make lint`
Expected: PASS; lint clean.

- [ ] **Step 5: Commit**

```bash
git add backend/src/lumiere/application/ports/movies.py backend/src/lumiere/adapters/outbound/persistence/movies_repository.py backend/src/lumiere/adapters/outbound/persistence/movies_unit_of_work.py backend/tests/integration/persistence/conftest.py backend/tests/integration/persistence/test_movies.py
git commit -m "feat: upsert searched movie batches in one statement"
```

---

### Task 5: Search offers results to a running `MoviesWriter`

**Files:**
- Create: `backend/src/lumiere/application/movies_writer.py`
- Modify: `backend/src/lumiere/application/use_cases/search_movies.py`
- Modify: `backend/src/lumiere/observability.py:225-228` (add `record_movies_write`)
- Modify: `backend/src/lumiere/bootstrap.py` (`AppContainer`, `build_container`)
- Modify: `backend/tests/fakes/movie_search.py` (add `FakeMoviesQueue`, `ControlledMoviesPersistence`)
- Modify (constructor update only — pass `FakeMoviesQueue()`): every `SearchMovies(` call in `tests/api/conftest.py`, `tests/integration/clients/test_tmdb_movies.py`, `tests/unit/test_accounting_lifecycle.py`, `tests/unit/test_filmography_lifecycle.py`, `tests/unit/test_movie_search_runtime.py`, `tests/unit/test_observability.py`
- Test: `backend/tests/unit/application/test_search_movies.py`, `backend/tests/unit/test_people_lifecycle.py`, `backend/tests/unit/test_observability.py`, `backend/tests/integration/persistence/test_movie_search.py`

**Interfaces:**
- Consumes: `BatchWriter`, `WriteEvent` (Task 1); `MoviesPersistenceQueue`, `MoviesUnitOfWork`, `PostgresMoviesUnitOfWork` (Task 4).
- Produces:
  - `SearchMovies.__init__(self, catalog: MovieCatalog, admission: UsageAdmission, clock: Clock, movies_queue: MoviesPersistenceQueue)`, stored as `self.movies_queue`.
  - `class MoviesWriter(BatchWriter[MovieSearchCandidate, MoviesUnitOfWork])` with the same keyword parameters/defaults as `PeopleWriter`, `name='movies'`, persist → `uow.movies.upsert_batch(batch)`.
  - `record_movies_write(event: WriteEvent) -> None` emitting span `movies.persistence`.
  - `AppContainer` gains a final field `movies_writer: MoviesWriter`; pool name `"movie_writer"`.
  - Test fakes: `FakeMoviesQueue(accepted: bool = True, error: Exception | None = None)` with `.batches`, same shape as `FakePeopleQueue`; `ControlledMoviesPersistence`, the movie counterpart of `ControlledPeoplePersistence` (callable UoW factory, `active_session_tokens`, per-ID `barrier`/`entry` events) — only the parts the lifecycle tests use.

- [ ] **Step 1: Write the failing use-case tests** in `test_search_movies.py`:

```python
async def test_selected_movies_are_offered_once(context) -> None:
    candidates = tuple(sample_movie(i + 1) for i in range(10))
    queue = FakeMoviesQueue()
    result = await SearchMovies(FakeMovieCatalog(candidates), FakeAdmission(), FakeClock(), queue).execute('Title', context)
    assert queue.batches == [candidates[:7]] and result.movies == candidates[:7]

async def test_empty_result_offers_nothing(context) -> None:
    # FakeMovieCatalog(()) -> queue.batches == []

@pytest.mark.parametrize('queue', [FakeMoviesQueue(accepted=False), FakeMoviesQueue(error=RuntimeError('full'))])
async def test_queue_rejection_or_error_never_fails_search(context, queue) -> None:
    # result.movies == the selected candidates

# extend the existing invalid-query, rejected-admission, and provider-failure tests:
assert queue.batches == []
```

- [ ] **Step 2: Write the failing wiring tests**

`test_observability.py` — copy `test_people_events_are_sanitized_and_reporter_outage_is_contained` for `record_movies_write` / span `movies.persistence`, with the same attribute assertions.

`test_people_lifecycle.py`:
- `container_for` builds `MoviesWriter(ControlledMoviesPersistence(), shutdown_timeout=.03)`, passes it as the `SearchMovies` queue and as the last `AppContainer` argument; `PoolsProbe.close` also asserts there are no active movie sessions.
- `test_runtime_assigns_distinct_named_factories_and_instruments_all`: add `movies = container.pools.get('movie_writer')`; assert four distinct engines; `engines ==` the application, people, hydration, movies sync engines in that order; `container.movies_writer.uow_factory().factory is movies.sessions`; `container.services.search_movies.inner.movies_queue is container.movies_writer` (`.inner` unwraps `ObservedMoviesSearch`); include `movies` in the 5 / 5 / 0 pool loop.
- New `test_blocked_movie_write_does_not_block_people_or_shutdown`: a movie batch blocked in persist; a people enqueue is still accepted; `await container.close()` completes and the pools probe sees no active movie session when it closes.
- Extend `test_one_writer_close_error_does_not_skip_other_cleanup` so a failing `movies_writer.close()` still closes admission, the people writer, the client, and pools.

`test_movie_search.py`: rename `test_movie_search_leaves_catalog_rows_unchanged` → `test_movie_search_offers_selection_without_writing_catalog_rows`, pass a `FakeMoviesQueue`, keep the unchanged-snapshot and counter assertions, and add `assert [[m.provider_id for m in b] for b in queue.batches] == [[122906, 593954]] * 2`.

- [ ] **Step 3: Run to verify failure**

Run: `uv --directory backend run pytest tests/unit/application/test_search_movies.py tests/unit/test_people_lifecycle.py tests/unit/test_observability.py -q`
Expected: FAIL — `SearchMovies` takes no queue; `MoviesWriter`, `record_movies_write`, `movie_writer` pool missing.

- [ ] **Step 4: Implement.** `SearchMovies`: after `selected = movies[:7]`, if non-empty call `self.movies_queue.enqueue(selected)` inside `try/except Exception: pass` (same comment as `SearchPeople`). `MoviesWriter`. `record_movies_write` sharing a private helper with `record_people_write`. `build_container`: register and instrument `movie_writer` after `movie_hydration`; build `MoviesWriter(movies_uows, report=record_movies_write)`; pass it to `SearchMovies` and `AppContainer`. `startup()` starts it after the people writer; `_close_resources` gathers `admission.close()`, `people_writer.close()`, `movies_writer.close()`. Update the listed constructor calls.

- [ ] **Step 5: Run to verify pass**

Run: `make test && make lint`
Expected: PASS; ruff, pyrefly, lint-imports clean.

- [ ] **Step 6: Commit**

```bash
git add backend/src/lumiere/application/movies_writer.py backend/src/lumiere/application/use_cases/search_movies.py backend/src/lumiere/observability.py backend/src/lumiere/bootstrap.py backend/tests
git commit -m "feat: offer movie search results to a bounded background writer"
```

---

### Task 6: End-to-end persistence pipeline and architecture docs

**Files:**
- Test: `backend/tests/integration/persistence/test_movies_pipeline.py`
- Modify: `docs/architecture/search-movies.md`
- Create: `docs/architecture/search-movies-async-persistence.md`

**Interfaces:**
- Consumes: `MoviesWriter` (Task 5), `PostgresMoviesUnitOfWork` (Task 4), `SearchMovies(..., movies_queue)` (Task 5).

- [ ] **Step 1: Write the pipeline test** (modelled on `test_people_pipeline.py`, fixture `docs/samples/api/tmdb/v3/search/movie.json`):

```python
async def test_real_provider_to_movie_writer_pool_pipeline(uows) -> None:
    # registry.register('movie_writer', TEST_DATABASE_URL); MoviesWriter over PostgresMoviesUnitOfWork; start
    # pre-seed MovieRow(tmdb_id=122906, title='Stale', release_date=date(2000, 1, 1), tmdb_last_credits_hydration=stamp)
    # SearchMovies(TMDBMovieCatalog(mock client), FakeAdmission(), FakeClock(), writer).execute('About Time', ...); await writer.drain()
    assert set(rows) == {122906, 593954, 22494, 1839678, 763957, 1360882, 1624269}
    # 122906: same id as pre-seeded, title 'About Time', release_date date(2013, 6, 27),
    #         tmdb_poster_path '/ls6zswrOZVhCXQBh96DlbnLBajM.jpg', tmdb_last_credits_hydration == stamp
    # 1360882: tmdb_poster_path is None
    # repeat the search and drain: {tmdb_id: id} unchanged
```

- [ ] **Step 2: Run it**

Run: `make test-integration`
Expected: PASS (it exercises Tasks 1–5 together; a failure here is a bug in those tasks, not in this test).

- [ ] **Step 3: Update architecture docs.** In `search-movies.md`, replace the sentences saying movie search has no persistence queue, movie repository, or catalog writer and never creates or updates movie rows, and link to the new note. The note covers: best-effort `MoviesWriter` on the `movie_writer` pool (5 + 5); bounds as people; a one-statement upsert overwriting title, overview, poster path, and release date (nulls included); bare poster path; never people/credits; undated rows excluded from the Timeline; the same loss cases as people; and a link to the approved spec.

- [ ] **Step 4: Full verification**

Run: `make test && make lint && make test-integration && make generate && git status --porcelain`
Expected: all PASS; lint clean; `git status` shows only the pipeline test and the two docs (no generated-artifact diff).

- [ ] **Step 5: Commit**

```bash
git add backend/tests/integration/persistence/test_movies_pipeline.py docs/architecture/search-movies.md docs/architecture/search-movies-async-persistence.md
git commit -m "test: verify movie search persistence end to end; document architecture"
```
