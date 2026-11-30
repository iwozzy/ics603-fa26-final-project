# F004: Search movies by title

Date: 2026-11-30

Status: Approved by the project owner on 2026-11-30, with scroll retention removed from the navigation requirements. The owner selected approach 1 and agreed to omit future input/action affordances. Design calls below were accepted with this approval.

## Intent and scope

Let a Lumiere user find and recognize a movie by submitting one title. Search the currently configured catalog provider directly, with no LLM preprocessing. TMDB is the only current provider. Show at most seven results in significant provider order, with a thumbnail poster, title, release year, and an overview truncated visually to about one line.

This is a bounded feature across the existing web client and backend, rather than a new search platform. Build on the implemented People search and existing ports-and-adapters architecture.

### Owner decisions

- Implement the typed single-title path. Pasted movie-list notes and attached photos will have their own extraction and search flows in later features.
- Search through the configured provider; initially use TMDB's `/3/search/movie?query=...` endpoint.
- Return up to seven movies and preserve provider ordering.
- Construct thumbnail URLs using `https://image.tmdb.org/t/p/w92/` plus the returned `poster_path`, with one joining slash.
- Plan Add/Seen Watchlist actions and asynchronous persistence/upsert of movie records separately.
- Omit the note/photo guidance, attachment control, and Add/Seen actions for this increment rather than displaying disabled controls.
- Use a dedicated Movies search alongside People search (approach 1).

### Goals, non-goals, and anti-goals

Deliver working title search, recognizable results, and consistent submission/loading/failure behavior with People search. Preserve useful matches even when optional metadata is missing.

Exclude LLM gateways, image uploads, movie-list parsing, automatic input classification, Watchlist storage or membership, Seen state, movie details, local movie lookup, movie upserts, new workers, and database migrations. A single title entered using ordinary text paste behaves like other field text; pasting does not by itself invoke extraction or dispatch a search. Do not interpret a list as several queries in this feature.

Avoid keystroke searches, hidden retries, result reranking, later-page fetching, removing movies solely for missing optional metadata, and changing existing People/Following/Timeline behavior. Search candidates must not depend on already-persisted movie identities or require valid release dates as Timeline movies do.

## Approaches

1. **Dedicated Movies search alongside People search — selected by the owner.** Add a movie-specific API endpoint, application use case and ports, TMDB adapter, frontend search controller, and compact result view. Reuse the existing guest session adapter/service, shared usage admission instance, provider HTTP client, cache configuration, transport deadline helper, and theme. Some submission-state code will resemble People search, but this keeps the change focused and lets future note/photo flows differ.
2. **Extract a shared People/Movies search framework first — not selected.** Generalize the submission controller and screen structure, with separate result renderers. This could reduce duplication but adds a refactor of working People search before the future movie flows establish what is actually shared.

Do not introduce a generic search framework, future input modes, or placeholder services. Small neutral helpers may be reused or extracted where necessary to avoid misleading cross-feature imports; that is not a redesign of People search.

## Interaction and presentation

Use the supplied [initial wireframe](../../samples/wireframes/F004-search-movies-initial-wireframe.png) and [typed-title results wireframe](../../samples/wireframes/F004-search-movies-typing-results-wireframe.png), with the agreed omissions.

Proposed scoped text sketch:

```text
Search                         Cast & Crew   Movies
                                            ------
Initial / loading:
  [Search for movie titles                   (Search / spinner)]
  Example searches:
  Type a movie title

Results:
  [About time                                         (Search)]
  [poster] About Time
           2013 · The night after another unsatisfactory New Year's party…
  [poster] About Time
           1962 · An entry in the Bell Science animated film series, on the…
  ...up to seven movies in provider order

Empty / failure:
  [Submitted title                                    (Search)]
  (Blank results area.)
```

### Navigation and state (design calls)

- Add the working Movies tab next to Cast & Crew within the existing Search destination at `/`. Keep the sidebar and existing route URLs. First entry and browser reload default to Cast & Crew, preserving today's landing behavior.
- Keep the selected search tab, each tab's independent draft/submitted query/results/phase across tab switches and sidebar visits. Use state owned by the retained Search route; do not introduce persistent storage or an application-level result cache. Exact component ownership is left to the builder.
- Switching tabs or leaving Search performs no automatic search and does not clear completed results. A pending search may finish while its tab or Search is inactive. Returning shows its latest state. Reload starts fresh.
- Keep inactive content out of rendering interaction, the accessibility tree, and keyboard navigation. Switching away clears transient People row selection/action focus, as leaving Search already does, without clearing its query/results or following state. Scope any selection-reset changes so Following behavior is preserved.
- Give the tab controls accessible names, a selected state, visible focus, and standard keyboard navigation. Switching tabs keeps focus on the tab control; it must not move focus into hidden inputs or results. No new movie deep link is required.

