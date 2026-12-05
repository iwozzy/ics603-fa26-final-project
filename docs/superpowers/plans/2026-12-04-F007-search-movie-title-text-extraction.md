# F007 Movie Title Text Extraction Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Movies query longer than 30 code points is treated as a pasted note: a Pydantic AI agent extracts movie titles and up to 20 come back as title-only rows with the poster placeholder and no actions.

**Architecture:** A domain rule `is_note_query` lets the movies router choose between the unchanged `SearchMovies` (TMDB, 7 results, persisted) and a new `SearchMovieNote` use case (`llm_provider` budget, `MovieTitleExtractor` port, first 20, never persisted). A Pydantic AI adapter implements the port over an OpenAI-compatible Chat Completions gateway. The frontend mirrors the rule to pick a 40 s deadline and renders identity-less rows without actions.

**Tech Stack:** Python 3.13, FastAPI, Pydantic AI 2.77 (`pydantic-ai-slim[openai]`), pytest; Expo/React Native Web, TypeScript, Zod, Jest; Playwright.

**Spec:** `docs/superpowers/specs/2026-12-04-F007-search-movie-title-text-extraction-design.md`

## Global Constraints

- Note threshold: trimmed query **longer than 30** Unicode code points (`len(q) > 30` in Python, `Array.from(q).length > 30` in TS).
- Movie query max: **2,000** code points (both movie flows). People search stays at **200**.
- Note results: first **20** titles after cleanup. Typed movie search still returns at most **7**.
- Agent: `OpenAIChatModel` via `OpenAIProvider(openai_client=AsyncOpenAI(base_url=…, api_key=…, max_retries=0))`, `output_type=PromptedOutput(list[str])`, `retries=0`, `model_settings=ModelSettings(request_timeout=30)`, `OpenAIModelProfile(supports_json_object_output=False, supports_json_schema_output=False)`.
- Agent instructions, verbatim:
  ```
  Extract only movie titles from the supplied note.
  Remove commentary and use conventional title spelling. Return one title per
  movie, in first-occurrence order. Do not use catalog lookups or external tools.
  ```
- Settings: `LUMIERE_AI_LLM_MODEL` (must be `openai-chat:<model-id>`), `LUMIERE_AI_GATEWAY_BASE_URL`, `LUMIERE_AI_GATEWAY_API_KEY` (secret), and `LUMIERE_{GLOBAL,SESSION,IP}_LLM_PROVIDER_{DAILY,TOTAL}` (required positive ints).
- Counter features: typed search, People and hydration charge `people_provider`; note search charges `llm_provider`. Both pass the shared per-minute `people_request` limit.
- Deadlines: backend outer HTTP deadline **35 s** for note searches, **7 s** otherwise; frontend **40 s** for note queries, **8 s** otherwise.
- Never enqueue note results to `MoviesWriter`. Never call `logfire.instrument_pydantic_ai()` in the app; spans carry only allowlisted attributes.
- `lumiere.domain` / `lumiere.application` must not import `pydantic_ai` or `openai`. The app must not import `evals`.
- No live LLM or TMDB in any test.

## Review Focus

- A 2,000-code-point note full of multi-byte characters (≈24 KB percent-encoded) must return the normal 200 through real uvicorn and Caddy, not uvicorn's plain-text 400. Covered: Task 9 e2e.
- Threshold boundaries with multi-byte characters (30 vs 31 code points where UTF-16 length differs) must route identically on frontend and backend. Covered: Tasks 1 and 7.
- Model output with blank, whitespace-only or `﻿`-only titles must not turn a success into a 500 (the response schema rejects such titles). Covered: Task 1.
- Exhausting the `llm_provider` budget must not block typed search, and exhausting `people_provider` must not block note search. Covered: Task 2.
- A malformed model reply, gateway error or `request_timeout` must yield an empty `500` with `no-store`, keep the charge, and enqueue nothing. Covered: Tasks 4 and 5.

---

### Task 1: Movie query policy and note result types (backend domain)

**Files:**
- Modify: `backend/src/lumiere/domain/search.py`
- Create: `backend/src/lumiere/domain/movie_note.py`
- Test: `backend/tests/unit/domain/test_movie_note.py`

