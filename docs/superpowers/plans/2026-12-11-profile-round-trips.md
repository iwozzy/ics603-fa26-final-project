# Profile Round Trips and Watchlist Payload Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Stop the watchlist query downloading movie embeddings, cut a profile request from six database round trips to five, and make pools reuse the most recently returned connection.

**Architecture:** Three independent persistence-adapter changes:
- the `MovieRow.embedding` mapping becomes deferred and raises if read;
- `PostgresProfileUnitOfWork` opens its connection with isolation and read-only execution options, which psycopg folds into BEGIN;
- `create_sessions` turns on LIFO pooling.

No application, domain or HTTP code changes.

**Tech Stack:** Python 3, SQLAlchemy 2.1 (asyncio), psycopg 3, pgvector, pytest.

**Spec:** `docs/superpowers/specs/2026-12-11-profile-round-trips-design.md`

**Status:** Approved December 11, 2026, after a reviewer read the design and this plan against the code.

## Global Constraints

- No new settings or dependencies.
- Keep the layering contracts: adapters do not import `lumiere.observability`, and the core stays framework-free (`make lint` runs `lint-imports`).
- `pool_pre_ping=True` stays. No `pool_recycle`.
- Profile reads keep their semantics: REPEATABLE READ, READ ONLY, one transaction for both reads.
- The embedding worker and timeline search keep reading and writing `movies.embedding` through hand-written SQL, unchanged.
- No connection-checkout span (non-goal).
- Commands run from the repo root. Unit tests: `uv --directory backend run pytest <path> -q`. Persistence tests need the throwaway database:
  - start it: `docker compose --env-file /dev/null -f compose.test.yaml up -d --wait postgres`
  - run: `LUMIERE_RUN_PERSISTENCE=1 uv --directory backend run pytest <path> -q`
  - stop it: `docker compose --env-file /dev/null -f compose.test.yaml down --volumes`

  `make test-integration` does all three for the whole suite.

## Review Focus

1. **Raw-SQL embedding readers and writers still work.** These are the worker's pending query and vector write, and timeline search's similarity filter. Task 1 runs their existing integration tests.
2. **Profile settings don't leak.** After a profile request, the next request on the same pooled connection must be READ COMMITTED and read-write again. Task 2 has an integration test.
3. **Failures while opening the profile connection clean up as before.** A database error rolls back, closes and reports `storage`. A cancellation invalidates the connection. Task 2 updates the unit tests.
4. **Watchlists keep listing correctly.** Undated movies and movies without an embedding must list with every field as before. Existing `test_list_maps_fields` and the ordering test cover this, and Task 1 adds the embedded case.
5. **LIFO keeps the pre-ping.** Spare connections now sit idle longer, so stale ones must still be caught at checkout. Task 3 asserts `pool_pre_ping` stays on.

Resolved from the spec's "left to the builder": no ORM write path reads `MovieRow.embedding`. `PostgresMoviesRepository.upsert_batch` is a Core `insert(MovieRow)` with no RETURNING, and `list_movies` is the only whole-entity `MovieRow` load in `backend/src`.

---

### Task 1: Defer `MovieRow.embedding`

**Files:**
- Modify: `backend/src/lumiere/adapters/outbound/persistence/models.py:117-119`
- Create: `backend/tests/unit/test_watchlist_repository.py`
- Test: `backend/tests/integration/persistence/test_watchlist.py` (add one test)

**Interfaces:**
- Consumes: nothing from other tasks.
- Produces: `MovieRow.embedding` mapped with `deferred=True, deferred_raiseload=True`. Reading the attribute on a loaded entity raises `sqlalchemy.exc.InvalidRequestError`.

- [ ] **Step 1: Write the failing unit test**

In `backend/tests/unit/test_watchlist_repository.py`, add a fake session whose `async execute(statement)` records the statement and returns an object whose `tuples()` returns `[]`.

```python
async def test_list_movies_does_not_select_embedding() -> None:
    session = RecordingSession()
    await PostgresWatchlistRepository(cast(AsyncSession, session)).list_movies(uuid4())
    sql = str(session.statements[0].compile(dialect=postgresql.dialect()))
    assert "movies.title" in sql
    assert "embedding" not in sql
```

- [ ] **Step 2: Run it and confirm it fails**

Run: `uv --directory backend run pytest tests/unit/test_watchlist_repository.py -q`
Expected: FAIL on `assert "embedding" not in sql`.

- [ ] **Step 3: Write the failing integration test**

