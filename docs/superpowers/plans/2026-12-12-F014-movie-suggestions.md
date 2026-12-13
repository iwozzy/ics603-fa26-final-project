# F014 Movie Suggestions Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Split the Watchlist screen into Saved / Seen / Suggested sub-tabs. On Suggested, a wand casts one LLM suggestion request per page load and shows up to three TMDB-validated movies with the standard search actions.

**Architecture:**
- **Shared TMDB step:** the concurrent "search each title, keep the top result" step moves out of `SearchMovieExtract` into a shared `TitleValidator`.
- **Backend:**
  - A new `SuggestMovies` use case reads the guest's follows and watchlist through the profile unit of work, charges the `llm_provider` budget, runs a new Pydantic AI suggestion agent, validates the first three titles with `TitleValidator`, and queues the rows.
  - `POST /api/v1/movies/suggestions` exposes it with a 35 s deadline.
- **Frontend:**
  - A suggestion repository, use case and context are added.
  - `WatchlistScreen` gains a `TabBar`, filtered Saved/Seen lists, and a Suggested panel driven by a `useSuggestMovies` state machine with a spell animation.

**Tech Stack:** FastAPI, Pydantic AI (`OpenAIChatModel`, `PromptedOutput`), Logfire spans, pytest, Expo 58 / React Native Web (`Animated`), Zod (hey-api generated client), Jest + Testing Library, Playwright with the fixture provider.

**Spec:** [docs/superpowers/specs/2026-12-12-F014-movie-suggestions-design.md](../specs/2026-12-12-F014-movie-suggestions-design.md). Read it alongside this plan.

## Global Constraints

- Agent instructions, verbatim, with a keep-in-step comment pointing at `BASELINE_INSTRUCTIONS` in `backend/evals/experiments/movie_suggestions.py`:
  ```
  Help the user discover new movies to watch.
  Take into account the cast & crew they are following, the movies they've seen,
  and the movies they've saved to their watchlist, supplied as JSON.
  Suggest exactly 3 distinct movies that fit their interests while allowing for
  discovery. Exclude every movie in their seen and watchlist lists.
  Return only the movie titles in the required output schema, without commentary.
  ```
- Model from `LUMIERE_AI_LLM_SUGGESTION_MODEL`: required, no default, `openai-chat:<model-id>`.
- Agent settings: `PromptedOutput(list[str])` with JSON modes off, `request_timeout=20`, `retries=0`, SDK `max_retries=0`.
- Prompt is compact JSON in exactly this key order, matching the eval's `model_dump_json()`: `{"following":[...],"watchlist":[...],"seen":[...]}`. Non-ASCII is not escaped. `watchlist` holds unseen titles and `seen` holds seen titles.
- Order inside `SuggestMovies`: read preferences, then charge (`budget="llm_provider"`), then the model call. Nothing is charged if the read fails.
- `MAX_SUGGESTED_TITLES = 3`. TMDB phase deadline is 10 s, the same as extraction.
- No filtering against the guest's lists. Zero movies is a `200` success.
- Endpoint: `POST /api/v1/movies/suggestions`, operation `suggestMovies`.
  - No body. Same-origin check. `Cache-Control: no-store` always.
  - Success is `200 {"movies": [...]}` with at most 3 `MovieSearchCandidateResponse`.
  - Every failure is an empty `500`. OpenAPI documents `200` and `500` only.
- Server deadline is 35 s for the suggestions path. The browser deadline is `SUGGEST_MOVIES_DEADLINE_MS = 40_000`.
- Telemetry:
  - Service span `movies.suggest` with `movie_count`, `failure_category` and `quota_outcome`.
  - HTTP span `http.movies.suggest`.
  - No names, titles or prompt content anywhere.
- UI copy:
  - Tabs are `Saved`, `Seen`, `Suggested`, with Saved selected on load.
  - The wand's accessible name is `Ask Lumière for suggestions`.
  - While casting, a polite live region announces `Lumière is finding suggestions`.
- One cast per page load. A failure, or zero movies, leaves the panel blank with no wand.
- No automated test calls a live LLM.

## Review Focus

