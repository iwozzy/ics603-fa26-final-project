# F010 Watchlist Movies in the Timeline Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The timeline returns dated movies that are credited to a followed person **or** are on the guest's watchlist, and storyline search covers them.

**Architecture:** One extra `OR EXISTS (watchlist …)` branch in the timeline eligibility SQL feeds every read mode, probe and the storyline filter. The overview-embedding worker's pending query gains the same branch (across all guests), and `SaveMovie` requests a worker pass after each commit, like `FollowPerson` does.

**Tech Stack:** Python 3 / FastAPI / async SQLAlchemy + psycopg / PostgreSQL + pgvector; pytest; Playwright e2e.

**Spec:** [docs/superpowers/specs/2026-12-10-F010-watchlist-movies-in-timeline-design.md](../specs/2026-12-10-F010-watchlist-movies-in-timeline-design.md)

## Global Constraints

- No change to the HTTP contract, response shape, OpenAPI, cursor format/version, or frontend code.
- Ordering `(release_date DESC, id DESC)`, start at UTC today, the five read modes, `opposite_*` probes and page limits are unchanged.
- Movies with `release_date IS NULL` never appear, whatever their source.
- Watchlist movies are never marked or styled differently; seen status does not affect the timeline.
- Commands: unit/API `make test`; persistence `make test-integration` (needs Docker); e2e `make test-e2e`; lint `make lint`.

## Review Focus

1. **Another guest's watchlist leaks into my timeline**: the new branch must be scoped by `:profile_id`. Pinned in Task 1 (`test_other_guests_watchlist_never_leaks`).
2. **Movie both followed and saved is duplicated, or paging skips/repeats around it**: pinned in Task 1 (`test_followed_and_saved_movie_appears_once`, `test_mixed_sources_page_both_directions_without_gaps`).
3. **Watchlist-only future movie hidden**: the `newer_cursor` probe and `future_boundary` must see it. Pinned in Task 1 (`test_watchlist_only_future_movie_opens_the_future_edge`).
4. **Saved movie never becomes searchable**: the worker ignores it, or no pass runs after the save. Pinned in Task 2 and Task 3, and end-to-end in Task 4.
5. **Save fails because the worker trigger raised**: pinned in Task 3 (`test_on_committed_error_does_not_fail_the_save`).

---

### Task 1: Timeline eligibility includes the guest's watchlist

**Files:**
- Modify: `backend/src/lumiere/adapters/outbound/persistence/timeline_repository.py` (`_ELIGIBLE`, lines 18-25)
- Create: `backend/tests/integration/persistence/test_timeline_watchlist.py`
- Modify: `docs/architecture/timeline.md` ("Reading a guest's neighborhood": the eligibility sentence)

**Interfaces:**
- Consumes: `seed_owners`, `seed_movies`, `read`, `ids`, `PAST`, `FUTURE`, `TimelineUows` from `tests/integration/persistence/test_timeline.py`, plus `add_movie`, `search`, `E0`, `E1`, `QUERY` from `tests/integration/persistence/test_timeline_search.py`. `seed_owners` gives `owner` (follows persons 1, 2) and `other` (follows person 3).
- Produces: nothing new for later tasks.

The new file adds a local helper, `save(uow, profile_id: UUID, *movie_ids: int) -> None`, which inserts `WatchlistRow(profile_id=…, movie_id=…)` rows and flushes. It also adds `watchlist_only(uow, tmdb_id: int, release_date: date | None, *, embedding: list[float] | None = None) -> int`, which inserts a `MovieRow` with no credits and returns its id.

- [ ] **Step 1: Write the failing integration tests** in `test_timeline_watchlist.py`

