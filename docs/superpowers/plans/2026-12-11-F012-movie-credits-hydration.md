# F012 Movie Credits Hydration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A background worker that fetches each stored movie's details and credits from TMDB in batches of 10 and writes people, movies and credits in one SQL statement per batch.

**Architecture:** `MovieCreditsWorker` copies `OverviewEmbeddingWorker`'s run-requested loop. It fetches through the shared `ProviderDispatch`, whose `context` becomes optional (`None` = no quota charge). A new `tmdb_movie_credits` client mirrors `tmdb_filmography`. A new repository holds the batch selection and a single data-modifying-CTE upsert. Bootstrap wakes the worker at startup, on filmography completion and on watchlist save.

**Tech Stack:** Python 3.13, asyncio, httpx, pydantic (adapters only), SQLAlchemy async + psycopg, PostgreSQL JSONB, Alembic, pytest, logfire spans via `lumiere.observability`.

**Spec:** `docs/superpowers/specs/2026-12-11-F012-movie-credits-hydration-design.md`

## Global Constraints

- Batch size 10; cast limit 14; refresh window 7 days; strike limit 3; up to 3 fetch attempts with a 1 s delay; 5 s attempt timeout; 5 s transaction timeout; 10 MiB response cap.
- Crew jobs (compared after `strip().lower()`): Director, Co-Director, Director of Photography, Still Photographer, Colorist, Editor, Costume Designer, Costume Design, Art Direction, Set Designer, Storyboard Artist, Graphic Designer, Original Music Composer, Original Film Writer, Original Story, Screenplay, Writer, Software Engineer, Supervising Animator, Master Lighting Artist, Music Director, Story Artist, Lead Character Designer, Animation Department Coordinator, Producer.
- Background requests charge no guest, IP or global quota and no per-minute admission. They still obey the gate's rate, in-flight, cooldown and shutdown deadline.
- Nothing is deleted. People upserts touch only `name` and `tmdb_profile_path`.
- The worker never wakes the embeddings worker. Movie search writes never wake this worker.
- `lumiere.application` and `lumiere.domain` import no frameworks (import-linter "Framework-free core"); keep layer direction (`make lint` runs `lint-imports`).
- Lint before every commit, from `backend/`: `uv run ruff format src tests migrations && uv run ruff check src tests migrations && uv run pyrefly check && uv run lint-imports`.

## Review Focus

1. **The same person twice in one batch.** For example, director and writer of one movie, or cast in two movies of the batch. The statement must succeed, not fail with "ON CONFLICT DO UPDATE command cannot affect row a second time". Test in Task 4.
2. **A person who already exists from filmography or people search.** Their `known_for_department`, `known_for` and `tmdb_last_movies_hydration` stay unchanged. Test in Task 4.
3. **Credits already stored that TMDB no longer lists or that fall outside the top 14.** They remain after a write. Test in Task 4.
4. **TMDB placeholders.** `""` for `homepage`, `tagline`, `imdb_id` or `release_date`, and `runtime: 0`, all store `NULL`. Test in Task 3.
5. **Shutdown while a request waits in the gate.** `ProviderGateClosed` (a `CancelledError`) is neither a strike nor a temporary failure. The run ends as `cancelled` and close returns. Test in Task 5.

---

### Task 1: Optional gate context

**Files:**
- Modify: `backend/src/lumiere/application/ports/provider_gate.py`
- Modify: `backend/src/lumiere/application/provider_dispatch.py:60-80`
- Modify: `backend/tests/fakes/gate.py` (add `RecordingGate`; `AdmittingGate.run` accepts `None` and skips charging)
- Test: `backend/tests/unit/application/test_provider_dispatch.py`, `test_search_people.py`, `test_search_movies.py`, `test_search_movie_extract.py`, `test_hydrate_filmography.py`

**Interfaces:**
- Produces: `ProviderGate.run[T](self, context: GuestContext | None, operation: Callable[[], Awaitable[T]]) -> T`, and the same signature on `ProviderDispatch.run`.
- Produces (tests): `tests.fakes.gate.RecordingGate` with `contexts: list[GuestContext | None]`. Its `run` appends the context, then awaits `operation()`.

- [ ] **Step 1: Write the failing dispatch tests** in `test_provider_dispatch.py`:

```python
async def test_uncharged_run_skips_admission() -> None:
    admission = RecordingAdmission()
    dispatch = ProviderDispatch(admission, ControlledHydrationClock())
    assert await dispatch.run(None, operation_returning(7)) == 7
    assert admission.charged_contexts == []

async def test_uncharged_runs_share_rate_and_in_flight_limits() -> None:
    # Same shape as test_eleventh_start_waits_for_rolling_window, with
    # five CONTEXT runs and six None runs: the eleventh start waits for the window.

async def test_uncharged_run_refused_after_shutdown_deadline() -> None:
    # stop_at(loop.time()); dispatch.run(None, op) raises ProviderGateClosed; op never called.
```

Use whatever operation helper the file already has. Check `RecordingAdmission`'s attribute name in `tests/fakes/hydration.py`.

- [ ] **Step 2: Write one caller-context test per existing caller.** Each test builds the use case with `RecordingGate()` and calls `execute(..., CONTEXT)`:
  - `test_search_people_passes_guest_context_to_gate`
  - `test_search_movies_passes_guest_context_to_gate`
  - `test_search_movie_extract_passes_guest_context_to_gate`, using the text-note path
  - `test_hydrate_filmography_passes_guest_context_to_gate`

  Each asserts `gate.contexts == [CONTEXT]`.
- [ ] **Step 3: Run the tests and confirm they fail.** Run `uv run pytest tests/unit/application -q -k "uncharged or passes_guest_context"`. Expected: the dispatch tests fail, because admission is called with `None`, and the `RecordingGate` import fails.
- [ ] **Step 4: Implement the change.** Widen the type in the port and in `ProviderDispatch.run`. Call `self._admission.admit_and_charge(context, now)` only when `context is not None`, keeping the shutdown check before it and the start and in-flight bookkeeping after it. Update the docstring: `None` means uncharged background work.
- [ ] **Step 5: Run the tests and confirm they pass.** Run `uv run pytest tests/unit tests/api -q`. Expected: all pass.
- [ ] **Step 6: Lint and commit**

```bash
git add backend/src/lumiere/application/ports/provider_gate.py backend/src/lumiere/application/provider_dispatch.py backend/tests
git commit -m "feat(dispatch): allow uncharged background runs through the provider gate"
```

---

### Task 2: Movie details columns

**Files:**
- Create: `backend/migrations/versions/0014_movie_details.py` (revision `"0014_movie_details"`, down_revision `"0013_movie_embeddings"`)
- Modify: `backend/src/lumiere/adapters/outbound/persistence/models.py` (`MovieRow`)
- Test: `backend/tests/integration/persistence/test_movie_details_migration.py`

**Interfaces:**
- Produces: nullable columns `movies.tmdb_backdrop_path text`, `movies.homepage text`, `movies.imdb_id text`, `movies.runtime integer`, `movies.tagline text`, and matching `MovieRow` attributes (`Mapped[str | None]`, and `Mapped[int | None]` for `runtime`).

- [ ] **Step 1: Write the failing test.** Name it `test_0014_adds_nullable_movie_detail_columns_and_downgrade_removes_them`, following `test_embeddings_migration.py`.
  - Assert the revision's `down_revision == "0013_movie_embeddings"`.
  - At head, `pg_attribute` for `movies` gives `{"tmdb_backdrop_path": ("text", True), "homepage": ("text", True), "imdb_id": ("text", True), "runtime": ("integer", True), "tagline": ("text", True)}` as (type, nullable).
  - After migrating to `0013_movie_embeddings`, none of the five columns exist. Migrate back to head at the end.
- [ ] **Step 2: Run the test and confirm it fails.** From the repo root, run `make test-integration`. Expected: the new test fails, because the revision is not found.
- [ ] **Step 3: Implement the migration** (`op.add_column` ×5; the downgrade drops all five) **and the `MovieRow` attributes.**
- [ ] **Step 4: Run the tests and confirm they pass.** Run `make test-integration`. Expected: all pass, including `test_migrations.py`.
- [ ] **Step 5: Lint and commit**

```bash
git add backend/migrations/versions/0014_movie_details.py backend/src/lumiere/adapters/outbound/persistence/models.py backend/tests/integration/persistence/test_movie_details_migration.py
git commit -m "feat(db): add movie detail columns for credits hydration"
```