1. **The guest presses the wand, then switches to Saved or leaves the screen before the response.** The request must keep running and its rows must be there on return. Pinned in Task 7 (`keeps casting across blur`).
2. **Double press, or Enter held on the wand.** Exactly one request is sent. Pinned in Task 7 (`second press sends nothing`).
3. **Pressing Seen? on the last Saved row.** Saved goes blank, focus lands on the list fallback, and the row appears on Seen. Pinned in Task 6.
4. **The model returns the same movie twice, or two titles resolve to one TMDB movie.** It is shown once, so fewer than 3 rows appear. Pinned in Task 2 (`duplicates collapse`).
5. **Names or titles with quotes, emoji or accents in the prompt.** The prompt is still valid JSON and byte-identical to the eval's format. Pinned in Task 2 (`prompt escapes like the eval`).

---

### Task 1: Extract the shared TMDB title step

Pure refactor. `SearchMovieExtract`'s public constructor and behavior stay identical. Every existing test passes unchanged.

**Files:**
- Create: `backend/src/lumiere/application/title_validation.py`
- Modify: `backend/src/lumiere/application/use_cases/search_movie_extract.py` (move `_search_titles`/`_search` out)
- Test: `backend/tests/unit/application/test_title_validation.py`

**Interfaces:**
- Produces:
  - `type TitlePage = tuple[MovieSearchCandidate, ...]`
  - `class TitleValidator(catalog: MovieCatalog, gate: ProviderGate, *, phase_timeout: float = 10)`
  - `async def search(self, titles: tuple[str, ...], context: GuestContext) -> list[TitlePage | None]`. It returns one entry per title, in order. `None` marks a transient drop-out: a failure, gate refusal, `ProviderGateClosed`, or a title still pending at the deadline. `()` marks an invalid title or a miss.

- [ ] **Step 1: Write the failing tests** in `test_title_validation.py`, using `FakeMovieCatalog`, `AdmittingGate` and `FakeAdmission`:
  - `test_one_page_per_title_in_order`: pages for `("A","B")` come back in order.
  - `test_invalid_title_is_a_miss`: a blank title `"   "` yields `()` and the catalog is never queried.
  - `test_failing_title_drops_out`: a catalog raising for `"B"` yields `[page_a, None]`.
  - `test_phase_deadline_cancels_pending`: with `phase_timeout=0.01` and the `BlockingCatalog` pattern from `test_search_movie_extract.py`, the result is `[None]` and the outcome is `["cancelled"]`.
- [ ] **Step 2: Run them and confirm they fail with an import error.** `uv --directory backend run pytest tests/unit/application/test_title_validation.py -q`
- [ ] **Step 3: Implement `TitleValidator`** by moving the existing bodies of `_search_titles` and `_search` verbatim. In `SearchMovieExtract.__init__`, build `self._validator = TitleValidator(catalog, gate, phase_timeout=title_phase_timeout)` and call it from `execute`. Keep `self.catalog`, `self.gate` and `self.title_phase_timeout` attributes if any test reads them.
- [ ] **Step 4: Run the new tests and the whole unit suite, and confirm both pass.** The new tests pass, and `tests/unit/application/test_search_movie_extract.py` and `tests/unit/test_note_agent_telemetry.py` pass untouched. Command: `uv --directory backend run pytest tests/unit -q`
- [ ] **Step 5: Commit** with `refactor(api): share TMDB title validation between extraction and suggestions`.

### Task 2: Suggestion domain, port and `SuggestMovies` use case

**Files:**
- Create: `backend/src/lumiere/domain/movie_suggestions.py`, `backend/src/lumiere/application/ports/suggestion.py`, `backend/src/lumiere/application/use_cases/suggest_movies.py`, `backend/tests/fakes/movie_suggestions.py`
- Test: `backend/tests/unit/domain/test_movie_suggestions.py`, `backend/tests/unit/application/test_suggest_movies.py`