```python
async def test_watchlist_only_movie_joins_followed_movies_in_date_order(timeline_uows):
    # owner follows: older=PAST-2d, newer=PAST; watchlist-only: middle=PAST-1d
    page = await read(timeline_uows, owner)
    assert ids(page) == [newer, middle, older]

async def test_watchlist_only_future_movie_opens_the_future_edge(timeline_uows):
    # followed past movie + watchlist-only FUTURE movie
    page = await read(timeline_uows, owner)
    assert ids(page) == [past] and page.newer_cursor is not None
    newer = await read(timeline_uows, owner, TimelineRequest(20, page.newer_cursor, "newer"))
    assert ids(newer) == [future]

async def test_mixed_sources_page_both_directions_without_gaps(timeline_uows):
    # four PAST movies: ids 1,3 followed (seed_movies), ids 2,4 watchlist-only
    # walk limit=2: top == [4th, 3rd], older == [2nd, 1st], back newer == [4th, 3rd]
    # anchored at the 3rd: ids == all four, anchor_index == 1

async def test_followed_and_saved_movie_appears_once(timeline_uows):
    # one movie credited to person 1 AND saved by owner
    assert ids(await read(timeline_uows, owner)) == [movie]

async def test_undated_watchlist_movie_is_excluded(timeline_uows):
    # dated followed movie + undated watchlist-only movie
    page = await read(timeline_uows, owner)
    assert ids(page) == [dated] and page.newer_cursor is None and page.older_cursor is None

async def test_other_guests_watchlist_never_leaks(timeline_uows):
    # movie saved only by `other`, no credits
    assert theirs not in ids(await read(timeline_uows, owner))
    assert ids(await read(timeline_uows, other)) == [theirs]

async def test_removing_from_watchlist_drops_only_watchlist_only_movies(timeline_uows):
    # saved_only (no credits) and saved_and_followed, both saved by owner; then delete both WatchlistRows and commit
    assert ids(await read(timeline_uows, owner)) == [saved_and_followed]

async def test_storyline_search_finds_embedded_watchlist_only_movie(timeline_uows):
    # watchlist-only movie with embedding=E0, followed movie with E1 (non-matching)
    assert ids(await search(timeline_uows, owner, TimelineRequest(q=QUERY))) == [saved]
```

Write each test's seeding to match its comment, then commit before reading. `read` asserts a single SQL statement per page.

- [ ] **Step 2: Run them to verify they fail**

Run: `make test-integration` (or with the DB up: `LUMIERE_RUN_PERSISTENCE=1 uv --directory backend run pytest tests/integration/persistence/test_timeline_watchlist.py -q`)
Expected: the watchlist-only assertions FAIL (movie missing). `test_followed_and_saved_movie_appears_once` and `test_other_guests_watchlist_never_leaks` may already pass.

- [ ] **Step 3: Widen `_ELIGIBLE`** to the predicate in the spec's Design §1: `movies.release_date IS NOT NULL AND (EXISTS (credits ⋈ follows …) OR EXISTS (SELECT 1 FROM watchlist WHERE watchlist.movie_id = movies.id AND watchlist.profile_id = :profile_id))`. Keep the string ending in `"\n"` so that `_MATCHES` still appends cleanly and `test_unfiltered_statements_unchanged` keeps passing unmodified.

- [ ] **Step 4: Run the persistence suite**

Run: `make test-integration`
Expected: all PASS, including the existing `test_timeline.py` and `test_timeline_search.py`.

- [ ] **Step 5: Update `docs/architecture/timeline.md`.** In "Reading a guest's neighborhood", say the eligibility probe matches a followed person's credit **or** the guest's watchlist row. Also add a short "Watchlist movies (F010)" paragraph that links the spec and notes that undated watchlist movies stay off.

- [ ] **Step 6: Commit**

```bash
git add backend/src/lumiere/adapters/outbound/persistence/timeline_repository.py backend/tests/integration/persistence/test_timeline_watchlist.py docs/architecture/timeline.md
git commit -m "feat(api): include the guest's watchlist movies in the timeline"
```

### Task 2: The embedding worker embeds watchlist movies

**Files:**
- Modify: `backend/src/lumiere/adapters/outbound/persistence/overview_embedding_repository.py` (`_PENDING` and its comment, lines 13-38)
- Modify: `backend/tests/integration/persistence/test_overview_embeddings.py`

**Interfaces:**
- Consumes: `seed_people`, `add_movie(…, people=())` (with `people=()` it adds no credits), `OverviewUows`, `PendingOverview`.
- Produces: nothing new.

- [ ] **Step 1: Write the failing test** in `test_overview_embeddings.py`. Change `seed_people` to return the two profile ids `(first, second)`; existing callers ignore the return value.

