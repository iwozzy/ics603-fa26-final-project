# F007 refinement 1: Validated titles from pasted notes

Date: 2026-12-04

Status: Draft for owner review. Calls marked "design call" were made during design and are open to correction.

Builds on [F007: Movie title text extraction in movie search](2026-12-04-F007-search-movie-title-text-extraction-design.md). Everything in that design stays unless this document changes it.

## Intent

F007 shows the user the raw titles an LLM extracted from a pasted note. These titles are unverified and the user can't act on them. This refinement checks those titles against TMDB and shows the real catalog movies they match, as ordinary movie result rows with the standard **Add +** and **Seen?** actions ([wireframe](../../samples/wireframes/F007-search-movie-title-text-extraction-validated-titles-output.png), [sample note](../../samples/input/search-note-1.md)).

It is the next step toward letting users quickly bring the movies they have already tracked elsewhere into Lumière. The raw extracted titles are still returned, in a new response field, because later refinements will use them.

## Goals

- A pasted-note movie search returns up to 7 **validated** movies: for each of the first 7 extracted titles, the top TMDB search result, in the order the LLM returned the titles.
- Titles whose TMDB search fails, is rejected by quota, or returns no results drop out. The rows that remain are deduplicated by TMDB id, keeping the first.
- Rows render and behave exactly like typed movie search rows (poster, year, overview, Add +, Seen?).
- The response also carries `extracted_titles`: the first 20 cleaned extracted titles, unused by the frontend for now.
- The whole interaction stays one `GET /api/v1/movies/search?query=…` from the frontend, submitted as today.
- Every TMDB request in the application (People search, typed Movie search, note title searches, filmography hydration), across all users and background work, passes one shared gate that holds the TMDB limits: at most 10 request starts per second and at most 10 in flight, with the existing 429 cooldown.
- Every TMDB search saves its **full** returned results page in the background, wherever the search started: People search, typed Movie search and note title searches.

## Non-goals

- Displaying `extracted_titles` or doing anything else with them in the frontend.
- Backfilling: when misses or duplicates leave fewer than 7 rows, title 8 onward is not searched.
- Priority between interactive searches and background work at the gate.
- Making TMDB use cases unaware of the gate (the owner expects this later; for now use cases call it explicitly).
- Changing the composer, note detection (> 30 code points), the LLM adapter's model, instructions or output mode, or the `llm_provider` budgets.
- Changing how many rows typed People or typed Movie search return (still at most 7).

## Anti-goals

- Any TMDB request that bypasses the shared gate.
- Losing the validated rows that did succeed because a single title failed.
- Showing or persisting unverified titles as movies.
- Leaking note content or extracted titles into telemetry, logs or error responses.
- Calling a live LLM or live TMDB from automated tests.

## Owner decisions

- One GET request; the backend does extraction, the per-title TMDB searches and assembly.
- Search the first 7 extracted titles, in LLM order. Keep only each search's top result. Keep LLM order in the response even though searches finish out of order.
- Per-title searches are admitted and charged like typed searches (`people_provider` daily/total caps for global, guest and IP, plus the shared per-minute request limit) and pass the shared TMDB gate.
- Failed or empty per-title searches drop out; that is not an error.
- Deduplicate the assembled rows by TMDB id before returning them.
- The extraction may yield more than 20 titles; `extracted_titles` returns the first 20 (after the existing cleaning).
- Save all TMDB search results, not just the 7 shown, for every TMDB search, regardless of where it was initiated.
- Approach A for the gate (below).
- When the gate is busy (10 in flight, rate window full, or 429 cooldown), callers wait in one first-come line, with no priority classes. Interactive searches wait until their own request deadline. All TMDB requests currently serve a user in some way, so there is nothing to prioritize yet.
- The note search must fit its deadlines. Lowering the LLM timeout (for example to 20 s) or raising deadlines are both acceptable.
- First-iteration code that is no longer needed (unverified title rows) is removed.

## Approaches

**A. Generalize `ProviderDispatch` into the shared TMDB gate and route every TMDB operation through it (selected).** The existing application-layer dispatcher (10 starts per second, 10 in flight, 429 cooldown, shutdown stop, quota check and charge in the same event-loop turn as the provider call) becomes generic over the operation's result type. People search, typed Movie search, note title searches and filmography hydration all call it, and all TMDB adapters report 429s to it. It reuses proven code, keeps the rules in the application layer where fakes can test them, and today each TMDB adapter operation is exactly one HTTP request, so counting operations counts requests. Trade-off: a new TMDB use case has to remember to use the gate. An architecture test should enforce this.

**B. Rate-limiting transport on the shared TMDB HTTP client — not selected.** It can't be bypassed and counts actual requests, but the limits would hide inside an adapter. Quota would have to be charged before waiting (a search that times out in line still pays), and hydration's dispatch logic would have to be split apart.

## Design

### Backend flow

