# F006 watchlist architecture

Implemented from the [approved F006 design](../superpowers/specs/2026-12-01-F006-watchlist-design.md), 2026-12-01. A **Watchlist** tab lists every movie the guest has saved, in release-date order. Each row can be removed or have its seen status toggled. Both actions update the UI optimistically. Movies search stays one-way: it still offers only `Add +` and `Seen?`, so removing and un-seeing happen only on the Watchlist tab, just as unfollowing happens only on Following. This builds on [F005 save movies](save-movies.md) and mirrors [F002 unfollow](follow-people.md) wherever the design is silent.

```mermaid
flowchart TD
    Watchlist[Watchlist screen: Remove / Seen? / Seen ✔] --> Store[Shared optimistic ProfileStore]
    Movies[Movies search rows: Add + / Seen?] --> Store
    Store --> WatchHTTP[Watchlist adapter: serial POST / DELETE / PATCH]
    Store --> ProfileHTTP[Profile adapter: no-store GET /profile]
    WatchHTTP --> API[Guest resolution; same-origin check]
    ProfileHTTP --> API
    API --> Core[SaveMovie / RemoveMovie / SetMovieSeen / GetProfile]
    Core --> DB[(PostgreSQL: movies, watchlist)]
```

## HTTP contracts

### Release date replaces release year

`MovieSearchCandidateResponse` (Movies search) and the watchlist movie shape (`POST /api/v1/watchlist`, `GET /api/v1/profile`) now carry `release_date: "YYYY-MM-DD" | null` instead of `release_year`. The field is always present. Rows still display only the year, taken from the first four characters of the date. Older browser-cached search responses that carry `release_year` fail to parse. This breaking change was accepted: a force-reload fixes it. The backend `MovieSearchCandidate` domain object still keeps `release_year` internally for search selection.

### `DELETE /api/v1/watchlist` (operation `removeMovie`)

The body is exactly `{"provider":"tmdb","provider_id":122906}` (`RemoveMovieRequest`; strict integer `1..2^53-1`; extra fields are forbidden). The handler runs one statement on the `application` pool and commits before it responds:

```sql
DELETE FROM watchlist USING movies
WHERE watchlist.profile_id = :profile AND watchlist.movie_id = movies.id AND movies.tmdb_id = :provider_id
```

Success is an empty `204`. Removing an absent profile, movie, or watchlist row is a successful no-op.

### `PATCH /api/v1/watchlist` (operation `setMovieSeen`)

The body is exactly the F005 `POST` body, `{"provider":"tmdb","provider_id":122906,"seen":false}`. The schema is reused (`SaveMovieRequest`), and `seen` is a strict boolean. The handler runs one statement:

```sql
UPDATE watchlist SET seen = :seen FROM movies
WHERE watchlist.profile_id = :profile AND watchlist.movie_id = movies.id AND movies.tmdb_id = :provider_id
```

It never inserts a row and never touches `saved_at`. Success is an empty `204`. An absent row, or a `seen` value that is already set, is a successful no-op.

### Shared rules

Both endpoints follow the same rules as `DELETE /api/v1/following`:

- Same-origin check on the request.
- `Cache-Control: no-store` on both success and failure.
- Every failure is an empty `500`. This covers an invalid body, identity, or origin; missing or invalid guest credentials; storage errors; and deadlines.
- OpenAPI documents only `204` (no content) and `500`, with no `422`.
- No provider call, usage charge, catalog write, or hydration.
- Neither endpoint takes the profile lock. Removing a movie cannot exceed the cap, and setting seen never inserts.

`POST /api/v1/watchlist` keeps the F005 behavior exactly: seen is sticky (`seen = watchlist.seen OR excluded.seen`) and is still the only call Search makes. Since F010, a committed save also requests an overview-embedding pass (`SaveMovie(on_committed=…)`), so the saved movie can be found by storyline search on the Timeline, where watchlist movies now appear. A listener error never fails the save.

### Watchlist order

`list_movies`, which serves both `POST /watchlist` and `GET /profile`, orders by:

1. `release_date DESC NULLS FIRST`: undated movies first, then newest first.
2. `title ASC`.
3. `movie_id DESC`.

The client sorts its projected list with `compareWatchlistMovies` (`frontend/src/domain/watchlist.ts`), using only the first two keys: undated first, then ISO `releaseDate` descending as a string comparison, then `title` in code-point order. Sorting the server's confirmed data changes nothing. The client and server order can differ in two rare cases, which the owner accepted: two movies with the same date and the same title, or titles that PostgreSQL's collation orders differently from code points. Search does not depend on watchlist order.