---

### Task 3: Domain types, ports and the TMDB movie credits client

**Files:**
- Create: `backend/src/lumiere/domain/movie_credits.py`
- Create: `backend/src/lumiere/application/ports/movie_credits.py`
- Create: `backend/src/lumiere/adapters/outbound/clients/tmdb_movie_credits/__init__.py` (empty), `dto.py`, `mapper.py`, `client.py`
- Test: `backend/tests/integration/clients/test_tmdb_movie_credits.py`

**Interfaces:**
- Produces in `domain/movie_credits.py`. All dataclasses are frozen:

```python
MAX_CAST = 14
CREW_JOBS: frozenset[str]  # the Global Constraints list, lowercased

class HydratedMovieDetails:  # provider_id: int, title: str, overview, poster_path, backdrop_path: str | None,
                             # release_date: date | None, homepage, imdb_id: str | None, runtime: int | None, tagline: str | None
class CreditPerson:          # provider_id: int, name: str, profile_path: str | None
class HydratedCredit:        # provider_credit_id: str, person_provider_id: int, credit_type: Literal["cast", "crew"],
                             # character, department, job: str | None, order: int | None
class HydratedMovie:         # details: HydratedMovieDetails, people: tuple[CreditPerson, ...], credits: tuple[HydratedCredit, ...]
```

- Produces in `application/ports/movie_credits.py`:

```python
MOVIES_PER_BATCH = 10
REFRESH_AFTER_DAYS = 7
STRIKE_LIMIT = 3
PERMANENT_CATEGORIES = frozenset({"provider_not_found", "provider_response", "provider_oversize",
                                  "provider_identity_mismatch", "provider_credit_conflict"})

@dataclass(frozen=True)
class PendingMovie: movie_id: int; provider_id: int

class MovieCreditsCatalog(Protocol):
    async def fetch(self, provider_id: int) -> HydratedMovie: ...

class MovieCreditsRepository(Protocol):
    async def pending(self, limit: int, refresh_after_days: int) -> list[PendingMovie]: ...
    async def write(self, hydrated: Sequence[HydratedMovie], stamp_only: Sequence[int]) -> None:
        """stamp_only holds provider (TMDB) ids."""

class MovieCreditsUnitOfWork(Protocol): ...   # `movie_credits: MovieCreditsRepository`, plus aenter, aexit, commit, rollback, as in ports/overview_embeddings.py
type MovieCreditsUnitOfWorkFactory = Callable[[], MovieCreditsUnitOfWork]

@dataclass
class MovieCreditsPassObservation:
    outcome: Literal["succeeded", "empty", "stopped", "failed", "cancelled"] = "failed"
    batches: int = 0; hydrated: int = 0; permanent_failures: int = 0; temporary_failures: int = 0
    struck_out: int = 0; people: int = 0; credits: int = 0; duration_ms: int = 0

type ObserveMovieCreditsPass = Callable[[MovieCreditsPassObservation], AbstractContextManager[None]]
```

- Produces: `TMDBMovieCreditsCatalog(client: httpx.AsyncClient, clock: Clock, *, on_throttle: Callable[[HydrationThrottled], None], max_bytes: int = 10 * 1024 * 1024)`, which satisfies `MovieCreditsCatalog`.
- Consumes: `read_body`, `parse_retry_after` from `tmdb_filmography`; `nonblank`, `profile_path` from `tmdb_people.mapper`; `_release_date`'s parsing rule (copy it, or move it to a shared helper and import it from both mappers); `MAX_PROVIDER_ID` from `domain.people`.

