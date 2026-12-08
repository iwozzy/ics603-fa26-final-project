# Movie search: asynchronous persistence

Movie title search offers its selected movies (up to seven, provider order) to a
best-effort background writer, so a later Watchlist feature can attach app-owned
movie rows by matching TMDB `provider_id` to `movies.tmdb_id`. It mirrors
[people search persistence](search-people-async-persistence.md). Dashed arrows show
background persistence.

```mermaid
flowchart TB
    subgraph Backend["FastAPI · single backend process"]
        API["GET /api/v1/movies/search"]
        Search["SearchMovies<br/>Admit, fetch first page, select up to seven"]
        Catalog["TMDB movie adapter<br/>Exact release date + bare poster path"]

        subgraph Shared["BatchWriter · shared queue/dispatch/retry/shutdown"]
            PeopleWriter["PeopleWriter<br/>own capacity + people.persistence span"]
            MoviesWriter["MoviesWriter<br/>own capacity + movies.persistence span"]
        end

        Repo["PostgresMoviesRepository<br/>Deduplicate (first wins) + sort by TMDB ID<br/>One INSERT … ON CONFLICT DO UPDATE"]

        API --> Search --> Catalog
        Search -.->|"Offer selection; failures swallowed"| MoviesWriter
        MoviesWriter -.-> Repo
    end

    Catalog <-->|"First-page search"| TMDB["TMDB API"]
    Repo -.-> MoviePool["movie_writer pool<br/>5 connections + 5 overflow"]
    MoviePool -.-> Movies[("movies<br/>release_date nullable")]
```

## Behavior

- Search never waits for, or fails because of, a movie write. A full, stopped, or
  raising writer still returns the same results; HTTP bodies, headers, quotas,
  deadlines, and OpenAPI are unchanged. Fresh browser-cache hits bypass the backend
  and persist nothing.
- `MoviesWriter` uses the same bounds as people: 1,024 outstanding batches, 10
  concurrent, a 5-second attempt timeout, 3 attempts, a 1-second retry delay, and a
  5-second shutdown drain. Each attempt opens a fresh unit of work on the
  `movie_writer` pool. People and movie writers have independent capacity, and the
  container closes both (with admission) before disposing pools; one close error
  does not skip the others.
- Each batch is one statement. On conflict it overwrites `title`, `overview`,
  `tmdb_poster_path`, and `release_date` from the provider, nulls included. It never
  writes `id` or `tmdb_last_credits_hydration`, so existing credits keep
  referencing the same row.
- The stored poster is the bare TMDB path (for example `/abc123.jpg`), normalized
  exactly as filmography hydration stores it; no host or size prefix.
- `release_date` is the exact real `YYYY-MM-DD` date, otherwise null (migration
  `0011` made the column nullable; its downgrade fails rather than delete undated
  rows). Every Timeline query requires `release_date IS NOT NULL`, so undated movies
  never enter windows, cursors, or availability flags. A search that returns an
  undated movie therefore removes it from the Timeline until filmography hydration
  writes a date again (owner-accepted).
- Search writes only `movies`; never `people` or `credits`.
- Telemetry: one `movies.persistence` span wraps each background batch, including
  retries, with `database.query` spans nested beneath it. It carries only
  `event_kind` (`succeeded`, `failed`, or `cancelled`), capacity snapshots
  (`outstanding`, `in_flight`) at batch start, the final `attempt`, and total
  `duration_ms` including retry delays. Queue acceptance, drops, and retries are
  sanitized `movies.persistence.event` logs; started and terminal notifications
  do not create separate spans.
- Delivery is not durable. Saturation, exhausted retries, crashes, or shutdown
  expiry can lose a batch, as with people.

Source: [search orchestration](../../backend/src/lumiere/application/use_cases/search_movies.py),
[BatchWriter](../../backend/src/lumiere/application/batch_writer.py),
[MoviesWriter](../../backend/src/lumiere/application/movies_writer.py),
[movie repository](../../backend/src/lumiere/adapters/outbound/persistence/movies_repository.py),
and [composition wiring](../../backend/src/lumiere/bootstrap.py).
See the [approved design](../superpowers/specs/2026-11-30-search-movies-persistence-design.md).
