# F012: movie credits hydration

Date: 2026-12-11

Status: Approved by the project owner on 2026-12-11. Superseded on 2026-12-12 by [on-demand movie credits](2026-12-12-on-demand-movie-credits-design.md); the batch worker is removed.

## Intent

Today a movie's credits only arrive through filmography hydration: following a person brings in that
person's credits and nothing else, so a movie shows only the people who happen to be followed. A movie has
many more credits than that. This feature adds a background worker that fetches each stored movie's own
details and credits from TMDB, so the cast and crew a guest sees for a movie (the F011 movie details modal
already reads every credit row for a movie) are the movie's real headline cast and key crew.

The worker also stores extra movie details (backdrop, homepage, IMDb id, runtime, tagline). Nothing reads
them yet; a later feature will.

## Goals

- Every stored movie with a release date gets its top 14 cast and its crew in the listed jobs (below),
  refreshed at most weekly.
- New movie details columns are filled from the same TMDB response.
- TMDB requests share the existing provider gate (rate, in-flight and 429 cooldown) with every other TMDB
  call.
- Each batch of up to 10 movies is written in **one SQL statement** (the dev database is a ~75 ms round
  trip away, so round trips matter).

## Non-goals and anti-goals

- No API, HTTP schema or frontend change. The new movie columns are not exposed anywhere.
- No charge against any guest, IP or global usage quota. Background requests must never use up a user's
  or the app's search budget.
- No deletion. Credits TMDB no longer lists, cast beyond the top 14, and credits written by filmography
  hydration all stay.
- No embedding work. The worker neither wakes nor knows about the overview embeddings worker: most of
  these movies are in nobody's timeline and need no embedding now. A changed overview leaves any existing
  embedding as is, as movie search persistence already does.
- No people details beyond name and profile path (`known_for_department`, `known_for` and
  `tmdb_last_movies_hydration` are untouched).
- Anti-goal: one bad movie stalling the worker forever, or a misconfiguration stamping the whole movies
  table as "hydrated" so nothing is fetched for a week.

## Constraints

- Follow the existing patterns: the overview embeddings worker for the run loop, the filmography client
  for TMDB transport and error mapping, the filmography repository for `jsonb_to_recordset` batch writes
  with keys sorted for consistent row-lock order.
- The provider gate is one strict first-come line shared by user searches and background work.

## Approaches considered

1. **A new standalone worker modeled on `OverviewEmbeddingWorker` (chosen).** Same run-requested flag,
   single loop task, `start`/`request`/`close`, and pass observation. The work is a loop of batches, which
   is exactly that worker's shape.
2. **A new job kind in `FilmographyHydrator`'s queue.** Rejected: that queue is one job per person, ten
   concurrent workers, a freshness check per job and a guest context on every job; batching ten movies into
   one statement doesn't fit it.
3. **One movie per job, one statement per movie.** Rejected: about ten times the database round trips.

For using the gate without a guest, the owner chose making `context` optional over adding a separate
uncharged method, with tests that every existing caller supplies a guest context.

## Behaviour

### Waking

- One "run requested" flag drives one loop task, as in `OverviewEmbeddingWorker`. A request during a run
  sets the flag, so exactly one more run follows; repeated requests coalesce.
- Requested at three moments, and no others:
  - once at server startup;
  - each time a filmography hydration job finishes (succeeded or failed). `FilmographyHydrator` takes one
    `on_finished` callable; bootstrap passes one that calls both `embedding_worker.request` and
    `movie_credits_worker.request`;
  - each time a watchlist save commits, so a movie found through search and saved shows its full credits
    soon after. `SaveMovie` takes one `on_committed` callable; bootstrap passes one that calls both
    workers' `request`.
