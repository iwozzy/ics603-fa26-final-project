# On-demand movie credits (iteration of F011 and F012)

Date: 2026-12-12

Status: Draft, awaiting the project owner's approval. Builder check done 2026-12-12.

Builds on the [F011 movie details modal design](2026-12-11-F011-timeline-movie-details-modal-design.md),
its [architecture notes](../../architecture/movie-details.md), and the
[F012 movie credits hydration design](2026-12-11-F012-movie-credits-hydration-design.md).

## Intent

F012 added a background worker that fetches each stored movie's credits from TMDB. In practice it is woken by
every filmography job (so by every follow), by every watchlist save and at startup. Each run walks **every**
dated movie in the table with no credits or credits older than a week (including the ~20 movies each movie
search stores), ten at a time, until none are left. So one follow sets off hundreds of TMDB requests for
movies nobody may ever open. There is also a mismatch in scale: a person's filmography can be on the order of
1,000 credits, while one movie's kept credits are about 30–50.

This iteration fetches a movie's credits only when a guest opens that movie's details modal and the stored
credits are missing or older than a week. The guest waits for TMDB, the call is charged to their quota like
a search, and the database write happens in the background after the response. The batch worker goes away.

The modal also changes: the FOLLOWING tab is removed, followed people sort to the top of CAST and CREW, a
poster-coloured loading indicator covers the fetch while both tabs pre-draw their rows and images, and the
card is narrower.

## Goals

- Opening the modal for a movie whose credits are stale fetches them from TMDB on the request path and serves
  that response, merged with what is stored (below). A fresh movie is served from the database as today.
- The write of a TMDB response (people, the movie, credits) happens after the response, never delaying it,
  and reuses F012's one-statement write.
- No other code path fetches movie credits from TMDB. Follows, watchlist saves and startup no longer cause
  movie credits requests.
- Credits identify people by `provider` and `provider_id` always, and by our `people.id` when we have it.
- The modal lands on CAST, shows followed people first in CAST and CREW, shows a themed loading indicator,
  and pre-draws both tabs so switching tabs shows already loaded photos.

## Non-goals and anti-goals

- No change to visibility: a guest can still read details only for a movie on their own timeline
  (`TIMELINE_ELIGIBLE`), with the same indistinguishable failure for unknown and not-visible movies.
- No change to which credits are kept (top 14 cast, the F012 crew job list) or to the write statement's
  semantics (upsert, no deletion; filmography credits stay).
- No following from the modal yet. The `provider`/`provider_id` identity is there so a later feature can add it.
- No new movie fields in the response (backdrop, runtime, tagline and so on are still written, not exposed).
- Anti-goal: the modal ever showing an error, or less than today, because TMDB is unavailable or the guest is
  over quota. The stored credits are always the fallback.
- Anti-goal: the person who put a movie on a guest's timeline missing from that movie's credits.

## Approaches considered

**Background write**

1. **A new queued writer modelled on `PeopleWriter`/`MoviesWriter` (chosen).** A `BatchWriter` subclass: a
   bounded queue, retries, a drain at shutdown, and a write observation. Its persist step calls F012's
   `MovieCreditsRepository.write(hydrated, stamp_only)` unchanged. Built from existing parts, and shutdown is
   already handled.
2. **A one-off task started per request.** Rejected: unbounded, no retry, nothing waits for it at shutdown.
3. **Keep `MovieCreditsWorker` and hand it payloads.** Rejected: its select–fetch–write loop and strike logic
   no longer fit; what is left is approach 1 with more baggage.

**Pre-drawing CAST and CREW**

1. **Render both tab panels as soon as data arrives and hide the inactive one (chosen).** Rows are laid out
   and photos requested before the guest switches tabs, and each tab keeps its own scroll position.
2. **Prefetch the photo URLs and render only the active tab.** Rejected: switching still builds the rows from
   scratch.

**Serving stale credits** (owner chose merge)

1. **Merge (chosen):** serve TMDB's kept credits plus the stored credits TMDB's kept list lacks. This is
   exactly what the database will hold after the write, so the first and second opens agree.
2. TMDB's kept credits only. Rejected: a followed person outside the top 14 cast or the crew job list (the
   reason the movie is on the timeline) would vanish on the first open and reappear on the next.
3. Keep followed people from TMDB's unfiltered list. Rejected: changes what is written and still misses
   credits TMDB no longer lists.

## Behaviour: `GET /api/v1/movies/{movie_id}?include=credits`

Route, validation, guest resolution, visibility, the not-found behaviour and the HTTP span name are
unchanged. Without `include=credits` nothing below applies: the movie is read as today and TMDB is never
called.

### 1. Read what is stored

One unit of work on the `application` pool reads the movie (with `TIMELINE_ELIGIBLE`), now also returning
`movies.tmdb_id` and `movies.tmdb_last_credits_hydration`, and its stored credits, now also returning
`people.tmdb_id`, `credits.tmdb_id` and `credits.id` (for the merge order). Whether this stays two queries or becomes one is the builder's call
(the dev database is ~75 ms away, so one is better if it stays readable). The result is kept in memory for
the rest of the request; the database is not read again.

