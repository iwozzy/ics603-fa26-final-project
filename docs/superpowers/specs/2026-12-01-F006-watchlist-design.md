# F006: Watchlist

Date: 2026-12-01

Status: Approved by the owner in conversation on 2026-12-01, after choosing to
mirror Unfollow (identity in the body, `204`), replacing `release_year` with
`release_date` in search and watchlist responses, having the client sort the
watchlist projection by release date then title, and accepting breaking changes to
cached search responses. Author calls marked or described below were accepted with
this approval.

## Intent and scope

Add a Watchlist tab: the guest's library of saved movies and whether they have
seen them. It lists every movie in the guest's watchlist (saved, or saved and
seen) and lets the guest remove a movie or toggle its seen status. The tab is
deliberately simple now and will grow later.

This builds directly on F005, which created the `watchlist` table,
`POST /api/v1/watchlist`, `GET /api/v1/profile`, and the shared client
`ProfileStore`:
[F005 design](2026-11-30-F005-save-movies-design.md),
[F005 architecture](../../architecture/save-movies.md).
The Watchlist tab is to movies what the Following tab is to people, and mirrors
Following and Unfollow wherever the owner has not said otherwise:
[F002 unfollow design](2026-11-23-F002-unfollow-people-design.md),
[following architecture](../../architecture/follow-people.md).

Wireframe: [F006 watchlist](../../samples/wireframes/F006-watchlist-wireframe.png).

## Owner decisions

- A **Watchlist** entry is added to the sidebar after Following, opening a new
  Watchlist screen.
- The screen lists all movies in the guest's watchlist.
- **Order:** reverse chronological by release date (newest first). Movies with no
  release date appear above all dated movies.
- **Ordering responsibility.** Movies search order stays authoritative from the
  server. For the Watchlist, the server returns the list already in the defined
  order, and the client also sorts its projected list (confirmed plus pending) by
  the same rule, because it has all the information needed. This places movies
  saved from Search but not yet confirmed in their correct position.
- **Row display matches the Movies search result row exactly:** poster thumbnail,
  title, release year, one line of overview. Seen status does not change how a
  movie is displayed.
- Each row offers two actions, revealed like Following's `Unfollow`:
  - `Remove` removes the movie from the watchlist.
  - A seen toggle labelled `Seen?` when unseen and `Seen ✔` when seen. Pressing it
    flips the movie's seen status.
- Both actions update the UI optimistically, as `Unfollow` does.
- **Search stays one-way.** Movies search keeps exactly F005's behavior: `Add +` and
  `Seen?` only, no un-add, no un-seen. Removing and un-seeing are only available on
  the Watchlist tab, just as unfollowing is only available on Following.
- **Remove API:** `DELETE /api/v1/watchlist` with `provider` and `provider_id` in the
  JSON body, matching `DELETE /api/v1/following`. Success is `204 No Content`.
  Idempotent.
- **Seen toggle API:** `PATCH /api/v1/watchlist` with the same body as the F005
  `POST`: `provider`, `provider_id`, `seen`. Success is `204 No Content`.
  Idempotent.
- Neither endpoint follows a resource-per-URL REST style at this stage; matching
  the existing Unfollow shape was preferred.
- **Release date replaces release year in responses.** Watchlist movies and
  Movies search results return the full `release_date` instead of `release_year`.
  Display is unchanged: rows still show only the year, derived from the date.

## Goals, non-goals, anti-goals

Goals:

- A guest can see every movie they have saved, in release-date order, and remove
  a movie or flip its seen status from the Watchlist tab.
- A successful `DELETE` or `PATCH` response always means the change is committed
  and survives reload and backend restart.
- Changes made on the Watchlist tab are immediately reflected in Movies search
  through the shared store: a removed movie shows `Add +` / `Seen?` again and
  frees a watchlist slot; an un-seen movie shows `Seen?` again.

Non-goals (deferred):

- Any change to how a row looks based on seen status; filtering or grouping by seen.
- Movie details, trailers (the wireframe's play glyph is the poster thumbnail
  placeholder), credits hydration.
- Un-add or un-seen from Movies search.
- User-chosen sort orders, manual reordering, client-side sorting of Movies
  search results.
- Paging (the watchlist is capped at 10).
- Confirmation dialogs, undo controls, toasts, cross-tab sync.
- Changing any `/api/v1/following` endpoint.

Anti-goals (a failure even if it technically works):