- Movie search writes do **not** wake the worker (owner's decision): that would add up to ~20 background
  TMDB requests per search.
- There is no timer. A run stopped by a temporary failure resumes at the next wake-up.

### One run

Loop:

1. **Select** the next batch in its own short transaction:

   ```sql
   SELECT id, tmdb_id FROM movies
   WHERE release_date IS NOT NULL
     AND (tmdb_last_credits_hydration IS NULL
          OR tmdb_last_credits_hydration < now() - interval '7 days')
   ORDER BY release_date DESC, id DESC
   LIMIT 10
   ```

   Undated movies are never selected (owner's decision, 2026-12-11): they need no credits, and excluding
   them lets the order match a forward scan of `ix_movies_release_date_id`, so no sort is needed. An empty
   result ends the run.
2. **Fetch** all movies in the batch concurrently, each through the provider gate with `context=None`:
   `GET /3/movie/{tmdb_id}?append_to_response=credits`. A temporary failure is retried up to 3 attempts in
   total with a 1 second delay, as `HydrateFilmography` does. The gate's first-come line means user
   searches arriving during a batch wait behind at most these ten requests.
3. **Classify** each movie's result:
   - **Success:** mapped payload.
   - **Permanent failure:** TMDB answered 404, or the response cannot be read or validated (bad JSON,
     schema mismatch, oversize, response `id` not equal to the requested `tmdb_id`, blank title). Stamped
     so it is retried in a week.
   - **Temporary failure:** transport error or timeout, 5xx, 429, and any other non-404 status (401, 403,
     …) after its attempts are spent. Not stamped. Treating 401/403 as temporary is deliberate: a bad
     token must not stamp every movie in the table.
   - **Strikes (owner's decision).** The worker keeps an in-memory count per movie id of consecutive runs
     in which that movie ended as a temporary failure. On its third consecutive strike it is treated as a
     permanent failure instead (stamped, retried in a week) and its count is cleared. A success or
     permanent failure clears the count. The count is process-local and resets on restart; no migration
     column. It exists so one movie that always fails temporarily (for example TMDB returning 5xx for that
     record) cannot hold the newest slot in every batch and reduce each wake-up to nine movies of
     progress. Bound the map's size (it only holds movies that failed temporarily, so a small cap such as
     the batch size times the strike limit is plenty; evict oldest when full).
4. **Write** successes and permanent failures in one statement (below), in one transaction, with a bounded
   timeout (30 s: the dev database has taken 4–9 s for a write that runs in ~10 ms locally) and the same bounded storage retry as `HydrateFilmography._persist`. If no movie in the batch
   is a success or permanent failure, skip the write. A write that still fails after its retries counts as
   a temporary failure for every movie in the batch (unstamped, and each gets a strike), so data the
   database rejects cannot jam the worker on one batch forever: on the third run those movies reach their
   third strike and go through the stamp-only path, which writes no TMDB data and so cannot be rejected
   for it.
5. **Continue or stop.** If any movie in the batch was a temporary failure, end the run after the write
   (the next wake-up tries again). If the write failed after its retries, end the run. Otherwise go back to
   step 1. A run always terminates: every movie it continues past has been stamped.

### Filtering credits

- **Cast:** the 14 lowest `order` values (missing `order` sorts last, ties broken by provider list
  position).
- **Crew:** kept when `job.strip().lower()` is in this set (compared lowercased):
  Director, Co-Director, Director of Photography, Still Photographer, Colorist, Editor, Costume Designer,
  Costume Design, Art Direction, Set Designer, Storyboard Artist, Graphic Designer, Original Music
  Composer, Original Film Writer, Original Story, Screenplay, Writer, Software Engineer, Supervising
  Animator, Master Lighting Artist, Music Director, Story Artist, Lead Character Designer, Animation
  Department Coordinator, Producer.
- A kept credit whose person name is blank is dropped (the people table forbids blank names), so one bad
  person cannot fail the whole statement.
- The same `credit_id` appearing twice in one response with different contents is a permanent failure for
  that movie (`provider_credit_conflict`, as in the filmography mapper); an exact repeat is collapsed.

From the three samples this keeps roughly 30–53 credits and 30–50 people per movie, so a full batch is
about 300–550 credits.

## Field mapping

Blank strings become `NULL` (TMDB commonly sends `""` for `homepage` and `tagline`). NUL characters
(`\u0000`) are removed from every string before it is sent, because Postgres rejects them inside JSONB.
Integers that do not fit the column (`runtime`, `credit_order` are `integer`) become `NULL`; ids above
the existing `MAX_PROVIDER_ID` / bigint bounds make the movie a permanent failure, as the filmography DTOs
already do. Image paths go
through the existing `profile_path` sanitiser. Release dates go through the filmography `_release_date`
parser (invalid or blank becomes `NULL`). Runtime `0` (TMDB's "unknown") becomes `NULL`. Values are
written as TMDB gives them, overwriting what is stored, as movie search persistence does.

**Movie** (top-level response):

| TMDB field | Column |
|---|---|
| `id` | `movies.tmdb_id` (match key) |
| `title` | `movies.title` |
| `overview` | `movies.overview` |
| `poster_path` | `movies.tmdb_poster_path` |
| `backdrop_path` | `movies.tmdb_backdrop_path` (new) |
| `release_date` | `movies.release_date` |
| `homepage` | `movies.homepage` (new) |
| `imdb_id` | `movies.imdb_id` (new) |
| `runtime` | `movies.runtime` (new) |
| `tagline` | `movies.tagline` (new) |
| write time (`now()`) | `movies.tmdb_last_credits_hydration` |

**Person** (each kept credit):

| TMDB field | Column |
|---|---|
| `credits.{cast,crew}[].id` | `people.tmdb_id` (match key) |
| `credits.{cast,crew}[].name` | `people.name` |
| `credits.{cast,crew}[].profile_path` | `people.tmdb_profile_path` |

**Credit**:

| Source | Column |
|---|---|
| `credit_id` | `credits.tmdb_id` (match key) |
| movie's `id` → `movies.id` returned by the movie upsert | `credits.movie_id` |
| credit's `id` → `people.id` returned by the people upsert | `credits.person_id` |
| list it came from: `cast` or `crew` | `credits.credit_type` |
| `character` | `credits.credit_character` (cast) |
| `order` | `credits.credit_order` (cast) |
| `department` | `credits.credit_department` (crew) |
| `job` | `credits.credit_job` (crew) |

## The write statement

One statement, three JSONB parameters, built in the repository from the batch:

1. **`:people`**, all people across the batch, de-duplicated by `tmdb_id` (a person can appear several
   times in one movie and across movies; `ON CONFLICT DO UPDATE` cannot touch the same row twice in one
   statement). First occurrence wins.
2. **`:movies`**, one row per movie: successes carry every movie column; permanent failures carry only
   `tmdb_id` and a marker that they are stamp-only.
3. **`:credits`**, all kept credits, de-duplicated by `credit_id`, each carrying `movie_tmdb_id` and
   `person_tmdb_id`.

Shape (data-modifying CTEs; all CTEs share one snapshot, which is why the credits insert joins on the
`RETURNING` sets rather than on the tables):

- `upserted_people`: `INSERT INTO people (tmdb_id, name, tmdb_profile_path) … FROM jsonb_to_recordset(:people)
  ORDER BY tmdb_id ON CONFLICT (tmdb_id) DO UPDATE SET name, tmdb_profile_path RETURNING id, tmdb_id`.
- `upserted_movies`: upsert of the success rows on `tmdb_id`, setting every mapped column and
  `tmdb_last_credits_hydration = now()`, `ORDER BY tmdb_id`, `RETURNING id, tmdb_id`.
- `stamped_movies`: `UPDATE movies SET tmdb_last_credits_hydration = now()` for the stamp-only rows
  (disjoint from the success rows). A stamp-only row cannot go through the insert: it has no title, and
  `NOT NULL` is checked before conflict resolution.
- Final `INSERT INTO credits (…) SELECT … FROM jsonb_to_recordset(:credits) JOIN upserted_movies ON
  movie_tmdb_id JOIN upserted_people ON person_tmdb_id ORDER BY tmdb_id ON CONFLICT (tmdb_id) DO UPDATE
  SET movie_id, person_id, credit_type, credit_character, credit_order, credit_department, credit_job`
  (same update list as the filmography credits upsert).

The movies were selected from the table, so the movie upsert is in practice an update; it stays an upsert
on `tmdb_id` as the owner specified, which also makes it safe if a row's identity changes underneath.

## Provider gate change

- `ProviderGate.run` and `ProviderDispatch.run` take `context: GuestContext | None`. With `None`, the
  dispatch skips `admit_and_charge` (no quota charge, no per-minute admission) but still waits in the same
  line for rate, in-flight capacity and cooldown, still honours the shutdown deadline, and still applies a
  429 through `observe_throttle`.
- Tests: `ProviderDispatch` with `None` does not call admission and does obey the rate and in-flight
  limits; and each existing caller (`SearchPeople`, `SearchMovies`, `SearchMovieExtract`,
  `HydrateFilmography`) passes its non-`None` guest context to the gate (a recording fake gate).

## Components

- **Migration `0014_movie_details`:** add nullable `tmdb_backdrop_path text`, `homepage text`,
  `imdb_id text`, `runtime integer`, `tagline text` to `movies`; mirror them in `MovieRow`.
- **Domain (`domain/movie_credits.py`):** frozen dataclasses for a hydrated movie (details, people,
  credits).
- **Ports (`application/ports/movie_credits.py`):** catalog (`fetch(tmdb_id)`), repository (`pending(limit)`,
  `write(successes, stamp_only)`), unit of work and factory, and a pass observation dataclass, following
  `ports/overview_embeddings.py`.
- **TMDB client (`adapters/outbound/clients/tmdb_movie_credits/`):** `client.py`, `dto.py`, `mapper.py`,
  modeled on `tmdb_filmography`, reusing its `read_body` (10 MiB cap) and `parse_retry_after`, and
  `tmdb_people.mapper.nonblank`/`profile_path`. Errors use `HydrationFailed` / `HydrationThrottled`;
  a 404 raises a non-retryable category the worker classifies as permanent.
- **Repository and unit of work (`adapters/outbound/persistence/movie_credits_*`)**.
- **Worker (`application/movie_credits_worker.py`):** `MovieCreditsWorker`, with `request`, `start`,
  `close` as in `OverviewEmbeddingWorker`. Close cancels the loop task; a cancelled write discards the
  connection, which rolls back.
- **Bootstrap:** register a `movie_credits_worker` pool with `pool_size=1, max_overflow=0` and instrument
  it; build the worker with the shared `dispatch`, start it in `startup()` and request it once; close it
  with the other workers in `_close_resources`.
- **Observability:** `observe_movie_credits_pass` span (`movie_credits.pass`) per run, with outcome
  (`succeeded`, `empty`, `stopped` for a temporary-failure stop, `failed`, `cancelled`), batches, movies
  hydrated, permanent failures, temporary failures, movies stamped by strike, people and credits written,
  duration, failed write attempts and the last write failure's category (`timeout`, `storage` or
  `internal`; never error text).
  Each batch also gets a `movie_credits.batch` child span enclosing its select, TMDB requests and write
  (so those are grouped under it), with the batch's counts, its write failures and the select, fetch
  and write times. A span is exported only when it ends, so a long run shows progress batch by batch
  instead of only at its end. Batch outcome: `empty`, `written`, `unwritten`, `failed` or `cancelled`.

## Testing

- Unit: crew job filter (case-insensitive), cast top 14 with missing orders, blank-name drop, credit
  conflict, field normalisation (blank to `NULL`, runtime 0, NUL removal, out-of-range integers); worker
  loop (continues on full batch, stops on empty, stops after a temporary failure, stamps permanent
  failures, third consecutive strike stamps the movie, success clears strikes, a persistently failing
  write ends up stamp-only, coalesces requests, survives a failed run); gate `None` behaviour and
  caller-context tests; bootstrap wiring wakes the worker on startup, filmography completion and
  watchlist save, and not on movie search writes.
- Client integration: against the three samples in `docs/samples/api/tmdb/v3/movies/`, plus 404, 401, 429
  with `Retry-After`, 5xx, oversize and mismatched id.
- Persistence integration: one statement writes people, movies and credits; returning ids wire the foreign
  keys for new people; existing filmography credits are kept; duplicate people across movies; stamp-only
  rows set only the timestamp; the selection order and weekly window; migration up and down.

## Left to the builder

- Exact SQL text, DTO strictness, and how the stamp-only marker is encoded in `:movies`.
- Per-attempt timeout values (default to `HydrateFilmography`'s 5 s attempt and 1 s retry delay).
- Naming within the patterns above.