```
GET /api/v1/movies/search?query=<note>
  router: normalize → resolve guest → is_note_query?  (unchanged)
    yes → SearchMovieNote.execute
      1. admit + charge llm_provider (unchanged)
      2. extract titles (LLM, 20 s request timeout)
      3. clean titles; extracted_titles = first 20
      4. for each of the first 7 titles, concurrently:
           gate.run(context, catalog.search_first_page(title))   # charges people_provider at start
           → full results page, or "dropped" on failure / quota / empty
      5. enqueue one movies batch: every movie from every successful page
      6. rows = top result of each successful page, in title order, dedupe by provider_id (first wins)
      → SearchMovieNoteResult(query, movies=rows, extracted_titles)
    no  → SearchMovies.execute (now via the gate; saves the full page)
```

### `SearchMovieNote` (application use case)

- Dependencies: `MovieTitleExtractor`, `UsageAdmission` (for the LLM charge only), `MovieCatalog`, the shared TMDB gate, `MoviesPersistenceQueue`, `Clock`.
- The LLM charge, extraction and failure sanitization behave as now: LLM quota exhaustion or extraction failure is an empty `500`.
- Repeated titles within the first 7 are each searched and charged; the resulting rows are deduplicated by TMDB id (design call: at most a few extra quota units, and output is correct).
- Per-title query: each cleaned title goes through `normalize_movie_query`. A title it rejects drops out without a TMDB call (design call).
- The 7 searches run concurrently, each through `gate.run`. One title's failure (any non-cancellation exception, including `SearchFailed("quota")` from admission at the gate) drops that title and cancels nothing else. Cancelling the request cancels all outstanding searches; searches already started keep their charge, as typed search does.
- Phase deadline (design call): the TMDB phase as a whole is bounded at 10 s. When it expires, searches still waiting at the gate or in flight are cancelled and drop out, and the response is built from what finished. Together with the 20 s LLM timeout this stays under the 35 s outer deadline, so a busy gate costs some rows rather than the whole response.
- All 7 dropping out is still a `200` with `movies: []` and the `extracted_titles` (blank UI, as with an empty extraction).
- Persistence: one combined `MoviesPersistenceQueue.enqueue` with every movie from every successful page (up to 7 × 20 rows), only if non-empty; enqueue failure never gates the response, as today. In-batch duplicates are already handled by the repository (first wins).
- Response rows: the first movie of each successful, non-empty page, in title order, deduplicated by `provider_id` keeping the first occurrence.
- Domain result: `SearchMovieNoteResult(query, movies: tuple[MovieSearchCandidate, ...], extracted_titles: tuple[str, ...])`. `ExtractedMovieTitle` is removed or reduced to whatever cleaning needs (builder's call).
- Ordering, drop-out, dedupe and "top result" selection are pure logic; put them in a domain function so they can be unit-tested without async.

### Shared TMDB gate (generalized `ProviderDispatch`)

- `run(context, operation) -> T`, generic over the result type, with the existing behavior: wait for rate window, in-flight capacity and 429 cooldown; check the shutdown deadline; then admit and charge `people_provider` and enter the operation in one event-loop turn; release capacity in `finally`.
- Waiting is first-come with no priority. A caller whose request deadline expires while waiting is cancelled and is not charged (admission happens only at start).
- One instance, built in `bootstrap.py` and shared by `SearchPeople`, `SearchMovies`, `SearchMovieNote` and `HydrateFilmography`. Limits stay at 10/s and 10 in flight.
- 429 handling covers all TMDB adapters: the movie and people search adapters detect `429`, parse `Retry-After` (reuse the filmography parser), report it to the gate, and fail as they do today. The throttle signal needs a provider-neutral type instead of `HydrationThrottled` (for example a `ProviderThrottled` base that `HydrationThrottled` extends). Exact shape is the builder's call. Hydration's retry behavior must not change.
- Typed searches now admit at the gate instead of directly. Their outcomes are unchanged except that under load they may wait, bounded by their 7 s request deadline.
- Waiting must be strictly first-come. Today waiters poll an event and sleep, so arrival order isn't guaranteed. Make the line an explicit FIFO (design call; covered by a test).
- Shutdown: the gate's `stop_at` must now also cover searches. Wire it from whichever lifecycle owns shutdown so new starts are refused during drain (builder to place). Today a refused start raises `CancelledError`. A refused per-title search must drop out like any other failure and must not cancel the whole note request, so refusal needs a signal distinct from real request cancellation (design call; shape is the builder's). Hydration's shutdown behavior must not change.
- Name and module are the builder's call (for example `application/tmdb_gate.py`, `TMDBGate`).
- Enforcement: add an architecture test that every use case depending on a TMDB catalog port (`PeopleCatalog`, `MovieCatalog`, `FilmographyCatalog`) also depends on the gate. Mechanism is the builder's call.

### Saving full result pages

- `SearchPeople` and `SearchMovies` enqueue every candidate the catalog returned (one TMDB page, up to 20), but still return only the first 7.
- `SearchMovieNote` enqueues every movie from every successful page (above).
- The writers already upsert a batch in one statement and bound the queue by batch count, so no writer change is expected. The TMDB adapters' diagnostic `report(min(len, 7), …)` stays as is or is adjusted by the builder; it does not affect saving.

### Deadlines