## Client: `ProfileStore` watchlist lane

The watchlist lane changes from save-only to three intent kinds in one serial queue, which preserves click order. This mirrors how the following lane mixes follow and unfollow.

| Intent | Requested from | Request | On success |
| --- | --- | --- | --- |
| `save` | Movies search (`requestSave`, unchanged) | `POST` | the response replaces confirmed |
| `remove` | Watchlist (`requestRemove`) | `DELETE` | the movie is removed from the current confirmed list |
| `setSeen` | Watchlist (`requestSetSeen`) | `PATCH` | the movie's `seen` is set in the current confirmed list (no-op if absent) |

`useProfile()` returns `{ state, follow, unfollow, save, remove, setSeen, refresh }`. The request methods return `false` when an action is not allowed:

- `requestRemove` requires an active store, a confirmed watchlist, and the movie in the projected list.
- `requestSetSeen` additionally requires the target value to differ from the projected `seen`.
- The `requestSave` rules are unchanged, so Search can never un-add or un-see.

**Projection.** The view replays pending intents over the confirmed list in order:

- `save` adds an absent movie, or ORs `seen` into a present one.
- `remove` filters the movie out.
- `setSeen` sets `seen` on the movie if it is present.

The result is then sorted with `compareWatchlistMovies`, so a pending save from Search appears at its release-date position immediately. `canSave` counts the projected list, so a pending removal frees a Search slot at once.

**Failure.** A failure discards only the failed intent, and the projection is recomputed. A failed remove restores the movie at its sorted position, and a failed toggle restores the previous label, unless a later intent changes the outcome. Two examples follow from replay:

- Toggling twice when the first `PATCH` fails keeps the second click's value.
- Removing a movie whose save is still pending waits behind the save. If the save fails, the remove is still sent as a server no-op, and the movie ends absent either way.

The existing revision, epoch, and guest-generation guards apply unchanged. There is no retry and no reconciliation read.

## Watchlist screen

The route is `/watchlist` (`src/app/watchlist.tsx` → `WatchlistScreen`). It is registered as a singular stack screen, and its sidebar link `Watchlist` sits after Following. To fit four destinations in the 375px narrow top bar, compact links now use 4px horizontal padding and a 2px gap. Entering the route triggers the same `refresh()` profile read as Following.

The screen renders `RevealActionList` in `membership` selection mode over `state.watchlist.movies`. Each row is a `MovieSearchRow` (poster, title, year, one-line overview) with two buttons. Rows are keyed by `movieKey` (test IDs `watchlist-movie-tmdb:<id>`).

| Projected state | Actions |
| --- | --- |
| Watchlist not yet confirmed | none |
| Unseen | `Remove`, `Seen?` |
| Seen | `Remove`, `Seen ✔` |

Both labels are buttons here. In Search, `Seen ✔` is a status. Seen status never changes how a row looks or where it sits. Reveal, touch, and dismissal follow the Following rules.

`RevealActionList.restoreFocusAfter(item, action)` now also receives the activated action. The Watchlist restores keyboard focus only after `Remove`, which takes the row away. Focus moves to the list fallback, and returns to the row's first button if the remove fails. The seen toggle keeps its row and its button element, so focus stays on the toggle. Following ignores the new argument, and its behavior is unchanged. Removing the last movie leaves a blank screen, as Following does.

## Telemetry

The HTTP span name for `/api/v1/watchlist` depends on the method:

- `POST`: `http.watchlist.save`
- `DELETE`: `http.watchlist.remove`
- `PATCH`: `http.watchlist.set_seen`

The service spans `watchlist.remove` and `watchlist.set_seen` record finite `failure_category` values: watchlist categories, and `deadline` on timeout. They never record identities or titles.

## Verification

- **Backend unit tests:** validation (strict identity, strict `seen`), no profile lock, and absent-row no-ops.
- **API tests:** empty `204` and `500` contracts, `no-store`, malformed JSON, origin and cookie checks, and no catalog or usage work.
- **OpenAPI tests:** `removeMovie` and `setMovieSeen` with only `204` and `500`.
- **Observability tests:** span names and failure categories.
- **Integration tests (disposable PostgreSQL):**
  - remove is durable, repeatable, and isolated per guest;
  - set seen toggles both ways and preserves `saved_at`;
  - set seen never inserts;
  - removing a movie frees a slot at the cap;
  - the list order covers undated, newest, title, and id tiebreaks.
