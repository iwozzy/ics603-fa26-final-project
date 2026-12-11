# F011 Timeline Movie Details Modal Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Tapping a timeline row opens a fixed-size modal with a poster-coloured strip, FOLLOWING / CAST / CREW tabs from stored credits, and Add / Seen actions. It is backed by a new `GET /api/v1/movies/{id}?include=credits`, application ids in the profile, and id forms of the watchlist writes.

**Architecture:**
- **Backend:** a new read path, port → `GetMovieDetails` use case → Postgres repository. It reuses the timeline's eligibility SQL so a guest can only read movies on their own timeline.
- **Watchlist writes:** they accept a `StoredMovie(id)` target alongside the TMDB `MovieIdentity`. `POST` by id is guarded by the same eligibility SQL.
- **Frontend:**
  - Data: the details flow through a port, use case and adapter into a hook.
  - Tabs and visibility: pure domain functions derive the tabs and whether the actions show.
  - Modal: a react-native `Modal` is opened from `TimelineScreen` state.
  - Strip colours: Color Thief samples the row's already-loaded, CORS-mode `<img>`.

**Tech Stack:**
- Backend: Python 3.13, FastAPI, Pydantic v2, async SQLAlchemy + psycopg, PostgreSQL, pytest.
- Frontend: Expo 58, React Native 0.88, react-native-web 0.21, zod, `@hey-api/openapi-ts`, Jest (`jest-expo`, ios platform by default), `colorthief` 3.5.
- Tests: Playwright e2e.

**Spec:** [docs/superpowers/specs/2026-12-11-F011-timeline-movie-details-modal-design.md](../specs/2026-12-11-F011-timeline-movie-details-modal-design.md)

## Global Constraints

- Application ids (`movies.id`, `people.id`) wherever the record is already stored. TMDB ids only where it may not be (search). Never add TMDB identity to the timeline or details responses.
- `GET /api/v1/movies/{id}`:
  - Same guest resolution as every endpoint (`services.guests.resolve(request.cookies.get(COOKIE_NAME), quota_ip_key(request, services), datetime.now(UTC))`).
  - Visible only when the movie satisfies the timeline eligibility predicate for this guest.
  - Success sends `Cache-Control: private, max-age=300`.
  - Unknown, invisible or invalid input returns a bare `500` with `Cache-Control: no-store`, identical in every case.
- Credit JSON keys, exactly: `id`, `name`, `profile_image_url`, `credit_type`, `credit_character`, `credit_order`, `credit_department`, `credit_job`. Profile image URL: `https://image.tmdb.org/t/p/w180_and_h180_face{path}`. Poster URL: `https://image.tmdb.org/t/p/w500{path}`.
- Credit order from the server: `credit_type ASC, credit_order ASC NULLS LAST, credits.id ASC`.
- Tab labels: `FOLLOWING`, `CAST`, `CREW`. The modal opens on FOLLOWING.
- Blank states:
  - An empty tab is blank: no message.
  - Loading shows no spinner.
  - A failed load shows no error and offers no retry.
- Action labels match search: `Add +` / `Added`, `Seen?` / `Seen ✔`. No action dismisses the modal.
- Strip: `linear-gradient(90deg, c1, c2, c3, c4, c5)` from Color Thief's 5-colour palette of the already-loaded poster element. Never refetch the poster. The fallback colour is `colors.surface`.
- Dismissal: a backdrop click or tap, Escape, or Android back.
- Commands:
  - Unit and API tests: `make test`.
  - Persistence tests: `make test-integration` (needs Docker).
  - e2e: `make test-e2e`.
  - Lint and typecheck: `make lint`.
  - Regenerate the contract: `make generate`. It writes `openapi.json` and `frontend/src/adapters/outbound/api/generated/`; commit both whenever a schema changes.

## Review Focus

1. **A movie outside the guest's timeline is readable by id.** Another guest's watchlist movie, or a movie reached only through someone else's follows, must give the same bare 500 as an unknown id, on both `GET /api/v1/movies/{id}` and `POST /api/v1/watchlist {id}`. Pinned in Task 2 (`test_details_hidden_outside_own_timeline`), Task 3 (`test_hidden_and_unknown_movies_fail_identically`) and Task 4 (`test_save_by_id_refuses_movie_off_the_timeline`).
2. **`GET /api/v1/movies/search` is captured by the `{id}` route.** Pinned in Task 3 (`test_search_route_still_wins_over_movie_id`).
3. **Poster sampling throws or returns too few colours.** Covers a tainted canvas, an image not yet loaded, and a flat poster with fewer than 5 colours. The modal must still open with the fallback strip, or a padded 5-stop gradient. Pinned in Task 7 (`samplePosterPalette` and `posterGradient` tests).
4. **Tapping Add before credits load makes the actions vanish.** The movie becomes saved, and saved movies wait for credits. Pinned in Task 6 (`actionsVisible` test `keeps actions for a movie unsaved at open`) and Task 9 (`Add keeps the action row`).
5. **A modal save duplicates or loses an entry.** An id-only pending entry must merge with the confirmed entry the server returns (which has both identities). Two different id-only entries must not collapse into one. Pinned in Task 5 (`sameWatchlistMovie` tests and `id save merges with the confirmed entry`).

---

### Task 1: Application ids in profile, following and watchlist responses

**Files:**
- Modify: `backend/src/lumiere/domain/people.py` (`PersonSummary`), `backend/src/lumiere/domain/watchlist.py` (`WatchlistMovie`)
- Modify: `backend/src/lumiere/adapters/outbound/persistence/following_repository.py` (`list_people`), `backend/src/lumiere/adapters/outbound/persistence/watchlist_repository.py` (`list_movies`)
- Modify: `backend/src/lumiere/adapters/inbound/http/schemas/following.py`, `backend/src/lumiere/adapters/inbound/http/schemas/watchlist.py`
- Modify: `backend/tests/fakes/following.py`, `backend/tests/fakes/watchlist.py`, `backend/tests/fakes/profile.py` (only where they construct these types)
- Test: `backend/tests/api/test_profile.py`, `backend/tests/api/test_following.py`, `backend/tests/api/test_watchlist.py`, `backend/tests/integration/persistence/test_following.py`, `backend/tests/integration/persistence/test_watchlist.py`
- Modify: `frontend/src/domain/people.ts`, `frontend/src/domain/watchlist.ts`, `frontend/src/adapters/outbound/api/following-mappers.ts`, `frontend/src/adapters/outbound/api/watchlist-mappers.ts`
- Test: `frontend/src/adapters/outbound/api/profile-repository.test.ts`
- Regenerate: `openapi.json`, `frontend/src/adapters/outbound/api/generated/*`