**Interfaces:**
- Consumes: `TitleValidator` (Task 1); `ProfileUnitOfWorkFactory` (`uow.follows.list_people`, `uow.watchlist.list_movies`); `UsageAdmission.admit_and_charge`; `clean_extracted_titles` and `assemble_note_movies` from `domain/movie_note.py`; `MoviesPersistenceQueue.enqueue`.
- Produces:
  - `MAX_SUGGESTED_TITLES = 3`
  - `@dataclass(frozen=True) class MoviePreferences(following: tuple[str, ...], watchlist: tuple[str, ...], seen: tuple[str, ...])` with `def to_prompt(self) -> str`
  - `def preferences_from(people: Sequence[PersonSummary], movies: Sequence[WatchlistMovie]) -> MoviePreferences`. This keeps repository order and splits on `movie.seen`.
  - `@dataclass(frozen=True) class SuggestMoviesResult(movies: tuple[MovieSearchCandidate, ...])`
  - Port `class MovieSuggester(Protocol): async def suggest_titles(self, prompt: str) -> tuple[str, ...]`
  - Port `class SuggestMoviesPort(Protocol): async def execute(self, context: GuestContext) -> SuggestMoviesResult`
  - `class SuggestMovies(profiles: ProfileUnitOfWorkFactory, suggester: MovieSuggester, admission: UsageAdmission, clock: Clock, validator: TitleValidator, movies_queue: MoviesPersistenceQueue)`
  - Fake `FakeMovieSuggester(titles: tuple[str, ...] = (), *, error: Exception | None = None)`. It records `prompts: list[str]`.

- [ ] **Step 1: Write the failing domain tests.**
  - `test_prompt_matches_eval_shape`:
    ```python
    assert MoviePreferences(("Ryan Gosling",), ("Gravity",), ("The Martian",)).to_prompt() == \
        '{"following":["Ryan Gosling"],"watchlist":["Gravity"],"seen":["The Martian"]}'
    ```
  - `test_prompt_escapes_like_the_eval`: for `following=('Zoë "Z" 😀',)`, `json.loads(prompt)["following"] == ['Zoë "Z" 😀']`, and `"Zoë" in prompt` (not ASCII-escaped).
  - `test_empty_preferences`: the prompt is `{"following":[],"watchlist":[],"seen":[]}`.
  - `test_preferences_split_on_seen`: two watchlist movies, one seen, land in `watchlist` and `seen` respectively, in input order.
- [ ] **Step 2: Write the failing use-case tests.** Use `MemoryProfile(MemoryFollowing(), MemoryWatchlist())` seeded through their existing helpers, plus `FakeAdmission`, `FakeClock`, `FakeMovieCatalog`, `AdmittingGate`, `FakeMoviesQueue` and `FakeMovieSuggester`.
  - `test_prompt_built_from_stored_profile`: `suggester.prompts == [expected_json]`.
  - `test_read_failure_charges_nothing`: set `profile.error`. The call raises, `admission` recorded no charge, and the suggester was never called.
  - `test_charges_llm_budget_before_model`: the admission records `budget == "llm_provider"`. A suggester that asserts the charge already happened passes.
  - `test_quota_rejection_skips_model`: the admission raises `SearchFailed("quota")`, which propagates, and `suggester.prompts == []`.
  - `test_model_failure_is_provider_failure`: with `error=RuntimeError()`, the call raises `SearchFailed` with `category == "provider"`.
  - `test_only_first_three_titles_searched`: five titles lead to `catalog.queries == ["T0","T1","T2"]`.
  - `test_duplicates_collapse`: titles `("A","A","B")`, where B's top result has A's provider id, give exactly one movie.
  - `test_zero_movies_is_success`: all misses give `SuggestMoviesResult(())`, and nothing is enqueued.
  - `test_queue_error_ignored`: the queue raises on `enqueue`, and the result still carries the rows.
- [ ] **Step 3: Run both test files and confirm they fail on imports.** `uv --directory backend run pytest tests/unit/domain/test_movie_suggestions.py tests/unit/application/test_suggest_movies.py -q`
- [ ] **Step 4: Implement.**
  - `to_prompt` uses `json.dumps({...}, separators=(",", ":"), ensure_ascii=False)`. The domain cannot import pydantic.
  - `execute` follows these steps:
    1. Open one profile unit of work and run `list_people` then `list_movies`.
    2. Charge with `admit_and_charge(context, clock.now(), budget="llm_provider")`.
    3. Call `suggest_titles`. Any `Exception` becomes `SearchFailed("provider") from None`, and cancellation propagates.
    4. Run `clean_extracted_titles` and slice `[:MAX_SUGGESTED_TITLES]`.
    5. Call `validator.search`, then `assemble_note_movies`.
    6. Enqueue if non-empty. A queue error is swallowed.
- [ ] **Step 5: Run both test files and confirm they pass.** Then run `make lint` and confirm the import-linter contracts pass.
- [ ] **Step 6: Commit** with `feat(api): suggest movies from the guest's follows and watchlist`.

### Task 3: Suggestion agent adapter and configuration