**Interfaces:**
- Produces:
  - `domain/search.py`: `MAX_MOVIE_QUERY_LENGTH = 2000`, `NOTE_QUERY_THRESHOLD = 30`, `normalize_movie_query(raw_query: str) -> str` (trim; 1..2000 code points else `SearchFailed("invalid_query")`), `is_note_query(query: str) -> bool` (`len(query) > 30`). `normalize_query` unchanged (200).
  - `domain/movie_note.py`: `MAX_NOTE_TITLES = 20`; frozen dataclasses `ExtractedMovieTitle(title: str)` and `SearchMovieNoteResult(query: str, titles: tuple[ExtractedMovieTitle, ...])`; `clean_extracted_titles(raw: Iterable[str]) -> tuple[ExtractedMovieTitle, ...]`: strip each, drop any without a character matching `[^\s﻿]`, keep duplicates and order, return the first 20.

- [ ] **Step 1: Write the failing tests**

```python
def test_movie_query_limit_is_2000_code_points():
    assert normalize_movie_query("  " + "é" * 2000 + " ") == "é" * 2000
    with pytest.raises(SearchFailed): normalize_movie_query("é" * 2001)
    with pytest.raises(SearchFailed): normalize_movie_query("   ")

def test_people_query_limit_unchanged():
    with pytest.raises(SearchFailed): normalize_query("a" * 201)

@pytest.mark.parametrize(("query", "expected"), [
    ("a" * 30, False), ("a" * 31, True), ("🎬" * 30, False), ("🎬" * 31, True)])
def test_is_note_query_counts_code_points(query, expected):
    assert is_note_query(query) is expected

def test_clean_extracted_titles():
    raw = [" The Truman Show ", "", "   ", "﻿", "Whiplash", "Whiplash"] + [f"T{i}" for i in range(30)]
    titles = clean_extracted_titles(raw)
    assert [t.title for t in titles[:3]] == ["The Truman Show", "Whiplash", "Whiplash"]
    assert len(titles) == 20
```

- [ ] **Step 2: Run to verify failure**

Run: `uv --directory backend run pytest tests/unit/domain/test_movie_note.py -q`
Expected: FAIL (ImportError).

- [ ] **Step 3: Implement the interfaces above.**

- [ ] **Step 4: Run to verify pass**

Run: `uv --directory backend run pytest tests/unit/domain/test_movie_note.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/src/lumiere/domain/search.py backend/src/lumiere/domain/movie_note.py backend/tests/unit/domain/test_movie_note.py
git commit -m "feat(domain): add movie note query policy and extracted title types"
```

---

### Task 2: `llm_provider` budgets in usage admission

**Files:**
- Modify: `backend/src/lumiere/domain/access.py` (`UsagePolicy`, budget names)
- Modify: `backend/src/lumiere/config.py` (six cap fields)
- Modify: `backend/src/lumiere/application/use_cases/usage_admission.py` (`admission_limits`, `admit_and_charge`)
- Modify: `backend/src/lumiere/application/ports/usage.py` (`UsageAdmission.admit_and_charge`)
- Modify: `backend/src/lumiere/adapters/outbound/persistence/repositories.py` (`load_counts`, `flush_charges`)
- Modify: `backend/tests/fakes/search.py`, `backend/tests/fakes/hydration.py` (fake `admit_and_charge` signature)
- Modify: every test constructing `UsagePolicy` (find with `grep -rn "UsagePolicy(" backend/tests`) and `backend/tests/unit/test_config.py` env setup
- Modify: `.env.example`, `compose.yaml`, `compose.test.yaml`
- Test: `backend/tests/unit/application/test_memory_accounting.py`, `backend/tests/unit/test_config.py`, `backend/tests/integration/persistence/test_async_usage.py`

**Interfaces:**
- Produces:
  - `domain/access.py`: `ProviderBudget = Literal["people_provider", "llm_provider"]`; `PROVIDER_BUDGETS: tuple[ProviderBudget, ...] = ("people_provider", "llm_provider")`. `UsagePolicy` gains six fields **appended after** `ip_provider_total`, in this order: `global_llm_provider_daily, session_llm_provider_daily, ip_llm_provider_daily, global_llm_provider_total, session_llm_provider_total, ip_llm_provider_total` (all required positive ints; existing `__post_init__` validation applies).
  - `admission_limits(context, now, policy, budget: ProviderBudget = "people_provider") -> dict[CounterKey, int]`: daily/total keys use `feature=budget` and caps `getattr(policy, f"{policy_scope}_{'provider' if budget == 'people_provider' else 'llm_provider'}_{daily|total}")`; the per-minute `people_request` keys are unchanged.
  - `UsageAdmissionService.admit_and_charge(context, now, *, budget: ProviderBudget = "people_provider") -> None`; the persistent-key filter becomes `key.feature in PROVIDER_BUDGETS`. Port signature matches.
  - `PostgresUsageRepository.load_counts` selects `feature IN PROVIDER_BUDGETS`; `flush_charges` rejects any key whose feature is not in `PROVIDER_BUDGETS`. No migration (`lumiere_flush_charges` is feature-agnostic).
  - `FakeAdmission` records `budgets: list[str]` alongside `admissions`.