**Interfaces:**
- Produces (backend):
  - `PersonSummary.id: int | None = None` is the last field. Search results leave it `None`, followed people set `people.id`.
  - `WatchlistMovie.id: int` is the last field, set to `movies.id`.
  - `FollowedPersonResponse(PersonResponse)` adds `id: Annotated[int, Field(strict=True, gt=0, le=MAX_PROVIDER_ID)]`. `FollowingResponse.people: list[FollowedPersonResponse]` (max 3).
  - `WatchlistMovieResponse.id: Annotated[int, Field(strict=True, ge=1, le=MAX_MOVIE_ID)]`, with `MAX_MOVIE_ID` from `lumiere.domain.timeline`.
- Produces (frontend):
  - `PersonSummary.id?: number`.
  - `WatchlistMovie` gains `readonly id?: number`. Task 5 widens it further.
  - `mapFollowingSnapshot` and `mapProfileSnapshot` set `id` on followed people. `mapWatchlist` sets `id` on movies.

- [ ] **Step 1: Write failing backend tests**

```python
# tests/api/test_profile.py
async def test_profile_carries_application_ids(api: Api) -> None:
    # bootstrap a guest, follow one person and save one movie through the fakes
    body = (await api.client.get("/api/v1/profile")).json()
    assert body["following"]["people"][0]["id"] == <fake person id>
    assert body["watchlist"]["movies"][0]["id"] == <fake movie id>

# tests/api/test_watchlist.py: ABOUT_TIME gains "id": 1 (the MemoryWatchlist key)
# tests/integration/persistence/test_following.py
async def test_list_people_returns_people_ids(...)   # id == PersonRow.id
# tests/integration/persistence/test_watchlist.py
async def test_list_movies_returns_movie_ids(...)    # id == MovieRow.id
```

- [ ] **Step 2: Run to verify failure**

Run: `make test` and `make test-integration`.
Expected: the new tests FAIL on a missing `id` key or attribute.

- [ ] **Step 3: Implement the backend fields, schemas and fakes as listed in Interfaces**

- [ ] **Step 4: Run to verify pass**

Run: `make test`, `make test-integration`.
Expected: PASS.

- [ ] **Step 5: Regenerate the contract and map ids on the frontend**

Run `make generate`. Then add a test to `frontend/src/adapters/outbound/api/profile-repository.test.ts`:

```ts
it('maps application ids for followed people and watchlist movies', async () => {
  // response fixture with following.people[0].id = 17 and watchlist.movies[0].id = 550
  expect(profile.following.people[0].id).toBe(17);
  expect(profile.watchlist.movies[0].id).toBe(550);
});
```

Update the frontend domain types and mappers, and any TS fixtures typecheck flags.

- [ ] **Step 6: Verify**

Run: `make test` and `make lint`.
Expected: PASS, with no type or lint errors.

- [ ] **Step 7: Commit**

```bash
git add backend frontend/src openapi.json
git commit -m "feat(api): return application ids for followed people and watchlist movies"
```

---

### Task 2: Movie details read model with shared timeline eligibility

**Files:**
- Create: `backend/src/lumiere/adapters/outbound/persistence/eligibility.py`
- Modify: `backend/src/lumiere/adapters/outbound/persistence/timeline_repository.py` (import the shared predicate; delete the local `_ELIGIBLE`)
- Create: `backend/src/lumiere/domain/movie_details.py`, `backend/src/lumiere/application/ports/movie_details.py`, `backend/src/lumiere/application/use_cases/movie_details.py`
- Create: `backend/src/lumiere/adapters/outbound/persistence/movie_details_repository.py`, `backend/src/lumiere/adapters/outbound/persistence/movie_details_unit_of_work.py`
- Modify: `backend/src/lumiere/domain/errors.py` (add `MovieDetailsFailed(category)`, shaped like `WatchlistFailed`)
- Modify: `backend/tests/integration/persistence/conftest.py` (add a `movie_details_uows` fixture, like `timeline_uows`)
- Create: `backend/tests/fakes/movie_details.py`
- Test: `backend/tests/unit/application/test_movie_details.py`, `backend/tests/integration/persistence/test_movie_details.py`

**Interfaces:**
- Produces:
  - `eligibility.TIMELINE_ELIGIBLE: str`. This is the SQL fragment moved verbatim from `timeline_repository._ELIGIBLE`, with its comment. It references `movies.id`, `movies.release_date` and `:profile_id`.
  - `domain/movie_details.py`:
    ```python
    type CreditType = Literal["cast", "crew"]
    @dataclass(frozen=True)
    class MovieCredit:
        id: int; name: str; profile_image_url: str | None; credit_type: CreditType
        credit_character: str | None; credit_order: int | None
        credit_department: str | None; credit_job: str | None
    @dataclass(frozen=True)
    class MovieDetails:
        id: int; title: str; overview: str | None; poster_image_url: str | None
        release_date: date; credits: tuple[MovieCredit, ...] | None  # None when not requested
    ```
  - `ports/movie_details.py`:
    - `MovieDetailsRepository.read(profile_id: UUID, movie_id: int, *, with_credits: bool) -> MovieDetails | None`.
    - `MovieDetailsUnitOfWork` exposes `.movie_details`, with the same async-context-manager shape as `TimelineUnitOfWork`.
    - `MovieDetailsUnitOfWorkFactory`.
    - `GetMovieDetailsPort.execute(movie_id: int, include_credits: bool, context: GuestContext) -> MovieDetails`.
  - `use_cases/movie_details.py`:
    - `GetMovieDetails(factory)`.
    - An invalid id (per `valid_movie_id`) raises `MovieDetailsFailed("invalid_request")` without opening a unit of work.
    - When the repository returns `None`, it raises `MovieDetailsFailed("not_found")`.
  - `PostgresMovieDetailsUnitOfWork` maps `SearchFailed` to `MovieDetailsFailed(error.category)`, as `PostgresTimelineUnitOfWork` does.
  - `tests/fakes/movie_details.py`:
    - `StubMovieDetails(visible: dict[int, MovieDetails])` is a factory. Its transactions return the entry, with `credits=None` unless `with_credits`.
    - It records `calls: list[tuple[int, bool]]`.

