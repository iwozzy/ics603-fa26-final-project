# F009: Timeline semantic search

Date: 2026-12-09

Status: Approved by the project owner on 2026-12-09. The owner chose approach 1, the 0.4 cosine threshold, `text-embedding-3-small` at 1536 dimensions through the Pydantic AI Embedder, a 100-entry LRU query cache, no usage charge, a 2048-movie cap per worker pass with no follow-up pass, and the worker's trigger, transaction and pool shape. Calls marked "design call" were made during design and are open to correction.

Amended 2026-12-09 by the project owner after first use: the threshold is lowered to 0.25 (after trying 0.3 and 0.2) and compared as a cosine distance of at most 0.75, and the worker pass and query lookup spans enclose their database and provider work (the embedder is instrumented with content off).

## Intent

Let a user find movies in their own timeline by describing the storyline, for example "a pilot trains a team for one last mission", instead of remembering a title ([search wireframe](../../samples/wireframes/F009-timeline-semantic-search-wireframe.png), [results wireframe](../../samples/wireframes/F009-timeline-semantic-search-results-wireframe.png)). The query filters the existing timeline down to movies whose `movies.overview` is semantically close to it. Everything else about the timeline stays the same: chronological order, starting at today, and paging in both directions.

This builds on F003's timeline ([design](2026-11-25-F003-timeline-design.md), [architecture](../../architecture/timeline.md)) and on the AI gateway used by F007 and F008.

## Goals

- A storyline search field on the Timeline screen, with a search button and a small clear button.
- `GET /api/v1/timeline?q=<text>` returns the guest's timeline filtered to movies where `1 - (movies.embedding <=> query_embedding) >= 0.4`. The filter is applied in SQL before pagination. The order stays `release_date DESC, id DESC` and the first page still starts at today.
- Each movie that could appear on any timeline gets an overview embedding, generated once by a background worker.
- Paging through a search does not embed the query again.

## Non-goals

- Charging guest usage budgets for embeddings. This will come later, priced to reflect how much cheaper embeddings are than extraction calls.
- Re-embedding a movie whose overview changes. An existing embedding is never replaced.
- Handling more than 2048 eligible movies in one pass. Extra movies are discarded from that pass. A pass that hits the cap does not trigger another pass. Owner decision: the extra movies get embedded on later follows (hydration completions) or server restarts.
- A vector index, ranking by relevance, highlighting matches, or showing similarity scores.
- Keeping a search across page reloads.
- Tuning the 0.4 threshold. Short queries may often fall below it. That's expected for now.

## Anti-goals

- Any change to the unfiltered timeline's results, ordering, paging or position restoration.
- The query text appearing in telemetry, logs, error responses or page cursors.
- Calling a live embeddings API from automated tests.
- A slow or failing embeddings provider delaying or breaking the unfiltered timeline.

## Approaches

1. **Add the filter to the existing timeline query. Selected by the owner.** When `q` is present, the timeline's eligibility predicate gains an embedding condition. All five existing modes keep working unchanged: `initial`, `older`, `newer`, `future_boundary` and `anchored`. So do the `opposite_*` existence probes and the start-at-today behavior. The cursor scope hash includes the query.
2. **Work out the matches once per search.** Compute the matching movie IDs on the first request, cache them in memory by guest and query, and page through that list. Rejected: the list goes stale when follows change, it adds a second cache, and it needs its own paging alongside the five existing modes.
3. **A separate search endpoint and repository.** Rejected: it copies the paging logic and doesn't match the owner's `GET /api/v1/timeline?q=` shape.

With at most three follows per guest, the similarity check covers a few hundred rows per page, which is cheap. A pgvector HNSW or IVFFlat index wouldn't help, because those speed up nearest-N ordering and results here are ordered by date.

## Backend design

### Schema (migration `0013_movie_embeddings`)