Add `test_embedded_movie_lists_unchanged_and_embedding_is_not_loadable` to `backend/tests/integration/persistence/test_watchlist.py`:
1. `context = await seed(watchlist_uows, count=2)`, then `await SaveMovie(watchlist_uows).execute(identity(1), False, context)`.
2. In a unit of work, run `UPDATE movies SET embedding = array_fill(0.01::real, ARRAY[1536])::vector WHERE tmdb_id = 1` and commit.
3. In a new unit of work:
   - `listed = await uow.watchlist.list_movies(context.profile_id)`. Assert `[(m.provider_id, m.title, m.release_date) for m in listed] == [(1, "Movie 1", date(2013, 1, 1))]`.
   - `movie = await uow.session.scalar(select(MovieRow).where(MovieRow.tmdb_id == 1))`. Assert that `movie.embedding` raises `InvalidRequestError`, using `with pytest.raises(InvalidRequestError):`.

- [ ] **Step 4: Run it and confirm it fails**

Run, with the test database up: `LUMIERE_RUN_PERSISTENCE=1 uv --directory backend run pytest tests/integration/persistence/test_watchlist.py::test_embedded_movie_lists_unchanged_and_embedding_is_not_loadable -q`
Expected: FAIL. `pytest.raises` reports "DID NOT RAISE", because the embedding is still loaded with the entity.

- [ ] **Step 5: Mark the column deferred**

In `models.py`, add `deferred=True, deferred_raiseload=True` to the `mapped_column(...)` for `MovieRow.embedding`. Keep the type and `nullable=True`.

- [ ] **Step 6: Run both new tests and the embedding readers' tests**

Run:
- `uv --directory backend run pytest tests/unit/test_watchlist_repository.py -q`
- `LUMIERE_RUN_PERSISTENCE=1 uv --directory backend run pytest tests/integration/persistence/test_watchlist.py tests/integration/persistence/test_overview_embeddings.py tests/integration/persistence/test_embeddings_migration.py tests/integration/persistence/test_timeline_search.py -q`

Expected: all PASS.

- [ ] **Step 7: Commit**

```bash
git add backend/src/lumiere/adapters/outbound/persistence/models.py backend/tests/unit/test_watchlist_repository.py backend/tests/integration/persistence/test_watchlist.py
git commit -m "perf(db): defer movie embeddings so watchlist reads skip them"
```

---

### Task 2: Fold the profile isolation into BEGIN

**Files:**
- Modify: `backend/src/lumiere/adapters/outbound/persistence/profile_unit_of_work.py:24-35`
- Modify: `docs/architecture/save-movies.md:70`
- Test: `backend/tests/unit/test_profile_unit_of_work.py`
- Test: `backend/tests/integration/persistence/test_watchlist.py` (add one test; keep `test_profile_uow_is_repeatable_read_read_only` as it is)

**Interfaces:**
- Consumes: nothing from other tasks.
- Produces: `PostgresProfileUnitOfWork.__aenter__` calls `await self.session.connection(execution_options={"isolation_level": "REPEATABLE READ", "postgresql_readonly": True})` and no longer executes any statement itself.

- [ ] **Step 1: Update the unit tests to the new call**

In `test_profile_unit_of_work.py`:
- Give `FailingSession` an `async connection(self, execution_options=None)` method. It records `"connection"` in `calls`, stores `execution_options` on `self.options`, and raises `self.error`.
- Update the two existing tests' expected calls to `["begin", "connection", "rollback", "close"]` and `["begin", "connection", "invalidate"]`. Rename `test_failed_isolation_statement_...` to `test_failed_connection_...` and `test_cancelled_isolation_statement_...` to `test_cancelled_connection_...`.
- Add a success-path test using a session whose `connection` succeeds:

```python
async def test_opens_connection_with_snapshot_options_and_runs_no_statement() -> None:
    session = RecordingSession()  # connection() succeeds; execute() would record "execute"
    async with PostgresProfileUnitOfWork(factory(session)):
        pass
    assert session.options == {"isolation_level": "REPEATABLE READ", "postgresql_readonly": True}
    assert "execute" not in session.calls
```

- [ ] **Step 2: Run them and confirm they fail**

Run: `uv --directory backend run pytest tests/unit/test_profile_unit_of_work.py -q`
Expected: FAIL. The calls show `"execute"` instead of `"connection"`, and `session.options` was never set.

- [ ] **Step 3: Write the failing integration test**

