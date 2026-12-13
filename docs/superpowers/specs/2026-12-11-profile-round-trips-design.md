# Profile round trips and watchlist payload

Approved in conversation on December 11, 2026.

In the dev stack, the backend talks to the Neon dev database over a link with
about 75 ms round trips and occasional stalls of 0.5–2 s. On that link, the
cost of a request is mostly how many round trips it makes and how many bytes
it moves, not database CPU. `GET /api/v1/profile` spends more than both need:
it makes six round trips (pre-ping, BEGIN, `SET TRANSACTION`, follows,
watchlist, ROLLBACK), and its watchlist query downloads every movie's
1536-dimension embedding, which it never uses. Remove the embedding download
and the separate `SET TRANSACTION` round trip. Make the pools reuse the most
recently returned connection first.

## Goals

- `list_movies` no longer selects `movies.embedding`. As text, that is about
  19 KB per watchlist movie, roughly 930 KB for a 50-movie watchlist.
  Locally, against a synthetic catalog, the query fell from a median 13.9 ms
  to 2.1 ms; over the Neon link the saving is far larger.
- A profile request makes five round trips instead of six. It still reads
  following and watchlist from one consistent, read-only snapshot.
- Sequential requests reuse a warm connection instead of rotating through
  every idle connection in the pool.

## Non-goals

- A tracing span for connection checkout (pre-ping, reconnects, Neon wake-ups).
  SQLAlchemy has no "checkout started" event, and persistence code may not
  import `lumiere.observability`. A later option is an explicit
  `session.connection()` inside a span at the start of each unit of work, with
  the span supplied from bootstrap.
- Removing `pool_pre_ping`, or adding `pool_recycle`. The pre-ping stays.
- Rewriting the timeline query, collapsing the profile's two reads into one
  query, Neon autosuspend settings, and local network stalls.

## Constraints

- Keep the layering contracts: adapters do not import observability, and the
  core stays framework-free.
- Keep the profile snapshot semantics: REPEATABLE READ, READ ONLY, one
  transaction for both reads.
- The embedding worker and timeline search use hand-written SQL against
  `movies.embedding` and must keep working unchanged.
- No new settings or dependencies.

## Approaches

**Embedding.** Mark the column deferred on the mapping, with reads raising an
error: `deferred=True, deferred_raiseload=True` on `MovieRow.embedding`
(chosen). Any query that loads whole `MovieRow` entities, now or later, skips
the vector, and code that touches the attribute fails immediately. Under
async it could never load lazily anyway. Two alternatives were rejected
because they fix only `list_movies` and leave the same trap for the next
whole-row query: deferring the column in that one query, and selecting
explicit columns there as the timeline does. `list_movies` is currently the
only whole-row `MovieRow` load in `src`.

**Isolation in BEGIN.** In `PostgresProfileUnitOfWork.__aenter__`, replace the
`SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY` statement with
`await self.session.connection(execution_options={"isolation_level":
"REPEATABLE READ", "postgresql_readonly": True})` (chosen). Verified with
statement logging against the benchmark database (SQLAlchemy 2.1.8, psycopg
3):

```
;                                               <- pre-ping
BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY
SELECT ... follows
SELECT ... watchlist
ROLLBACK
-- next checkout of the same connection, no options:
;
BEGIN ISOLATION LEVEL READ COMMITTED READ WRITE  <- reset at no extra cost
```

Rejected: a separate read-only engine and pool (more connections, no gain),
and merging follows and watchlist into one statement (reshapes two
repositories; larger than this change).

**Connection reuse.** Pass `pool_use_lifo=True` in `create_sessions`, which
all five pools share (chosen). The tradeoff is that spare connections sit
idle longer and are more likely to be stale when a burst arrives. The
pre-ping already covers that. Doing it per pool would add configuration for
no benefit.

## Decided how

- `models.py`: `MovieRow.embedding` gets `deferred=True,
  deferred_raiseload=True`.
- `profile_unit_of_work.py`: an eager `session.connection(...)` with the two
  execution options replaces the `SET TRANSACTION` execute. The existing
  cleanup on failure in `__aenter__` stays: rollback and close normally,
  invalidate on cancel, and report a storage failure for SQLAlchemy errors.
- `session.py`: `create_async_engine(..., pool_use_lifo=True)`.

## Settled after review

A reviewer read this design and its plan against the code before
implementation. Two points were settled as the author's calls:

- The LIFO check intercepts `create_async_engine` and asserts it receives
  `pool_use_lifo=True` and `pool_pre_ping=True`, rather than reading pool
  internals.
- `docs/architecture/save-movies.md` is updated in the same change, because
  it describes the `SET TRANSACTION` statement this change removes.

The first item below is also resolved: no ORM write path reads
`MovieRow.embedding` (`upsert_batch` is a Core insert with no RETURNING).

## Left to the builder

- Confirm that no ORM write path for `MovieRow` (the movies writer and
  hydration) reads `embedding` after insert or refresh. If one does, select
  it explicitly there.
- Update `tests/unit/test_profile_unit_of_work.py`: its `FailingSession` fakes
  `execute` for the isolation statement and must fake `connection` instead.
  Failure behavior is unchanged.
- Tests to add:
  - an integration test that the SQL `list_movies` emits does not reference
    `embedding`, and that the returned watchlist is unchanged;
  - an integration test that both profile reads run in a REPEATABLE READ,
    read-only transaction, and that the next use of the same pooled
    connection is back to the default isolation and read-write;
  - a check that sessions from `create_sessions` use a LIFO pool, in whatever
    form is least tied to SQLAlchemy internals.
- Run `make lint` and `make test`, and the persistence integration tests
  (`make test-integration`).