```python
async def test_pending_includes_any_guests_watchlist_movies(overview_uows):
    first, second = await seed_people(uow)
    saved = await add_movie(uow, 1, "Saved story", people=())
    await add_movie(uow, 2, "Unsaved story", people=())
    await add_movie(uow, 3, "Undated saved", people=(), release_date=None)
    await add_movie(uow, 4, None, people=())
    both = await add_movie(uow, 5, "Followed and saved", people=(1,))
    # WatchlistRow: second saves 1, 3 and 4; first saves 5
    assert pending == [PendingOverview(saved, "Saved story"), PendingOverview(both, "Followed and saved")]
```

- [ ] **Step 2: Run it to verify it fails**

Run: `LUMIERE_RUN_PERSISTENCE=1 uv --directory backend run pytest tests/integration/persistence/test_overview_embeddings.py -q` (DB up)
Expected: FAIL, because `saved` is missing from `pending`.

- [ ] **Step 3: Add `OR EXISTS (SELECT 1 FROM watchlist WHERE watchlist.movie_id = movies.id)`** to the follows `EXISTS` in `_PENDING`, wrapped in parentheses so the other filters still apply. Update the comment above `_PENDING` to say "a followed person's credit or any guest's watchlist".

- [ ] **Step 4: Run the persistence suite**

Run: `make test-integration`
Expected: all PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/src/lumiere/adapters/outbound/persistence/overview_embedding_repository.py backend/tests/integration/persistence/test_overview_embeddings.py
git commit -m "feat(api): embed overviews of watchlist movies"
```

### Task 3: Saving a movie requests an embedding pass

**Files:**
- Modify: `backend/src/lumiere/application/use_cases/watchlist.py` (`SaveMovie`)
- Modify: `backend/src/lumiere/bootstrap.py:298` (`save_movie=SaveMovie(...)`)
- Modify: `backend/tests/fakes/watchlist.py` (add `commit_error`)
- Modify: `backend/tests/unit/application/test_watchlist.py`
- Modify: `backend/tests/unit/test_embedding_worker_lifecycle.py`
- Modify: `docs/architecture/watchlist.md` and `docs/architecture/timeline.md` (the "Overview worker" trigger list)

**Interfaces:**
- Consumes: `OverviewEmbeddingWorker.request() -> None`; `ObservedSaveMovie` (`lumiere/observability.py:561`) wraps the use case in `.inner`, as `ObservedFollowPerson` does.
- Produces: `SaveMovie.__init__(self, factory: WatchlistUnitOfWorkFactory, *, on_committed: Callable[[], None] | None = None)`, stored as `self._on_committed`.

- [ ] **Step 1: Add `commit_error: Exception | None = None` to `MemoryWatchlist`.** `MemoryWatchlistTransaction.commit` raises it first when it is set, mirroring the following fake.

- [ ] **Step 2: Write the failing tests**, mirroring `tests/unit/application/test_following.py:270-323`

```python
async def test_on_committed_runs_once_after_each_save_commits(store, context):
    seen_commits: list[int] = []
    save = SaveMovie(store, on_committed=lambda: seen_commits.append(store.commits))
    await save.execute(identity(1), False, context)
    await save.execute(identity(1), True, context)
    assert seen_commits == [1, 2]

@pytest.mark.parametrize(("provider_id", "fails_with"), [(999, "missing_movie"), (11, "watchlist_limit")])
async def test_on_committed_is_skipped_when_the_save_rolls_back(store, context, provider_id, fails_with):
    # first save movies 1..10 without a listener; then:
    with pytest.raises(WatchlistFailed, match=fails_with): ...
    assert committed == []

async def test_on_committed_is_skipped_when_the_commit_fails(store, context):
    store.commit_error = RuntimeError("storage")
    # raises RuntimeError("storage"); committed == []

async def test_on_committed_error_does_not_fail_the_save(store, context):
    # listener raises RuntimeError; snapshot contains movie 1; store.commits == 1
```

In `test_embedding_worker_lifecycle.py`:

```python
async def test_save_movie_commit_requests_pass() -> None:
    container = bootstrap.build_container(runtime_settings())
    try:
        save = cast(SaveMovie, cast(ObservedSaveMovie, container.services.save_movie).inner)
        assert save._on_committed == container.embedding_worker.request
    finally:
        await container.close()