**Files:**
- Create: `backend/src/lumiere/adapters/outbound/clients/llm_suggestions/__init__.py`, `.../llm_suggestions/suggester.py`
- Modify:
  - `backend/src/lumiere/adapters/outbound/clients/llm_titles/extractor.py`: add a `client` property to `PydanticAIMovieTitleExtractor`.
  - `backend/src/lumiere/config.py`: add `ai_llm_suggestion_model: str` to the existing `@field_validator`.
  - `.env.example`, `compose.yaml`, `compose.test.yaml`: wire the new setting.
  - `backend/tests/unit/conftest.py`, plus every test constructing `Settings(...)` directly (grep `ai_llm_photo_model=`).
- Test: `backend/tests/integration/clients/test_llm_suggestions.py`, `backend/tests/unit/test_config.py`

**Interfaces:**
- Consumes: `build_title_agent(model, client, *, instructions, request_timeout)` from `llm_titles`.
- Produces:
  - `SUGGESTION_INSTRUCTIONS: str` (verbatim, see Global Constraints) and `SUGGESTION_REQUEST_TIMEOUT_SECONDS = 20`
  - `def build_suggestion_agent(model: str, client: AsyncOpenAI) -> Agent[None, list[str]]`
  - `class PydanticAIMovieSuggester(agent)` with `async def suggest_titles(self, prompt: str) -> tuple[str, ...]`. It has no `aclose`, because the extractor owns and closes the shared client.
  - `def build_movie_suggester(model: str, client: AsyncOpenAI) -> PydanticAIMovieSuggester`
  - `PydanticAIMovieTitleExtractor.client -> AsyncOpenAI`
  - `Settings.ai_llm_suggestion_model: str`

- [ ] **Step 1: Write the failing tests.**
  - In `test_llm_suggestions.py`, copy the mock-transport pattern from `tests/integration/clients/test_llm_titles.py`:
    - `test_prompt_sent_as_user_message_and_titles_parsed`: the transport answers `{"response": ["A","B","C"]}`. The result is `("A","B","C")`, the request's last user content equals the prompt, `model` is the configured id, and the system or instructions text contains `SUGGESTION_INSTRUCTIONS`.
    - `test_no_retry_on_bad_output`: the transport answers non-JSON once, the call raises, and the transport saw exactly 1 request.
    - `test_rejects_non_openai_chat_model`: `build_movie_suggester("gpt-oss-120b", client)` raises `ValueError`.
  - In `test_config.py`, add `LUMIERE_AI_LLM_SUGGESTION_MODEL` to the cases the photo model already has: required (missing raises) and validated (bad prefix raises).
- [ ] **Step 2: Run them and confirm they fail.** `uv --directory backend run pytest tests/integration/clients/test_llm_suggestions.py tests/unit/test_config.py -q`
- [ ] **Step 3: Implement the adapter and settings.**
  - Values: unit conftest `openai-chat:gpt-oss-120b`; `compose.yaml` `${LUMIERE_AI_LLM_SUGGESTION_MODEL:?supply an openai-chat:<model-id> suggestion model}`; `compose.test.yaml` `openai-chat:fixture-suggestion-model`; `.env.example` `LUMIERE_AI_LLM_SUGGESTION_MODEL=openai-chat:<model-id>`.
  - Do not read or edit any real `.env` file.
- [ ] **Step 4: Run the tests from Step 2, then `make test`, and confirm everything passes.**
- [ ] **Step 5: Commit** with `feat(api): add the movie suggestion agent and LUMIERE_AI_LLM_SUGGESTION_MODEL`.

### Task 4: HTTP endpoint, wiring, deadline and telemetry

