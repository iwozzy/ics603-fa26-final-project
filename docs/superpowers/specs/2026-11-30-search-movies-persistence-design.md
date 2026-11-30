# Asynchronous movie persistence during search

Status: approved by the owner in conversation on 2026-11-30.

## Intent and why

Persist the movies returned by Movies title search so the next feature, adding a
searched movie to the guest's Watchlist through the **Add** or **Seen?** actions,
can attach app-owned movie records to the guest. This mirrors how
[search-people persistence](2026-11-20-search-people-persistence-design.md)
prepared app-owned people before
[following](2026-11-23-F002-follow-people-design.md) attached them to a profile.

Search keeps returning provider identity. A later Watchlist operation will resolve
the app-owned movie by matching the TMDB `provider_id` to the stored
`movies.tmdb_id`, as Follow does for `people.tmdb_id`.

This design supersedes the F004 exclusion of "movie upserts" and the F004
statement that movie search has no persistence queue or movie repository. All
other F004 behavior stands.

## Goals

- After a successful backend movie search, enqueue its selected movies (up to
  seven, provider order) for best-effort background persistence without waiting.
- Upsert each enqueued batch into the existing `movies` table in **one SQL
  statement**, keyed by `tmdb_id`, overwriting the summary fields with the values
  the provider returned for that search, including nulls.
- Store movies whose release date is missing or malformed, with a null
  `release_date`.
- Keep the Timeline showing only dated movies.
- Share one implementation of the bounded queue/dispatch/retry/shutdown machinery
  between people and movie persistence.

## Non-goals

- Watchlist storage, Add/Seen actions, or any profile-to-movie relationship.
- Exposing app-owned movie IDs in the search response, or any other API, OpenAPI,
  generated-client, or frontend change.
- Changing filmography hydration; it continues to skip undated credits.
- Searching the local `movies` table; search continues to use TMDB only.
- Durable delivery: a batch may be lost on saturation, exhausted retries, crash,
  or shutdown expiry. The Watchlist feature must define behavior when a searched
  movie row is absent, as Follow did for people.
- Credits for searched movies; search writes only `movies` rows.

## Anti-goals

- Search latency or success depending on the database write in any way.
- A searched movie appearing on, or breaking, the Timeline merely because it was
  persisted. (It cannot appear without a credit for a followed person; undated
  rows must also never enter Timeline windows or cursors.)
- Behavior change in people persistence as a side effect of extracting the shared
  writer.
- Per-movie round trips or separate statements per row.

## Constraints

- Single backend process; in-memory queue owned by the application container.
- Domain and application modules stay free of SQLAlchemy, HTTP, and provider DTO
  imports (enforced by `tests/unit/test_architecture_contracts.py`).
- Movie search response bodies, cache headers, quota charging, deadlines, and
  first-seven selection remain exactly as F004 specifies.
- Fresh browser-cache hits bypass the backend and therefore persist nothing.

## Approaches

1. **Extract a shared background batch writer from `PeopleWriter` — selected by
   the owner.** Move the bounded queue, dispatcher, retry, timeout, drain, and
   shutdown logic into one generic writer parameterized by a batch-persist
   operation. People and movies each get their own instance, bounds, pool, and
   telemetry. Concurrency logic lives in one place; people persistence is
   restructured but must behave identically.
2. **A separate `MovieWriter` copying `PeopleWriter`.** Leaves the people path
   untouched, but duplicates subtle shutdown/cancellation logic that can drift.
3. **One shared queue for people and movie batches.** Fewer moving parts and no
   new pool, but movie bursts would compete with people for capacity and could
   drop people batches that Follow depends on.

## Decided by the owner

- Approach 1.
- On conflict, the searched movie **updates** the stored row with the fields as
  returned by the provider: `title`, `overview`, `tmdb_poster_path`, and
  `release_date` are all overwritten, including with null. The provider is
  authoritative: the latest value returned by either endpoint (movie search or
  person filmography) wins. Accepted consequence: a search result lacking a
  valid date nulls the stored date, removing that movie from every guest's
  Timeline. Today it returns only when filmography hydration writes a date
  again, which happens only on a later follow of a credited person outside the
  24-hour freshness window. No `COALESCE` or other field protection is applied.
- Background freshness checking and queueing for people and movie hydration,
  independent of user actions, is planned as a future feature and is out of
  scope here.
- The whole batch is upserted in one statement, with no repeated round trips,
  as people batches are.
- `movies.release_date` becomes nullable. Movies without a date are persisted;
  the Timeline does not display them.

## Design

### Database

Migration `0011` drops `NOT NULL` from `movies.release_date`. The
`ix_movies_release_date_id` index and all other columns, constraints, and the
`credits` table stay as they are. Update `MovieRow.release_date` to
`Mapped[date | None]`.

*Design author's call:* the downgrade restores `NOT NULL` and is allowed to fail
if undated rows exist, rather than deleting data silently.

### Timeline

Every Timeline query that reads `movies` adds an explicit
`release_date IS NOT NULL` predicate (the windowed scans, the opposite-direction
availability checks, and any metadata query), even though SQL comparisons with
null already exclude such rows. Timeline domain types keep `release_date: date`.
No API change.

