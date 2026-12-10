# F009 Timeline Semantic Search Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Filter a guest's timeline by a storyline description, using pgvector cosine similarity between a live query embedding and stored `movies.overview` embeddings. A background worker generates the overview embeddings.

**Architecture:** An optional `q` on `GET /api/v1/timeline` adds one embedding predicate to the existing timeline eligibility SQL, so all five paging modes keep working. The query vector comes from a 100-entry LRU cache in front of a Pydantic AI `Embedder` adapter. The query is also folded into the v2 cursor scope hash. An `asyncio.Event`-driven worker embeds missing overviews. It runs on its own one-connection pool and is triggered at startup and after each hydration job. On the frontend, `TimelineStore` gains `draft`, `activeQuery` and `searching`, and `TimelineScreen` gains a search field.

**Tech Stack:** Python 3.13, FastAPI, SQLAlchemy async + psycopg 3, Alembic, Postgres 18 + pgvector, pydantic-ai-slim 2.77 (`pydantic_ai.embeddings`), `pgvector` Python package; Expo / React Native Web, TypeScript, Jest; Playwright.

**Spec:** [docs/superpowers/specs/2026-12-09-F009-timeline-semantic-search-design.md](../specs/2026-12-09-F009-timeline-semantic-search-design.md)

## Global Constraints

- Embedding dimensions: `1536`, a code constant. The model name comes from the required `LUMIERE_AI_EMBEDDING_MODEL` setting, which has no default and must be non-blank. `.env.example` value: `text-embedding-3-small`.
- Gateway: `LUMIERE_AI_GATEWAY_BASE_URL` and `LUMIERE_AI_GATEWAY_API_KEY`, with SDK `max_retries=0`.
- Similarity filter: `movies.embedding IS NOT NULL AND 1 - (movies.embedding <=> :query_embedding) >= 0.4`. The threshold `0.4` is a named constant. No vector index.
- `q`: whitespace is stripped. Valid length is 1–500 characters after stripping. Anything else is `TimelineFailed("invalid_request")`, which becomes the existing empty 500.
- Query cache: LRU, at most 100 entries, keyed by the normalized query text. No expiry, no coalescing, failures are not cached, no usage charge.
- Query embedding timeout: 5 s. A failure is `TimelineFailed("provider")`, which becomes the existing 500.
- Cursor scope: `sha256(b"lumiere:timeline:v2:" + profile_id.bytes + (b"\x00" if q is None else b"\x01" + q.encode("utf-8")))`, with cursor `v` = 2. v1 cursors are rejected.
- Worker pass: one read transaction, then one embedding request, then one write transaction. It reads at most 2048 rows, ordered by `movies.id`, and stops before the running `length(overview)` total exceeds 600,000. The first row is always included. Writes use `WHERE embedding IS NULL`. On failure the pass ends with no retry. A pass that hits a cap does not trigger another pass. Timeouts: 30 s for the embedding request, 5 s for each transaction.
- Worker pool: `"embeddings_worker"`, `pool_size=1, max_overflow=0`.
- Telemetry, logs, errors and cursors never contain query or overview text. Construct `Embedder` with `instrument=False`.
- Frontend copy: placeholder "Search for movies by story line". Accessibility labels: "Search timeline" (field), "Search" (button), "Clear search" (×). Field `maxLength={500}`.
- No live embeddings API in any automated test.
- Everything async.

## Review Focus

1. **Non-ASCII or URL-special characters in `q`** (`"città & #1 + 100%"`, emoji). These must survive the URL, the scope hash and the cache key unchanged. Tests: the cursor round-trip in Task 4, and URL encoding in Task 9.
2. **A slow earlier search finishing after a newer one.** The late response must not replace the newer results or stop the spinner. Test in Task 10.
3. **Clearing while a search is still loading.** The late search response is ignored, the spinner disappears and the unfiltered timeline loads. Test in Task 10.
4. **The 500-character limit with surrounding whitespace.** `" " + "a"*500 + " "` is accepted and `"a"*501` is rejected. Test in Task 5.
5. **A trigger before the worker starts, or after it closes.** `request()` before `start()` still runs a first pass, and `request()` after `close()` is a harmless no-op. Test in Task 7.

---

### Task 1: pgvector schema