**Files:**
- Modify:
  - `backend/src/lumiere/adapters/inbound/http/routers/v1/movies.py`: add the route before `GET /api/v1/movies/{movie_id}`.
  - `backend/src/lumiere/adapters/inbound/http/schemas/movies.py`: add `SuggestMoviesResponse`.
  - `backend/src/lumiere/adapters/inbound/http/deps.py`: add `suggest_movies: SuggestMoviesPort = field(kw_only=True)`.
  - `backend/src/lumiere/adapters/inbound/http/errors.py`: add `MOVIE_SUGGESTIONS_PATH = "/api/v1/movies/suggestions"` and `FailureBoundary(..., suggestion_deadline: float = 35)`. `_deadline_for` returns it for that path. Every `MOVIE_DETAILS_PREFIX` check must exclude this path.
  - `backend/src/lumiere/observability.py`: add `ObservedSuggestMovies`, register it in `observe_services`, add `"movie_count"` to `_ALLOWED`, and map the HTTP span name for `POST` on the path to `http.movies.suggest`.
  - `backend/src/lumiere/bootstrap.py`: build `movie_suggester = build_movie_suggester(settings.ai_llm_suggestion_model, title_extractor.client)` and `SuggestMovies(profile_uows, movie_suggester, admission, clock, TitleValidator(movie_catalog, dispatch), movies_writer)`.
  - Every test that builds `HttpServices` directly (grep `search_movie_extract=`), using a fake port.
  - `openapi.json` and `frontend/src/adapters/outbound/api/generated/*`: regenerate them with `make generate`.
- Test: `backend/tests/api/test_movie_suggestions.py`, `backend/tests/api/test_openapi.py`, `backend/tests/unit/test_observability.py`, `backend/tests/unit/test_suggestion_agent_telemetry.py`

**Interfaces:**
- Consumes: `SuggestMoviesPort` and `SuggestMoviesResult` (Task 2), `build_movie_suggester` and `.client` (Task 3), `TitleValidator` (Task 1).
- Produces:
  - `SuggestMoviesResponse(movies: list[MovieSearchCandidateResponse], max_length=MAX_SUGGESTED_TITLES)`
  - The generated frontend client exposes `zSuggestMoviesResponse` (Tasks 5 to 8).

- [ ] **Step 1: Write the failing API tests** in `test_movie_suggestions.py`, following `tests/api/test_movie_photo.py` for the app, cookie and origin fixtures:
  - `test_returns_movies_no_store`: `200`, body `{"movies":[{...}]}`, and `Cache-Control: no-store`.
  - `test_empty_list_is_200`
  - `test_failure_is_empty_500_no_store`: the fake raises `SearchFailed("provider")`. The response is `500` with an empty body and `no-store`.
  - `test_cross_origin_is_500` and `test_missing_cookie_is_500`, matching the photo route's rules.
  - `test_suggestions_path_gets_35s_deadline`: `FailureBoundary._deadline_for` for `POST /api/v1/movies/suggestions` returns `35`. `GET /api/v1/movies/42` still returns `7`.
  - `test_get_on_suggestions_is_not_details`: `GET /api/v1/movies/suggestions` is `500` and never calls the details port.
  - In `test_openapi.py`, `suggestMovies` exists on `POST /api/v1/movies/suggestions`, with responses exactly `{"200","500"}` and no request body.
- [ ] **Step 2: Write the failing telemetry tests.**
  - In `test_observability.py`:
    - `movies.suggest` records `movie_count=2` and `quota_outcome="admitted"` on success.
    - On `SearchFailed("quota")` it records `failure_category="quota"` and `quota_outcome="rejected"`.
    - The HTTP span for `POST /api/v1/movies/suggestions` is named `http.movies.suggest`.
  - In `test_suggestion_agent_telemetry.py`, copy the exporter fixture from `tests/unit/test_note_agent_telemetry.py`. Run a real `SuggestMovies` with `build_movie_suggester` on a mock transport and a profile seeded with follow `"Synthetic Person"` and watchlist `"Synthetic Title"`. Assert neither string, nor any returned title, appears in any exported span attribute or event.
- [ ] **Step 3: Run them and confirm they fail.** `uv --directory backend run pytest tests/api/test_movie_suggestions.py tests/api/test_openapi.py tests/unit/test_observability.py tests/unit/test_suggestion_agent_telemetry.py -q`
- [ ] **Step 4: Implement the route, wiring, boundary changes and observed wrapper.** The route resolves the guest exactly as `search_photo` does: `check_origin`, then `services.guests.resolve(...)`. It sets `no-store` and returns `SuggestMoviesResponse`. Then run `make generate`.
- [ ] **Step 5: Run `make test` and `make lint`, and confirm both pass.**
- [ ] **Step 6: Commit** with `feat(api): POST /api/v1/movies/suggestions`.

### Task 5: Frontend suggestion repository, use case and context