- [ ] **Step 1: Write the failing tests**

In `test_memory_accounting.py`:
```python
async def test_llm_budget_charges_llm_provider_keys_only(): ...
    # admit_and_charge(ctx, now, budget="llm_provider"); assert the enqueued keys all have feature "llm_provider",
    # windows {"2026-11-15", "total"}, scopes {"global","guest","ip"}.

async def test_llm_and_people_budgets_are_independent(): ...
    # policy with global_llm_provider_total=1 and people caps 100:
    # first llm admission ok, second llm raises SearchFailed("quota"),
    # a people_provider admission still succeeds; and symmetrically with global_provider_total=1.

async def test_llm_admission_shares_minute_limit(): ...
    # policy with session_requests_per_minute=1: a people admission then an llm admission in the same minute -> second raises quota.
```
In `test_config.py`: `test_llm_provider_caps_are_required_and_mapped` sets the six `LUMIERE_*_LLM_PROVIDER_*` vars and asserts `Settings().usage_policy().global_llm_provider_daily == <value>`; deleting `LUMIERE_IP_LLM_PROVIDER_TOTAL` raises `ValidationError`.
In `test_async_usage.py` (integration): `test_llm_provider_charges_flush_and_reload` flushes a `llm_provider` delta and asserts `load_counts(day)` returns it.

- [ ] **Step 2: Run to verify failure**

Run: `uv --directory backend run pytest tests/unit/application/test_memory_accounting.py tests/unit/test_config.py -q`
Expected: FAIL (unexpected keyword `budget` / missing settings).

- [ ] **Step 3: Implement the interfaces; add the six caps to `Settings`; extend every positional `UsagePolicy(...)` in tests with six more `100`s (`UsagePolicy(*(100 for _ in range(10)))` → `range(16)`); add the six vars to `test_config.py`'s required env list, `.env.example` (`<positive-integer>`), `compose.yaml` (`${…:?required cap}`) and `compose.test.yaml` (`10000`, except `LUMIERE_SESSION_LLM_PROVIDER_TOTAL: 1000`).**

- [ ] **Step 4: Run to verify pass**

Run: `make test` then `make test-integration`
Expected: all PASS.

- [ ] **Step 5: Commit**

```bash
git add -A backend .env.example compose.yaml compose.test.yaml
git commit -m "feat(usage): add independent llm_provider daily and total budgets"
```

---

### Task 3: Pydantic AI movie title extractor adapter

**Files:**
- Modify: `backend/pyproject.toml` (move `pydantic-ai-slim[openai]>=2.77.0` from `evals` to `dependencies`; add `"pydantic_ai", "openai"` to the "Framework-free core" `forbidden_modules`), then `uv --directory backend lock`
- Modify: `backend/src/lumiere/config.py` (AI settings)
- Create: `backend/src/lumiere/application/ports/extraction.py`
- Create: `backend/src/lumiere/adapters/outbound/clients/llm_titles/__init__.py`, `.../llm_titles/extractor.py`
- Modify: `.env.example`, `compose.yaml` (AI settings)
- Test: `backend/tests/integration/clients/test_llm_titles.py`, `backend/tests/unit/test_config.py`, `backend/tests/unit/test_architecture_contracts.py`

**Interfaces:**
- Produces:
  - `ports/extraction.py`: `class MovieTitleExtractor(Protocol): async def extract_titles(self, note: str) -> tuple[str, ...]: ...`
  - `Settings`: `ai_llm_model: str`, `ai_gateway_base_url: str`, `ai_gateway_api_key: SecretStr`. Validator: `ai_llm_model` must be `openai-chat:` followed by a non-blank id; `ai_gateway_api_key` joins the existing non-empty validator.
  - `extractor.py`: `EXTRACTION_INSTRUCTIONS: str` (verbatim from Global Constraints, trailing newline as in `evals/movie_title_text_extraction.py`); `build_title_agent(model: str, client: AsyncOpenAI) -> Agent[None, list[str]]` (raises `ValueError` unless `openai-chat:<id>`); `class PydanticAIMovieTitleExtractor` with `__init__(self, agent: Agent[None, list[str]], client: AsyncOpenAI)`, `async def extract_titles(self, note: str) -> tuple[str, ...]` (returns `tuple((await agent.run(note)).output)`; exceptions propagate), `async def aclose(self) -> None` (closes the client); `build_movie_title_extractor(model: str, base_url: str, api_key: str, *, http_client: httpx.AsyncClient | None = None) -> PydanticAIMovieTitleExtractor`.