- LLM request timeout: 30 s → **20 s** (`REQUEST_TIMEOUT_SECONDS` in the extractor adapter).
- Outer server deadline for note searches: unchanged at 35 s. Frontend note deadline: unchanged at 40 s.
- Typed searches: unchanged (7 s server, 8 s frontend), now including any wait at the gate.

### API contract

`SearchMoviesResponse`:

- `movies`: list of `MovieSearchCandidateResponse`, max **7** again (revert `MAX_MOVIE_ROWS` 20 → 7).
- `MovieSearchCandidateResponse`: `provider` and `provider_id` are **non-null** again (revert the first iteration's loosening). Other nullable fields stay as before F007.
- New required `extracted_titles: list[Nonblank]`, max 20. It is `[]` for typed searches (design call: one schema for both flows, required field so clients never see it missing).

Regenerate `openapi.json` and the frontend's generated TypeScript/Zod definitions. The router maps both result types into this schema. `note_response` becomes a mapping of real candidates plus `extracted_titles`.

### Frontend

- Remove the first iteration's unverified-row support: `ExtractedMovieTitle`, the `MovieSearchItem` union and `isCatalogMovie` in `domain/movie-search.ts`; the null branch in `movie-search-mappers.ts`; the no-actions branch and its comment in `MovieSearchResults.tsx`. `MovieSearchResult.movies` returns to `MovieSearchCandidate[]`.
- The mapper accepts `extracted_titles` through the generated schema but does not carry it into the app type (design call: nothing uses it yet).
- The mapper tolerates a missing `extracted_titles` (treat it as `[]`). Typed responses are browser-cached for up to 5 minutes (`private, max-age=300`), and copies cached before the deploy lack the field. A strict parse would blank those searches (design call).
- Note searches keep the 40 s deadline and the existing spinner. No other UI change; rows look like the wireframe.

### Failure and empty behavior

| Situation | Result |
|---|---|
| LLM quota exhausted, extraction fails or times out | Empty `500`, `no-store` (unchanged) |
| Extraction returns no titles | `200`, `movies: []`, `extracted_titles: []` |
| Some title searches fail, are over quota, time out at the phase deadline, or return nothing | Those titles drop out; `200` with the rest |
| All title searches drop out | `200`, `movies: []`, `extracted_titles` populated |
| Outer 35 s deadline | Empty `500` (should not occur given 20 s + 10 s) |

### Consequences to accept

- One note search charges 1 `llm_provider` unit and up to 7 `people_provider` units, and up to 8 units of the guest's per-minute request limit. Small guest caps produce fewer rows rather than errors. Production cap values are a configuration matter.
- A 429 from any TMDB call pauses every TMDB call in the app for at least 60 s. Typed searches during that time fail at their deadline, and note searches return no rows.
- Saving full pages grows the `movies` table with results nobody was shown.

### Observability

- Keep the `movies.search_note` safe span. Allowlisted counts only, for example `selected_count` (rows returned), `extracted_count`, `searched_count`, `dropped_count`. Exact set is the builder's call. No titles or note content.
- Per-title TMDB calls are already observed by the catalog adapter's existing metrics/spans.
- Gate wait time and 429 cooldowns: a count or duration attribute is welcome but optional (builder's call).

### Testing

- Domain: assembly function. Order kept with out-of-order completion, drop-outs (failure, empty page), dedupe keeps the first, top result only, at most 7.
- `SearchMovieNote` with fakes: only first 7 titles searched; `extracted_titles` capped at 20 from a longer extraction; per-title failures and quota rejections drop out without failing the rest; phase deadline drops stragglers; one combined enqueue of all page movies; LLM failure still `500`; cancellation propagates.
- Gate: generic results; first-come waiting; 10/s and 10 in-flight limits shared across mixed callers (search + hydration); 429 from movie and people adapters triggers cooldown; no charge for callers cancelled while waiting; shutdown refusal.
- `SearchPeople` / `SearchMovies`: enqueue the full page, return the first 7, admit through the gate.
- Adapters: movie and people search report 429 with `Retry-After`.
- Architecture test for gate usage.
- API: note response shape (non-null provider ids, ≤ 7 rows, `extracted_titles` ≤ 20), typed response has `extracted_titles: []`.
- Frontend: mapper with the restored strict schema; note results show Add + / Seen?.
- E2E: update `search-movie-note.spec.ts`. The LLM fixture returns the sample titles; the TMDB fixture answers `/3/search/movie` per title (including a miss and a duplicate). Assert rows in note order with actions, and that Add + works. `compose.test.yaml` sets `LUMIERE_SESSION_PROVIDER_DAILY/TOTAL` to 5, which a 7-title note search exceeds. Raise them, or isolate the note test's guest, without weakening existing quota tests (builder's call).
- Update `docs/architecture/search-movies.md` (and the people search architecture note for full-page saving).

## Left to the builder

- Names and modules for the gate, the throttle type and the assembly function.
- How per-title concurrency is expressed (tasks, `gather` with exception capture, etc.), as long as one title's failure doesn't cancel the others and request cancellation cancels all.
- Where the gate's shutdown stop is wired.
- The architecture-test mechanism.
- Extra allowlisted telemetry counts.
- How the e2e quota caps are handled.