**Files:**
- Create:
  - `frontend/src/application/ports/movie-suggestion-repository.ts`
  - `frontend/src/application/use-cases/suggest-movies.ts`
  - `frontend/src/adapters/outbound/api/movie-suggestion-repository.ts`
  - `frontend/src/adapters/inbound/ui/MovieSuggestionsContext.tsx`
- Modify:
  - `frontend/src/adapters/outbound/api/movie-search-mappers.ts`: export `mapSuggestedMovies`.
  - `frontend/src/bootstrap/container.ts`: add `suggestMovies`.
  - `frontend/src/bootstrap/Providers.tsx`: wrap the tree in `MovieSuggestionsContext.Provider`.
- Test: `frontend/src/adapters/outbound/api/movie-suggestion-repository.test.ts`, `frontend/src/adapters/outbound/api/movie-search-mappers.test.ts`, `frontend/src/bootstrap/container.test.ts`

**Interfaces:**
- Consumes: `zSuggestMoviesResponse` (Task 4), `withDeadline`, `GuestSessionRepository`, `SearchFailed`.
- Produces:
  - `interface MovieSuggestionRepository { suggest(signal: AbortSignal): Promise<readonly MovieSearchCandidate[]> }`
  - `class HttpMovieSuggestionRepository(fetchImpl: typeof fetch, sessions: GuestSessionRepository)`. It uses `SUGGEST_MOVIES_DEADLINE_MS = 40_000` and follows `HttpMovieSearchRepository.request`'s error and session-invalidation rules.
  - `class SuggestMovies(repository)` with `execute(signal: AbortSignal): Promise<readonly MovieSearchCandidate[]>`
  - `function mapSuggestedMovies(value: unknown): readonly MovieSearchCandidate[]`
  - `MovieSuggestionsContext = createContext<{ suggestMovies: SuggestMovies } | null>(null)`

- [ ] **Step 1: Write the failing tests.**
  - `test('posts same-origin with no body')`: the fetch is called with `'/api/v1/movies/suggestions'`, `{ method: 'POST', credentials: 'same-origin' }`, and `body` undefined.
  - `test('maps movies')`: `{movies:[{provider:'tmdb',provider_id:1,title:'A',release_date:null,poster_image_url:null,overview:null}]}` maps to `[{provider:'tmdb',providerId:1,title:'A',releaseDate:null,posterImageUrl:null,overview:null}]`.
  - `test('non-ok throws SearchFailed and invalidates the session')`
  - `test('waits 40 s, not 8 s')`: with fake timers, a fetch that resolves at 39 s succeeds, and one still pending at 40 s rejects with `SearchFailed`.
  - `test('more than three movies fails parsing')`
  - In `container.test.ts`, the container exposes `suggestMovies`.
- [ ] **Step 2: Run them and confirm they fail.** `npm --prefix frontend test -- movie-suggestion-repository movie-search-mappers container`
- [ ] **Step 3: Implement the port, repository, mapper, use case, container entry and provider.**
- [ ] **Step 4: Run the tests and `npm --prefix frontend run typecheck`, and confirm both pass.**
- [ ] **Step 5: Commit** with `feat(web): movie suggestion repository and use case`.

### Task 6: Watchlist sub-tabs with filtered Saved and Seen

**Files:**
- Create: `frontend/src/adapters/inbound/ui/WatchlistTabs.tsx`
- Modify:
  - `frontend/src/adapters/inbound/ui/WatchlistScreen.tsx`
  - `e2e/tests/watchlist.spec.ts`
  - `e2e/tests/sidebar-navigation.spec.ts` and `e2e/tests/search-movies.spec.ts`, wherever they expect seen rows on the Watchlist screen without choosing a tab
- Test: `frontend/src/adapters/inbound/ui/WatchlistScreen.test.tsx`

**Interfaces:**
- Produces:
  - `type WatchlistTab = 'saved' | 'seen' | 'suggested'`
  - `function WatchlistTabs({ selected, onSelect }: { selected: WatchlistTab; onSelect(tab: WatchlistTab): void })`. It renders `TabBar` with labels `Saved`/`Seen`/`Suggested`, `label="Watchlist"`, `idPrefix="watchlist"` and `size="large"`.
  - `WatchlistScreen` renders three `role="tabpanel"` views with ids `watchlist-panel-<tab>`, using the same hide and accessibility attributes as `SearchScreen`.
  - The Suggested panel's content slot stays empty until Task 7.