- [ ] **Step 1: Write the failing tests**

```python
async def test_agent_uses_instructions_settings_and_prompted_list():
    agent = build_title_agent("openai-chat:gpt-4.1-nano", AsyncOpenAI(api_key="synthetic", base_url="http://gw.test/v1"))
    def reply(messages, info):
        assert info.instructions.startswith(EXTRACTION_INSTRUCTIONS.strip())
        assert info.model_settings["request_timeout"] == 30
        return ModelResponse(parts=[TextPart('{"response": ["The Truman Show", "Whiplash"]}')])
    with agent.override(model=FunctionModel(reply)):
        assert (await agent.run("note")).output == ["The Truman Show", "Whiplash"]

@pytest.mark.parametrize("model", ["openai:gpt-4.1-nano", "openai-chat:", "gpt-4.1-nano"])
def test_agent_rejects_non_chat_models(model): 
    with pytest.raises(ValueError): build_title_agent(model, AsyncOpenAI(api_key="x", base_url="http://gw.test/v1"))

async def test_extractor_posts_to_gateway():
    # httpx.MockTransport handler asserts: request.url == "http://gw.test/v1/chat/completions",
    # request.headers["authorization"] == "Bearer synthetic-key", json body["model"] == "gpt-4.1-nano",
    # no "response_format" in body; responds with a chat.completion whose message content is
    # '{"response": ["The Truman Show", "Whiplash", "Parasite"]}'.
    extractor = build_movie_title_extractor("openai-chat:gpt-4.1-nano", "http://gw.test/v1", "synthetic-key", http_client=httpx.AsyncClient(transport=transport))
    assert await extractor.extract_titles("> movies ive seen - the truman show …") == ("The Truman Show", "Whiplash", "Parasite")
    await extractor.aclose()

async def test_extractor_propagates_malformed_output():
    # content "not json" -> extract_titles raises (any Exception subclass)
```
`test_config.py`: `test_ai_settings_required_and_validated` (missing `LUMIERE_AI_GATEWAY_API_KEY` → `ValidationError`; `LUMIERE_AI_LLM_MODEL=openai:gpt-4.1-nano` → `ValidationError`; valid values parse). Add the three AI vars to the test's required env.
`test_architecture_contracts.py`: add `("application", "import pydantic_ai")` to the forbidden-edge parametrization.

- [ ] **Step 2: Run to verify failure**

Run: `uv --directory backend run pytest tests/integration/clients/test_llm_titles.py tests/unit/test_config.py tests/unit/test_architecture_contracts.py -q`
Expected: FAIL (module not found / missing settings / linter passes the probe).

- [ ] **Step 3: Implement; add `LUMIERE_AI_LLM_MODEL=openai-chat:gpt-4.1-nano`, `LUMIERE_AI_GATEWAY_BASE_URL=<openai-compatible-base-url>`, `LUMIERE_AI_GATEWAY_API_KEY=<operator-supplied>` to `.env.example` and required `${…:?…}` entries to `compose.yaml`.**

- [ ] **Step 4: Run to verify pass**

Run: `make test && make lint`
Expected: PASS; `lint-imports` reports contracts kept.

- [ ] **Step 5: Commit**

```bash
git add -A backend .env.example compose.yaml
git commit -m "feat(llm): add Pydantic AI movie title extractor adapter"
```

---

### Task 4: `SearchMovieNote` use case

**Files:**
- Create: `backend/src/lumiere/application/use_cases/search_movie_note.py`
- Modify: `backend/src/lumiere/application/ports/search.py`
- Create: `backend/tests/fakes/movie_note.py`
- Test: `backend/tests/unit/application/test_search_movie_note.py`

**Interfaces:**
- Consumes: `MovieTitleExtractor` (Task 3), `UsageAdmission.admit_and_charge(..., budget="llm_provider")` (Task 2), `normalize_movie_query`, `clean_extracted_titles`, `SearchMovieNoteResult` (Task 1).
- Produces:
  - `ports/search.py`: `class MovieNoteSearch(Protocol): async def execute(self, raw_query: str, context: GuestContext) -> SearchMovieNoteResult: ...`
  - `SearchMovieNote(extractor: MovieTitleExtractor, admission: UsageAdmission, clock: Clock)` with `async def execute(self, raw_query: str, context: GuestContext) -> SearchMovieNoteResult`: normalize, admit and charge `llm_provider` once, extract; any non-cancellation exception → `SearchFailed("provider") from None`; return `SearchMovieNoteResult(query, clean_extracted_titles(raw))`.
  - `tests/fakes/movie_note.py`: `FakeTitleExtractor(titles: tuple[str, ...] = (), error: BaseException | None = None)` recording `notes: list[str]`.