```

- [ ] **Step 3: Run them to verify they fail**

Run: `uv --directory backend run pytest tests/unit/application/test_watchlist.py tests/unit/test_embedding_worker_lifecycle.py -q`
Expected: FAIL with `TypeError: … unexpected keyword argument 'on_committed'`.

- [ ] **Step 4: Implement.** Give `SaveMovie` the keyword-only `on_committed` and call it after the `async with` block exits successfully. Swallow listener errors, as `FollowPerson._committed` does, with the comment `# noqa: BLE001, S110 — saving is independent of its listeners`. In `bootstrap.py`, wire `SaveMovie(watchlist_uows, on_committed=embedding_worker.request)`. `RemoveMovie` and `SetMovieSeen` stay unchanged.

- [ ] **Step 5: Run unit tests and lint**

Run: `make test && make lint`
Expected: all PASS, lint clean.

- [ ] **Step 6: Update docs.** In `docs/architecture/timeline.md`, under "Overview worker", visibility becomes "a followed person's credit or any guest's watchlist". The trigger list adds "after every committed watchlist save through `SaveMovie(on_committed=…)`". In `docs/architecture/watchlist.md`, add one line under `POST /api/v1/watchlist` saying that a committed save requests an embedding pass so the movie becomes searchable on the Timeline.

- [ ] **Step 7: Commit**

```bash
git add backend/src/lumiere/application/use_cases/watchlist.py backend/src/lumiere/bootstrap.py backend/tests/fakes/watchlist.py backend/tests/unit/application/test_watchlist.py backend/tests/unit/test_embedding_worker_lifecycle.py docs/architecture/watchlist.md docs/architecture/timeline.md
git commit -m "feat(api): request an overview embedding pass after a watchlist save"
```

### Task 4: End-to-end: a saved movie shows on the Timeline and is searchable

**Files:**
- Create: `e2e/tests/timeline-watchlist.spec.ts`

**Interfaces:**
- Consumes: `openMovies`, `saveFromSearch`, `searchInput`, `searchRow` (`e2e/support/movies.ts`); `enter`, `nav`, `region`, `searchable`, `embeddingAxes`, `fixtureUrl` (`e2e/support/timeline.ts`). The fixture server's `/__control` **replaces** the whole control object, so send movie scenarios and embedding axes in one call: `request.post(fixtureUrl + '/__control', { data: { movieScenarios: {}, ...embeddingAxes({ "Tim's father": 0 }) } })`.
- Fixture facts (`docs/samples/api/tmdb/v3/search/movie.json`): TMDB 122906 "About Time", 2013-06-27, overview starts "The night after another unsatisfactory New Year's party, Tim's father reveals…".

- [ ] **Step 1: Write the test**

```ts
test('a movie saved from search appears on the Timeline and is found by storyline', async ({ page }) => {
  // control as above; search "About Time"; read the search response to find the row index of provider_id 122906
  // saveFromSearch(page, index)
  await enter(page, () => nav(page, 'Timeline').click());
  await expect(region(page).getByRole('heading', { name: 'About Time', exact: true })).toBeVisible();
  await searchable(page, "Tim's father reveals a secret", 1);
});
```

The guest follows nobody, so the Timeline contains only the saved movie. Note that `searchable` polls until the worker's pass has run.

- [ ] **Step 2: Run it.** Tasks 1–3 are already in, so it should pass.

Run: `make test-e2e -- tests/timeline-watchlist.spec.ts` (or `npm --prefix e2e test -- tests/timeline-watchlist.spec.ts`)
Expected: PASS. To confirm the test proves something, temporarily remove the `OR EXISTS (watchlist …)` branch from `_ELIGIBLE`. The heading assertion should then fail. Restore the branch.

- [ ] **Step 3: Run the full e2e suite** to check nothing else moved.

Run: `make test-e2e`
Expected: all PASS.

- [ ] **Step 4: Commit**

```bash
git add e2e/tests/timeline-watchlist.spec.ts
git commit -m "test(e2e): saved movies appear on the timeline and in storyline search"
```
