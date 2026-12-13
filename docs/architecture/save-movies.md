# F005 save movies architecture

Implemented from the [approved F005 design](../superpowers/specs/2026-11-30-F005-save-movies-design.md), 2026-11-30. Guests save movies from Movies search to a watchlist of at most one hundred movies (ten until the 2026-12-13 UI polish batch), optionally marking a movie seen. Seen implies saved: a watchlist movie is either **saved** or **saved and seen**. F005 itself had no Watchlist screen, removal, or un-seeing; [F006 watchlist](watchlist.md) adds them on a separate tab, and Search stays one-way. The same increment adds `GET /api/v1/profile`, the single read the client now uses for following and watchlist. Behavior mirrors [F002 following](follow-people.md) wherever the design is silent.

```mermaid
flowchart TD
    Movies[Movies search rows: Add + / Seen?] --> Store[Shared optimistic ProfileStore]
    People[People search rows: Follow +] --> Store
    Following[Following screen: Unfollow] --> Store
    Store --> Session[Shared guest bootstrap and creation events]
    Store --> ProfileHTTP[Profile adapter: no-store GET /profile]
    Store --> FollowHTTP[Following adapter: serial POST/DELETE]
    Store --> WatchHTTP[Watchlist adapter: serial POST]
    ProfileHTTP --> API[Guest resolution; same-origin check on mutations]
    FollowHTTP --> API
    WatchHTTP --> API
    API --> Core[Framework-free GetProfile / FollowPerson / SaveMovie use cases]
    Core --> UOW[Async UoWs on the application pool]
    UOW --> DB[(PostgreSQL: guest_profiles, people, follows, movies, watchlist)]
```

## HTTP contracts

`POST /api/v1/watchlist` (operation `saveMovie`) accepts exactly `{"provider":"tmdb","provider_id":122906,"seen":false}`. `seen` is a strict boolean: `false` is `Add +`, `true` is `Seen?`. IDs are strict integers in `1..2^53-1`; extra fields, missing `seen`, unsupported providers, and undecodable JSON fail before storage. Success returns **only** the watchlist:

```json
{"movies": [{"provider": "tmdb", "provider_id": 122906, "title": "About Time",
             "release_date": "2013-06-27", "poster_image_url": "https://image.tmdb.org/t/p/w92/…",
             "overview": "…", "seen": false}],
 "limit": 100}
```

Each movie has the search candidate's six public fields plus `seen`. `poster_image_url` expands the stored bare TMDB path with the same `w92` helper Movies search uses (`poster_image_url()` in `tmdb_movies/mapper.py`); Since F006, `release_date` (ISO date, `null` when undated) replaces `release_year` here and in Movies search, and movies are ordered `release_date DESC NULLS FIRST, title ASC, movie_id DESC` (F005 shipped `release_year` and `saved_at DESC, movie_id DESC`). Internal IDs and `saved_at` are not exposed. There is no watchlist `GET`; F006 adds `DELETE` and `PATCH` (see [watchlist](watchlist.md)).

`GET /api/v1/profile` (operation `getProfile`) returns both lists, each with exactly the shape of its POST response:

```json
{"following": {"people": [], "limit": 50}, "watchlist": {"movies": [], "limit": 100}}
```

Both endpoints use existing guest-cookie resolution and return `Cache-Control: no-store` on success and failure. Every failure is an empty `500`, including invalid body/identity/origin, missing profile or movie, the cap, storage, and deadline; OpenAPI advertises no `422`. POST applies the existing origin check. Neither endpoint calls the provider, charges usage, writes catalog data, or enqueues hydration.

`GET`, `POST`, and `DELETE /api/v1/following` keep their F002 contracts and are still served. `POST /api/v1/following` still returns only following. The client no longer calls `GET /api/v1/following`.

## Durable transaction

Migration `0012_watchlist` adds:

```sql
CREATE TABLE watchlist (
    profile_id uuid NOT NULL REFERENCES guest_profiles(id),
    movie_id bigint NOT NULL REFERENCES movies(id),
    saved_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    seen boolean NOT NULL DEFAULT false,
    PRIMARY KEY (profile_id, movie_id)
);
```

A row's existence means the movie is saved. Downgrade drops only `watchlist`.

`SaveMovie` mirrors Follow's transaction on the `application` pool:

1. Lock the resolved guest profile with `SELECT … FOR UPDATE`; a missing profile fails (`session`).
2. One upsert statement resolves `movies.tmdb_id` in a CTE and runs `INSERT … SELECT … ON CONFLICT (profile_id, movie_id) DO UPDATE SET seen = watchlist.seen OR excluded.seen`, then selects the movie CTE so repeats still report that the local movie exists. A missing movie fails (`missing_movie`). `saved_at` is never updated on conflict, and `seen` is never cleared.
3. Read the watchlist.
4. More than one hundred movies fails (`watchlist_limit`) and rolls back; otherwise commit, then return.

The profile lock serializes saves per guest, so concurrent saves never commit a hundred-and-first movie. Re-saving or marking seen an already-saved movie succeeds at the cap, because it does not add a row.