- [ ] **Step 1: Write the failing tests**

```python
async def test_note_search_charges_llm_budget_and_truncates():
    extractor = FakeTitleExtractor(tuple(f"T{i}" for i in range(25)))
    admission = FakeAdmission()
    result = await SearchMovieNote(extractor, admission, FakeClock()).execute("  " + NOTE + " ", CONTEXT)
    assert result.query == NOTE and len(result.titles) == 20
    assert admission.budgets == ["llm_provider"] and extractor.notes == [NOTE]

@pytest.mark.parametrize("error", [RuntimeError("x"), TimeoutError()])
async def test_extractor_failure_is_sanitized_and_charge_kept(error):
    # raises SearchFailed with category "provider"; admission.admissions == 1

async def test_cancellation_propagates():
    # extractor raising asyncio.CancelledError -> CancelledError, not SearchFailed

async def test_quota_rejection_skips_extraction():
    # FakeAdmission(error=SearchFailed("quota")) -> SearchFailed("quota"), extractor.notes == []
```

- [ ] **Step 2: Run to verify failure**

Run: `uv --directory backend run pytest tests/unit/application/test_search_movie_note.py -q`
Expected: FAIL (ImportError).

- [ ] **Step 3: Implement.**

- [ ] **Step 4: Run to verify pass**

Run: `uv --directory backend run pytest tests/unit/application/test_search_movie_note.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/src/lumiere/application backend/tests/fakes/movie_note.py backend/tests/unit/application/test_search_movie_note.py
git commit -m "feat(search): add movie note search use case"
```

---

### Task 5: Router dispatch, loosened contract, wiring and telemetry

**Files:**
- Modify: `backend/src/lumiere/adapters/inbound/http/routers/v1/movies.py`
- Modify: `backend/src/lumiere/adapters/inbound/http/schemas/movies.py`
- Modify: `backend/src/lumiere/adapters/inbound/http/deps.py`
- Modify: `backend/src/lumiere/application/use_cases/search_movies.py` (use `normalize_movie_query`)
- Modify: `backend/src/lumiere/bootstrap.py` (build extractor, `SearchMovieNote`, close extractor)
- Modify: `backend/src/lumiere/observability.py` (`ObservedMovieNoteSearch`)
- Modify: `backend/tests/api/conftest.py`, `backend/tests/unit/test_observability.py`, `backend/tests/unit/test_{accounting,filmography,people}_lifecycle.py` (new `HttpServices` field)
- Regenerate: `openapi.json`, frontend generated client (`make generate`)
- Test: `backend/tests/api/test_movie_note.py`, `backend/tests/api/test_openapi.py`, `backend/tests/unit/test_observability.py`

**Interfaces:**
- Consumes: `SearchMovieNote`, `MovieNoteSearch`, `is_note_query`, `normalize_movie_query`, `build_movie_title_extractor`, `Settings.ai_*`.
- Produces:
  - `HttpServices.search_movie_note: MovieNoteSearch = field(kw_only=True)`.
  - `schemas/movies.py`: `MovieSearchCandidateResponse.provider: CatalogProvider | None`, `provider_id: Annotated[int, Field(strict=True, gt=0, le=MAX_PROVIDER_ID)] | None`; `SearchMoviesResponse.query` `max_length=2000`, `movies` `max_length=20`; `note_response(result: SearchMovieNoteResult) -> SearchMoviesResponse` (every field but `title` is `None`).
  - Router: `normalize_movie_query`, resolve guest, then `is_note_query` → `note_response(await services.search_movie_note.execute(...))`, else `await services.search_movies.execute(...)`. Same `Cache-Control` on success.
  - `AppContainer` gains `title_extractor: PydanticAIMovieTitleExtractor`; `_close_resources` awaits `title_extractor.aclose()` alongside `client.aclose()`, collecting errors the same way.
  - `ObservedMovieNoteSearch(inner: MovieNoteSearch)` with span `"movies.search_note"`, attributes `selected_count=len(result.titles)`, `quota_outcome`, `failure_category`, mirroring `ObservedMoviesSearch`; wired in `observe_services`.

- [ ] **Step 1: Write the failing tests** (`test_movie_note.py`, using the `api` fixture with `FakeTitleExtractor` exposed as `api.extractor`)