### Submission and request lifecycle (design calls inherited from People search)

- Submit only on Enter/Return or activating the search icon. Typing and ordinary text paste do not dispatch requests. Suppress submission during input-method composition.
- Trim surrounding query whitespace on client and server. Accept 1–200 Unicode code points after trimming; preserve internal whitespace, punctuation, case, and accents. Invalid client submissions clear results silently without a request. A completely cleared field returns that tab to its initial state and invalidates pending results.
- Keep draft and submitted query separate. Editing retains the last completed result until another submission; submitting clears it and shows loading. Keep the initial guidance visible during loading, following People search.
- Ignore duplicate submissions of the same trimmed query while it is pending. A different submission cancels the prior client request where possible. Use a submission generation so older success/failure responses cannot overwrite newer results or repopulate a cleared field.
- During loading the field remains editable. Show a spinner for the pending query; enable the search action when the draft differs so another query can be submitted. Preserve input focus after submission while the pane is active; background completion must not steal focus.
- Unmounting the Search route cancels outstanding client requests. Tab/sidebar departure alone does not cancel them. Cancellation after admission does not refund provider allowance.
- Successful empty results and failures leave blank content below the field, stop loading, and do not restore guidance. Add no error, no-results, validation, retry, or refine-query messages and no automatic retry.

### Result rows (design calls)

- Rows are informational, with no click-through, trailer/play control, hover/touch actions, Add/Seen buttons, or Watchlist indicators.
- Show a small portrait poster with a consistent reserved slot. Missing/unusable URLs and image-load errors use a neutral poster placeholder; they do not hide the row. Decorative posters do not duplicate the accessible title.
- Show the title prominently. Allow long titles to wrap rather than losing the distinguishing part of the title.
- Show release year followed by the overview on one secondary line, with a separator only when both exist. Missing year shows only overview; missing overview shows only year; both missing omit the secondary line. Collapse line breaks/whitespace in the displayed overview and use layout-based single-line ellipsis. Retain the complete normalized overview in the API/domain result, rather than imposing a character count on the server.
- Do not invent a release year, substitute the original title for an unusable title, or add placeholder text for missing metadata.
- Match the existing responsive theme and touch/keyboard accessibility. Do not use Timeline's large poster/full-overview row for search.

## API and application contract

Design call: `GET /api/v1/movies/search?query=<percent-encoded-trimmed-query>`, operation ID `searchMovies`.

Successful response:

```json
{
  "query": "About time",
  "movies": [
    {
      "provider": "tmdb",
      "provider_id": 122906,
      "title": "About Time",
      "release_year": 2013,
      "poster_image_url": "https://image.tmdb.org/t/p/w92/ls6zswrOZVhCXQBh96DlbnLBajM.jpg",
      "overview": "The night after another unsatisfactory New Year's party, Tim's father reveals to him that the men in their family have the ability to travel through time."
    }
  ]
}
```

The example overview is abbreviated for this document; the real response carries the full mapped overview. `movies` has zero to seven items. `release_year`, `poster_image_url`, and `overview` are nullable and always present; title is nonblank. Year is an integer from 1–9999 when present. The query is the trimmed submitted query.

Design call: include provider identity as current People search does: `provider: "tmdb"` and a strictly positive safe-integer `provider_id` no greater than `2**53 - 1`. This identifies transient candidates without creating app movie IDs or writing mappings. It does not implement the future selection/persistence contract. No local movie ID, profile state, raw provider payload, release-date requirement, pagination metadata, count, popularity, or scores enter this response.

Expose no client-controlled provider, page, limit, language, adult-content, or ranking parameters. The configured backend adapter resolves provider selection; no provider-switching UI or new provider framework is needed.

Validate the contract using inbound Pydantic schemas, update committed OpenAPI, and generate frontend TypeScript and runtime Zod schemas through existing tooling. Keep generated transport names private to the frontend HTTP adapter and map snake_case into app-owned frontend types.