- [ ] **Step 1: Write the failing client tests.** Use the `FIXTURE`, `FixedClock` and `httpx.MockTransport` style of `test_tmdb_filmography.py`. Fixtures are `docs/samples/api/tmdb/v3/movies/details_credits{,_2,_3}.json`.
  - `test_fetch_requests_movie_details_with_credits`: path `/3/movie/161`, query `append_to_response=credits`.
  - `test_maps_ocean_s_eleven_sample`: details equal `HydratedMovieDetails(161, "Ocean's Eleven", <overview>, "/hQQCdZrsHtZyR6NbKH2YyCqd2fR.jpg", "/ncoqdHs1poUaBqyKic9YI8ai7MP.jpg", date(2001, 12, 7), "http://www.warnerbros.co.uk/movies/oceans-eleven", "tt0240772", 116, "Are you in or out?")`. There are 14 cast credits with orders `0..13` and 17 crew credits, 30 people, and the first cast credit is `HydratedCredit("52fe4220c3a36847f8006167", 1461, "cast", "Danny Ocean", None, None, 0)`.
  - `test_keeps_expected_counts_for_samples`: parametrize over the three files. Expected (cast, crew, people) counts are `(14, 17, 30)`, `(14, 18, 30)` and `(14, 39, 50)`.
  - `test_crew_job_match_ignores_case_and_whitespace`: `" DIRECTOR "` is kept; `"Production Design"` is dropped.
  - `test_cast_takes_lowest_orders_with_missing_last`: 16 cast credits in shuffled order, two with `order: None`. The 14 kept have the lowest orders, and the `None` ones are kept only if fewer than 14 have an order.
  - `test_blank_named_person_drops_credit`: a top-14 cast credit with `name: "  "` is absent, and there is no `CreditPerson` for its id.
  - `test_placeholders_become_null`: `homepage ""`, `tagline ""`, `imdb_id ""`, `release_date ""` and `runtime 0` all map to `None` (Review Focus 4).
  - `test_nul_characters_removed_and_out_of_range_integers_null`: `title "A\u0000B"` maps to `"AB"`, `character "x\u0000"` to `"x"`, `runtime 2**31` to `None`, and `order 2**31` to `None`.
  - `test_same_person_in_cast_and_crew_appears_once_in_people`.
  - `test_repeated_identical_credit_collapses` and `test_conflicting_credit_id_is_permanent`. The second raises `HydrationFailed` with `category == "provider_credit_conflict"`.
  - Status mapping:
    - `test_404_is_not_found`: category `"provider_not_found"`, not retryable.
    - `test_401_is_provider_status_not_retryable`.
    - `test_503_is_retryable`.
    - `test_429_throttles_with_retry_after`: `HydrationThrottled`, and `on_throttle` called once.
    - `test_identity_mismatch`: body `id` 999 for request 161, category `"provider_identity_mismatch"`.
    - `test_blank_title_is_provider_response`.
    - `test_oversize_is_provider_oversize`.
- [ ] **Step 2: Run the tests and confirm they fail.** Run `uv run pytest tests/integration/clients/test_tmdb_movie_credits.py -q`. Expected: an import error.
- [ ] **Step 3: Write the domain types, the ports and the DTOs.** The DTOs are strict and `hide_input_in_errors`, as in `tmdb_filmography/dto.py`.
  - Movie `id`: `Field(gt=0, le=2**63 - 1)`.
  - Person `id`: `Field(gt=0, le=MAX_PROVIDER_ID)`.
  - `title` and `credit_id` are `Nonblank`.
  - Every other scalar is `object = None`, normalised by the mapper.
  - `credits: CreditsDTO` with `cast: list[CastDTO]`, `crew: list[CrewDTO]`.
- [ ] **Step 4: Write `map_movie_credits(dto: MovieDetailsDTO, provider_id: int) -> HydratedMovie` in `mapper.py`.** Rules:
  - **Text:** each text field is `nonblank(value.replace("\x00", ""))`.
  - **Paths and dates:** go through `profile_path` and the strict ISO date rule.
  - **Integers:** `int` (not `bool`) within `[minimum, 2**31 - 1]`, else `None`. The minimum is 1 for `runtime` and 0 for `order`.
  - **Identity:** an id mismatch, or a title that is blank after removing NULs, raises `HydrationFailed("provider_identity_mismatch")` or `HydrationFailed("provider_response")` respectively.
  - **Credit conflicts:** run over all cast and crew before filtering, as in `map_filmography`. Collapse exact repeats.
  - **Cast:** sort by `(order is None, order, list index)`, take `MAX_CAST`, then drop blank names.
  - **Crew:** filter by `CREW_JOBS`, then drop blank names.
  - **People:** taken from the kept credits, first occurrence wins.
- [ ] **Step 5: Write `TMDBMovieCreditsCatalog.fetch`.** It mirrors `TMDBFilmographyCatalog.fetch`, with a 404 raising `HydrationFailed("provider_not_found")` before the generic non-success branch.
- [ ] **Step 6: Run the tests and confirm they pass.** Run `uv run pytest tests/integration/clients -q`. Expected: all pass.
- [ ] **Step 7: Lint and commit**