```python
NOTE = "> movies ive seen - the truman show - whiplash — sooo stressful - parasite"

async def test_note_query_returns_title_only_rows(api):
    api.extractor.titles = tuple(f"Title {i}" for i in range(25))
    await api.client.post("/api/v1/guest-session")
    response = await api.client.get("/api/v1/movies/search", params={"query": NOTE})
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, max-age=300"
    movies = response.json()["movies"]
    assert len(movies) == 20
    assert movies[0] == {"provider": None, "provider_id": None, "title": "Title 0",
                         "release_date": None, "poster_image_url": None, "overview": None}
    assert api.movies.queries == [] and api.movies_queue.batches == []

@pytest.mark.parametrize(("query", "note"), [("a" * 30, False), ("a" * 31, True)])
async def test_threshold_routes(api, query, note):
    # note -> api.extractor.notes == [query] and api.movies.queries == []; else the reverse

async def test_typed_search_still_returns_at_most_seven_and_persists(api):
    # api.movies.movies = 10 sample movies; "About Time" -> 7 movies, one queue batch

async def test_note_failure_is_empty_500(api):
    # api.extractor.error = RuntimeError(); status 500, body b"", cache-control "no-store", api.admission.admissions == 1

async def test_note_query_over_2000_code_points_is_rejected(api):
    # "é" * 2001 -> 500 no-store, extractor not called
```
`test_openapi.py`: `test_movie_search_contract_allows_identityless_rows` asserts `SearchMoviesResponse.movies.maxItems == 20`, `query.maxLength == 2000`, and `provider` / `provider_id` schemas include `"null"` in `anyOf`.
`test_observability.py`: `test_note_search_span_has_only_allowlisted_attributes` asserts the `movies.search_note` span has `selected_count` and no attribute containing note text.

- [ ] **Step 2: Run to verify failure**

Run: `uv --directory backend run pytest tests/api tests/unit/test_observability.py -q`
Expected: FAIL.

- [ ] **Step 3: Implement; extend the `Api` test dataclass in `tests/api/conftest.py` with `extractor: FakeTitleExtractor` and `movies_queue: FakeMoviesQueue` (hoist the queue currently created inline) and pass `search_movie_note=SearchMovieNote(extractor, admission, FakeClock())`; update the other `HttpServices(...)` constructions; build the extractor in `build_container` from `settings.ai_llm_model`, `settings.ai_gateway_base_url`, `settings.ai_gateway_api_key.get_secret_value()`.**

- [ ] **Step 4: Regenerate and verify**

Run: `make generate && make test && make lint`
Expected: PASS; `git diff openapi.json` shows only the movie search schema changes.

- [ ] **Step 5: Commit**

```bash
git add -A backend openapi.json frontend/src/adapters/outbound/api/generated
git commit -m "feat(api): route pasted notes to title extraction in movie search"
```

---

### Task 6: Note-search deadlines and request-head size

**Files:**
- Modify: `backend/src/lumiere/adapters/inbound/http/errors.py` (`FailureBoundary`)
- Modify: `backend/Dockerfile` (uvicorn `CMD`)
- Test: `backend/tests/api/test_movie_note.py`

**Interfaces:**
- Produces: `FailureBoundary(app, deadline: float = 7, note_search_deadline: float = 35)`; `_deadline_for(scope) -> float` returns `note_search_deadline` only when `scope["path"] == "/api/v1/movies/search"` and the first `query` value from `parse_qs(scope["query_string"].decode("ascii", "replace"))` passes `normalize_movie_query` and `is_note_query`; otherwise `deadline`.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize(("query", "status"), [("a" * 31, 200), ("a" * 30, 500)])
async def test_note_search_gets_longer_deadline(query, status):
    # slow ASGI app sleeping 0.1 s; FailureBoundary(slow, deadline=0.02, note_search_deadline=0.5);
    # GET /api/v1/movies/search?query=<query> -> status as parametrized

async def test_other_paths_keep_short_deadline():
    # same slow app, GET /api/v1/people/search?query=<31 chars> -> 500
```

- [ ] **Step 2: Run to verify failure**

Run: `uv --directory backend run pytest tests/api/test_movie_note.py -q -k deadline`
Expected: FAIL (unexpected keyword `note_search_deadline`).

- [ ] **Step 3: Implement; append `"--h11-max-incomplete-event-size", "65536"` to the Dockerfile `CMD`.**

- [ ] **Step 4: Run to verify pass**

Run: `make test`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/src/lumiere/adapters/inbound/http/errors.py backend/Dockerfile backend/tests/api/test_movie_note.py
git commit -m "feat(http): extend deadline and request-head limit for note searches"
```

---

### Task 7: Frontend query policy, types, mapper and deadline