### 2. Fresh or stale

Stale when `tmdb_last_credits_hydration` is `NULL` or older than 7 days (F012's `REFRESH_AFTER_DAYS`,
compared with the database's `now()` or the app clock consistently; builder's call). Fresh: serve the stored
credits, as today. Stale: go to step 3.

### 3. Fetch from TMDB (stale only)

- Through the provider gate with the **guest's context**, so it is admitted and charged exactly like a search
  (guest, IP and global quotas, per-minute admission).
- Using F012's `TMDBMovieCreditsCatalog.fetch(tmdb_id)` and mapper: same request
  (`GET /3/movie/{tmdb_id}?append_to_response=credits`), same credit filtering, same normalisation and
  validation.
- **One attempt, no retries**, as search does.
- *Our call:* if the gate is in a 429 cooldown (at least 60 s after a 429, `_MIN_COOLDOWN_SECONDS`), skip TMDB
  at once and serve the stored credits (step 4's fallback), rather than wait in line. This needs a small new
  gate capability (for example a "cooling down" check, or `run` with a maximum wait that fails fast during a
  cooldown); the exact shape is the builder's call.
- *Our call:* otherwise the whole step (waiting in the gate's line plus the request) is bounded at 5 s. With
  the database read this stays under the client's 8 s `withDeadline`.

### 4. Serve

- **TMDB succeeded:** the response is the stored movie fields (title, overview, poster, release date; *our
  call*, so the modal matches the timeline row it was opened from) with the **merged** credits:
  - every kept TMDB credit, plus every stored credit whose `credits.tmdb_id` is not among the TMDB credit ids;
  - a TMDB credit takes `people.id` from any stored credit of the same person (`people.tmdb_id`), so most
    people stored before keep their id; otherwise `id` is null;
  - a stored-only credit of a person who is also in the TMDB response shows TMDB's name and photo, as the
    database will after the write upserts that person (*our call*);
  - ordered exactly as the next read from the database will order them, so the first and second opens agree
    (*our call*): `credit_type`, then `credit_order` nulls last, then stored credits by `credits.id`, then
    credits new to the database by credit `tmdb_id`. The write inserts new credits in credit `tmdb_id` order
    (`ORDER BY c.tmdb_id`), so they get ids after every stored credit, in that order. This matters most for
    CREW, where almost every `credit_order` is null. A TMDB credit already stored keeps its stored position.
  Then the movie is handed to the credits writer (below) and the response returns without waiting for it.
- **TMDB failed, or the gate refused** (over quota, gate closed at shutdown, the 5 s bound, transport error,
  5xx, 429, any other status, unreadable response): serve the stored credits from step 1, exactly as a fresh
  read would. No error reaches the client. Nothing is written, except:
- **Permanent failures** (F012's `PERMANENT_CATEGORIES`: 404, unreadable or invalid response, identity
  mismatch, credit conflict) are handed to the writer as **stamp-only**, so that movie is not fetched again on
  every open for a week. Stored credits are served.

### 5. Cache header

- Fresh read or TMDB success: `Cache-Control: private, max-age=300`, as today. This also keeps repeat opens
  from refetching while the write lands.
- *Our call:* the fallback in step 4 is served with `Cache-Control: no-store`, as movie search does for a
  partial result, so a transient failure isn't pinned in the browser for five minutes. A guest over quota
  then re-reads the database on each open; the gate refuses without charging.

### Response shape

`credits[]` items:

| Field | Change |
|---|---|
| `id` | Now nullable: `people.id` when known, else `null`. |
| `provider` | New, always `"tmdb"`. |
| `provider_id` | New, always the person's TMDB id. |
| `name`, `profile_image_url`, `credit_type`, `credit_character`, `credit_order`, `credit_department`, `credit_job` | Unchanged. |

`provider`/`provider_id` mirror the search people shape. Update `openapi.json` and the frontend repository
mapping.

### Concurrency (accepted)

Two guests opening the same stale movie at once both call TMDB and both writes land; the upsert is
idempotent. One guest reopening within five minutes hits the browser cache.

## The credits writer

- `MovieCreditsWriter(BatchWriter[...])` in `application/`, beside `PeopleWriter` and `MoviesWriter`. An
  entry is one movie: either a `HydratedMovie` or a stamp-only TMDB id. Its persist step splits a batch into
  the two lists and calls `MovieCreditsRepository.write(hydrated, stamp_only)` once per batch (one statement).
- *Our call:* attempt timeout 30 s (F012 measured 4–9 s writes on the dev database), 3 attempts, 1 s retry
  delay, the `BatchWriter` defaults otherwise.
- Started, drained and closed with the other writers in bootstrap. Enqueue failures (queue full, closing) are
  swallowed, as search does: persistence never gates the response.
- Own pool, replacing the `movie_credits_worker` pool (*our call*: name `movie_credits_writer`, sized like
  `movie_writer`), instrumented.
- Observability: a write observation/span like the people and movies writers (movies, people and credits
  written; outcome; failure category, never error text).
- The repository's `pending()` select is no longer used and is deleted with the worker.

## Removing the batch worker

Last in the plan, so the implementer can read and reuse it first:

- Remove `MovieCreditsWorker`, its pass and batch observations and spans, its wiring, start/request/close,
  its pool, and its tests.
- `FilmographyHydrator.on_finished` and `SaveMovie.on_committed` go back to waking only the embeddings worker
  (`Wakeups` stays only if something still needs two callbacks).
- The uncharged `context=None` path in `ProviderGate`/`ProviderDispatch` has no caller left: make `context`
  required again and drop its tests.
- Keep: the TMDB client, DTOs and mapper; the domain types; the repository's `write`; migration `0014` and its
  columns.
- Update `docs/architecture/movie-details.md`, and mark the F012 design as superseded by this one in its
  status line.

## Frontend

### Identity

- `MovieCredit` gains `provider: 'tmdb'` and `providerId: number`; `id` becomes optional (`id?: number`, as
  `PersonSummary` has it).
- A credit matches a followed person when both have an `id` and the ids are equal; otherwise when their
  `personKey` (`provider:providerId`) is equal.
- `group()` (one row per person) keys people by `personKey`, since `id` can be missing. `CreditRow`'s React key
  and test id use the same key.
- `actionsVisible` uses the same matching.

### Tabs

- FOLLOWING and `followingPeople` are removed. The modal opens on CAST.
- CAST: today's billing order, with followed people moved to the top; among followed people the billing order
  is kept (*our call*). CREW: today's server order, same rule. A pure, unit-tested helper in
  `domain/movie-details.ts`.

### Loading indicator

- `useMovieDetails` must tell loading apart from failure (today both are `null`).
- While loading, the list area shows a centred circle that pulses (scale and opacity) and moves through the
  poster colours the strip uses (`pickPosterColors` output). With no palette (no poster, sampling failed,
  native) it uses theme colours. Built with React Native `Animated` so it works on web and native. *Our
  call:* with `prefers-reduced-motion` (or `AccessibilityInfo.isReduceMotionEnabled`), no pulse, only a slow
  colour change.
- When the response arrives, both panels render behind the indicator. The indicator stays until the photos
  of the rows visible in CAST without scrolling (about four) have loaded or failed, or 700 ms have passed
  since the response, whichever comes first. Then it fades out. This needs `onLoad`/`onError` from
  `PersonAvatar`; rows with no photo count as loaded.
- On failure the indicator goes at once and the list is blank, as today.
- The action row's behaviour is unchanged. Whether it waits for the indicator is the builder's call (it
  already waits for credits on a saved movie).

### Pre-drawn panels

- Both `ScrollView` panels are mounted once credits arrive; the inactive one is hidden from view, from
  assistive technology and from focus, and keeps its scroll position. Each keeps a stable
  `movie-details-panel-{cast|crew}` id for the tab's `aria-controls`.
- Builder must verify that the hidden panel's photos actually start loading on web (react-native-web's
  `Image` under `display: none`). If they do not, hide it some other way (for example absolutely positioned
  with zero opacity and no pointer events).

### Narrower card

- *Our call:* width `min(420, window.width − 48)` instead of `min(480, window.width − 32)`, so a phone gets a
  24 px margin each side. Height unchanged. To be adjusted by eye.

## Testing

- **Backend unit (use case with fakes):** fresh read makes no gate call; stale (null and 8-day-old stamps)
  calls the gate with the guest's context and enqueues the movie; the merge (union by credit id, `people.id`
  carried to TMDB credits of stored people, order); each fallback (quota refusal, the 5 s bound, transport,
  5xx, 429) serves the stored credits, enqueues nothing and marks the result for `no-store`; permanent
  failures enqueue stamp-only; enqueue failure does not fail the request; without `include=credits` the gate
  is never called.
