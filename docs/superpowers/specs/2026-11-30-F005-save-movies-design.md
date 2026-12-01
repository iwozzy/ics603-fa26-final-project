# F005: Save movies from movie search

Date: 2026-11-30

Status: Approved by the owner in conversation on 2026-11-30, after clarifying that
seen implies saved, keeping the `/api/v1/following` endpoints unchanged, choosing a
single client profile store whose POST responses each update only their own list, and
rewording the durability goal. Author calls marked below were accepted with this
approval.

## Intent and scope

Let guests save movies they find through Movies search to a per-guest watchlist,
optionally recording that they have already seen a movie. The saved watchlist is
the foundation for a separate, later Watchlist feature. This increment only saves
movies; it adds no Watchlist screen.

At the same time, introduce `GET /api/v1/profile` as the single read the client uses
to learn the guest's state (followed people and watchlist), replacing the client's
current use of `GET /api/v1/following`. This prepares for further profile properties.

Behavior mirrors F002 Follow wherever the owner has not said otherwise:
[F002 design](2026-11-23-F002-follow-people-design.md),
[F002 unfollow amendment](2026-11-23-F002-unfollow-people-design.md), and
[following architecture](../../architecture/follow-people.md).

## Owner decisions

- Each Movies search result offers two actions: `Add +` and `Seen?`.
  - Pressing `Add +` saves the movie to the watchlist and changes the button to `Added`.
  - Pressing `Seen?` saves the movie to the watchlist marked as seen and changes the
    button to `Seen ✔`. **Seen implies saved**: pressing `Seen?` on an unsaved movie
    also changes `Add +` to `Added`.
  - Pressing `Seen?` on a movie already `Added` marks it seen.
- A watchlist movie is in exactly one of two states: **saved**, or **saved and seen**.
  There is no "seen but not saved" state.
- Search offers no way to undo either action: no un-add, no un-seen, no removal.
- Both actions update the UI optimistically and upsert into a new `watchlist` table.
- `watchlist` columns: `profile_id` (FK `guest_profiles.id`), `movie_id` (FK `movies.id`),
  `saved_at timestamptz NOT NULL DEFAULT clock_timestamp()`, and `seen boolean`.
  A row's existence means the movie is saved for that guest.
- Guests can save at most 10 movies.
- Add `GET /api/v1/profile` returning the guest's followed people and watchlist.
  Everywhere the client currently calls `GET /api/v1/following`, call
  `GET /api/v1/profile` instead.
- **Do not change the existing `/api/v1/following` endpoints.** `GET`, `POST`, and
  `DELETE /api/v1/following` keep their contracts. The client keeps using `POST` and
  `DELETE`; it simply stops calling `GET`.
- Add `POST /api/v1/watchlist`, which returns **only** the guest's watchlist.
  Likewise `POST /api/v1/following` continues to return only following.
- On the client, replace the following store with a **single profile store** that
  holds both following and watchlist. A successful `POST /api/v1/following` response
  updates the store's following; a successful `POST /api/v1/watchlist` response
  updates the store's watchlist; `GET /api/v1/profile` updates both.
- The Watchlist tab/screen is planned separately. Its sidebar entry, shown in the
  F005 wireframes, is **not** part of this feature.

## Goals, non-goals, anti-goals

Goals:

- The server responds successfully only after the save is committed, so a successful
  response always means the save is durable and survives reload and backend restart
  (using the existing guest profile). The UI still updates optimistically before that
  response arrives.
- Repeats are idempotent; concurrent saves cannot exceed 10 movies.
- Consistent saved/seen display across all appearances of the same movie in search.
- Follow behavior is unchanged from the user's perspective after the store refactor.

Non-goals (deferred):

- Watchlist screen, its sidebar entry, and its refresh-on-entry behavior.
- Removing a movie, un-marking seen, or reordering.
- Movie details, trailers (the row's play glyph in the wireframe), credits hydration
  for saved movies, account/registration prompts at the cap, cross-tab sync.

Anti-goals (a failure even if it technically works):

- A save request that creates or updates movie catalog data, calls TMDB, or waits for
  the movie search writer.
- A save that ever clears `seen` or moves a movie's `saved_at`.
- The profile refactor regressing any existing Follow/Unfollow behavior (ordering,
  rollback, guest-change handling, reveal rules).
- Removing or altering `GET /api/v1/following`.

## Approaches

Server-side behavior is common to every option. The options differ in how the client
holds the watchlist alongside following.

1. **Separate watchlist store sharing one profile read.** A new store mirrors the
   following store; a small shared reader fetches `/profile` once and hands each store
   its part. Least disruption to tested Follow code, at the cost of duplicated store
   logic. Recommended by the author; not selected.
2. **One profile store.** One client store owns both following and the watchlist, one
   `/profile` read, and all mutations. Matches "profile" as the unit going forward but
   refactors the working following store. **Selected by the owner**, with the
   amendment that each `POST` returns only its own list and updates only that part of
   the store.
3. **Two independent stores each calling `/profile`.** Least code, but every refresh
   makes two identical requests and discards half of each. Not selected.

A data-model alternative was also discussed: tracking "added" and "seen" as two
independent flags (two booleans or two timestamps) to support "seen but not saved".
The owner decided seen implies saved, so the single `seen` column suffices.

## Existing foundations and constraints

- Movie search offers up to seven selected movies per search to a best-effort background
  writer ([async persistence](../../architecture/search-movies-async-persistence.md)),
  which upserts `movies` keyed by unique `tmdb_id`. Browser-cached search responses write
  nothing. A save can therefore find no local movie row; as with Follow's missing
  person, that is a failed save (HTTP 500 and client rollback). Accepted behavior.
- `movies.release_date` and `overview`/`tmdb_poster_path` are nullable; the stored poster
  is a bare TMDB path that must be expanded to a full URL exactly as search does.
- Guest identity comes from the existing HttpOnly cookie resolution; ownership is never
  client-supplied.
- Follow's transaction (profile `SELECT … FOR UPDATE`, idempotent insert via CTE that
  reports catalog existence, list, cap check, commit) is the pattern to mirror.