- [ ] **Step 1: Write failing tests**

```python
# unit: tests/unit/application/test_movie_details.py
async def test_invalid_movie_id_fails_without_storage(): ...          # ids 0, -1, MAX_MOVIE_ID + 1, True
async def test_missing_movie_is_not_found(): ...                       # raises MovieDetailsFailed, category "not_found"
async def test_returns_details_and_passes_include_flag(): ...          # stub.calls == [(5, True)]

# integration: tests/integration/persistence/test_movie_details.py (reuse seed_owners from test_timeline)
async def test_details_visible_through_followed_credit(movie_details_uows): ...
async def test_details_visible_through_own_watchlist(movie_details_uows): ...
async def test_details_hidden_outside_own_timeline(movie_details_uows):
    # movie saved only by `other`; movie credited only to person 3 (followed by `other`); undated followed movie;
    # unknown id → each returns None for `owner`
async def test_credits_fields_and_order(movie_details_uows):
    # cast orders (2, None, 0) and two crew credits inserted crew-B then crew-A
    assert [(c.credit_type, c.credit_order) for c in details.credits] == [
        ("cast", 0), ("cast", 2), ("cast", None), ("crew", None), ("crew", None)]
    # crew in credits.id order; profile_image_url == "https://image.tmdb.org/t/p/w180_and_h180_face/p.jpg" or None
    # poster_image_url == "https://image.tmdb.org/t/p/w500/x.jpg"
async def test_without_credits_returns_none_credits(movie_details_uows): ...
```

- [ ] **Step 2: Run to verify failure**

Run: `make test` and `make test-integration`.
Expected: FAIL on import errors for the new modules.

- [ ] **Step 3: Extract `TIMELINE_ELIGIBLE`; implement the domain, port, use case, repository, unit of work and fake**

The repository makes one query for the movie: `SELECT … FROM movies WHERE movies.id = :movie_id AND {TIMELINE_ELIGIBLE}`. A second query, only when `with_credits`, joins `credits` to `people` in the Global Constraints order.

- [ ] **Step 4: Run to verify pass**

Run: `make test`, `make test-integration`.
Expected: PASS, including the existing timeline suites (`test_timeline*.py`), which prove the extraction changed nothing.

- [ ] **Step 5: Commit**

```bash
git add backend
git commit -m "feat(api): movie details read model scoped to the guest's timeline"
```

---

### Task 3: `GET /api/v1/movies/{id}` endpoint

**Files:**
- Create: `backend/src/lumiere/adapters/inbound/http/schemas/movie_details.py`
- Modify: `backend/src/lumiere/adapters/inbound/http/routers/v1/movies.py` (add the route **after** the two `/api/v1/movies/search` routes)
- Modify: `backend/src/lumiere/adapters/inbound/http/errors.py`:
  - `validation_failure`: a path starting with `/api/v1/movies/` that is not the search path sets `failure_category = "invalid_request"` and returns `failure_response()`.
  - `_failure_category`: add `MovieDetailsFailed` to the category tuple.
- Modify: `backend/src/lumiere/adapters/inbound/http/deps.py` (add `get_movie_details: GetMovieDetailsPort = field(kw_only=True)`), `backend/src/lumiere/bootstrap.py` (`movie_details_uows` and `GetMovieDetails(...)`), `backend/tests/api/conftest.py` (add `movie_details: StubMovieDetails` to `Api`)
- Test: `backend/tests/api/test_movie_details.py`, `backend/tests/api/test_openapi.py`
- Regenerate: `openapi.json`, frontend `generated/`

**Interfaces:**
- Consumes: `GetMovieDetails` and `StubMovieDetails` from Task 2.
- Produces:
  - The operation is `operationId="getMovieDetails"`, with `GET /api/v1/movies/{movie_id}` and the query `include: Literal["credits"] | None = None`.
  - Response model `MovieDetailsResponse`: `id`, `title`, `overview`, `poster_image_url`, `release_date: date`, `credits: list[MovieCreditResponse] | None = None`. It uses `response_model_exclude_unset=True`, and the router sets `credits` only when included.
  - `MovieCreditResponse` has the eight credit keys from Global Constraints.
  - Generated frontend types: `zMovieDetailsResponse` and `GetMovieDetailsData`.

- [ ] **Step 1: Write failing API tests** in `tests/api/test_movie_details.py`

```python
async def test_details_with_credits(api):
    r = await api.client.get("/api/v1/movies/550?include=credits")
    assert r.status_code == 200 and r.headers["cache-control"] == "private, max-age=300"
    assert r.json() == {"id": 550, "title": ..., "overview": ..., "poster_image_url": ..., "release_date": "2022-08-03",
                        "credits": [{"id": 17, "name": "Brad Pitt", "profile_image_url": None, "credit_type": "cast",
                                     "credit_character": "Ladybug", "credit_order": 0, "credit_department": "Acting", "credit_job": None}]}
async def test_details_without_include_omit_credits(api): ...          # "credits" not in body
async def test_hidden_and_unknown_movies_fail_identically(api): ...     # unknown id → 500, b"", no-store
@pytest.mark.parametrize("path", ["/api/v1/movies/0", "/api/v1/movies/abc", "/api/v1/movies/9007199254740992",
                                  "/api/v1/movies/550?include=cast"])
async def test_invalid_input_is_bare_500(api, path): ...
async def test_search_route_still_wins_over_movie_id(api):
    r = await api.client.get("/api/v1/movies/search?query=Alien")
    assert r.status_code == 200 and api.movie_details.calls == []
async def test_details_resolve_the_guest(api): ...                      # a request with no cookie still resolves a guest, as /timeline does
# test_openapi.py
def test_openapi_movie_details_contract(api): ...                       # operationId getMovieDetails; responses == {"200", "500"}; 500 has no content
```