- Movies search gaining any way to remove a movie or clear seen.
- `PATCH` ever adding a movie to the watchlist, or `DELETE`/`PATCH` creating or
  updating catalog data or calling TMDB.
- A seen toggle or removal moving any other movie's `saved_at`, or a seen toggle
  moving the toggled movie's `saved_at`.
- Regressing F005 save behavior or F002 follow/unfollow behavior.

## Approaches

1. **Mirror Unfollow (selected).** Add `DELETE` for removal and a separate update
   that explicitly sets seen on an existing watchlist movie, never inserting. Both
   return an empty success; the client applies the change to its own confirmed
   list. Idempotent no-ops when the movie is absent. Repeats the proven Unfollow
   pattern and leaves F005's one-way save untouched.
2. **Return the full watchlist from both.** Same endpoints, but each response
   carries the whole list, like the F005 save. Resyncs the client on every click,
   at the cost of an extra read per action and divergence from Unfollow. Not
   selected.
3. **Reuse `POST` with a "set exactly" flag.** One endpoint for everything. Ruled
   out: it blurs the server rule that keeps Search one-way.

Within option 1, the owner considered resource-style URLs
(`/api/v1/watchlist/tmdb/{provider_id}`) and chose identity-in-body to match
`DELETE /api/v1/following`.

## Existing foundations and constraints

- `watchlist` table (migration `0012`): `profile_id`, `movie_id`, `saved_at`,
  `seen boolean NOT NULL DEFAULT false`, primary key `(profile_id, movie_id)`. No
  migration is needed for F006.
- `POST /api/v1/watchlist` upserts with `seen = watchlist.seen OR excluded.seen`, so
  it can never clear seen. It stays exactly as is and remains what Search uses.
- `WatchlistResponse` movies (in `POST /watchlist` and `GET /profile`) currently carry
  the search candidate's six public fields plus `seen`, ordered
  `saved_at DESC, movie_id DESC`, with `release_year` only.
- `movies.release_date` is nullable. The backend search domain object
  (`MovieSearchCandidate`) already holds `release_date`; the HTTP schema drops it.
- Movies search responses are browser-cached (`Cache-Control: private, max-age=…`).
  Adding `release_date` is an accepted breaking change: the app is early, and users
  can force-reload. The client need not handle older cached responses. The same
  applies to replacing `release_year` with `release_date`.
- `ProfileStore` has one lane per list, each with confirmed data, phase, revision,
  and a serial intent queue. The following lane already handles two intent kinds
  (follow, unfollow); the watchlist lane handles saves only.
- `RevealActionList` / `RevealActionRow` already provide the shared reveal
  behavior (hover, keyboard focus, touch select, outside-tap dismiss, focus
  restoration after a row disappears) used by People search, Following, and Movies
  search. `MovieSearchRow` renders a movie row with an optional action group.
- Following refreshes the profile on route entry (`useFocusEffect` → `refresh`).

## User experience

```text
Lumière   | 
Search    |   [▶] About Time
Timeline  |       2013 · The night after another unsatisfactory New Year's party…
Following |
Watchlist |   [▶] The Hobbit: An Unexpected Journey      [Remove] [Seen?]   <- revealed
          |       2012 · Bilbo Baggins, a hobbit enjoying his quiet life, is…
```

```text
The Hobbit: An Unexpected Journey      [Remove] [Seen?]   <- saved, unseen
The Hobbit: An Unexpected Journey      [Remove] [Seen ✔]  <- saved and seen
```

- **Navigation:** sidebar link `Watchlist` at `/watchlist`, after Following, in both
  the wide sidebar and the narrow top bar. Registered as a singular stack screen like
  the others.
- **Layout:** same page container as Following (centered list, same max width and
  top padding). Rows are `MovieSearchRow` with an action group.
- **Reveal:** both buttons reveal together under exactly the Following rules
  (`RevealActionList` in `membership` selection mode): hover, keyboard focus,
  first touch selects, second tap on a visible button activates, outside tap
  dismisses without being consumed, scroll gestures never select or activate,
  selection clears when its row disappears or the route is left.
- **Both buttons are actions** here (unlike Search, where `Seen ✔` is a status).
- **Remove:** the row disappears immediately. Keyboard focus is restored as it is
  after Unfollow. Removing the last movie leaves a blank screen, as Following does.
- **Seen toggle:** the label flips immediately. The row does not move (order does
  not depend on seen).