- [ ] **Step 1: Write the failing tests** in `WatchlistScreen.test.tsx`:
  - `test('lands on Saved')`: the Saved tab is selected, and only unseen movies are visible.
  - `test('Seen tab lists seen movies with Remove and Seen ✔')`
  - `test('Seen? on Saved moves the row to Seen')`: after activation the row is gone from Saved and present on Seen.
  - `test('Seen? restores focus like Remove')`: keyboard-activate `Seen?` on the only Saved row. Focus moves to the list fallback, the same element `Remove` focuses today.
  - `test('failed Seen? restores the row on Saved')`
  - `test('Seen ✔ on Seen moves the row back to Saved')`
  - `test('selected tab survives blur and refocus')`
- [ ] **Step 2: Run them and confirm they fail.** `npm --prefix frontend test -- WatchlistScreen`
- [ ] **Step 3: Implement.**
  - Filter `state.movies` by `seen` for each panel.
  - Give each panel its own `RevealActionList`, with `active` true only for the selected panel while the route is focused. Use `resultSetKey` values `watchlist-saved` and `watchlist-seen` (or `unknown` before the watchlist is confirmed).
  - `restoreFocusAfter={() => true}` on both panels.
  - Keep the existing `refresh()` on focus and the existing row test IDs `watchlist-movie-<key>`.
  - Match `SearchScreen`'s page padding and tab placement.
- [ ] **Step 4: Update the e2e specs.** In `watchlist.spec.ts`:
  - Toggling `Seen?` now moves the row to Seen and moves focus to the fallback. Rewrite the "keyboard toggle both ways" case so it toggles on Saved, selects Seen, then toggles back.
  - After a reload, Search still offers `Seen?` again. Keep that assertion.
  - Select the `Seen` tab wherever a spec expects a seen movie on the Watchlist screen.
- [ ] **Step 5: Run the verification set and confirm it passes.** That is `npm --prefix frontend test -- --runInBand`, typecheck and lint, then `make test-e2e` filtered to `watchlist`, `sidebar-navigation` and `search-movies`.
- [ ] **Step 6: Commit** with `feat(web): split Watchlist into Saved, Seen and Suggested`.

### Task 7: Suggested panel, wand and spell animation

**Files:**
- Create:
  - `frontend/src/adapters/inbound/ui/useSuggestMovies.ts`
  - `frontend/src/adapters/inbound/ui/SpellWand.tsx`
  - `frontend/src/adapters/inbound/ui/SuggestedPanel.tsx`
  - `frontend/src/adapters/inbound/ui/useReduceMotion.ts`: move the hook out of `LoadingPulse.tsx` and export it.
- Modify:
  - `frontend/src/adapters/inbound/ui/LoadingPulse.tsx`: import the moved hook.
  - `frontend/src/adapters/inbound/ui/MovieSearchResults.tsx`: add `testIdPrefix = 'movie-search-result-'`. Suggestions use `movie-suggestion-`, because both lists are mounted in retained screens.
  - `frontend/src/adapters/inbound/ui/WatchlistScreen.tsx`: mount `SuggestedPanel` in the Suggested slot.
- Test: `frontend/src/adapters/inbound/ui/useSuggestMovies.test.tsx`, `frontend/src/adapters/inbound/ui/SuggestedPanel.test.tsx`

**Interfaces:**
- Consumes: `MovieSuggestionsContext` (Task 5), `MovieSearchResults`, `useReduceMotion`.
- Produces:
  - `type SuggestPhase = 'idle' | 'casting' | 'results' | 'blank'`
  - `function useSuggestMovies(): { phase: SuggestPhase; movies: readonly MovieSearchCandidate[]; cast(): void }`. `cast` is a no-op unless `phase === 'idle'`, and the hook aborts on unmount only.
  - `function SpellWand({ casting, onCast }: { casting: boolean; onCast(): void })`. It is a button with accessible name `Ask Lumière for suggestions`, disabled (`aria-disabled`) while casting.
  - `function SuggestedPanel({ active }: { active: boolean })`

- [ ] **Step 1: Write the failing hook tests.**
  - `test('idle → casting → results')`
  - `test('empty list → blank')`
  - `test('failure → blank')`
  - `test('second press sends nothing')`: calling `cast()` twice, and once more after results, calls `execute` exactly once.
  - `test('unmount aborts the request')`