- [ ] **Step 2: Run to verify failure**

Run: `make test`.
Expected: FAIL with 404s and a missing operation.

- [ ] **Step 3: Implement the schema, route, error mapping and wiring**

- [ ] **Step 4: Run to verify pass**

Run: `make test`.
Expected: PASS.

- [ ] **Step 5: Regenerate the contract**

Run `make generate`, then `make lint`.
Expected: clean.

- [ ] **Step 6: Commit**

```bash
git add backend openapi.json frontend/src/adapters/outbound/api/generated
git commit -m "feat(api): GET /api/v1/movies/{id} with stored credits"
```

---

### Task 4: Watchlist writes by application id

**Files:**
- Modify: `backend/src/lumiere/domain/watchlist.py`, `backend/src/lumiere/application/ports/watchlist.py`, `backend/src/lumiere/application/use_cases/watchlist.py`
- Modify: `backend/src/lumiere/adapters/outbound/persistence/watchlist_repository.py`
- Modify: `backend/src/lumiere/adapters/inbound/http/schemas/watchlist.py`, `backend/src/lumiere/adapters/inbound/http/routers/v1/watchlist.py`
- Modify: `backend/tests/fakes/watchlist.py` (`MemoryWatchlist` accepts `StoredMovie`; `eligible: set[int]` gates id saves)
- Test: `backend/tests/unit/application/test_watchlist.py`, `backend/tests/api/test_watchlist.py`, `backend/tests/integration/persistence/test_watchlist.py`
- Regenerate: `openapi.json`, frontend `generated/`

**Interfaces:**
- Produces (domain):
  - `@dataclass(frozen=True) class StoredMovie: id: int`.
  - `type WatchlistTarget = MovieIdentity | StoredMovie`.
- Produces (repository): `add`, `remove` and `set_seen` take `target: WatchlistTarget` in place of `identity`.
  - `add` with a `StoredMovie` selects its candidate as `MovieRow.id == target.id AND text(TIMELINE_ELIGIBLE)` bound to `profile_id`, so an ineligible movie returns `False`.
  - `remove` and `set_seen` with a `StoredMovie` filter `WatchlistRow.movie_id == target.id`.
- Produces (use cases):
  - `SaveMovie`, `RemoveMovie` and `SetMovieSeen` take `target: WatchlistTarget`.
  - `valid_target` keeps `valid_identity` for `MovieIdentity` and uses `valid_movie_id` for `StoredMovie`; an invalid target raises `WatchlistFailed("invalid_identity")`.
  - An ineligible id save raises `WatchlistFailed("missing_movie")`.
  - `on_committed` still fires after an id save.
- Produces (schemas):
  - `SaveMovieByIdRequest(id, seen)` and `RemoveMovieByIdRequest(id)`, both `extra="forbid"`, with `id: Annotated[int, Field(strict=True, ge=1, le=MAX_MOVIE_ID)]`.
  - Router bodies: `POST` and `PATCH` take `SaveMovieRequest | SaveMovieByIdRequest`; `DELETE` takes `RemoveMovieRequest | RemoveMovieByIdRequest`.
  - A local `to_target(body) -> WatchlistTarget`.

- [ ] **Step 1: Write failing tests**

```python
# api
async def test_save_by_id(api): ...                  # POST {"id": 1, "seen": False} → 200, the movie in the body has "id": 1
async def test_patch_by_id_sets_seen(api): ...       # 204; the profile then shows seen True
async def test_delete_by_id(api): ...                # 204; the movie is gone
@pytest.mark.parametrize("body", [{"id": 1}, {"id": 0, "seen": True}, {"id": 1, "seen": "yes"},
                                  {"id": 1, "provider": "tmdb", "provider_id": 1, "seen": True}])
async def test_invalid_id_bodies_fail(api, body): ...  # POST and PATCH → bare 500
# integration
async def test_save_by_id_refuses_movie_off_the_timeline(watchlist_uows): ...  # movie with no followed credit → add returns False
async def test_save_by_id_accepts_followed_movie_and_is_idempotent(watchlist_uows): ...
async def test_remove_and_set_seen_by_id_touch_only_own_rows(watchlist_uows): ...
# unit
async def test_id_save_runs_on_committed(): ...
```

- [ ] **Step 2: Run to verify failure**

Run: `make test` and `make test-integration`.
Expected: FAIL.

- [ ] **Step 3: Implement as listed in Interfaces, then update the call sites and fakes**

- [ ] **Step 4: Run to verify pass**

Run: `make test`, `make test-integration`.
Expected: PASS. Existing TMDB-form tests are unchanged.

- [ ] **Step 5: Regenerate the contract**

Run `make generate`, then `make lint`.
Expected: clean.

- [ ] **Step 6: Commit**

```bash
git add backend openapi.json frontend/src/adapters/outbound/api/generated
git commit -m "feat(api): watchlist save, remove and seen by movie id"
```

---

### Task 5: Frontend watchlist addressed by application id

**Files:**
- Modify: `frontend/src/domain/watchlist.ts`, `frontend/src/application/ports/watchlist-repository.ts`, `frontend/src/application/use-cases/{save-movie,remove-movie,set-movie-seen}.ts`
- Modify: `frontend/src/adapters/outbound/api/watchlist-repository.ts`
- Modify: `frontend/src/application/profile-store.ts`
- Modify: `frontend/src/adapters/inbound/ui/WatchlistScreen.tsx` (row ids via `watchlistRowKey`), `frontend/src/adapters/inbound/ui/MovieSearchRow.tsx` (prop type `Pick<MovieSearchCandidate, 'title' | 'releaseDate' | 'posterImageUrl' | 'overview'>`)
- Test: `frontend/src/domain/watchlist.test.ts`, `frontend/src/adapters/outbound/api/watchlist-repository.test.ts`, `frontend/src/application/profile-store.test.ts`