- **Refresh:** entering the Watchlist route triggers the same `refresh()` profile
  read as entering Following.
- **Readiness:** no actions are offered until the watchlist's confirmed state is
  known, as with Following.
- **Failure:** a failed action rolls back only that action on top of everything
  else confirmed or pending (see store). No toast, retry, or reconciliation read.

## Server design

### Release date in responses

- `WatchlistResponse` movies replace `release_year` with
  `release_date: date | null` (ISO `YYYY-MM-DD`). This applies everywhere that shape
  appears: `POST /api/v1/watchlist` and `GET /api/v1/profile`. The backend
  `WatchlistMovie` domain type carries `release_date`.
- `MovieSearchCandidateResponse` likewise replaces `release_year` with
  `release_date: date | null`, populated from the existing domain field.
- `release_date` is always present (nullable, not omitted). `release_year` is
  removed from both HTTP shapes. Whether backend domain types keep a
  `release_year` internally (e.g. for search selection) is left to the builder.

### Watchlist order

`list_movies` (used by `POST /watchlist` and `GET /profile`) orders by:

1. `release_date DESC NULLS FIRST` (undated movies first, then newest)
2. `title ASC`
3. `movie_id DESC`

The client sorts by the first two keys only (it has no internal id). The owner
accepts that client and server order may differ in rare cases: movies sharing a
release date whose titles are equal, or whose titles PostgreSQL's collation and the
client's string comparison order differently. Search does not depend on watchlist
order.

### `DELETE /api/v1/watchlist` (operation `removeMovie`)

Request body, strict, extra fields forbidden, same identity validation as F005 and
Unfollow:

```json
{"provider": "tmdb", "provider_id": 122906}
```

- One parameterized `DELETE FROM watchlist USING movies` filtering the resolved
  profile id, the movie join, and the requested `tmdb_id`, in a fresh async
  transaction on the `application` pool; await commit before responding. No
  profile lock (removal cannot exceed the cap), mirroring Unfollow's approved
  single-statement simplification.
- An absent profile, movie, or watchlist row is a successful no-op after guest
  identity resolution; missing or invalid guest credentials still fail.
- Success: `204 No Content`.

### `PATCH /api/v1/watchlist` (operation `setMovieSeen`)

Request body, identical schema to the F005 `POST` body (strict boolean `seen`,
extra fields forbidden):

```json
{"provider": "tmdb", "provider_id": 122906, "seen": false}
```

- One parameterized `UPDATE watchlist SET seen = :seen FROM movies` filtering the
  resolved profile id, the movie join, and the requested `tmdb_id`. Never inserts.
  `saved_at` is not touched. Fresh async transaction on the `application` pool;
  await commit before responding. No profile lock.
- An absent profile, movie, or watchlist row is a successful no-op after guest
  identity resolution. Setting seen to its current value is a successful no-op.
- Success: `204 No Content`.

### Shared contract for both

Same as `DELETE /api/v1/following`: same-origin check, `Cache-Control: no-store` on
success and failure, every failure (invalid body/identity/origin, missing or invalid
guest credentials, storage, deadline) is an empty `500`. OpenAPI documents the
empty `204` (no response body or content type) and advertises no `422`. The client
repositories accept only `204` as success, as the Unfollow repository does. No provider call, usage charge, catalog write,
or hydration enqueue.

### Code organization

New use cases (e.g. `RemoveMovie`, `SetMovieSeen`) with repository operations on the
existing watchlist port/repository and unit of work, routes on the existing watchlist
router, request schemas (the `PATCH` reuses the save request schema). Telemetry
spans mirror existing naming (e.g. `http.watchlist.remove`, `watchlist.remove`,
`http.watchlist.set_seen`, `watchlist.set_seen`) with finite failure categories and
no identities or titles. Regenerate `openapi.json` and the frontend generated client
(`make generate`).

## Client design

### Domain and mapping

- `MovieSearchCandidate` replaces `releaseYear` with `releaseDate: string | null`
  (ISO date). `WatchlistMovie` inherits it. `MovieSearchRow` derives the displayed
  year from `releaseDate`; what it shows is unchanged.
- The search and watchlist mappers map the required, nullable `release_date`. Older
  cached responses are not supported (accepted breaking change).
- A domain comparator (e.g. `compareWatchlistMovies` in `domain/watchlist.ts`)
  implements the watchlist order: undated first, then `releaseDate` descending, then
  `title` ascending. ISO date strings compare correctly as strings. The exact title
  comparison function is left to the builder.