```bash
git add backend/src/lumiere/domain/movie_credits.py backend/src/lumiere/application/ports/movie_credits.py backend/src/lumiere/adapters/outbound/clients/tmdb_movie_credits backend/tests/integration/clients/test_tmdb_movie_credits.py
git commit -m "feat(tmdb): fetch movie details with filtered credits"
```

---

### Task 4: Batch selection and the single-statement write

**Files:**
- Create: `backend/src/lumiere/adapters/outbound/persistence/movie_credits_repository.py`, `movie_credits_unit_of_work.py`
- Modify: `backend/tests/integration/persistence/conftest.py` (add a `movie_credits_uows` fixture like `filmography_uows`)
- Test: `backend/tests/integration/persistence/test_movie_credits.py`

**Interfaces:**
- Consumes: the Task 3 domain types, `PendingMovie` and the `MovieCreditsRepository` protocol.
- Produces: `PostgresMovieCreditsRepository(session: AsyncSession)` and `PostgresMovieCreditsUnitOfWork(PostgresUnitOfWork)` with attribute `movie_credits`, built like `PostgresOverviewEmbeddingUnitOfWork`.

- [ ] **Step 1: Write the failing tests.** Seed rows through SQL or the existing UoWs.
  - **Selection:**
    - `test_pending_orders_by_release_date_desc_nulls_last_then_id_desc`
    - `test_pending_includes_null_and_stale_excludes_fresh`: a stamp 8 days ago is included; a stamp 6 days ago is excluded.
    - `test_pending_respects_limit`
  - **Write:**
    - `test_write_is_one_statement`: capture statements with the `capture_writes` approach in `test_filmography.py`. Exactly one `INSERT`/`WITH` executes for a batch of two movies.
    - `test_write_upserts_movie_details_and_stamps`: every Task 2 column and `title`/`overview`/`release_date`/poster are written, and `tmdb_last_credits_hydration` is set.
    - `test_write_creates_new_people_and_links_credits`: `credits.person_id` equals the new `people.id`, and `credits.movie_id` equals `movies.id`.
    - `test_write_same_person_twice_in_batch` (Review Focus 1): one person as cast and crew of movie A and cast of movie B. The write succeeds, gives one people row and three credits.
    - `test_write_preserves_existing_person_fields` (Review Focus 2): a person seeded with `known_for_department="Acting"`, `known_for='["X"]'` and a `tmdb_last_movies_hydration` keeps all three. `name` and `tmdb_profile_path` are updated.
    - `test_write_keeps_credits_not_in_payload` (Review Focus 3): a pre-existing filmography credit on the movie survives.
    - `test_write_updates_existing_credit_by_tmdb_id`
    - `test_stamp_only_sets_only_timestamp`: title, overview and the detail columns are unchanged, and the timestamp is set.
    - `test_write_with_only_stamp_only_rows`: empty `hydrated` succeeds.
- [ ] **Step 2: Run the tests and confirm they fail.** Run `make test-integration`. Expected: an import error in the new file.
- [ ] **Step 3: Implement `pending`.**

```sql
SELECT id, tmdb_id FROM movies
WHERE tmdb_last_credits_hydration IS NULL
   OR tmdb_last_credits_hydration < now() - make_interval(days => :days)
ORDER BY release_date DESC NULLS LAST, id DESC
LIMIT :limit
```

- [ ] **Step 4: Implement `write`.** It runs one `text()` statement with three `JSONB` bind parameters: `:people`, `:movies` and `:credits`.
  - **Building the payload:**
    - De-duplicate people across movies by `provider_id`; the first one wins.
    - De-duplicate credits by `provider_credit_id`.
    - Movie rows carry `"stamp_only": false` and every column. Stamp-only rows are `{"tmdb_id": id, "stamp_only": true}`.
    - Dates are ISO strings.
  - **Statement shape:**