### Failure and cache behavior

- Return `200` for successful searches, including an empty list. Every search-operation failure returns empty-body `500` with `Cache-Control: no-store`, matching People search. This covers missing/invalid queries, guest resolution, admission rejection, provider/response problems, and deadline/internal failures. Extend the route-specific validation handling and OpenAPI response cleanup so the new operation does not accidentally return FastAPI `422`.
- Every `200` carries `Cache-Control: private, max-age=<existing configured search cache lifetime>`, default 300 seconds. Reuse the existing setting. Omit `Vary: Cookie` because the result contains no profile-owned data; search responses do not set cookies.
- Let the browser HTTP cache work normally. Add no backend result cache, query cache, localStorage, service-worker search cache, forced revalidation, or cache-busting URL fields. Cached results do not require provider calls or allowance when served without an API request.
- Reuse the shared frontend guest session adapter and its bootstrap/recovery behavior. Bootstrap completes before API dispatch; failure ends silently. Do not automatically redispatch a failed movie search. An explicit later submission can revalidate the session.
- Client network failures, malformed responses, and deadline expiry use the same blank presentation as HTTP failures.

## Provider translation and eligibility

Use a movie-specific TMDB adapter behind a provider-neutral movie catalog port. Request `/3/search/movie` once with only `query`, relying on provider defaults for optional parameters, including page one. TMDB documents this endpoint as title search with a required query and a default first page. Do not issue detail/credits requests or fetch later pages to fill the list.

1. Require a top-level object with a list-valued `results`. Malformed JSON or envelope is a provider failure; an empty list is successful.
2. Inspect records in order. A valid record has a strictly positive safe-integer ID, excluding booleans/coerced strings, and a string `title` whose trimmed value is nonblank. Skip invalid records without failing the page.
3. Optional fields are tolerant: missing, blank, or malformed poster/date/overview values become null. Extra fields are ignored. A movie is eligible even if all three display fields are absent.
4. Trim the displayed title and overview. Parse a release date only if it is a real calendar date in exact `YYYY-MM-DD` format, consistent with existing filmography mapping. Derive its year; otherwise use null. Do not exclude undated or future movies, or impose Timeline's eligibility rules.
5. Validate poster paths consistently with existing TMDB image-path handling; normalize only the joining slash when constructing the specified `w92` URL. Clients receive complete URLs.
6. Select up to the first seven valid records from the first page. Preserve the sequence without sorting, deduplicating, or adding filters based on popularity, adult flags, dates, overview, or poster completeness. Provider defaults still apply to the upstream request.

The adapter owns vendor DTO parsing/translation; the application owns the seven-result/first-page policy. A page whose records are all invalid returns a successful empty result. Provider IDs remain transient values and do not imply local catalog presence.

## Runtime boundaries and shared controls

### Backend

Add movie-search domain candidate/result types, an application search port/use case and catalog port, an HTTP router/schema, and the TMDB adapter. Wire them in the existing bootstrap/HTTP services. The use case normalizes the query, admits/charges once through the **same UsageAdmissionService instance** used by People search and filmography hydration, searches the provider, and selects the results. It has no movie repository, persistence queue, hydration dependency, or catalog write operation.

Design call: share existing global/guest/IP minute, daily, and total allowance counters. The existing stored feature keys are named `people_request` and `people_provider` but already cover hydration calls; reuse them for movie search too. Do not create separate movie budgets, rename counters, or migrate historical usage. Document that these are shared provider allowances despite legacy names.

Admission remains local with the existing asynchronous usage-counter writer. Invalid input and rejected admission cause no provider call; admitted failures/cancellations keep their charges. Reuse existing startup/readiness/shutdown ownership and the single-backend-process constraint. Usage persistence continues; the exclusion is specifically movie content persistence. No request-owned database transaction spans provider I/O.

Reuse the configured TMDB HTTP client and its bounded pool, timeouts, no redirects, and disabled automatic retries. Keep movie search aligned with People search's five-second provider deadline and 1 MiB decompressed response cap, seven-second outer HTTP response deadline, and eight-second frontend deadline covering bootstrap/request/parsing. Do not route it through hydration's separate rate/cooldown/retry dispatcher.

### Frontend

