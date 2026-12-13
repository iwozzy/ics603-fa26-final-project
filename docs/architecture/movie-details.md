# F011 movie details modal architecture

Implemented from the [approved F011 design](../superpowers/specs/2026-12-11-F011-timeline-movie-details-modal-design.md), 2026-12-11, and reworked by [on-demand movie credits](../superpowers/specs/2026-12-12-on-demand-movie-credits-design.md), 2026-12-12. Pressing a Timeline row opens a modal over the timeline. It shows the people behind the movie in two tabs, CAST and CREW, with followed people first, and offers the watchlist actions. A thin strip at the top is coloured from the poster the row already loaded. Credits are read from our database. When a movie's stored credits are missing or more than a week old, opening the modal fetches them from TMDB, charged to the guest. The response serves TMDB's credits merged with the stored ones, and a background writer stores them afterwards. No other code path fetches movie credits: the F012 batch worker is gone.

```mermaid
flowchart TD
    Row[Timeline row: Pressable button] --> Screen[TimelineScreen: open movie, poster element, guest generation]
    Screen --> Modal[MovieDetailsModal: strip, TabBar, scrolling list, actions]
    Modal --> Hook[useMovieDetails: fetch on open, abort on change or close]
    Modal --> Palette[poster-palette: extract-colors on the row's loaded img]
    Modal --> Store[ProfileStore: following, watchlist, id-addressed intents]
    Hook --> HTTP[HttpMovieDetailsRepository: GET /movies/id?include=credits]
    HTTP --> API[Guest resolution; validation; private cache header]
    API --> Core[GetMovieDetails use case]
    Core --> DB[(PostgreSQL: movies, credits, people, follows, watchlist)]
    Core -->|stale credits| Gate[ProviderDispatch: guest's quota, 5 s bound]
    Gate --> TMDB[TMDB GET /3/movie/id?append_to_response=credits]
    Core -->|after the response| Writer[MovieCreditsWriter: F012 one-statement write]
    Writer --> DB
```

## `GET /api/v1/movies/{movie_id}` (operation `getMovieDetails`)

- `movie_id` is an integer in `1..2^53-1`. `include` is optional and accepts only `credits`. An out-of-range or malformed id, or any other `include` value, is a validation failure: the usual bare `500` with `Cache-Control: no-store`, and no `422` in OpenAPI. The route is registered after `/api/v1/movies/search`, so search is never parsed as an id.
- The guest is resolved from the session cookie, as on every guest endpoint. A request without a valid guest fails with the bare `500`.
- **Visibility.** A movie is returned only if it is on this guest's timeline. The predicate is `TIMELINE_ELIGIBLE` (`backend/src/lumiere/adapters/outbound/persistence/eligibility.py`), the same SQL fragment the timeline query uses: the movie has a release date, and either a credit from someone this guest follows or a row in this guest's watchlist. An unknown id and a movie that is not visible raise the same `MovieDetailsFailed("not_found")`, so both get an identical bare `500` that says nothing about whether the movie exists.
- **Success** is `200`, with `Cache-Control: private, max-age=300` for a stored read or a TMDB success, and `no-store` for a fallback (below), so a transient failure isn't pinned in the browser for five minutes. The body has the timeline movie fields (`id`, `title`, `overview`, `poster_image_url` at `w500`, `release_date`). With `include=credits` it also has `credits`. Without it, the `credits` key is absent, not null.
- **Credits.** Each credit is `id` (`people.id`, or `null` for a person TMDB returned who isn't stored yet), `provider` (always `"tmdb"`, the `CatalogProvider` schema search uses), `provider_id` (the person's TMDB id), `name`, `profile_image_url` (`w180_and_h180_face`, as in the profile), `credit_type`, `credit_character`, `credit_order`, `credit_department` and `credit_job`. They are ordered by `credit_type`, then `credit_order` (nulls last), then `credits.id`. That puts cast in billing order and crew in stored order. Credits are written in provider credit id order, so a person's crew jobs come out in that order.
- **Staleness.** The private five-minute browser cache can briefly miss a credit stored after the response was cached, for example right after following someone in the movie. This is accepted.
- **Layers.** The router calls `GetMovieDetails`. It rejects an invalid id without opening a unit of work. `PostgresMovieDetailsUnitOfWork` reads on the `application` pool, once per request. Without credits it runs one movie query. With credits it runs one query: the movie in a CTE, `LEFT JOIN`ed to its credits and people. That query also returns `movies.tmdb_id`, `movies.tmdb_last_credits_hydration`, `people.tmdb_id`, `credits.id` and `credits.tmdb_id`. Storage errors become `MovieDetailsFailed`.

### Stale credits on the request path

