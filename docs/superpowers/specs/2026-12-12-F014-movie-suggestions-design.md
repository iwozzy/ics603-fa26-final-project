# F014: Movie suggestions

Date: 2026-12-12

Status: Approved by the project owner on 2026-12-12. The owner chose approach 1, no filtering of suggestions against the guest's lists, silent failures that leave a blank tab, `retries=0`, one cast per visit, the same focus handling for a row that leaves Saved as for Remove, suggestion rows that stay after an action, and no spoken line from Lumière yet. Calls marked "design call" were made during design and are open to correction.

## Intent

Lumière, the app's gentlemanly, film-loving android, suggests three movies the guest might like. The suggestions are based on the cast and crew the guest follows, the movies they have saved, and the movies they have seen. This is a playful discovery feature. Pressing a wand casts a small spell, and the movies that come back can be added or marked seen like any search result ([wand wireframe](../../samples/wireframes/F014-movie-suggestions-wireframe.png), [results wireframe](../../samples/wireframes/F014-movie-suggestions-results-wireframe.png)).

It reuses the F007/F008 extraction pipeline in shape: an LLM agent returns titles, each title is validated on TMDB, and the top result per title is shown. The agent instructions and input format come from the existing suggestion eval (`backend/evals/experiments/movie_suggestions.py`, `backend/evals/movie_suggestions.py`).

## Goals

- The Watchlist screen gains three sub-tabs, **Saved**, **Seen** and **Suggested**, presented like the Search screen's **Cast & Crew** / **Movies** tabs. Saved is selected on a fresh load.
- Saved lists watchlist movies not marked seen. Seen lists watchlist movies marked seen.
- Suggested shows a wand. Pressing it plays a short spell animation that continues as the loading indicator while one suggestion request runs. When the results arrive, the wand fades out for good and up to three movie rows appear.
- Suggestion rows look and act like Movies search rows: **Add +** and **Seen?**, becoming **Added** and **Seen ✔**. Rows stay in place after an action.
- Suggestions last for the visit: they survive switching sub-tabs and visiting other screens. A page reload discards them and shows the wand again. Movies the guest added or marked seen appear under Saved or Seen as usual.
- Each cast is charged against the `llm_provider` budget, exactly as a note or photo search is.

## Non-goals

- Lumière saying anything (a spoken line, persona text, or explanations of why each movie was picked). The owner likes the idea for later.
- Filtering suggestions against the guest's watchlist or seen list. The owner's evals show the model already avoids them. This is a possible future improvement.
- Casting more than once per page load, re-rolling, or storing suggestions on the server or in browser storage.
- Retrying on failure, error messages, or toasts.
- Changing the eval harness or the suggestion eval.

## Anti-goals

- Any change to note or photo search behavior, results, deadlines, or budgets after the shared TMDB step is extracted.
- The guest's follows, titles, or suggested titles appearing in telemetry, logs, or error responses.
- Calling a live LLM from automated tests.
- Letting the browser choose what goes into the prompt.

## Owner decisions

1. **Approach 1** (below).
2. **Agent.** A new Pydantic AI agent beside the note and photo agents.
   - The model comes from `LUMIERE_AI_LLM_SUGGESTION_MODEL`, which is required and has no default. Startup fails without it. The intended value is `openai-chat:gpt-oss-120b`.
   - The instructions are fixed, verbatim:

     ```
     Help the user discover new movies to watch.
     Take into account the cast & crew they are following, the movies they've seen,
     and the movies they've saved to their watchlist, supplied as JSON.
     Suggest exactly 3 distinct movies that fit their interests while allowing for
     discovery. Exclude every movie in their seen and watchlist lists.
     Return only the movie titles in the required output schema, without commentary.
     ```

     These match `BASELINE_INSTRUCTIONS` in `backend/evals/experiments/movie_suggestions.py`. Add a keep-in-step comment, as the other agents have.
   - Prompted output (`PromptedOutput(list[str])`) with the explicit profile that disables JSON modes, a 20 s `request_timeout`, `retries=0`, and SDK `max_retries=0`. It uses the same gateway base URL and key and the same `openai-chat:` prefix validation as the other agents.
3. **Prompt.** The user prompt is a JSON object with exactly the eval's shape and key order: `{"following": [...], "watchlist": [...], "seen": [...]}`.
   - `following`: the names of the people the guest follows.
   - `watchlist`: the titles of saved movies not marked seen.
   - `seen`: the titles of saved movies marked seen.
   - The server builds this from the database. The request carries no body.