Add `test_profile_snapshot_does_not_leak_to_next_checkout` to `test_watchlist.py`:
- Request the `uows` fixture so the database is migrated and the test skips outside `make test-integration`.
- Build its own engine with `create_async_engine(TEST_DATABASE_URL, pool_size=1, max_overflow=0)` and `async_sessionmaker(engine, expire_on_commit=False)`. Import `TEST_DATABASE_URL` from `tests.integration.persistence.conftest`.
- Inside `PostgresProfileUnitOfWork(factory)`, record `SELECT pg_backend_pid()`.
- Then, inside `PostgresAccessUnitOfWork(factory)`, assert:
  - `pg_backend_pid()` is the same as before;
  - `SHOW transaction_isolation` is `"read committed"`;
  - `SHOW transaction_read_only` is `"off"`.
- Dispose the engine in `finally`.

- [ ] **Step 4: Run it**

Run: `LUMIERE_RUN_PERSISTENCE=1 uv --directory backend run pytest tests/integration/persistence/test_watchlist.py::test_profile_snapshot_does_not_leak_to_next_checkout -q`
Expected: PASS before the change, because `SET TRANSACTION` is transaction-scoped. This pins the behavior the change must keep. It is not a failing test.

- [ ] **Step 5: Replace `SET TRANSACTION` with the execution options**

In `PostgresProfileUnitOfWork.__aenter__`, swap the `session.execute(text("SET TRANSACTION ..."))` call for the `session.connection(execution_options=...)` call above. Keep the surrounding `try`/`except BaseException` cleanup exactly as it is, and drop the now-unused `text` import.

In `docs/architecture/save-movies.md:70`, replace "which issues `SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY` first" with "which opens its connection with REPEATABLE READ and read-only execution options, sent as part of BEGIN".

- [ ] **Step 6: Run unit and persistence tests**

Run:
- `uv --directory backend run pytest tests/unit/test_profile_unit_of_work.py -q`
- `LUMIERE_RUN_PERSISTENCE=1 uv --directory backend run pytest tests/integration/persistence/test_watchlist.py -q`

Expected: all PASS, including the unchanged `test_profile_uow_is_repeatable_read_read_only`.

- [ ] **Step 7: Commit**

```bash
git add backend/src/lumiere/adapters/outbound/persistence/profile_unit_of_work.py backend/tests/unit/test_profile_unit_of_work.py backend/tests/integration/persistence/test_watchlist.py docs/architecture/save-movies.md
git commit -m "perf(db): open profile snapshot in BEGIN instead of SET TRANSACTION"
```

---

### Task 3: LIFO connection pools

**Files:**
- Modify: `backend/src/lumiere/adapters/outbound/persistence/session.py:12-19`
- Test: `backend/tests/unit/test_pools.py` (add one test)

**Interfaces:**
- Consumes: nothing from other tasks.
- Produces: every engine from `create_sessions(url, *, pool_size, max_overflow)` has a LIFO pool with pre-ping on. The signature is unchanged.

- [ ] **Step 1: Write the failing test**

The design asks for the check least tied to SQLAlchemy internals. So intercept `create_async_engine` and check the settings it receives, the same way `test_duplicate_name_does_not_create_an_engine` intercepts `create_sessions`:

```python
def test_create_sessions_reuses_newest_connection_and_keeps_pre_ping(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    received: dict[str, object] = {}

    def fake_engine(url: str, **kwargs: object) -> AsyncEngine:
        received.update(kwargs)
        return cast(AsyncEngine, AsyncMock())

    monkeypatch.setattr(session, "create_async_engine", fake_engine)
    session.create_sessions("postgresql+psycopg://unused@127.0.0.1:1/unused")
    assert received["pool_use_lifo"] is True
    assert received["pool_pre_ping"] is True
```

`session` is `lumiere.adapters.outbound.persistence.session`.

- [ ] **Step 2: Run it and confirm it fails**

Run: `uv --directory backend run pytest tests/unit/test_pools.py -q`
Expected: FAIL with `KeyError: 'pool_use_lifo'`.

- [ ] **Step 3: Turn on LIFO**

Add `pool_use_lifo=True` to the `create_async_engine(...)` call in `create_sessions`.

- [ ] **Step 4: Run it and confirm it passes**

Run: `uv --directory backend run pytest tests/unit/test_pools.py -q`
Expected: PASS.

- [ ] **Step 5: Run the full checks**

Run, from the repo root:
- `make lint`
- `make test`
- `make test-integration`

Expected: all pass with no new warnings.

- [ ] **Step 6: Commit**

```bash
git add backend/src/lumiere/adapters/outbound/persistence/session.py backend/tests/unit/test_pools.py
git commit -m "perf(db): reuse the most recently returned pooled connection first"
```