```sql
WITH upserted_people AS (
    INSERT INTO people (tmdb_id, name, tmdb_profile_path)
    SELECT … FROM jsonb_to_recordset(:people) AS p(…) ORDER BY p.tmdb_id
    ON CONFLICT (tmdb_id) DO UPDATE SET name = EXCLUDED.name, tmdb_profile_path = EXCLUDED.tmdb_profile_path
    RETURNING id, tmdb_id
), upserted_movies AS (
    INSERT INTO movies (tmdb_id, title, overview, tmdb_poster_path, tmdb_backdrop_path, release_date,
                        homepage, imdb_id, runtime, tagline, tmdb_last_credits_hydration)
    SELECT …, now() FROM jsonb_to_recordset(:movies) AS m(…) WHERE NOT m.stamp_only ORDER BY m.tmdb_id
    ON CONFLICT (tmdb_id) DO UPDATE SET <every column above> = EXCLUDED.<column>
    RETURNING id, tmdb_id
), stamped_movies AS (
    UPDATE movies SET tmdb_last_credits_hydration = now()
    FROM jsonb_to_recordset(:movies) AS m(tmdb_id bigint, stamp_only boolean)
    WHERE m.stamp_only AND movies.tmdb_id = m.tmdb_id
    RETURNING movies.id
)
INSERT INTO credits (tmdb_id, movie_id, person_id, credit_type, credit_character, credit_order,
                     credit_department, credit_job)
SELECT c.tmdb_id, um.id, up.id, …
FROM jsonb_to_recordset(:credits) AS c(…)
JOIN upserted_movies um ON um.tmdb_id = c.movie_tmdb_id
JOIN upserted_people up ON up.tmdb_id = c.person_tmdb_id
ORDER BY c.tmdb_id
ON CONFLICT (tmdb_id) DO UPDATE SET <same list as filmography_repository._UPSERT_CREDITS>
```

  Postgres runs an unreferenced data-modifying CTE (`stamped_movies`) anyway. Keep it.
- [ ] **Step 5: Run the tests and confirm they pass.** Run `make test-integration`. Expected: all pass.
- [ ] **Step 6: Lint and commit**

```bash
git add backend/src/lumiere/adapters/outbound/persistence/movie_credits_*.py backend/tests/integration/persistence
git commit -m "feat(db): select stale movies and write credits batches in one statement"
```

---

### Task 5: MovieCreditsWorker

**Files:**
- Create: `backend/src/lumiere/application/movie_credits_worker.py`
- Create: `backend/tests/fakes/movie_credits.py` (`MemoryMovieCredits` UoW fake, `ScriptedMovieCreditsCatalog`, `idle_movie_credits_worker()`)
- Test: `backend/tests/unit/application/test_movie_credits_worker.py`

**Interfaces:**
- Consumes: the Task 1 `ProviderGate`, the Task 3 ports and domain types, and `HydrationClock`.
- Produces:

```python
class MovieCreditsWorker:
    def __init__(self, factory: MovieCreditsUnitOfWorkFactory, catalog: MovieCreditsCatalog,
                 gate: ProviderGate, clock: HydrationClock, *, max_attempts: int = 3,
                 attempt_timeout: float = 5, retry_delay: float = 1, transaction_timeout: float = 5,
                 observe: ObserveMovieCreditsPass | None = None) -> None
    factory: MovieCreditsUnitOfWorkFactory   # public, for the bootstrap pool test
    def request(self) -> None
    def start(self) -> None
    async def close(self) -> None
```

- Produces (tests): `idle_movie_credits_worker(observe=None) -> MovieCreditsWorker`, whose repository always returns no pending movies.