**Files:**
- Modify: `compose.yaml` (postgres `image:`), `compose.test.yaml` (postgres `image:`). Use a Postgres 18 pgvector image, e.g. `pgvector/pgvector:pg18`. Keep the volume paths valid for that image.
- Modify: `backend/pyproject.toml` / `backend/uv.lock` (`uv add pgvector`)
- Create: `backend/migrations/versions/0013_movie_embeddings.py`
- Modify: `backend/src/lumiere/adapters/outbound/persistence/models.py` (`MovieRow`)
- Test: `backend/tests/integration/persistence/test_embeddings_migration.py`

**Interfaces:**
- Produces: column `movies.embedding vector(1536) NULL`, and `MovieRow.embedding: Mapped[list[float] | None]` typed `pgvector.sqlalchemy.Vector(EMBEDDING_DIMENSIONS)`. `EMBEDDING_DIMENSIONS = 1536` lives in `backend/src/lumiere/domain/embeddings.py`.

- [ ] **Step 1: Write the failing test** `test_0013_adds_nullable_vector_column_and_downgrade_keeps_extension`. Upgrade to `0013_movie_embeddings`. Assert that `pg_extension` has `vector`, that `format_type(atttypid, atttypmod)` for `movies.embedding` is `vector(1536)` and nullable, and that no index on `movies` mentions `embedding`. Downgrade to `0012_watchlist`, then assert the column is gone and `vector` is still in `pg_extension`. Follow `test_watchlist_migration.py` for the fixture style.
- [ ] **Step 2: Run** `make test-integration` (after `docker compose -f compose.test.yaml pull postgres`). Expected: FAIL, no revision `0013_movie_embeddings`.
- [ ] **Step 3: Implement the migration** (`revision = "0013_movie_embeddings"`, `down_revision = "0012_watchlist"`): `CREATE EXTENSION IF NOT EXISTS vector`, then `ALTER TABLE movies ADD COLUMN embedding vector(1536)`. Downgrade drops only the column. Add `MovieRow.embedding` and `domain/embeddings.py`.
- [ ] **Step 4: Run** `make test-integration`. Expected: PASS, with all existing persistence tests green on the new image.
- [ ] **Step 5: Commit** `feat(db): add pgvector movie overview embeddings column`

### Task 2: Embedding model setting and Pydantic AI adapter

**Files:**
- Modify: `backend/src/lumiere/config.py` (`ai_embedding_model: str`, add it to the `validate_nonempty`-style check)
- Modify: `compose.yaml` (`LUMIERE_AI_EMBEDDING_MODEL: ${LUMIERE_AI_EMBEDDING_MODEL:?supply an embedding model}`), `compose.test.yaml` (`LUMIERE_AI_EMBEDDING_MODEL: fixture-embedding-model`), `.env.example` (`LUMIERE_AI_EMBEDDING_MODEL=text-embedding-3-small`), `README.md` (Cloud Run variable list: one line naming the new variable)
- Create: `backend/src/lumiere/application/ports/embeddings.py`
- Create: `backend/src/lumiere/adapters/outbound/clients/embeddings/__init__.py`, `.../embeddings/embedder.py`
- Test: `backend/tests/unit/test_config.py`, `backend/tests/integration/clients/test_text_embedder.py`

**Interfaces:**
- Produces, in `ports/embeddings.py`:
  ```python
  type Embedding = tuple[float, ...]
  class TextEmbedder(Protocol):
      async def embed_query(self, text: str) -> Embedding: ...
      async def embed_documents(self, texts: Sequence[str]) -> list[Embedding]: ...
  ```
- Produces: `build_text_embedder(model: str, base_url: str, api_key: str, *, http_client: httpx2.AsyncClient | None = None) -> PydanticAITextEmbedder`. `PydanticAITextEmbedder` implements `TextEmbedder` plus `async aclose() -> None`. It raises `EmbeddingFailed` (new, in `domain/errors.py`, with a `category: str`) when vectors aren't 1536 long or the count doesn't match the inputs.