- `CREATE EXTENSION IF NOT EXISTS vector`.
- `ALTER TABLE movies ADD COLUMN embedding vector(1536)`, nullable, with no index.
- Downgrade drops the column. Design call: downgrade leaves the extension installed, because other databases or tooling may use it.
- Add the column to `MovieRow` in `persistence/models.py`. Design call: add the `pgvector` Python package (the `pgvector.sqlalchemy.Vector` type, plus the psycopg adapter registered on each pool's connections) rather than hand-formatting vector literals.
- Local, test and integration Postgres change from `postgres:18-alpine` to a pgvector image built on Postgres 18 (for example `pgvector/pgvector:pg18`) in `compose.yaml` and `compose.test.yaml`. Neon, the deployment database, supports the extension. README: note that `make migrate` must run on Neon before deploy, as usual.

### Embedding model

- One embedding adapter behind an application port, for example `TextEmbedder.embed(texts: Sequence[str]) -> list[list[float]]`, with a query-side method if that reads better. It's built on `pydantic_ai.embeddings.Embedder` with `OpenAIEmbeddingModel("text-embedding-3-small")` and `dimensions=1536`.
- It uses an `AsyncOpenAI` client with `base_url` from `LUMIERE_AI_GATEWAY_BASE_URL`, the existing `LUMIERE_AI_GATEWAY_API_KEY`, and `max_retries=0`, closed on shutdown. Whether it shares the title extractor's client is the builder's call.
- Design call: the model name comes from a new required setting, `LUMIERE_AI_EMBEDDING_MODEL`, with no default (`text-embedding-3-small` in `.env.example`). This follows the chat models, because the gateway decides which model names it accepts. Validation: non-blank. Add it to `config.py`, `compose.yaml` (required, like the chat models), `compose.test.yaml` (`fixture-embedding-model`), `.env.example` and the README's Cloud Run variable list. The dimension, 1536, stays a code constant: the column is `vector(1536)`, and the adapter always sends `dimensions=1536`.
- The adapter checks that every returned vector has 1536 dimensions and that the count matches the input. Otherwise the call fails.
- Use `embed_query` for search queries and `embed_documents` for overviews. They're equivalent for OpenAI, but the code then says what it means.

### Query embedding cache

- An in-process LRU of at most 100 entries. The key is the normalized query text exactly as sent to the model. The value is its vector. Nothing else is stored.
- No expiry. A hit refreshes recency. No coalescing: two simultaneous misses for the same query may both call the model, and the later write wins.
- Only successful embeddings are cached. It sits in front of the query side of the embedding port, and the worker doesn't use it.
- No usage charge or admission check for query embeddings.

### Timeline request

- `TimelineQuery` gains optional `q: str | None`, which flows through `TimelineRequest` into the use case.
- Normalization: strip whitespace. A blank or longer-than-500-character `q` is `TimelineFailed("invalid_request")`. That gets the same response every invalid timeline request gets today: an empty 500 through `errors.py`. No new 400 contract (design call: 500-character limit). `q` combines with every existing parameter shape: none, `cursor`+`direction`, or `anchor_date`+`anchor_id`.
- `ListTimeline` resolves the query vector (cache, then model) before opening the unit of work, so no transaction is held during the provider call.
- Design call: the query embedding has a 5 s timeout, inside the 7 s API deadline that already covers `/api/v1/timeline`. A timeout or provider error raises a new `TimelineFailed` category (for example `"provider"`), which maps to the timeline's existing 500. The UI shows that as a blank timeline. The unfiltered timeline never calls the embedder.
- `TimelineSelection` gains an optional query vector. The repository's statement builder gets a filtered variant of each mode, either a separate prepared statement set or a parameterized predicate, as the builder prefers. It adds this to `_ELIGIBLE`, so the scans and the `opposite_*` probes both use it:

  ```sql
  AND movies.embedding IS NOT NULL
  AND 1 - (movies.embedding <=> :query_embedding) >= 0.4
  ```

  The 0.4 threshold is a named constant. The unfiltered statements stay byte-for-byte the same.

### Cursor scope

- Bump the cursor version to 2 and include the query in the scope hash:

  ```
  sha256("lumiere:timeline:v2:" + profile_id.bytes
         + (b"\x00" if q is None else b"\x01" + q.encode("utf-8")))
  ```

  `q` is the normalized query. "No query" is encoded explicitly, so it can't collide with any query text. The cursor doesn't gain a field and never contains the query.
- Decoding rebuilds the scope from the request's profile and `q`. A cursor used with a different query, or with no query when it was issued for one (or the reverse), fails as `invalid_cursor`.
- v1 cursors are rejected after deploy. Owner accepted this: a guest with an open timeline loses paging once, and their next tab return or reload refreshes it.

### Embeddings worker

`OverviewEmbeddingWorker` (name is the builder's call) in `application/`, alongside `FilmographyHydrator`, using ports for the store and the embedder.

- **Trigger:** one `asyncio.Event`, the "run requested" flag. `request()` sets it and is safe to call from any task. The loop waits for the event, clears it, and then runs a pass. A trigger that arrives during a pass sets the flag again, so exactly one more pass follows. There's no job queue and no timestamps.
- **Pass:**
  1. Read transaction (opened and closed): select up to 2048 eligible movies' `id` and `overview`. Eligible means the movie is visible on some timeline and has no embedding:

     ```sql
     SELECT movies.id, movies.overview
     FROM movies
     WHERE movies.embedding IS NULL
       AND movies.release_date IS NOT NULL
       AND movies.overview ~ '[^[:space:]]'
       AND EXISTS (
         SELECT 1 FROM credits JOIN follows ON follows.person_id = credits.person_id
         WHERE credits.movie_id = movies.id
       )
     ORDER BY movies.id
     LIMIT 2048
     ```

     This matches the timeline's own eligibility: a followed person's credit and a release date. It also excludes blank overviews, which the API rejects. Design call: `ORDER BY id` keeps the cap deterministic.

     Design call: the selection also stops before the running total of `length(overview)` (summed in `id` order, for example with a window `SUM`) exceeds 600,000 characters. That's roughly 150k tokens, half of OpenAI's per-request token limit. The first row is always included. Without this, a batch that's too large would be rejected on every pass, because the selection is deterministic, and the worker would never make progress. Rows past the budget are discarded from the pass like rows past 2048.
  2. If there are no rows, the pass ends. Otherwise make one embedding request with every overview, sent unchanged.
  3. Write transaction: one statement or `executemany` that sets `embedding` for each returned id, guarded by `WHERE embedding IS NULL` so an existing vector is never replaced. Commit.
- **Pool:** register a dedicated `"embeddings_worker"` pool with `pool_size=1, max_overflow=0`, instrumented like the others.
- **Triggers:**
  - Once from `AppContainer.startup()`, after the worker starts.
  - Once after each filmography hydration job finishes, in `FilmographyHydrator._work`'s `finally` block, whatever the outcome. Design call: wire this as an optional `on_finished: Callable[[], None]` callback on `FilmographyHydrator`, so the hydrator doesn't depend on the worker. Like `_report`, the callback must never break the queue.
- **Failure:** design call. Any error in a pass (storage, provider, timeout, dimension mismatch) ends that pass with no retry. The next trigger tries again. The loop itself keeps running. Each step gets a timeout: design call, 30 s for the embedding request, given up to 2048 inputs, and 5 s for each transaction, matching the hydrator.
- **Shutdown:** `close()` cancels the loop task and awaits it. Cancelling a pass mid-write discards the connection, which rolls back. Close it alongside the other writers in `_close_resources`, before pools are disposed.
- **Everything is async.** No threads or sync drivers.

### Telemetry

Design call, following existing patterns in `observability.py`:

- **Timeline span attributes:** whether a query was present, cache hit or miss, embedding duration, and failure category.
- **One span or event per worker pass:** eligible count, embedded count, duration, and outcome.
- Never the query text or overview text.

## Frontend design

Follow the Search tab's field, button, spinner and clear-on-empty behavior, without its attachment features.

### Screen

- A search field at the top right of the Timeline screen, as in the wireframes, with the placeholder "Search for movies by story line" and `maxLength` 500.
- A circular search button with the lens icon. While a search is loading it shows the same `ActivityIndicator` and is disabled, so the same search can't be sent twice. A small clear (×) button sits inside the field to the left of the search button, visible only while the field has text. Accessibility labels: "Search timeline" for the field, "Search" and "Clear search" for the buttons (design call).
- Enter/Return (ignoring IME composition, as the Search tab does) or the button submits.

### State (`TimelineStore`)

- Add the field text (`draft`) and the submitted `activeQuery: string | null` to the store. The store already lives across tab changes and is recreated on reload, which gives "kept across tabs, gone after reload".
- Add a `searching` flag, or equivalent, so the button can tell a search load apart from an ordinary refresh.
- **Submit:** trim the draft. If it's empty, it's a clear (below). Otherwise cancel all reads, set `activeQuery`, and run an `initial` read with `q`, ignoring the current anchor and position. The current rows stay on screen while it loads. When the page arrives, replace the rows and scroll to the top with a restoration to the first row at offset 0, the same position as a fresh load. Submitting the same query again reruns it.
- **Failure or zero results:** a blank timeline (no rows, no message). Today a failed refresh sets `phase: 'failed'` and keeps the old rows, and `TimelineList` renders rows in any phase. So a failed search must clear the rows explicitly (items, pages and cursors). Zero results already render nothing.
- **Other failures (design call):**
  - If the clear-back unfiltered load fails, its rows are also cleared. The rows on screen are search results for a query that no longer applies.
  - A failed tab-return refresh or page load with an active query keeps today's behavior: rows stay, and paging can resume.
  - The unfiltered timeline's own failure behavior doesn't change.
- **Paging:** `load(direction)` sends `activeQuery` with the cursor.
- **Tab return:** the anchored refresh in `enter()` sends `activeQuery`, so the guest returns to their place inside the results.
- **Clear:** emptying the field (as `setDraft('')` does on the Search tab) or pressing × cancels any read in progress, sets `activeQuery` to null, runs an unfiltered read anchored on the position saved when the search started from the unfiltered timeline, and restores that movie and offset (top if none was saved; see `2026-12-09-F009-clear-restores-position-design.md`). × also empties the field and returns focus to it. The clear-back load shows no spinner.
- **Editing without submitting:** changing the text to anything non-empty doesn't touch the results.
- **Guest identity reset:** clears `draft` and `activeQuery` along with everything else.

### API client

- `TimelineQuery`'s three modes each gain an optional `q`. `HttpTimelineRepository` adds `q` to the URL when it's present.
- Regenerate `openapi.json` and the generated types with `make generate`.

## Testing

- **Unit and API tests:** `q` validation; the `LUMIERE_AI_EMBEDDING_MODEL` setting is required; cursor v2 scope (query vs no query vs different query, v1 rejection); cache LRU bound, recency and no caching of failures; provider failure maps to 500 and the unfiltered timeline never calls the embedder; worker trigger semantics (a trigger during a pass gives exactly one more pass, no lost or extra passes), the 2048 cap and the character budget, failure keeps the loop alive, and shutdown; the hydrator calls `on_finished` on success, failure and cancellation. Use fake embedders.
- **Persistence integration tests on the pgvector image:** the filtered timeline across all five modes, with threshold boundaries via hand-made vectors; the `opposite_*` probes under the filter; worker eligibility (no follow, null release date, blank overview, already embedded); writes never replace an existing vector.
- **Frontend tests:** store submit, clear, paging and tab-return with `q`; the spinner only during a search; clear by emptying the field and by ×; reset to top; a failed search and a failed clear-back load blank the rows, while failed tab-return and paging loads keep them; guest reset.
- **E2E:** add an `/v1/embeddings` route to the fixture server (`e2e/support/tmdb-server.ts`) that returns scripted vectors. Cover search, paging, clear, tab return keeping the search, and reload dropping it.

## Left to the builder

- Exact class, port and file names, and how the statement builder is split into filtered and unfiltered variants.
- Whether the embedder shares the title extractor's `AsyncOpenAI` client.
- The exact pgvector image tag, and how the psycopg vector adapter is registered.
- The field's styling within the existing theme, matched to the wireframe.
- README and `docs/architecture/timeline.md` updates describing the search, the worker and the cursor version.