- [ ] **Step 2: Write the failing panel tests.**
  - `test('shows the wand when idle')`: the role `button` with name `Ask Lumière for suggestions` is present.
  - `test('casting is announced and busy')`: the text `Lumière is finding suggestions` is in a polite live region, and the panel has `aria-busy="true"`.
  - `test('results replace the wand after the fade')`: with fake timers advanced 300 ms, the wand is gone and `movie-suggestion-0..2` are present.
  - `test('rows act like search results')`: `Add +` becomes `Added`, and the row stays.
  - `test('blank leaves no wand and no rows')`
  - `test('keeps casting across blur')`: switch to Saved while the request is pending, resolve it, and switch back. The rows are present.
  - `test('reduced motion skips particles')`: with `AccessibilityInfo.isReduceMotionEnabled` resolving `true`, no element with test ID `spell-spark` renders.
- [ ] **Step 3: Run them and confirm they fail.** `npm --prefix frontend test -- useSuggestMovies SuggestedPanel`
- [ ] **Step 4: Implement the hook, the wand and the panel.**
  - Animation uses `Animated` with `useNativeDriver: false`, as `LoadingPulse` does:
    - a short wand rotation as the swish;
    - then looping warm sparks (golds, ambers, soft oranges) with test ID `spell-spark` that drift down from the tip and fade;
    - a 300 ms opacity fade of wand and sparks when the phase leaves `casting`.
  - With reduced motion, show no swish or sparks, only a slow colour shift on the wand.
  - Particle count and timing are your call, within "calm and playful, not flashy".
- [ ] **Step 5: Run the frontend suite, typecheck and lint, and confirm they pass.** Check the motion by eye in a browser with `make dev`.
- [ ] **Step 6: Commit** with `feat(web): cast a spell for movie suggestions`.

### Task 8: End-to-end coverage and architecture docs

**Files:**
- Create: `e2e/tests/movie-suggestions.spec.ts`, `docs/architecture/movie-suggestions.md`
- Modify: `e2e/support/movies.ts` (add `suggestionRow(page, index)` for `movie-suggestion-<index>`), `docs/architecture/watchlist.md` (F014 amendment), and `docs/architecture/search-movies.md` (mention `TitleValidator`)

**Interfaces:**
- Consumes: `controlMovies(request, movieScenarios, { titles, status, delayMs })` and the fixture counts `llmTotal`, `llmLastModel` and `llmLastUserContent`, as `search-movie-note.spec.ts` uses them.

- [ ] **Step 1: Write the e2e tests.**
  - `test('cast shows three suggestions')`:
    - The LLM titles are three fixture movies. Open Watchlist and select Suggested.
    - Press `Ask Lumière for suggestions`. Three `movie-suggestion-*` rows appear and the wand is gone.
    - The counts are `llmTotal: 1` and `llmLastModel: 'fixture-suggestion-model'`. A fresh guest sends exactly `{"following":[],"watchlist":[],"seen":[]}`.
  - `test('prompt carries saved and seen titles')`: save one movie via Search `Add +` and one via `Seen?`, then cast. `llmLastUserContent` puts them in `watchlist` and `seen` respectively.
  - `test('Add + from Suggested lands on Saved; Seen? lands on Seen')`: the suggestion rows still show `Added` / `Seen ✔`.
  - `test('suggestions survive a sidebar round trip')`
  - `test('reload brings the wand back and keeps added movies')`
  - `test('slow generation outlasts the 8 s client default')`: use `delayMs: 12_000`, and the rows still appear.
  - `test('gateway failure is silent')`: with `status: 500`, the panel is blank, there is no wand, and `llmTotal: 1`.
  - `test('Seen? on Saved moves the row with focus on the fallback')`, if Task 6's spec update didn't already cover it.
- [ ] **Step 2: Run them and confirm they pass.** `make test-e2e`, with the whole suite green.
- [ ] **Step 3: Write the docs.** `movie-suggestions.md` follows the style of `docs/architecture/watchlist.md`:
  - a mermaid flow;
  - the HTTP contract;
  - the use-case order;
  - the agent and its config;
  - deadlines on server and client;
  - telemetry;
  - the client state machine;
  - verification;
  - deferred items: Lumière speaking, filtering, re-casting.

  The watchlist amendment covers the sub-tabs and the Seen?/Seen ✔ focus rule.
- [ ] **Step 4: Commit** with `test(e2e): cover movie suggestions; docs: describe F014 movie suggestions`.