`GetProfile` reads following then watchlist inside one `PostgresProfileUnitOfWork`, which opens its connection with REPEATABLE READ and read-only execution options, sent as part of BEGIN, so both lists reflect the same snapshot.

Movie rows exist only after Movies search's best-effort background writer has stored them ([async persistence](search-movies-async-persistence.md)). Browser-cached search responses write nothing. Saving a movie that is not yet stored is the accepted failure path: an empty `500` and a client rollback.

## Client: `ProfileStore`

`ProfileStore` replaces `FollowingStore` (and `FollowingContext`, `FollowingProvider`, `useFollowing`, and the list-following use case). `ProfileProvider` starts it above all routes, and `useProfile()` returns `{ state, follow, unfollow, save, refresh }` (F006 adds `remove` and `setSeen`). `state` is `{ following, watchlist }`. `following` keeps F002's fields exactly (`confirmed, pending, people, phase, canFollow`). `watchlist` is `{ confirmed, pending, movies, phase, canSave }`.

- **Reads.** `refresh()` issues one `GET /api/v1/profile` at exactly F002's triggers: app startup, Following route entry, and new guest creation. A failed read keeps confirmed data and marks session readiness stale, as before.
- **Per-list state.** Each list has its own confirmed snapshot, load phase, revision, and serial intent queue. A slow follow never delays a save, and the reverse also holds. Click order is preserved within each list.
- **Staleness.** A profile read records both lists' revisions when it starts. On success it adopts each list only if that list is unchanged since then. For example, a save made during a read keeps its projection, while the read's following is still adopted. On failure, only unchanged lists become `failed`. A settling mutation changes only its own list's data and phase, so a watchlist save cannot mark following ready. A guest change aborts the read and both queues and clears both lists.
- **Mutations.** Follow POST replaces confirmed following, and unfollow DELETE removes locally (unchanged from F002). Save POST replaces confirmed watchlist. A failure removes only that intent. There is no retry and no reconciliation read.
- **Projection.** The watchlist view replays pending save intents over the confirmed watchlist. An absent movie is added with the intent's `seen` (since F006 the projected list is then sorted by release date, so it lands in its final position). A present movie becomes `seen = existing.seen || intent.seen`. Pending movies use the search candidate summary until the server returns its own. `canSave` means the watchlist is known and has fewer than `limit` (one hundred) projected movies. `requestSave` rejects no-ops: `Add +` on a projected movie, `Seen?` on a projected seen movie, and either action on an unsaved movie at the cap.

The rollback rules follow from replay. A failed `Seen?` on a saved movie restores `Seen?`. A failed `Seen?` on an unsaved movie restores both buttons, unless an `Add +` for it is still pending or confirmed. A queued `Seen?` survives a failed `Add +` before it.

## Movie row actions

Movie rows use the shared reveal machinery. `RevealActionRow` and `RevealActionList` were generalized from the person-specific row and list, and `PersonActionList` is now a thin wrapper. All actions in a row reveal together under F002's rules: hover, keyboard focus, a first completed touch selects, a second tap on a visible button activates, an outside tap dismisses without being consumed, and scroll gestures never select or save. Each button keeps its own focus border. Touch selection is per row position and clears on result replacement and on leaving Search.

| Projected state | Actions |
| --- | --- |
| Watchlist not yet known (`confirmed === null`) | none |
| Unsaved, `canSave` | `Add +` button, `Seen?` button |
| Unsaved, at cap | none |
| Saved, unseen | `Added` status, `Seen?` button |
| Saved and seen | `Added` status, `Seen ✔` status |

`Added` and `Seen ✔` are accessible statuses (`role="status"`) with no mutation, like `Following`. Duplicate provider identities in one result set share saved/seen state.

## Verification and deferred work

Use `make test`, `make lint`, `make test-integration`, `make test-e2e`, `npm --prefix e2e run typecheck`, and deterministic `make generate`. Coverage includes the following:

- unit tests for use-case validation, the cap, and seen-at-cap;
- integration tests on disposable PostgreSQL for the migration round trip, idempotent repeats, preserved `saved_at`, never-cleared `seen`, missing movie, concurrent saves at the cap, and the repeatable-read profile transaction;
- API tests for the exact bodies, empty failures, and unchanged `GET /api/v1/following`;
- store tests for per-list staleness, queue independence, replay after failures, and guest change;
- component tests for the action table, the cap, duplicates, and statuses;
- fixture-provider e2e tests for mouse, keyboard, and touch saves, reload persistence through `/profile`, missing-movie rollback without a read, the cap, and startup making exactly one profile read and no following read.

Sanitized spans `http.watchlist.save`, `watchlist.save`, `http.profile.get`, and `profile.get` carry finite failure categories, including `missing_movie` and `watchlist_limit`, and never identities or titles.

Deferred at F005 and delivered in [F006](watchlist.md): the Watchlist screen and its sidebar entry, and removing or un-seeing a movie. Still deferred: user reordering, movie details/trailers, credits hydration for saved movies, cap prompts, and cross-tab sync.