Credits are stale when `tmdb_last_credits_hydration` is null or older than `REFRESH_AFTER_DAYS` (7), compared with the app clock. The stamp is written with the database's `now()`; a few seconds of skew don't matter at a week. A stale read calls F012's `TMDBMovieCreditsCatalog.fetch(tmdb_id)` through `ProviderDispatch.run(context, …)`. It is admitted and charged like a search, with one attempt and no retries. The wait in the gate's line is included in a 5 s bound (`provider_timeout`), so the request stays under the client's 8 s deadline. No TMDB or quota failure reaches the client: every failure serves the stored credits.

| Case | TMDB | Served credits | Written in the background | `credits_source` / `credits_fallback` |
|---|---|---|---|---|
| no `include=credits` | no | none | no | `none` |
| fresh stamp | no | stored | no | `stored` |
| stale, success | one attempt | merged (below) | the fetched movie | `provider` |
| stale, gate in a 429 cooldown (`ProviderGate.cooling_down()`) | skipped | stored | no | `fallback` / `cooldown` |
| stale, 5 s bound | | stored | no | `fallback` / `deadline` |
| stale, gate closed at shutdown (`ProviderGateClosed`) | | stored | no | `fallback` / `closed` |
| stale, quota or storage refusal (`SearchFailed`) | | stored | no | `fallback` / its category |
| stale, permanent failure (`PERMANENT_CATEGORIES`: 404, unreadable or invalid response, identity mismatch, credit conflict) | | stored | stamp only, so it isn't fetched again for a week | `fallback` / its category |
| stale, other `HydrationFailed`, 429 | | stored | no | `fallback` / its category |
| stale, anything else | | stored | no | `fallback` / `internal` |

Any other cancellation (client disconnect, shutdown cancelling the handler) propagates; it is not a fallback and nothing is written. Two guests opening the same stale movie at once both call TMDB, and both writes land; the upsert is idempotent.

**Merge** (`merge_credits` in `domain/movie_details.py`). The response holds what the database will hold after the write, in the order the next read will return, so the first and second opens agree:

- every kept TMDB credit, plus every stored credit whose `credits.tmdb_id` is not among them (a followed person outside the top 14 cast stays);
- a stored credit that TMDB also returned takes TMDB's type, character, order, department and job; a stored credit of a person in the response takes TMDB's name and photo, as the write's upsert will;
- a credit new to the database takes `people.id` from any stored credit of the same person (`people.tmdb_id`), otherwise `id` is null;
- order: `credit_type`, then `credit_order` nulls last, then stored credits by `credits.id`, then new credits by credit `tmdb_id`. The write inserts new credits `ORDER BY c.tmdb_id`, so they get ids after every stored credit in that order. This matters most for CREW, where almost every `credit_order` is null.

The movie fields stay the stored ones, so the modal matches the row it was opened from.

**Background write.** `MovieCreditsWriter` (`application/movie_credits_writer.py`) is a `BatchWriter` beside `PeopleWriter` and `MoviesWriter`. An entry is a `HydratedMovie` or a `StampOnly(provider_id)`. Each batch is split into the two lists and written with F012's `MovieCreditsRepository.write(hydrated, stamp_only)` in one statement. Attempts time out after 30 s; there are 3 attempts with a 1 s retry delay. It has its own `movie_credits_writer` pool, sized like `movie_writer` and instrumented. It starts, drains and closes with the other writers. Enqueue failures are swallowed: persistence never gates the response. Follows, watchlist saves and startup no longer cause movie credits requests; the filmography hydrator and `SaveMovie` wake only the embeddings worker.

**Observability.** Requests get the HTTP span `http.movies.details`, with `failure_category` `not_found` for a movie that isn't visible and `invalid_request` for a malformed request. The router also leaves `credits_source` and, on a fallback, `credits_fallback` on the request state; both are allowlisted, and an unknown fallback category is recorded as `internal`. The TMDB request appears as the usual `catalog.http` span. The writer reports `movie_credits.persistence` spans and events (event kind, attempt, outstanding, in flight, duration).

## Application ids in profile and watchlist responses

`GET /api/v1/profile`, `GET`/`POST /api/v1/following` and `POST /api/v1/watchlist` now carry application ids: `people.id` on followed people and `movies.id` on watchlist movies. Search results keep their TMDB-only shape. The client uses these ids to find the followed people among a movie's credits and to address the modal's watchlist writes by id. See the F011 amendments in [follow-people.md](follow-people.md) and [watchlist.md](watchlist.md).

## Client