4. **After the agent.** Clean the titles as extraction does, then validate the first three on TMDB with the same concurrent step and phase deadline as extraction. Take each title's top result, drop repeats, and queue the rows for the catalogue (needed so **Add +** can save them). Return what is left, between zero and three movies. Nothing is filtered against the guest's lists.
5. **Failures are silent.** A failed cast leaves the Suggested tab blank: the animation ends, nothing appears, and the wand does not return until a reload. Failures include a model error or timeout, an exhausted quota, an HTTP failure, and zero validated movies. The charge is not refunded, as with extraction.
6. **One cast per visit.** Once a request is sent, the wand cannot be pressed again until the page is reloaded. On results, the wand fades out. The owner's reasoning: with unchanged inputs, the model would very likely return the same movies.
7. **Saved and Seen actions.** Saved rows offer **Remove** and **Seen?**. Seen rows offer **Remove** and **Seen ✔**. Pressing **Seen?** on Saved takes the row off Saved, so focus uses the same rule as **Remove** (it moves to the list fallback, and returns to the row if the request fails). Design call: the reverse, **Seen ✔** on Seen, also takes the row away, so it uses the same rule.
8. **Suggestion rows stay after an action**, like Movies search rows. They offer no Remove.
9. **Nobody is blocked from casting.** A guest with no follows and an empty watchlist can cast, and so can a guest whose watchlist is full. With a full watchlist the rows show no buttons, as in Search today. No owner objection was raised.

## Approaches

1. **Chosen: a new suggestion use case beside extraction, sharing the TMDB step.** Add a `SuggestMovies` use case, a `MovieSuggester` port with a Pydantic AI adapter, and `POST /api/v1/movies/suggestions`. Move the concurrent "search each title, keep the top result" step out of `SearchMovieExtract` into a shared application helper that both use cases call. Extraction keeps its behavior. This costs more new files and a refactor of extraction. It gives suggestions a clear endpoint and use case, keeps the prompt server-side, and gives both features one validation path.
2. **Rejected: teach `SearchMovieExtract` a third input kind.** Less code, but its result and endpoint rules are built around extraction (the echoed query, `extracted_titles`, partial-result caching). Suggestions would inherit fields that mean nothing for them, and the class would handle two features.
3. **Rejected: the browser sends its follows and watchlist.** This saves one database read, but it lets any client put arbitrary text of any length into a paid model call. The saved read is negligible next to a 20 s model call.

## Backend design

### Endpoint

`POST /api/v1/movies/suggestions`, operation `suggestMovies`.

- No request body. It resolves the guest from the cookie, the same way every endpoint does.
- Same-origin check, as photo search has (the call is charged).
- `Cache-Control: no-store` on success and failure.
- Success is `200` with `SuggestMoviesResponse`: `{"movies": [MovieSearchCandidateResponse, ...]}`, with at most 3 entries. Reusing `MovieSearchCandidateResponse` lets the frontend reuse its movie mapper and row. An empty list is a valid success.
- Every failure is an empty `500`, as with search. OpenAPI documents only `200` and `500`.
- **Deadline (design call):** the HTTP deadline middleware (`adapters/inbound/http/errors.py`) gives unlisted API paths 7 s, which is too short. Give this path its own 35 s deadline, the same as note search: 20 s for the model plus 10 s for TMDB validation, with margin.
- **Path collision (design call):** `/api/v1/movies/suggestions` starts with `MOVIE_DETAILS_PREFIX` (`/api/v1/movies/`). The error handlers and the deadline routing must match the suggestions path explicitly, before any prefix check, so it never gets the details failure category or deadline. Register the route before `GET /api/v1/movies/{movie_id}`, as the search routes are. The details route is `GET`-only and its id is an integer, so a `POST` to `suggestions` cannot bind to it, but a test should prove this.
- Regenerate `openapi.json` and the frontend's generated client.

### Use case: `SuggestMovies`

The order is: read preferences, charge, call the model, validate, queue, return.

1. **Read preferences** from the database in one unit of work: the followed people and the watchlist. Design call: reuse the profile unit of work and its two existing reads (`list_people`, `list_movies`), the same pair `GetProfile` runs. Count round trips (the dev database is on a slow link). A read failure fails the request before any charge.
2. **Charge**: `admission.admit_and_charge(context, now, budget="llm_provider")`, as extraction does. An exhausted budget fails the request.
3. **Suggest**: build the prompt (decision 3) and run the agent. Any model failure becomes `SearchFailed("provider")`. Cancellation propagates.
4. **Validate**: clean the titles (`clean_extracted_titles`), take the first `MAX_SUGGESTED_TITLES = 3`, and run the shared TMDB step through the provider gate within the same 10 s phase deadline. Assemble with `assemble_note_movies` (top result per title, in title order, without repeats). Design call: rename these helpers to neutral names if they move. The behavior must not change.
5. **Queue** the rows with `MoviesPersistenceQueue.enqueue`. A queue error never fails the request.
6. **Return** the movies. There is no `complete` flag, because nothing is cached.

### Configuration

Add `ai_llm_suggestion_model: str` to `config.py`, covered by the existing `openai-chat:<model-id>` validator. Wire it everywhere `LUMIERE_AI_LLM_PHOTO_MODEL` is wired:
- `bootstrap.py`
- `compose.yaml`: `${LUMIERE_AI_LLM_SUGGESTION_MODEL:?supply an openai-chat:<model-id> suggestion model}`
- `compose.test.yaml`: `openai-chat:fixture-suggestion-model`
- `.env.example`
- the unit test conftest and every test that constructs `Settings` directly