- Search movie rows are currently informational with no actions (F004). The
  reveal/selection machinery lives in person-specific `PersonActionList` /
  `PersonActionRow`.

## User experience

Wireframes:
[F004 results](../../samples/wireframes/F004-search-movies-typing-results-wireframe.png)
(button placement),
[after Add](../../samples/wireframes/F005-search-movies-typing-results-saved-wireframe.png),
[after Seen](../../samples/wireframes/F005-search-movies-typing-results-seen-wireframe.png).
Where the wireframe labels disagree, the owner's labels above win: unpressed buttons are
`Add +` and `Seen?`. Ignore the wireframes' "Watch list" sidebar entry.

```text
About Time                          [Add +]  [Seen?]    <- not saved
About Time                          [Added]  [Seen?]    <- saved
About Time                          [Added]  [Seen ✔]   <- saved and seen
```

- **Reveal:** both buttons reveal together on the row under exactly F002's rules (hover,
  keyboard focus, first touch selects, second tap on a visible button activates, outside
  tap dismisses without being consumed, scroll gestures never select or save).
- **Statuses:** `Added` and `Seen ✔` are accessible statuses with no mutation, following
  the `Following` status pattern, and like `Following` they show only while the row is
  revealed. `Seen?` remains an action while the movie is `Added`
  but unseen.
- **Optimism:** pressing a button changes its label immediately (for `Seen?` on an
  unsaved movie, both labels). While a save for a movie is pending, the affected
  button cannot be activated again.
- **Failure:** a failed save rolls back only what that press added on top of everything
  else confirmed or still pending: a failed `Seen?` on a saved movie restores `Seen?`;
  a failed `Seen?` on an unsaved movie restores both buttons (unless an `Add +` for that
  movie is still pending or confirmed). No toast, retry, or reconciliation read, matching
  F002. Search query and results are preserved.
- **Limit:** count unique saved plus pending movies. When the projection reaches 10,
  both buttons are hidden on unsaved movies. Saved movies keep showing their state, and
  a saved-but-unseen movie still offers `Seen?`, which does not consume a slot.
- **Readiness:** no save actions are offered until the initial profile state is known,
  as with Follow.
- **Duplicates:** the same provider identity appearing more than once shares state;
  touch selection stays per row position.

## Server design

### Migration `0012_watchlist`

```sql
CREATE TABLE watchlist (
    profile_id uuid NOT NULL REFERENCES guest_profiles(id),
    movie_id bigint NOT NULL REFERENCES movies(id),
    saved_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    seen boolean NOT NULL DEFAULT false,
    PRIMARY KEY (profile_id, movie_id)
);
```

Author calls: `seen` is `NOT NULL DEFAULT false` (two states only, no unknown); the
composite primary key mirrors `follows`. Downgrade drops only `watchlist`.

### `POST /api/v1/watchlist` (operation `saveMovie`)

Request, strict, extra fields forbidden, same identity validation as Follow:

```json
{"provider": "tmdb", "provider_id": 122906, "seen": false}
```

`seen: false` is the `Add +` action; `seen: true` is `Seen?`. `seen` is a strict boolean.

Transaction (mirrors Follow, on the `application` pool, async I/O):

1. Lock the resolved guest profile (`SELECT … FOR UPDATE`); missing → fail.
2. Upsert resolving `movies.tmdb_id`:
   `INSERT … SELECT … ON CONFLICT (profile_id, movie_id) DO UPDATE SET seen = watchlist.seen OR excluded.seen`,
   reporting whether the local movie exists (including on repeats). Missing movie → fail.
   `saved_at` is never updated on conflict.
3. Read the guest's watchlist.
4. If it has more than 10 movies, fail and roll back. Otherwise commit, then return it.

Re-saving or marking seen an already-saved movie succeeds at the cap. No provider call,
no usage charge, no catalog write, no hydration enqueue.

Response `200` (`WatchlistResponse`):

