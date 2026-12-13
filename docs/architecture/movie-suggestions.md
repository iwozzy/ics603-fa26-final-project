# F014 movie suggestions architecture

Implemented from the [approved F014 design](../superpowers/specs/2026-12-12-F014-movie-suggestions-design.md), 2026-12-12. The Watchlist screen gains three sub-tabs: **Saved**, **Seen** and **Suggested**. On Suggested, a wand casts one suggestion request per page load. Lumière's suggestion agent reads the cast and crew the guest follows and the movies they have saved and seen. It returns titles, and the first three are validated on TMDB with the same step note and photo search use. The rows act like Movies search rows. Failures are silent: the panel goes blank.

```mermaid
flowchart TD
    Wand[Suggested panel: wand press] --> Hook[useSuggestMovies: one cast per page load]
    Hook --> Repo[HttpMovieSuggestionRepository: POST, 40 s deadline]
    Repo --> API[POST /api/v1/movies/suggestions: same-origin, guest resolution, 35 s deadline]
    API --> UC[SuggestMovies]
    UC --> Read[(Profile unit of work: list_people, list_movies)]
    UC --> Charge[UsageAdmission: llm_provider]
    UC --> Agent[Suggestion agent: PromptedOutput list of str]
    UC --> Validate[TitleValidator: first 3 titles on TMDB, 10 s phase]
    UC --> Queue[MoviesWriter: queue rows for the catalogue]
    UC --> Rows[0 to 3 MovieSearchCandidate rows]
```

## HTTP contract

`POST /api/v1/movies/suggestions`, operation `suggestMovies`. It is registered before `GET /api/v1/movies/{movie_id}`.

- No request body. The server builds the prompt from the database, so the browser cannot choose what goes into a paid model call.
- Same-origin check, then guest resolution from the cookie, exactly as photo search does.
- `Cache-Control: no-store` on success and failure.
- Success is `200` with `SuggestMoviesResponse`: `{"movies": [MovieSearchCandidateResponse, ...]}`, at most 3 entries (`maxItems: 3`). An empty list is a success.
- Every failure is an empty `500`: origin, cookie, storage, quota, model, deadline. OpenAPI documents only `200` and `500`.
- `/api/v1/movies/suggestions` starts with `MOVIE_DETAILS_PREFIX`, so every prefix check rules it out first (`MOVIE_SUGGESTIONS_PATH` in `adapters/inbound/http/errors.py`). A `GET` on the path is a blank `500` with no failure category, and the details port is never called.

## Use case: `SuggestMovies`

`application/use_cases/suggest_movies.py`, in this order:

1. **Read.** One profile unit of work runs `follows.list_people` then `watchlist.list_movies`, the same pair `GetProfile` runs. A read failure fails the request before any charge.
2. **Prompt.** `preferences_from` (`domain/movie_suggestions.py`) keeps repository order and splits the watchlist on `seen`. `MoviePreferences.to_prompt()` writes compact JSON, `{"following":[...],"watchlist":[...],"seen":[...]}`, with non-ASCII unescaped. It is byte-identical to the eval's `MoviePreferences.model_dump_json()`.
3. **Charge.** `admit_and_charge(context, now, budget="llm_provider")`. Quota rejection propagates as `SearchFailed("quota")` and the model is never called.
4. **Suggest.** `MovieSuggester.suggest_titles(prompt)`. Any non-cancellation failure becomes `SearchFailed("provider")`. The charge is kept.
5. **Validate.** `clean_extracted_titles`, then the first `MAX_SUGGESTED_TITLES = 3`, then `TitleValidator.search` and `assemble_note_movies`. That gives the top result per title, in title order, with repeats removed. Nothing is filtered against the guest's lists.
6. **Queue.** Non-empty rows are offered to `MoviesPersistenceQueue.enqueue`, so **Add +** can save them. A queue error is swallowed.

`TitleValidator` (`application/title_validation.py`) is the concurrent "search each title, keep the page" step moved out of `SearchMovieExtract`. Each title runs through the TMDB gate (charging `people_provider`) within a 10 s phase deadline. A failure, gate refusal or a title still pending at the deadline is `None`; an invalid title or a miss is `()`.

## Agent and configuration

`adapters/outbound/clients/llm_suggestions/`:

- `SUGGESTION_INSTRUCTIONS` is the owner's wording, verbatim, kept in step with `BASELINE_INSTRUCTIONS` in `backend/evals/experiments/movie_suggestions.py`.
- `build_suggestion_agent` reuses `build_title_agent`: `PromptedOutput(list[str])`, an explicit profile with JSON modes off, `request_timeout=20`, `retries=0`. It also gets the `openai-chat:` prefix validation.
- It shares the extractor's `AsyncOpenAI` client (SDK `max_retries=0`) through `PydanticAIMovieTitleExtractor.client`. `PydanticAIMovieSuggester` has no `aclose`; the extractor closes the client once.
- `LUMIERE_AI_LLM_SUGGESTION_MODEL` is required with no default and validated as `openai-chat:<model-id>`. The intended value is `openai-chat:gpt-oss-120b`. The fixture stack uses `openai-chat:fixture-suggestion-model`.