**Interfaces:**
- Produces (domain, `domain/watchlist.ts`):
  ```ts
  export interface StoredMovieRef { readonly id: number }
  export type WatchlistTarget = MovieIdentity | StoredMovieRef;
  export interface MovieFacts { readonly title: string; readonly releaseDate: string | null; readonly posterImageUrl: string | null; readonly overview: string | null }
  export type SaveableMovie = MovieSearchCandidate | (StoredMovieRef & MovieFacts);
  export type WatchlistMovie = MovieFacts & { readonly seen: boolean; readonly id?: number; readonly provider?: 'tmdb'; readonly providerId?: number };
  export function sameWatchlistMovie(a: Partial<StoredMovieRef & MovieIdentity>, b: Partial<StoredMovieRef & MovieIdentity>): boolean;
  export function watchlistRowKey(movie: WatchlistMovie): string; // movieKey when providerId is present, else 'id:' + id
  export function isTmdbTarget(target: WatchlistTarget): target is MovieIdentity; // providerId present
  ```
- Produces (store and repository):
  - `ProfileStore.requestSave(movie: SaveableMovie, seen: boolean)`.
  - `requestRemove(movie: WatchlistTarget)`.
  - `requestSetSeen(movie: WatchlistTarget, seen: boolean)`.
  - The `WatchlistRepository` and use-case methods take `WatchlistTarget`.
  - `HttpWatchlistRepository` sends the TMDB body when `isTmdbTarget`, else `{id}` / `{id, seen}`. Each body is parsed by the matching generated zod schema.

- [ ] **Step 1: Write failing tests**

```ts
// watchlist.test.ts
it('matches by id when both have ids', () => expect(sameWatchlistMovie({ id: 1, providerId: 9 }, { id: 1 })).toBe(true));
it('falls back to TMDB identity', () => expect(sameWatchlistMovie({ provider: 'tmdb', providerId: 9 }, { id: 1, provider: 'tmdb', providerId: 9 })).toBe(true));
it('never matches two id-only entries with different ids', () => expect(sameWatchlistMovie({ id: 1 }, { id: 2 })).toBe(false));
it('never matches entries sharing no identity', () => expect(sameWatchlistMovie({ id: 1 }, { provider: 'tmdb', providerId: 9 })).toBe(false));
// watchlist-repository.test.ts
it('sends {id, seen} for a stored movie on POST, PATCH and {id} on DELETE', ...);
it('keeps the TMDB body for a TMDB target', ...);
// profile-store.test.ts
it('id save merges with the confirmed entry', ...);   // requestSave({id: 550, ...facts}, false) → pending shows one movie; the POST resolves with {id: 550, provider, providerId} → exactly one movie
it('id remove and setSeen apply to an entry confirmed with both identities', ...);
it('refuses an id save already on the watchlist unless it upgrades to seen', ...);
```

- [ ] **Step 2: Run to verify failure**

Run: `npm --prefix frontend test -- --runInBand watchlist profile-store`.
Expected: FAIL.

- [ ] **Step 3: Implement the types and helpers; switch every `movieKey` comparison in `ProfileStore` (`requestSave`, `requestRemove`, `requestSetSeen`, `drainWatchlist`, `watchlistView`) to `sameWatchlistMovie`**

Key the pending map with `watchlistRowKey` of the resulting `movies` entry. Search keeps passing `MovieSearchCandidate`. The Watchlist screen passes the entry itself, which uses the TMDB form whenever the entry has one.

- [ ] **Step 4: Run to verify pass**

Run: `make test` and `make lint`.
Expected: PASS. The existing Search, Watchlist and profile-store tests are unchanged.

- [ ] **Step 5: Commit**

```bash
git add frontend/src
git commit -m "feat(web): address watchlist entries by application id"
```

---

### Task 6: Frontend movie details data and tab derivation

**Files:**
- Create: `frontend/src/domain/movie-details.ts`, `frontend/src/domain/movie-details.test.ts`
- Modify: `frontend/src/domain/errors.ts` (`export class MovieDetailsFailed extends Error {}`)
- Create: `frontend/src/application/ports/movie-details-repository.ts`, `frontend/src/application/use-cases/get-movie-details.ts`
- Create: `frontend/src/adapters/outbound/api/movie-details-repository.ts`, `frontend/src/adapters/outbound/api/movie-details-mappers.ts`, `frontend/src/adapters/outbound/api/movie-details-repository.test.ts`
- Create: `frontend/src/adapters/inbound/ui/MovieDetailsContext.tsx`, `frontend/src/adapters/inbound/ui/useMovieDetails.ts`, `frontend/src/adapters/inbound/ui/useMovieDetails.test.tsx`
- Modify: `frontend/src/bootstrap/container.ts` (`getMovieDetails`), `frontend/src/bootstrap/Providers.tsx` (`MovieDetailsContext.Provider value={container}`)

**Interfaces:**
- Produces (domain, `domain/movie-details.ts`):
  ```ts
  export interface MovieCredit { readonly id: number; readonly name: string; readonly profileImageUrl: string | null; readonly creditType: 'cast' | 'crew'; readonly character: string | null; readonly order: number | null; readonly department: string | null; readonly job: string | null }
  export interface MovieDetails { readonly id: number; readonly title: string; readonly overview: string | null; readonly posterImageUrl: string | null; readonly releaseDate: string; readonly credits: readonly MovieCredit[] }
  export interface CreditPerson { readonly id: number; readonly name: string; readonly profileImageUrl: string | null; readonly roles: readonly string[] }
  export function followingPeople(credits: readonly MovieCredit[], followed: readonly { readonly id?: number }[]): CreditPerson[];
  export function castPeople(credits: readonly MovieCredit[]): CreditPerson[];
  export function crewPeople(credits: readonly MovieCredit[]): CreditPerson[];
  export function actionsVisible(input: { savedAtOpen: boolean; credits: readonly MovieCredit[] | null; followed: readonly { readonly id?: number }[] }): boolean;
  ```
  - The `role` for a cast credit is its `character`; for a crew credit, its `job`. Null roles are skipped.
  - Within a tab, a person appears once, at their first credit's position, with their roles in credit order.
  - `followingPeople` follows the `followed` order, and lists cast roles before crew roles.
  - `castPeople` sorts by `order` ascending with nulls last (stable).
  - `crewPeople` keeps server order.
  - `actionsVisible` is `!savedAtOpen || (credits !== null && credits.some(c => followed ids include c.id))`.