**Files:**
- Modify: `frontend/src/domain/search.ts`, `frontend/src/domain/movie-search.ts`
- Modify: `frontend/src/adapters/outbound/api/transport.ts`, `movie-search-repository.ts`, `movie-search-mappers.ts`
- Modify: `frontend/src/application/use-cases/search-movies.ts`
- Test: `frontend/src/domain/movie-search.test.ts`, `frontend/src/adapters/outbound/api/movie-search-mappers.test.ts`, `movie-search-repository.test.ts`, `frontend/src/application/use-cases/search-movies.test.ts`

**Interfaces:**
- Produces:
  - `domain/search.ts`: `MAX_MOVIE_QUERY_LENGTH = 2000`, `normalizeMovieQuery(raw: string): string` (throws `InvalidQuery` outside 1..2000 code points), `isNoteQuery(query: string): boolean` (`Array.from(query).length > 30`). `normalizeQuery` unchanged.
  - `domain/movie-search.ts`: `interface ExtractedMovieTitle { readonly provider: null; readonly providerId: null; readonly title: string; readonly releaseDate: null; readonly posterImageUrl: null; readonly overview: null }`; `type MovieSearchItem = MovieSearchCandidate | ExtractedMovieTitle`; `isCatalogMovie(item: MovieSearchItem): item is MovieSearchCandidate`; `MovieSearchResult.movies: readonly MovieSearchItem[]`. `MovieSearchCandidate` unchanged.
  - `withDeadline(caller, operation, timeoutMs = 8000)`.
  - Repository passes `isNoteQuery(query) ? 40_000 : 8_000`. Mapper maps rows with `provider_id === null` or `provider === null` to `ExtractedMovieTitle`; query refine uses `normalizeMovieQuery`. Use case uses `normalizeMovieQuery`.

- [ ] **Step 1: Write the failing tests**

```ts
test('isNoteQuery counts code points', () => {
  expect(isNoteQuery('a'.repeat(30))).toBe(false); expect(isNoteQuery('a'.repeat(31))).toBe(true);
  expect(isNoteQuery('🎬'.repeat(30))).toBe(false); expect(isNoteQuery('🎬'.repeat(31))).toBe(true);
});
test('movie queries allow 2000 code points', () => {
  expect(normalizeMovieQuery('é'.repeat(2000))).toHaveLength(2000); expect(() => normalizeMovieQuery('é'.repeat(2001))).toThrow(InvalidQuery);
});
test('maps identity-less rows to extracted titles', () => {
  const result = mapMovieSearchResult({ query: NOTE, movies: [{ provider: null, provider_id: null, title: 'Whiplash', release_date: null, poster_image_url: null, overview: null }] });
  expect(result.movies[0]).toEqual({ provider: null, providerId: null, title: 'Whiplash', releaseDate: null, posterImageUrl: null, overview: null });
  expect(isCatalogMovie(result.movies[0])).toBe(false);
});
test('note queries get a forty second deadline', async () => {
  // fake timers: a pending note search is still pending at 39_999 ms and rejects with SearchFailed at 40_000 ms;
  // a 30-character query still rejects at 8_000 ms (existing test).
});
```

- [ ] **Step 2: Run to verify failure**

Run: `npm --prefix frontend test -- --runInBand src/domain src/adapters/outbound/api/movie-search src/application/use-cases/search-movies`
Expected: FAIL.

- [ ] **Step 3: Implement.**

- [ ] **Step 4: Run to verify pass**

Run: `npm --prefix frontend test -- --runInBand && npm --prefix frontend run typecheck`
Expected: tests PASS; typecheck reports errors only in UI files fixed by Task 8 (or none).

- [ ] **Step 5: Commit**

```bash
git add frontend/src/domain frontend/src/adapters/outbound/api frontend/src/application/use-cases
git commit -m "feat(web): route note queries to a forty second deadline and map extracted titles"
```

---

### Task 8: Extracted-title rows without actions

**Files:**
- Modify: `frontend/src/adapters/inbound/ui/MovieSearchResults.tsx`, `MovieSearchRow.tsx`, `useSearchMovies.ts`
- Test: `frontend/src/adapters/inbound/ui/MovieSearchResults.test.tsx`, `MovieSearchRow.test.tsx`, `useSearchMovies.test.tsx`

**Interfaces:**
- Consumes: `MovieSearchItem`, `isCatalogMovie`, `normalizeMovieQuery` (Task 7).
- Produces: `MovieSearchRow({ movie: MovieSearchItem, actionGroup? })`; `MovieSearchResults({ movies: readonly MovieSearchItem[], … })` whose `actionsFor` returns `[]` when `!isCatalogMovie(movie)`; `MovieSearchState.movies: readonly MovieSearchItem[]`; `useSearchMovies` validates with `normalizeMovieQuery`.