- [ ] **Step 1: Write failing tests.**
  - `test_config.py::test_embedding_model_is_required_and_nonblank`: missing raises a `ValidationError`, `"  "` raises a `ValidationError`, and `"text-embedding-3-small"` is accepted.
  - `test_text_embedder.py`, using an `httpx2.MockTransport` like `test_llm_titles.py`:
    - `test_documents_send_one_request_with_model_dimensions_and_all_inputs`: assert exactly one POST to `/v1/embeddings`, JSON `model == "fixture-embedding-model"`, `dimensions == 1536` and `input == ["a", "b"]`. The result is a list of 2 tuples.
    - `test_query_returns_one_vector`.
    - `test_wrong_dimension_or_count_raises_embedding_failed`, for 1535 floats, and for 1 vector returned for 2 inputs.
    - `test_provider_error_status_raises_without_retry`: a 500 gives exactly one request and an exception.
- [ ] **Step 2: Run** `uv --directory backend run pytest tests/unit/test_config.py tests/integration/clients/test_text_embedder.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement.** `AsyncOpenAI(base_url=…, api_key=…, max_retries=0, http_client=…)`, then `OpenAIEmbeddingModel(model, provider=OpenAIProvider(openai_client=client))`, then `Embedder(model, settings=EmbeddingSettings(dimensions=EMBEDDING_DIMENSIONS), instrument=False)`. Convert `result.embeddings` to tuples and validate them. Update every existing `Settings(...)` test fixture and the runtime-app test environment with the new variable.
- [ ] **Step 4: Run** the same command plus `make lint`. Expected: PASS, and `lint-imports` is clean (the port imports no `pydantic_ai`).
- [ ] **Step 5: Commit** `feat(api): add text embedder adapter and embedding model setting`

### Task 3: Query embedding LRU cache

**Files:**
- Create: `backend/src/lumiere/application/query_embeddings.py`
- Test: `backend/tests/unit/application/test_query_embeddings.py`

**Interfaces:**
- Consumes: `TextEmbedder`, `Embedding` (Task 2).
- Produces:
  ```python
  @dataclass(frozen=True)
  class QueryEmbeddingEvent:
      hit: bool
      duration_ms: int
  class CachedQueryEmbedder:
      def __init__(self, embedder: TextEmbedder, *, max_entries: int = 100,
                   report: Callable[[QueryEmbeddingEvent], None] | None = None) -> None
      async def embed(self, query: str) -> Embedding
  ```

- [ ] **Step 1: Write failing tests** with a counting fake `TextEmbedder`:
  - `test_repeat_query_calls_model_once`
  - `test_bound_evicts_least_recently_used`: with `max_entries=2`, embed a, b, then a again, then c. Then a hits and b misses.
  - `test_failure_is_not_cached`: the first call raises and the second call reaches the model.
  - `test_key_is_exact_text`: `"Alien"` and `"alien"` are two model calls.
  - `test_report_receives_hit_and_miss`: a reporter that raises doesn't break `embed`.
  - `test_max_entries_must_be_positive`.
- [ ] **Step 2: Run** `uv --directory backend run pytest tests/unit/application/test_query_embeddings.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** with an `OrderedDict[str, Embedding]` and `move_to_end` on a hit. No lock, and no in-flight sharing.
- [ ] **Step 4: Run** the same command. Expected: PASS.
- [ ] **Step 5: Commit** `feat(api): add bounded LRU cache for query embeddings`

### Task 4: Cursor scope v2 includes the query

**Files:**
- Modify: `backend/src/lumiere/adapters/inbound/http/timeline_cursor.py`, `backend/src/lumiere/application/ports/timeline.py` (`TimelineCursorCodec`)
- Test: `backend/tests/unit/test_timeline_cursor.py`

**Interfaces:**
- Produces: `TimelineCursorCodec.encode(cursor: TimelineCursor, profile_id: UUID, query: str | None) -> str` and `decode(token: str, profile_id: UUID, query: str | None) -> TimelineCursor`. `query` is the already-normalized `q`. `_VERSION = 2`.