- [ ] **Step 1: Write the failing tests.** Use `RecordingGate` (Task 1), `ControlledHydrationClock` and `recording()` from `tests/fakes/embeddings.py` for observations.
  - `test_run_continues_while_batches_are_full_and_stops_on_empty`: 23 pending movies, all succeed. That's three writes of 10, 10 and 3, then outcome `"succeeded"` with `batches == 3` and `hydrated == 23`.
  - `test_first_empty_select_is_empty_outcome`
  - `test_gate_receives_no_guest_context`: `gate.contexts` are all `None`.
  - `test_retryable_failure_retried_then_succeeds`: `HydrationThrottled` once, then success. Attempts: 2; the clock slept 1 s; hydrated.
  - `test_permanent_failure_is_stamped_and_run_continues`: `HydrationFailed("provider_not_found")` for one movie lands in `stamp_only`. The next batch is selected.
  - `test_non_retryable_non_permanent_is_temporary_without_retry`: `HydrationFailed("provider_status")`. One attempt, not stamped, outcome `"stopped"` after the batch is written.
  - `test_temporary_failure_stops_after_writing_the_rest`: 3 attempts, then the other 9 are written, the failed one is not in `stamp_only`, and outcome is `"stopped"`.
  - `test_third_consecutive_strike_stamps_movie`: the same movie fails temporarily in three runs (call `request()` between runs). Runs 1 and 2 stop; run 3 has it in `stamp_only`, `struck_out == 1`, and continues.
  - `test_success_clears_strikes`: fail, succeed, fail, fail does not stamp on the fourth run.
  - `test_failed_write_strikes_every_movie_and_ends_stamp_only`: the repository's `write` raises unless `hydrated` is empty. Runs 1 and 2 are `"stopped"` after 3 write attempts each. Run 3 calls `write([], <all 10 ids>)` and succeeds.
  - `test_strike_map_is_bounded`: after temporary failures for 31 distinct movies, the map holds at most `MOVIES_PER_BATCH * STRIKE_LIMIT` entries.
  - `test_select_failure_is_failed_outcome_and_loop_survives`: the next `request()` runs again.
  - `test_request_during_run_causes_exactly_one_more_run`
  - `test_shutdown_in_gate_is_cancelled_not_a_strike` (Review Focus 5): the gate raises `ProviderGateClosed`, the outcome is `"cancelled"`, no strike is recorded, and `close()` returns.
  - `test_close_cancels_in_flight_write`
- [ ] **Step 2: Run the tests and confirm they fail.** Run `uv run pytest tests/unit/application/test_movie_credits_worker.py -q`. Expected: an import error.
- [ ] **Step 3: Implement the worker.**
  - **Loop:** `request`, `start`, `close` and `_run` copy `OverviewEmbeddingWorker`. Each run is wrapped in `observed(self._observe, observation)` with the same outcome and duration handling.
  - **Per batch:** select in its own UoW under `transaction_timeout`. Then `asyncio.gather` one `_fetch(movie)` per movie.
  - **`_fetch`:** loops up to `max_attempts` over `gate.run(None, op)`, where `op` wraps `catalog.fetch(provider_id)` in `asyncio.timeout(attempt_timeout)`. A `TimeoutError` becomes a retryable `HydrationFailed("provider_transport")`. Only `retryable` errors are retried, with `clock.sleep(retry_delay)` between attempts. It returns either a `HydratedMovie` or a classification: permanent if the category is in `PERMANENT_CATEGORIES`, otherwise temporary. Any other `Exception` is temporary. `CancelledError`, including `ProviderGateClosed`, propagates.
  - **Strikes:** an insertion-ordered `dict[int, int]` keyed by `movie_id`, capped at `MOVIES_PER_BATCH * STRIKE_LIMIT`, evicting the oldest key when full.
  - **Before the write:** a temporary failure with `strikes + 1 >= STRIKE_LIMIT` joins `stamp_only` and counts as `struck_out`.
  - **The write:** in its own UoW with commit, under `transaction_timeout`, with up to `max_attempts` tries and `retry_delay` between them. Skip it when there are no successes and nothing stamp-only.
  - **After a successful write:** clear the strikes of the written and stamped movies, and add one to the remaining temporary failures.
  - **After a failed write:** add one to every movie in the batch, then stop.
  - **Continue or stop:** stop on any remaining temporary failure, with outcome `"stopped"`. Otherwise continue while the batch was full.
- [ ] **Step 4: Run the tests and confirm they pass.** Run `uv run pytest tests/unit/application -q`. Expected: all pass.
- [ ] **Step 5: Lint and commit**

```bash
git add backend/src/lumiere/application/movie_credits_worker.py backend/tests/fakes/movie_credits.py backend/tests/unit/application/test_movie_credits_worker.py
git commit -m "feat(worker): hydrate movie credits in batches with strike-limited retries"
```

---

### Task 6: Observability and bootstrap wiring