- [ ] **Step 1: Write the failing tests**

```tsx
test('extracted titles render placeholder and title without actions', () => {
  // render MovieSearchResults with confirmed watchlist (canSave true) and movies:
  // [extracted('The Truman Show'), extracted('Whiplash'), catalog movie()]
  // rows 0 and 1: getByTestId('movie-search-poster-placeholder') visible, text 'The Truman Show', no 'movie-search-metadata', queryAllByRole('button') within row empty
  // row 2: buttons ['Add +', 'Seen?']
});
test('hook accepts a 2000-code-point note and submits it', async () => { /* draft 'é'.repeat(2000) → repository called once with that query */ });
```

- [ ] **Step 2: Run to verify failure**

Run: `npm --prefix frontend test -- --runInBand src/adapters/inbound/ui/MovieSearch src/adapters/inbound/ui/useSearchMovies`
Expected: FAIL.

- [ ] **Step 3: Implement.**

- [ ] **Step 4: Run to verify pass**

Run: `make test && make lint && npm --prefix frontend run export:web`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/adapters/inbound/ui
git commit -m "feat(web): show extracted movie titles as action-less result rows"
```

---

### Task 9: End-to-end fixture gateway, browser coverage and docs

**Files:**
- Modify: `e2e/support/tmdb-server.ts` (OpenAI-compatible endpoint), `e2e/Dockerfile` (copy note output fixture)
- Modify: `compose.test.yaml` (`LUMIERE_AI_LLM_MODEL: openai-chat:fixture-model`, `LUMIERE_AI_GATEWAY_BASE_URL: http://tmdb:9000/v1`, `LUMIERE_AI_GATEWAY_API_KEY: synthetic-test-only`; add the eval output directory as a build context)
- Create: `e2e/tests/search-movie-note.spec.ts`; Modify: `e2e/support/movies.ts` (control helper)
- Modify: `docs/architecture/search-movies.md`
- Fixture: `backend/evals/datasets/movie-title-text-extraction/search-note-1-output.json` (reused, not copied)

**Interfaces:**
- Produces: fixture server handles `POST /v1/chat/completions` → `{"id": "fixture", "object": "chat.completion", "created": 0, "model": <request model>, "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": JSON.stringify({ response: <titles> })}}], "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}}`. Default titles: the sample output fixture. Control body gains `llm?: { delayMs?: number; status?: number; titles?: string[] }`; `/__counts` gains `llmTotal` and `llmLastUserContent`.

- [ ] **Step 1: Write the failing spec**

```ts
test('pasted note shows twenty extracted titles without actions', async ({ page, request }) => {
  // open Movies; fill input with the sample note flattened to one line (the contents of docs/samples/input/search-note-1.md with newlines replaced by spaces); press Enter
  // response 200, cache-control 'private, max-age=300', body.movies length 20, every provider_id null
  // rows 0..2 text 'The Truman Show', 'Whiplash', 'Parasite'; each row shows movie-search-poster-placeholder; page has no 'Add +' / 'Seen?' buttons
  // counts: llmTotal 1, movieTotal 0
});
test('typed title still searches TMDB', /* 'About Time' → movieTotal 1, llmTotal 0, 7 rows with actions */);
test('2000-code-point multibyte note is accepted end to end', /* '—'.repeat(2000) → 200 */);
test('gateway failure is silent', /* control llm status 500 → response 500 no-store, no rows */);
```

- [ ] **Step 2: Run to verify failure**

Run: `make test-e2e`
Expected: new spec FAILS (no gateway endpoint); existing specs pass.

- [ ] **Step 3: Implement the fixture endpoint, compose settings and helper; update `docs/architecture/search-movies.md` with a "Pasted notes" section (dispatch rule, `llm_provider` budgets, deadlines, no persistence, module table rows for `domain/movie_note.py`, `use_cases/search_movie_note.py`, `clients/llm_titles/`).**

- [ ] **Step 4: Run full verification**

Run: `make test && make lint && make generate && git diff --exit-code openapi.json && npm --prefix frontend run export:web && npm --prefix e2e run typecheck && make test-integration && make test-e2e`
Expected: all PASS, no OpenAPI drift.

- [ ] **Step 5: Commit**

```bash
git add e2e compose.test.yaml docs/architecture/search-movies.md
git commit -m "test(e2e): cover pasted note movie title extraction with a fixture gateway"
```