- [ ] **Step 1: Write failing tests.**
  - Update the existing tests to pass `None`.
  - `test_scope_is_v2_hash_of_profile_and_explicit_null`: the payload `scope` equals the global-constraint formula with `q=None`, and `v == 2`.
  - `test_query_scoped_cursor_rejects_other_query_and_no_query`, parametrized over (encode `"alien"`, decode `"Alien"`), (`"alien"`, `None`), and (`None`, `"alien"`). Each raises `TimelineFailed("invalid_cursor")`.
  - `test_non_ascii_and_url_special_query_roundtrips` (Review Focus 1), with `"città & #1 + 100% 🎬"`.
  - `test_v1_token_is_rejected`: build a v1 payload by hand and expect `invalid_cursor`.
  - `test_cursor_never_contains_query_text`: the decoded payload keys are unchanged and no value contains the query.
- [ ] **Step 2: Run** `uv --directory backend run pytest tests/unit/test_timeline_cursor.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** `_scope(profile_id, query)` per the global constraint. Update the `ListTimeline` call sites to pass `None` for now, so the suite stays green.
- [ ] **Step 4: Run** `make test`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(api): scope timeline cursors to the search query`

### Task 5: Timeline `q` request, use case and wiring

**Files:**
- Modify: `backend/src/lumiere/domain/timeline.py`, `backend/src/lumiere/application/use_cases/list_timeline.py`, `backend/src/lumiere/adapters/inbound/http/schemas/timeline.py`, `backend/src/lumiere/adapters/inbound/http/errors.py` (`TIMELINE_FAILURE_CATEGORIES` gains `"provider"`), `backend/src/lumiere/observability.py` (`ObservedListTimeline`, `record_query_embedding`), `backend/src/lumiere/bootstrap.py`
- Test: `backend/tests/unit/application/test_list_timeline.py`, `backend/tests/api/test_timeline.py`, `backend/tests/unit/test_observability.py`, `backend/tests/fakes/timeline.py`

**Interfaces:**
- Consumes: `CachedQueryEmbedder` (Task 3), codec with `query` (Task 4), `build_text_embedder` (Task 2).
- Produces:
  - `TimelineRequest.q: str | None = None`
  - `MAX_TIMELINE_QUERY_LENGTH = 500` and `normalize_timeline_query(raw: str | None) -> str | None` in `domain/timeline.py`. It raises `TimelineFailed("invalid_request")`.
  - `TimelineSelection.query_embedding: tuple[float, ...] | None = None`
  - `ListTimeline(factory, cursors, query_embedder: QueryEmbedderPort, *, embed_timeout: float = 5)`, where `QueryEmbedderPort` in `ports/timeline.py` is a Protocol with `async embed(query: str) -> tuple[float, ...]`.
  - `TimelineQuery.q: str | None = None` in the HTTP schema.
  - The container builds one `PydanticAITextEmbedder`. `AppContainer` gains a `text_embedder` field, closed in `_close_resources` like `title_extractor`.

- [ ] **Step 1: Write failing tests** in `test_list_timeline.py`, with `StubTimeline` and a fake embedder:
  - `test_query_vector_reaches_selection_for_every_mode`: initial, older/newer page and anchored with `q="alien"` each give `selection.query_embedding == FAKE_VECTOR`.
  - `test_no_query_never_calls_embedder` (use an embedder that asserts).
  - `test_query_length_boundary` (Review Focus 4): `" " + "a"*500 + " "` is accepted with q stripped, while `"a"*501`, `""` and `"   "` raise `invalid_request`.
  - `test_embedder_error_or_timeout_is_provider_failure`: a raising embedder and a sleeping one (with `embed_timeout=0.01`) both give `TimelineFailed("provider")`, and no unit of work is opened.
  - `test_embedding_happens_before_transaction_opens`: record the order of events.
  - `test_cursors_are_encoded_and_decoded_with_query`: a cursor issued for `"alien"` used with `q=None` raises `invalid_cursor`.

  In `tests/api/test_timeline.py`: `test_q_is_passed_through_and_blank_q_is_500_invalid_request` (empty body, `Cache-Control: no-store`). In `test_observability.py`: the `timeline.list` span records `query_present` and `failure_category="provider"`, and no attribute value contains the query text. The query-embedding span records `cache_hit` and `duration_ms`.