- Produces (data access):
  - `MovieDetailsRepository.get(id: number, signal: AbortSignal): Promise<MovieDetails>`.
  - `GetMovieDetails.execute(id, signal)`.
  - `HttpMovieDetailsRepository(fetchImpl, sessions)` GETs `` `/api/v1/movies/${id}?include=credits` `` with `credentials: 'same-origin'`. It must **not** set `cache: 'no-store'`, so the `max-age=300` applies. It uses `withDeadline` and `sessions.ensure`, maps through `zMovieDetailsResponse`, and throws `MovieDetailsFailed` on any failure.
- Produces (hook): `useMovieDetails(movieId: number | null): MovieDetails | null`.
  - It fetches when `movieId` changes and aborts on change or unmount.
  - A failure leaves `null`.

- [ ] **Step 1: Write failing tests**

```ts
// movie-details.test.ts
it('FOLLOWING keeps followed order and excludes unfollowed people', ...); // followed [{id:3},{id:1}] → ids [3, 1]
it('groups one person per tab with roles joined in order', ...);          // crew Writer + Director for id 2 → roles ['Writer', 'Director']
it('FOLLOWING lists cast roles before crew roles', ...);                  // roles ['Ladybug', 'Producer']
it('CAST sorts by order with nulls last', ...);
it('CREW keeps server order', ...);
it('shows actions at once for a movie unsaved at open', () => expect(actionsVisible({ savedAtOpen: false, credits: null, followed: [] })).toBe(true));
it('keeps actions for a movie unsaved at open', ...);                     // savedAtOpen false stays true whatever the credits
it('hides actions for a saved movie until credits load', ...);            // credits null → false
it('hides actions for a watchlist-only movie', ...);                      // credits without followed ids → false
it('shows actions for a saved movie with a followed credit', ...);
// movie-details-repository.test.ts
it('requests include=credits without no-store and maps every credit field', ...);
it('throws MovieDetailsFailed on 500 and on schema mismatch', ...);
// useMovieDetails.test.tsx
it('aborts the previous request when the id changes and ignores its result', ...);
it('returns null after a failure', ...);
```

- [ ] **Step 2: Run to verify failure**

Run: `npm --prefix frontend test -- --runInBand movie-details useMovieDetails`.
Expected: FAIL.

- [ ] **Step 3: Implement the domain functions, port, use case, adapter and mapper, context, hook and wiring**

- [ ] **Step 4: Run to verify pass**

Run: `make test` and `make lint`.
Expected: PASS, with lint boundaries clean.

- [ ] **Step 5: Commit**

```bash
git add frontend/src
git commit -m "feat(web): movie details data and tab derivation"
```

---

### Task 7: CORS-mode timeline posters and the poster palette

