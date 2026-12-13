# On-demand Movie Credits Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fetch a movie's credits from TMDB only when a guest opens its details modal and the stored credits are stale, write them in the background, delete the batch credits worker, and rework the modal (no FOLLOWING tab, followed people first, a poster-coloured loading pulse, pre-drawn tabs, a narrower card).

**Architecture:** `GetMovieDetails` reads the movie and its stored credits once; if `tmdb_last_credits_hydration` is null or older than 7 days it calls F012's `TMDBMovieCreditsCatalog` through the provider gate with the guest's context, serves the merge of TMDB's kept credits and the stored ones, and hands the movie to a new `MovieCreditsWriter` (`BatchWriter`) that runs F012's one-statement write. Every failure falls back to the stored credits. The frontend matches follows by `id` or provider identity, sorts followed people first, and holds a loading pulse until the first photos settle.

**Tech Stack:** Python 3.13, FastAPI, SQLAlchemy async, PostgreSQL, pytest; React Native + react-native-web, TypeScript, Jest, Playwright.

**Spec:** [docs/superpowers/specs/2026-12-12-on-demand-movie-credits-design.md](../specs/2026-12-12-on-demand-movie-credits-design.md)

## Global Constraints

- Stale: `tmdb_last_credits_hydration IS NULL` or older than `REFRESH_AFTER_DAYS` (7) days. Compare with the app `Clock.now()` (our call; the stamp is written with database `now()`, and a few seconds of skew don't matter at a week).
- The TMDB step makes one attempt, no retries, charged to the guest (`gate.run(context, …)`), bounded at 5 s including the wait in line; during a 429 cooldown it is skipped.
- No error ever reaches the client because of TMDB or quota: every failure serves the stored credits.
- Cache headers: `private, max-age=300` for a stored read or TMDB success; `no-store` for any fallback.
- Credits carry `provider: "tmdb"` and `provider_id` always, and `id` (`people.id`) or `null`.
- No change to visibility (`TIMELINE_ELIGIBLE`), to credit filtering, or to the F012 write statement.
- Background persistence never gates a response: enqueue failures are swallowed.
- Writer: attempt timeout 30 s, 3 attempts, 1 s retry delay.
- Card width `min(420, window.width − 48)`; height unchanged.
- Loading pulse hold: until the first `ceil(VISIBLE_PEOPLE)` = 4 CAST rows' photos load or fail, capped at 700 ms after the response.
- Commands (from the repo root): backend unit/API `uv --directory backend run pytest <path> -q`; persistence integration `docker compose --env-file /dev/null -f compose.test.yaml up -d --wait postgres && LUMIERE_RUN_PERSISTENCE=1 uv --directory backend run pytest <path> -q`; frontend `npm --prefix frontend test -- <path>`; `make lint`; `make generate`; `make test-e2e`.
- Never read or write secrets (`AGENTS.md`).

## Review Focus

1. **A request cancelled from outside during the TMDB fetch** (client disconnect, shutdown cancelling the handler): the `CancelledError` propagates; it is not turned into a fallback and nothing is enqueued. Only `ProviderGateClosed` (a `CancelledError` subclass) falls back. Test in Task 6.
2. **An optimistic follow that has no `id` yet** (`PersonSummary.id` is optional) matched against a credit that has one: it must match by provider key, so the person still sorts first and `actionsVisible` still sees the follow. Test in Task 3.
3. **A person with both cast and crew credits, only some stored:** one row per person per tab, and the `people.id` from the stored credit is carried to their TMDB credits. Test in Task 4.
4. **TMDB answers with zero kept credits:** the stored credits are still served (merge, not replace), source is `provider`, and the movie is still enqueued so it gets stamped. Test in Task 6.
5. **The modal closes, or the response fails, during the 700 ms hold:** no timer fires after unmount and no state is set; a failure hides the pulse at once. Test in Task 9.

---

### Task 1: Gate cooldown check

**Files:**
- Modify: `backend/src/lumiere/application/ports/provider_gate.py`, `backend/src/lumiere/application/provider_dispatch.py`
- Modify: `backend/tests/fakes/gate.py`
- Test: `backend/tests/unit/application/test_provider_dispatch.py`

**Interfaces:**
- Produces: `ProviderGate.cooling_down(self) -> bool` (protocol and `ProviderDispatch`): true while a 429 cooldown is in force (`monotonic() < self._cooldown_until`). Fakes `AdmittingGate` and `RecordingGate` get a public `cooling: bool = False` attribute that `cooling_down()` returns.

- [ ] **Step 1: Write the failing tests** in `test_provider_dispatch.py`, reusing the file's existing dispatch and clock helpers:
  - `test_not_cooling_down_initially`: `assert dispatch.cooling_down() is False`.
  - `test_cooling_down_after_throttle_until_the_minimum_cooldown_passes`: `observe_throttle` with an error received at monotonic `t` and `retry_after_seconds=None`; at `t + 59.9` `cooling_down()` is true; at `t + 60` it is false.
  - `test_cooling_down_honours_a_longer_retry_after`: `retry_after_seconds=90`; true at `t + 89`, false at `t + 90`.
- [ ] **Step 2: Run** `uv --directory backend run pytest backend/tests/unit/application/test_provider_dispatch.py -q`. Expected: FAIL, `AttributeError: … 'cooling_down'`.
- [ ] **Step 3: Implement** `cooling_down()` on `ProviderDispatch` and the protocol (docstring: "true during a 429 cooldown; callers that must not wait can skip the provider"), and the fakes' `cooling` attribute.
- [ ] **Step 4: Run** the same command. Expected: PASS. Then `make lint`.
- [ ] **Step 5: Commit** `feat(dispatch): let callers see a 429 cooldown without waiting in line`.

### Task 2: Provider identity on credits (backend and API contract)

**Files:**
- Modify: `backend/src/lumiere/domain/movie_details.py`
- Modify: `backend/src/lumiere/adapters/outbound/persistence/movie_details_repository.py` (select `people.tmdb_id`)
- Modify: `backend/src/lumiere/adapters/inbound/http/schemas/movie_details.py`
- Modify: `openapi.json` (regenerated by `uv --directory backend run python scripts/export_openapi.py`; do **not** run the frontend generator yet, Task 3 does)
- Modify tests constructing `MovieCredit`: `backend/tests/unit/application/test_movie_details.py`, `backend/tests/api/test_movie_details.py`, `backend/tests/integration/persistence/test_movie_details.py`

**Interfaces:**
- Produces: `MovieCredit(id: int | None, provider: Literal["tmdb"], provider_id: int, name: str, profile_image_url: str | None, credit_type: CreditType, credit_character: str | None, credit_order: int | None, credit_department: str | None, credit_job: str | None)`, field order as listed. `MovieCreditResponse` gains `provider: Literal["tmdb"]`, `provider_id` (strict int, `gt=0, le=MAX_PROVIDER_ID`), and `id` becomes `int | None` (same bounds when present).

- [ ] **Step 1: Write the failing tests:**
  - API `test_credit_carries_provider_identity`: a stubbed credit `MovieCredit(17, "tmdb", 287, "Brad Pitt", …)` serialises with `"id": 17, "provider": "tmdb", "provider_id": 287`.
  - API `test_credit_without_application_id_serialises_null_id`: `MovieCredit(None, "tmdb", 287, …)` gives `"id": None`.
  - API OpenAPI contract test: `MovieCreditResponse` requires `provider` and `provider_id`; `id` is nullable.
  - Integration `test_credits_carry_people_tmdb_id`: a stored credit's `provider_id` equals the person's `people.tmdb_id` and `provider == "tmdb"`.
- [ ] **Step 2: Run** `uv --directory backend run pytest backend/tests/api/test_movie_details.py backend/tests/api/test_openapi.py -q`. Expected: FAIL (unexpected keyword / missing fields).
- [ ] **Step 3: Implement** the domain fields, the repository's `people.tmdb_id AS person_tmdb_id` column feeding `provider_id`, the schema fields, then regenerate `openapi.json`.
- [ ] **Step 4: Run** the API tests, the unit tests and (with Postgres up) `backend/tests/integration/persistence/test_movie_details.py`. Expected: PASS. `make lint` (backend part).
- [ ] **Step 5: Commit** `feat(api): identify credit people by provider id, with our id when known`.

### Task 3: Frontend credit identity

**Files:**
- Modify: `frontend/src/adapters/outbound/api/generated/*` (run `npm --prefix frontend run generate:api`)
- Modify: `frontend/src/adapters/outbound/api/movie-details-mappers.ts`, `frontend/src/domain/movie-details.ts`, `frontend/src/adapters/inbound/ui/CreditRow.tsx`
- Modify: `frontend/src/test-utils/fakes/movie-details.ts` and existing tests building credits
- Test: `frontend/src/domain/movie-details.test.ts`, `frontend/src/adapters/outbound/api/movie-details-repository.test.ts`

**Interfaces:**
- Produces (in `domain/movie-details.ts`):
  - `MovieCredit` gains `readonly provider: 'tmdb'; readonly providerId: number`; `id` becomes `readonly id?: number` (mapper omits it when the API sends `null`).
  - `CreditPerson` becomes `{ readonly key: string; readonly id?: number; readonly provider: 'tmdb'; readonly providerId: number; readonly name: string; readonly profileImageUrl: string | null; readonly roles: readonly string[] }`, `key = personKey(credit)`.
  - `type FollowedPerson = { readonly id?: number } & PersonIdentity` and `isFollowed(person: { readonly id?: number } & PersonIdentity, followed: readonly FollowedPerson[]): boolean`: true when some followed person has `id !== undefined && person.id !== undefined && id === person.id`, or, when either `id` is missing, the same `personKey`.
  - `group()` keys people by `personKey`. `followingPeople` and `actionsVisible` use `isFollowed` (`followingPeople` is removed in Task 8, not here).
  - `CreditRow` uses `person.key` for its test id: `'credit-row-' + person.key`.

- [ ] **Step 1: Write the failing tests** in `movie-details.test.ts`:
  - `isFollowed matches by id when both have one`; `… does not match different ids even with the same provider key` (both ids present and unequal → false); `… matches by provider key when the credit has no id`; **Review Focus 2:** `… matches by provider key when the followed person has no id yet` (`{ provider: 'tmdb', providerId: 287 }` vs credit `{ id: 17, provider: 'tmdb', providerId: 287 }` → true).
  - `castPeople groups a person without an id by provider key` (two cast credits, no `id`, same `providerId` → one row with both roles, `key === 'tmdb:287'`).
  - `actionsVisible sees a follow through a provider-only credit`.
  - Repository test: a response credit with `id: null` maps to a credit with no `id` and with `providerId`.
- [ ] **Step 2: Run** `npm --prefix frontend test -- src/domain/movie-details.test.ts src/adapters/outbound/api/movie-details-repository.test.ts`. Expected: FAIL.
- [ ] **Step 3: Implement** as in Interfaces; update fakes and existing modal tests' expected row ids to the `tmdb:<id>` key form.
- [ ] **Step 4: Run** `npm --prefix frontend test` and `npm --prefix frontend run typecheck && npm --prefix frontend run lint`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(web): match credits to follows by id or provider identity`.

### Task 4: Stored read with hydration stamp, and the credit merge

**Files:**
- Modify: `backend/src/lumiere/domain/movie_details.py` (add `StoredCredit`, `profile_image_url`, `merge_credits`)
- Modify: `backend/src/lumiere/application/ports/movie_details.py` (add `StoredMovie`; repository returns it)
- Modify: `backend/src/lumiere/adapters/outbound/persistence/movie_details_repository.py`
- Modify: `backend/src/lumiere/application/use_cases/movie_details.py` (unwrap `StoredMovie`; behaviour unchanged)
- Modify: `backend/tests/fakes/movie_details.py` (stub stores `StoredMovie`)
- Test: `backend/tests/unit/domain/test_movie_details_merge.py` (create), `backend/tests/integration/persistence/test_movie_details.py`

**Interfaces:**
- Produces, domain:
  - `PROFILE_IMAGE_BASE = "https://image.tmdb.org/t/p/w180_and_h180_face"`; `profile_image_url(path: str | None) -> str | None` (path is already sanitised by the F012 mapper; this only prefixes).
  - `@dataclass(frozen=True) class StoredCredit: credit: MovieCredit; row_id: int; provider_credit_id: str` (`credits.id`, `credits.tmdb_id`).
  - `merge_credits(stored: Sequence[StoredCredit], fetched: HydratedMovie) -> tuple[MovieCredit, ...]`.
- Produces, port: `@dataclass(frozen=True) class StoredMovie: details: MovieDetails; provider_id: int; credits_hydrated_at: datetime | None; credits: tuple[StoredCredit, ...] | None` with `details.credits` always `None`. `MovieDetailsRepository.read(profile_id, movie_id, *, with_credits) -> StoredMovie | None`.

`merge_credits` rules (the spec's "same order as the next database read"):

```text
fetched_by_id = {c.provider_credit_id: c for c in fetched.credits}
people        = {p.provider_id: p for p in fetched.people}
known_ids     = {s.credit.provider_id: s.credit.id for s in stored}

stored credit s  -> fields from fetched_by_id[s.provider_credit_id] if present (type, character,
                    order, department, job), else its own; name and photo from people[pid] if present;
                    id kept; sort key (type, order is None, order or 0, 0, s.row_id)
new credit c     -> (c.provider_credit_id not stored) id = known_ids.get(c.person_provider_id);
                    name/photo from people; sort key (type, order is None, order or 0, 1, c.provider_credit_id)
result           -> all rows sorted by key ("cast" < "crew")
```

New credits sort after every stored credit by `provider_credit_id` because the F012 write inserts them `ORDER BY c.tmdb_id`, giving later `credits.id`s in that order. TMDB credit ids are lowercase hex, so Python and Postgres text order agree.

- [ ] **Step 1: Write the failing merge tests** (`test_movie_details_merge.py`, building `HydratedMovie` with the helpers in `tests/fakes/movie_credits.py` or inline):
  - `test_union_by_credit_id`: stored {A, B}, fetched {B, C} → A, B, C once each.
  - `test_order_matches_the_database`: crew with null orders: stored row_ids 7 ("bb…"), 3 ("ff…"); new "aa…", "cc…" → order 3, 7, "aa…", "cc…"; cast sorted by `credit_order` before crew.
  - `test_stored_credit_takes_tmdb_fields_and_person`: stored B (character "Old", name "Old Name") vs fetched B (character "New", name "New Name", new photo) → served "New", "New Name", new photo URL, stored `id` kept.
  - **Review Focus 3:** `test_people_id_carries_to_new_credits_of_a_stored_person`: person 287 stored as cast (id 17); TMDB adds a crew credit for 287 → that crew credit has `id == 17`; a brand-new person has `id is None`.
  - `test_empty_fetch_keeps_stored`: fetched has no credits → stored credits unchanged.
- [ ] **Step 2: Run** `uv --directory backend run pytest backend/tests/unit/domain/test_movie_details_merge.py -q`. Expected: FAIL (import error).
- [ ] **Step 3: Implement** `StoredCredit`, `profile_image_url`, `merge_credits`.
- [ ] **Step 4: Write the failing integration tests** in `test_movie_details.py`: `test_read_returns_provider_id_and_hydration_stamp` (null stamp, then a set stamp is returned as an aware `datetime`); `test_stored_credits_carry_row_and_provider_credit_ids`. Existing visibility tests now assert on `result.details`.
- [ ] **Step 5: Implement** the port and repository (select `movies.tmdb_id`, `movies.tmdb_last_credits_hydration`, `credits.id`, `credits.tmdb_id`; one query or two is your call), update `GetMovieDetails` to return `stored.details` with `credits = tuple(s.credit for s in stored.credits)` when requested, and update the stub.
- [ ] **Step 6: Run** the merge tests, `backend/tests/unit/application/test_movie_details.py`, the API tests and the persistence integration file. Expected: PASS. `make lint`.
- [ ] **Step 7: Commit** `feat(db): read the credits stamp and ids, and merge TMDB credits with stored ones`.

### Task 5: Background credits writer

**Files:**
- Modify: `backend/src/lumiere/application/ports/movie_credits.py` (add `StampOnly`, `MovieCreditsEntry`, `MovieCreditsQueue`)
- Create: `backend/src/lumiere/application/movie_credits_writer.py`
- Modify: `backend/src/lumiere/observability.py` (`observe_movie_credits_write`, `record_movie_credits_write`)
- Modify: `backend/src/lumiere/bootstrap.py` (pool `movie_credits_writer`, sized like `movie_writer`, instrumented; writer built, in `AppContainer`, started in `startup()`, closed in `_close_resources()`)
- Test: `backend/tests/unit/application/test_movie_credits_writer.py` (create), `backend/tests/unit/test_movie_credits_writer_lifecycle.py` (create, modelled on `test_people_lifecycle.py`)

**Interfaces:**
- Produces: `@dataclass(frozen=True) class StampOnly: provider_id: int`; `type MovieCreditsEntry = HydratedMovie | StampOnly`; `class MovieCreditsQueue(Protocol): def enqueue(self, batch: tuple[MovieCreditsEntry, ...]) -> bool: ...`.
- Produces: `MovieCreditsWriter(BatchWriter[MovieCreditsEntry, MovieCreditsUnitOfWork])`, same keyword arguments as `MoviesWriter` with defaults `attempt_timeout=30, max_attempts=3, retry_delay=1`, `name="movie_credits"`. Its persist step calls `uow.movie_credits.write([hydrated…], [stamp.provider_id…])` once.
- Produces: span/metric name `movie_credits.persistence` through the existing `_observe_write` / `_record_write`.
- Consumes: `MovieCreditsRepository.write`, `PostgresMovieCreditsUnitOfWork` (F012, unchanged).

- [ ] **Step 1: Write the failing tests:**
  - `test_batch_splits_into_hydrated_and_stamp_only`: enqueue `(hydrated_movie(1), StampOnly(2))`; after `drain()` the memory store's single `write` call got `[movie 1]` and `[2]`.
  - `test_defaults_give_writes_thirty_seconds`: `MovieCreditsWriter(factory).attempt_timeout == 30` and `max_attempts == 3`.
  - `test_a_failing_write_is_retried`: the store fails once then succeeds → one committed write, a `retry` event reported.
  - Lifecycle: `startup()` starts the writer; `close()` closes it; `build_container` registers pool `movie_credits_writer`.
- [ ] **Step 2: Run** `uv --directory backend run pytest backend/tests/unit/application/test_movie_credits_writer.py backend/tests/unit/test_movie_credits_writer_lifecycle.py -q`. Expected: FAIL (import error).
- [ ] **Step 3: Implement** as in Interfaces. Extend `MemoryMovieCredits` in `tests/fakes/movie_credits.py` if it can't already record `write` calls and fail on demand.
- [ ] **Step 4: Run** the same tests plus `backend/tests/unit/test_observability.py`. Expected: PASS. `make lint`.
- [ ] **Step 5: Commit** `feat(app): add a background writer for movie credits`.

### Task 6: Stale credits on the request path

**Files:**
- Modify: `backend/src/lumiere/application/ports/movie_details.py` (`CreditsSource`, `MovieDetailsRead`; `GetMovieDetailsPort.execute` returns it)
- Modify: `backend/src/lumiere/application/use_cases/movie_details.py`
- Modify: `backend/src/lumiere/adapters/inbound/http/routers/v1/movies.py` (cache header, span state)
- Modify: `backend/src/lumiere/observability.py` (allow `credits_source`, `credits_fallback` on the HTTP span from `scope["state"]`; an unknown fallback category becomes `internal`)
- Modify: `backend/src/lumiere/bootstrap.py` (`GetMovieDetails(…, catalog=TMDBMovieCreditsCatalog(client, clock, on_throttle=dispatch.observe_throttle), gate=dispatch, queue=movie_credits_writer, clock=clock)`)
- Test: `backend/tests/unit/application/test_movie_details.py`, `backend/tests/api/test_movie_details.py`, `backend/tests/unit/test_observability.py`

**Interfaces:**
- Consumes: `ProviderGate.cooling_down()` (Task 1), `StoredMovie` and `merge_credits` (Task 4), `MovieCreditsQueue`, `StampOnly` (Task 5), `MovieCreditsCatalog.fetch` and `PERMANENT_CATEGORIES`, `REFRESH_AFTER_DAYS` (F012).
- Produces: `type CreditsSource = Literal["none", "stored", "provider", "fallback"]`; `@dataclass(frozen=True) class MovieDetailsRead: details: MovieDetails; source: CreditsSource; fallback: str | None = None` with property `cacheable -> bool` (`source != "fallback"`).
- Produces: `GetMovieDetails(factory, catalog: MovieCreditsCatalog, gate: ProviderGate, queue: MovieCreditsQueue, clock: Clock, *, provider_timeout: float = 5)`; `execute(movie_id, include_credits, context) -> MovieDetailsRead`.

Behaviour of `execute` (validation and not-found unchanged):

| Case | TMDB | Served credits | Enqueued | `source` / `fallback` |
|---|---|---|---|---|
| `include_credits` false | no | none | no | `none` |
| fresh stamp | no | stored | no | `stored` |
| stale, success | `gate.run(context, …)` | `merge_credits` | `(HydratedMovie,)` | `provider` |
| stale, `gate.cooling_down()` | skipped | stored | no | `fallback` / `cooldown` |
| stale, 5 s bound hit (`asyncio.timeout`) | | stored | no | `fallback` / `deadline` |
| stale, `ProviderGateClosed` | | stored | no | `fallback` / `closed` |
| stale, `SearchFailed` (quota, storage) | | stored | no | `fallback` / its category |
| stale, `HydrationFailed` permanent (`PERMANENT_CATEGORIES`) | | stored | `(StampOnly(provider_id),)` | `fallback` / its category |
| stale, other `HydrationFailed` / `HydrationThrottled` | | stored | no | `fallback` / its category |
| stale, any other `Exception` | | stored | no | `fallback` / `internal` |

Any other `CancelledError` propagates. `enqueue` returning `False` or raising never fails the request.

Router: `Cache-Control` is `private, max-age=300` when `read.cacheable`, else `no-store`; set `request.state.credits_source = read.source` and, when present, `request.state.credits_fallback = read.fallback`; return `MovieDetailsResponse.from_details(read.details)`.

- [ ] **Step 1: Write the failing unit tests** in `test_movie_details.py`, one per table row (using `StubMovieDetails`, `AdmittingGate` with a recording admission, `ScriptedMovieCreditsCatalog`, a recording queue, and `FakeClock`), named `test_<case>`, each asserting served credits, gate runs and charged context, enqueued entries, and `source`/`fallback`. Plus:
  - `test_stamp_eight_days_old_is_stale` and `test_stamp_six_days_old_is_fresh`.
  - `test_enqueue_failure_still_serves` (queue raises; returns `provider`).
  - **Review Focus 1:** `test_outside_cancellation_propagates`: the catalog's fetch awaits an event; cancel the `execute` task; `pytest.raises(asyncio.CancelledError)`, queue empty.
  - **Review Focus 4:** `test_zero_kept_credits_serves_stored_and_enqueues`: fetched has no credits → stored credits served, `source == "provider"`, one `HydratedMovie` enqueued.
  - `test_without_credits_never_calls_the_gate`.
- [ ] **Step 2: Run** `uv --directory backend run pytest backend/tests/unit/application/test_movie_details.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** the port types and the use case. Wrap only the gate call in `asyncio.timeout(self.provider_timeout)`.
- [ ] **Step 4: Write the failing API and observability tests:** `test_provider_read_is_cached_privately`, `test_fallback_is_not_stored` (`Cache-Control: no-store`, body has the stored credits, status 200), `test_stored_read_is_cached_privately`; observability `test_http_details_span_records_credits_source_and_fallback` and `test_unknown_fallback_category_becomes_internal`.
- [ ] **Step 5: Implement** the router, the allowlist entries and the bootstrap wiring.
- [ ] **Step 6: Run** `uv --directory backend run pytest backend/tests/unit backend/tests/api -q`. Expected: PASS. `make lint`.
- [ ] **Step 7: Commit** `feat(api): fetch stale movie credits from TMDB on open and write them in the background`.

### Task 7: Remove the batch credits worker

**Files:**
- Delete: `backend/src/lumiere/application/movie_credits_worker.py`, `backend/src/lumiere/application/wakeups.py` (if nothing else uses `Wakeups`), `backend/tests/unit/application/test_movie_credits_worker.py`, `backend/tests/unit/test_movie_credits_worker_lifecycle.py`, `backend/tests/unit/application/test_wakeups.py` (with `wakeups.py`)
- Modify: `backend/src/lumiere/application/ports/movie_credits.py` (drop `PendingMovie`, `pending`, `MOVIES_PER_BATCH`, `STRIKE_LIMIT`, pass/batch observations; keep `REFRESH_AFTER_DAYS`, `PERMANENT_CATEGORIES`, catalog, repository `write`, unit of work, writer types)
- Modify: `backend/src/lumiere/adapters/outbound/persistence/movie_credits_repository.py` (drop `pending`) and `backend/tests/integration/persistence/test_movie_credits.py` (drop selection tests)
- Modify: `backend/src/lumiere/observability.py` (drop `observe_movie_credits_pass` / `_batch` and their tests)
- Modify: `backend/src/lumiere/bootstrap.py` (drop the worker, its pool, startup request and close; `FilmographyHydrator(on_finished=embedding_worker.request)`, `SaveMovie(on_committed=embedding_worker.request)`)
- Modify: `backend/src/lumiere/application/ports/provider_gate.py`, `provider_dispatch.py`, `backend/tests/fakes/gate.py`, `backend/tests/unit/application/test_provider_dispatch.py` (`context: GuestContext` required; drop the `None` branch and its tests)
- Modify: `backend/tests/fakes/movie_credits.py` (drop worker-only helpers), lifecycle tests that reference the worker (`test_accounting_lifecycle.py`, `test_embedding_worker_lifecycle.py`, `test_filmography_lifecycle.py`, `test_people_lifecycle.py`)

**Interfaces:**
- Produces: `ProviderGate.run(self, context: GuestContext, operation: Callable[[], Awaitable[T]]) -> T`.

- [ ] **Step 1: Write the failing tests:** `test_filmography_completion_wakes_only_embeddings` and `test_watchlist_save_wakes_only_embeddings` in the existing lifecycle tests (assert the callbacks are `embedding_worker.request`); `test_container_has_no_movie_credits_worker_pool` (the pool registry has no `movie_credits_worker`).
- [ ] **Step 2: Run** `uv --directory backend run pytest backend/tests/unit -q`. Expected: FAIL on the new tests.
- [ ] **Step 3: Delete and edit** as listed. `grep -rn "movie_credits_worker\|MovieCreditsWorker\|Wakeups\|context=None\|PendingMovie" backend/` must return nothing.
- [ ] **Step 4: Run** `make test`, the persistence integration suite (`make test-integration`) and `make lint`. Expected: PASS, including `lint-imports` and `pyrefly`.
- [ ] **Step 5: Commit** `refactor(worker): remove batch movie credits hydration and uncharged gate runs`.

### Task 8: CAST and CREW with followed people first, narrower card

**Files:**
- Modify: `frontend/src/domain/movie-details.ts`, `frontend/src/adapters/inbound/ui/MovieDetailsModal.tsx`
- Test: `frontend/src/domain/movie-details.test.ts`, `frontend/src/adapters/inbound/ui/MovieDetailsModal.test.tsx`

**Interfaces:**
- Consumes: `isFollowed`, `FollowedPerson` (Task 3).
- Produces: `castPeople(credits: readonly MovieCredit[], followed: readonly FollowedPerson[]): CreditPerson[]` and `crewPeople(credits, followed)`: today's order, then a stable partition with followed people first. `followingPeople` and the `'following'` tab are removed. `type DetailsTab = 'cast' | 'crew'`, initial `'cast'`. Card width `Math.min(420, window.width - 48)`.

- [ ] **Step 1: Write the failing tests:** `castPeople puts followed people first and keeps billing order within each group`; `crewPeople puts followed people first and keeps server order within each group`; modal `opens on CAST with only CAST and CREW tabs`; `card is min(420, width - 48) wide` (render at window widths 1000 → 420 and 360 → 312).
- [ ] **Step 2: Run** `npm --prefix frontend test -- src/domain/movie-details.test.ts src/adapters/inbound/ui/MovieDetailsModal.test.tsx`. Expected: FAIL.
- [ ] **Step 3: Implement.** Remove FOLLOWING tests that no longer apply.
- [ ] **Step 4: Run** `npm --prefix frontend test`, `typecheck`, `lint`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(web): drop FOLLOWING, put followed people first in CAST and CREW, narrow the card`.

### Task 9: Loading pulse and pre-drawn panels

**Files:**
- Modify: `frontend/src/adapters/inbound/ui/useMovieDetails.ts` (+ its test)
- Modify: `frontend/src/adapters/inbound/ui/PersonAvatar.tsx`, `CreditRow.tsx`
- Create: `frontend/src/adapters/inbound/ui/LoadingPulse.tsx`, `frontend/src/adapters/inbound/ui/useReveal.ts` (+ `useReveal.test.tsx`, `LoadingPulse.test.tsx`)
- Modify: `frontend/src/adapters/inbound/ui/MovieDetailsModal.tsx` (+ its test), `TimelineScreen.tsx` if the hook's new return type needs it

**Interfaces:**
- Produces: `type MovieDetailsState = { status: 'loading' } | { status: 'failed' } | { status: 'loaded'; details: MovieDetails }`; `useMovieDetails(movieId: number | null): MovieDetailsState` (a result for another movie counts as `loading`).
- Produces: `PersonAvatar` prop `onSettled?: () => void`, called once per URL when the image loads or fails, and once on mount when the silhouette shows. `CreditRow` passes through `onSettled?: () => void`.
- Produces: `useReveal(state: 'loading' | 'failed' | 'loaded', expected: number, capMs = 700): { revealed: boolean; settle(): void }`: `failed` reveals at once; `loaded` reveals when `settle()` has been called `expected` times (`expected` 0 reveals at once) or `capMs` after it became `loaded`; the timer is cleared on unmount.
- Produces: `LoadingPulse({ colors }: { colors: readonly string[] })`: a centred circle animated with `Animated` (scale and opacity loop, colour interpolated through `colors`; one colour holds steady), `testID="movie-details-loading"`, `accessibilityRole="progressbar"`, `accessibilityLabel="Loading people"`. With reduce motion (`AccessibilityInfo.isReduceMotionEnabled()` and its change listener) only the colour moves, slowly. Timings and size are yours.
- Modal: pulse colours are `pickPosterColors(palette).map(c => c.hex)` from the sampled palette (keep the palette in state alongside the gradient), or `[colors.border, colors.muted]` when empty. While `!revealed` the pulse overlays the list area and the panels render beneath it once loaded. The first `Math.ceil(VISIBLE_PEOPLE)` CAST rows get `onSettled={settle}`; `expected = Math.min(4, cast.length)`. Both panels mount once loaded; the inactive one is hidden from view, assistive tech and focus (`aria-hidden`, `display: 'none'` or the fallback below) and keeps its scroll position. Panel ids stay `movie-details-panel-cast` / `-crew`. Row test ids become `'credit-row-' + tab + '-' + key`.

- [ ] **Step 1: Write the failing tests:**
  - `useMovieDetails`: `reports loading, then loaded`; `reports failed when the request rejects`.
  - `useReveal` (Jest fake timers): `reveals once every expected photo settled`; `reveals 700 ms after loading even if photos never settle`; `reveals at once on failure`; `reveals at once with nothing expected`; **Review Focus 5:** `unmounting during the hold fires nothing` (unmount at 300 ms, advance 1000 ms, no state update warning, no throw).
  - `PersonAvatar`: `calls onSettled on load`, `on error`, `once for a silhouette`.
  - Modal: `shows the loading pulse until revealed`; `mounts both panels once loaded, the inactive one hidden`; `hides the pulse at once on failure and leaves the list blank`; `switching tabs keeps each panel's rows` (no remount: same row instances).
- [ ] **Step 2: Run** `npm --prefix frontend test -- src/adapters/inbound/ui`. Expected: FAIL.
- [ ] **Step 3: Implement.** Then in a browser (`make dev`), open a stale movie and confirm in the network panel that CREW photos are requested before CREW is opened. If react-native-web does not request images under `display: 'none'`, hide the inactive panel with `position: 'absolute'`, `opacity: 0`, `pointerEvents: 'none'` instead, keeping `aria-hidden`.
- [ ] **Step 4: Run** `npm --prefix frontend test`, `typecheck`, `lint`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(web): poster-coloured loading pulse and pre-drawn CAST and CREW`.

### Task 10: End-to-end tests and documentation

**Files:**
- Modify: `e2e/support/tmdb-server.ts` (route `GET /3/movie/{id}?append_to_response=credits` from `control.movieDetails?.[id] ?? { status: 404 }`, with `delayMs`; counts `movieDetailsTotal` and `byMovie`)
- Modify: `e2e/support/timeline.ts` (helper `movieDetails(id, cast, crew)` building a TMDB movie details body like the samples in `docs/samples/api/tmdb/v3/movies/`, and passing it through `prepare`'s `control`)
- Modify: `e2e/tests/timeline-movie-details.spec.ts`
- Modify: `docs/architecture/movie-details.md`, `docs/superpowers/specs/2026-12-11-F012-movie-credits-hydration-design.md` (status line: "Superseded on 2026-12-12 by [on-demand movie credits](2026-12-12-on-demand-movie-credits-design.md); the batch worker is removed.")

- [ ] **Step 1: Update the existing test:** remove the FOLLOWING section; the modal lands on CAST and the followed person is the first CAST row. With no movie-details fixture the fixture server answers 404, so the stored credits are served, as before.
- [ ] **Step 2: Write the failing test** `a stale movie is served from TMDB, merged with stored credits, then from the database`:
  - Follow a person whose filmography puts them in film F as cast; script `movieDetails[F.tmdb_id]` with 15 cast members where the followed person is at `order: 20` (outside the top 14, so only the stored credit shows them) and two Director/Writer crew.
  - Open F: the pulse appears, then CAST lists the followed person first, then TMDB's cast in billing order; the fixture's `byMovie[F]` is 1.
  - Poll `page.request.get('/api/v1/movies/<id>?include=credits')` (no browser cache) until two consecutive reads leave `byMovie[F]` unchanged, meaning the write has landed and reads are fresh; the last body's credits equal, in the same order, the credits the modal showed, and its `Cache-Control` is `private, max-age=300`.
  - A TMDB 500 for another stale film G: the modal shows the stored credits; the response's `Cache-Control` is `no-store`.
- [ ] **Step 3: Run** `make test-e2e`. Expected: the new test FAILS only if the fixture route is missing; implement the route and helper, then PASS for the whole suite.
- [ ] **Step 4: Update the docs:** in `movie-details.md` replace "it makes no TMDB call" and the FOLLOWING, Loading and Layout passages with the on-demand behaviour (the table from Task 6, the merge order, cache headers, span attributes), the new credit fields, followed-first tabs, the loading pulse and pre-drawn panels, and the 420 px card; mark the F012 design superseded.
- [ ] **Step 5: Run** `make lint && make test`. Expected: PASS.
- [ ] **Step 6: Commit** `test(e2e): cover on-demand credits; docs: describe on-demand movie credits`.