- [ ] **Step 2: Run** `uv --directory backend run pytest tests/unit tests/api -q`. Expected: the new tests FAIL.
- [ ] **Step 3: Implement.** Normalize `q` first, then resolve the vector under `asyncio.timeout(embed_timeout)` (wrap any `Exception`/`TimeoutError` as `TimelineFailed("provider")`), then build the selection and read. Pass the normalized `q` to every `encode` and `decode`. Wire `CachedQueryEmbedder(text_embedder, report=record_query_embedding)` into `ListTimeline` in `bootstrap.py`.
- [ ] **Step 4: Run** `make test && make lint`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(api): accept timeline search query and embed it live`

### Task 6: Similarity filter in the timeline repository

**Files:**
- Modify: `backend/src/lumiere/adapters/outbound/persistence/timeline_repository.py`
- Test: `backend/tests/integration/persistence/test_timeline_search.py`

**Interfaces:**
- Consumes: `TimelineSelection.query_embedding` (Task 5), `MovieRow.embedding` (Task 1).
- Produces: `SIMILARITY_THRESHOLD = 0.4`. `PostgresTimelineRepository.read` applies the filter whenever `selection.query_embedding is not None`.

- [ ] **Step 1: Write failing tests.** Seed with `seed_owners` from `test_timeline.py`. Use hand-made unit vectors so cosine similarity is exact. With query `e0` (1 at index 0):
  - a movie at `e0` has similarity 1.0
  - a movie at `0.4·e0 + √0.84·e1` has similarity 0.4, so it's included
  - a movie at `0.39·e0 + √(1-0.39²)·e1` is excluded
  - a movie at `e1` is excluded
  - a movie with a null embedding is excluded

  Tests:
  - `test_filter_includes_threshold_and_excludes_below_and_unembedded`
  - `test_filtered_results_keep_date_order_and_start_at_today`, with past and future matches: the initial page holds only the past ones and has a `future_boundary` newer cursor.
  - `test_filtered_paging_older_newer_future_boundary_and_anchored`, with limit 1 over 3 matches interleaved with non-matches: every page holds only matches, and the edges are correct.
  - `test_opposite_probes_ignore_non_matching_movies`: a non-matching future movie alone gives `newer_cursor is None`.
  - `test_unfiltered_statements_unchanged`: snapshot-compare the five unfiltered SQL strings with their pre-change text, or assert that `_STATEMENTS` for no query has no `<=>`.
  - `test_other_guests_matches_never_leak`.
- [ ] **Step 2: Run** `make test-integration`. Expected: FAIL.
- [ ] **Step 3: Implement.** Build a second statement map, `_SEARCH_STATEMENTS`, from `_statement(mode, filtered=True)`, adding the global-constraint predicate to `_ELIGIBLE`. Bind `query_embedding` with `bindparam("query_embedding", type_=Vector(EMBEDDING_DIMENSIONS))` so pgvector serializes it, with no psycopg adapter registration.
- [ ] **Step 4: Run** `make test-integration`. Expected: PASS, including the existing `test_timeline.py`.
- [ ] **Step 5: Commit** `feat(db): filter timeline by overview similarity`

### Task 7: Overview embedding worker and hydrator trigger

**Files:**
- Create: `backend/src/lumiere/application/ports/overview_embeddings.py`, `backend/src/lumiere/application/overview_embedding_worker.py`
- Modify: `backend/src/lumiere/application/filmography_hydrator.py`
- Test: `backend/tests/unit/application/test_overview_embedding_worker.py`, `backend/tests/unit/application/test_filmography_hydrator.py`

**Interfaces:**
- Consumes: `TextEmbedder`, `Embedding` (Task 2).
- Produces, in `ports/overview_embeddings.py`:
  ```python
  MAX_OVERVIEWS_PER_PASS = 2048
  MAX_OVERVIEW_CHARACTERS_PER_PASS = 600_000
  @dataclass(frozen=True)
  class PendingOverview:
      movie_id: int
      overview: str
  class OverviewEmbeddingRepository(Protocol):
      async def pending(self, limit: int, character_budget: int) -> list[PendingOverview]: ...
      async def store(self, embeddings: Sequence[tuple[int, Embedding]]) -> int: ...  # rows written
  class OverviewEmbeddingUnitOfWork(Protocol):  # same shape as TimelineUnitOfWork, attribute `overviews`
  OverviewEmbeddingUnitOfWorkFactory = Callable[[], OverviewEmbeddingUnitOfWork]
  @dataclass(frozen=True)
  class EmbeddingPassEvent:
      outcome: Literal["succeeded", "empty", "failed"]
      pending: int
      embedded: int
      duration_ms: int
  ```
- Produces:
  - `OverviewEmbeddingWorker(factory, embedder: TextEmbedder, *, embed_timeout: float = 30, transaction_timeout: float = 5, report: Callable[[EmbeddingPassEvent], None] | None = None)`, with `request() -> None`, `start() -> None` and `async close() -> None`.
  - `FilmographyHydrator(..., on_finished: Callable[[], None] | None = None)`.

- [ ] **Step 1: Write failing tests** with fake units of work and an embedder gated by `asyncio.Event`:
  - `test_request_before_start_runs_one_pass` (Review Focus 5)
  - `test_trigger_during_pass_runs_exactly_one_more_pass`: three requests during a blocked pass give two passes in total.
  - `test_pass_reads_then_embeds_once_then_writes_in_separate_transactions`: one `embed_documents` call with every overview in order, the read unit of work exits before embedding starts, and the write unit of work commits once.
  - `test_pending_is_called_with_2048_and_600000`
  - `test_empty_pending_skips_embedder_and_write`
  - `test_failure_in_any_step_ends_pass_and_loop_survives`: covers the read, embed (including a timeout) and write steps. The next `request()` runs a new pass, and no retry happens without a request.
  - `test_full_pass_does_not_self_trigger`
  - `test_close_cancels_pass_and_later_request_is_noop` (Review Focus 5)
  - `test_report_errors_do_not_break_loop`

  In `test_filmography_hydrator.py`:
  - `test_on_finished_called_after_success_failure_and_cancellation`
  - `test_on_finished_error_does_not_break_queue`
- [ ] **Step 2: Run** `uv --directory backend run pytest tests/unit/application -q`. Expected: FAIL.
- [ ] **Step 3: Implement.** The loop is `await event.wait(); event.clear(); await self._pass()`, inside `try/except Exception` with reporting. `request()` sets the event even before `start()`, and is a no-op once closing. Call `on_finished` in `_work`'s `finally`, after `_emit`, guarded like `_emit`.
- [ ] **Step 4: Run** the same command. Expected: PASS.
- [ ] **Step 5: Commit** `feat(api): add overview embedding worker triggered by hydration`

### Task 8: Overview embedding persistence, pool and container wiring

**Files:**
- Create: `backend/src/lumiere/adapters/outbound/persistence/overview_embedding_repository.py`, `.../overview_embedding_unit_of_work.py`
- Modify: `backend/src/lumiere/bootstrap.py`, `backend/src/lumiere/observability.py` (`record_embedding_pass`)
- Test: `backend/tests/integration/persistence/test_overview_embeddings.py`, `backend/tests/unit/test_embedding_worker_lifecycle.py`, `backend/tests/unit/test_observability.py`

**Interfaces:**
- Consumes: the Task 7 ports and worker, the Task 5 `text_embedder`, and `FilmographyHydrator(on_finished=…)`.
- Produces: `PostgresOverviewEmbeddingUnitOfWork(sessions)`, which exposes `overviews: PostgresOverviewEmbeddingRepository`. `AppContainer` gains `embedding_worker`, and `startup()` calls `embedding_worker.start()` and then `embedding_worker.request()`.

- [ ] **Step 1: Write failing tests.**
  - Integration:
    - `test_pending_selects_only_timeline_eligible_unembedded_movies`: included means followed credit, release date, non-blank overview and null embedding. Excluded: unfollowed person, null `release_date`, null, `""` or `"  \n"` overview, and already embedded. Movies are de-duplicated when several followed people share a movie, and ordered by id.
    - `test_pending_respects_limit_and_character_budget`: the first row is included even when it's longer than the budget, and the result stops before the budget is exceeded.
    - `test_store_never_replaces_existing_embedding`: returns the count actually written.
    - `test_store_writes_all_rows_in_one_commit`
  - Unit lifecycle:
    - `test_startup_triggers_one_pass`
    - `test_hydration_completion_requests_pass`
    - `test_worker_pool_is_single_connection`: the `"embeddings_worker"` pool engine has `pool.size() == 1` and overflow 0.
    - `test_close_stops_worker_before_pools_dispose`
  - Observability: `embeddings.pass` span attributes are `outcome`, `pending`, `embedded` and `duration_ms` only.
- [ ] **Step 2: Run** `make test-integration` and `uv --directory backend run pytest tests/unit -q`. Expected: FAIL.
- [ ] **Step 3: Implement.** `pending` uses the spec's SQL, plus a running-total window over `length(overview)` in `id` order. Keep rows where `running_total - length(overview) < :budget`, which always keeps the first row and stops before the budget is exceeded, with `LIMIT :limit`. `store` does one `UPDATE movies SET embedding = v.embedding FROM (VALUES …) … WHERE movies.id = v.id AND movies.embedding IS NULL`, or uses `executemany`, typed with `Vector`. Register the pool via `pools.register("embeddings_worker", database_url, pool_size=1, max_overflow=0)` and instrument it. Close `embedding_worker` together with the other writers.
- [ ] **Step 4: Run** `make test`, `make test-integration` and `make lint`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(api): persist overview embeddings on a dedicated worker pool`