**Opening and dismissing.** `TimelineList` wraps each row in a `Pressable` (`accessibilityRole="button"`, labelled with the title), so click, tap, Enter and Space all open it. Rows keep the default cursor instead of react-native-web's pointing hand. It also collects each row's poster element through `posterRef`. `TimelineScreen` stores the open movie, its poster element and the guest generation. The modal renders only while that generation is still current, so a guest change closes it. It is a transparent React Native `Modal` with `animationType="fade"`. A full-window backdrop `Pressable` ("Close movie details"), dimming the timeline with 20% black, dismisses it, and so does `onRequestClose` (Escape on web, back on Android). On web, react-native-web traps focus inside the modal and returns it to the row on close. It handles Escape only once the 300 ms fade-in has finished, so an Escape pressed during the fade-in does nothing. No action inside the modal dismisses it.

**Layout.** The card is a fixed `min(420, width − 48)` × `min(498, height − 64)`, centred, with 16 px rounded corners clipping its contents; a phone gets a 24 px margin each side. From top to bottom: the 48 px strip, a compact `TabBar`, the list area (its `ScrollView` panels are the only parts that scroll), and the action row, with no divider above it. The 498 px height is derived in `MovieDetailsModal.tsx` so that the list shows 3.6 people before it scrolls (`VISIBLE_PEOPLE`, `CREDIT_ROW_HEIGHT`); the cut-off row hints that it scrolls.

**Loading.** `useMovieDetails(movieId)` fetches `GET /movies/{id}?include=credits` through the `GetMovieDetails` use case and `HttpMovieDetailsRepository`. It returns `{ status: 'loading' | 'failed' | 'loaded' }`; a result for another movie counts as loading. It aborts on close, on a change of movie, and on unmount. Repeat opens rely on the browser cache.

While loading, a `LoadingPulse` covers the list area: a centred 56 px circle built with React Native `Animated`, pulsing in scale and opacity and moving through the poster colours the strip uses (`pickPosterColors`). With no palette (no poster, failed sampling, native) it uses the theme's border and muted colours. One colour holds steady. With reduce motion (`AccessibilityInfo.isReduceMotionEnabled` and its change event) it does not pulse; only the colour moves, slowly. It is a `progressbar` labelled "Loading people".