### Store: watchlist lane

Extend the watchlist lane in `ProfileStore` from save-only to three intent kinds in
one serial queue, preserving click order, exactly as the following lane mixes follow
and unfollow:

- `save` (from Search, unchanged): `POST`; on success the response replaces
  confirmed.
- `remove` (from Watchlist): `DELETE`; on success remove that movie from confirmed
  locally. No response parsing, no follow-up read.
- `setSeen` (from Watchlist), carrying the explicit target `seen`: `PATCH`; on
  success set that movie's `seen` in confirmed locally (no-op if absent).

New actions exposed from `useProfile()` (e.g. `remove(movie)` and
`setSeen(movie, seen)`), with request methods that return `false` when the action
is not allowed:

- `remove` requires a confirmed watchlist and the movie in the projected list.
- `setSeen` requires a confirmed watchlist, the movie in the projected list, and a
  target differing from its projected `seen`.
- Search's `requestSave` rules are unchanged (repeats and un-seen remain no-ops).

**Projection** (confirmed list with pending intents replayed in order):

- `save` behaves as today (new movies are added; existing ones OR in seen).
- `remove` filters the movie out.
- `setSeen` sets the movie's `seen` to the intent's value if present.
- The resulting list is sorted with the watchlist comparator, so a pending save
  from Search appears in its release-date position immediately. Sorting confirmed
  server data is a no-op, since the server uses the same order.
- `canSave` counts the projected list, so a pending removal immediately frees a
  slot in Search.

**Failure:** discard only the failed intent and recompute. A failed remove restores
the movie (in its sorted position) unless a later intent changes that outcome. A
failed toggle restores the previous label unless a later intent changes it.
Unrelated pending intents are preserved. Keyboard access is restored to a returned
row without stealing focus.

Existing per-list revision, epoch, and guest-generation guards apply unchanged:
a profile read started before a watchlist mutation does not overwrite that
mutation's projection; a guest change abandons everything.

### Watchlist screen

New route `src/app/watchlist.tsx` and `WatchlistScreen`, structured like
`FollowingScreen`: `useFocusEffect` → `refresh()`, `RevealActionList` in
`membership` mode over `state.watchlist.movies`, rendering `MovieSearchRow` with an
action group of `Remove` and the seen toggle. Row id and test ids keyed by
`movieKey`. Focus restoration after `Remove` as with Unfollow.

Movies are rendered in the store's sorted projected order.

## Verification

- **Backend unit:** request validation (strict identity, strict `seen`, extra
  fields rejected), use cases.
- **Backend integration (disposable Postgres):** remove is durable and repeatable;
  remove of absent movie/row is a no-op; set seen true/false is durable and
  repeatable; set seen never inserts; `saved_at` unchanged by set seen; other
  guests unaffected; ordering (undated first, newest first, title then id tiebreak) in both
  `POST /watchlist` and `GET /profile`; `release_date` present and `release_year`
  absent in watchlist and search responses; empty `204` / empty `500` contracts and `no-store`.
- **Frontend unit:** mappers (`release_date` present and null, no
  `release_year`); search row still displays the year; comparator (undated first,
  newest first, title tiebreak); projection places a pending save in sorted
  position;
  store projection for remove, toggle, toggle-twice, remove-then-save from Search,
  save-pending-then-remove, failures at each step, `canSave` after removal, guards
  and guest change; Watchlist screen rendering and actions; sidebar link.
- **E2E (fixture provider):** sidebar navigation to Watchlist; list order with
  dated and undated movies; remove and toggle via mouse, keyboard, and touch;
  changes persist across reload; Search reflects removal (`Add +` returns) and
  un-seen (`Seen?` returns); remove last movie leaves blank screen; existing
  save, follow, and unfollow specs still pass.
- **Docs:** add `docs/architecture/watchlist.md` (or extend `save-movies.md`)
  describing the delivered behavior; update `save-movies.md` where it states there
  is no Watchlist screen, removal, or un-seeing, and its ordering and response
  shape.

## Left to the builder

- Internal names of use cases, store methods, hooks, schema classes, and
  telemetry failure categories.
- The client's title comparison function (e.g. `localeCompare` or code-point
  order).
- Exact SQL shape of the delete and update statements, provided each is a single
  statement meeting the rules above.
- Whether the docs go in a new architecture file or extend `save-movies.md`.
- Test file organization.