```json
{"movies": [{"provider": "tmdb", "provider_id": 122906, "title": "About Time",
             "release_year": 2013, "poster_image_url": "https://…", "overview": "…",
             "seen": false}],
 "limit": 10}
```

Each movie reuses the search candidate's public fields plus `seen`. `poster_image_url`
is built from the stored bare path with the same image size (`w92`) and helper Movies
search uses; `release_year` comes from `release_date` and is null when undated. Order: `saved_at DESC,
movie_id DESC` (author call, mirrors follows). Internal IDs and `saved_at` are not
exposed (author call; the Watchlist feature can add `saved_at` if needed).

Errors and headers match `POST /api/v1/following`: same-origin check, `Cache-Control:
no-store`, every failure (invalid body/identity/origin, missing profile/movie, cap,
storage, deadline) is an empty `500`. No watchlist `DELETE` or `GET` in this feature.

### `GET /api/v1/profile` (operation `getProfile`)

```json
{"following": {"people": [...], "limit": 3},
 "watchlist": {"movies": [...], "limit": 10}}
```

Author call: each part has exactly the shape of the corresponding `POST` response
(`FollowingResponse`, `WatchlistResponse`), so the client maps every response with the
same two mappers. Reads both lists in one `REPEATABLE READ` read-only transaction so
they reflect the same moment (author call; default read-committed does not guarantee it). Uses guest cookie resolution, `no-store`, empty `500` on failure, no
provider work. `GET /api/v1/following` stays unchanged and is still served.

### Code organization

New watchlist domain types, ports, `SaveMovie` use case, Postgres repository/unit of
work, router and schemas, plus a `GetProfile` use case composing the follows and
watchlist list queries. Wire in bootstrap/HTTP services. Regenerate `openapi.json` and
frontend generated client (`make generate`). Telemetry spans mirror following naming
(`http.watchlist.save`, `watchlist.save`, `http.profile.get`, `profile.get`) with finite
failure categories and no identities or titles.

## Client design

### Profile store (replaces `FollowingStore`)

- One store, one context/hook (e.g. `ProfileStore`, `ProfileContext`, `useProfile`),
  replacing `FollowingStore`, `FollowingContext`, `useFollowing`, and the list-following
  use case. Following screen and People search consume following from it unchanged in
  behavior; Movies search consumes the watchlist.
- **Reads:** `GET /api/v1/profile` at exactly today's following-read triggers: app
  startup, Following route entry, and new guest creation. A successful read replaces
  both confirmed lists. Failure keeps confirmed data and preserves today's stale
  readiness behavior.
- **Mutations:** follow/unfollow keep today's contract (POST replaces confirmed
  following; DELETE removes locally). Watchlist save POST replaces confirmed watchlist.
- **Queues (author call):** one serial intent queue for following and a separate serial
  queue for the watchlist, so a slow follow never delays a save and vice versa. Each
  preserves click order within its list.
- **Staleness guards:** today's revision/epoch/generation guards apply **per list**. A
  profile read adopts each list only if that list has had no mutation since the read
  began; e.g. a save made during a read must not be overwritten by that read's
  watchlist, while the read's following is still adopted. Guest change abandons both
  lists' reads, queues, and data. Load phase/readiness (idle/loading/ready/failed) is
  tracked so that a settling mutation on one list cannot flip the other list's
  phase; e.g. a watchlist save finishing during a refresh must not mark Following ready.
- **Projection:** watchlist view = confirmed watchlist with pending save intents replayed
  in order. A pending `seen: true` intent shows `Added` + `Seen ✔`; a pending
  `seen: false` intent on an unsaved movie shows `Added`. Pending movies use the search
  candidate summary until the server returns its own. Expose `canSave` (projected count
  < 10) analogous to `canFollow`.

### Movie search rows

Movie rows gain the two buttons and F002 reveal behavior. Whether to generalize
`PersonActionList`/`PersonActionRow` into a shared reveal list or build a movie-specific
one is left to the builder, provided People search behavior is unchanged.

## Verification

- Unit: store projection (add, seen, add-then-seen, seen-then-add-disabled, failures at
  each step, per-list staleness guards, guest change, cap and `canSave`), mappers, use
  case validation.
- Integration (disposable Postgres): migration up/down, idempotent repeat, `seen` never
  cleared, `saved_at` preserved, missing movie, concurrent saves at the cap never commit
  an 11th, profile read consistency.
- E2E (fixture provider): Add and Seen from search, Seen on unsaved shows both, persists
  across reload via `/profile`, cap hides buttons on unsaved movies, missing-movie
  rollback, existing Follow/Unfollow specs still pass with `/profile` replacing the
  following read. E2E saves must first wait for the background movie write to land,
  since saving a not-yet-written movie is the accepted failure path.
- Add `docs/architecture/save-movies.md` describing the delivered behavior and amend
  `follow-people.md` to note the client now reads following via `/profile`.

## Left to the builder

- Exact component structure for the movie row actions and button styling within the
  wireframes.
- Internal naming of store, hooks, use cases, and schema classes.
- Exact SQL shape of the upsert/existence CTE, provided it is one statement and meets the
  rules above.
- Test file organization.