When the response arrives, both panels render beneath the pulse. `useReveal` holds the pulse until the photos of the first `ceil(VISIBLE_PEOPLE)` = 4 CAST rows have loaded or failed (`PersonAvatar`'s `onSettled`; a silhouette counts at once), or until 700 ms after the response, whichever comes first. Then the pulse is hidden from assistive technology and fades out over 200 ms. On failure the pulse goes at once and the list is blank: no message, no retry. An empty tab is blank. The action row does not wait for the pulse.

**Pre-drawn panels.** Once loaded, both `ScrollView` panels are mounted (`movie-details-panel-cast` and `-crew`, the ids the tabs' `aria-controls` name), so rows are laid out and photos requested before the guest switches tabs. The inactive panel is absolutely positioned over the active one with opacity 0, `pointerEvents="none"`, `aria-hidden` and `tabIndex={-1}`. It stays laid out, so its photos load and it keeps its scroll position (a `display: none` scroller loses its scroll offset), and it is out of the accessibility tree and keyboard focus. Row test ids are `credit-row-{tab}-{provider}:{id}`, unique per panel, since a person can be in both.

**Tabs.** `TabBar` is the generic tab bar shared with Search (`SearchTabs` wraps it). It has roving `tabIndex`, wrap-around arrow keys, Home and End, and a `compact` size for the modal (15 px uppercase). The modal opens on CAST. The derivation is pure and lives in `frontend/src/domain/movie-details.ts`:

- `isFollowed(person, followed)`: a credit matches a followed person when both have an `id` and the ids are equal; otherwise when their `personKey` (`provider:providerId`) is equal. So an optimistic follow with no id yet still matches.
- `castPeople(credits, followed)`: cast in billing order (order ascending, nulls last), then followed people moved to the top, keeping billing order among them.
- `crewPeople(credits, followed)`: crew in server order, with the same followed-first rule.

Each tab shows one row per person, keyed by `personKey` because `id` can be missing, with that person's roles joined by " · " (`CreditRow`, `PersonAvatar` at 64 px). A null role is skipped. The client's `MovieCredit` has `provider`, `providerId` and an optional `id`; the repository mapper drops a null `id`.

**Actions.** `actionsVisible` hides the action row on a watchlist-only movie: one on the watchlist with no credit from a followed person (matched with `isFollowed`).

- **Not saved when the modal opened.** The movie can only be on the timeline through a followed person, so the row shows at once and stays for the life of the modal, even after Add.
- **Saved when the modal opened.** The row waits for the credits and shows only if one of them belongs to a followed person. If the request fails, it stays hidden.
- **Recording "saved at open".** The modal records whether the movie was saved the first time the profile's watchlist is confirmed.
- **Full watchlist.** When the watchlist is full and the movie is not on it, no actions are offered.

Two buttons, both matched by `id` against the profile store's watchlist:

| Movie | Buttons | Writes |
|---|---|---|
| Not on the watchlist | `Add +`, `Seen?` | Save by id, unseen or seen |
| On the watchlist | `Added`, `Seen?` / `Seen ✔` | Remove by id, set seen by id |

The writes go through `ProfileStore`'s serial optimistic queue. An optimistic modal save carries the movie's id and its facts from the timeline row, and no TMDB identity.

## Themed strip and CORS posters

- **Sampling.** [extract-colors](https://github.com/Namide/extract-colors) (^4.2, `extractColorsFromImageData`) samples the poster with its defaults apart from a colour `distance` of 0.17 (default 0.22) and a `lightnessDistance` of 0.35 (default 0.2). The poster is drawn into a canvas at its natural size first: the library's own `extractColorsFromImage` draws an `<img>` at its displayed size, which crops it, and it rewrites the element's `crossOrigin`. It samples the `<img>` element the timeline row already loaded, once, when the modal opens. The poster is never fetched again.
- **Choosing colours** (`pickPosterColors` in `strip-style.ts`). Largest area first. Three or fewer colours are all kept. Otherwise colours under 1% of the image go, and at most the four largest stay. Dark colours are kept.
- **Weighting** (`stripShares`, `posterGradient`). Each colour gets a share of the strip in proportion to area^0.7 (`WEIGHT_EXPONENT`), so larger colours get more but less than in proportion, and no share is under 1/n² for n colours (6.25% for four, 25% for two). Its gradient stop sits at the centre of its share, so neighbouring colours blend. A single colour is drawn flat.
- **Fade.** On web the strip's lower edge fades out through a CSS mask (`linear-gradient(to bottom, #000 80%, transparent)`), so it blends into the card in either theme.
- **Shared values.** `posterGradient` and `STRIP_HEIGHT` live in the platform-free `strip-style.ts`. A `.web` file must not import its own base name (`./poster-palette`, `./ThemedStrip`), because on web that resolves back to the `.web` file itself.
- **CORS requirement.** A canvas can read pixels only from an image loaded in CORS mode. So the web timeline poster (`TimelinePoster.web.tsx`) is a plain `<img crossOrigin="anonymous">` with `object-fit: cover` in the same slot, instead of react-native-web's `Image`. TMDB's image CDN sends `Access-Control-Allow-Origin: *` only to requests that carry an `Origin`, with no `Vary: Origin`, and lets browsers cache posters for a year. A copy of a poster cached by a non-CORS load (every timeline poster before F011, through react-native-web's `Image`) lacks the header, and a CORS load that reused it would fail to display. So the CORS poster requests the same URL with a `cors` query marker, giving it a browser cache entry of its own; the CDN ignores the query. If the CDN ever stopped sending the header, web posters would fail to display at all, not just fail to sample. The e2e poster stubs send the header for the same reason.
- **Fallback.** Several cases fall back to the neutral strip in the theme's surface colour: no poster, a poster not yet loaded or failed, a sampling error such as a tainted canvas, no colour left after choosing, and native (`poster-palette.ts` always returns null). Sampling never breaks the modal.

## Verification

- **Backend unit tests.** The use case, one test per row of the table above, plus the 7-day boundary, enqueue failures, outside cancellation and a TMDB answer with no kept credits. The merge (union, field and person updates, `people.id` carried to new credits, order). The writer (batch split, defaults, retry), the gate's cooldown check, and the bootstrap wiring (writer pool, no worker, wake-ups).
- **Backend integration (disposable PostgreSQL).** Visibility for a followed-credit movie and for a watchlist-only movie. The same failure for another guest's movies, an undated movie and an unknown id. Credit mapping, order, provider ids and the hydration stamp.
- **API tests.** Cache headers for stored, provider and fallback reads, the credit identity fields, validation, and the OpenAPI contract.
- **Frontend unit tests.** Matching by id and by provider key, followed-first tabs, action visibility, the palette fallbacks, the repository and hook, `useReveal`, `PersonAvatar`'s `onSettled`, `LoadingPulse`, the modal (pulse, pre-drawn panels, card width), and opening it from the timeline.
- **End-to-end** (`e2e/tests/timeline-movie-details.spec.ts`). Open a followed person's movie on CAST with them first, read CREW, then Add and Seen by id (checked against `GET /profile`), and dismiss with Escape and with the backdrop. A second test checks the poster strip. A third scripts TMDB movie details for a stale movie: the pulse shows, CAST lists the followed person first and then TMDB's billing order, CREW photos are requested before CREW opens, and once the write lands the database serves the same credits in the same order without calling TMDB again. A TMDB 500 for another movie serves the stored credits with `no-store`.