Add movie-specific app-owned candidate/result types, repository port, stateless search use case, HTTP repository/mapper, and UI controller/context/result views. Compose them using the same existing session adapter. Add only the Search tab composition needed to present both working searches; keep existing People results/following integration.

Search state belongs to the UI adapter/retained route, not the stateless use case, generated schemas, or production HTTP repository. Dependencies remain inward; core code does not import React, provider adapters, bootstrap, HTTP, or generated schemas. Use fakes for focused behavior tests rather than production containers.

### Observability

Extend existing safe service/HTTP/catalog boundary instrumentation to distinguish movie searches (for example, `movies.search` and `http.movies.search`). Keep selected/invalid counts, safe status/failure categories, and durations through the existing allowlist. Telemetry must not gate search and must not record queries, titles, overviews, image paths/URLs, raw payloads, or raw exceptions. Preserve existing People telemetry behavior.

## Verification required for implementation

Use the committed [TMDB movie fixture](../../samples/api/tmdb/v3/search/movie.json) and focused malformed/incomplete variants; ordinary verification requires no live provider access.

- Confirm the fixture yields its first seven records in order, with the first two distinct About Time movies from 2013 and 1962, and the null-poster movie retained. Assert title, derived years, complete overviews, identity, and exact `w92` URLs.
- Cover invalid IDs/titles, booleans/string IDs, missing optional fields, malformed dates/paths, extra fields, individual invalid records, all-invalid/empty pages, malformed envelopes, failed/oversized/late responses, and no later-page fetches or hidden retries. Include a response with unusable early records to prove later valid records fill the seven slots without changing order.
- Verify normalized query encoding, no keystroke dispatch, explicit Enter/icon submission, composition handling, loading/guidance, duplicate suppression, changed-query supersession, clear/unmount cancellation, late success/failure rejection, blank failures/empty results, poster fallback, and layout ellipsis with missing metadata separators.
- Verify both search tabs remain independent across switches; switching/sidebar visits dispatch no new searches, retain selected tab/drafts/results, and allow background completion without stealing focus. Inactive controls cannot receive keyboard or accessibility focus. Clearing one tab leaves the other intact. Reload starts fresh on Cast & Crew.
- Cover People row touch selection reset on tab departure, existing Follow actions, and existing sidebar/Search retention behavior so tab composition does not regress them.
- API checks cover `200`/`500`, cache headers including empty/error responses, default validation cleanup, runtime schemas, guest bootstrap/failure, deadlines, and one shared allowance charge per admitted provider attempt. A focused mixed People/movie/hydration admission test proves shared quotas; movie search does not enqueue catalog writes or change movie/credit rows.
- Extend the existing end-to-end TMDB fixture server with an independent movie-search fixture/scenarios/call counts while preserving People and filmography scenarios. Exercise the full browser-to-backend-to-provider-fixture path, first-seven ordering, navigation/state, failures, and private browser-cache reuse without changing existing cache assertions. Use the existing opt-in short-lifetime cache-expiry tooling if expiry coverage needs extending.
- Run relevant backend and frontend suites, lint/type/dependency-boundary checks, OpenAPI/generated-artifact consistency checks, web export, focused end-to-end coverage, and existing People/navigation regressions. This design-writing task does not run product tests or make product changes.

## Calls left to the builder

Choose exact module/component names, whether a small provider-neutral query or TMDB field helper needs extraction, safe state ownership within the retained Search route, accessible tab mechanics, thumbnail dimensions, responsive spacing, test organization, and documentation placement beyond this spec. Preserve the contracts and behavior above. No dependencies or infrastructure are expected to be necessary.

The next step is a separate implementation plan using the writing-plans skill. The owner will review the plan and choose an execution method before product implementation.

## References

- [Existing People search architecture](../../architecture/search-people.md) and [F001 design](2026-11-13-F001-search-people-design.md), with their subsequent amendments.
- [Retained sidebar/Search behavior](2026-11-26-sidebar-screen-retention-design.md).
- [Configurable browser cache lifetime](2026-11-15-configurable-search-cache-design.md).
- [Current asynchronous usage accounting](2026-11-15-memory-usage-accounting-design.md).
- [Timeline design](2026-11-25-F003-timeline-design.md) for existing shared admission and separate persisted movie eligibility.
- [TMDB movie search reference](https://developer.themoviedb.org/reference/search-movie), checked 2026-11-30: required query, optional filters, default page one.