### Task 9: OpenAPI regeneration and frontend API client `q`

**Files:**
- Modify: `openapi.json` and `frontend/src/adapters/outbound/api/generated/*` (`make generate`), `frontend/src/domain/timeline.ts`, `frontend/src/adapters/outbound/api/timeline-repository.ts`
- Test: `frontend/src/adapters/outbound/api/timeline-repository.test.ts`

**Interfaces:**
- Produces: each `TimelineQuery` mode gains `q?: string`. The repository sets `q` only when it's defined.

- [ ] **Step 1: Write failing tests.**
  - `sends_q_with_initial_page_and_anchor_modes`
  - `omits_q_when_undefined`
  - `encodes_url_special_and_non_ascii_q` (Review Focus 1): `"città & #1 + 100% 🎬"` round-trips via `new URL(url, base).searchParams.get('q')`.
- [ ] **Step 2: Run** `npm --prefix frontend test -- timeline-repository`. Expected: FAIL.
- [ ] **Step 3: Implement.** Run `make generate` and confirm the `ListTimelineData` query includes `q`.
- [ ] **Step 4: Run** `npm --prefix frontend test -- timeline-repository && npm --prefix frontend run typecheck`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(web): send timeline search query to the API`

### Task 10: `TimelineStore` search state

**Files:**
- Modify: `frontend/src/application/timeline-store.ts`
- Test: `frontend/src/application/timeline-store.test.ts`

**Interfaces:**
- Consumes: `TimelineQuery.q` (Task 9).
- Produces:
  - `TimelineViewState` gains `draft: string`, `activeQuery: string | null` and `searching: boolean`, with initial values `''`, `null` and `false`.
  - `TimelineStore` gains `setDraft(value: string): void`, `submit(): Promise<void>` and `clear(): Promise<void>`.
  - `restoration` with `anchor: null` and a new revision means "scroll to the top", and is set after a search or clear page lands.

- [ ] **Step 1: Write failing tests**, using `harness`/`ready` and `DeferredTimeline`:
  - `submit_cancels_reads_and_loads_initial_with_trimmed_q_ignoring_anchor`: the call is `{ mode: 'initial', q: 'alien' }`, `searching` is true while pending, and the old rows stay visible.
  - `search_result_replaces_rows_and_scrolls_to_top`: the new restoration revision has `anchor: null`.
  - `failed_or_empty_search_blanks_rows_and_cursors`
  - `paging_and_tab_return_carry_active_query`: `load('older')` gives `{ mode: 'page', …, q: 'alien' }`, and leave/enter gives `{ mode: 'anchor', …, q: 'alien' }`.
  - `editing_without_submit_keeps_results`
  - `empty_draft_or_clear_drops_query_and_loads_unfiltered_without_spinner`: `searching` stays false and the request has no `q`.
  - `failed_clear_back_load_blanks_rows`
  - `failed_tab_return_or_paging_with_query_keeps_rows`
  - `whitespace_only_submit_is_clear`
  - `resubmitting_same_query_reruns_but_duplicate_while_loading_is_ignored`
  - `late_earlier_search_response_is_ignored` (Review Focus 2): submit "a", submit "b", resolve "b", then resolve "a". The rows are b's and `searching` is false.
  - `clear_while_search_loading_ignores_late_response` (Review Focus 3)
  - `guest_reset_clears_draft_and_query`
- [ ] **Step 2: Run** `npm --prefix frontend test -- timeline-store`. Expected: FAIL.
- [ ] **Step 3: Implement.** Thread `activeQuery` (as `q`, omitted when null) through `refresh` and `load`. `submit` and `clear` both use the existing `cancelReads` and `refresh(null, …)` path, with a "reset to top" flag that decides the post-load restoration and whether a failure blanks the rows. A failed search or clear-back load clears `pages`, `items` and both cursors.
- [ ] **Step 4: Run** `npm --prefix frontend test && npm --prefix frontend run typecheck && npm --prefix frontend run lint`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(web): add search state to the timeline store`