**Files:**
- Create: `backend/src/lumiere/application/wakeups.py`
- Modify: `backend/src/lumiere/observability.py` (add `observe_movie_credits_pass` and its outcome set)
- Modify: `backend/src/lumiere/bootstrap.py`
- Modify: `backend/tests/unit/test_accounting_lifecycle.py`, `test_people_lifecycle.py` and `test_filmography_lifecycle.py` (pass `idle_movie_credits_worker()` to `AppContainer`), and `test_embedding_worker_lifecycle.py` (the `_on_finished` and SaveMovie `_on_committed` assertions now check `Wakeups.listeners`)
- Test: `backend/tests/unit/application/test_wakeups.py`, `backend/tests/unit/test_movie_credits_worker_lifecycle.py`, `backend/tests/unit/test_observability.py`

**Interfaces:**
- Produces: `class Wakeups`, with `__init__(self, *listeners: Callable[[], None])`, a `listeners: tuple[Callable[[], None], ...]` attribute, and `__call__(self) -> None`, which calls each listener in order and swallows `Exception` from each.
- Produces: `observe_movie_credits_pass(observation: MovieCreditsPassObservation) -> Iterator[None]`, which opens span `"movie_credits.pass"` with attributes `outcome` (`"internal"` when unknown), `batches`, `hydrated`, `permanent_failures`, `temporary_failures`, `struck_out`, `people`, `credits` and `duration_ms`.
- Produces: an `AppContainer.movie_credits_worker: MovieCreditsWorker` field, placed last.

- [ ] **Step 1: Write the failing tests.**
  - `test_wakeups.py`:
    - `test_calls_every_listener_in_order`
    - `test_failing_listener_does_not_stop_the_rest`
  - `test_observability.py`, mirroring `test_embedding_pass_span_records_only_counts_outcome_and_duration`:
    - `test_movie_credits_pass_span_records_counts_outcome_and_duration`
  - `test_movie_credits_worker_lifecycle.py`, mirroring `test_embedding_worker_lifecycle.py`:
    - `test_startup_triggers_one_pass`: the idle worker with recording observe gives `["empty"]`.
    - `test_hydration_completion_wakes_both_workers`: `hydrator._on_finished` is a `Wakeups` whose `listeners == (embedding_worker.request, movie_credits_worker.request)`.
    - `test_save_movie_commit_wakes_both_workers`: same check, on SaveMovie's `_on_committed`.
    - `test_follow_commit_wakes_only_embeddings`: `follow._on_committed == embedding_worker.request`.
    - `test_movies_writer_does_not_wake_movie_credits`: `MoviesWriter` holds no reference to `movie_credits_worker.request`. Inspect its constructor arguments or attributes.
    - `test_worker_pool_is_single_connection`: pool `"movie_credits_worker"` has size 1 and max_overflow 0, is instrumented, and `worker.factory()` is a `PostgresMovieCreditsUnitOfWork` on that pool's sessions.
    - `test_close_stops_worker_before_pools_dispose`
- [ ] **Step 2: Run the tests and confirm they fail.** Run `uv run pytest tests/unit -q`. Expected: the new tests fail.
- [ ] **Step 3: Implement.**
  - `Wakeups` and `observe_movie_credits_pass`.
  - **In `build_container`:**
    - Register and instrument the `"movie_credits_worker"` pool (`pool_size=1, max_overflow=0`).
    - Build `TMDBMovieCreditsCatalog(client, clock, on_throttle=dispatch.observe_throttle)`.
    - Build `MovieCreditsWorker(partial(PostgresMovieCreditsUnitOfWork, pool.sessions), catalog, dispatch, clock, observe=observe_movie_credits_pass)` before the hydrator.
    - Pass `on_finished=Wakeups(embedding_worker.request, movie_credits_worker.request)` to the hydrator and `on_committed=Wakeups(...)` (same two) to `SaveMovie`.
  - **In `AppContainer`:** `startup()` starts the worker and then requests it; `_close_resources` adds `movie_credits_worker.close()` to the `gather`.
  - Update the four existing test files listed above.
- [ ] **Step 4: Run the tests and confirm they pass.** Run `make test` from the repo root. Expected: all pass. Then run `make test-integration`; expected: all pass.
- [ ] **Step 5: Lint and commit**

```bash
git add backend/src/lumiere/application/wakeups.py backend/src/lumiere/observability.py backend/src/lumiere/bootstrap.py backend/tests
git commit -m "feat(app): run movie credits hydration on startup, filmography completion and watchlist save"
```