## Deadlines

| Stage | Limit |
| --- | --- |
| Model request | 20 s |
| TMDB title phase | 10 s |
| Server deadline for `POST` on the path (`FailureBoundary.suggestion_deadline`) | 35 s |
| Browser deadline (`SUGGEST_MOVIES_DEADLINE_MS`) | 40 s |

## Telemetry

- The service span `movies.suggest` records counts only: `movie_count`, `extracted_count` (non-blank titles from the model, at most 3), `dropped_count` (searches that never answered), `missed_count` (searches TMDB answered with no match), and `quota_outcome` (`admitted`, `rejected`, `failed`), plus a finite `failure_category` on failure.
- A search drops out when the provider gate refuses it (the guest's `people_provider` budget is spent, a 429 cooldown outlasts the 10 s phase, or shutdown has begun), times out, or fails. A refused search makes no TMDB request, so it leaves no `catalog.http` span. `dropped_count` is the only trace it leaves.
- The HTTP span for `POST` on the path is `http.movies.suggest`. A `GET` there is `http.other`, not `http.movies.details`.
- The suggestion agent exports its content: `observe_suggestion_agent` sets per-agent instrumentation with `include_content=True`, which overrides the global `include_content=False`. Its prompt holds only followed names and saved or seen titles from our own database, and its output holds movie titles. Neither contains text the guest typed. Note and photo agents keep the content-free default. `tests/unit/test_suggestion_agent_telemetry.py` checks that the agent spans carry the prompt and output, that the boundary span carries no names or titles, and that the global default is unchanged.

## Client

- `SuggestMovies` (use case) → `MovieSuggestionRepository` → `HttpMovieSuggestionRepository`. This follows `HttpMovieSearchRepository`'s rules: it ensures the session first, any failure is `SearchFailed`, and the session is invalidated unless the caller aborted. `mapSuggestedMovies` parses with the generated `zSuggestMoviesResponse`.
- `MovieSuggestionsContext` provides the use case from `Providers`.
- `useSuggestMovies` state machine, held by `SuggestedPanel` inside the retained Watchlist screen:

  ```
  idle (wand) --press--> casting --movies>0--> results
                                 --empty or failure--> blank
  ```

  A ref guards the cast, so a double press or a held Enter sends one request. The request survives tab switches and screen changes. Only unmounting (a reload) aborts it.
- **The wand and its spell.** `SpellWand` is a button named `Ask Lumière for suggestions`. It is `disabled` while casting: RN Web's Pressable derives `aria-disabled` from `disabled` and ignores one passed directly. Pressing it plays a short swish, then warm sparks (`spell-spark`) drift down from the tip in a calm loop. On a settled result, the wand and sparks fade out over 300 ms. The rows then appear, or nothing does. With reduced motion (`useReduceMotion`, moved out of `LoadingPulse`), the swish and sparks are skipped and only the tip slowly changes colour.
- **Accessibility.** While casting, the panel is `aria-busy` and a polite live region (`suggestion-status`) says `Lumière is finding suggestions`. A disabled button drops focus, so pressing a focused wand first moves focus to the panel (`tabIndex=-1`), where it stays through the fade and next to the rows.
- **Rows.** Rows render through `MovieSearchResults` with `testIdPrefix="movie-suggestion-"`, so they offer **Add +** / **Seen?**, become **Added** / **Seen ✔**, and stay in place.

## Verification

- **Backend unit tests:** prompt shape, escaping parity with pydantic, the seen split, read before charge, charge before the model, model failure sanitizing, the first three titles only, duplicate collapse, zero movies, ignored queue errors, `TitleValidator`, and config.
- **API and OpenAPI tests:** `200` shape, empty list, blank `500`s, `no-store`, origin and cookie checks, the 35 s deadline routing, `GET` not reaching details, and `suggestMovies` documenting only `200`/`500`.
- **Integration tests:** the agent against a mock transport.
- **Telemetry tests:** span attributes, HTTP span names, and no content in agent spans.
- **Frontend tests:** the repository (40 s deadline, session rules, `maxItems`), the mapper, the container, the hook state machine, and the panel (announcement, fade, row actions, blank, retention across blur, reduced motion).
- **Fixture-provider e2e tests** (`e2e/tests/movie-suggestions.spec.ts`):
  - three rows and the exact empty-guest prompt;
  - the casting announcement and a single request despite repeated presses;
  - saved and seen titles in the prompt;
  - Add + landing on Saved and Seen? landing on Seen;
  - a sidebar round trip;
  - switching tabs mid-cast;
  - reload bringing the wand back;
  - a 12 s generation;
  - a silent gateway failure.

Deferred: Lumière speaking (a spoken line or explanations), filtering suggestions against the guest's lists, re-casting or re-rolling, and storing suggestions.