- **Writer unit:** splits a batch into hydrated and stamp-only and calls `write` once; retries and timeout.
- **Persistence integration:** the extended read returns the timestamp and TMDB ids; visibility unchanged.
- **API:** new fields, nullable `id`, cache headers for each path, OpenAPI contract.
- **Bootstrap/lifecycle:** the writer starts and drains; nothing wakes movie credits on startup, follow or
  save; the worker and its pool are gone.
- **Frontend unit:** matching by id and by provider key; followed-first sort in both tabs; `actionsVisible`
  with provider-only credits; the modal opens on CAST with no FOLLOWING tab; indicator shows while loading,
  ends after photos load or after 700 ms, ends at once on failure; both panels mounted with one hidden.
- **E2E** (`timeline-movie-details.spec.ts`): drop FOLLOWING; check a followed person is first in CAST; stub
  TMDB movie details for a stale movie and check the served credits; a second open is served from the
  database after the write lands, in the same order (in a fresh browser context, or the 300 s browser cache
  answers it).
- With both panels mounted, a person in both CAST and CREW has two rows: row test ids must be unique per
  panel (for example prefixed by the tab).

## Left to the builder

- Exact SQL for the extended read, and one query or two.
- How the use case reports "serve with no-store" to the router.
- The writer's entry type and observation names, within the existing patterns.
- Animation timings and sizes for the indicator; the fade-out.
- How the hidden panel is hidden, after verifying photo loading.