### Task 11: Timeline search field

**Files:**
- Create: `frontend/src/adapters/inbound/ui/TimelineSearchField.tsx`
- Modify: `frontend/src/adapters/inbound/ui/TimelineScreen.tsx`, and `TimelineList.tsx` only if the top-restoration (`anchor: null`) case needs handling there
- Test: `frontend/src/adapters/inbound/ui/TimelineScreen.test.tsx`

**Interfaces:**
- Consumes: `state.draft`, `state.searching`, `store.setDraft`, `store.submit` and `store.clear` (Task 10).
- Produces: `TimelineSearchField({ draft, searching, onChange, onSubmit, onClear })`.

- [ ] **Step 1: Write failing tests.**
  - `renders_field_with_placeholder_and_labels`
  - `enter_and_button_submit_but_ime_composition_does_not`
  - `button_shows_spinner_and_is_disabled_only_while_searching`
  - `clear_button_visible_only_with_text_and_clears_and_refocuses`
  - `typing_does_not_request`
  - `results_scroll_list_to_top`: the list's scroll offset is 0 after a search page lands.
- [ ] **Step 2: Run** `npm --prefix frontend test -- TimelineScreen`. Expected: FAIL.
- [ ] **Step 3: Implement.**
  - Copy the Search tab's field, button, spinner and `onSubmitEditing` IME guard from `SearchMoviesScreen.tsx`.
  - Put the clear × inside the field, before the search button.
  - Place it at the top right above the list, per the wireframe, using the existing theme colors.
  - Use `maxLength={500}`, `returnKeyType="search"` and `blurOnSubmit={false}`.