- **Frontend tests:** mappers, the comparator, repository status and body rules, every store intent and failure order, and Watchlist screen rendering and actions.
- **Fixture-provider e2e tests** (`e2e/tests/watchlist.spec.ts`):
  - sidebar navigation and release-date order;
  - routed undated and same-date order;
  - mouse remove held in flight and durable across reload, after which Search offers `Add +` again;
  - keyboard toggle both ways with focus kept on the toggle, persisted across reload, after which Search offers `Seen?` again;
  - real touch;
  - failed remove restores the row;
  - removing the last movie leaves a blank screen with focus on the list fallback.

Deferred: visual seen styling, filtering or grouping, movie details and trailers, user-chosen ordering, paging, undo, toasts, and cross-tab sync.

## F011 amendment, 2026-12-11: application ids

Watchlist movies in `GET /api/v1/profile` and `POST /api/v1/watchlist` now carry `id` (`movies.id`). Each watchlist write accepts either its existing TMDB body or an id body (`anyOf` in OpenAPI):

| Endpoint | TMDB form (unchanged) | Id form (new) |
|---|---|---|
| `POST /api/v1/watchlist` | `{"provider":"tmdb","provider_id":…,"seen":…}` | `{"id":…,"seen":…}` (`SaveMovieByIdRequest`) |
| `PATCH /api/v1/watchlist` | `{"provider":"tmdb","provider_id":…,"seen":…}` | `{"id":…,"seen":…}` (`SaveMovieByIdRequest`) |
| `DELETE /api/v1/watchlist` | `{"provider":"tmdb","provider_id":…}` | `{"id":…}` (`RemoveMovieByIdRequest`) |

Ids are strict integers in `1..2^53-1`, and extra fields are forbidden. The domain target is `MovieIdentity | StoredMovie`. `PATCH` and `DELETE` by id filter the guest's own rows on `watchlist.movie_id`, so they can touch only this guest's watchlist.

**Timeline guard on `POST` by id.** A save by id inserts only if the movie passes `TIMELINE_ELIGIBLE`, the timeline's own predicate: dated, with a credit from someone this guest follows, or already on this guest's watchlist. Anything else is the bare `500`. `POST` returns the whole watchlist with titles, overviews and posters, and movie ids are sequential. Without this guard, a save, read, remove loop could walk the entire stored catalogue, the exposure the details endpoint's visibility rule prevents. The modal offers Add only on movies a followed person reaches, so its saves always pass. A save by id still requests an overview-embedding pass on commit.

**Client.** `WatchlistMovie` carries `id` and, when it came from search, its TMDB identity. An optimistic save from the modal has only the id. `sameWatchlistMovie` matches two entries by `id` when both have one, otherwise by `provider:providerId`. That keeps a pending modal save and its confirmed entry as one row. A target with a TMDB identity is sent in the TMDB form, so Search and the Watchlist screen send exactly what they did before. An id-only target, from the modal or a pending modal save, is sent in the id form. Rows are keyed by `watchlistRowKey`. [F011 movie details architecture](movie-details.md)

## F014 amendment, 2026-12-12: Saved, Seen and Suggested sub-tabs

The Watchlist screen now opens on three sub-tabs, `Saved`, `Seen` and `Suggested` (`WatchlistTabs`, the shared `TabBar` with `idPrefix="watchlist"`). Saved is selected on load. The tabs use the same large style as Search's at every width. At 28 px the three labels need 332 px including padding, which overflows a 320 px viewport, so below 360 px the label font drops to 24 px (the `TabBar` `fontSize` prop). Everything else about the style stays the same. Panels are hidden as Search's are (`display: none` plus the same accessibility attributes), with ids and test IDs `watchlist-panel-<tab>`. The selected sub-tab is local state in the retained screen, so it survives visits to other screens; a reload starts on Saved. The profile refresh on focus is unchanged.

- **Saved** lists projected watchlist movies with `seen === false`; **Seen** lists those with `seen === true`. Both keep the release-date order and their own `RevealActionList` (`resultSetKey` `watchlist-saved` / `watchlist-seen`), active only while the route is focused and that sub-tab is selected.
- **Focus rule.** `Seen?` on Saved and `Seen ✔` on Seen now take the row off the current tab, so `restoreFocusAfter` returns true for every action. Focus moves to the list fallback, as it does for `Remove`. An optimistic toggle moves the row at once, and a failed request puts it back on its original tab.
- **Suggested** hosts the suggestion panel: [F014 movie suggestions architecture](movie-suggestions.md).

The F006 e2e "keyboard toggle both ways" case is now "seen toggle by keyboard moves the row between Saved and Seen with focus on the list". A "failed Seen? keeps the row on Saved" case is added.