**Files:**
- Modify: `frontend/package.json` and lockfile (`npm --prefix frontend install colorthief@^3.5.0`)
- Create: `frontend/src/adapters/inbound/ui/TimelinePoster.tsx` (native: today's RN `Image` with `resizeMode="cover"`), `frontend/src/adapters/inbound/ui/TimelinePoster.web.tsx`
- Modify: `frontend/src/adapters/inbound/ui/MovieRow.tsx` (render `TimelinePoster` in the existing slot; expose the element through `posterRef`)
- Create: `frontend/src/adapters/inbound/ui/poster-palette.ts` (native), `frontend/src/adapters/inbound/ui/poster-palette.web.ts`, `frontend/src/adapters/inbound/ui/poster-palette.test.ts`
- Create: `frontend/src/adapters/inbound/ui/ThemedStrip.tsx` (native), `frontend/src/adapters/inbound/ui/ThemedStrip.web.tsx`
- Modify: `e2e/support/timeline.ts` (`posters()`: `route.fulfill` adds `headers: { 'Access-Control-Allow-Origin': '*' }`)
- Test: `frontend/src/adapters/inbound/ui/MovieRow.test.tsx`

**Interfaces:**
- Produces:
  - Poster: `TimelinePoster({ uri, onError, posterRef }: { uri: string; onError(): void; posterRef?: (element: unknown) => void })`. The web version renders `<img src={uri} crossOrigin="anonymous" alt="" aria-hidden draggable={false}>`, absolutely filling the slot with `objectFit: 'cover'`, and passes the element to `posterRef`.
  - `MovieRow({ movie, posterRef? })`. The `poster-slot` testID and the failure fallback are unchanged.
  - `posterGradient(colors: readonly string[]): string | null`. It lives in `poster-palette.ts` and is re-exported by the web file. It returns `null` for an empty array; otherwise it pads to 5 by repeating the last colour and returns `` `linear-gradient(90deg, ${c1}, …, ${c5})` ``.
  - `samplePosterPalette(element: unknown): readonly string[] | null`:
    - Native always returns `null`.
    - Web returns `null` unless the element is an `HTMLImageElement` with `complete && naturalWidth > 0`.
    - Otherwise it returns `getPaletteSync(element, { colorCount: 5 })?.map(c => c.hex()) ?? null` inside `try`, so any throw returns `null`.
  - `ThemedStrip({ gradient }: { gradient: string | null })`, 8px tall. The web version renders a `div` with `backgroundImage: gradient` when present; otherwise both versions use `colors.surface`.

- [ ] **Step 1: Write failing tests**

```ts
// poster-palette.test.ts; import the web module directly: './poster-palette.web'
it('pads a short palette to five stops', () =>
  expect(posterGradient(['#111111', '#222222'])).toBe('linear-gradient(90deg, #111111, #222222, #222222, #222222, #222222)'));
it('returns null for no colours', () => expect(posterGradient([])).toBeNull());
it('returns null for an image that has not loaded', ...);               // { complete: false } / naturalWidth 0
it('returns null when sampling throws (tainted canvas)', ...);         // jest.mock('colorthief', () => ({ getPaletteSync: () => { throw new Error('SecurityError'); } }))
it('returns hex colours from Color Thief', ...);                       // mocked getPaletteSync → [{ hex: () => '#aa0000' }, ...]
it('native sampling is always null', ...);                             // import './poster-palette'
// MovieRow.test.tsx
it('passes the rendered poster element to posterRef', ...);
```

- [ ] **Step 2: Run to verify failure**

Run: `npm --prefix frontend test -- --runInBand poster-palette MovieRow`.
Expected: FAIL.

- [ ] **Step 3: Install `colorthief`; implement the poster, palette and strip; update the e2e stub header**

- [ ] **Step 4: Verify**

Run: `make test`, `make lint`, `make test-e2e -- timeline`.
Expected: PASS. The existing timeline e2e suites still show posters loading in CORS mode.

- [ ] **Step 5: Commit**

```bash
git add frontend e2e/support/timeline.ts
git commit -m "feat(web): CORS-mode timeline posters and poster palette sampling"
```

---

### Task 8: Shared tab bar and person avatar

**Files:**
- Create: `frontend/src/adapters/inbound/ui/TabBar.tsx`, `frontend/src/adapters/inbound/ui/PersonAvatar.tsx`
- Modify: `frontend/src/adapters/inbound/ui/SearchTabs.tsx` (becomes a thin wrapper over `TabBar`), `frontend/src/adapters/inbound/ui/PersonRow.tsx` (uses `PersonAvatar`)
- Test: `frontend/src/adapters/inbound/ui/TabBar.test.tsx`; the existing `SearchTabs.test.tsx`, `SearchScreen.test.tsx` and e2e `search-tabs.spec.ts` must pass unchanged

**Interfaces:**
- Produces:
  - `TabBar<T extends string>({ tabs, selected, onSelect, label, idPrefix, size }: { tabs: readonly { key: T; label: string }[]; selected: T; onSelect(tab: T): void; label: string; idPrefix: string; size: 'large' | 'compact' })`.
    - It keeps all of `SearchTabs`' behaviour, generalised to N tabs: ARIA tablist and tab roles, `aria-controls={idPrefix + '-panel-' + key}`, `nativeID={idPrefix + '-tab-' + key}`, roving `tabIndex`, Arrow keys with wraparound, Home and End, Space, and the `:focus-visible` outline.
    - `large` reproduces today's search styling.
    - `compact` uses a 15px uppercase label, `letterSpacing: 1`, the same selected underline and colours, a 20px gap and `minHeight: 44`.
  - `PersonAvatar({ name, imageUrl, size = 58 }: { name: string; imageUrl: string | null; size?: number })` is the photo-or-silhouette block from `PersonRow`, with the same accessibility labels.

- [ ] **Step 1: Write failing tests**

```ts
it('cycles three tabs with ArrowRight/ArrowLeft and jumps with Home/End', ...);
it('marks only the selected tab aria-selected and tabbable', ...);
```

- [ ] **Step 2: Run to verify failure**

Run: `npm --prefix frontend test -- --runInBand TabBar`.
Expected: FAIL.

- [ ] **Step 3: Extract `TabBar` and `PersonAvatar`; rewrite `SearchTabs` and `PersonRow` on top of them**

- [ ] **Step 4: Verify**

Run: `make test`, `make lint`, `make test-e2e -- search-tabs`.
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add frontend/src
git commit -m "refactor(web): extract TabBar and PersonAvatar"
```

---

### Task 9: The movie details modal on the timeline

**Files:**
- Create: `frontend/src/adapters/inbound/ui/MovieDetailsModal.tsx`, `frontend/src/adapters/inbound/ui/CreditRow.tsx`, `frontend/src/adapters/inbound/ui/MovieDetailsModal.test.tsx`
- Modify: `frontend/src/adapters/inbound/ui/TimelineList.tsx` (rows pressable; `onOpenMovie` prop), `frontend/src/adapters/inbound/ui/TimelineScreen.tsx` (open state; renders the modal)
- Test: `frontend/src/adapters/inbound/ui/TimelineScreen.test.tsx`

**Interfaces:**
- Consumes:
  - From Task 6: `useMovieDetails`, `followingPeople`, `castPeople`, `crewPeople`, `actionsVisible`.
  - From Task 7: `samplePosterPalette`, `posterGradient`, `ThemedStrip`.
  - From Task 8: `TabBar`, `PersonAvatar`.
  - From Task 5: `useProfile()`'s `save`, `remove` and `setSeen` with `SaveableMovie` / `WatchlistTarget`.
- Produces:
  - `MovieDetailsModal({ movie, poster, onClose }: { movie: MovieSummary; poster: unknown; onClose(): void })`.
  - `CreditRow({ person }: { person: CreditPerson })` shows `PersonAvatar` at 48, the name, and `roles.join(' · ')` muted below it (omitted when empty).
  - `TimelineList` gains `onOpenMovie(movie: MovieSummary, poster: unknown): void`.
  - Each row is wrapped in a `Pressable` with `accessibilityRole="button"` and `accessibilityLabel={movie.title}`. It keeps the existing `testID` and `onLayout` view, collects the poster element via `MovieRow`'s `posterRef`, and calls `onOpenMovie` on press.

Modal behaviour, all values from the spec:
- Structure:
  - `<Modal transparent visible animationType="fade" onRequestClose={onClose}>`.
  - Behind the card, a full-screen backdrop `Pressable` with `accessibilityLabel="Close movie details"`, `onPress={onClose}` and a translucent dark fill.
  - In front, the centred card: `role="dialog"`, `aria-modal`, `aria-label={movie.title}`, `testID="movie-details"`.
- Card size: width `min(480, window width − 32)`, height `min(640, window height − 64)`, from `useWindowDimensions`. The size is fixed, and the card has `borderRadius: 16` with `overflow: 'hidden'`.
- Contents, top to bottom:
  - `ThemedStrip`, with its gradient computed once on mount from `samplePosterPalette(poster)` and then `posterGradient`.
  - `TabBar size="compact"` with tabs `FOLLOWING` / `CAST` / `CREW`. It starts on FOLLOWING and uses `idPrefix="movie-details"`.
  - A `ScrollView` with `flex: 1`, which is the only scrolling part. It holds the `CreditRow`s, and is blank while details are `null`, on failure and when empty.
  - The action row.
- `savedAtOpen` is captured on first render as `watchlist.movies.some(m => m.id === movie.id)`.
- The action row renders only when all of these hold:
  - `watchlist.confirmed !== null`;
  - `actionsVisible({ savedAtOpen, credits: details?.credits ?? null, followed: following.people })`;
  - either an entry exists, or `watchlist.canSave`.
- Buttons, where `entry = watchlist.movies.find(m => m.id === movie.id)`:
  - No entry: `Add +` calls `save({ id, title, releaseDate, posterImageUrl, overview }, false)`, and `Seen?` calls `save(…, true)`.
  - Entry present: `Added` calls `remove({ id })`, `Seen?` calls `setSeen({ id }, true)`, and `Seen ✔` calls `setSeen({ id }, false)`.
- `TimelineScreen` holds `open: { movie: MovieSummary; poster: unknown } | null` and clears it when the guest generation changes.

- [ ] **Step 1: Write failing tests** (`MovieDetailsModal.test.tsx`, with a fake details context and a real `ProfileStore` on fakes)

```ts
it('opens on FOLLOWING showing followed people in profile order with joined roles', ...);
it('switches to CAST and CREW', ...);
it('renders blank, with no spinner or message, while loading, after a failure and for an empty tab', ...);
it('shows Add + and Seen? at once for an unsaved movie before details resolve', ...);
it('Add keeps the action row', ...);       // press Add + → "Added" visible and the row remains while details are still pending
it('hides actions for a watchlist-only movie and while a saved movie waits for credits', ...);
it('shows Added and Seen ✔ for a saved followed movie and toggles them by id', ...); // the fake repository records {id} targets
it('hides Add + and Seen? when the watchlist is full and the movie is unsaved', ...);
it('backdrop press and onRequestClose call onClose; actions never do', ...);
it('uses the fallback strip when the poster cannot be sampled', ...);
// TimelineScreen.test.tsx
it('pressing a row opens the modal for that movie and closing returns to the list', ...);
```

- [ ] **Step 2: Run to verify failure**

Run: `npm --prefix frontend test -- --runInBand MovieDetailsModal TimelineScreen`.
Expected: FAIL.

- [ ] **Step 3: Implement `CreditRow`, `MovieDetailsModal` and the `TimelineList` / `TimelineScreen` wiring**

- [ ] **Step 4: Verify**

Run: `make test`, `make lint`.
Expected: PASS. The existing `TimelineScreen` and `TimelineGestures` tests still pass.

- [ ] **Step 5: Commit**

```bash
git add frontend/src
git commit -m "feat(web): timeline movie details modal"
```

---

### Task 10: End-to-end coverage and architecture docs

**Files:**
- Create: `e2e/tests/timeline-movie-details.spec.ts`
- Create: `docs/architecture/movie-details.md`
- Modify: `docs/architecture/watchlist.md` (id forms; the `POST`-by-id timeline guard), `docs/architecture/follow-people.md` (`id` on followed people), `docs/architecture/timeline.md` (rows open the modal; the shared `TIMELINE_ELIGIBLE`)

**Interfaces:**
- Consumes: `prepare`, `follow`, `hydrated`, `enter`, `movies`, `filmography`, `movieRow` and `posters` from `e2e/support/timeline.ts`.
  - `filmography` gives every film the cast role `Visitor`, and the first film the crew roles `Writer` and `Director`.
  - `movies(base, …)` leaves posters null at indexes 0, 3, 6, …

- [ ] **Step 1: Write the e2e spec**

```ts
test('a timeline movie opens its details, toggles the watchlist and dismisses', async ({ page }) => {
  // prepare + follow one fixture person with movies(base, 3, 0); wait for hydration; enter the Timeline
  // 1. click the row of film index 0 → dialog visible; FOLLOWING shows "Fixture person N" with "Visitor · Writer · Director"
  // 2. the CAST tab shows "Visitor"; the CREW tab shows one row with "Writer · Director"
  // 3. press "Add +" → "Added" visible and the dialog still open; GET /api/v1/profile has a watchlist movie whose id equals the row id
  // 4. press "Seen?" → "Seen ✔"; the dialog stays open
  // 5. press Escape → the dialog is gone and the row is focused; reopen and click the backdrop corner → the dialog is gone
});

test('the strip is a gradient of the loaded poster', async ({ page }) => {
  // route image.tmdb.org to a five-stripe multi-colour image with Access-Control-Allow-Origin: *;
  // open film index 1 (has a poster) → the strip's computed background-image starts with "linear-gradient(90deg"
  // and the poster URL was requested exactly once
  // open film index 0 (no poster) → no background-image; the fallback colour shows
});
```

If Chromium refuses to sample an SVG, serve a small PNG built in the spec instead; the assertion stays the same.

- [ ] **Step 2: Run**

Run: `make test-e2e -- timeline-movie-details`.
Expected: PASS.

- [ ] **Step 3: Write the docs**

Cover the endpoint, its visibility rule and cache header, the tab derivation, the action visibility rule and the CORS poster requirement.

- [ ] **Step 4: Run the full suite**

Run: `make lint && make test && make test-integration && make test-e2e`.
Expected: all PASS.

- [ ] **Step 5: Commit**

```bash
git add e2e/tests/timeline-movie-details.spec.ts docs/architecture
git commit -m "test(e2e): timeline movie details modal; docs: movie details architecture"
```