- [ ] **Step 4: Run** `make test && make lint`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(web): add storyline search field to the timeline`

### Task 12: End-to-end coverage and docs

**Files:**
- Modify: `e2e/support/tmdb-server.ts` (handle `POST /v1/embeddings`), `e2e/support/timeline.ts` (helper to script vectors)
- Create: `e2e/tests/timeline-search.spec.ts`
- Modify: `docs/architecture/timeline.md`, `README.md` (search, worker, v2 cursors, pgvector image, `make migrate` before deploy)

**Interfaces:**
- Produces:
  - Fixture route: `POST /v1/embeddings` returns `{ object: 'list', data: [{ object: 'embedding', index, embedding: number[1536] }], model, usage }`.
  - Each vector comes from a control map from input text to a one-hot axis. Unknown text gets a fixed orthogonal axis.
  - Counters: `embeddingsTotal` and `embeddingsLastInputCount`.

- [ ] **Step 1: Write failing specs.**
  - `search_filters_timeline_and_scrolls_to_top`: follow a person, wait until the worker has embedded (poll `?q=` until rows appear), search, and see only the matching rows.
  - `search_pages_with_query_without_reembedding`: the embeddings counter grows by 0 while paging.
  - `clear_by_button_and_by_emptying_restores_unfiltered`
  - `search_survives_tab_switch_and_not_reload`
  - `failed_embedding_shows_blank_timeline`: the fixture returns a 500 for the query.
- [ ] **Step 2: Run** `make test-e2e`. Expected: FAIL.
- [ ] **Step 3: Implement** the fixture route and helper, then update the docs.
- [ ] **Step 4: Run** `make test-e2e`. Expected: PASS, with the existing e2e suites still green.
- [ ] **Step 5: Commit** `test(e2e): cover timeline semantic search`