Design call: build the suggestion agent from the same `AsyncOpenAI` client as the extraction agents. It lives in a sibling adapter package (`adapters/outbound/clients/llm_suggestions/`) and reuses `build_title_agent`'s model and profile construction. Whichever object owns the shared client closes it once.

### Telemetry

- A service span `movies.suggest` records `movie_count` and a finite `failure_category`, and `deadline` on timeout. It never records names, titles, or prompt content. The HTTP span is named `http.movies.suggest`.
- Agent instrumentation already runs with `include_content=False`, so prompts and outputs are never exported. Add a test like `tests/unit/test_note_agent_telemetry.py` proving that no follows or titles appear in spans.

## Frontend design

### Watchlist sub-tabs

- A `WatchlistTabs` component mirrors `SearchTabs`: the shared `TabBar` with `Saved` / `Seen` / `Suggested`, `idPrefix="watchlist"`, and `size="large"`. Panels are hidden with `display: none` and the same accessibility attributes as `SearchScreen`.
- The Watchlist route is already a retained singular screen, so the selected sub-tab and the suggestion state survive navigation as local state. A reload starts on Saved.
- The profile refresh on focus is unchanged.
- **Saved** renders the projected watchlist filtered to `!seen`. **Seen** renders it filtered to `seen`. Both keep the existing release-date order and the existing `RevealActionList` in `membership` mode. `restoreFocusAfter` returns true for **Remove** and for the seen toggle, since both now take the row away. An optimistic toggle moves the row immediately, and a failed request restores it on its original tab.
- Empty Saved, Seen, or blank Suggested panels show nothing, as Watchlist and Search do today.

### Suggested panel

State machine, held by a `useSuggestMovies` hook in the retained screen:

```
idle (wand) --press--> casting (spell animation) --movies>0--> results (wand fades out, rows)
                                                 --empty or failure--> blank
```

- **Client timeout (design call):** `withDeadline` in `transport.ts` gives up after 8 s by default. The suggestion repository passes a `SUGGEST_MOVIES_DEADLINE_MS = 40_000`, matching note search's `NOTE_SEARCH_DEADLINE_MS`, so the browser outlasts the server's 35 s deadline.
- The press sends the request immediately. A request that finishes while the guest is on another sub-tab or screen still lands. Unmounting (a reload) aborts it.
- Results render through the same component and actions as `MovieSearchResults`. Design call: extract its `actionsFor` logic or reuse the component directly.
- **Wand:** a button with an accessible name. Design call: "Ask Lumière for suggestions".
- **Spell animation:**
  - The wand makes a short swish, as if casting.
  - Warm-coloured sparks (golds, ambers, soft oranges) then come off the tip, drift down, and fade, looping calmly until the request ends.
  - On results, the wand and sparks fade out (about 300 ms), then the rows appear.
  - On a blank result, they fade out the same way and nothing replaces them.
  - With reduced motion, skip the swish and particles and use a slow colour shift on the wand, following `LoadingPulse`'s `useReduceMotion` pattern. The panel is marked busy while casting, and screen readers are told it is loading.
  - Exact timing, particle count, and colours are left to the builder. The feel should be calm and playful, not flashy.

## Testing

- **Backend unit tests:**
  - prompt shape and order from fake follows and watchlist (seen and unseen split);
  - read before charge, and charge before the model call;
  - a model failure becomes `SearchFailed`;
  - only the first three titles are searched;
  - de-duplication;
  - a queue error is ignored;
  - zero movies is a success;
  - config requires and validates the new model;
  - the refactored extraction keeps its existing tests green, unchanged.
- **API tests:** `200` shape, empty list, `500` contracts, `no-store`, origin and cookie checks, the 35 s deadline routing, and OpenAPI with `suggestMovies` documenting only `200`/`500`.
- **Integration tests:** the suggestion agent against a mock transport, with prompted output parsing and `openai-chat:` validation, as `tests/integration/clients/test_llm_titles.py` does.
- **Telemetry tests:** span names and attributes, and no content.
- **Frontend tests:**
  - tab switching and the default tab;
  - Saved/Seen filtering;
  - a toggle moving a row between tabs, with focus restore and failure restore;
  - the suggestion state machine, including results, blank, failure, a press while casting, and retention across blur and refocus;
  - suggestion row actions matching Search;
  - reduced motion.
- **Fixture-provider e2e** (the fixture `/v1/chat/completions` already returns scenario titles):
  - cast and get three rows;
  - Add + from Suggested appears on Saved;
  - Seen? appears on Seen;
  - results survive a sidebar round trip;
  - a reload shows the wand again and keeps added movies on Saved;
  - an LLM failure leaves a blank panel with no wand;
  - Seen? on Saved moves the row to Seen with focus on the list fallback.
- Update `docs/architecture/watchlist.md` and add an F014 architecture section when the feature lands.

## Left to the builder

Animation craft within the brief above, file and component names, whether the TMDB step becomes a function or a small class, and how the shared LLM client's lifetime is arranged, as long as it is closed once.