### Domain and provider mapping

The persisted movie needs the exact release date and the poster path, which the
current `MovieSearchCandidate` does not carry (it holds only `release_year` and a
full `w92` URL). Extend the domain so each selected movie carries:

- `provider`, `provider_id`, `title`, `overview` (as today),
- `release_date: date | None` — the exact real `YYYY-MM-DD` date when valid,
  otherwise null (the same validity rule that now produces `release_year`),
- the bare TMDB `poster_path` as normalized by
  `tmdb_people.mapper.profile_path()` (for example `"/abc123.jpg"`), or null when
  that function rejects it. This is the same function the search mapper uses
  before adding the `w92` prefix and the filmography mapper uses before writing
  `movies.tmdb_poster_path`, so both writers store the same form and the
  Timeline's read-time `w500` URL construction is unchanged. No size prefix or
  host is ever stored.

`release_year` and the response's `poster_image_url` must remain byte-for-byte
what F004 returns. Whether the candidate gains fields alongside the existing ones
or the year/URL are derived from them is left to the builder, provided TMDB URL
construction stays outside the domain.

### Application

- **Shared writer.** Extract the generic writer from
  `application/people_writer.py` (for example `application/batch_writer.py`).
  It takes the batch-persist operation, the same bounds with the same defaults
  (1,024 outstanding batches, 10 concurrent, 5-second attempt timeout, 3
  attempts, 1-second retry delay, 5-second shutdown drain), and a report
  callback. Each attempt opens a fresh unit of work, persists, and commits. The
  write event type becomes shared (same fields and kinds as `PeopleWriteEvent`).
  People wiring keeps its existing public behavior; existing
  `test_people_writer.py`, people pipeline, and lifecycle tests must pass with at
  most mechanical import/name changes.
- **Movie ports.** Add a movie repository port (`upsert_batch(movies)`), a movie
  unit-of-work and factory port, and a movie persistence-queue port
  (`enqueue(movies) -> bool`), mirroring `application/ports/people.py`.
- **`SearchMovies`.** Gains the movie queue. After selecting up to seven movies,
  if the selection is non-empty, call `enqueue` once and swallow any exception —
  persistence never gates search. Order relative to admission and the provider
  call is unchanged.

### Persistence adapter

`PostgresMoviesRepository.upsert_batch` (with a matching unit of work):

- Rejects non-TMDB providers, like the people repository.
- Deduplicates by `provider_id`, keeping the first occurrence in provider order,
  then sorts by `tmdb_id` to keep lock order consistent with the filmography
  writer.
- Executes **one** `INSERT … ON CONFLICT (tmdb_id) DO UPDATE` setting `title`,
  `overview`, `tmdb_poster_path`, and `release_date` from `EXCLUDED`. It never
  writes `id` or `tmdb_last_credits_hydration`.
- Empty batches do nothing.

Either SQLAlchemy multi-row `insert().values([...])` (as people does) or a
`jsonb_to_recordset` text statement (as filmography does) is acceptable, as long
as the batch is one statement.

### Composition and lifecycle

- Register a `movie_writer` pool (5 connections + 5 overflow), instrumented like
  the others. Total possible connections rise by up to 10.
- Build the movie writer in `bootstrap.py`, pass it to `SearchMovies`, start it
  with the people writer, and close it alongside the people writer and admission
  during shutdown so one failure does not prevent the others closing.
- Telemetry: a `movies.persistence` safe span with the same allowlisted
  attributes as `people.persistence` (event kind, outstanding, in flight,
  attempt, duration). No titles, queries, or IDs in telemetry.

## Verification

- Migration test: upgrade allows null `release_date`; downgrade restores the
  constraint on an all-dated table.
- Repository integration tests: single-statement batch insert; update of every
  summary field including overwrite-to-null; in-batch duplicate keeps the first;
  `id` and `tmdb_last_credits_hydration` untouched; existing credits still
  reference the updated row.
- Shared writer unit tests: existing people writer tests pass; add coverage
  that two independent instances do not share capacity.
- `SearchMovies` unit tests: enqueues exactly the selected movies once; no enqueue
  for empty results, invalid input, rejected admission, or provider failure;
  enqueue failure or a full queue still returns results.
- Mapper tests: valid, missing, and malformed dates and poster paths produce the
  expected stored values while response year/URL stay unchanged.
- Timeline integration test: an undated movie credited to a followed person is
  never returned and does not affect availability flags or cursors.
- End-to-end pipeline test (analogous to `test_people_pipeline.py`): HTTP movie
  search persists rows in the background via the `movie_writer` pool.
- Replace F004 assertions that movie search writes nothing to `movies` with the
  new behavior; keep the assertion that it never writes `people` or `credits`.
- Run `make test`, `make lint`, `make test-integration`, and confirm `make
  generate` produces no diff.

## Left to the builder

- Names and module layout of the shared writer, ports, repository, and unit of
  work.
- How the domain candidate represents date/path versus year/URL, within the
  constraints above.
- Choice of SQL construction for the single-statement upsert.
- Updating `docs/architecture/search-movies.md` (and adding a persistence note
  analogous to `search-people-async-persistence.md`) to describe the new path.
